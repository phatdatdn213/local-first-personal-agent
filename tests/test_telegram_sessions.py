"""Telegram reuses the bounded shared session runtime without optional SDK."""

from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
import sys
from typing import AsyncIterator

import pytest

from src.config.settings import Settings
from src.core.types import DataClassification, SessionMode
from src.integrations.telegram_bot import (
    EXTERNAL_CHANNEL_WARNING,
    EXTERNAL_OUTPUT_BLOCKED,
    TelegramBotApp,
    parse_approval_callback,
    parse_public_request,
)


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


class FakeChat:
    def __init__(self) -> None:
        self.actions: list[str] = []

    async def send_action(self, action: str) -> None:
        self.actions.append(action)


class FakeMessage:
    def __init__(self, text: str) -> None:
        self.text = text
        self.chat = FakeChat()
        self.replies: list[str] = []
        self.reply_markups: list[object | None] = []

    async def reply_text(self, text: str, **kwargs: object) -> None:
        self.replies.append(text)
        self.reply_markups.append(kwargs.get("reply_markup"))


class FakeTelegramUpdate:
    def __init__(self, text: str, user_id: int = 7, chat_id: int = 70) -> None:
        self.effective_user = SimpleNamespace(id=user_id)
        self.effective_chat = SimpleNamespace(id=chat_id)
        self.message = FakeMessage(text)
        self.callback_query = None


class FakeCallbackQuery:
    def __init__(self, data: str) -> None:
        self.data = data
        self.answers: list[tuple[str | None, bool]] = []
        self.edits: list[tuple[str, object | None]] = []

    async def answer(
        self,
        text: str | None = None,
        *,
        show_alert: bool = False,
    ) -> None:
        self.answers.append((text, show_alert))

    async def edit_message_text(
        self,
        text: str,
        *,
        reply_markup: object | None = None,
    ) -> None:
        self.edits.append((text, reply_markup))


def _install_fake_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    class InlineKeyboardButton:
        def __init__(self, text: str, *, callback_data: str) -> None:
            self.text = text
            self.callback_data = callback_data

    class InlineKeyboardMarkup:
        def __init__(self, rows: list[list[InlineKeyboardButton]]) -> None:
            self.inline_keyboard = rows

    module = ModuleType("telegram")
    module.Update = FakeTelegramUpdate  # type: ignore[attr-defined]
    module.InlineKeyboardButton = InlineKeyboardButton  # type: ignore[attr-defined]
    module.InlineKeyboardMarkup = InlineKeyboardMarkup  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "telegram", module)


def test_parse_public_request_is_explicit_and_bounded_to_command_args():
    assert parse_public_request(["thời", "tiết", "Hà Nội"]) == "thời tiết Hà Nội"
    assert parse_public_request([]) is None
    assert parse_public_request(["   "]) is None
    assert parse_public_request("public text without command routing") is None
    assert parse_public_request(["safe", 1]) is None


def test_approval_callback_parser_accepts_only_bounded_opaque_ids():
    action_id = "a" * 32
    assert parse_approval_callback(f"approval:once:{action_id}") == (
        "once",
        action_id,
    )
    assert parse_approval_callback(f"approval:always:{action_id}") == (
        "always",
        action_id,
    )
    assert parse_approval_callback(f"approval:reject:{action_id}") == (
        "reject",
        action_id,
    )
    assert parse_approval_callback("approval:once:visible-tool-name") is None
    assert parse_approval_callback(f"approval:execute:{action_id}") is None


@pytest.mark.asyncio
async def test_start_warns_that_telegram_accepts_only_confirmed_public_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    update = FakeTelegramUpdate("/start")

    await bot._handle_start(update, object())

    assert len(update.message.replies) == 1
    assert "file công ty" in update.message.replies[0]
    assert "dữ liệu khách hàng" in update.message.replies[0]
    assert "/public <yêu cầu>" in update.message.replies[0]


@pytest.mark.asyncio
async def test_ordinary_telegram_text_is_rejected_before_agent_bootstrap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    update = FakeTelegramUpdate("customer payload")

    async def forbidden_manager():
        raise AssertionError("ordinary Telegram text must not bootstrap the agent")

    monkeypatch.setattr(bot, "_get_manager", forbidden_manager)

    await bot._handle_message(update, object())

    assert update.message.replies == [EXTERNAL_CHANNEL_WARNING]
    assert "dữ liệu khách hàng" in update.message.replies[0]


@pytest.mark.asyncio
async def test_public_command_routes_only_explicit_request_in_public_research_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    update = FakeTelegramUpdate("/public thời tiết Hà Nội")

    class PublicAgent:
        def __init__(self) -> None:
            self.calls: list[tuple[str, SessionMode]] = []

        async def run_result(
            self,
            request: str,
            *,
            session_mode: SessionMode,
        ) -> SimpleNamespace:
            self.calls.append((request, session_mode))
            return SimpleNamespace(
                response="public-ok",
                effective_classification=DataClassification.PUBLIC,
            )

    agent = PublicAgent()

    @asynccontextmanager
    async def lease_agent(_chat_id: int) -> AsyncIterator[PublicAgent]:
        yield agent

    monkeypatch.setattr(bot, "_lease_agent", lease_agent)

    await bot._handle_public(
        update,
        SimpleNamespace(args=["thời", "tiết", "Hà", "Nội"]),
    )

    assert agent.calls == [("thời tiết Hà Nội", SessionMode.PUBLIC_RESEARCH)]
    assert update.message.chat.actions == ["typing"]
    assert update.message.replies == ["public-ok"]


