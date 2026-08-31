"""Calendar event persistence."""

from __future__ import annotations

import builtins
from typing import Any

from src.memory.repositories.base import Repository, inserted_id, utcnow


class CalendarRepository(Repository):
    def get(self, event_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM calendar_events WHERE id = ?",
                (event_id,),
            ).fetchone()
            return dict(row) if row is not None else None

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
    ) -> builtins.list[dict[str, Any]]:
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

    def list_page(
        self,
        *,
        start_from: str,
        start_to: str,
        limit: int,
        offset: int,
    ) -> builtins.list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM calendar_events
                   WHERE start_at >= ? AND start_at <= ?
                   ORDER BY start_at ASC, id ASC
                   LIMIT ? OFFSET ?""",
                (start_from, start_to, limit, offset),
            ).fetchall()
            return [dict(row) for row in rows]

    def delete(self, event_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM calendar_events WHERE id = ? AND source = 'local'",
                (event_id,),
            )
            return cursor.rowcount == 1

    def update_local_if_matches(
        self,
        event_id: int,
        *,
        expected: dict[str, Any],
        title: str,
        start_at: str,
        end_at: str | None,
        description: str,
        location: str,
    ) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE calendar_events
                   SET title = ?, start_at = ?, end_at = ?, description = ?, location = ?
                   WHERE id = ? AND source = 'local' AND external_id IS NULL
                     AND title = ? AND start_at = ? AND end_at IS ?
                     AND description = ? AND location = ?""",
                (
                    title,
                    start_at,
                    end_at,
                    description,
                    location,
                    event_id,
                    expected["title"],
                    expected["start_at"],
                    expected.get("end_at"),
                    expected.get("description") or "",
                    expected.get("location") or "",
                ),
            )
            return cursor.rowcount == 1

    def delete_local_if_matches(self, event_id: int, *, expected: dict[str, Any]) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """DELETE FROM calendar_events
                   WHERE id = ? AND source = 'local' AND external_id IS NULL
                     AND title = ? AND start_at = ? AND end_at IS ?
                     AND description = ? AND location = ?""",
                (
                    event_id,
                    expected["title"],
                    expected["start_at"],
                    expected.get("end_at"),
                    expected.get("description") or "",
                    expected.get("location") or "",
                ),
            )
            return cursor.rowcount == 1
