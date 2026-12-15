"""Bounded projections of actual work for the browser-local game."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

from src.memory.store import DataStore

_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
_EPOCH = date(1970, 1, 1)
_MAX_ITEMS = 60


class JourneyWorkItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    kind: Literal["todo", "calendar"]
    ready: bool
    required: bool


class JourneyWorkDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: int
    items: list[JourneyWorkItem]
    complete_snapshot: bool


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        return None
    return result.replace(tzinfo=_ZONE) if result.tzinfo is None else result


def journey_work_day(store: DataStore, *, now: datetime | None = None) -> JourneyWorkDay:
    current = (now or datetime.now(timezone.utc)).astimezone(_ZONE)
    today = current.date()

    def is_today(value: object) -> bool:
        parsed = _timestamp(value)
        return parsed is not None and parsed.astimezone(_ZONE).date() == today

    result: list[JourneyWorkItem] = []
    for todo in store.list_todos(status="all"):
        ready = todo["completed"] == 1 and is_today(todo.get("completed_at"))
        due = is_today(todo.get("due_at"))
        active = todo["status"] == "active"
        if not ready and not (due and active):
            continue
        result.append(
            JourneyWorkItem(
                key=f"todo:{todo['id']}",
                title=str(todo["title"])[:180],
                kind="todo",
                ready=ready,
                required=due,
            )
        )
    for event in store.list_calendar_events():
        if event["source"] != "local" or not is_today(event.get("start_at")):
            continue
        end = _timestamp(event.get("end_at")) or _timestamp(event.get("start_at"))
        result.append(
            JourneyWorkItem(
                key=f"calendar:{event['id']}",
                title=str(event["title"])[:180],
                kind="calendar",
                ready=end is not None and end <= current,
                required=True,
            )
        )
    return JourneyWorkDay(
        day=(today - _EPOCH).days,
        items=result[:_MAX_ITEMS],
        complete_snapshot=len(result) <= _MAX_ITEMS,
    )
