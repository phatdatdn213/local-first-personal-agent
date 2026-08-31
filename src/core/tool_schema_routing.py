"""Pure schema specialization and snapshot validation for tool routing."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any

from src.core.calendar_request import extract_local_calendar_event_arguments
from src.core.entity_request import (
    ENTITY_ID_ACTION_SPECS,
    extract_entity_tool_arguments,
)
from src.core.file_request import (
    extract_direct_read_arguments,
    is_safe_relative_path,
)
from src.core.local_files import MAX_LOCAL_ROOTS
from src.core.search_request import ExplicitQueryStatus, parse_search_request
from src.core.todo_request import (
    MAX_SQLITE_ROWID,
    TODO_ID_ACTION_ROUTE_NAMES,
    TODO_REMINDER_ROUTE_NAME,
    TODO_REMINDER_TOOL_NAME,
    extract_add_todo_title,
    extract_todo_tool_arguments,
)
from src.core.tool_routing import RoutingDecision
from src.core.types import ToolCall
from src.tools.validation import ToolArgumentValidationError, validate_tool_arguments


@dataclass(frozen=True)
class RoutingToolTrace:
    """Minimal trusted execution metadata used to specialize the next schema."""

    tool_name: str
    arguments: dict[str, Any] = field(repr=False)
    success: bool
    output: str = field(repr=False)
    truncated: bool = False


class SearchTargetStatus(str, Enum):
    """Fixed, data-free outcome of parsing search output for a read target."""

    FAILED = "failed"
    UNIQUE = "unique"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    TRUNCATED = "truncated"
    MALFORMED = "malformed"
    INVALID = "invalid"


@dataclass(frozen=True)
class SearchTargetResolution:
    """Keep target arguments internal while exposing only a fixed status."""

    status: SearchTargetStatus
    arguments: dict[str, Any] | None = field(default=None, repr=False)


def _json_object_without_duplicate_keys(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _bind_schema_constants(
    schema: dict[str, Any],
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Bind selected arguments as required constants on a copied tool schema."""

    parameters = schema["function"]["parameters"]
    properties = parameters.get("properties", {})
    required = list(parameters.get("required", []))
    for name, value in arguments.items():
        property_schema = properties.get(name)
        if not isinstance(property_schema, dict):
            continue
        property_schema["const"] = value
        property_schema["default"] = value
        if name not in required:
            required.append(name)
    parameters["required"] = required
    return schema


def _initial_search_arguments(user_input: str) -> dict[str, Any] | None:
    """Resolve only search arguments that are explicitly owned by code."""

    binding = parse_search_request(user_input)
    if binding.query_status in {
        ExplicitQueryStatus.INVALID,
        ExplicitQueryStatus.AMBIGUOUS,
    }:
        return None
    if binding.has_explicit_path and binding.path is None:
        return None
    if len(binding.root_indexes) > 1 or any(
        not 0 <= root_index <= MAX_LOCAL_ROOTS for root_index in binding.root_indexes
    ):
        return None

    arguments: dict[str, Any] = {
        "path": binding.path or "",
        "root_index": binding.root_indexes[0] if binding.root_indexes else 0,
    }
    if binding.query_status is ExplicitQueryStatus.VALID:
        arguments["query"] = binding.query
    return arguments


def _retry_search_arguments(
    user_input: str,
    traces: tuple[RoutingToolTrace, ...],
) -> dict[str, Any] | None:
    """Preserve executed scope and any explicit user-owned query on retry."""

    binding = parse_search_request(user_input)
    if binding.query_status in {
        ExplicitQueryStatus.INVALID,
        ExplicitQueryStatus.AMBIGUOUS,
    }:
        return None

    for trace in reversed(traces):
        if trace.tool_name != "search_local_files" or trace.success:
            continue
        path = trace.arguments.get("path", ".")
        root_index = trace.arguments.get("root_index", 0)
        if not isinstance(path, str):
            return None
        if (
            not isinstance(root_index, int)
            or isinstance(root_index, bool)
            or not 0 <= root_index <= MAX_LOCAL_ROOTS
        ):
            return None
        arguments: dict[str, Any] = {
            "path": path,
            "root_index": root_index,
        }
        if binding.query_status is ExplicitQueryStatus.VALID:
            arguments["query"] = binding.query
        return arguments
    return _initial_search_arguments(user_input)


