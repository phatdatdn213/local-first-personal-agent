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
    resolve_trusted_builtin_mcp,
)
from src.tools.registry import ToolRegistry, create_mcp_manager
from src.tools.validation import ToolSchemaError


def _local_files_config(root: Path, *, name: str = "local_files") -> MCPServerConfig:
    return MCPServerConfig(
        name=name,
        enabled=True,
        transport="stdio",
        command=sys.executable,
        args=("-m", "src.mcp.servers.local_files", str(root)),
        allowed_tools=("read_file",),
    )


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
        assert configs[0].allowed_tools == ("safe_tool",)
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
    assert config.allowed_tools == ()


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
    assert info.policy_binding is None
    assert adapter.approval_scope({}) == "filesystem:read_file:abc123"


def test_forged_mcp_policy_binding_does_not_disable_egress_boundary(tmp_path: Path):
    resolved = resolve_trusted_builtin_mcp(
        _local_files_config(tmp_path),
        [tmp_path],
    )
    assert resolved is not None
    info = MCPToolInfo(
        server_name="forged",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint=resolved.binding.config_fingerprint,
        policy_binding=resolved.binding,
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
        def __init__(self, binding: Any) -> None:
            self.connection = Connection()
            self.binding = binding

        def get_connection_for_tool(self, _name: str) -> tuple[Connection, str]:
            return self.connection, "read_file"

        def verified_policy_binding(self, _info: MCPToolInfo) -> Any:
            return self.binding

    resolved = resolve_trusted_builtin_mcp(
        _local_files_config(tmp_path),
        [tmp_path],
    )
    assert resolved is not None
    manager = Manager(resolved.binding)
    info = MCPToolInfo(
        server_name="local_files",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint=resolved.binding.config_fingerprint,
        policy_binding=resolved.binding,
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
    scope = adapter.approval_scope({})
    assert "READ_FILE_ROOTS[1]" in scope
    assert tmp_path.name in scope
    assert resolved.binding.root_ref in scope
    assert resolved.binding.config_fingerprint in scope
    assert str(tmp_path) not in scope
    assert len(scope) <= 512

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
        def __init__(self, binding: Any) -> None:
            self.connection = Connection()
            self.binding = binding

        def verified_policy_binding(self, _info: MCPToolInfo) -> Any:
            return self.binding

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
                (
                    None,
                    [
                        ToolCall(
                            id="mcp-read",
                            name=tool_name,
                            arguments={"path": "report.txt"},
                        )
                    ],
                ),
                ("done", []),
            ]

        async def chat(
            self,
            messages: list[Message],
            tools: list[dict[str, Any]] | None = None,
        ) -> tuple[str | None, list[ToolCall]]:
            return self.responses.pop(0)

    approved_root = tmp_path / "approved"
    approved_root.mkdir()
    resolved = resolve_trusted_builtin_mcp(
        _local_files_config(approved_root),
        [tmp_path],
    )
    assert resolved is not None
    manager = Manager(resolved.binding)
    info = MCPToolInfo(
        server_name="local_files",
        name="read_file",
        description="Read",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        config_fingerprint=resolved.binding.config_fingerprint,
        policy_binding=resolved.binding,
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
    assert "Đọc tệp bằng kết nối mở rộng" in pending
    assert "report.txt" in pending
    assert "READ_FILE_ROOTS[1]" not in pending
    assert "/approved" not in pending
    assert adapter.name not in pending
    assert "privileged" not in pending
    assert "args=" not in pending
    assert manager.connection.calls == 0
    approval = agent.pending_approvals[0]
    assert approval["scope"] == adapter.approval_scope({"path": "report.txt"})
    assert approval["allow_always"] is False
    assert approval["presentation"]["title"] == "Đọc tệp bằng kết nối mở rộng"
    action_id = agent.pending_approvals[0]["id"]
    assert await agent.approve(action_id) == "done"
    assert manager.connection.calls == 1
    assert "không tồn tại" in await agent.approve(action_id)
    assert manager.connection.calls == 1


def test_only_code_owned_local_files_config_is_trusted(tmp_path: Path):
    trusted = _local_files_config(tmp_path)

    resolved = resolve_trusted_builtin_mcp(trusted, [tmp_path])
    assert resolved is not None
    assert is_trusted_builtin_mcp_config(trusted, [tmp_path])
    assert resolved.binding.profile_id == BUILTIN_LOCAL_FILES_PROFILE
    assert resolved.binding.canonical_root == tmp_path.resolve()
    assert resolved.binding.config_fingerprint == resolved.config.fingerprint
    assert (
        resolve_trusted_builtin_mcp(
            MCPServerConfig(
                name="local_files",
                enabled=False,
                command=sys.executable,
                args=("-m", "src.mcp.servers.local_files", str(tmp_path)),
                allowed_tools=("read_file",),
            ),
            [tmp_path],
        )
        is None
    )
    assert not is_trusted_builtin_mcp_config(
        MCPServerConfig(
            name="extra_tool",
            enabled=True,
            transport="stdio",
            command=sys.executable,
            args=["-m", "src.mcp.servers.local_files", str(tmp_path)],
            allowed_tools=["read_file", "other_tool"],
        ),
        [tmp_path],
    )
    assert not is_trusted_builtin_mcp_config(
        MCPServerConfig(
            name="arbitrary",
            enabled=True,
            transport="stdio",
            command="/bin/echo",
            args=["side-effect"],
            allowed_tools=["read_file"],
        ),
        [tmp_path],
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
        ),
        [tmp_path],
    )


def test_mcp_root_binding_uses_most_specific_allowed_root(tmp_path: Path):
    broad = tmp_path / "workspace"
    specific = broad / "company"
    configured = specific / "reports"
    configured.mkdir(parents=True)

    resolved = resolve_trusted_builtin_mcp(
        _local_files_config(configured),
        [broad, specific],
    )

    assert resolved is not None
    assert resolved.binding.read_root_index == 2
    assert resolved.binding.read_root_name == "company"
    assert resolved.binding.relative_subroot == "reports"
    assert resolved.config.args[2] == str(configured.resolve())


def test_mcp_root_binding_rejects_parent_sibling_and_missing_roots(tmp_path: Path):
    allowed = tmp_path / "allowed"
    child = allowed / "child"
    sibling = tmp_path / "allowed-evil"
    sensitive = tmp_path / "secrets"
    allowed.mkdir()
    child.mkdir()
    sibling.mkdir()
    sensitive.mkdir()

    assert resolve_trusted_builtin_mcp(_local_files_config(child), [allowed]) is not None
    assert resolve_trusted_builtin_mcp(_local_files_config(allowed), [child]) is None
    assert resolve_trusted_builtin_mcp(_local_files_config(sibling), [allowed]) is None
    assert (
        resolve_trusted_builtin_mcp(
            _local_files_config(sensitive),
            [tmp_path],
        )
        is None
    )
    assert (
        resolve_trusted_builtin_mcp(
            _local_files_config(tmp_path / "missing"),
            [allowed],
        )
        is None
    )
    assert resolve_trusted_builtin_mcp(_local_files_config(child), []) is None
    assert (
        resolve_trusted_builtin_mcp(
            _local_files_config(child),
            [Path(tmp_path.anchor)],
        )
        is None
    )
    file_root = tmp_path / "file.txt"
    file_root.write_text("not a directory", encoding="utf-8")
    assert resolve_trusted_builtin_mcp(_local_files_config(file_root), [tmp_path]) is None
    relative = MCPServerConfig(
        name="relative",
        enabled=True,
        transport="stdio",
        command=sys.executable,
        args=("-m", "src.mcp.servers.local_files", "."),
        allowed_tools=("read_file",),
    )
    assert resolve_trusted_builtin_mcp(relative, [tmp_path]) is None
    assert (
        resolve_trusted_builtin_mcp(
            _local_files_config(Path(tmp_path.anchor)),
            [Path(tmp_path.anchor)],
        )
        is None
    )
    malformed_name = MCPServerConfig(
        name=123,  # type: ignore[arg-type]
        enabled=True,
        command=sys.executable,
        args=("-m", "src.mcp.servers.local_files", str(child)),
        allowed_tools=("read_file",),
    )
    assert resolve_trusted_builtin_mcp(malformed_name, [allowed]) is None


def test_mcp_root_binding_canonicalizes_symlinks_and_blocks_escape(tmp_path: Path):
    allowed = tmp_path / "allowed"
    inside = allowed / "inside"
    outside = tmp_path / "outside"
    allowed.mkdir()
    inside.mkdir()
    outside.mkdir()
    inside_link = allowed / "inside-link"
    escape_link = allowed / "escape-link"
    try:
        inside_link.symlink_to(inside, target_is_directory=True)
        escape_link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink is not available on this platform")

    inside_resolution = resolve_trusted_builtin_mcp(
        _local_files_config(inside_link),
        [allowed],
    )

    assert inside_resolution is not None
    assert inside_resolution.binding.canonical_root == inside.resolve()
    assert inside_resolution.config.args[2] == str(inside.resolve())
    assert (
        resolve_trusted_builtin_mcp(
            _local_files_config(escape_link),
            [allowed],
        )
        is None
    )


def test_mcp_config_snapshots_mutable_constructor_inputs(tmp_path: Path):
    args = ["-m", "src.mcp.servers.local_files", str(tmp_path)]
    env: dict[str, str] = {}
    allowed_tools = ["read_file"]
    config = MCPServerConfig(
        name="local_files",
        enabled=True,
        transport="stdio",
        command=sys.executable,
        args=args,  # type: ignore[arg-type]
        env=env,  # type: ignore[arg-type]
        allowed_tools=allowed_tools,  # type: ignore[arg-type]
    )
    original_fingerprint = config.fingerprint

    args[2] = str(tmp_path / "other")
    env["PYTHONPATH"] = str(tmp_path)
    allowed_tools.append("other_tool")

    assert config.args[2] == str(tmp_path)
    assert config.env == ()
    assert config.allowed_tools == ("read_file",)
    assert config.fingerprint == original_fingerprint
    assert resolve_trusted_builtin_mcp(config, [tmp_path]) is not None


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
async def test_manager_blocks_builtin_root_outside_read_file_roots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    attempts = 0

    async def fake_connect(_connection: Any) -> None:
        nonlocal attempts
        attempts += 1

    monkeypatch.setattr("src.mcp.client.MCPConnection.connect", fake_connect)
    manager = MCPClientManager(
        [_local_files_config(outside)],
        allowed_local_roots=[allowed],
    )

    await manager.connect_all()

    assert attempts == 0
    assert manager.tools == []

    manager_without_roots = MCPClientManager([_local_files_config(outside)])
    await manager_without_roots.connect_all()
    assert attempts == 0


def test_bare_connection_does_not_infer_a_policy_binding(tmp_path: Path):
    connection = MCPConnection(_local_files_config(tmp_path))

    assert connection.policy_binding is None


@pytest.mark.asyncio
async def test_manager_launches_canonical_bound_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    allowed = tmp_path / "allowed"
    target = allowed / "target"
    allowed.mkdir()
    target.mkdir()
    alias = allowed / "alias"
    try:
        alias.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink is not available on this platform")
    launched: list[MCPConnection] = []

    async def fake_connect(connection: MCPConnection) -> None:
        launched.append(connection)

    monkeypatch.setattr("src.mcp.client.MCPConnection.connect", fake_connect)
    configs = [_local_files_config(alias)]
    manager = MCPClientManager(configs, allowed_local_roots=[allowed])
    configs.append(_local_files_config(tmp_path, name="late"))

    await manager.connect_all()

    assert len(launched) == 1
    assert launched[0].config.args[2] == str(target.resolve())
    assert launched[0].policy_binding is not None
    assert launched[0].policy_binding.canonical_root == target.resolve()


@pytest.mark.asyncio
async def test_adapter_fails_closed_when_bound_root_disappears(tmp_path: Path):
    allowed = tmp_path / "allowed"
    root = allowed / "root"
    root.mkdir(parents=True)
    resolved = resolve_trusted_builtin_mcp(
        _local_files_config(root),
        [allowed],
    )
    assert resolved is not None
    connection = MCPConnection(resolved.config, resolved.binding)
    info = MCPToolInfo(
        server_name=resolved.config.name,
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint=resolved.config.fingerprint,
        policy_binding=resolved.binding,
    )
    connection.tools = [info]
    manager = MCPClientManager([], allowed_local_roots=[allowed])
    manager._connections[resolved.config.name] = connection
    adapter = MCPToolAdapter(info, manager)

    assert not adapter.sends_data_external({})
    root.rmdir()
    assert adapter.sends_data_external({})
    with execution_authorization(
        ExecutionAuthorization(
            approval_id="stale-binding",
            risk=RiskLevel.PRIVILEGED,
            origin="interactive",
            tool_name=adapter.name,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            context_classification=DataClassification.LOCAL_ONLY,
            arguments_fingerprint=execution_arguments_fingerprint(adapter.name, {}),
        )
    ):
        result = await adapter.execute()

    assert not result.success
    assert "binding" in (result.error or "")


def test_mcp_approval_scope_escapes_control_characters_and_is_bounded(tmp_path: Path):
    allowed = tmp_path / ("allowed\n" + "a" * 140)
    root = allowed / ("reports\x1b" + "b" * 140)
    root.mkdir(parents=True)
    resolved = resolve_trusted_builtin_mcp(
        _local_files_config(root),
        [allowed],
    )
    assert resolved is not None

    class Manager:
        def verified_policy_binding(self, _info: MCPToolInfo) -> Any:
            return resolved.binding

    info = MCPToolInfo(
        server_name="local_files",
        name="read_file",
        description="Read",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint=resolved.config.fingerprint,
        policy_binding=resolved.binding,
    )
    scope = MCPToolAdapter(info, Manager()).approval_scope({})  # type: ignore[arg-type]

    assert "\n" not in scope
    assert "\x1b" not in scope
    assert "%A;" in scope
    assert "%1B;" in scope
    assert len(scope) <= 512


@pytest.mark.asyncio
async def test_create_mcp_manager_wires_config_loader_roots_and_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    allowed = tmp_path / "allowed"
    root = allowed / "reports"
    root.mkdir(parents=True)
    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "local_files": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": sys.executable,
                        "args": [
                            "-m",
                            "src.mcp.servers.local_files",
                            str(root),
                        ],
                        "allowedTools": ["read_file"],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    launched: list[MCPConnection] = []

    async def fake_connect(connection: MCPConnection) -> None:
        launched.append(connection)

    monkeypatch.setattr("src.mcp.client.MCPConnection.connect", fake_connect)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        mcp_config_path=config_path,
        read_file_roots=str(allowed),
        scheduler_enabled=False,
    )

    manager = await create_mcp_manager(settings)

    assert manager._allowed_local_roots == (allowed.resolve(),)
    assert len(launched) == 1
    assert launched[0].config.args[2] == str(root.resolve())
    assert launched[0].policy_binding is not None
    assert launched[0].policy_binding.relative_subroot == "reports"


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
