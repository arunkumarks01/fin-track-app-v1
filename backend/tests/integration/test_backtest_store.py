"""The historical-study ledger keeps inputs and causal replay results together."""

import json
from datetime import datetime
from typing import Any

import pytest

from app.backtest.metrics import performance
from app.backtest.replay import Session, replay
from app.backtest.store import create_run, save_result
from app.backtest.strategies import daily_long_spec
from app.core.tradingdate import MARKET_TZ
from app.data.instruments import UniverseMember, sync_universe
from app.db.migrate import migrate
from app.sandbox.model import Bar, Instruction
from app.sandbox.parameters import PaperParameters

pytestmark = pytest.mark.db


async def test_persists_replay_inputs_fills_equity_and_metrics(db: Any) -> None:
    await migrate(db)
    now = datetime(2026, 11, 24, 9, tzinfo=MARKET_TZ)
    symbol = "NSE:AAA"
    await sync_universe(db, [UniverseMember(symbol, 1, "equity")], now)
    spec = daily_long_spec("rsi_bounce_long_v1")
    buy = Instruction(symbol=symbol, side="buy", kind="market", quantity=10)
    # A sell that actually closes the position: calibration only records a RESOLVED outcome
    # (`performance()`'s `closed_trades`), never an open mark-to-market.
    sell = Instruction(symbol=symbol, side="sell", kind="market", quantity=10)
    result = replay(
        [
            Session(now.date(), Bar(10000, 10000, 10000, 10000, 100), buy),
            Session(now.date().replace(day=25), Bar(10100, 10100, 10100, 10100, 100), sell),
            Session(now.date().replace(day=26), Bar(10100, 10100, 10100, 10100, 100)),
        ],
        1_000_000,
        PaperParameters(slippage_bps=0, volume_bps=10_000),
    )
    run_id = await create_run(
        db,
        strategy_id=spec.strategy_id,
        revision=spec.revision,
        symbol=symbol,
        start_day=now.date(),
        end_day=now.date().replace(day=26),
        capital_paisa=1_000_000,
        assumptions={"spec": spec.id, "slippage_bps": 0},
        now=now,
    )
    # Calibration's `available_at` must be strictly after the study's `evaluated_through`
    # (end_day at midnight) — a look-ahead-bias guard — so it has to be later than `now`,
    # which only anchors the replay's own session days.
    available_at = now.replace(day=26)
    await save_result(
        db,
        run_id,
        result,
        performance(result, 1_000_000),
        strategy_id=spec.strategy_id,
        strategy_revision=spec.revision,
        end_day=now.date().replace(day=26),
        cal_model_key="a" * 64,
        now=available_at,
    )
    run = await db.fetchrow("SELECT status,assumptions FROM app.backtest_runs WHERE id=$1", run_id)
    assert run["status"] == "completed"
    assert json.loads(run["assumptions"])["spec"] == spec.id
    equity_rows = await db.fetchval(
        "SELECT count(*) FROM app.backtest_equity WHERE run_id=$1", run_id
    )
    fill_rows = await db.fetchval("SELECT count(*) FROM app.backtest_fills WHERE run_id=$1", run_id)
    ending = await db.fetchval(
        "SELECT ending_equity_paisa FROM app.backtest_metrics WHERE run_id=$1", run_id
    )
    assert equity_rows == 3
    assert fill_rows == 2
    assert ending == result.equity_curve[-1]
    cal = await db.fetchrow(
        "SELECT observations, wins FROM app.scoring_calibrations WHERE strategy_id=$1",
        spec.strategy_id,
    )
    perf = performance(result, 1_000_000)
    assert cal is not None
    assert cal["observations"] == perf.closed_trades
    assert cal["wins"] == perf.wins
