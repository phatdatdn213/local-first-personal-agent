"""Notes tools."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.todo_request import MAX_SQLITE_ROWID
from src.core.types import DataClassification
from src.core.types import ToolResult
from src.services.notes import NotesService
from src.tools.base import Tool


def _valid_note_id(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_SQLITE_ROWID


class CreateNoteTool(Tool):
    name = "create_note"
    description = "Tạo ghi chú markdown mới."
    parameters = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Tiêu đề ghi chú"},
            "content": {"type": "string", "description": "Nội dung markdown"},
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Tags",
            },
        },
        "required": ["title"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, notes: NotesService) -> None:
        self._notes = notes

    async def execute(self, **kwargs: Any) -> ToolResult:
        title = kwargs.get("title", "").strip()
        if not title:
            return ToolResult(success=False, output="", error="Tiêu đề không được trống")
        result = self._notes.create(
            title=title,
            content=kwargs.get("content", ""),
            tags=kwargs.get("tags"),
        )
        return ToolResult(
            success=True,
            output=f"Đã tạo ghi chú #{result['id']} ({result['slug']}): {title}",
        )


class SearchNotesTool(Tool):
    name = "search_notes"
    description = "Tìm kiếm ghi chú theo tiêu đề hoặc tags."
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Từ khóa tìm kiếm"},
        },
        "required": ["query"],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, notes: NotesService) -> None:
        self._notes = notes

    async def execute(self, **kwargs: Any) -> ToolResult:
        query = kwargs.get("query", "").strip()
        if not query:
            return ToolResult(success=False, output="", error="Query không được trống")
        results = self._notes.search(query)
        if not results:
            return ToolResult(success=True, output="Không tìm thấy ghi chú.")
        lines = []
        for n in results:
            tags = n.get("tags", [])
            tag_str = ", ".join(tags) if isinstance(tags, list) else str(tags)
            lines.append(f"- #{n['id']} {n['title']} [{n['slug']}] tags: {tag_str}")
            if n.get("snippet"):
                lines.append(f"  {n['snippet'][:120]}...")
        return ToolResult(success=True, output="\n".join(lines))


class GetNoteTool(Tool):
    name = "get_note"
    description = "Đọc nội dung một ghi chú theo slug."
    parameters = {
        "type": "object",
        "properties": {
            "slug": {"type": "string", "description": "Slug của ghi chú"},
        },
        "required": ["slug"],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, notes: NotesService) -> None:
        self._notes = notes

    async def execute(self, **kwargs: Any) -> ToolResult:
        slug = kwargs.get("slug", "").strip()
        note = self._notes.get(slug)
        if not note:
            return ToolResult(success=False, output="", error=f"Không tìm thấy ghi chú: {slug}")
        return ToolResult(
            success=True,
            output=f"# {note['title']}\n\n{note.get('content', '')}",
        )


class DeleteNoteTool(Tool):
    name = "delete_note"
    description = "Xóa vĩnh viễn đúng một ghi chú local và file markdown được quản lý."
    parameters = {
        "type": "object",
        "properties": {
            "note_id": {
                "type": "integer",
                "description": "ID ghi chú cần xóa",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["note_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, notes: NotesService) -> None:
        self._notes = notes

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"note:{arguments.get('note_id', 'invalid')}:delete"

    async def execute(self, **kwargs: Any) -> ToolResult:
        note_id = kwargs.get("note_id")
        if not _valid_note_id(note_id):
            return ToolResult(success=False, output="", error="note_id không hợp lệ")
        assert isinstance(note_id, int)
        try:
            deleted = self._notes.delete(note_id)
        except (OSError, RuntimeError, ValueError) as error:
            return ToolResult(success=False, output="", error=str(error))
        if not deleted:
            return ToolResult(
                success=False,
                output="",
                error=f"Không tìm thấy ghi chú #{note_id}.",
            )
        return ToolResult(success=True, output=f"Đã xóa vĩnh viễn ghi chú #{note_id}.")
