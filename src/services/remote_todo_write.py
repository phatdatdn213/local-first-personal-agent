"""Deterministic, session-bound remote Todo lifecycle."""

from __future__ import annotations

import secrets
import sqlite3
import unicodedata
import uuid
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Any

from src.core.approval import RiskLevel
from src.core.approval_presentation import (
    build_approval_presentation,
    build_daily_todo_presentation,
)
from src.core.todo_request import (
    MAX_TODO_TITLE_CHARS,
    TODO_REPEAT_LABELS,
    TodoRepeatInterval,
    todo_description_after_edit,
)
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.services.todos import TodoService, normalize_todo_timestamp

MAX_REMOTE_TODO_DESCRIPTION_CHARS = 2_000
REMOTE_TODO_SESSION_TTL_SECONDS = 30 * 60
REMOTE_TODO_MAX_SESSIONS = 8
REMOTE_TODO_ACTIONS = frozenset(
    {"create_todo", "update_todo", "complete_todo", "archive_todo", "restore_todo"}
)
_TOOL_NAMES = {
    "create_todo": "add_todo",
    "update_todo": "update_todo",
    "complete_todo": "complete_todo",
    "archive_todo": "archive_todo",
    "restore_todo": "restore_archived_todo",
}


class RemoteTodoWriteError(ValueError):
    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class _PendingTodo:
    action_id: str
    action: str
    todo_id: int | None
    expected: dict[str, Any] | None
    title: str
    description: str
    due_at: str | None
    created_at: float
    daily: str | None = None
    repeat_interval: TodoRepeatInterval = "daily"
    repeat_on: int | None = None
    repeat_rule_id: int | None = None

    def arguments(self) -> dict[str, Any]:
        values: dict[str, Any] = {}
        if self.todo_id is not None:
            values["todo_id"] = self.todo_id
        if self.action in {"create_todo", "update_todo"}:
            values.update(title=self.title, description=self.description, due_at=self.due_at)
        return values

    def public_dict(self) -> dict[str, Any]:
        presentation = (
            build_daily_todo_presentation(
                title=self.title,
                description=self.description,
                stop=self.daily == "stop",
                interval=self.repeat_interval,
                repeat_on=self.repeat_on,
            )
            if self.daily
            else build_approval_presentation(
                _TOOL_NAMES[self.action],
                self.arguments(),
                risk=RiskLevel.LOCAL_WRITE.value,
                scope=f"todo:{self.action}",
            )
        )
        if not presentation.can_approve:
            raise RemoteTodoWriteError("remote_todo_preview_unavailable", 409)
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": presentation.to_public_dict(),
        }


@dataclass(slots=True)
class _RemoteSession:
    session_id: str
    created_at: float
    last_used_at: float
    pending: _PendingTodo | None = None


