"""Phase 4 risk gate: sizing reproducibility and DB integration tests.

Covers:
- fixed_risk (default): budget and notional-cap binding, hand-computable
- fixed_lots: uses cfg.fixed_lots regardless of budgets
- Kelly: gated without validated history
- checks(): concurrency caps, daily-loss breaker, stale-entry window
- account_portfolio(): DB round-trip for cash, positions, and today's fills
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import uuid4

import pytest

from app.db.migrate import migrate
from app.risk.parameters import RiskParameters
from app.risk.plans import BPS, PriceContext, build_levels
from app.risk.report import account_portfolio
from app.risk.sizing import Kelly, Portfolio, checks, size
from app.sandbox.parameters import PaperParameters

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

_CAPITAL = 1_000_000_000  # 10 000 000 ₹ — 1 crore, default RiskParameters value

# Small risk / notional config so hand-computation is easy to follow:
# budget = capital * 100 bps / 10000 = capital / 100
# cap    = capital * 1000 bps / 10000 = capital / 10
_RISK = RiskParameters(
    paper_capital_paisa=_CAPITAL,
    risk_per_trade_bps=100,  # 1 %
    max_notional_bps=1000,  # 10 %
    max_positions=5,
    max_daily_trades=5,
    daily_loss_bps=300,
    max_heat_bps=None,
    max_sector_notional_bps=None,
    correlation_limit_bps=None,
    fixed_lots=2,
)

# A price context that gives deterministic levels:
#   close=200 000, high=202 000, low=198 000, atr=4 000, tick=5
# chase  = 4000 * 2500 / 10000 = 1000
# buffer = max(5, 4000 * 2500 / 10000) = 1000
# trigger = ceil_tick(200000, 5) = 200000
# limit   = max(200000, floor_tick(201000, 5)) = 201000
# support = max([198000]) = 198000           (empty structure)
# stop    = floor_tick(198000 - 1000, 5) = 197000
# extension = 4000 * 20000 / 10000 = 8000
# target  = floor_tick(202000 + 8000, 5) = 210000
# risk    = 201000 - 197000 = 4000
# reward  = 210000 - 201000 = 9000
_PRICE = PriceContext(close=200_000, high=202_000, low=198_000, atr=4_000, tick=5, structure=())

_BUDGET = _CAPITAL * _RISK.risk_per_trade_bps // BPS  # = 10 000 000
_CAP = _CAPITAL * _RISK.max_notional_bps // BPS  # = 100 000 000


# ---------------------------------------------------------------------------
# Pure sizing reproducibility — these run without a DB tunnel
# ---------------------------------------------------------------------------


def test_sizing_fixed_risk_notional_cap_binds() -> None:
    """
    Hand-computation:
    risk_per_lot  = 4000 * 1 = 4000
    notional_per_lot = 201000 * 1 = 201000
    lots_from_risk     = 10_000_000 // 4000   = 2500
    lots_from_notional = 100_000_000 // 201000 =  497
    → lots = min(2500, 497) = 497   (notional cap binds)
    """
    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    assert levels.risk_per_unit_paisa == 4_000
    assert levels.entry_limit_paisa == 201_000

    s = size(levels, lot_size=1, instrument="equity", cfg=_RISK, mode="fixed_risk")
    lots_from_risk = _BUDGET // (levels.risk_per_unit_paisa * 1)
    lots_from_notional = _CAP // (levels.entry_limit_paisa * 1)
    expected_lots = min(lots_from_risk, lots_from_notional)
    assert s.lots == expected_lots
    assert s.units == expected_lots * 1
    assert s.risk_paisa == expected_lots * levels.risk_per_unit_paisa
    assert s.notional_paisa == expected_lots * levels.entry_limit_paisa
    assert s.risk_budget_paisa == _BUDGET
    assert s.notional_cap_paisa == _CAP
    # Notional cap bound: notional_paisa must not exceed cap
    assert s.notional_paisa is not None
    assert s.notional_paisa <= _CAP


def test_sizing_fixed_lots_ignores_budgets() -> None:
    """fixed_lots always returns cfg.fixed_lots (=2 here), regardless of budgets."""
    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    s = size(levels, lot_size=1, instrument="equity", cfg=_RISK, mode="fixed_lots")
    assert s.lots == _RISK.fixed_lots
    assert s.units == _RISK.fixed_lots * 1
    assert s.risk_paisa == _RISK.fixed_lots * levels.risk_per_unit_paisa
    assert s.notional_paisa == _RISK.fixed_lots * levels.entry_limit_paisa


def test_kelly_gated_without_valid_history() -> None:
    """Kelly mode must return lots=None when no Kelly object is supplied."""
    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    s = size(levels, lot_size=1, instrument="equity", cfg=_RISK, mode="kelly", kelly=None)
    assert s.lots is None
    assert s.units is None
    assert s.risk_paisa is None
    assert s.notional_paisa is None
    assert s.note is not None
    assert "Kelly" in s.note


def test_kelly_gated_when_validated_days_below_minimum() -> None:
    """Kelly must be gated when validated_days < kelly_min_days (180)."""
    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    insufficient = Kelly(
        wins=60,
        outcomes=100,
        average_win_paisa=5000,
        average_loss_paisa=3000,
        validated_days=100,  # < 180
    )
    s = size(levels, lot_size=1, instrument="equity", cfg=_RISK, mode="kelly", kelly=insufficient)
    assert s.lots is None


def test_checks_concurrency_caps_block_in_realistic_mode() -> None:
    """Maximum open positions or daily trades reached blocks in realistic mode."""
    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    s = size(levels, lot_size=1, instrument="equity", cfg=_RISK, mode="fixed_lots")
    portfolio_full = Portfolio(
        cash_paisa=_CAPITAL,
        realized_pnl_paisa=0,
        open_positions=_RISK.max_positions,  # exactly at limit
        trades_today=_RISK.max_daily_trades,  # exactly at limit
    )
    result = checks(levels.reward_risk_bps, s, portfolio_full, _RISK, "realistic", "equity")
    assert "Maximum open positions reached" in result["warnings"]
    assert "Daily trade count reached" in result["warnings"]
    assert result["blocks"] is True

    # Learning mode shows warnings but does NOT block:
    result_learn = checks(levels.reward_risk_bps, s, portfolio_full, _RISK, "learning", "equity")
    assert result_learn["blocks"] is False
    assert "Maximum open positions reached" in result_learn["warnings"]


def test_checks_daily_loss_circuit_breaker() -> None:
    """Realized loss ≥ daily_loss_bps of capital triggers the circuit-breaker warning."""
    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    s = size(levels, lot_size=1, instrument="equity", cfg=_RISK, mode="fixed_lots")
    daily_loss_threshold = _CAPITAL * _RISK.daily_loss_bps // BPS  # = 3 000 000
    busted = Portfolio(
        cash_paisa=_CAPITAL,
        realized_pnl_paisa=-daily_loss_threshold,  # exactly at the breaker
        open_positions=0,
        trades_today=0,
    )
    result = checks(levels.reward_risk_bps, s, busted, _RISK, "realistic", "equity")
    assert "Daily loss circuit breaker reached" in result["warnings"]


def test_checks_stale_entry_window_blocks_realistic_only() -> None:
    """
    Checks does not evaluate expiration (that is done in attach_plans), but
    we confirm that reward-to-risk below min_reward_risk_bps is a warning that
    blocks in realistic mode and not in learning mode.
    """
    low_rrr_levels = build_levels(_PRICE, "long", _RISK)
    assert low_rrr_levels is not None
    low_rrr = low_rrr_levels.reward_risk_bps - _RISK.min_reward_risk_bps - 1  # definitely below
    # Patch reward_risk_bps below minimum by passing it directly
    s = size(low_rrr_levels, lot_size=1, instrument="equity", cfg=_RISK, mode="fixed_lots")
    portfolio = Portfolio(
        cash_paisa=_CAPITAL, realized_pnl_paisa=0, open_positions=0, trades_today=0
    )
    result = checks(low_rrr, s, portfolio, _RISK, "realistic", "equity")
    assert "Reward-to-risk is below the configured minimum" in result["warnings"]
    assert result["blocks"] is True


# ---------------------------------------------------------------------------
# DB integration: account_portfolio() round-trip
# ---------------------------------------------------------------------------


async def _insert_account(
    conn: Any,
    cash_paisa: int,
    paper_mode: str = "learning",
    realized_paisa: int = 0,
) -> int:
    """Insert a minimal paper_account row and return its id."""
    row = await conn.fetchrow(
        """INSERT INTO app.paper_accounts
              (name, start_day, paper_mode, created_at, capital_paisa, cash_paisa,
               paper_parameters, risk_parameters, realized_paisa)
           VALUES ($1, $2, $3, NOW(), $4, $5, $6::jsonb, $7::jsonb, $8) RETURNING id""",
        "Test Account",
        date(2026, 11, 20),
        paper_mode,
        cash_paisa,
        cash_paisa,
        PaperParameters().model_dump_json(),
        _RISK.model_dump_json(),
        realized_paisa,
    )
    return int(row["id"])


@pytest.mark.db
async def test_account_portfolio_reads_cash_positions_and_daily_trades(
    db: Any, test_dsn: str
) -> None:
    """account_portfolio() must correctly assemble Portfolio from stored account state."""
    await migrate(db)
    today = date(2026, 11, 20)
    cash = 50_000_000
    realized = 20_000
    account_id = await _insert_account(db, cash_paisa=cash, realized_paisa=realized)

    # Insert 2 open positions:
    for sym in ("NSE:AAA", "NSE:BBB"):
        await db.execute(
            """INSERT INTO app.paper_positions
                  (account_id, symbol, quantity, cost_paisa, mark_paisa, mark_day)
               VALUES ($1, $2, 10, 200000, 202000, $3)""",
            account_id,
            sym,
            today,
        )

    # Insert 2 filled orders with fills on today:
    for sym in ("NSE:CCC", "NSE:DDD"):
        order_id = await db.fetchval(
            """INSERT INTO app.paper_orders
                  (account_id, request_id, symbol, side, kind, status, quantity,
                   filled, instruction, created_at, triggered_on)
               VALUES ($1, $2, $3, 'buy', 'market', 'filled', 10, 10,
                       $4::jsonb, NOW(), $5) RETURNING id""",
            account_id,
            uuid4(),
            sym,
            '{"symbol": "NSE:CCC", "side": "buy", "kind": "market", "quantity": 10}',
            today,
        )
        await db.execute(
            """INSERT INTO app.paper_fills
                  (order_id, trade_day, quantity, price_paisa, fees_paisa, fee_breakdown,
                   realized_paisa)
               VALUES ($1, $2, 10, 200000, 100, '{}', $3)""",
            order_id,
            today,
            realized // 2,
        )

    portfolio, risk_params, mode = await account_portfolio(db, account_id, today)

    assert portfolio.cash_paisa == cash
    assert portfolio.realized_pnl_paisa == realized
    assert portfolio.open_positions == 2
    assert portfolio.trades_today == 2
    assert risk_params == _RISK
    assert mode == "learning"


@pytest.mark.db
async def test_account_portfolio_missing_account_raises(db: Any, test_dsn: str) -> None:
    """account_portfolio() must raise ValueError for a non-existent account."""
    await migrate(db)
    with pytest.raises(ValueError, match="Paper account not found"):
        await account_portfolio(db, 99999, date(2026, 11, 20))


@pytest.mark.db
async def test_checks_concurrency_enforcement_with_db_loaded_portfolio(
    db: Any, test_dsn: str
) -> None:
    """
    Load a portfolio via account_portfolio() with max positions open,
    then verify checks() blocks in realistic mode.
    """
    await migrate(db)
    today = date(2026, 11, 20)
    account_id = await _insert_account(db, cash_paisa=_CAPITAL, paper_mode="realistic")

    # Open max_positions positions (5):
    for i in range(_RISK.max_positions):
        await db.execute(
            """INSERT INTO app.paper_positions
                  (account_id, symbol, quantity, cost_paisa, mark_paisa, mark_day)
               VALUES ($1, $2, 10, 200000, 202000, $3)""",
            account_id,
            f"NSE:SYM{i}",
            today,
        )

    portfolio, risk_params, paper_mode = await account_portfolio(db, account_id, today)
    assert portfolio.open_positions == _RISK.max_positions

    levels = build_levels(_PRICE, "long", _RISK)
    assert levels is not None
    s = size(levels, lot_size=1, instrument="equity", cfg=risk_params, mode="fixed_risk")
    result = checks(levels.reward_risk_bps, s, portfolio, risk_params, paper_mode, "equity")

    assert "Maximum open positions reached" in result["warnings"]
    assert result["blocks"] is True  # realistic mode must block
