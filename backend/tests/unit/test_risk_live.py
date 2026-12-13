"""Pure risk-state and portfolio-summary functions for real (Kite) position monitoring."""

from __future__ import annotations

from app.risk.live import PositionPlan, portfolio_risk_summary, position_risk_state
from app.risk.parameters import RiskParameters

RISK = RiskParameters()


def _position(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "quantity": 10,
        "average_price_paisa": 250_000,
        "last_price_paisa": 251_000,
        "pnl_paisa": 10_000,
    }
    base.update(overrides)
    return base


def test_long_position_with_no_recorded_stop_flags_discipline_gap() -> None:
    result = position_risk_state(_position(), None, RISK)
    assert result["state"] == "normal"
    assert "no_stop_recorded" in result["flags"]


def test_long_position_breaches_when_price_touches_recorded_stop() -> None:
    plan = PositionPlan(thesis=None, stop_paisa=249_000, target_paisa=None)
    result = position_risk_state(_position(last_price_paisa=248_000), plan, RISK)
    assert result["state"] == "breach"
    assert "stop_touched" in result["flags"]


def test_short_position_breach_direction_is_reversed() -> None:
    plan = PositionPlan(thesis=None, stop_paisa=255_000, target_paisa=None)
    short = _position(quantity=-10, last_price_paisa=256_000)
    result = position_risk_state(short, plan, RISK)
    assert result["state"] == "breach"
    assert "stop_touched" in result["flags"]


def test_recorded_target_reached_is_flagged_without_forcing_a_breach() -> None:
    plan = PositionPlan(thesis=None, stop_paisa=200_000, target_paisa=260_000)
    result = position_risk_state(_position(last_price_paisa=261_000, pnl_paisa=11_000), plan, RISK)
    assert result["state"] == "normal"
    assert "target_reached" in result["flags"]


def test_default_loss_threshold_applies_only_without_a_recorded_stop() -> None:
    # quantity=1 so cost basis equals average_price_paisa exactly: 1000 bps (10%) default
    # threshold on a 250_000 paisa cost basis -> breach past -25_000 pnl.
    breached = _position(
        quantity=1, average_price_paisa=250_000, pnl_paisa=-26_000, last_price_paisa=224_000
    )
    result = position_risk_state(breached, None, RISK)
    assert result["state"] == "breach"
    assert "unrealised_loss_beyond_default_threshold" in result["flags"]


def test_small_unrealised_loss_is_only_a_warning() -> None:
    warned = _position(
        quantity=1, average_price_paisa=250_000, pnl_paisa=-13_000, last_price_paisa=237_000
    )
    result = position_risk_state(warned, None, RISK)
    assert result["state"] == "warning"


def test_portfolio_summary_flags_concentration_above_configured_threshold() -> None:
    positions = [
        {"notional_paisa": 900_000, "underlying": "RELIANCE", "overnight": True, "flags": []},
        {"notional_paisa": 100_000, "underlying": "INFY", "overnight": False, "flags": []},
    ]
    summary = portfolio_risk_summary(positions, RISK)
    assert summary["concentration_pct"] == 90.0
    assert summary["state"] == "warning"
    assert any("RELIANCE" in f for f in summary["flags"])


def test_portfolio_summary_never_shows_a_guessed_sector_breakdown() -> None:
    summary = portfolio_risk_summary([], RISK)
    assert "sector" in summary["note"].lower()
    assert summary["total_notional_paisa"] is None


def test_portfolio_summary_overall_state_is_breach_if_any_position_breaches() -> None:
    positions = [
        {
            "notional_paisa": 100_000,
            "underlying": "A",
            "overnight": False,
            "flags": [],
            "risk_state": "breach",
        },
        {
            "notional_paisa": 100_000,
            "underlying": "B",
            "overnight": False,
            "flags": [],
            "risk_state": "normal",
        },
    ]
    summary = portfolio_risk_summary(positions, RISK)
    assert summary["state"] == "breach"
