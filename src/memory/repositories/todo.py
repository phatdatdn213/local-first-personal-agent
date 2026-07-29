"""Todo persistence."""

from __future__ import annotations

from typing import Any

from src.memory.repositories.base import Repository, inserted_id, utcnow


class TodoRepository(Repository):
    def insert(
        self,
        title: str,
        description: str = "",
        due_at: str | None = None,
        remind_at: str | None = None,
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO todos (title, description, due_at, created_at) VALUES (?, ?, ?, ?)",
                (title, description, due_at, utcnow()),
            )
            todo_id = inserted_id(cursor)
            if remind_at is not None:
                conn.execute(
                    """INSERT INTO todo_metadata
                       (todo_id, archived_at, remind_at, updated_at)
                       VALUES (?, NULL, ?, ?)""",
                    (todo_id, remind_at, utcnow()),
                )
            return todo_id

    def list(
        self,
        include_completed: bool = False,
        include_archived: bool = False,
        *,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        if status not in {None, "active", "completed", "archived", "all"}:
            raise ValueError("Todo status không hợp lệ.")

        where = ""
        if status == "active":
            where = "WHERE t.completed = 0 AND m.archived_at IS NULL"
        elif status == "completed":
            where = "WHERE t.completed = 1 AND m.archived_at IS NULL"
        elif status == "archived":
            where = "WHERE m.archived_at IS NOT NULL"
        elif status == "all":
            where = ""
        elif not include_completed and not include_archived:
            where = "WHERE t.completed = 0 AND m.archived_at IS NULL"
        elif include_completed and not include_archived:
            where = "WHERE m.archived_at IS NULL"
        elif include_archived and not include_completed:
            where = "WHERE t.completed = 0 OR m.archived_at IS NOT NULL"

        query = f"""
            SELECT
                t.*,
                m.archived_at,
                m.remind_at,
                m.updated_at AS metadata_updated_at,
                CASE
                    WHEN m.archived_at IS NOT NULL THEN 'archived'
                    WHEN t.completed = 1 THEN 'completed'
                    ELSE 'active'
                END AS status
            FROM todos AS t
            LEFT JOIN todo_metadata AS m ON m.todo_id = t.id
            {where}
            ORDER BY
                CASE
                    WHEN m.archived_at IS NOT NULL THEN 2
                    WHEN t.completed = 1 THEN 1
                    ELSE 0
                END ASC,
                COALESCE(m.remind_at, t.due_at) ASC,
                t.id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
            return [dict(row) for row in rows]

    def complete(self, todo_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE todos
                   SET completed = 1
                   WHERE id = ?
                     AND completed = 0
                     AND NOT EXISTS (
                         SELECT 1 FROM todo_metadata
                         WHERE todo_id = todos.id AND archived_at IS NOT NULL
                     )""",
                (todo_id,),
            )
            return cursor.rowcount > 0

    def archive(self, todo_id: int) -> bool:
        now = utcnow()
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO todo_metadata
                   (todo_id, archived_at, remind_at, updated_at)
                   SELECT id, ?, NULL, ?
                   FROM todos
                   WHERE id = ? AND completed = 1
                   ON CONFLICT(todo_id) DO UPDATE SET
                       archived_at = excluded.archived_at,
                       updated_at = excluded.updated_at
                   WHERE todo_metadata.archived_at IS NULL
                     AND EXISTS (
                         SELECT 1 FROM todos
                         WHERE id = todo_metadata.todo_id AND completed = 1
                     )""",
                (now, now, todo_id),
            )
            return cursor.rowcount > 0

    def restore_archived(self, todo_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE todo_metadata
                   SET archived_at = NULL, updated_at = ?
                   WHERE todo_id = ?
                     AND archived_at IS NOT NULL
                     AND EXISTS (
                         SELECT 1 FROM todos
                         WHERE id = todo_metadata.todo_id AND completed = 1
                     )""",
                (utcnow(), todo_id),
            )
            return cursor.rowcount > 0

    def delete_completed(self, todo_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM todos WHERE id = ? AND completed = 1",
                (todo_id,),
            )
            if cursor.rowcount == 0:
                return False
            conn.execute("DELETE FROM todo_metadata WHERE todo_id = ?", (todo_id,))
            return True

    def delete(self, todo_id: int) -> bool:
        """Delete exactly one todo and its optional reminder metadata atomically."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
            if cursor.rowcount != 1:
                return False
            conn.execute("DELETE FROM todo_metadata WHERE todo_id = ?", (todo_id,))
            return True

    def set_reminder(self, todo_id: int, remind_at: str) -> bool:
        now = utcnow()
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO todo_metadata
                   (todo_id, archived_at, remind_at, updated_at)
                   SELECT id, NULL, ?, ?
                   FROM todos
                   WHERE id = ? AND completed = 0
                   ON CONFLICT(todo_id) DO UPDATE SET
                       remind_at = excluded.remind_at,
                       updated_at = excluded.updated_at
                   WHERE todo_metadata.archived_at IS NULL
                     AND EXISTS (
                         SELECT 1 FROM todos
                         WHERE id = todo_metadata.todo_id AND completed = 0
                     )""",
                (remind_at, now, todo_id),
            )
            return cursor.rowcount > 0

    def clear_reminder(self, todo_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE todo_metadata
                   SET remind_at = NULL, updated_at = ?
                   WHERE todo_id = ?
                     AND remind_at IS NOT NULL
                     AND archived_at IS NULL
                     AND EXISTS (
                         SELECT 1 FROM todos
                         WHERE id = todo_metadata.todo_id AND completed = 0
                     )""",
                (utcnow(), todo_id),
            )
            return cursor.rowcount > 0
