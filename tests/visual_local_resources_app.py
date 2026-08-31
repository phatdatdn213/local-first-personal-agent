"""Synthetic-only app factory for Phase 12.4C browser qualification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import JSONResponse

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
from src.memory.inbox_migrations import inspect_inbox_schema, migrate_inbox_v1
from src.memory.profile import ProfileStore, UserProfile
from src.memory.project_migrations import inspect_project_schema, migrate_projects_v1
from src.memory.session import SessionMemory
from src.memory.store import DataStore
from src.services.notes import NotesService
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
        raise AssertionError("Phase 12.4C visual qualification must not call a model.")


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
            "message": "Synthetic resource fixture không dùng specialist.",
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


def _ensure_optional_schemas(store: DataStore) -> None:
    if not inspect_project_schema(store.db_path).ready:
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="c" * 32,
        )
    if not inspect_activity_schema(store.db_path).ready:
        migrate_activity_history_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="d" * 32,
        )
    if not inspect_inbox_schema(store.db_path).ready:
        migrate_inbox_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="e" * 32,
        )


def _seed_local_resources(settings: Settings, store: DataStore) -> None:
    if store.get_all_memories():
        return

    local_zone = ZoneInfo("Asia/Ho_Chi_Minh")
    now = datetime.now(local_zone)
    event_start = now + timedelta(hours=2)
    event_end = event_start + timedelta(minutes=45)
    event_id = store.insert_calendar_event(
        "Lịch synthetic Phase 12.4C",
        event_start.isoformat(),
        event_end.isoformat(),
        description="Chỉ dùng để kiểm tra UI local.",
        location="Phòng local",
    )
    store.insert_scheduled_task(
        "Nhắc synthetic local",
        "Không thực thi trong visual qualification.",
        run_at=(now + timedelta(days=1)).isoformat(),
    )
    store.insert_memory(
        "Ký ức synthetic chỉ tồn tại trong thư mục tạm.",
        category="visual_test",
    )
    NotesService(store, settings.notes_dir).create(
        "Ghi chú synthetic Phase 12.4C",
        "Nội dung synthetic; không phải dữ liệu người dùng.",
        ["synthetic", "phase-12-4c"],
    )
    ProfileStore(store).save(
        UserProfile(
            name="Operator Synthetic",
            timezone="Asia/Ho_Chi_Minh",
            language="vi",
            preferences={"mode": "local-first"},
        )
    )
    store.insert_morning_briefing_if_absent(
        local_date=now.date().isoformat(),
        timezone_name="Asia/Ho_Chi_Minh",
        events=[
            {
                "id": event_id,
                "title": "Lịch synthetic Phase 12.4C",
                "start_at": event_start.isoformat(),
                "end_at": event_end.isoformat(),
                "location": "Phòng local",
                "source": "local",
            }
        ],
        event_count=1,
        upcoming_count=1,
        first_upcoming_at=event_start.isoformat(),
        created_at=now.astimezone(timezone.utc).isoformat(),
    )


def create_visual_app():
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="never-called",
    )
    store = DataStore(settings.data_dir)
    store.initialize()
    _ensure_optional_schemas(store)
    _seed_local_resources(settings, store)

    llm = NeverCalledLLM()
    agent = Agent(
        llm=llm,
        tools=ToolRegistry(),
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    api_module.bootstrap = fake_bootstrap
    app = create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticUnavailableBridge(),  # type: ignore[arg-type]
    )
    morning_request_count = 0

    @app.middleware("http")
    async def fail_second_morning_briefing(
        request: Request,
        call_next: Any,
    ):
        nonlocal morning_request_count
        if request.url.path == "/morning-briefings":
            morning_request_count += 1
            if morning_request_count == 2:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "synthetic_optional_refresh_failure"},
                )
        return await call_next(request)

    app.state.visual_llm = llm
    return app
