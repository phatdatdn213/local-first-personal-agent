"""Tests for the built-in local read-only MCP server."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent

from src.mcp.client import MCPConnection
from src.mcp.config import BUILTIN_LOCAL_FILES_PROFILE, MCPServerConfig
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
    connection = MCPConnection(config)

    try:
        await connection.connect()
        assert [tool.name for tool in connection.tools] == ["read_file"]
        assert connection.tools[0].policy_profile == BUILTIN_LOCAL_FILES_PROFILE
        assert await connection.call_tool("read_file", {"path": "smoke.txt"}) == "stdio-ok"
    finally:
        await connection.disconnect()