def analyze_search_read_target(
    traces: tuple[RoutingToolTrace, ...],
) -> SearchTargetResolution | None:
    """Classify search output with deterministic fail-closed precedence.

    Precedence for mixed output is:
    truncated > malformed > invalid > ambiguous > unique > missing.
    """

    search_traces = tuple(trace for trace in traces if trace.tool_name == "search_local_files")
    if not search_traces:
        return None
    successful_traces = tuple(trace for trace in search_traces if trace.success)
    if not successful_traces:
        return SearchTargetResolution(SearchTargetStatus.FAILED)

    candidates: list[dict[str, Any]] = []
    saw_truncated = False
    saw_malformed = False
    saw_invalid = False
    for trace in successful_traces:
        trace_saw_truncated = False
        trace_saw_nontruncated_meta = False
        trace_saw_opaque_meta = False
        trace_has_candidate = False
        trace_meta_records = 0
        if not isinstance(trace.truncated, bool):
            saw_malformed = True
        elif trace.truncated:
            saw_truncated = True
            trace_saw_truncated = True
        if not isinstance(trace.output, str) or not trace.output:
            saw_malformed = True
            continue
        for line in trace.output.split("\n"):
            try:
                record = json.loads(
                    line,
                    object_pairs_hook=_json_object_without_duplicate_keys,
                )
            except (TypeError, ValueError, RecursionError):
                saw_malformed = True
                continue
            if not isinstance(record, dict):
                saw_malformed = True
                continue

            record_keys = set(record)
            if not record_keys:
                trace_meta_records += 1
                trace_saw_opaque_meta = True
                continue

            if record_keys == {"truncated"}:
                trace_meta_records += 1
                truncated = record["truncated"]
                if not isinstance(truncated, bool):
                    saw_malformed = True
                elif truncated:
                    saw_truncated = True
                    trace_saw_truncated = True
                else:
                    trace_saw_nontruncated_meta = True
                continue

            if record_keys == {"meta"}:
                trace_meta_records += 1
                meta = record["meta"]
                if not isinstance(meta, dict) or set(meta) not in (
                    {"truncated"},
                    {"truncated", "message"},
                ):
                    saw_malformed = True
                    continue
                truncated = meta["truncated"]
                message = meta.get("message")
                if not isinstance(truncated, bool) or (
                    "message" in meta and not isinstance(message, str)
                ):
                    saw_malformed = True
                elif truncated:
                    saw_truncated = True
                    trace_saw_truncated = True
                else:
                    trace_saw_nontruncated_meta = True
                continue

            if record_keys not in (
                {"read_file_args"},
                {"read_file_args", "match_text"},
            ):
                saw_malformed = True
                continue
            if "match_text" in record and not isinstance(record["match_text"], str):
                saw_malformed = True

            arguments = record["read_file_args"]
            if not isinstance(arguments, dict) or set(arguments) != {
                "path",
                "root_index",
            }:
                saw_invalid = True
                continue
            path = arguments.get("path")
            root_index = arguments.get("root_index")
            if (
                not isinstance(path, str)
                or not is_safe_relative_path(path)
                or not isinstance(root_index, int)
                or isinstance(root_index, bool)
                or not 1 <= root_index <= MAX_LOCAL_ROOTS
            ):
                saw_invalid = True
                continue
            candidate = {"path": path, "root_index": root_index}
            trace_has_candidate = True
            if candidate not in candidates:
                candidates.append(candidate)

        if trace_meta_records > 1 or (
            trace_has_candidate
            and (trace_saw_nontruncated_meta or (trace_saw_opaque_meta and not trace_saw_truncated))
        ):
            saw_malformed = True

    if saw_truncated:
        return SearchTargetResolution(SearchTargetStatus.TRUNCATED)
    if saw_malformed:
        return SearchTargetResolution(SearchTargetStatus.MALFORMED)
    if saw_invalid:
        return SearchTargetResolution(SearchTargetStatus.INVALID)
    if len(candidates) > 1:
        return SearchTargetResolution(SearchTargetStatus.AMBIGUOUS)
    if len(candidates) == 1:
        return SearchTargetResolution(
            SearchTargetStatus.UNIQUE,
            arguments=deepcopy(candidates[0]),
        )
    return SearchTargetResolution(SearchTargetStatus.MISSING)


