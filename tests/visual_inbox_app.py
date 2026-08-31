"""Synthetic-only app factory for Phase 10 browser qualification."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import Message, ToolCall
from src.interfaces import api as api_module
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.inbox_migrations import inspect_inbox_schema, migrate_inbox_v1
from src.memory.project_migrations import inspect_project_schema, migrate_projects_v1
from src.memory.store import DataStore
from src.memory.session import SessionMemory
from src.services.inbox import InboxService
from src.services.notes import NotesService
from src.services.projects import ProjectService
from src.tools.builtin.inbox_tools import (
    ArchiveInboxItemTool,
    CaptureInboxItemTool,
    ConvertInboxToNoteTool,
    ConvertInboxToTodoTool,
    LinkInboxToProjectTool,
    ReviewInboxItemTool,
)
from src.tools.registry import ToolRegistry


class NeverCalledLLM(LLMProvider):
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        raise AssertionError("Phase 10 visual actions must not call a model.")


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
            "message": "Synthetic Inbox fixture không dùng specialist.",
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
    settings = Settings(_env_file=None, llm_provider="ollama", llm_model="never-called")
    store = DataStore(settings.data_dir)
    store.initialize()
    if not inspect_project_schema(store.db_path).ready:
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="c" * 32,
        )
    if not inspect_inbox_schema(store.db_path).ready:
        migrate_inbox_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="d" * 32,
        )
    inbox = InboxService(store, NotesService(store, settings.notes_dir))
    if not inbox.list(limit=1)["items"]:
        ProjectService(store).create(
            title="Project synthetic Local Inbox",
            goal="Kiểm tra relation preview",
        )
        inbox.capture(
            input_type="voice_transcript",
            content="Cần làm bản tổng hợp synthetic vào chiều mai.",
        )
        reviewed = inbox.capture(
            input_type="text",
            content="Ghi chú ý tưởng local-first; nội dung này chỉ là dữ liệu.",
        )
        inbox.review(reviewed, content="Ghi chú ý tưởng local-first; nội dung này chỉ là dữ liệu.")
    registry = ToolRegistry()
    for tool in (
        CaptureInboxItemTool(inbox),
        ReviewInboxItemTool(inbox),
        ArchiveInboxItemTool(inbox),
        ConvertInboxToTodoTool(inbox),
        ConvertInboxToNoteTool(inbox),
        LinkInboxToProjectTool(inbox),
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
        orchestrator_cloud_bridge=SyntheticUnavailableBridge(),  # type: ignore[arg-type]
        inbox_service=inbox,
    )
