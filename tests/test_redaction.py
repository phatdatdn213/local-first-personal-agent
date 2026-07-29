"""Sensitive error details must not reach logs or tool outputs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from src.config.settings import Settings
from src.integrations.notifier import send_telegram_notification
from src.mcp.adapter import MCPToolAdapter
from src.mcp.client import MCPClientManager, MCPToolInfo
from src.memory.store import DataStore
from src.services.scheduler import SchedulerService
from src.tools.builtin.web_search import WebSearchTool

SENTINEL = "SECRET-CUSTOMER-SENTINEL"


@pytest.mark.asyncio
async def test_notifier_does_not_log_payload_or_response(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    class Response:
        status_code = 500
        text = SENTINEL

    class Client:
        def __init__(self, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> Client:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def post(self, *args: Any, **kwargs: Any) -> Response:
            return Response()

    monkeypatch.setattr("src.integrations.notifier.httpx.AsyncClient", Client)
    settings = Settings(
        _env_file=None,
        telegram_bot_token="not-a-real-token",
        telegram_notify_chat_id="1",
    )
    caplog.set_level(logging.WARNING)

    await send_telegram_notification(settings, SENTINEL, SENTINEL)

    assert SENTINEL not in caplog.text
    assert "not-a-real-token" not in caplog.text


@pytest.mark.asyncio
async def test_mcp_adapter_redacts_exception():
    class Connection:
        async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
            raise RuntimeError(SENTINEL)

    class Manager(MCPClientManager):
        def get_connection_for_tool(self, full_name: str):
            return Connection(), "tool"

    info = MCPToolInfo(
        server_name="server",
        name="tool",
        description="",
        input_schema={"type": "object", "properties": {}},
        config_fingerprint="fingerprint",
    )
    result = await MCPToolAdapter(info, Manager([])).execute()
    assert not result.success
    assert SENTINEL not in (result.error or "")


@pytest.mark.asyncio
async def test_web_search_redacts_exception(monkeypatch: pytest.MonkeyPatch):
    class BrokenSearch:
        def __enter__(self):
            raise RuntimeError(SENTINEL)

        def __exit__(self, *args: Any) -> None:
            pass

    monkeypatch.setattr("duckduckgo_search.DDGS", BrokenSearch)
    result = await WebSearchTool().execute(query="safe query")
    assert not result.success
    assert SENTINEL not in (result.error or "")


@pytest.mark.asyncio
async def test_scheduler_does_not_log_task_payload_or_exception(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
):
    settings = Settings(_env_file=None, data_dir=tmp_path, scheduler_enabled=False)
    store = DataStore(tmp_path)
    store.initialize()
    scheduler = SchedulerService(store, settings)

    async def broken_notifier(title: str, message: str) -> None:
        raise RuntimeError(SENTINEL)

    scheduler.set_notifier(broken_notifier)
    task_id = store.insert_scheduled_task(
        title=SENTINEL,
        prompt=SENTINEL,
        run_at="2099-01-01T00:00:00+00:00",
    )
    caplog.set_level(logging.ERROR)

    await scheduler._execute_task(task_id)

    assert SENTINEL not in caplog.text