def resolve_read_file_arguments(
    decision: RoutingDecision,
    *,
    user_input: str,
    traces: tuple[RoutingToolTrace, ...],
) -> dict[str, Any] | None:
    """Resolve the sole validated read target for a routed decision."""

    if decision.source == "transition:retry_read":
        for trace in reversed(traces):
            if trace.tool_name == "read_file" and not trace.success:
                return deepcopy(trace.arguments)
        return None
    if decision.source in {"explicit_tool", "intent"} and "read_file" in decision.tool_names:
        extracted = extract_direct_read_arguments(user_input)
        return dict(extracted) if extracted is not None else None
    if decision.source != "transition:search_then_read":
        return None

    resolution = analyze_search_read_target(traces)
    if (
        resolution is None
        or resolution.status is not SearchTargetStatus.UNIQUE
        or resolution.arguments is None
    ):
        return None
    return deepcopy(resolution.arguments)


def _is_title_only_todo_route(
    tool_name: str,
    decision: RoutingDecision,
) -> bool:
    """Whether code owns the complete semantics of one simple todo request."""

    return (
        tool_name == "add_todo"
        and decision.source == "intent"
        and decision.tool_names == ("add_todo",)
        and decision.planned_tool_names == ("add_todo",)
        and "todo_add" in decision.matched_routes
    )


def _is_complete_todo_id_route(
    tool_name: str,
    decision: RoutingDecision,
) -> bool:
    """Whether one exact completion ID is the complete routed user intent."""

    return tool_name == "complete_todo" and _is_todo_mutation_route(
        tool_name,
        decision,
    )


def _is_todo_mutation_route(
    tool_name: str,
    decision: RoutingDecision,
) -> bool:
    """Whether code can own every argument of one routed todo mutation."""

    route_name = (
        TODO_REMINDER_ROUTE_NAME
        if tool_name == TODO_REMINDER_TOOL_NAME
        else TODO_ID_ACTION_ROUTE_NAMES.get(tool_name)
    )
    return (
        route_name is not None
        and decision.source in {"intent", "explicit_tool"}
        and decision.tool_names == (tool_name,)
        and decision.planned_tool_names == (tool_name,)
        and decision.matched_routes == (route_name,)
        and decision.requires_tool_call
    )


def _is_entity_id_mutation_route(
    tool_name: str,
    decision: RoutingDecision,
) -> bool:
    """Whether code owns one exact destructive entity-ID request."""

    spec = ENTITY_ID_ACTION_SPECS.get(tool_name)
    return (
        spec is not None
        and decision.source in {"intent", "explicit_tool"}
        and decision.tool_names == (tool_name,)
        and decision.planned_tool_names == (tool_name,)
        and decision.matched_routes == (spec.route_name,)
        and decision.requires_tool_call
    )


def _is_local_calendar_create_route(
    tool_name: str,
    decision: RoutingDecision,
) -> bool:
    """Whether code owns every field of one local-only event request."""

    return (
        tool_name == "create_calendar_event"
        and decision.source == "intent"
        and decision.tool_names == (tool_name,)
        and decision.planned_tool_names == (tool_name,)
        and decision.matched_routes == ("calendar_create",)
        and decision.requires_tool_call
    )


def _is_fully_bound_code_owned_write_route(
    tool_name: str,
    decision: RoutingDecision,
) -> bool:
    return (
        _is_title_only_todo_route(
            tool_name,
            decision,
        )
        or _is_todo_mutation_route(
            tool_name,
            decision,
        )
        or _is_entity_id_mutation_route(tool_name, decision)
        or _is_local_calendar_create_route(tool_name, decision)
    )


