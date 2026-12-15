"""Guards for the opt-in provisional intraday path and the shared option-pricing
assumptions service's dividend-override path.

Two invariants are defended here:
  1. the forming bar is NEVER read, however the clock falls inside it — storing or
     analysing a half-built bar is what quarantines minutes permanently elsewhere;
  2. an explicit dividend override always wins over any lookup, with no DB query made.

(Per-underlying resolution itself — the real RBI-rate / corporate-action logic — is DB-backed
and lives in tests/integration/test_option_assumptions_db.py, not here.)
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from app.analytics.chain import _resolve_dividend
from app.analytics.indicators import Bar
from app.analytics.technical import (
    Calendar,
    _last_closed_bar_boundary,
    _live_candle_stale,
    segmented_bars,
)
from app.core.tradingdate import MARKET_TZ
from tests.conftest import build_settings


def _ist(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 12, 3, hour, minute, second, tzinfo=MARKET_TZ)


def test_live_freshness_rejects_old_same_day_candles() -> None:
    now = _ist(14, 0)
    settings = build_settings()
    assert _live_candle_stale(int(_ist(13, 55).timestamp()), now, 5, settings)[0] is False
    assert _live_candle_stale(int(_ist(13, 30).timestamp()), now, 5, settings)[0] is True
    assert _live_candle_stale(None, now, 5, settings)[0] is True


def test_fifteen_minute_candle_gets_time_to_close_and_arrive() -> None:
    stale, _, max_age = _live_candle_stale(
        int(_ist(13, 40).timestamp()), _ist(14, 0), 15, build_settings()
    )
    assert not stale
    assert max_age >= 20 * 60


# --- invariant 1: the forming bar is never readable ---------------------------------


@pytest.mark.parametrize("minutes", [1, 3, 5, 15, 30, 60])
@pytest.mark.parametrize("second", [0, 1, 30, 59])
@pytest.mark.parametrize("offset", list(range(0, 60)))
def test_boundary_never_includes_the_forming_bar(minutes: int, second: int, offset: int) -> None:
    """For every clock position, the anchor excludes the bar still being built.

    A bar stamped T covers [T, T+minutes). The anchor must be <= the forming bar's own
    start, so that bar is outside the half-open query and cannot reach the indicators.
    """
    now = _ist(10, 0) + timedelta(minutes=offset, seconds=second)
    anchor = _last_closed_bar_boundary(now, minutes)
    local = now.astimezone(MARKET_TZ)

    # Every whole-minute bar included by the strict bound has fully elapsed, whatever
    # the exchange's session-open offset (including special trading sessions).
    newest_included = (anchor - timedelta(microseconds=1)).replace(second=0, microsecond=0)
    assert newest_included + timedelta(minutes=minutes) <= local


@pytest.mark.parametrize("minutes", [1, 5, 15])
def test_boundary_is_monotonic_in_time(minutes: int) -> None:
    """Later clocks never expose fewer completed bars — no going backwards mid-session."""
    seen = [
        _last_closed_bar_boundary(_ist(9, 15) + timedelta(minutes=i), minutes) for i in range(0, 90)
    ]
    assert seen == sorted(seen)


@pytest.mark.parametrize("minutes", [30, 60])
def test_boundary_respects_session_anchored_bars(minutes: int) -> None:
    """A 09:15 bar is included at its end, never while it is forming."""
    start = _ist(9, 15)
    end = start + timedelta(minutes=minutes)
    assert not start < _last_closed_bar_boundary(end - timedelta(seconds=1), minutes)
    assert start < _last_closed_bar_boundary(end, minutes)


# --- invariant 2: an explicit override always wins, with no lookup -----------------


@pytest.mark.asyncio
async def test_explicit_dividend_wins_over_any_lookup() -> None:
    """An explicit override is honoured without consulting stored data."""

    class ExplodingConn:
        async def fetchrow(self, *_: object, **__: object) -> None:
            raise AssertionError("an explicit dividend must not trigger a lookup")

        async def fetch(self, *_: object, **__: object) -> None:
            raise AssertionError("an explicit dividend must not trigger a lookup")

    resolved = await _resolve_dividend(
        ExplodingConn(), "BANKNIFTY", 98, _ist(13, 0), build_settings(), None
    )
    assert resolved["bps"] == 98
    assert resolved["source"] == "caller_override"
    assert resolved["upcoming_cash_dividends"] == ()


# --- the in-progress session is recognised only on the provisional path ------------


def _calendar_with(day: date, quality: str, in_progress: date | None = None) -> Calendar:
    return Calendar(
        sessions=[day],
        opens={day: int(_ist(9, 15).timestamp())},
        intraday_quality={day: quality},
        not_traded=frozenset(),
        in_progress=in_progress,
    )


def _five_minute_bars(count: int) -> list[Bar]:
    start = int(_ist(9, 15).timestamp())
    return [Bar(start + i * 300, 100, 110, 90, 105, 10) for i in range(count)]


def test_running_session_is_exempt_from_the_full_session_verdict() -> None:
    """A day still running is incomplete by definition; that is not a data fault.

    Without the exemption every provisional row came back intraday_session_short and no
    indicator computed, which is what made the opt-in useless.
    """
    day = _ist(9, 15).date()
    bars = _five_minute_bars(6)

    withheld = segmented_bars(bars, _calendar_with(day, "short", in_progress=day), 5)
    assert [reason for _, reason in withheld] == [None], "the running day must be usable"

    # The same day, not named as in progress, keeps the existing shortfall verdict.
    judged = segmented_bars(bars, _calendar_with(day, "short"), 5)
    assert [reason for _, reason in judged] == ["intraday_session_short"]


def test_running_session_still_fails_on_a_gap_in_completed_bars() -> None:
    """The exemption covers the full-session verdict only — completed bars are still
    validated through the cutoff, so a hole mid-session is still caught."""
    day = _ist(9, 15).date()
    bars = _five_minute_bars(6)
    gapped = bars[:2] + bars[4:]  # a missing 5m bar inside the running session

    out = segmented_bars(gapped, _calendar_with(day, "short", in_progress=day), 5)
    assert [reason for _, reason in out] == ["intraday_candle_gap"]


def test_finalized_path_sees_no_running_session() -> None:
    """in_progress defaults to None, so the scanner's calendar is unchanged."""
    day = _ist(9, 15).date()
    assert Calendar([day], {}, {}, frozenset()).in_progress is None


