"""Phase 7 gate: payoff math validated for all standard strategies."""

from app.options.payoff import (
    Leg,
    breakeven_prices,
    max_loss,
    max_profit,
    payoff_at_expiry,
    strategy_summary,
)
from app.options.strategies import (
    bear_put_spread,
    bull_call_spread,
    covered_call,
    iron_butterfly,
    iron_condor,
    long_call,
    long_put,
    protective_put,
    short_straddle,
    short_strangle,
    straddle,
    strangle,
)

# All prices in paisa.  Example: Nifty spot ~2_400_000 paisa (₹24,000)
SPOT = 2_400_000
STRIKE_ATM = 2_400_000
STRIKE_OTM_CALL = 2_500_000
STRIKE_OTM_PUT = 2_300_000
STRIKE_WING_HIGH = 2_600_000
STRIKE_WING_LOW = 2_200_000
CALL_PREM = 50_000  # ₹500
PUT_PREM = 50_000  # ₹500
CALL_WING = 10_000  # ₹100
PUT_WING = 10_000  # ₹100


# ─── Leg primitives ───────────────────────────────────────────────────────────


class TestLegPayoff:
    def test_long_call_itm(self) -> None:
        leg = Leg("call", "buy", 2_400_000, 50_000, 1)
        # price = 2_500_000 → intrinsic = 100_000, net = 100_000 - 50_000 = 50_000
        assert leg.pnl_paisa(2_500_000) == 50_000

    def test_long_call_otm(self) -> None:
        leg = Leg("call", "buy", 2_400_000, 50_000, 1)
        assert leg.pnl_paisa(2_300_000) == -50_000

    def test_long_call_at_strike(self) -> None:
        leg = Leg("call", "buy", 2_400_000, 50_000, 1)
        assert leg.pnl_paisa(2_400_000) == -50_000  # ATM → no intrinsic

    def test_short_put_itm(self) -> None:
        leg = Leg("put", "sell", 2_400_000, 50_000, 1)
        # price = 2_200_000 → intrinsic = 200_000; seller loses 200_000 - 50_000 = 150_000
        assert leg.pnl_paisa(2_200_000) == -150_000

    def test_short_call_otm(self) -> None:
        leg = Leg("call", "sell", 2_500_000, 30_000, 1)
        # price = 2_400_000 → call expires worthless; seller keeps premium
        assert leg.pnl_paisa(2_400_000) == 30_000

    def test_lot_size_multiplier(self) -> None:
        leg = Leg("call", "buy", 2_400_000, 50_000, quantity=1, lot_size=50)
        assert leg.units == 50
        assert leg.pnl_paisa(2_500_000) == 50_000 * 50  # (100k-50k) x 50

    def test_stock_leg_buy(self) -> None:
        leg = Leg("stock", "buy", 0, 2_400_000, 1)
        assert leg.pnl_paisa(2_600_000) == 200_000
        assert leg.pnl_paisa(2_200_000) == -200_000


# ─── Long call / put ──────────────────────────────────────────────────────────


class TestLongCall:
    def test_max_loss_is_premium(self) -> None:
        legs = long_call(STRIKE_ATM, CALL_PREM)
        ml = max_loss(legs)
        assert ml == CALL_PREM

    def test_max_profit_unlimited(self) -> None:
        legs = long_call(STRIKE_ATM, CALL_PREM)
        assert max_profit(legs) is None

    def test_breakeven_above_strike(self) -> None:
        legs = long_call(STRIKE_ATM, CALL_PREM)
        rng = list(range(2_000_000, 3_000_000, 1_000))
        be = breakeven_prices(legs, rng)
        # breakeven = strike + premium = 2_450_000
        assert len(be) == 1
        assert abs(be[0] - (STRIKE_ATM + CALL_PREM)) <= 2_000  # within ₹20

    def test_pnl_above_be(self) -> None:
        legs = long_call(STRIKE_ATM, CALL_PREM)
        assert payoff_at_expiry(legs, STRIKE_ATM + CALL_PREM + 10_000) > 0


class TestLongPut:
    def test_max_loss_is_premium(self) -> None:
        legs = long_put(STRIKE_ATM, PUT_PREM)
        assert max_loss(legs) == PUT_PREM

    def test_breakeven_below_strike(self) -> None:
        legs = long_put(STRIKE_ATM, PUT_PREM)
        rng = list(range(2_000_000, 3_000_000, 1_000))
        be = breakeven_prices(legs, rng)
        assert len(be) == 1
        assert abs(be[0] - (STRIKE_ATM - PUT_PREM)) <= 2_000


# ─── Covered call ─────────────────────────────────────────────────────────────


