"""Tests for scheduled tasks store."""

import tempfile
from pathlib import Path

import pytest

from src.memory.store import DataStore


def test_scheduled_tasks_crud():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        task_id = store.insert_scheduled_task(
            title="Nhắc uống nước",
            prompt="Uống nước đi!",
            run_at="2030-01-01T09:00:00+07:00",
        )
        assert task_id == 1

        tasks = store.list_scheduled_tasks()
        assert len(tasks) == 1
        assert tasks[0]["title"] == "Nhắc uống nước"

        assert store.cancel_scheduled_task(task_id)
        cancelled = store.get_scheduled_task(task_id)
        assert cancelled is not None
        assert cancelled["status"] == "cancelled"


@pytest.mark.parametrize("terminal_status", ("cancelled", "completed", "failed"))
def test_scheduled_task_hard_delete_accepts_terminal_status_only(
    tmp_path: Path,
    terminal_status: str,
) -> None:
    store = DataStore(tmp_path)
    store.initialize()
    task_id = store.insert_scheduled_task(
        title="Lịch sử",
        prompt="Không được chạy lại",
        run_at="2030-01-01T09:00:00+07:00",
    )

    assert store.delete_terminal_scheduled_task(task_id) is False
    assert store.update_scheduled_task_status(task_id, terminal_status)
    assert store.delete_terminal_scheduled_task(task_id) is True
    assert store.delete_terminal_scheduled_task(task_id) is False
    assert store.get_scheduled_task(task_id) is None
