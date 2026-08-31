"""Integration tests for the optional delegation composition hook."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.agent import create_agent
from src.core.types import (
    DataClassification,
    Message,
    SessionMode,
    ToolCall,
)
from src.delegation import (
    AgentConnectorProfile,
    AgentConnectorRegistry,
    DelegationRequest,
    DelegationResult,
)
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider


class FakeLLM(LLMProvider):
    def __init__(
        self,
        responses: list[tuple[str | None, list[ToolCall]]],
    ) -> None:
        self._responses = responses
        self.tool_requests: list[list[dict[str, Any]] | None] = []

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        self.tool_requests.append(tools)
        return self._responses.pop(0)


class LocalConnector:
    def __init__(self) -> None:
        self.profile = AgentConnectorProfile(
            agent_id="local_helper",
            provider_id="in_process",
            display_name="Local Helper",
            description="Test connector chạy hoàn toàn local.",
        )
        self.requests: list[DelegationRequest] = []
        self.close_count = 0

    async def invoke(self, request: DelegationRequest) -> DelegationResult:
        self.requests.append(request)
        return DelegationResult(
            success=True,
            output="specialist result",
            classification=DataClassification.LOCAL_ONLY,
        )

    async def close(self) -> None:
        self.close_count += 1


def _settings(
    tmp_path: Path,
    *,
    tool_routing_enabled: bool = True,
) -> Settings:
    data_dir = tmp_path / "data"
    return Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="test-local-model",
        ollama_base_url="http://127.0.0.1:11434/v1",
        data_dir=data_dir,
        notes_dir=data_dir / "notes",
        approval_grants_path=data_dir / "approval_grants.json",
        scheduler_receipts_path=data_dir / "scheduler_receipts.json",
        mcp_config_path=tmp_path / "missing-mcp-config.json",
        rules_dir=tmp_path / "rules",
        skills_dir=tmp_path / "skills",
        read_file_roots=str(tmp_path),
        scheduler_enabled=False,
        tool_routing_enabled=tool_routing_enabled,
    )


@pytest.mark.asyncio
async def test_create_agent_without_registry_keeps_delegation_absent(
    tmp_path: Path,
) -> None:
    agent = await create_agent(_settings(tmp_path))
    try:
        assert not any(
            tool.name.startswith("delegate_agent_") for tool in agent.tools_registry.list_tools()
        )
    finally:
        await agent.close()


@pytest.mark.asyncio
async def test_create_agent_wires_connector_route_approval_and_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connector = LocalConnector()
    connector_registry = AgentConnectorRegistry()
    connector_registry.register(connector)
    tool_name = "delegate_agent_local_helper"
    llm = FakeLLM(
        [
            (
                None,
                [
                    ToolCall(
                        id="delegate-call",
                        name=tool_name,
                        arguments={"task": "Phân tích cục bộ nội dung này."},
                    )
                ],
            ),
            ("Đã nhận kết quả từ Agent chuyên biệt.", []),
        ]
    )
    monkeypatch.setattr("src.core.agent.create_llm_provider", lambda settings: llm)

    agent = await create_agent(
        _settings(tmp_path),
        connector_registry=connector_registry,
    )
    child = agent.fork_session("child")
    try:
        pending = await agent.run(
            "Gọi agent local_helper để phân tích cục bộ nội dung này.",
            session_mode=SessionMode.LOCAL_ASSISTANT,
        )

        assert "Cần phê duyệt" in pending
        assert connector.requests == []
        assert [item["function"]["name"] for item in (llm.tool_requests[0] or [])] == [tool_name]
        approval = agent.pending_approvals[0]
        assert approval["tool"] == tool_name
        assert approval["risk"] == "privileged"
        assert approval["scope"] == "agent:local_helper:provider:in_process"
        assert approval["allow_always"] is False
        assert approval["presentation"]["title"] == ("Gửi yêu cầu tới Agent được kết nối")
        assert "Phân tích cục bộ nội dung này." in {
            field["value"] for field in approval["presentation"]["fields"]
        }
        assert tool_name not in pending
        assert approval["scope"] not in pending

        response = await agent.approve(approval["id"])

        assert response == "Đã nhận kết quả từ Agent chuyên biệt."
        assert len(connector.requests) == 1
        assert connector.requests[0].task == "Phân tích cục bộ nội dung này."
        assert connector.requests[0].delegation_depth == 1

        await child.close()
        assert connector.close_count == 0
    finally:
        await agent.close()

    assert connector.close_count == 1


@pytest.mark.asyncio
async def test_connector_disappears_when_deterministic_routing_is_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connector = LocalConnector()
    connector_registry = AgentConnectorRegistry()
    connector_registry.register(connector)
    llm = FakeLLM([("Không delegation.", [])])
    monkeypatch.setattr("src.core.agent.create_llm_provider", lambda settings: llm)
    agent = await create_agent(
        _settings(tmp_path, tool_routing_enabled=False),
        connector_registry=connector_registry,
    )
    try:
        response = await agent.run(
            "Yêu cầu bình thường không chỉ định Agent.",
            session_mode=SessionMode.LOCAL_ASSISTANT,
        )

        advertised_names = {item["function"]["name"] for item in (llm.tool_requests[0] or [])}
        assert response == "Không delegation."
        assert "delegate_agent_local_helper" not in advertised_names
        assert connector.requests == []
    finally:
        await agent.close()


@pytest.mark.asyncio
async def test_create_agent_cleans_connectors_and_mcp_after_late_setup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeMCPManager:
        tools: list[object] = []

        def __init__(self) -> None:
            self.disconnect_count = 0

        async def disconnect_all(self) -> None:
            self.disconnect_count += 1

    connector = LocalConnector()
    connector_registry = AgentConnectorRegistry()
    connector_registry.register(connector)
    manager = FakeMCPManager()

    async def fake_create_mcp_manager(settings: Settings) -> FakeMCPManager:
        return manager

    def fail_context(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("context setup failed")

    monkeypatch.setattr(
        "src.core.agent.create_mcp_manager",
        fake_create_mcp_manager,
    )
    monkeypatch.setattr("src.core.agent.ContextBuilder", fail_context)

    with pytest.raises(RuntimeError, match="context setup failed"):
        await create_agent(
            _settings(tmp_path),
            connector_registry=connector_registry,
        )

    assert connector.close_count == 1
    assert manager.disconnect_count == 1


def test_fastapi_composition_root_accepts_connector_registry(tmp_path: Path) -> None:
    connector = LocalConnector()
    connector_registry = AgentConnectorRegistry()
    connector_registry.register(connector)
    app = create_app(
        _settings(tmp_path),
        connector_registry=connector_registry,
    )

    with TestClient(app):
        names = {tool.name for tool in app.state.agent.tools_registry.list_tools()}
        assert "delegate_agent_local_helper" in names
        assert connector.close_count == 0

    assert connector.close_count == 1
