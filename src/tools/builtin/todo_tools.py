"""Todo/reminder tools — quản lý nhắc việc."""

from datetime import datetime
from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification
from src.core.types import ToolResult
from src.memory.store import DataStore
from src.tools.base import Tool


class AddTodoTool(Tool):
    name = "add_todo"
    description = "Thêm việc cần làm hoặc nhắc nhở mới."
    parameters = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Tiêu đề việc cần làm"},
            "description": {"type": "string", "description": "Mô tả chi tiết", "default": ""},
            "due_at": {
                "type": "string",
                "description": "Thời hạn ISO 8601, ví dụ 2026-07-10T09:00:00",
            },
        },
        "required": ["title"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._store = store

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
        due_at = kwargs.get("due_at")
        if due_at:
            try:
                datetime.fromisoformat(str(due_at).replace("Z", "+00:00"))
            except ValueError:
                return ToolResult(success=False, output="", error="due_at không hợp lệ")
        todo_id = self._store.insert_todo(
            title=title,
            description=kwargs.get("description", ""),
            due_at=due_at,
        )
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
        },
        "required": [],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._store = store

    async def execute(self, **kwargs: Any) -> ToolResult:
        include_completed = kwargs.get("include_completed", False)
        todos = self._store.list_todos(include_completed=include_completed)
        if not todos:
            return ToolResult(success=True, output="Không có việc nào.")

        lines = []
        for t in todos:
            status = "✓" if t["completed"] else "○"
            due = f" (hạn: {t['due_at']})" if t.get("due_at") else ""
            lines.append(f"{status} #{t['id']} {t['title']}{due}")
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
            },
        },
        "required": ["todo_id"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, store: DataStore) -> None:
        self._store = store

    async def execute(self, **kwargs: Any) -> ToolResult:
        todo_id = kwargs.get("todo_id")
        if not todo_id:
            return ToolResult(success=False, output="", error="Thiếu todo_id")
        ok = self._store.complete_todo(int(todo_id))
        if not ok:
            return ToolResult(success=False, output="", error=f"Không tìm thấy việc #{todo_id}")
        return ToolResult(success=True, output=f"Đã hoàn thành việc #{todo_id}")
