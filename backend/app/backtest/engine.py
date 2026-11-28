"""Single-symbol daily-long execution, with decisions separated from future sessions."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from fractions import Fraction

from app.analytics.indicators import Bar as DailyBar
from app.backtest.plan import EntryPlan
from app.backtest.replay import Fill, Replay
from app.backtest.signals import Signal
from app.backtest.strategies import DailyLongSpec
from app.core.tradingdate import MARKET_TZ
from app.risk.plans import BPS
from app.sandbox.exits import detect_exit
from app.sandbox.model import Bar, Instruction, adverse_price, fees, sold_cost
from app.sandbox.parameters import PaperParameters
from app.sandbox.trailing import calculate_trailing_sl

_LAKH_PAISA = 10_000_000  # ₹1,00,000 in paisa


def run_daily_long(
    bars: Sequence[DailyBar],
    signals: Sequence[Signal],
    spec: DailyLongSpec,
    symbol: str,
    start_day: date,
    capital_paisa: int,
    quantity: int,
    config: PaperParameters,
    *,
    entry_plans: dict[int, EntryPlan] | None = None,
    atr_series: dict[int, int] | None = None,
) -> Replay:
    """Daily-long execution; v1 uses fixed quantity + bps stop/target, v2 derives all from ATR.

    Entry follows a signal at the *previous* final close. Stops/targets are active on
    entry day; stop wins an ambiguous OHLC double touch. v2 trail activates at 1R profit
    and uses ATR*2 from highest; v1 trail applies from first session. Trails earned from
    today's high take effect tomorrow. After N completed holding sessions the time exit is
    at the next open. A partial protective exit latches liquidation of the remainder at
    following opens. The daily volume participation budget is shared by both sides. Market
    slippage is adverse from the known open/trigger and is never improved using a future
    high/low.
    """
    is_v2 = spec.capital_per_trade_paisa > 0 or spec.stop_lookback_bars > 0
    if capital_paisa <= 0:
        raise ValueError("Positive capital required")
    if not is_v2 and not 1 <= quantity <= 1_000_000:
        raise ValueError("Positive capital and quantity up to 1,000,000 required")
    if spec.stop_lookback_bars == 0 and (not 0 < spec.stop_loss_bps < BPS):
        raise ValueError("Invalid strategy risk parameters: stop_loss_bps required for v1")
    if spec.max_holding_sessions < 1:
        raise ValueError("Invalid strategy risk parameters")
    matched = {s.timestamp for s in signals if s.strategy_id == spec.strategy_id}
    cash, held, cost = capital_paisa, 0, 0
    curve, days, fills = [cash], [], []
    pending = False
    expired = 0
    peak, drawdown = cash, Fraction(0)
    entry: Instruction | None = None
    stop, highest, holding = 0, 0, 0
    liquidation: str | None = None
    previous = 0
    signal_ts = 0
    # v2 trail state
    entry_price_v2 = 0
    one_r_v2 = 0
    trail_active_v2 = False
    for daily in bars:
        if daily.t <= previous:
            raise ValueError("Bars must be strictly chronological and unique")
        previous = daily.t
        day = datetime.fromtimestamp(daily.t, MARKET_TZ).date()
        bar = Bar(daily.open, daily.high, daily.low, daily.close, daily.volume)
        if min(bar.open, bar.high, bar.low, bar.close) <= 0 or bar.volume < 0:
            raise ValueError("Invalid bar price or volume")
        if not bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high:
            raise ValueError("Inconsistent OHLC prices")
        if day < start_day:
            continue
        budget = bar.volume * config.volume_bps // BPS
        if pending and not held:
            plan_v2 = (entry_plans.get(signal_ts) if entry_plans else None) if is_v2 else None
            if is_v2 and plan_v2 is None:
                # ATR data not ready for this signal; skip
                expired += 1
            else:
                price = adverse_price(bar.open, "buy", config)
                qty = max(1, spec.capital_per_trade_paisa // price) if is_v2 else quantity
                # v2: pre-screen resistance before committing to a fill.
                # BUILD_PLAN rule: nearest overhead resistance must be ≥ 2R or absent entirely.
                # If a pivot exists above entry but < 2R, the trade is rejected.
                v2_blocked = False
                if is_v2 and plan_v2 is not None:
                    pre_stop = (
                        plan_v2.stop_paisa
                        if plan_v2.stop_paisa < price
                        else max(1, price * 9900 // BPS)
                    )
                    pre_1r = price - pre_stop
                    pre_min_target = price + 2 * pre_1r
                    overhead = [r for r in plan_v2.resistance_candidates if r > price]
                    if overhead and overhead[0] < pre_min_target:
                        # Nearest overhead pivot is below the 2R threshold — reject entry.
                        v2_blocked = True
                        expired += 1
                if not v2_blocked:
                    amount = min(qty, budget)
                    charge = sum(fees(price * amount, "buy", config).values())
                    if amount and price * amount + charge <= cash:
                        cash -= price * amount + charge
                        held, cost = amount, price * amount + charge
                        budget -= amount
                        fills.append(Fill(day, "buy", amount, price, charge, None, "signal"))
                        if is_v2 and plan_v2 is not None:
                            stop = plan_v2.stop_paisa
                            if stop >= price:
                                # plan stop above/at entry (gap-up); revert to safe 1% bps floor
                                stop = max(1, price * 9900 // BPS)
                            one_r = price - stop
                            min_target = price + 2 * one_r
                            above = [r for r in plan_v2.resistance_candidates if r >= min_target]
                            target = above[0] if above else min_target
                            entry_price_v2 = price
                            one_r_v2 = one_r
                            trail_active_v2 = False
                        else:
                            stop = max(1, price * (BPS - spec.stop_loss_bps) // BPS)
                            target = (price * (BPS + spec.target_bps) + BPS - 1) // BPS
                        entry = Instruction(
                            symbol=symbol,
                            side="buy",
                            kind="market",
                            quantity=amount,
                            risk_stop_paisa=stop,
                            risk_target_paisa=target,
                        )
                        highest, holding, liquidation = price, 0, None
                    else:
                        amount = 0
                    if amount < qty:
                        expired += 1
        if held and entry is not None:
            reason, base = liquidation, bar.open
            if reason is None and holding >= spec.max_holding_sessions:
                reason = "max_holding"
            if reason is None:
                trigger = detect_exit(entry, bar, held, stop)
                if trigger is not None:
                    reason, base = trigger.reason, trigger.price
            if reason is not None:
                amount = min(held, budget)
                if amount:
                    price = adverse_price(base, "sell", config)
                    charge = sum(fees(price * amount, "sell", config).values())
                    allocated = sold_cost(cost, held, amount)
                    realized = price * amount - charge - allocated
                    cash += price * amount - charge
                    cost -= allocated
                    held -= amount
                    fills.append(Fill(day, "sell", amount, price, charge, realized, reason))
                liquidation = reason if held else None
            if held:
                holding += 1
                highest = max(highest, bar.high)
                if is_v2:
                    # 1R-activated ATR trail: activates at first close >= entry + 1R
                    at_one_r = one_r_v2 > 0 and bar.close >= entry_price_v2 + one_r_v2
                    if not trail_active_v2 and at_one_r:
                        trail_active_v2 = True
                    if trail_active_v2 and atr_series:
                        atr_today = atr_series.get(daily.t, 0)
                        if atr_today > 0:
                            stop = max(stop, highest - 2 * atr_today)
                elif spec.trailing_stop_bps:
                    candidate = calculate_trailing_sl(True, highest, 0, spec.trailing_stop_bps, 0)
                    stop = max(stop, candidate or stop)
        if held == 0:
            entry_price_v2 = 0
            one_r_v2 = 0
            trail_active_v2 = False
        equity = cash + held * bar.close
        curve.append(equity)
        days.append(day)
        peak = max(peak, equity)
        drawdown = max(drawdown, Fraction(peak - equity, peak))
        new_pending = daily.t in matched and held == 0
        if new_pending:
            signal_ts = daily.t
        pending = new_pending
    if not days:
        raise ValueError("No execution sessions in requested range")
    return Replay(
        cash, held, cost, tuple(curve), tuple(days), drawdown, tuple(fills), expired, pending
    )
