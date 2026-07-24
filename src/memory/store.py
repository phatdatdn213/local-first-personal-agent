"""SQLite data store."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _utc_minute_start(value: str) -> str:
    """Return the UTC minute containing an ISO-8601 timestamp."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat()


def _inserted_id(cursor: sqlite3.Cursor) -> int:
    """Return the row ID from a successful SQLite insert."""
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite insert không trả về row ID.")
    return cursor.lastrowid


class DataStore:
    def __init__(self, data_dir: Path) -> None:
        self.db_path = data_dir / "assistant.db"

    def initialize(self) -> None:
        """Create the local store explicitly during application bootstrap."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.db_path.parent, 0o700)
        except OSError:
            pass
        self._init_schema()
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if not self.db_path.exists():
            raise RuntimeError("Data store chưa được khởi tạo.")
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    embedding TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    due_at TEXT,
                    completed INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS calendar_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    start_at TEXT NOT NULL,
                    end_at TEXT,
                    location TEXT DEFAULT '',
                    source TEXT DEFAULT 'local',
                    external_id TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    slug TEXT NOT NULL UNIQUE,
                    file_path TEXT NOT NULL,
                    tags TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scheduled_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    run_at TEXT,
                    cron TEXT,
                    channel TEXT DEFAULT 'notification',
                    status TEXT DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    last_run_at TEXT
                );
                """
            )
            conn.commit()
        finally:
            conn.close()

    def insert_memory(
        self, content: str, category: str = "general", embedding: list[float] | None = None
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO memories (content, category, embedding, created_at) VALUES (?, ?, ?, ?)",
                (content, category, json.dumps(embedding) if embedding else None, _utcnow()),
            )
            return _inserted_id(cur)

    def get_all_memories(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, content, category, embedding, created_at FROM memories ORDER BY id DESC"
            ).fetchall()
            return [dict(row) for row in rows]

    def insert_todo(self, title: str, description: str = "", due_at: str | None = None) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO todos (title, description, due_at, created_at) VALUES (?, ?, ?, ?)",
                (title, description, due_at, _utcnow()),
            )
            return _inserted_id(cur)

    def list_todos(self, include_completed: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if include_completed:
                rows = conn.execute(
                    "SELECT * FROM todos ORDER BY completed ASC, due_at ASC, id DESC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM todos WHERE completed = 0 ORDER BY due_at ASC, id DESC"
                ).fetchall()
            return [dict(row) for row in rows]

    def complete_todo(self, todo_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE todos SET completed = 1 WHERE id = ? AND completed = 0", (todo_id,)
            )
            return cur.rowcount > 0

    def get_profile_data(self) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM profile").fetchall()
            if not rows:
                return {}
            return {row["key"]: json.loads(row["value"]) for row in rows}

    def set_profile_field(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO profile (key, value) VALUES (?, ?)",
                (key, json.dumps(value)),
            )

    # --- Calendar ---

    def insert_calendar_event(
        self,
        title: str,
        start_at: str,
        end_at: str | None = None,
        description: str = "",
        location: str = "",
        source: str = "local",
        external_id: str | None = None,
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO calendar_events
                   (title, description, start_at, end_at, location, source, external_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (title, description, start_at, end_at, location, source, external_id, _utcnow()),
            )
            return _inserted_id(cur)

    def list_calendar_events(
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
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def delete_calendar_event(self, event_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
            return cur.rowcount > 0

    # --- Notes ---

    def insert_note(
        self, title: str, slug: str, file_path: str, tags: list[str] | None = None
    ) -> int:
        now = _utcnow()
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO notes (title, slug, file_path, tags, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (title, slug, file_path, json.dumps(tags or []), now, now),
            )
            return _inserted_id(cur)

    def update_note_meta(self, note_id: int, title: str, tags: list[str] | None = None) -> bool:
        with self.connect() as conn:
            if tags is not None:
                cur = conn.execute(
                    "UPDATE notes SET title = ?, tags = ?, updated_at = ? WHERE id = ?",
                    (title, json.dumps(tags), _utcnow(), note_id),
                )
            else:
                cur = conn.execute(
                    "UPDATE notes SET title = ?, updated_at = ? WHERE id = ?",
                    (title, _utcnow(), note_id),
                )
            return cur.rowcount > 0

    def get_note_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM notes WHERE slug = ?", (slug,)).fetchone()
            return dict(row) if row else None

    def get_note_by_id(self, note_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            return dict(row) if row else None

    def list_notes(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM notes ORDER BY updated_at DESC").fetchall()
            return [dict(row) for row in rows]

    def search_notes(self, query: str) -> list[dict[str, Any]]:
        pattern = f"%{query}%"
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notes WHERE title LIKE ? OR tags LIKE ? ORDER BY updated_at DESC",
                (pattern, pattern),
            ).fetchall()
            return [dict(row) for row in rows]

    # --- Scheduled tasks ---

    def insert_scheduled_task(
        self,
        title: str,
        prompt: str,
        run_at: str | None = None,
        cron: str | None = None,
        channel: str = "notification",
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO scheduled_tasks
                   (title, prompt, run_at, cron, channel, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
                (title, prompt, run_at, cron, channel, _utcnow()),
            )
            return _inserted_id(cur)

    def list_scheduled_tasks(self, status: str | None = "pending") -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM scheduled_tasks WHERE status = ? ORDER BY id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM scheduled_tasks ORDER BY id DESC").fetchall()
            return [dict(row) for row in rows]

    def get_scheduled_task(self, task_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM scheduled_tasks WHERE id = ?", (task_id,)).fetchone()
            return dict(row) if row else None

    def claim_scheduled_task(
        self,
        task_id: int,
        claimed_at: str | None = None,
    ) -> dict[str, Any] | None:
        """Atomically claim one pending task for execution.

        Recurring tasks are additionally limited to one claim per UTC minute.
        The scheduler accepts five-field cron expressions, whose smallest
        supported interval is one minute. ``last_run_at`` doubles as the claim
        timestamp so a concurrent scheduler or same-minute retry cannot execute
        the same occurrence again.
        """
        claim_time = claimed_at or _utcnow()
        recurring_not_before = _utc_minute_start(claim_time)
        with self.connect() as conn:
            cur = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = 'running', last_run_at = ?
                   WHERE id = ?
                     AND status = 'pending'
                     AND (
                         cron IS NULL
                         OR cron = ''
                         OR last_run_at IS NULL
                         OR last_run_at < ?
                     )""",
                (claim_time, task_id, recurring_not_before),
            )
            if cur.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM scheduled_tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            return dict(row) if row else None

    def finalize_scheduled_task(
        self,
        task_id: int,
        *,
        succeeded: bool,
        recurring: bool,
    ) -> bool:
        """Finish a claimed task without overwriting cancellation or recovery."""
        if recurring:
            target_status = "pending"
        else:
            target_status = "completed" if succeeded else "failed"
        with self.connect() as conn:
            cur = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = ?
                   WHERE id = ? AND status = 'running'""",
                (target_status, task_id),
            )
            return cur.rowcount == 1

    def recover_interrupted_scheduled_tasks(
        self,
        stale_before: str,
    ) -> list[dict[str, Any]]:
        """Recover expired execution claims conservatively.

        A one-shot action may already have produced its external side effect
        before the process stopped, so it is marked failed for manual review
        instead of being replayed. Recurring tasks return to pending and become
        eligible only for a later cron occurrence.
        """
        recovered: list[dict[str, Any]] = []
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """SELECT * FROM scheduled_tasks
                   WHERE status = 'running'
                     AND (last_run_at IS NULL OR last_run_at < ?)
                   ORDER BY id ASC""",
                (stale_before,),
            ).fetchall()
            for row in rows:
                target_status = "pending" if row["cron"] else "failed"
                cur = conn.execute(
                    """UPDATE scheduled_tasks
                       SET status = ?
                       WHERE id = ?
                         AND status = 'running'
                         AND (last_run_at IS NULL OR last_run_at < ?)""",
                    (target_status, row["id"], stale_before),
                )
                if cur.rowcount == 1:
                    item = dict(row)
                    item["status"] = target_status
                    recovered.append(item)
        return recovered

    def update_scheduled_task_status(
        self, task_id: int, status: str, last_run_at: str | None = None
    ) -> bool:
        with self.connect() as conn:
            if last_run_at:
                cur = conn.execute(
                    "UPDATE scheduled_tasks SET status = ?, last_run_at = ? WHERE id = ?",
                    (status, last_run_at, task_id),
                )
            else:
                cur = conn.execute(
                    "UPDATE scheduled_tasks SET status = ? WHERE id = ?",
                    (status, task_id),
                )
            return cur.rowcount > 0

    def block_scheduled_task(self, task_id: int, expected_status: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = 'blocked'
                   WHERE id = ? AND status = ?""",
                (task_id, expected_status),
            )
            return cur.rowcount == 1

    def cancel_scheduled_task(self, task_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = 'cancelled'
                   WHERE id = ? AND status IN ('pending', 'running', 'blocked')""",
                (task_id,),
            )
            return cur.rowcount == 1
