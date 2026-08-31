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


def _add_todo_decision() -> RoutingDecision:
    return RoutingDecision(
        tool_names=("add_todo",),
        source="intent",
        matched_routes=("todo_add",),
        planned_tool_names=("add_todo",),
        requires_tool_call=True,
    )


def _add_todo_exact_schema(title: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "add_todo",
            "parameters": {
                "type": "object",
                "properties": {"title": {"type": "string", "const": title}},
                "required": ["title"],
                "additionalProperties": False,
            },
        },
    }


def _calendar_decision() -> RoutingDecision:
    return RoutingDecision(
        tool_names=("create_calendar_event",),
        source="intent",
        matched_routes=("calendar_create",),
        planned_tool_names=("create_calendar_event",),
        requires_tool_call=True,
    )


def _calendar_exact_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "create_calendar_event",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "const": "Họp tuần"},
                    "start_at": {
                        "type": "string",
                        "const": "2026-08-07T09:00:00+07:00",
                    },
                    "sync_google": {"type": "boolean", "const": False},
                },
                "required": ["title", "start_at", "sync_google"],
                "additionalProperties": False,
            },
        },
    }


def test_resolves_exact_add_todo_without_model_owned_fields() -> None:
    proposal = resolve_exact_write_approval_proposal(
        user_input="Thêm todo Mua sữa",
        decision=_add_todo_decision(),
        traces=(),
        tool_schemas=[_add_todo_exact_schema("Mua sữa")],
    )

    assert proposal == ExactWriteApprovalProposal(
        tool_name="add_todo",
        title="Mua sữa",
    )
    assert proposal.arguments == {"title": "Mua sữa"}


def test_resolves_exact_local_calendar_and_pins_google_sync_off() -> None:
    proposal = resolve_exact_write_approval_proposal(
        user_input=(
            'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'
        ),
        decision=_calendar_decision(),
        traces=(),
        tool_schemas=[_calendar_exact_schema()],
    )

    assert proposal == ExactWriteApprovalProposal(
        tool_name="create_calendar_event",
        title="Họp tuần",
        start_at="2026-08-07T09:00:00+07:00",
    )
    assert proposal.arguments == {
        "title": "Họp tuần",
        "start_at": "2026-08-07T09:00:00+07:00",
        "sync_google": False,
    }


@pytest.mark.parametrize(
    ("path", "value"),
    (
        (("function", "parameters", "properties", "sync_google", "const"), True),
        (("function", "parameters", "properties", "start_at", "type"), "number"),
        (("function", "parameters", "required"), ["title", "start_at"]),
    ),
)
def test_local_calendar_proposal_rejects_schema_drift(
    path: tuple[str, ...],
    value: Any,
) -> None:
    schema = deepcopy(_calendar_exact_schema())
    target: dict[str, Any] = schema
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    assert (
        resolve_exact_write_approval_proposal(
            user_input=(
                'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'
            ),
            decision=_calendar_decision(),
            traces=(),
            tool_schemas=[schema],
        )
        is None
    )
