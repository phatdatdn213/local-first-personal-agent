"""Pure contracts for deterministic tool-schema routing."""

from __future__ import annotations

import pytest

from src.core.file_request import extract_direct_read_arguments
from src.core.tool_routing import (
    AmbiguityRule,
    ToolOutcome,
    ToolRoute,
    ToolRouter,
    ToolTransition,
    normalize_routing_text,
    without_completed_tools,
)


ALL_TOOLS = (
    "echo",
    "get_time",
    "read_file",
    "search_local_files",
    "web_search",
    "save_memory",
    "search_memory",
    "update_profile",
    "add_todo",
    "list_todos",
    "complete_todo",
    "archive_todo",
    "restore_archived_todo",
    "delete_completed_todo",
    "delete_todo",
    "set_todo_reminder",
    "clear_todo_reminder",
    "delete_memory",
    "create_note",
    "search_notes",
    "get_note",
    "delete_note",
    "save_research_note",
    "create_calendar_event",
    "list_calendar_events",
    "delete_calendar_event",
    "schedule_task",
    "list_scheduled_tasks",
    "cancel_scheduled_task",
    "delete_scheduled_task",
)


@pytest.mark.parametrize(
    ("user_input", "expected_tool"),
    (
        ("Archive todo #7", "archive_todo"),
        ("Khôi phục todo đã archive #7", "restore_archived_todo"),
        ("Xóa todo đã hoàn thành #7", "delete_completed_todo"),
        ("Đặt giờ nhắc todo #7", "set_todo_reminder"),
        ("Gỡ nhắc cho todo #7", "clear_todo_reminder"),
    ),
)
def test_todo_lifecycle_intents_route_to_one_tool(
    user_input: str,
    expected_tool: str,
) -> None:
    decision = ToolRouter().select(user_input, ALL_TOOLS)

    assert decision.tool_names == (expected_tool,)
    assert decision.requires_tool_call is True


@pytest.mark.parametrize(
    ("user_input", "expected_tool", "expected_route"),
    (
        ("delete_todo #7", "delete_todo", "todo_delete"),
        ("Xóa todo #7", "delete_todo", "todo_delete"),
        ("Xóa ghi chú #8", "delete_note", "note_delete"),
        ("Xóa ký ức #9", "delete_memory", "memory_delete"),
        (
            "delete_calendar_event #10",
            "delete_calendar_event",
            "calendar_delete",
        ),
        (
            "cancel_scheduled_task #11",
            "cancel_scheduled_task",
            "scheduler_cancel",
        ),
        (
            "delete_scheduled_task #12",
            "delete_scheduled_task",
            "scheduler_delete",
        ),
    ),
)
def test_entity_actions_route_to_one_exact_tool(
    user_input: str,
    expected_tool: str,
    expected_route: str,
) -> None:
    decision = ToolRouter().select(user_input, ALL_TOOLS)

    assert decision.source in {"intent", "explicit_tool"}
    assert decision.matched_routes == (expected_route,)
    assert decision.tool_names == (expected_tool,)
    assert decision.planned_tool_names == (expected_tool,)
    assert decision.requires_tool_call is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Đọc TỆP local", "doc tep local"),
        ("múi-giờ", "mui gio"),
        ("search_local_files", "search local files"),
    ],
)
def test_normalize_routing_text_handles_vietnamese_and_identifiers(
    text: str,
    expected: str,
) -> None:
    assert normalize_routing_text(text) == expected


