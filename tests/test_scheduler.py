"""Tests for scheduler service."""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from src.config.settings import Settings
from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.todo_request import MAX_SQLITE_ROWID
from src.core.types import DataClassification, SessionMode
from src.memory.store import DataStore
from src.services.scheduler import SchedulerService, _parse_daily_cron
from src.tools.builtin.schedule_tools import (
    CancelScheduledTaskTool,
    DeleteScheduledTaskTool,
)


def test_parse_daily_cron():
    assert _parse_daily_cron("09:00") == "0 9 * * *"
    assert _parse_daily_cron("14:30") == "30 14 * * *"
    with pytest.raises(ValueError):
        _parse_daily_cron("25:00")
    with pytest.raises(ValueError):
        _parse_daily_cron("invalid")


@pytest.mark.asyncio
async def test_schedule_one_shot():
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            _env_file=None,
            data_dir=Path(tmp),
            scheduler_enabled=True,
        )
        store = DataStore(settings.data_dir)
        store.initialize()
        scheduler = SchedulerService(store, settings)

        executed: list[str] = []

        async def handler(task: dict) -> str:
            executed.append(task["title"])
            return task["prompt"]

        async def notify(title: str, msg: str) -> None:
            executed.append(f"notify:{title}")

        scheduler.set_handler(handler)
        scheduler.set_notifier(notify)

        tz = ZoneInfo(settings.scheduler_timezone)
        run_at = (datetime.now(tz) + timedelta(seconds=2)).isoformat()
        task_id = scheduler.add_and_schedule(
            title="Test reminder",
            prompt="Hello",
            run_at=run_at,
            approval_id="a" * 32,
            approval_origin="interactive",
            session_mode=SessionMode.PUBLIC_RESEARCH,
            data_classification=DataClassification.PUBLIC,
        )
        assert task_id == 1

        await scheduler.start()
        import asyncio

        await asyncio.sleep(3)
        await scheduler.stop()

        assert any("Test reminder" in e for e in executed)


@pytest.mark.asyncio
async def test_scheduler_does_not_restore_unapproved_pending_tasks(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=True,
        scheduler_restore_pending=False,
    )
    store = DataStore(tmp_path)
    store.initialize()
    task_id = store.insert_scheduled_task(
        title="legacy",
        prompt="legacy payload",
        run_at="2099-01-01T00:00:00+00:00",
    )
    scheduler = SchedulerService(store, settings)

    await scheduler.start()
    try:
        assert scheduler._scheduler.get_job(f"task-{task_id}") is None
    finally:
        await scheduler.stop()


@pytest.mark.asyncio
async def test_delete_scheduled_task_tool_requires_terminal_status(
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=True,
    )
    store = DataStore(tmp_path)
    store.initialize()
    task_id = store.insert_scheduled_task(
        title="Xóa lịch sử",
        prompt="Nội dung",
        run_at="2099-01-01T00:00:00+00:00",
    )
    scheduler = SchedulerService(store, settings)
    tool = DeleteScheduledTaskTool(scheduler)

    decision = ToolExecutionPolicy().evaluate(tool, {"task_id": task_id})

    assert tool.risk_level is RiskLevel.DESTRUCTIVE
    assert tool.approval_scope({"task_id": task_id}) == (f"scheduled-task:{task_id}:delete")
    assert decision.outcome is PolicyOutcome.REQUIRE_APPROVAL
    assert decision.allow_always is False
    assert (await tool.execute(task_id=task_id)).success is False
    assert scheduler.cancel(task_id) is True
    assert (await tool.execute(task_id=task_id)).success is True
    assert store.get_scheduled_task(task_id) is None

    invalid = await tool.execute(task_id=MAX_SQLITE_ROWID + 1)
    assert invalid.success is False
    assert invalid.error == "task_id không hợp lệ"


@pytest.mark.asyncio
@pytest.mark.parametrize("task_id", (None, False, True, "1", 1.0, 0))
async def test_cancel_scheduled_task_rejects_id_coercion(
    tmp_path: Path,
    task_id: object,
) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path)
    store = DataStore(tmp_path)
    store.initialize()
    tool = CancelScheduledTaskTool(SchedulerService(store, settings))

    result = await tool.execute(task_id=task_id)

    assert result.success is False
    assert result.error == "task_id không hợp lệ"
