"""Intraday stop/target monitor for open paper positions.

Runs every 2 minutes during market hours (09:15-15:30 IST).  For each open
buy position in a realistic account it replays all 1-minute bars since the
last check, ratcheting the trailing stop on every new high and firing an
immediate exit fill the moment the bar's low touches the stop (or the bar's
high touches the target).

The daily advance() in store.py remains the authoritative tick for new
entries and EOD trailing-stop updates.  The two paths are race-safe: the
intraday monitor sets exit_order_id / exit_reason inside a transaction
that locks the entry order row, so advance() skips already-closed positions.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, time, timedelta
from typing import Any
from uuid import uuid4

from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ
from app.risk.plans import BPS
from app.sandbox.exits import detect_exit, exit_instruction
from app.sandbox.model import Bar, Instruction, fees, sold_cost
from app.sandbox.parameters import PaperParameters
from app.sandbox.trailing import calculate_trailing_sl, should_update_trailing_sl

log = logging.getLogger(__name__)

_MARKET_OPEN = time(9, 15)
_MARKET_CLOSE = time(15, 30)


def _in_market_hours(now: datetime) -> bool:
    t = now.astimezone(MARKET_TZ).time()
    return _MARKET_OPEN <= t <= _MARKET_CLOSE


async def run(
    pool: Any,
    account_id: int,
    now: datetime,
    settings: Settings,
) -> dict[str, Any]:
    """Check all open positions against the latest 1m bars. Returns a summary dict."""
    if not _in_market_hours(now):
        return {"skipped": "outside market hours"}

    summary: dict[str, Any] = {
        "account_id": account_id,
        "checked": 0,
        "exits": 0,
        "errors": [],
    }

    async with pool.acquire() as conn:
        account = await conn.fetchrow(
            "SELECT paper_parameters, paper_mode FROM app.paper_accounts WHERE id=$1",
            account_id,
        )
        if account is None or account["paper_mode"] != "realistic":
            return {"skipped": "account not found or not in realistic mode"}

        entries = await conn.fetch(
            """SELECT o.id, o.account_id, o.symbol, o.filled, o.instruction,
                      o.current_stop_paisa, o.highest_paisa_seen,
                      o.trailing_stop_bps, o.trailing_stop_paisa_min,
                      o.intraday_checked_ts
               FROM app.paper_orders o
               WHERE o.account_id = $1
                 AND o.side = 'buy'
                 AND o.filled > 0
                 AND o.exit_order_id IS NULL
                 AND o.exit_reason IS NULL
               ORDER BY o.id""",
            account_id,
        )

    model = PaperParameters.model_validate_json(account["paper_parameters"])

    for entry in entries:
        try:
            exited = await _check_one(pool, entry, now, model)
            summary["checked"] += 1
            if exited:
                summary["exits"] += 1
        except Exception as exc:
            summary["errors"].append(f"{entry['symbol']}: {exc}")
            log.warning("intraday_monitor: %s: %s", entry["symbol"], exc)

    return summary


async def _check_one(
    pool: Any,
    entry: Any,
    now: datetime,
    model: PaperParameters,
) -> bool:
    """Process 1m bars for one position. Returns True if an exit was fired."""
    symbol: str = entry["symbol"]

    async with pool.acquire() as conn:
        sid: int | None = await conn.fetchval(
            "SELECT sid FROM app.instrument_ids WHERE symbol=$1", symbol
        )
    if sid is None:
        return False

    # Start from the last processed bar or today's market open.
    local_now = now.astimezone(MARKET_TZ)
    today_open = datetime.combine(local_now.date(), _MARKET_OPEN, MARKET_TZ)
    since: datetime = entry["intraday_checked_ts"] or today_open

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT ts, open, high, low, close FROM app.ohlcv_1m
               WHERE sid=$1 AND ts > $2 AND ts <= $3
               ORDER BY ts""",
            sid,
            since,
            now - timedelta(seconds=30),  # exclude the incomplete current bar
        )

    if not rows:
        return False

    instruction = Instruction.model_validate_json(entry["instruction"])
    current_stop: int | None = entry["current_stop_paisa"] or instruction.risk_stop_paisa
    highest: int = int(entry["highest_paisa_seen"] or 0)
    last_ts: datetime = since

    for row in rows:
        bar = Bar(
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=0,
        )

        # Ratchet trailing stop intraday: update highest from bar.high, then recalculate.
        if entry["trailing_stop_bps"]:
            new_highest = max(highest, bar.high)
            candidate = calculate_trailing_sl(
                buy_order=True,
                highest_paisa_seen=new_highest,
                lowest_paisa_seen=0,
                trailing_stop_bps=int(entry["trailing_stop_bps"]),
                trailing_stop_paisa_min=int(entry["trailing_stop_paisa_min"]),
            )
            if should_update_trailing_sl(current_stop, candidate, buy_order=True):
                current_stop = candidate
            highest = new_highest

        trigger = detect_exit(
            instruction, bar, int(entry["filled"]), current_stop_paisa=current_stop
        )
        if trigger:
            await _fire_exit(pool, entry, instruction, trigger, bar, row["ts"], model)
            return True

        last_ts = row["ts"]

    # No exit: persist the updated highest and trailing stop for the next check.
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE app.paper_orders
               SET intraday_checked_ts=$1,
                   highest_paisa_seen=GREATEST(COALESCE(highest_paisa_seen,0), $2),
                   current_stop_paisa=$3
               WHERE id=$4""",
            last_ts,
            highest if highest > 0 else None,
            current_stop,
            entry["id"],
        )
    return False


async def _fire_exit(
    pool: Any,
    entry: Any,
    instruction: Instruction,
    trigger: Any,
    bar: Bar,
    bar_ts: datetime,
    model: PaperParameters,
) -> None:
    """Record an intraday exit atomically: sell order + fill + position + account."""
    quantity = int(entry["filled"])
    slip = (trigger.price * model.slippage_bps + BPS - 1) // BPS
    price = max(bar.low, trigger.price - slip)
    notional = price * quantity
    breakdown = fees(notional, "sell", model)
    total_fees = sum(breakdown.values())
    exit_instr = exit_instruction(instruction, trigger, quantity)

    async with pool.acquire() as conn, conn.transaction():
        # Lock entry order and confirm it is still open.
        still_open = await conn.fetchrow(
            """SELECT id FROM app.paper_orders
                   WHERE id=$1 AND exit_order_id IS NULL AND exit_reason IS NULL
                   FOR UPDATE""",
            entry["id"],
        )
        if not still_open:
            return  # advance() closed it first

        account = await conn.fetchrow(
            "SELECT cash_paisa, realized_paisa FROM app.paper_accounts WHERE id=$1 FOR UPDATE",
            entry["account_id"],
        )
        if account is None:
            return

        position = await conn.fetchrow(
            "SELECT quantity, cost_paisa FROM app.paper_positions"
            " WHERE account_id=$1 AND symbol=$2",
            entry["account_id"],
            entry["symbol"],
        )
        if position is None:
            return

        allocated = sold_cost(int(position["cost_paisa"]), int(position["quantity"]), quantity)
        outcome = notional - total_fees - allocated

        exit_order = await conn.fetchrow(
            """INSERT INTO app.paper_orders
                   (account_id,request_id,symbol,side,kind,status,
                    quantity,filled,instruction,created_at,detail)
                   VALUES($1,$2,$3,'sell','market','filled',
                          $4,$4,$5::jsonb,$6,$7)
                   RETURNING id""",
            entry["account_id"],
            uuid4(),
            entry["symbol"],
            quantity,
            exit_instr.model_dump_json(),
            bar_ts,
            f"Intraday {trigger.reason} at {trigger.price} paisa",
        )

        await conn.execute(
            """INSERT INTO app.paper_fills
                   (order_id,trade_day,quantity,price_paisa,
                    fees_paisa,fee_breakdown,realized_paisa)
                   VALUES($1,$2,$3,$4,$5,$6::jsonb,$7)""",
            exit_order["id"],
            bar_ts.astimezone(MARKET_TZ).date(),
            quantity,
            price,
            total_fees,
            json.dumps(breakdown),
            outcome,
        )

        await conn.execute(
            """UPDATE app.paper_orders
                   SET exit_order_id=$1, exit_reason=$2, exit_triggered_at=$3
                   WHERE id=$4""",
            exit_order["id"],
            trigger.reason,
            bar_ts,
            entry["id"],
        )

        left = int(position["quantity"]) - quantity
        if left > 0:
            await conn.execute(
                """UPDATE app.paper_positions
                       SET quantity=$1, cost_paisa=$2
                       WHERE account_id=$3 AND symbol=$4""",
                left,
                int(position["cost_paisa"]) - allocated,
                entry["account_id"],
                entry["symbol"],
            )
        else:
            await conn.execute(
                "DELETE FROM app.paper_positions WHERE account_id=$1 AND symbol=$2",
                entry["account_id"],
                entry["symbol"],
            )

        await conn.execute(
            """UPDATE app.paper_accounts
                   SET cash_paisa=$1, realized_paisa=$2
                   WHERE id=$3""",
            account["cash_paisa"] + notional - total_fees,
            account["realized_paisa"] + outcome,
            entry["account_id"],
        )

    log.info(
        "intraday_monitor: exit %s account=%d reason=%s bar_ts=%s price=%d",
        entry["symbol"],
        entry["account_id"],
        trigger.reason,
        bar_ts.isoformat(),
        price,
    )
