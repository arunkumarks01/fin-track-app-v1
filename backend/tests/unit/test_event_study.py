from datetime import date, timedelta

from app.analytics.indicators import Bar
from app.backtest.event_study import (
    EVENT_STUDY_CATALOG,
    closing_momentum_study,
    day_of_week_effect_study,
    ema_extension_study,
    overnight_gap_study,
    retest_study,
    rsi_extension_study,
)
from app.core.tradingdate import MARKET_TZ, canonical_daily_ts


def bar(day: date, opening: int, closing: int) -> Bar:
    return Bar(
        int(canonical_daily_ts(day, MARKET_TZ).timestamp()), opening, 11000, 9000, closing, 1
    )


def bar_hl(day: date, opening: int, high: int, low: int, closing: int) -> Bar:
    return Bar(int(canonical_daily_ts(day, MARKET_TZ).timestamp()), opening, high, low, closing, 1)


def closes_from(start: date, values: list[int]) -> tuple[tuple[Bar, ...], dict[int, int]]:
    """Build a simple daily bar series (one bar per calendar day) and its benchmark key set."""
    bars = tuple(bar(start + timedelta(days=i), v, v) for i, v in enumerate(values))
    return bars, {b.t: 1 for b in bars}


def test_friday_close_to_monday_open_and_filters() -> None:
    friday = bar(date(2026, 12, 11), 10000, 10500)
    monday = bar(date(2026, 12, 14), 10710, 10300)
    sessions = {friday.t: 1, monday.t: 1}
    result = overnight_gap_study(
        (friday, monday), sessions, friday_only=True, min_close_location=0.7
    )
    assert result["sample_size"] == 1
    assert result["gap_up_pct"] == 100
    assert result["average_gap_pct"] == 2
    assert result["observations"][0]["next_session"] == "2026-12-14"
    assert (
        overnight_gap_study((friday, monday), sessions, min_close_location=0.8)["sample_size"] == 0
    )


def test_missing_stock_session_is_not_bridged() -> None:
    first = bar(date(2026, 12, 7), 10000, 10000)
    middle = bar(date(2026, 12, 8), 10000, 10000)
    last = bar(date(2026, 12, 9), 10000, 10000)
    result = overnight_gap_study((first, last), {b.t: 1 for b in (first, middle, last)})
    assert result["sample_size"] == 0
    assert result["skipped_missing_session_pairs"] == 2
    assert result["average_gap_pct"] is None


def test_overnight_gap_study_reports_distribution_shape() -> None:
    up = bar(date(2026, 1, 5), 10000, 10100)
    nxt = bar(date(2026, 1, 6), 10400, 10400)
    result = overnight_gap_study((up, nxt), {up.t: 1, nxt.t: 1})
    assert result["sample_size"] == 1
    assert result["median_gap_pct"] == result["average_gap_pct"]
    assert result["stdev_gap_pct"] == 0.0


def test_rsi_extension_study_detects_single_oversold_cross() -> None:
    bars, benchmark = closes_from(date(2026, 1, 5), [100, 102, 104, 103, 101, 97, 90, 80, 75, 85])
    result = rsi_extension_study(
        bars, benchmark, period=3, direction="oversold", threshold=30, horizon_sessions=1
    )
    assert result["definition"]["direction"] == "oversold"
    assert result["definition"]["threshold"] == 30
    assert result["sample_size"] == 1
    assert result["observations"][0]["signal_date"] == "2026-01-10"
    assert result["observations"][0]["forward_return_pct"] < 0

    # The same series never rises through "overbought" from below — no signals.
    overbought = rsi_extension_study(
        bars, benchmark, period=3, direction="overbought", threshold=70, horizon_sessions=1
    )
    assert overbought["sample_size"] == 0


