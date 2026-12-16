import json
from pathlib import Path

import pytest

from src.integrations.personal_os_runtime import (
    personal_os_api_key,
    private_json,
    private_write,
    runtime_settings,
    workflow_definition,
)


def test_personal_os_api_key_uses_only_one_private_dedicated_env_value(tmp_path):
    env = tmp_path / ".env"
    key = "a" * 64
    env.write_text(f"API_KEY={'b' * 64}\nPERSONAL_OS_API_KEY={key}\n")
    env.chmod(0o600)
    assert personal_os_api_key(env) == key

    env.write_text(f"PERSONAL_OS_API_KEY={key}\nPERSONAL_OS_API_KEY={key}\n")
    with pytest.raises(ValueError, match="personal_os_api_key_invalid"):
        personal_os_api_key(env)
    env.write_text("PERSONAL_OS_API_KEY=short\n")
    with pytest.raises(ValueError, match="personal_os_api_key_invalid"):
        personal_os_api_key(env)
    env.chmod(0o644)
    with pytest.raises(ValueError, match="personal_os_env_invalid"):
        personal_os_api_key(env)


def test_runtime_uses_explicit_isolated_settings_without_dotenv(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    settings = runtime_settings(tmp_path, "synthetic-runtime-key")
    assert settings.llm_provider == "disabled"
    assert not settings.allow_remote_llm and not settings.scheduler_enabled
    assert not settings.google_calendar_enabled
    assert settings.data_dir == tmp_path / "assistant"
    assert settings.notes_dir == tmp_path / "managed-notes"
    assert settings.api_host == "127.0.0.1" and settings.api_auth_required


def test_runtime_accepts_only_explicit_private_workspace_roots(tmp_path):
    roots = {}
    for name in ("personal_os", "work_knowledge", "strategist_lab", "rd_lab"):
        path = tmp_path / name
        path.mkdir()
        roots[name] = str(path)
    settings = runtime_settings(
        tmp_path,
        "synthetic-runtime-key",
        {"workspace_roots": roots},
    )
    assert settings.workspace_personal_os_root == tmp_path / "personal_os"
    assert settings.workspace_work_knowledge_root == tmp_path / "work_knowledge"
    assert settings.workspace_strategist_lab_root == tmp_path / "strategist_lab"
    assert settings.workspace_rd_lab_root == tmp_path / "rd_lab"
    assert not settings.workspace_reminders_enabled
    assert not settings.workspace_tailnet_calendar_enabled

    with pytest.raises(ValueError, match="workspace_roots_invalid"):
        runtime_settings(
            tmp_path,
            "synthetic-runtime-key",
            {"workspace_roots": {"unexpected": str(tmp_path)}},
        )
    link = tmp_path / "linked"
    link.symlink_to(tmp_path / "personal_os", target_is_directory=True)
    with pytest.raises(ValueError, match="workspace_root_invalid"):
        runtime_settings(
            tmp_path,
            "synthetic-runtime-key",
            {"workspace_roots": {"personal_os": str(link)}},
        )


def test_backup_binding_allows_only_valid_read_only_workspace_extension(tmp_path):
    from src.integrations.personal_os_runtime import _backup_config_matches_runtime

    backed_up = {
        "vault_root": "/synthetic/vault",
        "vault_id": "synthetic-vault",
        "rule": {"path": "allowed.md", "section": "Allowed"},
    }
    root = tmp_path / "workspace"
    root.mkdir()
    extended = {
        **backed_up,
        "workspace_roots": {"personal_os": str(root)},
    }
    assert _backup_config_matches_runtime(backed_up, backed_up)
    assert _backup_config_matches_runtime(backed_up, extended)
    assert not _backup_config_matches_runtime(
        backed_up,
        {**extended, "vault_id": "changed"},
    )
    assert not _backup_config_matches_runtime(
        backed_up,
        {**extended, "unexpected": True},
    )
    assert not _backup_config_matches_runtime(
        backed_up,
        {**backed_up, "workspace_roots": {"personal_os": "relative"}},
    )


def test_workflow_disables_payload_storage_and_has_one_bound_tool():
    workflow = workflow_definition()
    tools = [n for n in workflow["nodes"] if n["type"].endswith("toolWorkflow")]
    assert len(tools) == 1
    inner = json.loads(tools[0]["parameters"]["workflowJson"])
    assert inner["settings"]["saveDataErrorExecution"] == "none"
    assert inner["settings"]["saveDataSuccessExecution"] == "none"
    http = next(n for n in inner["nodes"] if n["type"].endswith("httpRequest"))
    assert http["parameters"]["jsonBody"] == "={{ $json.query.payload }}"
    assert http["parameters"]["url"] == "=http://127.0.0.1:8766/secretary/personal-os/work-results"
    assert http["credentials"]["httpHeaderAuth"]["id"] == "personal-os-assistant"


def test_private_files_fail_on_existing_symlink_and_public_permissions(tmp_path: Path):
    path = tmp_path / "config.json"
    private_write(path, b'{"synthetic":true}')
    assert private_json(path) == {"synthetic": True}
    with pytest.raises(FileExistsError):
        private_write(path, b"{}")
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        private_json(link)
    path.chmod(0o644)
    with pytest.raises(ValueError):
        private_json(path)


def test_supervisor_diagnostics_never_record_raw_error_or_credentials():
    from unittest.mock import Mock
    from src.integrations.personal_os_runtime import supervisor_failure

    child = Mock()
    child.poll.return_value = 1
    result = supervisor_failure(RuntimeError("readiness_failed"), "n8n_readiness", [child])
    assert result["error_code"] == "readiness_failed"
    assert result["phase"] == "n8n_readiness"
    assert result["child_exit_codes"] == [1]
    for exc in [RuntimeError("synthetic-secret"), ValueError("synthetic-secret")]:
        result = supervisor_failure(exc, "backup_verification", [])
        assert result["error_code"] == "startup_error"
        assert "synthetic-secret" not in json.dumps(result)


def test_launchd_receives_failure_exit_status(monkeypatch, tmp_path):
    from scripts import personal_os_runtime as runtime

    monkeypatch.setattr(runtime, "run_supervisor", lambda: False)
    monkeypatch.setattr("sys.argv", ["runtime", "supervise"])
    with pytest.raises(SystemExit) as result:
        runtime.main()
    assert result.value.code == 1


@pytest.mark.parametrize("late_ready", [False, True])
def test_readiness_bypasses_proxy_and_records_n8n_timeout(monkeypatch, tmp_path, late_ready):
    from unittest.mock import Mock, MagicMock
    from itertools import count, chain, repeat
    from src.integrations import personal_os_runtime as r

    (tmp_path / "backups").mkdir()
    (tmp_path / "backups/preactivation.posbackup").write_bytes(b"synthetic")
    monkeypatch.setattr(r, "ROOT", tmp_path)
    monkeypatch.setattr(r, "process_stamp", lambda _: "synthetic-stamp")
    monkeypatch.setattr(r.signal, "signal", Mock())
    monkeypatch.setattr(r.os, "killpg", Mock())
    monkeypatch.setattr(r.socket, "socket", MagicMock())
    monkeypatch.setattr(r, "retention_status", lambda _: {"intake_allowed": True})
    config = {"synthetic": True}
    monkeypatch.setattr(
        r,
        "private_json",
        lambda path: (
            {"verified": True, "archive_sha256": r.sha256(b"synthetic")}
            if path.name == "backup-verification.json"
            else config
        ),
    )
    monkeypatch.setattr(r, "keychain_read", lambda _: "synthetic-key")
    monkeypatch.setattr(r, "decrypt", lambda *_: json.dumps({"config": config}))
    child = Mock(pid=1234)
    child.poll.return_value = None
    if late_ready:
        child.poll.side_effect = chain([None, None], repeat(1))
    monkeypatch.setattr(r.subprocess, "Popen", Mock(return_value=child))
    ticks = iter([0, 0, 60, 60, 60]) if late_ready else count(0, 200)
    monkeypatch.setattr(r.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(r.time, "sleep", Mock())
    healthy = MagicMock()
    healthy.__enter__.return_value.status = 200
    opener = Mock()
    opener.open.side_effect = [healthy, OSError("synthetic-private-message")]
    if late_ready:
        opener.open.side_effect = [healthy, OSError("synthetic-private-message"), healthy]
        original_read_text = Path.read_text

        def read_plan(path, *args, **kwargs):
            if path.name == "provisioning-plan.json":
                return json.dumps(
                    {
                        "credential_reference": "synthetic",
                        "organization_id": "synthetic",
                        "tunnel_id": "synthetic",
                    }
                )
            return original_read_text(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read_plan)

    def build(handler):
        assert isinstance(handler, r.urllib.request.ProxyHandler)
        assert handler.proxies == {}
        return opener

    monkeypatch.setattr(r.urllib.request, "build_opener", build)
    assert r.supervise() is False
    state = json.loads((tmp_path / "runtime-state.json").read_text())
    assert state["phase"] == ("running" if late_ready else "n8n_readiness")
    assert state["error_code"] == (
        "component_exited_no_restart" if late_ready else "readiness_failed"
    )
    assert state["readiness_gets"] == (3 if late_ready else 2)
    assert state["owned_processes_stopped"] is True
    assert "synthetic-private-message" not in json.dumps(state)


@pytest.mark.parametrize(
    "identity,retention,ready", [(False, True, False), (True, False, False), (True, True, True)]
)
def test_runtime_readiness_requires_identity_and_retention(monkeypatch, identity, retention, ready):
    from unittest.mock import Mock, MagicMock
    from src.integrations import personal_os_runtime as runtime

    monkeypatch.setattr(
        runtime, "private_json", lambda _: {"owner_stamp": "owner", "supervisor_pid": 123}
    )
    monkeypatch.setattr(runtime, "process_stamp", lambda _: "owner" if identity else "different")
    monkeypatch.setattr(runtime, "retention_status", lambda _: {"intake_allowed": retention})
    response = MagicMock()
    response.__enter__.return_value.status = 200
    monkeypatch.setattr(
        runtime.urllib.request,
        "build_opener",
        Mock(return_value=Mock(open=Mock(return_value=response))),
    )
    status = runtime.runtime_status()
    assert status["transport_online"] is True
    assert status["identity_verified"] is identity
    assert status["ready_for_intake"] is ready
    assert status["online"] is identity


def test_runtime_extraction_keeps_exact_launchagent_entrypoint(monkeypatch):
    from unittest.mock import Mock
    from src.integrations import personal_os_runtime as runtime

    expected = Path(__file__).resolve().parents[1] / "scripts/personal_os_runtime.py"
    assert runtime.ENTRYPOINT == expected
    reply = Mock(returncode=0, stdout=f"synthetic-start {expected} supervise".encode())
    probe = Mock(return_value=reply)
    monkeypatch.setattr(runtime.subprocess, "run", probe)
    assert runtime.process_stamp(123) is not None
    assert probe.call_args.args[0] == ["/bin/ps", "-p", "123", "-o", "lstart=", "-o", "args="]
    reply.stdout = f"synthetic-start {runtime.__file__} supervise".encode()
    assert runtime.process_stamp(123) is None
