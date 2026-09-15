#!/usr/bin/env python3
"""Explicitly provisioned Personal OS runtime; no dotenv or automatic restarts."""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.request
from contextlib import closing
from dataclasses import fields
from pathlib import Path
from typing import Any, cast

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.core.secretary_activation import SecretaryActivationScope, SecretaryConnectionProfile
from src.integrations.orchestrator_cloud import UnavailableOrchestratorCloudBridge
from src.interfaces.api import create_app
from src.memory.repositories.personal_os_receipt import PersonalOSReceiptRepository
from src.services.backup_archive import canonical_json, decrypt, encrypt, sha256
from src.services.personal_os import PersonalOSNoteRule, PersonalOSService

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / "data/personal-os"
KEYCHAIN = "ai-agent-personal-os-runtime-v1"
N8N = REPO.parent / ".n8n-toolchain/node_modules/.bin/n8n"
TUNNEL = Path("/Users/myloan/Library/Application Support/tunnel-client/bin/tunnel-client-0.0.14")


def private_write(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def private_json(path: Path) -> dict[str, Any]:
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or stat.S_IMODE(meta.st_mode) != 0o600:
        raise ValueError("private_file_invalid")
    return cast(dict[str, Any], json.loads(path.read_text()))


def keychain_read(account: str) -> str:
    value = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN, "-a", account, "-w"],
        capture_output=True,
        check=True,
    )
    return value.stdout.decode().rstrip("\n")


def keychain_create(account: str, value: str) -> None:
    # Values are generated hex; stdin avoids credentials in the process command line.
    assert account in {"backup", "api", "n8n-inbound", "n8n-encryption"}
    assert len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    command = f"add-generic-password -s {KEYCHAIN} -a {account} -w {value}\n"
    subprocess.run(
        ["/usr/bin/security", "-i"], input=command.encode(), capture_output=True, check=True
    )
    if keychain_read(account) != value:
        raise ValueError("keychain_readback_failed")


def service(config: dict[str, Any]) -> PersonalOSService:
    rule = config["rule"]
    return PersonalOSService(
        Path(config["vault_root"]),
        config["vault_id"],
        {rule["path"]: PersonalOSNoteRule(rule["section"], "local_only")},
        PersonalOSReceiptRepository(ROOT / "receipts.sqlite"),
    )


def runtime_settings(root: Path, api_key: str) -> Settings:
    return Settings(  # type: ignore[call-arg]  # Pydantic runtime-only dotenv override.
        _env_file=None,
        api_host="127.0.0.1",
        api_port=8766,
        api_key=api_key,
        api_auth_required=True,
        access_profile=AccessProfile.LOCAL_FULL,
        llm_provider="disabled",
        llm_model="",
        allow_remote_llm=False,
        scheduler_enabled=False,
        google_calendar_enabled=False,
        data_dir=root / "assistant",
        notes_dir=root / "managed-notes",
        approval_grants_path=root / "approval-grants.json",
        scheduler_receipts_path=root / "scheduler.json",
    )


def workflow_definition() -> dict[str, Any]:
    from scripts.phase27_n8n_workflow import build_workflow

    workflow = build_workflow(personal_os_only=True, assistant_base_url="http://127.0.0.1:8766")
    text = (
        json.dumps(workflow)
        .replace("PHASE27_MCP_INBOUND_CREDENTIAL_ID", "personal-os-inbound")
        .replace("PHASE27_ASSISTANT_API_CREDENTIAL_ID", "personal-os-assistant")
    )
    workflow = json.loads(text)
    for node in workflow["nodes"]:
        parameters = node.get("parameters", {})
        if "workflowJson" in parameters:
            inner = json.loads(parameters["workflowJson"])
            inner["settings"].update(
                saveDataErrorExecution="none",
                saveDataSuccessExecution="none",
                saveManualExecutions=False,
                saveExecutionProgress=False,
            )
            parameters["workflowJson"] = json.dumps(inner, ensure_ascii=False)
    return cast(dict[str, Any], workflow)


