"""Note metadata persistence."""

from __future__ import annotations

import json
from typing import Any

from src.memory.repositories.base import Repository, inserted_id, utcnow


class NoteRepository(Repository):
    def insert(self, title: str, slug: str, file_path: str, tags: list[str] | None = None) -> int:
        now = utcnow()
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO notes (title, slug, file_path, tags, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (title, slug, file_path, json.dumps(tags or []), now, now),
            )
            return inserted_id(cursor)

    def update_meta(self, note_id: int, title: str, tags: list[str] | None = None) -> bool:
        with self._connect() as conn:
            if tags is not None:
                cursor = conn.execute(
                    "UPDATE notes SET title = ?, tags = ?, updated_at = ? WHERE id = ?",
                    (title, json.dumps(tags), utcnow(), note_id),
                )
            else:
                cursor = conn.execute(
                    "UPDATE notes SET title = ?, updated_at = ? WHERE id = ?",
                    (title, utcnow(), note_id),
                )
            return cursor.rowcount > 0

    def get_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM notes WHERE slug = ?", (slug,)).fetchone()
            return dict(row) if row else None

    def get_by_id(self, note_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            return dict(row) if row else None

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM notes ORDER BY updated_at DESC").fetchall()
            return [dict(row) for row in rows]

    def list_page(self, *, limit: int, offset: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notes ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            return [dict(row) for row in rows]

    def search(self, query: str) -> list[dict[str, Any]]:
        pattern = f"%{query}%"
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notes WHERE title LIKE ? OR tags LIKE ? ORDER BY updated_at DESC",
                (pattern, pattern),
            ).fetchall()
            return [dict(row) for row in rows]

    def delete(self, note_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            return cursor.rowcount == 1
