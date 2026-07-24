"""Tests for builtin tools."""

import pytest

from src.tools.builtin.echo import EchoTool
from src.tools.builtin.get_time import GetTimeTool
from src.tools.registry import ToolRegistry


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
