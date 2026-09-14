import json
from pathlib import Path

import pytest

from scripts.personal_os_runtime import (
    private_json,
    private_write,
    runtime_settings,
    workflow_definition,
)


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
