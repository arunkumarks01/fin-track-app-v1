"""Historical depth alone must not make stale market data signal-ready."""

from __future__ import annotations

from datetime import date, datetime

from app.core.tradingdate import MARKET_TZ
from app.data.coverage import CoverageReport, SymbolCoverage


def _symbol(name: str, kind: str, newest: date) -> SymbolCoverage:
    return SymbolCoverage(
        symbol=name,
        kind=kind,
        clean_bars=1000,
        oldest=date(2015, 1, 1),
        newest=newest,
        duplicate_dates=0,
        quarantined=0,
        quarantined_total=0,
        flagged=0,
        weekday_gap_pct=0,
        stale_weekdays=0,
        sufficient=True,
        fresh=True,
    )


def test_stale_index_blocks_market_readiness_despite_historical_gate_pass() -> None:
    report = CoverageReport(
        generated_at=datetime(2026, 12, 10, 19, tzinfo=MARKET_TZ),
        as_of_session=date(2026, 12, 9),
        thresholds={"min_symbol_pct": 95},
        symbols=[
            _symbol("NSE:NIFTY 50", "index", date(2026, 12, 4)),
            _symbol("NSE:HCLTECH", "equity", date(2026, 12, 9)),
        ],
        checks={"historical_depth": True},
    )
    result = report.to_dict()
    assert result["historical_coverage_passed"] is True
    assert result["market_current"] is False
    assert result["ready_for_signals"] is False


def test_current_index_and_equities_can_be_signal_ready() -> None:
    report = CoverageReport(
        generated_at=datetime(2026, 12, 10, 19, tzinfo=MARKET_TZ),
        as_of_session=date(2026, 12, 9),
        thresholds={"min_symbol_pct": 95},
        symbols=[
            _symbol("NSE:NIFTY 50", "index", date(2026, 12, 9)),
            _symbol("NSE:HCLTECH", "equity", date(2026, 12, 9)),
        ],
        checks={"historical_depth": True},
    )
    assert report.to_dict()["ready_for_signals"] is True
