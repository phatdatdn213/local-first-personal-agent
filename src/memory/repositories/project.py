"""Projects, milestones and Todo relation persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from src.memory.project_migrations import PROJECT_SCHEMA_COMPONENT, PROJECT_SCHEMA_VERSION
from src.memory.repositories.base import Repository, inserted_id, utcnow


class ProjectSchemaUnavailableError(RuntimeError):
    """Raised when the explicit Project migration has not been applied."""


class ProjectRepository(Repository):
    @staticmethod
    def _next_revision(previous: str) -> str:
        """Return an ISO revision strictly newer than the canonical row."""

        candidate = utcnow()
        try:
            current_time = datetime.fromisoformat(previous)
            candidate_time = datetime.fromisoformat(candidate)
            if candidate_time <= current_time:
                return (current_time + timedelta(microseconds=1)).isoformat()
        except ValueError:
            # Schema inspection owns timestamp topology; a malformed legacy
            # value still gets replaced with a valid code-owned revision.
            pass
        return candidate

    @staticmethod
    def _require_schema(connection: sqlite3.Connection) -> None:
        try:
            row = connection.execute(
                "SELECT version FROM schema_migrations WHERE component = ?",
                (PROJECT_SCHEMA_COMPONENT,),
            ).fetchone()
        except sqlite3.Error as error:
            raise ProjectSchemaUnavailableError("project_schema_not_ready") from error
        if row is None or row[0] != PROJECT_SCHEMA_VERSION:
            raise ProjectSchemaUnavailableError("project_schema_not_ready")
        connection.execute("PRAGMA foreign_keys = ON")

    def list(self, *, status: str | None, limit: int, offset: int) -> dict[str, Any]:
        where = "" if status is None else "WHERE p.status = ?"
        parameters: tuple[object, ...] = () if status is None else (status,)
        with self._connect() as connection:
            self._require_schema(connection)
            rows = connection.execute(
                f"""
                SELECT
                    p.*,
                    COUNT(DISTINCT r.todo_id) AS todo_total,
                    COUNT(DISTINCT CASE WHEN t.completed = 1 THEN r.todo_id END)
                        AS todo_completed,
                    COUNT(DISTINCT m.id) AS milestone_total,
                    COUNT(DISTINCT CASE WHEN m.status = 'completed' THEN m.id END)
                        AS milestone_completed
                FROM projects AS p
                LEFT JOIN todo_project_relations AS r ON r.project_id = p.id
                LEFT JOIN todos AS t ON t.id = r.todo_id
                LEFT JOIN project_milestones AS m ON m.project_id = p.id
                {where}
                GROUP BY p.id
                ORDER BY
                    CASE p.status
                        WHEN 'active' THEN 0
                        WHEN 'paused' THEN 1
                        WHEN 'completed' THEN 2
                        ELSE 3
                    END,
                    p.updated_at DESC,
                    p.id DESC
                LIMIT ? OFFSET ?
                """,
                (*parameters, limit + 1, offset),
            ).fetchall()
        return {
            "items": [dict(row) for row in rows[:limit]],
            "has_more": len(rows) > limit,
        }

    def find_unique_id(
        self, *, title: str, data_class: str, active_only: bool = False
    ) -> int | None:
        with self._connect() as connection:
            self._require_schema(connection)
            rows = connection.execute(
                """SELECT id FROM projects WHERE title = ? AND data_class = ?
                   AND (? = 0 OR status IN ('active', 'paused')) LIMIT 2""",
                (title, data_class, active_only),
            ).fetchall()
        return int(rows[0]["id"]) if len(rows) == 1 else None

    def get(self, project_id: int) -> dict[str, Any] | None:
        with self._connect() as connection:
            self._require_schema(connection)
            project = connection.execute(
                "SELECT * FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if project is None:
                return None
            milestones = connection.execute(
                """
                SELECT
                    m.*,
                    COUNT(r.todo_id) AS todo_total,
                    SUM(CASE WHEN t.completed = 1 THEN 1 ELSE 0 END) AS todo_completed
                FROM project_milestones AS m
                LEFT JOIN todo_project_relations AS r ON r.milestone_id = m.id
                LEFT JOIN todos AS t ON t.id = r.todo_id
                WHERE m.project_id = ?
                GROUP BY m.id
                ORDER BY m.sequence, m.id
                """,
                (project_id,),
            ).fetchall()
            todos = connection.execute(
                """
                SELECT
                    t.id,
                    t.title,
                    t.description,
                    t.due_at,
                    t.completed,
                    r.milestone_id,
                    r.linked_at,
                    m.title AS milestone_title,
                    m.sequence AS milestone_sequence
                FROM todo_project_relations AS r
                JOIN todos AS t ON t.id = r.todo_id
                LEFT JOIN project_milestones AS m ON m.id = r.milestone_id
                WHERE r.project_id = ?
                ORDER BY COALESCE(m.sequence, 2147483647), t.completed, t.id DESC
                """,
                (project_id,),
            ).fetchall()
        return {
            **dict(project),
            "milestones": [dict(row) for row in milestones],
            "todos": [dict(row) for row in todos],
        }

    def get_page(
        self,
        project_id: int,
        *,
        milestone_limit: int,
        milestone_offset: int,
        todo_limit: int,
        todo_offset: int,
    ) -> dict[str, Any] | None:
        """Return one project with independently bounded relation pages."""
        with self._connect() as connection:
            self._require_schema(connection)
            project = connection.execute(
                """
                SELECT
                    p.*,
                    (SELECT COUNT(*) FROM project_milestones AS m
                     WHERE m.project_id = p.id) AS milestone_total,
                    (SELECT COUNT(*) FROM project_milestones AS m
                     WHERE m.project_id = p.id AND m.status = 'completed')
                        AS milestone_completed,
                    (SELECT COUNT(*) FROM todo_project_relations AS r
                     WHERE r.project_id = p.id) AS todo_total,
                    (SELECT COUNT(*) FROM todo_project_relations AS r
                     JOIN todos AS t ON t.id = r.todo_id
                     WHERE r.project_id = p.id AND t.completed = 1) AS todo_completed
                FROM projects AS p
                WHERE p.id = ?
                """,
                (project_id,),
            ).fetchone()
            if project is None:
                return None
            milestones = connection.execute(
                """
                SELECT
                    m.*,
                    COUNT(r.todo_id) AS todo_total,
                    SUM(CASE WHEN t.completed = 1 THEN 1 ELSE 0 END) AS todo_completed
                FROM project_milestones AS m
                LEFT JOIN todo_project_relations AS r ON r.milestone_id = m.id
                LEFT JOIN todos AS t ON t.id = r.todo_id
                WHERE m.project_id = ?
                GROUP BY m.id
                ORDER BY m.sequence, m.id
                LIMIT ? OFFSET ?
                """,
                (project_id, milestone_limit + 1, milestone_offset),
            ).fetchall()
            todos = connection.execute(
                """
                SELECT
                    t.id,
                    t.title,
                    t.due_at,
                    t.completed,
                    r.milestone_id,
                    r.linked_at,
                    m.title AS milestone_title,
                    m.sequence AS milestone_sequence
                FROM todo_project_relations AS r
                JOIN todos AS t ON t.id = r.todo_id
                LEFT JOIN project_milestones AS m ON m.id = r.milestone_id
                WHERE r.project_id = ?
                ORDER BY COALESCE(m.sequence, 2147483647), t.completed, t.id DESC
                LIMIT ? OFFSET ?
                """,
                (project_id, todo_limit + 1, todo_offset),
            ).fetchall()
        return {
            **dict(project),
            "milestones": [dict(row) for row in milestones[:milestone_limit]],
            "milestones_has_more": len(milestones) > milestone_limit,
            "todos": [dict(row) for row in todos[:todo_limit]],
            "todos_has_more": len(todos) > todo_limit,
        }

    def create(
        self,
        *,
        title: str,
        goal: str,
        description: str,
        due_at: str | None,
        data_class: str = "local_only",
    ) -> int:
        now = utcnow()
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                """INSERT INTO projects
                   (title, goal, description, status, due_at, created_at, updated_at,
                    completed_at, archived_at, data_class)
                   VALUES (?, ?, ?, 'active', ?, ?, ?, NULL, NULL, ?)""",
                (title, goal, description, due_at, now, now, data_class),
            )
            return inserted_id(cursor)

    def update(
        self,
        project_id: int,
        *,
        title: str,
        goal: str,
        description: str,
        due_at: str | None,
        expected_updated_at: str | None = None,
    ) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                """UPDATE projects
                   SET title = ?, goal = ?, description = ?, due_at = ?, updated_at = ?
                   WHERE id = ? AND status IN ('active', 'paused')
                     AND (? IS NULL OR updated_at = ?)""",
                (
                    title,
                    goal,
                    description,
                    due_at,
                    utcnow(),
                    project_id,
                    expected_updated_at,
                    expected_updated_at,
                ),
            )
            return cursor.rowcount == 1

    def change_data_class(
        self,
        project_id: int,
        *,
        data_class: str,
        expected_updated_at: str | None = None,
    ) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            current = connection.execute(
                "SELECT updated_at FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if current is None or not isinstance(current[0], str):
                return False
            next_revision = self._next_revision(current[0])
            cursor = connection.execute(
                """UPDATE projects
                   SET data_class = ?, updated_at = ?
                   WHERE id = ? AND status IN ('active', 'paused')
                     AND (? IS NULL OR updated_at = ?)""",
                (
                    data_class,
                    next_revision,
                    project_id,
                    expected_updated_at,
                    expected_updated_at,
                ),
            )
            return cursor.rowcount == 1

    def change_status(
        self,
        project_id: int,
        *,
        from_statuses: tuple[str, ...],
        to_status: str,
        expected_updated_at: str | None = None,
    ) -> bool:
        placeholders = ", ".join("?" for _ in from_statuses)
        now = utcnow()
        completed_at = now if to_status == "completed" else None
        archived_at = now if to_status == "archived" else None
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                f"""UPDATE projects
                    SET status = ?, updated_at = ?,
                        completed_at = CASE
                            WHEN ? = 'completed' THEN ? ELSE completed_at END,
                        archived_at = CASE
                            WHEN ? = 'archived' THEN ? ELSE archived_at END
                    WHERE id = ? AND status IN ({placeholders})
                      AND (? IS NULL OR updated_at = ?)""",
                (
                    to_status,
                    now,
                    to_status,
                    completed_at,
                    to_status,
                    archived_at,
                    project_id,
                    *from_statuses,
                    expected_updated_at,
                    expected_updated_at,
                ),
            )
            return cursor.rowcount == 1

    def create_milestone(
        self,
        project_id: int,
        *,
        title: str,
        sequence: int,
        due_at: str | None,
        expected_updated_at: str | None = None,
    ) -> int | None:
        with self._connect() as connection:
            self._require_schema(connection)
            try:
                cursor = connection.execute(
                    """INSERT INTO project_milestones
                       (project_id, title, sequence, due_at, status)
                       SELECT id, ?, ?, ?, 'pending'
                       FROM projects
                       WHERE id = ? AND status IN ('active', 'paused')
                         AND (? IS NULL OR updated_at = ?)
                         AND NOT EXISTS (
                             SELECT 1 FROM project_milestones
                             WHERE project_id = ? AND title = ?
                         )""",
                    (
                        title,
                        sequence,
                        due_at,
                        project_id,
                        expected_updated_at,
                        expected_updated_at,
                        project_id,
                        title,
                    ),
                )
            except sqlite3.IntegrityError:
                return None
            if cursor.rowcount != 1:
                return None
            milestone_id = inserted_id(cursor)
            connection.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (utcnow(), project_id),
            )
            return milestone_id

    def change_milestone_status(
        self,
        project_id: int,
        milestone_id: int,
        *,
        from_status: str,
        to_status: str,
        expected_updated_at: str | None = None,
    ) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                """UPDATE project_milestones
                   SET status = ?
                   WHERE id = ? AND project_id = ? AND status = ?
                     AND EXISTS (
                         SELECT 1 FROM projects
                         WHERE id = project_milestones.project_id
                           AND status IN ('active', 'paused')
                           AND (? IS NULL OR updated_at = ?)
                     )""",
                (
                    to_status,
                    milestone_id,
                    project_id,
                    from_status,
                    expected_updated_at,
                    expected_updated_at,
                ),
            )
            if cursor.rowcount == 1:
                connection.execute(
                    "UPDATE projects SET updated_at = ? WHERE id = ?",
                    (utcnow(), project_id),
                )
                return True
            return False

    def link_todo(
        self,
        project_id: int,
        todo_id: int,
        milestone_id: int | None,
        expected_updated_at: str | None = None,
    ) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            project = connection.execute(
                """SELECT 1 FROM projects
                   WHERE id = ? AND status IN ('active', 'paused')
                     AND (? IS NULL OR updated_at = ?)""",
                (project_id, expected_updated_at, expected_updated_at),
            ).fetchone()
            todo = connection.execute("SELECT 1 FROM todos WHERE id = ?", (todo_id,)).fetchone()
            milestone = (
                True
                if milestone_id is None
                else connection.execute(
                    "SELECT 1 FROM project_milestones WHERE id = ? AND project_id = ?",
                    (milestone_id, project_id),
                ).fetchone()
                is not None
            )
            if project is None or todo is None or not milestone:
                return False
            connection.execute(
                """INSERT INTO todo_project_relations
                   (todo_id, project_id, milestone_id, linked_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(todo_id, project_id) DO UPDATE SET
                       milestone_id = excluded.milestone_id,
                       linked_at = excluded.linked_at""",
                (todo_id, project_id, milestone_id, utcnow()),
            )
            connection.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (utcnow(), project_id),
            )
            return True


__all__ = ["ProjectRepository", "ProjectSchemaUnavailableError"]