def n8n_environment() -> dict[str, str]:
    return {
        "PATH": "/opt/homebrew/opt/node@24/bin:/usr/bin:/bin",
        "N8N_USER_FOLDER": str(ROOT / "n8n"),
        "N8N_ENCRYPTION_KEY": keychain_read("n8n-encryption"),
        "N8N_HOST": "127.0.0.1",
        "N8N_LISTEN_ADDRESS": "127.0.0.1",
        "N8N_PORT": "5686",
        "N8N_RUNNERS_BROKER_LISTEN_ADDRESS": "127.0.0.1",
        "N8N_RUNNERS_BROKER_PORT": "5687",
        "N8N_DIAGNOSTICS_ENABLED": "false",
        "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
        "N8N_TEMPLATES_ENABLED": "false",
        "N8N_PUBLIC_API_DISABLED": "true",
        "N8N_COMMUNITY_PACKAGES_ENABLED": "false",
        "N8N_RUNNERS_ENABLED": "false",
        "EXECUTIONS_DATA_SAVE_ON_SUCCESS": "none",
        "EXECUTIONS_DATA_SAVE_ON_ERROR": "none",
        "EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS": "false",
        "N8N_LOG_LEVEL": "error",
    }


def provision() -> None:
    plan = json.loads((REPO / "docs/personal-os/production-preparation.json").read_text())
    assert plan["scope_confirmed"] and plan["bootstrap_completed"]
    ROOT.mkdir(mode=0o700)  # Fail if a previous/uncertain provision exists.
    (ROOT / "backups").mkdir(mode=0o700)
    config = {
        "vault_root": plan["vault_root"],
        "vault_id": plan["vault_id"],
        "rule": plan["confirmed_allowed_notes"][0],
    }
    private_write(ROOT / "config.json", canonical_json(config))
    for account in ("backup", "api", "n8n-inbound", "n8n-encryption"):
        keychain_create(account, secrets.token_hex(32))
    receipts = PersonalOSReceiptRepository(ROOT / "receipts.sqlite")
    receipts.initialize()
    receipts.path.chmod(0o600)
    selected = service(config).read(config["rule"]["path"])
    assert selected.source.version == plan["bootstrap_readback_sha256"]
    workflow = workflow_definition()
    private_write(ROOT / "workflow.json", canonical_json([workflow]))
    with closing(sqlite3.connect(receipts.path)) as db:
        with closing(sqlite3.connect(":memory:")) as clone:
            db.backup(clone)
            journal = clone.serialize()
    contents = {
        "note": base64.b64encode(selected.content.encode()).decode(),
        "receipts": base64.b64encode(journal).decode(),
        "config": config,
        "workflow": workflow,
    }
    raw = canonical_json(contents)
    archive = encrypt(raw, keychain_read("backup"))
    private_write(ROOT / "backups/preactivation.posbackup", archive)
    restored = decrypt(archive, keychain_read("backup"))
    assert restored == raw
    with closing(sqlite3.connect(":memory:")) as clone:
        clone.deserialize(base64.b64decode(json.loads(restored)["receipts"]))
        assert clone.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    private_write(
        ROOT / "backup-verification.json",
        canonical_json(
            {
                "verified": True,
                "archive_sha256": sha256(archive),
                "note_sha256": selected.source.version,
            }
        ),
    )
    credentials = [
        {
            "id": "personal-os-inbound",
            "name": "Personal OS inbound",
            "type": "httpHeaderAuth",
            "data": {"name": "Authorization", "value": "Bearer " + keychain_read("n8n-inbound")},
        },
        {
            "id": "personal-os-assistant",
            "name": "Personal OS Assistant",
            "type": "httpHeaderAuth",
            "data": {"name": "X-API-Key", "value": keychain_read("api")},
        },
    ]
    private_write(ROOT / "credentials-import.json", canonical_json(credentials))
    env = n8n_environment()
    for args in (
        ["import:credentials", f"--input={ROOT / 'credentials-import.json'}"],
        ["import:workflow", f"--input={ROOT / 'workflow.json'}"],
        ["publish:workflow", "--id=personal-os-work-result-mcp"],
    ):
        result = subprocess.run(
            [str(N8N), *args], cwd=ROOT, env=env, capture_output=True, timeout=60
        )
        if result.returncode:
            raise RuntimeError("n8n_provision_failed")
    (ROOT / "credentials-import.json").unlink()
    print(json.dumps({"provisioned": True, "backup_verified": True, "real_note_writes": 0}))