def test_provisional_opt_in_defaults_to_off() -> None:
    """The scanner and backtests rely on this default; flipping it shifts results."""
    import inspect

    from app.analytics.technical import indicator_report

    assert inspect.signature(indicator_report).parameters["provisional"].default is False


def test_scoring_gates_provisional_to_intraday_mode_only() -> None:
    """Swing/backtest scoring must keep calling with defaults so historical comparisons
    never move retroactively.

    Live intraday scoring is allowed to read today's already-closed bars early (never the
    still-forming bar — see `_last_closed_bar_boundary`), but only when explicitly in
    intraday mode, and even then `data_status="stale_source"` fails it closed if the
    candles aren't actually fresh.
    """
    import inspect
    import re

    from app.scoring import reports

    source = inspect.getsource(reports)
    assert re.search(r'provisional\s*=\s*mode\s*==\s*"intraday"', source), (
        "provisional reads must stay gated to intraday mode, never unconditional"
    )


def test_calibration_model_key_is_pinned_to_the_assumptions_version_marker() -> None:
    """Pinned: stored calibrations are matched by this key, so a change orphans them.

    The rate/dividend used to be two literal settings baked into this key; now that both
    vary by day and by symbol (app/analytics/assumptions.py), the key instead embeds a
    fixed `option_assumptions_version` marker. Bumping it is the deliberate, one-time way
    to invalidate every stored calibration when the pricing model itself changes again.
    """
    from app.scoring.calibration import model_key

    assert (
        model_key(build_settings())
        == "3fde7b5227ec509c703c1782f426b163439ef8fa840e4d6a81fc019c5282f3b6"
    )
