"""Conversation isolation, bounded lifecycle, and API session routing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import RiskLevel, ToolExecutionPolicy
from src.core.observability import current_context
from src.core.sessions import (
    SessionCapacityError,
    SessionManager,
    SessionNotFoundError,
)
from src.core.types import (
    AgentInteractionResult,
    DataClassification,
    Message,
    Role,
    SessionMode,
    ToolCall,
    ToolResult,
)
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.base import Tool
from src.tools.registry import ToolRegistry


class FakeContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


class HistoryLLM(LLMProvider):
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        users = [message.content for message in messages if message.role == Role.USER]
        return "|".join(item or "" for item in users), []


def make_root_agent(
    tmp_path: Path,
    llm: LLMProvider | None = None,
    tools: list[Tool] | None = None,
) -> Agent:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
    )
    registry = ToolRegistry()
    for tool in tools or []:
        registry.register(tool)
    return Agent(
        llm=llm or HistoryLLM(),
        tools=registry,
        memory=SessionMemory(),
        context=FakeContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )


@pytest.mark.asyncio
async def test_sessions_never_share_conversation_history(tmp_path: Path):
    manager = SessionManager(make_root_agent(tmp_path), max_count=4, ttl_seconds=60)
    first_id = await manager.create()
    second_id = await manager.create()

    async with manager.lease(first_id) as first:
        assert (await first.agent.run_result("first-a")).response == "first-a"
    async with manager.lease(second_id) as second:
        assert (await second.agent.run_result("second-a")).response == "second-a"
    async with manager.lease(first_id) as first:
        assert (await first.agent.run_result("first-b")).response == "first-a|first-b"
    async with manager.lease(second_id) as second:
        assert (await second.agent.run_result("second-b")).response == "second-a|second-b"

    await manager.close()


@pytest.mark.asyncio
async def test_sessions_lock_modes_independently(tmp_path: Path):
    manager = SessionManager(make_root_agent(tmp_path), max_count=4, ttl_seconds=60)
    local_id = await manager.create()
    public_id = await manager.create()

    async with manager.lease(local_id) as local:
        local_result = await local.agent.run_result("private")
    async with manager.lease(public_id) as public:
        public_result = await public.agent.run_result(
            "public",
            session_mode=SessionMode.PUBLIC_RESEARCH,
        )

    assert local_result.session_mode == SessionMode.LOCAL_ASSISTANT
    assert local_result.effective_classification == DataClassification.LOCAL_ONLY
    assert public_result.session_mode == SessionMode.PUBLIC_RESEARCH
    assert public_result.effective_classification == DataClassification.PUBLIC

    async with manager.lease(local_id) as local:
        rejected = await local.agent.run_result(
            "switch",
            session_mode=SessionMode.PUBLIC_RESEARCH,
        )
    assert "Không thể đổi session mode" in rejected.response
    await manager.close()


class LocalWriteTool(Tool):
    name = "local_write"
    description = "approval isolation"
    parameters = {"type": "object", "properties": {}, "required": []}
    risk_level = RiskLevel.LOCAL_WRITE

    async def execute(self, **kwargs: Any) -> ToolResult:
        return ToolResult(success=True, output="written")


class ApprovalLLM(LLMProvider):
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        if messages[-1].role == Role.TOOL:
            return "resolved", []
        return None, [ToolCall(id="write-call", name="local_write", arguments={})]


@pytest.mark.asyncio
async def test_pending_approval_is_scoped_to_one_session(tmp_path: Path):
    manager = SessionManager(
        make_root_agent(tmp_path, ApprovalLLM(), [LocalWriteTool()]),
        max_count=4,
        ttl_seconds=60,
    )
    first_id = await manager.create()
    second_id = await manager.create()

    async with manager.lease(first_id) as first:
        pending_result = await first.agent.run_result("write")
        action_id = first.agent.pending_approvals[0]["id"]
    async with manager.lease(second_id) as second:
        assert second.agent.pending_approvals == []
        wrong_session = await second.agent.reject_result(action_id)
        assert "không tồn tại" in wrong_session.response
    async with manager.lease(first_id) as first:
        assert first.agent.pending_approvals[0]["id"] == action_id
        resolved_result = await first.agent.reject_result(action_id)
        assert resolved_result.run_id == pending_result.run_id
        assert resolved_result.trace_id != pending_result.trace_id

    await manager.close()


@pytest.mark.asyncio
async def test_session_ttl_and_capacity_are_enforced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    now = [100.0]
    monkeypatch.setattr("src.core.sessions.monotonic", lambda: now[0])
    manager = SessionManager(make_root_agent(tmp_path), max_count=1, ttl_seconds=10)
    session_id = await manager.create()

    async with manager.lease(session_id):
        with pytest.raises(SessionCapacityError):
            await manager.create()

    now[0] = 111.0
    with pytest.raises(SessionNotFoundError):
        async with manager.lease(session_id):
            pass
    assert manager.count == 0
    await manager.close()


@pytest.mark.asyncio
async def test_delete_waits_for_active_lease_and_blocks_new_leases(
    tmp_path: Path,
):
    manager = SessionManager(make_root_agent(tmp_path), max_count=2, ttl_seconds=60)
    session_id = await manager.create()

    async with manager.lease(session_id):
        assert await manager.delete(session_id)
        assert manager.count == 1
        with pytest.raises(SessionNotFoundError):
            async with manager.lease(session_id):
                pass

    assert manager.count == 0
    await manager.close()


class APISessionAgent:
    def __init__(self, session_ref: str) -> None:
        self._session_ref = session_ref
        self._history: list[str] = []
        self.pending_approvals: list[dict[str, Any]] = []

    async def run_result(
        self,
        message: str,
        *,
        session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT,
    ) -> AgentInteractionResult:
        self._history.append(message)
        trace = current_context()
        return AgentInteractionResult(
            response="|".join(self._history),
            finished=True,
            pending_approvals=(),
            run_id=f"run-{len(self._history)}",
            trace_id=trace.trace_id if trace else "missing",
            session_mode=session_mode,
            effective_classification=(
                DataClassification.LOCAL_ONLY
                if session_mode == SessionMode.LOCAL_ASSISTANT
                else DataClassification.PUBLIC
            ),
        )

    async def close(self) -> None:
        pass


class APIRootAgent:
    def __init__(self) -> None:
        self.approval_grants: list[dict[str, Any]] = []
        self.tools_registry = ToolRegistry()

    def fork_session(self, session_ref: str) -> APISessionAgent:
        return APISessionAgent(session_ref)

    async def close(self) -> None:
        pass


class FakeScheduler:
    async def stop(self) -> None:
        pass


def test_api_creates_and_routes_isolated_sessions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = APIRootAgent()

    async def fake_bootstrap(settings: Settings):
        return root, FakeScheduler()

    monkeypatch.setattr("src.interfaces.api.bootstrap", fake_bootstrap)
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="test",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        scheduler_enabled=False,
        api_auth_required=False,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        first = client.post("/chat", json={"message": "first"})
        second = client.post("/chat", json={"message": "second"})
        first_id = first.json()["session_id"]
        second_id = second.json()["session_id"]
        first_followup = client.post(
            "/chat",
            headers={"X-Session-ID": first_id},
            json={"message": "again"},
        )
        second_followup = client.post(
            "/chat",
            headers={"X-Session-ID": second_id},
            json={"message": "more"},
        )

    assert first_id != second_id
    assert first_followup.json()["response"] == "first|again"
    assert second_followup.json()["response"] == "second|more"
    assert first_followup.json()["session_mode"] == "local_assistant"
    assert first_followup.json()["effective_classification"] == "local_only"
    assert first_followup.headers["X-Trace-ID"] == first_followup.json()["trace_id"]


def test_dashboard_uses_per_tab_session_storage(
    tmp_path: Path,
    dashboard_assets,
):
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path,
        scheduler_enabled=False,
        api_auth_required=False,
    )
    with TestClient(create_app(settings)) as client:
        dashboard, scripts = dashboard_assets(client)

    assert "sessionStorage" in scripts
    assert "tro-li-session-id" in scripts
    assert "X-Session-ID" in scripts
    assert 'value="local_assistant" selected' in dashboard
    assert 'value="public_research"' in dashboard
    assert "session_mode" in scripts
