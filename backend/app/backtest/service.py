"""Verified-history studies with no broker or messaging dependencies."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any

from app.backtest.engine import run_daily_long
from app.backtest.history import verified_daily_history
from app.backtest.metrics import performance
from app.backtest.plan import compute_entry_plans, wilder_atr_series
from app.backtest.signals import SIGNAL_THRESHOLDS, materialise_daily_long_signals
from app.backtest.store import create_run, save_result
from app.backtest.strategies import daily_long_spec
from app.core.config import Settings
from app.core.tradingdate import MARKET_TZ, canonical_daily_ts
from app.scoring.calibration import model_key as calibration_model_key
from app.scoring.rules import BUILT_INS


async def run_study(
    conn: Any,
    *,
    identifier: str,
    symbol: str,
    start_day: date,
    end_day: date,
    capital_paisa: int,
    quantity: int,
    settings: Settings,
    now: datetime,
) -> int:
    """Persist inputs first; insufficient or discontinuous coverage fails explicitly."""
    spec = daily_long_spec(identifier)
    if end_day < start_day or end_day >= now.astimezone(MARKET_TZ).date():
        raise ValueError("Use a historical range ending before today")
    if (end_day - start_day).days > 5475:
        raise ValueError("Study range cannot exceed fifteen years")
    if spec.capital_per_trade_paisa > 0:
        if capital_paisa <= 0:
            raise ValueError("Positive capital required")
    elif capital_paisa <= 0 or not 1 <= quantity <= 1_000_000:
        raise ValueError("Positive capital and quantity up to 1,000,000 required")
    is_v2_spec = spec.capital_per_trade_paisa > 0 or spec.stop_lookback_bars > 0
    assumptions: dict[str, Any] = {
        "engine_revision": 2 if is_v2_spec else 1,
        "signal_definition": next(s.model_dump() for s in BUILT_INS if s.id == spec.strategy_id),
        "signal_thresholds": SIGNAL_THRESHOLDS,
        "spec": asdict(spec),
        "paper": settings.paper.model_dump(),
        "periods": settings.analytics_periods.model_dump(),
        "quantity": None if is_v2_spec else quantity,
        "warmup_requested": settings.analytics_warmup_bars,
        "entry": "previous final signal -> next session open plus adverse slippage",
        "exits": "entry-day protection; stop first on double touch; trail effective next session",
        "time_exit": "open after max_holding_sessions completed sessions",
        "liquidity": "shared daily participation budget; partial exit remainder at next opens",
        "price_basis": (
            "NSE as-traded; price return excludes dividends; "
            "non-dividend actions in study period flagged in assumptions"
        ),
        "end_policy": "open positions marked at final close, no forced sale",
        "slippage": "paper adverse rounding; no favourable clipping to later daily high/low",
    }
    run_id = await create_run(
        conn,
        strategy_id=spec.strategy_id,
        revision=spec.revision,
        symbol=symbol,
        start_day=start_day,
        end_day=end_day,
        capital_paisa=capital_paisa,
        assumptions=assumptions,
        now=now,
    )
    await conn.execute("UPDATE app.backtest_runs SET status='running' WHERE id=$1", run_id)
    try:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            history_start = start_day - timedelta(days=3 * settings.analytics_warmup_bars + 30)
            bars, benchmark = await verified_daily_history(conn, symbol, history_start, end_day)
            warm = [b for b in bars if datetime.fromtimestamp(b.t, MARKET_TZ).date() < start_day]
            warm = warm[-settings.analytics_warmup_bars :] if settings.analytics_warmup_bars else []
            study = [b for b in bars if datetime.fromtimestamp(b.t, MARKET_TZ).date() >= start_day]
            minimum = settings.analytics_periods.minimum_history()
            if len(warm) < minimum or not study:
                raise ValueError(
                    f"Insufficient verified history: need {minimum} warm-up bars and study sessions"
                )
            # Drop stock bars for sessions not in NIFTY benchmark (e.g. muhurat days
            # recorded in NSE bhav but absent from Kite's NIFTY index).  The engine
            # requires benchmark[b.t] for every bar, so unmatchable bars must be excluded.
            benchmark_ts = set(benchmark.keys())
            warm = [b for b in warm if b.t in benchmark_ts]
            study = [b for b in study if b.t in benchmark_ts]
            # Re-check warmup after filtering
            if len(warm) < minimum or not study:
                raise ValueError(
                    "Insufficient verified history after NIFTY alignment:"
                    f" need {minimum} warm-up bars"
                )
            bars = tuple(warm + study)
            first = datetime.fromtimestamp(bars[0].t, MARKET_TZ).date()
            # expected = all NIFTY sessions from first bar to end_day
            expected = {t for t in benchmark if bars[0].t <= t}
            # Study period: every NIFTY session must have a stock bar (gaps → rejected)
            study_start_ts = int(canonical_daily_ts(start_day, MARKET_TZ).timestamp())
            expected_study = {t for t in benchmark if t >= study_start_ts}
            actual_study = {b.t for b in study}
            missing_study = expected_study - actual_study
            # Tolerance scales with the study's own length: a fixed absolute count would be
            # meaningless for a short study (a single missing day could be most of it) and
            # would silently misalign entries/exits onto the wrong calendar day. The absolute
            # ceiling then catches a wrong/delisted symbol on a long study, where missing
            # sessions scale with history length, not window size.
            max_missing = min(
                settings.backtest_study_gap_tolerance_max,
                int(len(expected_study) * settings.backtest_study_gap_tolerance_pct / 100),
            )
            if len(missing_study) > max_missing:
                raise ValueError(
                    f"{len(missing_study)} NIFTY session(s) missing from stock in study "
                    "period — date alignment between stock and benchmark cannot be trusted"
                )
            # Re-filter bars to only NIFTY sessions (gaps produce no trade for that day)
            if missing_study:
                bars = tuple(b for b in bars if b.t in benchmark_ts)
                warm = [b for b in bars if b.t < study_start_ts]
                study = [b for b in bars if b.t >= study_start_ts]
            if int(canonical_daily_ts(end_day, MARKET_TZ).timestamp()) not in expected:
                raise ValueError("End date must be a verified NIFTY trading session")
            # Archive check covers only the study period (start_day..end_day); warmup bars
            # are already verified by the data foundation gate when they were ingested.
            archive_days = await conn.fetch(
                """SELECT trade_date,status FROM app.nse_archive_files
                   WHERE trade_date BETWEEN $1 AND $2""",
                start_day,
                end_day,
            )
            archive_ts = {
                int(canonical_daily_ts(row["trade_date"], MARKET_TZ).timestamp())
                for row in archive_days
                if row["status"] == "ok"
            }
            # Allow up to 2 missing/mislabeled archive days (e.g. NSE's 2018-01-02 has a
            # permanently mislabeled zip — the file exists but holds the wrong date's data).
            _MAX_MISSING_ARCHIVE = 2
            missing_archive = expected_study - archive_ts
            if len(missing_archive) > _MAX_MISSING_ARCHIVE:
                raise ValueError(
                    f"{len(missing_archive)} NSE archive session(s) missing in study period"
                )
            actions = await conn.fetchval(
                """SELECT count(*) FROM app.corporate_actions
                   WHERE symbol=$1 AND ex_date BETWEEN $2 AND $3
                     AND kinds <> ARRAY['dividend']::text[]""",
                symbol,
                start_day,
                end_day,
            )
            corp_action_warning = (
                f"{actions} non-dividend corporate action(s) in study period; "
                "as-traded prices show discontinuity — results are indicative only"
                if actions
                else None
            )
            session_gap_warning = (
                f"{len(missing_study)} bhavcopy session gap(s) in study period — "
                "those days skipped in engine"
                if missing_study
                else None
            )
        snapshot = [[b.t, b.open, b.high, b.low, b.close, b.volume, benchmark[b.t]] for b in bars]
        signals = await asyncio.to_thread(
            materialise_daily_long_signals, bars, benchmark, settings.analytics_periods
        )
        atr_v2: dict[int, int] = {}
        plans_v2: dict[int, Any] = {}
        if is_v2_spec:
            atr_v2 = await asyncio.to_thread(wilder_atr_series, bars)
            plans_v2 = await asyncio.to_thread(
                compute_entry_plans,
                bars,
                signals,
                spec.strategy_id,
                spec.stop_lookback_bars,
                atr_v2,
                spec.resistance_lookback_sessions or 252,
            )
        assumptions.update(
            input_sha256=hashlib.sha256(
                json.dumps(snapshot, separators=(",", ":")).encode()
            ).hexdigest(),
            warmup_bars=len(warm),
            study_bars=len(study),
            input_first_day=str(first),
            input_last_day=str(datetime.fromtimestamp(bars[-1].t, MARKET_TZ).date()),
            signal_count=sum(
                s.strategy_id == spec.strategy_id and s.timestamp >= study[0].t for s in signals
            ),
            **({"v2_plan_count": len(plans_v2), "v2_atr_period": 14} if is_v2_spec else {}),
            **({"corp_action_warning": corp_action_warning} if corp_action_warning else {}),
            **({"session_gap_warning": session_gap_warning} if session_gap_warning else {}),
        )
        await conn.execute(
            "UPDATE app.backtest_runs SET assumptions=$2::jsonb WHERE id=$1",
            run_id,
            json.dumps(assumptions, sort_keys=True),
        )
        result = await asyncio.to_thread(
            run_daily_long,
            bars,
            signals,
            spec,
            symbol,
            start_day,
            capital_paisa,
            quantity,
            settings.paper,
            entry_plans=plans_v2 if is_v2_spec else None,
            atr_series=atr_v2 if is_v2_spec else None,
        )
        scoring_rule = next((s for s in BUILT_INS if s.id == spec.strategy_id), None)
        cal_revision = scoring_rule.revision if scoring_rule else spec.revision
        await save_result(
            conn,
            run_id,
            result,
            performance(result, capital_paisa),
            strategy_id=spec.strategy_id,
            strategy_revision=cal_revision,
            end_day=end_day,
            cal_model_key=calibration_model_key(settings),
            now=now,
        )
    except asyncio.CancelledError:
        await conn.execute(
            """UPDATE app.backtest_runs SET status='failed',detail='Study cancelled; rerun required'
               WHERE id=$1 AND status='running'""",
            run_id,
        )
        raise
    except Exception as exc:
        await conn.execute(
            """UPDATE app.backtest_runs SET status='failed',detail=$2
               WHERE id=$1 AND status='running'""",
            run_id,
            str(exc)[:1000],
        )
    return run_id
