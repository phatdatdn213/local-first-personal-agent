"""Deterministic, local-only Morning Briefing generation."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from src.memory.store import DataStore

logger = logging.getLogger(__name__)


class MorningBriefingStatus(str, Enum):
    TOO_EARLY = "too_early"
    ALREADY_CREATED = "already_created"
    DELIVERED = "delivered"
    NOTIFICATION_FAILED = "notification_failed"


@dataclass(frozen=True)
class MorningBriefingNotification:
    """Privacy-bounded notification data that never contains event content."""

    event_count: int
    upcoming_count: int
    next_event_time: str | None


class MorningBriefingNotifier(Protocol):
    def notify(self, summary: MorningBriefingNotification) -> None:
        """Deliver one local notification or raise on failure."""


@dataclass(frozen=True)
class MorningBriefingRunResult:
    status: MorningBriefingStatus
    local_date: str
    event_count: int
    briefing_id: int | None = None
    malformed_event_count: int = 0


def parse_clock_time(value: str) -> time:
    """Parse the narrow HH:MM policy format used by CLI and launchd."""

    parts = value.split(":")
    if (
        len(parts) != 2
        or any(len(part) != 2 for part in parts)
        or any(not part.isdigit() for part in parts)
    ):
        raise ValueError("Thời gian phải có định dạng HH:MM.")
    hour, minute = (int(part) for part in parts)
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("Thời gian nằm ngoài phạm vi hợp lệ.")
    return time(hour=hour, minute=minute)


def _parse_event_time(value: Any, local_timezone: ZoneInfo) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp lịch không hợp lệ.")
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=local_timezone)
    return parsed.astimezone(local_timezone)


def _day_bounds(local_date: date, local_timezone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(local_date, time.min, tzinfo=local_timezone)
    return start, start + timedelta(days=1)


def _snapshot_events(
    raw_events: list[dict[str, Any]],
    *,
    local_date: date,
    local_timezone: ZoneInfo,
    now_local: datetime,
) -> tuple[list[dict[str, Any]], int, str | None]:
    day_start, day_end = _day_bounds(local_date, local_timezone)
    snapshots_with_start: list[tuple[datetime, dict[str, Any]]] = []
    malformed_count = 0

    for event in raw_events:
        try:
            start_at = _parse_event_time(event.get("start_at"), local_timezone)
            raw_end = event.get("end_at")
            end_at = _parse_event_time(raw_end, local_timezone) if raw_end else None
        except (TypeError, ValueError):
            malformed_count += 1
            continue

        valid_end = end_at if end_at is not None and end_at > start_at else None
        overlaps_day = (
            start_at < day_end and valid_end > day_start
            if valid_end is not None
            else day_start <= start_at < day_end
        )
        if not overlaps_day:
            continue

        title = event.get("title")
        location = event.get("location")
        source = event.get("source")
        snapshot = {
            "id": event.get("id") if isinstance(event.get("id"), int) else None,
            "title": title if isinstance(title, str) and title else "Lịch không tiêu đề",
            "start_at": start_at.isoformat(),
            "end_at": valid_end.isoformat() if valid_end is not None else None,
            "location": location if isinstance(location, str) else "",
            "source": source if isinstance(source, str) else "local",
        }
        snapshots_with_start.append((start_at, snapshot))

    snapshots_with_start.sort(key=lambda item: (item[0], item[1].get("id") or 0))
    snapshots = [item[1] for item in snapshots_with_start]
    upcoming = [item for item in snapshots_with_start if item[0] >= now_local]
    first_upcoming_at = upcoming[0][0].isoformat() if upcoming else None
    return snapshots, malformed_count, first_upcoming_at


class MorningBriefingService:
    """Create at most one local briefing and notification attempt per day."""

    def __init__(
        self,
        store: DataStore,
        notifier: MorningBriefingNotifier,
        *,
        timezone_name: str = "Asia/Ho_Chi_Minh",
        not_before: time = time(hour=7),
    ) -> None:
        self._store = store
        self._notifier = notifier
        self._timezone_name = timezone_name
        self._timezone = ZoneInfo(timezone_name)
        self._not_before = not_before

    def run(self, *, now: datetime | None = None) -> MorningBriefingRunResult:
        current = now or datetime.now(self._timezone)
        if current.tzinfo is None:
            current = current.replace(tzinfo=self._timezone)
        now_local = current.astimezone(self._timezone)
        local_date = now_local.date().isoformat()

        if (now_local.hour, now_local.minute) < (
            self._not_before.hour,
            self._not_before.minute,
        ):
            return MorningBriefingRunResult(
                status=MorningBriefingStatus.TOO_EARLY,
                local_date=local_date,
                event_count=0,
            )

        snapshots, malformed_count, first_upcoming_at = _snapshot_events(
            self._store.list_calendar_events(),
            local_date=now_local.date(),
            local_timezone=self._timezone,
            now_local=now_local,
        )
        if malformed_count:
            logger.warning(
                "Morning briefing ignored %d malformed calendar event(s)",
                malformed_count,
            )

        upcoming_count = sum(
            1
            for event in snapshots
            if _parse_event_time(event["start_at"], self._timezone) >= now_local
        )
        briefing = self._store.insert_morning_briefing_if_absent(
            local_date=local_date,
            timezone_name=self._timezone_name,
            events=snapshots,
            event_count=len(snapshots),
            upcoming_count=upcoming_count,
            first_upcoming_at=first_upcoming_at,
            created_at=now_local.astimezone(timezone.utc).isoformat(),
        )
        if briefing is None:
            existing = self._store.get_morning_briefing(local_date, self._timezone_name)
            return MorningBriefingRunResult(
                status=MorningBriefingStatus.ALREADY_CREATED,
                local_date=local_date,
                event_count=int(existing["event_count"]) if existing else 0,
                briefing_id=int(existing["id"]) if existing else None,
                malformed_event_count=malformed_count,
            )

        briefing_id = int(briefing["id"])
        next_event_time = (
            _parse_event_time(first_upcoming_at, self._timezone).strftime("%H:%M")
            if first_upcoming_at
            else None
        )
        summary = MorningBriefingNotification(
            event_count=len(snapshots),
            upcoming_count=upcoming_count,
            next_event_time=next_event_time,
        )
        try:
            self._notifier.notify(summary)
        except Exception:
            logger.warning("Morning briefing local notification failed")
            self._store.mark_morning_briefing_notification(
                briefing_id,
                status="failed",
                notified_at=None,
            )
            return MorningBriefingRunResult(
                status=MorningBriefingStatus.NOTIFICATION_FAILED,
                local_date=local_date,
                event_count=len(snapshots),
                briefing_id=briefing_id,
                malformed_event_count=malformed_count,
            )

        notified_at = datetime.now(timezone.utc).isoformat()
        self._store.mark_morning_briefing_notification(
            briefing_id,
            status="delivered",
            notified_at=notified_at,
        )
        return MorningBriefingRunResult(
            status=MorningBriefingStatus.DELIVERED,
            local_date=local_date,
            event_count=len(snapshots),
            briefing_id=briefing_id,
            malformed_event_count=malformed_count,
        )
