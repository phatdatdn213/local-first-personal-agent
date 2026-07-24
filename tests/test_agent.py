"""Agent contract and approval tests without network or real user data."""

from __future__ import annotations

import json
from pathlib import Path
import stat
from typing import Any

import asyncio
import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.types import DataClassification, Message, ToolCall, ToolResult
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.base import Tool
from src.tools.builtin.echo import EchoTool
from src.tools.registry import ToolRegistry


class FakeContext:
    async def build_system_prompt(self, user_input: str) -> str:
        return "system"


class FakeLLM(LLMProvider):
    def __init__(
        self,
        responses: list[tuple[str | None, list[ToolCall]]],
    ) -> None:
        self.responses = responses
        self.requests: list[list[Message]] = []

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        self.requests.append(messages)
        return self.responses.pop(0)


class LocalWriteTool(Tool):
    name = "local_write"
    description = "Test local write"
    parameters = {
        "type": "object",
        "properties": {
            "content": {"type": "string"},
            "scope": {"type": "string"},
        },
        "required": [],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self) -> None:
        self.execute_count = 0

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return str(arguments.get("scope", "default"))

    async def execute(self, **kwargs: Any) -> ToolResult:
        self.execute_count += 1
        return ToolResult(success=True, output="written")


class PersistentLocalWriteTool(LocalWriteTool):
    name = "persistent_local_write"
    persistent_approval_revision = 1
    persistent_approval_scopes = frozenset({"scope-a", "scope-b"})

    def persistent_approval_scope(self, arguments: dict[str, Any]) -> str | None:
        return self.approval_scope(arguments)


class LocalReadTool(Tool):
    name = "local_read"
    description = "Test local read"
    parameters = {"type": "object", "properties": {}, "required": []}
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    async def execute(self, **kwargs: Any) -> ToolResult:
        return ToolResult(
            success=True,
            output="customer data",
            classification=DataClassification.LOCAL_ONLY,
        )


class ExternalTool(Tool):
    name = "external"
    description = "Test egress"
    parameters = {"type": "object", "properties": {}, "required": []}
    risk_level = RiskLevel.EXTERNAL
    external_data_transfer = True

    def __init__(self) -> None:
        self.execute_count = 0

    async def execute(self, **kwargs: Any) -> ToolResult:
        self.execute_count += 1
        return ToolResult(success=True, output="sent")


def make_agent(
    tmp_path: Path,
    llm: FakeLLM,
    tools: list[Tool],
) -> Agent:
    registry = ToolRegistry()
    for tool in tools:
        registry.register(tool)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        approval_grants_path=tmp_path / "approval_grants.json",
        scheduler_enabled=False,
    )
    return Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=FakeContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )


@pytest.mark.asyncio
async def test_agent_preserves_tool_call_transcript(tmp_path: Path):
    call = ToolCall(id="call-1", name="echo", arguments={"text": "hello"})
    llm = FakeLLM([(None, [call]), ("done", [])])
    agent = make_agent(tmp_path, llm, [EchoTool()])

    result = await agent.run("start")

    assert result == "done"
    assert len(llm.requests) == 2
    transcript = [message.to_dict() for message in llm.requests[1]]
    assert [item["role"] for item in transcript] == [
        "system",
        "user",
        "assistant",
        "tool",
    ]
    assert transcript[2]["tool_calls"][0]["id"] == "call-1"
    assert transcript[3]["tool_call_id"] == "call-1"
    assert transcript[3]["content"] == "hello"


@pytest.mark.asyncio
async def test_agent_completes_every_parallel_tool_result_before_model_resume(
    tmp_path: Path,
):
    calls = [
        ToolCall(id="call-1", name="echo", arguments={"text": "one"}),
        ToolCall(id="call-2", name="missing", arguments={}),
    ]
    llm = FakeLLM([(None, calls), ("done", [])])
    agent = make_agent(tmp_path, llm, [EchoTool()])

    assert await agent.run("start") == "done"

    transcript = [message.to_dict() for message in llm.requests[1]]
    assert [item["role"] for item in transcript[-3:]] == [
        "assistant",
        "tool",
        "tool",
    ]
    assert {item["tool_call_id"] for item in transcript[-2:]} == {
        "call-1",
        "call-2",
    }


@pytest.mark.asyncio
async def test_local_write_pauses_then_approve_once_is_single_use(tmp_path: Path):
    tool = LocalWriteTool()
    call = ToolCall(id="call-write", name=tool.name, arguments={})
    llm = FakeLLM([(None, [call]), ("complete", [])])
    agent = make_agent(tmp_path, llm, [tool])

    pending_text = await agent.run("write")

    assert "Cần phê duyệt" in pending_text
    assert tool.execute_count == 0
    assert len(llm.requests) == 1
    action_id = agent.pending_approvals[0]["id"]

    result = await agent.approve(action_id)

    assert result == "complete"
    assert tool.execute_count == 1
    replay = await agent.approve(action_id)
    assert "không tồn tại" in replay
    assert tool.execute_count == 1


@pytest.mark.asyncio
async def test_parallel_approvals_do_not_resume_model_until_all_resolved(
    tmp_path: Path,
):
    first = LocalWriteTool()

    class SecondLocalWrite(LocalWriteTool):
        name = "second_local_write"

    second = SecondLocalWrite()
    calls = [
        ToolCall(id="first", name=first.name, arguments={}),
        ToolCall(id="second", name=second.name, arguments={}),
    ]
    llm = FakeLLM([(None, calls), ("complete", [])])
    agent = make_agent(tmp_path, llm, [first, second])

    await agent.run("write twice")
    action_ids = [item["id"] for item in agent.pending_approvals]
    response = await agent.approve(action_ids[0])

    assert "Cần phê duyệt" in response
    assert len(llm.requests) == 1
    assert first.execute_count == 1
    assert second.execute_count == 0

    assert await agent.reject(action_ids[1]) == "complete"
    assert len(llm.requests) == 2


