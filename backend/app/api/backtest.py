"""Historical study controls and persisted results; mutations use the global bearer gate."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.backtest.event_study import (
    EVENT_STUDY_CATALOG,
    closing_momentum_study,
    day_of_week_effect_study,
    ema_extension_study,
    overnight_gap_study,
    retest_study,
    rsi_extension_study,
)
from app.backtest.history import verified_daily_history
from app.backtest.monthly import monthly_pnl
from app.backtest.service import run_study
from app.backtest.strategies import DAILY_LONG_BASELINES

router = APIRouter(prefix="/api/backtest")


async def _verified_bars(request: Request, symbol: str, start_day: date, end_day: date) -> Any:
    if start_day >= end_day:
        raise HTTPException(422, "start_day must be earlier than end_day")
    async with request.app.state.pool.acquire() as conn:
        if not await conn.fetchval("SELECT 1 FROM app.universe WHERE symbol=$1", symbol):
            raise HTTPException(404, "Symbol is not in the stored universe")
        return await verified_daily_history(conn, symbol, start_day, end_day)


class StudyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: str
    symbol: str = Field(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$")
    start_day: date
    end_day: date
    capital_paisa: int = Field(gt=0, le=10**12, strict=True)
    # 0 = derive from capital_per_trade_paisa (v2 specs only); v1 specs require >= 1
    quantity: int = Field(ge=0, le=1_000_000, strict=True)


def decode(row: Any) -> dict[str, Any]:
    result = dict(row)
    for key in ("assumptions", "result_state"):
        if isinstance(result.get(key), str):
            result[key] = json.loads(result[key])
    return result


@router.get("/strategies")
async def strategies() -> dict[str, Any]:
    return {"strategies": [asdict(spec) for spec in DAILY_LONG_BASELINES]}


@router.get("/event-studies")
async def event_study_catalog() -> dict[str, Any]:
    """Every study's plain-English research question and parameters, inspectable before running."""
    return {"studies": list(EVENT_STUDY_CATALOG)}