def _todo_mutation_base_schema_is_exact(
    tool_name: str,
    schema: dict[str, Any],
) -> bool:
    """Accept only reviewed built-in todo mutation argument surfaces."""

    function = schema.get("function")
    if not isinstance(function, dict):
        return False
    parameters = function.get("parameters")
    if not isinstance(parameters, dict):
        return False
    properties = parameters.get("properties")
    required = parameters.get("required")
    if not isinstance(properties, dict) or not isinstance(required, list):
        return False
    todo_id_schema = properties.get("todo_id")
    id_contract = (
        schema.get("type") == "function"
        and function.get("name") == tool_name
        and parameters.get("type") == "object"
        and parameters.get("additionalProperties") is False
        and isinstance(todo_id_schema, dict)
        and todo_id_schema.get("type") == "integer"
        and type(todo_id_schema.get("minimum")) is int
        and todo_id_schema.get("minimum") == 1
        and type(todo_id_schema.get("maximum")) is int
        and todo_id_schema.get("maximum") == MAX_SQLITE_ROWID
    )
    if not id_contract:
        return False
    if tool_name == TODO_REMINDER_TOOL_NAME:
        remind_at_schema = properties.get("remind_at")
        return (
            set(properties) == {"todo_id", "remind_at"}
            and required == ["todo_id", "remind_at"]
            and isinstance(remind_at_schema, dict)
            and remind_at_schema.get("type") == "string"
        )
    return (
        tool_name in TODO_ID_ACTION_ROUTE_NAMES
        and set(properties) == {"todo_id"}
        and required == ["todo_id"]
    )


def _entity_id_mutation_base_schema_is_exact(
    tool_name: str,
    schema: dict[str, Any],
) -> bool:
    """Accept only one reviewed integer-ID argument and no extras."""

    spec = ENTITY_ID_ACTION_SPECS.get(tool_name)
    function = schema.get("function")
    if spec is None or not isinstance(function, dict):
        return False
    parameters = function.get("parameters")
    if not isinstance(parameters, dict):
        return False
    properties = parameters.get("properties")
    required = parameters.get("required")
    if not isinstance(properties, dict) or not isinstance(required, list):
        return False
    id_schema = properties.get(spec.argument_name)
    return (
        schema.get("type") == "function"
        and function.get("name") == tool_name
        and parameters.get("type") == "object"
        and parameters.get("additionalProperties") is False
        and set(properties) == {spec.argument_name}
        and required == [spec.argument_name]
        and isinstance(id_schema, dict)
        and id_schema.get("type") == "integer"
        and type(id_schema.get("minimum")) is int
        and id_schema.get("minimum") == 1
        and type(id_schema.get("maximum")) is int
        and id_schema.get("maximum") == MAX_SQLITE_ROWID
    )


def _local_calendar_base_schema_is_exact(schema: dict[str, Any]) -> bool:
    """Accept only the reviewed built-in calendar creation surface."""

    function = schema.get("function")
    if not isinstance(function, dict):
        return False
    parameters = function.get("parameters")
    if not isinstance(parameters, dict):
        return False
    properties = parameters.get("properties")
    required = parameters.get("required")
    if not isinstance(properties, dict) or not isinstance(required, list):
        return False
    expected_types = {
        "title": "string",
        "start_at": "string",
        "end_at": "string",
        "description": "string",
        "location": "string",
        "sync_google": "boolean",
    }
    return (
        schema.get("type") == "function"
        and function.get("name") == "create_calendar_event"
        and parameters.get("type") == "object"
        and parameters.get("additionalProperties") is False
        and set(properties) == set(expected_types)
        and required == ["title", "start_at"]
        and all(
            isinstance(properties.get(name), dict) and properties[name].get("type") == expected_type
            for name, expected_type in expected_types.items()
        )
        and properties["sync_google"].get("default") is False
    )


