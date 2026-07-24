"""Telegram reuses the bounded shared session runtime without optional SDK."""

from pathlib import Path

import pytest

from src.config.settings import Settings
from src.integrations.telegram_bot import TelegramBotApp


class FakeSessionAgent:
    def __init__(self) -> None:
        self.pending_approvals: list[dict] = []
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class FakeRootAgent:
    def __init__(self) -> None:
        self.children: list[FakeSessionAgent] = []
        self.closed = False

    def fork_session(self, session_ref: str) -> FakeSessionAgent:
        child = FakeSessionAgent()
        self.children.append(child)
        return child

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_telegram_sessions_are_bounded_and_recreated_after_eviction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = FakeRootAgent()

    async def fake_create_agent(settings: Settings):
        return root

    monkeypatch.setattr("src.integrations.telegram_bot.create_agent", fake_create_agent)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        session_max_count=1,
    )
    bot = TelegramBotApp(settings)

    async with bot._lease_agent(10) as first:
        first_identity = id(first)
    async with bot._lease_agent(20) as second:
        assert id(second) != first_identity
    async with bot._lease_agent(10) as recreated:
        assert id(recreated) not in {first_identity, id(second)}

    assert len(root.children) == 3
    assert root.children[0].closed
    assert root.children[1].closed
    await bot.close()
    assert root.closed
