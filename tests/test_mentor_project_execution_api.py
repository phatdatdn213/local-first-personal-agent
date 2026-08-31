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
from src.services.projects import ProjectService, ProjectStatus
from src.tools.builtin.project_tools import (
    CreateProjectMilestoneTool,
    LinkTodoToProjectTool,
)
from src.tools.builtin.todo_tools import AddTodoTool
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
        raise AssertionError("Phase 11 must not call a model")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


def mentor_result() -> dict[str, Any]:
    return {
        "schema_version": "learning_plan_result.v1",
        "title": "Lộ trình Python",
        "goal": "Tạo dự án nhỏ",
        "assumptions": [],
        "pace": {"weeks": 2, "sessions_per_week": 2, "minutes_per_session": 30},
        "stages": [
            {
                "stage_id": "p1",
                "title": "Nền tảng",
                "objective": "Hiểu cú pháp",
                "estimated_sessions": 2,
                "activities": ["Viết chương trình nhỏ"],
                "deliverable": "Một script",
                "completion_criteria": ["Chạy được script"],
            }
        ],
        "first_session": {
            "objective": "Bắt đầu",
            "steps": ["Đọc cú pháp"],
            "deliverable": "Ghi chú",
        },
        "review_questions": [],
        "research_questions": [],
        "safety_notes": [],
    }


class MentorBridge:
    def __init__(self) -> None:
        self.get_count = 0
        self.execution = {
            "execution_id": "a" * 32,
            "execution_mode": "api",
            "execution_channel": "local",
            "state": "completed",
            "workflow": "learning_plan",
            "requested_action": "draft",
            "step_id": "s1",
            "completed_steps": 1,
            "total_steps": 1,
            "prompt": None,
            "result": mentor_result(),
            "failure_reason": None,
        }

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        self.get_count += 1
        return self.execution

    async def close(self) -> None:
        pass


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="never-called",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key="dashboard-key",
        api_auth_required=True,
    )


def build_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    settings = _settings(tmp_path)
    store, profile_store = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="a" * 32,
    )
    project_service = ProjectService(store)
    project_id = project_service.create(title="Project Python", goal="Học Python")
    llm = NeverCalledLLM()
    registry = ToolRegistry()
    for tool in (
        AddTodoTool(store),
        CreateProjectMilestoneTool(project_service),
        LinkTodoToProjectTool(project_service),
    ):
        registry.register(tool)
    agent = Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    monkeypatch.setattr(api_module, "bootstrap", fake_bootstrap)
    monkeypatch.setattr(api_module, "create_store", lambda _: (store, profile_store))
    bridge = MentorBridge()
    app = create_app(settings, orchestrator_cloud_bridge=bridge)
    return app, store, project_id, llm, bridge


def _counts(store: Any, project_id: int) -> tuple[int, int, int]:
    project = ProjectService(store).get(project_id)
    assert project is not None
    return len(project["milestones"]), len(store.list_todos(status="all")), len(project["todos"])


def _decision(
    client: TestClient,
    proposal: dict[str, Any],
    *,
    approve: bool,
) -> None:
    approval = proposal["pending_approval"]
    endpoint = "approve" if approve else "reject"
    response = client.post(
        f"/approvals/{approval['id']}/{endpoint}",
        headers={
            "X-API-Key": "dashboard-key",
            "X-Session-ID": proposal["session_id"],
        },
        json={"always_allow": False} if approve else None,
    )
    assert response.status_code == 200


