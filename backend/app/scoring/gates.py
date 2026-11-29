"""Hard-gate checks. A candidate must pass all gates before the pipeline scores it.

Gates:
  G1 — Minimum market cap (liquidity proxy)
  G2 — Minimum average daily traded value
  G3 — ASM/GSM surveillance list  [STUB — feed not yet wired]
  G4 — Earnings blackout (board meeting with results within N days)
  G5 — Price band / circuit filter  [STUB — feed not yet wired]
  G6 — R:R quality and stop-distance sanity from the best matched trade plan

A failure in any gate sets the pipeline total to 0 and surfaces the reason.
Warnings (from stubs) are recorded but do not block the candidate.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class GateResult:
    passed: bool
    failures: tuple[str, ...]
    warnings: tuple[str, ...]


async def check_gates(
    conn: Any,
    symbol: str,
    trade_date: date,
    fundamentals: dict[str, Any] | None,
    matched_evaluations: list[dict[str, Any]],
    current: dict[str, Any],
    settings: Any,
) -> GateResult:
    """Return a GateResult for the given candidate as of *trade_date*."""
    cfg = settings.scoring
    failures: list[str] = []
    warnings: list[str] = []

    # G1: Minimum market cap
    if fundamentals:
        cap = fundamentals.get("market_cap_paisa")
        if cap is not None:
            # gate_min_market_cap_cr in Cr; 1 Cr = 10^7 rupees = 10^9 paisa
            min_paisa = cfg.gate_min_market_cap_cr * 10_000_000 * 100
            if cap < min_paisa:
                cap_cr = round(cap / (10_000_000 * 100))
                failures.append(
                    f"Market cap ₹{cap_cr} Cr below minimum ₹{cfg.gate_min_market_cap_cr} Cr"
                )

    # G2: Minimum average daily traded value
    volume_sma = current.get("volume_sma")
    close = current.get("close_paisa")
    if volume_sma is not None and close is not None and volume_sma > 0 and close > 0:
        # Approx avg daily value in paisa (shares * price)
        avg_daily_value_paisa = float(volume_sma) * float(close)
        # Minimum ₹1 Cr = 10^9 paisa
        if avg_daily_value_paisa < 1_000_000_000:
            avg_cr = avg_daily_value_paisa / 1_000_000_000
            failures.append(f"Avg daily value ~₹{avg_cr:.2f} Cr below ₹1 Cr minimum (illiquid)")

    # G3: ASM/GSM — stub until feed is available
    warnings.append("G3: ASM/GSM check not yet implemented — feed pending")
    _log.debug("G3 ASM/GSM check skipped for %s (feed not wired)", symbol)

    # G4: Earnings blackout
    upcoming_results = await conn.fetchrow(
        """SELECT meeting_date FROM app.board_meetings
           WHERE symbol = $1
             AND is_results = true
             AND meeting_date > $2
             AND meeting_date <= ($2 + ($3 * interval '1 day'))
           ORDER BY meeting_date LIMIT 1""",
        symbol,
        trade_date,
        cfg.gate_earnings_blackout_days,
    )
    if upcoming_results:
        days_away = (upcoming_results["meeting_date"] - trade_date).days
        failures.append(
            f"Results in {days_away} day{'s' if days_away != 1 else ''}"
            f" ({upcoming_results['meeting_date']})"
        )

    # G5: Price band / circuit filter — stub until feed is available
    warnings.append("G5: Price band/circuit check not yet implemented — feed pending")
    _log.debug("G5 price band check skipped for %s (feed not wired)", symbol)

    # G6: R:R quality and stop-distance sanity
    if matched_evaluations:
        best_rr_bps = 0
        stop_atr: float | None = None

        for ev in matched_evaluations:
            plan = ev.get("trade_plan")
            if not (plan and isinstance(plan, dict)):
                continue
            rr = plan.get("reward_risk_bps") or 0
            if rr > best_rr_bps:
                best_rr_bps = rr
            # Check stop distance in ATR multiples
            stop = plan.get("stop_paisa")
            entry = plan.get("entry_limit_paisa")
            atr = plan.get("atr_paisa")
            if stop and entry and atr and atr > 0:
                dist_atr = abs(int(entry) - int(stop)) / int(atr)
                stop_atr = dist_atr if stop_atr is None else min(stop_atr, dist_atr)

        if best_rr_bps > 0 and best_rr_bps < cfg.gate_min_rr_bps:
            failures.append(
                f"Best R:R {best_rr_bps / 10000:.2f}:1 "
                f"below minimum {cfg.gate_min_rr_bps / 10000:.1f}:1 (G6)"
            )
        if stop_atr is not None:
            if stop_atr < cfg.gate_stop_min_atr:
                failures.append(
                    f"Stop distance {stop_atr:.1f}x ATR — too tight "
                    f"(min {cfg.gate_stop_min_atr}x, G6)"
                )
            elif stop_atr > cfg.gate_stop_max_atr:
                failures.append(
                    f"Stop distance {stop_atr:.1f}x ATR — too wide "
                    f"(max {cfg.gate_stop_max_atr}x, G6)"
                )

    return GateResult(
        passed=not failures,
        failures=tuple(failures),
        warnings=tuple(warnings),
    )
