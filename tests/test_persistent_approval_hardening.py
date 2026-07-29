"""Persistent approval and per-run replay hardening tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import stat
from typing import Any

import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.types import (
    DataClassification,
    Message,
    ToolBatchRejectionCode,
    ToolCall,
    ToolResult,
)
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.memory.store import DataStore
from src.tools.base import Tool
from src.tools.builtin.todo_tools import AddTodoTool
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

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        return self.responses.pop(0)


class DefaultLocalWriteTool(Tool):
    name = "default_local_write"
    description = "Test non-persistent local write"
    parameters = {
        "type": "object",
        "properties": {
            "content": {"type": "string"},
            "scope": {"type": "string"},
        },
        "required": ["content"],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, *, succeed: bool = True) -> None:
        self.execute_count = 0
        self.call_arguments: list[dict[str, Any]] = []
        self.succeed = succeed

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return str(arguments.get("scope", "scope-a"))

    async def execute(self, **kwargs: Any) -> ToolResult:
        self.execute_count += 1
        self.call_arguments.append(dict(kwargs))
        if not self.succeed:
            return ToolResult(success=False, output="", error="expected failure")
        return ToolResult(success=True, output="written")


class PersistentLocalWriteTool(DefaultLocalWriteTool):
    name = "persistent_local_write"
    persistent_approval_revision = 1
    persistent_approval_scopes = frozenset({"scope-a", "scope-b"})

    def persistent_approval_scope(self, arguments: dict[str, Any]) -> str | None:
        return self.approval_scope(arguments)


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        approval_grants_path=tmp_path / "approval_grants.json",
        scheduler_enabled=False,
    )


def make_agent(
    tmp_path: Path,
    llm: FakeLLM,
    tools: list[Tool],
    *,
    policy: ToolExecutionPolicy | None = None,
) -> Agent:
    registry = ToolRegistry()
    for tool in tools:
        registry.register(tool)
    settings = make_settings(tmp_path)
    return Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=FakeContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=policy or ToolExecutionPolicy(settings.approval_grants_path),
    )


def persist_grant(
    policy: ToolExecutionPolicy,
    tool: PersistentLocalWriteTool,
    arguments: dict[str, Any],
) -> None:
    decision = policy.evaluate(tool, arguments)
    assert decision.allow_always
    assert decision.persistent_scope is not None
    assert decision.policy_revision is not None
    policy.grant_always(
        tool,
        arguments,
        approved_scope=decision.persistent_scope,
        approved_revision=decision.policy_revision,
    )


@pytest.mark.asyncio
async def test_default_local_write_rejects_forged_always_request(tmp_path: Path):
    tool = DefaultLocalWriteTool()
    call = ToolCall(
        id="write",
        name=tool.name,
        arguments={"content": "one", "scope": "scope-a"},
    )
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    pending = await agent.run_result("write")

    assert len(pending.pending_approvals) == 1
    assert pending.pending_approvals[0]["allow_always"] is False
    action_id = pending.pending_approvals[0]["id"]

    forged = await agent.approve_result(action_id, always_allow=True)

    assert "Không thể cấp quyền tự động lâu dài" in forged.response
    assert len(forged.pending_approvals) == 1
    assert tool.execute_count == 0
    assert not (tmp_path / "approval_grants.json").exists()

    assert await agent.approve(action_id, always_allow=False) == "done"
    assert tool.execute_count == 1


@pytest.mark.asyncio
async def test_mutating_public_approval_preview_cannot_change_pending_action(
    tmp_path: Path,
) -> None:
    tool = DefaultLocalWriteTool()
    original_arguments = {"content": "approved-content", "scope": "scope-a"}
    call = ToolCall(
        id="write",
        name=tool.name,
        arguments=original_arguments,
    )
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    await agent.run("write")
    preview = agent.pending_approvals[0]
    preview["arguments"]["content"] = "tampered-content"
    preview["arguments"]["scope"] = "scope-b"
    preview["presentation"]["title"] = "Mô tả bị sửa"

    fresh_preview = agent.pending_approvals[0]
    assert fresh_preview["arguments"] == original_arguments
    assert fresh_preview["presentation"]["title"] != "Mô tả bị sửa"

    assert await agent.approve(preview["id"]) == "done"
    assert tool.call_arguments == [original_arguments]


@pytest.mark.asyncio
async def test_persistent_grant_is_v2_scoped_and_saved_after_success(tmp_path: Path):
    tool = PersistentLocalWriteTool()
    arguments = {
        "content": "SECRET-ARGUMENT-MUST-NOT-PERSIST",
        "scope": "scope-a",
    }
    call = ToolCall(id="write", name=tool.name, arguments=arguments)
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    await agent.run("write")
    action = agent.pending_approvals[0]
    assert action["allow_always"] is True
    assert action["persistent_scope"] == "scope-a"
    assert action["policy_revision"] == 1
    await agent.approve(action["id"], always_allow=True)

    grants_path = tmp_path / "approval_grants.json"
    raw_text = grants_path.read_text(encoding="utf-8")
    payload = json.loads(raw_text)
    assert payload["version"] == 2
    assert payload["grants"][0]["policy_revision"] == 1
    assert "SECRET-ARGUMENT" not in raw_text
    assert stat.S_IMODE(grants_path.stat().st_mode) == 0o600
    assert tool.execute_count == 1

    policy = ToolExecutionPolicy(grants_path)
    allowed = policy.evaluate(
        tool,
        {"content": "different", "scope": "scope-a"},
        origin="interactive",
    )
    mismatch = policy.evaluate(
        tool,
        {"content": "different", "scope": "scope-b"},
        origin="interactive",
    )
    background = policy.evaluate(
        tool,
        {"content": "different", "scope": "scope-a"},
        origin="background",
    )
    assert allowed.outcome == PolicyOutcome.ALLOW
    assert mismatch.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert background.outcome == PolicyOutcome.DENY


@pytest.mark.asyncio
async def test_failed_write_does_not_create_persistent_grant(tmp_path: Path):
    tool = PersistentLocalWriteTool(succeed=False)
    call = ToolCall(
        id="write",
        name=tool.name,
        arguments={"content": "one", "scope": "scope-a"},
    )
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    await agent.run("write")
    action_id = agent.pending_approvals[0]["id"]
    await agent.approve(action_id, always_allow=True)

    assert tool.execute_count == 1
    assert agent.approval_grants == []
    assert not (tmp_path / "approval_grants.json").exists()


def test_legacy_and_stale_grants_are_inactive(tmp_path: Path):
    grants_path = tmp_path / "approval_grants.json"
    tool = PersistentLocalWriteTool()
    arguments = {"content": "one", "scope": "scope-a"}

    grants_path.write_text(
        json.dumps(
            {
                "version": 1,
                "grants": [
                    {
                        "tool_name": tool.name,
                        "scope": "scope-a",
                        "risk": "local_write",
                        "origin": "interactive",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    legacy = ToolExecutionPolicy(grants_path)
    assert legacy.evaluate(tool, arguments).outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert legacy.list_grants()[0].policy_revision == 0

    grants_path.write_text(
        json.dumps(
            {
                "version": 2,
                "grants": [
                    {
                        "tool_name": tool.name,
                        "scope": "scope-a",
                        "risk": "local_write",
                        "origin": "interactive",
                        "policy_revision": 99,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    stale = ToolExecutionPolicy(grants_path)
    assert stale.evaluate(tool, arguments).outcome == PolicyOutcome.REQUIRE_APPROVAL

    grants_path.write_text(
        json.dumps({"version": 99, "grants": []}),
        encoding="utf-8",
    )
    unknown = ToolExecutionPolicy(grants_path)
    assert unknown.list_grants() == []
    assert unknown.evaluate(tool, arguments).outcome == PolicyOutcome.REQUIRE_APPROVAL

    grants_path.write_text(
        json.dumps({"version": True, "grants": []}),
        encoding="utf-8",
    )
    boolean_version = ToolExecutionPolicy(grants_path)
    assert boolean_version.list_grants() == []


def test_background_cannot_create_persistent_grant(tmp_path: Path):
    tool = PersistentLocalWriteTool()
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    arguments = {"content": "one", "scope": "scope-a"}

    with pytest.raises(ValueError, match="chưa được opt-in"):
        policy.grant_always(
            tool,
            arguments,
            approved_scope="scope-a",
            approved_revision=1,
            origin="background",
        )

    assert policy.list_grants() == []
    assert not (tmp_path / "approval_grants.json").exists()


def test_forged_grant_cannot_enable_non_opted_or_external_tool(tmp_path: Path):
    grants_path = tmp_path / "approval_grants.json"
    default_tool = DefaultLocalWriteTool()
    grants_path.write_text(
        json.dumps(
            {
                "version": 2,
                "grants": [
                    {
                        "tool_name": default_tool.name,
                        "scope": "scope-a",
                        "risk": "local_write",
                        "origin": "interactive",
                        "policy_revision": 1,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    policy = ToolExecutionPolicy(grants_path)
    arguments = {"content": "one", "scope": "scope-a"}

    assert policy.evaluate(default_tool, arguments).outcome == PolicyOutcome.REQUIRE_APPROVAL

    class MistakenExternalTool(PersistentLocalWriteTool):
        name = "mistaken_external"
        risk_level = RiskLevel.EXTERNAL

    external = MistakenExternalTool()
    with pytest.raises(ValueError, match="chưa được opt-in"):
        policy.grant_always(
            external,
            arguments,
            approved_scope="scope-a",
            approved_revision=1,
        )
    assert policy.evaluate(external, arguments).outcome == PolicyOutcome.DENY


def test_invalid_persistent_scope_declaration_fails_closed(tmp_path: Path):
    class InvalidPersistentTool(DefaultLocalWriteTool):
        persistent_approval_revision = 1
        persistent_approval_scopes = frozenset({"default"})

        def persistent_approval_scope(self, arguments: dict[str, Any]) -> str | None:
            return "default"

    tool = InvalidPersistentTool()
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    arguments = {"content": "one"}

    decision = policy.evaluate(tool, arguments)

    assert decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert decision.allow_always is False
    with pytest.raises(ValueError, match="chưa được opt-in"):
        policy.grant_always(
            tool,
            arguments,
            approved_scope="default",
            approved_revision=1,
        )


def test_grant_and_revoke_are_transactional_on_save_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    tool = PersistentLocalWriteTool()
    arguments = {"content": "one", "scope": "scope-a"}
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")

    def fail_save(grants: set[Any]) -> None:
        raise OSError("expected")

    monkeypatch.setattr(policy, "_save_grants", fail_save)
    with pytest.raises(OSError, match="expected"):
        persist_grant(policy, tool, arguments)
    assert policy.list_grants() == []

    working = ToolExecutionPolicy(tmp_path / "working_grants.json")
    persist_grant(working, tool, arguments)
    before = working.list_grants()
    monkeypatch.setattr(working, "_save_grants", fail_save)
    with pytest.raises(OSError, match="expected"):
        working.revoke(tool.name, "scope-a")
    assert working.list_grants() == before


def test_policy_instances_reload_grants_before_evaluate_and_mutate(tmp_path: Path):
    grants_path = tmp_path / "approval_grants.json"
    tool = PersistentLocalWriteTool()
    scope_a = {"content": "one", "scope": "scope-a"}
    scope_b = {"content": "two", "scope": "scope-b"}
    first = ToolExecutionPolicy(grants_path)
    second = ToolExecutionPolicy(grants_path)

    persist_grant(first, tool, scope_a)
    assert second.evaluate(tool, scope_a).outcome == PolicyOutcome.ALLOW

    persist_grant(second, tool, scope_b)
    assert {grant.scope for grant in first.list_grants()} == {"scope-a", "scope-b"}

    assert first.revoke(tool.name, "scope-a")
    assert second.evaluate(tool, scope_a).outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert second.evaluate(tool, scope_b).outcome == PolicyOutcome.ALLOW


@pytest.mark.asyncio
async def test_save_failure_after_write_does_not_leave_in_memory_grant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    tool = PersistentLocalWriteTool()
    arguments = {"content": "one", "scope": "scope-a"}
    call = ToolCall(id="write", name=tool.name, arguments=arguments)
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    agent = make_agent(
        tmp_path,
        FakeLLM([(None, [call]), ("done", [])]),
        [tool],
        policy=policy,
    )

    await agent.run("write")
    action_id = agent.pending_approvals[0]["id"]

    def fail_save(grants: set[Any]) -> None:
        raise RuntimeError("expected")

    monkeypatch.setattr(policy, "_save_grants", fail_save)
    await agent.approve(action_id, always_allow=True)

    assert tool.execute_count == 1
    assert policy.list_grants() == []
    tool_results = [step.tool_result for step in agent.state.steps if step.tool_result is not None]
    assert any("không được lưu" in result.output for result in tool_results)


@pytest.mark.asyncio
async def test_persistent_scope_change_during_execute_does_not_save_grant(
    tmp_path: Path,
):
    class MutatingPersistentTool(PersistentLocalWriteTool):
        def __init__(self) -> None:
            super().__init__()
            self.current_persistent_scope = "scope-a"

        def persistent_approval_scope(self, arguments: dict[str, Any]) -> str | None:
            return self.current_persistent_scope

        async def execute(self, **kwargs: Any) -> ToolResult:
            self.execute_count += 1
            self.current_persistent_scope = "scope-b"
            self.persistent_approval_revision = 2
            return ToolResult(success=True, output="written")

    tool = MutatingPersistentTool()
    arguments = {"content": "one", "scope": "scope-a"}
    call = ToolCall(id="write", name=tool.name, arguments=arguments)
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    await agent.run("write")
    action = agent.pending_approvals[0]
    assert action["persistent_scope"] == "scope-a"
    assert action["policy_revision"] == 1
    await agent.approve(action["id"], always_allow=True)

    assert tool.execute_count == 1
    assert agent.approval_grants == []
    assert not (tmp_path / "approval_grants.json").exists()
    assert any(
        step.tool_result and "không được lưu" in step.tool_result.output
        for step in agent.state.steps
    )


@pytest.mark.asyncio
async def test_risk_change_invalidates_pending_action(tmp_path: Path):
    class MutableRiskTool(DefaultLocalWriteTool):
        def __init__(self) -> None:
            super().__init__()
            self.current_risk = RiskLevel.LOCAL_WRITE

        def risk_for(self, arguments: dict[str, Any]) -> RiskLevel:
            return self.current_risk

    tool = MutableRiskTool()
    call = ToolCall(id="write", name=tool.name, arguments={"content": "one"})
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    await agent.run("write")
    action_id = agent.pending_approvals[0]["id"]
    tool.current_risk = RiskLevel.DESTRUCTIVE
    result = await agent.approve(action_id)

    assert result == "done"
    assert tool.execute_count == 0
    assert agent.pending_approvals == []
    assert any(
        step.tool_result
        and step.tool_result.error
        and "phạm vi đã thay đổi" in step.tool_result.error
        for step in agent.state.steps
    )


@pytest.mark.asyncio
async def test_concurrent_approval_replay_executes_once(tmp_path: Path):
    tool = DefaultLocalWriteTool()
    call = ToolCall(id="write", name=tool.name, arguments={"content": "one"})
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])
    await agent.run("write")
    action_id = agent.pending_approvals[0]["id"]

    results = await asyncio.gather(
        agent.approve(action_id),
        agent.approve(action_id),
    )

    assert tool.execute_count == 1
    assert "done" in results
    assert any("không tồn tại" in result for result in results)


@pytest.mark.asyncio
async def test_policy_hook_exception_fails_closed_with_tool_result(tmp_path: Path):
    class BrokenPolicyTool(DefaultLocalWriteTool):
        def risk_for(self, arguments: dict[str, Any]) -> RiskLevel:
            raise RuntimeError("sensitive detail")

    tool = BrokenPolicyTool()
    call = ToolCall(id="write", name=tool.name, arguments={"content": "one"})
    agent = make_agent(tmp_path, FakeLLM([(None, [call]), ("done", [])]), [tool])

    result = await agent.run("write")

    assert result == "done"
    assert tool.execute_count == 0
    assert any(
        step.tool_result and step.tool_result.error == "Không thể đánh giá policy an toàn cho tool."
        for step in agent.state.steps
    )


@pytest.mark.asyncio
async def test_add_todo_remains_approve_once_only(tmp_path: Path):
    settings = make_settings(tmp_path)
    store = DataStore(settings.data_dir)
    store.initialize()
    tool = AddTodoTool(store)
    first = ToolCall(id="todo-a", name=tool.name, arguments={"title": "Todo A"})
    agent = make_agent(tmp_path, FakeLLM([(None, [first]), ("done", [])]), [tool])

    pending = await agent.run_result("add")
    action_id = pending.pending_approvals[0]["id"]
    assert pending.pending_approvals[0]["allow_always"] is False
    assert pending.pending_approvals[0]["persistent_scope"] is None
    assert pending.pending_approvals[0]["policy_revision"] is None
    assert "Luôn cho phép trên máy này" not in pending.response
    assert store.list_todos(include_completed=True) == []

    forged = await agent.approve_result(action_id, always_allow=True)
    assert len(forged.pending_approvals) == 1
    assert store.list_todos(include_completed=True) == []
    assert not settings.approval_grants_path.exists()

    await agent.approve(action_id, always_allow=False)
    assert [row["title"] for row in store.list_todos(include_completed=True)] == ["Todo A"]
    replay = await agent.approve(action_id)
    assert "không tồn tại" in replay
    assert len(store.list_todos(include_completed=True)) == 1

    second_tool = AddTodoTool(store)
    second = ToolCall(id="todo-b", name=second_tool.name, arguments={"title": "Todo B"})
    second_agent = make_agent(tmp_path, FakeLLM([(None, [second])]), [second_tool])
    second_pending = await second_agent.run_result("add again")
    assert len(second_pending.pending_approvals) == 1
    assert second_pending.pending_approvals[0]["allow_always"] is False
    assert len(store.list_todos(include_completed=True)) == 1


@pytest.mark.asyncio
async def test_add_todo_semantic_defaults_are_deduped_within_run(tmp_path: Path):
    settings = make_settings(tmp_path)
    store = DataStore(settings.data_dir)
    store.initialize()
    tool = AddTodoTool(store)
    calls = [
        ToolCall(id="todo-a", name=tool.name, arguments={"title": " Todo A "}),
        ToolCall(
            id="todo-b",
            name=tool.name,
            arguments={"title": "Todo A", "description": ""},
        ),
    ]
    agent = make_agent(
        tmp_path,
        FakeLLM([(None, calls), ("done", [])]),
        [tool],
    )

    pending = await agent.run_result("add")

    assert len(pending.pending_approvals) == 1
    await agent.approve(pending.pending_approvals[0]["id"])
    rows = store.list_todos(include_completed=True)
    assert len(rows) == 1
    assert rows[0]["title"] == "Todo A"


@pytest.mark.asyncio
async def test_duplicate_tool_call_id_rejects_whole_batch(tmp_path: Path):
    tool = DefaultLocalWriteTool()
    calls = [
        ToolCall(id="duplicate", name=tool.name, arguments={"content": "one"}),
        ToolCall(id="duplicate", name=tool.name, arguments={"content": "two"}),
    ]
    agent = make_agent(tmp_path, FakeLLM([(None, calls), ("clean", [])]), [tool])

    result = await agent.run_result("write")

    assert "định danh tool-call" in result.response
    assert result.finished
    assert result.pending_approvals == ()
    assert tool.execute_count == 0
    assert agent.state.tool_batch_rejections == [ToolBatchRejectionCode.INVALID_OR_DUPLICATE_ID]

    assert await agent.run("status") == "clean"
    assert agent.state.tool_batch_rejections == []


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_id", ["", "x" * 129, ["not", "hashable"]])
async def test_invalid_tool_call_id_fails_closed(
    tmp_path: Path,
    invalid_id: Any,
):
    tool = DefaultLocalWriteTool()
    call = ToolCall(
        id=invalid_id,
        name=tool.name,
        arguments={"content": "one"},
    )
    agent = make_agent(tmp_path, FakeLLM([(None, [call])]), [tool])

    result = await agent.run_result("write")

    assert "định danh tool-call không hợp lệ" in result.response
    assert result.pending_approvals == ()
    assert tool.execute_count == 0


@pytest.mark.asyncio
async def test_duplicate_side_effect_arguments_execute_once_per_run(tmp_path: Path):
    tool = DefaultLocalWriteTool()
    calls = [
        ToolCall(
            id="first",
            name=tool.name,
            arguments={"content": "same", "scope": "scope-a"},
        ),
        ToolCall(
            id="second",
            name=tool.name,
            arguments={"scope": "scope-a", "content": "same"},
        ),
    ]
    agent = make_agent(
        tmp_path,
        FakeLLM([(None, calls), ("done", [])]),
        [tool],
    )

    pending = await agent.run_result("write")

    assert len(pending.pending_approvals) == 1
    action_id = pending.pending_approvals[0]["id"]
    assert await agent.approve(action_id) == "done"
    assert tool.execute_count == 1
    replay_steps = [
        step
        for step in agent.state.steps
        if step.tool_result and step.tool_result.error and "trùng" in step.tool_result.error
    ]
    assert len(replay_steps) == 1


@pytest.mark.asyncio
async def test_standing_grant_cannot_replay_same_side_effect_in_one_run(tmp_path: Path):
    tool = PersistentLocalWriteTool()
    arguments = {"content": "same", "scope": "scope-a"}
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    persist_grant(policy, tool, arguments)
    calls = [
        (None, [ToolCall(id="first", name=tool.name, arguments=arguments)]),
        (None, [ToolCall(id="second", name=tool.name, arguments=arguments)]),
        ("done", []),
    ]
    agent = make_agent(tmp_path, FakeLLM(calls), [tool], policy=policy)

    assert await agent.run("write") == "done"
    assert tool.execute_count == 1


@pytest.mark.asyncio
async def test_duplicate_tool_call_id_across_model_steps_stops_run(tmp_path: Path):
    tool = PersistentLocalWriteTool()
    first_arguments = {"content": "first", "scope": "scope-a"}
    second_arguments = {"content": "second", "scope": "scope-a"}
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    persist_grant(policy, tool, first_arguments)
    responses = [
        (None, [ToolCall(id="same-id", name=tool.name, arguments=first_arguments)]),
        (None, [ToolCall(id="same-id", name=tool.name, arguments=second_arguments)]),
    ]
    agent = make_agent(tmp_path, FakeLLM(responses), [tool], policy=policy)

    result = await agent.run_result("write")

    assert "định danh tool-call không hợp lệ" in result.response
    assert tool.execute_count == 1


@pytest.mark.asyncio
async def test_close_waits_for_active_side_effect_before_clearing_guard(tmp_path: Path):
    class SlowPersistentTool(PersistentLocalWriteTool):
        def __init__(self) -> None:
            super().__init__()
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def execute(self, **kwargs: Any) -> ToolResult:
            self.execute_count += 1
            self.started.set()
            await self.release.wait()
            return ToolResult(success=True, output="written")

    tool = SlowPersistentTool()
    arguments = {"content": "one", "scope": "scope-a"}
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    persist_grant(policy, tool, arguments)
    responses = [
        (None, [ToolCall(id="write", name=tool.name, arguments=arguments)]),
        ("done", []),
    ]
    agent = make_agent(tmp_path, FakeLLM(responses), [tool], policy=policy)

    run_task = asyncio.create_task(agent.run("write"))
    await asyncio.wait_for(tool.started.wait(), timeout=1)
    close_task = asyncio.create_task(agent.close())
    await asyncio.sleep(0)
    assert not close_task.done()

    tool.release.set()
    assert await asyncio.wait_for(run_task, timeout=1) == "done"
    await asyncio.wait_for(close_task, timeout=1)
    assert tool.execute_count == 1


@pytest.mark.asyncio
async def test_replay_guard_resets_for_new_user_run(tmp_path: Path):
    tool = PersistentLocalWriteTool()
    arguments = {"content": "same", "scope": "scope-a"}
    policy = ToolExecutionPolicy(tmp_path / "approval_grants.json")
    persist_grant(policy, tool, arguments)
    responses = [
        (None, [ToolCall(id="first", name=tool.name, arguments=arguments)]),
        ("first done", []),
        (None, [ToolCall(id="second", name=tool.name, arguments=arguments)]),
        ("second done", []),
    ]
    agent = make_agent(tmp_path, FakeLLM(responses), [tool], policy=policy)

    assert await agent.run("first") == "first done"
    assert await agent.run("second") == "second done"
    assert tool.execute_count == 2
