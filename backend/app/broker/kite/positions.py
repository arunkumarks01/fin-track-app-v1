"""Read-only, paisa-exact view of the real Kite broker account.

This never places or modifies an order — PAPER_MODE=true forbids live execution. It only
observes positions and holdings the user already manages directly in Kite, so FinTrack can
show them alongside the paper sandbox without claiming to control them.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from app.broker.kite.client import KiteAuthError, KiteClient, KiteError
from app.core.money import rupees_to_paisa

_PAISA_NOISE_TOLERANCE = Decimal("0.000001")


def _clean_kite_rupees(value: Decimal) -> Decimal:
    """Kite serializes some prices with trailing IEEE-754 float noise past the 2nd
    decimal (e.g. Decimal('1261.7000000000003')); a real rupee amount never has more than
    2 decimals. Round to paisa ONLY when the residual is noise-sized, so a genuinely
    unrepresentable amount still fails closed in rupees_to_paisa, never silently."""
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    return rounded if abs(value - rounded) < _PAISA_NOISE_TOLERANCE else value


_IDENTITY_FIELDS = (
    "tradingsymbol",
    "exchange",
    "instrument_token",
    "product",
    "isin",
    "collateral_type",
)
_POSITION_MONEY_FIELDS = (
    "average_price",
    "close_price",
    "last_price",
    "value",
    "pnl",
    "m2m",
    "unrealised",
    "realised",
    "buy_price",
    "buy_value",
    "buy_m2m",
    "sell_price",
    "sell_value",
    "sell_m2m",
    "day_buy_price",
    "day_buy_value",
    "day_sell_price",
    "day_sell_value",
)
_POSITION_INT_FIELDS = (
    "quantity",
    "overnight_quantity",
    "multiplier",
    "buy_quantity",
    "sell_quantity",
    "day_buy_quantity",
    "day_sell_quantity",
)
_HOLDING_MONEY_FIELDS = ("average_price", "last_price", "close_price", "price", "pnl")
_HOLDING_INT_FIELDS = ("quantity", "t1_quantity", "realised_quantity", "collateral_quantity")
_HOLDING_FLOAT_FIELDS = ("day_change_percentage",)  # a percentage, not a money amount


def _parse_row(
    raw: dict[str, Any],
    money_fields: tuple[str, ...],
    int_fields: tuple[str, ...],
    float_fields: tuple[str, ...] = (),
) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for field in _IDENTITY_FIELDS:
        if field in raw:
            row[field] = raw[field]
    for field in money_fields:
        if field in raw:
            value = raw[field]
            if isinstance(value, Decimal):
                value = _clean_kite_rupees(value)
            row[f"{field}_paisa"] = rupees_to_paisa(value)
    for field in int_fields:
        if field in raw:
            value = raw[field]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{field} is not an integer: {value!r}")
            row[field] = value
    for field in float_fields:
        if field in raw:
            value = raw[field]
            if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
                raise ValueError(f"{field} is not numeric: {value!r}")
            row[field] = float(value)
    return row


def _parse_rows(
    raw_rows: list[Any],
    money_fields: tuple[str, ...],
    int_fields: tuple[str, ...],
    float_fields: tuple[str, ...] = (),
    book: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A row Kite sent that this app cannot parse exactly is excluded, never guessed."""
    rows: list[dict[str, Any]] = []
    unparseable: list[dict[str, Any]] = []
    for item in raw_rows:
        if not isinstance(item, dict):
            unparseable.append({"book": book, "reason": "row is not an object"})
            continue
        try:
            rows.append(_parse_row(item, money_fields, int_fields, float_fields))
        except (ValueError, TypeError) as exc:
            entry = {"tradingsymbol": item.get("tradingsymbol"), "reason": str(exc)}
            if book is not None:
                entry["book"] = book
            unparseable.append(entry)
    return rows, unparseable


async def live_positions(kite: KiteClient | None) -> dict[str, Any]:
    """Real Kite net and day positions. `status` is honest about why data is absent."""
    if kite is None:
        return {"status": "not_configured", "net": [], "day": []}
    try:
        raw = await kite.positions()
    except KiteAuthError:
        return {"status": "not_logged_in", "net": [], "day": []}
    except KiteError:
        return {"status": "unavailable", "net": [], "day": []}
    result: dict[str, Any] = {"status": "ok"}
    unparseable: list[dict[str, Any]] = []
    for book in ("net", "day"):
        rows, bad = _parse_rows(
            raw.get(book) or [], _POSITION_MONEY_FIELDS, _POSITION_INT_FIELDS, book=book
        )
        result[book] = rows
        unparseable.extend(bad)
    if unparseable:
        result["unparseable"] = unparseable
    return result


async def live_holdings(kite: KiteClient | None) -> dict[str, Any]:
    """Real Kite long-term equity holdings. `status` is honest about why data is absent."""
    if kite is None:
        return {"status": "not_configured", "holdings": []}
    try:
        raw = await kite.holdings()
    except KiteAuthError:
        return {"status": "not_logged_in", "holdings": []}
    except KiteError:
        return {"status": "unavailable", "holdings": []}
    rows, unparseable = _parse_rows(
        raw, _HOLDING_MONEY_FIELDS, _HOLDING_INT_FIELDS, _HOLDING_FLOAT_FIELDS
    )
    result: dict[str, Any] = {"status": "ok", "holdings": rows}
    if unparseable:
        result["unparseable"] = unparseable
    return result
