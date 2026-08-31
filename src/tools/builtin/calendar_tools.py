"""Calendar tools."""

import asyncio
from datetime import datetime
from typing import Any

from src.core.approval import RiskLevel
from src.core.todo_request import MAX_SQLITE_ROWID
from src.core.types import DataClassification
from src.core.types import ToolResult
from src.services.calendar import CalendarService
from src.tools.base import Tool


def _valid_event_id(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_SQLITE_ROWID


class CreateCalendarEventTool(Tool):
    name = "create_calendar_event"
    description = (
        "Tạo sự kiện lịch mới. Dùng ISO 8601 cho thời gian. "
        "Có thể đồng bộ Google Calendar nếu đã cấu hình."
    )
    parameters = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Tiêu đề sự kiện"},
            "start_at": {"type": "string", "description": "Thời gian bắt đầu ISO 8601"},
            "end_at": {"type": "string", "description": "Thời gian kết thúc ISO 8601"},
            "description": {"type": "string", "description": "Mô tả"},
            "location": {"type": "string", "description": "Địa điểm"},
            "sync_google": {
                "type": "boolean",
                "description": "Đồng bộ lên Google Calendar",
                "default": False,
            },
        },
        "required": ["title", "start_at"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def risk_for(self, arguments: dict[str, Any]) -> RiskLevel:
        if arguments.get("sync_google"):
            return RiskLevel.EXTERNAL
        return RiskLevel.LOCAL_WRITE

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return "google" if arguments.get("sync_google") else "local"

    def sends_data_external(self, arguments: dict[str, Any]) -> bool:
        return bool(arguments.get("sync_google"))

    def __init__(self, calendar: CalendarService) -> None:
        self._calendar = calendar

    async def execute(self, **kwargs: Any) -> ToolResult:
        title = kwargs.get("title", "").strip()
        start_at = kwargs.get("start_at", "").strip()
        if not title or not start_at:
            return ToolResult(success=False, output="", error="Thiếu title hoặc start_at")
        try:
            start = datetime.fromisoformat(start_at.replace("Z", "+00:00"))
            end_raw = kwargs.get("end_at")
            end = datetime.fromisoformat(end_raw.replace("Z", "+00:00")) if end_raw else None
            if end is not None and end < start:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            return ToolResult(success=False, output="", error="Thời gian sự kiện không hợp lệ")

        result = await asyncio.to_thread(
            self._calendar.create_event,
            title=title,
            start_at=start_at,
            end_at=kwargs.get("end_at"),
            description=kwargs.get("description", ""),
            location=kwargs.get("location", ""),
            sync_google=kwargs.get("sync_google", False),
        )
        return ToolResult(success=True, output=f"Đã tạo sự kiện #{result['id']}: {title}")


class ListCalendarEventsTool(Tool):
    name = "list_calendar_events"
    description = "Xem lịch sự kiện sắp tới (local + Google Calendar nếu có)."
    parameters = {
        "type": "object",
        "properties": {
            "days_ahead": {
                "type": "integer",
                "description": "Số ngày tới cần xem",
                "default": 7,
                "minimum": 1,
                "maximum": 365,
            },
        },
        "required": [],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, calendar: CalendarService) -> None:
        self._calendar = calendar

    def risk_for(self, arguments: dict[str, Any]) -> RiskLevel:
        if self._calendar.google_configured:
            return RiskLevel.EXTERNAL
        return RiskLevel.READ_ONLY

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return "google" if self._calendar.google_configured else "local"

    def sends_data_external(self, arguments: dict[str, Any]) -> bool:
        return self._calendar.google_configured

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            days = min(max(int(kwargs.get("days_ahead", 7)), 1), 365)
        except (TypeError, ValueError):
            return ToolResult(success=False, output="", error="days_ahead không hợp lệ")
        events = await asyncio.to_thread(self._calendar.list_events, days_ahead=days)
        if not events:
            return ToolResult(
                success=True, output="Không có sự kiện nào trong khoảng thời gian này."
            )

        lines = []
        for e in events:
            src = e.get("source", "local")
            eid = e.get("id") or e.get("external_id", "?")
            lines.append(
                f"- [{src}] {e.get('title')} | {e.get('start_at')} → {e.get('end_at', '-')}"
                + (f" @ {e['location']}" if e.get("location") else "")
                + f" (id: {eid})"
            )
        return ToolResult(success=True, output="\n".join(lines))


class DeleteCalendarEventTool(Tool):
    name = "delete_calendar_event"
    description = "Xóa vĩnh viễn đúng một sự kiện local; không xóa sự kiện bên ngoài."
    parameters = {
        "type": "object",
        "properties": {
            "event_id": {
                "type": "integer",
                "description": "ID sự kiện local cần xóa",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["event_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, calendar: CalendarService) -> None:
        self._calendar = calendar

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"calendar-event:{arguments.get('event_id', 'invalid')}:delete"

    async def execute(self, **kwargs: Any) -> ToolResult:
        event_id = kwargs.get("event_id")
        if not _valid_event_id(event_id):
            return ToolResult(success=False, output="", error="event_id không hợp lệ")
        assert isinstance(event_id, int)
        deleted = await asyncio.to_thread(self._calendar.delete_event, event_id)
        if not deleted:
            return ToolResult(
                success=False,
                output="",
                error=f"Không tìm thấy sự kiện local #{event_id}.",
            )
        return ToolResult(success=True, output=f"Đã xóa sự kiện local #{event_id}.")
