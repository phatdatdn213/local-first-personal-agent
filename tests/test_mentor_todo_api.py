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
from src.memory.session import SessionMemory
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
        raise AssertionError("Mentor to Todo must not call the model")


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
        "goal": "Tạo một dự án nhỏ",
        "assumptions": [],
        "pace": {"weeks": 2, "sessions_per_week": 2, "minutes_per_session": 30},
        "stages": [
            {
                "stage_id": "p1",
                "title": "Nền tảng",
                "objective": "Hiểu cú pháp",
                "estimated_sessions": 2,
                "activities": ["Đọc cú pháp", "Viết chương trình nhỏ"],
                "deliverable": "Một script",
                "completion_criteria": ["Chạy được script"],
            }
        ],
        "first_session": {
            "objective": "Bắt đầu",
            "steps": ["Cài môi trường"],
            "deliverable": "Môi trường sẵn sàng",
        },
        "review_questions": [],
        "research_questions": [],
        "safety_notes": [],
    }


class MentorBridge:
    def __init__(self) -> None:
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
        self.get_count = 0

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        self.get_count += 1
        return self.execution

    async def close(self) -> None:
        pass


def settings(tmp_path: Path) -> Settings:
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
    current_settings = settings(tmp_path)
    store, profile_store = create_store(current_settings)
    llm = NeverCalledLLM()
    registry = ToolRegistry()
    registry.register(AddTodoTool(store))
    agent = Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=current_settings,
        execution_policy=ToolExecutionPolicy(current_settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    monkeypatch.setattr(api_module, "bootstrap", fake_bootstrap)
    monkeypatch.setattr(api_module, "create_store", lambda _: (store, profile_store))
    bridge = MentorBridge()
    return create_app(current_settings, orchestrator_cloud_bridge=bridge), store, llm, bridge


def test_proposal_requires_approval_then_uses_existing_todo_write_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, llm, bridge = build_app(tmp_path, monkeypatch)
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        proposed = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/mentor-todo-proposals",
            headers=headers,
            json={
                "selections": [
                    {
                        "stage_id": "p1",
                        "activity_index": 1,
                        "due_at": "2026-08-20T09:30",
                    }
                ]
            },
        )
        assert proposed.status_code == 200
        body = proposed.json()
        assert len(body["proposals"]) == 1
        assert len(body["pending_approvals"]) == 1
        assert store.list_todos() == []
        proposal = body["proposals"][0]
        approval = body["pending_approvals"][0]
        assert proposal["approval_id"] == approval["id"]
        assert proposal["title"] == "Viết chương trình nhỏ"
        assert proposal["due_at"] == "2026-08-20T09:30:00"
        assert proposal["source"] == {
            "execution_id": "a" * 32,
            "stage_id": "p1",
            "activity_index": 1,
        }
        assert approval["presentation"]["fields"][0] == {
            "label": "Tiêu đề",
            "value": proposal["title"],
        }

        approved = client.post(
            f"/approvals/{approval['id']}/approve",
            headers={
                **headers,
                "X-Session-ID": body["session_id"],
            },
            json={"always_allow": False},
        )
        assert approved.status_code == 200
        assert approved.json()["pending_approvals"] == []
        todos = store.list_todos()
        assert len(todos) == 1
        assert todos[0]["title"] == proposal["title"]
        assert todos[0]["description"] == proposal["description"]
        assert todos[0]["due_at"] == proposal["due_at"]

        duplicate = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/mentor-todo-proposals",
            headers=headers,
            json={"selections": [{"stage_id": "p1", "activity_index": 1}]},
        )
        assert duplicate.status_code == 409

    assert bridge.get_count == 2
    assert llm.call_count == 0


def test_deny_keeps_todo_store_unchanged_and_ineligible_result_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, store, llm, bridge = build_app(tmp_path, monkeypatch)
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        proposed = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/mentor-todo-proposals",
            headers=headers,
            json={"selections": [{"stage_id": "p1", "activity_index": 0}]},
        ).json()
        rejected = client.post(
            f"/approvals/{proposed['pending_approvals'][0]['id']}/reject",
            headers={**headers, "X-Session-ID": proposed["session_id"]},
        )
        assert rejected.status_code == 200
        assert store.list_todos() == []

        bridge.execution["execution_channel"] = "cloud"
        blocked = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/mentor-todo-proposals",
            headers=headers,
            json={"selections": [{"stage_id": "p1", "activity_index": 0}]},
        )
        assert blocked.status_code == 409

    assert llm.call_count == 0
