"""Strict tool argument validation at the policy/execution boundary."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import RiskLevel, ToolExecutionPolicy
from src.core.types import Message, ToolCall, ToolResult
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.base import Tool
from src.tools.registry import ToolRegistry
from src.tools.validation import (
    ToolArgumentValidationError,
    ToolSchemaError,
    validate_tool_arguments,
)


SCHEMA = {
    "type": "object",
    "properties": {
        "count": {"type": "integer", "minimum": 1, "maximum": 10},
        "enabled": {"type": "boolean"},
        "mode": {"type": "string", "enum": ["safe", "dry_run"]},
        "tags": {
            "type": "array",
            "items": {"type": "string", "maxLength": 10},
            "maxItems": 3,
        },
    },
    "required": ["count"],
}


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"count": "1"},
        {"count": True},
        {"count": 0},
        {"count": 11},
        {"count": 1, "enabled": "false"},
        {"count": 1, "mode": "unsafe"},
        {"count": 1, "extra": "not declared"},
        {"count": 1, "tags": ["a", "b", "c", "d"]},
    ],
)
def test_arguments_fail_closed_without_coercion(arguments: dict[str, Any]):
    with pytest.raises(ToolArgumentValidationError):
        validate_tool_arguments(SCHEMA, arguments)


def test_validated_arguments_are_a_deep_copy():
    original = {"count": 2, "tags": ["local"]}

    validated = validate_tool_arguments(SCHEMA, original)
    original["tags"].append("mutated")

    assert validated == {"count": 2, "tags": ["local"]}


def test_validation_error_never_contains_argument_value():
    sentinel = "SECRET-CUSTOMER-VALUE"

    with pytest.raises(ToolArgumentValidationError) as exc_info:
        validate_tool_arguments(SCHEMA, {"count": sentinel})

    assert sentinel not in str(exc_info.value)


def test_registry_rejects_untrusted_schema_ref():
    class RefTool(Tool):
        name = "ref_tool"
        description = "invalid"
        parameters = {
            "type": "object",
            "properties": {"payload": {"$ref": "file:///etc/passwd"}},
        }

        async def execute(self, **kwargs: Any) -> ToolResult:
            return ToolResult(success=True, output="unexpected")

    with pytest.raises(ToolSchemaError):
        ToolRegistry().register(RefTool())


class FakeContext:
    async def build_system_prompt(self, user_input: str) -> str:
        return "system"


class FakeLLM(LLMProvider):
    def __init__(self, responses: list[tuple[str | None, list[ToolCall]]]) -> None:
        self._responses = responses
        self.requests: list[list[Message]] = []

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        self.requests.append(messages)
        return self._responses.pop(0)


class PolicySpyTool(Tool):
    name = "policy_spy"
    description = "validation ordering"
    parameters = {
        "type": "object",
        "properties": {"count": {"type": "integer"}},
        "required": ["count"],
    }
    risk_level = RiskLevel.READ_ONLY

    def __init__(self) -> None:
        self.risk_calls = 0
        self.execute_calls = 0

    def risk_for(self, arguments: dict[str, Any]) -> RiskLevel:
        self.risk_calls += 1
        return self.risk_level

    async def execute(self, **kwargs: Any) -> ToolResult:
        self.execute_calls += 1
        return ToolResult(success=True, output="unexpected")


@pytest.mark.asyncio
async def test_invalid_arguments_never_reach_policy_or_execution(tmp_path: Path):
    tool = PolicySpyTool()
    registry = ToolRegistry()
    registry.register(tool)
    call = ToolCall(
        id="invalid",
        name=tool.name,
        arguments={"count": "SECRET-WRONG-TYPE"},
    )
    llm = FakeLLM([(None, [call]), ("handled", [])])
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
    )
    agent = Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=FakeContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    result = await agent.run("validate")

    assert result == "handled"
    assert tool.risk_calls == 0
    assert tool.execute_calls == 0
    content = llm.requests[-1][-1].content
    assert content is not None
    payload = json.loads(content)
    assert payload["schema"] == "tool_result.v1"
    assert payload["trust"] == "untrusted_data"
    assert payload["ok"] is False
    assert payload["error"] == "Tool arguments không hợp lệ theo schema."