def test_phase11_requires_separate_approvals_and_resumes_without_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, project_id, llm, bridge = build_app(tmp_path, monkeypatch)
    headers = {"X-API-Key": "dashboard-key"}
    base = f"/orchestrator/cloud/handoffs/{'a' * 32}"
    workflow_url = f"{base}/mentor-project-execution?project_id={project_id}"

    with TestClient(app) as client:
        workflow = client.get(workflow_url, headers=headers)
        assert workflow.status_code == 200
        body = workflow.json()
        assert set(body["stages"][0]["activities"][0]) == {
            "activity_index",
            "title",
            "source_identity",
            "todo_state",
            "relation_state",
        }
        assert _counts(store, project_id) == (0, 0, 0)

        milestone_payload = {
            "action": "create_project_milestone",
            "project_id": project_id,
            "stage_id": "p1",
            "sequence": 7,
            "due_at": "2026-09-30T23:59:00+07:00",
        }
        staged = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=milestone_payload,
        ).json()
        assert staged["status"] == "approval_required"
        fields = {
            item["label"]: item["value"]
            for item in staged["pending_approval"]["presentation"]["fields"]
        }
        assert fields["Thứ tự"] == "Số 7"
        assert fields["Hạn"] == "30/09/2026 lúc 23:59 (UTC+07:00)"
        assert fields["Tiêu đề"].startswith("Nền tảng · mentor_project_stage.v1.")
        assert _counts(store, project_id) == (0, 0, 0)
        _decision(client, staged, approve=False)
        assert _counts(store, project_id) == (0, 0, 0)

        staged = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=milestone_payload,
        ).json()
        assert _counts(store, project_id) == (0, 0, 0)
        _decision(client, staged, approve=True)
        assert _counts(store, project_id) == (1, 0, 0)
        detail = ProjectService(store).get(project_id)
        assert detail is not None
        assert detail["milestones"][0]["sequence"] == 7
        assert detail["milestones"][0]["due_at"] == "2026-09-30T23:59:00+07:00"
        duplicate = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=milestone_payload,
        ).json()
        assert duplicate == {
            "status": "already_imported",
            "session_id": None,
            "pending_approval": None,
        }

        todo_payload = {"selections": [{"stage_id": "p1", "activity_index": 0}]}
        todo_staged = client.post(
            f"{base}/mentor-todo-proposals",
            headers=headers,
            json=todo_payload,
        ).json()
        assert _counts(store, project_id) == (1, 0, 0)
        _decision(
            client,
            {
                "session_id": todo_staged["session_id"],
                "pending_approval": todo_staged["pending_approvals"][0],
            },
            approve=False,
        )
        assert _counts(store, project_id) == (1, 0, 0)
        todo_staged = client.post(
            f"{base}/mentor-todo-proposals",
            headers=headers,
            json=todo_payload,
        ).json()
        assert _counts(store, project_id) == (1, 0, 0)
        _decision(
            client,
            {
                "session_id": todo_staged["session_id"],
                "pending_approval": todo_staged["pending_approvals"][0],
            },
            approve=True,
        )
        assert _counts(store, project_id) == (1, 1, 0)

        refreshed = client.get(workflow_url, headers=headers).json()
        activity = refreshed["stages"][0]["activities"][0]
        assert activity["todo_state"] == "already_imported"
        assert activity["relation_state"] == "ready"

        relation_payload = {
            "action": "link_todo_to_project",
            "project_id": project_id,
            "stage_id": "p1",
            "activity_index": 0,
        }
        relation_staged = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=relation_payload,
        ).json()
        assert _counts(store, project_id) == (1, 1, 0)
        _decision(client, relation_staged, approve=False)
        assert _counts(store, project_id) == (1, 1, 0)
        relation_staged = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=relation_payload,
        ).json()
        assert _counts(store, project_id) == (1, 1, 0)
        _decision(client, relation_staged, approve=True)
        assert _counts(store, project_id) == (1, 1, 1)
        duplicate = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=relation_payload,
        ).json()
        assert duplicate == {
            "status": "already_linked",
            "session_id": None,
            "pending_approval": None,
        }

    assert llm.call_count == 0
    assert bridge.get_count >= 8


def test_phase11_rejects_inactive_project_and_unknown_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, project_id, llm, _ = build_app(tmp_path, monkeypatch)
    headers = {"X-API-Key": "dashboard-key"}
    base = f"/orchestrator/cloud/handoffs/{'a' * 32}"
    with TestClient(app) as client:
        ready = client.get(
            f"{base}/mentor-project-execution?project_id={project_id}",
            headers=headers,
        )
        assert ready.status_code == 200
        assert ProjectService(store).change_status(
            project_id,
            target=ProjectStatus.COMPLETED,
        )
        blocked = client.get(
            f"{base}/mentor-project-execution?project_id={project_id}",
            headers=headers,
        )
        assert blocked.status_code == 409
        stale_project = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json={
                "action": "create_project_milestone",
                "project_id": project_id,
                "stage_id": "p1",
                "sequence": 1,
            },
        )
        assert stale_project.status_code == 409
        malformed = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json={
                "action": "create_project_milestone",
                "project_id": project_id,
                "stage_id": "p1",
                "sequence": 1,
                "todo_id": 999,
            },
        )
        assert malformed.status_code == 422
    assert llm.call_count == 0


@pytest.mark.parametrize("sequence", [0, 10_001, True, "1"])
def test_phase11_rejects_non_strict_sequence_before_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sequence: object,
) -> None:
    app, store, project_id, llm, _ = build_app(tmp_path, monkeypatch)
    base = f"/orchestrator/cloud/handoffs/{'a' * 32}"
    with TestClient(app) as client:
        response = client.post(
            f"{base}/mentor-project-execution/actions",
            headers={"X-API-Key": "dashboard-key"},
            json={
                "action": "create_project_milestone",
                "project_id": project_id,
                "stage_id": "p1",
                "sequence": sequence,
            },
        )
    assert response.status_code == 422
    assert _counts(store, project_id) == (0, 0, 0)
    assert llm.call_count == 0


