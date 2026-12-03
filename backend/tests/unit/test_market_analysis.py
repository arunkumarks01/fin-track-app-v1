from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.broker.kite.client import KiteAuthError
from app.core.tradingdate import MARKET_TZ
from app.market_analysis.models import AnalysisInput
from app.market_analysis.report import build_report
from app.market_analysis.source import observe
from tests.conftest import build_settings
from tests.fixtures.clock import FrozenClock


def rows(count: int = 61) -> list[dict[str, Any]]:
    start = datetime(2026, 12, 3, 9, 15, tzinfo=MARKET_TZ)
    return [
        {
            "t": start + timedelta(minutes=5 * i),
            "open": 10000 + i * 10,
            "high": 10020 + i * 10,
            "low": 9990 + i * 10,
            "close": 10010 + i * 10,
            "volume": 100,
            "minutes": 5,
            "session_open": start,
            "last_input_at": start + timedelta(minutes=5 * i + 4),
        }
        for i in range(count)
    ]


def report(data: list[dict[str, Any]], kind: str = "equity") -> dict[str, Any]:
    now = datetime(2026, 12, 3, 14, 17, tzinfo=MARKET_TZ)
    return build_report(
        AnalysisInput(symbol="NSE:TEST"),
        {"symbol": "NSE:TEST", "kind": kind, "derivatives_available": False},
        data,
        now,
        now,
        build_settings(),
        [],
    )


def test_forming_candle_does_not_change_confirmed_trend_or_ema() -> None:
    data = rows()
    baseline = report(data)
    data[-1] = {**data[-1], "high": 1000000, "close": 1000000}
    changed = report(data)
    assert baseline["trend"] == changed["trend"]
    assert changed["chart"][-1]["state"] == "forming"
    assert changed["chart"][-1]["ema_20_paisa"] is None
    assert changed["summary"]["headline"] == "5m trend: bullish"


def test_index_volume_is_not_presented_as_traded_volume() -> None:
    result = report(rows(), "index")
    assert all(p["volume"] is None for p in result["chart"])
    assert result["sections"]["volume"]["status"] == "not_implemented"
    assert any("indices" in s for s in result["limitations"])


def test_missing_whole_bucket_restarts_indicator_state() -> None:
    data = rows()
    del data[40]
    result = report(data)
    assert result["trend"]["values"]["ema_50_paisa"] is None
    assert result["status"] == "partial"
    assert any("incomplete" in s for s in result["limitations"])


def test_old_data_cannot_be_presented_as_live_current_price() -> None:
    result = report(rows(10))
    assert result["freshness"]["status"] == "delayed_or_missing"
    assert result["summary"]["headline"] == "Stored observations only — current price unverified"


def test_no_data_and_no_strategy_are_explicit() -> None:
    result = report([])
    assert result["status"] == "unavailable"
    assert result["price"]["paisa"] is None
    assert result["trend"]["direction"] == "unavailable"
    assert "probability" in " ".join(result["limitations"])


def test_historical_timestamp_must_be_aware() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        AnalysisInput(
            symbol="NSE:TEST", as_of=datetime(2026, 12, 3, tzinfo=MARKET_TZ).replace(tzinfo=None)
        )


async def test_expired_kite_does_not_write_or_fabricate_live_observations() -> None:
    conn = AsyncMock()
    conn.fetchval.return_value = None
    kite = AsyncMock()
    kite.historical_raw.side_effect = KiteAuthError("expired")
    now = datetime(2026, 12, 3, 10, tzinfo=MARKET_TZ)
    warnings = await observe(
        conn,
        kite,
        {"symbol": "NSE:TEST", "token": 1},
        "1m",
        now,
        build_settings(),
        FrozenClock(now),
    )
    assert "stored data only" in warnings[0]
    conn.executemany.assert_not_awaited()


async def test_invalid_native_candle_does_not_partially_commit() -> None:
    conn = AsyncMock()
    conn.fetchval.return_value = None
    kite = AsyncMock()
    kite.historical_raw.return_value = [["2026-12-03T09:15:00+0530", 100, 101, 102, 100, 1]]
    now = datetime(2026, 12, 3, 10, tzinfo=MARKET_TZ)
    warnings = await observe(
        conn,
        kite,
        {"symbol": "NSE:TEST", "token": 1},
        "1m",
        now,
        build_settings(),
        FrozenClock(now),
    )
    assert warnings
    conn.executemany.assert_not_awaited()


