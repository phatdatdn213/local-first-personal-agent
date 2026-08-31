"""End-to-end Agent tests for model-free exact local write staging."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import Message, ToolCall
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.services.calendar import CalendarService
from src.tools.builtin.calendar_tools import CreateCalendarEventTool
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
        raise AssertionError("Exact local write staging must not call the model.")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="never-called",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
    )


def _agent(
    settings: Settings,
    registry: ToolRegistry,
    llm: NeverCalledLLM,
) -> Agent:
    return Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )


@pytest.mark.asyncio
async def test_add_todo_stages_and_finalizes_without_model(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store, _ = create_store(settings)
    registry = ToolRegistry()
    registry.register(AddTodoTool(store))
    llm = NeverCalledLLM()
    agent = _agent(settings, registry, llm)

    staged = await agent.run_result("Thêm todo Mua sữa")

    assert staged.finished is False
    assert len(staged.pending_approvals) == 1
    assert store.list_todos() == []
    assert llm.call_count == 0
    action_id = staged.pending_approvals[0]["id"]

    approved = await agent.approve_result(action_id)

    assert approved.finished is True
    assert approved.response == "Đã thêm việc #1: Mua sữa"
    assert [item["title"] for item in store.list_todos()] == ["Mua sữa"]
    assert llm.call_count == 0


@pytest.mark.asyncio
async def test_local_calendar_stages_with_google_off_and_finalizes_without_model(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store, _ = create_store(settings)
    registry = ToolRegistry()
    registry.register(CreateCalendarEventTool(CalendarService(store, settings)))
    llm = NeverCalledLLM()
    agent = _agent(settings, registry, llm)
    command = 'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'

    staged = await agent.run_result(command)

    assert staged.finished is False
    assert len(staged.pending_approvals) == 1
    assert store.list_calendar_events() == []
    assert llm.call_count == 0
    pending = agent.pending_approvals[0]
    assert pending["arguments"] == {
        "title": "Họp tuần",
        "start_at": "2026-08-07T09:00:00+07:00",
        "sync_google": False,
    }

    approved = await agent.approve_result(staged.pending_approvals[0]["id"])

    events = store.list_calendar_events()
    assert approved.finished is True
    assert approved.response == "Đã tạo sự kiện #1: Họp tuần"
    assert len(events) == 1
    assert events[0]["title"] == "Họp tuần"
    assert events[0]["source"] == "local"
    assert llm.call_count == 0


@pytest.mark.asyncio
async def test_rejecting_exact_local_calendar_never_writes_or_calls_model(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store, _ = create_store(settings)
    registry = ToolRegistry()
    registry.register(CreateCalendarEventTool(CalendarService(store, settings)))
    llm = NeverCalledLLM()
    agent = _agent(settings, registry, llm)
    staged = await agent.run_result(
        'Tạo sự kiện "Không lưu" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'
    )

    rejected = await agent.reject_result(staged.pending_approvals[0]["id"])

    assert rejected.response == ("Đã từ chối tạo sự kiện; không có thay đổi nào được thực hiện.")
    assert store.list_calendar_events() == []
    assert llm.call_count == 0