@router.get("/event-studies/overnight-gap")
async def overnight_gap(
    request: Request,
    start_day: date,
    end_day: date,
    symbol: str = Query(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$"),
    friday_only: bool = False,
    min_close_location: float = Query(default=0.0, ge=0.0, le=1.0),
) -> dict[str, Any]:
    """Descriptive close-to-open gap study; no implied option or trade profitability."""
    bars, benchmark = await _verified_bars(request, symbol, start_day, end_day)
    return {
        "symbol": symbol,
        "start_day": start_day,
        "end_day": end_day,
        **overnight_gap_study(
            bars, benchmark, friday_only=friday_only, min_close_location=min_close_location
        ),
    }


@router.get("/event-studies/rsi-extension")
async def rsi_extension(
    request: Request,
    start_day: date,
    end_day: date,
    symbol: str = Query(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$"),
    period: int = Query(default=14, ge=2, le=200),
    direction: Literal["oversold", "overbought"] = "oversold",
    threshold: float = Query(default=30.0, ge=0.0, le=100.0),
    horizon_sessions: int = Query(default=1, ge=1, le=60),
) -> dict[str, Any]:
    """Descriptive forward-return study after an RSI extension; not a validated probability."""
    bars, benchmark = await _verified_bars(request, symbol, start_day, end_day)
    return {
        "symbol": symbol,
        "start_day": start_day,
        "end_day": end_day,
        **rsi_extension_study(
            bars,
            benchmark,
            period=period,
            direction=direction,
            threshold=threshold,
            horizon_sessions=horizon_sessions,
        ),
    }


@router.get("/event-studies/ema-extension")
async def ema_extension(
    request: Request,
    start_day: date,
    end_day: date,
    symbol: str = Query(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$"),
    period: int = Query(default=20, ge=2, le=200),
    extension_pct: float = Query(default=5.0, ge=0.0, le=100.0),
    direction: Literal["above", "below"] = "above",
    horizon_sessions: int = Query(default=1, ge=1, le=60),
) -> dict[str, Any]:
    """Descriptive forward-return study after an EMA extension; not a validated probability."""
    bars, benchmark = await _verified_bars(request, symbol, start_day, end_day)
    return {
        "symbol": symbol,
        "start_day": start_day,
        "end_day": end_day,
        **ema_extension_study(
            bars,
            benchmark,
            period=period,
            extension_pct=extension_pct,
            direction=direction,
            horizon_sessions=horizon_sessions,
        ),
    }


@router.get("/event-studies/retest")
async def retest(
    request: Request,
    start_day: date,
    end_day: date,
    symbol: str = Query(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$"),
    lookback_sessions: int = Query(default=20, ge=2, le=252),
    tolerance_pct: float = Query(default=1.0, ge=0.0, le=20.0),
    level: Literal["high", "low"] = "high",
    horizon_sessions: int = Query(default=1, ge=1, le=60),
) -> dict[str, Any]:
    """Descriptive forward-return study after a level retest; not a validated probability."""
    bars, benchmark = await _verified_bars(request, symbol, start_day, end_day)
    return {
        "symbol": symbol,
        "start_day": start_day,
        "end_day": end_day,
        **retest_study(
            bars,
            benchmark,
            lookback_sessions=lookback_sessions,
            tolerance_pct=tolerance_pct,
            level=level,
            horizon_sessions=horizon_sessions,
        ),
    }


@router.get("/event-studies/closing-momentum")
async def closing_momentum(
    request: Request,
    start_day: date,
    end_day: date,
    symbol: str = Query(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$"),
    min_close_location: float = Query(default=0.8, ge=0.0, le=1.0),
    horizon_sessions: int = Query(default=1, ge=1, le=60),
) -> dict[str, Any]:
    """Descriptive forward-return study after a strong close; not a validated probability."""
    bars, benchmark = await _verified_bars(request, symbol, start_day, end_day)
    return {
        "symbol": symbol,
        "start_day": start_day,
        "end_day": end_day,
        **closing_momentum_study(
            bars,
            benchmark,
            min_close_location=min_close_location,
            horizon_sessions=horizon_sessions,
        ),
    }


@router.get("/event-studies/day-of-week")
async def day_of_week(
    request: Request,
    start_day: date,
    end_day: date,
    symbol: str = Query(pattern=r"^NSE:[A-Z0-9&_.-]{1,64}$"),
    signal_weekday: Literal["monday", "friday"] = "friday",
    horizon_sessions: int = Query(default=1, ge=1, le=60),
) -> dict[str, Any]:
    """Descriptive Friday/Monday-effect forward-return study; not a validated probability."""
    bars, benchmark = await _verified_bars(request, symbol, start_day, end_day)
    return {
        "symbol": symbol,
        "start_day": start_day,
        "end_day": end_day,
        **day_of_week_effect_study(
            bars, benchmark, signal_weekday=signal_weekday, horizon_sessions=horizon_sessions
        ),
    }


@router.get("/runs")
async def runs(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.*,m.ending_equity_paisa,m.net_paisa,m.closed_trades,m.wins,m.losses,
                      m.max_drawdown_numerator,m.max_drawdown_denominator,
                      m.gross_profit_paisa,m.gross_loss_paisa
               FROM app.backtest_runs r LEFT JOIN app.backtest_metrics m ON m.run_id=r.id
               ORDER BY r.id DESC LIMIT $1""",
            limit,
        )
    return {"runs": [decode(row) for row in rows]}


@router.get("/summary")
async def summary(request: Request) -> dict[str, Any]:
    """Latest completed run per (symbol, strategy, revision) with full metrics."""
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT DISTINCT ON (r.symbol, r.strategy_id, r.strategy_revision)
                      r.id, r.symbol, r.strategy_id, r.strategy_revision,
                      r.start_day, r.end_day, r.capital_paisa,
                      m.net_paisa, m.closed_trades, m.wins, m.losses,
                      m.max_drawdown_numerator, m.max_drawdown_denominator,
                      m.gross_profit_paisa, m.gross_loss_paisa
               FROM app.backtest_runs r
               JOIN app.backtest_metrics m ON m.run_id = r.id
               WHERE r.status = 'completed'
               ORDER BY r.symbol, r.strategy_id, r.strategy_revision, r.id DESC"""
        )
    return {"runs": [decode(row) for row in rows]}


@router.get("/monthly")
async def monthly(request: Request) -> dict[str, Any]:
    """Monthly realized P&L per strategy, all completed v2 runs."""
    async with request.app.state.pool.acquire() as conn:
        rows = await monthly_pnl(conn)
    return {"rows": rows}


@router.get("/runs/{run_id}")
async def result(request: Request, run_id: int) -> dict[str, Any]:
    async with (
        request.app.state.pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        row = await conn.fetchrow("SELECT * FROM app.backtest_runs WHERE id=$1", run_id)
        if row is None:
            raise HTTPException(404, "Backtest run not found")
        metrics = await conn.fetchrow("SELECT * FROM app.backtest_metrics WHERE run_id=$1", run_id)
        fills = await conn.fetch(
            "SELECT * FROM app.backtest_fills WHERE run_id=$1 ORDER BY id",
            run_id,
        )
        equity = await conn.fetch(
            """SELECT trade_day,equity_paisa FROM app.backtest_equity
               WHERE run_id=$1 ORDER BY trade_day""",
            run_id,
        )
    return {
        "run": decode(row),
        "metrics": dict(metrics) if metrics else None,
        "fills": [dict(f) for f in fills],
        "equity": [dict(e) for e in equity],
    }


@router.post("/runs", status_code=201)
async def create(request: Request, data: StudyInput) -> dict[str, Any]:
    try:
        async with request.app.state.pool.acquire() as conn:
            if not await conn.fetchval("SELECT 1 FROM app.universe WHERE symbol=$1", data.symbol):
                raise ValueError("Symbol is not in the stored universe")
            run_id = await run_study(
                conn,
                **data.model_dump(),
                settings=request.app.state.settings,
                now=request.app.state.clock.now(),
            )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return await result(request, run_id)
