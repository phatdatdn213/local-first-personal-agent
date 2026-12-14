"""Calendar service — local + optional Google Calendar."""

from __future__ import annotations

import secrets
import unicodedata
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import RLock
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

from src.config.settings import Settings
from src.core.approval import RiskLevel
from src.core.approval_presentation import build_approval_presentation
from src.core.calendar_request import (
    MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
    MAX_LOCAL_CALENDAR_LOCATION_CHARS,
    MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS,
    MAX_LOCAL_CALENDAR_TITLE_CHARS,
)
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.memory.store import DataStore

MAX_CALENDAR_DAYS_AHEAD = 31
MAX_CALENDAR_EVENTS_PER_PAGE = 100
MAX_CALENDAR_OFFSET = 10_000
REMOTE_CALENDAR_SESSION_TTL_SECONDS = 30 * 60
REMOTE_CALENDAR_MAX_SESSIONS = 8


class CalendarService:
    def __init__(self, store: DataStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self._google: Any | None = None
        self._google_loaded = False

    def _get_google(self) -> Any | None:
        if not self._settings.google_calendar_enabled:
            return None
        if self._google_loaded:
            return self._google
        self._google_loaded = True
        token_path = self._settings.google_calendar_token_path
        creds_path = self._settings.google_calendar_credentials_path
        if not token_path.exists() and not creds_path.exists():
            return None
        try:
            from src.integrations.google_calendar import GoogleCalendarClient

            self._google = GoogleCalendarClient(token_path, creds_path)
        except Exception:
            self._google = None
        return self._google

    @property
    def google_configured(self) -> bool:
        return self._settings.google_calendar_enabled and (
            self._settings.google_calendar_token_path.exists()
            or self._settings.google_calendar_credentials_path.exists()
        )

    @property
    def google_available(self) -> bool:
        return self.google_configured

    def create_event(
        self,
        title: str,
        start_at: str,
        end_at: str | None = None,
        description: str = "",
        location: str = "",
        sync_google: bool = False,
    ) -> dict[str, Any]:
        google = self._get_google() if sync_google else None
        if sync_google and google is None:
            raise RuntimeError("Google Calendar không khả dụng")

        event_id = self._store.insert_calendar_event(
            title=title,
            start_at=start_at,
            end_at=end_at,
            description=description,
            location=location,
        )
        result: dict[str, Any] = {"id": event_id, "source": "local", "title": title}

        if sync_google and google:
            external_id = google.create_event(
                title=title,
                start_at=start_at,
                end_at=end_at,
                description=description,
                location=location,
            )
            result["google_event_id"] = external_id
            result["source"] = "local+google"

        return result

    def list_events(
        self,
        days_ahead: int = 7,
        *,
        include_google: bool = True,
    ) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=days_ahead)
        local = self._store.list_calendar_events(
            start_from=now.isoformat(),
            start_to=end.isoformat(),
        )

        google = self._get_google() if include_google else None
        if google:
            try:
                google_events = google.list_events(
                    time_min=now.isoformat(),
                    time_max=end.isoformat(),
                )
                seen = {e.get("external_id") for e in local if e.get("external_id")}
                for ge in google_events:
                    if ge.get("external_id") not in seen:
                        local.append(ge)
                local.sort(key=lambda e: e.get("start_at", ""))
            except Exception:
                # Google failure must not break the local calendar view.
                return local

        return local

    def list_local_page(
        self,
        *,
        days_ahead: int,
        limit: int,
        offset: int,
        additional_events: Iterable[dict[str, Any]] = (),
    ) -> list[dict[str, Any]]:
        if type(days_ahead) is not int or not 1 <= days_ahead <= MAX_CALENDAR_DAYS_AHEAD:
            raise ValueError("calendar_days_ahead_invalid")
        if type(limit) is not int or not 1 <= limit <= MAX_CALENDAR_EVENTS_PER_PAGE:
            raise ValueError("calendar_limit_invalid")
        if type(offset) is not int or not 0 <= offset <= MAX_CALENDAR_OFFSET:
            raise ValueError("calendar_offset_invalid")
        now = datetime.now(timezone.utc)
        extra = [dict(event) for event in additional_events]
        local = self._store.list_calendar_event_page(
            start_from=now.isoformat(),
            start_to=(now + timedelta(days=days_ahead)).isoformat(),
            limit=limit + offset if extra else limit,
            offset=0 if extra else offset,
        )
        if not extra:
            return local
        local.extend(extra)
        local.sort(key=lambda event: (event["start_at"], event["id"]))
        return local[offset : offset + limit]

    def delete_event(self, event_id: int) -> bool:
        """Delete a local event only; never mutate an external calendar."""
        return self._store.delete_calendar_event(event_id)

    def get_event(self, event_id: int) -> dict[str, Any] | None:
        if type(event_id) is not int or event_id <= 0:
            raise ValueError("calendar_event_id_invalid")
        return self._store.get_calendar_event(event_id)

    def update_local_if_matches(self, event_id: int, **values: Any) -> bool:
        return self._store.update_local_calendar_event_if_matches(event_id, **values)

    def delete_local_if_matches(self, event_id: int, **values: Any) -> bool:
        return self._store.delete_local_calendar_event_if_matches(event_id, **values)


