"""Phase 21 bounded remote runtime plan, ordering and cleanup contract."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import signal
import subprocess
from typing import Any

import pytest
from typer.testing import CliRunner

from src.integrations import tailnet_runtime
from src.core.remote_runtime_plan import (
    RemoteRuntimePlanError,
    build_inbox_knowledge_runtime_plan,
    build_remote_runtime_plan,
    load_remote_runtime_plan,
    write_remote_runtime_plan,
)
from src.interfaces import cli
from src.services.remote_runtime_session import (
    RemoteRuntimeHostError,
    RuntimeCleanup,
    RuntimeCounters,
    RuntimePreflight,
    run_remote_runtime_session,
)


NOW = datetime(2026, 8, 28, 1, 0, tzinfo=timezone.utc)
SECRET_CANARY = "secret-content-session-hostname-canary"


class FakeHost:
    def __init__(
        self,
        *,
        fail_at: str | None = None,
        mutation_count: int = 0,
        action_counts: tuple[tuple[str, int], ...] = (),
        write_count: int | None = None,
        port_available: bool = True,
        wait_result: str = "completed",
    ) -> None:
        self.calls: list[str] = []
        self.cleaned: list[tuple[object | None, object | None]] = []
        self.fail_at = fail_at
        self.mutation_count = mutation_count
        self.action_counts = action_counts
        self.write_count = mutation_count if write_count is None else write_count
        self.port_is_available = port_available
        self.wait_result = wait_result

    def _call(self, name: str) -> None:
        self.calls.append(name)
        if self.fail_at == name:
            raise RemoteRuntimeHostError(f"remote_runtime_{name}_failed")

    def port_available(self, port: int) -> bool:
        self._call("port")
        assert port == 8000
        return self.port_is_available

    def load_runtime_context(self, plan: object) -> object:
        self._call("context")
        return {"secret": SECRET_CANARY, "plan": plan}

    def create_and_verify_backup(self, context: object) -> object:
        self._call("backup")
        assert isinstance(context, dict)
        return "verified-backup"

    def start_backend(self, context: object, backup_receipt: object, port: int) -> object:
        self._call("backend")
        assert backup_receipt == "verified-backup"
        return "owned-backend"

    def preflight_backend(self, context: object, backend: object, port: int) -> RuntimePreflight:
        self._call("preflight")
        assert backend == "owned-backend"
        return RuntimePreflight((401, 401, 200), 200, 200, "tailnet_work_write")

    def private_serve_available(self) -> bool:
        self._call("serve_preflight")
        return True

    def start_private_serve(self, port: int) -> object:
        self._call("serve")
        return "owned-serve"

    def wait_for_completion(self, ttl_seconds: int, serve: object) -> str:
        self._call("wait")
        assert serve == "owned-serve"
        if self.wait_result == "keyboard_interrupt":
            raise KeyboardInterrupt
        return self.wait_result

    def snapshot_counters(self, backend: object) -> RuntimeCounters:
        self._call("counters")
        assert backend == "owned-backend"
        return RuntimeCounters(
            (("GET", 5),),
            self.mutation_count,
            self.write_count,
            0,
            0,
            0,
            self.action_counts,
        )

    def cleanup(
        self,
        *,
        backend: object | None,
        serve: object | None,
        port: int,
    ) -> RuntimeCleanup:
        self._call("cleanup")
        assert backend in {None, "owned-backend"}
        assert serve in {None, "owned-serve"}
        self.cleaned.append((backend, serve))
        return RuntimeCleanup(True, True, True, True)


def _plan():
    return build_remote_runtime_plan(now=NOW, ttl_seconds=900)


def _run(host: FakeHost, *, fingerprint: str | None = None, now: datetime = NOW):
    plan = _plan()
    return run_remote_runtime_session(
        plan,
        approved_fingerprint=fingerprint or plan.fingerprint,
        host=host,
        now=now,
    )


def test_plan_only_does_not_read_settings_keychain_runtime_or_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("plan-only crossed runtime boundary")

    monkeypatch.setattr(cli, "get_settings", forbidden)
    monkeypatch.setattr(cli, "_runtime_host", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    output = tmp_path / "plan.json"
    result = CliRunner().invoke(
        cli.app,
        ["plan-tailnet-work-session", "--output", str(output), "--ttl-minutes", "15"],
    )
    assert result.exit_code == 0
    plan = load_remote_runtime_plan(output)
    assert plan.profile == "tailnet_work_write"
    assert plan.expected_actions == ()
    assert SECRET_CANARY not in result.output


def test_phase22_plan_only_binds_exact_scope_routes_and_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("Phase 22 plan-only crossed runtime boundary")

    monkeypatch.setattr(cli, "get_settings", forbidden)
    monkeypatch.setattr(cli, "_runtime_host", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    output = tmp_path / "phase22.json"
    result = CliRunner().invoke(
        cli.app,
        [
            "plan-tailnet-inbox-knowledge-session",
            "--output",
            str(output),
            "--ttl-minutes",
            "30",
        ],
    )
    assert result.exit_code == 0
    plan = load_remote_runtime_plan(output)
    assert plan.data_scope == "personal_inbox_notes_projects"
    assert plan.expected_actions == (
        "convert_inbox_to_note",
        "link_inbox_to_project",
    )
    assert ("POST", "/inbox/actions") in plan.expected_requests
    assert ("GET", "/notes/{slug}") in plan.expected_requests
    assert SECRET_CANARY not in result.output


def test_phase23_plan_only_binds_daily_work_without_runtime_access(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("Phase 23 plan-only crossed runtime boundary")

    monkeypatch.setattr(cli, "get_settings", forbidden)
    monkeypatch.setattr(cli, "_runtime_host", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    output = tmp_path / "phase23.json"
    result = CliRunner().invoke(
        cli.app,
        [
            "plan-tailnet-mobile-daily-work-session",
            "--output",
            str(output),
            "--ttl-minutes",
            "30",
        ],
    )
    assert result.exit_code == 0
    plan = load_remote_runtime_plan(output)
    assert plan.data_scope == "personal_daily_work"
    assert len(plan.expected_actions) == 10
    assert ("GET", "/morning-briefings") in plan.expected_requests
    assert ("GET", "/scheduled") in plan.expected_requests
    assert ("POST", "/chat") not in plan.expected_requests
    assert SECRET_CANARY not in result.output

    resume_output = tmp_path / "phase23-resume.json"
    resume = CliRunner().invoke(
        cli.app,
        [
            "plan-tailnet-mobile-daily-work-session",
            "--output",
            str(resume_output),
            "--resume-after-todo-checkpoint",
        ],
    )
    assert resume.exit_code == 0
    resume_plan = load_remote_runtime_plan(resume_output)
    assert resume_plan.expected_actions == (
        "create_local_calendar_event",
        "update_local_calendar_event",
        "delete_local_calendar_event",
        "set_daily_focus_target",
        "record_focus_session",
    )
    assert SECRET_CANARY not in resume.output


def test_fingerprint_mismatch_and_expiry_fail_before_host_side_effect() -> None:
    host = FakeHost()
    with pytest.raises(RemoteRuntimePlanError, match="fingerprint_mismatch"):
        _run(host, fingerprint="0" * 64)
    assert host.calls == []

    with pytest.raises(RemoteRuntimePlanError, match="plan_expired"):
        _run(host, now=NOW + timedelta(seconds=900))
    assert host.calls == []


def test_plan_round_trip_rejects_tamper_and_extra_field(tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    write_remote_runtime_plan(path, _plan())
    original = path.read_text()
    path.write_text(original.replace('"port":8000', '"port":8001'))
    with pytest.raises(RemoteRuntimePlanError, match="plan_invalid|plan_tampered"):
        load_remote_runtime_plan(path)

    second = tmp_path / "extra.json"
    second.write_text(original.replace('"backup_requirement"', '"extra":true,"backup_requirement"'))
    with pytest.raises(RemoteRuntimePlanError, match="fields_invalid"):
        load_remote_runtime_plan(second)

    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text(original.replace('"port":8000', '"port":8000,"port":8000'))
    with pytest.raises(RemoteRuntimePlanError, match="duplicate_field"):
        load_remote_runtime_plan(duplicate)


def test_fake_runner_proves_exact_success_order_and_safe_evidence() -> None:
    host = FakeHost()
    ready: list[RuntimePreflight] = []
    plan = _plan()
    result = run_remote_runtime_session(
        plan,
        approved_fingerprint=plan.fingerprint,
        host=host,
        now=NOW,
        on_ready=ready.append,
    )
    assert result.status == "completed"
    assert result.retry_count == result.fallback_count == 0
    assert ready == [RuntimePreflight((401, 401, 200), 200, 200, "tailnet_work_write")]
    assert host.calls == [
        "port",
        "context",
        "backup",
        "backend",
        "preflight",
        "serve_preflight",
        "serve",
        "wait",
        "counters",
        "counters",
        "cleanup",
    ]
    assert SECRET_CANARY not in str(result.safe_document())


@pytest.mark.parametrize(
    ("failure", "forbidden"),
    [
        ("backup", {"backend", "serve"}),
        ("backend", {"preflight", "serve"}),
        ("preflight", {"serve_preflight", "serve"}),
        ("serve", {"wait"}),
    ],
)
def test_failure_stops_before_downstream_and_cleans_owned_handles(
    failure: str,
    forbidden: set[str],
) -> None:
    host = FakeHost(fail_at=failure)
    result = _run(host)
    assert result.status == "failed"
    assert forbidden.isdisjoint(host.calls)
    assert host.calls[-1] == "cleanup"
    if failure == "serve":
        assert host.cleaned == [("owned-backend", None)]


def test_occupied_port_fails_before_context_or_backup() -> None:
    host = FakeHost(port_available=False)
    result = _run(host)
    assert result.error_code == "remote_runtime_port_occupied"
    assert "context" not in host.calls
    assert "backup" not in host.calls
    assert "backend" not in host.calls


def test_existing_serve_config_fails_before_start_and_cleans_backend() -> None:
    class ExistingServeHost(FakeHost):
        def private_serve_available(self) -> bool:
            self._call("serve_preflight")
            return False

    host = ExistingServeHost()
    result = _run(host)
    assert result.error_code == "remote_runtime_existing_serve_config"
    assert "serve" not in host.calls
    assert host.cleaned == [("owned-backend", None)]


def test_cleanup_is_idempotent_and_never_receives_unowned_handles() -> None:
    host = FakeHost(fail_at="serve")
    result = _run(host)
    assert result.cleanup.complete
    assert host.cleaned == [("owned-backend", None)]
    second = host.cleanup(backend=None, serve=None, port=8000)
    assert second.complete
    assert host.cleaned[-1] == (None, None)


def test_mutation_is_incident_required_without_retry_restore_or_fallback() -> None:
    host = FakeHost(mutation_count=1)
    result = _run(host)
    assert result.status == "incident_required"
    assert result.error_code == "incident_required"
    assert result.retry_count == result.fallback_count == 0
    assert host.calls.count("backup") == 1
    assert host.calls.count("backend") == 1
    assert host.calls.count("serve") == 1


def test_phase22_runner_requires_exact_expected_business_writes() -> None:
    plan = build_inbox_knowledge_runtime_plan(now=NOW, ttl_seconds=900)
    complete = FakeHost(
        mutation_count=4,
        write_count=2,
        action_counts=(("convert_inbox_to_note", 1), ("link_inbox_to_project", 1)),
    )
    result = run_remote_runtime_session(
        plan,
        approved_fingerprint=plan.fingerprint,
        host=complete,
        now=NOW,
    )
    assert result.status == "completed"
    assert result.safe_document()["counters"]["actions"] == {  # type: ignore[index]
        "convert_inbox_to_note": 1,
        "link_inbox_to_project": 1,
    }

    missing = FakeHost(
        mutation_count=2,
        write_count=1,
        action_counts=(("convert_inbox_to_note", 1),),
    )
    missing_result = run_remote_runtime_session(
        plan,
        approved_fingerprint=plan.fingerprint,
        host=missing,
        now=NOW,
    )
    assert missing_result.error_code == "remote_runtime_expected_write_incomplete"

    duplicate = FakeHost(
        mutation_count=6,
        write_count=3,
        action_counts=(("convert_inbox_to_note", 2), ("link_inbox_to_project", 1)),
    )
    duplicate_result = run_remote_runtime_session(
        plan,
        approved_fingerprint=plan.fingerprint,
        host=duplicate,
        now=NOW,
    )
    assert duplicate_result.status == "incident_required"


def test_phase22_sample_setup_plan_requires_all_six_separate_writes() -> None:
    plan = build_inbox_knowledge_runtime_plan(
        now=NOW,
        ttl_seconds=900,
        include_sample_setup=True,
    )
    assert plan.expected_actions == (
        "capture_inbox_item",
        "capture_inbox_item",
        "review_inbox_item",
        "review_inbox_item",
        "convert_inbox_to_note",
        "link_inbox_to_project",
    )
    host = FakeHost(
        mutation_count=12,
        write_count=6,
        action_counts=(
            ("capture_inbox_item", 2),
            ("convert_inbox_to_note", 1),
            ("link_inbox_to_project", 1),
            ("review_inbox_item", 2),
        ),
    )
    result = run_remote_runtime_session(
        plan,
        approved_fingerprint=plan.fingerprint,
        host=host,
        now=NOW,
    )
    assert result.status == "completed"


@pytest.mark.parametrize(
    ("wait_result", "status", "error_code"),
    [
        ("timeout", "timed_out", "remote_runtime_ttl_expired"),
        ("keyboard_interrupt", "cancelled", "remote_runtime_cancelled"),
    ],
)
def test_timeout_and_ctrl_c_always_cleanup(
    wait_result: str,
    status: str,
    error_code: str,
) -> None:
    host = FakeHost(wait_result=wait_result)
    result = _run(host)
    assert result.status == status
    assert result.error_code == error_code
    assert result.cleanup.complete
    assert host.cleaned == [("owned-backend", "owned-serve")]


def test_unexpected_secret_exception_is_replaced_by_safe_error() -> None:
    class SecretFailureHost(FakeHost):
        def load_runtime_context(self, plan: object) -> object:
            self.calls.append("context")
            raise RuntimeError(SECRET_CANARY)

    host = SecretFailureHost()
    result = _run(host)
    assert result.error_code == "remote_runtime_internal_error"
    assert SECRET_CANARY not in str(result.safe_document())


def test_cli_output_is_sanitized_and_contains_only_safe_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = build_remote_runtime_plan(now=datetime.now(timezone.utc), ttl_seconds=900)
    path = tmp_path / "plan.json"
    write_remote_runtime_plan(path, plan)
    host = FakeHost()
    monkeypatch.setattr(cli, "_runtime_host", lambda: host)
    result = CliRunner().invoke(
        cli.app,
        [
            "run-tailnet-work-session",
            str(path),
            "--approved-fingerprint",
            plan.fingerprint,
        ],
    )
    assert result.exit_code == 0
    normalized_output = result.output.replace("\n", "")
    assert '"status":"ready"' in normalized_output
    assert '"status":"completed"' in normalized_output
    assert SECRET_CANARY not in result.output
    assert "session" not in result.output.lower()
    assert "hostname" not in result.output.lower()


def test_cli_sigterm_is_cancelled_and_cleans_owned_handles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SigtermHost(FakeHost):
        def wait_for_completion(self, ttl_seconds: int, serve: object) -> str:
            self._call("wait")
            os.kill(os.getpid(), signal.SIGTERM)
            raise AssertionError("SIGTERM handler did not interrupt the wait")

    plan = build_remote_runtime_plan(now=datetime.now(timezone.utc), ttl_seconds=900)
    path = tmp_path / "plan.json"
    write_remote_runtime_plan(path, plan)
    host = SigtermHost()
    monkeypatch.setattr(cli, "_runtime_host", lambda: host)
    previous_sigterm = signal.getsignal(signal.SIGTERM)

    result = CliRunner().invoke(
        cli.app,
        [
            "run-tailnet-work-session",
            str(path),
            "--approved-fingerprint",
            plan.fingerprint,
        ],
    )

    assert result.exit_code == 1
    normalized_output = result.output.replace("\n", "")
    assert '"error_code":"remote_runtime_cancelled"' in normalized_output
    assert '"status":"cancelled"' in normalized_output
    assert host.cleaned == [("owned-backend", "owned-serve")]
    assert signal.getsignal(signal.SIGTERM) == previous_sigterm


def test_run_cli_has_no_api_key_or_passphrase_option() -> None:
    result = CliRunner().invoke(cli.app, ["run-tailnet-work-session", "--help"])
    assert result.exit_code == 0
    lowered = result.output.lower()
    assert "api-key" not in lowered
    assert "passphrase" not in lowered


def test_tailscale_launcher_uses_exact_installed_entrypoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executable = tmp_path / "Tailscale"
    executable.touch()
    monkeypatch.setattr(tailnet_runtime, "_TAILSCALE_EXECUTABLE", executable)

    assert tailnet_runtime._tailscale_arguments("serve", "status") == [
        str(executable),
        "serve",
        "status",
    ]
    foreground = tailnet_runtime._foreground_serve_arguments(8000)
    assert foreground == [
        str(executable),
        "serve",
        "http://127.0.0.1:8000",
    ]
    assert "--bg" not in foreground


def test_owned_process_group_cleanup_stops_shell_child() -> None:
    process = subprocess.Popen(
        ["/bin/sh", "-c", "sleep 60"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        assert tailnet_runtime._stop_owned_process_group(process)
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)


def test_foreground_serve_uses_bounded_owned_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class AliveProcess:
        stdout = io.BytesIO(b"safe-output")
        returncode = None

        def poll(self) -> None:
            return None

    def fake_popen(arguments: list[str], **options: object) -> AliveProcess:
        captured["arguments"] = arguments
        captured.update(options)
        return AliveProcess()

    monkeypatch.setattr(tailnet_runtime.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(tailnet_runtime, "_status_has_no_config", lambda _name: False)
    monkeypatch.setattr(
        tailnet_runtime,
        "_foreground_serve_arguments",
        lambda _port: ["safe-tailscale", "serve", "--yes", "--bg=false", "safe-target"],
    )

    handle = tailnet_runtime.LocalTailnetRuntimeHost().start_private_serve(8000)
    handle.drain_thread.join(timeout=1)

    assert handle.process.poll() is None
    assert bytes(handle.output) == b"safe-output"
    assert captured["stdin"] == subprocess.DEVNULL
    assert captured["stdout"] == subprocess.PIPE
    assert captured["stderr"] == subprocess.STDOUT
    assert captured["start_new_session"] is True


def test_foreground_serve_accepts_bounded_delayed_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status_checks = iter([True, True, True, False, False])

    class AliveProcess:
        stdout = io.BytesIO()
        returncode = None

        def poll(self) -> None:
            return None

    monkeypatch.setattr(tailnet_runtime.subprocess, "Popen", lambda *args, **kwargs: AliveProcess())
    monkeypatch.setattr(
        tailnet_runtime,
        "_status_has_no_config",
        lambda _name: next(status_checks),
    )
    monkeypatch.setattr(tailnet_runtime.time, "sleep", lambda _seconds: None)

    handle = tailnet_runtime.LocalTailnetRuntimeHost().start_private_serve(8000)

    assert handle.process.poll() is None
    assert bytes(handle.output) == b""


@pytest.mark.parametrize(
    ("return_code", "raw_output", "expected"),
    [
        (0, b"normal exit", "remote_runtime_serve_foreground_exited"),
        (1, b"", "remote_runtime_serve_rejected_empty"),
        (1, b"missing SessionID", "remote_runtime_serve_session_unavailable"),
        (1, b"Failed to load preferences", "remote_runtime_serve_preferences_unavailable"),
        (1, b"Tailscale is not logged in", "remote_runtime_serve_not_logged_in"),
        (1, b"backend is not connected", "remote_runtime_serve_not_connected"),
        (1, b"WatchIPNBus failed", "remote_runtime_serve_watcher_failed"),
        (1, b"Another client is changing config", "remote_runtime_serve_config_conflict"),
        (1, b"HTTPS feature unavailable", "remote_runtime_serve_https_unavailable"),
        (1, b"Serve feature is disabled", "remote_runtime_serve_feature_disabled"),
        (1, b"operation not supported", "remote_runtime_serve_unsupported"),
        (1, b"context canceled", "remote_runtime_serve_context_closed"),
        (1, b"requires sudo", "remote_runtime_serve_permission_denied"),
        (1, b"permission denied: secret-host", "remote_runtime_serve_permission_denied"),
        (1, b"invalid target: secret-host", "remote_runtime_serve_invocation_invalid"),
        (1, b"opaque-canary", "remote_runtime_serve_rejected_0000000000"),
        (-15, SECRET_CANARY.encode(), "remote_runtime_serve_signal_exit"),
        (None, SECRET_CANARY.encode(), "remote_runtime_serve_config_timeout"),
    ],
)
def test_serve_failure_classifier_never_returns_raw_output(
    return_code: int | None,
    raw_output: bytes,
    expected: str,
) -> None:
    result = tailnet_runtime._safe_serve_failure_code(return_code, raw_output)
    assert result == expected
    assert SECRET_CANARY not in result
    assert "secret-host" not in result


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ({}, True),
        ({"TCP": {}, "Web": {}, "Foreground": {}, "AllowFunnel": {}}, True),
        ({"Foreground": {"opaque-session": {}}}, False),
        ({"Web": {"opaque-host": {}}}, False),
        ({"AllowFunnel": {"opaque-host": True}}, False),
        ({"Foreground": []}, False),
        ([], False),
    ],
)
def test_structural_serve_status_detects_hidden_config(
    document: object,
    expected: bool,
) -> None:
    assert tailnet_runtime._status_document_has_no_config(document) is expected
