"""Durable scheduler approval receipts without database migration."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import stat
from typing import Any

import asyncio
import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import DataClassification, Message, SessionMode, ToolCall
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.memory.store import DataStore
from src.services.scheduler import SchedulerService
from src.tools.builtin.schedule_tools import ScheduleTaskTool
from src.tools.registry import ToolRegistry

APPROVAL_ID = "a" * 32
SENTINEL = "SECRET-CUSTOMER-SCHEDULE-PAYLOAD"


def _settings(tmp_path: Path, *, restore: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=True,
        scheduler_restore_pending=restore,
        approval_grants_path=tmp_path / "approval_grants.json",
    )


def _store(tmp_path: Path) -> DataStore:
    store = DataStore(tmp_path)
    store.initialize()
    return store


def test_receipt_is_payload_free_and_private(tmp_path: Path):
    settings = _settings(tmp_path)
    store = _store(tmp_path)
    scheduler = SchedulerService(store, settings)

    task_id = scheduler.add_and_schedule(
        title=SENTINEL,
        prompt=SENTINEL,
        run_at="2099-01-01T00:00:00+00:00",
        approval_id=APPROVAL_ID,
        approval_origin="interactive",
        session_mode=SessionMode.PUBLIC_RESEARCH,
        data_classification=DataClassification.PUBLIC,
    )

    receipt_path = settings.effective_scheduler_receipts_path
    receipt_text = receipt_path.read_text(encoding="utf-8")
    assert SENTINEL not in receipt_text
    assert APPROVAL_ID not in receipt_text
    assert json.loads(receipt_text)["version"] == 2
    assert stat.S_IMODE(receipt_path.stat().st_mode) == 0o600
    task = store.get_scheduled_task(task_id)
    assert task is not None
    assert scheduler._receipts.is_authorized(task)


@pytest.mark.asyncio
async def test_restore_blocks_legacy_task_without_receipt(tmp_path: Path):
    settings = _settings(tmp_path, restore=True)
    store = _store(tmp_path)
    task_id = store.insert_scheduled_task(
        title="legacy",
        prompt="legacy",
        run_at="2099-01-01T00:00:00+00:00",
    )
    scheduler = SchedulerService(store, settings)

    await scheduler.start()
    try:
        task = store.get_scheduled_task(task_id)
        assert task is not None
        assert task["status"] == "blocked"
        assert scheduler._scheduler.get_job(f"task-{task_id}") is None
    finally:
        await scheduler.stop()


@pytest.mark.asyncio
async def test_restore_blocks_pre_classification_v1_receipt(tmp_path: Path):
    settings = _settings(tmp_path, restore=True)
    store = _store(tmp_path)
    task_id = store.insert_scheduled_task(
        title="legacy approved",
        prompt="classification unknown",
        run_at="2099-01-01T00:00:00+00:00",
    )
    task = store.get_scheduled_task(task_id)
    assert task is not None
    key = b"k" * 32
    normalized = {
        "id": task.get("id"),
        "title": task.get("title"),
        "prompt": task.get("prompt"),
        "run_at": task.get("run_at"),
        "cron": task.get("cron"),
        "channel": task.get("channel"),
    }
    fingerprint = hmac.new(
        key,
        json.dumps(
            normalized,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    settings.effective_scheduler_receipts_path.write_text(
        json.dumps(
            {
                "version": 1,
                "key": key.hex(),
                "receipts": [
                    {
                        "task_id": task_id,
                        "fingerprint": fingerprint,
                        "approval_ref": "a" * 16,
                        "approved_at": "2026-01-01T00:00:00+00:00",
                        "origin": "interactive",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    scheduler = SchedulerService(store, settings)

    await scheduler.start()
    try:
        restored = store.get_scheduled_task(task_id)
        assert restored is not None
        assert restored["status"] == "blocked"
        assert scheduler._scheduler.get_job(f"task-{task_id}") is None
    finally:
        await scheduler.stop()


@pytest.mark.asyncio
async def test_task_tampering_invalidates_receipt_before_side_effect(tmp_path: Path):
    settings = _settings(tmp_path)
    store = _store(tmp_path)
    scheduler = SchedulerService(store, settings)
    task_id = scheduler.add_and_schedule(
        title="safe",
        prompt="original",
        run_at="2099-01-01T00:00:00+00:00",
        approval_id=APPROVAL_ID,
        approval_origin="interactive",
        session_mode=SessionMode.PUBLIC_RESEARCH,
        data_classification=DataClassification.PUBLIC,
    )
    with store.connect() as conn:
        conn.execute(
            "UPDATE scheduled_tasks SET prompt = ? WHERE id = ?",
            (SENTINEL, task_id),
        )
    notifications = 0

    async def notify(title: str, message: str) -> None:
        nonlocal notifications
        notifications += 1

    scheduler.set_notifier(notify)
    await scheduler._execute_task(task_id)

    task = store.get_scheduled_task(task_id)
    assert task is not None
    assert task["status"] == "blocked"
    assert notifications == 0


@pytest.mark.asyncio
async def test_scheduler_execution_has_finite_timeout(tmp_path: Path):
    settings = _settings(tmp_path)
    settings.scheduler_execution_timeout_seconds = 0.01
    store = _store(tmp_path)
    scheduler = SchedulerService(store, settings)
    task_id = scheduler.add_and_schedule(
        title="timeout",
        prompt="payload",
        run_at="2099-01-01T00:00:00+00:00",
        approval_id=APPROVAL_ID,
        approval_origin="interactive",
        session_mode=SessionMode.PUBLIC_RESEARCH,
        data_classification=DataClassification.PUBLIC,
    )

    async def never_delivers(title: str, message: str) -> None:
        await asyncio.Event().wait()

    scheduler.set_notifier(never_delivers)
    await scheduler._execute_task(task_id)

    task = store.get_scheduled_task(task_id)
    assert task is not None
    assert task["status"] == "failed"


@pytest.mark.asyncio
async def test_schedule_tool_cannot_bypass_agent_approval(tmp_path: Path):
    settings = _settings(tmp_path)
    store = _store(tmp_path)
    scheduler = SchedulerService(store, settings)
    tool = ScheduleTaskTool(scheduler)

    result = await tool.execute(
        title="unsafe direct call",
        prompt="payload",
        run_at="2099-01-01T00:00:00+00:00",
    )

    assert not result.success
    assert store.list_scheduled_tasks(status=None) == []


class FakeContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


class ScheduleLLM(LLMProvider):
    def __init__(self) -> None:
        self.responses: list[tuple[str | None, list[ToolCall]]] = [
            (
                None,
                [
                    ToolCall(
                        id="schedule-call",
                        name="schedule_task",
                        arguments={
                            "title": "approved",
                            "prompt": SENTINEL,
                            "run_at": "2099-01-01T00:00:00+00:00",
                        },
                    )
                ],
            ),
            ("scheduled", []),
        ]

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        return self.responses.pop(0)


@pytest.mark.asyncio
async def test_agent_approval_creates_durable_schedule_receipt(tmp_path: Path):
    settings = _settings(tmp_path)
    store = _store(tmp_path)
    scheduler = SchedulerService(store, settings)
    registry = ToolRegistry()
    registry.register(ScheduleTaskTool(scheduler))
    agent = Agent(
        llm=ScheduleLLM(),
        tools=registry,
        memory=SessionMemory(),
        context=FakeContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    pending = await agent.run(
        "schedule",
        session_mode=SessionMode.PUBLIC_RESEARCH,
    )
    assert "Cần phê duyệt" in pending
    assert store.list_scheduled_tasks(status=None) == []
    action_id = agent.pending_approvals[0]["id"]

    response = await agent.approve(action_id)

    assert response == "scheduled"
    tasks = store.list_scheduled_tasks(status="pending")
    assert len(tasks) == 1
    assert scheduler._receipts.is_authorized(tasks[0])
    assert SENTINEL not in settings.effective_scheduler_receipts_path.read_text(encoding="utf-8")
