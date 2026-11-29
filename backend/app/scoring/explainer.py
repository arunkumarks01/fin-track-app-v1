"""On-demand plain-English explanation of a matched candidate. Fail-closed."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.core.cache import Cache
from app.scoring.parameters import ScoringParameters

# Explanation TTL: 4 hours — fresh enough without hammering the API on every click
_TTL_SECONDS = 4 * 3600
_ASK_TTL_SECONDS = 3600  # Q&A answers cached 1 hour
_MAX_OUTPUT_CHARS = 1200
_MAX_ANSWER_CHARS = 700
_MAX_QUESTION_CHARS = 300
_COOLDOWN_KEY = "phase8:explain:provider_cooldown"


def _cache_key(symbol: str, strategy_id: str, mode: str, instrument: str, as_of_date: str) -> str:
    raw = json.dumps(
        {"s": symbol, "id": strategy_id, "m": mode, "i": instrument, "d": as_of_date},
        sort_keys=True,
    )
    return "phase8:explain:" + hashlib.sha256(raw.encode()).hexdigest()


def _ask_cache_key(
    symbol: str,
    strategy_id: str,
    mode: str,
    instrument: str,
    question: str,
    as_of_date: str,
) -> str:
    raw = json.dumps(
        {
            "s": symbol,
            "id": strategy_id,
            "m": mode,
            "i": instrument,
            "q": question,
            "d": as_of_date,
        },
        sort_keys=True,
    )
    return "phase8:ask:" + hashlib.sha256(raw.encode()).hexdigest()


def _build_prompt(
    symbol: str,
    strategy_name: str,
    direction: str,
    explanation: str,
    invalidation: str | None,
    evidence: list[dict[str, Any]],
    trade_plan: dict[str, Any] | None,
    conviction: dict[str, Any] | None,
    news: dict[str, Any] | None,
) -> str:
    passes = [e["label"] for e in evidence if e.get("result") == "pass"]
    fails = [e["label"] for e in evidence if e.get("result") == "fail"]
    win_rate = conviction.get("win_probability_pct") if conviction else None
    obs = conviction.get("observations", 0) if conviction else 0

    plan_lines: list[str] = []
    if trade_plan:
        if trade_plan.get("entry_paisa"):
            plan_lines.append(f"Entry around ₹{trade_plan['entry_paisa'] / 100:.2f}")
        if trade_plan.get("stop_paisa"):
            plan_lines.append(f"stop at ₹{trade_plan['stop_paisa'] / 100:.2f}")
        if trade_plan.get("target_paisa"):
            plan_lines.append(f"target ₹{trade_plan['target_paisa'] / 100:.2f}")
        if trade_plan.get("reward_risk"):
            plan_lines.append(f"R:R {trade_plan['reward_risk']:.1f}:1")

    news_line = ""
    if news and news.get("status") == "classified":
        sentiment = news.get("sentiment", "neutral")
        material = " (material event)" if news.get("material_event") else ""
        news_line = f"Recent news sentiment: {sentiment}{material}."

    conviction_line = ""
    if win_rate is not None and obs >= 30:
        conviction_line = (
            f"Backtest conviction: {win_rate:.1f}% historical win rate over {obs} trades."
        )
    elif obs > 0:
        conviction_line = f"Backtest calibration in progress ({obs} trades so far, need 30)."

    context_parts = [
        f"Symbol: {symbol}",
        f"Strategy: {strategy_name} ({direction})",
        f"Signal summary: {explanation}",
    ]
    if passes:
        context_parts.append("Rules passed: " + ", ".join(passes))
    if fails:
        context_parts.append("Rules not met: " + ", ".join(fails))
    if invalidation:
        context_parts.append(f"What invalidates this setup: {invalidation}")
    if plan_lines:
        context_parts.append("Trade plan: " + " · ".join(plan_lines))
    if conviction_line:
        context_parts.append(conviction_line)
    if news_line:
        context_parts.append(news_line)

    context = "\n".join(context_parts)

    return (
        "You are a concise trading mentor explaining a technical setup to a learning trader. "
        "Write 3-4 plain sentences (no bullet points, no headers, no markdown). "
        "Explain: (1) why the setup qualifies now, (2) what to watch for it to fail, "
        "(3) what the risk means in practice. "
        "Do not make a buy recommendation. Do not repeat the numbers verbatim"
        " - explain their meaning. "
        "Output only the explanation text, nothing else.\n\n" + context
    )


def _build_ask_prompt(
    symbol: str,
    strategy_name: str,
    direction: str,
    explanation_text: str,
    invalidation: str | None,
    evidence: list[dict[str, Any]],
    trade_plan: dict[str, Any] | None,
    question: str,
) -> str:
    passes = [e["label"] for e in evidence if e.get("result") == "pass"]
    plan_lines: list[str] = []
    if trade_plan:
        if trade_plan.get("entry_paisa"):
            plan_lines.append(f"Entry around ₹{trade_plan['entry_paisa'] / 100:.2f}")
        if trade_plan.get("stop_paisa"):
            plan_lines.append(f"stop at ₹{trade_plan['stop_paisa'] / 100:.2f}")
        if trade_plan.get("target_paisa"):
            plan_lines.append(f"target ₹{trade_plan['target_paisa'] / 100:.2f}")
        if trade_plan.get("risk_paisa"):
            plan_lines.append(f"risk ₹{trade_plan['risk_paisa'] / 100:.2f}")
    context_parts = [
        f"Symbol: {symbol}",
        f"Strategy: {strategy_name} ({direction})",
    ]
    if passes:
        context_parts.append("Rules that passed: " + ", ".join(passes))
    if invalidation:
        context_parts.append(f"What invalidates this setup: {invalidation}")
    if plan_lines:
        context_parts.append("Trade plan: " + " · ".join(plan_lines))
    if explanation_text:
        context_parts.append(f"Overview already given to learner: {explanation_text}")
    context = "\n".join(context_parts)
    return (
        "You are a concise trading mentor answering a question about a specific setup. "
        "Write 2-3 plain sentences. Be specific to this setup, not generic advice. "
        "Do not make a buy or sell recommendation. "
        "Output only the answer text, no headers, no bullets, no markdown.\n\n"
        + context
        + f"\n\nQuestion: {question}"
    )


class Explainer:
    def __init__(
        self,
        cache: Cache,
        settings: ScoringParameters,
        complete: Callable[[str, float], Awaitable[str]],
    ) -> None:
        self._cache = cache
        self._settings = settings
        self._complete = complete
        self._lock = asyncio.Lock()

    async def explain(
        self,
        symbol: str,
        strategy_id: str,
        mode: str,
        instrument: str,
        strategy_name: str,
        direction: str,
        explanation: str,
        invalidation: str | None,
        evidence: list[dict[str, Any]],
        trade_plan: dict[str, Any] | None,
        conviction: dict[str, Any] | None,
        news: dict[str, Any] | None,
        as_of_date: str,
    ) -> str | None:
        key = _cache_key(symbol, strategy_id, mode, instrument, as_of_date)
        async with self._lock:
            cached = self._cache.get(key)
            if isinstance(cached, str):
                return cached
            if self._cache.get(_COOLDOWN_KEY):
                return None
            prompt = _build_prompt(
                symbol,
                strategy_name,
                direction,
                explanation,
                invalidation,
                evidence,
                trade_plan,
                conviction,
                news,
            )
            try:
                # Use a longer timeout for explanations — they produce more tokens than news
                raw = await self._complete(prompt, min(self._settings.news_timeout_seconds * 2, 30))
                text = raw.strip()
                if not text or len(text) > _MAX_OUTPUT_CHARS:
                    raise ValueError("Explainer gave no valid result")
            except (
                ValueError,
                UnicodeError,
                OSError,
                RuntimeError,
                TimeoutError,
                asyncio.CancelledError,
                httpx.HTTPError,
            ):
                self._cache.setex(
                    _COOLDOWN_KEY,
                    self._settings.news_failure_cooldown_seconds,
                    True,
                )
                return None
            self._cache.setex(key, _TTL_SECONDS, text)
            return text

    async def ask(
        self,
        symbol: str,
        strategy_id: str,
        mode: str,
        instrument: str,
        strategy_name: str,
        direction: str,
        explanation_text: str,
        invalidation: str | None,
        evidence: list[dict[str, Any]],
        trade_plan: dict[str, Any] | None,
        question: str,
        as_of_date: str,
    ) -> str | None:
        """Answer a follow-up question about a matched setup. Fail-closed."""
        question = question.strip()
        if not question or len(question) > _MAX_QUESTION_CHARS:
            return None
        key = _ask_cache_key(symbol, strategy_id, mode, instrument, question, as_of_date)
        async with self._lock:
            cached = self._cache.get(key)
            if isinstance(cached, str):
                return cached
            if self._cache.get(_COOLDOWN_KEY):
                return None
            prompt = _build_ask_prompt(
                symbol,
                strategy_name,
                direction,
                explanation_text,
                invalidation,
                evidence,
                trade_plan,
                question,
            )
            try:
                raw = await self._complete(prompt, min(self._settings.news_timeout_seconds * 2, 30))
                text = raw.strip()
                if not text or len(text) > _MAX_ANSWER_CHARS:
                    raise ValueError("Ask gave no valid result")
            except (
                ValueError,
                UnicodeError,
                OSError,
                RuntimeError,
                TimeoutError,
                asyncio.CancelledError,
                httpx.HTTPError,
            ):
                self._cache.setex(
                    _COOLDOWN_KEY,
                    self._settings.news_failure_cooldown_seconds,
                    True,
                )
                return None
            self._cache.setex(key, _ASK_TTL_SECONDS, text)
            return text
