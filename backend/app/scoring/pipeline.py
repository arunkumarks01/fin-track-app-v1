"""Pipeline-stage composite score.

Stages (order matches the user-visible pipeline):
  market_setup  — Regime quality      0-15
  TA            — Technical (D1-D3)   0-25
  FA            — Fundamental (D4-D6) 0-15
  news          — News sentiment      -5 to +10
  strategy      — Strategy convergence 0-20
  risk          — R:R quality          0-10
  QC            — Quality gate         0-5 / blocked

Gate failures (QC blocked) set total to 0 and surface reasons.

The regime score is used for two purposes:
  1. The market_setup stage score (0-15 pts).
  2. A multiplier (0.75-1.15x) on the TA + FA score so a bull regime
     amplifies strong technical setups and a bear regime dampens them.

Total max = 15 + (25+15)*1.15 + 10 + 20 + 10 + 5 = ~106 -> clamped to 100.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from app.scoring.dimensions import score_dimensions
from app.scoring.gates import check_gates
from app.scoring.regime import RegimeContext, compute_regime


@dataclass(frozen=True)
class PipelineStage:
    name: str
    label: str
    points: int
    max_points: int
    blocked: bool
    block_reason: str | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PipelineScore:
    total: int
    max_total: int
    blocked: bool
    block_reasons: tuple[str, ...]
    regime_label: str
    setup_type: str
    stages: tuple[PipelineStage, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "max_total": self.max_total,
            "blocked": self.blocked,
            "block_reasons": list(self.block_reasons),
            "regime_label": self.regime_label,
            "setup_type": self.setup_type,
            "stages": [s.to_dict() for s in self.stages],
        }

    def with_news(self, news: dict[str, Any] | None) -> PipelineScore:
        """Return a copy with the news stage replaced (no DB call needed)."""
        news_pts, news_detail = _news_stage_points(news)
        new_news_stage = PipelineStage(
            name="news",
            label="News",
            points=news_pts,
            max_points=10,
            blocked=False,
            block_reason=None,
            detail=news_detail,
        )
        new_stages = tuple(new_news_stage if s.name == "news" else s for s in self.stages)
        new_total = 0 if self.blocked else max(0, min(100, sum(s.points for s in new_stages)))
        return PipelineScore(
            total=new_total,
            max_total=self.max_total,
            blocked=self.blocked,
            block_reasons=self.block_reasons,
            regime_label=self.regime_label,
            setup_type=self.setup_type,
            stages=new_stages,
        )


def _news_stage_points(news: dict[str, Any] | None) -> tuple[int, str]:
    """Return (points, detail) for the news stage."""
    if news is None or news.get("status") != "classified":
        return 0, "No recent news classified"
    sentiment = news.get("sentiment", "neutral")
    material = bool(news.get("material_event"))
    if sentiment == "positive" and material:
        return 10, "Positive material event"
    if sentiment == "positive":
        return 5, "Positive news"
    if sentiment == "negative":
        return -5, "Negative news"
    return 0, "Neutral sentiment"


def _regime_to_stage_pts(score: int) -> int:
    """Map regime composite score (-60..+60) to 0-15 stage points."""
    # linear scale: score=-60 -> 0, score=0 -> 7, score=+60 -> 15
    return max(0, min(15, round(15 * (score + 60) / 120)))


def _regime_multiplier_bps(label: str) -> int:
    """Return TA/FA multiplier in basis points (10000 = 1.0x)."""
    return {"bull": 11500, "neutral": 10000, "caution": 8500, "bear": 7500}[label]


async def compute_pipeline_score(
    conn: Any,
    symbol: str,
    mode: str,
    as_of: datetime,
    matched_evaluations: list[dict[str, Any]],
    current: dict[str, Any],
    previous: dict[str, Any] | None,
    fundamentals: dict[str, Any] | None,
    news: dict[str, Any] | None,
    settings: Any,
    regime: RegimeContext | None = None,
) -> PipelineScore:
    """Compute the full pipeline score. All DB calls use the supplied *conn*."""
    from app.core.tradingdate import MARKET_TZ

    trade_date = as_of.astimezone(MARKET_TZ).date()
    cfg = settings.scoring

    # Regime (compute once per scan; re-use if supplied)
    if regime is None:
        regime = await compute_regime(conn, as_of, settings)

    # D4 delivery %: query app.delivery_daily for today, then prior session as fallback
    delivery_pct: float | None = None
    deliv_row = await conn.fetchrow(
        "SELECT deliv_bps FROM app.delivery_daily WHERE symbol = $1 AND trade_date = $2",
        symbol,
        trade_date,
    )
    if deliv_row is None:
        deliv_row = await conn.fetchrow(
            """SELECT deliv_bps FROM app.delivery_daily
               WHERE symbol = $1 AND trade_date < $2
               ORDER BY trade_date DESC LIMIT 1""",
            symbol,
            trade_date,
        )
    if deliv_row and deliv_row["deliv_bps"] is not None:
        delivery_pct = deliv_row["deliv_bps"] / 100.0  # bps -> %

    # Setup type and dimension scores
    setup, dims = score_dimensions(current, previous, delivery_pct, cfg)

    # Gate checks
    gates = await check_gates(
        conn, symbol, trade_date, fundamentals, matched_evaluations, current, settings
    )

    # ------------------------------------------------------------------ #
    # Stage 1 — Market setup (regime)                                     #
    # ------------------------------------------------------------------ #
    regime_pts = _regime_to_stage_pts(regime.score)
    stage_market_setup = PipelineStage(
        name="market_setup",
        label="Market Setup",
        points=regime_pts,
        max_points=15,
        blocked=False,
        block_reason=None,
        detail=f"{regime.label.capitalize()} regime — {regime.detail}",
    )

    # ------------------------------------------------------------------ #
    # Stage 2 — TA (D1-D3, raw max 35 -> normalised to 25)               #
    # ------------------------------------------------------------------ #
    ta_raw = dims.d1_ema_slope + dims.d2_setup + dims.d3_momentum  # 0..35
    ta_pts_base = round(25 * ta_raw / 35)

    # Apply regime multiplier to TA+FA portion
    multiplier_bps = _regime_multiplier_bps(regime.label)
    ta_pts = round(ta_pts_base * multiplier_bps / 10_000)
    ta_pts = min(ta_pts, 25)

    d1d2d3 = "; ".join(f"{k}: {v}" for k, v in dims.details.items() if k in ("D1", "D2", "D3"))
    stage_ta = PipelineStage(
        name="TA",
        label="Technical",
        points=ta_pts,
        max_points=25,
        blocked=False,
        block_reason=None,
        detail=f"{setup.kind} | {d1d2d3}" if d1d2d3 else setup.detail,
    )

    # ------------------------------------------------------------------ #
    # Stage 3 — FA (D4-D6+penalty, raw max 30 -> normalised to 15)       #
    # ------------------------------------------------------------------ #
    fa_raw = max(
        0, dims.d4_delivery + dims.d5_rs + dims.d6_volatility + dims.extension_penalty
    )  # 0..30
    fa_pts_base = round(15 * fa_raw / 30)
    fa_pts = round(fa_pts_base * multiplier_bps / 10_000)
    fa_pts = min(fa_pts, 15)

    d4d5d6 = "; ".join(
        f"{k}: {v}" for k, v in dims.details.items() if k in ("D4", "D5", "D6", "extension")
    )
    stage_fa = PipelineStage(
        name="FA",
        label="Fundamental",
        points=fa_pts,
        max_points=15,
        blocked=False,
        block_reason=None,
        detail=d4d5d6 or "No data",
    )

    # ------------------------------------------------------------------ #
    # Stage 4 — News sentiment                                            #
    # ------------------------------------------------------------------ #
    news_pts, news_detail = _news_stage_points(news)
    stage_news = PipelineStage(
        name="news",
        label="News",
        points=news_pts,
        max_points=10,
        blocked=False,
        block_reason=None,
        detail=news_detail,
    )

    # ------------------------------------------------------------------ #
    # Stage 5 — Strategy convergence                                      #
    # ------------------------------------------------------------------ #
    n = len(matched_evaluations)
    strategy_pts = {0: 0, 1: 10, 2: 15}.get(n, 20)
    if n == 0:
        strat_detail = "No strategies matched"
    elif n == 1:
        strat_detail = f"1 strategy: {matched_evaluations[0].get('name', 'unknown')}"
    else:
        names = ", ".join(e.get("name", "?") for e in matched_evaluations[:3])
        suffix = f" (+{n - 3} more)" if n > 3 else ""
        strat_detail = f"{n} strategies: {names}{suffix}"
    stage_strategy = PipelineStage(
        name="strategy",
        label="Strategy",
        points=strategy_pts,
        max_points=20,
        blocked=False,
        block_reason=None,
        detail=strat_detail,
    )

    # ------------------------------------------------------------------ #
    # Stage 6 — Risk quality (R:R from best matched trade plan)           #
    # ------------------------------------------------------------------ #
    best_rr_bps = 0
    risk_detail = "No trade plan"
    for ev in matched_evaluations:
        plan = ev.get("trade_plan")
        if plan and isinstance(plan, dict):
            rr = plan.get("reward_risk_bps") or 0
            if rr > best_rr_bps:
                best_rr_bps = rr
                target_basis = plan.get("target_basis", "structure")
                risk_detail = f"R:R {rr / 10000:.1f}:1 ({target_basis})"
    if best_rr_bps >= 25000:
        risk_pts = 10
    elif best_rr_bps >= 20000:
        risk_pts = 8
    elif best_rr_bps >= 15000:
        risk_pts = 5
    elif best_rr_bps > 0:
        risk_pts = 2
    else:
        risk_pts = 0
    stage_risk = PipelineStage(
        name="risk",
        label="Risk",
        points=risk_pts,
        max_points=10,
        blocked=False,
        block_reason=None,
        detail=risk_detail,
    )

    # ------------------------------------------------------------------ #
    # Stage 7 — QC gate                                                   #
    # ------------------------------------------------------------------ #
    if not gates.passed:
        qc_blocked = True
        qc_reason = "; ".join(gates.failures)
        qc_pts = 0
        qc_detail = qc_reason
    else:
        qc_blocked = False
        qc_reason = None
        qc_pts = 5
        qc_detail = "All checks passed"

    stage_qc = PipelineStage(
        name="QC",
        label="Quality Check",
        points=qc_pts,
        max_points=5,
        blocked=qc_blocked,
        block_reason=qc_reason,
        detail=qc_detail,
    )

    stages = (
        stage_market_setup,
        stage_ta,
        stage_fa,
        stage_news,
        stage_strategy,
        stage_risk,
        stage_qc,
    )

    # Final total
    blocked = qc_blocked
    if blocked:
        total = 0
    else:
        raw_total = regime_pts + ta_pts + fa_pts + news_pts + strategy_pts + risk_pts + qc_pts
        total = max(0, min(100, raw_total))

    return PipelineScore(
        total=total,
        max_total=100,
        blocked=blocked,
        block_reasons=tuple(gates.failures),
        regime_label=regime.label,
        setup_type=setup.kind,
        stages=stages,
    )