def test_ema_extension_study_detects_upward_extension() -> None:
    values = [100, 100, 100, 100, 100, 100, 130, 132]
    bars, benchmark = closes_from(date(2026, 1, 5), values)
    result = ema_extension_study(
        bars, benchmark, period=5, extension_pct=5.0, direction="above", horizon_sessions=1
    )
    assert result["sample_size"] == 1
    assert result["observations"][0]["signal_date"] == "2026-01-11"

    # Flat series never extends away from its own EMA.
    flat_bars, flat_benchmark = closes_from(date(2026, 1, 5), [100] * 8)
    flat_result = ema_extension_study(flat_bars, flat_benchmark, period=5, extension_pct=5.0)
    assert flat_result["sample_size"] == 0


def test_retest_study_requires_tolerance_and_excludes_breakouts() -> None:
    values = [100, 110, 105, 100, 109, 115]
    bars, benchmark = closes_from(date(2026, 1, 5), values)
    # 109 is within 1% of the prior 20-session high... use a short lookback instead.
    result = retest_study(
        bars, benchmark, lookback_sessions=3, tolerance_pct=1.0, level="high", horizon_sessions=1
    )
    # index 4 (value 109): lookback window = indices[1:4] = [110,105,100], extreme=110,
    # distance = 100*(109-110)/110 = -0.9% -> within tolerance and not beyond -> signal.
    # index 5 (value 115): lookback window = [105,100,109], extreme=109,
    # 115 > 109 -> beyond -> no signal.
    assert result["sample_size"] == 1
    assert result["observations"][0]["signal_date"] == "2026-01-09"


def test_closing_momentum_study_filters_by_close_location() -> None:
    strong = bar_hl(date(2026, 1, 5), 100, 110, 90, 109)  # near the top of its range
    weak = bar_hl(date(2026, 1, 6), 109, 112, 95, 97)  # near the bottom
    outcome = bar_hl(date(2026, 1, 7), 97, 100, 96, 98)
    bars = (strong, weak, outcome)
    benchmark = {b.t: 1 for b in bars}
    result = closing_momentum_study(bars, benchmark, min_close_location=0.8, horizon_sessions=1)
    assert result["sample_size"] == 1
    assert result["observations"][0]["signal_date"] == "2026-01-05"


def test_day_of_week_effect_study_filters_to_chosen_weekday() -> None:
    # 2026-01-05 is a Monday, 2026-01-09 is a Friday.
    monday = bar(date(2026, 1, 5), 100, 100)
    tuesday = bar(date(2026, 1, 6), 100, 101)
    friday = bar(date(2026, 1, 9), 101, 103)
    following_monday = bar(date(2026, 1, 12), 103, 104)
    bars = (monday, tuesday, friday, following_monday)
    benchmark = {b.t: 1 for b in bars}
    result = day_of_week_effect_study(bars, benchmark, signal_weekday="friday", horizon_sessions=1)
    assert result["sample_size"] == 1
    assert result["observations"][0]["signal_date"] == "2026-01-09"


def test_forward_return_study_never_bridges_a_missing_stock_session() -> None:
    first = bar(date(2026, 1, 5), 100, 100)
    missing_ts_day = date(2026, 1, 6)
    last = bar(date(2026, 1, 7), 100, 105)
    bars = (first, last)
    missing_ts = int(canonical_daily_ts(missing_ts_day, MARKET_TZ).timestamp())
    benchmark = {first.t: 1, missing_ts: 1, last.t: 1}
    result = closing_momentum_study(bars, benchmark, min_close_location=0.0, horizon_sessions=1)
    assert result["sample_size"] == 0
    assert result["skipped_missing_session_pairs"] >= 1


def test_event_study_catalog_describes_every_study_in_plain_english() -> None:
    ids = {entry["id"] for entry in EVENT_STUDY_CATALOG}
    assert ids == {
        "overnight-gap",
        "rsi-extension",
        "ema-extension",
        "retest",
        "closing-momentum",
        "day-of-week",
    }
    for entry in EVENT_STUDY_CATALOG:
        assert entry["question"].endswith("?")
        assert entry["parameters"]
