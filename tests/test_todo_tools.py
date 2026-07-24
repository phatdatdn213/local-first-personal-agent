"""Tests for todo tools."""

import tempfile
from pathlib import Path

import pytest

from src.memory.store import DataStore
from src.tools.builtin.todo_tools import AddTodoTool, CompleteTodoTool, ListTodosTool


@pytest.mark.asyncio
async def test_todo_tools():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        add = AddTodoTool(store)
        lst = ListTodosTool(store)
        done = CompleteTodoTool(store)

        result = await add.execute(title="Gọi điện")
        assert result.success
        assert "Đã thêm" in result.output

        listed = await lst.execute()
        assert "Gọi điện" in listed.output

        completed = await done.execute(todo_id=1)
        assert completed.success

        empty = await lst.execute()
        assert "Không có việc" in empty.output
