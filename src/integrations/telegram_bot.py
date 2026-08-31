"""Telegram bot interface."""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Mapping, Sequence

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
_APPROVAL_CALLBACK = re.compile(r"^approval:(once|always|reject):([0-9a-f]{32})$")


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


def parse_approval_callback(value: object) -> tuple[str, str] | None:
    """Decode only callbacks generated for a current opaque approval ID."""

    if not isinstance(value, str):
        return None
    match = _APPROVAL_CALLBACK.fullmatch(value)
    if match is None:
        return None
    return match.group(1), match.group(2)


def _public_pending_approvals(result: object) -> tuple[Mapping[str, Any], ...]:
    if getattr(result, "effective_classification", None) != DataClassification.PUBLIC:
        return ()
    pending = getattr(result, "pending_approvals", ())
    if not isinstance(pending, (list, tuple)):
        return ()
    return tuple(item for item in pending if isinstance(item, Mapping))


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
            await self._reply_with_result(update.message, result)
        except Exception:
            logger.error("Telegram handler failed")
            await update.message.reply_text("Không thể xử lý yêu cầu lúc này.")

    def _approval_markup(
        self,
        pending: Sequence[Mapping[str, Any]],
    ) -> object | None:
        if not pending:
            return None
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        rows = []
        for index, action in enumerate(pending, start=1):
            action_id = action.get("id")
            if not isinstance(action_id, str) or re.fullmatch(r"[0-9a-f]{32}", action_id) is None:
                continue
            presentation = action.get("presentation")
            can_approve = (
                isinstance(presentation, Mapping) and presentation.get("can_approve") is True
            )
            if can_approve:
                rows.append(
                    [
                        InlineKeyboardButton(
                            f"Cho phép hành động {index}",
                            callback_data=f"approval:once:{action_id}",
                        )
                    ]
                )
                if action.get("allow_always") is True:
                    rows.append(
                        [
                            InlineKeyboardButton(
                                f"Luôn cho phép hành động {index}",
                                callback_data=f"approval:always:{action_id}",
                            )
                        ]
                    )
            rows.append(
                [
                    InlineKeyboardButton(
                        f"Từ chối hành động {index}",
                        callback_data=f"approval:reject:{action_id}",
                    )
                ]
            )
        return InlineKeyboardMarkup(rows) if rows else None

    async def _reply_with_result(self, message: object, result: object) -> None:
        response = external_safe_response(result)
        pending = _public_pending_approvals(result)
        markup = self._approval_markup(pending)
        reply_text = getattr(message, "reply_text")
        chunks = [response[index : index + 4000] for index in range(0, len(response), 4000)]
        if not chunks:
            chunks = [""]
        for index, chunk in enumerate(chunks):
            if index == len(chunks) - 1 and markup is not None:
                await reply_text(chunk, reply_markup=markup)
            else:
                await reply_text(chunk)

    async def _handle_approval_callback(self, update: object, context: object) -> None:
        from telegram import Update

        assert isinstance(update, Update)
        query = getattr(update, "callback_query", None)
        if (
            query is None
            or not update.effective_user
            or not update.effective_chat
            or not self._is_allowed(update.effective_user.id)
        ):
            return
        parsed = parse_approval_callback(getattr(query, "data", None))
        if parsed is None:
            await query.answer("Yêu cầu xác nhận không hợp lệ.", show_alert=True)
            return
        await query.answer()
        decision, action_id = parsed
        async with self._lease_agent(update.effective_chat.id) as agent:
            action = next(
                (item for item in agent.pending_approvals if item.get("id") == action_id),
                None,
            )
            if action is None:
                await query.edit_message_text(
                    "Hành động này không còn chờ xác nhận hoặc đã được xử lý."
                )
                return
            presentation = action.get("presentation")
            can_approve = (
                isinstance(presentation, Mapping) and presentation.get("can_approve") is True
            )
            if decision != "reject" and not can_approve:
                await query.edit_message_text(
                    "Hành động chưa có mô tả đủ rõ nên chỉ có thể từ chối."
                )
                return
            if decision == "always" and action.get("allow_always") is not True:
                await query.edit_message_text("Hành động này chỉ có thể được cho phép một lần.")
                return
            if decision == "reject":
                result = await agent.reject_result(action_id)
            else:
                result = await agent.approve_result(
                    action_id,
                    always_allow=decision == "always",
                )
            response = external_safe_response(result)
            markup = self._approval_markup(_public_pending_approvals(result))
        await query.edit_message_text(response[:4000], reply_markup=markup)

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
            await update.message.reply_text(
                "Hãy dùng nút Cho phép hoặc Từ chối bên dưới yêu cầu đang chờ."
            )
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
            from telegram.ext import (
                Application,
                CallbackQueryHandler,
                CommandHandler,
                MessageHandler,
                filters,
            )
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
        app.add_handler(
            CallbackQueryHandler(
                self._handle_approval_callback,
                pattern=_APPROVAL_CALLBACK.pattern,
            )
        )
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