def test_phase2_confirmed_swing_requires_future_closed_candles() -> None:
    from app.market_analysis.phase2 import structure

    chart = report(rows(10))["chart"]
    for i, p in enumerate(chart):
        p["high_paisa"] = [100, 110, 120, 150, 120, 110, 105, 103, 102, 101][i]
        p["low_paisa"] = 50 + i
        p["state"] = "closed"
    before = structure(chart[:5])
    after = structure(chart[:6])
    assert not [x for x in before["levels"] if x["kind"] == "resistance"]
    resistance = next(x for x in after["levels"] if x["kind"] == "resistance")
    assert resistance["price_paisa"] == 150
    assert resistance["confirmed_at"] == chart[5]["t"]


def test_phase2_vwap_rejects_index_and_missing_session_candles() -> None:
    from app.market_analysis.phase2 import volume_context

    result = report(rows())
    now = datetime(2026, 12, 3, 14, 17, tzinfo=MARKET_TZ)
    assert volume_context(result["chart"], "index", "5m", now)["status"] == "unavailable"
    usable = volume_context(result["chart"], "equity", "5m", now)
    assert usable["vwap_paisa"] > 0
    gap = result["chart"].copy()
    del gap[5]
    assert volume_context(gap, "equity", "5m", now)["status"] == "unavailable"


def test_phase2_structure_does_not_bridge_intraday_gaps() -> None:
    from app.market_analysis.phase2 import structure

    chart = report(rows(10))["chart"]
    del chart[5]
    assert structure(chart)["status"] == "unavailable"


def test_relative_volume_uses_matching_complete_session_prefixes() -> None:
    from app.market_analysis.phase2 import volume_context

    chart = []
    start = datetime(2026, 11, 30, 9, 15, tzinfo=MARKET_TZ)
    for day in range(4):
        for slot in range(3):
            chart.append(
                {
                    "t": int((start + timedelta(days=day, minutes=5 * slot)).timestamp()),
                    "high_paisa": 102,
                    "low_paisa": 98,
                    "close_paisa": 100,
                    "volume": 200 if day == 3 else 100,
                    "state": "closed",
                    "complete": True,
                }
            )
    result = volume_context(chart, "equity", "5m", datetime(2026, 12, 3, 9, 30, tzinfo=MARKET_TZ))
    assert result["relative_volume"] == 2
    assert result["reference_sessions"] == 3
    chart.pop(0)
    result = volume_context(chart, "equity", "5m", datetime(2026, 12, 3, 9, 30, tzinfo=MARKET_TZ))
    assert result["relative_volume"] is None


def test_strategy_signals_are_finalized_and_never_place_orders() -> None:
    from app.market_analysis.strategy_signals import daily_signals

    now = datetime(2026, 12, 3, 10, tzinfo=MARKET_TZ)
    data = [
        {**r, "t": now.replace(hour=0) - timedelta(days=70 - i)} for i, r in enumerate(rows(71))
    ]
    result = daily_signals(data, now, build_settings())
    assert len(result["signals"]) == 5
    assert result["as_of"] < int(now.replace(hour=0).timestamp())
    assert (
        next(s for s in result["signals"] if s["id"] == "relative_strength_long")["status"]
        == "unavailable"
    )
    assert "no orders" in result["reason"]


def test_structure_classifies_retest_and_failure_after_confirmed_breakout() -> None:
    from app.market_analysis.phase2 import structure

    start = datetime(2026, 12, 3, 9, 15, tzinfo=MARKET_TZ)
    highs = [100, 110, 120, 150, 120, 110, 120, 140, 160, 158, 165]
    closes = [95, 105, 115, 145, 115, 105, 115, 135, 155, 155, 155]
    chart = [
        {
            "t": int((start + timedelta(minutes=i * 5)).timestamp()),
            "high_paisa": highs[i],
            "low_paisa": 100 if i < 8 else 145,
            "close_paisa": closes[i],
            "state": "closed",
            "complete": True,
        }
        for i in range(len(highs))
    ]
    result = structure(chart)
    assert any(e["type"] == "retest_held" and e["price_paisa"] == 150 for e in result["events"])
    chart[-1]["close_paisa"] = 145
    result = structure(chart)
    assert any(e["type"] == "failed_breakout" and e["price_paisa"] == 150 for e in result["events"])
    assert result["consolidation"]["status"] == "not_detected"
