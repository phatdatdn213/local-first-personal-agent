"""Tests for builtin tools."""

from pathlib import Path

import pytest

from src.config.settings import Settings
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


def test_default_registry_exposes_bounded_local_search(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        read_file_roots=str(tmp_path),
        scheduler_enabled=False,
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
