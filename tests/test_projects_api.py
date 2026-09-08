"""HTTP approval boundary tests for Projects & Goals MVP."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import Message, ToolCall
from src.interfaces import api as api_module
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.project_migrations import migrate_projects_v1
from src.memory.session import SessionMemory
from src.services.projects import ProjectService
from src.tools.builtin.project_tools import (
    ChangeProjectDataClassTool,
    ChangeProjectMilestoneStatusTool,
    ChangeProjectStatusTool,
    CreateProjectMilestoneTool,
    CreateProjectTool,
    LinkTodoToProjectTool,
    UpdateProjectTool,
)
from src.tools.registry import ToolRegistry, create_store


class NeverCalledLLM(LLMProvider):
    def __init__(self) -> None:
        self.call_count = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        self.call_count += 1
        raise AssertionError("Project dashboard actions must not call the model.")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


def _settings(tmp_path: Path, *, llm_provider: str = "ollama") -> Settings:
    return Settings(
        _env_file=None,
        llm_provider=llm_provider,
        llm_model="never-called",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key="project-key",
        api_auth_required=True,
    )


def _project_registry(service: ProjectService) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(CreateProjectTool(service))
    registry.register(UpdateProjectTool(service))
    registry.register(ChangeProjectStatusTool(service))
    registry.register(ChangeProjectDataClassTool(service))
    registry.register(CreateProjectMilestoneTool(service))
    registry.register(ChangeProjectMilestoneStatusTool(service))
    registry.register(LinkTodoToProjectTool(service))
    return registry


def _client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, NeverCalledLLM]:
    settings = _settings(tmp_path)
    store, profile = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="b" * 32,
    )
    llm = NeverCalledLLM()
    agent = Agent(
        llm=llm,
        tools=_project_registry(ProjectService(store)),
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    monkeypatch.setattr(api_module, "bootstrap", fake_bootstrap)
    monkeypatch.setattr(api_module, "create_store", lambda _: (store, profile))
    return TestClient(create_app(settings)), llm


def _propose(client: TestClient, payload: dict[str, Any], session_id: str | None = None):
    headers = {"X-API-Key": "project-key"}
    if session_id is not None:
        headers["X-Session-ID"] = session_id
    response = client.post("/projects/actions", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _approve(client: TestClient, approval: dict[str, Any], session_id: str):
    response = client.post(
        f"/approvals/{approval['id']}/approve",
        headers={"X-API-Key": "project-key", "X-Session-ID": session_id},
        json={"always_allow": False},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_project_create_link_progress_and_status_use_exact_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    with client:
        todo_id = client.app.state.store.insert_todo("Todo hiện có")
        proposal = _propose(
            client,
            {
                "action": "create_project",
                "title": "Project synthetic",
                "goal": "Theo dõi kết quả",
                "description": "Không model",
                "due_at": "2026-12-31",
            },
        )
        approval = proposal["pending_approval"]
        fields = {item["label"]: item["value"] for item in approval["presentation"]["fields"]}
        assert fields["Tiêu đề"] == "Project synthetic"
        assert fields["Kết quả mong muốn"] == "Theo dõi kết quả"
        assert client.get("/projects", headers={"X-API-Key": "project-key"}).json()["items"] == []
        _approve(client, approval, proposal["session_id"])

        page = client.get("/projects", headers={"X-API-Key": "project-key"}).json()
        project_id = page["items"][0]["id"]
        milestone = _propose(
            client,
            {
                "action": "create_project_milestone",
                "project_id": project_id,
                "title": "Mốc đầu",
                "sequence": 1,
            },
            proposal["session_id"],
        )
        _approve(client, milestone["pending_approval"], proposal["session_id"])
        detail = client.get(f"/projects/{project_id}", headers={"X-API-Key": "project-key"}).json()
        milestone_id = detail["milestones"][0]["id"]

        relation = _propose(
            client,
            {
                "action": "link_todo_to_project",
                "project_id": project_id,
                "todo_id": todo_id,
                "milestone_id": milestone_id,
            },
            proposal["session_id"],
        )
        _approve(client, relation["pending_approval"], proposal["session_id"])
        detail = client.get(f"/projects/{project_id}", headers={"X-API-Key": "project-key"}).json()
        assert detail["progress"] == {
            "todo_completed": 0,
            "todo_total": 1,
            "milestone_completed": 0,
            "milestone_total": 1,
        }

        pause = _propose(
            client,
            {
                "action": "change_project_status",
                "project_id": project_id,
                "target_status": "paused",
            },
            proposal["session_id"],
        )
        _approve(client, pause["pending_approval"], proposal["session_id"])
        assert (
            client.get(f"/projects/{project_id}", headers={"X-API-Key": "project-key"}).json()[
                "status"
            ]
            == "paused"
        )
        assert llm.call_count == 0


def test_project_update_deny_and_invalid_transition_do_not_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    with client:
        created = _propose(
            client,
            {"action": "create_project", "title": "Ban đầu", "goal": "Goal"},
        )
        _approve(client, created["pending_approval"], created["session_id"])
        project_id = client.get("/projects", headers={"X-API-Key": "project-key"}).json()["items"][
            0
        ]["id"]

        update = _propose(
            client,
            {
                "action": "update_project",
                "project_id": project_id,
                "title": "Không được lưu",
                "goal": "Goal mới",
                "description": "Denied",
            },
            created["session_id"],
        )
        rejected = client.post(
            f"/approvals/{update['pending_approval']['id']}/reject",
            headers={
                "X-API-Key": "project-key",
                "X-Session-ID": created["session_id"],
            },
        )
        assert rejected.status_code == 200
        assert "Dữ liệu không bị thay đổi" in rejected.json()["response"]
        assert (
            client.get(f"/projects/{project_id}", headers={"X-API-Key": "project-key"}).json()[
                "title"
            ]
            == "Ban đầu"
        )

        invalid = client.post(
            "/projects/actions",
            headers={
                "X-API-Key": "project-key",
                "X-Session-ID": created["session_id"],
            },
            json={
                "action": "change_project_status",
                "project_id": project_id,
                "target_status": "active",
            },
        )
        assert invalid.status_code == 409
    assert llm.call_count == 0


def test_project_data_class_change_requires_exact_approval_and_bumps_revision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    with client:
        created = _propose(
            client,
            {
                "action": "create_project",
                "title": "Mixed-scope project",
                "goal": "Classify per record",
            },
        )
        _approve(client, created["pending_approval"], created["session_id"])
        before = client.get("/projects/1", headers={"X-API-Key": "project-key"}).json()
        assert before["data_class"] == "local_only"

        changed = _propose(
            client,
            {
                "action": "change_project_data_class",
                "project_id": 1,
                "data_class": "personal",
            },
        )
        preview = changed["pending_approval"]["presentation"]
        assert preview["title"] == "Đổi phân loại Project"
        _approve(client, changed["pending_approval"], changed["session_id"])
        after = client.get("/projects/1", headers={"X-API-Key": "project-key"}).json()

    assert after["data_class"] == "personal"
    assert after["updated_at"] != before["updated_at"]
    assert llm.call_count == 0


def test_project_api_fails_closed_before_explicit_migration(tmp_path: Path) -> None:
    settings = _settings(tmp_path, llm_provider="disabled")
    with TestClient(create_app(settings)) as client:
        headers = {"X-API-Key": "project-key"}
        status = client.get("/projects/schema-status", headers=headers)
        assert status.status_code == 200
        assert status.json() == {
            "version": 0,
            "target_version": 2,
            "ready": False,
            "migration_required": True,
            "error_code": None,
        }
        assert client.get("/projects", headers=headers).status_code == 409
        assert (
            client.post(
                "/projects/actions",
                headers=headers,
                json={"action": "create_project", "title": "No", "goal": "No"},
            ).status_code
            == 409
        )