def component(name: str) -> None:
    config = private_json(ROOT / "config.json")
    if name == "assistant":
        import uvicorn

        app = create_app(
            runtime_settings(ROOT, keychain_read("api")),
            personal_os_service=service(config),
            orchestrator_cloud_bridge=UnavailableOrchestratorCloudBridge(),
        )
        uvicorn.run(app, host="127.0.0.1", port=8766, access_log=False, log_level="error")
    elif name == "n8n":
        os.execve(str(N8N), [str(N8N), "start"], n8n_environment())
    elif name == "facade":
        from src.mcp.servers.secretary_n8n import create_personal_os_result_server

        binding = json.loads((REPO / "docs/personal-os/connection-profile.json").read_text())
        values = {field.name: binding[field.name] for field in fields(SecretaryConnectionProfile)}
        values["scope"] = SecretaryActivationScope(values["scope"])
        create_personal_os_result_server(
            "http://127.0.0.1:5686/mcp/personal-os-work-result",
            "Bearer " + keychain_read("n8n-inbound"),
            SecretaryConnectionProfile(**values),
            expected_profile_fingerprint=binding["fingerprint"],
        ).run(transport="stdio")


def supervisor_failure(exc: Exception, phase: str, processes: list[Any]) -> dict[str, Any]:
    """Fixed codes and exit status only; never serialize exception text or child output."""
    known = {
        "n8n_retention_review_required",
        "readiness_failed",
        "component_exited_no_restart",
    }
    return {
        "state": "FAILED",
        "error_type": type(exc).__name__,
        "error_code": str(exc)
        if type(exc) is RuntimeError and str(exc) in known
        else "startup_error",
        "phase": phase,
        "child_exit_codes": [p.poll() for p in processes],
    }


