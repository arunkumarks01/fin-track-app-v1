"""Multi-leg option strategy submission for the paper sandbox.

Submits all legs atomically inside a single transaction.  The combined
max_risk_paisa (defined for strategies with limited risk, e.g. iron condor)
is checked against available cash in realistic mode before any order is placed.
Unlimited-risk strategies (naked calls, short straddles) are accepted in
learning mode and rejected in realistic mode.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from app.options.payoff import Leg as PayoffLeg
from app.options.payoff import strategy_summary
from app.sandbox.model import Instruction
from app.sandbox.store import PaperError, submit

log = logging.getLogger(__name__)


async def submit_strategy(
    conn: Any,
    account_id: int,
    strategy_type: str,
    underlying: str,
    legs: list[PayoffLeg],
    expiry_date: date | None,
    now: datetime,
    *,
    spot_paisa: int | None = None,
) -> dict[str, Any]:
    """Submit a multi-leg strategy as a group.

    Returns a dict with strategy_id and the list of submitted order IDs.
    Raises PaperError on margin failure or other constraint violation.
    """
    account = await conn.fetchrow(
        "SELECT cash_paisa, paper_mode FROM app.paper_accounts WHERE id = $1",
        account_id,
    )
    if account is None:
        raise PaperError(f"paper account {account_id} not found")

    summary = strategy_summary(legs, spot_paisa=spot_paisa)
    ml = summary["max_risk_paisa"]  # None = unlimited
    net_prem: int = summary["net_premium_paisa"]  # type: ignore[assignment]

    if account["paper_mode"] == "realistic":
        if ml is None:
            raise PaperError(
                "Unlimited-risk strategies are not allowed in realistic mode. "
                "Switch to learning mode or choose a defined-risk strategy."
            )
        if isinstance(ml, int) and ml > 0 and account["cash_paisa"] < ml:
            raise PaperError(
                f"Insufficient cash for this strategy. "
                f"Required: Rs{ml // 100}, available: Rs{account['cash_paisa'] // 100}"
            )

    # Create the strategy group record first
    strategy_id: int = await conn.fetchval(
        """INSERT INTO app.paper_strategies
               (account_id, strategy_type, underlying, expiry_date,
                max_risk_paisa, net_premium_paisa)
           VALUES ($1, $2, $3, $4, $5, $6)
           RETURNING id""",
        account_id,
        strategy_type,
        underlying,
        expiry_date,
        ml,
        net_prem,
    )

    # Map PayoffLeg to paper Instruction and submit each leg
    order_ids: list[int] = []
    for leg in legs:
        instr = _leg_to_instruction(leg, underlying)
        result = await submit(conn, account_id, uuid4(), instr, now)
        order_id: int = result["id"]

        # Tag the order with the strategy group
        await conn.execute(
            "UPDATE app.paper_orders SET strategy_id = $1 WHERE id = $2",
            strategy_id,
            order_id,
        )
        order_ids.append(order_id)

    log.info(
        "multileg: strategy_id=%d type=%s legs=%d account=%d",
        strategy_id,
        strategy_type,
        len(legs),
        account_id,
    )
    return {"strategy_id": strategy_id, "order_ids": order_ids}


def _leg_to_instruction(leg: PayoffLeg, underlying: str) -> Instruction:
    """Convert a payoff Leg into a paper sandbox Instruction."""
    if leg.option_type == "stock":
        return Instruction(
            symbol=underlying,
            side=leg.side,
            kind="market",
            quantity=leg.units,
        )
    # Options: construct the NSE symbol for the contract
    # Format: NSE:NIFTY24DEC2400CE  — simplified; real chains use Kite tradingsymbol
    suffix = "CE" if leg.option_type == "call" else "PE"
    strike_rupees = leg.strike_paisa // 100
    symbol = f"{underlying}{strike_rupees}{suffix}"
    return Instruction(
        symbol=symbol,
        side=leg.side,
        kind="market",
        quantity=leg.units,
        risk_stop_paisa=None,
        risk_target_paisa=None,
    )


async def get_strategies(conn: Any, account_id: int) -> list[dict[str, Any]]:
    """List all strategy groups for an account with their leg orders."""
    rows = await conn.fetch(
        """SELECT s.id, s.strategy_type, s.underlying, s.expiry_date,
                  s.status, s.max_risk_paisa, s.net_premium_paisa, s.created_at,
                  array_agg(o.id ORDER BY o.id) FILTER (WHERE o.id IS NOT NULL) AS order_ids
           FROM app.paper_strategies s
           LEFT JOIN app.paper_orders o ON o.strategy_id = s.id
           WHERE s.account_id = $1
           GROUP BY s.id
           ORDER BY s.created_at DESC""",
        account_id,
    )
    return [dict(r) for r in rows]
