"""Read file tool — đọc nội dung file."""

from pathlib import Path
from typing import Any

from src.core.approval import RiskLevel
from src.core.local_files import (
    MAX_LOCAL_ROOTS,
    is_sensitive_path,
    is_within,
    resolve_allowed_roots,
)
from src.core.types import DataClassification, ToolResult
from src.tools.base import Tool

MAX_BYTES = 32_000


class ReadFileTool(Tool):
    name = "read_file"
    description = (
        "Đọc nội dung một file text (tối đa 32KB). Nếu search_local_files trả "
        "read_file_args, truyền nguyên object đó làm arguments; không thêm root[n] vào path."
    )
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Đường dẫn file"},
            "root_index": {
                "type": "integer",
                "description": (
                    "Root 1-based do search_local_files trả về; dùng cho relative path"
                ),
                "minimum": 1,
                "maximum": MAX_LOCAL_ROOTS,
            },
        },
        "required": ["path"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, allowed_roots: list[Path] | None = None) -> None:
        roots = allowed_roots or [Path.cwd()]
        self._allowed_roots = resolve_allowed_roots(roots)

    async def execute(self, **kwargs: Any) -> ToolResult:
        path_value = kwargs.get("path")
        if not isinstance(path_value, str) or not path_value.strip():
            return self._failure("Đường dẫn không hợp lệ.")

        lexical_path = Path(path_value)
        root_index = kwargs.get("root_index")
        if root_index is not None:
            if (
                not isinstance(root_index, int)
                or isinstance(root_index, bool)
                or not 1 <= root_index <= len(self._allowed_roots)
                or lexical_path.is_absolute()
                or ".." in lexical_path.parts
            ):
                return self._failure("Đường dẫn không hợp lệ.")
            lexical_path = self._allowed_roots[root_index - 1] / lexical_path
        if is_sensitive_path(lexical_path):
            return self._failure("File bị chặn bởi chính sách bảo mật.")

        try:
            path = lexical_path.resolve(strict=True)
        except (OSError, RuntimeError):
            return self._failure("Không thể truy cập file.")

        if not is_within(path, self._allowed_roots):
            return self._failure("File nằm ngoài phạm vi được phép.")
        if is_sensitive_path(path):
            return self._failure("File bị chặn bởi chính sách bảo mật.")
        if not path.is_file():
            return self._failure("Đường dẫn không phải file.")

        try:
            with path.open("rb") as handle:
                raw = handle.read(MAX_BYTES + 1)
            truncated = len(raw) > MAX_BYTES
            content = raw[:MAX_BYTES].decode("utf-8")
            if truncated:
                content += "\n... (truncated)"
            return ToolResult(
                success=True,
                output=content,
                classification=DataClassification.LOCAL_ONLY,
                truncated=truncated,
            )
        except (OSError, UnicodeError):
            return self._failure("Không thể đọc file text.")

    @staticmethod
    def _failure(error: str) -> ToolResult:
        return ToolResult(
            success=False,
            output="",
            error=error,
            classification=DataClassification.LOCAL_ONLY,
        )
