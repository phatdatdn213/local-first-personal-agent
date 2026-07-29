"""Deterministic staging for narrowly reviewed write requests.

This module never grants or executes a write. It only proves that code owns
the complete argument surface of one supported request before the Agent sends
the proposal through its existing validation, policy, approval, and replay
guards.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.core.todo_request import MAX_SQLITE_ROWID, extract_complete_todo_id
from src.core.tool_routing import RoutingDecision
from src.core.tool_schema_routing import RoutingToolTrace


@dataclass(frozen=True)
class ExactWriteApprovalProposal:
    """One fully bound write that is safe to stage without model inference."""

    tool_name: str
    todo_id: int

    def __post_init__(self) -> None:
        if self.tool_name != "complete_todo":
            raise ValueError("Deterministic write proposal không hỗ trợ tool này.")
        if type(self.todo_id) is not int or not 1 <= self.todo_id <= MAX_SQLITE_ROWID:
            raise ValueError("Todo ID trong deterministic write proposal không hợp lệ.")

    @property
    def arguments(self) -> dict[str, int]:
        return {"todo_id": self.todo_id}


def _schema_has_exact_complete_todo_binding(
    schema: dict[str, Any],
    todo_id: int,
) -> bool:
    function = schema.get("function")
    if schema.get("type") != "function" or not isinstance(function, dict):
        return False
    parameters = function.get("parameters")
    if (
        function.get("name") != "complete_todo"
        or not isinstance(parameters, dict)
        or parameters.get("type") != "object"
        or parameters.get("additionalProperties") is not False
    ):
        return False
    properties = parameters.get("properties")
    required = parameters.get("required")
    if (
        not isinstance(properties, dict)
        or set(properties) != {"todo_id"}
        or not isinstance(required, list)
        or required != ["todo_id"]
    ):
        return False
    todo_id_schema = properties.get("todo_id")
    return (
        isinstance(todo_id_schema, dict)
        and todo_id_schema.get("type") == "integer"
        and type(todo_id_schema.get("const")) is int
        and todo_id_schema["const"] == todo_id
    )


def resolve_exact_write_approval_proposal(
    *,
    user_input: str,
    decision: RoutingDecision,
    traces: tuple[RoutingToolTrace, ...],
    tool_schemas: list[dict[str, Any]] | None,
) -> ExactWriteApprovalProposal | None:
    """Resolve only the canonical, single-ID dashboard completion command."""

    if (
        traces
        or decision.source != "explicit_tool"
        or decision.tool_names != ("complete_todo",)
        or decision.planned_tool_names != ("complete_todo",)
        or decision.matched_routes != ("todo_complete",)
        or not decision.requires_tool_call
        or tool_schemas is None
        or len(tool_schemas) != 1
    ):
        return None
    todo_id = extract_complete_todo_id(user_input)
    if todo_id is None or not _schema_has_exact_complete_todo_binding(
        tool_schemas[0],
        todo_id,
    ):
        return None
    return ExactWriteApprovalProposal(
        tool_name="complete_todo",
        todo_id=todo_id,
    )
