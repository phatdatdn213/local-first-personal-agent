"""Owned macOS operator workflow for the always-ready private runtime."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from typing import Callable

from src.composition import default_project_layout
from src.core.always_ready_plan import AlwaysReadyPlan
from src.core.remote_runtime_plan import build_remote_runtime_plan
from src.integrations.macos_launch_agent import (
    PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL,
    SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL,
    write_private_runtime_launch_agent,
    write_scheduled_backup_launch_agent,
)
from src.integrations.tailnet_runtime import LocalTailnetRuntimeHost
from src.services.backup import BackupService
from src.services.remote_runtime_session import RemoteRuntimeHostError


_KEYCHAIN_SERVICE = "ai-agent-runtime-migration-backup"
_KEYCHAIN_ACCOUNT = "phase10-local-inbox-20260813"
_BACKUP_PREFIX = "scheduled-local-"
_MAX_COMMAND_BYTES = 64 * 1024


class AlwaysReadyRuntimeError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class OperatorStatus:
    backend: str
    serve: str
    funnel: str
    active_profile: str
    cleanup: str
    incident: str

    def document(self) -> dict[str, str]:
        return {
            "active_profile": self.active_profile,
            "backend": self.backend,
            "cleanup": self.cleanup,
            "funnel": self.funnel,
            "incident": self.incident,
            "serve": self.serve,
        }


def _safe_run(arguments: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[bytes]:
    try:
        result = subprocess.run(
            arguments,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AlwaysReadyRuntimeError("always_ready_command_failed") from error
    if len(result.stdout) > _MAX_COMMAND_BYTES or len(result.stderr) > _MAX_COMMAND_BYTES:
        raise AlwaysReadyRuntimeError("always_ready_command_output_oversized")
    return result


def _launch_domain() -> str:
    return f"gui/{os.getuid()}"


def _service_target(label: str) -> str:
    return f"{_launch_domain()}/{label}"


def launch_agent_paths() -> tuple[Path, Path]:
    root = Path.home() / "Library" / "LaunchAgents"
    return (
        root / f"{PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL}.plist",
        root / f"{SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL}.plist",
    )


def _loaded(label: str) -> bool:
    return _safe_run(["launchctl", "print", _service_target(label)]).returncode == 0


def operator_status(*, state_path: Path) -> OperatorStatus:
    loaded = _loaded(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL)
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        state = {}
    allowed = {
        "online",
        "offline",
        "clean",
        "none",
        "required",
        "tailnet_work_write",
        "unknown",
    }

    def value(name: str, default: str) -> str:
        candidate = state.get(name)
        return candidate if isinstance(candidate, str) and candidate in allowed else default

    recorded_backend = value("backend", "unknown" if loaded else "offline")
    backend = recorded_backend if loaded else "offline"
    return OperatorStatus(
        backend=backend,
        serve=value("serve", "unknown" if loaded else "offline"),
        funnel=value("funnel", "unknown"),
        active_profile=value("active_profile", "unknown"),
        cleanup=value("cleanup", "unknown"),
        incident=value("incident", "none"),
    )


def start_private_runtime(
    *,
    state_path: Path,
    readiness_timeout: float = 120.0,
    poll_interval: float = 0.1,
) -> None:
    runtime_plist, _ = launch_agent_paths()
    if not runtime_plist.is_file():
        raise AlwaysReadyRuntimeError("always_ready_runtime_not_installed")
    current = operator_status(state_path=state_path)
    if current.backend == "online" and current.serve == "online":
        return
    if readiness_timeout <= 0 or poll_interval <= 0:
        raise AlwaysReadyRuntimeError("always_ready_readiness_invalid")
    _write_state(
        state_path,
        {
            "active_profile": "offline",
            "backend": "offline",
            "cleanup": "none",
            "funnel": "offline",
            "incident": "none",
            "serve": "offline",
        },
    )
    if _loaded(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL):
        arguments = [
            "launchctl",
            "kickstart",
            "-k",
            _service_target(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL),
        ]
    else:
        arguments = ["launchctl", "bootstrap", _launch_domain(), str(runtime_plist)]
    result = _safe_run(arguments)
    if result.returncode != 0:
        raise AlwaysReadyRuntimeError("always_ready_start_failed")
    deadline = time.monotonic() + readiness_timeout
    while time.monotonic() < deadline:
        status = operator_status(state_path=state_path)
        if (
            status.backend == "online"
            and status.serve == "online"
            and status.funnel == "offline"
            and status.active_profile == "tailnet_work_write"
        ):
            return
        if status.cleanup == "clean" or not _loaded(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL):
            raise AlwaysReadyRuntimeError("always_ready_start_failed")
        time.sleep(poll_interval)
    raise AlwaysReadyRuntimeError("always_ready_start_timeout")


def _private_owner_running() -> bool:
    result = _safe_run(["launchctl", "print", _service_target(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL)])
    return (
        result.returncode == 0
        and re.search(rb"(?m)^\tpid = [1-9][0-9]*\s*$", result.stdout) is not None
    )


def stop_private_runtime(
    *, state_path: Path, cleanup_timeout: float = 30.0, poll_interval: float = 0.25
) -> None:
    if cleanup_timeout <= 0 or poll_interval <= 0:
        raise AlwaysReadyRuntimeError("always_ready_cleanup_timeout_invalid")
    target = _service_target(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL)
    if _private_owner_running():
        result = _safe_run(["launchctl", "kill", "SIGTERM", target])
        if result.returncode != 0 and _private_owner_running():
            raise AlwaysReadyRuntimeError("always_ready_stop_failed")
    host = LocalTailnetRuntimeHost()
    deadline = time.monotonic() + cleanup_timeout
    while True:
        port_clear = host.port_has_no_listener(8000)
        try:
            config_clean = (
                port_clear and not _private_owner_running() and host.private_serve_available()
            )
        except RemoteRuntimeHostError:
            config_clean = False
        if config_clean or time.monotonic() >= deadline:
            break
        time.sleep(min(poll_interval, max(0.0, deadline - time.monotonic())))
    if config_clean and _loaded(PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL):
        result = _safe_run(["launchctl", "bootout", target])
        if result.returncode != 0:
            raise AlwaysReadyRuntimeError("always_ready_stop_failed")
    _write_state(
        state_path,
        {
            "active_profile": "offline",
            "backend": "offline" if port_clear else "unknown",
            "cleanup": "clean" if config_clean else "unknown",
            "funnel": "offline" if config_clean else "unknown",
            "incident": "none" if config_clean else "required",
            "serve": "offline" if config_clean else "unknown",
        },
    )
    if not config_clean:
        raise AlwaysReadyRuntimeError("always_ready_cleanup_required")


def activate_always_ready_runtime(
    plan: AlwaysReadyPlan,
    *,
    python_executable: Path = Path(sys.executable),
    run: Callable[[list[str]], subprocess.CompletedProcess[bytes]] = _safe_run,
) -> None:
    """Install the two exact plists and bootstrap only their owned labels."""

    project = default_project_layout().project_root
    runtime_plist, backup_plist = launch_agent_paths()
    if runtime_plist.exists() or backup_plist.exists():
        raise AlwaysReadyRuntimeError("always_ready_install_target_exists")
    created: list[Path] = []
    try:
        created.append(
            write_private_runtime_launch_agent(
                runtime_plist,
                python_executable=python_executable,
                project_dir=project,
                port=plan.port,
            )
        )
        created.append(
            write_scheduled_backup_launch_agent(
                backup_plist,
                python_executable=python_executable,
                project_dir=project,
                output_dir=project / "runtime-backups",
                hour=plan.backup_hour,
                minute=plan.backup_minute,
                retention=plan.retention,
            )
        )
        for plist in (backup_plist, runtime_plist):
            result = run(["launchctl", "bootstrap", _launch_domain(), str(plist)])
            if result.returncode != 0:
                raise AlwaysReadyRuntimeError("always_ready_activation_failed")
    except Exception:
        for label in (PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL, SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL):
            run(["launchctl", "bootout", _service_target(label)])
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        raise


def _keychain_passphrase() -> str:
    result = _safe_run(
        [
            "security",
            "find-generic-password",
            "-s",
            _KEYCHAIN_SERVICE,
            "-a",
            _KEYCHAIN_ACCOUNT,
            "-w",
        ],
        timeout=120,
    )
    if result.returncode != 0:
        raise AlwaysReadyRuntimeError("always_ready_keychain_failed")
    try:
        value = result.stdout.decode("utf-8", errors="strict").rstrip("\n")
    except UnicodeDecodeError as error:
        raise AlwaysReadyRuntimeError("always_ready_keychain_failed") from error
    if not value:
        raise AlwaysReadyRuntimeError("always_ready_keychain_failed")
    return value


def run_scheduled_backup(*, output_dir: Path, retention: int) -> dict[str, object]:
    if not 2 <= retention <= 90:
        raise AlwaysReadyRuntimeError("scheduled_backup_retention_invalid")
    from src.config.settings import get_settings

    settings = get_settings()
    passphrase = _keychain_passphrase()
    directory = output_dir.expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive = directory / f"{_BACKUP_PREFIX}{stamp}.tlbackup"
    service = BackupService(
        settings.data_dir,
        settings.notes_dir,
        settings.effective_scheduler_receipts_path,
    )
    try:
        created = service.create_online_consistent(archive, passphrase)
        verified = service.verify(archive, passphrase)
    except Exception as error:
        raise AlwaysReadyRuntimeError("scheduled_backup_failed") from error
    if created != verified:
        raise AlwaysReadyRuntimeError("scheduled_backup_verify_failed")
    candidates = sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file()
            and not path.is_symlink()
            and path.name.startswith(_BACKUP_PREFIX)
            and path.suffix == ".tlbackup"
        ),
        key=lambda path: path.name,
        reverse=True,
    )
    removed = 0
    for stale in candidates[retention:]:
        stale.unlink()
        removed += 1
    return {
        "backup_verified": True,
        "retained": min(len(candidates), retention),
        "removed": removed,
    }


def _write_state(path: Path, document: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(document, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8"
    )
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def run_private_runtime(*, port: int, state_path: Path) -> None:
    """Run backend + foreground private Serve until launchd requests shutdown."""

    host = LocalTailnetRuntimeHost(enable_data_deletion=True, enable_local_chat=True)
    plan = replace(
        build_remote_runtime_plan(now=datetime.now(timezone.utc), ttl_seconds=3600),
        port=port,
    )
    backend: object | None = None
    serve: object | None = None
    context: object | None = None
    stopping = False

    def request_stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    previous_term = signal.getsignal(signal.SIGTERM)
    previous_int = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    failure: dict[str, str] = {}
    phase = "port_check"
    try:
        if not host.port_available(port):
            raise RemoteRuntimeHostError("remote_runtime_port_occupied")
        phase = "context"
        context = host.load_runtime_context(plan)
        phase = "backup"
        receipt = host.create_and_verify_backup(context)
        phase = "backend_start"
        backend = host.start_backend(context, receipt, port)
        phase = "backend_preflight"
        preflight = host.preflight_backend(context, backend, port)
        if (
            preflight.auth_statuses != (401, 401, 200)
            or preflight.health_status != 200
            or preflight.active_profile != "tailnet_work_write"
        ):
            raise RemoteRuntimeHostError("remote_runtime_preflight_failed")
        phase = "serve_preflight"
        if not host.private_serve_available():
            raise RemoteRuntimeHostError("remote_runtime_existing_serve_config")
        phase = "serve_start"
        serve = host.start_private_serve(port)
        _write_state(
            state_path,
            {
                "active_profile": "tailnet_work_write",
                "backend": "online",
                "cleanup": "none",
                "funnel": "offline",
                "incident": "none",
                "serve": "online",
            },
        )
        phase = "running"
        while not stopping:
            outcome = host.wait_for_completion(1, serve)
            if outcome == "serve_stopped":
                raise RemoteRuntimeHostError("remote_runtime_serve_stopped")
    except RemoteRuntimeHostError as error:
        # Preserve the adapter's stable code through cleanup, never raw output.
        failure = {"failure_code": error.code, "failure_phase": phase}
        _write_state(
            state_path,
            {
                "active_profile": "offline",
                "backend": "offline",
                "cleanup": "unknown",
                "funnel": "unknown",
                "incident": "required" if "counter" in error.code else "none",
                "serve": "offline",
                **failure,
            },
        )
        raise AlwaysReadyRuntimeError(error.code) from error
    finally:
        cleanup = host.cleanup(backend=backend, serve=serve, port=port)
        _write_state(
            state_path,
            {
                "active_profile": "offline",
                "backend": "offline" if cleanup.backend_clean and cleanup.port_clean else "unknown",
                "cleanup": "clean" if cleanup.complete else "unknown",
                "funnel": "offline" if cleanup.config_clean else "unknown",
                "incident": "none" if cleanup.complete else "required",
                "serve": "offline" if cleanup.serve_clean and cleanup.config_clean else "unknown",
                **failure,
            },
        )
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)


__all__ = [
    "AlwaysReadyRuntimeError",
    "activate_always_ready_runtime",
    "operator_status",
    "run_private_runtime",
    "run_scheduled_backup",
    "start_private_runtime",
    "stop_private_runtime",
]
