"""DB-backed tests for Telegram preferences, quiet hours, dedup/cooldown and the delivery
ledger (migration 0036). Telegram sending itself is stubbed via a MockTransport — these tests
only verify the suppression/logging logic that sits in front of it.
"""

from __future__ import annotations

from datetime import UTC, datetime, time
from typing import Any

import asyncpg
import httpx
import pytest

from app.broker.telegram_delivery import list_deliveries, send_notification
from app.broker.telegram_preferences import get_preferences, get_quiet_hours, set_preference
from app.broker.telegram_preferences import set_quiet_hours as set_quiet_hours_pref
from app.db.migrate import migrate
from tests.conftest import build_settings

pytestmark = pytest.mark.db

IST = UTC  # times below are chosen to land unambiguously once converted to IST


def _settings() -> Any:
    return build_settings(
        telegram_bot_token="dummy-token",
        telegram_chat_id="123456",
    )


@pytest.fixture
async def pool(test_dsn: str, db: Any) -> Any:
    await migrate(db)
    p = await asyncpg.create_pool(test_dsn, min_size=1, max_size=2)
    try:
        yield p
    finally:
        await p.close()


def _ok_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    return httpx.MockTransport(handler)


async def test_default_categories_seeded_and_quiet_hours_default_disabled(pool: Any) -> None:
    async with pool.acquire() as conn:
        prefs = await get_preferences(conn)
        quiet = await get_quiet_hours(conn)
    assert "btst" in prefs
    assert "risk_alert" in prefs
    assert prefs["btst"].enabled is True
    assert quiet.enabled is False


async def test_disabled_category_is_suppressed_and_logged(pool: Any) -> None:
    http = httpx.AsyncClient(transport=_ok_transport())
    settings = _settings()
    now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)  # 15:30 IST, well outside quiet
    async with pool.acquire() as conn:
        await set_preference(conn, "watchlist_signal", enabled=False)
    result = await send_notification(
        pool, http, settings, now, category="watchlist_signal", text="x"
    )
    assert result["status"] == "suppressed_disabled"
    async with pool.acquire() as conn:
        rows = await list_deliveries(conn, 10)
    assert rows[0]["status"] == "suppressed_disabled"
    assert rows[0]["category"] == "watchlist_signal"


async def test_quiet_hours_suppresses_non_critical_but_never_critical(pool: Any) -> None:
    http = httpx.AsyncClient(transport=_ok_transport())
    settings = _settings()
    async with pool.acquire() as conn:
        await set_quiet_hours_pref(conn, enabled=True, start_time=time(22, 0), end_time=time(7, 0))
    # 23:30 IST == 18:00 UTC, inside the overnight quiet window.
    quiet_now = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)
    non_critical = await send_notification(
        pool, http, settings, quiet_now, category="developing_signal", text="quiet test"
    )
    assert non_critical["status"] == "suppressed_quiet_hours"

    critical = await send_notification(
        pool, http, settings, quiet_now, category="risk_alert", text="critical during quiet"
    )
    assert critical["status"] == "sent"


async def test_cooldown_suppresses_repeat_but_not_first_send(pool: Any) -> None:
    http = httpx.AsyncClient(transport=_ok_transport())
    settings = _settings()
    async with pool.acquire() as conn:
        await set_preference(conn, "confirmed_signal", cooldown_minutes=30)
    t0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    first = await send_notification(
        pool,
        http,
        settings,
        t0,
        category="confirmed_signal",
        text="RELIANCE confirmed",
        dedupe_key="confirmed:RELIANCE",
    )
    assert first["status"] == "sent"

    t1 = datetime(2026, 12, 14, 9, 10, tzinfo=UTC)  # 10 min later, inside cooldown
    second = await send_notification(
        pool,
        http,
        settings,
        t1,
        category="confirmed_signal",
        text="RELIANCE confirmed again",
        dedupe_key="confirmed:RELIANCE",
    )
    assert second["status"] == "suppressed_dedup"

    t2 = datetime(2026, 12, 14, 9, 40, tzinfo=UTC)  # 40 min later, past cooldown
    third = await send_notification(
        pool,
        http,
        settings,
        t2,
        category="confirmed_signal",
        text="RELIANCE confirmed later",
        dedupe_key="confirmed:RELIANCE",
    )
    assert third["status"] == "sent"


async def test_different_dedupe_keys_never_suppress_each_other(pool: Any) -> None:
    http = httpx.AsyncClient(transport=_ok_transport())
    settings = _settings()
    async with pool.acquire() as conn:
        await set_preference(conn, "confirmed_signal", cooldown_minutes=30)
    t0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    a = await send_notification(
        pool,
        http,
        settings,
        t0,
        category="confirmed_signal",
        text="RELIANCE confirmed",
        dedupe_key="confirmed:RELIANCE",
    )
    b = await send_notification(
        pool,
        http,
        settings,
        t0,
        category="confirmed_signal",
        text="TCS confirmed",
        dedupe_key="confirmed:TCS",
    )
    assert a["status"] == "sent"
    assert b["status"] == "sent"


async def test_failed_send_is_logged_as_failed_not_sent(pool: Any) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"ok": False})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = _settings()
    now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
    result = await send_notification(pool, http, settings, now, category="btst", text="x")
    assert result["status"] == "failed"
    async with pool.acquire() as conn:
        rows = await list_deliveries(conn, 1)
    assert rows[0]["status"] == "failed"
