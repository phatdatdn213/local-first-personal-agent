"""Privacy and failure boundaries for macOS local notifications."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.integrations import macos_notification as notification_module
from src.integrations.macos_notification import (
    DAILY_SECRETARY_ACTIVATION_FILE,
    DailySecretaryMacOSNotificationSink,
    LocalNotificationError,
    MacOSNotifier,
    load_daily_secretary_notification_sink,
    notification_body,
)
from src.services.morning_briefing import MorningBriefingNotification


def test_notification_body_contains_only_aggregate_schedule_information() -> None:
    assert (
        notification_body(
            MorningBriefingNotification(
                event_count=3,
                upcoming_count=2,
                next_event_time="09:30",
            )
        )
        == "Hôm nay có 3 lịch. Lịch tiếp theo lúc 09:30."
    )
    assert (
        notification_body(
            MorningBriefingNotification(
                event_count=0,
                upcoming_count=0,
                next_event_time=None,
            )
        )
        == "Hôm nay không có lịch đã lưu."
    )
    assert "25:99" not in notification_body(
        MorningBriefingNotification(
            event_count=1,
            upcoming_count=1,
            next_event_time="25:99",
        )
    )


def test_macos_notifier_uses_static_script_and_separate_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(command: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(notification_module.sys, "platform", "darwin")
    monkeypatch.setattr(notification_module.subprocess, "run", fake_run)
    notifier = MacOSNotifier(executable=Path("/usr/bin/osascript"))

    notifier.notify(
        MorningBriefingNotification(
            event_count=2,
            upcoming_count=1,
            next_event_time="10:00",
        )
    )

    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command[:2] == ["/usr/bin/osascript", "-e"]
    assert command[-2] == "Bản tin sáng"
    assert command[-1] == "Hôm nay có 2 lịch. Lịch tiếp theo lúc 10:00."
    assert kwargs["shell"] is False
    assert kwargs["capture_output"] is True
    assert "CUSTOMER-SECRET" not in " ".join(command)


@pytest.mark.parametrize("failure", ["timeout", "nonzero", "missing"])
def test_macos_notifier_fails_closed_without_exposing_command_output(
    failure: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(*_args: object, **_kwargs: object) -> SimpleNamespace:
        if failure == "timeout":
            raise subprocess.TimeoutExpired("osascript", timeout=5)
        if failure == "missing":
            raise FileNotFoundError
        return SimpleNamespace(returncode=1, stderr=b"CUSTOMER-SECRET")

    monkeypatch.setattr(notification_module.sys, "platform", "darwin")
    monkeypatch.setattr(notification_module.subprocess, "run", fake_run)

    with pytest.raises(LocalNotificationError) as captured:
        MacOSNotifier().notify(
            MorningBriefingNotification(
                event_count=1,
                upcoming_count=0,
                next_event_time=None,
            )
        )

    assert "CUSTOMER-SECRET" not in str(captured.value)


def test_non_macos_platform_never_starts_a_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(notification_module.sys, "platform", "linux")

    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("must not start osascript outside macOS")

    monkeypatch.setattr(notification_module.subprocess, "run", forbidden)
    with pytest.raises(LocalNotificationError, match="macOS"):
        MacOSNotifier().notify(
            MorningBriefingNotification(
                event_count=0,
                upcoming_count=0,
                next_event_time=None,
            )
        )


@pytest.mark.asyncio
async def test_daily_secretary_sink_sends_only_bounded_aggregate_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: object) -> SimpleNamespace:
        calls.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(notification_module.sys, "platform", "darwin")
    monkeypatch.setattr(notification_module.subprocess, "run", fake_run)
    sink = DailySecretaryMacOSNotificationSink()
    await sink(
        {
            "due_or_overdue": 1,
            "projects_missing_next_action": 2,
            "new_work_results": 3,
            "research_needs_review": 4,
            "pending_proposals": 5,
        }
    )

    assert len(calls) == 1
    assert calls[0][-2] == "Trợ lý hằng ngày"
    assert calls[0][-1] == (
        "Việc đến hạn: 1; dự án thiếu bước tiếp theo: 2; kết quả mới: 3; "
        "nghiên cứu cần xem: 4; đề xuất chờ duyệt: 5."
    )


def test_activation_receipt_enables_sink_only_when_strict_and_private(tmp_path: Path) -> None:
    path = tmp_path / DAILY_SECRETARY_ACTIVATION_FILE
    path.write_text(
        '{"schema_version":"secretary_production_activation.v1",'
        '"notification_enabled":true,'
        '"approved_backup_snapshot_id":"' + "a" * 32 + '",'
        '"catalog_fingerprint":"' + "b" * 64 + '"}',
        encoding="utf-8",
    )
    path.chmod(0o600)

    assert isinstance(
        load_daily_secretary_notification_sink(tmp_path),
        DailySecretaryMacOSNotificationSink,
    )
    path.chmod(0o644)
    assert load_daily_secretary_notification_sink(tmp_path) is None


def test_activation_receipt_fails_closed_on_unknown_or_duplicate_fields(tmp_path: Path) -> None:
    path = tmp_path / DAILY_SECRETARY_ACTIVATION_FILE
    path.write_text(
        '{"schema_version":"secretary_production_activation.v1",'
        '"notification_enabled":true,"notification_enabled":true,'
        '"approved_backup_snapshot_id":"' + "a" * 32 + '",'
        '"catalog_fingerprint":"' + "b" * 64 + '"}',
        encoding="utf-8",
    )
    path.chmod(0o600)
    assert load_daily_secretary_notification_sink(tmp_path) is None
