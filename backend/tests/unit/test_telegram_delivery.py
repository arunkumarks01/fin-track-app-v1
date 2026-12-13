"""Pure-function tests for the quiet-hours window check: no DB needed."""

from __future__ import annotations

from datetime import time

from app.broker.telegram_delivery import CRITICAL_CATEGORIES, _in_quiet_window


def test_same_day_window() -> None:
    assert _in_quiet_window(time(23, 0), time(22, 0), time(23, 30)) is True
    assert _in_quiet_window(time(21, 59), time(22, 0), time(23, 30)) is False
    assert _in_quiet_window(time(23, 30), time(22, 0), time(23, 30)) is False  # end exclusive


def test_overnight_wraparound_window() -> None:
    # 22:00 -> 07:00 spans midnight.
    assert _in_quiet_window(time(23, 30), time(22, 0), time(7, 0)) is True
    assert _in_quiet_window(time(3, 0), time(22, 0), time(7, 0)) is True
    assert _in_quiet_window(time(12, 0), time(22, 0), time(7, 0)) is False
    assert _in_quiet_window(time(22, 0), time(22, 0), time(7, 0)) is True  # start inclusive
    assert _in_quiet_window(time(7, 0), time(22, 0), time(7, 0)) is False  # end exclusive


def test_equal_start_and_end_is_never_quiet() -> None:
    assert _in_quiet_window(time(12, 0), time(9, 0), time(9, 0)) is False


def test_critical_categories_cannot_be_an_empty_set() -> None:
    # "never suppress a new or worsening critical condition" (UPGRADE_PLAN.md) depends on this
    # staying a non-empty, code-level invariant rather than drifting to an empty set by accident.
    assert {"risk_alert", "system_alert", "recovery"} <= CRITICAL_CATEGORIES
