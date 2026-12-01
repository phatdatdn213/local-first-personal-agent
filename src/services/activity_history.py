"""Deterministic Activity History validation and daily/weekly reviews."""

from __future__ import annotations

import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from threading import RLock
from time import monotonic
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.memory.activity_migrations import ActivitySchemaStatus, inspect_activity_schema
from src.memory.store import DataStore
from src.core.approval import RiskLevel
from src.core.approval_presentation import build_approval_presentation
from src.core.types import AgentInteractionResult, DataClassification, SessionMode, ToolCall

MAX_ACTIVITY_ROWS = 5_000
MAX_REFLECTION_CHARS = 1_000
MAX_REVIEW_ITEMS = 50
MAX_TIMEZONE_CHARS = 64
_SESSION_ID_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


class FocusEndStatus(str, Enum):
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class ReviewPeriod(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"


class RemoteActivityWriteError(ValueError):
    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class _PendingActivity:
    action_id: str
    tool_call: ToolCall
    created_at: float

    def public_dict(self) -> dict[str, Any]:
        presentation = build_approval_presentation(
            self.tool_call.name,
            self.tool_call.arguments,
            risk=RiskLevel.LOCAL_WRITE.value,
            scope=f"activity:{self.tool_call.name}",
        )
        if not presentation.can_approve:
            raise RemoteActivityWriteError("remote_activity_preview_unavailable", 409)
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": presentation.to_public_dict(),
        }


@dataclass(slots=True)
class _RemoteActivitySession:
    created_at: float
    last_used_at: float
    pending: _PendingActivity | None = None


def _timezone(value: object) -> tuple[str, ZoneInfo]:
    if not isinstance(value, str):
        raise ValueError("timezone_invalid")
    name = value.strip()
    if not name or len(name) > MAX_TIMEZONE_CHARS:
        raise ValueError("timezone_invalid")
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("timezone_invalid") from error
    return name, zone


def _date(value: object, *, field: str) -> date:
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError(f"{field}_invalid")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{field}_invalid") from error
    if parsed.isoformat() != value:
        raise ValueError(f"{field}_invalid")
    return parsed


def _aware_datetime(value: object, *, field: str) -> datetime:
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError(f"{field}_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field}_invalid") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_timezone_required")
    return parsed


