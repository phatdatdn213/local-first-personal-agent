"""Local macOS Notification Center adapter for Morning Briefing."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from src.services.morning_briefing import MorningBriefingNotification

_TIME_RE = re.compile(r"\A(?:[01]\d|2[0-3]):[0-5]\d\Z")
_APPLESCRIPT = """on run argv
    set notificationTitle to item 1 of argv
    set notificationBody to item 2 of argv
    display notification notificationBody with title notificationTitle
end run"""


class LocalNotificationError(RuntimeError):
    """A privacy-safe failure from the local notification boundary."""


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
        if sys.platform != "darwin":
            raise LocalNotificationError("Notification Center chỉ hỗ trợ macOS.")
        command = [
            str(self._executable),
            "-e",
            _APPLESCRIPT,
            "Bản tin sáng",
            notification_body(summary),
        ]
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                shell=False,
                timeout=self._timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise LocalNotificationError("Không thể gọi Notification Center.") from error
        if completed.returncode != 0:
            raise LocalNotificationError("Notification Center từ chối thông báo.")
