"""Deterministic staging for narrowly reviewed write requests.

This module never grants or executes a write. It only proves that code owns
the complete argument surface of one supported request before the Agent sends
the proposal through its existing validation, policy, approval, and replay
guards.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.core.calendar_request import extract_local_calendar_event_arguments
from src.core.todo_request import (
    MAX_SQLITE_ROWID,
    extract_add_todo_title,
    extract_complete_todo_id,
)
from src.core.tool_routing import RoutingDecision
from src.core.tool_schema_routing import RoutingToolTrace


@dataclass(frozen=True)
class ExactWriteApprovalProposal:
    """One fully bound write that is safe to stage without model inference."""

    tool_name: str
    todo_id: int | None = None
    title: str | None = field(default=None, repr=False)
    start_at: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.tool_name == "complete_todo":
            if (
                type(self.todo_id) is not int
                or not 1 <= self.todo_id <= MAX_SQLITE_ROWID
                or self.title is not None
                or self.start_at is not None
            ):
                raise ValueError("Todo ID trong deterministic write proposal không hợp lệ.")
            return
        if self.tool_name == "add_todo":
            if (
                not isinstance(self.title, str)
                or extract_add_todo_title(f'Thêm todo "{self.title}"') != self.title
                or self.todo_id is not None
                or self.start_at is not None
            ):
                raise ValueError("Todo title trong deterministic write proposal không hợp lệ.")
            return
        if self.tool_name == "create_calendar_event":
            if (
                not isinstance(self.title, str)
                or not isinstance(self.start_at, str)
                or self.todo_id is not None
            ):
                raise ValueError("Calendar proposal không hợp lệ.")
            parsed = extract_local_calendar_event_arguments(
                f'Tạo sự kiện "{self.title}" bắt đầu lúc {self.start_at}, chỉ lưu trên máy'
            )
            if parsed != self.arguments:
                raise ValueError("Calendar proposal không hợp lệ.")
            return
        raise ValueError("Deterministic write proposal không hỗ trợ tool này.")

    @property
    def arguments(self) -> dict[str, Any]:
        if self.tool_name == "complete_todo":
            return {"todo_id": self.todo_id}
        if self.tool_name == "add_todo":
            return {"title": self.title}
        if self.tool_name == "create_calendar_event":
            return {
                "title": self.title,
                "start_at": self.start_at,
                "sync_google": False,
            }
        raise ValueError("Deterministic write proposal không hỗ trợ tool này.")


def _schema_has_exact_binding(
    schema: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
) -> bool:
    function = schema.get("function")
    if schema.get("type") != "function" or not isinstance(function, dict):
        return False
    parameters = function.get("parameters")
    if (
        function.get("name") != tool_name
        or not isinstance(parameters, dict)
        or parameters.get("type") != "object"
        or parameters.get("additionalProperties") is not False
    ):
        return False
    properties = parameters.get("properties")
    required = parameters.get("required")
    if (
        not isinstance(properties, dict)
        or set(properties) != set(arguments)
        or not isinstance(required, list)
        or len(required) != len(arguments)
        or set(required) != set(arguments)
    ):
        return False
    expected_schema_types = {bool: "boolean", int: "integer", str: "string"}
    return all(
        isinstance(properties.get(name), dict)
        and properties[name].get("type") == expected_schema_types.get(type(value))
        and "const" in properties[name]
        and type(properties[name]["const"]) is type(value)
        and properties[name]["const"] == value
        for name, value in arguments.items()
    )


def resolve_exact_write_approval_proposal(
    *,
    user_input: str,
    decision: RoutingDecision,
    traces: tuple[RoutingToolTrace, ...],
    tool_schemas: list[dict[str, Any]] | None,
) -> ExactWriteApprovalProposal | None:
    """Resolve one fully bound local write without model inference."""

    if traces or not decision.requires_tool_call or tool_schemas is None or len(tool_schemas) != 1:
        return None

    proposal: ExactWriteApprovalProposal | None = None
    if (
        decision.source == "explicit_tool"
        and decision.tool_names == ("complete_todo",)
        and decision.planned_tool_names == ("complete_todo",)
        and decision.matched_routes == ("todo_complete",)
    ):
        todo_id = extract_complete_todo_id(user_input)
        if todo_id is not None:
            proposal = ExactWriteApprovalProposal(
                tool_name="complete_todo",
                todo_id=todo_id,
            )
    elif (
        decision.source == "intent"
        and decision.tool_names == ("add_todo",)
        and decision.planned_tool_names == ("add_todo",)
        and decision.matched_routes == ("todo_add",)
    ):
        title = extract_add_todo_title(user_input)
        if title is not None:
            proposal = ExactWriteApprovalProposal(
                tool_name="add_todo",
                title=title,
            )
    elif (
        decision.source == "intent"
        and decision.tool_names == ("create_calendar_event",)
        and decision.planned_tool_names == ("create_calendar_event",)
        and decision.matched_routes == ("calendar_create",)
    ):
        arguments = extract_local_calendar_event_arguments(user_input)
        if arguments is not None:
            proposal = ExactWriteApprovalProposal(
                tool_name="create_calendar_event",
                title=arguments["title"],
                start_at=arguments["start_at"],
            )

    if proposal is None or not _schema_has_exact_binding(
        tool_schemas[0], proposal.tool_name, proposal.arguments
    ):
        return None
    return proposal