class RemoteTodoWriteService:
    ACTION_ID_PREFIX = "todo-action-"

    def __init__(
        self,
        todos: TodoService,
        *,
        backup_snapshot_id: str,
        ttl_seconds: float = REMOTE_TODO_SESSION_TTL_SECONDS,
        max_sessions: int = REMOTE_TODO_MAX_SESSIONS,
        daily_enabled: bool = False,
    ) -> None:
        if len(backup_snapshot_id) != 32 or any(
            character not in "0123456789abcdef" for character in backup_snapshot_id
        ):
            raise ValueError("remote_todo_backup_receipt_invalid")
        if ttl_seconds <= 0 or max_sessions <= 0:
            raise ValueError("remote_todo_session_bounds_invalid")
        self._todos = todos
        self._ttl_seconds = ttl_seconds
        self._max_sessions = max_sessions
        self._daily_enabled = daily_enabled
        self._sessions: dict[str, _RemoteSession] = {}
        self._consumed_receipts: dict[str, float] = {}
        self._lock = RLock()
        self._write_count = 0
        self._action_counts: dict[str, int] = {}

    @staticmethod
    def _plain_text(value: object, *, maximum: int, field: str) -> str:
        if not isinstance(value, str) or len(value) > maximum:
            raise RemoteTodoWriteError(f"remote_todo_{field}_invalid", 422)
        if any(unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} for c in value):
            raise RemoteTodoWriteError(f"remote_todo_{field}_invalid", 422)
        normalized = unicodedata.normalize("NFC", value).strip()
        if field == "title" and (
            not normalized or not any(character.isalnum() for character in normalized)
        ):
            raise RemoteTodoWriteError("remote_todo_title_invalid", 422)
        return normalized

    @staticmethod
    def _todo_id(value: object) -> int:
        if type(value) is not int or value <= 0:
            raise RemoteTodoWriteError("remote_todo_id_invalid", 422)
        return value

    def _prune(self, now: float) -> None:
        self._consumed_receipts = {
            action_id: consumed_at
            for action_id, consumed_at in self._consumed_receipts.items()
            if now - consumed_at < self._ttl_seconds
        }
        expired = [
            key
            for key, value in self._sessions.items()
            if now - value.last_used_at >= self._ttl_seconds
        ]
        for session_id in expired:
            session = self._sessions.pop(session_id)
            if session.pending is not None:
                self._consumed_receipts[session.pending.action_id] = now

    def _session(self, session_id: str, now: float) -> _RemoteSession:
        self._prune(now)
        session = self._sessions.get(session_id)
        if session is None:
            raise RemoteTodoWriteError("remote_todo_session_not_found", 404)
        session.last_used_at = now
        return session

    @staticmethod
    def _result(
        *, response: str, pending: tuple[dict[str, Any], ...] = (), finished: bool
    ) -> AgentInteractionResult:
        return AgentInteractionResult(
            response=response,
            finished=finished,
            pending_approvals=pending,
            run_id=uuid.uuid4().hex,
            trace_id=uuid.uuid4().hex,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            effective_classification=DataClassification.LOCAL_ONLY,
        )

    @classmethod
    def owns_action(cls, action_id: str) -> bool:
        return action_id.startswith(cls.ACTION_ID_PREFIX)

    def owns_session(self, session_id: str) -> bool:
        now = monotonic()
        with self._lock:
            self._prune(now)
            return session_id in self._sessions

    def stage(
        self,
        *,
        action: object = "create_todo",
        title: object = "",
        description: object = "",
        due_at: object = None,
        todo_id: object = None,
        session_id: str | None = None,
        daily: str | None = None,
        repeat_interval: TodoRepeatInterval | None = None,
        repeat_on: int | None = None,
        repeat_rule_id: int | None = None,
    ) -> tuple[str, AgentInteractionResult]:
        if not isinstance(action, str) or action not in REMOTE_TODO_ACTIONS:
            raise RemoteTodoWriteError("remote_todo_action_denied", 403)
        if repeat_interval is not None and (
            daily != "start" or repeat_interval not in TODO_REPEAT_LABELS
        ):
            raise RemoteTodoWriteError("remote_todo_daily_invalid", 422)
        if repeat_interval in {"weekly", "monthly"}:
            maximum = 7 if repeat_interval == "weekly" else 31
            if type(repeat_on) is not int or not 1 <= repeat_on <= maximum:
                raise RemoteTodoWriteError("remote_todo_repeat_day_invalid", 422)
        elif repeat_on is not None:
            raise RemoteTodoWriteError("remote_todo_repeat_day_invalid", 422)
        if repeat_rule_id is not None and (daily != "stop" or todo_id is not None):
            raise RemoteTodoWriteError("remote_todo_daily_invalid", 422)
        if daily is not None and (
            not self._daily_enabled
            or (daily, action) not in {("start", "create_todo"), ("stop", "update_todo")}
            or due_at is not None
            or (daily == "start" and todo_id is not None)
        ):
            raise RemoteTodoWriteError("remote_todo_daily_invalid", 422)
        item_id: int | None = None
        expected: dict[str, Any] | None = None
        if repeat_rule_id is not None:
            rule_id = self._todo_id(repeat_rule_id)
            expected = next(
                (rule for rule in self._todos.repeat_rules() if rule["id"] == rule_id), None
            )
            if expected is None:
                raise RemoteTodoWriteError("remote_todo_not_found", 404)
        elif action != "create_todo":
            item_id = self._todo_id(todo_id)
            expected = self._todos.get(item_id)
            if expected is None:
                raise RemoteTodoWriteError("remote_todo_not_found", 404)
            required_status = {
                "update_todo": "active",
                "complete_todo": "active",
                "archive_todo": "completed",
                "restore_todo": "archived",
            }[action]
            if daily == "stop":
                if item_id not in self._todos.daily_rule_ids():
                    raise RemoteTodoWriteError("remote_todo_not_found", 404)
            elif expected.get("status") != required_status:
                raise RemoteTodoWriteError("remote_todo_transition_denied", 409)
        if action in {"create_todo", "update_todo"} and daily != "stop":
            normalized_title = self._plain_text(title, maximum=MAX_TODO_TITLE_CHARS, field="title")
            normalized_description = self._plain_text(
                description, maximum=MAX_REMOTE_TODO_DESCRIPTION_CHARS, field="description"
            )
            try:
                normalized_due = normalize_todo_timestamp(due_at, field_name="due_at")
            except ValueError as error:
                raise RemoteTodoWriteError("remote_todo_due_at_invalid", 422) from error
        else:
            assert expected is not None
            normalized_title = str(expected["title"])
            normalized_description = str(expected.get("description") or "")
            normalized_due = expected.get("due_at")

        now = monotonic()
        with self._lock:
            self._prune(now)
            if session_id is None:
                if len(self._sessions) >= self._max_sessions:
                    raise RemoteTodoWriteError("remote_todo_session_capacity", 429)
                session_id = secrets.token_urlsafe(24)
                session = _RemoteSession(session_id, now, now)
                self._sessions[session_id] = session
            else:
                session = self._session(session_id, now)
            if session.pending is not None:
                raise RemoteTodoWriteError("remote_todo_pending_exists", 409)
            pending = _PendingTodo(
                action_id=f"{self.ACTION_ID_PREFIX}{uuid.uuid4().hex}",
                action=action,
                todo_id=item_id,
                expected=expected,
                title=normalized_title,
                description=normalized_description,
                due_at=normalized_due,
                created_at=now,
                daily=daily,
                repeat_interval=repeat_interval or "daily",
                repeat_on=repeat_on,
                repeat_rule_id=repeat_rule_id,
            )
            session.pending = pending
            public = pending.public_dict()
        return session_id, self._result(
            response="Một thay đổi Todo đang chờ kiểm tra. Dữ liệu chưa thay đổi.",
            pending=(public,),
            finished=False,
        )

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            return [session.pending.public_dict()] if session.pending is not None else []

    def approve(
        self, *, session_id: str, action_id: str, always_allow: bool
    ) -> AgentInteractionResult:
        if always_allow:
            raise RemoteTodoWriteError("remote_always_allow_denied", 403)
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteTodoWriteError("remote_todo_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteTodoWriteError("remote_todo_approval_not_found", 404)
            session.pending = None
            self._consumed_receipts[action_id] = now

        expected = pending.expected or {}
        if pending.daily is not None:
            try:
                if pending.daily == "start":
                    self._todos.start_daily(
                        pending.title,
                        pending.description,
                        pending.repeat_interval,
                        pending.repeat_on,
                    )
                elif pending.repeat_rule_id is not None:
                    if not self._todos.stop_repeat_rule(pending.repeat_rule_id):
                        raise ValueError("daily_todo_rule_changed")
                elif pending.todo_id is None or not self._todos.stop_daily(pending.todo_id):
                    raise ValueError("daily_todo_rule_changed")
            except (ValueError, sqlite3.Error) as error:
                raise RemoteTodoWriteError("remote_todo_daily_write_failed", 409) from error
            with self._lock:
                self._write_count += 1
                self._action_counts[pending.action] = self._action_counts.get(pending.action, 0) + 1
            return self._result(
                response=f"Đã bật lặp {TODO_REPEAT_LABELS[pending.repeat_interval].lower()}."
                if pending.daily == "start"
                else "Đã dừng lặp công việc.",
                finished=True,
            )
        expected_values = {
            "expected_title": expected.get("title"),
            "expected_description": expected.get("description") or "",
            "expected_due_at": expected.get("due_at"),
        }
        read_id = pending.todo_id
        try:
            if pending.action == "create_todo":
                read_id = self._todos.add(
                    title=pending.title,
                    description=pending.description,
                    due_at=pending.due_at,
                )
                ok = True
            elif pending.action == "update_todo":
                assert pending.todo_id is not None
                ok = self._todos.update_active_if_matches(
                    pending.todo_id,
                    **expected_values,
                    title=pending.title,
                    description=pending.description,
                    due_at=pending.due_at,
                )
            elif pending.action == "complete_todo":
                assert pending.todo_id is not None
                ok = self._todos.complete_if_matches(pending.todo_id, **expected_values)
            elif pending.action == "archive_todo":
                assert pending.todo_id is not None
                ok = self._todos.archive_if_matches(pending.todo_id, **expected_values)
            else:
                assert pending.todo_id is not None
                ok = self._todos.restore_if_matches(pending.todo_id, **expected_values)
        except ValueError as error:
            raise RemoteTodoWriteError("remote_todo_write_failed", 409) from error
        if not ok:
            raise RemoteTodoWriteError("remote_todo_stale_or_write_failed", 409)
        assert read_id is not None
        current = self._todos.get(read_id)
        expected_status = {"complete_todo": "completed", "archive_todo": "archived"}.get(
            pending.action, "active"
        )
        if pending.action == "restore_todo":
            expected_status = "completed" if expected.get("completed") else "active"
        expected_description = pending.description
        if pending.action == "update_todo":
            expected_description = todo_description_after_edit(
                expected_values["expected_description"], pending.description
            )
        if (
            current is None
            or current.get("status") != expected_status
            or any(
                current.get(key) != value
                for key, value in {
                    "title": pending.title,
                    "description": expected_description,
                    "due_at": pending.due_at,
                }.items()
            )
        ):
            raise RemoteTodoWriteError("remote_todo_readback_needs_review", 409)
        with self._lock:
            self._write_count += 1
            self._action_counts[pending.action] = self._action_counts.get(pending.action, 0) + 1
        message = {
            "create_todo": "Đã tạo việc cần làm.",
            "update_todo": "Đã cập nhật việc cần làm.",
            "complete_todo": "Đã hoàn thành việc cần làm.",
            "archive_todo": "Đã lưu trữ việc cần làm.",
            "restore_todo": "Đã khôi phục việc cần làm.",
        }[pending.action]
        return self._result(response=message, finished=True)

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteTodoWriteError("remote_todo_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteTodoWriteError("remote_todo_approval_not_found", 404)
            session.pending = None
            self._consumed_receipts[action_id] = now
        return self._result(response="Đã từ chối thay đổi Todo.", finished=True)

    @property
    def write_count(self) -> int:
        with self._lock:
            return self._write_count

    @property
    def action_counts(self) -> tuple[tuple[str, int], ...]:
        with self._lock:
            return tuple(sorted(self._action_counts.items()))


__all__ = [
    "MAX_REMOTE_TODO_DESCRIPTION_CHARS",
    "REMOTE_TODO_ACTIONS",
    "RemoteTodoWriteError",
    "RemoteTodoWriteService",
]
