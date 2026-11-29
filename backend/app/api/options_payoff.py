"""Options payoff diagram and strategy catalog routes."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.options.payoff import (
    Leg,
    breakeven_prices,
    max_loss,
    max_profit,
    payoff_curve,
)
from app.options.strategies import STRATEGY_CATALOG

router = APIRouter(prefix="/api/options")

OptionType = Literal["call", "put", "stock"]
Side = Literal["buy", "sell"]

_CURVE_STEPS = 300  # number of price points for the payoff curve


class LegInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_type: OptionType
    side: Side
    strike_paisa: int = Field(default=0, ge=0)
    premium_paisa: int = Field(ge=0)
    quantity: int = Field(ge=1)
    lot_size: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_strike(self) -> LegInput:
        if self.option_type != "stock" and self.strike_paisa <= 0:
            raise ValueError("strike_paisa must be positive for call/put legs")
        return self


class PayoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    legs: list[LegInput] = Field(min_length=1, max_length=8)
    spot_paisa: int | None = Field(default=None, gt=0)
    expiry_date: date | None = None


@router.get("/strategies")
async def list_strategies() -> Any:
    return {"strategies": [s.to_dict() for s in STRATEGY_CATALOG]}


@router.post("/payoff")
async def compute_payoff(body: PayoffRequest) -> Any:
    legs = [
        Leg(
            option_type=inp.option_type,
            side=inp.side,
            strike_paisa=inp.strike_paisa,
            premium_paisa=inp.premium_paisa,
            quantity=inp.quantity,
            lot_size=inp.lot_size,
        )
        for inp in body.legs
    ]

    # Build price range: 0 to 2x highest strike, or 60% around spot
    strikes = [
        leg.strike_paisa for leg in legs if leg.option_type != "stock" and leg.strike_paisa > 0
    ]
    if strikes:
        low = max(1, min(strikes) // 2)
        high = max(strikes) * 2
    elif body.spot_paisa:
        low = max(1, body.spot_paisa // 2)
        high = body.spot_paisa * 2
    else:
        return {"error": "Provide at least one option leg or spot_paisa"}

    step = max(1, (high - low) // _CURVE_STEPS)
    rng = list(range(low, high + step, step))

    pnls = payoff_curve(legs, rng)
    be = breakeven_prices(legs, rng)
    mp = max_profit(legs, rng)
    ml = max_loss(legs, rng)

    # Net premium (positive = credit received, negative = debit paid)
    net_prem = sum(
        (leg.premium_paisa if leg.side == "sell" else -leg.premium_paisa) * leg.units
        for leg in legs
    )

    return {
        "curve": [{"price_paisa": p, "pnl_paisa": v} for p, v in zip(rng, pnls, strict=False)],
        "breakeven_prices_paisa": be,
        "max_profit_paisa": mp,
        "max_loss_paisa": ml,
        "net_premium_paisa": net_prem,
        "spot_paisa": body.spot_paisa,
    }