def _reflection(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("reflection_invalid")
    text = value.strip()
    if len(text) > MAX_REFLECTION_CHARS:
        raise ValueError("reflection_too_long")
    if any(
        unicodedata.category(character) in {"Cc", "Cs"} and character not in {"\n", "\t"}
        for character in text
    ):
        raise ValueError("reflection_invalid")
    return text


def _positive_id(value: object, *, field: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value <= 0:
        raise ValueError(f"{field}_invalid")
    return value


def _parse_optional_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _due_local_date(value: object, zone: ZoneInfo) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.date()
    return parsed.astimezone(zone).date()


class ActivityHistoryService:
    """Own Activity writes, data coverage and deterministic review numbers."""

    def __init__(
        self,
        store: DataStore,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._now = now or (lambda: datetime.now(timezone.utc))

    def schema_status(self) -> ActivitySchemaStatus:
        return inspect_activity_schema(self._store.db_path)

    def normalize_focus_values(
        self,
        *,
        session_id: object,
        local_date: object,
        timezone_name: object,
        todo_id: object = None,
        project_id: object = None,
        started_at: object,
        ended_at: object,
        duration_seconds: object,
        end_status: object,
        reflection: object = "",
    ) -> dict[str, Any]:
        if not isinstance(session_id, str) or _SESSION_ID_RE.fullmatch(session_id) is None:
            raise ValueError("session_id_invalid")
        timezone_value, zone = _timezone(timezone_name)
        local_day = _date(local_date, field="local_date")
        started = _aware_datetime(started_at, field="started_at")
        ended = _aware_datetime(ended_at, field="ended_at")
        if ended < started:
            raise ValueError("focus_time_order_invalid")
        if ended.astimezone(zone).date() != local_day:
            raise ValueError("local_date_mismatch")
        if type(duration_seconds) is not int or not 0 <= duration_seconds <= 10_800:
            raise ValueError("duration_invalid")
        try:
            status = FocusEndStatus(end_status)
        except (TypeError, ValueError) as error:
            raise ValueError("end_status_invalid") from error
        if status is FocusEndStatus.COMPLETED and duration_seconds < 60:
            raise ValueError("completed_duration_invalid")
        if duration_seconds > int((ended - started).total_seconds()) + 1:
            raise ValueError("duration_exceeds_elapsed")

        normalized_todo_id = _positive_id(todo_id, field="todo_id")
        normalized_project_id = _positive_id(project_id, field="project_id")
        todo_title: str | None = None
        project_title: str | None = None
        if normalized_todo_id is not None:
            todo = self._store.get_todo(normalized_todo_id)
            if todo is None:
                raise ValueError("todo_not_found")
            todo_title = str(todo["title"])[:256]
        if normalized_project_id is not None:
            project = self._store.get_project(normalized_project_id)
            if project is None:
                raise ValueError("project_not_found")
            project_title = str(project["title"])[:180]
            if normalized_todo_id is not None and not any(
                item.get("id") == normalized_todo_id for item in project.get("todos", [])
            ):
                raise ValueError("todo_project_relation_required")

        return {
            "session_id": session_id,
            "local_date": local_day.isoformat(),
            "timezone": timezone_value,
            "todo_id": normalized_todo_id,
            "todo_title": todo_title,
            "project_id": normalized_project_id,
            "project_title": project_title,
            "started_at": started.astimezone(timezone.utc).isoformat(),
            "ended_at": ended.astimezone(timezone.utc).isoformat(),
            "duration_seconds": duration_seconds,
            "end_status": status.value,
            "reflection": _reflection(reflection),
        }

    def validate_new_focus(self, **values: object) -> dict[str, Any]:
        normalized = self.normalize_focus_values(**values)
        if self._store.activity_focus_exists(normalized["session_id"]):
            raise ValueError("focus_session_duplicate")
        return normalized

    def focus_is_recorded(self, session_id: str) -> bool:
        if _SESSION_ID_RE.fullmatch(session_id) is None:
            raise ValueError("focus_session_id_invalid")
        return self._store.activity_focus_exists(session_id)

    def record_focus(self, **values: object) -> bool:
        normalized = self.normalize_focus_values(**values)
        return self._store.insert_focus_session(normalized)

    def normalize_daily_target(
        self,
        *,
        local_date: object,
        timezone_name: object,
        target_sessions: object,
    ) -> dict[str, Any]:
        timezone_value, _ = _timezone(timezone_name)
        local_day = _date(local_date, field="local_date")
        if type(target_sessions) is not int or not 1 <= target_sessions <= 24:
            raise ValueError("target_sessions_invalid")
        return {
            "local_date": local_day.isoformat(),
            "timezone": timezone_value,
            "target_sessions": target_sessions,
        }

    def set_daily_target(self, **values: object) -> bool:
        normalized = self.normalize_daily_target(**values)
        return self._store.set_daily_focus_target(
            normalized["local_date"],
            normalized["timezone"],
            normalized["target_sessions"],
        )

    def prepare_clear_daily_target(
        self, *, local_date: object, timezone_name: object
    ) -> dict[str, Any]:
        day = _date(local_date, field="local_date").isoformat()
        timezone_value, _ = _timezone(timezone_name)
        current = self._store.get_daily_focus_target(day, timezone_value)
        if current is None:
            raise ValueError("daily_target_not_recorded")
        return {
            "local_date": day,
            "timezone_name": timezone_value,
            "target_sessions": current[0],
            "updated_at": current[1],
        }

    def clear_daily_target(
        self, *, local_date: object, timezone_name: object, target_sessions: object, updated_at: str
    ) -> bool:
        values = self.normalize_daily_target(
            local_date=local_date, timezone_name=timezone_name, target_sessions=target_sessions
        )
        return self._store.clear_daily_focus_target(
            values["local_date"], values["timezone"], values["target_sessions"], updated_at
        )

    def review(
        self,
        *,
        period: ReviewPeriod,
        anchor_date: object,
        timezone_name: object,
    ) -> dict[str, Any]:
        status = self.schema_status()
        if not status.ready or status.history_started_at is None:
            raise RuntimeError("activity_schema_not_ready")
        timezone_value, zone = _timezone(timezone_name)
        anchor = _date(anchor_date, field="anchor_date")
        today = self._now().astimezone(zone).date()
        if anchor > today:
            raise ValueError("anchor_date_future")
        start = (
            anchor if period is ReviewPeriod.DAILY else anchor - timedelta(days=anchor.weekday())
        )
        end = start if period is ReviewPeriod.DAILY else start + timedelta(days=6)
        effective_end = min(end, today)
        inputs = self._store.get_activity_review_inputs(
            timezone=timezone_value,
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            row_limit=MAX_ACTIVITY_ROWS,
        )
        period_end = datetime.combine(effective_end + timedelta(days=1), time.min, zone).astimezone(
            timezone.utc
        )
        completed_todos: list[dict[str, Any]] = []
        overdue: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        missing_completed_at = 0
        for todo in inputs["todos"]:
            created_at = _parse_optional_datetime(todo.get("created_at"))
            if created_at is not None and created_at.astimezone(timezone.utc) >= period_end:
                continue
            completion = _parse_optional_datetime(todo.get("completed_at"))
            is_completed = todo.get("completed") == 1
            if is_completed and completion is None:
                missing_completed_at += 1
                continue
            completion_date = completion.astimezone(zone).date() if completion is not None else None
            if completion_date is not None and start <= completion_date <= end:
                completed_todos.append(
                    {"id": todo["id"], "title": todo["title"], "completed_at": todo["completed_at"]}
                )
            incomplete_at_end = (
                completion is None or completion.astimezone(timezone.utc) >= period_end
            )
            due_date = _due_local_date(todo.get("due_at"), zone)
            if due_date is None:
                continue
            overdue_now = (
                due_date <= effective_end if effective_end < today else due_date < effective_end
            )
            if not overdue_now or not incomplete_at_end:
                continue
            item = {"id": todo["id"], "title": todo["title"], "due_at": todo["due_at"]}
            overdue.append(item)
            if due_date < start:
                deferred.append(item)

        completed_focus = [row for row in inputs["focuses"] if row["end_status"] == "completed"]
        abandoned_focus = [row for row in inputs["focuses"] if row["end_status"] == "abandoned"]
        focus_by_day: dict[str, int] = {}
        for row in completed_focus:
            focus_by_day[row["local_date"]] = focus_by_day.get(row["local_date"], 0) + 1
        targets = {row["local_date"]: row for row in inputs["targets"]}
        daily_goals: list[dict[str, Any]] = []
        cursor = start
        while cursor <= effective_end:
            key = cursor.isoformat()
            target = targets.get(key)
            completed = focus_by_day.get(key, 0)
            target_count = None if target is None else int(target["target_sessions"])
            goal_status = (
                "not_recorded"
                if target_count is None
                else "met"
                if completed >= target_count
                else "missed"
            )
            daily_goals.append(
                {
                    "local_date": key,
                    "target_sessions": target_count,
                    "completed_sessions": completed,
                    "status": goal_status,
                }
            )
            cursor += timedelta(days=1)

        missing: list[str] = []
        history_start = _aware_datetime(status.history_started_at, field="history_started_at")
        period_start = datetime.combine(start, time.min, zone).astimezone(timezone.utc)
        if period_start < history_start:
            missing.append("period_starts_before_backend_history")
        if missing_completed_at:
            missing.append("legacy_completed_todos_missing_completed_at")
        if any(item["status"] == "not_recorded" for item in daily_goals):
            missing.append("daily_target_not_recorded")
        if any(inputs[f"{name}_truncated"] for name in ("focuses", "targets", "todos", "projects")):
            missing.append("bounded_data_truncated")
        if (
            any(
                len(items) > MAX_REVIEW_ITEMS
                for items in (
                    completed_todos,
                    overdue,
                    deferred,
                    inputs["focuses"],
                    inputs["projects"],
                )
            )
            and "bounded_data_truncated" not in missing
        ):
            missing.append("bounded_data_truncated")
        missing.append("legacy_browser_focus_history_not_imported")
        missing.append("project_progress_is_current_snapshot")

        projects = [
            {
                "id": row["id"],
                "title": row["title"],
                "status": row["status"],
                "todo_completed": row["todo_completed"],
                "todo_total": row["todo_total"],
                "milestone_completed": row["milestone_completed"],
                "milestone_total": row["milestone_total"],
            }
            for row in inputs["projects"]
        ]
        return {
            "schema_version": "activity_review.v1",
            "period": period.value,
            "timezone": timezone_value,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "coverage": {
                "backend_history_started_at": status.history_started_at,
                "legacy_browser_history_imported": False,
                "complete_for_period": period_start >= history_start,
            },
            "todos": {
                "completed_count": len(completed_todos),
                "overdue_count": len(overdue),
                "deferred_count": len(deferred),
                "missing_completed_at_count": missing_completed_at,
                "completed": completed_todos[:MAX_REVIEW_ITEMS],
                "overdue": overdue[:MAX_REVIEW_ITEMS],
                "deferred": deferred[:MAX_REVIEW_ITEMS],
            },
            "focus": {
                "completed_sessions": len(completed_focus),
                "abandoned_sessions": len(abandoned_focus),
                "total_seconds": sum(int(row["duration_seconds"]) for row in inputs["focuses"]),
                "completed_seconds": sum(int(row["duration_seconds"]) for row in completed_focus),
                "sessions": [
                    {
                        "id": row["id"],
                        "local_date": row["local_date"],
                        "todo_id": row["todo_id"],
                        "todo_title": row["todo_title"],
                        "project_id": row["project_id"],
                        "project_title": row["project_title"],
                        "started_at": row["started_at"],
                        "ended_at": row["ended_at"],
                        "duration_seconds": row["duration_seconds"],
                        "end_status": row["end_status"],
                        "reflection": row["reflection"],
                    }
                    for row in inputs["focuses"][:MAX_REVIEW_ITEMS]
                ],
            },
            "projects": projects[:MAX_REVIEW_ITEMS],
            "daily_goals": daily_goals,
            "missing_data": missing,
            "narrative": None,
        }


class RemoteActivityWriteService:
    """Exact Activity previews without Agent, model, scheduler or network."""

    ACTION_ID_PREFIX = "activity-action-"

    def __init__(
        self,
        activity: ActivityHistoryService,
        *,
        backup_snapshot_id: str,
        ttl_seconds: float = 30 * 60,
        max_sessions: int = 8,
    ) -> None:
        if len(backup_snapshot_id) != 32 or any(
            character not in "0123456789abcdef" for character in backup_snapshot_id
        ):
            raise ValueError("remote_activity_backup_receipt_invalid")
        if ttl_seconds <= 0 or max_sessions <= 0:
            raise ValueError("remote_activity_session_bounds_invalid")
        self._activity = activity
        self._ttl_seconds = ttl_seconds
        self._max_sessions = max_sessions
        self._sessions: dict[str, _RemoteActivitySession] = {}
        self._consumed: dict[str, float] = {}
        self._lock = RLock()
        self._write_count = 0
        self._action_counts: dict[str, int] = {}

    def _prune(self, now: float) -> None:
        self._consumed = {
            key: value for key, value in self._consumed.items() if now - value < self._ttl_seconds
        }
        expired = [
            key
            for key, value in self._sessions.items()
            if now - value.last_used_at >= self._ttl_seconds
        ]
        for session_id in expired:
            session = self._sessions.pop(session_id)
            if session.pending is not None:
                self._consumed[session.pending.action_id] = now

    def _session(self, session_id: str, now: float) -> _RemoteActivitySession:
        self._prune(now)
        session = self._sessions.get(session_id)
        if session is None:
            raise RemoteActivityWriteError("remote_activity_session_not_found", 404)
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
        self, tool_call: ToolCall, *, session_id: str | None = None
    ) -> tuple[str, AgentInteractionResult]:
        if tool_call.name not in {
            "record_focus_session",
            "set_daily_focus_target",
            "clear_daily_focus_target",
        }:
            raise RemoteActivityWriteError("remote_activity_action_denied", 403)
        if tool_call.name == "record_focus_session":
            values = self._activity.validate_new_focus(
                session_id=tool_call.arguments.get("session_id"),
                local_date=tool_call.arguments.get("local_date"),
                timezone_name=tool_call.arguments.get("timezone_name"),
                todo_id=tool_call.arguments.get("todo_id"),
                project_id=tool_call.arguments.get("project_id"),
                started_at=tool_call.arguments.get("started_at"),
                ended_at=tool_call.arguments.get("ended_at"),
                duration_seconds=tool_call.arguments.get("duration_seconds"),
                end_status=tool_call.arguments.get("end_status"),
                reflection=tool_call.arguments.get("reflection", ""),
            )
            arguments = {
                "session_id": values["session_id"],
                "local_date": values["local_date"],
                "timezone_name": values["timezone"],
                "todo_id": values["todo_id"],
                "project_id": values["project_id"],
                "started_at": values["started_at"],
                "ended_at": values["ended_at"],
                "duration_seconds": values["duration_seconds"],
                "end_status": values["end_status"],
                "reflection": values["reflection"],
            }
        elif tool_call.name == "clear_daily_focus_target":
            arguments = self._activity.prepare_clear_daily_target(
                local_date=tool_call.arguments.get("local_date"),
                timezone_name=tool_call.arguments.get("timezone_name"),
            )
            if arguments != tool_call.arguments:
                raise ValueError("daily_target_changed")
        else:
            values = self._activity.normalize_daily_target(
                local_date=tool_call.arguments.get("local_date"),
                timezone_name=tool_call.arguments.get("timezone_name"),
                target_sessions=tool_call.arguments.get("target_sessions"),
            )
            arguments = {
                "local_date": values["local_date"],
                "timezone_name": values["timezone"],
                "target_sessions": values["target_sessions"],
            }
        canonical = ToolCall(id=tool_call.id, name=tool_call.name, arguments=arguments)
        now = monotonic()
        with self._lock:
            self._prune(now)
            if session_id is None:
                if len(self._sessions) >= self._max_sessions:
                    raise RemoteActivityWriteError("remote_activity_session_capacity", 429)
                session_id = secrets.token_urlsafe(24)
                session = _RemoteActivitySession(now, now)
                self._sessions[session_id] = session
            else:
                session = self._session(session_id, now)
            if session.pending is not None:
                raise RemoteActivityWriteError("remote_activity_pending_exists", 409)
            pending = _PendingActivity(
                action_id=f"{self.ACTION_ID_PREFIX}{uuid.uuid4().hex}",
                tool_call=canonical,
                created_at=now,
            )
            session.pending = pending
            public = pending.public_dict()
        return session_id, self._result(
            response="Một thay đổi Activity đang chờ kiểm tra. Dữ liệu chưa thay đổi.",
            pending=(public,),
            finished=False,
        )

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            return [session.pending.public_dict()] if session.pending else []

    def approve(
        self, *, session_id: str, action_id: str, always_allow: bool
    ) -> AgentInteractionResult:
        if always_allow:
            raise RemoteActivityWriteError("remote_always_allow_denied", 403)
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed:
                raise RemoteActivityWriteError("remote_activity_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteActivityWriteError("remote_activity_approval_not_found", 404)
            session.pending = None
            self._consumed[action_id] = now
        arguments = pending.tool_call.arguments
        try:
            if pending.tool_call.name == "record_focus_session":
                ok = self._activity.record_focus(
                    session_id=arguments["session_id"],
                    local_date=arguments["local_date"],
                    timezone_name=arguments["timezone_name"],
                    todo_id=arguments.get("todo_id"),
                    project_id=arguments.get("project_id"),
                    started_at=arguments["started_at"],
                    ended_at=arguments["ended_at"],
                    duration_seconds=arguments["duration_seconds"],
                    end_status=arguments["end_status"],
                    reflection=arguments.get("reflection", ""),
                )
            elif pending.tool_call.name == "clear_daily_focus_target":
                ok = self._activity.clear_daily_target(**arguments)
            else:
                ok = self._activity.set_daily_target(
                    local_date=arguments["local_date"],
                    timezone_name=arguments["timezone_name"],
                    target_sessions=arguments["target_sessions"],
                )
        except (RuntimeError, ValueError) as error:
            raise RemoteActivityWriteError("remote_activity_write_failed", 409) from error
        if not ok:
            raise RemoteActivityWriteError("remote_activity_stale_or_duplicate", 409)
        with self._lock:
            self._write_count += 1
            name = pending.tool_call.name
            self._action_counts[name] = self._action_counts.get(name, 0) + 1
        return self._result(response="Đã áp dụng đúng một thay đổi Activity.", finished=True)

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed:
                raise RemoteActivityWriteError("remote_activity_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteActivityWriteError("remote_activity_approval_not_found", 404)
            session.pending = None
            self._consumed[action_id] = now
        return self._result(response="Đã từ chối thay đổi Activity.", finished=True)

    @property
    def write_count(self) -> int:
        with self._lock:
            return self._write_count

    @property
    def action_counts(self) -> tuple[tuple[str, int], ...]:
        with self._lock:
            return tuple(sorted(self._action_counts.items()))


__all__ = [
    "RemoteActivityWriteError",
    "RemoteActivityWriteService",
    "ActivityHistoryService",
    "FocusEndStatus",
    "MAX_ACTIVITY_ROWS",
    "MAX_REFLECTION_CHARS",
    "MAX_REVIEW_ITEMS",
    "ReviewPeriod",
]