class RemoteCalendarWriteError(ValueError):
    """One safe, stable failure at the remote local-Calendar boundary."""

    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class _PendingCalendarEvent:
    action_id: str
    action: str
    event_id: int | None
    expected: dict[str, Any] | None
    title: str
    start_at: str
    end_at: str | None
    description: str
    location: str
    created_at: float
    timezone_name: str = "Asia/Ho_Chi_Minh"

    def arguments(self) -> dict[str, Any]:
        values: dict[str, Any] = {
            "title": self.title,
            "start_at": datetime.fromisoformat(self.start_at)
            .astimezone(ZoneInfo(self.timezone_name))
            .isoformat(),
            "end_at": datetime.fromisoformat(self.end_at)
            .astimezone(ZoneInfo(self.timezone_name))
            .isoformat()
            if self.end_at
            else None,
            "description": self.description,
            "location": self.location,
            # These values are server-owned, never accepted from the browser.
            "source": "local",
            "sync_google": False,
        }
        if self.event_id is not None:
            values["event_id"] = self.event_id
        return values

    def public_dict(self) -> dict[str, Any]:
        presentation = build_approval_presentation(
            {
                "create_local_calendar_event": "create_calendar_event",
                "update_local_calendar_event": "update_calendar_event",
                "delete_local_calendar_event": "delete_calendar_event",
            }[self.action],
            self.arguments(),
            risk=(
                RiskLevel.DESTRUCTIVE.value
                if self.action == "delete_local_calendar_event"
                else RiskLevel.LOCAL_WRITE.value
            ),
            scope=f"calendar:local:{self.action}",
        )
        if not presentation.can_approve:
            raise RemoteCalendarWriteError("remote_calendar_preview_unavailable", 409)
        public = presentation.to_public_dict()
        public["fields"].append(
            {
                "label": "Giờ gốc (ISO)",
                "value": self.start_at + " → " + (self.end_at or ""),
                "detail": True,
            }
        )
        if self.action == "delete_local_calendar_event":
            public.update(approve_label="Xóa sự kiện này", destructive=True)
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": public,
        }


@dataclass(slots=True)
class _RemoteCalendarSession:
    session_id: str
    created_at: float
    last_used_at: float
    pending: _PendingCalendarEvent | None = None


