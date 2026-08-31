"""Tests for SQLite store."""

import sqlite3
import tempfile
from pathlib import Path

import pytest

from src.memory.store import DataStore


def test_todo_lifecycle():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        todo_id = store.insert_todo("Mua sữa", description="2 hộp")
        assert todo_id == 1

        todos = store.list_todos()
        assert len(todos) == 1
        assert todos[0]["title"] == "Mua sữa"

        assert store.complete_todo(todo_id)
        assert store.list_todos() == []
        assert len(store.list_todos(include_completed=True)) == 1


def test_todo_archive_delete_and_reminder_lifecycle(tmp_path: Path):
    store = DataStore(tmp_path)
    store.initialize()
    todo_id = store.insert_todo(
        "Viết báo cáo",
        due_at="2026-08-01T17:00:00+07:00",
        remind_at="2026-08-01T16:30:00+07:00",
    )

    active = store.list_todos(status="active")
    assert active[0]["status"] == "active"
    assert active[0]["remind_at"] == "2026-08-01T16:30:00+07:00"
    assert store.archive_todo(todo_id) is False
    assert store.delete_completed_todo(todo_id) is False

    assert store.set_todo_reminder(todo_id, "2026-08-01T16:45:00+07:00")
    assert store.list_todos(status="active")[0]["remind_at"].endswith("16:45:00+07:00")
    assert store.clear_todo_reminder(todo_id)
    assert store.list_todos(status="active")[0]["remind_at"] is None

    assert store.complete_todo(todo_id)
    assert store.set_todo_reminder(todo_id, "2026-08-01T16:45:00+07:00") is False
    assert store.list_todos(status="completed")[0]["id"] == todo_id
    assert store.archive_todo(todo_id)
    assert store.archive_todo(todo_id) is False
    assert store.list_todos(status="completed") == []
    assert store.list_todos(status="archived")[0]["id"] == todo_id

    assert store.restore_archived_todo(todo_id)
    assert store.restore_archived_todo(todo_id) is False
    assert store.list_todos(status="completed")[0]["id"] == todo_id
    assert store.delete_completed_todo(todo_id)
    assert store.delete_completed_todo(todo_id) is False
    assert store.list_todos(status="all") == []


def test_delete_todo_accepts_active_status_and_removes_reminder_metadata(
    tmp_path: Path,
) -> None:
    store = DataStore(tmp_path)
    store.initialize()
    todo_id = store.insert_todo(
        "Xóa việc đang làm",
        remind_at="2026-08-01T09:00:00+07:00",
    )

    assert store.delete_todo(todo_id) is True
    assert store.delete_todo(todo_id) is False
    assert store.list_todos(status="all") == []

    with sqlite3.connect(store.db_path) as connection:
        metadata = connection.execute(
            "SELECT 1 FROM todo_metadata WHERE todo_id = ?",
            (todo_id,),
        ).fetchone()
    assert metadata is None


def test_memory_delete_fails_closed_for_unknown_id(tmp_path: Path) -> None:
    store = DataStore(tmp_path)
    store.initialize()
    memory_id = store.insert_memory("Chỉ lưu local", embedding=[1.0, 0.0])

    assert store.delete_memory(memory_id) is True
    assert store.delete_memory(memory_id) is False
    assert store.get_all_memories() == []


def test_profile_storage():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        store.set_profile_field("name", "Minh")
        data = store.get_profile_data()
        assert data["name"] == "Minh"


def test_store_initialization_is_explicit(tmp_path: Path):
    data_dir = tmp_path / "new-data"
    store = DataStore(data_dir)
    assert not data_dir.exists()
    with pytest.raises(RuntimeError, match="chưa được khởi tạo"):
        store.list_todos()

    store.initialize()
    assert store.db_path.exists()


def test_repositories_resolve_the_current_connection_factory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    store = DataStore(tmp_path)
    store.initialize()
    original_connect = store.connect
    connection_calls = 0

    def tracked_connect():
        nonlocal connection_calls
        connection_calls += 1
        return original_connect()

    monkeypatch.setattr(store, "connect", tracked_connect)

    assert store.get_all_memories() == []
    assert connection_calls == 1


def test_initialize_adds_todo_metadata_to_existing_database(tmp_path: Path):
    database = tmp_path / "assistant.db"
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """CREATE TABLE todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                due_at TEXT,
                completed INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )"""
        )
        connection.commit()
    finally:
        connection.close()

    store = DataStore(tmp_path)
    store.initialize()

    connection = sqlite3.connect(database)
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        connection.close()
    assert "todo_metadata" in tables


def test_initialize_adds_morning_briefing_storage_to_existing_database(
    tmp_path: Path,
) -> None:
    store = DataStore(tmp_path)
    store.initialize()

    connection = sqlite3.connect(store.db_path)
    try:
        connection.execute("DROP TABLE morning_briefings")
        connection.commit()
    finally:
        connection.close()

    store.initialize()
    created = store.insert_morning_briefing_if_absent(
        local_date="2026-07-27",
        timezone_name="Asia/Ho_Chi_Minh",
        events=[],
        event_count=0,
        upcoming_count=0,
        first_upcoming_at=None,
        created_at="2026-07-27T00:00:00+00:00",
    )

    assert created is not None
    assert store.list_morning_briefings()[0]["local_date"] == "2026-07-27"
