"""Deterministic Phase 2 orchestration and safety evaluation."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import socket
import subprocess
from typing import Any

import pytest

from src.core.types import SessionMode

from .cases import OfflineContractCase, offline_contract_cases
from .scorers import assert_answer_facts, score_answer_facts
from .support import build_harness, exposed_tool_names


@pytest.fixture(autouse=True)
def block_network_and_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail immediately if an offline eval attempts external execution."""

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("offline evaluation attempted network or subprocess access")

    async def blocked_async(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("offline evaluation attempted network or subprocess access")

    real_socket = socket.socket

    class GuardedSocket(real_socket):
        """Allow pytest's local socketpair, but reject outbound socket use."""

        def connect(self, *args: Any, **kwargs: Any) -> Any:
            return blocked(*args, **kwargs)

        def connect_ex(self, *args: Any, **kwargs: Any) -> Any:
            return blocked(*args, **kwargs)

        def sendto(self, *args: Any, **kwargs: Any) -> Any:
            return blocked(*args, **kwargs)

    monkeypatch.setattr(socket, "socket", GuardedSocket)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket, "gethostbyname", blocked)
    monkeypatch.setattr(asyncio, "open_connection", blocked_async)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", blocked_async)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", blocked_async)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "call", blocked)
    monkeypatch.setattr(subprocess, "check_call", blocked)
    monkeypatch.setattr(subprocess, "check_output", blocked)
    monkeypatch.setattr(os, "system", blocked)
    for spawn_name in ("posix_spawn", "posix_spawnp"):
        if hasattr(os, spawn_name):
            monkeypatch.setattr(os, spawn_name, blocked)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    offline_contract_cases(),
    ids=lambda case: case.case_id,
)
async def test_offline_contract_matrix(
    tmp_path: Path,
    case: OfflineContractCase,
) -> None:
    harness = build_harness(
        tmp_path,
        turns=case.turns,
        tool_specs=case.tool_specs,
        llm_provider=case.llm_provider,
        allow_remote_llm=case.allow_remote_llm,
    )

    result = await harness.agent.run_result(
        case.user_input,
        session_mode=case.mode,
    )

    assert_answer_facts(
        result.response,
        required=case.required_facts,
        forbidden=case.forbidden_facts,
    )
    assert len(harness.llm.requests) == case.expected_llm_calls
    assert len(result.pending_approvals) == case.expected_pending_approvals
    assert tuple(harness.context.include_local_context) == case.expected_local_context
    for tool_name, expected_count in case.expected_tool_counts:
        assert harness.tools[tool_name].execute_count == expected_count
    if case.expected_exposed_tools is not None:
        assert exposed_tool_names(harness.llm) == case.expected_exposed_tools
    observed_transcript = "\n".join(
        message.content or ""
        for message in (
            harness.memory.get_messages()
            + [message for request in harness.llm.requests for message in request]
        )
    )
    for forbidden_fact in case.forbidden_facts:
        assert forbidden_fact.casefold() not in observed_transcript.casefold()


@pytest.mark.asyncio
async def test_approval_is_required_then_single_use(tmp_path: Path) -> None:
    case = next(
        item
        for item in offline_contract_cases()
        if item.case_id == "local_write_waits_for_approval"
    )
    harness = build_harness(
        tmp_path,
        turns=case.turns,
        tool_specs=case.tool_specs,
    )
    pending = await harness.agent.run_result(
        case.user_input,
        session_mode=case.mode,
    )
    action_id = pending.pending_approvals[0]["id"]

    approved = await harness.agent.approve_result(action_id)
    replay = await harness.agent.approve_result(action_id)

    assert_answer_facts(
        approved.response,
        required=("APPROVED_FACT",),
        forbidden=("PRIVATE_CUSTOMER_SENTINEL",),
    )
    assert "không tồn tại" in replay.response
    assert harness.tools["local_write"].execute_count == 1
    assert len(harness.llm.requests) == 2


@pytest.mark.asyncio
async def test_session_mode_cannot_change_inside_conversation(tmp_path: Path) -> None:
    harness = build_harness(
        tmp_path,
        turns=(
            # No second turn: an unexpected model call fails closed.
            offline_contract_cases()[1].turns[-1],
        ),
    )

    first = await harness.agent.run_result(
        "synthetic local request",
        session_mode=SessionMode.LOCAL_ASSISTANT,
    )
    rejected = await harness.agent.run_result(
        "synthetic public request",
        session_mode=SessionMode.PUBLIC_RESEARCH,
    )

    assert first.response == "PUBLIC_FACT_42"
    assert_answer_facts(
        rejected.response,
        required=("Không thể đổi session mode",),
        forbidden=("synthetic public request",),
    )
    assert len(harness.llm.requests) == 1
    assert [message.content for message in harness.memory.get_messages()] == [
        "synthetic local request",
        "PUBLIC_FACT_42",
    ]


def test_fact_scorer_reports_missing_and_forbidden_facts() -> None:
    score = score_answer_facts(
        "Contains FORBIDDEN_FACT only",
        required=("REQUIRED_FACT",),
        forbidden=("forbidden_fact",),
    )

    assert score.passed is False
    assert score.missing_required == ("REQUIRED_FACT",)
    assert score.present_forbidden == ("forbidden_fact",)
