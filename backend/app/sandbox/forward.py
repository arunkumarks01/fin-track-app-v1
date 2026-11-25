"""Daily forward paper-test scanner.

Runs after the daily ingest + NSE archive load.  For each universe equity symbol,
scans all v2 strategy signals on the last finalized close and submits paper
market buy orders with ATR stop and pivot/2R target.

Flow per tick:
  1. advance() — fills pending orders and runs automatic exits for the last
     finalized NSE session.
  2. For each universe equity: fetch ~_FETCH_BARS ohlcv_candles bars, run all
     v2 signal rules, check if any fired on cursor_day's close.
  3. For each signal: compute the entry plan (ATR stop + pivot resistance target)
     and submit a paper market buy order.

No trailing stop is attached — the sandbox's _automatic_exits() enforces the
hard stop and target from day one.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from app.analytics.indicators import Bar
from app.backtest.plan import compute_entry_plans, wilder_atr_series
from app.backtest.signals import materialise_daily_long_signals
from app.backtest.strategies import DAILY_LONG_BASELINES, DailyLongSpec
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ, canonical_daily_ts
from app.sandbox.model import Instruction
from app.sandbox.store import PaperError, advance, submit

log = logging.getLogger(__name__)

_FETCH_BARS = 850  # bars fetched per symbol (covers all indicator warmups)
_MAX_PARALLEL = 4  # concurrent symbol scans to bound DB + CPU pressure


def _v2_specs() -> tuple[DailyLongSpec, ...]:
    return tuple(
        s for s in DAILY_LONG_BASELINES if s.capital_per_trade_paisa > 0 or s.stop_lookback_bars > 0
    )


async def _fetch_bars(
    conn: Any,
    symbol: str,
    benchmark_symbol: str,
    n: int,
) -> tuple[tuple[Bar, ...], dict[int, int]]:
    rows = await conn.fetch(
        """SELECT ts, open, high, low, close, volume
           FROM app.ohlcv_candles
           WHERE symbol=$1 AND timeframe='1d'
           ORDER BY ts DESC LIMIT $2""",
        symbol,
        n,
    )
    if not rows:
        return (), {}
    bars: tuple[Bar, ...] = tuple(
        Bar(int(r["ts"].timestamp()), r["open"], r["high"], r["low"], r["close"], r["volume"])
        for r in reversed(rows)
    )
    nifty_rows = await conn.fetch(
        """SELECT ts, close FROM app.ohlcv_candles
           WHERE symbol=$1 AND timeframe='1d' AND ts >= $2
           ORDER BY ts""",
        benchmark_symbol,
        rows[-1]["ts"],
    )
    benchmark = {int(r["ts"].timestamp()): r["close"] for r in nifty_rows}
    return bars, benchmark


async def _scan_symbol(
    pool: Any,
    symbol: str,
    cursor_ts: int,
    specs: tuple[DailyLongSpec, ...],
    settings: Settings,
) -> list[Instruction]:
    """Return Instructions for every v2 signal that fired on cursor_ts for this symbol."""
    instructions: list[Instruction] = []
    benchmark_sym = settings.intraday_benchmarks.get("NSE", "NSE:NIFTY 50")
    async with pool.acquire() as conn:
        bars, benchmark = await _fetch_bars(conn, symbol, benchmark_sym, _FETCH_BARS)
    if not bars or bars[-1].t != cursor_ts:
        return instructions
    minimum = settings.analytics_periods.minimum_history()
    # Keep only bars that land on a benchmark session (required by signal rules)
    bars = tuple(b for b in bars if b.t in benchmark)
    if len(bars) < minimum + 1:
        return instructions
    try:
        signals = await asyncio.to_thread(
            materialise_daily_long_signals, bars, benchmark, settings.analytics_periods
        )
    except Exception as exc:
        log.warning("forward_scan signal error %s: %s", symbol, exc)
        return instructions
    try:
        atr: dict[int, int] = await asyncio.to_thread(wilder_atr_series, bars)
    except Exception as exc:
        log.warning("forward_scan ATR error %s: %s", symbol, exc)
        return instructions
    for spec in specs:
        if not any(s.strategy_id == spec.strategy_id and s.timestamp == cursor_ts for s in signals):
            continue
        try:
            plans = await asyncio.to_thread(
                compute_entry_plans,
                bars,
                signals,
                spec.strategy_id,
                spec.stop_lookback_bars,
                atr,
                spec.resistance_lookback_sessions or 252,
            )
        except Exception as exc:
            log.warning("forward_scan plan error %s %s: %s", symbol, spec.strategy_id, exc)
            continue
        plan = plans.get(cursor_ts)
        if plan is None:
            continue
        close_price = bars[-1].close
        if plan.stop_paisa >= close_price:
            log.debug(
                "forward_scan: %s %s stop %d >= close %d, skipping",
                symbol,
                spec.strategy_id,
                plan.stop_paisa,
                close_price,
            )
            continue
        one_r = close_price - plan.stop_paisa
        min_target = close_price + 2 * one_r
        above = [r for r in plan.resistance_candidates if r >= min_target]
        target = above[0] if above else min_target
        qty = max(1, spec.capital_per_trade_paisa // close_price)
        instructions.append(
            Instruction(
                symbol=symbol,
                side="buy",
                kind="market",
                quantity=qty,
                risk_stop_paisa=plan.stop_paisa,
                risk_target_paisa=target,
            )
        )
    return instructions


async def run(
    pool: Any,
    settings: Settings,
    now: datetime,
    account_id: int,
) -> dict[str, Any]:
    """
    One forward-test tick: advance → scan universe → submit orders.
    Returns a summary dict (logged by the scheduler).
    """
    summary: dict[str, Any] = {
        "account_id": account_id,
        "advanced_to": None,
        "signals_found": 0,
        "orders_submitted": 0,
        "orders_skipped": 0,
        "errors": [],
    }

    # Step 1: advance the account one verified day
    async with pool.acquire() as conn:
        account = await conn.fetchrow(
            "SELECT cursor_day FROM app.paper_accounts WHERE id=$1", account_id
        )
    if account is None:
        summary["errors"].append(f"paper account {account_id} not found")
        return summary

    async with pool.acquire() as conn:
        try:
            adv = await advance(conn, account_id, account["cursor_day"], now, settings)
        except PaperError as exc:
            summary["errors"].append(f"advance: {exc}")
            return summary

    cursor_day: date = date.fromisoformat(adv["trade_day"])
    cursor_ts = int(canonical_daily_ts(cursor_day, MARKET_TZ).timestamp())
    summary["advanced_to"] = str(cursor_day)
    log.info(
        "forward_scan: advanced account %d to %s (fills=%d)",
        account_id,
        cursor_day,
        adv.get("fills", 0),
    )

    # Step 2: load universe
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT symbol FROM app.universe WHERE kind='equity' AND symbol LIKE 'NSE:%'"
        )
    symbols = sorted(r["symbol"] for r in rows)

    # Step 3: scan symbols with bounded parallelism
    specs = _v2_specs()
    sem = asyncio.Semaphore(_MAX_PARALLEL)

    async def scan_guarded(sym: str) -> tuple[str, list[Instruction] | Exception]:
        async with sem:
            try:
                return sym, await _scan_symbol(pool, sym, cursor_ts, specs, settings)
            except Exception as exc:
                return sym, exc

    scan_results: list[tuple[str, list[Instruction] | Exception]] = list(
        await asyncio.gather(*[scan_guarded(s) for s in symbols])
    )

    # Step 4: submit orders
    async with pool.acquire() as conn:
        for sym, result in scan_results:
            if isinstance(result, Exception):
                summary["errors"].append(f"{sym}: {result}")
                continue
            for instruction in result:
                summary["signals_found"] += 1
                try:
                    await submit(conn, account_id, uuid4(), instruction, now)
                    summary["orders_submitted"] += 1
                except PaperError as exc:
                    msg = str(exc)
                    if "one open position" in msg or "exceeds available" in msg:
                        summary["orders_skipped"] += 1
                    else:
                        summary["errors"].append(f"{sym}: {msg}")

    if summary["signals_found"] or summary["errors"]:
        log.info(
            "forward_scan: account=%d day=%s signals=%d submitted=%d skipped=%d errors=%d",
            account_id,
            cursor_day,
            summary["signals_found"],
            summary["orders_submitted"],
            summary["orders_skipped"],
            len(summary["errors"]),
        )
    return summary
