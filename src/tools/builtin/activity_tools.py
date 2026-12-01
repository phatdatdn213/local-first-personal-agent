"""Code-owned Activity History writes behind the approval boundary."""

from __future__ import annotations

from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, SessionMode, ToolResult
from src.services.activity_history import ActivityHistoryService
from src.tools.base import Tool


class _ActivityWriteTool(Tool):
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY
    allowed_session_modes = frozenset({SessionMode.LOCAL_ASSISTANT})
    routing_fallback_enabled = False
    explicit_routing_only = True

    def __init__(self, service: ActivityHistoryService) -> None:
        self._service = service


class RecordFocusSessionTool(_ActivityWriteTool):
    name = "record_focus_session"
    description = "Lưu một Focus session đã kết thúc sau exact human approval."
    parameters = {
        "type": "object",
        "properties": {
            "session_id": {"type": "string", "minLength": 1, "maxLength": 128},
            "local_date": {"type": "string", "minLength": 10, "maxLength": 10},
            "timezone_name": {"type": "string", "minLength": 1, "maxLength": 64},
            "todo_id": {"type": "integer", "minimum": 1},
            "project_id": {"type": "integer", "minimum": 1},
            "started_at": {"type": "string", "minLength": 1, "maxLength": 64},
            "ended_at": {"type": "string", "minLength": 1, "maxLength": 64},
            "duration_seconds": {"type": "integer", "minimum": 0, "maximum": 10800},
            "end_status": {"type": "string", "enum": ["completed", "abandoned"]},
            "reflection": {"type": "string", "maxLength": 1000},
        },
        "required": [
            "session_id",
            "local_date",
            "timezone_name",
            "started_at",
            "ended_at",
            "duration_seconds",
            "end_status",
            "reflection",
        ],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"activity:focus:{arguments.get('session_id')}"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            stored = self._service.record_focus(**kwargs)
        except (ValueError, RuntimeError):
            stored = False
        if not stored:
            return ToolResult(False, "", "Focus session không còn đủ điều kiện để lưu.")
        return ToolResult(True, "Đã lưu Focus session vào lịch sử backend.")


class SetDailyFocusTargetTool(_ActivityWriteTool):
    name = "set_daily_focus_target"
    description = "Lưu mục tiêu Focus theo ngày và timezone sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "local_date": {"type": "string", "minLength": 10, "maxLength": 10},
            "timezone_name": {"type": "string", "minLength": 1, "maxLength": 64},
            "target_sessions": {"type": "integer", "minimum": 1, "maximum": 24},
        },
        "required": ["local_date", "timezone_name", "target_sessions"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return (
            f"activity:daily-target:{arguments.get('timezone_name')}:{arguments.get('local_date')}"
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            stored = self._service.set_daily_target(**kwargs)
        except (ValueError, RuntimeError):
            stored = False
        if not stored:
            return ToolResult(False, "", "Không thể lưu mục tiêu Focus theo ngày.")
        return ToolResult(True, "Đã lưu mục tiêu Focus theo ngày.")


class ClearDailyFocusTargetTool(_ActivityWriteTool):
    name = "clear_daily_focus_target"
    description = "Bỏ mục tiêu Focus theo ngày và timezone sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            **SetDailyFocusTargetTool.parameters["properties"],
            "updated_at": {"type": "string", "minLength": 1, "maxLength": 64},
        },
        "required": ["local_date", "timezone_name", "target_sessions", "updated_at"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return (
            f"activity:clear-daily-target:{arguments.get('timezone_name')}:"
            f"{arguments.get('local_date')}"
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            cleared = self._service.clear_daily_target(**kwargs)
        except (ValueError, RuntimeError):
            cleared = False
        if not cleared:
            return ToolResult(False, "", "Mục tiêu đã thay đổi hoặc đã được bỏ.")
        return ToolResult(True, "Đã bỏ mục tiêu Focus theo ngày.")


ACTIVITY_ACTION_TOOL_NAMES = frozenset(
    {RecordFocusSessionTool.name, SetDailyFocusTargetTool.name, ClearDailyFocusTargetTool.name}
)


__all__ = [
    "ACTIVITY_ACTION_TOOL_NAMES",
    "ClearDailyFocusTargetTool",
    "RecordFocusSessionTool",
    "SetDailyFocusTargetTool",
]
