"""Risk monitoring for real (Kite) positions.

Unlike a paper position, a real Kite position carries no FinTrack-originated trade plan —
the user may or may not have recorded a thesis/stop/target (`app.kite_position_plans`), and
it may or may not match a signal FinTrack itself produced (BTST or the scanner). Both links
are best-effort and explicitly labelled "none recorded" / "none found" rather than fabricated.

Risk scenarios reuse the existing Black-Scholes engine (`app.analytics.options`) for options,
and plain linear math for equity/futures. An option scenario that cannot source a verified
underlying spot, a verified rate/dividend assumption, or a usable implied volatility stays
`available: False` with a stated reason — never a guessed number (honest surfaces).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, cast

from app.analytics.assumptions import resolve_dividend_bps, resolve_rate_bps
from app.analytics.chain import years_to_expiry
from app.analytics.options import OptionType, PricingAssumptions, build_model, implied_volatility
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ, trading_date_of
from app.risk.correlation import portfolio_correlation
from app.risk.parameters import RiskParameters

RiskState = Literal["normal", "warning", "breach"]


@dataclass(frozen=True)
class PositionPlan:
    thesis: str | None
    stop_paisa: int | None
    target_paisa: int | None


def _loss_bps(cost_basis_paisa: int, pnl_paisa: int) -> int | None:
    if cost_basis_paisa <= 0 or pnl_paisa >= 0:
        return None
    return -pnl_paisa * 10_000 // cost_basis_paisa


def position_risk_state(
    position: dict[str, Any], plan: PositionPlan | None, risk: RiskParameters
) -> dict[str, Any]:
    """Pure: no stop recorded falls back to a configurable loss threshold, never a guessed stop."""
    flags: list[str] = []
    quantity = position.get("quantity")
    avg = position.get("average_price_paisa")
    last = position.get("last_price_paisa")
    pnl = position.get("pnl_paisa")
    if plan is None or plan.stop_paisa is None:
        flags.append("no_stop_recorded")
    state: RiskState = "normal"
    if plan is not None and plan.stop_paisa is not None and isinstance(last, int) and quantity:
        long = quantity > 0
        touched = (long and last <= plan.stop_paisa) or (not long and last >= plan.stop_paisa)
        if touched:
            flags.append("stop_touched")
            state = "breach"
    if state == "normal" and isinstance(avg, int) and isinstance(pnl, int) and quantity:
        cost_basis = abs(quantity) * avg
        loss_bps = _loss_bps(cost_basis, pnl)
        if loss_bps is not None:
            if loss_bps >= risk.live_default_stop_loss_bps:
                flags.append("unrealised_loss_beyond_default_threshold")
                state = "breach"
            elif loss_bps >= risk.live_default_stop_loss_bps // 2:
                state = "warning"
    if plan is not None and plan.target_paisa is not None and isinstance(last, int) and quantity:
        long = quantity > 0
        reached = (long and last >= plan.target_paisa) or (not long and last <= plan.target_paisa)
        if reached:
            flags.append("target_reached")
    return {"state": state, "flags": flags}


def _underlying_symbol(name: str, chain_index_spot: dict[str, str]) -> str:
    return chain_index_spot.get(name, f"NSE:{name}")


async def risk_scenarios(
    conn: Any,
    exchange: str,
    tradingsymbol: str,
    quantity: int,
    last_price_paisa: int | None,
    as_of: datetime,
    settings: Settings,
) -> dict[str, Any]:
    """Linear scenarios for equity/futures; Black-Scholes reprice for options."""
    bumps = settings.risk.live_scenario_bumps_pct
    instrument = await conn.fetchrow(
        """SELECT instrument_type, name, expiry, strike FROM app.instruments
           WHERE exchange = $1 AND tradingsymbol = $2""",
        exchange,
        tradingsymbol,
    )
    if instrument is None:
        return {"available": False, "reason": "instrument_not_found"}
    if last_price_paisa is None:
        return {"available": False, "reason": "last_price_unavailable"}
    kind = instrument["instrument_type"]
    if kind in ("EQ", "FUT"):
        return {
            "available": True,
            "basis": "linear",
            "bumps": [
                {
                    "change_pct": b,
                    "pnl_change_paisa": round(quantity * last_price_paisa * b / 100),
                }
                for b in bumps
            ],
        }
    if kind not in ("CE", "PE"):
        return {"available": False, "reason": f"unsupported_instrument_type_{kind}"}
    expiry = cast(date, instrument["expiry"])
    as_of_date = trading_date_of(as_of, MARKET_TZ)
    rate = await resolve_rate_bps(conn, as_of_date, settings)
    dividend = await resolve_dividend_bps(
        conn, instrument["name"], as_of_date, settings, expiry=expiry
    )
    rate_bps, dividend_bps = rate["bps"], dividend["bps_continuous"]
    if rate_bps is None or dividend_bps is None:
        return {
            "available": False,
            "reason": "rate_or_dividend_assumption_not_configured",
            "rate_unavailable_reason": rate.get("reason"),
            "dividend_unavailable_reason": dividend.get("reason"),
        }
    underlying_symbol = _underlying_symbol(instrument["name"], settings.chain_index_spot)
    spot_row = await conn.fetchrow(
        """SELECT close FROM app.ohlcv_candles
           WHERE symbol = $1 AND timeframe = '1d' AND ts <= $2
           ORDER BY ts DESC LIMIT 1""",
        underlying_symbol,
        as_of,
    )
    if spot_row is None:
        return {"available": False, "reason": "underlying_price_unavailable"}
    underlying_spot = spot_row["close"]
    index = instrument["name"] in settings.chain_index_spot
    years = years_to_expiry(expiry, as_of, index)
    if years <= 0:
        return {"available": False, "reason": "contract_expired"}
    assumptions = PricingAssumptions(
        rate_bps / 10_000, dividend_bps / 10_000, dividend.get("upcoming_cash_dividends") or ()
    )
    option_kind = cast(OptionType, kind)
    current = build_model(underlying_spot, instrument["strike"], years, assumptions, option_kind)
    iv = implied_volatility(current, float(last_price_paisa), 5.0)
    if iv is None:
        return {"available": False, "reason": "implied_volatility_unavailable"}
    results = []
    for b in bumps:
        bumped_spot = round(underlying_spot * (1 + b / 100))
        bumped = build_model(bumped_spot, instrument["strike"], years, assumptions, option_kind)
        projected = round(bumped.price(iv))
        results.append(
            {
                "underlying_change_pct": b,
                "projected_premium_paisa": projected,
                "pnl_change_paisa": quantity * (projected - last_price_paisa),
            }
        )
    return {
        "available": True,
        "basis": "black_scholes",
        "underlying_symbol": underlying_symbol,
        "underlying_spot_paisa": underlying_spot,
        "implied_volatility_pct": round(iv * 100, 2),
        "assumptions": {
            "rate_bps": rate_bps,
            "rate_source": rate.get("source"),
            "rate_effective_date": rate.get("effective_date"),
            "dividend_bps": dividend_bps,
            "dividend_source": dividend.get("source"),
            "dividend_effective_date": dividend.get("effective_date") or dividend.get("as_of_date"),
            "cash_dividends_used": bool(assumptions.cash_dividends),
        },
        "bumps": results,
    }


async def correlated_exposure(
    conn: Any, underlyings: dict[str, str], as_of: datetime, risk: RiskParameters
) -> dict[str, int | None]:
    """Max pairwise correlation (bps) of each position's underlying against the rest held.

    `underlyings` maps each position key (e.g. "NSE:RELIANCE25DECFUT") to its resolved
    equity/index underlying symbol. Positions sharing an underlying are collapsed to one
    entry before correlation is measured, since the same underlying always correlates
    perfectly with itself and would otherwise distort the read.
    """
    distinct = sorted(set(underlyings.values()))
    out: dict[str, int | None] = {}
    for key, underlying in underlyings.items():
        value = await portfolio_correlation(
            conn,
            underlying,
            distinct,
            as_of,
            risk.correlation_window_sessions,
            risk.correlation_min_observations,
        )
        out[key] = value
    return out


def portfolio_risk_summary(positions: list[dict[str, Any]], risk: RiskParameters) -> dict[str, Any]:
    """Pure aggregate over already risk-enriched position rows.

    Each row is expected to carry: `notional_paisa` (abs(quantity) * last_price, or None),
    `underlying` (grouping key), `overnight` (bool: product != 'MIS'), `risk_state`,
    `correlation_bps` (optional). Sector concentration is not computed — FinTrack has no
    verified sector reference data, and a guessed one would violate honest surfaces.
    """
    sized = [p for p in positions if isinstance(p.get("notional_paisa"), int)]
    total = sum(p["notional_paisa"] for p in sized)
    flags: list[str] = []
    state: RiskState = "normal"
    for p in positions:
        if p.get("risk_state") == "breach":
            state = "breach"
        elif p.get("risk_state") == "warning" and state != "breach":
            state = "warning"
    no_stop = sum(1 for p in positions if "no_stop_recorded" in p.get("flags", []))
    if no_stop:
        flags.append(f"{no_stop} position(s) with no stop recorded")
    concentration_pct = None
    if total > 0:
        by_underlying: dict[str, int] = {}
        for p in sized:
            by_underlying[p["underlying"]] = (
                by_underlying.get(p["underlying"], 0) + p["notional_paisa"]
            )
        worst_underlying, worst_notional = max(by_underlying.items(), key=lambda kv: kv[1])
        concentration_pct = round(worst_notional * 100 / total, 1)
        warn_bps = risk.live_concentration_warn_bps
        if warn_bps is not None and worst_notional * 10_000 // total >= warn_bps:
            flags.append(f"Concentration in {worst_underlying} ({concentration_pct}%)")
            if state == "normal":
                state = "warning"
    overnight_pct = None
    if total > 0:
        overnight_notional = sum(p["notional_paisa"] for p in sized if p.get("overnight"))
        overnight_pct = round(overnight_notional * 100 / total, 1)
        warn_bps = risk.live_overnight_notional_warn_bps
        if warn_bps is not None and overnight_notional * 10_000 // total >= warn_bps:
            flags.append(f"Overnight exposure {overnight_pct}% of open notional")
            if state == "normal":
                state = "warning"
    best_corr = max(
        (p["correlation_bps"] for p in positions if isinstance(p.get("correlation_bps"), int)),
        default=None,
    )
    if (
        best_corr is not None
        and risk.correlation_limit_bps is not None
        and best_corr >= risk.correlation_limit_bps
    ):
        flags.append("Correlated exposure above the configured limit")
        if state == "normal":
            state = "warning"
    return {
        "state": state,
        "total_notional_paisa": total if sized else None,
        "concentration_pct": concentration_pct,
        "overnight_exposure_pct": overnight_pct,
        "max_correlation_bps": best_corr,
        "flags": flags,
        "note": "Sector concentration is not shown: no verified sector reference data exists.",
    }
