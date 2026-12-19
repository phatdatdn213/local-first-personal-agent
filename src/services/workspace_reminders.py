"""One-time local approval for reminders attached to visible vault items."""

from __future__ import annotations

import re
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

from src.core.approval_presentation import (
    build_food_group_presentation,
    build_food_repeat_presentation,
    build_workspace_reminder_presentation,
    build_workspace_todo_presentation,
)
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.core.todo_request import (
    FoodRepeatRule,
    parse_food_repeat_rule,
    split_food_todo_description,
)
from src.services.todos import TodoService, TodoStatus, normalize_todo_timestamp
from src.services.workspace_vaults import (
    FOOD_BOOKING_ID,
    FOOD_GROUPS,
    FOOD_PAYMENT_LABELS,
    FOOD_POSTING_LABELS,
    FoodBooking,
    read_ai_crm_review_schedule,
    read_food_bookings,
    read_food_repeat_results,
    read_food_repeat_rules,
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
    food: FoodBooking | None = None
    repeat_rule: FoodRepeatRule | None = None
    repeat_period: str = ""
    repeat_previous: dict[str, Any] | None = None


@dataclass(frozen=True)
class _TodoPreview:
    target: _VaultTodo
    previous: dict[str, Any] | None
    created_at: float
    public: dict[str, Any]
    food_mode: str = ""
    food_project: int | None = None


def vault_todo_marker(projection_id: int) -> str:
    return f"workspace-todo:work_knowledge:{projection_id}"


class WorkspaceReminderService:
    PREFIX = "workspace-reminder-"
    TTL = 10 * 60
    MAX_PENDING = 8

    def __init__(
        self,
        todos: TodoService,
        roots: dict[str, Path | None],
        timezone: str,
        food_project: Callable[[], int | None] | None = None,
    ) -> None:
        self._todos = todos
        self._roots = dict(roots)
        self._timezone = ZoneInfo(timezone)
        self._pending: dict[str, _Preview] = {}
        self._todo_pending: dict[str, _TodoPreview] = {}
        self._rejected: dict[str, _VaultTodo] = {}
        self._lock = RLock()
        self._food_project = food_project or (lambda: None)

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
            if status in {"can_cham", "dang_cham"}:
                # The vault supplies the workday, including moves for holidays.
                # At 08:00 on a workday, show sessions scheduled to be reviewed by then.
                if due > now.date() or now.weekday() == 6 or now.hour < 8:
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
        work_root = self._roots.get("work_knowledge")
        result.update(self._food_repeat_targets(work_root))
        for booking in read_food_bookings(work_root):
            marker = self._food_marker(booking)
            result[marker] = _VaultTodo(
                self._food_title(booking),
                f"{booking.due}T23:59:00+07:00" if booking.due else None,
                marker,
                food=booking,
            )
        for projection in read_workspace_todo_projections(work_root, include_food=False):
            marker = vault_todo_marker(int(str(projection["id"])))
            result[marker] = _VaultTodo(
                str(projection["title"]),
                normalize_todo_timestamp(projection["due_at"], field_name="due_at"),
                marker,
            )
        return result

    def _food_repeat_targets(self, root: Path | None) -> dict[str, _VaultTodo]:
        if root is None:
            return {}
        stored_rules: dict[str, list[dict[str, Any]]] = {}
        for row in self._todos.food_repeat_rules():
            parsed = parse_food_repeat_rule(row["description"])
            if parsed is not None:
                stored_rules.setdefault(parsed[0], []).append(row)

        targets = {}
        for rule in read_food_repeat_rules(root):
            matches = stored_rules.get(rule.identity, [])
            if len(matches) > 1:
                continue
            previous = matches[0] if matches else None
            if previous and (
                not previous["active"]
                or (previous["title"], previous["description"]) == (rule.title, rule.description)
            ):
                continue
            key = f"food-repeat-setup:{rule.identity}"
            targets[key] = _VaultTodo(
                rule.title, None, key, repeat_rule=rule, repeat_previous=previous,
            )

        if not stored_rules:
            return targets
        occurrences: dict[str, list[dict[str, Any]]] = {}
        for todo in self._todos.list(status=TodoStatus.ALL):
            marker, _ = split_food_todo_description(todo.get("description") or "")
            parts = marker.split(":")
            if len(parts) != 3 or parts[0] != "food-repeat" or parts[1] not in stored_rules:
                continue
            occurrences.setdefault(marker, []).append(todo)
        candidates = [
            (marker, items[0])
            for marker, items in occurrences.items()
            if len(items) == 1 and not items[0]["completed"]
        ]
        candidates.sort(key=lambda pair: pair[1]["due_at"] or "", reverse=True)
        relevant = dict(candidates[:160])
        for marker, evidence in read_food_repeat_results(root, list(relevant)).items():
            todo = relevant[marker]
            targets[marker] = _VaultTodo(
                todo["title"], todo["due_at"], marker,
                completion_evidence=evidence,
                repeat_period=marker.rsplit(":", 1)[-1],
                repeat_previous=todo,
            )
        return targets

    @staticmethod
    def _food_marker(booking: FoodBooking) -> str:
        return f"food-group:{booking.booking}:{booking.group}"

    @staticmethod
    def _food_title(booking: FoodBooking) -> str:
        label = FOOD_GROUPS.get(booking.group)
        return f"{booking.title} · {label}"[:256] if label else booking.title

    @staticmethod
    def _approved_food_group(todo: dict[str, Any] | None) -> str:
        marker, _ = split_food_todo_description((todo.get("description") or "") if todo else "")
        return marker.rsplit(":", 1)[-1] if marker.startswith("food-group:") else ""

    @staticmethod
    def _food_links(
        booking: FoodBooking, todos: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        prefixes = (f"food-group:{booking.booking}:", f"food-step:{booking.booking}:")
        legacy = vault_todo_marker(booking.projection_id)
        return [
            item
            for item in todos
            if (item.get("description") or "").startswith(prefixes)
            or item.get("description") == legacy
        ]

    @classmethod
    def _food_plan(
        cls, booking: FoodBooking, linked: list[dict[str, Any]]
    ) -> tuple[str, dict[str, Any] | None, str]:
        active = [item for item in linked if item["status"] == "active"]
        if len(active) > 1:
            return "", None, "Có nhiều Todo đang mở cho booking"
        previous = active[0] if active else None
        if booking.issue:
            return "", previous, booking.issue
        if booking.status == "Hoàn tất":
            return ("complete" if previous else ""), previous, ""
        if not booking.group:
            return "", previous, "Todo đang mở nhưng hồ sơ thiếu nhóm" if previous else ""
        marker = cls._food_marker(booking)
        previous_marker, _ = split_food_todo_description(previous["description"] if previous else "")
        previous_group = cls._approved_food_group(previous)
        if booking.group == "nhan-thanh-toan" and booking.payment == "da_du":
            if previous_group == booking.group:
                return "payment_complete", previous, ""
            if previous:
                return "", previous, "Đã thu đủ tiền. Cần đối soát Todo đang mở với nhóm trong vault."
            return "", None, ""
        if previous_marker == marker:
            return "", previous, ""
        if previous_group == "nhan-thanh-toan" and booking.payment != "da_du":
            return "", previous, "Todo thanh toán còn mở và khoản thu chưa được xác nhận đủ"
        if (
            previous_group == "dang-bai"
            and booking.group == "nhan-thanh-toan"
            and booking.posting != "da_dang"
        ):
            return "", previous, "Todo đăng bài còn mở và mốc đăng chưa được xác nhận"
        matching = [
            item for item in linked
            if split_food_todo_description(item["description"])[0]
            in {marker, booking.legacy_step_marker}
        ]
        if any(item["status"] != "active" for item in matching):
            return "", previous, "Nhóm đã có Todo trong lịch sử. Cần duyệt cách mở lại."
        if previous and previous_group not in FOOD_GROUPS:
            if previous_marker and previous_marker == booking.legacy_step_marker:
                return "bind", previous, ""
            return "", previous, "Cần đối soát nhóm của Todo cũ"
        if linked and previous is None and not any(
            cls._approved_food_group(item) for item in linked
        ):
            return "", None, "Cần đối soát nhóm của Todo cũ trong lịch sử"
        if booking.status == "Đang chờ":
            return ("complete" if previous else ""), previous, ""
        return ("advance" if previous else "create"), previous, ""

    def food_progress(self, *, include_local_details: bool = False) -> list[dict[str, Any]]:
        root = self._roots.get("work_knowledge")
        if root is None:
            return []
        bookings = read_food_bookings(root)
        seen = {booking.booking for booking in bookings}
        todos = self._todos.list(status=TodoStatus.ALL)
        rows = []
        for booking in bookings:
            linked = self._food_links(booking, todos)
            mode, previous, issue = self._food_plan(booking, linked)
            if not (
                mode or previous or issue or booking.posting or booking.payment
                or (booking.group and booking.status == "Đang chờ")
            ):
                continue
            last_approved = max(
                (item for item in linked if self._approved_food_group(item)),
                key=lambda item: item["id"],
                default=None,
            )
            approved_group = self._approved_food_group(previous or last_approved)
            rows.append({
                "booking": booking.booking,
                "title": self._food_title(booking),
                "group": booking.group,
                "approved_group": approved_group,
                "approved_group_label": FOOD_GROUPS.get(approved_group, ""),
                "todo_id": previous["id"] if previous else None,
                "status": booking.status,
                "step": booking.step,
                "due": booking.due,
                "dang_bai": booking.posting or None,
                "thanh_toan": booking.payment or None,
                "posting_label": FOOD_POSTING_LABELS[booking.posting],
                "payment_label": FOOD_PAYMENT_LABELS[booking.payment],
                "issue": issue,
                **({
                    "detail": booking.detail,
                    "waiting_for": booking.waiting_for,
                    "url": booking.url,
                    "evidence": booking.evidence,
                } if include_local_details else {}),
            })
        for todo in todos:
            identity, _ = split_food_todo_description(todo.get("description") or "")
            marker = identity.split(":", 2)
            if (
                todo["status"] == "active"
                and len(marker) == 3
                and marker[0] in {"food-group", "food-step"}
                and FOOD_BOOKING_ID.fullmatch(marker[1])
                and marker[1] not in seen
            ):
                seen.add(marker[1])
                rows.append({
                    "booking": marker[1],
                    "title": marker[1],
                    "issue": "Không đọc được hồ sơ của Todo đang mở",
                })
        return rows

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
                if any(target.review_day or target.food for target in targets.values())
                else []
            )
            for marker, target in targets.items():
                if len(refreshed) >= self.MAX_PENDING:
                    break
                if marker in self._rejected:
                    continue
                food_mode = ""
                food_project = None
                if target.repeat_rule or target.repeat_period:
                    previous = target.repeat_previous
                elif target.food:
                    food_mode, previous, _ = self._food_plan(
                        target.food, self._food_links(target.food, todos)
                    )
                    if not food_mode:
                        continue
                    food_project = self._food_project()
                elif target.review_day:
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
                if (
                    existing
                    and existing[1].target == target
                    and existing[1].previous == previous
                    and (
                        existing[1].food_mode == food_mode
                        and existing[1].food_project == food_project
                    )
                ):
                    refreshed[existing[0]] = existing[1]
                    continue
                presentation = (
                    build_food_repeat_presentation(
                        title=target.title,
                        rule=target.repeat_rule,
                        period=target.repeat_period,
                        updating=bool(previous),
                    )
                    if target.repeat_rule or target.repeat_period
                    else build_food_group_presentation(
                        booking=target.food.booking,
                        previous=previous["title"] if previous else None,
                        next_title=target.title if food_mode in {"bind", "create", "advance"} else None,
                        previous_group=self._approved_food_group(previous),
                        next_group=target.food.group,
                        previous_step=target.food.previous_step,
                        next_step=target.food.step,
                        status=target.food.status,
                        posting=FOOD_POSTING_LABELS[target.food.posting],
                        payment=FOOD_PAYMENT_LABELS[target.food.payment],
                        due=target.food.due,
                        mode=food_mode,
                        project=food_project is not None,
                    )
                    if target.food
                    else build_workspace_todo_presentation(
                        title=previous["title"]
                        if target.completion_evidence and previous
                        else target.title,
                        due_at=target.due_at,
                        previous=previous,
                        review_day=target.review_day.isoformat() if target.review_day else None,
                        complete=target.completion_evidence is not None,
                    )
                ).to_public_dict()
                key = self.PREFIX + "todo-" + uuid.uuid4().hex
                public = {"id": key, "allow_always": False, "presentation": presentation}
                refreshed[key] = _TodoPreview(
                    target, previous, monotonic(), public, food_mode, food_project
                )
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
            if target.repeat_rule:
                try:
                    self._todos.save_food_repeat(target.repeat_rule, previous)
                except (sqlite3.Error, ValueError) as error:
                    raise WorkspaceReminderError("workspace_todo_changed") from error
                applied = True
            elif target.repeat_period and previous is not None:
                applied = self._todos.complete_if_matches(
                    previous["id"],
                    expected_title=previous["title"],
                    expected_description=previous["description"],
                    expected_due_at=previous["due_at"],
                    expected_archived_at=previous["archived_at"],
                )
            elif preview.food_mode:
                try:
                    applied = self._approve_food_group(preview)
                except sqlite3.Error as error:
                    raise WorkspaceReminderError("workspace_todo_changed") from error
            elif target.review_day:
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

    def _approve_food_group(self, preview: _TodoPreview) -> bool:
        target = preview.target
        booking = target.food
        assert booking is not None
        linked = self._food_links(booking, self._todos.list(status=TodoStatus.ALL))
        mode, previous, _ = self._food_plan(booking, linked)
        if mode != preview.food_mode or previous != preview.previous:
            return False
        if self._food_project() != preview.food_project:
            return False
        return self._todos.apply_food_group(
            booking=booking.booking,
            legacy_marker=vault_todo_marker(booking.projection_id),
            previous=previous,
            next_title=target.title if mode in {"bind", "create", "advance"} else None,
            next_marker=target.description,
            next_due=target.due_at,
            project_id=preview.food_project,
            bind=mode == "bind",
        )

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
