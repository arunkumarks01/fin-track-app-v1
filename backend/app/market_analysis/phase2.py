"""Causal structure and volume observations from completed candles only."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from itertools import pairwise
from typing import Any

from app.core.tradingdate import MARKET_TZ


def structure(chart: list[dict[str, Any]], interval: str = "5m") -> dict[str, Any]:
    # Require two subsequent completed bars before confirming a swing.
    bars: list[dict[str, Any]] = []
    for point in chart:
        if point["state"] == "forming":
            continue
        if point["state"] not in ("closed", "finalized") or not point["complete"]:
            bars = []
            continue
        if interval == "5m" and bars:
            previous_time = datetime.fromtimestamp(bars[-1]["t"], MARKET_TZ)
            current_time = datetime.fromtimestamp(point["t"], MARKET_TZ)
            if previous_time.date() == current_time.date() and point["t"] - bars[-1]["t"] != 300:
                bars = []
        bars.append(point)
    if len(bars) < 5:
        return {
            "status": "unavailable",
            "reason": "At least five complete closed candles are required.",
            "levels": [],
            "events": [],
        }
    swings: dict[str, list[dict[str, Any]]] = {"support": [], "resistance": []}
    for i in range(2, len(bars) - 2):
        window = bars[i - 2 : i + 3]
        for kind, key, comparator in [
            ("resistance", "high_paisa", max),
            ("support", "low_paisa", min),
        ]:
            value = bars[i][key]
            if (
                value == comparator(p[key] for p in window)
                and sum(p[key] == value for p in window) == 1
            ):
                swings[kind].append(
                    {
                        "kind": kind,
                        "price_paisa": value,
                        "swing_at": bars[i]["t"],
                        "confirmed_at": bars[i + 2]["t"],
                    }
                )
    levels = [swings[k][-1] for k in ("support", "resistance") if swings[k]]
    events = []
    if len(bars) >= 2:
        previous, latest = bars[-2:]
        for level in levels:
            # The level must have been confirmed before the previous bar.
            if level["confirmed_at"] >= previous["t"]:
                continue
            value = level["price_paisa"]
            if (
                level["kind"] == "resistance"
                and previous["close_paisa"] <= value < latest["close_paisa"]
            ):
                events.append({"type": "breakout", "price_paisa": value, "at": latest["t"]})
            if (
                level["kind"] == "support"
                and previous["close_paisa"] >= value > latest["close_paisa"]
            ):
                events.append({"type": "breakdown", "price_paisa": value, "at": latest["t"]})
    # A retest/failure is only considered after a previously closed crossing.
    if len(bars) >= 3:
        latest = bars[-1]
        for level in levels:
            value = level["price_paisa"]
            after = [p for p in bars[:-1] if p["t"] > level["confirmed_at"]]
            if len(after) < 2:
                continue
            up = level["kind"] == "resistance"
            crossings = [
                i
                for i, (a, b) in enumerate(pairwise(after), start=1)
                if (
                    (a["close_paisa"] <= value < b["close_paisa"])
                    if up
                    else (a["close_paisa"] >= value > b["close_paisa"])
                )
            ]
            if not crossings:
                continue
            since_cross = after[crossings[-1] :]
            if not all(
                (p["close_paisa"] > value) if up else (p["close_paisa"] < value)
                for p in since_cross
            ):
                continue
            previous = after[-1]["close_paisa"]
            if up and previous > value and latest["low_paisa"] <= value:
                event = "retest_held" if latest["close_paisa"] > value else "failed_breakout"
                events.append({"type": event, "price_paisa": value, "at": latest["t"]})
            if not up and previous < value and latest["high_paisa"] >= value:
                event = "retest_held" if latest["close_paisa"] < value else "failed_breakdown"
                events.append({"type": event, "price_paisa": value, "at": latest["t"]})
    recent = bars[-10:]
    ceiling = max(p["high_paisa"] for p in recent)
    floor = min(p["low_paisa"] for p in recent)
    width_pct = 100 * (ceiling - floor) / ((ceiling + floor) / 2)
    consolidation = {
        "status": "detected" if len(recent) == 10 and width_pct <= 1.5 else "not_detected",
        "bars": len(recent),
        "range_pct": width_pct,
        "threshold_pct": 1.5,
        "low_paisa": floor,
        "high_paisa": ceiling,
    }
    return {
        "status": "partial",
        "reason": (
            "Two-bar confirmed swings; close-based crossings and subsequent retests. "
            "Consolidation uses a 10-candle range of at most 1.5%."
        ),
        "levels": levels,
        "events": events,
        "consolidation": consolidation,
    }


def volume_context(
    chart: list[dict[str, Any]], kind: str, interval: str, as_of: datetime
) -> dict[str, Any]:
    if kind == "index":
        return {
            "status": "unavailable",
            "reason": "Index traded volume is unavailable; VWAP is not calculated.",
        }
    if interval != "5m":
        return {"status": "unavailable", "reason": "Session VWAP requires intraday candles."}
    today = as_of.astimezone(MARKET_TZ).date()
    sessions: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for p in chart:
        if p["state"] == "closed" and p["complete"]:
            sessions[datetime.fromtimestamp(p["t"], MARKET_TZ).date()].append(p)
    current = sessions.get(today, [])
    if not current:
        return {
            "status": "unavailable",
            "reason": "No complete closed candles for the current session.",
        }
    # VWAP is valid only when the full observed session begins at its known open and has no gaps.
    times = [p["t"] for p in current]
    first = datetime.fromtimestamp(times[0], MARKET_TZ)
    if (first.hour, first.minute) != (9, 15) or any(b - a != 300 for a, b in pairwise(times)):
        return {
            "status": "unavailable",
            "reason": "Session is incomplete or has gaps; VWAP cannot be verified.",
        }
    total = sum(p["volume"] or 0 for p in current)
    if not total:
        return {"status": "unavailable", "reason": "No valid traded volume for this session."}
    value = (
        sum(
            ((p["high_paisa"] + p["low_paisa"] + p["close_paisa"]) / 3) * (p["volume"] or 0)
            for p in current
        )
        / total
    )
    # Compare cumulative volume to the same clock time on recent complete sessions.
    reference = []
    end_time = datetime.fromtimestamp(times[-1], MARKET_TZ).time()
    for day, candles in sorted(sessions.items(), reverse=True):
        if day >= today:
            continue
        subset = [
            p for p in candles if datetime.fromtimestamp(p["t"], MARKET_TZ).time() <= end_time
        ]
        stamps = [p["t"] for p in subset]
        if (
            len(stamps) == len(times)
            and stamps
            and datetime.fromtimestamp(stamps[0], MARKET_TZ).time() == first.time()
            and all(b - a == 300 for a, b in pairwise(stamps))
        ):
            volume = sum(p["volume"] or 0 for p in subset)
            if volume > 0:
                reference.append(volume)
        if len(reference) == 5:
            break
    relative = total / (sum(reference) / len(reference)) if len(reference) >= 3 else None
    return {
        "status": "partial",
        "relative_volume": relative,
        "reference_sessions": len(reference),
        "vwap_paisa": value,
        "volume": total,
        "through": times[-1],
        "reason": (
            "Approximate VWAP from complete five-minute OHLCV bars. "
            "Relative volume needs three comparable sessions; "
            "volume divergences are not classified."
        ),
    }
