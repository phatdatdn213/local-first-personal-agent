"""Todo persistence."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from typing import Any

from src.core.todo_request import (
    TODO_REPEAT_LABELS,
    FoodRepeatRule,
    TodoRepeatInterval,
    food_repeat_occurrence,
    parse_food_repeat_rule,
    split_food_todo_description,
    todo_description_after_edit,
)

from src.memory.repositories.base import Repository, inserted_id, utcnow


class TodoRepository(Repository):
    def apply_food_group(
        self,
        *,
        booking: str,
        legacy_marker: str,
        previous: dict[str, Any] | None,
        next_title: str | None,
        next_marker: str,
        next_due: str | None,
        project_id: int | None,
        bind: bool = False,
    ) -> bool:
        """Recheck booking links under the write lock before binding or switching groups."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            timestamp = utcnow()
            active_ids = [
                row[0]
                for row in conn.execute(
                    """SELECT t.id FROM todos AS t
                       LEFT JOIN todo_metadata AS m ON m.todo_id = t.id
                       WHERE t.completed = 0 AND m.archived_at IS NULL
                       AND (t.description GLOB ? OR t.description GLOB ? OR t.description = ?)""",
                    (f"food-group:{booking}:*", f"food-step:{booking}:*", legacy_marker),
                )
            ]
            if active_ids != ([previous["id"]] if previous else []):
                return False
            if (
                project_id is not None
                and conn.execute(
                    """SELECT 1 FROM projects
                   WHERE id = ? AND title = 'Food' AND data_class = 'local_only'
                   AND status IN ('active', 'paused')""",
                    (project_id,),
                ).fetchone()
                is None
            ):
                return False
            if (
                next_title is not None
                and conn.execute(
                    "SELECT 1 FROM todos WHERE description = ? OR description GLOB ?",
                    (next_marker, next_marker + "\n*"),
                ).fetchone()
                is not None
            ):
                return False
            ids = []
            if previous is not None:
                values = (
                    previous["id"], previous["title"], previous["description"], previous["due_at"],
                )
                predicate = " WHERE id = ? AND title = ? AND description IS ? AND due_at IS ?"
                _, notes = split_food_todo_description(previous["description"])
                next_description = f"{next_marker}\n{notes}" if notes else next_marker
                updated = (
                    conn.execute(
                        "UPDATE todos SET title = ?, description = ?, due_at = ?" + predicate,
                        (next_title, next_description, next_due, *values),
                    ) if bind else conn.execute(
                        "UPDATE todos SET completed = 1, completed_at = ?" + predicate,
                        (timestamp, *values),
                    )
                )
                if updated.rowcount != 1:
                    return False
                ids.append(previous["id"])
            if next_title is not None and not bind:
                ids.append(
                    inserted_id(
                        conn.execute(
                            "INSERT INTO todos (title, description, due_at, created_at) VALUES (?, ?, ?, ?)",
                            (next_title, next_marker, next_due, timestamp),
                        )
                    )
                )
            if project_id is not None:
                for todo_id in ids:
                    conn.execute(
                        """INSERT INTO todo_project_relations (todo_id, project_id, linked_at)
                           VALUES (?, ?, ?) ON CONFLICT(todo_id, project_id) DO NOTHING""",
                        (todo_id, project_id, timestamp),
                    )
                if ids:
                    conn.execute(
                        "UPDATE projects SET updated_at = ? WHERE id = ?", (timestamp, project_id)
                    )
            return bool(ids)

    @staticmethod
    def _daily_rules_exist(conn: Any, table: str = "daily_todo_rules") -> bool:
        return (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
            ).fetchone()
            is not None
        )

    @staticmethod
    def _insert_daily_occurrence(conn: Any, title: str, description: str, day: str) -> int:
        vault_rule = parse_food_repeat_rule(description)
        reminder = ""
        if vault_rule is not None:
            identity, reminder = vault_rule
            description = food_repeat_occurrence(identity, date.fromisoformat(day))
        timestamp = utcnow()
        todo_id = inserted_id(
            conn.execute(
                "INSERT INTO todos (title, description, due_at, created_at) VALUES (?, ?, ?, ?)",
                (title, description, f"{day}T23:59:59+07:00", timestamp),
            )
        )
        if reminder:
            conn.execute(
                "INSERT INTO todo_metadata (todo_id, remind_at, updated_at) VALUES (?, ?, ?)",
                (todo_id, f"{day}T{reminder}:00+07:00", timestamp),
            )
        return todo_id

    def start_daily(
        self,
        title: str,
        description: str,
        day: str,
        interval: TodoRepeatInterval = "daily",
        repeat_on: int | None = None,
        *,
        food_rule: FoodRepeatRule | None = None,
        expected_food_rule: dict[str, Any] | None = None,
    ) -> int:
        if food_rule is None and parse_food_repeat_rule(description) is not None:
            raise ValueError("food_repeat_source_required")
        if interval not in TODO_REPEAT_LABELS:
            raise ValueError("todo_repeat_interval_invalid")
        today = date.fromisoformat(day)
        # Store a calendar anchor that preserves the selected weekday or month-day.
        # last_day independently prevents execution before setup or repeated execution.
        anchor = today
        if repeat_on is not None:
            if interval == "weekly" and 1 <= repeat_on <= 7:
                anchor = date(2000, 1, 3) + timedelta(days=repeat_on - 1)
            elif interval == "monthly" and 1 <= repeat_on <= 31:
                anchor = date(2000, 1, repeat_on)
            else:
                raise ValueError("todo_repeat_day_invalid")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # First use occurs only inside an approved, backup-gated action.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS daily_todo_rules (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    last_day TEXT NOT NULL,
                    last_todo_id INTEGER NOT NULL,
                    active INTEGER NOT NULL CHECK (active IN (0, 1))
                )
            """)
            existing = None
            if food_rule is not None:
                matches = self._food_repeat_rules(conn, f"food-repeat-rule:{food_rule.identity}:*")
                if matches != ([expected_food_rule] if expected_food_rule else []):
                    raise ValueError("food_repeat_changed")
                existing = matches[0] if matches else None
                if existing and not existing["active"]:
                    raise ValueError("food_repeat_stopped")
            active = conn.execute("SELECT id, title FROM daily_todo_rules WHERE active = 1").fetchall()
            active = [row for row in active if existing is None or row["id"] != existing["id"]]
            if len(active) >= 100 or any(
                row["title"].casefold() == title.casefold() for row in active
            ):
                raise ValueError("daily_todo_duplicate_or_capacity")
            if existing is not None:
                conn.execute(
                    "UPDATE daily_todo_rules SET title = ?, description = ? WHERE id = ?",
                    (title, description, existing["id"]),
                )
                return int(existing["last_todo_id"])
            todo_id = (
                self._insert_daily_occurrence(conn, title, description, day)
                if self._repeats_on(today, (interval, anchor.isoformat()))
                else 0
            )
            rule_id = inserted_id(
                conn.execute(
                    """INSERT INTO daily_todo_rules
                   (title, description, last_day, last_todo_id, active) VALUES (?, ?, ?, ?, 1)""",
                    (title, description, day, todo_id),
                )
            )
            if interval != "daily":
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS todo_repeat_intervals (
                        rule_id INTEGER PRIMARY KEY,
                        interval TEXT NOT NULL CHECK (interval IN ('weekly', 'monthly')),
                        anchor_day TEXT NOT NULL
                    )
                """)
                conn.execute(
                    "INSERT INTO todo_repeat_intervals VALUES (?, ?, ?)",
                    (rule_id, interval, anchor.isoformat()),
                )
            return todo_id

    @staticmethod
    def _food_repeat_rules(conn: Any, pattern: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in conn.execute(
                """SELECT id, title, description, active, last_todo_id FROM daily_todo_rules
                   WHERE description GLOB ? ORDER BY id""",
                (pattern,),
            )
        ]

    def food_repeat_rules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if not self._daily_rules_exist(conn):
                return []
            return self._food_repeat_rules(conn, "food-repeat-rule:*")

    def daily_rule_ids(self) -> set[int]:
        return set(self.repeat_intervals())

    def repeat_intervals(self) -> dict[int, str]:
        with self._connect() as conn:
            if not self._daily_rules_exist(conn):
                return {}
            schedules = self._repeat_schedules(conn)
            return {
                int(row["last_todo_id"]): schedules.get(row["id"], ("daily", ""))[0]
                for row in conn.execute(
                    "SELECT id, last_todo_id FROM daily_todo_rules WHERE active = 1 AND last_todo_id > 0"
                )
            }

    def repeat_rules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if not self._daily_rules_exist(conn):
                return []
            schedules = self._repeat_schedules(conn)
            rules = []
            for row in conn.execute(
                "SELECT id, title FROM daily_todo_rules WHERE active = 1 ORDER BY id LIMIT 100"
            ):
                interval, raw_anchor = schedules.get(row["id"], ("daily", ""))
                anchor = date.fromisoformat(raw_anchor) if raw_anchor else None
                repeat_on = (
                    None
                    if anchor is None
                    else (anchor.isoweekday() if interval == "weekly" else anchor.day)
                )
                rules.append(
                    {
                        "id": row["id"],
                        "title": row["title"],
                        "interval": interval,
                        "repeat_on": repeat_on,
                    }
                )
            return rules

    def stop_repeat_rule(self, rule_id: int) -> bool:
        with self._connect() as conn:
            if not self._daily_rules_exist(conn):
                return False
            return (
                conn.execute(
                    "UPDATE daily_todo_rules SET active = 0 WHERE id = ? AND active = 1",
                    (rule_id,),
                ).rowcount
                == 1
            )

    def _repeat_schedules(self, conn: Any) -> dict[int, tuple[str, str]]:
        if not self._daily_rules_exist(conn, "todo_repeat_intervals"):
            return {}
        return {
            int(row["rule_id"]): (row["interval"], row["anchor_day"])
            for row in conn.execute(
                """SELECT s.* FROM todo_repeat_intervals s
                   JOIN daily_todo_rules r ON r.id = s.rule_id WHERE r.active = 1"""
            )
        }

    @staticmethod
    def _repeats_on(day: date, schedule: tuple[str, str]) -> bool:
        interval, raw_anchor = schedule
        if interval == "daily":
            return True
        anchor = date.fromisoformat(raw_anchor)
        if day < anchor:
            return False
        if interval == "weekly":
            return day.weekday() == anchor.weekday()
        return interval == "monthly" and day.day == min(
            anchor.day, monthrange(day.year, day.month)[1]
        )

    def stop_daily(self, todo_id: int) -> bool:
        with self._connect() as conn:
            if not self._daily_rules_exist(conn):
                return False
            cursor = conn.execute(
                "UPDATE daily_todo_rules SET active = 0 WHERE last_todo_id = ? AND active = 1",
                (todo_id,),
            )
            return cursor.rowcount == 1

    def refresh_daily(self, day: str) -> None:
        with self._connect() as conn:
            if not self._daily_rules_exist(conn):
                return
            conn.execute("BEGIN IMMEDIATE")
            schedules = self._repeat_schedules(conn)
            today = date.fromisoformat(day)
            for rule in conn.execute(
                "SELECT * FROM daily_todo_rules WHERE active = 1 AND last_day < ? ORDER BY id",
                (day,),
            ).fetchall():
                timestamp = utcnow()
                conn.execute(
                    """INSERT INTO todo_metadata (todo_id, archived_at, updated_at)
                       SELECT id, ?, ? FROM todos WHERE id = ? AND completed = 0
                       ON CONFLICT(todo_id) DO UPDATE SET archived_at = excluded.archived_at,
                         remind_at = NULL, updated_at = excluded.updated_at
                       WHERE todo_metadata.archived_at IS NULL""",
                    (timestamp, timestamp, rule["last_todo_id"]),
                )
                if not self._repeats_on(today, schedules.get(rule["id"], ("daily", ""))):
                    continue
                todo_id = self._insert_daily_occurrence(
                    conn, rule["title"], rule["description"], day
                )
                conn.execute(
                    "UPDATE daily_todo_rules SET last_day = ?, last_todo_id = ? WHERE id = ?",
                    (day, todo_id, rule["id"]),
                )

    def get(self, todo_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT t.*, m.archived_at, m.remind_at,
                          CASE
                              WHEN m.archived_at IS NOT NULL THEN 'archived'
                              WHEN t.completed = 1 THEN 'completed'
                              ELSE 'active'
                          END AS status
                   FROM todos AS t
                   LEFT JOIN todo_metadata AS m ON m.todo_id = t.id
                   WHERE t.id = ?""",
                (todo_id,),
            ).fetchone()
            return dict(row) if row is not None else None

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

    def insert_unique_description(
        self,
        title: str,
        description: str,
        due_at: str | None = None,
        remind_at: str | None = None,
    ) -> int | None:
        """Insert once using the existing description column as a source receipt."""

        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO todos (title, description, due_at, created_at)
                   SELECT ?, ?, ?, ?
                   WHERE NOT EXISTS (
                       SELECT 1 FROM todos WHERE description = ?
                   )""",
                (title, description, due_at, utcnow(), description),
            )
            if cursor.rowcount != 1:
                return None
            todo_id = inserted_id(cursor)
            if remind_at is not None:
                conn.execute(
                    "INSERT INTO todo_metadata (todo_id, remind_at, updated_at) VALUES (?, ?, ?)",
                    (todo_id, remind_at, utcnow()),
                )
            return todo_id

    def find_description(self, description: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT t.id, t.due_at, t.completed, m.archived_at, m.remind_at
                   FROM todos t LEFT JOIN todo_metadata m ON m.todo_id = t.id
                   WHERE t.description = ? ORDER BY t.id LIMIT 1""",
                (description,),
            ).fetchone()
            return dict(row) if row else None

    def reschedule_linked(
        self,
        todo_id: int,
        description: str,
        *,
        expected_due: str | None,
        expected_reminder: str | None,
        due_at: str,
        remind_at: str,
    ) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE todos SET due_at = ? WHERE id = ? AND description = ?
                   AND due_at IS ? AND completed = 0 AND NOT EXISTS (
                       SELECT 1 FROM todo_metadata WHERE todo_id = todos.id
                       AND archived_at IS NOT NULL
                   ) AND ((SELECT remind_at FROM todo_metadata WHERE todo_id = todos.id) IS ?)""",
                (due_at, todo_id, description, expected_due, expected_reminder),
            )
            if cursor.rowcount != 1:
                return False
            conn.execute(
                """INSERT INTO todo_metadata (todo_id, remind_at, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(todo_id) DO UPDATE SET remind_at=excluded.remind_at,
                       updated_at=excluded.updated_at""",
                (todo_id, remind_at, utcnow()),
            )
            return True

    def has_description(self, description: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM todos WHERE description = ? LIMIT 1",
                (description,),
            ).fetchone()
            return row is not None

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
            columns = {str(row[1]) for row in conn.execute('PRAGMA table_info("todos")').fetchall()}
            assignment = (
                "completed = 1, completed_at = ?" if "completed_at" in columns else "completed = 1"
            )
            parameters: tuple[object, ...] = (
                (utcnow(), todo_id) if "completed_at" in columns else (todo_id,)
            )
            cursor = conn.execute(
                f"""UPDATE todos
                   SET {assignment}
                   WHERE id = ?
                     AND completed = 0
                     AND NOT EXISTS (
                         SELECT 1 FROM todo_metadata
                         WHERE todo_id = todos.id AND archived_at IS NOT NULL
                     )""",
                parameters,
            )
            return cursor.rowcount > 0

    def update_active_if_matches(
        self,
        todo_id: int,
        *,
        expected_title: str,
        expected_description: str,
        expected_due_at: str | None,
        title: str,
        description: str,
        due_at: str | None,
    ) -> bool:
        """Update one active Todo only when its preview snapshot is still canonical."""

        description = todo_description_after_edit(expected_description, description)
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE todos
                   SET title = ?, description = ?, due_at = ?
                   WHERE id = ? AND completed = 0
                     AND title = ? AND description = ?
                     AND due_at IS ?
                     AND NOT EXISTS (
                         SELECT 1 FROM todo_metadata
                         WHERE todo_id = todos.id AND archived_at IS NOT NULL
                     )""",
                (
                    title,
                    description,
                    due_at,
                    todo_id,
                    expected_title,
                    expected_description,
                    expected_due_at,
                ),
            )
            return cursor.rowcount == 1

    def complete_if_matches(
        self,
        todo_id: int,
        *,
        expected_title: str,
        expected_description: str,
        expected_due_at: str | None,
        expected_archived_at: str | None = None,
    ) -> bool:
        with self._connect() as conn:
            columns = {str(row[1]) for row in conn.execute('PRAGMA table_info("todos")')}
            assignment = (
                "completed = 1, completed_at = ?" if "completed_at" in columns else "completed = 1"
            )
            parameters: tuple[object, ...] = (
                (utcnow(), todo_id, expected_title, expected_description, expected_due_at)
                if "completed_at" in columns
                else (todo_id, expected_title, expected_description, expected_due_at)
            )
            cursor = conn.execute(
                f"""UPDATE todos SET {assignment}
                    WHERE id = ? AND completed = 0
                      AND title = ? AND description = ? AND due_at IS ?
                      AND (SELECT archived_at FROM todo_metadata WHERE todo_id = todos.id) IS ?""",
                (*parameters, expected_archived_at),
            )
            if cursor.rowcount == 1 and expected_archived_at is not None:
                conn.execute(
                    """UPDATE todo_metadata SET archived_at = NULL, remind_at = NULL, updated_at = ?
                       WHERE todo_id = ?""",
                    (utcnow(), todo_id),
                )
            return cursor.rowcount == 1

    def archive_if_matches(
        self,
        todo_id: int,
        *,
        expected_title: str,
        expected_description: str,
        expected_due_at: str | None,
    ) -> bool:
        now = utcnow()
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO todo_metadata
                   (todo_id, archived_at, remind_at, updated_at)
                   SELECT id, ?, NULL, ? FROM todos
                   WHERE id = ? AND completed = 1
                     AND title = ? AND description = ? AND due_at IS ?
                   ON CONFLICT(todo_id) DO UPDATE SET
                       archived_at = excluded.archived_at,
                       remind_at = NULL,
                       updated_at = excluded.updated_at
                   WHERE todo_metadata.archived_at IS NULL""",
                (
                    now,
                    now,
                    todo_id,
                    expected_title,
                    expected_description,
                    expected_due_at,
                ),
            )
            return cursor.rowcount == 1

    def restore_if_matches(
        self,
        todo_id: int,
        *,
        expected_title: str,
        expected_description: str,
        expected_due_at: str | None,
    ) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE todo_metadata SET archived_at = NULL, updated_at = ?
                   WHERE todo_id = ? AND archived_at IS NOT NULL
                     AND EXISTS (
                         SELECT 1 FROM todos
                         WHERE id = todo_metadata.todo_id AND completed = 1
                           AND title = ? AND description = ? AND due_at IS ?
                     )""",
                (utcnow(), todo_id, expected_title, expected_description, expected_due_at),
            )
            return cursor.rowcount == 1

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