def resolve_routing_tool_arguments(
    tool_name: str,
    decision: RoutingDecision,
    *,
    user_input: str,
    traces: tuple[RoutingToolTrace, ...],
) -> dict[str, Any] | None:
    """Resolve the narrow set of arguments owned by deterministic routing."""

    if tool_name == "search_local_files":
        if decision.source in {"explicit_tool", "intent"} and tool_name in decision.tool_names:
            return _initial_search_arguments(user_input)
        if decision.source == "transition:retry_search":
            return _retry_search_arguments(user_input, traces)
        return None
    if tool_name == "read_file":
        return resolve_read_file_arguments(
            decision,
            user_input=user_input,
            traces=traces,
        )
    if _is_title_only_todo_route(tool_name, decision):
        title = extract_add_todo_title(user_input)
        return {"title": title} if title is not None else None
    if _is_local_calendar_create_route(tool_name, decision):
        return extract_local_calendar_event_arguments(user_input)
    if _is_todo_mutation_route(tool_name, decision):
        return extract_todo_tool_arguments(user_input, tool_name)
    if _is_entity_id_mutation_route(tool_name, decision):
        return extract_entity_tool_arguments(user_input, tool_name)
    return None


def _narrow_schema_to_exact_bindings(
    schema: dict[str, Any],
    bindings: dict[str, Any],
) -> dict[str, Any]:
    """Expose only fields whose complete semantics are owned by code."""

    parameters = schema["function"]["parameters"]
    properties = parameters.get("properties")
    required = parameters.get("required")
    if (
        not isinstance(properties, dict)
        or not isinstance(required, list)
        or set(required) != set(bindings)
        or parameters.get("additionalProperties") is not False
    ):
        return schema
    try:
        validate_tool_arguments(parameters, bindings)
    except ToolArgumentValidationError:
        return schema
    selected: dict[str, Any] = {}
    for name, value in bindings.items():
        property_schema = properties.get(name)
        if (
            not isinstance(property_schema, dict)
            or "const" not in property_schema
            or type(property_schema["const"]) is not type(value)
            or property_schema["const"] != value
        ):
            return schema
        selected[name] = property_schema
    parameters["properties"] = selected
    parameters["required"] = list(bindings)
    parameters["additionalProperties"] = False
    return schema


def specialize_tool_schema(
    tool_name: str,
    schema: dict[str, Any],
    decision: RoutingDecision,
    *,
    user_input: str,
    traces: tuple[RoutingToolTrace, ...],
) -> dict[str, Any]:
    """Return a copied, step-specific schema without mutating a shared tool."""

    specialized = deepcopy(schema)
    const_arguments = resolve_routing_tool_arguments(
        tool_name,
        decision,
        user_input=user_input,
        traces=traces,
    )
    if not const_arguments:
        return specialized
    if _is_todo_mutation_route(
        tool_name,
        decision,
    ) and not _todo_mutation_base_schema_is_exact(tool_name, specialized):
        return specialized
    if _is_entity_id_mutation_route(
        tool_name,
        decision,
    ) and not _entity_id_mutation_base_schema_is_exact(tool_name, specialized):
        return specialized
    if _is_local_calendar_create_route(
        tool_name,
        decision,
    ) and not _local_calendar_base_schema_is_exact(specialized):
        return specialized
    specialized = _bind_schema_constants(specialized, const_arguments)
    if _is_fully_bound_code_owned_write_route(tool_name, decision):
        return _narrow_schema_to_exact_bindings(
            specialized,
            const_arguments,
        )
    return specialized


def _authoritative_argument_names(
    tool_name: str,
    decision: RoutingDecision,
) -> frozenset[str]:
    """Return reviewed fields that may replace model-owned values."""

    if (
        tool_name == "read_file"
        and decision.tool_names == ("read_file",)
        and decision.source
        in {
            "intent",
            "explicit_tool",
            "transition:search_then_read",
            "transition:retry_read",
        }
    ):
        # An omitted root is also authoritative: the model may not select one.
        return frozenset({"path", "root_index"})
    if _is_title_only_todo_route(tool_name, decision):
        return frozenset({"title"})
    if _is_todo_mutation_route(tool_name, decision):
        if tool_name == TODO_REMINDER_TOOL_NAME:
            return frozenset({"todo_id", "remind_at"})
        return frozenset({"todo_id"})
    if _is_entity_id_mutation_route(tool_name, decision):
        spec = ENTITY_ID_ACTION_SPECS[tool_name]
        return frozenset({spec.argument_name})
    if _is_local_calendar_create_route(tool_name, decision):
        return frozenset({"title", "start_at", "sync_google"})
    return frozenset()