def test_phase11_rejects_due_date_and_occupied_sequence_without_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, project_id, llm, _ = build_app(tmp_path, monkeypatch)
    projects = ProjectService(store)
    assert (
        projects.create_milestone(
            project_id,
            title="Milestone đã chiếm sequence",
            sequence=5,
        )
        is not None
    )
    headers = {"X-API-Key": "dashboard-key"}
    base = f"/orchestrator/cloud/handoffs/{'a' * 32}"
    with TestClient(app) as client:
        malformed_due = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json={
                "action": "create_project_milestone",
                "project_id": project_id,
                "stage_id": "p1",
                "sequence": 6,
                "due_at": "not-a-date",
            },
        )
        conflict = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json={
                "action": "create_project_milestone",
                "project_id": project_id,
                "stage_id": "p1",
                "sequence": 5,
            },
        )

    assert malformed_due.status_code == 409
    assert "không hợp lệ" in malformed_due.json()["detail"]
    assert conflict.status_code == 409
    assert conflict.json()["detail"] == (
        "Sequence milestone đã được dùng. Hãy chọn sequence khác rồi tạo preview lại."
    )
    assert _counts(store, project_id) == (1, 0, 0)
    assert llm.call_count == 0


def test_phase11_pending_and_stale_sequence_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, project_id, llm, _ = build_app(tmp_path, monkeypatch)
    headers = {"X-API-Key": "dashboard-key"}
    base = f"/orchestrator/cloud/handoffs/{'a' * 32}"
    action_url = f"{base}/mentor-project-execution/actions"
    payload = {
        "action": "create_project_milestone",
        "project_id": project_id,
        "stage_id": "p1",
        "sequence": 9,
        "due_at": "2026-10-01T08:00:00+07:00",
    }

    with TestClient(app) as client:
        staged = client.post(action_url, headers=headers, json=payload).json()
        pending_conflict = client.post(
            action_url,
            headers={
                **headers,
                "X-Session-ID": staged["session_id"],
            },
            json={**payload, "sequence": 10},
        )
        assert pending_conflict.status_code == 409
        assert "đang chờ" in pending_conflict.json()["detail"]
        assert _counts(store, project_id) == (0, 0, 0)

        assert (
            ProjectService(store).create_milestone(
                project_id,
                title="Milestone chen giữa preview và approve",
                sequence=9,
            )
            is not None
        )
        approval = staged["pending_approval"]
        approved = client.post(
            f"/approvals/{approval['id']}/approve",
            headers={
                **headers,
                "X-Session-ID": staged["session_id"],
            },
            json={"always_allow": False},
        )

    assert approved.status_code == 200
    assert "Không thể thêm milestone" in approved.json()["response"]
    assert _counts(store, project_id) == (1, 0, 0)
    assert llm.call_count == 0


def test_phase11_stale_stage_import_after_preview_is_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, project_id, llm, _ = build_app(tmp_path, monkeypatch)
    headers = {"X-API-Key": "dashboard-key"}
    base = f"/orchestrator/cloud/handoffs/{'a' * 32}"
    payload = {
        "action": "create_project_milestone",
        "project_id": project_id,
        "stage_id": "p1",
        "sequence": 9,
    }

    with TestClient(app) as client:
        staged = client.post(
            f"{base}/mentor-project-execution/actions",
            headers=headers,
            json=payload,
        ).json()
        fields = {
            item["label"]: item["value"]
            for item in staged["pending_approval"]["presentation"]["fields"]
        }
        assert (
            ProjectService(store).create_milestone(
                project_id,
                title=fields["Tiêu đề"],
                sequence=10,
            )
            is not None
        )
        approval = staged["pending_approval"]
        approved = client.post(
            f"/approvals/{approval['id']}/approve",
            headers={
                **headers,
                "X-Session-ID": staged["session_id"],
            },
            json={"always_allow": False},
        )
        refreshed = client.get(
            f"{base}/mentor-project-execution?project_id={project_id}",
            headers=headers,
        )

    assert approved.status_code == 200
    assert "Không thể thêm milestone" in approved.json()["response"]
    assert _counts(store, project_id) == (1, 0, 0)
    assert refreshed.json()["stages"][0]["milestone"]["state"] == "already_imported"
    assert llm.call_count == 0
