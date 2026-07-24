"""MCP client — kết nối và gọi tools từ MCP servers."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from src.mcp.config import (
    BUILTIN_LOCAL_FILES_TOOL,
    MCPPolicyBinding,
    MCPServerConfig,
    is_safe_mcp_identifier,
    resolve_trusted_builtin_mcp,
)

logger = logging.getLogger(__name__)
MCP_TIMEOUT_SECONDS = 30
MCP_MAX_OUTPUT_CHARS = 32_000
MCP_MAX_TOOLS_PER_SERVER = 128
MCP_MAX_DESCRIPTION_CHARS = 2_000


@dataclass
class MCPToolInfo:
    server_name: str
    name: str
    description: str
    input_schema: dict[str, Any]
    config_fingerprint: str
    policy_binding: MCPPolicyBinding | None = None


def _tool_full_name(server_name: str, tool_name: str) -> str:
    safe_server = server_name.replace("-", "_").replace(" ", "_")
    safe_tool = tool_name.replace("-", "_").replace(" ", "_")
    full_name = f"mcp_{safe_server}_{safe_tool}"
    if len(full_name) <= 64:
        return full_name
    digest = hashlib.sha256(full_name.encode("utf-8")).hexdigest()[:8]
    return f"{full_name[:55]}_{digest}"


def _extract_tool_output(result: Any) -> str:
    if getattr(result, "isError", False):
        parts = []
        for block in result.content or []:
            if isinstance(block, TextContent):
                parts.append(block.text)
        return "Lỗi MCP: " + (" ".join(parts) or "unknown error")

    parts = []
    for block in result.content or []:
        if isinstance(block, TextContent):
            parts.append(block.text)
    if parts:
        return "\n".join(parts)
    if hasattr(result, "structuredContent") and result.structuredContent:
        return str(result.structuredContent)
    return "(không có output)"


class MCPConnection:
    def __init__(
        self,
        config: MCPServerConfig,
        policy_binding: MCPPolicyBinding | None = None,
    ) -> None:
        if policy_binding is not None and policy_binding.config_fingerprint != config.fingerprint:
            raise ValueError("MCP policy binding không khớp launch config.")
        self.config = config
        self.policy_binding = policy_binding
        self._stdio_ctx: AbstractAsyncContextManager[Any] | None = None
        self._session_ctx: AbstractAsyncContextManager[ClientSession] | None = None
        self._errlog: TextIO | None = None
        self.session: ClientSession | None = None
        self.tools: list[MCPToolInfo] = []

    async def connect(self) -> None:
        try:
            await self._connect()
        except BaseException:
            cleanup = asyncio.create_task(self.disconnect())
            with suppress(BaseException):
                await asyncio.shield(cleanup)
            raise

    async def _connect(self) -> None:
        if self.config.transport == "stdio":
            if not self.config.command:
                raise ValueError(f"MCP server '{self.config.name}' thiếu command")
            process_args = list(self.config.args)
            process_cwd: str | None = None
            if self.policy_binding is not None:
                process_args.extend(
                    [
                        "--expected-device",
                        str(self.policy_binding.root_device),
                        "--expected-inode",
                        str(self.policy_binding.root_inode),
                    ]
                )
                process_cwd = str(self.policy_binding.server_cwd)
            params = StdioServerParameters(
                command=self.config.command,
                args=process_args,
                env=self.config.process_env,
                cwd=process_cwd,
            )
            self._errlog = open(os.devnull, "w", encoding="utf-8")
            stdio_ctx = stdio_client(
                params,
                errlog=self._errlog,
            )
            self._stdio_ctx = stdio_ctx
            async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
                read, write = await stdio_ctx.__aenter__()
                session_ctx = ClientSession(read, write)
                self._session_ctx = session_ctx
                session = await session_ctx.__aenter__()
                self.session = session
                await session.initialize()
        elif self.config.transport == "http":
            if not self.config.url:
                raise ValueError(f"MCP server '{self.config.name}' thiếu url")
            from mcp.client.streamable_http import streamablehttp_client

            http_ctx = streamablehttp_client(self.config.url)
            self._stdio_ctx = http_ctx
            async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
                read, write, _ = await http_ctx.__aenter__()
                session_ctx = ClientSession(read, write)
                self._session_ctx = session_ctx
                session = await session_ctx.__aenter__()
                self.session = session
                await session.initialize()
        else:
            raise ValueError(f"Transport không hỗ trợ: {self.config.transport}")

        session = self.session
        if session is None:
            raise RuntimeError("MCP session chưa kết nối")
        async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
            response = await session.list_tools()
        self.tools = [
            MCPToolInfo(
                server_name=self.config.name,
                name=t.name,
                description=(t.description or "")[:MCP_MAX_DESCRIPTION_CHARS],
                input_schema=t.inputSchema or {"type": "object", "properties": {}},
                config_fingerprint=self.config.fingerprint,
                policy_binding=(
                    self.policy_binding if t.name == BUILTIN_LOCAL_FILES_TOOL else None
                ),
            )
            for t in response.tools[:MCP_MAX_TOOLS_PER_SERVER]
            if (
                isinstance(t.name, str)
                and is_safe_mcp_identifier(t.name)
                and t.name in self.config.allowed_tools
            )
        ]

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if not self.session:
            raise RuntimeError("MCP session chưa kết nối")
        async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
            result = await self.session.call_tool(tool_name, arguments=arguments)
        output = _extract_tool_output(result)
        if len(output) > MCP_MAX_OUTPUT_CHARS:
            return output[:MCP_MAX_OUTPUT_CHARS] + "\n... (truncated)"
        return output

    async def disconnect(self) -> None:
        if self._session_ctx:
            with suppress(Exception):
                async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
                    await self._session_ctx.__aexit__(None, None, None)
            self._session_ctx = None
            self.session = None
        if self._stdio_ctx:
            with suppress(Exception):
                async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
                    await self._stdio_ctx.__aexit__(None, None, None)
            self._stdio_ctx = None
        if self._errlog:
            with suppress(Exception):
                self._errlog.close()
            self._errlog = None


class MCPClientManager:
    def __init__(
        self,
        configs: list[MCPServerConfig],
        allowed_local_roots: list[Path] | tuple[Path, ...] = (),
    ) -> None:
        self._configs = tuple(configs)
        self._allowed_local_roots = tuple(allowed_local_roots)
        self._connections: dict[str, MCPConnection] = {}

    @property
    def tools(self) -> list[MCPToolInfo]:
        result: list[MCPToolInfo] = []
        for conn in self._connections.values():
            result.extend(conn.tools)
        return result

    async def connect_all(self) -> None:
        for cfg in self._configs:
            if not cfg.enabled or not cfg.allowed_tools:
                continue
            resolved = resolve_trusted_builtin_mcp(
                cfg,
                self._allowed_local_roots,
            )
            if resolved is None:
                logger.warning(
                    "MCP connect blocked untrusted server_ref=%s",
                    cfg.fingerprint,
                )
                continue
            conn = MCPConnection(resolved.config, resolved.binding)
            try:
                await conn.connect()
                self._connections[cfg.name] = conn
                logger.info(
                    "MCP connected server_ref=%s tools=%d",
                    cfg.fingerprint,
                    len(conn.tools),
                )
            except Exception:
                await conn.disconnect()
                logger.warning("MCP connect failed server_ref=%s", cfg.fingerprint)

    async def disconnect_all(self) -> None:
        for conn in self._connections.values():
            with suppress(Exception):
                await conn.disconnect()
        self._connections.clear()

    def get_connection_for_tool(self, full_name: str) -> tuple[MCPConnection, str] | None:
        for conn in self._connections.values():
            for tool in conn.tools:
                if _tool_full_name(conn.config.name, tool.name) == full_name:
                    return conn, tool.name
        return None

    def verified_policy_binding(self, info: MCPToolInfo) -> MCPPolicyBinding | None:
        """Return authority only for the exact tool from the bound live connection."""

        for conn in self._connections.values():
            if (
                any(candidate is info for candidate in conn.tools)
                and info.config_fingerprint == conn.config.fingerprint
                and info.policy_binding is not None
                and info.policy_binding == conn.policy_binding
            ):
                resolved = resolve_trusted_builtin_mcp(
                    conn.config,
                    self._allowed_local_roots,
                )
                if (
                    resolved is not None
                    and resolved.config == conn.config
                    and resolved.binding == info.policy_binding
                ):
                    return resolved.binding
        return None

    @staticmethod
    def full_tool_name(server_name: str, tool_name: str) -> str:
        return _tool_full_name(server_name, tool_name)
