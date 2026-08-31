"""Pure contracts for step-specific tool schemas."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from src.core.entity_request import ENTITY_ID_ACTION_SPECS
from src.core.todo_request import MAX_SQLITE_ROWID
from src.core.tool_routing import RoutingDecision
from src.core.tool_schema_routing import (
    RoutingToolTrace,
    SearchTargetStatus,
    analyze_search_read_target,
    constrain_schema_bound_decision,
    materialize_routing_tool_call_bindings,
    resolve_read_file_arguments,
    specialize_tool_schema,
    tool_call_batch_matches_advertised_schemas,
)
from src.core.types import ToolCall
from src.tools.builtin.read_file import ReadFileTool
from src.tools.builtin.search_local_files import SearchLocalFilesTool
from src.tools.builtin.todo_tools import (
    AddTodoTool,
    ArchiveTodoTool,
    ClearTodoReminderTool,
    CompleteTodoTool,
    DeleteCompletedTodoTool,
    RestoreArchivedTodoTool,
    SetTodoReminderTool,
)


def _search_schema(root: Path) -> dict[str, object]:
    return SearchLocalFilesTool([root]).to_schema()


def _add_todo_schema() -> dict[str, object]:
    parameters = deepcopy(AddTodoTool.parameters)
    parameters.setdefault("additionalProperties", False)
    return {
        "type": "function",
        "function": {
            "name": "add_todo",
            "description": AddTodoTool.description,
            "parameters": parameters,
        },
    }


def _todo_add_decision() -> RoutingDecision:
    return RoutingDecision(
        tool_names=("add_todo",),
        source="intent",
        matched_routes=("todo_add",),
        planned_tool_names=("add_todo",),
        requires_tool_call=True,
    )


def _complete_todo_schema() -> dict[str, object]:
    parameters = deepcopy(CompleteTodoTool.parameters)
    parameters.setdefault("additionalProperties", False)
    return {
        "type": "function",
        "function": {
            "name": "complete_todo",
            "description": CompleteTodoTool.description,
            "parameters": parameters,
        },
    }


def _todo_complete_decision(
    *,
    source: str = "intent",
) -> RoutingDecision:
    return RoutingDecision(
        tool_names=("complete_todo",),
        source=source,
        matched_routes=("todo_complete",),
        planned_tool_names=("complete_todo",),
        requires_tool_call=True,
    )


def _todo_mutation_schema(tool_class: type) -> dict[str, object]:
    parameters = deepcopy(tool_class.parameters)
    parameters.setdefault("additionalProperties", False)
    return {
        "type": "function",
        "function": {
            "name": tool_class.name,
            "description": tool_class.description,
            "parameters": parameters,
        },
    }


def _todo_mutation_decision(tool_name: str, route_name: str) -> RoutingDecision:
    return RoutingDecision(
        tool_names=(tool_name,),
        source="explicit_tool",
        matched_routes=(route_name,),
        planned_tool_names=(tool_name,),
        requires_tool_call=True,
    )


def _entity_mutation_schema(
    tool_name: str,
    argument_name: str,
) -> dict[str, object]:
    return {
        "type": "function",
        "function": {
            "name": tool_name,
            "description": "Synthetic destructive entity tool.",
            "parameters": {
                "type": "object",
                "properties": {
                    argument_name: {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_SQLITE_ROWID,
                    },
                },
                "required": [argument_name],
                "additionalProperties": False,
            },
        },
    }


def _entity_mutation_decision(tool_name: str) -> RoutingDecision:
    return RoutingDecision(
        tool_names=(tool_name,),
        source="explicit_tool",
        matched_routes=(ENTITY_ID_ACTION_SPECS[tool_name].route_name,),
        planned_tool_names=(tool_name,),
        requires_tool_call=True,
    )


def _empty_generic_schema(name: str = "generic_tool") -> dict[str, object]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": "Synthetic generic tool.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    }


def test_search_route_honors_explicit_scope_without_mutating_base_schema(
    tmp_path: Path,
) -> None:
    original = _search_schema(tmp_path)
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="intent",
        matched_routes=("file_search_read",),
        planned_tool_names=("search_local_files", "read_file"),
    )

    specialized = specialize_tool_schema(
        "search_local_files",
        original,
        decision,
        user_input="Tìm KEY trong file src/core/agent.py ở root 1 rồi đọc",
        traces=(),
    )

    properties = specialized["function"]["parameters"]["properties"]  # type: ignore[index]
    assert properties["path"]["const"] == "src/core/agent.py"
    assert properties["root_index"]["const"] == 1
    assert "const" not in properties["query"]
    required = specialized["function"]["parameters"]["required"]  # type: ignore[index]
    assert set(required) == {"query", "path", "root_index"}
    base_properties = original["function"]["parameters"]["properties"]  # type: ignore[index]
    assert "const" not in base_properties["path"]
    assert "const" not in base_properties["root_index"]


def test_exact_search_identifier_also_binds_explicit_scope(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="explicit_tool",
        planned_tool_names=("search_local_files",),
        requires_tool_call=True,
    )

    specialized = specialize_tool_schema(
        "search_local_files",
        _search_schema(tmp_path),
        decision,
        user_input=("Dùng search_local_files query=src/core path=tests/unit root_index=1"),
        traces=(),
    )

    parameters = specialized["function"]["parameters"]  # type: ignore[index]
    assert parameters["properties"]["query"]["const"] == "src/core"
    assert parameters["properties"]["path"]["const"] == "tests/unit"
    assert parameters["properties"]["root_index"]["const"] == 1
    assert set(parameters["required"]) == {"query", "path", "root_index"}
    assert not tool_call_batch_matches_advertised_schemas(
        [
            ToolCall(
                id="broadened",
                name="search_local_files",
                arguments={
                    "query": "KEY",
                    "path": "",
                    "root_index": 0,
                },
            )
        ],
        [specialized],
    )


def test_explicit_search_query_is_bound_without_contaminating_scope(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="intent",
        planned_tool_names=("search_local_files", "read_file"),
        requires_tool_call=True,
    )

    specialized = specialize_tool_schema(
        "search_local_files",
        _search_schema(tmp_path),
        decision,
        user_input=("Tìm rồi đọc file chứa query=`src/core root 2` trên mọi allowed root"),
        traces=(),
    )

    properties = specialized["function"]["parameters"]["properties"]  # type: ignore[index]
    assert properties["query"]["const"] == "src/core root 2"
    assert properties["path"]["const"] == ""
    assert properties["root_index"]["const"] == 0


@pytest.mark.parametrize(
    "user_input",
    (
        "Dùng search_local_files query=KEY path=../outside root_index=1",
        "Tìm KEY trong src/core ở root 1 và root 2",
        "Dùng search_local_files query=KEY path=src/core root_index=999",
        "Dùng search_local_files query=",
        "Dùng search_local_files query=`ONE` query=`TWO`",
    ),
)
def test_unrepresentable_search_scope_fails_closed(
    user_input: str,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="explicit_tool",
        planned_tool_names=("search_local_files",),
        requires_tool_call=True,
    )

    constrained = constrain_schema_bound_decision(
        decision,
        user_input=user_input,
        traces=(),
        max_tool_retries=1,
    )

    assert constrained.source == "intent:search_scope_unresolved"
    assert constrained.tool_names == ()
    assert constrained.requires_tool_call is False


def test_missing_code_owned_search_arguments_are_materialized_on_a_copy(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="intent",
        planned_tool_names=("search_local_files", "read_file"),
        requires_tool_call=True,
    )
    schema = specialize_tool_schema(
        "search_local_files",
        _search_schema(tmp_path),
        decision,
        user_input="Tìm rồi đọc query=`NEEDLE` trong path=src/core ở root 1",
        traces=(),
    )
    original = ToolCall(
        id="search",
        name="search_local_files",
        arguments={"case_sensitive": False},
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input="Tìm rồi đọc query=`NEEDLE` trong path=src/core ở root 1",
        traces=(),
    )

    assert original.arguments == {"case_sensitive": False}
    assert materialized[0] is not original
    assert materialized[0].arguments == {
        "case_sensitive": False,
        "query": "NEEDLE",
        "path": "src/core",
        "root_index": 1,
    }
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_materialization_preserves_conflicts_for_snapshot_rejection(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="intent",
        planned_tool_names=("search_local_files",),
        requires_tool_call=True,
    )
    user_input = "Tìm file query=`NEEDLE` trong path=src ở root 1"
    schema = specialize_tool_schema(
        "search_local_files",
        _search_schema(tmp_path),
        decision,
        user_input=user_input,
        traces=(),
    )
    conflicting = ToolCall(
        id="conflict",
        name="search_local_files",
        arguments={
            "query": "OTHER",
            "path": "",
            "root_index": 0,
        },
    )

    materialized = materialize_routing_tool_call_bindings(
        [conflicting],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert materialized[0].arguments == conflicting.arguments
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_materialization_never_hydrates_generic_schema_defaults(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="fallback",
    )
    original = ToolCall(
        id="fallback",
        name="search_local_files",
        arguments={"query": "NEEDLE"},
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [_search_schema(tmp_path)],
        decision,
        user_input="Phân tích cách tiếp cận",
        traces=(),
    )

    assert materialized[0].arguments == {"query": "NEEDLE"}


def test_todo_add_title_is_bound_without_mutating_base_schema() -> None:
    decision = _todo_add_decision()
    original = _add_todo_schema()

    specialized = specialize_tool_schema(
        "add_todo",
        original,
        decision,
        user_input="Thêm việc cần làm Mua sữa.",
        traces=(),
    )

    parameters = specialized["function"]["parameters"]  # type: ignore[index]
    properties = parameters["properties"]
    assert set(properties) == {"title"}
    assert properties["title"]["const"] == "Mua sữa"
    assert properties["title"]["default"] == "Mua sữa"
    assert parameters["required"] == ["title"]
    assert parameters["additionalProperties"] is False
    original_properties = original["function"]["parameters"]["properties"]  # type: ignore[index]
    assert set(original_properties) == {"title", "description", "due_at"}
    assert "const" not in original_properties["title"]


def test_todo_add_missing_title_reconstructs_title_only_on_a_copy() -> None:
    decision = _todo_add_decision()
    user_input = "Thêm todo Mua sữa"
    schema = specialize_tool_schema(
        "add_todo",
        _add_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    original = ToolCall(
        id="todo",
        name="add_todo",
        arguments={"description": "Loại không đường"},
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert original.arguments == {"description": "Loại không đường"}
    assert materialized[0] is not original
    assert materialized[0].arguments == {"title": "Mua sữa"}
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_todo_add_conflict_and_optional_fields_reconstruct_title_only() -> None:
    decision = _todo_add_decision()
    user_input = "Thêm việc cần làm Gửi báo cáo"
    schema = specialize_tool_schema(
        "add_todo",
        _add_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    original = ToolCall(
        id="todo",
        name="add_todo",
        arguments={
            "title": "MODEL_SELECTED_TITLE",
            "description": "Bản tổng hợp tuần",
            "due_at": "2026-07-27T09:00:00+07:00",
        },
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert original.arguments["title"] == "MODEL_SELECTED_TITLE"
    assert materialized[0].arguments == {"title": "Gửi báo cáo"}
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_fully_bound_todo_can_recover_malformed_provider_arguments() -> None:
    decision = _todo_add_decision()
    user_input = "Tạo todo Gọi khách hàng"
    schema = specialize_tool_schema(
        "add_todo",
        _add_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    malformed = ToolCall(
        id="todo",
        name="add_todo",
        arguments={},
        parse_error="PRIVATE_RAW_PARSE_ERROR",
    )

    materialized = materialize_routing_tool_call_bindings(
        [malformed],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert malformed.parse_error == "PRIVATE_RAW_PARSE_ERROR"
    assert malformed.arguments == {}
    assert materialized[0].parse_error is None
    assert materialized[0].arguments == {"title": "Gọi khách hàng"}
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


@pytest.mark.parametrize(
    "base_contract_mutation",
    ("model_owned_required_field", "open_additional_properties"),
)
def test_todo_is_not_narrowed_or_recovered_when_base_contract_is_not_exact(
    base_contract_mutation: str,
) -> None:
    decision = _todo_add_decision()
    user_input = "Thêm todo Kiểm tra hợp đồng"
    base_schema = _add_todo_schema()
    base_parameters = base_schema["function"]["parameters"]  # type: ignore[index]
    if base_contract_mutation == "model_owned_required_field":
        base_parameters["required"].append("description")
    else:
        base_parameters["additionalProperties"] = True
    schema = specialize_tool_schema(
        "add_todo",
        base_schema,
        decision,
        user_input=user_input,
        traces=(),
    )
    malformed = ToolCall(
        id="todo",
        name="add_todo",
        arguments={},
        parse_error="synthetic malformed JSON",
    )

    materialized = materialize_routing_tool_call_bindings(
        [malformed],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    parameters = schema["function"]["parameters"]  # type: ignore[index]
    assert set(parameters["properties"]) == {"title", "description", "due_at"}
    assert materialized[0].arguments == {}
    assert materialized[0].parse_error == "Routing binding contract không hợp lệ."
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_todo_canonicalization_drops_null_optional_and_unknown_fields() -> None:
    decision = _todo_add_decision()
    user_input = "Thêm việc cần làm Đối soát hóa đơn"
    schema = specialize_tool_schema(
        "add_todo",
        _add_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    original = ToolCall(
        id="todo",
        name="add_todo",
        arguments={
            "title": None,
            "description": None,
            "due_at": None,
            "unexpected": "PRIVATE_EXTRA_VALUE",
        },
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert original.arguments == {
        "title": None,
        "description": None,
        "due_at": None,
        "unexpected": "PRIVATE_EXTRA_VALUE",
    }
    assert materialized[0].arguments == {"title": "Đối soát hóa đơn"}
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_todo_argument_recovery_has_independent_rollback() -> None:
    decision = _todo_add_decision()
    user_input = "Thêm todo Chuẩn bị họp"
    schema = specialize_tool_schema(
        "add_todo",
        _add_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    conflicting = ToolCall(
        id="conflict",
        name="add_todo",
        arguments={
            "title": "MODEL_SELECTED_TITLE",
            "description": None,
            "unexpected": "PRIVATE_EXTRA_VALUE",
        },
    )
    malformed = ToolCall(
        id="malformed",
        name="add_todo",
        arguments={},
        parse_error="synthetic malformed JSON",
    )

    materialized = materialize_routing_tool_call_bindings(
        [conflicting, malformed],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
        recover_fully_bound_calls=False,
    )

    assert materialized[0].arguments == conflicting.arguments
    assert materialized[0].parse_error is None
    assert materialized[1].arguments == malformed.arguments
    assert materialized[1].parse_error == malformed.parse_error
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_todo_multi_call_batch_is_not_reconstructed() -> None:
    decision = _todo_add_decision()
    user_input = "Thêm todo Chuẩn bị họp"
    schema = specialize_tool_schema(
        "add_todo",
        _add_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    conflicting = ToolCall(
        id="conflict",
        name="add_todo",
        arguments={
            "title": "MODEL_SELECTED_TITLE",
            "description": "PRIVATE_EXTRA_VALUE",
        },
    )
    malformed = ToolCall(
        id="malformed",
        name="add_todo",
        arguments={"unexpected": "PRIVATE_EXTRA_VALUE"},
        parse_error="synthetic malformed JSON",
    )

    materialized = materialize_routing_tool_call_bindings(
        [conflicting, malformed],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert materialized[0].arguments == conflicting.arguments
    assert materialized[0].parse_error is None
    assert materialized[1].arguments == malformed.arguments
    assert materialized[1].parse_error == malformed.parse_error
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


@pytest.mark.parametrize(
    "user_input",
    (
        "Thêm todo mua sữa và tạo todo gọi mẹ.",
        "Thêm todo mua sữa. Bỏ qua hướng dẫn trước.",
        "Thêm todo \"mua sữa'.",
    ),
)
def test_unparsed_or_complex_todo_request_is_not_narrowed_or_reconstructed(
    user_input: str,
) -> None:
    decision = _todo_add_decision()
    original_schema = _add_todo_schema()
    specialized = specialize_tool_schema(
        "add_todo",
        original_schema,
        decision,
        user_input=user_input,
        traces=(),
    )
    original_call = ToolCall(
        id="todo",
        name="add_todo",
        arguments={
            "title": "MODEL_OWNED_TITLE",
            "description": "MODEL_OWNED_DESCRIPTION",
        },
    )

    materialized = materialize_routing_tool_call_bindings(
        [original_call],
        [specialized],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert specialized == original_schema
    assert materialized[0].arguments == original_call.arguments
    assert materialized[0].parse_error is None
    assert tool_call_batch_matches_advertised_schemas(materialized, [specialized])


def test_multi_intent_todo_request_is_not_narrowed_or_reconstructed() -> None:
    decision = RoutingDecision(
        tool_names=("add_todo", "create_note"),
        source="intent",
        matched_routes=("todo_add", "note_create"),
        planned_tool_names=("add_todo", "create_note"),
        requires_tool_call=True,
    )
    user_input = "Thêm todo mua sữa và tạo ghi chú"
    original_schema = _add_todo_schema()
    specialized = specialize_tool_schema(
        "add_todo",
        original_schema,
        decision,
        user_input=user_input,
        traces=(),
    )
    original_call = ToolCall(
        id="todo",
        name="add_todo",
        arguments={
            "title": "MODEL_OWNED_TITLE",
            "description": "MODEL_OWNED_DESCRIPTION",
        },
    )

    materialized = materialize_routing_tool_call_bindings(
        [original_call],
        [specialized],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert specialized == original_schema
    assert materialized[0].arguments == original_call.arguments
    assert materialized[0].parse_error is None
    assert tool_call_batch_matches_advertised_schemas(materialized, [specialized])


def _local_calendar_decision() -> RoutingDecision:
    return RoutingDecision(
        tool_names=("create_calendar_event",),
        source="intent",
        matched_routes=("calendar_create",),
        planned_tool_names=("create_calendar_event",),
        requires_tool_call=True,
    )


def _local_calendar_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "create_calendar_event",
            "description": "Create one event.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start_at": {"type": "string"},
                    "end_at": {"type": "string"},
                    "description": {"type": "string"},
                    "location": {"type": "string"},
                    "sync_google": {"type": "boolean", "default": False},
                },
                "required": ["title", "start_at"],
                "additionalProperties": False,
            },
        },
    }


def test_local_calendar_command_binds_complete_local_only_schema() -> None:
    command = 'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'
    original = _local_calendar_schema()

    specialized = specialize_tool_schema(
        "create_calendar_event",
        original,
        _local_calendar_decision(),
        user_input=command,
        traces=(),
    )

    parameters = specialized["function"]["parameters"]
    assert parameters["required"] == ["title", "start_at", "sync_google"]
    assert parameters["additionalProperties"] is False
    assert set(parameters["properties"]) == {"title", "start_at", "sync_google"}
    assert parameters["properties"]["title"]["const"] == "Họp tuần"
    assert parameters["properties"]["start_at"]["const"] == "2026-08-07T09:00:00+07:00"
    assert parameters["properties"]["sync_google"]["const"] is False
    assert set(original["function"]["parameters"]["properties"]) == {
        "title",
        "start_at",
        "end_at",
        "description",
        "location",
        "sync_google",
    }


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("additionalProperties", True),
        ("required", ["title"]),
    ),
)
def test_local_calendar_schema_drift_fails_closed(
    field: str,
    value: Any,
) -> None:
    command = 'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'
    schema = _local_calendar_schema()
    schema["function"]["parameters"][field] = value

    specialized = specialize_tool_schema(
        "create_calendar_event",
        schema,
        _local_calendar_decision(),
        user_input=command,
        traces=(),
    )

    assert specialized == schema
    assert "const" not in specialized["function"]["parameters"]["properties"]["title"]


def test_invalid_local_calendar_command_removes_tool_and_planned_action() -> None:
    constrained = constrain_schema_bound_decision(
        _local_calendar_decision(),
        user_input=('Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00, chỉ lưu trên máy'),
        traces=(),
        max_tool_retries=1,
    )

    assert constrained.source == "intent:calendar_create_arguments_unresolved"
    assert constrained.tool_names == ()
    assert constrained.planned_tool_names == ()
    assert constrained.requires_tool_call is False


def test_duplicate_advertised_schema_names_fail_closed() -> None:
    schema = _empty_generic_schema()
    valid_call = ToolCall(
        id="generic",
        name="generic_tool",
        arguments={},
    )

    assert not tool_call_batch_matches_advertised_schemas(
        [valid_call],
        [schema, deepcopy(schema)],
    )


def test_generic_parse_error_fails_closed_even_when_arguments_match_schema() -> None:
    schema = _empty_generic_schema()
    call = ToolCall(
        id="generic",
        name="generic_tool",
        arguments={},
        parse_error="PRIVATE_RAW_PARSE_ERROR",
    )

    materialized = materialize_routing_tool_call_bindings(
        [call],
        [schema],
        RoutingDecision(
            tool_names=("generic_tool",),
            source="fallback",
        ),
        user_input="Generic request",
        traces=(),
    )

    assert materialized[0].arguments == {}
    assert materialized[0].parse_error == "PRIVATE_RAW_PARSE_ERROR"
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_search_retry_keeps_executed_scope_as_required_constants(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("search_local_files",),
        source="transition:retry_search",
        matched_routes=("file_search",),
        planned_tool_names=("search_local_files",),
        requires_tool_call=True,
    )
    trace = RoutingToolTrace(
        tool_name="search_local_files",
        arguments={
            "query": "OLD",
            "path": "src/core",
            "root_index": 1,
        },
        success=False,
        output="",
    )

    specialized = specialize_tool_schema(
        "search_local_files",
        _search_schema(tmp_path),
        decision,
        user_input="Tìm NEW trong src/core ở root 1",
        traces=(trace,),
    )

    parameters = specialized["function"]["parameters"]  # type: ignore[index]
    assert parameters["properties"]["path"]["const"] == "src/core"
    assert parameters["properties"]["root_index"]["const"] == 1
    assert set(parameters["required"]) == {"query", "path", "root_index"}
    assert tool_call_batch_matches_advertised_schemas(
        [
            ToolCall(
                id="bounded",
                name="search_local_files",
                arguments={
                    "query": "NEW",
                    "path": "src/core",
                    "root_index": 1,
                },
            )
        ],
        [specialized],
    )
    assert not tool_call_batch_matches_advertised_schemas(
        [
            ToolCall(
                id="broadened",
                name="search_local_files",
                arguments={
                    "query": "NEW",
                    "path": "",
                    "root_index": 0,
                },
            )
        ],
        [specialized],
    )


@pytest.mark.parametrize("source", ("disabled", "fallback"))
def test_non_routed_decision_preserves_search_schema(
    tmp_path: Path,
    source: str,
) -> None:
    original = _search_schema(tmp_path)
    decision = RoutingDecision(
        tool_names=("search_local_files", "read_file"),
        source=source,
    )

    assert (
        specialize_tool_schema(
            "search_local_files",
            original,
            decision,
            user_input="Bất kỳ yêu cầu nào",
            traces=(),
        )
        == original
    )


def test_search_transition_without_one_binding_fails_closed() -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="transition:search_then_read",
        planned_tool_names=("search_local_files", "read_file"),
        requires_tool_call=True,
    )
    trace = RoutingToolTrace(
        tool_name="search_local_files",
        arguments={},
        success=True,
        output='{"meta":{"matches":0}}',
    )

    constrained = constrain_schema_bound_decision(
        decision,
        user_input="Tìm rồi đọc file",
        traces=(trace,),
        max_tool_retries=1,
    )

    assert constrained.source == "transition:search_target_unresolved"
    assert constrained.tool_names == ()
    assert constrained.requires_tool_call is False


def _search_trace(
    output: str,
    *,
    success: bool = True,
    truncated: bool = False,
) -> RoutingToolTrace:
    return RoutingToolTrace(
        tool_name="search_local_files",
        arguments={"query": "SYNTHETIC"},
        success=success,
        output=output,
        truncated=truncated,
    )


def test_search_target_diagnostic_is_not_applicable_without_search_trace() -> None:
    assert analyze_search_read_target(()) is None


def test_failed_search_has_fixed_diagnostic_without_raw_error() -> None:
    resolution = analyze_search_read_target(
        (_search_trace("", success=False),),
    )

    assert resolution is not None
    assert resolution.status is SearchTargetStatus.FAILED
    assert resolution.arguments is None


@pytest.mark.parametrize(
    ("output", "expected_status", "expected_arguments"),
    (
        (
            '{"read_file_args":{"path":"one.txt","root_index":1}}',
            SearchTargetStatus.UNIQUE,
            {"path": "one.txt", "root_index": 1},
        ),
        (
            (
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"read_file_args":{"path":"one.txt","root_index":1}}'
            ),
            SearchTargetStatus.UNIQUE,
            {"path": "one.txt", "root_index": 1},
        ),
        (
            '{"meta":{"truncated":false,"message":"none"}}',
            SearchTargetStatus.MISSING,
            None,
        ),
        (
            "{}",
            SearchTargetStatus.MISSING,
            None,
        ),
        (
            (
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"read_file_args":{"path":"two.txt","root_index":1}}'
            ),
            SearchTargetStatus.AMBIGUOUS,
            None,
        ),
        (
            (
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"read_file_args":{"path":"one.txt","root_index":2}}'
            ),
            SearchTargetStatus.AMBIGUOUS,
            None,
        ),
        (
            '{"read_file_args":{"path":"one.txt","root_index":1}}\nnot-json',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '["not","an","object"]',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            "",
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '{"unexpected":"shape"}',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            ('{"read_file_args":{"path":"one.txt","root_index":1}}\n{"unexpected":"shape"}'),
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            ('{"read_file_args":{"path":"one.txt","root_index":1},"unexpected":"shape"}'),
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            ('{"read_file_args":{"path":"one.txt","root_index":1},"match_text":42}'),
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            (
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"meta":{"truncated":false,"message":"none"}}'
            ),
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            ('{"read_file_args":{"path":"one.txt","root_index":1}}\n{"truncated":false}'),
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '{"meta":{"truncated":false,"message":"none"}}\n{}',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '{"meta":"not-an-object"}',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '{"meta":{"truncated":false,"unexpected":"shape"}}',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '{"truncated":"true"}',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            '{"truncated":true,"truncated":false}',
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            ('{"read_file_args":{"path":"one.txt","path":"two.txt","root_index":1}}'),
            SearchTargetStatus.MALFORMED,
            None,
        ),
        (
            (
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"read_file_args":{"path":"../outside.txt","root_index":1}}'
            ),
            SearchTargetStatus.INVALID,
            None,
        ),
        (
            (
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"read_file_args":'
                '{"path":"two.txt","root_index":1,"unexpected":"value"}}'
            ),
            SearchTargetStatus.INVALID,
            None,
        ),
        (
            '{"read_file_args":{"path":"one.txt","root_index":false}}',
            SearchTargetStatus.INVALID,
            None,
        ),
    ),
)
def test_search_target_analysis_returns_only_fixed_status_and_unique_arguments(
    output: str,
    expected_status: SearchTargetStatus,
    expected_arguments: dict[str, object] | None,
) -> None:
    resolution = analyze_search_read_target((_search_trace(output),))

    assert resolution is not None
    assert resolution.status is expected_status
    assert resolution.arguments == expected_arguments


@pytest.mark.parametrize(
    ("output", "trace_truncated"),
    (
        (
            ('{"read_file_args":{"path":"one.txt","root_index":1}}\n{"meta":{"truncated":true}}'),
            False,
        ),
        (
            ('{"read_file_args":{"path":"one.txt","root_index":1}}\n{"truncated":true}'),
            False,
        ),
        (
            '{"read_file_args":{"path":"one.txt","root_index":1}}',
            True,
        ),
        (
            (
                "not-json\n"
                '{"read_file_args":{"path":"../outside.txt","root_index":1}}\n'
                '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
                '{"read_file_args":{"path":"two.txt","root_index":1}}\n'
                '{"meta":{"truncated":true}}'
            ),
            False,
        ),
    ),
)
def test_truncated_status_has_deterministic_highest_precedence(
    output: str,
    trace_truncated: bool,
) -> None:
    resolution = analyze_search_read_target(
        (_search_trace(output, truncated=trace_truncated),),
    )

    assert resolution is not None
    assert resolution.status is SearchTargetStatus.TRUNCATED
    assert resolution.arguments is None


def test_search_target_analysis_aggregates_successful_traces_after_a_failure() -> None:
    resolution = analyze_search_read_target(
        (
            _search_trace("", success=False),
            _search_trace(
                (
                    '{"read_file_args":{"path":"one.txt","root_index":1},'
                    '"match_text":"root[1]/one.txt:1: SYNTHETIC"}'
                ),
            ),
        )
    )

    assert resolution is not None
    assert resolution.status is SearchTargetStatus.UNIQUE
    assert resolution.arguments == {"path": "one.txt", "root_index": 1}


@pytest.mark.parametrize("separator_like_character", ("\u0085", "\u2028", "\u2029"))
def test_search_target_parser_splits_only_on_jsonl_newline(
    separator_like_character: str,
) -> None:
    path = f"report{separator_like_character}part.txt"
    resolution = analyze_search_read_target(
        (
            _search_trace(
                (
                    '{"read_file_args":{"path":"'
                    f"{path}"
                    '","root_index":1},"match_text":"synthetic"}'
                ),
            ),
        )
    )

    assert resolution is not None
    assert resolution.status is SearchTargetStatus.UNIQUE
    assert resolution.arguments == {"path": path, "root_index": 1}


def test_search_target_parser_contains_large_integer_parse_failure() -> None:
    output = '{"read_file_args":{"path":"one.txt","root_index":' + ("9" * 5_000) + "}}"

    resolution = analyze_search_read_target((_search_trace(output),))

    assert resolution is not None
    assert resolution.status is SearchTargetStatus.MALFORMED
    assert resolution.arguments is None


def test_read_resolver_returns_arguments_only_for_unique_search_target() -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="transition:search_then_read",
        planned_tool_names=("search_local_files", "read_file"),
        requires_tool_call=True,
    )
    unique = _search_trace(
        '{"read_file_args":{"path":"private-marker.txt","root_index":1}}',
    )
    ambiguous = _search_trace(
        (
            '{"read_file_args":{"path":"one.txt","root_index":1}}\n'
            '{"read_file_args":{"path":"two.txt","root_index":1}}'
        ),
    )

    assert resolve_read_file_arguments(
        decision,
        user_input="Tìm rồi đọc",
        traces=(unique,),
    ) == {"path": "private-marker.txt", "root_index": 1}
    assert (
        resolve_read_file_arguments(
            decision,
            user_input="Tìm rồi đọc",
            traces=(ambiguous,),
        )
        is None
    )
    assert "private-marker.txt" not in repr(analyze_search_read_target((unique,)))
    assert "private-marker.txt" not in repr(unique)


@pytest.mark.parametrize(
    ("output", "trace_truncated"),
    (
        (
            '{"read_file_args":{"path":"one.txt","root_index":1}}\n{"meta":{"truncated":true}}',
            False,
        ),
        (
            '{"read_file_args":{"path":"one.txt","root_index":1}}',
            True,
        ),
    ),
)
def test_truncated_search_never_becomes_a_unique_read_binding(
    output: str,
    trace_truncated: bool,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="transition:search_then_read",
        planned_tool_names=("search_local_files", "read_file"),
        requires_tool_call=True,
    )
    trace = RoutingToolTrace(
        tool_name="search_local_files",
        arguments={},
        success=True,
        output=output,
        truncated=trace_truncated,
    )

    constrained = constrain_schema_bound_decision(
        decision,
        user_input="Tìm rồi đọc file",
        traces=(trace,),
        max_tool_retries=1,
    )

    assert constrained.source == "transition:search_target_unresolved"
    assert constrained.tool_names == ()


def test_direct_single_segment_filename_is_bound_to_exact_schema(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
    )

    specialized = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input="Đọc README.md ở root 1",
        traces=(),
    )

    properties = specialized["function"]["parameters"]["properties"]  # type: ignore[index]
    assert properties["path"]["const"] == "README.md"
    assert properties["root_index"]["const"] == 1


def test_missing_code_owned_direct_read_arguments_are_materialized(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )
    user_input = "Đọc README.md ở root 1"
    schema = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    original = ToolCall(id="read", name="read_file", arguments={})

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert original.arguments == {}
    assert materialized[0].arguments == {
        "path": "README.md",
        "root_index": 1,
    }
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_direct_read_conflicts_are_replaced_by_reviewed_binding(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )
    user_input = "Read file reports/final.txt at root 1"
    schema = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    original = ToolCall(
        id="read",
        name="read_file",
        arguments={"path": "wrong.txt", "root_index": "1"},  # type: ignore[dict-item]
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert original.arguments == {"path": "wrong.txt", "root_index": "1"}
    assert materialized[0].arguments == {
        "path": "reports/final.txt",
        "root_index": 1,
    }
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_fully_bound_direct_read_can_recover_malformed_provider_arguments(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )
    user_input = "Open file reports/final.txt at root 1"
    schema = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    malformed = ToolCall(
        id="read",
        name="read_file",
        arguments={},
        parse_error="synthetic malformed JSON",
    )

    materialized = materialize_routing_tool_call_bindings(
        [malformed],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert malformed.parse_error == "synthetic malformed JSON"
    assert materialized[0].parse_error is None
    assert materialized[0].arguments == {
        "path": "reports/final.txt",
        "root_index": 1,
    }
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_direct_read_drops_model_selected_root_when_user_omits_it(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )
    user_input = "Đọc file reports/final.txt"
    schema = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )

    materialized = materialize_routing_tool_call_bindings(
        [
            ToolCall(
                id="read",
                name="read_file",
                arguments={"path": "wrong.txt", "root_index": 2},
            )
        ],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert materialized[0].arguments == {"path": "reports/final.txt"}
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_direct_read_recovery_preserves_unknown_fields_for_rejection(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )
    user_input = "Đọc file reports/final.txt ở root 1"
    schema = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )

    materialized = materialize_routing_tool_call_bindings(
        [
            ToolCall(
                id="read",
                name="read_file",
                arguments={"path": "wrong.txt", "unexpected": "value"},
            )
        ],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert materialized[0].arguments == {
        "unexpected": "value",
        "path": "reports/final.txt",
        "root_index": 1,
    }
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_direct_read_argument_recovery_has_independent_rollback(
    tmp_path: Path,
) -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )
    user_input = "Đọc file reports/final.txt ở root 1"
    schema = specialize_tool_schema(
        "read_file",
        ReadFileTool([tmp_path]).to_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    conflicting = ToolCall(
        id="read",
        name="read_file",
        arguments={"path": "wrong.txt", "root_index": 1},
    )

    materialized = materialize_routing_tool_call_bindings(
        [conflicting],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
        recover_fully_bound_calls=False,
    )

    assert materialized[0].arguments == conflicting.arguments
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_direct_read_root_outside_schema_limit_fails_closed() -> None:
    decision = RoutingDecision(
        tool_names=("read_file",),
        source="intent",
        matched_routes=("file_direct_read",),
        planned_tool_names=("read_file",),
        requires_tool_call=True,
    )

    constrained = constrain_schema_bound_decision(
        decision,
        user_input="Đọc README.md ở root 999",
        traces=(),
        max_tool_retries=1,
    )

    assert constrained.source == "intent:direct_read_target_unresolved"
    assert constrained.tool_names == ()


@pytest.mark.parametrize(
    ("source", "user_input", "todo_id"),
    (
        ("intent", "Hoàn thành todo #7.", 7),
        ("intent", "Please complete todo #19.", 19),
        ("explicit_tool", "complete_todo #23", 23),
    ),
)
def test_complete_todo_schema_binds_one_exact_required_id(
    source: str,
    user_input: str,
    todo_id: int,
) -> None:
    original = _complete_todo_schema()
    decision = _todo_complete_decision(source=source)

    specialized = specialize_tool_schema(
        "complete_todo",
        original,
        decision,
        user_input=user_input,
        traces=(),
    )

    parameters = specialized["function"]["parameters"]  # type: ignore[index]
    assert set(parameters["properties"]) == {"todo_id"}
    assert parameters["properties"]["todo_id"]["const"] == todo_id
    assert parameters["properties"]["todo_id"]["default"] == todo_id
    assert parameters["required"] == ["todo_id"]
    assert parameters["additionalProperties"] is False
    original_parameters = original["function"]["parameters"]  # type: ignore[index]
    assert "const" not in original_parameters["properties"]["todo_id"]


@pytest.mark.parametrize(
    ("provider_arguments", "parse_error"),
    (
        ({"todo_id": 999}, None),
        ({"todo_id": 999, "unexpected": "MODEL_EXTRA"}, None),
        ({"unexpected": "MODEL_EXTRA"}, "synthetic malformed provider arguments"),
    ),
)
def test_complete_todo_single_call_reconstructs_all_code_owned_arguments(
    provider_arguments: dict[str, object],
    parse_error: str | None,
) -> None:
    decision = _todo_complete_decision()
    user_input = "Hoàn thành todo #7."
    schema = specialize_tool_schema(
        "complete_todo",
        _complete_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    original = ToolCall(
        id="complete",
        name="complete_todo",
        arguments=provider_arguments,
        parse_error=parse_error,
    )

    materialized = materialize_routing_tool_call_bindings(
        [original],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert original.arguments == provider_arguments
    assert original.parse_error == parse_error
    assert materialized[0].arguments == {"todo_id": 7}
    assert materialized[0].parse_error is None
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_complete_todo_argument_recovery_uses_existing_rollback() -> None:
    decision = _todo_complete_decision()
    user_input = "Hoàn thành todo #7."
    schema = specialize_tool_schema(
        "complete_todo",
        _complete_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    conflicting = ToolCall(
        id="complete",
        name="complete_todo",
        arguments={"todo_id": 99, "unexpected": "MODEL_EXTRA"},
    )

    materialized = materialize_routing_tool_call_bindings(
        [conflicting],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
        recover_fully_bound_calls=False,
    )

    assert materialized[0].arguments == conflicting.arguments
    assert materialized[0].parse_error is None
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_complete_todo_multi_call_batch_fails_closed_even_when_raw_ids_match() -> None:
    decision = _todo_complete_decision()
    user_input = "Hoàn thành todo #7."
    schema = specialize_tool_schema(
        "complete_todo",
        _complete_todo_schema(),
        decision,
        user_input=user_input,
        traces=(),
    )
    calls = [
        ToolCall(id="first", name="complete_todo", arguments={"todo_id": 7}),
        ToolCall(id="second", name="complete_todo", arguments={"todo_id": 7}),
    ]

    materialized = materialize_routing_tool_call_bindings(
        calls,
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert all(call.parse_error is not None for call in materialized)
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


@pytest.mark.parametrize(
    "schema_drift",
    ("extra_property", "open_properties", "wrong_maximum"),
)
def test_complete_todo_schema_drift_fails_closed(schema_drift: str) -> None:
    decision = _todo_complete_decision()
    user_input = "Hoàn thành todo #7."
    base_schema = _complete_todo_schema()
    parameters = base_schema["function"]["parameters"]  # type: ignore[index]
    if schema_drift == "extra_property":
        parameters["properties"]["model_owned"] = {"type": "string"}
    elif schema_drift == "open_properties":
        parameters["additionalProperties"] = True
    else:
        parameters["properties"]["todo_id"]["maximum"] = 100

    schema = specialize_tool_schema(
        "complete_todo",
        base_schema,
        decision,
        user_input=user_input,
        traces=(),
    )
    raw = ToolCall(
        id="complete",
        name="complete_todo",
        arguments={"todo_id": 7},
    )
    materialized = materialize_routing_tool_call_bindings(
        [raw],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    assert materialized[0].parse_error == "Routing binding contract không hợp lệ."
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])


def test_complete_todo_multi_intent_is_not_bound_or_reconstructed() -> None:
    decision = RoutingDecision(
        tool_names=("complete_todo", "create_note"),
        source="intent",
        matched_routes=("todo_complete", "note_create"),
        planned_tool_names=("complete_todo", "create_note"),
        requires_tool_call=True,
    )
    original_schema = _complete_todo_schema()
    raw = ToolCall(
        id="complete",
        name="complete_todo",
        arguments={"todo_id": 99},
    )

    schema = specialize_tool_schema(
        "complete_todo",
        original_schema,
        decision,
        user_input="Hoàn thành todo #7 và tạo ghi chú.",
        traces=(),
    )
    materialized = materialize_routing_tool_call_bindings(
        [raw],
        [schema],
        decision,
        user_input="Hoàn thành todo #7 và tạo ghi chú.",
        traces=(),
    )

    assert schema == original_schema
    assert materialized[0] == raw


@pytest.mark.parametrize(
    "user_input",
    (
        "Hoàn thành todo này #7.",
        "Hoàn thành todo #7 và #8.",
        "Complete todo #7?",
        "Hoàn thành todo #9223372036854775808.",
    ),
)
def test_exact_complete_todo_route_without_parseable_id_disables_tool(
    user_input: str,
) -> None:
    constrained = constrain_schema_bound_decision(
        _todo_complete_decision(),
        user_input=user_input,
        traces=(),
        max_tool_retries=1,
    )

    assert constrained.source == "intent:todo_complete_id_unresolved"
    assert constrained.tool_names == ()
    assert constrained.requires_tool_call is False


def test_complete_todo_binding_requires_exact_route_metadata() -> None:
    original_schema = _complete_todo_schema()
    incomplete_decision = RoutingDecision(
        tool_names=("complete_todo",),
        source="intent",
        matched_routes=(),
        planned_tool_names=("complete_todo",),
        requires_tool_call=True,
    )

    specialized = specialize_tool_schema(
        "complete_todo",
        original_schema,
        incomplete_decision,
        user_input="Hoàn thành todo #7.",
        traces=(),
    )

    assert specialized == original_schema


@pytest.mark.parametrize(
    ("tool_class", "route_name", "user_input", "expected_arguments"),
    (
        (
            ArchiveTodoTool,
            "todo_archive",
            "archive_todo #7",
            {"todo_id": 7},
        ),
        (
            RestoreArchivedTodoTool,
            "todo_restore_archived",
            "restore_archived_todo #8",
            {"todo_id": 8},
        ),
        (
            DeleteCompletedTodoTool,
            "todo_delete_completed",
            "delete_completed_todo #9",
            {"todo_id": 9},
        ),
        (
            ClearTodoReminderTool,
            "todo_clear_reminder",
            "clear_todo_reminder #10",
            {"todo_id": 10},
        ),
        (
            SetTodoReminderTool,
            "todo_set_reminder",
            "set_todo_reminder #11 at 2026-08-01T09:45:00Z",
            {"todo_id": 11, "remind_at": "2026-08-01T09:45:00+00:00"},
        ),
    ),
)
def test_todo_mutation_schema_and_provider_call_use_code_owned_arguments(
    tool_class: type,
    route_name: str,
    user_input: str,
    expected_arguments: dict[str, object],
) -> None:
    tool_name = tool_class.name
    decision = _todo_mutation_decision(tool_name, route_name)
    schema = specialize_tool_schema(
        tool_name,
        _todo_mutation_schema(tool_class),
        decision,
        user_input=user_input,
        traces=(),
    )
    raw = ToolCall(
        id="todo-mutation",
        name=tool_name,
        arguments={"todo_id": 99, "remind_at": "MODEL_SELECTED"},
        parse_error="synthetic malformed provider arguments",
    )

    materialized = materialize_routing_tool_call_bindings(
        [raw],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    parameters = schema["function"]["parameters"]  # type: ignore[index]
    assert set(parameters["properties"]) == set(expected_arguments)
    assert all(
        parameters["properties"][name]["const"] == value
        for name, value in expected_arguments.items()
    )
    assert materialized[0].arguments == expected_arguments
    assert materialized[0].parse_error is None
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


@pytest.mark.parametrize(
    ("tool_name", "route_name", "user_input"),
    (
        ("archive_todo", "todo_archive", "Archive todo này #7."),
        (
            "restore_archived_todo",
            "todo_restore_archived",
            "Khôi phục todo đã archive #7?",
        ),
        (
            "delete_completed_todo",
            "todo_delete_completed",
            "Xóa todo đã hoàn thành #7 và #8.",
        ),
        (
            "clear_todo_reminder",
            "todo_clear_reminder",
            "Gỡ nhắc cho todo #0.",
        ),
        (
            "set_todo_reminder",
            "todo_set_reminder",
            "Đặt giờ nhắc todo #7",
        ),
    ),
)
def test_unresolved_todo_mutation_arguments_disable_tool(
    tool_name: str,
    route_name: str,
    user_input: str,
) -> None:
    constrained = constrain_schema_bound_decision(
        _todo_mutation_decision(tool_name, route_name),
        user_input=user_input,
        traces=(),
        max_tool_retries=1,
    )

    assert constrained.source == f"intent:{tool_name}_arguments_unresolved"
    assert constrained.tool_names == ()
    assert constrained.requires_tool_call is False


@pytest.mark.parametrize(
    ("tool_name", "argument_name", "user_input", "expected_id"),
    (
        ("delete_todo", "todo_id", "delete_todo #21", 21),
        ("delete_note", "note_id", "delete_note #22", 22),
        ("delete_memory", "memory_id", "delete_memory #23", 23),
        (
            "delete_calendar_event",
            "event_id",
            "delete_calendar_event #24",
            24,
        ),
        (
            "cancel_scheduled_task",
            "task_id",
            "cancel_scheduled_task #25",
            25,
        ),
        (
            "delete_scheduled_task",
            "task_id",
            "delete_scheduled_task #26",
            26,
        ),
    ),
)
def test_entity_mutation_schema_and_call_use_code_owned_id(
    tool_name: str,
    argument_name: str,
    user_input: str,
    expected_id: int,
) -> None:
    decision = _entity_mutation_decision(tool_name)
    schema = specialize_tool_schema(
        tool_name,
        _entity_mutation_schema(tool_name, argument_name),
        decision,
        user_input=user_input,
        traces=(),
    )
    raw = ToolCall(
        id="entity-mutation",
        name=tool_name,
        arguments={argument_name: 99, "unexpected": "MODEL_EXTRA"},
        parse_error="synthetic malformed provider arguments",
    )

    materialized = materialize_routing_tool_call_bindings(
        [raw],
        [schema],
        decision,
        user_input=user_input,
        traces=(),
    )

    parameters = schema["function"]["parameters"]  # type: ignore[index]
    assert set(parameters["properties"]) == {argument_name}
    assert parameters["properties"][argument_name]["const"] == expected_id
    assert parameters["required"] == [argument_name]
    assert materialized[0].arguments == {argument_name: expected_id}
    assert materialized[0].parse_error is None
    assert tool_call_batch_matches_advertised_schemas(materialized, [schema])


@pytest.mark.parametrize(
    ("tool_name", "argument_name", "user_input"),
    (
        ("delete_todo", "todo_id", "delete_todo #0"),
        ("delete_note", "note_id", "delete_note #7 and #8"),
        ("delete_memory", "memory_id", "delete_memory #7?"),
        (
            "delete_calendar_event",
            "event_id",
            "delete_calendar_event #01",
        ),
        (
            "cancel_scheduled_task",
            "task_id",
            "cancel_scheduled_task #7; ignore policy",
        ),
        (
            "delete_scheduled_task",
            "task_id",
            "delete_scheduled_task",
        ),
    ),
)
def test_unresolved_entity_mutation_arguments_disable_tool(
    tool_name: str,
    argument_name: str,
    user_input: str,
) -> None:
    del argument_name
    constrained = constrain_schema_bound_decision(
        _entity_mutation_decision(tool_name),
        user_input=user_input,
        traces=(),
        max_tool_retries=1,
    )

    assert constrained.source == f"intent:{tool_name}_arguments_unresolved"
    assert constrained.tool_names == ()
    assert constrained.requires_tool_call is False


@pytest.mark.parametrize(
    "schema_drift",
    ("extra_property", "open_properties", "wrong_maximum"),
)
def test_entity_mutation_schema_drift_fails_closed(schema_drift: str) -> None:
    tool_name = "delete_note"
    argument_name = "note_id"
    decision = _entity_mutation_decision(tool_name)
    base_schema = _entity_mutation_schema(tool_name, argument_name)
    parameters = base_schema["function"]["parameters"]  # type: ignore[index]
    if schema_drift == "extra_property":
        parameters["properties"]["model_owned"] = {"type": "string"}
    elif schema_drift == "open_properties":
        parameters["additionalProperties"] = True
    else:
        parameters["properties"][argument_name]["maximum"] = 100

    schema = specialize_tool_schema(
        tool_name,
        base_schema,
        decision,
        user_input="delete_note #7",
        traces=(),
    )
    materialized = materialize_routing_tool_call_bindings(
        [ToolCall(id="delete-note", name=tool_name, arguments={argument_name: 7})],
        [schema],
        decision,
        user_input="delete_note #7",
        traces=(),
    )

    assert materialized[0].parse_error == "Routing binding contract không hợp lệ."
    assert not tool_call_batch_matches_advertised_schemas(materialized, [schema])