@pytest.mark.asyncio
async def test_always_allow_is_persisted_for_exact_local_scope(tmp_path: Path):
    tool = PersistentLocalWriteTool()
    call = ToolCall(
        id="call-write",
        name=tool.name,
        arguments={
            "content": "SECRET-ARGUMENT-MUST-NOT-PERSIST",
            "scope": "scope-a",
        },
    )
    llm = FakeLLM([(None, [call]), ("complete", [])])
    agent = make_agent(tmp_path, llm, [tool])
    await agent.run("write")
    assert agent.pending_approvals[0]["allow_always"] is True
    action_id = agent.pending_approvals[0]["id"]

    await agent.approve(action_id, always_allow=True)

    grants_path = tmp_path / "approval_grants.json"
    assert "SECRET-ARGUMENT" not in grants_path.read_text(encoding="utf-8")
    assert json.loads(grants_path.read_text(encoding="utf-8"))["version"] == 2
    assert stat.S_IMODE(grants_path.stat().st_mode) == 0o600
    policy = ToolExecutionPolicy(grants_path)
    decision = policy.evaluate(
        tool,
        {"content": "different", "scope": "scope-a"},
        origin="interactive",
    )
    assert decision.outcome.value == "allow"
    mismatch = policy.evaluate(tool, {"scope": "scope-b"}, origin="interactive")
    assert mismatch.outcome.value == "require_approval"
    background = policy.evaluate(tool, {"scope": "scope-a"}, origin="background")
    assert background.outcome.value == "deny"


@pytest.mark.asyncio
async def test_reject_records_tool_result_before_resuming(tmp_path: Path):
    tool = LocalWriteTool()
    call = ToolCall(id="call-write", name=tool.name, arguments={})
    llm = FakeLLM([(None, [call]), ("not written", [])])
    agent = make_agent(tmp_path, llm, [tool])
    await agent.run("write")
    action_id = agent.pending_approvals[0]["id"]

    result = await agent.reject(action_id)

    assert result == "not written"
    assert tool.execute_count == 0
    transcript = [message.to_dict() for message in llm.requests[1]]
    assert transcript[-1]["role"] == "tool"
    assert transcript[-1]["tool_call_id"] == "call-write"


@pytest.mark.asyncio
async def test_local_data_taint_hard_denies_external_tool(tmp_path: Path):
    local = LocalReadTool()
    external = ExternalTool()
    llm = FakeLLM(
        [
            (None, [ToolCall(id="read", name=local.name, arguments={})]),
            (None, [ToolCall(id="send", name=external.name, arguments={})]),
            ("blocked safely", []),
        ]
    )
    agent = make_agent(tmp_path, llm, [local, external])

    result = await agent.run("read then send")

    assert result == "blocked safely"
    assert external.execute_count == 0
    last_request = [message.to_dict() for message in llm.requests[-1]]
    assert "local-only" in last_request[-1]["content"]


@pytest.mark.asyncio
async def test_unclassified_tool_is_denied_without_execution(tmp_path: Path):
    class UnknownTool(Tool):
        name = "unknown"
        description = "No metadata"
        parameters = {"type": "object", "properties": {}, "required": []}

        def __init__(self) -> None:
            self.execute_count = 0

        async def execute(self, **kwargs: Any) -> ToolResult:
            self.execute_count += 1
            return ToolResult(success=True, output="unsafe")

    tool = UnknownTool()
    llm = FakeLLM(
        [
            (None, [ToolCall(id="unknown", name=tool.name, arguments={})]),
            ("denied", []),
        ]
    )
    agent = make_agent(tmp_path, llm, [tool])

    assert await agent.run("try") == "denied"
    assert tool.execute_count == 0


def test_persisted_policy_file_cannot_grant_external_action(tmp_path: Path):
    grants_path = tmp_path / "approval_grants.json"
    grants_path.write_text(
        json.dumps(
            {
                "version": 1,
                "grants": [
                    {
                        "tool_name": "external",
                        "scope": "default",
                        "risk": "external",
                        "origin": "interactive",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    tool = ExternalTool()

    decision = ToolExecutionPolicy(grants_path).evaluate(tool, {}, origin="interactive")

    assert decision.outcome == PolicyOutcome.REQUIRE_APPROVAL


@pytest.mark.asyncio
async def test_tool_execution_has_finite_timeout(tmp_path: Path):
    class SlowTool(Tool):
        name = "slow_tool"
        description = "never completes"
        parameters = {"type": "object", "properties": {}, "required": []}
        risk_level = RiskLevel.READ_ONLY

        async def execute(self, **kwargs: Any) -> ToolResult:
            await asyncio.Event().wait()
            return ToolResult(success=True, output="unexpected")

    tool = SlowTool()
    llm = FakeLLM(
        [
            (None, [ToolCall(id="slow", name=tool.name, arguments={})]),
            ("recovered", []),
        ]
    )
    agent = make_agent(tmp_path, llm, [tool])
    agent._settings.tool_execution_timeout_seconds = 0.01

    result = await agent.run("slow")

    assert result == "recovered"
    assert agent.state.steps[-1].tool_result is not None
    assert not agent.state.steps[-1].tool_result.success
