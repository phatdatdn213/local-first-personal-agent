"""Morning briefing snapshot persistence."""

from __future__ import annotations

import json
from typing import Any

from src.memory.repositories.base import Repository, inserted_id

NOTIFICATION_STATUSES = frozenset({"pending", "delivered", "failed"})


def _decode_row(row: Any) -> dict[str, Any]:
    result = dict(row)
    raw_events = result.pop("events_json", "[]")
    try:
        events = json.loads(raw_events)
    except (TypeError, json.JSONDecodeError):
        events = []
    result["events"] = events if isinstance(events, list) else []
    return result


class MorningBriefingRepository(Repository):
    """Store one immutable local snapshot per date and timezone."""

    def insert_if_absent(
        self,
        *,
        local_date: str,
        timezone_name: str,
        events: list[dict[str, Any]],
        event_count: int,
        upcoming_count: int,
        first_upcoming_at: str | None,
        created_at: str,
    ) -> dict[str, Any] | None:
        payload = json.dumps(
            events,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT OR IGNORE INTO morning_briefings
                   (local_date, timezone, event_count, upcoming_count,
                    first_upcoming_at, events_json, notification_status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (
                    local_date,
                    timezone_name,
                    event_count,
                    upcoming_count,
                    first_upcoming_at,
                    payload,
                    created_at,
                ),
            )
            if cursor.rowcount != 1:
                return None
            briefing_id = inserted_id(cursor)
            row = conn.execute(
                "SELECT * FROM morning_briefings WHERE id = ?",
                (briefing_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError("Không thể đọc lại bản tin sáng vừa tạo.")
            return _decode_row(row)

    def mark_notification_result(
        self,
        briefing_id: int,
        *,
        status: str,
        notified_at: str | None,
    ) -> bool:
        if status not in NOTIFICATION_STATUSES - {"pending"}:
            raise ValueError("Trạng thái notification không hợp lệ.")
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE morning_briefings
                   SET notification_status = ?, notified_at = ?
                   WHERE id = ? AND notification_status = 'pending'""",
                (status, notified_at, briefing_id),
            )
            return cursor.rowcount > 0

    def get_by_date(
        self,
        local_date: str,
        timezone_name: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM morning_briefings
                   WHERE local_date = ? AND timezone = ?""",
                (local_date, timezone_name),
            ).fetchone()
            return _decode_row(row) if row is not None else None

    def list_recent(self, limit: int = 30) -> list[dict[str, Any]]:
        if not 1 <= limit <= 90:
            raise ValueError("Giới hạn bản tin phải nằm trong khoảng 1..90.")
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM morning_briefings
                   ORDER BY local_date DESC, id DESC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
            return [_decode_row(row) for row in rows]
