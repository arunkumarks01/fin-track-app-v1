"""Unit tests for the deterministic candidate scoring formula."""

from __future__ import annotations

from typing import Any

from app.scoring.score import CandidateScore, score_candidate


def _score(
    n_matched: int = 1,
    relative_volume: float | None = 1.5,
    close: int | None = 1000_00,
    ema50: int | None = 950_00,
    ema200: int | None = 900_00,
    adx: float | None = 30.0,
    news: dict[str, Any] | None = None,
) -> CandidateScore:
    matched: list[dict[str, Any]] = [{"name": f"strategy_{i}"} for i in range(n_matched)]
    current: dict[str, Any] = {}
    if relative_volume is not None:
        current["relative_volume"] = relative_volume
    if close is not None:
        current["close_paisa"] = close
    if ema50 is not None:
        current["ema_50_paisa"] = ema50
    if ema200 is not None:
        current["ema_200_paisa"] = ema200
    if adx is not None:
        current["adx"] = adx
    return score_candidate(matched, current, news)


# ---------------------------------------------------------------------------
# Signal stage
# ---------------------------------------------------------------------------


def test_signal_one_match_gives_20() -> None:
    s = _score(n_matched=1)
    sig = next(x for x in s.stages if x.name == "signal")
    assert sig.points == 20


def test_signal_two_matches_gives_30() -> None:
    s = _score(n_matched=2)
    sig = next(x for x in s.stages if x.name == "signal")
    assert sig.points == 30


def test_signal_three_or_more_gives_40() -> None:
    s = _score(n_matched=3)
    sig = next(x for x in s.stages if x.name == "signal")
    assert sig.points == 40


def test_signal_four_gives_40() -> None:
    s = _score(n_matched=4)
    sig = next(x for x in s.stages if x.name == "signal")
    assert sig.points == 40


# ---------------------------------------------------------------------------
# Volume stage
# ---------------------------------------------------------------------------


def test_volume_2x_gives_20() -> None:
    s = _score(relative_volume=2.1)
    vol = next(x for x in s.stages if x.name == "volume")
    assert vol.points == 20


def test_volume_1_5x_gives_15() -> None:
    s = _score(relative_volume=1.5)
    vol = next(x for x in s.stages if x.name == "volume")
    assert vol.points == 15


def test_volume_1_2x_gives_10() -> None:
    s = _score(relative_volume=1.2)
    vol = next(x for x in s.stages if x.name == "volume")
    assert vol.points == 10


def test_volume_at_average_gives_5() -> None:
    s = _score(relative_volume=1.0)
    vol = next(x for x in s.stages if x.name == "volume")
    assert vol.points == 5


def test_volume_below_average_gives_0() -> None:
    s = _score(relative_volume=0.8)
    vol = next(x for x in s.stages if x.name == "volume")
    assert vol.points == 0


def test_volume_missing_gives_0() -> None:
    s = _score(relative_volume=None)
    vol = next(x for x in s.stages if x.name == "volume")
    assert vol.points == 0


# ---------------------------------------------------------------------------
# Trend stage
# ---------------------------------------------------------------------------


def test_trend_fully_aligned_gives_20_with_strong_adx() -> None:
    s = _score(close=1000_00, ema50=950_00, ema200=900_00, adx=30.0)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 20


def test_trend_fully_aligned_weak_adx_gives_20() -> None:
    s = _score(close=1000_00, ema50=950_00, ema200=900_00, adx=15.0)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 20


def test_trend_partial_alignment_with_adx_bonus() -> None:
    # close > ema50 but ema50 < ema200 → 10 + 5 = 15
    s = _score(close=1000_00, ema50=950_00, ema200=970_00, adx=30.0)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 15


def test_trend_price_below_ema50_gives_0() -> None:
    s = _score(close=800_00, ema50=950_00, ema200=900_00, adx=30.0)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 0  # no ADX bonus when EMA alignment is 0


def test_trend_no_ema_data_gives_0() -> None:
    s = _score(close=1000_00, ema50=None, ema200=None, adx=35.0)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 0


def test_trend_only_ema50_above_close_gives_0() -> None:
    s = _score(close=800_00, ema50=950_00, ema200=None, adx=None)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 0


def test_trend_only_ema50_close_above_gives_10() -> None:
    s = _score(close=1000_00, ema50=950_00, ema200=None, adx=None)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 10


def test_trend_no_price_data_gives_0() -> None:
    s = _score(close=None, ema50=950_00, ema200=900_00)
    trend = next(x for x in s.stages if x.name == "trend")
    assert trend.points == 0


# ---------------------------------------------------------------------------
# News stage
# ---------------------------------------------------------------------------


def test_news_none_gives_0() -> None:
    s = _score(news=None)
    news = next(x for x in s.stages if x.name == "news")
    assert news.points == 0


def test_news_unknown_gives_0() -> None:
    s = _score(news={"status": "unknown", "reason": "not classified"})
    news = next(x for x in s.stages if x.name == "news")
    assert news.points == 0


def test_news_positive_material_gives_20() -> None:
    s = _score(news={"status": "classified", "sentiment": "positive", "material_event": True})
    news = next(x for x in s.stages if x.name == "news")
    assert news.points == 20


def test_news_positive_no_material_gives_10() -> None:
    s = _score(news={"status": "classified", "sentiment": "positive", "material_event": False})
    news = next(x for x in s.stages if x.name == "news")
    assert news.points == 10


def test_news_negative_gives_minus_10() -> None:
    s = _score(news={"status": "classified", "sentiment": "negative", "material_event": False})
    news = next(x for x in s.stages if x.name == "news")
    assert news.points == -10


def test_news_neutral_gives_0() -> None:
    s = _score(news={"status": "classified", "sentiment": "neutral", "material_event": False})
    news = next(x for x in s.stages if x.name == "news")
    assert news.points == 0


# ---------------------------------------------------------------------------
# Total and clamp
# ---------------------------------------------------------------------------


def test_total_is_sum_of_stages() -> None:
    s = _score(
        n_matched=1,
        relative_volume=1.5,
        close=1000_00,
        ema50=950_00,
        ema200=900_00,
        adx=30.0,
        news=None,
    )
    # signal=20, volume=15, trend=20 (capped), news=0 → 55
    assert s.total == 55
    assert s.max_total == 100


def test_negative_news_does_not_clamp_above_zero_total() -> None:
    # signal=20, volume=0, trend=0, news=-10 → sum=10 → total=10
    matched: list[dict[str, Any]] = [{"name": "strategy_x"}]
    current: dict[str, Any] = {}
    news: dict[str, Any] = {
        "status": "classified",
        "sentiment": "negative",
        "material_event": False,
    }
    s = score_candidate(matched, current, news)
    assert s.total == 10


def test_total_never_negative() -> None:
    # signal=0, volume=0, trend=0, news=-10 → sum=-10 → clamped to 0
    matched: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    news: dict[str, Any] = {
        "status": "classified",
        "sentiment": "negative",
        "material_event": False,
    }
    s = score_candidate(matched, current, news)
    assert s.total == 0


def test_to_dict_round_trips() -> None:
    s = _score()
    d = s.to_dict()
    assert d["total"] == s.total
    assert d["max_total"] == s.max_total
    assert len(d["stages"]) == len(s.stages)
    for stage_dict, stage in zip(d["stages"], s.stages, strict=False):
        assert stage_dict["name"] == stage.name
        assert stage_dict["points"] == stage.points