@pytest.mark.asyncio
async def test_public_approval_uses_natural_buttons_without_showing_action_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    update = FakeTelegramUpdate("/public lưu nghiên cứu")
    action_id = "a" * 32

    class PendingAgent:
        async def run_result(
            self,
            request: str,
            *,
            session_mode: SessionMode,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                response=(
                    "Cần phê duyệt: có 1 hành động đang chờ bạn xác nhận.\n"
                    "1. Lưu ghi chú nghiên cứu vào Obsidian"
                ),
                effective_classification=DataClassification.PUBLIC,
                pending_approvals=(
                    {
                        "id": action_id,
                        "allow_always": False,
                        "presentation": {"can_approve": True},
                    },
                ),
            )

    @asynccontextmanager
    async def lease_agent(_chat_id: int) -> AsyncIterator[PendingAgent]:
        yield PendingAgent()

    monkeypatch.setattr(bot, "_lease_agent", lease_agent)

    await bot._handle_public(
        update,
        SimpleNamespace(args=["lưu", "nghiên", "cứu"]),
    )

    assert action_id not in update.message.replies[0]
    markup = update.message.reply_markups[0]
    labels = [button.text for row in markup.inline_keyboard for button in row]
    assert labels == ["Cho phép hành động 1", "Từ chối hành động 1"]
    callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
    assert callbacks == [
        f"approval:once:{action_id}",
        f"approval:reject:{action_id}",
    ]


@pytest.mark.asyncio
async def test_approval_button_resolves_the_hidden_action_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    action_id = "b" * 32
    update = FakeTelegramUpdate("")
    update.callback_query = FakeCallbackQuery(f"approval:once:{action_id}")

    class ApprovalAgent:
        def __init__(self) -> None:
            self.pending_approvals = [
                {
                    "id": action_id,
                    "allow_always": False,
                    "presentation": {"can_approve": True},
                }
            ]
            self.approved: tuple[str, bool] | None = None

        async def approve_result(
            self,
            requested_id: str,
            *,
            always_allow: bool,
        ) -> SimpleNamespace:
            self.approved = (requested_id, always_allow)
            self.pending_approvals = []
            return SimpleNamespace(
                response="Đã lưu ghi chú nghiên cứu.",
                effective_classification=DataClassification.PUBLIC,
                pending_approvals=(),
            )

    agent = ApprovalAgent()

    @asynccontextmanager
    async def lease_agent(_chat_id: int) -> AsyncIterator[ApprovalAgent]:
        yield agent

    monkeypatch.setattr(bot, "_lease_agent", lease_agent)

    await bot._handle_approval_callback(update, object())

    assert agent.approved == (action_id, False)
    assert update.callback_query.answers == [(None, False)]
    assert update.callback_query.edits == [("Đã lưu ghi chú nghiên cứu.", None)]
    assert action_id not in update.callback_query.edits[0][0]


@pytest.mark.asyncio
async def test_public_command_never_sends_local_only_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    update = FakeTelegramUpdate("/public safe input")

    class TaintedAgent:
        async def run_result(
            self,
            request: str,
            *,
            session_mode: SessionMode,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                response="PRIVATE-RESULT",
                effective_classification=DataClassification.LOCAL_ONLY,
            )

    @asynccontextmanager
    async def lease_agent(_chat_id: int) -> AsyncIterator[TaintedAgent]:
        yield TaintedAgent()

    monkeypatch.setattr(bot, "_lease_agent", lease_agent)

    await bot._handle_public(update, SimpleNamespace(args=["safe", "input"]))

    assert update.message.replies == [EXTERNAL_OUTPUT_BLOCKED]
    assert "PRIVATE-RESULT" not in update.message.replies[0]


@pytest.mark.asyncio
async def test_approval_resume_never_sends_local_only_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _install_fake_telegram(monkeypatch)
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=False,
        telegram_allowed_user_ids="7",
    )
    bot = TelegramBotApp(settings)
    update = FakeTelegramUpdate("/approve action-id")

    class TaintedApprovalAgent:
        async def approve_result(
            self,
            action_id: str,
            *,
            always_allow: bool,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                response="PRIVATE-APPROVAL-RESULT",
                effective_classification=DataClassification.LOCAL_ONLY,
            )

    @asynccontextmanager
    async def lease_agent(_chat_id: int) -> AsyncIterator[TaintedApprovalAgent]:
        yield TaintedApprovalAgent()

    monkeypatch.setattr(bot, "_lease_agent", lease_agent)

    await bot._handle_approval(
        update,
        SimpleNamespace(args=["action-id"]),
        "once",
    )

    assert update.message.replies == [EXTERNAL_OUTPUT_BLOCKED]
    assert "PRIVATE-APPROVAL-RESULT" not in update.message.replies[0]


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
