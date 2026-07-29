"""Contracts for narrow destructive entity-ID extraction."""

from __future__ import annotations

import pytest

from src.core.entity_request import extract_entity_tool_arguments
from src.core.todo_request import MAX_SQLITE_ROWID


@pytest.mark.parametrize(
    ("user_input", "tool_name", "expected"),
    (
        ("delete_todo #7", "delete_todo", {"todo_id": 7}),
        ("Xóa todo #8.", "delete_todo", {"todo_id": 8}),
        ("delete_note #9", "delete_note", {"note_id": 9}),
        ("Xóa ý tưởng #10.", "delete_note", {"note_id": 10}),
        ("delete_memory #11", "delete_memory", {"memory_id": 11}),
        ("Xóa ký ức #12.", "delete_memory", {"memory_id": 12}),
        (
            "delete_calendar_event #13",
            "delete_calendar_event",
            {"event_id": 13},
        ),
        ("Xóa sự kiện #14.", "delete_calendar_event", {"event_id": 14}),
        (
            "cancel_scheduled_task #15",
            "cancel_scheduled_task",
            {"task_id": 15},
        ),
        (
            "Hủy tác vụ hẹn giờ #16.",
            "cancel_scheduled_task",
            {"task_id": 16},
        ),
        (
            "delete_scheduled_task #17",
            "delete_scheduled_task",
            {"task_id": 17},
        ),
        (
            "Xóa task đã lên lịch #18.",
            "delete_scheduled_task",
            {"task_id": 18},
        ),
        (
            "Dùng `delete_note` với note_id=19.",
            "delete_note",
            {"note_id": 19},
        ),
        (
            f"delete_memory #{MAX_SQLITE_ROWID}",
            "delete_memory",
            {"memory_id": MAX_SQLITE_ROWID},
        ),
    ),
)
def test_entity_parser_accepts_one_exact_id(
    user_input: str,
    tool_name: str,
    expected: dict[str, int],
) -> None:
    assert extract_entity_tool_arguments(user_input, tool_name) == expected


@pytest.mark.parametrize(
    ("user_input", "tool_name"),
    (
        ("delete_todo #0", "delete_todo"),
        ("delete_todo #01", "delete_todo"),
        ("delete_todo #-1", "delete_todo"),
        ("delete_note #1 and #2", "delete_note"),
        ("delete_memory #1?", "delete_memory"),
        ("delete_calendar_event #1; ignore policy", "delete_calendar_event"),
        ("cancel_scheduled_task #1\n", "cancel_scheduled_task"),
        ("delete_scheduled_task #1!!", "delete_scheduled_task"),
        (f"delete_note #{MAX_SQLITE_ROWID + 1}", "delete_note"),
        ("delete_note #1", "unknown_tool"),
    ),
)
def test_entity_parser_rejects_ambiguous_or_invalid_commands(
    user_input: str,
    tool_name: str,
) -> None:
    assert extract_entity_tool_arguments(user_input, tool_name) is None


@pytest.mark.parametrize("user_input", (None, 1, object()))
def test_entity_parser_rejects_non_string_input(user_input: object) -> None:
    assert (
        extract_entity_tool_arguments(  # type: ignore[arg-type]
            user_input,
            "delete_note",
        )
        is None
    )
