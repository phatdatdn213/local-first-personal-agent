"""Deterministic Local Inbox lifecycle and conversion service."""

from __future__ import annotations

import unicodedata
from enum import Enum
from typing import Any

from src.memory.inbox_migrations import InboxSchemaStatus, inspect_inbox_schema
from src.memory.store import DataStore
from src.services.notes import NotesService
from src.services.todos import normalize_todo_timestamp

MAX_INBOX_CONTENT_CHARS = 1_200
MAX_INBOX_TITLE_CHARS = 180
MAX_INBOX_ITEMS_PER_PAGE = 50
MAX_INBOX_OFFSET = 10_000


class InboxInputType(str, Enum):
    TEXT = "text"
    VOICE_TRANSCRIPT = "voice_transcript"


class InboxState(str, Enum):
    NEW = "new"
    REVIEWED = "reviewed"
    CONVERTED = "converted"
    ARCHIVED = "archived"


def _positive_id(value: object, *, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{field}_invalid")
    return value


def _bounded_text(value: object, *, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field}_invalid")
    text = " ".join(value.split())
    if not text:
        raise ValueError(f"{field}_required")
    if len(text) > limit:
        raise ValueError(f"{field}_too_long")
    if any(
        unicodedata.category(character) in {"Cf", "Cs", "Zl", "Zp"}
        or unicodedata.category(character) == "Cc"
        for character in text
    ):
        raise ValueError(f"{field}_invalid")
    return text


def _suggestion(content: str) -> str | None:
    normalized = unicodedata.normalize("NFKC", content).casefold()
    if any(word in normalized for word in ("todo", "cần làm", "việc cần", "nhắc tôi")):
        return "todo"
    if any(word in normalized for word in ("project", "dự án", "mục tiêu")):
        return "project_link"
    if any(word in normalized for word in ("ghi chú", "note", "ý tưởng")):
        return "note"
    return None


class InboxService:
    """Own bounded input, lifecycle transitions and code-owned conversions."""

    def __init__(self, store: DataStore, notes: NotesService) -> None:
        self._store = store
        self._notes = notes

    def schema_status(self) -> InboxSchemaStatus:
        return inspect_inbox_schema(self._store.db_path)

    @staticmethod
    def normalize_capture(*, input_type: object, content: object) -> dict[str, str]:
        try:
            normalized_type = InboxInputType(input_type).value
        except (TypeError, ValueError):
            raise ValueError("inbox_input_type_invalid") from None
        return {
            "input_type": normalized_type,
            "content": _bounded_text(
                content,
                field="inbox_content",
                limit=MAX_INBOX_CONTENT_CHARS,
            ),
        }

    @staticmethod
    def normalize_title(title: object) -> str:
        return _bounded_text(title, field="inbox_title", limit=MAX_INBOX_TITLE_CHARS)

    @staticmethod
    def todo_description(item_id: int, content: str) -> str:
        return f"Nguồn: Local Inbox #{item_id}\n\n{content}"

    @staticmethod
    def _project(item: dict[str, Any]) -> dict[str, Any]:
        return {**item, "suggested_conversion": _suggestion(str(item["content"]))}

    def list(
        self,
        *,
        state: InboxState | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= MAX_INBOX_ITEMS_PER_PAGE:
            raise ValueError("inbox_limit_invalid")
        if type(offset) is not int or not 0 <= offset <= MAX_INBOX_OFFSET:
            raise ValueError("inbox_offset_invalid")
        page = self._store.list_inbox_items(
            state=state.value if state is not None else None,
            limit=limit,
            offset=offset,
        )
        return {
            "items": [self._project(item) for item in page["items"]],
            "has_more": page["has_more"],
            "limit": limit,
            "offset": offset,
        }

    def get(self, item_id: object) -> dict[str, Any] | None:
        value = self._store.get_inbox_item(_positive_id(item_id, field="inbox_item_id"))
        return None if value is None else self._project(value)

    def capture(self, *, input_type: object, content: object) -> int:
        values = self.normalize_capture(input_type=input_type, content=content)
        return self._store.capture_inbox_item(**values)

    def _require_exact(
        self, item_id: object, content: object, *, state: InboxState
    ) -> dict[str, Any]:
        normalized_id = _positive_id(item_id, field="inbox_item_id")
        normalized_content = _bounded_text(
            content,
            field="inbox_content",
            limit=MAX_INBOX_CONTENT_CHARS,
        )
        item = self.get(normalized_id)
        if item is None or item["state"] != state.value or item["content"] != normalized_content:
            raise ValueError("inbox_item_stale")
        return item

    def review(self, item_id: object, *, content: object) -> bool:
        item = self._require_exact(item_id, content, state=InboxState.NEW)
        return self._store.transition_inbox_item(
            item["id"],
            content=item["content"],
            source=InboxState.NEW.value,
            target=InboxState.REVIEWED.value,
        )

    def archive(self, item_id: object, *, content: object) -> bool:
        normalized_id = _positive_id(item_id, field="inbox_item_id")
        normalized_content = _bounded_text(
            content,
            field="inbox_content",
            limit=MAX_INBOX_CONTENT_CHARS,
        )
        item = self.get(normalized_id)
        if (
            item is None
            or item["state"] not in {InboxState.NEW.value, InboxState.REVIEWED.value}
            or item["content"] != normalized_content
        ):
            raise ValueError("inbox_item_stale")
        return self._store.transition_inbox_item(
            normalized_id,
            content=normalized_content,
            source=item["state"],
            target=InboxState.ARCHIVED.value,
        )

    def convert_to_todo(
        self,
        item_id: object,
        *,
        content: object,
        title: object,
        description: object,
        due_at: object = None,
    ) -> int | None:
        item = self._require_exact(item_id, content, state=InboxState.REVIEWED)
        normalized_title = self.normalize_title(title)
        expected_description = self.todo_description(item["id"], item["content"])
        if description != expected_description:
            raise ValueError("inbox_todo_description_invalid")
        normalized_due_at = normalize_todo_timestamp(due_at, field_name="inbox_todo_due_at")
        return self._store.convert_inbox_to_todo(
            item["id"],
            content=item["content"],
            title=normalized_title,
            description=expected_description,
            due_at=normalized_due_at,
        )

    def convert_to_note(
        self,
        item_id: object,
        *,
        content: object,
        title: object,
    ) -> int | None:
        item = self._require_exact(item_id, content, state=InboxState.REVIEWED)
        normalized_title = self.normalize_title(title)
        return self._notes.create_from_inbox(
            item["id"],
            inbox_content=item["content"],
            title=normalized_title,
            tags=["local-inbox"],
        )

    def link_to_project(
        self,
        item_id: object,
        *,
        content: object,
        project_id: object,
        project_title: object,
    ) -> bool:
        item = self._require_exact(item_id, content, state=InboxState.REVIEWED)
        normalized_project = _positive_id(project_id, field="project_id")
        title = self.normalize_title(project_title)
        try:
            project = self._store.get_project(normalized_project)
        except RuntimeError:
            raise ValueError("inbox_project_schema_unavailable") from None
        if (
            project is None
            or project["status"] not in {"active", "paused"}
            or project["title"] != title
        ):
            raise ValueError("inbox_project_stale")
        return self._store.convert_inbox_to_project_link(
            item["id"],
            content=item["content"],
            project_id=normalized_project,
            project_title=title,
        )

    def project_for_link(self, project_id: object) -> dict[str, Any]:
        normalized_id = _positive_id(project_id, field="project_id")
        try:
            project = self._store.get_project(normalized_id)
        except RuntimeError:
            raise ValueError("inbox_project_schema_unavailable") from None
        if project is None or project["status"] not in {"active", "paused"}:
            raise ValueError("inbox_project_not_mutable")
        return {"id": project["id"], "title": project["title"]}


__all__ = [
    "MAX_INBOX_CONTENT_CHARS",
    "MAX_INBOX_ITEMS_PER_PAGE",
    "MAX_INBOX_OFFSET",
    "MAX_INBOX_TITLE_CHARS",
    "InboxInputType",
    "InboxService",
    "InboxState",
]
