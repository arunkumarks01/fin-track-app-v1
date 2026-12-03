"""Daily forward paper-test scanner.

Runs after the daily ingest + NSE archive load.  For each universe equity symbol,
evaluates the pipeline score on the last finalized close and submits paper market
buy orders for candidates that clear the minimum score threshold.

Flow per tick:
  1. advance() — fills pending orders and runs automatic exits for the last
     finalized NSE session.
  2. Compute regime once for the whole scan batch.
  3. For each universe equity: call candidate_report() with include_trade_plans=True
     to score the symbol and produce a sized entry plan in one shot.
  4. For each matched evaluation above the min-score threshold: submit a paper
     market buy order using the plan's stop and target.

Trailing stops are attached using PAPER_TRAILING_STOP_BPS (default 5%) and
PAPER_TRAILING_STOP_PAISA_MIN (₹50 floor).  The sandbox's advance loop
ratchets each stop upward on every profitable bar.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any
from uuid import uuid4

from app.core.config import Settings
from app.data.candles import UnknownSymbol
from app.sandbox.model import Instruction
from app.sandbox.store import PaperError, advance, submit
from app.scoring.regime import compute_regime
from app.scoring.reports import candidate_report

log = logging.getLogger(__name__)

_MAX_PARALLEL = 4  # concurrent symbol scans to bound DB + CPU pressure


async def _scan_symbol(
    pool: Any,
    symbol: str,
    now: datetime,
    account_id: int,
    min_score: int,
    settings: Settings,
    regime: Any,
) -> list[Instruction]:
    """Return Instructions for every pipeline-matched evaluation above min_score."""
    instructions: list[Instruction] = []
    try:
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
                include_trade_plans=True,
                paper_account_id=account_id,
                regime=regime,
            )
    except UnknownSymbol:
        return instructions

    score = report.get("score") or {}
    if score.get("blocked") or score.get("total", 0) < min_score:
        return instructions
    if report.get("data_status") not in ("ok", "warming_up"):
        return instructions

    for ev in report.get("evaluations", []):
        if ev.get("status") != "matched":
            continue
        plan = ev.get("trade_plan")
        if not plan or plan.get("status") == "expired":
            continue
        levels = plan.get("levels") or {}
        sizing = plan.get("sizing") or {}
        stop_paisa = levels.get("stop_paisa")
        target_paisa = levels.get("target_paisa")
        units = sizing.get("units")
        if not stop_paisa or not target_paisa or not units:
            continue
        if stop_paisa >= target_paisa:
            continue
        instructions.append(
            Instruction(
                symbol=symbol,
                side="buy",
                kind="market",
                quantity=units,
                risk_stop_paisa=stop_paisa,
                risk_target_paisa=target_paisa,
                trailing_stop_bps=settings.paper_trailing_stop_bps,
                trailing_stop_paisa_min=settings.paper_trailing_stop_paisa_min,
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

    from datetime import date

    cursor_day: date = date.fromisoformat(adv["trade_day"])
    summary["advanced_to"] = str(cursor_day)
    log.info(
        "forward_scan: advanced account %d to %s (fills=%d)",
        account_id,
        cursor_day,
        adv.get("fills", 0),
    )

    # Step 2: load universe + compute regime once
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT symbol FROM app.universe WHERE kind='equity' AND symbol LIKE 'NSE:%'"
        )
    symbols = sorted(r["symbol"] for r in rows)

    async with pool.acquire() as conn:
        try:
            regime = await compute_regime(conn, now, settings)
        except Exception as exc:
            log.warning("forward_scan: regime computation failed: %s", exc)
            regime = None

    # Step 3: scan symbols with bounded parallelism
    min_score = settings.paper_forward_min_score
    sem = asyncio.Semaphore(_MAX_PARALLEL)

    async def scan_guarded(sym: str) -> tuple[str, list[Instruction] | Exception]:
        async with sem:
            try:
                return sym, await _scan_symbol(
                    pool, sym, now, account_id, min_score, settings, regime
                )
            except Exception as exc:
                return sym, exc

    scan_results: list[tuple[str, list[Instruction] | Exception]] = list(
        await asyncio.gather(*[scan_guarded(s) for s in symbols])
    )

    # Step 4: submit orders (one connection, sequential to respect paper constraints)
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
