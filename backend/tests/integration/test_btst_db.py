"""BTST schema and storage round-trip: scan()'s early-exit paths, multi-scan-per-day ranking
and the superseded-scan history view, reassess()'s outcome classification, and
premarket_check()'s live/provisional check — against the real schema, independent of the
full intraday indicator pipeline (covered, data-free, by tests/unit/test_btst_rules.py)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import asyncpg
import httpx
import pytest

from app.core.tradingdate import MARKET_TZ
from app.db.migrate import migrate
from app.main import create_app
from app.scoring import btst
from tests.conftest import TEST_TOKEN, build_settings
from tests.fixtures.clock import FrozenClock

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 11, 15, 30, tzinfo=MARKET_TZ)  # a Friday, after eval_after_ist
SYMBOL = "NSE:AAA"


@pytest.fixture
async def pool(test_dsn: str, db: Any) -> AsyncIterator[Any]:
    await migrate(db)
    p = await asyncpg.create_pool(test_dsn, min_size=1, max_size=2)
    try:
        yield p
    finally:
        await p.close()


async def _insert_candidate(
    db: Any,
    trade_day: Any,
    symbol: str,
    direction: str,
    seen_at: datetime,
    *,
    next_session: Any = None,
    rank: int = 1,
    rank_score: float = 0.5,
    still_active: bool = True,
) -> None:
    await db.execute(
        """INSERT INTO app.btst_candidates
           (trade_day, symbol, direction, identified_at, last_seen_at, still_active,
            close_paisa, evidence, historical, rank, rank_score, next_session)
           VALUES ($1, $2, $3, $4, $4, $5, 250000, '{"evidence": []}'::jsonb, '{}'::jsonb,
                   $6, $7, $8)""",
        trade_day,
        symbol,
        direction,
        seen_at,
        still_active,
        rank,
        rank_score,
        next_session,
    )


async def test_scan_refuses_outside_hours_and_on_weekends(
    pool: Any, db: Any, test_dsn: str
) -> None:
    settings = build_settings(database_url=test_dsn)
    saturday = NOW + timedelta(days=1)
    result = await btst.scan(pool, settings, saturday)
    assert result["stopped_reason"] == "Not a trading day"

    too_early = NOW.replace(hour=9, minute=0)
    result = await btst.scan(pool, settings, too_early)
    assert "BTST evaluation starts at" in result["stopped_reason"]


async def test_scan_with_no_universe_is_an_explicit_stop(pool: Any, db: Any, test_dsn: str) -> None:
    settings = build_settings(database_url=test_dsn)
    result = await btst.scan(pool, settings, NOW)
    assert result["stopped_reason"] == "No active NSE equities in the universe"


async def test_btst_scans_allows_more_than_one_scan_per_trade_day(pool: Any, db: Any) -> None:
    """Continuous ranking needs the schema to accept multiple scans the same trade day."""
    trade_day = NOW.date()
    await db.execute(
        """INSERT INTO app.btst_scans(trade_day, scanned_at, symbols_evaluated,
               candidates_found, note)
           VALUES ($1, $2, 1, 0, 'No symbol met the BTST criteria this session.')""",
        trade_day,
        NOW,
    )
    later = NOW + timedelta(minutes=15)
    await db.execute(
        """INSERT INTO app.btst_scans(trade_day, scanned_at, symbols_evaluated,
               candidates_found, note)
           VALUES ($1, $2, 1, 0, 'No symbol met the BTST criteria this session.')""",
        trade_day,
        later,
    )
    count = await db.fetchval("SELECT count(*) FROM app.btst_scans WHERE trade_day=$1", trade_day)
    assert count == 2


async def test_scan_history_shows_full_detail_only_for_the_latest_scan_of_a_day(
    pool: Any, db: Any
) -> None:
    """An earlier, superseded scan the same day is shown from its own rank-history snapshot,
    never from btst_candidates (which only ever holds the latest state)."""
    trade_day = NOW.date()
    first_scan, second_scan = NOW, NOW + timedelta(minutes=15)
    for scanned_at in (first_scan, second_scan):
        await db.execute(
            """INSERT INTO app.btst_scans(trade_day, scanned_at, symbols_evaluated,
                   candidates_found, note)
               VALUES ($1, $2, 1, 1, NULL)""",
            trade_day,
            scanned_at,
        )
        await db.execute(
            """INSERT INTO app.btst_rank_history
                   (trade_day, scanned_at, symbol, direction, rank, rank_score, still_active)
               VALUES ($1, $2, $3, 'bullish', 1, 0.5, true)""",
            trade_day,
            scanned_at,
            SYMBOL,
        )
    await _insert_candidate(db, trade_day, SYMBOL, "bullish", second_scan, next_session=None)

    history = await btst.scan_history(db, 5)
    # The db connection normalizes timestamptz to UTC on read, so compare as datetimes
    # (same instant), not by isoformat() string (which differs by timezone offset).
    by_scan = {datetime.fromisoformat(h["scanned_at"]): h for h in history}
    [latest] = [v for k, v in by_scan.items() if k == second_scan]
    assert latest["candidates"][0]["symbol"] == SYMBOL
    assert "evidence" in latest["candidates"][0]  # full detail

    [earlier] = [v for k, v in by_scan.items() if k == first_scan]
    assert earlier["candidates"][0] == {
        "symbol": SYMBOL,
        "direction": "bullish",
        "rank": 1,
        "rank_score": 0.5,
        "still_active": True,
        "detail": "superseded_by_a_later_scan_the_same_day",
    }


async def test_scan_history_round_trips_jsonb_fields(pool: Any, db: Any) -> None:
    trade_day = NOW.date()
    await db.execute(
        """INSERT INTO app.btst_scans(trade_day, scanned_at, symbols_evaluated,
               candidates_found, note)
           VALUES ($1, $2, 1, 1, NULL)""",
        trade_day,
        NOW,
    )
    evidence = {
        "evidence": [{"label": "Closing above VWAP", "field": "close_paisa"}],
        "invalidation": "The next session opens through today's close.",
        "latest_bar": int(NOW.timestamp()),
    }
    historical = {
        "overall": {"sample_size": 42, "average_gap_pct": 0.3},
        "friday_only": {"sample_size": 8, "average_gap_pct": 0.1},
    }
    option_contract = {"type": "CE", "strike_paisa": 250000, "expiry": "2026-12-24"}
    comparison = {"cash": {"actionable": True}, "options": {"available": True}}
    scenarios = [{"scenario": "flat", "gap_pct": 0.0}]
    event_risk = {"recent_announcements": [], "upcoming_board_meetings": [], "flagged": False}
    await db.execute(
        """INSERT INTO app.btst_candidates
           (trade_day, symbol, direction, identified_at, last_seen_at, still_active,
            close_paisa, evidence, option_contract, historical, rank, rank_score,
            comparison, scenarios, event_risk, next_session)
           VALUES ($1, $2, 'bullish', $3, $3, true, $4, $5::jsonb, $6::jsonb, $7::jsonb,
                   1, 0.42, $8::jsonb, $9::jsonb, $10::jsonb, $11)""",
        trade_day,
        SYMBOL,
        NOW,
        250000,
        json.dumps(evidence),
        json.dumps(option_contract),
        json.dumps(historical),
        json.dumps(comparison),
        json.dumps(scenarios),
        json.dumps(event_risk),
        trade_day + timedelta(days=1),
    )

    history = await btst.scan_history(db, 5)
    assert len(history) == 1
    day = history[0]
    assert day["trade_day"] == trade_day.isoformat()
    assert day["candidates_found"] == 1
    [candidate] = day["candidates"]
    assert candidate["symbol"] == SYMBOL
    assert candidate["direction"] == "bullish"
    assert candidate["evidence"] == evidence["evidence"]
    assert candidate["invalidation"] == evidence["invalidation"]
    assert candidate["option_contract"] == option_contract
    assert candidate["historical"] == historical
    assert candidate["comparison"] == comparison
    assert candidate["scenarios"] == scenarios
    assert candidate["event_risk"] == event_risk
    assert candidate["rank"] == 1
    assert candidate["rank_score"] == 0.42
    assert candidate["still_active"] is True
    assert candidate["outcome"] == "pending"
    assert candidate["gap_pct"] is None
    assert candidate["premarket_outcome"] is None


async def test_reassess_classifies_gap_against_and_leaves_unverified_pending(
    pool: Any, db: Any, test_dsn: str
) -> None:
    settings = build_settings(database_url=test_dsn)
    trade_day = NOW.date()
    next_sess = trade_day + timedelta(days=1)
    unverified_session = trade_day + timedelta(days=2)

    await db.execute(
        """INSERT INTO app.btst_scans(trade_day, scanned_at, symbols_evaluated,
               candidates_found, note)
           VALUES ($1, $2, 1, 2, NULL)""",
        trade_day,
        NOW,
    )
    # A bullish candidate whose next open gaps DOWN — against the thesis.
    await _insert_candidate(db, trade_day, SYMBOL, "bullish", NOW, next_session=next_sess)
    # A second candidate whose next session's bhavcopy is not yet verified.
    await _insert_candidate(
        db, trade_day, "NSE:BBB", "bearish", NOW, next_session=unverified_session
    )
    await db.execute(
        """INSERT INTO app.nse_archive_files(trade_date, status, fetched_at)
           VALUES ($1, 'ok', $2)""",
        next_sess,
        NOW,
    )
    await db.execute(
        """INSERT INTO app.nse_bhav(symbol, trade_date, prev_close, open, high, low, close, volume)
           VALUES ($1, $2, 250000, 248000, 249000, 247000, 248500, 1000)""",
        SYMBOL,
        next_sess,
    )

    result = await btst.reassess(pool, settings, NOW + timedelta(days=1))
    assert result["reassessed"] == 1
    [outcome_row] = result["outcomes"]
    assert outcome_row["symbol"] == SYMBOL
    assert outcome_row["outcome"] == "gap_against"

    rows = {
        row["symbol"]: row
        for row in await db.fetch(
            "SELECT symbol, outcome, next_open_paisa, gap_pct FROM app.btst_candidates"
        )
    }
    assert rows[SYMBOL]["outcome"] == "gap_against"
    assert rows[SYMBOL]["next_open_paisa"] == 248000
    assert rows[SYMBOL]["gap_pct"] < 0
    assert rows["NSE:BBB"]["outcome"] == "pending"


async def test_reassess_classifies_flat_open(pool: Any, db: Any, test_dsn: str) -> None:
    settings = build_settings(database_url=test_dsn)
    trade_day = NOW.date()
    next_sess = trade_day + timedelta(days=1)
    await db.execute(
        """INSERT INTO app.btst_scans(trade_day, scanned_at, symbols_evaluated,
               candidates_found, note)
           VALUES ($1, $2, 1, 1, NULL)""",
        trade_day,
        NOW,
    )
    await _insert_candidate(db, trade_day, SYMBOL, "bearish", NOW, next_session=next_sess)
    await db.execute(
        """INSERT INTO app.nse_archive_files(trade_date, status, fetched_at)
           VALUES ($1, 'ok', $2)""",
        next_sess,
        NOW,
    )
    await db.execute(
        """INSERT INTO app.nse_bhav(symbol, trade_date, prev_close, open, high, low, close, volume)
           VALUES ($1, $2, 250000, 250000, 251000, 249000, 250500, 1000)""",
        SYMBOL,
        next_sess,
    )

    result = await btst.reassess(pool, settings, NOW + timedelta(days=1))
    assert result["reassessed"] == 1
    outcome = await db.fetchval("SELECT outcome FROM app.btst_candidates WHERE symbol=$1", SYMBOL)
    assert outcome == "flat"


class _FakeKite:
    def __init__(self, quotes: dict[str, dict[str, Any]]) -> None:
        self._quotes = quotes

    async def quote(self, keys: list[str]) -> dict[str, dict[str, Any]]:
        return {k: v for k, v in self._quotes.items() if k in keys}


async def test_premarket_check_is_live_and_provisional_and_never_touches_outcome(
    pool: Any, db: Any
) -> None:
    trade_day = NOW.date()
    next_sess = trade_day + timedelta(days=1)
    await _insert_candidate(db, trade_day, SYMBOL, "bullish", NOW, next_session=next_sess)
    as_of = datetime.combine(next_sess, NOW.timetz())
    # Kite's real client parses JSON with parse_float=Decimal (CLAUDE.md); match that here —
    # rupees_to_paisa rejects a plain float.
    kite = _FakeKite({SYMBOL: {"last_price": Decimal("2550.0")}})  # up from close 2500.00

    result = await btst.premarket_check(pool, build_settings_stub(), as_of, kite)  # type: ignore[arg-type]
    assert result["checked"] == 1
    row = await db.fetchrow(
        """SELECT outcome, premarket_outcome, premarket_price_paisa
           FROM app.btst_candidates WHERE symbol=$1""",
        SYMBOL,
    )
    assert row["premarket_outcome"] == "gap_up"
    assert row["premarket_price_paisa"] == 255000
    assert row["outcome"] == "pending"  # reassess() alone may ever set this


async def test_premarket_check_is_unavailable_without_kite_never_a_guess(
    pool: Any, db: Any
) -> None:
    trade_day = NOW.date()
    next_sess = trade_day + timedelta(days=1)
    await _insert_candidate(db, trade_day, SYMBOL, "bullish", NOW, next_session=next_sess)
    as_of = datetime.combine(next_sess, NOW.timetz())

    result = await btst.premarket_check(pool, build_settings_stub(), as_of, None)
    assert result["checked"] == 1
    outcome = await db.fetchval(
        "SELECT premarket_outcome FROM app.btst_candidates WHERE symbol=$1", SYMBOL
    )
    assert outcome == "unavailable"


def build_settings_stub() -> Any:
    return build_settings(database_url="postgresql://x/x_test")


async def test_api_routes_require_auth_to_scan_and_read_back_history(
    db: Any, test_dsn: str
) -> None:
    """GET /api/scoring/btst is read-only; POST .../scan is auth-protected (mutating)."""
    await migrate(db)
    settings = build_settings(database_url=test_dsn, btst_scan_enabled=True)
    app = create_app(settings, clock=FrozenClock(NOW))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        empty = await client.get("/api/scoring/btst")
        assert empty.status_code == 200
        assert empty.json() == {"enabled": True, "history": []}

        denied = await client.post("/api/scoring/btst/scan")
        assert denied.status_code == 401

        # No active universe: an explicit stop, not a crash, and not persisted.
        triggered = await client.post(
            "/api/scoring/btst/scan", headers={"Authorization": f"Bearer {TEST_TOKEN}"}
        )
        assert triggered.status_code == 202
        assert triggered.json()["stopped_reason"] == "No active NSE equities in the universe"

        still_empty = await client.get("/api/scoring/btst")
        assert still_empty.json() == {"enabled": True, "history": []}