class TestCoveredCall:
    def test_max_profit_capped_at_strike(self) -> None:
        # stock at 2_400_000, sell call at 2_500_000 for 30_000
        # max profit = (2_500_000 - 2_400_000) + 30_000 = 130_000
        legs = covered_call(2_400_000, 2_500_000, 30_000)
        rng = list(range(2_000_000, 3_200_000, 5_000))
        mp = max_profit(legs, rng)
        assert mp == 130_000

    def test_loss_below_stock_cost(self) -> None:
        legs = covered_call(2_400_000, 2_500_000, 30_000)
        # at 0, stock worthless, kept premium 30_000, cost was 2_400_000
        assert payoff_at_expiry(legs, 0) == -2_370_000


# ─── Bull call spread ─────────────────────────────────────────────────────────


class TestBullCallSpread:
    def _legs(self) -> list[Leg]:
        return bull_call_spread(2_400_000, 2_500_000, 60_000, 30_000)

    def test_max_profit(self) -> None:
        # spread = 100_000; net debit = 60_000 - 30_000 = 30_000; max profit = 70_000
        legs = self._legs()
        rng = list(range(2_000_000, 3_000_000, 1_000))
        assert max_profit(legs, rng) == 70_000

    def test_max_loss(self) -> None:
        # max loss = net debit = 30_000
        legs = self._legs()
        rng = list(range(2_000_000, 3_000_000, 1_000))
        assert max_loss(legs, rng) == 30_000

    def test_zero_below_buy_strike(self) -> None:
        legs = self._legs()
        assert payoff_at_expiry(legs, 2_200_000) == -30_000

    def test_max_above_sell_strike(self) -> None:
        legs = self._legs()
        assert payoff_at_expiry(legs, 2_700_000) == 70_000

    def test_breakeven_count(self) -> None:
        legs = self._legs()
        rng = list(range(2_000_000, 3_000_000, 1_000))
        be = breakeven_prices(legs, rng)
        assert len(be) == 1


# ─── Bear put spread ──────────────────────────────────────────────────────────


class TestBearPutSpread:
    def test_max_profit_and_loss(self) -> None:
        # buy 2_400_000 put @ 60_000, sell 2_300_000 put @ 30_000
        # spread = 100_000; net debit = 30_000; max profit = 70_000
        legs = bear_put_spread(2_400_000, 2_300_000, 60_000, 30_000)
        rng = list(range(2_000_000, 3_000_000, 1_000))
        assert max_profit(legs, rng) == 70_000
        assert max_loss(legs, rng) == 30_000


# ─── Straddle ─────────────────────────────────────────────────────────────────


class TestStraddle:
    def _legs(self) -> list[Leg]:
        return straddle(STRIKE_ATM, CALL_PREM, PUT_PREM)

    def test_max_loss_is_total_premium(self) -> None:
        legs = self._legs()
        rng = list(range(2_000_000, 3_000_000, 1_000))
        assert max_loss(legs, rng) == CALL_PREM + PUT_PREM

    def test_two_breakevens(self) -> None:
        legs = self._legs()
        rng = list(range(2_000_000, 3_000_000, 1_000))
        be = breakeven_prices(legs, rng)
        assert len(be) == 2
        # lower BE = strike - total_prem, upper BE = strike + total_prem
        total = CALL_PREM + PUT_PREM
        assert abs(be[0] - (STRIKE_ATM - total)) <= 2_000
        assert abs(be[1] - (STRIKE_ATM + total)) <= 2_000

    def test_max_profit_unlimited(self) -> None:
        legs = self._legs()
        assert max_profit(legs) is None


class TestShortStraddle:
    def test_max_profit_is_premium(self) -> None:
        legs = short_straddle(STRIKE_ATM, CALL_PREM, PUT_PREM)
        rng = list(range(2_000_000, 3_000_000, 1_000))
        assert max_profit(legs, rng) == CALL_PREM + PUT_PREM

    def test_max_loss_unlimited(self) -> None:
        legs = short_straddle(STRIKE_ATM, CALL_PREM, PUT_PREM)
        assert max_loss(legs) is None


# ─── Strangle ─────────────────────────────────────────────────────────────────


class TestStrangle:
    def test_max_loss_is_total_premium(self) -> None:
        legs = strangle(STRIKE_OTM_PUT, STRIKE_OTM_CALL, PUT_PREM, CALL_PREM)
        rng = list(range(2_000_000, 3_200_000, 1_000))
        assert max_loss(legs, rng) == PUT_PREM + CALL_PREM

    def test_two_breakevens(self) -> None:
        legs = strangle(STRIKE_OTM_PUT, STRIKE_OTM_CALL, PUT_PREM, CALL_PREM)
        rng = list(range(2_000_000, 3_200_000, 1_000))
        be = breakeven_prices(legs, rng)
        assert len(be) == 2


