from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx
import pytest

from app.core.tradingdate import MARKET_TZ
from app.db.migrate import migrate
from app.main import create_app
from tests.conftest import TEST_TOKEN, build_settings
from tests.fixtures.clock import FrozenClock

pytestmark = pytest.mark.db

NOW = datetime(2026, 11, 21, 10, tzinfo=MARKET_TZ)
OPEN_DAY = date(2026, 11, 18)
AUTH = {"Authorization": f"Bearer {TEST_TOKEN}"}


async def _seed_archive(db: Any) -> None:
    """A paper account's start day must fall inside the finalized NSE archive."""
    await db.execute(
        "INSERT INTO app.nse_archive_files(trade_date,status,fetched_at) VALUES($1,'ok',$2)",
        OPEN_DAY,
        NOW,
    )


async def _make_account(client: httpx.AsyncClient) -> str:
    created = await client.post(
        "/api/paper/accounts",
        json={"name": "Journal fixture", "start_day": OPEN_DAY.isoformat(), "mode": "learning"},
        headers=AUTH,
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def test_journal_upsert_decision_quality_is_distinct_from_review(
    db: Any, test_dsn: str
) -> None:
    await migrate(db)
    await _seed_archive(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        account_id = await _make_account(client)
        base = f"/api/paper/accounts/{account_id}/journal"
        entry = {
            "symbol": "NSE:AAA",
            "open_day": OPEN_DAY.isoformat(),
            "thesis": "Breakout above 20-day high on volume",
            "decision_quality": "good",
            "decision_quality_note": "Followed the plan regardless of outcome",
        }
        assert (await client.put(base, json=entry)).status_code == 401
        created = await client.put(base, json=entry, headers=AUTH)
        assert created.status_code == 200, created.text
        assert created.json()["decision_quality"] == "good"
        assert created.json()["review"] is None

        # A later review update must not silently clear the earlier decision_quality.
        reviewed = await client.put(
            base,
            json={
                "symbol": "NSE:AAA",
                "open_day": OPEN_DAY.isoformat(),
                "review": "Stopped out for a small loss; the setup itself was sound",
            },
            headers=AUTH,
        )
        assert reviewed.status_code == 200
        assert reviewed.json()["decision_quality"] == "good"
        assert reviewed.json()["review"] == (
            "Stopped out for a small loss; the setup itself was sound"
        )

        listed = await client.get(base)
        assert listed.json()["entries"][0]["decision_quality"] == "good"


async def test_journal_upsert_rejects_a_brand_new_entry_without_a_thesis(
    db: Any, test_dsn: str
) -> None:
    await migrate(db)
    await _seed_archive(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        account_id = await _make_account(client)
        # A new (account, symbol, open_day) with only a review and no thesis must fail with a
        # clean 422, not a raw CHECK-constraint crash from the database.
        response = await client.put(
            f"/api/paper/accounts/{account_id}/journal",
            json={"symbol": "NSE:CCC", "open_day": OPEN_DAY.isoformat(), "review": "No thesis"},
            headers=AUTH,
        )
        assert response.status_code == 422, response.text


async def test_journal_evidence_is_append_only_and_ordered(db: Any, test_dsn: str) -> None:
    await migrate(db)
    await _seed_archive(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        account_id = await _make_account(client)
        base = f"/api/paper/accounts/{account_id}/journal"
        created = await client.put(
            base,
            json={"symbol": "NSE:AAA", "open_day": OPEN_DAY.isoformat(), "thesis": "Breakout"},
            headers=AUTH,
        )
        journal_id = created.json()["id"]
        evidence_path = f"{base}/{journal_id}/evidence"

        assert (
            await client.post(
                evidence_path, json={"source": "manual", "note": "Entered near the high"}
            )
        ).status_code == 401
        first = await client.post(
            evidence_path,
            json={
                "source": "manual",
                "note": "Entered near the high",
                "captured_at": "2026-11-18T10:00:00+05:30",
            },
            headers=AUTH,
        )
        assert first.status_code == 201, first.text
        second = await client.post(
            evidence_path,
            json={
                "source": "scanner",
                "note": "Confirmed signal fired at 10:15",
                "captured_at": "2026-11-18T10:15:00+05:30",
            },
            headers=AUTH,
        )
        assert second.status_code == 201

        timeline = (await client.get(evidence_path)).json()["entries"]
        assert [e["source"] for e in timeline] == ["manual", "scanner"]
        assert timeline[0]["note"] == "Entered near the high"

        # Evidence for another account's journal entry is not visible through this account.
        other_account_id = await _make_account(client)
        wrong_path = f"/api/paper/accounts/{other_account_id}/journal/{journal_id}/evidence"
        assert (await client.get(wrong_path)).status_code == 404
        assert (
            await client.post(wrong_path, json={"source": "manual", "note": "x"}, headers=AUTH)
        ).status_code == 404


async def test_missed_opportunities_is_empty_without_scanner_history(
    db: Any, test_dsn: str
) -> None:
    await migrate(db)
    await _seed_archive(db)
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        account_id = await _make_account(client)
        result = await client.get(f"/api/paper/accounts/{account_id}/journal-missed-opportunities")
        assert result.status_code == 200
        assert result.json()["entries"] == []


async def test_missed_opportunities_lists_confirmed_signals_without_a_journal_entry(
    db: Any, test_dsn: str
) -> None:
    await migrate(db)
    await _seed_archive(db)
    await db.execute(
        """INSERT INTO app.scanner_observations
           (mode, scan_at, symbol, strategy_id, strategy_revision,
            evaluation_status, lifecycle_state, evidence)
           VALUES ('swing', $1, 'NSE:BBB', 'breakout', 1, 'matched', 'confirmed', '{}'::jsonb)""",
        datetime(2026, 11, 18, 14, 30, tzinfo=MARKET_TZ),
    )
    app = create_app(build_settings(database_url=test_dsn), clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        account_id = await _make_account(client)
        missed = await client.get(f"/api/paper/accounts/{account_id}/journal-missed-opportunities")
        entries = missed.json()["entries"]
        assert len(entries) == 1
        assert entries[0]["symbol"] == "NSE:BBB"
        assert entries[0]["signal_day"] == "2026-11-18"

        # Journalling that symbol on that day removes it from the missed list.
        await client.put(
            f"/api/paper/accounts/{account_id}/journal",
            json={
                "symbol": "NSE:BBB",
                "open_day": "2026-11-18",
                "thesis": "Decided to skip; earnings risk",
            },
            headers=AUTH,
        )
        after = await client.get(f"/api/paper/accounts/{account_id}/journal-missed-opportunities")
        assert after.json()["entries"] == []
