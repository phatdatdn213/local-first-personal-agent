"""Payload-free traces and correlation IDs."""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import RiskLevel, ToolExecutionPolicy
from src.core.observability import (
    current_context,
    emit_event,
    operation_context,
)
from src.core.types import Message, Role, ToolCall, ToolResult
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.base import Tool
from src.tools.registry import ToolRegistry

SENTINEL = "SECRET-CUSTOMER-PAYLOAD"


def test_event_helper_rejects_unknown_fields_and_redacts_unsafe_values(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="src.observability")

    with operation_context():
        emit_event("safe.event", status=SENTINEL)
        emit_event("safe.event", count=2, parse_recovered=1)
        with pytest.raises(ValueError):
            emit_event("safe.event", payload=SENTINEL)

    assert SENTINEL not in caplog.text
    assert "status=redacted" in caplog.text
    assert "count=2" in caplog.text
    assert "parse_recovered=1" in caplog.text


@pytest.mark.asyncio
async def test_contextvars_isolate_concurrent_traces():
    entered = asyncio.Event()
    trace_ids: list[str] = []

    async def worker() -> None:
        with operation_context():
            trace_ids.append(current_context().trace_id)  # type: ignore[union-attr]
            if len(trace_ids) == 2:
                entered.set()
            await entered.wait()
            assert current_context().trace_id in trace_ids  # type: ignore[union-attr]

    await asyncio.gather(worker(), worker())

    assert len(set(trace_ids)) == 2


class FakeContext:
    async def build_system_prompt(self, user_input: str) -> str:
        return "system"


class BrokenTool(Tool):
    name = "broken_tool"
    description = "raise a payload-bearing exception"
    parameters = {
        "type": "object",
        "properties": {"value": {"type": "string"}},
        "required": ["value"],
    }
    risk_level = RiskLevel.READ_ONLY

    async def execute(self, **kwargs: Any) -> ToolResult:
        raise RuntimeError(SENTINEL)


class ToolThenAnswerLLM(LLMProvider):
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        if messages[-1].role == Role.TOOL:
            return "done", []
        return None, [
            ToolCall(
                id="call",
                name="broken_tool",
                arguments={"value": SENTINEL},
            )
        ]


@pytest.mark.asyncio
async def test_agent_trace_never_logs_prompt_arguments_output_or_exception(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
):
    registry = ToolRegistry()
    registry.register(BrokenTool())
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        approval_grants_path=tmp_path / "approval.json",
        scheduler_enabled=False,
    )
    agent = Agent(
        llm=ToolThenAnswerLLM(),
        tools=registry,
        memory=SessionMemory(),
        context=FakeContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )
    caplog.set_level(logging.INFO, logger="src.observability")

    result = await agent.run_result(SENTINEL)

    assert result.response == "done"
    assert SENTINEL not in caplog.text
    assert re.fullmatch(r"[0-9a-f]{32}", result.trace_id)
    assert result.run_id


def test_http_trace_uses_route_not_query_payload(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
):
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path,
        scheduler_enabled=False,
    )
    caplog.set_level(logging.INFO, logger="src.observability")

    with TestClient(create_app(settings)) as client:
        response = client.get(f"/health?customer={SENTINEL}")

    assert response.status_code == 200
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Trace-ID"])
    assert SENTINEL not in caplog.text
    assert "route=/health" in caplog.text
