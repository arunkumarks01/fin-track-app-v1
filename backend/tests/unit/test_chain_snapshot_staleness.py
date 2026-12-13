"""A chain snapshot from the last completed session must not be called stale merely because
the market is now closed (FT-21): staleness is calendar-aware, not a flat wall-clock age.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from app.analytics.chain import _snapshot_stale
from app.core.tradingdate import MARKET_TZ
from tests.conftest import build_settings

_FRIDAY_CLOSE = datetime(2026, 12, 11, 15, 30, tzinfo=MARKET_TZ)  # 2026-12-12 is a Saturday


def test_fridays_last_snapshot_is_not_stale_over_the_weekend() -> None:
    settings = build_settings()
    saturday_morning = datetime(2026, 12, 12, 9, 0, tzinfo=MARKET_TZ)
    assert _snapshot_stale(_FRIDAY_CLOSE, saturday_morning, settings) is False


def test_fridays_last_snapshot_is_still_not_stale_monday_before_market_opens() -> None:
    settings = build_settings()
    monday_early = datetime(2026, 12, 14, 8, 0, tzinfo=MARKET_TZ)
    assert _snapshot_stale(_FRIDAY_CLOSE, monday_early, settings) is False


def test_a_snapshot_missing_mondays_session_entirely_is_stale() -> None:
    settings = build_settings()
    monday_midday = datetime(2026, 12, 14, 12, 0, tzinfo=MARKET_TZ)
    assert _snapshot_stale(_FRIDAY_CLOSE, monday_midday, settings) is True


def test_same_session_snapshot_can_still_age_out_during_market_hours() -> None:
    settings = build_settings()
    at = datetime(2026, 12, 11, 10, 0, tzinfo=MARKET_TZ)
    fresh = at + timedelta(seconds=settings.analytics_option_snapshot_max_age_seconds - 1)
    stale = at + timedelta(seconds=settings.analytics_option_snapshot_max_age_seconds + 1)
    assert _snapshot_stale(at, fresh, settings) is False
    assert _snapshot_stale(at, stale, settings) is True


def test_before_market_open_the_prior_sessions_snapshot_is_not_stale_by_age() -> None:
    settings = build_settings(chain_start=time(9, 15))
    friday_close = datetime(2026, 12, 11, 15, 30, tzinfo=MARKET_TZ)
    monday_predawn = datetime(2026, 12, 14, 6, 0, tzinfo=MARKET_TZ)
    assert _snapshot_stale(friday_close, monday_predawn, settings) is False