class TestShortStrangle:
    def test_max_profit_capped(self) -> None:
        legs = short_strangle(STRIKE_OTM_PUT, STRIKE_OTM_CALL, PUT_PREM, CALL_PREM)
        rng = list(range(2_000_000, 3_200_000, 1_000))
        assert max_profit(legs, rng) == PUT_PREM + CALL_PREM


# ─── Iron condor ──────────────────────────────────────────────────────────────


class TestIronCondor:
    def _legs(self) -> list[Leg]:
        return iron_condor(
            STRIKE_WING_LOW,
            STRIKE_OTM_PUT,
            STRIKE_OTM_CALL,
            STRIKE_WING_HIGH,
            PUT_WING,
            PUT_PREM,
            CALL_PREM,
            CALL_WING,
        )

    def test_max_profit_is_net_credit(self) -> None:
        # net credit = (PUT_PREM + CALL_PREM) - (PUT_WING + CALL_WING) = 80_000
        legs = self._legs()
        rng = list(range(1_500_000, 3_500_000, 2_000))
        assert max_profit(legs, rng) == 80_000

    def test_max_loss_is_spread_minus_credit(self) -> None:
        # spread = 100_000; credit = 80_000; max loss = 20_000
        legs = self._legs()
        rng = list(range(1_500_000, 3_500_000, 2_000))
        assert max_loss(legs, rng) == 20_000

    def test_four_breakevens_or_two(self) -> None:
        legs = self._legs()
        rng = list(range(1_500_000, 3_500_000, 2_000))
        be = breakeven_prices(legs, rng)
        assert len(be) == 2  # one below put sell, one above call sell

    def test_full_loss_at_wing(self) -> None:
        legs = self._legs()
        assert payoff_at_expiry(legs, STRIKE_WING_LOW) == -20_000
        assert payoff_at_expiry(legs, STRIKE_WING_HIGH) == -20_000


# ─── Iron butterfly ───────────────────────────────────────────────────────────


class TestIronButterfly:
    def test_max_profit_at_atm(self) -> None:
        # sell ATM call+put, buy wings
        # net credit = (CALL_PREM + PUT_PREM) - (CALL_WING + PUT_WING) = 80_000
        legs = iron_butterfly(
            STRIKE_OTM_PUT,
            STRIKE_ATM,
            STRIKE_OTM_CALL,
            PUT_WING,
            CALL_PREM,
            PUT_PREM,
            CALL_WING,
        )
        assert payoff_at_expiry(legs, STRIKE_ATM) == 80_000

    def test_max_loss_at_wings(self) -> None:
        legs = iron_butterfly(
            STRIKE_OTM_PUT,
            STRIKE_ATM,
            STRIKE_OTM_CALL,
            PUT_WING,
            CALL_PREM,
            PUT_PREM,
            CALL_WING,
        )
        rng = list(range(1_500_000, 3_500_000, 2_000))
        ml = max_loss(legs, rng)
        assert ml == 20_000  # spread(100k) - credit(80k)


# ─── Protective put ──────────────────────────────────────────────────────────


class TestProtectivePut:
    def test_loss_floored(self) -> None:
        # stock at 2_400_000, buy put at 2_300_000 for 30_000
        # max loss = (2_400_000 - 2_300_000) + 30_000 = 130_000
        legs = protective_put(2_400_000, 2_300_000, 30_000)
        rng = list(range(1_000_000, 3_500_000, 5_000))
        assert max_loss(legs, rng) == 130_000

    def test_upside_unlimited(self) -> None:
        legs = protective_put(2_400_000, 2_300_000, 30_000)
        assert max_profit(legs) is None


# ─── strategy_summary ─────────────────────────────────────────────────────────


class TestStrategySummary:
    def test_bull_call_spread_summary(self) -> None:
        legs = bull_call_spread(2_400_000, 2_500_000, 60_000, 30_000)
        s = strategy_summary(legs)
        assert s["max_profit_paisa"] == 70_000
        assert s["max_loss_paisa"] == 30_000
        assert s["net_premium_paisa"] == -30_000  # net debit
        assert len(s["breakeven_prices_paisa"]) == 1  # type: ignore[arg-type]

    def test_iron_condor_summary(self) -> None:
        legs = iron_condor(
            STRIKE_WING_LOW,
            STRIKE_OTM_PUT,
            STRIKE_OTM_CALL,
            STRIKE_WING_HIGH,
            PUT_WING,
            PUT_PREM,
            CALL_PREM,
            CALL_WING,
        )
        s = strategy_summary(legs, spot_paisa=SPOT)
        assert s["max_profit_paisa"] == 80_000
        assert s["max_loss_paisa"] == 20_000
        assert s["net_premium_paisa"] == 80_000  # net credit
