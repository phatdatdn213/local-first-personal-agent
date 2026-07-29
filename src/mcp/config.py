"""MCP server configuration."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence
from urllib.parse import urlparse

from src.core.local_files import is_sensitive_path, is_within, resolve_allowed_roots

MCP_CONFIG_MAX_BYTES = 256 * 1024
MCP_MAX_SERVERS = 32
MCP_MAX_LIST_ITEMS = 128
_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
BUILTIN_LOCAL_FILES_PROFILE = "builtin.local_files.v2"
BUILTIN_LOCAL_FILES_POLICY_REVISION = 2
BUILTIN_LOCAL_FILES_MODULE = "src.mcp.servers.local_files"
BUILTIN_LOCAL_FILES_TOOL = "read_file"
BUILTIN_LOCAL_FILES_OPERATION = "local_file_read"
BUILTIN_LOCAL_FILES_CODE_ROOT = Path(__file__).resolve().parents[2]


def is_safe_mcp_identifier(value: object) -> bool:
    return isinstance(value, str) and bool(_IDENTIFIER.fullmatch(value))


@dataclass(frozen=True, slots=True)
class MCPServerConfig:
    name: str
    enabled: bool = False
    transport: str = "stdio"
    command: str | None = None
    args: tuple[str, ...] = field(default_factory=tuple)
    env: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    url: str | None = None
    allowed_tools: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        # Normalize direct constructor calls as well as parsed config so runtime
        # trust state cannot be changed through a retained list or dict.
        object.__setattr__(self, "args", tuple(self.args))
        if isinstance(self.env, dict):
            normalized_env = tuple(sorted(self.env.items()))
        else:
            normalized_env = tuple(sorted(self.env))
        object.__setattr__(self, "env", normalized_env)
        object.__setattr__(self, "allowed_tools", tuple(self.allowed_tools))

    @property
    def process_env(self) -> dict[str, str] | None:
        return dict(self.env) or None

    @property
    def fingerprint(self) -> str:
        payload = {
            "name": self.name,
            "enabled": self.enabled,
            "transport": self.transport,
            "command": self.command,
            "args": self.args,
            "env": dict(self.env),
            "url": self.url,
            "allowed_tools": self.allowed_tools,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class MCPPolicyBinding:
    """Immutable authority record for one code-owned MCP capability."""

    profile_id: str
    policy_revision: int
    operation: str
    canonical_root: Path
    root_device: int
    root_inode: int
    read_root_index: int
    read_root_name: str
    relative_subroot: str
    root_ref: str
    server_cwd: Path
    config_fingerprint: str


@dataclass(frozen=True, slots=True)
class ResolvedMCPServer:
    """Canonical launch config paired with the permission that authorized it."""

    config: MCPServerConfig
    binding: MCPPolicyBinding


def resolve_trusted_builtin_mcp(
    config: MCPServerConfig,
    allowed_read_roots: Sequence[Path],
) -> ResolvedMCPServer | None:
    """Bind the exact code-owned local-files server to READ_FILE_ROOTS."""

    if (
        config.enabled is not True
        or not is_safe_mcp_identifier(config.name)
        or config.transport != "stdio"
        or not isinstance(config.command, str)
        or not config.command
        or config.env
        or config.url is not None
        or config.allowed_tools != (BUILTIN_LOCAL_FILES_TOOL,)
        or len(config.args) != 3
        or config.args[:2] != ("-m", BUILTIN_LOCAL_FILES_MODULE)
        or not isinstance(config.args[2], str)
    ):
        return None

    command = Path(config.command)
    root = Path(config.args[2])
    if not command.is_absolute() or not root.is_absolute():
        return None
    try:
        trusted_python = Path(sys.executable).resolve(strict=True)
        configured_python = command.resolve(strict=True)
        configured_root = root.resolve(strict=True)
        root_stat = os.stat(configured_root, follow_symlinks=False)
    except (OSError, RuntimeError):
        return None
    if (
        configured_python != trusted_python
        or not stat.S_ISDIR(root_stat.st_mode)
        or configured_root.parent == configured_root
        or is_sensitive_path(configured_root)
    ):
        return None

    # A filesystem-root grant is too broad for a subprocess capability and can
    # also make the human-readable relative target equivalent to an absolute
    # path. Ignore it even if another built-in file tool was configured broadly.
    approved_roots = tuple(
        root for root in resolve_allowed_roots(allowed_read_roots) if root.parent != root
    )
    containing_roots = [
        (index, approved_root)
        for index, approved_root in enumerate(approved_roots, start=1)
        if is_within(configured_root, (approved_root,))
    ]
    if not containing_roots:
        return None

    # Overlapping READ_FILE_ROOTS are valid. Bind to the most specific root so
    # the approval target is stable and minimally broad; retain configured order
    # as the tie-breaker.
    read_root_index, read_root = min(
        containing_roots,
        key=lambda item: (-len(item[1].parts), item[0]),
    )
    relative = configured_root.relative_to(read_root)
    relative_subroot = relative.as_posix() if relative.parts else "."
    canonical_config = MCPServerConfig(
        name=config.name,
        enabled=config.enabled,
        transport=config.transport,
        # Preserve the active interpreter entrypoint (not its resolved binary)
        # so venv discovery remains intact, while still replacing any accepted
        # alias from config with the code-owned value.
        command=sys.executable,
        args=("-m", BUILTIN_LOCAL_FILES_MODULE, str(configured_root)),
        env=(),
        url=None,
        allowed_tools=(BUILTIN_LOCAL_FILES_TOOL,),
    )
    root_identity = f"{configured_root}\0{root_stat.st_dev}\0{root_stat.st_ino}".encode("utf-8")
    root_ref = hashlib.sha256(root_identity).hexdigest()[:12]
    binding = MCPPolicyBinding(
        profile_id=BUILTIN_LOCAL_FILES_PROFILE,
        policy_revision=BUILTIN_LOCAL_FILES_POLICY_REVISION,
        operation=BUILTIN_LOCAL_FILES_OPERATION,
        canonical_root=configured_root,
        root_device=root_stat.st_dev,
        root_inode=root_stat.st_ino,
        read_root_index=read_root_index,
        read_root_name=read_root.name or read_root.anchor,
        relative_subroot=relative_subroot,
        root_ref=root_ref,
        server_cwd=BUILTIN_LOCAL_FILES_CODE_ROOT,
        config_fingerprint=canonical_config.fingerprint,
    )
    return ResolvedMCPServer(config=canonical_config, binding=binding)


def is_trusted_builtin_mcp_config(
    config: MCPServerConfig,
    allowed_read_roots: Sequence[Path],
) -> bool:
    """Return whether config resolves to a bounded code-owned capability."""

    return resolve_trusted_builtin_mcp(config, allowed_read_roots) is not None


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
                args=tuple(args),
                env=tuple(env.items()),
                url=url,
                allowed_tools=tuple(allowed_tools),
            )
        )
    return configs
