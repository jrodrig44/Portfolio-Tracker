"""User-facing formatting that knows each value's unit (v2.3.4).

Presentation only: stored values, calculations and machine-readable JSON are never changed. Units are decided from the
field's documented meaning, never by multiplying everything by 100:

* ``percent_points``  - already a percentage (83.94 means 83.94%): coverage, weights, yields ...
* ``percent_fraction`` - a 0-1 fraction (0.39 means 39%): the Health ``pct_*`` data-quality ratios
* ``currency`` / ``shares`` / ``count`` / ``score`` / ``flag`` / ``timestamp`` / ``date`` / ``number``

Timestamps are stored in UTC and shown in America/New_York.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

USER_TIMEZONE = "America/New_York"
EMPTY = "—"

# Health data-quality ratios are stored as 0-1 fractions (clamped to [0, 1] by portfolio_health).
FRACTION_METRICS = frozenset({
    "pct_unresolved_sector", "pct_missing_dividends", "pct_unresolved_lookthrough",
    # HD / ESPP analytics ratios are Decimal divisions (Decimal("1") == 100%), not percentage points.
    "share_basis_coverage_pct", "lot_basis_coverage_pct", "basis_coverage_pct", "origin_coverage_pct", "proceeds_coverage_pct",
    "realized_gain_coverage_pct", "february_basis_coverage_pct", "weighted_effective_discount_pct", "effective_documented_discount_pct",
    "discount_pct", "gain_pct", "documented_realized_gain_pct",
})

_PERCENT_HINTS = ("pct", "percent", "coverage", "weight", "yield", "allocation", "concentration", "drawdown", "volatility", "return", "share_of")
_CURRENCY_HINTS = ("price", "value", "cost", "income", "gain", "loss", "proceeds", "amount", "exposure", "contribution", "distribution", "dividend", "basis", "cash", "fees")
_FLAG_SUFFIXES = ("_range", "_match", "_membership", "eligibility")
_SCORE_NAMES = ("diversification", "concentration", "income_stability", "dividend_growth_potential", "total_return_potential", "risk",
                "data_quality", "health_score", "overall_score")


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def money(value: Any, empty: str = EMPTY) -> str:
    """-$1,234.50 (never $-1,234.50); rounding is display-only."""
    number = _number(value)
    if number is None:
        return empty
    return f"{'-' if round(number, 2) < 0 else ''}${abs(number):,.2f}"


def percent_points(value: Any, empty: str = EMPTY) -> str:
    number = _number(value)
    return empty if number is None else f"{(round(number, 2) or 0.0):,.2f}%"      # a rounded negative zero is shown as 0.00%


def percent_fraction(value: Any, empty: str = EMPTY) -> str:
    number = _number(value)
    return empty if number is None else f"{(round(number * 100, 2) or 0.0):,.2f}%"


def parse_instant(value: Any) -> datetime | None:
    """A timezone-aware UTC datetime from an ISO string, a datetime, or Unix seconds/milliseconds; else None."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    number = _number(value)
    if number is not None and not isinstance(value, str):
        return _from_unix(number)
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"-?\d+(?:\.\d+)?", text):
            return _from_unix(float(text))
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _from_unix(number: float) -> datetime | None:
    if number >= 1e11:  # milliseconds
        number /= 1000.0
    if not 1e8 <= number <= 4.2e9:  # roughly 1973-2099; anything else is not a Unix timestamp
        return None
    return datetime.fromtimestamp(number, tz=timezone.utc)


def eastern_datetime(value: Any, empty: str = EMPTY) -> str:
    """Dec 24, 2026 1:32 PM EST (stored UTC, shown America/New_York)."""
    instant = parse_instant(value)
    if instant is None:
        return empty if value in (None, "") else str(value)
    local = instant.astimezone(ZoneInfo(USER_TIMEZONE))
    return f"{local.strftime('%b')} {local.day}, {local.year} {local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'} {local.tzname()}"


def calendar_date(value: Any, empty: str = EMPTY) -> str:
    """A date-only value (an ex-dividend date) is a calendar day: no time-zone shift is applied."""
    instant = parse_instant(value)
    if instant is None:
        return empty if value in (None, "") else str(value)
    return f"{instant.strftime('%b')} {instant.day}, {instant.year}"


def metric_unit(name: Any) -> str:
    """Unit of a named metric, from its documented meaning (see module docstring)."""
    key = str(name or "").strip().lower().replace(" ", "_").replace("-", "_")
    if key in FRACTION_METRICS:
        return "percent_fraction"
    if key.endswith(_FLAG_SUFFIXES) or key in {"component_membership", "input_eligibility", "largest_holding_match"}:
        return "flag"
    if key in {"duplicate_components"} or key.endswith("_count") or key in {"count", "points"}:
        return "count"
    if key == "shares" or key.endswith("_shares"):
        return "shares"
    if key in _SCORE_NAMES or key.endswith("_score"):
        return "score"
    if key.endswith(("_at", "_timestamp")) or key in {"timestamp", "retrieved_at"}:
        return "timestamp"
    if key.endswith("_date") or key == "date":
        return "date"
    if any(hint in key for hint in _PERCENT_HINTS):
        return "percent_points"
    if any(hint in key for hint in _CURRENCY_HINTS):
        return "currency"
    return "number"


def format_unit(value: Any, unit: str) -> str:
    if value is None or value == "":
        return EMPTY
    if unit == "currency":
        return money(value)
    if unit == "percent_points":
        return percent_points(value)
    if unit == "percent_fraction":
        return percent_fraction(value)
    if unit == "timestamp":
        return eastern_datetime(value)
    if unit == "date":
        return calendar_date(value)
    number = _number(value)
    if number is None:
        return str(value)
    if unit == "flag":
        return "Yes" if number >= 0.5 else "No"
    if unit == "count":
        return f"{int(round(number)):,}"
    if unit == "shares":
        return f"{number:,.6f}".rstrip("0").rstrip(".")
    if unit == "score":
        return f"{number:,.2f}"
    return f"{number:,.2f}"


def format_metric(name: Any, value: Any) -> str:
    """One call for 'metric name + raw value' presentations (verification evidence, data-quality tables)."""
    return format_unit(value, metric_unit(name))
