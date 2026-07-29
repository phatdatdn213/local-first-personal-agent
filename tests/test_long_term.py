"""Tests for long-term memory search."""

from pathlib import Path
from typing import Any

import pytest

from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.todo_request import MAX_SQLITE_ROWID
from src.memory.long_term import LongTermMemory, _cosine_similarity
from src.memory.store import DataStore
from src.tools.builtin.memory_tools import DeleteMemoryTool


class MemoryRows:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.read_count = 0

    def get_all_memories(self) -> list[dict[str, Any]]:
        self.read_count += 1
        return self.rows


class RecordingEmbeddings:
    def __init__(self, result: list[float]) -> None:
        self.result = result
        self.queries: list[str] = []

    async def embed(self, text: str) -> list[float]:
        self.queries.append(text)
        return self.result


def test_cosine_identical():
    vec = [1.0, 0.0, 0.0]
    assert _cosine_similarity(vec, vec) == 1.0


def test_cosine_orthogonal():
    a = [1.0, 0.0]
    b = [0.0, 1.0]
    assert _cosine_similarity(a, b) == 0.0


@pytest.mark.asyncio
async def test_search_skips_embedding_when_no_stored_vector() -> None:
    store = MemoryRows(
        [
            {
                "id": 1,
                "content": "legacy",
                "category": "general",
                "embedding": None,
            }
        ]
    )
    embeddings = RecordingEmbeddings([1.0, 0.0])
    memory = LongTermMemory(store, embeddings)  # type: ignore[arg-type]

    assert await memory.search("query") == []
    assert store.read_count == 1
    assert embeddings.queries == []


@pytest.mark.asyncio
async def test_search_embeds_query_when_stored_vector_exists() -> None:
    store = MemoryRows(
        [
            {
                "id": 7,
                "content": "matching memory",
                "category": "test",
                "embedding": "[1.0, 0.0]",
            }
        ]
    )
    embeddings = RecordingEmbeddings([1.0, 0.0])
    memory = LongTermMemory(store, embeddings)  # type: ignore[arg-type]

    results = await memory.search("query")

    assert embeddings.queries == ["query"]
    assert [(item.id, item.content, item.category, item.score) for item in results] == [
        (7, "matching memory", "test", 1.0)
    ]


@pytest.mark.asyncio
async def test_delete_memory_tool_is_exact_destructive_and_local(
    tmp_path: Path,
) -> None:
    store = DataStore(tmp_path)
    store.initialize()
    memory = LongTermMemory(store, RecordingEmbeddings([1.0, 0.0]))  # type: ignore[arg-type]
    memory_id = await memory.save("Thông tin cần quên")
    tool = DeleteMemoryTool(memory)

    decision = ToolExecutionPolicy().evaluate(tool, {"memory_id": memory_id})

    assert tool.risk_level is RiskLevel.DESTRUCTIVE
    assert tool.approval_scope({"memory_id": memory_id}) == (f"memory:{memory_id}:delete")
    assert decision.outcome is PolicyOutcome.REQUIRE_APPROVAL
    assert decision.allow_always is False
    assert (await tool.execute(memory_id=memory_id)).success is True
    assert (await tool.execute(memory_id=memory_id)).success is False
    assert memory.list_all() == []

    invalid = await tool.execute(memory_id=MAX_SQLITE_ROWID + 1)
    assert invalid.success is False
    assert invalid.error == "memory_id không hợp lệ"
