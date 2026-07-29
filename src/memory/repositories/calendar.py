"""Calendar event persistence."""

from __future__ import annotations

from typing import Any

from src.memory.repositories.base import Repository, inserted_id, utcnow


class CalendarRepository(Repository):
    def insert(
        self,
        title: str,
        start_at: str,
        end_at: str | None = None,
        description: str = "",
        location: str = "",
        source: str = "local",
        external_id: str | None = None,
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO calendar_events
                   (title, description, start_at, end_at, location, source, external_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (title, description, start_at, end_at, location, source, external_id, utcnow()),
            )
            return inserted_id(cursor)

    def list(
        self, start_from: str | None = None, start_to: str | None = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM calendar_events WHERE 1=1"
        params: list[Any] = []
        if start_from:
            query += " AND start_at >= ?"
            params.append(start_from)
        if start_to:
            query += " AND start_at <= ?"
            params.append(start_to)
        query += " ORDER BY start_at ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def delete(self, event_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM calendar_events WHERE id = ? AND source = 'local'",
                (event_id,),
            )
            return cursor.rowcount == 1
