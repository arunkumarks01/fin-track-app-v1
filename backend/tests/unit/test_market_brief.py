from app.scoring.market_brief import regime_assessment


def test_brief_explains_changes_and_conflicting_evidence() -> None:
    old = {
        "as_of": "2026-12-09T10:00:00+05:30",
        "regime": {"label": "bear", "breadth_pct": 35, "fii_long_bps": 6000, "vix_close_bps": 1500},
    }
    new = {
        "as_of": "2026-12-10T10:00:00+05:30",
        "regime": {
            "label": "caution",
            "breadth_pct": 40,
            "fii_long_bps": 5900,
            "vix_close_bps": 1600,
        },
    }
    result = regime_assessment({"latest": new, "history": [new, old], "latest_current": True})
    assert result["current"]
    assert any("bear to caution" in change for change in result["changes"])
    assert any("Breadth changed +5" in change for change in result["changes"])
    assert result["conflicts"]
    assert any("FII/DII cash-segment flows" in m for m in result["missing"])
    assert len(result["history"]) == 2


def test_missing_or_stale_scan_never_claims_live_assessment() -> None:
    assert "unavailable" in regime_assessment({})["assessment"]
    result = regime_assessment({"latest": {"regime": {"label": "bull"}}, "latest_current": False})
    assert "historical context only" in result["assessment"]
    assert not result["current"]
