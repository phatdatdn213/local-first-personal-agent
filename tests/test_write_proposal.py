"""Contracts for code-owned staging of exact write approvals."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from src.core.tool_routing import RoutingDecision
from src.core.tool_schema_routing import RoutingToolTrace
from src.core.write_proposal import (
    ExactWriteApprovalProposal,
    resolve_exact_write_approval_proposal,
)


def _decision(**overrides: Any) -> RoutingDecision:
    values: dict[str, Any] = {
        "tool_names": ("complete_todo",),
        "source": "explicit_tool",
        "matched_routes": ("todo_complete",),
        "planned_tool_names": ("complete_todo",),
        "requires_tool_call": True,
    }
    values.update(overrides)
    return RoutingDecision(**values)


def _schema(todo_id: int = 7) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "complete_todo",
            "description": "Complete one todo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "todo_id": {
                        "type": "integer",
                        "const": todo_id,
                    },
                },
                "required": ["todo_id"],
                "additionalProperties": False,
            },
        },
    }


def test_resolve_exact_write_approval_proposal_binds_complete_todo() -> None:
    proposal = resolve_exact_write_approval_proposal(
        user_input="complete_todo #7",
        decision=_decision(),
        traces=(),
        tool_schemas=[_schema()],
    )

    assert proposal == ExactWriteApprovalProposal(
        tool_name="complete_todo",
        todo_id=7,
    )
    assert proposal.arguments == {"todo_id": 7}


@pytest.mark.parametrize(
    "decision",
    (
        _decision(source="intent"),
        _decision(tool_names=()),
        _decision(matched_routes=()),
        _decision(matched_routes=("todo_complete", "todo_list")),
        _decision(planned_tool_names=("complete_todo", "create_note")),
        _decision(requires_tool_call=False),
    ),
)
def test_resolve_exact_write_approval_proposal_rejects_unowned_route(
    decision: RoutingDecision,
) -> None:
    assert (
        resolve_exact_write_approval_proposal(
            user_input="complete_todo #7",
            decision=decision,
            traces=(),
            tool_schemas=[_schema()],
        )
        is None
    )


@pytest.mark.parametrize(
    "user_input",
    (
        "Hoàn thành todo này #7.",
        "complete_todo #7?",
        "complete_todo #7 và #8",
        "complete_todo #07",
        "complete_todo #-7",
        "complete_todo #9223372036854775808",
    ),
)
def test_resolve_exact_write_approval_proposal_rejects_ambiguous_input(
    user_input: str,
) -> None:
    assert (
        resolve_exact_write_approval_proposal(
            user_input=user_input,
            decision=_decision(),
            traces=(),
            tool_schemas=[_schema()],
        )
        is None
    )


def test_resolve_exact_write_approval_proposal_rejects_existing_trace() -> None:
    trace = RoutingToolTrace(
        tool_name="list_todos",
        arguments={},
        success=True,
        output="[]",
    )

    assert (
        resolve_exact_write_approval_proposal(
            user_input="complete_todo #7",
            decision=_decision(),
            traces=(trace,),
            tool_schemas=[_schema()],
        )
        is None
    )


@pytest.mark.parametrize(
    ("path", "value"),
    (
        (("type",), "object"),
        (("function", "name"), "delete_completed_todo"),
        (("function", "parameters", "type"), "array"),
        (("function", "parameters", "additionalProperties"), True),
        (("function", "parameters", "required"), []),
        (("function", "parameters", "properties", "todo_id", "type"), "number"),
        (("function", "parameters", "properties", "todo_id", "const"), 8),
    ),
)
def test_resolve_exact_write_approval_proposal_rejects_schema_drift(
    path: tuple[str, ...],
    value: Any,
) -> None:
    schema = deepcopy(_schema())
    target: dict[str, Any] = schema
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    assert (
        resolve_exact_write_approval_proposal(
            user_input="complete_todo #7",
            decision=_decision(),
            traces=(),
            tool_schemas=[schema],
        )
        is None
    )


@pytest.mark.parametrize(
    "schemas",
    (
        None,
        [],
        [_schema(), _schema()],
    ),
)
def test_resolve_exact_write_approval_proposal_requires_one_schema(
    schemas: list[dict[str, Any]] | None,
) -> None:
    assert (
        resolve_exact_write_approval_proposal(
            user_input="complete_todo #7",
            decision=_decision(),
            traces=(),
            tool_schemas=schemas,
        )
        is None
    )
