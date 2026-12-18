"""One-time local approval for reminders attached to visible vault items."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

from src.core.approval_presentation import (
    build_workspace_reminder_presentation,
    build_workspace_todo_presentation,
)
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.services.todos import TodoService, TodoStatus, normalize_todo_timestamp
from src.services.workspace_vaults import (
    read_ai_crm_review_schedule,
    read_reminder_source,
    read_workspace_todo_projections,
)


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


@dataclass(frozen=True)
class _VaultTodo:
    title: str
    due_at: str | None
    description: str
    review_day: date | None = None
    completion_evidence: str | None = None


@dataclass(frozen=True)
class _TodoPreview:
    target: _VaultTodo
    previous: dict[str, Any] | None
    created_at: float
    public: dict[str, Any]


def vault_todo_marker(projection_id: int) -> str:
    return f"workspace-todo:work_knowledge:{projection_id}"


class WorkspaceReminderService:
    PREFIX = "workspace-reminder-"
    TTL = 10 * 60
    MAX_PENDING = 8

    def __init__(self, todos: TodoService, roots: dict[str, Path | None], timezone: str) -> None:
        self._todos = todos
        self._roots = dict(roots)
        self._timezone = ZoneInfo(timezone)
        self._pending: dict[str, _Preview] = {}
        self._todo_pending: dict[str, _TodoPreview] = {}
        self._rejected: dict[str, _VaultTodo] = {}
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
            self._prune_todos()
            todo = self._todo_pending.get(session_id)
            if todo is not None:
                return [todo.public]
            item = self._pending.get(session_id)
            return [item.public] if item else []

    def _prune_todos(self) -> None:
        now = monotonic()
        self._todo_pending = {
            key: preview
            for key, preview in self._todo_pending.items()
            if now - preview.created_at < self.TTL
        }

    def _vault_todos(self) -> dict[str, _VaultTodo]:
        result = {}
        now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
        for day, due, status, evidence in read_ai_crm_review_schedule(
            self._roots.get("personal_os")
        ):
            if day >= now.date():
                continue
            if status == "can_cham":
                if due > now.date() or (due == now.date() and now.hour < 8):
                    continue
            elif status != "da_cham" or evidence is None:
                continue
            marker = f"ai-crm-review-{day}"
            result[marker] = _VaultTodo(
                f"Chấm phiên bot AI CRM ngày {day:%d/%m/%Y}",
                f"{due}T23:59:00+07:00",
                marker,
                review_day=day,
                completion_evidence=evidence,
            )
        for row in read_workspace_todo_projections(self._roots.get("work_knowledge")):
            marker = vault_todo_marker(int(str(row["id"])))
            result[marker] = _VaultTodo(
                str(row["title"]),
                normalize_todo_timestamp(row["due_at"], field_name="due_at"),
                marker,
            )
        return result

    @staticmethod
    def _review_matches(target: _VaultTodo, todos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        day = target.review_day
        if day is None:
            return []
        short_title = f"Chấm phiên bot AI CRM ngày {day:%d/%m}"
        matches = []
        for item in todos:
            description = item.get("description") or ""
            if description == target.description or item["title"] == target.title:
                matches.append(item)
            elif item["title"] == short_title:
                if f"{day:%d/%m/%Y}" in description:
                    matches.append(item)
                    continue
                try:
                    due = date.fromisoformat((item.get("due_at") or "")[:10])
                except ValueError:
                    continue
                if 0 <= (due - day).days <= 31:
                    matches.append(item)
        return matches

    def todo_proposals(self) -> list[dict[str, Any]]:
        """Refresh bounded, in-memory previews from the connected vaults."""
        with self._lock:
            self._prune_todos()
            targets = self._vault_todos()
            self._rejected = {
                key: value for key, value in self._rejected.items() if targets.get(key) == value
            }
            pending = {
                preview.target.description: (key, preview)
                for key, preview in self._todo_pending.items()
            }
            refreshed: dict[str, _TodoPreview] = {}
            todos = (
                self._todos.list(status=TodoStatus.ALL)
                if any(target.review_day for target in targets.values())
                else []
            )
            for marker, target in targets.items():
                if len(refreshed) >= self.MAX_PENDING:
                    break
                if marker in self._rejected:
                    continue
                if target.review_day:
                    matches = self._review_matches(target, todos)
                    if target.completion_evidence:
                        if len(matches) != 1 or matches[0]["status"] != "active":
                            continue
                    elif matches:
                        continue
                    previous = matches[0] if matches else None
                else:
                    linked = self._todos.find_description(marker)
                    previous = self._todos.get(linked["id"]) if linked is not None else None
                    if linked is not None and (
                        previous is None or previous["description"] != marker
                    ):
                        continue
                    if previous is not None and (
                        previous["completed"]
                        or previous["archived_at"]
                        or (previous["title"], previous["due_at"]) == (target.title, target.due_at)
                    ):
                        continue
                existing = pending.get(marker)
                if existing and existing[1].target == target and existing[1].previous == previous:
                    refreshed[existing[0]] = existing[1]
                    continue
                presentation = build_workspace_todo_presentation(
                    title=previous["title"]
                    if target.completion_evidence and previous
                    else target.title,
                    due_at=target.due_at,
                    previous=previous,
                    review_day=target.review_day.isoformat() if target.review_day else None,
                    complete=target.completion_evidence is not None,
                ).to_public_dict()
                key = self.PREFIX + "todo-" + uuid.uuid4().hex
                public = {"id": key, "allow_always": False, "presentation": presentation}
                refreshed[key] = _TodoPreview(target, previous, monotonic(), public)
            self._todo_pending = refreshed
            return [
                {"session_id": key, "pending_approval": preview.public}
                for key, preview in refreshed.items()
            ]

    def _decide_todo(self, session_id: str, action_id: str, *, approve: bool) -> None:
        with self._lock:
            self._prune_todos()
            preview = self._todo_pending.pop(session_id, None) if session_id == action_id else None
            if preview is None:
                raise WorkspaceReminderError("workspace_preview_expired")
            target = preview.target
            if self._vault_todos().get(target.description) != target:
                raise WorkspaceReminderError("workspace_todo_source_changed")
            if not approve:
                self._rejected[target.description] = target
                return
            previous = preview.previous
            if target.review_day:
                matches = self._review_matches(target, self._todos.list(status=TodoStatus.ALL))
                if target.completion_evidence:
                    if previous is None or matches != [previous]:
                        raise WorkspaceReminderError("workspace_todo_changed")
                    applied = self._todos.complete_if_matches(
                        previous["id"],
                        expected_title=previous["title"],
                        expected_description=previous["description"],
                        expected_due_at=previous["due_at"],
                    )
                else:
                    applied = (
                        not matches
                        and self._todos.add_unique_description(
                            title=target.title, description=target.description, due_at=target.due_at
                        )
                        is not None
                    )
            elif previous is None:
                applied = (
                    self._todos.add_unique_description(
                        title=target.title, description=target.description, due_at=target.due_at
                    )
                    is not None
                )
            else:
                applied = self._todos.update_active_if_matches(
                    previous["id"],
                    expected_title=previous["title"],
                    expected_description=target.description,
                    expected_due_at=previous["due_at"],
                    title=target.title,
                    description=target.description,
                    due_at=target.due_at,
                )
            if not applied:
                raise WorkspaceReminderError("workspace_todo_changed")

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
        if action_id.startswith(self.PREFIX + "todo-"):
            self._decide_todo(session_id, action_id, approve=True)
            return self._result("Đã áp dụng thay đổi Công việc từ vault.")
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
        if action_id.startswith(self.PREFIX + "todo-"):
            self._decide_todo(session_id, action_id, approve=False)
            return self._result("Đã từ chối đề xuất từ vault.")
        self._consume(session_id, action_id)
        return self._result("Đã hủy đề xuất nhắc việc.")
