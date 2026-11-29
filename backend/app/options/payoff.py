"""Multi-leg option payoff engine.

Pure integer-paisa arithmetic — no Black-Scholes, no implied vol.
Payoff is computed at expiry only: intrinsic value minus premium paid.

Leg sign convention:
  - side="buy"  → paid `premium_paisa` upfront, receive intrinsic at expiry
  - side="sell" → received `premium_paisa` upfront, pay intrinsic at expiry

All prices in integer paisa.  Unlimited profit/loss is represented as None.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

OptionType = Literal["call", "put", "stock"]
Side = Literal["buy", "sell"]

_INF = 10_000_000_000  # 100 million rupees — sentinel for "effectively unlimited"


@dataclass(frozen=True)
class Leg:
    option_type: OptionType
    side: Side
    strike_paisa: int  # 0 for stock legs
    premium_paisa: int  # price paid (buy) or received (sell) per unit
    quantity: int  # number of contracts / shares
    lot_size: int = 1  # multiplier (1 for equities, contract size for options)

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.premium_paisa < 0:
            raise ValueError("premium_paisa must be non-negative")
        if self.option_type != "stock" and self.strike_paisa <= 0:
            raise ValueError("strike_paisa must be positive for options")

    @property
    def units(self) -> int:
        return self.quantity * self.lot_size

    def intrinsic_paisa(self, price_paisa: int) -> int:
        """Intrinsic value per unit at expiry (always >= 0)."""
        if self.option_type == "call":
            return max(0, price_paisa - self.strike_paisa)
        if self.option_type == "put":
            return max(0, self.strike_paisa - price_paisa)
        return price_paisa  # stock: full price

    def pnl_paisa(self, price_paisa: int) -> int:
        """Net P&L for this leg at expiry at the given underlying price."""
        intrinsic = self.intrinsic_paisa(price_paisa)
        if self.side == "buy":
            return (intrinsic - self.premium_paisa) * self.units
        else:
            return (self.premium_paisa - intrinsic) * self.units


def payoff_at_expiry(legs: list[Leg], price_paisa: int) -> int:
    """Combined net P&L for all legs at the given underlying price at expiry."""
    return sum(leg.pnl_paisa(price_paisa) for leg in legs)


def payoff_curve(legs: list[Leg], price_range: list[int]) -> list[int]:
    """P&L at each price in price_range (integer paisa)."""
    return [payoff_at_expiry(legs, p) for p in price_range]


def breakeven_prices(legs: list[Leg], price_range: list[int]) -> list[int]:
    """Approximate zero-crossings within price_range (sign changes between adjacent points)."""
    pnls = payoff_curve(legs, price_range)
    result: list[int] = []
    for i in range(1, len(pnls)):
        p0, p1 = pnls[i - 1], pnls[i]
        if p0 == 0:
            result.append(price_range[i - 1])
        elif p1 == 0:
            pass  # will be caught as p0==0 on next iteration
        elif (p0 < 0) != (p1 < 0):
            # Linear interpolation to nearest paisa
            ratio = abs(p0) / (abs(p0) + abs(p1))
            be = price_range[i - 1] + round(ratio * (price_range[i] - price_range[i - 1]))
            result.append(be)
    return sorted(set(result))


def _scan_range(legs: list[Leg], *, n_points: int = 2000, center: int | None = None) -> list[int]:
    """Scan range: 0 to 2x the highest strike, or 50% around center."""
    strikes = [
        leg.strike_paisa for leg in legs if leg.option_type != "stock" and leg.strike_paisa > 0
    ]
    if not strikes:
        if center is None:
            raise ValueError("Need strikes or a center price")
        low = max(1, center // 2)
        high = center * 2
    else:
        low = 1
        high = max(strikes) * 2
    step = max(1, (high - low) // n_points)
    return list(range(low, high + step, step))


def _upside_net_units(legs: list[Leg]) -> int:
    """Net units with unbounded payoff as price → ∞ (long calls/stock minus short calls/stock)."""
    total = 0
    for leg in legs:
        if leg.option_type in ("call", "stock"):
            total += leg.units if leg.side == "buy" else -leg.units
    return total


def _downside_net_short_stock(legs: list[Leg]) -> int:
    """Net short-stock units (unlimited loss as price rises for short stock)."""
    total = 0
    for leg in legs:
        if leg.option_type == "stock":
            total += leg.units if leg.side == "sell" else 0
    return total


def max_profit(legs: list[Leg], price_range: list[int] | None = None) -> int | None:
    """Maximum profit over price_range. None = analytically unlimited upside."""
    if _upside_net_units(legs) > 0:
        return None
    rng = price_range or _scan_range(legs)
    return max(payoff_curve(legs, rng))


def max_loss(legs: list[Leg], price_range: list[int] | None = None) -> int | None:
    """Maximum loss (positive = loss) over price_range. None = analytically unlimited."""
    if _upside_net_units(legs) < 0 or _downside_net_short_stock(legs) > 0:
        return None
    rng = price_range or _scan_range(legs)
    return -min(payoff_curve(legs, rng))


def strategy_summary(
    legs: list[Leg],
    spot_paisa: int | None = None,
) -> dict[str, object]:
    """Convenience: breakevens, max profit, max loss, net premium over a standard range."""
    rng = _scan_range(legs, center=spot_paisa)
    be = breakeven_prices(legs, rng)
    mp = max_profit(legs, rng)
    ml = max_loss(legs, rng)
    net_premium = sum(
        (leg.premium_paisa if leg.side == "sell" else -leg.premium_paisa) * leg.units
        for leg in legs
    )
    return {
        "breakeven_prices_paisa": be,
        "max_profit_paisa": mp,
        "max_loss_paisa": ml,
        "net_premium_paisa": net_premium,
        "price_range_paisa": [rng[0], rng[-1]],
    }