def _binding_contract_is_exact(
    parameters: dict[str, Any],
    bindings: dict[str, Any],
) -> tuple[bool, bool]:
    """Return ``(advertised, valid)`` for router-owned schema constants."""

    properties = parameters.get("properties")
    required = parameters.get("required")
    if not isinstance(properties, dict) or not isinstance(required, list):
        return False, False
    advertised = any(
        isinstance(properties.get(name), dict) and "const" in properties[name] for name in bindings
    )
    valid = advertised and all(
        isinstance(properties.get(name), dict)
        and "const" in properties[name]
        and type(properties[name]["const"]) is type(value)
        and properties[name]["const"] == value
        and name in required
        for name, value in bindings.items()
    )
    return advertised, valid


def _fully_bound_write_schema_contract_is_exact(
    parameters: dict[str, Any],
    bindings: dict[str, Any],
) -> bool:
    """Require the complete advertised write surface to be code-owned."""

    properties = parameters.get("properties")
    required = parameters.get("required")
    advertised, valid = _binding_contract_is_exact(parameters, bindings)
    return (
        advertised
        and valid
        and bool(bindings)
        and isinstance(properties, dict)
        and set(properties) == set(bindings)
        and isinstance(required, list)
        and set(required) == set(bindings)
        and parameters.get("additionalProperties") is False
    )


def materialize_routing_tool_call_bindings(
    tool_calls: list[ToolCall],
    schemas: list[dict[str, Any]] | None,
    decision: RoutingDecision,
    *,
    user_input: str,
    traces: tuple[RoutingToolTrace, ...],
    recover_fully_bound_calls: bool = True,
) -> list[ToolCall]:
    """Apply reviewed routing bindings before exact snapshot validation.

    Generic defaults and arbitrary connector-provided ``const`` values are
    never hydrated. A malformed provider call is recoverable only when a
    reviewed, single-tool route deterministically owns every required field.
    """

    parameters_by_name: dict[str, dict[str, Any]] = {}
    duplicate_schema_names: set[str] = set()
    for schema in schemas or []:
        function = schema.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        parameters = function.get("parameters")
        if isinstance(name, str) and isinstance(parameters, dict):
            if name in parameters_by_name:
                duplicate_schema_names.add(name)
            else:
                parameters_by_name[name] = parameters

    materialized: list[ToolCall] = []
    for tool_call in tool_calls:
        arguments = deepcopy(tool_call.arguments)
        parse_error = tool_call.parse_error
        bindings = resolve_routing_tool_arguments(
            tool_call.name,
            decision,
            user_input=user_input,
            traces=traces,
        )
        parameters = (
            None
            if tool_call.name in duplicate_schema_names
            else parameters_by_name.get(tool_call.name)
        )
        if bindings and parameters is not None:
            advertised, contract_valid = _binding_contract_is_exact(
                parameters,
                bindings,
            )
            fully_bound_write_route = _is_fully_bound_code_owned_write_route(
                tool_call.name,
                decision,
            )
            fully_bound_write_contract_valid = _fully_bound_write_schema_contract_is_exact(
                parameters,
                bindings,
            )
            todo_mutation_route = _is_todo_mutation_route(
                tool_call.name,
                decision,
            )
            entity_id_mutation_route = _is_entity_id_mutation_route(
                tool_call.name,
                decision,
            )
            if fully_bound_write_route and not fully_bound_write_contract_valid:
                parse_error = "Routing binding contract không hợp lệ."
            elif (todo_mutation_route or entity_id_mutation_route) and len(tool_calls) != 1:
                parse_error = "Routing binding contract không hợp lệ."
            elif advertised and not contract_valid:
                parse_error = "Routing binding contract không hợp lệ."
            elif advertised and contract_valid:
                authoritative_names = (
                    _authoritative_argument_names(tool_call.name, decision)
                    if recover_fully_bound_calls
                    else frozenset()
                )
                required = parameters.get("required", [])
                fully_bound = (
                    bool(authoritative_names)
                    and isinstance(required, list)
                    and set(required) <= set(bindings)
                )
                if (
                    fully_bound_write_route
                    and fully_bound_write_contract_valid
                    and fully_bound
                    and len(tool_calls) == 1
                ):
                    arguments = deepcopy(bindings)
                    parse_error = None
                elif fully_bound_write_route:
                    # Write recovery is intentionally all-or-nothing. A
                    # multi-call batch or disabled rollback preserves the raw
                    # call so exact snapshot validation can reject it.
                    pass
                elif fully_bound and parse_error is not None:
                    arguments = deepcopy(bindings)
                    parse_error = None
                elif isinstance(arguments, dict) and parse_error is None:
                    if fully_bound:
                        for name in authoritative_names:
                            arguments.pop(name, None)
                    for name, value in bindings.items():
                        if fully_bound or name not in arguments:
                            arguments[name] = deepcopy(value)
        materialized.append(
            ToolCall(
                id=tool_call.id,
                name=tool_call.name,
                arguments=arguments,
                parse_error=parse_error,
            )
        )
    return materialized


