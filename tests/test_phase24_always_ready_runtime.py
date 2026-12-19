"""Phase 24 operator, schedule, hardening and no-replay contract."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import plistlib
import signal
import stat
import subprocess
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from src.config.settings import Settings
from src.core.always_ready_plan import (
    AlwaysReadyPlanError,
    build_always_ready_plan,
    load_always_ready_plan,
)
from src.integrations import always_ready_runtime as runtime
from src.integrations.macos_launch_agent import (
    PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL,
    SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL,
    build_private_runtime_launch_agent,
    build_scheduled_backup_launch_agent,
    write_private_runtime_launch_agent,
)
from src.interfaces import cli
from src.interfaces.api import create_app
from src.services.backup import BackupMetadata
from src.services.remote_runtime_session import RuntimeCleanup, RuntimePreflight


NOW = datetime(2026, 8, 29, 4, 0, tzinfo=timezone.utc)
CANARY = "secret-content-hostname-session-canary"


def _completed(code: int = 0) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess([], code, b"", b"")


def test_plan_only_is_exact_and_crosses_no_runtime_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("plan crossed runtime boundary")

    monkeypatch.setattr(cli, "get_settings", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    output = tmp_path / "phase24.json"
    result = CliRunner().invoke(
        cli.app,
        ["plan-always-ready-runtime", "--output", str(output), "--ttl-minutes", "60"],
    )
    assert result.exit_code == 0
    plan = load_always_ready_plan(output)
    assert plan.document()["launch_agents"] == ["private_runtime", "scheduled_backup"]
    assert plan.document()["funnel"] == "forbidden"
    assert plan.document()["restore"] == "approval_required"
    assert CANARY not in result.output


def test_plan_fingerprint_mismatch_and_expiry_fail_before_activation() -> None:
    plan = build_always_ready_plan(now=NOW, ttl_seconds=3600)
    with pytest.raises(AlwaysReadyPlanError, match="mismatch"):
        plan.validate("0" * 64, now=NOW)
    with pytest.raises(AlwaysReadyPlanError, match="expired"):
        plan.validate(plan.fingerprint, now=datetime(2026, 8, 29, 6, 0, tzinfo=timezone.utc))


def test_launch_agents_are_exact_loopback_secret_free_and_bounded(tmp_path: Path) -> None:
    python = tmp_path / ".venv" / "bin" / "python"
    project = tmp_path / "project"
    runtime_config = build_private_runtime_launch_agent(
        python_executable=python,
        project_dir=project,
        port=8000,
    )
    backup_config = build_scheduled_backup_launch_agent(
        python_executable=python,
        project_dir=project,
        output_dir=project / "runtime-backups",
        retention=14,
    )
    assert runtime_config["Label"] == PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL
    assert runtime_config["RunAtLoad"] is True
    assert runtime_config["KeepAlive"] is False
    assert runtime_config["ProgramArguments"][-2:] == ["--port", "8000"]
    assert backup_config["Label"] == SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL
    assert backup_config["StartCalendarInterval"] == {"Hour": 3, "Minute": 15}
    assert backup_config["ProgramArguments"][-2:] == ["--retention", "14"]
    serialized = json.dumps([runtime_config, backup_config])
    for forbidden in ("EnvironmentVariables", "API_KEY", "passphrase", "python -c", CANARY):
        assert forbidden not in serialized

    output = tmp_path / "runtime.plist"
    write_private_runtime_launch_agent(
        output,
        python_executable=python,
        project_dir=project,
    )
    with output.open("rb") as handle:
        assert plistlib.load(handle)["Label"] == PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL
    assert stat.S_IMODE(output.stat().st_mode) == 0o600


def test_activation_order_and_failure_cleanup_touch_only_owned_labels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_plist = tmp_path / "runtime.plist"
    backup_plist = tmp_path / "backup.plist"
    monkeypatch.setattr(runtime, "launch_agent_paths", lambda: (runtime_plist, backup_plist))
    calls: list[list[str]] = []

    def fake_run(arguments: list[str]) -> subprocess.CompletedProcess[bytes]:
        calls.append(arguments)
        if "bootstrap" in arguments and str(runtime_plist) in arguments:
            return _completed(1)
        return _completed()

    plan = build_always_ready_plan(now=NOW)
    with pytest.raises(runtime.AlwaysReadyRuntimeError, match="activation"):
        runtime.activate_always_ready_runtime(plan, run=fake_run)
    assert calls[0][-1] == str(backup_plist)
    assert calls[1][-1] == str(runtime_plist)
    bootout_targets = [call[-1] for call in calls if "bootout" in call]
    assert bootout_targets == [
        f"gui/{os.getuid()}/{PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL}",
        f"gui/{os.getuid()}/{SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL}",
    ]
    assert not runtime_plist.exists()
    assert not backup_plist.exists()


def test_operator_status_does_not_treat_loaded_dead_job_as_online(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = tmp_path / "state.json"
    state.write_text(
        json.dumps(
            {
                "active_profile": "offline",
                "backend": "offline",
                "cleanup": "clean",
                "funnel": "offline",
                "incident": "none",
                "serve": "offline",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runtime, "_loaded", lambda _label: True)

    status = runtime.operator_status(state_path=state)

    assert status.backend == "offline"
    assert status.serve == "offline"


def test_start_kickstarts_loaded_dead_job_and_waits_for_fresh_readiness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_plist = tmp_path / "runtime.plist"
    runtime_plist.write_text("installed", encoding="utf-8")
    state = tmp_path / "state.json"
    state.write_text(
        '{"active_profile":"offline","backend":"offline","cleanup":"clean",'
        '"funnel":"offline","incident":"none","serve":"offline"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(runtime, "launch_agent_paths", lambda: (runtime_plist, tmp_path / "b"))
    monkeypatch.setattr(runtime, "_loaded", lambda _label: True)
    calls: list[list[str]] = []

    def fake_run(arguments: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[bytes]:
        assert timeout == 30
        calls.append(arguments)
        runtime._write_state(
            state,
            {
                "active_profile": "tailnet_work_write",
                "backend": "online",
                "cleanup": "none",
                "funnel": "offline",
                "incident": "none",
                "serve": "online",
            },
        )
        return _completed()

    monkeypatch.setattr(runtime, "_safe_run", fake_run)

    runtime.start_private_runtime(state_path=state, readiness_timeout=1)

    assert calls == [
        [
            "launchctl",
            "kickstart",
            "-k",
            f"gui/{os.getuid()}/{PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL}",
        ]
    ]


@pytest.mark.parametrize("config_clean", [True, False])
def test_stop_projects_cleanup_only_after_actual_serve_probe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config_clean: bool,
) -> None:
    class FakeHost:
        def port_has_no_listener(self, port: int) -> bool:
            return port == 8000

        def private_serve_available(self) -> bool:
            return config_clean

    state = tmp_path / "state.json"
    monkeypatch.setattr(runtime, "_loaded", lambda _label: False)
    monkeypatch.setattr(runtime, "_private_owner_running", lambda: False)
    monkeypatch.setattr(runtime, "LocalTailnetRuntimeHost", FakeHost)

    if config_clean:
        runtime.stop_private_runtime(state_path=state)
    else:
        with pytest.raises(runtime.AlwaysReadyRuntimeError, match="cleanup_required"):
            runtime.stop_private_runtime(state_path=state, cleanup_timeout=0.01)

    document = json.loads(state.read_text(encoding="utf-8"))
    assert document["backend"] == "offline"
    assert document["serve"] == ("offline" if config_clean else "unknown")
    assert document["cleanup"] == ("clean" if config_clean else "unknown")
    assert document["incident"] == ("none" if config_clean else "required")


def test_stop_gives_owned_runtime_time_to_close_serve_before_bootout(tmp_path, monkeypatch):
    calls = []
    owner_running = iter([True, False, False])
    serve_clear = iter([False, True])

    class FakeHost:
        def port_has_no_listener(self, port):
            assert port == 8000
            return True

        def private_serve_available(self):
            calls.append("serve_probe")
            return next(serve_clear)

    def launchctl(args):
        assert args[-1].endswith("/" + PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL)
        calls.append(args[1])
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(runtime, "LocalTailnetRuntimeHost", FakeHost)
    monkeypatch.setattr(runtime, "_private_owner_running", lambda: next(owner_running))
    monkeypatch.setattr(runtime, "_loaded", lambda _label: True)
    monkeypatch.setattr(runtime, "_safe_run", launchctl)
    runtime.stop_private_runtime(state_path=tmp_path / "state.json", poll_interval=0.001)
    assert calls == ["kill", "serve_probe", "serve_probe", "bootout"]


def test_scheduled_backup_verifies_before_bounded_retention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "backups"
    output.mkdir()
    for index in range(4):
        (output / f"scheduled-local-2026082{index}T000000000000Z.tlbackup").write_bytes(b"x")
    unrelated = output / "bounded-work-keep.tlbackup"
    unrelated.write_bytes(b"x")
    metadata = BackupMetadata("a" * 32, "2026-08-29T00:00:00Z", 1, 1, "b" * 64)

    class FakeBackup:
        def __init__(self, *_args: object) -> None:
            self.archive: Path | None = None

        def create_online_consistent(self, archive: Path, passphrase: str) -> BackupMetadata:
            assert passphrase == CANARY
            archive.write_bytes(b"encrypted")
            self.archive = archive
            return metadata

        def verify(self, archive: Path, passphrase: str) -> BackupMetadata:
            assert archive == self.archive and passphrase == CANARY
            return metadata

    settings = SimpleNamespace(
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        effective_scheduler_receipts_path=tmp_path / "receipts.json",
    )
    monkeypatch.setattr(runtime, "_keychain_passphrase", lambda: CANARY)
    monkeypatch.setattr(runtime, "BackupService", FakeBackup)
    monkeypatch.setattr("src.config.settings.get_settings", lambda: settings)
    result = runtime.run_scheduled_backup(output_dir=output, retention=2)
    assert result == {"backup_verified": True, "retained": 2, "removed": 3}
    assert len(list(output.glob("scheduled-local-*.tlbackup"))) == 2
    assert unrelated.exists()


def test_private_runtime_exact_order_and_signal_cleanup_no_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class FakeHost:
        def __init__(self, *, enable_data_deletion: bool, enable_local_chat: bool) -> None:
            assert enable_data_deletion is True
            assert enable_local_chat is True

        def port_available(self, port: int) -> bool:
            calls.append("port")
            return port == 8000

        def load_runtime_context(self, _plan: object) -> object:
            calls.append("context")
            return object()

        def create_and_verify_backup(self, _context: object) -> object:
            calls.append("backup")
            return object()

        def start_backend(self, *_args: object) -> object:
            calls.append("backend")
            return object()

        def preflight_backend(self, *_args: object) -> RuntimePreflight:
            calls.append("preflight")
            return RuntimePreflight((401, 401, 200), 200, 200, "tailnet_work_write")

        def private_serve_available(self) -> bool:
            calls.append("serve_preflight")
            return True

        def start_private_serve(self, _port: int) -> object:
            calls.append("serve")
            return object()

        def wait_for_completion(self, _ttl: int, _serve: object) -> str:
            calls.append("wait")
            os.kill(os.getpid(), signal.SIGTERM)
            return "timeout"

        def cleanup(self, **_kwargs: object) -> RuntimeCleanup:
            calls.append("cleanup")
            return RuntimeCleanup(True, True, True, True)

    monkeypatch.setattr(runtime, "LocalTailnetRuntimeHost", FakeHost)
    state = tmp_path / "state.json"
    runtime.run_private_runtime(port=8000, state_path=state)
    assert calls == [
        "port",
        "context",
        "backup",
        "backend",
        "preflight",
        "serve_preflight",
        "serve",
        "wait",
        "cleanup",
    ]
    assert json.loads(state.read_text()) == {
        "active_profile": "offline",
        "backend": "offline",
        "cleanup": "clean",
        "funnel": "offline",
        "incident": "none",
        "serve": "offline",
    }
    assert "retry" not in calls and "restore" not in calls and "replay" not in calls


def test_private_runtime_recovers_serve_without_restarting_backend(tmp_path, monkeypatch):
    from unittest.mock import Mock, call

    state = tmp_path / "state.json"
    host = Mock()
    host.preflight_backend.return_value = RuntimePreflight(
        (401, 401, 200), 200, 200, "tailnet_work_write"
    )
    first, replacement = object(), object()
    host.start_private_serve.side_effect = [first, replacement]
    host.private_serve_recovery_ready.side_effect = [False, True]
    host.cleanup.return_value = RuntimeCleanup(True, True, True, True)

    def wait_for_completion(_ttl, handle):
        document = json.loads(state.read_text())
        assert document["serve"] == "online" and document["backend"] == "online"
        if handle is first:
            return "serve_stopped"
        assert handle is replacement
        os.kill(os.getpid(), signal.SIGTERM)
        return "timeout"

    def wait_while_disconnected(stop_requested, _seconds):
        document = json.loads(state.read_text())
        assert document["serve"] == "reconnecting" and document["backend"] == "online"
        return stop_requested()

    host.wait_for_completion.side_effect = wait_for_completion
    monkeypatch.setattr(runtime, "LocalTailnetRuntimeHost", lambda **_kwargs: host)
    monkeypatch.setattr(runtime, "_wait_for_stop", wait_while_disconnected)
    runtime.run_private_runtime(port=8000, state_path=state)

    backend = host.start_backend.return_value
    host.start_backend.assert_called_once()
    host.create_and_verify_backup.assert_called_once()
    host.stop_private_serve.assert_called_once_with(first)
    assert host.private_serve_recovery_ready.call_args_list == [call(backend), call(backend)]
    host.verify_recovered_private_serve.assert_called_once_with(backend, replacement, 8000)
    host.cleanup.assert_called_once_with(backend=backend, serve=replacement, port=8000)
    assert json.loads(state.read_text())["backend"] == "offline"


@pytest.mark.parametrize("stop_during_wait", [True, False])
def test_private_serve_recovery_can_stop_or_block_without_exposing_port(
    tmp_path,
    monkeypatch,
    stop_during_wait,
):
    from unittest.mock import Mock
    from src.services.remote_runtime_session import RemoteRuntimeHostError

    state = tmp_path / "state.json"
    host = Mock()
    host.private_serve_recovery_ready.side_effect = RemoteRuntimeHostError(
        "remote_runtime_existing_serve_config"
    )
    old_serve = object()

    def wait_for_stop(_requested, seconds=None):
        if seconds is None:
            blocked = json.loads(state.read_text())
            assert blocked["serve"] == "blocked" and blocked["backend"] == "online"
            assert blocked["failure_code"] == "remote_runtime_existing_serve_config"
            return True
        return stop_during_wait

    monkeypatch.setattr(runtime, "_wait_for_stop", wait_for_stop)
    result = runtime._recover_private_serve(
        host,
        backend=object(),
        context=object(),
        stopped_serve=old_serve,
        port=8000,
        state_path=state,
        stop_requested=lambda: stop_during_wait,
    )
    assert result is old_serve
    host.start_private_serve.assert_not_called()
    host.cleanup.assert_not_called()


def test_recovery_checks_exact_private_config_and_same_tailscale_identity(monkeypatch):
    from unittest.mock import Mock
    from src.integrations import tailnet_runtime
    from src.services.remote_runtime_session import RemoteRuntimeHostError

    host = tailnet_runtime.LocalTailnetRuntimeHost()
    dns = "assistant.example.ts.net"
    backend = tailnet_runtime._BackendHandle(Mock(), Mock(), Mock(), Mock(), ("same-node", dns))
    status = {
        "BackendState": "Running",
        "Self": {"ID": "same-node", "DNSName": dns, "Online": True},
    }
    owned = {
        "Foreground": {
            "synthetic-session": {
                "TCP": {"443": {"HTTPS": True}},
                "Web": {f"{dns}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8000"}}}},
            }
        }
    }
    serve_conf, funnel_conf = {}, {}

    def read(*args, **_kwargs):
        return {"status": status, "serve": serve_conf, "funnel": funnel_conf}[args[0]]

    monkeypatch.setattr(tailnet_runtime, "_tailscale_document", read)
    assert host.private_serve_recovery_ready(backend)
    status["BackendState"] = "Stopped"
    assert not host.private_serve_recovery_ready(backend)
    status["BackendState"] = "Running"
    status["Self"]["ID"] = "new-node"
    with pytest.raises(RemoteRuntimeHostError, match="identity_changed"):
        host.private_serve_recovery_ready(backend)
    status["Self"]["ID"] = "same-node"
    serve_conf = funnel_conf = owned
    with pytest.raises(RemoteRuntimeHostError, match="existing_serve_config"):
        host.private_serve_recovery_ready(backend)
    process = Mock()
    process.poll.return_value = None
    handle = tailnet_runtime._ServeHandle(process, bytearray(), Mock())
    assert host.verify_recovered_private_serve(backend, handle, 8000)
    funnel_conf = {**owned, "AllowFunnel": {f"{dns}:443": True}}
    with pytest.raises(RemoteRuntimeHostError, match="config_unexpected"):
        host.verify_recovered_private_serve(backend, handle, 8000)


def test_private_serve_recovery_bounds_process_start_attempts(tmp_path, monkeypatch):
    from unittest.mock import Mock

    state = tmp_path / "state.json"
    host = Mock()
    host.preflight_backend.return_value = RuntimePreflight(
        (401, 401, 200), 200, 200, "tailnet_work_write"
    )
    host.verify_recovered_private_serve.return_value = False
    monkeypatch.setattr(runtime, "_wait_for_stop", lambda _requested, seconds=None: seconds is None)

    runtime._recover_private_serve(
        host,
        backend=object(),
        context=object(),
        stopped_serve=object(),
        port=8000,
        state_path=state,
        stop_requested=lambda: False,
    )

    assert host.start_private_serve.call_count == 3
    assert host.stop_private_serve.call_count == 4
    assert json.loads(state.read_text())["serve"] == "blocked"


def test_operator_start_does_not_kickstart_backend_during_recovery(tmp_path, monkeypatch):
    from unittest.mock import Mock

    plist = tmp_path / "runtime.plist"
    plist.write_text("installed")
    status = runtime.OperatorStatus(
        "online", "reconnecting", "unknown", "tailnet_work_write", "none", "none"
    )
    online = runtime.OperatorStatus(
        "online", "online", "offline", "tailnet_work_write", "none", "none"
    )
    monkeypatch.setattr(runtime, "operator_status", Mock(side_effect=[status, status, online]))
    monkeypatch.setattr(runtime, "launch_agent_paths", lambda: (plist, tmp_path / "backup"))
    monkeypatch.setattr(runtime, "_private_owner_running", lambda: True)
    monkeypatch.setattr(runtime, "_loaded", lambda _label: True)
    launchctl = Mock()
    monkeypatch.setattr(runtime, "_safe_run", launchctl)
    runtime.start_private_runtime(state_path=tmp_path / "state.json", readiness_timeout=1)
    launchctl.assert_not_called()


@pytest.mark.parametrize("cleanup_complete", [True, False])
def test_private_runtime_preserves_failure_after_cleanup(tmp_path, monkeypatch, cleanup_complete):
    from unittest.mock import Mock
    from src.services.remote_runtime_session import RemoteRuntimeHostError

    host = Mock()
    host.port_available.return_value = True
    host.start_backend.side_effect = RemoteRuntimeHostError("remote_runtime_backend_start_failed")
    host.cleanup.return_value = RuntimeCleanup(
        cleanup_complete, cleanup_complete, cleanup_complete, cleanup_complete
    )
    monkeypatch.setattr(runtime, "LocalTailnetRuntimeHost", lambda **_kwargs: host)
    state = tmp_path / "state.json"
    with pytest.raises(runtime.AlwaysReadyRuntimeError, match="backend_start_failed"):
        runtime.run_private_runtime(port=8000, state_path=state)
    result = json.loads(state.read_text())
    assert result["failure_code"] == "remote_runtime_backend_start_failed"
    assert result["failure_phase"] == "backend_start"
    assert result["backend"] == ("offline" if cleanup_complete else "unknown")
    assert result["incident"] == ("none" if cleanup_complete else "required")
    assert result["cleanup"] == ("clean" if cleanup_complete else "unknown")
    host.start_backend.assert_called_once()
    host.cleanup.assert_called_once()
    host.start_private_serve.assert_not_called()
    assert CANARY not in state.read_text()


def test_private_dashboard_host_csp_headers_and_no_store_are_exact(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key="a" * 32,
        api_allowed_hosts="127.0.0.1,private.synthetic.ts.net,testserver",
    )
    with TestClient(create_app(settings)) as client:
        denied = client.get("/health", headers={"Host": "spoofed.invalid"})
        health = client.get("/health", headers={"Host": "private.synthetic.ts.net"})
        dashboard = client.get("/dashboard", headers={"Host": "private.synthetic.ts.net"})
        todos = client.get(
            "/todos",
            headers={"Host": "private.synthetic.ts.net", "X-API-Key": settings.api_key},
        )
    assert denied.status_code == 400
    assert denied.json()["error_code"] == "host_denied"
    for response in (health, dashboard, todos):
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["X-Frame-Options"] == "DENY"
    assert dashboard.headers["Content-Security-Policy"].startswith("default-src 'self'")
    evidence = "\n".join((denied.text, health.text, dashboard.text, todos.text))
    assert CANARY not in evidence
