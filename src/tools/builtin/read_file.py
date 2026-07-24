"""Read file tool — đọc nội dung file."""

from pathlib import Path
from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, ToolResult
from src.tools.base import Tool

MAX_BYTES = 32_000
_BLOCKED_DIR_NAMES = {".git", ".ssh", ".aws", ".gnupg", "secrets"}
_BLOCKED_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12", ".pfx"}


def _is_sensitive_path(path: Path) -> bool:
    for part in path.parts:
        lowered = part.lower()
        if lowered in _BLOCKED_DIR_NAMES:
            return True
        if lowered == ".env" or lowered.startswith(".env."):
            return True
        if "credential" in lowered or "token" in lowered or "secret" in lowered:
            return True
    lowered_name = path.name.lower()
    return path.suffix.lower() in _BLOCKED_SUFFIXES or lowered_name == "mcp_servers.json"


def _is_within(path: Path, roots: tuple[Path, ...]) -> bool:
    return any(path == root or path.is_relative_to(root) for root in roots)


class ReadFileTool(Tool):
    name = "read_file"
    description = "Đọc nội dung một file text. Giới hạn 32KB."
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Đường dẫn file"},
        },
        "required": ["path"],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, allowed_roots: list[Path] | None = None) -> None:
        roots = allowed_roots or [Path.cwd()]
        self._allowed_roots = tuple(root.resolve() for root in roots)

    async def execute(self, **kwargs: Any) -> ToolResult:
        path_str = str(kwargs.get("path", ""))
        if not path_str.strip():
            return ToolResult(success=False, output="", error="Đường dẫn không hợp lệ.")

        lexical_path = Path(path_str)
        if _is_sensitive_path(lexical_path):
            return ToolResult(
                success=False, output="", error="File bị chặn bởi chính sách bảo mật."
            )

        try:
            path = lexical_path.resolve(strict=True)
        except (OSError, RuntimeError):
            return ToolResult(success=False, output="", error="Không thể truy cập file.")

        if not _is_within(path, self._allowed_roots):
            return ToolResult(success=False, output="", error="File nằm ngoài phạm vi được phép.")
        if _is_sensitive_path(path):
            return ToolResult(
                success=False, output="", error="File bị chặn bởi chính sách bảo mật."
            )
        if not path.is_file():
            return ToolResult(success=False, output="", error="Đường dẫn không phải file.")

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
            )
        except (OSError, UnicodeError):
            return ToolResult(success=False, output="", error="Không thể đọc file text.")
