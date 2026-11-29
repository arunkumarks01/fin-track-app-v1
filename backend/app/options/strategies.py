"""Standard multi-leg option strategy constructors.

Each factory returns a list of Legs.  All inputs are in integer paisa.
Descriptions and known properties are in STRATEGY_CATALOG.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.options.payoff import Leg

# ─── factories ────────────────────────────────────────────────────────────────


def long_call(strike: int, premium: int, qty: int = 1, lot: int = 1) -> list[Leg]:
    return [Leg("call", "buy", strike, premium, qty, lot)]


def long_put(strike: int, premium: int, qty: int = 1, lot: int = 1) -> list[Leg]:
    return [Leg("put", "buy", strike, premium, qty, lot)]


def covered_call(
    stock_cost: int, call_strike: int, call_premium: int, qty: int = 1, lot: int = 1
) -> list[Leg]:
    """Long stock + short call. stock_cost is average purchase price per share."""
    return [
        Leg("stock", "buy", 0, stock_cost, qty, lot),
        Leg("call", "sell", call_strike, call_premium, qty, lot),
    ]


def protective_put(
    stock_cost: int, put_strike: int, put_premium: int, qty: int = 1, lot: int = 1
) -> list[Leg]:
    """Long stock + long put."""
    return [
        Leg("stock", "buy", 0, stock_cost, qty, lot),
        Leg("put", "buy", put_strike, put_premium, qty, lot),
    ]


def bull_call_spread(
    buy_strike: int,
    sell_strike: int,
    buy_premium: int,
    sell_premium: int,
    qty: int = 1,
    lot: int = 1,
) -> list[Leg]:
    """Buy lower call, sell upper call.  Max profit = spread - net debit."""
    return [
        Leg("call", "buy", buy_strike, buy_premium, qty, lot),
        Leg("call", "sell", sell_strike, sell_premium, qty, lot),
    ]


def bear_put_spread(
    buy_strike: int,
    sell_strike: int,
    buy_premium: int,
    sell_premium: int,
    qty: int = 1,
    lot: int = 1,
) -> list[Leg]:
    """Buy higher put, sell lower put.  Max profit = spread - net debit."""
    return [
        Leg("put", "buy", buy_strike, buy_premium, qty, lot),
        Leg("put", "sell", sell_strike, sell_premium, qty, lot),
    ]


def straddle(
    strike: int, call_premium: int, put_premium: int, qty: int = 1, lot: int = 1
) -> list[Leg]:
    """Buy ATM call + ATM put.  Profits from large moves in either direction."""
    return [
        Leg("call", "buy", strike, call_premium, qty, lot),
        Leg("put", "buy", strike, put_premium, qty, lot),
    ]


def short_straddle(
    strike: int, call_premium: int, put_premium: int, qty: int = 1, lot: int = 1
) -> list[Leg]:
    """Sell ATM call + ATM put.  Profits from price staying near strike."""
    return [
        Leg("call", "sell", strike, call_premium, qty, lot),
        Leg("put", "sell", strike, put_premium, qty, lot),
    ]


def strangle(
    put_strike: int,
    call_strike: int,
    put_premium: int,
    call_premium: int,
    qty: int = 1,
    lot: int = 1,
) -> list[Leg]:
    """Buy OTM put + OTM call.  Cheaper than straddle, needs bigger move."""
    return [
        Leg("put", "buy", put_strike, put_premium, qty, lot),
        Leg("call", "buy", call_strike, call_premium, qty, lot),
    ]


def short_strangle(
    put_strike: int,
    call_strike: int,
    put_premium: int,
    call_premium: int,
    qty: int = 1,
    lot: int = 1,
) -> list[Leg]:
    """Sell OTM put + OTM call.  High-probability range trade."""
    return [
        Leg("put", "sell", put_strike, put_premium, qty, lot),
        Leg("call", "sell", call_strike, call_premium, qty, lot),
    ]


def iron_condor(
    put_buy_strike: int,  # lowest
    put_sell_strike: int,  # lower-mid
    call_sell_strike: int,  # upper-mid
    call_buy_strike: int,  # highest
    put_buy_premium: int,
    put_sell_premium: int,
    call_sell_premium: int,
    call_buy_premium: int,
    qty: int = 1,
    lot: int = 1,
) -> list[Leg]:
    """Four-leg range trade.  Max profit = net credit; max loss = spread - credit."""
    return [
        Leg("put", "buy", put_buy_strike, put_buy_premium, qty, lot),
        Leg("put", "sell", put_sell_strike, put_sell_premium, qty, lot),
        Leg("call", "sell", call_sell_strike, call_sell_premium, qty, lot),
        Leg("call", "buy", call_buy_strike, call_buy_premium, qty, lot),
    ]


def iron_butterfly(
    put_buy_strike: int,
    atm_strike: int,
    call_buy_strike: int,
    put_buy_premium: int,
    atm_call_premium: int,
    atm_put_premium: int,
    call_buy_premium: int,
    qty: int = 1,
    lot: int = 1,
) -> list[Leg]:
    """Iron condor with the two middle strikes at the same ATM level."""
    return [
        Leg("put", "buy", put_buy_strike, put_buy_premium, qty, lot),
        Leg("put", "sell", atm_strike, atm_put_premium, qty, lot),
        Leg("call", "sell", atm_strike, atm_call_premium, qty, lot),
        Leg("call", "buy", call_buy_strike, call_buy_premium, qty, lot),
    ]


# ─── catalog ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class StrategyMeta:
    id: str
    name: str
    legs_count: int
    description: str
    outlook: str  # "bullish" | "bearish" | "neutral" | "volatile"
    max_risk: str  # "limited" | "unlimited"
    max_reward: str  # "limited" | "unlimited"
    typical_use: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "legs_count": self.legs_count,
            "description": self.description,
            "outlook": self.outlook,
            "max_risk": self.max_risk,
            "max_reward": self.max_reward,
            "typical_use": self.typical_use,
        }


STRATEGY_CATALOG: list[StrategyMeta] = [
    StrategyMeta(
        id="long_call",
        name="Long Call",
        legs_count=1,
        description="Buy a call option. Bullish with limited risk.",
        outlook="bullish",
        max_risk="limited",
        max_reward="unlimited",
        typical_use="Leveraged bullish bet before earnings or breakout.",
    ),
    StrategyMeta(
        id="long_put",
        name="Long Put",
        legs_count=1,
        description="Buy a put option. Bearish with limited risk.",
        outlook="bearish",
        max_risk="limited",
        max_reward="limited",
        typical_use="Hedge against downside or bearish directional bet.",
    ),
    StrategyMeta(
        id="covered_call",
        name="Covered Call",
        legs_count=2,
        description="Hold stock and sell an OTM call to collect premium.",
        outlook="neutral",
        max_risk="unlimited",
        max_reward="limited",
        typical_use="Generate income on a stock you are willing to sell at the strike.",
    ),
    StrategyMeta(
        id="protective_put",
        name="Protective Put",
        legs_count=2,
        description="Hold stock and buy a put for downside protection.",
        outlook="bullish",
        max_risk="limited",
        max_reward="unlimited",
        typical_use="Insurance against a sharp fall while staying long.",
    ),
    StrategyMeta(
        id="bull_call_spread",
        name="Bull Call Spread",
        legs_count=2,
        description="Buy lower call, sell upper call. Defined risk and reward.",
        outlook="bullish",
        max_risk="limited",
        max_reward="limited",
        typical_use="Moderately bullish with limited capital; cheaper than a naked call.",
    ),
    StrategyMeta(
        id="bear_put_spread",
        name="Bear Put Spread",
        legs_count=2,
        description="Buy higher put, sell lower put. Defined risk and reward.",
        outlook="bearish",
        max_risk="limited",
        max_reward="limited",
        typical_use="Moderately bearish with limited capital; cheaper than a naked put.",
    ),
    StrategyMeta(
        id="straddle",
        name="Long Straddle",
        legs_count=2,
        description="Buy ATM call + ATM put. Profits from large move either way.",
        outlook="volatile",
        max_risk="limited",
        max_reward="unlimited",
        typical_use="Pre-earnings or macro event when direction is uncertain.",
    ),
    StrategyMeta(
        id="short_straddle",
        name="Short Straddle",
        legs_count=2,
        description="Sell ATM call + ATM put. Profits if price stays near strike.",
        outlook="neutral",
        max_risk="unlimited",
        max_reward="limited",
        typical_use="High IV crush trade; requires active management.",
    ),
    StrategyMeta(
        id="strangle",
        name="Long Strangle",
        legs_count=2,
        description="Buy OTM put + OTM call. Cheaper than straddle; needs larger move.",
        outlook="volatile",
        max_risk="limited",
        max_reward="unlimited",
        typical_use="Big-move bet with lower premium outlay than a straddle.",
    ),
    StrategyMeta(
        id="short_strangle",
        name="Short Strangle",
        legs_count=2,
        description="Sell OTM put + OTM call. Wide profitable range.",
        outlook="neutral",
        max_risk="unlimited",
        max_reward="limited",
        typical_use="Range-bound markets with moderate IV; collect time decay.",
    ),
    StrategyMeta(
        id="iron_condor",
        name="Iron Condor",
        legs_count=4,
        description="Sell OTM strangle, buy further OTM wings. All-defined risk.",
        outlook="neutral",
        max_risk="limited",
        max_reward="limited",
        typical_use="Weekly/monthly premium selling with capped risk.",
    ),
    StrategyMeta(
        id="iron_butterfly",
        name="Iron Butterfly",
        legs_count=4,
        description="Iron condor with both short legs at the same ATM strike.",
        outlook="neutral",
        max_risk="limited",
        max_reward="limited",
        typical_use="Higher credit than iron condor; needs price to stay close to ATM.",
    ),
]

STRATEGY_BY_ID: dict[str, StrategyMeta] = {s.id: s for s in STRATEGY_CATALOG}
