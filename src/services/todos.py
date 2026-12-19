"""Todo lifecycle and local reminder semantics."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

from src.core.todo_request import FoodRepeatRule, MAX_TODO_TIMESTAMP_CHARS, TodoRepeatInterval
from src.memory.store import DataStore


class TodoStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"
    ALL = "all"


def normalize_todo_timestamp(
    value: object,
    *,
    field_name: str,
    require_timezone: bool = False,
) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} phải là chuỗi ISO 8601.")
    if len(value) > MAX_TODO_TIMESTAMP_CHARS:
        raise ValueError(f"{field_name} quá dài.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field_name} không hợp lệ.") from error
    if require_timezone and (parsed.tzinfo is None or parsed.utcoffset() is None):
        raise ValueError(f"{field_name} phải có múi giờ ISO 8601.")
    return parsed.isoformat()


class TodoService:
    """Keep todo state transitions out of tools and HTTP handlers."""

    def __init__(self, store: DataStore) -> None:
        self._store = store

    @staticmethod
    def daily_day() -> str:
        return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()

    def start_daily(
        self,
        title: str,
        description: str,
        interval: TodoRepeatInterval = "daily",
        repeat_on: int | None = None,
    ) -> int:
        return self._store.start_daily_todo(
            title, description, self.daily_day(), interval, repeat_on
        )

    def repeat_rules(self) -> list[dict[str, Any]]:
        return self._store.todo_repeat_rules()

    def food_repeat_rules(self) -> list[dict[str, Any]]:
        return self._store.food_repeat_rules()

    def save_food_repeat(self, rule: FoodRepeatRule, expected: dict[str, Any] | None) -> None:
        self._store.save_food_repeat(rule, self.daily_day(), expected)

    def stop_repeat_rule(self, rule_id: int) -> bool:
        return self._store.stop_todo_repeat_rule(rule_id)

    def repeat_intervals(self) -> dict[int, str]:
        return self._store.todo_repeat_intervals()

    def refresh_daily(self) -> None:
        self._store.refresh_daily_todos(self.daily_day())

    def daily_rule_ids(self) -> set[int]:
        return self._store.daily_todo_rule_ids()

    def stop_daily(self, todo_id: int) -> bool:
        return self._store.stop_daily_todo(todo_id)

    def apply_food_group(
        self,
        *,
        booking: str,
        legacy_marker: str,
        previous: dict[str, Any] | None,
        next_title: str | None,
        next_marker: str,
        next_due: str | None,
        project_id: int | None,
        bind: bool = False,
    ) -> bool:
        return self._store.apply_food_todo_group(
            booking=booking,
            legacy_marker=legacy_marker,
            previous=previous,
            next_title=next_title,
            next_marker=next_marker,
            next_due=next_due,
            project_id=project_id,
            bind=bind,
        )

    def add(
        self,
        *,
        title: str,
        description: str = "",
        due_at: object = None,
        remind_at: object = None,
    ) -> int:
        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("Tiêu đề không được trống.")
        normalized_due = normalize_todo_timestamp(due_at, field_name="due_at")
        normalized_reminder = normalize_todo_timestamp(
            remind_at,
            field_name="remind_at",
            require_timezone=True,
        )
        return self._store.insert_todo(
            normalized_title,
            description=description,
            due_at=normalized_due,
            remind_at=normalized_reminder,
        )

    def add_unique_description(
        self,
        *,
        title: str,
        description: str,
        due_at: object = None,
        remind_at: object = None,
    ) -> int | None:
        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("Tiêu đề không được trống.")
        normalized_due = normalize_todo_timestamp(due_at, field_name="due_at")
        return self._store.insert_todo_unique_description(
            normalized_title,
            description,
            normalized_due,
            normalize_todo_timestamp(remind_at, field_name="remind_at", require_timezone=True),
        )

    def find_description(self, description: str) -> dict[str, Any] | None:
        return self._store.find_todo_description(description)

    def reschedule_linked(self, todo_id: int, description: str, **values: Any) -> bool:
        return self._store.reschedule_linked_todo(todo_id, description, **values)

    def has_description(self, description: str) -> bool:
        return self._store.has_todo_description(description)

    def list(
        self,
        *,
        include_completed: bool = False,
        include_archived: bool = False,
        status: TodoStatus | None = None,
    ) -> list[dict[str, Any]]:
        return self._store.list_todos(
            include_completed=include_completed,
            include_archived=include_archived,
            status=status.value if status is not None else None,
        )

    def get(self, todo_id: int) -> dict[str, Any] | None:
        if type(todo_id) is not int or todo_id <= 0:
            raise ValueError("Todo ID không hợp lệ.")
        return self._store.get_todo(todo_id)

    def complete(self, todo_id: int) -> bool:
        return self._store.complete_todo(todo_id)

    def update_active_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._store.update_active_todo_if_matches(todo_id, **values)

    def complete_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._store.complete_todo_if_matches(todo_id, **values)

    def archive_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._store.archive_todo_if_matches(todo_id, **values)

    def restore_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._store.restore_todo_if_matches(todo_id, **values)

    def archive(self, todo_id: int) -> bool:
        return self._store.archive_todo(todo_id)

    def restore(self, todo_id: int) -> bool:
        return self._store.restore_archived_todo(todo_id)

    def delete_completed(self, todo_id: int) -> bool:
        return self._store.delete_completed_todo(todo_id)

    def delete(self, todo_id: int) -> bool:
        return self._store.delete_todo(todo_id)

    def set_reminder(self, todo_id: int, remind_at: object) -> str | None:
        normalized = normalize_todo_timestamp(
            remind_at,
            field_name="remind_at",
            require_timezone=True,
        )
        if normalized is None:
            raise ValueError("remind_at không được trống.")
        return normalized if self._store.set_todo_reminder(todo_id, normalized) else None

    def clear_reminder(self, todo_id: int) -> bool:
        return self._store.clear_todo_reminder(todo_id)
