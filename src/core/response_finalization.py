"""Pure deterministic finalization for narrow read-file response contracts."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

from src.core.tool_routing import RoutingDecision
from src.core.tool_schema_routing import RoutingToolTrace

MAX_FINALIZED_SCALAR_CHARS = 512

_READ_ONLY_PLAN_TOOLS = frozenset({"search_local_files", "read_file"})
_FIELD_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
_CONTRACT_PHRASE = (
    r"(?:Chỉ\s+trả\s+về\s+giá\s+trị\s+sau|"
    r"Return\s+only\s+the\s+value\s+after)"
)
_CONTRACT_CLAUSE = re.compile(
    rf"{_CONTRACT_PHRASE}\s+([^\r\n]*?)=\.",
    flags=re.IGNORECASE,
)


class ResponseFinalizationStatus(str, Enum):
    """Fixed, data-free result of resolving a response contract."""

    NOT_APPLICABLE = "not_applicable"
    READY = "ready"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    TRUNCATED = "truncated"
    INVALID = "invalid"


@dataclass(frozen=True)
class FieldValueContract:
    """A narrowly parsed request to return one scalar after an ASCII field."""

    field_name: str


@dataclass(frozen=True)
class ResponseFinalization:
    """Keep the extracted value out of repr while exposing a fixed status."""

    status: ResponseFinalizationStatus
    value: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        ready = self.status is ResponseFinalizationStatus.READY
        if ready != (self.value is not None):
            raise ValueError("READY phải có value và status khác READY không được có value.")


def parse_terminal_field_value_contract(
    user_input: str,
) -> FieldValueContract | None:
    """Parse one exact VI/EN contract that terminates the user request."""

    if not isinstance(user_input, str):
        return None
    matches = tuple(_CONTRACT_CLAUSE.finditer(user_input))
    if len(matches) != 1:
        return None
    match = matches[0]
    if user_input[match.end() :].strip():
        return None
    field_name = match.group(1)
    if _FIELD_NAME.fullmatch(field_name) is None:
        return None
    return FieldValueContract(field_name=field_name)


def _has_contract_clause(user_input: str) -> bool:
    return isinstance(user_input, str) and _CONTRACT_CLAUSE.search(user_input) is not None


def _is_pure_read_plan(decision: RoutingDecision) -> bool:
    planned = decision.planned_tool_names
    advertised = decision.tool_names
    return (
        bool(planned)
        and "read_file" in planned
        and "read_file" in advertised
        and frozenset(planned) <= _READ_ONLY_PLAN_TOOLS
        and frozenset(advertised) <= _READ_ONLY_PLAN_TOOLS
    )


def _contains_control_character(value: str) -> bool:
    return any(unicodedata.category(character).startswith("C") for character in value)


def _extract_scalar(output: str, field_name: str) -> ResponseFinalization:
    assignment = re.compile(
        rf"(?<![A-Za-z0-9_]){re.escape(field_name)}=",
    )
    matches = tuple(assignment.finditer(output))
    if not matches:
        return ResponseFinalization(ResponseFinalizationStatus.MISSING)
    if len(matches) > 1:
        return ResponseFinalization(ResponseFinalizationStatus.AMBIGUOUS)

    value_start = matches[0].end()
    if value_start == len(output) or output[value_start].isspace():
        return ResponseFinalization(ResponseFinalizationStatus.INVALID)

    value_end = value_start
    while value_end < len(output) and not output[value_end].isspace():
        value_end += 1
    value = output[value_start:value_end]
    if not value or len(value) > MAX_FINALIZED_SCALAR_CHARS or _contains_control_character(value):
        return ResponseFinalization(ResponseFinalizationStatus.INVALID)
    return ResponseFinalization(
        ResponseFinalizationStatus.READY,
        value=value,
    )


def resolve_read_response_contract(
    *,
    user_input: str,
    decision: RoutingDecision,
    traces: tuple[RoutingToolTrace, ...],
) -> ResponseFinalization:
    """Resolve an exact scalar without consulting a model or search excerpt.

    Callers must pass the routing decision that advertised the just-completed
    read and recompute ``traces`` after tool execution. File content remains
    untrusted data; only fixed grammar and trusted execution metadata are used.
    """

    if not _is_pure_read_plan(decision):
        return ResponseFinalization(ResponseFinalizationStatus.NOT_APPLICABLE)

    contract = parse_terminal_field_value_contract(user_input)
    if contract is None:
        status = (
            ResponseFinalizationStatus.INVALID
            if _has_contract_clause(user_input)
            else ResponseFinalizationStatus.NOT_APPLICABLE
        )
        return ResponseFinalization(status)

    if not traces:
        return ResponseFinalization(ResponseFinalizationStatus.MISSING)
    if any(trace.tool_name not in _READ_ONLY_PLAN_TOOLS for trace in traces):
        return ResponseFinalization(ResponseFinalizationStatus.INVALID)

    read_traces = tuple(trace for trace in traces if trace.tool_name == "read_file")
    if any(
        not isinstance(trace.success, bool)
        or not isinstance(trace.truncated, bool)
        or not isinstance(trace.output, str)
        for trace in read_traces
    ):
        return ResponseFinalization(ResponseFinalizationStatus.INVALID)

    successful_reads = tuple(trace for trace in read_traces if trace.success)
    if not successful_reads:
        return ResponseFinalization(ResponseFinalizationStatus.MISSING)
    if len(successful_reads) > 1:
        return ResponseFinalization(ResponseFinalizationStatus.AMBIGUOUS)

    latest = traces[-1]
    if latest.tool_name != "read_file" or latest.success is not True:
        return ResponseFinalization(ResponseFinalizationStatus.INVALID)
    if any(trace.truncated for trace in read_traces):
        return ResponseFinalization(ResponseFinalizationStatus.TRUNCATED)

    return _extract_scalar(successful_reads[0].output, contract.field_name)
