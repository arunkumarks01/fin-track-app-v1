"""Telegram alert management: configuration status, a test send, per-category subscription
preferences, the global quiet-hours window, and the delivery ledger. Telegram remains
notification-only — nothing here gates or triggers a trade or order.
"""

from __future__ import annotations

from datetime import time

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.broker.telegram_delivery import CRITICAL_CATEGORIES, list_deliveries, send_notification
from app.broker.telegram_preferences import get_preferences, get_quiet_hours, set_preference
from app.broker.telegram_preferences import set_quiet_hours as _set_quiet_hours

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("/status")
async def notification_status(request: Request) -> dict[str, object]:
    settings = request.app.state.settings
    configured = bool(
        settings.telegram_bot_token
        and settings.telegram_bot_token.get_secret_value().strip()
        and settings.telegram_chat_id
        and settings.telegram_chat_id.get_secret_value().strip()
    )
    delivery_verified = False
    async with request.app.state.pool.acquire() as conn:
        last_test = await conn.fetchval(
            "SELECT 1 FROM app.notification_deliveries WHERE category = 'test' "
            "AND status = 'sent' LIMIT 1"
        )
        delivery_verified = last_test is not None
    return {"telegram_configured": configured, "delivery_verified": delivery_verified}


@router.post("/telegram/test")
async def telegram_test(request: Request) -> JSONResponse:
    """Send only a fixed test message to the configured chat; never expose credentials."""
    settings = request.app.state.settings
    token = settings.telegram_bot_token
    chat = settings.telegram_chat_id
    if (
        not token
        or not chat
        or not token.get_secret_value().strip()
        or not chat.get_secret_value().strip()
    ):
        return JSONResponse({"detail": "Telegram is not configured."}, status_code=503)
    result = await send_notification(
        request.app.state.pool,
        request.app.state.http,
        settings,
        request.app.state.clock.now(),
        category="test",
        text="FinTrack test notification.",
    )
    if result["status"] != "sent":
        return JSONResponse(
            {"detail": "Telegram did not accept the test message."}, status_code=502
        )
    return JSONResponse({"sent": True})


@router.get("/preferences")
async def list_preferences(request: Request) -> dict[str, object]:
    async with request.app.state.pool.acquire() as conn:
        prefs = await get_preferences(conn)
    return {
        "categories": [
            {
                "category": p.category,
                "enabled": p.enabled,
                "cooldown_minutes": p.cooldown_minutes,
                "critical": p.category in CRITICAL_CATEGORIES,
            }
            for p in prefs.values()
        ]
    }


class PreferenceUpdate(BaseModel):
    enabled: bool | None = None
    cooldown_minutes: int | None = Field(default=None, ge=0)


@router.put("/preferences/{category}")
async def update_preference(
    category: str, body: PreferenceUpdate, request: Request
) -> JSONResponse:
    async with request.app.state.pool.acquire() as conn:
        try:
            pref = await set_preference(
                conn, category, enabled=body.enabled, cooldown_minutes=body.cooldown_minutes
            )
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=404)
    return JSONResponse(
        {
            "category": pref.category,
            "enabled": pref.enabled,
            "cooldown_minutes": pref.cooldown_minutes,
        }
    )


@router.get("/quiet-hours")
async def quiet_hours(request: Request) -> dict[str, object]:
    async with request.app.state.pool.acquire() as conn:
        q = await get_quiet_hours(conn)
    return {
        "enabled": q.enabled,
        "start_time": q.start_time.isoformat(),
        "end_time": q.end_time.isoformat(),
    }


class QuietHoursUpdate(BaseModel):
    enabled: bool
    start_time: time
    end_time: time


@router.put("/quiet-hours")
async def update_quiet_hours(body: QuietHoursUpdate, request: Request) -> dict[str, object]:
    async with request.app.state.pool.acquire() as conn:
        q = await _set_quiet_hours(
            conn, enabled=body.enabled, start_time=body.start_time, end_time=body.end_time
        )
    return {
        "enabled": q.enabled,
        "start_time": q.start_time.isoformat(),
        "end_time": q.end_time.isoformat(),
    }


@router.get("/deliveries")
async def deliveries(
    request: Request, limit: int = Query(default=50, ge=1, le=500)
) -> dict[str, object]:
    async with request.app.state.pool.acquire() as conn:
        rows = await list_deliveries(conn, limit)
    return {"deliveries": rows}
