"""Tests for todo tools."""

import tempfile
from pathlib import Path
from typing import Any

import pytest

from src.core.approval import (
    PolicyOutcome,
    RiskLevel,
    ToolExecutionPolicy,
)
from src.core.todo_request import MAX_SQLITE_ROWID
from src.memory.store import DataStore
from src.tools.builtin.todo_tools import (
    AddTodoTool,
    ArchiveTodoTool,
    ClearTodoReminderTool,
    CompleteTodoTool,
    DeleteCompletedTodoTool,
    DeleteTodoTool,
    ListTodosTool,
    RestoreArchivedTodoTool,
    SetTodoReminderTool,
)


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


@pytest.mark.asyncio
async def test_archive_delete_and_reminder_tools(tmp_path: Path):
    store = DataStore(tmp_path)
    store.initialize()
    added = await AddTodoTool(store).execute(title="Chuẩn bị họp")
    assert added.success

    ambiguous = await SetTodoReminderTool(store).execute(
        todo_id=1,
        remind_at="2026-08-01T09:45:00",
    )
    assert ambiguous.success is False
    assert "múi giờ" in (ambiguous.error or "")

    changed = await SetTodoReminderTool(store).execute(
        todo_id=1,
        remind_at="2026-08-01T09:45:00+07:00",
    )
    assert changed.success
    active = await ListTodosTool(store).execute()
    assert "nhắc:" in active.output
    assert (await ClearTodoReminderTool(store).execute(todo_id=1)).success

    delete = DeleteCompletedTodoTool(store)
    assert delete.risk_level is RiskLevel.DESTRUCTIVE
    delete_decision = ToolExecutionPolicy().evaluate(
        delete,
        {"todo_id": 1},
    )
    assert delete_decision.outcome is PolicyOutcome.REQUIRE_APPROVAL
    assert delete_decision.allow_always is False
    assert (await delete.execute(todo_id=1)).success is False

    assert (await CompleteTodoTool(store).execute(todo_id=1)).success
    assert (await ArchiveTodoTool(store).execute(todo_id=1)).success
    archived = await ListTodosTool(store).execute(
        include_completed=True,
        include_archived=True,
    )
    assert "▣ #1" in archived.output
    assert (await RestoreArchivedTodoTool(store).execute(todo_id=1)).success
    assert (await delete.execute(todo_id=1)).success
    assert store.list_todos(status="all") == []


@pytest.mark.asyncio
async def test_delete_todo_handles_all_statuses_and_requires_one_time_approval(
    tmp_path: Path,
) -> None:
    store = DataStore(tmp_path)
    store.initialize()
    active_id = store.insert_todo(
        "Đang làm",
        remind_at="2026-08-01T09:00:00+07:00",
    )
    completed_id = store.insert_todo("Đã xong")
    assert store.complete_todo(completed_id)

    tool = DeleteTodoTool(store)
    decision = ToolExecutionPolicy().evaluate(tool, {"todo_id": active_id})

    assert tool.risk_level is RiskLevel.DESTRUCTIVE
    assert tool.approval_scope({"todo_id": active_id}) == f"todo:{active_id}:delete"
    assert decision.outcome is PolicyOutcome.REQUIRE_APPROVAL
    assert decision.allow_always is False
    assert (await tool.execute(todo_id=active_id)).success is True
    assert (await tool.execute(todo_id=completed_id)).success is True
    assert (await tool.execute(todo_id=completed_id)).success is False
    assert store.list_todos(status="all") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "todo_id",
    (None, False, True, "1", 1.0, 0, -1, MAX_SQLITE_ROWID + 1),
)
async def test_delete_todo_rejects_non_integer_or_out_of_rowid_domain(
    todo_id: Any,
) -> None:
    store = RecordingCompleteStore()
    tool = DeleteTodoTool(store)  # type: ignore[arg-type]

    result = await tool.execute(todo_id=todo_id)

    assert result.success is False
    assert result.error == "todo_id không hợp lệ"


class RecordingCompleteStore:
    def __init__(self, *, found: bool = True) -> None:
        self.found = found
        self.calls: list[int] = []

    def complete_todo(self, todo_id: int) -> bool:
        self.calls.append(todo_id)
        return self.found


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "todo_id",
    (None, False, True, "1", 1.0, 0, -1, MAX_SQLITE_ROWID + 1),
)
async def test_complete_todo_rejects_non_integer_or_out_of_rowid_domain(
    todo_id: Any,
) -> None:
    store = RecordingCompleteStore()
    tool = CompleteTodoTool(store)  # type: ignore[arg-type]

    result = await tool.execute(todo_id=todo_id)

    assert result.success is False
    assert result.error == "todo_id không hợp lệ"
    assert store.calls == []


@pytest.mark.asyncio
async def test_complete_todo_passes_valid_id_without_coercion() -> None:
    store = RecordingCompleteStore()
    tool = CompleteTodoTool(store)  # type: ignore[arg-type]

    result = await tool.execute(todo_id=MAX_SQLITE_ROWID)

    assert result.success is True
    assert store.calls == [MAX_SQLITE_ROWID]


@pytest.mark.asyncio
async def test_complete_todo_missing_message_does_not_claim_row_absent() -> None:
    store = RecordingCompleteStore(found=False)
    tool = CompleteTodoTool(store)  # type: ignore[arg-type]

    result = await tool.execute(todo_id=7)

    assert result.success is False
    assert result.error == "Không tìm thấy việc chưa hoàn thành #7"
    assert store.calls == [7]
