"""Memory tools — lưu và tìm kiếm ký ức dài hạn."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.todo_request import MAX_SQLITE_ROWID
from src.core.types import DataClassification
from src.core.types import ToolResult
from src.memory.long_term import LongTermMemory
from src.tools.base import Tool


def _valid_memory_id(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_SQLITE_ROWID


class SaveMemoryTool(Tool):
    name = "save_memory"
    description = (
        "Lưu thông tin quan trọng vào bộ nhớ dài hạn để nhớ về sau. "
        "Dùng khi người dùng chia sẻ sở thích, thói quen, hoặc thông tin cần ghi nhớ."
    )
    parameters = {
        "type": "object",
        "properties": {
            "content": {"type": "string", "description": "Nội dung cần ghi nhớ"},
            "category": {
                "type": "string",
                "description": "Phân loại: general, preference, work, personal",
                "default": "general",
            },
        },
        "required": ["content"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, long_term: LongTermMemory) -> None:
        self._long_term = long_term

    async def execute(self, **kwargs: Any) -> ToolResult:
        content = kwargs.get("content", "").strip()
        category = kwargs.get("category", "general")
        if not content:
            return ToolResult(success=False, output="", error="Nội dung không được trống")
        memory_id = await self._long_term.save(content, category)
        return ToolResult(success=True, output=f"Đã lưu ký ức #{memory_id}: {content}")


class SearchMemoryTool(Tool):
    name = "search_memory"
    description = "Tìm kiếm trong bộ nhớ dài hạn theo nội dung liên quan."
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Từ khóa hoặc câu hỏi tìm kiếm"},
            "limit": {
                "type": "integer",
                "description": "Số kết quả tối đa",
                "default": 5,
                "minimum": 1,
                "maximum": 20,
            },
        },
        "required": ["query"],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, long_term: LongTermMemory) -> None:
        self._long_term = long_term

    async def execute(self, **kwargs: Any) -> ToolResult:
        query = kwargs.get("query", "").strip()
        if not query:
            return ToolResult(success=False, output="", error="Query không được trống")
        try:
            limit = min(max(int(kwargs.get("limit", 5)), 1), 20)
        except (TypeError, ValueError):
            return ToolResult(success=False, output="", error="Limit không hợp lệ")

        results = await self._long_term.search(query, limit=limit)
        if not results:
            return ToolResult(success=True, output="Không tìm thấy ký ức liên quan.")

        lines = [f"#{m.id} [{m.category}] {m.content} (score: {m.score:.2f})" for m in results]
        return ToolResult(success=True, output="\n".join(lines))


class DeleteMemoryTool(Tool):
    name = "delete_memory"
    description = "Xóa vĩnh viễn đúng một ký ức khỏi bộ nhớ dài hạn local."
    parameters = {
        "type": "object",
        "properties": {
            "memory_id": {
                "type": "integer",
                "description": "ID ký ức cần xóa",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["memory_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, long_term: LongTermMemory) -> None:
        self._long_term = long_term

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"memory:{arguments.get('memory_id', 'invalid')}:delete"

    async def execute(self, **kwargs: Any) -> ToolResult:
        memory_id = kwargs.get("memory_id")
        if not _valid_memory_id(memory_id):
            return ToolResult(success=False, output="", error="memory_id không hợp lệ")
        assert isinstance(memory_id, int)
        if not self._long_term.delete(memory_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Không tìm thấy ký ức #{memory_id}.",
            )
        return ToolResult(success=True, output=f"Đã xóa vĩnh viễn ký ức #{memory_id}.")
