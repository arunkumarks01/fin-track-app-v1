from app.sandbox.model import Bar, Instruction, fees, match, sold_cost
from app.sandbox.parameters import PaperParameters


def test_market_prices_apply_adverse_slippage_within_the_actual_bar() -> None:
    cfg = PaperParameters(slippage_bps=100)
    bar = Bar(10000, 10020, 9900, 10000, 100)
    order = Instruction(symbol="NSE:AAA", side="buy", kind="market", quantity=2)
    assert match(order, bar, False, cfg).price == 10020
    assert match(order.model_copy(update={"side": "sell"}), bar, False, cfg).price == 9900


def test_limit_stop_and_gtt_respect_open_and_unknown_daily_event_order() -> None:
    cfg = PaperParameters(slippage_bps=0)
    bar = Bar(10000, 11000, 9500, 10000, 100)
    limit = Instruction(symbol="NSE:AAA", side="buy", kind="limit", quantity=2, limit_paisa=9600)
    assert match(limit, bar, False, cfg).price == 9600
    stop = Instruction(
        symbol="NSE:AAA", side="sell", kind="stop_market", quantity=2, trigger_paisa=9700
    )
    assert match(stop, bar, False, cfg).price == 9700
    assert match(stop, Bar(9600, 9700, 9000, 9500, 100), False, cfg).price == 9600
    gtt = Instruction(
        symbol="NSE:AAA",
        side="buy",
        kind="gtt",
        quantity=2,
        trigger_paisa=10200,
        limit_paisa=10000,
    )
    assert match(gtt, bar, False, cfg).arm
    assert match(gtt, bar, False, cfg).price is None
    assert match(gtt, bar, True, cfg).price == 10000


def test_hand_computed_cost_matches_paper_pnl() -> None:
    """
    Phase 5 gate: hand-derivable cost and P&L using the same numbers as the
    integration test (test_paper_api.py::test_replay_auth_idempotency_...).

    Setup: slippage_bps=0, buy 20 @ 10 000 paisa, sell 20 @ 11 000 paisa.

    Buy fees (notional = 200 000):
        brokerage = min((200000*300+500000)//1000000, 2000) = min(60, 2000) = 60
        exchange  = (200000*30+500000)//1000000 = 6
        regulator = (200000*1+500000)//1000000  = 0
        gst       = ((60+6+0)*1800+5000)//10000 = 12
        tax (buy) = (200000*1000+500000)//1000000 = 200
        stamp     = (200000*150+500000)//1000000  = 30
        total                                     = 308 paisa

    cost_basis = 200 000 + 308 = 200 308 paisa

    Sell fees (notional = 220 000):
        brokerage = min((220000*300+500000)//1000000, 2000) = min(66, 2000) = 66
        exchange  = (220000*30+500000)//1000000 = 7
        regulator = (220000*1+500000)//1000000  = 0
        gst       = ((66+7+0)*1800+5000)//10000 = 13
        tax(sell) = (220000*1000+500000)//1000000 = 220
        stamp     = 0 (sell side)
        total                                     = 306 paisa

    realized = (220 000 - 306) - 200 308 = 219 694 - 200 308 = 19 386 paisa
    """
    cfg = PaperParameters(slippage_bps=0)
    buy_notional = 10_000 * 20
    sell_notional = 11_000 * 20
    buy_fees = fees(buy_notional, "buy", cfg)
    sell_fees = fees(sell_notional, "sell", cfg)

    assert buy_fees == {
        "brokerage": 60,
        "transaction_tax": 200,
        "exchange": 6,
        "regulator": 0,
        "stamp": 30,
        "gst": 12,
    }
    assert sum(buy_fees.values()) == 308

    assert sell_fees == {
        "brokerage": 66,
        "transaction_tax": 220,
        "exchange": 7,
        "regulator": 0,
        "stamp": 0,
        "gst": 13,
    }
    assert sum(sell_fees.values()) == 306

    cost_basis = buy_notional + sum(buy_fees.values())
    assert cost_basis == 200_308
    proceeds = sell_notional - sum(sell_fees.values())
    assert proceeds == 219_694
    realized = proceeds - cost_basis
    assert realized == 19_386


def test_simulated_fee_breakdown_and_cost_basis_preserve_paisa() -> None:
    cfg = PaperParameters()
    expected = {
        "brokerage": 300,
        "transaction_tax": 1000,
        "exchange": 30,
        "regulator": 1,
        "stamp": 150,
        "gst": 60,
    }
    assert fees(1_000_000, "buy", cfg) == expected
    assert fees(1_000_000, "sell", cfg) == {**expected, "stamp": 0}
    assert sold_cost(1001, 3, 2) == 667
    assert sold_cost(334, 1, 1) == 334
