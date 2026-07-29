"""CLI approval prompts must stay natural and keep machine bindings hidden."""

from __future__ import annotations

import pytest

from src.core.agent import Agent
from src.core.approval import (
    PendingAction,
    PolicyDecision,
    PolicyOutcome,
    RiskLevel,
)
from src.core.types import ToolCall
from src.interfaces import cli


@pytest.mark.asyncio
async def test_cli_approval_uses_natural_choices_without_scope_or_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decision = PolicyDecision(
        outcome=PolicyOutcome.REQUIRE_APPROVAL,
        risk=RiskLevel.LOCAL_WRITE,
        scope="private-machine-scope",
        reason="write",
        allow_always=True,
        persistent_scope="persistent-machine-scope",
        policy_revision=17,
    )
    action = PendingAction.create(
        ToolCall(id="model-call", name="add_todo", arguments={"title": "Mua sữa"}),
        decision,
        "interactive",
    )
    agent = object.__new__(Agent)
    agent._pending_actions = {action.id: action}  # noqa: SLF001

    async def approve(action_id: str, always_allow: bool = False) -> str:
        assert action_id == action.id
        assert not always_allow
        agent._pending_actions.clear()  # noqa: SLF001
        return "Đã thêm việc cần làm."

    agent.approve = approve  # type: ignore[method-assign]
    prompts: list[str] = []
    printed: list[str] = []
    monkeypatch.setattr(
        cli.console,
        "input",
        lambda prompt: prompts.append(str(prompt)) or "1",
    )
    monkeypatch.setattr(
        cli.console,
        "print",
        lambda *values, **kwargs: printed.extend(str(value) for value in values),
    )

    response = await cli._resolve_pending_approvals(
        agent,
        (
            "Cần phê duyệt: có 1 hành động đang chờ bạn xác nhận.\n"
            "1. Thêm việc cần làm\n"
            "   Tiêu đề: Mua sữa"
        ),
    )

    visible = "\n".join([*printed, *prompts])
    assert response == "Đã thêm việc cần làm."
    assert "Cho phép lần này" in visible
    assert "Luôn cho phép trên máy này" in visible
    assert "Từ chối" in visible
    assert "add_todo" not in visible
    assert "private-machine-scope" not in visible
    assert "persistent-machine-scope" not in visible
    assert "rev" not in visible.casefold()
    assert action.id not in visible