def supervise() -> bool:
    processes: list[subprocess.Popen[bytes]] = []
    stopping = False

    def stop(*_: Any) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    status: dict[str, Any] = {
        "state": "STARTING",
        "supervisor_pid": os.getpid(),
        "owner_stamp": process_stamp(os.getpid()),
        "readiness_gets": 0,
    }
    phase = "initialization"
    try:
        (ROOT / "runtime-state.json").write_bytes(canonical_json(status))
        phase = "retention_check"
        if not retention_status(ROOT / "n8n/.n8n/database.sqlite")["intake_allowed"]:
            raise RuntimeError("n8n_retention_review_required")
        phase = "port_check"
        for port in (8766, 5686, 5687, 8782):
            with socket.socket() as check:
                check.bind(("127.0.0.1", port))
        phase = "backup_verification"
        backup = private_json(ROOT / "backup-verification.json")
        archive = (ROOT / "backups/preactivation.posbackup").read_bytes()
        assert backup["verified"] and sha256(archive) == backup["archive_sha256"]
        restored = json.loads(decrypt(archive, keychain_read("backup")))
        assert restored["config"] == private_json(ROOT / "config.json")
        env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        for name in ("assistant", "n8n"):
            phase = "start_" + name
            processes.append(
                subprocess.Popen(
                    [sys.executable, __file__, name],
                    cwd=ROOT,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            )
        for url in ("http://127.0.0.1:8766/health", "http://127.0.0.1:5686/healthz/readiness"):
            phase = "assistant_readiness" if ":8766/" in url else "n8n_readiness"
            deadline = time.monotonic() + (45 if phase == "assistant_readiness" else 120)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            while True:
                try:
                    status["readiness_gets"] += 1
                    with opener.open(url, timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                if any(p.poll() is not None for p in processes) or time.monotonic() > deadline:
                    raise RuntimeError("readiness_failed")
                time.sleep(1)
        phase = "start_tunnel"
        plan = json.loads((REPO / "docs/personal-os/provisioning-plan.json").read_text())
        command = f"/usr/bin/env PYTHONPATH={REPO} PYTHONDONTWRITEBYTECODE=1 {sys.executable} {Path(__file__).resolve()} facade"
        args = [
            str(TUNNEL),
            "run",
            "--control-plane.api-key",
            plan["credential_reference"],
            "--control-plane.organization-id",
            plan["organization_id"],
            "--control-plane.tunnel-id",
            plan["tunnel_id"],
            "--mcp.command",
            "command=" + command + ",channel=main",
            "--health.listen-addr",
            "127.0.0.1:8782",
            "--log.format",
            "json",
            "--log.level",
            "warn",
            "--log.http-raw-unsafe=false",
            "--harpoon.capture-payloads=false",
            "--allow-remote-ui=false",
        ]
        processes.append(
            subprocess.Popen(
                args,
                cwd=ROOT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        )
        status.update(state="RUNNING", owned_pids=[p.pid for p in processes])
        phase = "running"
        (ROOT / "runtime-state.json").write_bytes(canonical_json(status))
        next_retention_check = time.monotonic() + 30
        while not stopping:
            if time.monotonic() >= next_retention_check:
                if not retention_status(ROOT / "n8n/.n8n/database.sqlite")["intake_allowed"]:
                    raise RuntimeError("n8n_retention_review_required")
                next_retention_check = time.monotonic() + 30
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("component_exited_no_restart")
            time.sleep(0.5)
    except Exception as exc:
        status.update(supervisor_failure(exc, phase, processes))
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
        status.update(owned_processes_stopped=True)
        if status["state"] == "RUNNING":
            status["state"] = "STOPPED"
        (ROOT / "runtime-state.json").write_bytes(canonical_json(status))
    return bool(status["state"] != "FAILED")


def process_stamp(pid: int) -> str | None:
    """Inspect only an owned supervisor candidate; never return raw argv."""
    if type(pid) is not int or pid <= 1:
        return None
    result = subprocess.run(
        ["/bin/ps", "-p", str(pid), "-o", "lstart=", "-o", "args="],
        capture_output=True,
        timeout=3,
        check=False,
    )
    if result.returncode:
        return None
    raw = result.stdout.decode().strip()
    if not raw.endswith(str(Path(__file__).resolve()) + " supervise"):
        return None
    return sha256(raw.encode())


def retention_status(database: Path) -> dict[str, Any]:
    """Metadata only. Cap intake; never delete/rewrite n8n engine records."""
    if not database.is_file() or database.is_symlink():
        return {"state": "unavailable", "intake_allowed": False}
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            count, oldest = db.execute(
                "SELECT count(*), min(COALESCE(startedAt,createdAt)) FROM execution_entity "
                "WHERE status IN ('new','running','waiting')"
            ).fetchone()
            stale = db.execute(
                "SELECT count(*) FROM execution_entity WHERE status IN ('new','running','waiting') "
                "AND datetime(COALESCE(startedAt,createdAt)) < datetime('now','-24 hours')"
            ).fetchone()[0]
        size = database.stat().st_size + sum(
            p.stat().st_size
            for p in (Path(str(database) + "-wal"), Path(str(database) + "-shm"))
            if p.exists()
        )
        allowed = count < 100 and not stale and size < 32 * 1024 * 1024
        return {
            "state": "within_intake_limit" if allowed else "review_required",
            "intake_allowed": allowed,
            "unfinished_count": count,
            "unfinished_older_than_24h": stale,
            "database_bytes": size,
            "zero_retention": False,
        }
    except (sqlite3.Error, OSError):
        return {"state": "unavailable", "intake_allowed": False}


def runtime_status() -> dict[str, Any]:
    try:
        state = private_json(ROOT / "runtime-state.json")
    except (OSError, ValueError):
        state = {}
    stamp = process_stamp(state.get("supervisor_pid", 0))
    health = {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name, url in {
        "assistant": "http://127.0.0.1:8766/health",
        "n8n": "http://127.0.0.1:5686/healthz/readiness",
        "tunnel": "http://127.0.0.1:8782/readyz",
    }.items():
        try:
            with opener.open(url, timeout=2) as response:
                health[name] = response.status == 200
        except OSError:
            health[name] = False
    return {
        "recorded_state": state.get("state", "unknown"),
        "supervisor_present": stamp is not None,
        "stop_identity_verified": stamp is not None and stamp == state.get("owner_stamp"),
        "health": health,
        "online": all(health.values()) and stamp is not None,
        "retention": retention_status(ROOT / "n8n/.n8n/database.sqlite"),
        "autostart_installed_by_this_command": False,
    }


def stop_runtime(expected_owner_stamp: str | None = None) -> None:
    state = private_json(ROOT / "runtime-state.json")
    pid = state.get("supervisor_pid", 0)
    stamp = process_stamp(pid)
    if stamp is None or stamp != (state.get("owner_stamp") or expected_owner_stamp):
        raise ValueError("runtime_stop_identity_unverified")
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 30
    while process_stamp(pid) == stamp and time.monotonic() < deadline:
        time.sleep(0.2)
    if process_stamp(pid) == stamp:
        raise ValueError("runtime_stop_uncertain_no_retry")
    print(json.dumps({"supervisor_stopped": True, "business_replay": False}))


def backup_runtime(output: Path) -> dict[str, Any]:
    """Explicit operator backup; Keychain use needs separate task authorization."""
    import tempfile

    configured = service(private_json(ROOT / "config.json"))
    journal = configured.receipts.snapshot()
    if any(
        state in {"prepared", "claimed"} for _, state in configured.receipts.rows(journal).values()
    ):
        raise ValueError("backup_requires_resolved_receipts")
    workflow = json.loads((ROOT / "workflow.json").read_text())
    # Provisioning exports one workflow as an array.
    if isinstance(workflow, list):
        if len(workflow) != 1:
            raise ValueError("backup_workflow_scope_invalid")
        workflow = workflow[0]
    passphrase = keychain_read("backup")
    archive = configured.recovery_archive(workflow, passphrase)
    private_write(output, archive)
    with tempfile.TemporaryDirectory(prefix="personal-os-verify-") as temporary:
        clone = configured.restore_temporary_clone(
            output.read_bytes(), passphrase, Path(temporary).resolve() / "clone", journal
        )
        target = next(iter(configured.rules))
        if clone.read(target).source.version != configured.read(target).source.version:
            raise ValueError("backup_readback_conflict")
    return {
        "status": "BACKUP_VERIFIED",
        "archive_sha256": sha256(archive),
        "temporary_restore_verified": True,
        "production_restore": False,
    }


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "provision",
            "backup",
            "start",
            "stop",
            "status",
            "supervise",
            "assistant",
            "n8n",
            "facade",
        ],
    )
    parser.add_argument("--approve-lifecycle", action="store_true")
    parser.add_argument("--expected-owner-stamp")
    parser.add_argument("--approve-backup", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command in {"provision", "start", "stop"} and not args.approve_lifecycle:
        parser.error("explicit --approve-lifecycle required")
    if args.command == "backup":
        if not args.approve_backup or args.output is None:
            parser.error("backup requires --approve-backup and --output")
        print(json.dumps(backup_runtime(args.output)))
    elif args.command == "status":
        print(json.dumps(runtime_status()))
    elif args.command == "stop":
        stop_runtime(args.expected_owner_stamp)
    elif args.command == "provision":
        provision()
    elif args.command == "start":
        if (ROOT / "runtime-state.json").exists():
            prior = json.loads((ROOT / "runtime-state.json").read_text())
            if process_stamp(prior.get("supervisor_pid", 0)) is not None:
                raise SystemExit("runtime_already_started")
        p = subprocess.Popen(
            [sys.executable, __file__, "supervise"],
            cwd=ROOT,
            env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        print(json.dumps({"supervisor_started": p.pid}))
    elif args.command == "supervise":
        import fcntl

        with (ROOT / "supervisor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not supervise():
                raise SystemExit(1)
    else:
        component(args.command)


if __name__ == "__main__":
    main()
