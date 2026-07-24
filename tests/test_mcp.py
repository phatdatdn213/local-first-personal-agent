"""Tests for MCP config."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from src.config.settings import Settings
from src.core.agent import Agent, create_agent
from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.execution import (
    ExecutionAuthorization,
    execution_arguments_fingerprint,
    execution_authorization,
)
from src.core.types import DataClassification, Message, SessionMode, ToolCall
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.mcp.adapter import MCPToolAdapter
from src.mcp.client import MCPClientManager, MCPConnection, MCPToolInfo
from src.mcp.config import (
    BUILTIN_LOCAL_FILES_PROFILE,
    MCPServerConfig,
    is_trusted_builtin_mcp_config,
    load_mcp_config,
    trusted_builtin_mcp_profile,
)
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


def test_mcp_fingerprint_binds_exact_allowed_tools():
    base = MCPServerConfig(
        name="demo",
        enabled=True,
        transport="stdio",
        command="/bin/example",
        allowed_tools=["read_file"],
    )
    changed_allowlist = MCPServerConfig(
        name="demo",
        enabled=True,
        transport="stdio",
        command="/bin/example",
        allowed_tools=["read_file", "other_tool"],
    )

    assert base.fingerprint != changed_allowlist.fingerprint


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
    assert info.policy_profile is None
    assert adapter.approval_scope({}) == "filesystem:read_file:abc123"


def test_forged_mcp_policy_profile_does_not_disable_egress_boundary():
    info = MCPToolInfo(
        server_name="forged",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint="forged",
        policy_profile=BUILTIN_LOCAL_FILES_PROFILE,
    )

    adapter = MCPToolAdapter(info, MCPClientManager([]))

    assert adapter.sends_data_external({})


@pytest.mark.asyncio
async def test_trusted_builtin_mcp_is_non_egress_but_still_requires_authorization(
    tmp_path: Path,
):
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

        def verified_policy_profile(self, _info: MCPToolInfo) -> str:
            return BUILTIN_LOCAL_FILES_PROFILE

    manager = Manager()
    config = MCPServerConfig(
        name="local_files",
        enabled=True,
        transport="stdio",
        command=sys.executable,
        args=["-m", "src.mcp.servers.local_files", str(tmp_path)],
        allowed_tools=["read_file"],
    )
    profile = trusted_builtin_mcp_profile(config, "read_file")
    assert profile == BUILTIN_LOCAL_FILES_PROFILE
    info = MCPToolInfo(
        server_name="local_files",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint="abc123",
        policy_profile=profile,
    )
    adapter = MCPToolAdapter(info, manager)  # type: ignore[arg-type]
    policy = ToolExecutionPolicy()

    decision = policy.evaluate(adapter, {})
    tainted_decision = policy.evaluate(
        adapter,
        {},
        context_classification=DataClassification.LOCAL_ONLY,
    )
    public_research_decision = policy.evaluate(
        adapter,
        {},
        session_mode=SessionMode.PUBLIC_RESEARCH,
    )
    remote_decision = ToolExecutionPolicy(remote_model=True).evaluate(adapter, {})
    assert decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert not decision.allow_always
    assert not adapter.sends_data_external({})
    assert tainted_decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert public_research_decision.outcome == PolicyOutcome.DENY
    assert remote_decision.outcome == PolicyOutcome.DENY

    direct_result = await adapter.execute()
    assert not direct_result.success
    assert direct_result.classification == DataClassification.LOCAL_ONLY
    assert manager.connection.calls == 0

    with execution_authorization(
        ExecutionAuthorization(
            approval_id="wrong-arguments",
            risk=RiskLevel.PRIVILEGED,
            origin="interactive",
            tool_name=adapter.name,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            context_classification=DataClassification.LOCAL_ONLY,
            arguments_fingerprint=execution_arguments_fingerprint(
                adapter.name,
                {"path": "different"},
            ),
        )
    ):
        mismatched_result = await adapter.execute()
    assert not mismatched_result.success
    assert manager.connection.calls == 0

    with execution_authorization(
        ExecutionAuthorization(
            approval_id="test-approval",
            risk=RiskLevel.PRIVILEGED,
            origin="interactive",
            tool_name=adapter.name,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            context_classification=DataClassification.LOCAL_ONLY,
            arguments_fingerprint=execution_arguments_fingerprint(adapter.name, {}),
        )
    ):
        approved_result = await adapter.execute()
    assert approved_result.success
    assert approved_result.classification == DataClassification.LOCAL_ONLY
    assert manager.connection.calls == 1


@pytest.mark.asyncio
async def test_agent_mcp_approve_once_executes_exactly_once(tmp_path: Path):
    class Connection:
        def __init__(self) -> None:
            self.calls = 0

        async def call_tool(self, _name: str, _arguments: dict[str, Any]) -> str:
            self.calls += 1
            return "local file result"

    class Manager:
        def __init__(self) -> None:
            self.connection = Connection()

        def verified_policy_profile(self, _info: MCPToolInfo) -> str:
            return BUILTIN_LOCAL_FILES_PROFILE

        def get_connection_for_tool(self, _name: str) -> tuple[Connection, str]:
            return self.connection, "read_file"

    class Context:
        async def build_system_prompt(
            self,
            user_input: str,
            *,
            include_local_context: bool = True,
        ) -> str:
            return "system"

    class LLM(LLMProvider):
        def __init__(self, tool_name: str) -> None:
            self.responses = [
                (None, [ToolCall(id="mcp-read", name=tool_name, arguments={})]),
                ("done", []),
            ]

        async def chat(
            self,
            messages: list[Message],
            tools: list[dict[str, Any]] | None = None,
        ) -> tuple[str | None, list[ToolCall]]:
            return self.responses.pop(0)

    manager = Manager()
    info = MCPToolInfo(
        server_name="local_files",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}, "required": []},
        config_fingerprint="trusted",
        policy_profile=BUILTIN_LOCAL_FILES_PROFILE,
    )
    adapter = MCPToolAdapter(info, manager)  # type: ignore[arg-type]
    registry = ToolRegistry()
    registry.register(adapter)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
    )
    agent = Agent(
        llm=LLM(adapter.name),
        tools=registry,
        memory=SessionMemory(),
        context=Context(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(),
    )

    pending = await agent.run("read local file")

    assert "Cần phê duyệt" in pending
    assert manager.connection.calls == 0
    action_id = agent.pending_approvals[0]["id"]
    assert await agent.approve(action_id) == "done"
    assert manager.connection.calls == 1
    assert "không tồn tại" in await agent.approve(action_id)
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
    assert trusted_builtin_mcp_profile(trusted, "read_file") == (BUILTIN_LOCAL_FILES_PROFILE)
    assert trusted_builtin_mcp_profile(trusted, "other_tool") is None
    assert not is_trusted_builtin_mcp_config(
        MCPServerConfig(
            name="extra_tool",
            enabled=True,
            transport="stdio",
            command=sys.executable,
            args=["-m", "src.mcp.servers.local_files", str(tmp_path)],
            allowed_tools=["read_file", "other_tool"],
        )
    )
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
