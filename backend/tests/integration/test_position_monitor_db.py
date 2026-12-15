"""Real-position risk monitoring against the real schema: plans, signal match, scenarios."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Any

import asyncpg
import httpx
import pytest
from fastapi import FastAPI

from app.broker.kite.position_monitor import enrich_positions
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ, canonical_daily_ts
from app.db import migrate as migrate_module
from app.db.migrate import Migration, discover, migrate
from app.main import create_app
from tests.conftest import TEST_TOKEN, build_settings
from tests.fixtures.clock import FrozenClock

pytestmark = pytest.mark.db

IST = MARKET_TZ
AUTH = {"Authorization": f"Bearer {TEST_TOKEN}"}
NOW = datetime(2026, 11, 19, 15, 0, tzinfo=IST)


def _renumbered_migrations() -> list[Migration]:
    """Renumber whatever migration files are on disk right now, preserving their order.

    This test must not assume the directory is contiguous: other work may be landing new
    migration files in the same checkout concurrently. Reassigning sequential numbers here
    (for this test's schema only, never touching the files themselves) keeps this test
    independent of that transient state.
    """
    try:
        originals = discover()
    except migrate_module.MigrationError:
        directory = migrate_module.MIGRATIONS_DIR
        originals = sorted(
            (
                Migration(
                    int(migrate_module._FILENAME.match(p.name)["version"]),  # type: ignore[index]
                    migrate_module._FILENAME.match(p.name)["name"],  # type: ignore[index]
                    p.read_text(encoding="utf-8"),
                )
                for p in directory.iterdir()
                if p.suffix == ".sql"
            ),
            key=lambda m: m.version,
        )
    return [Migration(i + 1, m.name, m.sql) for i, m in enumerate(originals)]


@pytest.fixture
async def pool(test_dsn: str, db: Any) -> AsyncIterator[Any]:
    await migrate(db, migrations=_renumbered_migrations())
    p = await asyncpg.create_pool(test_dsn, min_size=1, max_size=2)
    try:
        yield p
    finally:
        await p.close()


async def _instrument(
    conn: Any,
    token: int,
    exchange: str,
    tradingsymbol: str,
    instrument_type: str,
    *,
    name: str | None = None,
    expiry: date | None = None,
    strike: int | None = None,
) -> None:
    await conn.execute(
        """INSERT INTO app.instruments
               (instrument_token, exchange_token, tradingsymbol, name, exchange, segment,
                instrument_type, expiry, strike, tick_size, lot_size, refreshed_at)
           VALUES ($1, $1, $2, $3, $4, $4, $5, $6, $7, 5, 1, $8)""",
        token,
        tradingsymbol,
        name or tradingsymbol,
        exchange,
        instrument_type,
        expiry,
        strike,
        NOW,
    )


def _position(
    tradingsymbol: str,
    exchange: str = "NSE",
    *,
    quantity: int = 10,
    average_price_paisa: int = 250_000,
    last_price_paisa: int = 255_000,
    pnl_paisa: int = 10_000,
    product: str = "CNC",
) -> dict[str, Any]:
    return {
        "tradingsymbol": tradingsymbol,
        "exchange": exchange,
        "product": product,
        "quantity": quantity,
        "average_price_paisa": average_price_paisa,
        "last_price_paisa": last_price_paisa,
        "pnl_paisa": pnl_paisa,
    }


async def test_position_with_no_plan_and_no_signal_is_labelled_honestly(
    pool: Any, db_settings: Settings
) -> None:
    async with pool.acquire() as conn:
        await _instrument(conn, 1, "NSE", "WIPRO", "EQ")
        result = await enrich_positions(conn, db_settings, [_position("WIPRO")], NOW)
    row = result["positions"][0]
    assert row["thesis_plan"] is None
    assert row["signal_match"] is None
    assert "no_stop_recorded" in row["flags"]
    assert row["underlying"] == "WIPRO"
    assert row["notional_paisa"] == 10 * 255_000


async def test_recorded_plan_and_recent_btst_candidate_are_both_surfaced(
    pool: Any, db_settings: Settings
) -> None:
    async with pool.acquire() as conn:
        await _instrument(conn, 2, "NSE", "RELIANCE", "EQ")
        await conn.execute(
            """INSERT INTO app.kite_position_plans (exchange, tradingsymbol, thesis, stop_paisa)
               VALUES ('NSE', 'RELIANCE', 'Breakout continuation', 240000)"""
        )
        await conn.execute(
            """INSERT INTO app.btst_candidates
                   (trade_day, symbol, direction, identified_at, last_seen_at, close_paisa,
                    evidence, historical, outcome)
               VALUES ($1, 'NSE:RELIANCE', 'bullish', $2, $2, 250000, '{}'::jsonb, '{}'::jsonb,
                       'pending')""",
            NOW.date(),
            NOW - timedelta(hours=2),
        )
        result = await enrich_positions(conn, db_settings, [_position("RELIANCE")], NOW)
    row = result["positions"][0]
    assert row["thesis_plan"] == {
        "thesis": "Breakout continuation",
        "stop_paisa": 240000,
        "target_paisa": None,
    }
    assert row["signal_match"]["source"] == "btst"
    assert row["signal_match"]["direction"] == "bullish"
    assert "no_stop_recorded" not in row["flags"]


async def test_stop_touched_by_a_short_position_is_a_breach(
    pool: Any, db_settings: Settings
) -> None:
    async with pool.acquire() as conn:
        await _instrument(conn, 3, "NSE", "TATASTEEL", "EQ")
        await conn.execute(
            """INSERT INTO app.kite_position_plans (exchange, tradingsymbol, stop_paisa)
               VALUES ('NSE', 'TATASTEEL', 15000)"""
        )
        short = _position(
            "TATASTEEL",
            quantity=-20,
            average_price_paisa=14000,
            last_price_paisa=15500,
            pnl_paisa=-30000,
        )
        result = await enrich_positions(conn, db_settings, [short], NOW)
    row = result["positions"][0]
    assert row["risk_state"] == "breach"
    assert "stop_touched" in row["flags"]
    assert result["summary"]["state"] == "breach"


async def test_option_position_reprices_with_black_scholes_when_inputs_are_verified(
    pool: Any, db_settings: Settings
) -> None:
    expiry = date(2026, 12, 31)
    settings = db_settings.model_copy(update={"analytics_option_rate_bps": 650})
    async with pool.acquire() as conn:
        await _instrument(
            conn,
            4,
            "NFO",
            "RELIANCE26DEC2600CE",
            "CE",
            name="RELIANCE",
            expiry=expiry,
            strike=260_000,
        )
        await conn.execute(
            """INSERT INTO app.ohlcv_candles (symbol, timeframe, ts, open, high, low, close, volume)
               VALUES ('NSE:RELIANCE', '1d', $1, 250000, 255000, 248000, 252000, 1000000)""",
            canonical_daily_ts(NOW.date(), IST),
        )
        # Full lookback coverage, no dividend actions: a real, confirmed zero (not merely
        # unscanned) — resolve_dividend_bps / app.analytics.assumptions.
        await conn.execute(
            """INSERT INTO app.adjustment_days (symbol, trade_date, window_no, f_daily, quality)
               VALUES ('NSE:RELIANCE', $1, 0, 1, 'measured'),
                      ('NSE:RELIANCE', $2, 0, 1, 'measured')""",
            NOW.date() - timedelta(days=settings.analytics_dividend_lookback_days),
            NOW.date(),
        )
        option = _position(
            "RELIANCE26DEC2600CE",
            exchange="NFO",
            quantity=505,
            average_price_paisa=8000,
            last_price_paisa=9000,
            pnl_paisa=505_000,
            product="NRML",
        )
        result = await enrich_positions(conn, settings, [option], NOW)
    scenarios = result["positions"][0]["risk_scenarios"]
    assert scenarios["available"] is True
    assert scenarios["basis"] == "black_scholes"
    assert scenarios["underlying_symbol"] == "NSE:RELIANCE"
    assert len(scenarios["bumps"]) == len(settings.risk.live_scenario_bumps_pct)
    up = next(b for b in scenarios["bumps"] if b["underlying_change_pct"] > 0)
    down = next(b for b in scenarios["bumps"] if b["underlying_change_pct"] < 0)
    assert up["projected_premium_paisa"] > down["projected_premium_paisa"]


async def test_option_position_without_dividend_coverage_is_honest(
    pool: Any, db_settings: Settings
) -> None:
    """No app.adjustment_days coverage at all for this symbol: a missing-coverage
    dividend (never guessed as zero) leaves the scenario unavailable, even though the
    rate itself resolves via the dated config fallback."""
    async with pool.acquire() as conn:
        await _instrument(
            conn,
            5,
            "NFO",
            "INFY26DEC1800CE",
            "CE",
            name="INFY",
            expiry=date(2026, 12, 31),
            strike=180_000,
        )
        option = _position("INFY26DEC1800CE", exchange="NFO", quantity=300)
        result = await enrich_positions(conn, db_settings, [option], NOW)
    scenarios = result["positions"][0]["risk_scenarios"]
    assert scenarios == {
        "available": False,
        "reason": "rate_or_dividend_assumption_not_configured",
        "rate_unavailable_reason": None,
        "dividend_unavailable_reason": "missing_coverage",
    }


@asynccontextmanager
async def _running(settings: Settings, clock: FrozenClock) -> AsyncIterator[httpx.AsyncClient]:
    app: FastAPI = create_app(settings, clock=clock)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            yield client


async def test_position_plan_api_round_trips_and_requires_auth(
    db: Any, test_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # app.main's lifespan calls the bare migrate(conn) -> discover(); patched for the same
    # transient-gap reason as the `pool` fixture above.
    monkeypatch.setattr(migrate_module, "discover", _renumbered_migrations)
    settings = build_settings(database_url=test_dsn)
    clock = FrozenClock(NOW)
    async with _running(settings, clock) as client:
        unauthorised = await client.put(
            "/api/kite/positions/plan",
            json={"exchange": "NSE", "tradingsymbol": "WIPRO", "thesis": "x"},
        )
        assert unauthorised.status_code == 401

        saved = await client.put(
            "/api/kite/positions/plan",
            json={
                "exchange": "NSE",
                "tradingsymbol": "WIPRO",
                "thesis": "Range breakout",
                "stop_paisa": 240000,
                "target_paisa": 270000,
            },
            headers=AUTH,
        )
        assert saved.status_code == 200
        assert saved.json()["thesis"] == "Range breakout"

        listed = await client.get("/api/kite/positions/plans")
        assert listed.status_code == 200
        plans = listed.json()["plans"]
        assert len(plans) == 1
        assert plans[0]["tradingsymbol"] == "WIPRO"
        assert plans[0]["stopPaisa"] == 240000

        updated = await client.put(
            "/api/kite/positions/plan",
            json={"exchange": "NSE", "tradingsymbol": "WIPRO", "thesis": "Updated thesis"},
            headers=AUTH,
        )
        assert updated.status_code == 200
        assert updated.json()["stopPaisa"] is None  # a full replace, not a partial patch