def constrain_schema_bound_decision(
    decision: RoutingDecision,
    *,
    user_input: str,
    traces: tuple[RoutingToolTrace, ...],
    max_tool_retries: int,
) -> RoutingDecision:
    """Fail closed when a transition lacks an exact binding or retry budget."""

    if max_tool_retries < 0:
        raise ValueError("max_tool_retries must be non-negative")

    if (
        _is_local_calendar_create_route("create_calendar_event", decision)
        and extract_local_calendar_event_arguments(user_input) is None
    ):
        return replace(
            decision,
            tool_names=(),
            planned_tool_names=(),
            source="intent:calendar_create_arguments_unresolved",
            model_instruction=(
                "Yêu cầu tạo lịch local chưa có đúng một tiêu đề trong dấu ngoặc kép, "
                "một thời gian ISO 8601 kèm múi giờ và xác nhận chỉ lưu trên máy. "
                "Không đoán trường hoặc gọi tool; hãy yêu cầu người dùng cung cấp đủ."
            ),
            requires_tool_call=False,
        )

    if (
        _is_complete_todo_id_route("complete_todo", decision)
        and extract_todo_tool_arguments(user_input, "complete_todo") is None
    ):
        return replace(
            decision,
            tool_names=(),
            source="intent:todo_complete_id_unresolved",
            model_instruction=(
                "Yêu cầu hoàn thành todo chưa có đúng một #ID hợp lệ. Không đoán ID "
                "hoặc gọi tool; hãy yêu cầu người dùng cung cấp một #ID duy nhất."
            ),
            requires_tool_call=False,
        )

    for tool_name in (*TODO_ID_ACTION_ROUTE_NAMES, TODO_REMINDER_TOOL_NAME):
        if (
            tool_name != "complete_todo"
            and _is_todo_mutation_route(tool_name, decision)
            and extract_todo_tool_arguments(user_input, tool_name) is None
        ):
            needs_time = tool_name == TODO_REMINDER_TOOL_NAME
            return replace(
                decision,
                tool_names=(),
                source=f"intent:{tool_name}_arguments_unresolved",
                model_instruction=(
                    "Yêu cầu đặt reminder chưa có đúng một #ID và thời gian ISO 8601 "
                    "kèm múi giờ. Không đoán; hãy yêu cầu người dùng cung cấp đủ."
                    if needs_time
                    else (
                        "Yêu cầu thay đổi todo chưa có đúng một #ID hợp lệ. Không đoán "
                        "ID hoặc gọi tool; hãy yêu cầu người dùng cung cấp một #ID duy nhất."
                    )
                ),
                requires_tool_call=False,
            )

    for tool_name in ENTITY_ID_ACTION_SPECS:
        if (
            _is_entity_id_mutation_route(tool_name, decision)
            and extract_entity_tool_arguments(user_input, tool_name) is None
        ):
            return replace(
                decision,
                tool_names=(),
                source=f"intent:{tool_name}_arguments_unresolved",
                model_instruction=(
                    "Yêu cầu xóa hoặc hủy chưa có đúng một #ID hợp lệ. Không đoán "
                    "ID hoặc gọi tool; hãy yêu cầu người dùng cung cấp một #ID duy nhất."
                ),
                requires_tool_call=False,
            )

    if (
        decision.source in {"intent", "explicit_tool"}
        and "search_local_files" in decision.tool_names
    ):
        search_binding = parse_search_request(user_input)
        invalid_search_request = (
            search_binding.query_status
            in {
                ExplicitQueryStatus.INVALID,
                ExplicitQueryStatus.AMBIGUOUS,
            }
            or (search_binding.has_explicit_path and search_binding.path is None)
            or len(search_binding.root_indexes) > 1
            or any(
                not 0 <= root_index <= MAX_LOCAL_ROOTS for root_index in search_binding.root_indexes
            )
        )
        if invalid_search_request:
            return replace(
                decision,
                tool_names=(),
                source="intent:search_scope_unresolved",
                model_instruction=(
                    "Query hoặc phạm vi search chưa biểu diễn được bằng đúng một "
                    "literal, một path tương đối và một root (hoặc root 0 cho mọi "
                    "root). Không đoán hoặc tự mở rộng scope; hãy hỏi người dùng "
                    "làm rõ."
                ),
                requires_tool_call=False,
            )

    direct_arguments = extract_direct_read_arguments(user_input)
    direct_root = direct_arguments.get("root_index") if direct_arguments is not None else None
    if (
        decision.source in {"intent", "explicit_tool"}
        and "read_file" in decision.tool_names
        and (
            direct_arguments is None
            or (
                direct_root is not None
                and (
                    not isinstance(direct_root, int)
                    or isinstance(direct_root, bool)
                    or not 1 <= direct_root <= MAX_LOCAL_ROOTS
                )
            )
        )
    ):
        return replace(
            decision,
            tool_names=(),
            source="intent:direct_read_target_unresolved",
            model_instruction=(
                "Yêu cầu đọc file chưa có đúng một path tương đối hợp lệ. "
                "Không đoán file; hãy hỏi người dùng cung cấp path và root nếu cần."
            ),
            requires_tool_call=False,
        )

    if (
        decision.source == "transition:search_then_read"
        and resolve_read_file_arguments(
            decision,
            user_input=user_input,
            traces=traces,
        )
        is None
    ):
        return replace(
            decision,
            tool_names=(),
            source="transition:search_target_unresolved",
            model_instruction=(
                "Search không trả về đúng một read_file_args hợp lệ. Không đoán hoặc "
                "tự chọn file; hãy nêu rằng chưa có một kết quả duy nhất và hỏi người "
                "dùng làm rõ nếu cần."
            ),
            requires_tool_call=False,
        )

    retry_tools = {
        "transition:retry_read": "read_file",
        "transition:retry_search": "search_local_files",
    }
    retry_tool = retry_tools.get(decision.source)
    if retry_tool is None:
        return decision
    failure_count = sum(trace.tool_name == retry_tool and not trace.success for trace in traces)
    if failure_count <= max_tool_retries:
        return decision
    return replace(
        decision,
        tool_names=(),
        source="transition:retry_exhausted",
        model_instruction=(
            "Tool vẫn lỗi sau retry budget. Không gọi lại tool; thông báo ngắn gọn "
            "rằng thao tác chưa hoàn tất và giữ nguyên dữ liệu."
        ),
        requires_tool_call=False,
    )


def tool_call_batch_matches_advertised_schemas(
    tool_calls: list[ToolCall],
    schemas: list[dict[str, Any]] | None,
) -> bool:
    """Validate a model batch against the exact schemas from that model turn."""

    parameters_by_name: dict[str, dict[str, Any]] = {}
    for schema in schemas or []:
        function = schema.get("function")
        if not isinstance(function, dict):
            return False
        name = function.get("name")
        parameters = function.get("parameters")
        if not isinstance(name, str) or not isinstance(parameters, dict):
            return False
        if name in parameters_by_name:
            return False
        parameters_by_name[name] = parameters
    for tool_call in tool_calls:
        if tool_call.parse_error is not None:
            return False
        parameters = parameters_by_name.get(tool_call.name)
        if parameters is None:
            return False
        try:
            validate_tool_arguments(parameters, tool_call.arguments)
        except ToolArgumentValidationError:
            return False
    return True
