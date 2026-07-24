"""Tests for MCP config."""

import json
import tempfile
from pathlib import Path

import pytest

from src.config.settings import Settings
from src.core.agent import create_agent
from src.core.approval import RiskLevel
from src.mcp.adapter import MCPToolAdapter
from src.mcp.client import MCPClientManager, MCPToolInfo
from src.mcp.config import load_mcp_config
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
