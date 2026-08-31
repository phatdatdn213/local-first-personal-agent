"""Synthetic-only app factory for Phase 8 browser qualification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import Message, ToolCall
from src.interfaces import api as api_module
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.activity_migrations import (
    inspect_activity_schema,
    migrate_activity_history_v1,
)
from src.memory.project_migrations import inspect_project_schema, migrate_projects_v1
from src.memory.session import SessionMemory
from src.memory.store import DataStore
from src.services.activity_history import ActivityHistoryService
from src.services.projects import MilestoneStatus, ProjectService
from src.tools.builtin.activity_tools import (
    RecordFocusSessionTool,
    SetDailyFocusTargetTool,
)
from src.tools.builtin.project_tools import (
    ChangeProjectMilestoneStatusTool,
    ChangeProjectStatusTool,
    CreateProjectMilestoneTool,
    CreateProjectTool,
    LinkTodoToProjectTool,
    UpdateProjectTool,
)
from src.tools.registry import ToolRegistry


class NeverCalledLLM(LLMProvider):
    def __init__(self) -> None:
        self.call_count = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        self.call_count += 1
        raise AssertionError("Phase 12.4B visual actions must not call a model.")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "synthetic"


class SyntheticUnavailableBridge:
    async def status(self) -> dict[str, Any]:
        return {
            "available": False,
            "manual_available": False,
            "local_available": False,
            "local_workflows": [],
            "api_available": False,
            "message": "Synthetic Activity fixture không dùng specialist.",
        }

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
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="never-called",
    )
    store = DataStore(settings.data_dir)
    store.initialize()
    if not inspect_project_schema(store.db_path).ready:
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="c" * 32,
        )

    if not store.list_todos(status="all"):
        legacy_completed_id = store.insert_todo("Todo legacy thiếu completed_at")
        store.complete_todo(legacy_completed_id)

    if not inspect_activity_schema(store.db_path).ready:
        migrate_activity_history_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="d" * 32,
        )

    project_service = ProjectService(store)
    activity_service = ActivityHistoryService(store)
    if len(store.list_todos(status="all")) == 1:
        # Chromium on this qualification machine reports the equivalent IANA
        # alias ``Asia/Saigon``; use the browser-visible identity end to end.
        timezone_name = "Asia/Saigon"
        local_zone = ZoneInfo(timezone_name)
        now = datetime.now(local_zone)
        completed_id = store.insert_todo("Hoàn tất prototype Activity History")
        store.complete_todo(completed_id)
        overdue_id = store.insert_todo(
            "Việc cần xử lý từ hôm qua",
            due_at=(now.date() - timedelta(days=1)).isoformat(),
        )

        project_id = project_service.create(
            title="Nâng cấp Trợ lý local-first",
            goal="Có dữ liệu tiến độ đáng tin cậy",
            description="Fixture synthetic cho visual qualification Phase 8.",
        )
        milestone_id = project_service.create_milestone(
            project_id,
            title="Activity History backend",
            sequence=1,
        )
        assert milestone_id is not None
        assert project_service.link_todo(project_id, completed_id, milestone_id)
        assert project_service.link_todo(project_id, overdue_id)
        assert project_service.change_milestone_status(
            project_id,
            milestone_id,
            MilestoneStatus.COMPLETED,
        )

        ended_at = now.astimezone(timezone.utc)
        started_at = ended_at - timedelta(minutes=30)
        assert activity_service.record_focus(
            session_id="visual-phase8-completed",
            local_date=now.date().isoformat(),
            timezone_name=timezone_name,
            todo_id=completed_id,
            project_id=project_id,
            started_at=started_at.isoformat(),
            ended_at=ended_at.isoformat(),
            duration_seconds=1_500,
            end_status="completed",
            reflection="Giữ số liệu deterministic; không để model sửa số.",
        )
        assert activity_service.record_focus(
            session_id="visual-phase8-abandoned",
            local_date=now.date().isoformat(),
            timezone_name=timezone_name,
            todo_id=overdue_id,
            started_at=(ended_at - timedelta(minutes=10)).isoformat(),
            ended_at=ended_at.isoformat(),
            duration_seconds=420,
            end_status="abandoned",
            reflection="Dừng phiên vì đổi ưu tiên.",
        )
        assert activity_service.set_daily_target(
            local_date=now.date().isoformat(),
            timezone_name=timezone_name,
            target_sessions=2,
        )

    registry = ToolRegistry()
    for tool in (
        CreateProjectTool(project_service),
        UpdateProjectTool(project_service),
        ChangeProjectStatusTool(project_service),
        CreateProjectMilestoneTool(project_service),
        ChangeProjectMilestoneStatusTool(project_service),
        LinkTodoToProjectTool(project_service),
        RecordFocusSessionTool(activity_service),
        SetDailyFocusTargetTool(activity_service),
    ):
        registry.register(tool)
    agent = Agent(
        llm=NeverCalledLLM(),
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    api_module.bootstrap = fake_bootstrap
    return create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticUnavailableBridge(),
    )
