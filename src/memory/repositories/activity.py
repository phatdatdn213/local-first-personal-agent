"""Activity History persistence and bounded review inputs."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.memory.activity_migrations import ACTIVITY_SCHEMA_COMPONENT, ACTIVITY_SCHEMA_VERSION
from src.memory.repositories.base import Repository, utcnow


class ActivitySchemaUnavailableError(RuntimeError):
    """Raised when the explicit Activity History migration is unavailable."""


class ActivityRepository(Repository):
    @staticmethod
    def _require_schema(connection: sqlite3.Connection) -> None:
        try:
            row = connection.execute(
                "SELECT version FROM schema_migrations WHERE component = ?",
                (ACTIVITY_SCHEMA_COMPONENT,),
            ).fetchone()
        except sqlite3.Error as error:
            raise ActivitySchemaUnavailableError("activity_schema_not_ready") from error
        if row is None or row[0] != ACTIVITY_SCHEMA_VERSION:
            raise ActivitySchemaUnavailableError("activity_schema_not_ready")
        connection.execute("PRAGMA foreign_keys = ON")

    def focus_exists(self, session_id: str) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            return (
                connection.execute(
                    "SELECT 1 FROM focus_sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
                is not None
            )

    def insert_focus(self, values: dict[str, Any]) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            try:
                cursor = connection.execute(
                    """INSERT INTO focus_sessions
                       (id, local_date, timezone, todo_id, todo_title, project_id,
                        project_title, started_at, ended_at, duration_seconds,
                        end_status, reflection, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        values["session_id"],
                        values["local_date"],
                        values["timezone"],
                        values["todo_id"],
                        values["todo_title"],
                        values["project_id"],
                        values["project_title"],
                        values["started_at"],
                        values["ended_at"],
                        values["duration_seconds"],
                        values["end_status"],
                        values["reflection"],
                        utcnow(),
                    ),
                )
            except sqlite3.IntegrityError:
                return False
            return cursor.rowcount == 1

    def set_daily_target(self, local_date: str, timezone: str, target_sessions: int) -> bool:
        now = utcnow()
        with self._connect() as connection:
            self._require_schema(connection)
            connection.execute(
                """INSERT INTO daily_focus_targets
                   (local_date, timezone, target_sessions, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(local_date, timezone) DO UPDATE SET
                       target_sessions = excluded.target_sessions,
                       updated_at = excluded.updated_at""",
                (local_date, timezone, target_sessions, now, now),
            )
        return True

    def get_daily_target(self, local_date: str, timezone: str) -> tuple[int, str] | None:
        with self._connect() as connection:
            self._require_schema(connection)
            row = connection.execute(
                """SELECT target_sessions, updated_at FROM daily_focus_targets
                   WHERE local_date = ? AND timezone = ?""",
                (local_date, timezone),
            ).fetchone()
        return (int(row["target_sessions"]), str(row["updated_at"])) if row is not None else None

    def clear_daily_target(
        self, local_date: str, timezone: str, target_sessions: int, updated_at: str
    ) -> bool:
        with self._connect() as connection:
            self._require_schema(connection)
            cursor = connection.execute(
                """DELETE FROM daily_focus_targets
                   WHERE local_date = ? AND timezone = ?
                     AND target_sessions = ? AND updated_at = ?""",
                (local_date, timezone, target_sessions, updated_at),
            )
            return cursor.rowcount == 1

    def review_inputs(
        self,
        *,
        timezone: str,
        start_date: str,
        end_date: str,
        row_limit: int,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            self._require_schema(connection)
            focuses = connection.execute(
                """SELECT * FROM focus_sessions
                   WHERE timezone = ? AND local_date BETWEEN ? AND ?
                   ORDER BY ended_at DESC, id
                   LIMIT ?""",
                (timezone, start_date, end_date, row_limit + 1),
            ).fetchall()
            targets = connection.execute(
                """SELECT * FROM daily_focus_targets
                   WHERE timezone = ? AND local_date BETWEEN ? AND ?
                   ORDER BY local_date
                   LIMIT ?""",
                (timezone, start_date, end_date, row_limit + 1),
            ).fetchall()
            todos = connection.execute(
                """SELECT id, title, due_at, completed, created_at, completed_at
                   FROM todos ORDER BY id LIMIT ?""",
                (row_limit + 1,),
            ).fetchall()
            projects = connection.execute(
                """SELECT
                       p.id, p.title, p.status,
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
                   GROUP BY p.id
                   ORDER BY p.id LIMIT ?""",
                (row_limit + 1,),
            ).fetchall()
        return {
            "focuses": [dict(row) for row in focuses[:row_limit]],
            "focuses_truncated": len(focuses) > row_limit,
            "targets": [dict(row) for row in targets[:row_limit]],
            "targets_truncated": len(targets) > row_limit,
            "todos": [dict(row) for row in todos[:row_limit]],
            "todos_truncated": len(todos) > row_limit,
            "projects": [dict(row) for row in projects[:row_limit]],
            "projects_truncated": len(projects) > row_limit,
        }


__all__ = ["ActivityRepository", "ActivitySchemaUnavailableError"]
