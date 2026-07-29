"""Notification helpers — Telegram, log."""

from __future__ import annotations

import logging

import httpx

from src.config.settings import Settings

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.ERROR)
logging.getLogger("httpcore").setLevel(logging.ERROR)


async def send_telegram_notification(settings: Settings, title: str, message: str) -> bool:
    if not settings.telegram_bot_token or not settings.telegram_notify_chat_id:
        return False

    text = f"*{title}*\n{message}"
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                url,
                json={
                    "chat_id": settings.telegram_notify_chat_id,
                    "text": text,
                    "parse_mode": "Markdown",
                },
            )
    except httpx.HTTPError:
        logger.warning("Telegram notification request failed")
        return False
    if resp.status_code != 200:
        logger.warning("Telegram notification failed with status %s", resp.status_code)
        return False
    return True


async def default_notifier(settings: Settings, title: str, message: str) -> None:
    if not await send_telegram_notification(settings, title, message):
        raise RuntimeError("Không có notification channel khả dụng.")
    logger.info("Notification dispatch completed")
