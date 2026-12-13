"""Minimal outbound Telegram sender shared by the connection test and scheduled alerts.

Notification-only (`UPGRADE_PLAN.md`): this never gates an order or any other action on a
response. Sending is best-effort — a failure is logged and swallowed, never a reason to fail
the job that triggered it.
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import Settings

log = logging.getLogger(__name__)


async def send_telegram_message(http: httpx.AsyncClient, settings: Settings, text: str) -> bool:
    token = settings.telegram_bot_token
    chat = settings.telegram_chat_id
    if (
        not token
        or not chat
        or not token.get_secret_value().strip()
        or not chat.get_secret_value().strip()
    ):
        return False
    try:
        response = await http.post(
            f"https://api.telegram.org/bot{token.get_secret_value()}/sendMessage",
            json={"chat_id": chat.get_secret_value(), "text": text},
            timeout=10.0,
        )
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("telegram notification failed: %s", exc)
        return False
    if response.status_code != 200 or not isinstance(body, dict) or body.get("ok") is not True:
        log.warning("telegram did not accept the message (status %s)", response.status_code)
        return False
    return True
