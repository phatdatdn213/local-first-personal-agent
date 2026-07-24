"""Telegram bot interface."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from src.config.settings import Settings, get_settings
from src.core.agent import Agent, create_agent
from src.core.sessions import SessionManager, SessionNotFoundError
from src.core.types import DataClassification, SessionMode

logger = logging.getLogger(__name__)

EXTERNAL_CHANNEL_WARNING = (
    "Telegram là kênh bên ngoài. Không gửi file công ty, dữ liệu khách hàng hoặc "
    "thông tin nhạy cảm tại đây. Chỉ dùng `/public <yêu cầu>` cho nội dung bạn đã "
    "xác nhận được phép gửi ra ngoài."
)
EXTERNAL_OUTPUT_BLOCKED = "Kết quả đã bị giữ lại vì phiên không còn được phân loại PUBLIC."


def parse_public_request(args: object) -> str | None:
    """Return an explicit public request without importing the optional Telegram SDK."""

    if not isinstance(args, (list, tuple)) or not all(isinstance(item, str) for item in args):
        return None
    request = " ".join(args).strip()
    return request or None


def external_safe_response(result: object) -> str:
    """Return only an explicitly public agent response to the external channel."""

    response = getattr(result, "response", None)
    classification = getattr(result, "effective_classification", None)
    if classification == DataClassification.PUBLIC and isinstance(response, str):
        return response
    return EXTERNAL_OUTPUT_BLOCKED


class TelegramBotApp:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._sessions: SessionManager | None = None
        self._chat_sessions: dict[int, str] = {}
        self._manager_lock = asyncio.Lock()

    def _is_allowed(self, user_id: int) -> bool:
        allowed = self._settings.allowed_telegram_ids
        return user_id in allowed

    async def _get_manager(self) -> SessionManager:
        if self._sessions is not None:
            return self._sessions
        async with self._manager_lock:
            if self._sessions is None:
                root_agent = await create_agent(self._settings)
                self._sessions = SessionManager(
                    root_agent,
                    max_count=self._settings.session_max_count,
                    ttl_seconds=self._settings.session_ttl_minutes * 60,
                )
            return self._sessions

    async def _new_chat_session(self, chat_id: int, manager: SessionManager) -> str:
        session_id = await manager.create()
        if len(self._chat_sessions) >= self._settings.session_max_count * 2:
            self._chat_sessions.pop(next(iter(self._chat_sessions)))
        self._chat_sessions[chat_id] = session_id
        return session_id

    @asynccontextmanager
    async def _lease_agent(self, chat_id: int) -> AsyncIterator[Agent]:
        manager = await self._get_manager()
        session_id = self._chat_sessions.get(chat_id)
        if session_id:
            lease_context = manager.lease(session_id)
            try:
                lease = await lease_context.__aenter__()
            except SessionNotFoundError:
                self._chat_sessions.pop(chat_id, None)
            else:
                try:
                    yield lease.agent
                finally:
                    await lease_context.__aexit__(None, None, None)
                return
        session_id = await self._new_chat_session(chat_id, manager)
        async with manager.lease(session_id) as lease:
            yield lease.agent

    async def _handle_start(self, update: object, context: object) -> None:
        from telegram import Update

        assert isinstance(update, Update)
        if not update.effective_user or not update.message:
            return
        if not self._is_allowed(update.effective_user.id):
            await update.message.reply_text("Bạn không có quyền sử dụng bot này.")
            return
        await update.message.reply_text(
            f"Xin chào! Tôi là {self._settings.agent_name}.\n\n"
            f"{EXTERNAL_CHANNEL_WARNING}\n\n"
            "/public <yêu cầu> — chạy research với dữ liệu đã xác nhận public\n"
            "/clear — xóa ngữ cảnh hội thoại"
        )

    async def _handle_clear(self, update: object, context: object) -> None:
        from telegram import Update

        assert isinstance(update, Update)
        if not update.effective_user or not update.message or not update.effective_chat:
            return
        if not self._is_allowed(update.effective_user.id):
            return
        async with self._lease_agent(update.effective_chat.id) as agent:
            await agent.clear_memory()
        await update.message.reply_text("Đã xóa ngữ cảnh hội thoại.")

    async def _handle_message(self, update: object, context: object) -> None:
        from telegram import Update

        assert isinstance(update, Update)
        if not update.effective_user or not update.message or not update.effective_chat:
            return
        if not update.message.text:
            return
        if not self._is_allowed(update.effective_user.id):
            await update.message.reply_text("Bạn không có quyền sử dụng bot này.")
            return

        await update.message.reply_text(EXTERNAL_CHANNEL_WARNING)

    async def _handle_public(self, update: object, context: object) -> None:
        from telegram import Update

        assert isinstance(update, Update)
        if not update.effective_user or not update.message or not update.effective_chat:
            return
        if not self._is_allowed(update.effective_user.id):
            await update.message.reply_text("Bạn không có quyền sử dụng bot này.")
            return
        request = parse_public_request(getattr(context, "args", None))
        if request is None:
            await update.message.reply_text(
                "Cách dùng: /public <yêu cầu đã được xác nhận không chứa dữ liệu "
                "công ty hoặc khách hàng>."
            )
            return

        chat_id = update.effective_chat.id
        await update.message.chat.send_action("typing")
        try:
            async with self._lease_agent(chat_id) as agent:
                result = await agent.run_result(
                    request,
                    session_mode=SessionMode.PUBLIC_RESEARCH,
                )
                response = external_safe_response(result)
            if len(response) > 4000:
                for i in range(0, len(response), 4000):
                    await update.message.reply_text(response[i : i + 4000])
            else:
                await update.message.reply_text(response)
        except Exception:
            logger.error("Telegram handler failed")
            await update.message.reply_text("Không thể xử lý yêu cầu lúc này.")

    async def _handle_approval(
        self,
        update: object,
        context: object,
        decision: str,
    ) -> None:
        from telegram import Update

        assert isinstance(update, Update)
        if not update.effective_user or not update.message or not update.effective_chat:
            return
        if not self._is_allowed(update.effective_user.id):
            return
        args = getattr(context, "args", [])
        if not args:
            await update.message.reply_text("Thiếu approval ID.")
            return
        async with self._lease_agent(update.effective_chat.id) as agent:
            if decision == "reject":
                result = await agent.reject_result(args[0])
            else:
                result = await agent.approve_result(
                    args[0],
                    always_allow=decision == "always",
                )
            response = external_safe_response(result)
        await update.message.reply_text(response[:4000])

    async def _handle_approve(self, update: object, context: object) -> None:
        await self._handle_approval(update, context, "once")

    async def _handle_always(self, update: object, context: object) -> None:
        await self._handle_approval(update, context, "always")

    async def _handle_reject(self, update: object, context: object) -> None:
        await self._handle_approval(update, context, "reject")

    async def close(self) -> None:
        if self._sessions:
            await self._sessions.close()
            self._sessions = None
        self._chat_sessions.clear()

    def run(self) -> None:
        try:
            from telegram.ext import Application, CommandHandler, MessageHandler, filters
        except ImportError as e:
            raise SystemExit("Cần cài python-telegram-bot: pip install -e '.[telegram]'") from e

        if not self._settings.telegram_bot_token:
            raise SystemExit("Thiếu TELEGRAM_BOT_TOKEN trong .env")
        if not self._settings.allowed_telegram_ids:
            raise SystemExit("Cần cấu hình TELEGRAM_ALLOWED_USER_IDS trước khi chạy bot")

        app = Application.builder().token(self._settings.telegram_bot_token).build()
        app.add_handler(CommandHandler("start", self._handle_start))
        app.add_handler(CommandHandler("clear", self._handle_clear))
        app.add_handler(CommandHandler("public", self._handle_public))
        app.add_handler(CommandHandler("approve", self._handle_approve))
        app.add_handler(CommandHandler("always", self._handle_always))
        app.add_handler(CommandHandler("reject", self._handle_reject))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message))

        logger.info("Telegram bot đang chạy...")
        app.run_polling()


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("src").setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.ERROR)
    logging.getLogger("httpcore").setLevel(logging.ERROR)
    settings = get_settings()
    if not settings.llm_configured:
        raise SystemExit("Thiếu cấu hình LLM. Xem .env.example")
    bot = TelegramBotApp(settings)
    try:
        bot.run()
    except KeyboardInterrupt:
        asyncio.run(bot.close())


if __name__ == "__main__":
    main()
