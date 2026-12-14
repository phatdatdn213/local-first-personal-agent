"""One-time local approval for reminders attached to visible vault items."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

from src.core.approval_presentation import build_workspace_reminder_presentation
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.services.todos import TodoService
from src.services.workspace_vaults import read_reminder_source


class WorkspaceReminderError(ValueError):
    def __init__(self, code: str, status_code: int = 409) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class _Preview:
    source: str
    key: str
    row: dict[str, str]
    previous: dict[str, Any] | None
    time: str
    created_at: float
    public: dict[str, Any]


class WorkspaceReminderService:
    PREFIX = "workspace-reminder-"
    TTL = 10 * 60
    MAX_PENDING = 8

    def __init__(self, todos: TodoService, roots: dict[str, Path | None], timezone: str) -> None:
        self._todos = todos
        self._roots = dict(roots)
        self._timezone = ZoneInfo(timezone)
        self._pending: dict[str, _Preview] = {}
        self._lock = RLock()

    @classmethod
    def owns_session(cls, identity: str) -> bool:
        return identity.startswith(cls.PREFIX)

    owns_action = owns_session

    @staticmethod
    def _description(source: str, row: dict[str, str]) -> str:
        return f"Nguồn Obsidian: {row['url']}\nworkspace:{source}:{row['reminder_key']}"

    def _source(self, source: str, key: str) -> dict[str, str]:
        if re.fullmatch(r"[0-9a-f]{64}", key) is None:
            raise WorkspaceReminderError("workspace_source_invalid", 422)
        row = read_reminder_source(self._roots.get(source), source, key)
        if row is None:
            raise WorkspaceReminderError("workspace_source_unavailable", 404)
        return row

    def _prune(self) -> None:
        self._pending = {
            key: item
            for key, item in self._pending.items()
            if monotonic() - item.created_at < self.TTL
        }

    def project(self, source: str, row: dict[str, str]) -> None:
        entry = self._todos.find_description(self._description(source, row))
        row["reminder_state"] = "new"
        if entry is not None:
            if entry["completed"] or entry["archived_at"]:
                row["reminder_state"] = "closed"
            elif not entry["remind_at"] or (entry["due_at"] or "")[:10] != row["date"]:
                row["reminder_state"] = "reschedule"
            else:
                row["reminder_state"] = "scheduled"
            row["remind_at"] = entry["remind_at"] or ""
        row["reminder_timezone"] = self._timezone.key

    def stage(self, source: str, key: str, day: str, time: str) -> tuple[str, dict[str, Any]]:
        if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time) is None:
            raise WorkspaceReminderError("workspace_time_invalid", 422)
        row = self._source(source, key)
        if row["date"] != day:
            raise WorkspaceReminderError("workspace_date_changed")
        remind_at = self._reminder_time(day, time)
        previous = self._todos.find_description(self._description(source, row))
        if previous and (previous["completed"] or previous["archived_at"]):
            raise WorkspaceReminderError("workspace_reminder_closed")
        if (
            previous
            and previous["remind_at"] == remind_at
            and (previous["due_at"] or "")[:10] == day
        ):
            raise WorkspaceReminderError("workspace_reminder_exists")
        identity = self.PREFIX + uuid.uuid4().hex
        presentation = build_workspace_reminder_presentation(
            title=row["title"],
            origin=row["url"],
            day=day,
            remind_at=remind_at,
            previous=previous["remind_at"] if previous else None,
            reschedule=previous is not None,
        )
        if not presentation.can_approve:
            raise WorkspaceReminderError("workspace_preview_invalid")
        public = {
            "id": identity,
            "allow_always": False,
            "presentation": presentation.to_public_dict(),
        }
        with self._lock:
            self._prune()
            if len(self._pending) >= self.MAX_PENDING:
                raise WorkspaceReminderError("workspace_preview_capacity", 429)
            self._pending[identity] = _Preview(
                source, key, row, previous, time, monotonic(), public
            )
        return identity, public

    def _reminder_time(self, day: str, time: str) -> str:
        value = datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=self._timezone)
        if value <= datetime.now(self._timezone):
            raise WorkspaceReminderError("workspace_time_past", 422)
        return value.isoformat()

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            self._prune()
            item = self._pending.get(session_id)
            return [item.public] if item else []

    def _consume(self, session_id: str, action_id: str) -> _Preview:
        with self._lock:
            self._prune()
            item = self._pending.pop(session_id, None) if session_id == action_id else None
            if item is None:
                raise WorkspaceReminderError("workspace_preview_expired")
            return item

    @staticmethod
    def _result(message: str) -> AgentInteractionResult:
        return AgentInteractionResult(
            response=message,
            finished=True,
            pending_approvals=(),
            run_id=uuid.uuid4().hex,
            trace_id=uuid.uuid4().hex,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            effective_classification=DataClassification.LOCAL_ONLY,
        )

    def approve(
        self, *, session_id: str, action_id: str, always_allow: bool = False
    ) -> AgentInteractionResult:
        if always_allow:
            raise WorkspaceReminderError("workspace_approve_once_required", 403)
        item = self._consume(session_id, action_id)
        current = self._source(item.source, item.key)
        if any(current[field] != item.row[field] for field in ("date", "title", "url")):
            raise WorkspaceReminderError("workspace_date_changed")
        day = current["date"]
        remind_at = self._reminder_time(day, item.time)
        description = self._description(item.source, current)
        if item.previous is None:
            applied = (
                self._todos.add_unique_description(
                    title=current["title"], description=description, due_at=day, remind_at=remind_at
                )
                is not None
            )
        else:
            applied = self._todos.reschedule_linked(
                item.previous["id"],
                description,
                expected_due=item.previous["due_at"],
                expected_reminder=item.previous["remind_at"],
                due_at=f"{day}T00:00:00",
                remind_at=remind_at,
            )
        if not applied:
            raise WorkspaceReminderError("workspace_reminder_changed")
        return self._result("Đã lưu lời nhắc gắn với ghi chú Obsidian trong Công việc.")

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        self._consume(session_id, action_id)
        return self._result("Đã hủy đề xuất nhắc việc.")
