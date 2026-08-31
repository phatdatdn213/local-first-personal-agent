"""Deterministic local Morning Briefing contracts."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

from src.memory.store import DataStore
from src.services.morning_briefing import (
    MorningBriefingNotification,
    MorningBriefingService,
    MorningBriefingStatus,
    parse_clock_time,
)

LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


class RecordingNotifier:
    def __init__(self, *, fail: bool = False) -> None:
        self.summaries: list[MorningBriefingNotification] = []
        self._fail = fail
        self._lock = Lock()

    def notify(self, summary: MorningBriefingNotification) -> None:
        with self._lock:
            self.summaries.append(summary)
        if self._fail:
            raise RuntimeError("sentinel-notifier-detail")


def _store(tmp_path: Path) -> DataStore:
    store = DataStore(tmp_path)
    store.initialize()
    return store


def test_parse_clock_time_is_narrow_and_validated() -> None:
    assert parse_clock_time("07:00") == time(hour=7)
    for invalid in ("7", "7:00", "24:00", "09:60", "aa:bb", "07:00:00"):
        try:
            parse_clock_time(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected invalid clock time: {invalid}")


def test_before_cutoff_does_not_create_or_notify(tmp_path: Path) -> None:
    store = _store(tmp_path)
    notifier = RecordingNotifier()
    service = MorningBriefingService(store, notifier)

    result = service.run(now=datetime(2026, 7, 27, 6, 59, tzinfo=LOCAL_TZ))

    assert result.status == MorningBriefingStatus.TOO_EARLY
    assert store.list_morning_briefings() == []
    assert notifier.summaries == []


def test_local_day_snapshot_boundaries_privacy_and_idempotency(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.insert_calendar_event(
        "Bắt đầu đúng nửa đêm",
        "2026-07-27T00:00:00+07:00",
        description="CUSTOMER-SECRET-DESCRIPTION",
    )
    store.insert_calendar_event(
        "Lịch đã qua",
        "2026-07-27T06:00:00+07:00",
        location="Văn phòng riêng",
    )
    store.insert_calendar_event(
        "Lịch UTC sắp tới",
        "2026-07-27T02:00:00Z",
    )
    store.insert_calendar_event(
        "Đang diễn ra qua nửa đêm",
        "2026-07-26T23:00:00+07:00",
        end_at="2026-07-27T08:00:00+07:00",
    )
    store.insert_calendar_event(
        "Ngày kế tiếp phải bị loại",
        "2026-07-28T00:00:00+07:00",
    )
    store.insert_calendar_event("Timestamp hỏng", "not-a-timestamp")
    notifier = RecordingNotifier()
    service = MorningBriefingService(store, notifier)
    now = datetime(2026, 7, 27, 7, 30, tzinfo=LOCAL_TZ)

    first = service.run(now=now)
    second = service.run(now=now)

    assert first.status == MorningBriefingStatus.DELIVERED
    assert first.event_count == 4
    assert first.malformed_event_count == 1
    assert second.status == MorningBriefingStatus.ALREADY_CREATED
    assert len(notifier.summaries) == 1
    assert notifier.summaries[0] == MorningBriefingNotification(
        event_count=4,
        upcoming_count=1,
        next_event_time="09:00",
    )

    stored = store.list_morning_briefings()
    assert len(stored) == 1
    assert stored[0]["notification_status"] == "delivered"
    assert [event["title"] for event in stored[0]["events"]] == [
        "Đang diễn ra qua nửa đêm",
        "Bắt đầu đúng nửa đêm",
        "Lịch đã qua",
        "Lịch UTC sắp tới",
    ]
    serialized = str(stored[0]["events"])
    assert "CUSTOMER-SECRET-DESCRIPTION" not in serialized
    assert "Ngày kế tiếp phải bị loại" not in serialized


def test_empty_day_still_creates_a_useful_notification(tmp_path: Path) -> None:
    store = _store(tmp_path)
    notifier = RecordingNotifier()
    service = MorningBriefingService(store, notifier)

    result = service.run(now=datetime(2026, 7, 27, 7, 0, tzinfo=LOCAL_TZ))

    assert result.status == MorningBriefingStatus.DELIVERED
    assert notifier.summaries == [
        MorningBriefingNotification(
            event_count=0,
            upcoming_count=0,
            next_event_time=None,
        )
    ]


def test_notification_failure_is_recorded_and_not_replayed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    notifier = RecordingNotifier(fail=True)
    service = MorningBriefingService(store, notifier)
    now = datetime(2026, 7, 27, 9, 0, tzinfo=LOCAL_TZ)

    first = service.run(now=now)
    second = service.run(now=now)

    assert first.status == MorningBriefingStatus.NOTIFICATION_FAILED
    assert second.status == MorningBriefingStatus.ALREADY_CREATED
    assert len(notifier.summaries) == 1
    assert store.list_morning_briefings()[0]["notification_status"] == "failed"


def test_concurrent_first_active_runs_notify_once(tmp_path: Path) -> None:
    store = _store(tmp_path)
    notifier = RecordingNotifier()
    now = datetime(2026, 7, 27, 9, 0, tzinfo=LOCAL_TZ)

    def run_once() -> MorningBriefingStatus:
        return MorningBriefingService(store, notifier).run(now=now).status

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _index: run_once(), range(2)))

    assert sorted(statuses, key=lambda status: status.value) == sorted(
        [
            MorningBriefingStatus.DELIVERED,
            MorningBriefingStatus.ALREADY_CREATED,
        ],
        key=lambda status: status.value,
    )
    assert len(notifier.summaries) == 1


def test_next_local_day_gets_a_new_briefing(tmp_path: Path) -> None:
    store = _store(tmp_path)
    notifier = RecordingNotifier()
    service = MorningBriefingService(store, notifier)

    first = service.run(now=datetime(2026, 7, 27, 9, 0, tzinfo=LOCAL_TZ))
    second = service.run(now=datetime(2026, 7, 28, 9, 0, tzinfo=LOCAL_TZ))

    assert first.status == MorningBriefingStatus.DELIVERED
    assert second.status == MorningBriefingStatus.DELIVERED
    assert len(store.list_morning_briefings()) == 2
    assert len(notifier.summaries) == 2
