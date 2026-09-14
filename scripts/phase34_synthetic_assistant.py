#!/usr/bin/env python3
"""Temporary Assistant runtime used only by the Phase 34 qualification harness."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import base64
import secrets
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.activity_migrations import migrate_activity_history_v1
from src.memory.project_migrations import migrate_projects_v1
from src.memory.store import DataStore
from src.memory.repositories.personal_os_receipt import PersonalOSReceiptRepository
from src.services.personal_os import PersonalOSService, PersonalOSNoteRule
from src.services.backup_archive import encrypt, decrypt, sha256, canonical_json
from scripts.phase27_n8n_workflow import build_workflow


class SyntheticBridge:
    def __init__(self, calls_path: Path | None = None) -> None:
        self._calls_path = calls_path

    async def status(self) -> dict[str, Any]:
        return {
            "available": True,
            "manual_available": True,
            "local_available": True,
            "local_workflows": ["language_practice", "email_draft", "learning_plan"],
            "api_available": False,
            "message": "Synthetic Phase 34 boundary; external API disabled.",
        }

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        items = [
            {
                "execution_id": "3" * 32,
                "state": "completed",
                "workflow": "learning_plan",
                "execution_channel": "local",
                "provider_id": "synthetic_local",
                "model_id": "synthetic_model",
                "created_at": "2026-09-08T01:00:00+00:00",
                "updated_at": "2026-09-08T01:01:00+00:00",
            },
            {
                "execution_id": "4" * 32,
                "state": "needs_review",
                "workflow": "public_research",
                "execution_channel": "cloud",
                "provider_id": "synthetic_public",
                "model_id": "synthetic_model",
                "created_at": "2026-09-08T01:02:00+00:00",
                "updated_at": "2026-09-08T01:03:00+00:00",
                "error_code": "synthetic_review",
            },
        ]
        state = values.get("state")
        return {
            "items": [item for item in items if state is None or item["state"] == state],
            "has_more": False,
        }

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        if self._calls_path is not None:
            calls = []
            if self._calls_path.exists():
                value = json.loads(self._calls_path.read_text(encoding="utf-8"))
                if isinstance(value, list):
                    calls = value
            calls.append(execution_id)
            self._calls_path.write_text(json.dumps(calls), encoding="utf-8")
            os.chmod(self._calls_path, 0o600)
        if execution_id == "f" * 32:
            await asyncio.sleep(30)
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "learning_plan",
            "execution_channel": "local",
            "provider_id": "synthetic_local",
            "model_id": "synthetic_model",
            "result": {
                "schema_version": "learning_plan_result.v1",
                "summary": "Synthetic Phase 34 result.",
                "stages": [{"activities": ["Synthetic next action."]}],
            },
        }

    async def close(self) -> None:
        return None


class SyntheticNotificationSink:
    def __init__(self, path: Path) -> None:
        self._path = path

    async def __call__(self, summary: dict[str, int]) -> None:
        existing: list[dict[str, int]] = []
        if self._path.exists():
            value = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(value, list):
                existing = value
        existing.append(dict(summary))
        self._path.write_text(json.dumps(existing, sort_keys=True), encoding="utf-8")
        os.chmod(self._path, 0o600)


def build_synthetic_app(
    root: Path, *, port: int, key: str, personal_os_only: bool = False
) -> FastAPI:
    root = root.resolve()
    if not str(root).startswith("/private/tmp/") or not 1 <= port <= 65_535:
        raise SystemExit("phase34_synthetic_runtime_scope_invalid")
    if len(key) != 32 or any(character not in "0123456789abcdef" for character in key):
        raise SystemExit("phase34_synthetic_key_invalid")
    root.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        allow_remote_llm=False,
        data_dir=root / "data",
        notes_dir=root / "notes",
        approval_grants_path=root / "approvals.json",
        scheduler_receipts_path=root / "scheduler.json",
        scheduler_enabled=False,
        google_calendar_enabled=False,
        api_host="127.0.0.1",
        api_port=port,
        api_key=key,
        api_auth_required=True,
        access_profile=AccessProfile.LOCAL_FULL,
        remote_write_backup_snapshot_id="a" * 32,
    )
    if personal_os_only:
        service = PersonalOSService(
            root / "vault",
            "qualification",
            {"synthetic.md": PersonalOSNoteRule("Proposal")},
            PersonalOSReceiptRepository(root / "personal-os-receipts.sqlite"),
        )
        return create_app(
            settings,
            personal_os_service=service,
            orchestrator_cloud_bridge=SyntheticBridge(root / "bridge-calls.json"),
        )  # type: ignore[arg-type]
    store = DataStore(settings.data_dir)
    store.initialize()
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="b" * 32,
    )
    migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="c" * 32,
    )
    app = create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticBridge(root / "bridge-calls.json"),  # type: ignore[arg-type]
        secretary_notification_sink=SyntheticNotificationSink(root / "notifications.json"),
    )
    trigger_count = 0
    trigger_lock = asyncio.Lock()

    @app.middleware("http")
    async def count_synthetic_triggers(request: Request, call_next: Any) -> Any:
        nonlocal trigger_count
        if request.url.path == "/secretary/automation/triggers":
            async with trigger_lock:
                trigger_count += 1
                path = root / "trigger-count.txt"
                path.write_text(str(trigger_count), encoding="utf-8")
                os.chmod(path, 0o600)
        return await call_next(request)

    return app


def prepare_personal_os_fixture(root: Path, *, port: int) -> dict[str, Any]:
    """Prepare only synthetic files and verify encrypted restore; no listeners."""
    root = root.resolve()
    if not str(root).startswith("/private/tmp/") or port != 8766 or root.exists():
        raise ValueError("personal_os_qualification_root_invalid")
    root.mkdir(mode=0o700)
    (root / "vault").mkdir(mode=0o700)
    note = root / "vault" / "synthetic.md"
    note.write_text(
        "---\ndocument_state: WORKING_PROPOSAL\ncanonical: false\n---\n\n# Synthetic\n\n## Proposal\nBefore qualification\n\n## Preserve\n[[Reference]]\n"
    )
    os.chmod(note, 0o600)
    repository = PersonalOSReceiptRepository(root / "personal-os-receipts.sqlite")
    repository.initialize()
    os.chmod(repository.path, 0o600)
    service = PersonalOSService(
        root / "vault",
        "qualification",
        {"synthetic.md": PersonalOSNoteRule("Proposal")},
        repository,
    )
    payload = {
        "schema_version": "personal_os.t11.v1",
        "request_id": secrets.token_hex(16),
        "source": service.read("synthetic.md").source.model_dump(),
        "deliverable": "Synthetic Personal OS connection proof",
        "evidence": ["Synthetic transport"],
        "acceptance": ["One approved write and zero replay"],
        "assumptions": "Synthetic only",
        "latest_boss_input_applied": "Synthetic qualification",
        "outcome": "DELIVERED",
        "document_state": "WORKING_PROPOSAL",
        "update_state": "PREPARED",
        "target_note": "synthetic.md",
        "section": "Proposal",
        "replacement": "After approved synthetic qualification",
        "next_action": "Verify readback",
    }
    (root / "t11.json").write_bytes(canonical_json(payload))
    workflow = build_workflow(personal_os_only=True, assistant_base_url=f"http://127.0.0.1:{port}")
    (root / "n8n-workflow.json").write_bytes(canonical_json(workflow))
    # A consistent SQLite snapshot, never a raw copy of a live WAL database.
    with closing(sqlite3.connect(repository.path.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(":memory:")) as clone:
            source.backup(clone)
            receipt_bytes = clone.serialize()
    files = {
        "synthetic.md": note.read_bytes(),
        "receipts.sqlite": receipt_bytes,
        "n8n-workflow.json": canonical_json(workflow),
    }
    passphrase = secrets.token_urlsafe(32)
    archive = encrypt(
        canonical_json({name: base64.b64encode(data).decode() for name, data in files.items()}),
        passphrase,
    )
    (root / "prewrite.posbackup").write_bytes(archive)
    (root / "backup-passphrase").write_text(passphrase)
    (root / "api-key").write_text(secrets.token_hex(16))
    for name in ("prewrite.posbackup", "backup-passphrase", "api-key", "t11.json"):
        os.chmod(root / name, 0o600)
    restored = json.loads(decrypt(archive, passphrase))
    with tempfile.TemporaryDirectory(
        prefix="personal-os-restore-", dir="/private/tmp"
    ) as temporary:
        for name, data in files.items():
            restored_path = Path(temporary) / name
            restored_path.write_bytes(base64.b64decode(restored[name], validate=True))
            if restored_path.read_bytes() != data:
                raise ValueError("personal_os_restore_mismatch")
        with closing(
            sqlite3.connect((Path(temporary) / "receipts.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db:
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("personal_os_restore_integrity_failed")
    result = {
        "schema_version": "personal_os.synthetic_preparation.v1",
        "root": str(root),
        "port": port,
        "backup_sha256": sha256(archive),
        "workflow_sha256": sha256(canonical_json(workflow)),
        "restore_verified": True,
        "real_vault_in_scope": False,
        "listeners_started": 0,
        "request_id": payload["request_id"],
        "source_version": payload["source"]["version"],
    }
    (root / "preparation.json").write_bytes(canonical_json(result))
    return result


def personal_os_duplicate_evidence(root: Path) -> bool:
    """Require the actual n8n HTTP rejection, not a generic transport failure."""
    root = root.resolve()
    if not str(root).startswith("/private/tmp/"):
        raise ValueError("personal_os_qualification_root_invalid")
    database = root / "n8n/.n8n/database.sqlite"
    expected = '409 - {"detail":{"error_code":"personal_os_result_rejected"}}'
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        return any(
            expected in json.loads(row[0])
            for row in connection.execute("SELECT data FROM execution_data")
        )


async def qualify_personal_os(root: Path) -> dict[str, Any]:
    """Run one isolated actual-n8n journey; never load production config/data."""
    import hashlib
    import subprocess
    import sys
    import time
    import urllib.request
    from dataclasses import fields
    from mcp.server.fastmcp.exceptions import ToolError
    from scripts.phase34_runtime_qualification import (
        N8N,
        REPOSITORY_ROOT,
        _free_port,
        _request,
        _run_n8n,
        _stop_process,
    )
    from src.core.secretary_activation import SecretaryConnectionProfile, SecretaryActivationScope
    from src.mcp.servers.secretary_n8n import create_personal_os_result_server

    preparation = prepare_personal_os_fixture(root, port=8766)
    root = root.resolve()
    processes: list[Any] = []
    report: dict[str, Any] = {
        "status": "FAIL",
        "actual_n8n_engine": True,
        "chatgpt_included": False,
        "tunnel_included": False,
        "real_note_writes": 0,
        "model_requests": 0,
        "stage_attempts": 0,
        "approve_attempts": 0,
        "duplicate_stage_attempts": 0,
        "duplicate_approve_attempts": 0,
        "restore_verified": preparation["restore_verified"],
        "backup_sha256": preparation["backup_sha256"],
    }
    step = "prepare"
    try:
        api_key = (root / "api-key").read_text()
        inbound = secrets.token_hex(16)
        n8n_port, broker_port = _free_port(), _free_port()
        base = "http://127.0.0.1:8766"
        workflow = json.loads((root / "n8n-workflow.json").read_text())
        encoded = (
            json.dumps(workflow)
            .replace("PHASE27_MCP_INBOUND_CREDENTIAL_ID", "personal-os-inbound")
            .replace("PHASE27_ASSISTANT_API_CREDENTIAL_ID", "personal-os-assistant")
        )
        workflow = json.loads(encoded)
        workflow_path = root / "bound-workflow.json"
        workflow_path.write_text(json.dumps([workflow]))
        report["bound_workflow_sha256"] = hashlib.sha256(workflow_path.read_bytes()).hexdigest()
        credential_path = root / "synthetic-credentials.json"
        credential_path.write_text(
            json.dumps(
                [
                    {
                        "id": "personal-os-inbound",
                        "name": "Synthetic MCP",
                        "type": "httpHeaderAuth",
                        "data": {"name": "Authorization", "value": "Bearer " + inbound},
                    },
                    {
                        "id": "personal-os-assistant",
                        "name": "Synthetic Assistant",
                        "type": "httpHeaderAuth",
                        "data": {"name": "X-API-Key", "value": api_key},
                    },
                ]
            )
        )
        credential_path.chmod(0o600)
        clean = {
            "PATH": "/opt/homebrew/opt/node@24/bin:/usr/bin:/bin",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(REPOSITORY_ROOT),
        }
        n8n_env = dict(
            clean,
            N8N_USER_FOLDER=str(root / "n8n"),
            N8N_ENCRYPTION_KEY=secrets.token_hex(32),
            N8N_DIAGNOSTICS_ENABLED="false",
            N8N_VERSION_NOTIFICATIONS_ENABLED="false",
            N8N_TEMPLATES_ENABLED="false",
            N8N_PUBLIC_API_DISABLED="true",
            N8N_COMMUNITY_PACKAGES_ENABLED="false",
            N8N_RUNNERS_ENABLED="false",
            N8N_HOST="127.0.0.1",
            N8N_LISTEN_ADDRESS="127.0.0.1",
            N8N_PORT=str(n8n_port),
            N8N_RUNNERS_BROKER_LISTEN_ADDRESS="127.0.0.1",
            N8N_RUNNERS_BROKER_PORT=str(broker_port),
        )
        step = "n8n_import"
        _run_n8n(n8n_env, "import:credentials", f"--input={credential_path}")
        _run_n8n(n8n_env, "import:workflow", f"--input={workflow_path}")
        _run_n8n(n8n_env, "publish:workflow", "--id=personal-os-work-result-mcp")
        step = "start"
        for command, env in (
            (
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--root",
                    str(root),
                    "--port",
                    "8766",
                    "--personal-os-only",
                ],
                dict(clean, PHASE34_SYNTHETIC_API_KEY=api_key),
            ),
            ([str(N8N), "start"], n8n_env),
        ):
            processes.append(
                subprocess.Popen(
                    command,
                    cwd=root,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            )
        step = "readiness"
        for endpoint in (base + "/health", f"http://127.0.0.1:{n8n_port}/healthz/readiness"):
            deadline = time.monotonic() + 30
            while True:
                try:
                    with urllib.request.urlopen(endpoint, timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                if any(p.poll() is not None for p in processes) or time.monotonic() > deadline:
                    raise RuntimeError("readiness_failed")
                await asyncio.sleep(0.2)
        binding = json.loads(
            (REPOSITORY_ROOT / "docs/personal-os/connection-profile.json").read_text()
        )
        profile_values = {
            field.name: binding[field.name] for field in fields(SecretaryConnectionProfile)
        }
        profile_values["scope"] = SecretaryActivationScope(profile_values["scope"])
        profile = SecretaryConnectionProfile(**profile_values)
        facade = create_personal_os_result_server(
            f"http://127.0.0.1:{n8n_port}/mcp/personal-os-work-result",
            "Bearer " + inbound,
            profile,
            expected_profile_fingerprint=binding["fingerprint"],
        )
        payload = json.loads((root / "t11.json").read_text())
        note = root / "vault/synthetic.md"
        before = note.read_bytes()
        expected = before.decode().replace("Before qualification", payload["replacement"])
        step = "stage"
        report["stage_attempts"] = 1
        async with asyncio.timeout(15):
            blocks = await facade.call_tool(
                "secretary_stage_personal_os_work_result", {"payload": payload}
            )
        metadata = json.loads(blocks[0].text)
        assert note.read_bytes() == before
        session_id = metadata["session_id"]
        step = "preview"
        status, preview = _request(base, api_key, "/approvals", session_id=session_id)
        assert status == 200 and len(preview) == 1 and preview[0]["id"] == metadata["action_id"]
        assert payload["replacement"] in json.dumps(preview)
        (root / "preview.json").write_text(json.dumps(preview, ensure_ascii=False, indent=2))
        step = "approve"
        path = "/approvals/" + metadata["action_id"] + "/approve"
        report["approve_attempts"] = 1
        status, approved = _request(
            base,
            api_key,
            path,
            method="POST",
            payload={"always_allow": False},
            session_id=session_id,
        )
        assert status == 200 and approved["response"] == "APPLIED"
        step = "readback"
        after = note.read_bytes()
        # Compare the exact section replacement, not only a success response.
        assert after.decode() == expected
        repository = PersonalOSReceiptRepository(root / "personal-os-receipts.sqlite")
        assert repository.state(payload["request_id"]) == "applied"
        step = "duplicate_approve"
        report["duplicate_approve_attempts"] = 1
        status, _ = _request(
            base,
            api_key,
            path,
            method="POST",
            payload={"always_allow": False},
            session_id=session_id,
        )
        assert status == 409
        step = "duplicate_stage"
        report["duplicate_stage_attempts"] = 1
        try:
            async with asyncio.timeout(15):
                await facade.call_tool(
                    "secretary_stage_personal_os_work_result", {"payload": payload}
                )
        except ToolError:
            pass
        else:
            raise AssertionError("duplicate_stage_not_denied")
        assert note.read_bytes() == after and repository.state(payload["request_id"]) == "applied"
        assert personal_os_duplicate_evidence(root)
        report["duplicate_stage_http409_verified"] = True
        report.update(
            status="PASS",
            exact_readback=True,
            duplicate_stage_denied=True,
            duplicate_approve_denied=True,
            before_sha256=hashlib.sha256(before).hexdigest(),
            after_sha256=hashlib.sha256(after).hexdigest(),
        )
    except Exception as exc:
        report.update(failed_step=step, error_type=type(exc).__name__)
        if step in {"n8n_import", "stage", "duplicate_stage"}:
            detail = str(exc).replace(api_key, "[REDACTED]").replace(inbound, "[REDACTED]")
            report["error_detail"] = detail[-1200:]
    finally:
        for process in reversed(processes):
            _stop_process(process)
        report["owned_processes_stopped"] = all(p.poll() is not None for p in processes)
        (root / "qualification.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--personal-os-only", action="store_true")
    parser.add_argument("--qualify-personal-os", action="store_true")
    parser.add_argument("--prepare-personal-os", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.qualify_personal_os:
        report = asyncio.run(qualify_personal_os(root))
        print(json.dumps(report))
        return 0 if report["status"] == "PASS" else 1
    if args.prepare_personal_os:
        print(json.dumps(prepare_personal_os_fixture(root, port=args.port)))
        return 0
    key = os.environ.get("PHASE34_SYNTHETIC_API_KEY", "")
    app = build_synthetic_app(root, port=args.port, key=key, personal_os_only=args.personal_os_only)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        log_level="warning",
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
