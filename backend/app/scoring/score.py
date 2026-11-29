"""Deterministic per-stage composite score for a matched candidate.

Stages (100 pts total):
  signal  — how many independent strategies agree            0-40
  volume  — relative volume vs 20-day average               0-20
  trend   — EMA alignment + ADX trend strength              0-20
  news    — LLM-classified sentiment (fail-open at 0)      -10-20

No calibration / win-rate input: that is added after forward-test data
accumulates (Phase 10 gate).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class StageScore:
    name: str
    label: str
    points: int
    max_points: int
    detail: str


@dataclass(frozen=True)
class CandidateScore:
    total: int
    max_total: int
    stages: tuple[StageScore, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "max_total": self.max_total,
            "stages": [asdict(s) for s in self.stages],
        }


# ---------------------------------------------------------------------------
# Stage helpers
# ---------------------------------------------------------------------------


def _signal_stage(matched: list[dict[str, Any]]) -> StageScore:
    n = len(matched)
    pts = {0: 0, 1: 20, 2: 30}.get(n, 40)
    if n == 0:
        detail = "No strategies matched"
    elif n == 1:
        detail = f"1 strategy matched: {matched[0]['name']}"
    else:
        names = ", ".join(ev["name"] for ev in matched[:3])
        suffix = f" (+{n - 3} more)" if n > 3 else ""
        detail = f"{n} strategies agree: {names}{suffix}"
    return StageScore("signal", "Signal quality", pts, 40, detail)


def _volume_stage(current: dict[str, Any]) -> StageScore:
    rv = current.get("relative_volume")
    if rv is None:
        return StageScore("volume", "Relative volume", 0, 20, "Volume data unavailable")
    rv = float(rv)
    if rv >= 2.0:
        pts, label = 20, f"{rv:.1f}x — well above average"
    elif rv >= 1.5:
        pts, label = 15, f"{rv:.1f}x — above average"
    elif rv >= 1.2:
        pts, label = 10, f"{rv:.1f}x — slightly above average"
    elif rv >= 1.0:
        pts, label = 5, f"{rv:.1f}x — at average"
    else:
        pts, label = 0, f"{rv:.1f}x — below average"
    return StageScore("volume", "Relative volume", pts, 20, label)


def _trend_stage(current: dict[str, Any]) -> StageScore:
    close = current.get("close_paisa")
    ema50 = current.get("ema_50_paisa")
    ema200 = current.get("ema_200_paisa")
    adx = current.get("adx")

    if close is None:
        return StageScore("trend", "Trend alignment", 0, 20, "Price data unavailable")

    # EMA alignment
    if ema50 is None and ema200 is None:
        ema_pts, ema_detail = 0, "EMA data unavailable (insufficient history)"
    elif ema200 is None:
        # Only EMA50 available (< 200 bars)
        ema_pts = 10 if close > ema50 else 0
        ema_detail = "Price above EMA50" if close > ema50 else "Price below EMA50"
    elif close > ema50 > ema200:
        ema_pts, ema_detail = 20, "Price > EMA50 > EMA200 — fully aligned"
    elif close > ema50:
        ema_pts, ema_detail = 10, "Price above EMA50 (EMA50 below EMA200)"
    else:
        ema_pts, ema_detail = 0, "Price below EMA50"

    # ADX bonus: strong trend (≥25) adds up to 5, only when EMA alignment is already positive.
    # A strong ADX on a bearish alignment (ema_pts == 0) is a headwind, not a tailwind.
    adx_note = ""
    if ema_pts > 0 and adx is not None and adx >= 25:
        bonus = 5
        adx_note = f"; ADX {adx:.0f} — strong trend"
    else:
        bonus = 0
        if adx is not None:
            adx_note = f"; ADX {adx:.0f} — {'strong' if adx >= 25 else 'weak'} trend"

    pts = min(ema_pts + bonus, 20)
    return StageScore("trend", "Trend alignment", pts, 20, ema_detail + adx_note)


def _news_stage(news: dict[str, Any] | None) -> StageScore:
    if news is None or news.get("status") != "classified":
        return StageScore("news", "News sentiment", 0, 20, "No recent news classified")
    sentiment = news.get("sentiment", "neutral")
    material = bool(news.get("material_event"))
    if sentiment == "positive" and material:
        pts, detail = 20, "Positive news with material event"
    elif sentiment == "positive":
        pts, detail = 10, "Positive news (no material event)"
    elif sentiment == "negative":
        pts, detail = -10, "Negative news — reduces score"
    else:
        pts, detail = 0, f"Sentiment: {sentiment}"
    return StageScore("news", "News sentiment", pts, 20, detail)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def score_candidate(
    matched_evaluations: list[dict[str, Any]],
    current: dict[str, Any],
    news: dict[str, Any] | None,
) -> CandidateScore:
    """Return a composite score from deterministic pipeline stages.

    ``matched_evaluations`` must already be filtered to status == "matched".
    ``news`` is the classified news result or None when unavailable.
    """
    stages = (
        _signal_stage(matched_evaluations),
        _volume_stage(current),
        _trend_stage(current),
        _news_stage(news),
    )
    total = max(0, sum(s.points for s in stages))
    max_total = sum(s.max_points for s in stages)
    return CandidateScore(total=total, max_total=max_total, stages=stages)
