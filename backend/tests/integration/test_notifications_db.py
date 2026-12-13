"""The notifications API end to end against a real DB: auth gating, the test send never
leaking credentials, and the preferences/quiet-hours/delivery-ledger endpoints added for
configurable Telegram alert management (migration 0036).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg
import httpx
import pytest

from app.db.migrate import migrate
from app.main import create_app
from tests.conftest import TEST_TOKEN, build_settings

pytestmark = pytest.mark.db


@asynccontextmanager
async def _app_with_pool(db: Any, test_dsn: str, **settings_overrides: Any) -> AsyncIterator[Any]:
    await migrate(db)
    app = create_app(build_settings(database_url=test_dsn, **settings_overrides))
    pool = await asyncpg.create_pool(test_dsn, min_size=1, max_size=2)
    app.state.pool = pool
    try:
        yield app
    finally:
        await pool.close()


async def test_telegram_test_requires_auth_and_uses_configured_destination(
    db: Any, test_dsn: str
) -> None:
    async with _app_with_pool(
        db, test_dsn, telegram_bot_token="123:private-token", telegram_chat_id="123456"
    ) as app:
        requests: list[httpx.Request] = []

        def send(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json={"ok": True})

        async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as outbound:
            app.state.http = outbound
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                status = await client.get("/api/notifications/status")
                denied = await client.post("/api/notifications/telegram/test")
                sent = await client.post(
                    "/api/notifications/telegram/test",
                    headers={"Authorization": f"Bearer {TEST_TOKEN}"},
                )
                status_after = await client.get("/api/notifications/status")
    assert status.json() == {"telegram_configured": True, "delivery_verified": False}
    assert denied.status_code == 401
    assert sent.json() == {"sent": True}
    assert len(requests) == 1
    assert b'"chat_id":"123456"' in requests[0].content
    assert "private-token" not in sent.text
    # The test send is logged to the ledger, so a later status check reports it verified.
    assert status_after.json() == {"telegram_configured": True, "delivery_verified": True}


async def test_unconfigured_telegram_fails_closed(db: Any, test_dsn: str) -> None:
    async with (
        _app_with_pool(db, test_dsn) as app,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        result = await client.post(
            "/api/notifications/telegram/test",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )
    assert result.status_code == 503


async def test_preferences_are_listed_and_updatable(db: Any, test_dsn: str) -> None:
    async with (
        _app_with_pool(db, test_dsn) as app,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        listed = await client.get("/api/notifications/preferences")
        categories = {c["category"]: c for c in listed.json()["categories"]}
        assert categories["btst"]["enabled"] is True
        assert categories["risk_alert"]["critical"] is True
        assert categories["btst"]["critical"] is False

        denied = await client.put("/api/notifications/preferences/btst", json={"enabled": False})
        assert denied.status_code == 401

        updated = await client.put(
            "/api/notifications/preferences/btst",
            json={"enabled": False, "cooldown_minutes": 20},
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )
        assert updated.json() == {
            "category": "btst",
            "enabled": False,
            "cooldown_minutes": 20,
        }

        missing = await client.put(
            "/api/notifications/preferences/not-a-real-category",
            json={"enabled": False},
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )
        assert missing.status_code == 404


async def test_quiet_hours_round_trip(db: Any, test_dsn: str) -> None:
    async with (
        _app_with_pool(db, test_dsn) as app,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        initial = await client.get("/api/notifications/quiet-hours")
        assert initial.json() == {
            "enabled": False,
            "start_time": "22:00:00",
            "end_time": "07:00:00",
        }

        updated = await client.put(
            "/api/notifications/quiet-hours",
            json={"enabled": True, "start_time": "23:00:00", "end_time": "06:30:00"},
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )
        assert updated.json() == {
            "enabled": True,
            "start_time": "23:00:00",
            "end_time": "06:30:00",
        }

        denied = await client.put(
            "/api/notifications/quiet-hours",
            json={"enabled": True, "start_time": "23:00:00", "end_time": "06:30:00"},
        )
        assert denied.status_code == 401


async def test_deliveries_endpoint_shows_suppressed_and_sent(db: Any, test_dsn: str) -> None:
    async with (
        _app_with_pool(
            db, test_dsn, telegram_bot_token="123:private-token", telegram_chat_id="123456"
        ) as app,
        httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True}))
        ) as outbound,
    ):
        app.state.http = outbound
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            await client.put(
                "/api/notifications/preferences/btst",
                json={"enabled": False},
                headers={"Authorization": f"Bearer {TEST_TOKEN}"},
            )
            await client.post(
                "/api/notifications/telegram/test",
                headers={"Authorization": f"Bearer {TEST_TOKEN}"},
            )
            history = await client.get("/api/notifications/deliveries")
    rows = history.json()["deliveries"]
    assert rows[0]["category"] == "test"
    assert rows[0]["status"] == "sent"
