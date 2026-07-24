"""Tests for the built-in local read-only MCP server."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent

from src.mcp.client import MCPConnection
from src.mcp.config import (
    BUILTIN_LOCAL_FILES_PROFILE,
    MCPServerConfig,
    resolve_trusted_builtin_mcp,
)
from src.mcp.servers.local_files import create_server


def _text_output(blocks: Any) -> str:
    return "\n".join(block.text for block in blocks if isinstance(block, TextContent))


def test_local_files_server_requires_bounded_absolute_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="tuyệt đối"):
        create_server(Path("."))
    with pytest.raises(ValueError, match="filesystem root"):
        create_server(Path(tmp_path.anchor))


@pytest.mark.asyncio
async def test_local_files_server_reads_utf8_file_in_approved_root(tmp_path: Path):
    (tmp_path / "hello.txt").write_text("xin chào", encoding="utf-8")
    server = create_server(tmp_path)

    result = await server.call_tool("read_file", {"path": "hello.txt"})

    assert _text_output(result) == "xin chào"


@pytest.mark.asyncio
async def test_local_files_server_preserves_whitespace_in_file_name(tmp_path: Path):
    (tmp_path / " report.txt ").write_text("exact-name", encoding="utf-8")
    (tmp_path / "report.txt").write_text("different-name", encoding="utf-8")
    server = create_server(tmp_path)

    result = await server.call_tool("read_file", {"path": " report.txt "})

    assert _text_output(result) == "exact-name"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["../outside.txt", "/tmp/outside.txt", "\x00"])
async def test_local_files_server_rejects_invalid_paths(tmp_path: Path, path: str):
    server = create_server(tmp_path)

    with pytest.raises(ToolError, match="Đường dẫn|đường dẫn"):
        await server.call_tool("read_file", {"path": path})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [".env", ".env.local", "customer-token.txt", "private.key", "assistant.db"],
)
async def test_local_files_server_blocks_sensitive_file_names(tmp_path: Path, path: str):
    (tmp_path / path).write_text("not-a-real-secret", encoding="utf-8")
    server = create_server(tmp_path)

    with pytest.raises(ToolError, match="chính sách bảo mật"):
        await server.call_tool("read_file", {"path": path})


def test_local_files_server_rejects_sensitive_root_with_benign_file(tmp_path: Path):
    sensitive_root = tmp_path / "secrets"
    sensitive_root.mkdir()
    (sensitive_root / "config.txt").write_text("blocked", encoding="utf-8")

    with pytest.raises(ValueError, match="chính sách bảo mật"):
        create_server(sensitive_root)


@pytest.mark.asyncio
async def test_local_files_server_rejects_symlink_escape(tmp_path: Path):
    approved_root = tmp_path / "approved"
    approved_root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = approved_root / "link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink is not available on this platform")
    server = create_server(approved_root)

    with pytest.raises(ToolError, match="ngoài phạm vi"):
        await server.call_tool("read_file", {"path": "link.txt"})


def test_local_files_server_rejects_stale_root_identity(tmp_path: Path):
    approved_root = tmp_path / "approved"
    approved_root.mkdir()
    identity = approved_root.stat()
    moved_root = tmp_path / "moved"
    approved_root.rename(moved_root)
    approved_root.mkdir()

    with pytest.raises(ValueError, match="identity"):
        create_server(
            approved_root,
            expected_device=identity.st_dev,
            expected_inode=identity.st_ino,
        )


@pytest.mark.asyncio
async def test_local_files_server_keeps_bound_root_after_path_swap(tmp_path: Path):
    approved_root = tmp_path / "approved"
    approved_root.mkdir()
    (approved_root / "report.txt").write_text("bound-content", encoding="utf-8")
    identity = approved_root.stat()
    server = create_server(
        approved_root,
        expected_device=identity.st_dev,
        expected_inode=identity.st_ino,
    )
    moved_root = tmp_path / "moved"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "report.txt").write_text("outside-content", encoding="utf-8")
    approved_root.rename(moved_root)
    try:
        approved_root.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink is not available on this platform")

    result = await server.call_tool("read_file", {"path": "report.txt"})

    assert _text_output(result) == "bound-content"


@pytest.mark.asyncio
async def test_local_files_server_rejects_parent_symlink_inserted_after_binding(
    tmp_path: Path,
):
    approved_root = tmp_path / "approved"
    inside = approved_root / "inside"
    outside = tmp_path / "outside"
    inside.mkdir(parents=True)
    outside.mkdir()
    (inside / "report.txt").write_text("inside-content", encoding="utf-8")
    (outside / "report.txt").write_text("outside-content", encoding="utf-8")
    server = create_server(approved_root)
    moved_inside = approved_root / "moved-inside"
    inside.rename(moved_inside)
    try:
        inside.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink is not available on this platform")

    with pytest.raises(ToolError, match="ngoài phạm vi"):
        await server.call_tool("read_file", {"path": "inside/report.txt"})


@pytest.mark.asyncio
async def test_local_files_server_round_trip_over_stdio(tmp_path: Path):
    (tmp_path / "smoke.txt").write_text("stdio-ok", encoding="utf-8")
    config = MCPServerConfig(
        name="local_files",
        enabled=True,
        transport="stdio",
        command=sys.executable,
        args=["-m", "src.mcp.servers.local_files", str(tmp_path)],
        allowed_tools=["read_file"],
    )
    resolved = resolve_trusted_builtin_mcp(config, [tmp_path])
    assert resolved is not None
    connection = MCPConnection(resolved.config, resolved.binding)

    try:
        await connection.connect()
        assert [tool.name for tool in connection.tools] == ["read_file"]
        assert connection.tools[0].policy_binding is not None
        assert connection.tools[0].policy_binding.profile_id == BUILTIN_LOCAL_FILES_PROFILE
        assert await connection.call_tool("read_file", {"path": "smoke.txt"}) == "stdio-ok"
    finally:
        await connection.disconnect()
