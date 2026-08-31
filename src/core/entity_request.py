"""Deterministic extraction for destructive single-entity commands.

Dashboard resource actions emit the canonical ``<tool_name> #<rowid>`` form.
The parser also accepts a deliberately small Vietnamese/English grammar for
direct chat. Anything ambiguous, compound, question-shaped, or outside SQLite
rowid bounds fails closed.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from src.core.todo_request import MAX_SQLITE_ROWID

_MAX_INPUT_CHARS = 2_048
_TERMINAL_PUNCTUATION = frozenset((".", "!"))


@dataclass(frozen=True)
class EntityIdActionSpec:
    """Trusted routing metadata for one exact single-row action."""

    route_name: str
    argument_name: str
    natural_patterns: tuple[re.Pattern[str], ...]


def _pattern(expression: str) -> re.Pattern[str]:
    return re.compile(expression, flags=re.IGNORECASE)


ENTITY_ID_ACTION_SPECS: dict[str, EntityIdActionSpec] = {
    "delete_todo": EntityIdActionSpec(
        route_name="todo_delete",
        argument_name="todo_id",
        natural_patterns=(
            _pattern(r"\A(?:xóa|xoa)\s+(?:todo|việc|viec)\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
            _pattern(r"\Adelete\s+(?:todo|to-do)\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
        ),
    ),
    "delete_note": EntityIdActionSpec(
        route_name="note_delete",
        argument_name="note_id",
        natural_patterns=(
            _pattern(
                r"\A(?:xóa|xoa)\s+(?:ghi\s+chú|ghi\s+chu|ý\s+tưởng|y\s+tuong)"
                r"\s+#(?P<entity_id>[1-9][0-9]*)\Z"
            ),
            _pattern(r"\Adelete\s+(?:note|idea)\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
        ),
    ),
    "delete_memory": EntityIdActionSpec(
        route_name="memory_delete",
        argument_name="memory_id",
        natural_patterns=(
            _pattern(
                r"\A(?:xóa|xoa)\s+(?:ký\s+ức|ky\s+uc|bộ\s+nhớ|bo\s+nho)"
                r"\s+#(?P<entity_id>[1-9][0-9]*)\Z"
            ),
            _pattern(r"\Adelete\s+memory\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
        ),
    ),
    "delete_calendar_event": EntityIdActionSpec(
        route_name="calendar_delete",
        argument_name="event_id",
        natural_patterns=(
            _pattern(
                r"\A(?:xóa|xoa)\s+(?:sự\s+kiện|su\s+kien|sự\s+kiện\s+lịch|"
                r"su\s+kien\s+lich)\s+#(?P<entity_id>[1-9][0-9]*)\Z"
            ),
            _pattern(r"\Adelete\s+(?:calendar\s+)?event\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
        ),
    ),
    "cancel_scheduled_task": EntityIdActionSpec(
        route_name="scheduler_cancel",
        argument_name="task_id",
        natural_patterns=(
            _pattern(
                r"\A(?:hủy|huy)\s+(?:task|tác\s+vụ|tac\s+vu)"
                r"(?:\s+(?:đã|da)\s+lên\s+lịch|\s+hẹn\s+giờ|\s+hen\s+gio)?"
                r"\s+#(?P<entity_id>[1-9][0-9]*)\Z"
            ),
            _pattern(r"\Acancel\s+scheduled\s+task\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
        ),
    ),
    "delete_scheduled_task": EntityIdActionSpec(
        route_name="scheduler_delete",
        argument_name="task_id",
        natural_patterns=(
            _pattern(
                r"\A(?:xóa|xoa)\s+(?:task|tác\s+vụ|tac\s+vu)"
                r"(?:\s+(?:đã|da)\s+lên\s+lịch|\s+hẹn\s+giờ|\s+hen\s+gio)"
                r"\s+#(?P<entity_id>[1-9][0-9]*)\Z"
            ),
            _pattern(r"\Adelete\s+scheduled\s+task\s+#(?P<entity_id>[1-9][0-9]*)\Z"),
        ),
    ),
}


def _has_forbidden_control(value: str) -> bool:
    return any(unicodedata.category(character) in {"Cc", "Cs", "Zl", "Zp"} for character in value)


def _prepare_input(user_input: object) -> str | None:
    if (
        not isinstance(user_input, str)
        or not user_input
        or len(user_input) > _MAX_INPUT_CHARS
        or _has_forbidden_control(user_input)
        or ";" in user_input
        or user_input.rstrip().endswith("?")
    ):
        return None
    prepared = user_input.strip()
    if not prepared:
        return None
    if prepared[-1] in _TERMINAL_PUNCTUATION:
        prepared = prepared[:-1].rstrip()
        if not prepared or prepared[-1] in _TERMINAL_PUNCTUATION:
            return None
    return prepared


def _parse_rowid(raw_value: str) -> int | None:
    max_rowid = str(MAX_SQLITE_ROWID)
    if len(raw_value) > len(max_rowid) or (
        len(raw_value) == len(max_rowid) and raw_value > max_rowid
    ):
        return None
    return int(raw_value)


def extract_entity_tool_arguments(
    user_input: str,
    tool_name: str,
) -> dict[str, Any] | None:
    """Bind one exact entity ID for a reviewed destructive action."""

    spec = ENTITY_ID_ACTION_SPECS.get(tool_name)
    if spec is None:
        return None
    prepared = _prepare_input(user_input)
    if prepared is None:
        return None

    patterns = (
        _pattern(
            rf"\A`?{re.escape(tool_name)}`?\s+"
            r"#(?P<entity_id>[1-9][0-9]*)\Z"
        ),
        _pattern(
            rf"\A(?:dùng|dung)\s+`?{re.escape(tool_name)}`?\s+"
            rf"với\s+{re.escape(spec.argument_name)}="
            r"(?P<entity_id>[1-9][0-9]*)\Z"
        ),
        *spec.natural_patterns,
    )
    for pattern in patterns:
        match = pattern.fullmatch(prepared)
        if match is None:
            continue
        entity_id = _parse_rowid(match.group("entity_id"))
        return {spec.argument_name: entity_id} if entity_id is not None else None
    return None
