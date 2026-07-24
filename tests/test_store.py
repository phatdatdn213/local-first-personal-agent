"""Tests for SQLite store."""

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
