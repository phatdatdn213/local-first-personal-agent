"""Tests for calendar service."""

import tempfile
from pathlib import Path

import pytest

from src.config.settings import Settings
from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.todo_request import MAX_SQLITE_ROWID
from src.memory.store import DataStore
from src.services.calendar import CalendarService
from src.tools.builtin.calendar_tools import (
    DeleteCalendarEventTool,
    ListCalendarEventsTool,
)


def test_calendar_local_events():
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(_env_file=None, data_dir=Path(tmp))
        store = DataStore(settings.data_dir)
        store.initialize()
        cal = CalendarService(store, settings)

        result = cal.create_event(
            title="Họp",
            start_at="2030-01-15T09:00:00+07:00",
            end_at="2030-01-15T10:00:00+07:00",
        )
        assert result["id"] == 1

        events = cal.list_events(days_ahead=365 * 5)
        assert any(e["title"] == "Họp" for e in events)


def test_google_calendar_is_lazy_and_external_when_enabled(tmp_path: Path):
    data_dir = tmp_path / "data"
    store = DataStore(data_dir)
    store.initialize()
    token_path = tmp_path / "fake-token.json"
    token_path.write_text("not a real credential", encoding="utf-8")
    settings = Settings(
        _env_file=None,
        data_dir=data_dir,
        google_calendar_enabled=True,
        google_calendar_token_path=token_path,
        google_calendar_credentials_path=tmp_path / "missing-credentials.json",
    )

    service = CalendarService(store, settings)
    tool = ListCalendarEventsTool(service)

    assert not service._google_loaded
    assert tool.risk_for({}) == RiskLevel.EXTERNAL
    assert tool.sends_data_external({})


@pytest.mark.asyncio
async def test_delete_calendar_event_tool_deletes_local_only(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = DataStore(data_dir)
    store.initialize()
    settings = Settings(_env_file=None, data_dir=data_dir)
    service = CalendarService(store, settings)
    local_id = store.insert_calendar_event(
        "Local",
        "2030-01-15T09:00:00+07:00",
        source="local",
    )
    remote_id = store.insert_calendar_event(
        "Imported",
        "2030-01-16T09:00:00+07:00",
        source="google",
        external_id="external-1",
    )
    tool = DeleteCalendarEventTool(service)

    decision = ToolExecutionPolicy().evaluate(tool, {"event_id": local_id})

    assert tool.risk_level is RiskLevel.DESTRUCTIVE
    assert tool.approval_scope({"event_id": local_id}) == (f"calendar-event:{local_id}:delete")
    assert decision.outcome is PolicyOutcome.REQUIRE_APPROVAL
    assert decision.allow_always is False
    assert (await tool.execute(event_id=local_id)).success is True
    assert (await tool.execute(event_id=remote_id)).success is False
    assert [event["id"] for event in store.list_calendar_events()] == [remote_id]

    invalid = await tool.execute(event_id=MAX_SQLITE_ROWID + 1)
    assert invalid.success is False
    assert invalid.error == "event_id không hợp lệ"
