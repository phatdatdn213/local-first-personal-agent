"""Code-owned Local Inbox tools used only behind the approval boundary."""

from __future__ import annotations

from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, SessionMode, ToolResult
from src.services.inbox import InboxService
from src.tools.base import Tool


class _InboxWriteTool(Tool):
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY
    allowed_session_modes = frozenset({SessionMode.LOCAL_ASSISTANT})
    routing_fallback_enabled = False
    explicit_routing_only = True

    def __init__(self, service: InboxService) -> None:
        self._service = service


class CaptureInboxItemTool(_InboxWriteTool):
    name = "capture_inbox_item"
    description = "Lưu text hoặc voice transcript vào Local Inbox sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "input_type": {"type": "string", "enum": ["text", "voice_transcript"]},
            "content": {"type": "string", "minLength": 1, "maxLength": 1200},
        },
        "required": ["input_type", "content"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return "inbox:capture"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            item_id = self._service.capture(**kwargs)
        except (ValueError, RuntimeError):
            return ToolResult(False, "", "Không thể lưu capture đã phê duyệt.")
        return ToolResult(True, f"Đã lưu Local Inbox #{item_id}.")


class ReviewInboxItemTool(_InboxWriteTool):
    name = "review_inbox_item"
    description = "Đánh dấu một Inbox item là đã xem sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "item_id": {"type": "integer", "minimum": 1},
            "content": {"type": "string", "minLength": 1, "maxLength": 1200},
        },
        "required": ["item_id", "content"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"inbox:{arguments.get('item_id')}:review"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            changed = self._service.review(**kwargs)
        except (ValueError, RuntimeError):
            changed = False
        return (
            ToolResult(True, f"Đã đánh dấu Local Inbox #{kwargs.get('item_id')} là đã xem.")
            if changed
            else ToolResult(False, "", "Inbox item không còn ở trạng thái new.")
        )


class ArchiveInboxItemTool(_InboxWriteTool):
    name = "archive_inbox_item"
    description = "Lưu trữ Inbox item new/reviewed sau exact approval."
    parameters = ReviewInboxItemTool.parameters

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"inbox:{arguments.get('item_id')}:archive"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            changed = self._service.archive(**kwargs)
        except (ValueError, RuntimeError):
            changed = False
        return (
            ToolResult(True, f"Đã lưu trữ Local Inbox #{kwargs.get('item_id')}.")
            if changed
            else ToolResult(False, "", "Inbox item không còn đủ điều kiện để lưu trữ.")
        )


class ConvertInboxToTodoTool(_InboxWriteTool):
    name = "convert_inbox_to_todo"
    description = "Chuyển Inbox item reviewed thành đúng một Todo sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "item_id": {"type": "integer", "minimum": 1},
            "content": {"type": "string", "minLength": 1, "maxLength": 1200},
            "title": {"type": "string", "minLength": 1, "maxLength": 180},
            "description": {"type": "string", "minLength": 1, "maxLength": 1300},
            "due_at": {"type": "string", "maxLength": 64},
        },
        "required": ["item_id", "content", "title", "description"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"inbox:{arguments.get('item_id')}:convert:todo"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            todo_id = self._service.convert_to_todo(**kwargs)
        except (ValueError, RuntimeError):
            todo_id = None
        return (
            ToolResult(True, f"Đã chuyển Local Inbox thành Todo #{todo_id}.")
            if todo_id is not None
            else ToolResult(False, "", "Inbox item không còn đủ điều kiện chuyển thành Todo.")
        )


class ConvertInboxToNoteTool(_InboxWriteTool):
    name = "convert_inbox_to_note"
    description = "Chuyển Inbox item reviewed thành đúng một Note sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "item_id": {"type": "integer", "minimum": 1},
            "content": {"type": "string", "minLength": 1, "maxLength": 1200},
            "title": {"type": "string", "minLength": 1, "maxLength": 180},
        },
        "required": ["item_id", "content", "title"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"inbox:{arguments.get('item_id')}:convert:note"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            note_id = self._service.convert_to_note(**kwargs)
        except (ValueError, RuntimeError):
            note_id = None
        return (
            ToolResult(True, f"Đã chuyển Local Inbox thành Note #{note_id}.")
            if note_id is not None
            else ToolResult(False, "", "Inbox item không còn đủ điều kiện chuyển thành Note.")
        )


class LinkInboxToProjectTool(_InboxWriteTool):
    name = "link_inbox_to_project"
    description = "Gắn Inbox item reviewed với Project local sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "item_id": {"type": "integer", "minimum": 1},
            "content": {"type": "string", "minLength": 1, "maxLength": 1200},
            "project_id": {"type": "integer", "minimum": 1},
            "project_title": {"type": "string", "minLength": 1, "maxLength": 180},
        },
        "required": ["item_id", "content", "project_id", "project_title"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"inbox:{arguments.get('item_id')}:convert:project:{arguments.get('project_id')}"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            changed = self._service.link_to_project(**kwargs)
        except (ValueError, RuntimeError):
            changed = False
        return (
            ToolResult(True, f"Đã gắn Local Inbox #{kwargs.get('item_id')} với Project.")
            if changed
            else ToolResult(False, "", "Inbox item hoặc Project không còn đủ điều kiện liên kết.")
        )


INBOX_ACTION_TOOL_NAMES = frozenset(
    {
        CaptureInboxItemTool.name,
        ReviewInboxItemTool.name,
        ArchiveInboxItemTool.name,
        ConvertInboxToTodoTool.name,
        ConvertInboxToNoteTool.name,
        LinkInboxToProjectTool.name,
    }
)


__all__ = [
    "INBOX_ACTION_TOOL_NAMES",
    "ArchiveInboxItemTool",
    "CaptureInboxItemTool",
    "ConvertInboxToNoteTool",
    "ConvertInboxToTodoTool",
    "LinkInboxToProjectTool",
    "ReviewInboxItemTool",
]
