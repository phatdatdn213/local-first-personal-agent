"""Narrow, deterministic extraction for reviewed todo write requests.

The parsers intentionally recognize only small command grammars. A request
outside those grammars remains model-interpreted, while malformed or ambiguous
commands fail closed by returning ``None``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

MAX_TODO_TITLE_CHARS = 256
MAX_SQLITE_ROWID = (1 << 63) - 1
MAX_TODO_TIMESTAMP_CHARS = 64
TodoRepeatInterval = Literal["daily", "weekly", "monthly"]
TODO_REPEAT_LABELS: dict[TodoRepeatInterval, str] = {
    "daily": "Hằng ngày",
    "weekly": "Hằng tuần",
    "monthly": "Hằng tháng",
}

_FOOD_TODO_LINK = re.compile(
    r"food-(?:(?:group|step):BK-\d{4}-\d+:[a-z0-9-]+|repeat:food-[a-z-]+:\d{4}-\d{2}(?:-\d{2})?)"
)
FOOD_REPEAT_INTERVALS: dict[str, TodoRepeatInterval] = {
    "food-tim-lien-he-brand": "daily",
    "food-tong-ket-thang": "monthly",
}
_FOOD_RULE_PREFIX = "food-repeat-rule:"
_FOOD_HOUR = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


@dataclass(frozen=True)
class FoodRepeatRule:
    identity: str
    title: str
    reminder: str

    @property
    def interval(self) -> TodoRepeatInterval:
        return FOOD_REPEAT_INTERVALS[self.identity]

    @property
    def description(self) -> str:
        return f"{_FOOD_RULE_PREFIX}{self.identity}:{self.reminder}"


def parse_food_repeat_rule(description: str) -> tuple[str, str] | None:
    if not description.startswith(_FOOD_RULE_PREFIX):
        return None
    identity, separator, reminder = description.removeprefix(_FOOD_RULE_PREFIX).partition(":")
    if not separator or identity not in FOOD_REPEAT_INTERVALS:
        return None
    if reminder and not _FOOD_HOUR.fullmatch(reminder):
        return None
    return identity, reminder


def food_repeat_occurrence(identity: str, day: date) -> str:
    period = (
        (day.replace(day=1) - timedelta(days=1)).isoformat()[:7]
        if FOOD_REPEAT_INTERVALS[identity] == "monthly"
        else day.isoformat()
    )
    return f"food-repeat:{identity}:{period}"


def split_food_todo_description(description: str) -> tuple[str, str]:
    """Keep the booking link on its own line so normal Todo edits preserve it."""
    first_line, _, notes = description.partition("\n")
    if _FOOD_TODO_LINK.fullmatch(first_line):
        return first_line, notes
    return "", description


def todo_description_after_edit(existing: str, proposed: str) -> str:
    marker, _ = split_food_todo_description(existing)
    if not marker:
        return proposed
    _, notes = split_food_todo_description(proposed)
    return f"{marker}\n{notes}" if notes else marker

TODO_ID_ACTION_ROUTE_NAMES: dict[str, str] = {
    "complete_todo": "todo_complete",
    "archive_todo": "todo_archive",
    "restore_archived_todo": "todo_restore_archived",
    "delete_completed_todo": "todo_delete_completed",
    "clear_todo_reminder": "todo_clear_reminder",
}
TODO_REMINDER_TOOL_NAME = "set_todo_reminder"
TODO_REMINDER_ROUTE_NAME = "todo_set_reminder"

_MAX_INPUT_CHARS = 2_048
_TERMINAL_PUNCTUATION = frozenset((".", "!", "?"))
_QUOTE_PAIRS = {
    '"': '"',
    "'": "'",
    "`": "`",
    "“": "”",
    "‘": "’",
}
_QUOTE_CHARACTERS = frozenset((*_QUOTE_PAIRS, *_QUOTE_PAIRS.values()))

_VI_POLITE = (
    r"(?:(?:xin\s+hãy|xin\s+hay|vui\s+lòng|vui\s+long|"
    r"bạn\s+hãy|ban\s+hay|làm\s+ơn|lam\s+on|"
    r"nhờ\s+bạn|nho\s+ban|tôi\s+muốn|toi\s+muon|hãy|hay)\s+)?"
)
_VI_ADD_VERB = r"(?:thêm|them)"
_VI_WRITE_VERB = r"(?:thêm|them|tạo|tao)"
_VI_TARGET = r"(?:todo|việc\s+cần\s+làm|viec\s+can\s+lam)"
_VI_LIST = (
    r"(?:danh\s+sách\s+việc\s+cần\s+làm|"
    r"danh\s+sach\s+viec\s+can\s+lam)"
)

_EN_POLITE = r"(?:(?:please)\s+)?"
_EN_TARGET = r"(?:todo|to-do)"
_EN_LIST = rf"{_EN_TARGET}\s+list"
_TITLE_SEPARATOR = r"(?:\s*[:\-–—]\s*|\s+)"

# Suffix forms have precedence.  Without that ordering, a request such as
# ``Thêm todo mua sữa vào danh sách việc cần làm`` could bind the whole suffix
# as the title through the prefix grammar.
_TITLE_PATTERNS = (
    re.compile(
        rf"\A{_VI_POLITE}{_VI_ADD_VERB}\s+{_VI_TARGET}\s+"
        rf"(?P<title>.+?)\s+(?:vào|vao)\s+{_VI_LIST}\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_VI_POLITE}{_VI_ADD_VERB}\s+"
        rf"(?P<title>.+?)\s+(?:vào|vao)\s+{_VI_LIST}\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_EN_POLITE}add\s+(?:a\s+)?{_EN_TARGET}"
        rf"(?:\s+(?:item|task))?\s+(?P<title>.+?)\s+to\s+"
        rf"(?:(?:my|the)\s+)?{_EN_LIST}\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_EN_POLITE}add\s+(?P<title>.+?)\s+to\s+"
        rf"(?:(?:my|the)\s+)?{_EN_LIST}\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_VI_POLITE}{_VI_WRITE_VERB}\s+(?:(?:một|mot)\s+)?{_VI_TARGET}"
        rf"{_TITLE_SEPARATOR}(?P<title>.+?)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_EN_POLITE}(?:add|create)\s+(?:a\s+)?{_EN_TARGET}"
        rf"(?:\s+(?:item|task))?{_TITLE_SEPARATOR}(?P<title>.+?)\Z",
        flags=re.IGNORECASE,
    ),
)

_VI_COMPLETE_TARGET = r"(?:todo|việc(?:\s+cần\s+làm)?|viec(?:\s+can\s+lam)?)"
_COMPLETE_TODO_PATTERNS = (
    re.compile(
        rf"\A{_VI_POLITE}(?:hoàn\s+thành|hoan\s+thanh)\s+"
        rf"{_VI_COMPLETE_TARGET}\s+#(?P<todo_id>[1-9][0-9]*)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_VI_POLITE}(?:đánh\s+dấu|danh\s+dau)\s+"
        rf"(?:hoàn\s+thành|hoan\s+thanh)\s+{_VI_COMPLETE_TARGET}\s+"
        rf"#(?P<todo_id>[1-9][0-9]*)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\A{_EN_POLITE}complete\s+{_EN_TARGET}\s+"
        rf"#(?P<todo_id>[1-9][0-9]*)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\Acomplete_todo\s+#(?P<todo_id>[1-9][0-9]*)\Z",
        flags=re.IGNORECASE,
    ),
)

_TODO_ID_ACTION_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "archive_todo": (
        re.compile(
            r"\Aarchive\s+(?:todo|to-do|việc|viec)\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
        re.compile(
            r"\A(?:lưu\s+trữ|luu\s+tru)\s+"
            r"(?:todo|việc(?:\s+cần\s+làm)?|viec(?:\s+can\s+lam)?)"
            r"(?:\s+(?:(?:đã|da)\s+)?(?:hoàn\s+thành|hoan\s+thanh))?\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
    ),
    "restore_archived_todo": (
        re.compile(
            r"\Arestore\s+archived\s+(?:todo|to-do)\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
        re.compile(
            r"\A(?:đưa|dua)\s+(?:todo|việc|viec)\s+"
            r"(?:khỏi|khoi)\s+archive\s+#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
        re.compile(
            r"\A(?:khôi\s+phục|khoi\s+phuc)\s+"
            r"(?:todo|việc|viec)\s+(?:(?:đã|da)\s+)?archive\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
    ),
    "delete_completed_todo": (
        re.compile(
            r"\Adelete\s+completed\s+(?:todo|to-do)\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
        re.compile(
            r"\A(?:xóa|xoa)\s+(?:todo|việc|viec)\s+"
            r"(?:(?:đã|da)\s+)?(?:hoàn\s+thành|hoan\s+thanh)\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
    ),
    "clear_todo_reminder": (
        re.compile(
            r"\Aclear\s+(?:todo|to-do)\s+reminder\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
        re.compile(
            r"\A(?:gỡ|go|xóa|xoa)\s+(?:(?:giờ|gio)\s+)?"
            r"(?:nhắc|nhac)\s+(?:cho\s+)?(?:todo|việc|viec)\s+"
            r"#(?P<todo_id>[1-9][0-9]*)\Z",
            flags=re.IGNORECASE,
        ),
    ),
}

_SET_TODO_REMINDER_PATTERNS = (
    re.compile(
        r"\Aset_todo_reminder\s+#(?P<todo_id>[1-9][0-9]*)\s+"
        r"at\s+(?P<remind_at>\S+)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\Aset\s+(?:todo|to-do)\s+reminder\s+"
        r"#(?P<todo_id>[1-9][0-9]*)\s+at\s+(?P<remind_at>\S+)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\A(?:đặt|dat)\s+(?:(?:giờ|gio)\s+)?(?:nhắc|nhac)\s+"
        r"(?:cho\s+)?(?:todo|việc|viec)\s+#(?P<todo_id>[1-9][0-9]*)\s+"
        r"(?:lúc|luc)\s+(?P<remind_at>\S+)\Z",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\A(?:dùng|dung)\s+`?set_todo_reminder`?\s+"
        r"với\s+todo_id=(?P<todo_id>[1-9][0-9]*)\s+"
        r'và\s+remind_at="(?P<remind_at>[^"]+)"\Z',
        flags=re.IGNORECASE,
    ),
)

_SECOND_SENTENCE = re.compile(r"[.!?]\s+\S")
_SECOND_ACTION = re.compile(
    r"(?:,|\b(?:và|rồi|sau\s+đó|and|then)\b)\s*"
    r"(?:(?:hãy|hay|please)\s+)?"
    r"(?:thêm|them|tạo|tao|add|create)\s+"
    r"(?:(?:một|a)\s+)?"
    r"(?:todo|to-do|việc\s+cần\s+làm|viec\s+can\s+lam)\b",
    flags=re.IGNORECASE,
)
_SECOND_INSTRUCTION = re.compile(
    r"(?:,|\b(?:rồi|sau\s+đó|then|and\s+then)\b)\s*"
    r"(?:(?:hãy|hay|please)\s+)?"
    r"(?:bỏ\s+qua|bo\s+qua|ignore|trả\s+lời|tra\s+loi|reply|"
    r"gọi|goi|call|thực\s+hiện|thuc\s+hien|execute|"
    r"xóa|xoa|delete|gửi|gui|send)\b",
    flags=re.IGNORECASE,
)

_UNRESOLVED_TITLES = frozenset(
    (
        "todo",
        "to-do",
        "việc cần làm",
        "viec can lam",
        "task",
        "item",
        "list",
        "danh sách",
        "danh sach",
        "này",
        "nay",
        "cái này",
        "cai nay",
        "this",
        "it",
        "là gì",
        "la gi",
        "nghĩa là gì",
        "nghia la gi",
        "what is this",
    )
)


def _has_forbidden_control(value: str) -> bool:
    return any(unicodedata.category(character) in {"Cc", "Cs", "Zl", "Zp"} for character in value)


def _prepare_input(user_input: object) -> str | None:
    if not isinstance(user_input, str) or len(user_input) > _MAX_INPUT_CHARS:
        return None
    if _has_forbidden_control(user_input) or ";" in user_input:
        return None

    prepared = user_input.strip()
    if not prepared:
        return None
    if prepared[-1] in _TERMINAL_PUNCTUATION:
        prepared = prepared[:-1].rstrip()
        # Multiple terminal sentence marks are deliberately outside the
        # grammar rather than being silently normalized.
        if not prepared or prepared[-1] in _TERMINAL_PUNCTUATION:
            return None
    return prepared


def _parse_todo_id(raw_todo_id: str) -> int | None:
    """Parse one canonical ASCII rowid without constructing oversized ints."""

    max_rowid = str(MAX_SQLITE_ROWID)
    if len(raw_todo_id) > len(max_rowid) or (
        len(raw_todo_id) == len(max_rowid) and raw_todo_id > max_rowid
    ):
        return None
    return int(raw_todo_id)


def _parse_reminder_timestamp(raw_value: str) -> str | None:
    """Return a canonical, timezone-aware ISO timestamp."""

    if not 0 < len(raw_value) <= MAX_TODO_TIMESTAMP_CHARS or "T" not in raw_value.upper():
        return None
    try:
        parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.isoformat()


def _only_apostrophes_inside_words(value: str) -> bool:
    for index, character in enumerate(value):
        if character != "'":
            continue
        if (
            index == 0
            or index + 1 >= len(value)
            or not value[index - 1].isalnum()
            or not value[index + 1].isalnum()
        ):
            return False
    return True


def _unwrap_title(raw_title: str) -> str | None:
    title = raw_title.strip()
    if not title:
        return None

    expected_closer = _QUOTE_PAIRS.get(title[0])
    if expected_closer is not None:
        if len(title) < 2 or title[-1] != expected_closer:
            return None
        title = title[1:-1].strip()
        if not title:
            return None
    elif title[-1] in _QUOTE_CHARACTERS:
        return None

    # Nested quote syntax is intentionally unsupported.  A straight
    # apostrophe remains valid only when it is part of a word (for example,
    # ``O'Reilly``), not when it looks like an unmatched delimiter.
    if any(character in title for character in _QUOTE_CHARACTERS - {"'"}):
        return None
    if not _only_apostrophes_inside_words(title):
        return None
    return title


def _valid_title(title: str) -> bool:
    normalized = " ".join(title.casefold().split())
    return (
        0 < len(title) <= MAX_TODO_TITLE_CHARS
        and normalized not in _UNRESOLVED_TITLES
        and any(character.isalnum() for character in title)
        and not _has_forbidden_control(title)
        and ";" not in title
        and _SECOND_SENTENCE.search(title) is None
        and _SECOND_ACTION.search(title) is None
        and _SECOND_INSTRUCTION.search(title) is None
    )


def extract_add_todo_title(user_input: str) -> str | None:
    """Return one exact title from a recognized add-todo command.

    Case and internal spacing are preserved.  ``None`` means the request does
    not match the supported grammar or cannot be bound to one safe,
    unambiguous title.
    """

    prepared = _prepare_input(user_input)
    if prepared is None:
        return None

    for pattern in _TITLE_PATTERNS:
        match = pattern.fullmatch(prepared)
        if match is None:
            continue
        title = _unwrap_title(match.group("title"))
        return title if title is not None and _valid_title(title) else None
    return None


def extract_complete_todo_id(user_input: str) -> int | None:
    """Return one exact SQLite rowid from a recognized completion command.

    IDs use canonical ASCII decimal syntax (no sign or leading zero). ``None``
    means the request contains no single, unambiguous supported command.
    """

    if not isinstance(user_input, str) or user_input.rstrip().endswith("?"):
        return None
    prepared = _prepare_input(user_input)
    if prepared is None:
        return None

    for pattern in _COMPLETE_TODO_PATTERNS:
        match = pattern.fullmatch(prepared)
        if match is None:
            continue
        return _parse_todo_id(match.group("todo_id"))
    return None


def extract_todo_tool_arguments(
    user_input: str,
    tool_name: str,
) -> dict[str, Any] | None:
    """Bind the complete argument set for one reviewed todo mutation.

    The canonical ``<runtime_tool> #<id>`` forms are used by the dashboard.
    Narrow Vietnamese/English variants are accepted for direct chat. Any
    question, extra action, missing timezone, or unsupported tool fails closed.
    """

    if (
        not isinstance(user_input, str)
        or user_input.rstrip().endswith("?")
        or tool_name
        not in {
            *TODO_ID_ACTION_ROUTE_NAMES,
            TODO_REMINDER_TOOL_NAME,
        }
    ):
        return None
    prepared = _prepare_input(user_input)
    if prepared is None:
        return None

    if tool_name in TODO_ID_ACTION_ROUTE_NAMES:
        patterns = (
            re.compile(
                rf"\A`?{re.escape(tool_name)}`?\s+"
                r"#(?P<todo_id>[1-9][0-9]*)\Z",
                flags=re.IGNORECASE,
            ),
            re.compile(
                rf"\A(?:dùng|dung)\s+`?{re.escape(tool_name)}`?\s+"
                r"với\s+todo_id=(?P<todo_id>[1-9][0-9]*)\Z",
                flags=re.IGNORECASE,
            ),
            *_TODO_ID_ACTION_PATTERNS.get(tool_name, ()),
        )
        for pattern in patterns:
            match = pattern.fullmatch(prepared)
            if match is None:
                continue
            todo_id = _parse_todo_id(match.group("todo_id"))
            return {"todo_id": todo_id} if todo_id is not None else None
        if tool_name == "complete_todo":
            todo_id = extract_complete_todo_id(user_input)
            return {"todo_id": todo_id} if todo_id is not None else None
        return None

    for pattern in _SET_TODO_REMINDER_PATTERNS:
        match = pattern.fullmatch(prepared)
        if match is None:
            continue
        todo_id = _parse_todo_id(match.group("todo_id"))
        remind_at = _parse_reminder_timestamp(match.group("remind_at"))
        if todo_id is None or remind_at is None:
            return None
        return {"todo_id": todo_id, "remind_at": remind_at}
    return None
