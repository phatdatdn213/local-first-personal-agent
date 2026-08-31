"""Tests for builtin tools."""

import json
from pathlib import Path

import pytest

from src.config.settings import Settings
from src.core.approval import RiskLevel
from src.llm.embeddings import EmbeddingProvider
from src.memory.long_term import LongTermMemory
from src.memory.profile import ProfileStore
from src.memory.store import DataStore
from src.tools.builtin.echo import EchoTool
from src.tools.builtin.get_time import GetTimeTool
from src.tools.builtin.search_local_files import SearchLocalFilesTool
from src.tools.registry import ToolRegistry, create_default_registry


@pytest.mark.asyncio
async def test_echo_tool():
    tool = EchoTool()
    result = await tool.execute(text="hello")
    assert result.success
    assert result.output == "hello"


@pytest.mark.asyncio
async def test_get_time_tool():
    tool = GetTimeTool()
    result = await tool.execute()
    assert result.success
    assert "Asia/Ho_Chi_Minh" in result.output


def test_registry_rejects_tool_name_collision():
    registry = ToolRegistry()
    registry.register(EchoTool())
    with pytest.raises(ValueError, match="bị trùng"):
        registry.register(EchoTool())


@pytest.mark.asyncio
async def test_default_registry_exposes_bounded_local_search(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        read_file_roots=str(tmp_path),
        scheduler_enabled=False,
        tool_result_max_chars=500,
    )
    store = DataStore(settings.data_dir)
    store.initialize()
    profile = ProfileStore(store)
    memory = LongTermMemory(
        store,
        EmbeddingProvider(api_key="offline-test", base_url=settings.ollama_base_url),
    )

    registry = create_default_registry(settings, store, memory, profile)

    tool = registry.get("search_local_files")
    assert isinstance(tool, SearchLocalFilesTool)
    for destructive_name in (
        "delete_todo",
        "delete_note",
        "delete_memory",
        "delete_calendar_event",
    ):
        destructive_tool = registry.get(destructive_name)
        assert destructive_tool is not None
        assert destructive_tool.risk_level is RiskLevel.DESTRUCTIVE
        assert destructive_tool.routing_fallback_enabled is False

    for index in range(20):
        (tmp_path / f"match-{index:02d}.txt").write_text(
            f"needle {'x' * 300}",
            encoding="utf-8",
        )
    result = await tool.execute(query="needle", max_results=20)

    assert result.success
    assert result.truncated is True
    assert len(result.output) <= settings.tool_result_max_chars
    assert all(json.loads(line) for line in result.output.splitlines())
