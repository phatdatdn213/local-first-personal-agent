"""Todo lifecycle and local reminder tools."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.mentor_todo_identity import mentor_todo_identity_from_description
from src.core.todo_request import (
    MAX_SQLITE_ROWID,
    MAX_TODO_TIMESTAMP_CHARS,
    MAX_TODO_TITLE_CHARS,
)
from src.core.types import DataClassification
from src.core.types import ToolResult
from src.memory.store import DataStore
from src.services.todos import TodoService
from src.tools.base import Tool


def _valid_todo_id(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_SQLITE_ROWID


class AddTodoTool(Tool):
    name = "add_todo"
    description = "Thêm việc cần làm hoặc nhắc nhở mới."
    parameters = {
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "Tiêu đề việc cần làm",
                "minLength": 1,
                "maxLength": MAX_TODO_TITLE_CHARS,
            },
            "description": {"type": "string", "description": "Mô tả chi tiết", "default": ""},
            "due_at": {
                "type": "string",
                "description": "Thời hạn ISO 8601, ví dụ 2026-07-10T17:00:00+07:00",
            },
        },
        "required": ["title"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def replay_guard_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        normalized = super().replay_guard_arguments(arguments)
        title = normalized.get("title")
        if isinstance(title, str):
            normalized["title"] = title.strip()
        return normalized

    async def execute(self, **kwargs: Any) -> ToolResult:
        title = kwargs.get("title", "").strip()
        if not title:
            return ToolResult(success=False, output="", error="Tiêu đề không được trống")
        try:
            description = kwargs.get("description", "")
            if mentor_todo_identity_from_description(description) is not None:
                todo_id = self._todos.add_unique_description(
                    title=title,
                    description=description,
                    due_at=kwargs.get("due_at"),
                )
                if todo_id is None:
                    return ToolResult(
                        success=False,
                        output="",
                        error="Todo từ hoạt động Mentor này đã tồn tại.",
                    )
            else:
                todo_id = self._todos.add(
                    title=title,
                    description=description,
                    due_at=kwargs.get("due_at"),
                )
        except ValueError as error:
            return ToolResult(success=False, output="", error=str(error))
        return ToolResult(success=True, output=f"Đã thêm việc #{todo_id}: {title}")


class ListTodosTool(Tool):
    name = "list_todos"
    description = "Liệt kê các việc cần làm. Mặc định chỉ hiện việc chưa hoàn thành."
    parameters = {
        "type": "object",
        "properties": {
            "include_completed": {
                "type": "boolean",
                "description": "Bao gồm việc đã hoàn thành",
                "default": False,
            },
            "include_archived": {
                "type": "boolean",
                "description": "Bao gồm việc đã archive",
                "default": False,
            },
        },
        "required": [],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    async def execute(self, **kwargs: Any) -> ToolResult:
        include_completed = kwargs.get("include_completed", False)
        include_archived = kwargs.get("include_archived", False)
        todos = self._todos.list(
            include_completed=include_completed,
            include_archived=include_archived,
        )
        if not todos:
            return ToolResult(success=True, output="Không có việc nào.")

        lines = []
        for t in todos:
            status_name = t.get("status")
            status = (
                {"active": "○", "completed": "✓", "archived": "▣"}.get(status_name, "?")
                if isinstance(status_name, str)
                else "?"
            )
            due = f" (hạn: {t['due_at']})" if t.get("due_at") else ""
            reminder = f" (nhắc: {t['remind_at']})" if t.get("remind_at") else ""
            lines.append(f"{status} #{t['id']} {t['title']}{due}{reminder}")
            if t.get("description"):
                lines.append(f"   {t['description']}")
        return ToolResult(success=True, output="\n".join(lines))


class CompleteTodoTool(Tool):
    name = "complete_todo"
    description = "Đánh dấu một việc cần làm là đã hoàn thành."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID của việc cần hoàn thành",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["todo_id"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        ok = self._todos.complete(todo_id)
        if not ok:
            return ToolResult(
                success=False,
                output="",
                error=f"Không tìm thấy việc chưa hoàn thành #{todo_id}",
            )
        return ToolResult(success=True, output=f"Đã hoàn thành việc #{todo_id}")


class ArchiveTodoTool(Tool):
    name = "archive_todo"
    description = "Archive một todo đã hoàn thành để ẩn khỏi danh sách hoàn thành."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID todo đã hoàn thành cần archive",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["todo_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"todo:{arguments.get('todo_id', 'invalid')}:archive"

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        if not self._todos.archive(todo_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Todo #{todo_id} không tồn tại, chưa hoàn thành hoặc đã archive.",
            )
        return ToolResult(success=True, output=f"Đã archive todo #{todo_id}.")


class RestoreArchivedTodoTool(Tool):
    name = "restore_archived_todo"
    description = "Đưa một todo đã archive trở lại danh sách hoàn thành."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID todo cần khôi phục khỏi archive",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["todo_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"todo:{arguments.get('todo_id', 'invalid')}:restore"

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        if not self._todos.restore(todo_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Không tìm thấy todo đã archive #{todo_id}.",
            )
        return ToolResult(
            success=True,
            output=f"Đã đưa todo #{todo_id} về danh sách hoàn thành.",
        )


class DeleteCompletedTodoTool(Tool):
    name = "delete_completed_todo"
    description = "Xóa vĩnh viễn đúng một todo đã hoàn thành hoặc đã archive."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID todo đã hoàn thành cần xóa",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["todo_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"todo:{arguments.get('todo_id', 'invalid')}:delete-completed"

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        if not self._todos.delete_completed(todo_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Todo #{todo_id} không tồn tại hoặc chưa hoàn thành.",
            )
        return ToolResult(success=True, output=f"Đã xóa vĩnh viễn todo #{todo_id}.")


class DeleteTodoTool(Tool):
    name = "delete_todo"
    description = "Xóa vĩnh viễn đúng một todo ở bất kỳ trạng thái nào."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID todo cần xóa",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["todo_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"todo:{arguments.get('todo_id', 'invalid')}:delete"

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        if not self._todos.delete(todo_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Không tìm thấy todo #{todo_id}.",
            )
        return ToolResult(success=True, output=f"Đã xóa vĩnh viễn todo #{todo_id}.")


class SetTodoReminderTool(Tool):
    name = "set_todo_reminder"
    description = "Đặt hoặc thay đổi giờ nhắc local cho một todo đang hoạt động."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID todo cần nhắc",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
            "remind_at": {
                "type": "string",
                "description": "Giờ nhắc ISO 8601 có ngày và giờ",
                "maxLength": MAX_TODO_TIMESTAMP_CHARS,
            },
        },
        "required": ["todo_id", "remind_at"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"todo:{arguments.get('todo_id', 'invalid')}:reminder"

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        try:
            remind_at = self._todos.set_reminder(todo_id, kwargs.get("remind_at"))
        except ValueError as error:
            return ToolResult(success=False, output="", error=str(error))
        if remind_at is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Todo #{todo_id} không tồn tại, đã hoàn thành hoặc đã archive.",
            )
        return ToolResult(
            success=True,
            output=f"Đã đặt nhắc todo #{todo_id} lúc {remind_at}.",
        )


class ClearTodoReminderTool(Tool):
    name = "clear_todo_reminder"
    description = "Gỡ giờ nhắc local khỏi một todo đang hoạt động."
    parameters = {
        "type": "object",
        "properties": {
            "todo_id": {
                "type": "integer",
                "description": "ID todo cần gỡ giờ nhắc",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["todo_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._todos = TodoService(store)

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"todo:{arguments.get('todo_id', 'invalid')}:reminder"

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not _valid_todo_id(todo_id):
            return ToolResult(success=False, output="", error="todo_id không hợp lệ")
        assert isinstance(todo_id, int)
        if not self._todos.clear_reminder(todo_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Todo #{todo_id} không có giờ nhắc đang hoạt động.",
            )
        return ToolResult(success=True, output=f"Đã gỡ giờ nhắc của todo #{todo_id}.")
