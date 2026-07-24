"""Minimal local-only MCP server for reading approved text files."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from src.tools.builtin.read_file import ReadFileTool

MAX_RELATIVE_PATH_CHARS = 4_096


def _validated_relative_path(value: str) -> Path:
    if not value.strip() or len(value) > MAX_RELATIVE_PATH_CHARS or "\x00" in value:
        raise ToolError("Đường dẫn không hợp lệ.")

    path = Path(value)
    if path.is_absolute() or any(part == ".." for part in path.parts):
        raise ToolError("Chỉ chấp nhận đường dẫn tương đối trong root đã duyệt.")
    return path


def create_server(root: Path) -> FastMCP:
    """Create one read-only server bound to a canonical, approved root."""

    if not root.is_absolute():
        raise ValueError("MCP root phải là đường dẫn tuyệt đối.")
    try:
        approved_root = root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("MCP root không thể truy cập.") from exc
    if not approved_root.is_dir():
        raise ValueError("MCP root phải là thư mục.")
    if approved_root.parent == approved_root:
        raise ValueError("MCP root không được là filesystem root.")

    reader = ReadFileTool([approved_root])
    server = FastMCP(
        name="local-readonly-files",
        instructions="Read UTF-8 text files only inside the explicitly approved local root.",
    )

    @server.tool(
        name="read_file",
        description="Read one UTF-8 text file under the approved local root (max 32 KB).",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=False,
    )
    async def read_file(path: str) -> str:
        relative_path = _validated_relative_path(path)
        result = await reader.execute(path=str(approved_root / relative_path))
        if not result.success:
            raise ToolError(result.error or "Không thể đọc file text.")
        return result.output

    return server


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Local read-only MCP file server")
    parser.add_argument("root", type=Path, help="Approved local root")
    args = parser.parse_args(argv)
    create_server(args.root).run(transport="stdio")


if __name__ == "__main__":
    main()
