"""Stable SQLite data-store facade."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from src.core.todo_request import FoodRepeatRule, TodoRepeatInterval
from src.memory.repositories import (
    ActivityRepository,
    CalendarRepository,
    InboxRepository,
    MemoryRepository,
    MorningBriefingRepository,
    NoteRepository,
    ProfileRepository,
    ProjectRepository,
    ScheduledTaskRepository,
    TodoRepository,
)


class DataStore:
    """Own SQLite lifecycle while delegating domain operations to repositories."""

    def __init__(self, data_dir: Path) -> None:
        self.db_path = data_dir / "assistant.db"
        self._activities = ActivityRepository(lambda: self.connect())
        self._memories = MemoryRepository(lambda: self.connect())
        self._morning_briefings = MorningBriefingRepository(lambda: self.connect())
        self._todos = TodoRepository(lambda: self.connect())
        self._profile = ProfileRepository(lambda: self.connect())
        self._projects = ProjectRepository(lambda: self.connect())
        self._calendar = CalendarRepository(lambda: self.connect())
        self._inbox = InboxRepository(lambda: self.connect())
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

    def search_memories_literal(self, query: str, *, limit: int) -> list[dict[str, Any]]:
        return self._memories.search_literal(query, limit=limit)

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

    def get_todo(self, todo_id: int) -> dict[str, Any] | None:
        return self._todos.get(todo_id)

    def start_daily_todo(
        self, title: str, description: str, day: str, interval: TodoRepeatInterval = "daily",
        repeat_on: int | None = None,
    ) -> int:
        return self._todos.start_daily(title, description, day, interval, repeat_on)

    def todo_repeat_rules(self) -> list[dict[str, Any]]:
        return self._todos.repeat_rules()

    def food_repeat_rules(self) -> list[dict[str, Any]]:
        return self._todos.food_repeat_rules()

    def save_food_repeat(self, rule: FoodRepeatRule, day: str, expected: dict[str, Any] | None) -> None:
        self._todos.start_daily(
            rule.title, rule.description, day, rule.interval,
            1 if rule.interval == "monthly" else None,
            food_rule=rule, expected_food_rule=expected,
        )

    def stop_todo_repeat_rule(self, rule_id: int) -> bool:
        return self._todos.stop_repeat_rule(rule_id)

    def todo_repeat_intervals(self) -> dict[int, str]:
        return self._todos.repeat_intervals()

    def apply_food_todo_group(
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
        return self._todos.apply_food_group(
            booking=booking,
            legacy_marker=legacy_marker,
            previous=previous,
            next_title=next_title,
            next_marker=next_marker,
            next_due=next_due,
            project_id=project_id,
            bind=bind,
        )

    def daily_todo_rule_ids(self) -> set[int]:
        return self._todos.daily_rule_ids()

    def stop_daily_todo(self, todo_id: int) -> bool:
        return self._todos.stop_daily(todo_id)

    def refresh_daily_todos(self, day: str) -> None:
        self._todos.refresh_daily(day)

    def insert_todo_unique_description(
        self,
        title: str,
        description: str,
        due_at: str | None = None,
        remind_at: str | None = None,
    ) -> int | None:
        return self._todos.insert_unique_description(title, description, due_at, remind_at)

    def find_todo_description(self, description: str) -> dict[str, Any] | None:
        return self._todos.find_description(description)

    def reschedule_linked_todo(self, todo_id: int, description: str, **values: Any) -> bool:
        return self._todos.reschedule_linked(todo_id, description, **values)

    def has_todo_description(self, description: str) -> bool:
        return self._todos.has_description(description)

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

    def update_active_todo_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._todos.update_active_if_matches(todo_id, **values)

    def complete_todo_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._todos.complete_if_matches(todo_id, **values)

    def archive_todo_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._todos.archive_if_matches(todo_id, **values)

    def restore_todo_if_matches(self, todo_id: int, **values: Any) -> bool:
        return self._todos.restore_if_matches(todo_id, **values)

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

    # --- Activity History (requires explicit activity_history v1 migration) ---

    def activity_focus_exists(self, session_id: str) -> bool:
        return self._activities.focus_exists(session_id)

    def insert_focus_session(self, values: dict[str, Any]) -> bool:
        return self._activities.insert_focus(values)

    def set_daily_focus_target(
        self,
        local_date: str,
        timezone: str,
        target_sessions: int,
    ) -> bool:
        return self._activities.set_daily_target(local_date, timezone, target_sessions)

    def get_daily_focus_target(self, local_date: str, timezone: str) -> tuple[int, str] | None:
        return self._activities.get_daily_target(local_date, timezone)

    def clear_daily_focus_target(
        self, local_date: str, timezone: str, target_sessions: int, updated_at: str
    ) -> bool:
        return self._activities.clear_daily_target(
            local_date, timezone, target_sessions, updated_at
        )

    def get_activity_review_inputs(
        self,
        *,
        timezone: str,
        start_date: str,
        end_date: str,
        row_limit: int,
    ) -> dict[str, Any]:
        return self._activities.review_inputs(
            timezone=timezone,
            start_date=start_date,
            end_date=end_date,
            row_limit=row_limit,
        )

    # --- Projects & Goals (requires explicit projects_goals v1 migration) ---

    def list_projects(
        self,
        *,
        status: str | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        return self._projects.list(status=status, limit=limit, offset=offset)

    def get_project(self, project_id: int) -> dict[str, Any] | None:
        return self._projects.get(project_id)

    def find_unique_project_id(
        self, *, title: str, data_class: str, active_only: bool = False
    ) -> int | None:
        return self._projects.find_unique_id(
            title=title, data_class=data_class, active_only=active_only
        )

    def get_project_page(
        self,
        project_id: int,
        *,
        milestone_limit: int,
        milestone_offset: int,
        todo_limit: int,
        todo_offset: int,
    ) -> dict[str, Any] | None:
        return self._projects.get_page(
            project_id,
            milestone_limit=milestone_limit,
            milestone_offset=milestone_offset,
            todo_limit=todo_limit,
            todo_offset=todo_offset,
        )

    def insert_project(
        self,
        *,
        title: str,
        goal: str,
        description: str,
        due_at: str | None,
        data_class: str = "local_only",
    ) -> int:
        return self._projects.create(
            title=title,
            goal=goal,
            description=description,
            due_at=due_at,
            data_class=data_class,
        )

    def update_project(
        self,
        project_id: int,
        *,
        title: str,
        goal: str,
        description: str,
        due_at: str | None,
        expected_updated_at: str | None = None,
    ) -> bool:
        return self._projects.update(
            project_id,
            title=title,
            goal=goal,
            description=description,
            due_at=due_at,
            expected_updated_at=expected_updated_at,
        )

    def change_project_status(
        self,
        project_id: int,
        *,
        from_statuses: tuple[str, ...],
        to_status: str,
        expected_updated_at: str | None = None,
    ) -> bool:
        return self._projects.change_status(
            project_id,
            from_statuses=from_statuses,
            to_status=to_status,
            expected_updated_at=expected_updated_at,
        )

    def change_project_data_class(
        self,
        project_id: int,
        *,
        data_class: str,
        expected_updated_at: str | None = None,
    ) -> bool:
        return self._projects.change_data_class(
            project_id,
            data_class=data_class,
            expected_updated_at=expected_updated_at,
        )

    def insert_project_milestone(
        self,
        project_id: int,
        *,
        title: str,
        sequence: int,
        due_at: str | None,
        expected_updated_at: str | None = None,
    ) -> int | None:
        return self._projects.create_milestone(
            project_id,
            title=title,
            sequence=sequence,
            due_at=due_at,
            expected_updated_at=expected_updated_at,
        )

    def change_project_milestone_status(
        self,
        project_id: int,
        milestone_id: int,
        *,
        from_status: str,
        to_status: str,
        expected_updated_at: str | None = None,
    ) -> bool:
        return self._projects.change_milestone_status(
            project_id,
            milestone_id,
            from_status=from_status,
            to_status=to_status,
            expected_updated_at=expected_updated_at,
        )

    def link_todo_to_project(
        self,
        project_id: int,
        todo_id: int,
        milestone_id: int | None,
        *,
        expected_updated_at: str | None = None,
    ) -> bool:
        return self._projects.link_todo(
            project_id,
            todo_id,
            milestone_id,
            expected_updated_at=expected_updated_at,
        )

    # --- Local Inbox (requires explicit local_inbox v1 migration) ---

    def list_inbox_items(
        self,
        *,
        state: str | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        return self._inbox.list(state=state, limit=limit, offset=offset)

    def get_inbox_item(self, item_id: int) -> dict[str, Any] | None:
        return self._inbox.get(item_id)

    def capture_inbox_item(self, *, input_type: str, content: str) -> int:
        return self._inbox.capture(input_type=input_type, content=content)

    def transition_inbox_item(
        self,
        item_id: int,
        *,
        content: str,
        source: str,
        target: str,
    ) -> bool:
        return self._inbox.transition(
            item_id,
            content=content,
            source=source,
            target=target,
        )

    def convert_inbox_to_todo(self, item_id: int, **values: Any) -> int | None:
        return self._inbox.convert_to_todo(item_id, **values)

    def convert_inbox_to_project_link(
        self,
        item_id: int,
        *,
        content: str,
        project_id: int,
        project_title: str,
    ) -> bool:
        return self._inbox.convert_to_project_link(
            item_id,
            content=content,
            project_id=project_id,
            project_title=project_title,
        )

    def convert_inbox_to_note(
        self,
        item_id: int,
        *,
        content: str,
        title: str,
        slug: str,
        file_path: str,
        tags: list[str],
    ) -> int | None:
        return self._inbox.convert_to_note(
            item_id,
            content=content,
            title=title,
            slug=slug,
            file_path=file_path,
            tags=tags,
        )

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

    def list_calendar_event_page(
        self,
        *,
        start_from: str,
        start_to: str,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]:
        return self._calendar.list_page(
            start_from=start_from,
            start_to=start_to,
            limit=limit,
            offset=offset,
        )

    def delete_calendar_event(self, event_id: int) -> bool:
        return self._calendar.delete(event_id)

    def get_calendar_event(self, event_id: int) -> dict[str, Any] | None:
        return self._calendar.get(event_id)

    def update_local_calendar_event_if_matches(self, event_id: int, **values: Any) -> bool:
        return self._calendar.update_local_if_matches(event_id, **values)

    def delete_local_calendar_event_if_matches(self, event_id: int, **values: Any) -> bool:
        return self._calendar.delete_local_if_matches(event_id, **values)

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

    def list_note_page(self, *, limit: int, offset: int) -> list[dict[str, Any]]:
        return self._notes.list_page(limit=limit, offset=offset)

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