class RemoteCalendarWriteService:
    """Own deterministic local-Calendar previews and one-time writes."""

    ACTION_ID_PREFIX = "calendar-action-"

    def __init__(
        self,
        calendar: CalendarService,
        *,
        backup_snapshot_id: str,
        ttl_seconds: float = REMOTE_CALENDAR_SESSION_TTL_SECONDS,
        max_sessions: int = REMOTE_CALENDAR_MAX_SESSIONS,
    ) -> None:
        if len(backup_snapshot_id) != 32 or any(
            character not in "0123456789abcdef" for character in backup_snapshot_id
        ):
            raise ValueError("remote_calendar_backup_receipt_invalid")
        if ttl_seconds <= 0 or max_sessions <= 0:
            raise ValueError("remote_calendar_session_bounds_invalid")
        self._calendar = calendar
        self._ttl_seconds = ttl_seconds
        self._max_sessions = max_sessions
        self._sessions: dict[str, _RemoteCalendarSession] = {}
        self._consumed_receipts: dict[str, float] = {}
        self._lock = RLock()
        self._write_count = 0
        self._action_counts: dict[str, int] = {}

    @staticmethod
    def _plain_text(value: object, *, maximum: int, field: str) -> str:
        if not isinstance(value, str) or len(value) > maximum:
            raise RemoteCalendarWriteError(f"remote_calendar_{field}_invalid", 422)
        if any(unicodedata.category(character) in {"Cc", "Cs", "Zl", "Zp"} for character in value):
            raise RemoteCalendarWriteError(f"remote_calendar_{field}_invalid", 422)
        normalized = unicodedata.normalize("NFC", value).strip()
        if field == "title" and (
            not normalized or not any(character.isalnum() for character in normalized)
        ):
            raise RemoteCalendarWriteError("remote_calendar_title_invalid", 422)
        return normalized

    @staticmethod
    def _timestamp(value: object, *, field: str, required: bool) -> str | None:
        if value is None and not required:
            return None
        if (
            not isinstance(value, str)
            or not value
            or len(value) > MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS
        ):
            raise RemoteCalendarWriteError(f"remote_calendar_{field}_invalid", 422)
        candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError as error:
            raise RemoteCalendarWriteError(f"remote_calendar_{field}_invalid", 422) from error
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise RemoteCalendarWriteError(f"remote_calendar_{field}_invalid", 422)
        return parsed.isoformat()

    def _prune(self, now: float) -> None:
        self._consumed_receipts = {
            action_id: consumed_at
            for action_id, consumed_at in self._consumed_receipts.items()
            if now - consumed_at < self._ttl_seconds
        }
        expired = [
            session_id
            for session_id, session in self._sessions.items()
            if now - session.last_used_at >= self._ttl_seconds
        ]
        for session_id in expired:
            session = self._sessions.pop(session_id)
            if session.pending is not None:
                self._consumed_receipts[session.pending.action_id] = now

    def _session(self, session_id: str, now: float) -> _RemoteCalendarSession:
        self._prune(now)
        session = self._sessions.get(session_id)
        if session is None:
            raise RemoteCalendarWriteError("remote_calendar_session_not_found", 404)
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

    def stage(
        self,
        *,
        action: object = "create_local_calendar_event",
        event_id: object = None,
        title: object = "",
        start_at: object = "",
        end_at: object = None,
        description: object = "",
        location: object = "",
        session_id: str | None = None,
    ) -> tuple[str, AgentInteractionResult]:
        if action not in {
            "create_local_calendar_event",
            "update_local_calendar_event",
            "delete_local_calendar_event",
        }:
            raise RemoteCalendarWriteError("remote_calendar_action_denied", 403)
        expected: dict[str, Any] | None = None
        normalized_event_id: int | None = None
        if action != "create_local_calendar_event":
            if type(event_id) is not int or event_id <= 0:
                raise RemoteCalendarWriteError("remote_calendar_event_id_invalid", 422)
            normalized_event_id = event_id
            expected = self._calendar.get_event(event_id)
            if expected is None:
                raise RemoteCalendarWriteError("remote_calendar_event_not_found", 404)
            if expected.get("source") != "local" or expected.get("external_id") is not None:
                raise RemoteCalendarWriteError("remote_calendar_external_mutation_denied", 403)
        if action == "delete_local_calendar_event":
            assert expected is not None
            title = expected["title"]
            start_at = expected["start_at"]
            end_at = expected.get("end_at")
            description = expected.get("description") or ""
            location = expected.get("location") or ""
        elif action == "update_local_calendar_event":
            assert expected is not None
            title = expected["title"] if title is None else title
            start_at = expected["start_at"] if start_at is None else start_at
            end_at = expected.get("end_at") if end_at is None else end_at
            description = (
                (expected.get("description") or "") if description is None else description
            )
            location = (expected.get("location") or "") if location is None else location
        else:
            title = "" if title is None else title
            start_at = "" if start_at is None else start_at
            description = "" if description is None else description
            location = "" if location is None else location
        normalized_title = self._plain_text(
            title, maximum=MAX_LOCAL_CALENDAR_TITLE_CHARS, field="title"
        )
        normalized_description = self._plain_text(
            description,
            maximum=MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
            field="description",
        )
        normalized_location = self._plain_text(
            location,
            maximum=MAX_LOCAL_CALENDAR_LOCATION_CHARS,
            field="location",
        )
        normalized_start = self._timestamp(start_at, field="start_at", required=True)
        normalized_end = self._timestamp(end_at, field="end_at", required=False)
        assert normalized_start is not None
        if normalized_end is not None and datetime.fromisoformat(
            normalized_end
        ) <= datetime.fromisoformat(normalized_start):
            raise RemoteCalendarWriteError("remote_calendar_end_before_start", 422)

        now = monotonic()
        with self._lock:
            self._prune(now)
            if session_id is None:
                if len(self._sessions) >= self._max_sessions:
                    raise RemoteCalendarWriteError("remote_calendar_session_capacity", 429)
                session_id = secrets.token_urlsafe(24)
                session = _RemoteCalendarSession(session_id, now, now)
                self._sessions[session_id] = session
            else:
                session = self._session(session_id, now)
            if session.pending is not None:
                raise RemoteCalendarWriteError("remote_calendar_pending_exists", 409)
            pending = _PendingCalendarEvent(
                action_id=f"{self.ACTION_ID_PREFIX}{uuid.uuid4().hex}",
                action=action,
                event_id=normalized_event_id,
                expected=expected,
                title=normalized_title,
                start_at=normalized_start,
                end_at=normalized_end,
                description=normalized_description,
                location=normalized_location,
                created_at=now,
                timezone_name=self._calendar._settings.scheduler_timezone,
            )
            public = pending.public_dict()
            session.pending = pending
        return session_id, self._result(
            response=(
                "Một sự kiện lịch local đang chờ bạn kiểm tra. Chưa có dữ liệu nào bị thay đổi."
            ),
            pending=(public,),
            finished=False,
        )

    def owns_session(self, session_id: str) -> bool:
        now = monotonic()
        with self._lock:
            self._prune(now)
            return session_id in self._sessions

    @classmethod
    def owns_action(cls, action_id: str) -> bool:
        return action_id.startswith(cls.ACTION_ID_PREFIX)

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            return [session.pending.public_dict()] if session.pending is not None else []

    def approve(
        self, *, session_id: str, action_id: str, always_allow: bool
    ) -> AgentInteractionResult:
        if always_allow:
            raise RemoteCalendarWriteError("remote_always_allow_denied", 403)
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteCalendarWriteError("remote_calendar_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteCalendarWriteError("remote_calendar_approval_not_found", 404)
            # Consume before persistence so uncertain results cannot reuse authority.
            session.pending = None
            self._consumed_receipts[action_id] = now
        try:
            if pending.action == "create_local_calendar_event":
                result = self._calendar.create_event(
                    title=pending.title,
                    start_at=pending.start_at,
                    end_at=pending.end_at,
                    description=pending.description,
                    location=pending.location,
                    sync_google=False,
                )
                ok = result.get("source") == "local" and "google_event_id" not in result
            elif pending.action == "update_local_calendar_event":
                assert pending.event_id is not None and pending.expected is not None
                ok = self._calendar.update_local_if_matches(
                    pending.event_id,
                    expected=pending.expected,
                    title=pending.title,
                    start_at=pending.start_at,
                    end_at=pending.end_at,
                    description=pending.description,
                    location=pending.location,
                )
            else:
                assert pending.event_id is not None and pending.expected is not None
                ok = self._calendar.delete_local_if_matches(
                    pending.event_id,
                    expected=pending.expected,
                )
        except (RuntimeError, ValueError) as error:
            raise RemoteCalendarWriteError("remote_calendar_write_failed", 409) from error
        if not ok:
            raise RemoteCalendarWriteError("remote_calendar_stale_or_write_failed", 409)
        # Confirm canonical persistence before presenting a terminal success.
        read_id = (
            int(result["id"])
            if pending.action == "create_local_calendar_event"
            else pending.event_id
        )
        assert read_id is not None
        current = self._calendar.get_event(read_id)
        if pending.action == "delete_local_calendar_event":
            verified = current is None
        else:
            verified = current is not None and all(
                current.get(key) == value
                for key, value in {
                    "title": pending.title,
                    "start_at": pending.start_at,
                    "end_at": pending.end_at,
                    "description": pending.description,
                    "location": pending.location,
                    "source": "local",
                }.items()
            )
        if not verified:
            raise RemoteCalendarWriteError("remote_calendar_readback_needs_review", 409)
        with self._lock:
            self._write_count += 1
            self._action_counts[pending.action] = self._action_counts.get(pending.action, 0) + 1
        return self._result(
            response={
                "create_local_calendar_event": "Đã tạo sự kiện trong lịch local.",
                "update_local_calendar_event": "Đã cập nhật sự kiện trong lịch local.",
                "delete_local_calendar_event": "Đã xóa sự kiện khỏi lịch local.",
            }[pending.action],
            finished=True,
        )

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteCalendarWriteError("remote_calendar_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteCalendarWriteError("remote_calendar_approval_not_found", 404)
            session.pending = None
            self._consumed_receipts[action_id] = now
        return self._result(
            response="Đã từ chối sự kiện lịch. Dữ liệu không bị thay đổi.",
            finished=True,
        )

    @property
    def write_count(self) -> int:
        with self._lock:
            return self._write_count

    @property
    def action_counts(self) -> tuple[tuple[str, int], ...]:
        with self._lock:
            return tuple(sorted(self._action_counts.items()))


__all__ = [
    "CalendarService",
    "MAX_CALENDAR_DAYS_AHEAD",
    "MAX_CALENDAR_EVENTS_PER_PAGE",
    "MAX_CALENDAR_OFFSET",
    "RemoteCalendarWriteError",
    "RemoteCalendarWriteService",
]
