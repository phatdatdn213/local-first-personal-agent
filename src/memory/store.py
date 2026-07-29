"""Stable SQLite data-store facade."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from src.memory.repositories import (
    CalendarRepository,
    MemoryRepository,
    MorningBriefingRepository,
    NoteRepository,
    ProfileRepository,
    ScheduledTaskRepository,
    TodoRepository,
)


class DataStore:
    """Own SQLite lifecycle while delegating domain operations to repositories."""

    def __init__(self, data_dir: Path) -> None:
        self.db_path = data_dir / "assistant.db"
        self._memories = MemoryRepository(lambda: self.connect())
        self._morning_briefings = MorningBriefingRepository(lambda: self.connect())
        self._todos = TodoRepository(lambda: self.connect())
        self._profile = ProfileRepository(lambda: self.connect())
        self._calendar = CalendarRepository(lambda: self.connect())
        self._notes = NoteRepository(lambda: self.connect())
        self._scheduled_tasks = ScheduledTaskRepository(lambda: self.connect())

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

                CREATE TABLE IF NOT EXISTS todo_metadata (
                    todo_id INTEGER PRIMARY KEY,
                    archived_at TEXT,
                    remind_at TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_todo_metadata_remind_at
                ON todo_metadata(remind_at);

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

                CREATE TABLE IF NOT EXISTS morning_briefings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    local_date TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    event_count INTEGER NOT NULL,
                    upcoming_count INTEGER NOT NULL,
                    first_upcoming_at TEXT,
                    events_json TEXT NOT NULL,
                    notification_status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    notified_at TEXT,
                    UNIQUE(local_date, timezone)
                );

                CREATE INDEX IF NOT EXISTS idx_morning_briefings_date
                ON morning_briefings(local_date DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()

    def insert_memory(
        self, content: str, category: str = "general", embedding: list[float] | None = None
    ) -> int:
        return self._memories.insert(content, category, embedding)

    def get_all_memories(self) -> list[dict[str, Any]]:
        return self._memories.list_all()

    def delete_memory(self, memory_id: int) -> bool:
        return self._memories.delete(memory_id)

    def insert_todo(
        self,
        title: str,
        description: str = "",
        due_at: str | None = None,
        remind_at: str | None = None,
    ) -> int:
        return self._todos.insert(title, description, due_at, remind_at)

    def list_todos(
        self,
        include_completed: bool = False,
        include_archived: bool = False,
        *,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        return self._todos.list(
            include_completed,
            include_archived,
            status=status,
        )

    def complete_todo(self, todo_id: int) -> bool:
        return self._todos.complete(todo_id)

    def archive_todo(self, todo_id: int) -> bool:
        return self._todos.archive(todo_id)

    def restore_archived_todo(self, todo_id: int) -> bool:
        return self._todos.restore_archived(todo_id)

    def delete_completed_todo(self, todo_id: int) -> bool:
        return self._todos.delete_completed(todo_id)

    def delete_todo(self, todo_id: int) -> bool:
        return self._todos.delete(todo_id)

    def set_todo_reminder(self, todo_id: int, remind_at: str) -> bool:
        return self._todos.set_reminder(todo_id, remind_at)

    def clear_todo_reminder(self, todo_id: int) -> bool:
        return self._todos.clear_reminder(todo_id)

    def get_profile_data(self) -> dict[str, Any]:
        return self._profile.get_all()

    def set_profile_field(self, key: str, value: Any) -> None:
        self._profile.set_field(key, value)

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
        return self._calendar.insert(
            title,
            start_at,
            end_at,
            description,
            location,
            source,
            external_id,
        )

    def list_calendar_events(
        self, start_from: str | None = None, start_to: str | None = None
    ) -> list[dict[str, Any]]:
        return self._calendar.list(start_from, start_to)

    def delete_calendar_event(self, event_id: int) -> bool:
        return self._calendar.delete(event_id)

    # --- Morning briefings ---

    def insert_morning_briefing_if_absent(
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
        return self._morning_briefings.insert_if_absent(
            local_date=local_date,
            timezone_name=timezone_name,
            events=events,
            event_count=event_count,
            upcoming_count=upcoming_count,
            first_upcoming_at=first_upcoming_at,
            created_at=created_at,
        )

    def mark_morning_briefing_notification(
        self,
        briefing_id: int,
        *,
        status: str,
        notified_at: str | None,
    ) -> bool:
        return self._morning_briefings.mark_notification_result(
            briefing_id,
            status=status,
            notified_at=notified_at,
        )

    def get_morning_briefing(
        self,
        local_date: str,
        timezone_name: str,
    ) -> dict[str, Any] | None:
        return self._morning_briefings.get_by_date(local_date, timezone_name)

    def list_morning_briefings(self, limit: int = 30) -> list[dict[str, Any]]:
        return self._morning_briefings.list_recent(limit)

    # --- Notes ---

    def insert_note(
        self, title: str, slug: str, file_path: str, tags: list[str] | None = None
    ) -> int:
        return self._notes.insert(title, slug, file_path, tags)

    def update_note_meta(self, note_id: int, title: str, tags: list[str] | None = None) -> bool:
        return self._notes.update_meta(note_id, title, tags)

    def get_note_by_slug(self, slug: str) -> dict[str, Any] | None:
        return self._notes.get_by_slug(slug)

    def get_note_by_id(self, note_id: int) -> dict[str, Any] | None:
        return self._notes.get_by_id(note_id)

    def list_notes(self) -> list[dict[str, Any]]:
        return self._notes.list_all()

    def search_notes(self, query: str) -> list[dict[str, Any]]:
        return self._notes.search(query)

    def delete_note(self, note_id: int) -> bool:
        return self._notes.delete(note_id)

    # --- Scheduled tasks ---

    def insert_scheduled_task(
        self,
        title: str,
        prompt: str,
        run_at: str | None = None,
        cron: str | None = None,
        channel: str = "notification",
    ) -> int:
        return self._scheduled_tasks.insert(title, prompt, run_at, cron, channel)

    def list_scheduled_tasks(self, status: str | None = "pending") -> list[dict[str, Any]]:
        return self._scheduled_tasks.list_all(status)

    def get_scheduled_task(self, task_id: int) -> dict[str, Any] | None:
        return self._scheduled_tasks.get(task_id)

    def claim_scheduled_task(
        self,
        task_id: int,
        claimed_at: str | None = None,
    ) -> dict[str, Any] | None:
        """Atomically claim one pending task for execution."""
        return self._scheduled_tasks.claim(task_id, claimed_at)

    def finalize_scheduled_task(
        self,
        task_id: int,
        *,
        succeeded: bool,
        recurring: bool,
    ) -> bool:
        """Finish a claimed task without overwriting cancellation or recovery."""
        return self._scheduled_tasks.finalize(
            task_id,
            succeeded=succeeded,
            recurring=recurring,
        )

    def recover_interrupted_scheduled_tasks(
        self,
        stale_before: str,
    ) -> list[dict[str, Any]]:
        """Recover expired execution claims conservatively."""
        return self._scheduled_tasks.recover_interrupted(stale_before)

    def update_scheduled_task_status(
        self, task_id: int, status: str, last_run_at: str | None = None
    ) -> bool:
        return self._scheduled_tasks.update_status(task_id, status, last_run_at)

    def block_scheduled_task(self, task_id: int, expected_status: str) -> bool:
        return self._scheduled_tasks.block(task_id, expected_status)

    def cancel_scheduled_task(self, task_id: int) -> bool:
        return self._scheduled_tasks.cancel(task_id)

    def delete_terminal_scheduled_task(self, task_id: int) -> bool:
        return self._scheduled_tasks.delete_terminal(task_id)
