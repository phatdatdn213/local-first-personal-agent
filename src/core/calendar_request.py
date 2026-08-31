"""Deterministic parsing for one local-only calendar creation command."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any

MAX_LOCAL_CALENDAR_TITLE_CHARS = 256
MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS = 64
MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS = 2_000
MAX_LOCAL_CALENDAR_LOCATION_CHARS = 500
REMOTE_CALENDAR_ACTION_PATH = "/calendar/actions"
REMOTE_CALENDAR_CREATE_FIELDS = frozenset(
    {"action", "title", "start_at", "end_at", "description", "location"}
)
REMOTE_CALENDAR_DELETE_FIELDS = frozenset({"action", "event_id"})
REMOTE_CALENDAR_SYNC_GOOGLE = False
_MAX_INPUT_CHARS = 2_048

_LOCAL_EVENT_PATTERN = re.compile(
    r"\A[Tt]ạo\s+sự\s+kiện\s+"
    r'(?:(?:"(?P<straight_title>[^"\r\n]+)")|(?:“(?P<curly_title>[^”\r\n]+)”))\s+'
    r"bắt\s+đầu\s+lúc\s+(?P<start_at>\S+),\s*"
    r"chỉ\s+lưu\s+trên\s+máy\.?\Z",
)


@dataclass(frozen=True)
class LocalCalendarEventRequest:
    """Complete local event arguments extracted without model inference."""

    title: str
    start_at: str

    @property
    def arguments(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "start_at": self.start_at,
            "sync_google": False,
        }


def _has_forbidden_character(value: str) -> bool:
    return any(unicodedata.category(character) in {"Cc", "Cs", "Zl", "Zp"} for character in value)


def _normalize_timestamp(value: str) -> str | None:
    if not value or len(value) > MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS:
        return None
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.isoformat()


def parse_local_calendar_event_request(
    user_input: object,
) -> LocalCalendarEventRequest | None:
    """Parse one exact event whose destination is pinned to local storage.

    Relative dates, missing timezones, optional event fields, compound commands
    and any Google-sync wording are intentionally outside this grammar.
    """

    if (
        not isinstance(user_input, str)
        or not user_input
        or len(user_input) > _MAX_INPUT_CHARS
        or _has_forbidden_character(user_input)
        or ";" in user_input
    ):
        return None
    prepared = unicodedata.normalize("NFC", user_input).strip()
    match = _LOCAL_EVENT_PATTERN.fullmatch(prepared)
    if match is None:
        return None
    raw_title = match.group("straight_title") or match.group("curly_title") or ""
    title = " ".join(raw_title.split())
    if (
        not title
        or len(title) > MAX_LOCAL_CALENDAR_TITLE_CHARS
        or not any(character.isalnum() for character in title)
        or _has_forbidden_character(title)
    ):
        return None
    start_at = _normalize_timestamp(match.group("start_at"))
    if start_at is None:
        return None
    return LocalCalendarEventRequest(title=title, start_at=start_at)


def extract_local_calendar_event_arguments(
    user_input: object,
) -> dict[str, Any] | None:
    """Return an isolated argument copy for schema binding and staging."""

    request = parse_local_calendar_event_request(user_input)
    return request.arguments if request is not None else None
