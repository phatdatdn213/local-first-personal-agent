"""Tests for MCP config."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from src.config.settings import Settings
from src.core.agent import create_agent
from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.execution import ExecutionAuthorization, execution_authorization
from src.core.types import DataClassification
from src.mcp.adapter import MCPToolAdapter
from src.mcp.client import MCPClientManager, MCPConnection, MCPToolInfo
from src.mcp.config import MCPServerConfig, is_trusted_builtin_mcp_config, load_mcp_config
from src.tools.registry import ToolRegistry
from src.tools.validation import ToolSchemaError


def test_load_mcp_config():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "mcp.json"
        path.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "demo": {
                            "enabled": True,
                            "transport": "stdio",
                            "command": "echo",
                            "args": ["hello"],
                            "allowedTools": ["safe_tool"],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        configs = load_mcp_config(path)
        assert len(configs) == 1
        assert configs[0].name == "demo"
        assert configs[0].command == "echo"
        assert configs[0].enabled
        assert configs[0].allowed_tools == ["safe_tool"]
        assert configs[0].fingerprint


def test_mcp_tool_naming():
    name = MCPClientManager.full_tool_name("filesystem", "read-file")
    assert name == "mcp_filesystem_read_file"
    bounded = MCPClientManager.full_tool_name("s" * 60, "t" * 60)
    assert len(bounded) == 64
    assert bounded != MCPClientManager.full_tool_name("s" * 60, "u" * 60)


def test_mcp_is_disabled_and_has_empty_allowlist_by_default(tmp_path: Path):
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "demo": {
                        "transport": "stdio",
                        "command": "server",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    config = load_mcp_config(path)[0]
    assert not config.enabled
    assert config.allowed_tools == []


def test_mcp_adapter_is_privileged_and_scope_binds_config():
    info = MCPToolInfo(
        server_name="filesystem",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint="abc123",
    )
    adapter = MCPToolAdapter(info, MCPClientManager([]))
    assert adapter.risk_for({}) == RiskLevel.PRIVILEGED
    assert adapter.sends_data_external({})
    assert adapter.approval_scope({}) == "filesystem:read_file:abc123"


@pytest.mark.asyncio
async def test_mcp_adapter_requires_interactive_privileged_authorization():
    class Connection:
        def __init__(self) -> None:
            self.calls = 0

        async def call_tool(self, _name: str, _arguments: dict[str, Any]) -> str:
            self.calls += 1
            return "ok"

    class Manager:
        def __init__(self) -> None:
            self.connection = Connection()

        def get_connection_for_tool(self, _name: str) -> tuple[Connection, str]:
            return self.connection, "read_file"

    manager = Manager()
    info = MCPToolInfo(
        server_name="local_files",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint="abc123",
    )
    adapter = MCPToolAdapter(info, manager)  # type: ignore[arg-type]
    policy = ToolExecutionPolicy()

    decision = policy.evaluate(adapter, {})
    tainted_decision = policy.evaluate(
        adapter,
        {},
        context_classification=DataClassification.LOCAL_ONLY,
    )
    remote_decision = ToolExecutionPolicy(remote_model=True).evaluate(adapter, {})
    assert decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert not decision.allow_always
    assert tainted_decision.outcome == PolicyOutcome.DENY
    assert remote_decision.outcome == PolicyOutcome.DENY

    direct_result = await adapter.execute()
    assert not direct_result.success
    assert manager.connection.calls == 0

    with execution_authorization(
        ExecutionAuthorization(
            approval_id="test-approval",
            risk=RiskLevel.PRIVILEGED,
            origin="interactive",
        )
    ):
        approved_result = await adapter.execute()
    assert approved_result.success
    assert manager.connection.calls == 1


def test_only_code_owned_local_files_config_is_trusted(tmp_path: Path):
    trusted = MCPServerConfig(
        name="local_files",
        enabled=True,
        transport="stdio",
        command=sys.executable,
        args=["-m", "src.mcp.servers.local_files", str(tmp_path)],
        allowed_tools=["read_file"],
    )

    assert is_trusted_builtin_mcp_config(trusted)
    assert not is_trusted_builtin_mcp_config(
        MCPServerConfig(
            name="arbitrary",
            enabled=True,
            transport="stdio",
            command="/bin/echo",
            args=["side-effect"],
            allowed_tools=["read_file"],
        )
    )
    assert not is_trusted_builtin_mcp_config(
        MCPServerConfig(
            name="env_override",
            enabled=True,
            transport="stdio",
            command=sys.executable,
            args=["-m", "src.mcp.servers.local_files", str(tmp_path)],
            env={"PYTHONPATH": str(tmp_path)},
            allowed_tools=["read_file"],
        )
    )


@pytest.mark.asyncio
async def test_manager_does_not_connect_untrusted_enabled_config(
    monkeypatch: pytest.MonkeyPatch,
):
    attempts = 0

    async def fake_connect(_connection: Any) -> None:
        nonlocal attempts
        attempts += 1

    monkeypatch.setattr("src.mcp.client.MCPConnection.connect", fake_connect)
    manager = MCPClientManager(
        [
            MCPServerConfig(
                name="arbitrary",
                enabled=True,
                transport="stdio",
                command="/bin/echo",
                args=["side-effect"],
                allowed_tools=["read_file"],
            )
        ]
    )

    await manager.connect_all()

    assert attempts == 0
    assert manager.tools == []


@pytest.mark.asyncio
async def test_connection_cleans_up_when_connect_is_cancelled(
    monkeypatch: pytest.MonkeyPatch,
):
    config = MCPServerConfig(name="test", command=sys.executable)
    target = MCPConnection(config)
    cleaned = False

    async def cancelled_connect() -> None:
        raise asyncio.CancelledError

    async def tracked_disconnect() -> None:
        nonlocal cleaned
        cleaned = True

    monkeypatch.setattr(target, "_connect", cancelled_connect)
    monkeypatch.setattr(target, "disconnect", tracked_disconnect)

    with pytest.raises(asyncio.CancelledError):
        await target.connect()

    assert cleaned


def test_malformed_mcp_config_fails_closed(tmp_path: Path):
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "bad-transport": {"enabled": True, "transport": "shell"},
                    "bad-args": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": "server",
                        "args": "not-a-list",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    assert load_mcp_config(path) == []


def test_mcp_config_rejects_unsafe_identifiers_and_url_schemes(tmp_path: Path):
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "unsafe name": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": "server",
                        "allowedTools": ["safe_tool"],
                    },
                    "unsafe_url": {
                        "enabled": True,
                        "transport": "http",
                        "url": "file:///tmp/socket",
                        "allowedTools": ["safe_tool"],
                    },
                    "unsafe_tool": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": "server",
                        "allowedTools": ["read/file"],
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    assert load_mcp_config(path) == []


@pytest.mark.asyncio
async def test_invalid_discovered_schema_disconnects_manager(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    class Manager:
        def __init__(self) -> None:
            self.tools = [
                MCPToolInfo(
                    server_name="demo",
                    name="unsafe",
                    description="invalid schema",
                    input_schema={
                        "type": "object",
                        "properties": {"value": {"$ref": "file:///tmp/untrusted"}},
                    },
                    config_fingerprint="fingerprint",
                )
            ]
            self.disconnected = False

        async def disconnect_all(self) -> None:
            self.disconnected = True

    manager = Manager()
    monkeypatch.setattr(
        "src.core.agent.create_services",
        lambda settings: (object(), object(), object()),
    )
    monkeypatch.setattr("src.core.agent.create_llm_provider", lambda settings: object())
    monkeypatch.setattr(
        "src.core.agent.create_default_registry",
        lambda *args: ToolRegistry(),
    )

    async def fake_manager(settings: Settings):
        return manager

    monkeypatch.setattr("src.core.agent.create_mcp_manager", fake_manager)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
    )

    with pytest.raises(ToolSchemaError):
        await create_agent(settings)

    assert manager.disconnected
