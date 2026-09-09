"""Local macOS Notification Center adapter for Morning Briefing."""

from __future__ import annotations

import asyncio
import json
import re
import stat
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from src.services.morning_briefing import MorningBriefingNotification

_TIME_RE = re.compile(r"\A(?:[01]\d|2[0-3]):[0-5]\d\Z")
_SNAPSHOT_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_FINGERPRINT_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_DAILY_SUMMARY_FIELDS = (
    "due_or_overdue",
    "projects_missing_next_action",
    "new_work_results",
    "research_needs_review",
    "pending_proposals",
)
DAILY_SECRETARY_ACTIVATION_FILE = "secretary-automation-activation.json"
_APPLESCRIPT = """on run argv
    set notificationTitle to item 1 of argv
    set notificationBody to item 2 of argv
    display notification notificationBody with title notificationTitle
end run"""


class LocalNotificationError(RuntimeError):
    """A privacy-safe failure from the local notification boundary."""


def _send_notification(
    *,
    title: str,
    body: str,
    executable: Path,
    timeout_seconds: float,
) -> None:
    if sys.platform != "darwin":
        raise LocalNotificationError("Notification Center chỉ hỗ trợ macOS.")
    command = [str(executable), "-e", _APPLESCRIPT, title, body]
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            shell=False,
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LocalNotificationError("Không thể gọi Notification Center.") from error
    if completed.returncode != 0:
        raise LocalNotificationError("Notification Center từ chối thông báo.")


def notification_body(summary: MorningBriefingNotification) -> str:
    if summary.event_count <= 0:
        return "Hôm nay không có lịch đã lưu."
    if (
        summary.upcoming_count > 0
        and summary.next_event_time
        and _TIME_RE.fullmatch(summary.next_event_time)
    ):
        return (
            f"Hôm nay có {summary.event_count} lịch. Lịch tiếp theo lúc {summary.next_event_time}."
        )
    return f"Hôm nay có {summary.event_count} lịch. Không còn lịch sắp tới."


class MacOSNotifier:
    """Send a generic local notification without shell interpolation."""

    def __init__(
        self,
        *,
        executable: Path = Path("/usr/bin/osascript"),
        timeout_seconds: float = 5.0,
    ) -> None:
        self._executable = executable
        self._timeout_seconds = timeout_seconds

    def notify(self, summary: MorningBriefingNotification) -> None:
        _send_notification(
            title="Bản tin sáng",
            body=notification_body(summary),
            executable=self._executable,
            timeout_seconds=self._timeout_seconds,
        )


class DailySecretaryMacOSNotificationSink:
    """Send only aggregate Daily Secretary counts to local Notification Center."""

    def __init__(
        self,
        *,
        executable: Path = Path("/usr/bin/osascript"),
        timeout_seconds: float = 5.0,
    ) -> None:
        self._executable = executable
        self._timeout_seconds = timeout_seconds

    async def __call__(self, summary: Mapping[str, int]) -> None:
        if set(summary) != set(_DAILY_SUMMARY_FIELDS) or any(
            not isinstance(summary[field], int)
            or isinstance(summary[field], bool)
            or not 0 <= summary[field] <= 10_000
            for field in _DAILY_SUMMARY_FIELDS
        ):
            raise LocalNotificationError("Tóm tắt Daily Secretary không hợp lệ.")
        body = (
            f"Việc đến hạn: {summary['due_or_overdue']}; "
            f"dự án thiếu bước tiếp theo: {summary['projects_missing_next_action']}; "
            f"kết quả mới: {summary['new_work_results']}; "
            f"nghiên cứu cần xem: {summary['research_needs_review']}; "
            f"đề xuất chờ duyệt: {summary['pending_proposals']}."
        )
        await asyncio.to_thread(
            _send_notification,
            title="Trợ lý hằng ngày",
            body=body,
            executable=self._executable,
            timeout_seconds=self._timeout_seconds,
        )


def _strict_object(raw: str) -> dict[str, object]:
    def pairs(values: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in values:
            if key in result:
                raise ValueError("duplicate_key")
            result[key] = value
        return result

    value = json.loads(raw, object_pairs_hook=pairs)
    if not isinstance(value, dict):
        raise ValueError("activation_not_object")
    return value


def load_daily_secretary_notification_sink(
    data_dir: Path,
) -> DailySecretaryMacOSNotificationSink | None:
    """Enable the sink only from one strict, private operator activation receipt."""

    path = data_dir / DAILY_SECRETARY_ACTIVATION_FILE
    try:
        metadata = path.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or not stat.S_ISREG(metadata.st_mode)
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_size > 4096
        ):
            return None
        document = _strict_object(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return None
    if set(document) != {
        "schema_version",
        "notification_enabled",
        "approved_backup_snapshot_id",
        "catalog_fingerprint",
    }:
        return None
    if (
        document["schema_version"] != "secretary_production_activation.v1"
        or document["notification_enabled"] is not True
        or not isinstance(document["approved_backup_snapshot_id"], str)
        or _SNAPSHOT_ID_RE.fullmatch(document["approved_backup_snapshot_id"]) is None
        or not isinstance(document["catalog_fingerprint"], str)
        or _FINGERPRINT_RE.fullmatch(document["catalog_fingerprint"]) is None
    ):
        return None
    return DailySecretaryMacOSNotificationSink()


__all__ = [
    "DAILY_SECRETARY_ACTIVATION_FILE",
    "DailySecretaryMacOSNotificationSink",
    "LocalNotificationError",
    "MacOSNotifier",
    "load_daily_secretary_notification_sink",
    "notification_body",
]
