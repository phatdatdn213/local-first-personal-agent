"""MCP server configuration."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

MCP_CONFIG_MAX_BYTES = 256 * 1024
MCP_MAX_SERVERS = 32
MCP_MAX_LIST_ITEMS = 128
_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
BUILTIN_LOCAL_FILES_PROFILE = "builtin.local_files.v1"
BUILTIN_LOCAL_FILES_MODULE = "src.mcp.servers.local_files"
BUILTIN_LOCAL_FILES_TOOL = "read_file"


def is_safe_mcp_identifier(value: str) -> bool:
    return bool(_IDENTIFIER.fullmatch(value))


@dataclass
class MCPServerConfig:
    name: str
    enabled: bool = False
    transport: str = "stdio"
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    allowed_tools: list[str] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        payload = {
            "name": self.name,
            "transport": self.transport,
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "url": self.url,
            "allowed_tools": self.allowed_tools,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()[:16]


def is_trusted_builtin_mcp_config(config: MCPServerConfig) -> bool:
    """Allow bootstrap only for the code-owned, read-only MCP server."""

    if (
        config.transport != "stdio"
        or not config.command
        or config.env
        or config.allowed_tools != [BUILTIN_LOCAL_FILES_TOOL]
        or len(config.args) != 3
        or config.args[:2] != ["-m", BUILTIN_LOCAL_FILES_MODULE]
    ):
        return False

    command = Path(config.command)
    root = Path(config.args[2])
    if not command.is_absolute() or not root.is_absolute():
        return False
    try:
        trusted_python = Path(sys.executable).resolve(strict=True)
        configured_python = command.resolve(strict=True)
        configured_root = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    return (
        configured_python == trusted_python
        and configured_root.is_dir()
        and configured_root.parent != configured_root
    )


def trusted_builtin_mcp_profile(
    config: MCPServerConfig,
    tool_name: str,
) -> str | None:
    """Resolve a policy profile from code-owned config and exact tool identity."""

    if tool_name == BUILTIN_LOCAL_FILES_TOOL and is_trusted_builtin_mcp_config(config):
        return BUILTIN_LOCAL_FILES_PROFILE
    return None


def load_mcp_config(path: Path) -> list[MCPServerConfig]:
    if not path.exists():
        return []

    try:
        if path.stat().st_size > MCP_CONFIG_MAX_BYTES:
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    if not isinstance(raw, dict):
        return []
    servers = raw.get("mcpServers", raw)
    if not isinstance(servers, dict):
        return []
    if len(servers) > MCP_MAX_SERVERS:
        return []
    configs: list[MCPServerConfig] = []

    for name, cfg in servers.items():
        if (
            not isinstance(name, str)
            or not is_safe_mcp_identifier(name)
            or not isinstance(cfg, dict)
        ):
            continue
        transport = cfg.get("transport", "stdio")
        command = cfg.get("command")
        args = cfg.get("args", [])
        env = cfg.get("env", {})
        url = cfg.get("url")
        allowed_tools = cfg.get("allowedTools", [])
        if transport not in {"stdio", "http"}:
            continue
        if command is not None and (
            not isinstance(command, str) or not command or len(command) > 4096
        ):
            continue
        if (
            not isinstance(args, list)
            or len(args) > MCP_MAX_LIST_ITEMS
            or not all(isinstance(item, str) and len(item) <= 4096 for item in args)
        ):
            continue
        if (
            not isinstance(env, dict)
            or len(env) > MCP_MAX_LIST_ITEMS
            or not all(
                isinstance(key, str)
                and is_safe_mcp_identifier(key)
                and isinstance(value, str)
                and len(value) <= 16_384
                for key, value in env.items()
            )
        ):
            continue
        if url is not None and (not isinstance(url, str) or len(url) > 2048):
            continue
        if (
            not isinstance(allowed_tools, list)
            or len(allowed_tools) > MCP_MAX_LIST_ITEMS
            or not all(
                isinstance(item, str) and is_safe_mcp_identifier(item) for item in allowed_tools
            )
        ):
            continue
        if transport == "stdio" and not command:
            continue
        if transport == "http":
            if not url:
                continue
            parsed_url = urlparse(url)
            if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
                continue
        configs.append(
            MCPServerConfig(
                name=name,
                enabled=cfg.get("enabled") is True,
                transport=transport,
                command=command,
                args=args,
                env=env,
                url=url,
                allowed_tools=allowed_tools,
            )
        )
    return configs
