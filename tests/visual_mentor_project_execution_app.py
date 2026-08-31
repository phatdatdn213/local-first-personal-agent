"""Synthetic-only app factory for Phase 11 browser qualification."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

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
    CreateProjectMilestoneTool,
    LinkTodoToProjectTool,
)
from src.tools.builtin.todo_tools import AddTodoTool
from src.tools.registry import ToolRegistry, create_store


class NeverCalledLLM(LLMProvider):
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        raise AssertionError("Phase 11 visual qualification must not call a model.")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "synthetic"


def _learning_plan() -> dict[str, Any]:
    return {
        "schema_version": "learning_plan_result.v1",
        "title": "Lộ trình Python Phase 11",
        "goal": "Hoàn thành một chương trình local nhỏ",
        "assumptions": ["Dữ liệu hoàn toàn synthetic"],
        "pace": {"weeks": 2, "sessions_per_week": 2, "minutes_per_session": 30},
        "stages": [
            {
                "stage_id": "p1",
                "title": "Nền tảng synthetic",
                "objective": "Hiểu cấu trúc chương trình",
                "estimated_sessions": 2,
                "activities": ["Viết chương trình hello synthetic"],
                "deliverable": "Một script synthetic",
                "completion_criteria": ["Script chạy với input synthetic"],
            }
        ],
        "first_session": {
            "objective": "Viết chương trình đầu tiên",
            "steps": ["Dùng input synthetic"],
            "deliverable": "Một output synthetic",
        },
        "review_questions": [],
        "research_questions": [],
        "safety_notes": ["Không dùng dữ liệu người dùng thật"],
    }


class SyntheticMentorBridge:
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
            "result": _learning_plan(),
            "failure_reason": None,
        }

    async def status(self) -> dict[str, Any]:
        return {
            "available": True,
            "manual_available": False,
            "local_available": True,
            "local_workflows": ["learning_plan"],
            "api_available": False,
            "message": "Synthetic Phase 11 fixture sẵn sàng.",
        }

    async def execute_local(self, **values: Any) -> dict[str, Any]:
        if values.get("workflow") != "learning_plan":
            raise RuntimeError("visual_workflow_denied")
        return dict(self.execution)

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        if execution_id != self.execution["execution_id"]:
            raise RuntimeError("visual_execution_not_found")
        return dict(self.execution)

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        return {
            "schema_version": "specialist_lifecycle_page.v1",
            "items": [],
            "state_filter": values.get("state"),
            "limit": values["limit"],
            "offset": values["offset"],
            "next_offset": None,
        }

    async def close(self) -> None:
        pass


def create_visual_app():
    root = Path(os.environ["PHASE11_VISUAL_ROOT"])
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="never-called",
        data_dir=root / "data",
        notes_dir=root / "notes",
        approval_grants_path=root / "approvals.json",
        scheduler_receipts_path=root / "scheduler.json",
        scheduler_enabled=False,
        api_key="phase11-visual-key",
        api_auth_required=True,
    )
    store, profile_store = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="b" * 32,
    )
    projects = ProjectService(store)
    projects.create(
        title="Project synthetic Phase 11",
        goal="Chứng minh approval từng bước",
    )
    registry = ToolRegistry()
    for tool in (
        AddTodoTool(store),
        CreateProjectMilestoneTool(projects),
        LinkTodoToProjectTool(projects),
    ):
        registry.register(tool)
    agent = Agent(
        llm=NeverCalledLLM(),
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    api_module.bootstrap = fake_bootstrap
    api_module.create_store = lambda _: (store, profile_store)
    return create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticMentorBridge(),
    )
