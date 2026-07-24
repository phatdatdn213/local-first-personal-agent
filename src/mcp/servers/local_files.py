"""Minimal local-only MCP server for reading approved text files."""

from __future__ import annotations

import argparse
import os
import stat
import weakref
from pathlib import Path
from typing import Sequence

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from src.core.local_files import is_sensitive_path

MAX_RELATIVE_PATH_CHARS = 4_096
MAX_FILE_BYTES = 32_000
_DIRECTORY_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_CLOEXEC", 0)
    | getattr(os, "O_DIRECTORY", 0)
    | getattr(os, "O_NOFOLLOW", 0)
)
_FILE_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_CLOEXEC", 0)
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
)


def _validated_relative_path(value: str) -> Path:
    if not value.strip() or len(value) > MAX_RELATIVE_PATH_CHARS or "\x00" in value:
        raise ToolError("Đường dẫn không hợp lệ.")

    path = Path(value)
    if path.is_absolute() or not path.parts or any(part in {".", ".."} for part in path.parts):
        raise ToolError("Chỉ chấp nhận đường dẫn tương đối trong root đã duyệt.")
    return path


def _open_bound_root(
    root: Path,
    *,
    expected_device: int | None,
    expected_inode: int | None,
) -> int:
    if (
        not hasattr(os, "O_DIRECTORY")
        or not hasattr(os, "O_NOFOLLOW")
        or os.open not in os.supports_dir_fd
    ):
        raise ValueError("Platform chưa hỗ trợ secure local-files MCP.")
    root_fd: int | None = None
    try:
        root_fd = os.open(root, _DIRECTORY_FLAGS)
        root_stat = os.fstat(root_fd)
    except OSError as exc:
        if root_fd is not None:
            os.close(root_fd)
        raise ValueError("MCP root không thể mở an toàn.") from exc
    identity_matches = (
        stat.S_ISDIR(root_stat.st_mode)
        and (expected_device is None or root_stat.st_dev == expected_device)
        and (expected_inode is None or root_stat.st_ino == expected_inode)
    )
    if not identity_matches:
        os.close(root_fd)
        raise ValueError("MCP root identity không khớp permission binding.")
    return root_fd


def _read_text_at(root_fd: int, relative_path: Path) -> tuple[str, bool]:
    directory_fd = os.dup(root_fd)
    file_fd: int | None = None
    try:
        for component in relative_path.parts[:-1]:
            next_fd = os.open(
                component,
                _DIRECTORY_FLAGS,
                dir_fd=directory_fd,
            )
            try:
                next_stat = os.fstat(next_fd)
            except OSError:
                os.close(next_fd)
                raise
            if not stat.S_ISDIR(next_stat.st_mode):
                os.close(next_fd)
                raise OSError("Path component is not a directory")
            os.close(directory_fd)
            directory_fd = next_fd

        file_fd = os.open(
            relative_path.parts[-1],
            _FILE_FLAGS,
            dir_fd=directory_fd,
        )
        file_stat = os.fstat(file_fd)
        if not stat.S_ISREG(file_stat.st_mode):
            raise OSError("Path is not a regular file")
        with os.fdopen(file_fd, "rb") as handle:
            file_fd = None
            raw = handle.read(MAX_FILE_BYTES + 1)
    finally:
        os.close(directory_fd)
        if file_fd is not None:
            os.close(file_fd)

    truncated = len(raw) > MAX_FILE_BYTES
    return raw[:MAX_FILE_BYTES].decode("utf-8"), truncated


def create_server(
    root: Path,
    *,
    expected_device: int | None = None,
    expected_inode: int | None = None,
) -> FastMCP:
    """Create one read-only server bound to a canonical, approved root."""

    if not root.is_absolute():
        raise ValueError("MCP root phải là đường dẫn tuyệt đối.")
    try:
        approved_root = root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("MCP root không thể truy cập.") from exc
    if approved_root != root:
        raise ValueError("MCP root phải là canonical path.")
    if not approved_root.is_dir():
        raise ValueError("MCP root phải là thư mục.")
    if approved_root.parent == approved_root:
        raise ValueError("MCP root không được là filesystem root.")
    if is_sensitive_path(approved_root):
        raise ValueError("MCP root bị chặn bởi chính sách bảo mật.")

    root_fd = _open_bound_root(
        approved_root,
        expected_device=expected_device,
        expected_inode=expected_inode,
    )
    server = FastMCP(
        name="local-readonly-files",
        instructions="Read UTF-8 text files only inside the explicitly approved local root.",
    )
    weakref.finalize(server, os.close, root_fd)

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
        if is_sensitive_path(relative_path) or is_sensitive_path(approved_root / relative_path):
            raise ToolError("File bị chặn bởi chính sách bảo mật.")
        try:
            content, truncated = _read_text_at(root_fd, relative_path)
        except UnicodeError as exc:
            raise ToolError("Không thể đọc file text.") from exc
        except OSError as exc:
            raise ToolError("File nằm ngoài phạm vi được phép hoặc không thể truy cập.") from exc
        if truncated:
            content += "\n... (truncated)"
        return content

    return server


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Local read-only MCP file server")
    parser.add_argument("root", type=Path, help="Approved local root")
    parser.add_argument("--expected-device", type=int, required=True)
    parser.add_argument("--expected-inode", type=int, required=True)
    args = parser.parse_args(argv)
    create_server(
        args.root,
        expected_device=args.expected_device,
        expected_inode=args.expected_inode,
    ).run(transport="stdio")


if __name__ == "__main__":
    main()
