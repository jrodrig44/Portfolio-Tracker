"""Shared derived financial calculations for holdings and transaction writes.

Authoritative holding inputs are stable identity, ticker, shares, amount
invested, reliable market price, and per-share dividend data.  Market value,
average cost, unrealized gain, annual income, monthly income, and yield values
are derived and must be recalculated after quantity or basis changes.

Missing market/dividend values are represented by ``None``; legitimate zero
values remain zero and are never confused with missing data.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any


def finite_float(value: Any) -> float | None:
    """Return a finite float, or ``None`` for missing/invalid data."""
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def reliable_per_share_dividend(row: dict[str, Any]) -> float | None:
    """Resolve the validated annual dividend-per-share value.

    Prefer explicit annual dividend, then effective/estimated per-share values.
    Stored aggregate annualized income is never used as authority after shares
    change because it can describe the old holding quantity.
    """
    if str(row.get('dividend_mode') or '').lower() == 'manual':
        return finite_float(row.get('annual_div_per_share'))
    if str(row.get('dividend_mode') or '').lower() == 'automatic':
        # Only a current resolution may supply automatic income. Stored legacy
        # effective values have no provenance and cannot become overrides.
        if row.get('dividend_source') and row.get('dividend_status') not in ('missing', 'stale'):
            return finite_float(row.get('effective_annual_div_per_share'))
        return None
    for key in (
        "annual_div_per_share",
        "effective_annual_div_per_share",
        "estimated_annual_distribution_per_share",
    ):
        value = finite_float(row.get(key))
        if value is not None:
            return max(0.0, value)
    return None


def derive_holding_financials(
    *,
    shares: Any,
    amount_invested: Any,
    current_price: Any,
    annual_dividend_per_share: Any,
) -> dict[str, float | None]:
    """Calculate current derived values from authoritative holding inputs."""
    share_count = finite_float(shares)
    cost = finite_float(amount_invested)
    price = finite_float(current_price)
    dividend = finite_float(annual_dividend_per_share)

    share_count = max(0.0, share_count) if share_count is not None else 0.0
    cost = max(0.0, cost) if cost is not None else 0.0
    average_cost = cost / share_count if share_count > 0 else 0.0
    market_value = share_count * price if share_count >= 0 and price is not None else None
    if share_count == 0:
        market_value = 0.0
        average_cost = 0.0
    unrealized = market_value - cost if market_value is not None else None
    unrealized_pct = unrealized / cost * 100.0 if cost > 0 and unrealized is not None else None
    annual_income = share_count * dividend if dividend is not None else None
    monthly_income = annual_income / 12.0 if annual_income is not None else None
    dividend_yield = annual_income / market_value * 100.0 if (
        annual_income is not None and market_value is not None and market_value > 0
    ) else None
    yield_on_cost = annual_income / cost * 100.0 if (
        annual_income is not None and cost > 0
    ) else None
    return {
        "market_value": market_value,
        "average_cost": average_cost,
        "unrealized_gain": unrealized,
        "unrealized_gain_pct": unrealized_pct,
        "annual_income": annual_income,
        "monthly_income": monthly_income,
        "dividend_yield_pct": dividend_yield,
        "yield_on_cost_pct": yield_on_cost,
    }


def is_active_holding(row: dict[str, Any]) -> bool:
    """Finite positive shares define active custody, independently of pricing.

    Closed/invalid records stay persisted for editing and safe sale reversal.
    Reconcile HD beneficial shares before filtering economic exposure.
    """
    shares = finite_float(row.get("shares"))
    return shares is not None and shares > 0


def active_holdings_frame(frame):
    """Copy current positions, retaining columns for empty rendering.

    Missing quantities cannot establish an active investment. This helper only
    selects rows; persisted records and validation remain unchanged.
    """
    if "shares" not in frame:
        return frame.iloc[0:0].copy()
    return frame.loc[frame["shares"].map(lambda value: is_active_holding({"shares": value}))].copy()