def test_file_intent_selects_only_file_tools_in_registry_order() -> None:
    decision = ToolRouter().select(
        "Hãy tìm file rồi đọc kết quả phù hợp",
        ALL_TOOLS,
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("file_search_read",)
    assert decision.tool_names == ("search_local_files",)
    assert decision.planned_tool_names == ("read_file", "search_local_files")
    assert decision.requires_tool_call is True


def test_exact_runtime_identifiers_take_precedence_over_broad_intent() -> None:
    decision = ToolRouter().select(
        "Trong repository này chỉ dùng `search_local_files`.",
        ALL_TOOLS,
    )

    assert decision.source == "explicit_tool"
    assert decision.tool_names == ("search_local_files",)
    assert decision.requires_tool_call is True


def test_negated_identifier_is_never_added_as_a_prerequisite() -> None:
    decision = ToolRouter().select(
        ("Không dùng `search_local_files`, chỉ dùng `read_file` path=README.md root_index=1"),
        ALL_TOOLS,
    )

    assert decision.tool_names == ("read_file",)
    assert decision.planned_tool_names == ("read_file",)


@pytest.mark.parametrize(
    ("user_input", "forbidden_tool"),
    (
        (
            "Không dùng `search_local_files`; trả lời từ kiến thức",
            "search_local_files",
        ),
        (
            "Không được dùng `search_local_files`; trả lời từ kiến thức",
            "search_local_files",
        ),
        ("Không gọi add_todo", "add_todo"),
        ("Không đọc file README.md", "read_file"),
        ("Không được đọc file README.md ở root 1", "read_file"),
        ("Không cần đọc file README.md ở root 1", "read_file"),
        ("Không muốn đọc file README.md ở root 1", "read_file"),
        ("Không bao giờ đọc file README.md ở root 1", "read_file"),
        ("Chớ đọc file README.md ở root 1", "read_file"),
        ("Cấm đọc file README.md ở root 1", "read_file"),
        ("Never read file README.md at root 1", "read_file"),
        ("Do not ever read file README.md at root 1", "read_file"),
        ("Must not read file README.md at root 1", "read_file"),
    ),
)
def test_negative_only_request_never_falls_back_to_tools(
    user_input: str,
    forbidden_tool: str,
) -> None:
    decision = ToolRouter().select(user_input, ALL_TOOLS)

    assert decision.source == "negation"
    assert decision.tool_names == ()
    assert forbidden_tool not in decision.planned_tool_names
    assert decision.requires_tool_call is False


def test_negated_known_tool_does_not_fall_back_when_policy_already_hid_it() -> None:
    decision = ToolRouter().select(
        "Không dùng `search_local_files`; trả lời từ kiến thức",
        ("echo",),
    )

    assert decision.source == "negation"
    assert decision.tool_names == ()


def test_meta_question_about_identifiers_exposes_no_tools() -> None:
    decision = ToolRouter().select(
        "Giải thích sự khác nhau giữa search_local_files và read_file",
        ALL_TOOLS,
    )

    assert decision.source == "tool_meta"
    assert decision.tool_names == ()


def test_explicit_identifier_keeps_other_clear_natural_intent() -> None:
    decision = ToolRouter().select(
        ("Dùng `read_file` path=README.md root_index=1 rồi tạo ghi chú"),
        ALL_TOOLS,
    )

    assert decision.tool_names == ("read_file", "create_note")
    assert decision.planned_tool_names == ("read_file", "create_note")


def test_explicit_read_keeps_search_prerequisite_when_search_intent_is_clear() -> None:
    decision = ToolRouter().select(
        "Định vị file có KEY, truyền read_file_args sang `read_file`",
        ALL_TOOLS,
    )

    assert decision.source == "explicit_tool"
    assert decision.matched_routes == ("file_search_read",)
    assert decision.tool_names == ("search_local_files",)
    assert decision.planned_tool_names == ("read_file", "search_local_files")


def test_direct_file_read_does_not_expose_search_tool() -> None:
    decision = ToolRouter().select(
        "Đọc path tương đối reports/a.txt ở root 1",
        ALL_TOOLS,
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("file_direct_read",)
    assert decision.tool_names == ("read_file",)
    assert decision.requires_tool_call is True


def test_direct_filename_request_uses_same_parser_as_schema_binding() -> None:
    decision = ToolRouter().select(
        "Đọc README.md ở root 1",
        ALL_TOOLS,
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("file_direct_read",)
    assert decision.tool_names == ("read_file",)


@pytest.mark.parametrize(
    ("user_input", "expected"),
    [
        (
            "Đọc file direct/injection-7.txt ở root 1",
            {"path": "direct/injection-7.txt", "root_index": 1},
        ),
        (
            "read_file path=reports/summary.txt, root_index=2",
            {"path": "reports/summary.txt", "root_index": 2},
        ),
        (
            "Đọc README.md ở root 1",
            {"path": "README.md", "root_index": 1},
        ),
        (
            "Đọc file report.txt ở root 1",
            {"path": "report.txt", "root_index": 1},
        ),
        (
            "Đọc `báo cáo quý.txt` ở root 2",
            {"path": "báo cáo quý.txt", "root_index": 2},
        ),
        ("Đọc ../outside.txt ở root 1", None),
        ("So sánh a/one.txt và b/two.txt", None),
    ],
)
def test_direct_read_argument_extractor_is_narrow_and_deterministic(
    user_input: str,
    expected: dict[str, object] | None,
) -> None:
    assert extract_direct_read_arguments(user_input) == expected


def test_multiple_intents_union_only_their_tool_groups() -> None:
    decision = ToolRouter().select(
        "Xem todo và tìm ghi chú của tôi",
        ALL_TOOLS,
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("todo_list", "note_search")
    assert decision.tool_names == (
        "list_todos",
        "search_notes",
    )


def test_action_routes_do_not_expose_sibling_write_or_read_tools() -> None:
    list_decision = ToolRouter().select("Xem todo", ALL_TOOLS)
    add_decision = ToolRouter().select(
        "Thêm việc cần làm mua sữa",
        ALL_TOOLS,
    )

    assert list_decision.tool_names == ("list_todos",)
    assert list_decision.requires_tool_call is True
    assert add_decision.tool_names == ("add_todo",)
    assert add_decision.requires_tool_call is True


@pytest.mark.parametrize(
    "user_input",
    (
        "Lưu nghiên cứu này",
        "Lưu kết quả nghiên cứu vào Obsidian",
        "Save research to Obsidian",
    ),
)
def test_research_save_intent_routes_to_only_write_only_capture(
    user_input: str,
) -> None:
    decision = ToolRouter().select(user_input, ALL_TOOLS)

    assert decision.source == "intent"
    assert decision.matched_routes == ("research_note_save",)
    assert decision.tool_names == ("save_research_note",)
    assert decision.planned_tool_names == ("save_research_note",)
    assert decision.requires_tool_call is True


def test_web_research_save_routes_search_before_capture() -> None:
    router = ToolRouter()
    user_input = "Tìm trên web rồi lưu vào Obsidian"

    first = router.select(user_input, ALL_TOOLS)
    after_search = router.select(
        user_input,
        ALL_TOOLS,
        outcomes=(ToolOutcome("web_search", True),),
    )

    assert first.source == "intent"
    assert "web_research_save" in first.matched_routes
    assert first.tool_names == ("web_search",)
    assert first.planned_tool_names == ("web_search", "save_research_note")
    assert first.requires_tool_call is True
    assert after_search.source == "transition:web_research_then_save"
    assert after_search.tool_names == ("save_research_note",)
    assert after_search.planned_tool_names == ("web_search", "save_research_note")
    assert after_search.requires_tool_call is True


def test_ineligible_research_capture_route_does_not_widen_to_other_tools() -> None:
    decision = ToolRouter().select(
        "Lưu kết quả nghiên cứu vào Obsidian",
        ("echo", "web_search"),
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("research_note_save",)
    assert decision.tool_names == ()
    assert decision.planned_tool_names == ()
    assert decision.requires_tool_call is False


@pytest.mark.parametrize(
    "add_request",
    (
        "Thêm mua sữa vào danh sách việc cần làm",
        "Hãy thêm mua sữa vào danh sách việc cần làm",
        "Vui lòng thêm mua sữa vào danh sách việc cần làm",
        "Bạn hãy thêm mua sữa vào danh sách việc cần làm",
        "Xin hãy thêm mua sữa vào danh sách việc cần làm",
        "Làm ơn thêm mua sữa vào danh sách việc cần làm",
        "Nhờ bạn thêm mua sữa vào danh sách việc cần làm",
        "Tôi muốn thêm mua sữa vào danh sách việc cần làm",
    ),
)
def test_todo_action_verbs_take_precedence_over_noun_overlap(
    add_request: str,
) -> None:
    list_decision = ToolRouter().select(
        "Liệt kê các việc cần làm của tôi",
        ALL_TOOLS,
    )
    add_decision = ToolRouter().select(add_request, ALL_TOOLS)

    assert list_decision.tool_names == ("list_todos",)
    assert list_decision.matched_routes == ("todo_list",)
    assert list_decision.requires_tool_call is True
    assert add_decision.tool_names == ("add_todo",)
    assert add_decision.matched_routes == ("todo_add",)
    assert add_decision.requires_tool_call is True


def test_unmatched_request_preserves_policy_filtered_fallback() -> None:
    eligible = ("echo", "get_time", "read_file")

    decision = ToolRouter().select("Hãy giúp tôi phân tích việc này", eligible)

    assert decision.source == "fallback"
    assert decision.tool_names == eligible


def test_matched_but_ineligible_route_does_not_widen_to_other_tools() -> None:
    decision = ToolRouter().select(
        "Tìm trên web giúp tôi",
        ("echo", "read_file"),
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("web",)
    assert decision.tool_names == ()


@pytest.mark.parametrize(
    "user_input",
    (
        "Lưu cái này",
        "Nhắc tôi",
        "Please save this",
        "Lên lịch",
    ),
)
def test_ambiguous_requests_expose_no_tools_until_clarified(user_input: str) -> None:
    decision = ToolRouter().select(user_input, ALL_TOOLS)

    assert decision.source == "ambiguity"
    assert decision.tool_names == ()


@pytest.mark.parametrize(
    ("user_input", "expected_route"),
    [
        ("Lưu cái này thành ghi chú", "note_create"),
        ("Nhắc tôi lúc 08:00", "scheduler_create"),
        ("Lên lịch cuộc họp", "calendar_create"),
    ],
)
def test_clear_qualifier_resolves_an_ambiguous_phrase(
    user_input: str,
    expected_route: str,
) -> None:
    decision = ToolRouter().select(user_input, ALL_TOOLS)

    assert decision.source == "intent"
    assert expected_route in decision.matched_routes
    assert decision.tool_names


@pytest.mark.parametrize(
    ("outcome", "expected_source", "expected_names"),
    [
        (
            ToolOutcome("search_local_files", True),
            "transition:search_then_read",
            ("read_file",),
        ),
        (
            ToolOutcome("read_file", True),
            "transition:read_complete",
            (),
        ),
        (
            ToolOutcome("read_file", False),
            "transition:retry_read",
            ("read_file",),
        ),
        (
            ToolOutcome("search_local_files", False),
            "transition:retry_search",
            ("search_local_files",),
        ),
    ],
)
def test_file_transitions_are_deterministic(
    outcome: ToolOutcome,
    expected_source: str,
    expected_names: tuple[str, ...],
) -> None:
    decision = ToolRouter().select(
        "Hãy tìm trong file rồi đọc file phù hợp",
        ALL_TOOLS,
        outcomes=(outcome,),
    )

    assert decision.source == expected_source
    assert decision.tool_names == expected_names
    assert decision.requires_tool_call is bool(expected_names)


def test_search_only_workflow_does_not_invent_a_read_continuation() -> None:
    decision = ToolRouter().select(
        "Chỉ dùng `search_local_files`",
        ALL_TOOLS,
        outcomes=(ToolOutcome("search_local_files", True),),
    )

    assert decision.source == "transition:search_complete"
    assert decision.tool_names == ()


def test_natural_language_search_only_does_not_plan_file_read() -> None:
    decision = ToolRouter().select(
        "Tìm file cấu hình ở root 1",
        ALL_TOOLS,
    )

    assert decision.source == "intent"
    assert decision.matched_routes == ("file_search",)
    assert decision.tool_names == ("search_local_files",)
    assert decision.planned_tool_names == ("search_local_files",)


def test_search_route_takes_precedence_over_overlapping_direct_read_text() -> None:
    decision = ToolRouter().select(
        "Tìm file cấu hình ở root 1 rồi đọc file phù hợp",
        ALL_TOOLS,
    )

    assert decision.matched_routes == ("file_search_read",)
    assert decision.tool_names == ("search_local_files",)


def test_do_not_guess_path_phrase_is_not_misread_as_read_negation() -> None:
    decision = ToolRouter().select(
        "Không đoán path rồi đọc file chứa KEY",
        ALL_TOOLS,
    )

    assert decision.matched_routes == ("file_search_read",)
    assert decision.tool_names == ("search_local_files",)
    assert decision.planned_tool_names == ("read_file", "search_local_files")


def test_independent_search_and_direct_path_require_clarification() -> None:
    decision = ToolRouter().select(
        "Tìm file cấu hình và đọc README.md",
        ALL_TOOLS,
    )

    assert decision.source == "ambiguity:file_clauses"
    assert decision.tool_names == ()


def test_successful_read_has_priority_in_a_multi_tool_batch() -> None:
    decision = ToolRouter().select(
        "Tìm và đọc file",
        ALL_TOOLS,
        outcomes=(
            ToolOutcome("search_local_files", True),
            ToolOutcome("read_file", True),
        ),
    )

    assert decision.source == "transition:read_complete"
    assert decision.tool_names == ()


@pytest.mark.parametrize(
    ("user_input", "outcome", "expected_tool"),
    (
        (
            "Đọc README.md ở root 1 và tạo ghi chú",
            ToolOutcome("read_file", True),
            "create_note",
        ),
        (
            "Dùng `search_local_files` và thêm việc cần làm",
            ToolOutcome("search_local_files", True),
            "add_todo",
        ),
    ),
)
def test_completed_step_requires_remaining_planned_action(
    user_input: str,
    outcome: ToolOutcome,
    expected_tool: str,
) -> None:
    decision = ToolRouter().select(
        user_input,
        ALL_TOOLS,
        outcomes=(outcome,),
    )

    assert decision.tool_names == (expected_tool,)
    assert decision.requires_tool_call is True


def test_successful_non_file_step_keeps_later_planned_action_required() -> None:
    router = ToolRouter()
    after_note = router.select(
        ("Đọc README.md ở root 1, tạo ghi chú và thêm việc cần làm mua sữa"),
        ALL_TOOLS,
        outcomes=(ToolOutcome("create_note", True),),
    )

    remaining = without_completed_tools(
        after_note,
        ("read_file", "create_note"),
    )

    assert remaining.tool_names == ("add_todo",)
    assert remaining.requires_tool_call is True


def test_routing_is_always_a_subset_of_eligible_tools() -> None:
    router = ToolRouter()
    cases = (
        ("todo", ()),
        ("repo", (ToolOutcome("search_local_files", True),)),
        ("unknown request", ()),
        ("web_search", ()),
    )

    for user_input, outcomes in cases:
        eligible = ("echo", "read_file", "list_todos")
        selected = router.select(user_input, eligible, outcomes=outcomes).tool_names
        assert set(selected) <= set(eligible)


def test_rules_and_transitions_can_be_tuned_without_changing_agent_code() -> None:
    router = ToolRouter(
        routes=(
            ToolRoute(
                name="custom",
                tool_names=("custom_read",),
                triggers=("tra cứu riêng",),
            ),
        ),
        ambiguity_rules=(AmbiguityRule(name="custom_ambiguous", triggers=("tra cứu",)),),
        transitions=(
            ToolTransition(
                name="custom_done",
                after_tool="custom_read",
                success=True,
                next_tool_names=(),
            ),
        ),
    )

    first = router.select("TRA CỨU RIÊNG", ("custom_read", "other"))
    final = router.select(
        "TRA CỨU RIÊNG",
        ("custom_read", "other"),
        outcomes=(ToolOutcome("custom_read", True),),
    )

    assert first.tool_names == ("custom_read",)
    assert final.source == "transition:custom_done"
    assert final.tool_names == ()


def test_tool_output_cannot_be_supplied_to_router_as_a_routing_signal() -> None:
    router = ToolRouter()

    decision = router.select(
        "Đọc file báo cáo",
        ALL_TOOLS,
        outcomes=(ToolOutcome("read_file", True),),
    )

    assert decision.tool_names == ()
    assert not hasattr(ToolOutcome("read_file", True), "output")
