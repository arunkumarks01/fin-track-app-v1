"""Per-holding pipeline analysis and hold/buy-more/sell recommendation."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from app.core.config import Settings
from app.data.candles import UnknownSymbol
from app.scoring.regime import compute_regime
from app.scoring.reports import candidate_report

log = logging.getLogger(__name__)

_MAX_PARALLEL = 4

Recommendation = str  # "buy_more" | "hold" | "consider_sell" | "review"


def _recommend(score: dict[str, Any], evaluations: list[dict[str, Any]]) -> Recommendation:
    if score.get("blocked"):
        return "review"
    total: int = score.get("total", 0)
    has_match = any(e.get("status") == "matched" for e in evaluations)
    if total >= 55 and has_match:
        return "buy_more"
    if total >= 35:
        return "hold"
    return "consider_sell"


async def _analyse_holding(
    pool: Any,
    holding: dict[str, Any],
    now: datetime,
    settings: Settings,
    regime: Any,
) -> dict[str, Any]:
    symbol: str = holding["symbol"]
    qty: int = holding["quantity"]
    cost_paisa: int = holding["cost_paisa"]

    base: dict[str, Any] = {
        "symbol": symbol,
        "quantity": qty,
        "cost_paisa": cost_paisa,
        "mark_paisa": None,
        "unrealized_paisa": None,
        "unrealized_pct": None,
        "data_status": "unknown",
        "score": None,
        "recommendation": "review",
        "evaluations": [],
    }

    try:
        async with pool.acquire() as conn:
            mark = await conn.fetchval(
                "SELECT close FROM app.ohlcv_candles"
                " WHERE symbol=$1 AND timeframe='1d' ORDER BY ts DESC LIMIT 1",
                symbol,
            )

        async with (
            pool.acquire() as conn,
            conn.transaction(isolation="repeatable_read", readonly=True),
        ):
            report = await candidate_report(
                conn,
                symbol,
                "swing",
                now,
                settings,
                "underlying",
                include_trade_plans=False,
                regime=regime,
            )
    except UnknownSymbol:
        base["data_status"] = "unknown_symbol"
        return base
    except Exception as exc:
        log.warning("portfolio analysis failed for %s: %s", symbol, exc)
        base["data_status"] = "error"
        return base

    score = report.get("score") or {}
    evaluations = report.get("evaluations") or []

    base["data_status"] = report.get("data_status", "unknown")
    base["score"] = score
    base["evaluations"] = evaluations
    base["recommendation"] = _recommend(score, evaluations)

    if mark is not None:
        base["mark_paisa"] = int(mark)
        unrealized = int(mark) * qty - cost_paisa
        base["unrealized_paisa"] = unrealized
        base["unrealized_pct"] = round(unrealized * 100 / cost_paisa, 2) if cost_paisa else None

    return base


async def analyse_portfolio(
    pool: Any,
    portfolio_id: int,
    now: datetime,
    settings: Settings,
) -> list[dict[str, Any]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT symbol, quantity, cost_paisa FROM app.portfolio_holdings"
            " WHERE portfolio_id = $1 ORDER BY added_at",
            portfolio_id,
        )
    if not rows:
        return []

    holdings = [dict(r) for r in rows]

    async with pool.acquire() as conn:
        try:
            regime = await compute_regime(conn, now, settings)
        except Exception as exc:
            log.warning("portfolio: regime computation failed: %s", exc)
            regime = None

    sem = asyncio.Semaphore(_MAX_PARALLEL)

    async def guarded(h: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            return await _analyse_holding(pool, h, now, settings, regime)

    return list(await asyncio.gather(*[guarded(h) for h in holdings]))
