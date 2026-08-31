"""Persistence for the bounded local Inbox lifecycle."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from src.memory.inbox_migrations import INBOX_SCHEMA_COMPONENT, INBOX_SCHEMA_VERSION
from src.memory.repositories.base import Repository, inserted_id, utcnow


class InboxSchemaUnavailableError(RuntimeError):
    """Raised when the explicit Inbox migration has not been applied."""


class InboxRepository(Repository):
    @staticmethod
    def _require_schema(connection: sqlite3.Connection) -> None:
        try:
            row = connection.execute(
                "SELECT version FROM schema_migrations WHERE component = ?",
                (INBOX_SCHEMA_COMPONENT,),
            ).fetchone()
        except sqlite3.Error as error:
            raise InboxSchemaUnavailableError("inbox_schema_not_ready") from error
        if row is None or row[0] != INBOX_SCHEMA_VERSION:
            raise InboxSchemaUnavailableError("inbox_schema_not_ready")
        connection.execute("PRAGMA foreign_keys = ON")

    def list(self, *, state: str | None, limit: int, offset: int) -> dict[str, Any]:
        where = "WHERE i.state IN ('new', 'reviewed')" if state is None else "WHERE i.state = ?"
        parameters: tuple[object, ...] = () if state is None else (state,)
        with self._connect() as connection:
            self._require_schema(connection)
            rows = connection.execute(
                f"""SELECT i.*, c.conversion_type, c.target_id
                    FROM inbox_items AS i
                    LEFT JOIN inbox_conversions AS c ON c.inbox_item_id = i.id
                    {where}
                    ORDER BY i.updated_at DESC, i.id DESC
                    LIMIT ? OFFSET ?""",
                (*parameters, limit + 1, offset),
            ).fetchall()
        return {"items": [dict(row) for row in rows[:limit]], "has_more": len(rows) > limit}

    def get(self, item_id: int) -> dict[str, Any] | None:
        with self._connect() as connection:
            self._require_schema(connection)
            row = connection.execute(
                """SELECT i.*, c.conversion_type, c.target_id
                   FROM inbox_items AS i
                   LEFT JOIN inbox_conversions AS c ON c.inbox_item_id = i.id
                   WHERE i.id = ?""",
                (item_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def capture(self, *, input_type: str, content: str) -> int:
        now = utcnow()
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                """INSERT INTO inbox_items
                   (input_type, content, state, created_at, updated_at,
                    reviewed_at, converted_at, archived_at)
                   VALUES (?, ?, 'new', ?, ?, NULL, NULL, NULL)""",
                (input_type, content, now, now),
            )
            return inserted_id(cursor)

    def transition(self, item_id: int, *, content: str, source: str, target: str) -> bool:
        now = utcnow()
        timestamp_column = "reviewed_at" if target == "reviewed" else "archived_at"
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                f"""UPDATE inbox_items
                    SET state = ?, updated_at = ?, {timestamp_column} = ?
                    WHERE id = ? AND content = ? AND state = ?""",
                (target, now, now, item_id, content, source),
            )
            return cursor.rowcount == 1

    def convert_to_todo(
        self,
        item_id: int,
        *,
        content: str,
        title: str,
        description: str,
        due_at: str | None,
    ) -> int | None:
        with self._connect() as connection:
            self._require_schema(connection)
            row = connection.execute(
                "SELECT 1 FROM inbox_items WHERE id = ? AND content = ? AND state = 'reviewed'",
                (item_id, content),
            ).fetchone()
            if row is None:
                return None
            now = utcnow()
            cursor = connection.execute(
                "INSERT INTO todos (title, description, due_at, created_at) VALUES (?, ?, ?, ?)",
                (title, description, due_at, now),
            )
            target_id = inserted_id(cursor)
            try:
                connection.execute(
                    """INSERT INTO inbox_conversions
                       (inbox_item_id, conversion_type, target_id, converted_at)
                       VALUES (?, 'todo', ?, ?)""",
                    (item_id, target_id, now),
                )
            except sqlite3.IntegrityError:
                connection.execute("DELETE FROM todos WHERE id = ?", (target_id,))
                return None
            changed = connection.execute(
                """UPDATE inbox_items SET state = 'converted', updated_at = ?, converted_at = ?
                   WHERE id = ? AND content = ? AND state = 'reviewed'""",
                (now, now, item_id, content),
            )
            if changed.rowcount != 1:
                raise RuntimeError("inbox_conversion_state_changed")
            return target_id

    def convert_to_project_link(
        self,
        item_id: int,
        *,
        content: str,
        project_id: int,
        project_title: str,
    ) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            valid = connection.execute(
                """SELECT 1
                   FROM inbox_items AS i, projects AS p
                   WHERE i.id = ? AND i.content = ? AND i.state = 'reviewed'
                     AND p.id = ? AND p.title = ?
                     AND p.status IN ('active', 'paused')""",
                (item_id, content, project_id, project_title),
            ).fetchone()
            if valid is None:
                return False
            now = utcnow()
            try:
                connection.execute(
                    """INSERT INTO inbox_conversions
                       (inbox_item_id, conversion_type, target_id, converted_at)
                       VALUES (?, 'project_link', ?, ?)""",
                    (item_id, project_id, now),
                )
            except sqlite3.IntegrityError:
                return False
            changed = connection.execute(
                """UPDATE inbox_items SET state = 'converted', updated_at = ?, converted_at = ?
                   WHERE id = ? AND state = 'reviewed'""",
                (now, now, item_id),
            )
            if changed.rowcount != 1:
                raise RuntimeError("inbox_conversion_state_changed")
            return True

    def convert_to_note(
        self,
        item_id: int,
        *,
        content: str,
        title: str,
        slug: str,
        file_path: str,
        tags: Sequence[str],
    ) -> int | None:
        """Atomically insert note metadata, conversion, and Inbox transition."""

        with self._connect() as connection:
            self._require_schema(connection)
            valid = connection.execute(
                "SELECT 1 FROM inbox_items WHERE id = ? AND content = ? AND state = 'reviewed'",
                (item_id, content),
            ).fetchone()
            if valid is None:
                return None
            now = utcnow()
            cursor = connection.execute(
                """INSERT INTO notes (title, slug, file_path, tags, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (title, slug, file_path, json.dumps(tags), now, now),
            )
            note_id = inserted_id(cursor)
            connection.execute(
                """INSERT INTO inbox_conversions
                   (inbox_item_id, conversion_type, target_id, converted_at)
                   VALUES (?, 'note', ?, ?)""",
                (item_id, note_id, now),
            )
            changed = connection.execute(
                """UPDATE inbox_items SET state = 'converted', updated_at = ?, converted_at = ?
                   WHERE id = ? AND state = 'reviewed'""",
                (now, now, item_id),
            )
            if changed.rowcount != 1:
                raise RuntimeError("inbox_conversion_state_changed")
            return note_id


__all__ = ["InboxRepository", "InboxSchemaUnavailableError"]
