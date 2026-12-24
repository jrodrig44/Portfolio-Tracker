from __future__ import annotations

import math
import re
from typing import Any, Iterable


EMPTY_VALUE = "—"

from display_formatting import FRACTION_METRICS, calendar_date, eastern_datetime, format_metric, format_unit, metric_unit, parse_instant  # noqa: E402,F401

_AMBIGUOUS_VALUE_KEYS = {"value", "application", "independent", "difference", "tolerance", "captured_value", "expected", "actual"}


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def format_currency(value: Any) -> str:
    number = _number(value)
    return EMPTY_VALUE if number is None else f"{'-' if round(number, 2) < 0 else ''}${abs(number):,.2f}"


def format_percentage(value: Any) -> str:
    number = _number(value)
    return EMPTY_VALUE if number is None else f"{number:,.2f}%"


def format_score(value: Any, *, out_of_100: bool = False) -> str:
    number = _number(value)
    if number is None:
        return EMPTY_VALUE
    formatted = f"{number:,.1f}"
    return f"{formatted}/100" if out_of_100 else formatted


def format_shares(value: Any) -> str:
    number = _number(value)
    if number is None:
        return EMPTY_VALUE
    return f"{number:,.6f}".rstrip("0").rstrip(".")


def format_count(value: Any) -> str:
    number = _number(value)
    return EMPTY_VALUE if number is None else f"{int(round(number)):,}"


def format_number(value: Any, decimals: int = 2) -> str:
    number = _number(value)
    return EMPTY_VALUE if number is None else f"{number:,.{decimals}f}"


def format_status(value: Any, *, enabled: str = "Yes", disabled: str = "No") -> str:
    if value is None:
        return EMPTY_VALUE
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "1", "enabled", "active"}:
            return enabled
        if lowered in {"false", "no", "0", "disabled", "inactive"}:
            return disabled
        return value.strip() or EMPTY_VALUE
    return enabled if bool(value) else disabled


def human_label(field: Any) -> str:
    text = str(field or "").strip().strip("_")
    if not text:
        return ""
    aliases = {
        "ticker": "Ticker", "asset_type": "Asset Type", "market_value": "Market Value",
        "annual_income": "Annual Income", "annualized_income": "Annual Income",
        "portfolio_weight_pct": "Portfolio Weight", "allocation_pct": "Allocation",
        "income_allocation_pct": "Income Share", "current_price": "Current Price",
        "avg_cost": "Average Cost", "average_cost": "Average Cost", "cost_basis": "Cost Basis",
        "unrealized_gain": "Unrealized Gain/Loss", "unrealized_gain_loss": "Unrealized Gain/Loss",
        "dividend_yield_pct": "Dividend Yield", "portfolio_yield_pct": "Portfolio Yield Contribution",
        "regular_biweekly_contribution": "Regular Biweekly", "espp_biweekly_contribution": "ESPP Biweekly",
        "special_contribution": "Special Contribution", "employer_stock": "Employer Stock",
        "espp_enabled": "ESPP", "income_quality_classification": "Income Type",
        "fund_lookthrough_completeness_pct": "Look-Through Coverage",
        "direct_exposure": "Direct Exposure", "fund_lookthrough_exposure": "Fund Look-Through Exposure",
        "combined_market_value": "Combined Market Value", "combined_portfolio_pct": "Combined Portfolio %",
        "last_successful_refresh_at": "Last Successful Refresh", "status_label": "Status",
    }
    return aliases.get(text, re.sub(r"\s+", " ", text.replace("_", " ")).title())


_CURRENCY_PARTS = ("price", "value", "cost", "income", "gain", "contribution", "amount", "distribution", "market_cap", "target", "dividend_rate", "invested", "balance", "budget", "proceeds", "fees", "direct_exposure", "lookthrough_exposure")
_PERCENT_PARTS = ("pct", "percent", "weight", "yield", "coverage", "concentration", "discount", "allocation", "drawdown", "volatility", "return")


def format_field_value(field: Any, value: Any) -> str:
    """Apply one presentation policy for dynamic labels, tables, and cards.

    Central field-aware formatting prevents raw floating-point artifacts and
    inconsistent decimal/percentage treatment when the same metric appears in
    different responsive NiceGUI components.
    """
    key = str(field or "").strip().lower()
    if value is None or value == "":
        return EMPTY_VALUE
    if isinstance(value, str) and re.fullmatch(r"-?\$[\d,]+(?:\.\d{2})?|-?[\d,]+(?:\.\d+)?%", value.strip()):
        return value.strip()   # already a display value (never reparsed into an empty cell)
    # Instants: Unix seconds/milliseconds or tz-aware ISO text under a time-like field name -> readable America/New_York text.
    if (key.endswith(("_at", "timestamp", "_time")) or "date" in key or key in {"time", "timestamp"}) and not isinstance(value, bool):
        is_epoch = _number(value) is not None and not isinstance(value, str)
        is_iso_instant = isinstance(value, str) and "T" in value and re.search(r"(Z|[+-]\d{2}:\d{2})$", value.strip())
        if is_epoch or is_iso_instant:
            when = parse_instant(value)
            if when is not None:
                return calendar_date(value) if ("date" in key and not key.endswith("_at")) else eastern_datetime(value)
    if isinstance(value, str) and (re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", value.strip()) or (key in {"component", "metric", "category"} and re.fullmatch(r"[a-z][a-z0-9]*", value.strip()))):
        return human_label(value.strip())   # internal identifiers (dividend_growth_potential) become readable labels
    if isinstance(value, bool):
        if key == "employer_stock":
            return format_status(value, enabled="Employer stock", disabled="No")
        if key in {"espp", "espp_enabled", "is_espp"}:
            return format_status(value, enabled="Active", disabled="Not active")
        return format_status(value)
    if key == "shares" or key.endswith("_shares"):
        return format_shares(value)
    if key == "score" or key.endswith("_score"):
        return format_score(value)
    if key.endswith("_count") or key in {"count", "points", "holdings"} and _number(value) is not None:
        return format_count(value)
    if key in FRACTION_METRICS and _number(value) is not None:
        return format_unit(value, "percent_fraction")   # 0-1 ratios (HD coverage/discount, Health data quality)
    if key == "payout_ratio" and _number(value) is not None:
        return f"{_number(value) * 100:,.2f}%"   # Yahoo reports the payout ratio as a 0-1 fraction
    if key in _AMBIGUOUS_VALUE_KEYS and _number(value) is not None:
        return format_number(value)   # the unit is unknown from the column name alone; never guess currency
    if any(part in key for part in _PERCENT_PARTS) and _number(value) is not None:
        return format_percentage(value)
    if any(part in key for part in _CURRENCY_PARTS) and _number(value) is not None:
        return format_currency(value)
    if _number(value) is not None:
        return format_number(value)
    if isinstance(value, dict):
        return "; ".join(f"{human_label(k)}: {format_field_value(k, v)}" for k, v in value.items()) or EMPTY_VALUE
    if isinstance(value, (list, tuple, set)):
        rendered = [format_field_value("detail", item) for item in value]
        return "; ".join(item for item in rendered if item != EMPTY_VALUE) or EMPTY_VALUE
    return str(value).strip() or EMPTY_VALUE


def format_table_records(records: Iterable[dict[str, Any]]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    source = [row for row in records if isinstance(row, dict)]
    keys: list[str] = []
    for row in source:
        for raw_key in row:
            key = str(raw_key or "").strip()
            if key and not key.lower().startswith("unnamed") and key not in keys:
                keys.append(key)
    keys = [key for key in keys if not key.startswith("_") and any(row.get(key) not in (None, "") for row in source)]
    columns = [{"name": key, "label": human_label(key), "field": key, "sortable": True, "align": "left"} for key in keys]
    def cell(row: dict[str, Any], key: str) -> str:
        unit = row.get("_unit")   # optional per-row unit for metric/value style tables (see display_formatting.metric_unit)
        if unit and key.lower() in _AMBIGUOUS_VALUE_KEYS:
            return format_unit(row.get(key), str(unit))
        return format_field_value(key, row.get(key))
    rows = [{key: cell(row, key) for key in keys} for row in source]
    return columns, rows


def dividend_seasonality_chart_options(monthly_income: dict[str, Any]) -> dict[str, Any]:
    """Build presentation-only chart options for estimated monthly income dollars."""
    months = list(monthly_income)
    values = [float(monthly_income[month] or 0.0) for month in months]
    currency_formatter = "value => '$' + Number(value).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})"
    return {
        "title": {"text": "Dividend Seasonality", "left": "center"},
        "tooltip": {"trigger": "axis", ":valueFormatter": currency_formatter},
        "grid": {"left": 64, "right": 20, "top": 56, "bottom": 64, "containLabel": True},
        "xAxis": {"type": "category", "name": "Month", "nameLocation": "middle", "nameGap": 36, "data": months},
        "yAxis": {"type": "value", "name": "Estimated Dividend Income", "axisLabel": {"formatter": "${value}"}},
        "series": [{"name": "Estimated Dividend Income", "type": "bar", "data": values}],
    }


# Shared width, wrapping, and overflow contracts are intentional mobile
# safeguards. Individual pages should compose these helpers instead of restoring
# fixed-width cards or allowing rich/table content to expand the viewport.
RESPONSIVE_CARD_GRID = "w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3"
SYSTEM_CARD_GRID = "w-full max-w-full grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3"
SYSTEM_CARD = "w-full min-w-0 max-w-full h-auto py-3"
SYSTEM_LABEL = "text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400 whitespace-normal break-words"
SYSTEM_VALUE = "w-full min-w-0 max-w-full text-base font-medium whitespace-normal break-words"
SYSTEM_PATH_VALUE = f"{SYSTEM_VALUE} break-all"
RESPONSIVE_ACTIONS = "w-full flex flex-col sm:flex-row gap-2 sm:items-center"
SCROLL_TABLE = "w-full max-w-full overflow-x-auto"
FULL_WIDTH_CONTROL = "w-full sm:max-w-xl"
DIALOG_CARD = "w-[min(96vw,48rem)] max-h-[90dvh] overflow-y-auto p-4 sm:p-6 dark:bg-gray-900 dark:text-gray-100"
CONFIRM_DIALOG_CARD = "w-[min(94vw,30rem)] max-h-[90dvh] overflow-y-auto p-4 sm:p-6 dark:bg-gray-900 dark:text-gray-100"
SNAPSHOT_VIEWER_CARD = "snapshot-viewer-card w-[96vw] max-w-[72rem] h-[90dvh] max-h-[90dvh] min-w-0 overflow-hidden flex flex-col p-4 sm:p-6 dark:bg-gray-900 dark:text-gray-100"
SNAPSHOT_VIEWER_BODY = "snapshot-viewer-body w-full max-w-full min-w-0 flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain"
HEADER_FOREGROUND = "text-white"
HEADER_ICON_CONTROL = "text-white hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-white/80"
HEADER_PRIMARY_TAB = "text-white hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-white/80"
TICKER_CHART_CARD = "ticker-chart-card w-[96vw] max-w-[64rem] h-[min(86dvh,48rem)] max-h-[86dvh] min-w-0 overflow-hidden flex flex-col p-4 sm:p-6 dark:bg-gray-900 dark:text-gray-100"
TICKER_CHART_BODY = "w-full max-w-full min-w-0 flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain"
SAFE_RICH_OUTPUT = "w-full max-w-full min-w-0 break-words overflow-hidden safe-rich-output"
SNAPSHOT_RICH_OUTPUT = f"{SAFE_RICH_OUTPUT} snapshot-rich-output"
RICH_OUTPUT_CSS = """
.safe-rich-output, .safe-rich-output * {
    box-sizing: border-box;
    max-width: 100%;
    overflow-wrap: anywhere;
    word-break: break-word;
}
.safe-rich-output pre {
    max-width: 100%;
    overflow-x: auto;
    white-space: pre-wrap;
}
.snapshot-viewer-card {
    width: min(96vw, 72rem) !important;
    max-width: min(96vw, 72rem) !important;
    height: 90dvh;
}
.snapshot-viewer-body,
.snapshot-rich-output,
.snapshot-rich-output > div {
    width: 100%;
    min-width: 0;
    max-width: 100%;
}
.snapshot-rich-output table {
    display: block;
    width: max-content;
    max-width: 100%;
    overflow-x: auto;
    white-space: nowrap;
}
.snapshot-rich-output pre,
.snapshot-rich-output code {
    max-width: 100%;
    overflow-wrap: anywhere;
    word-break: break-word;
}
.snapshot-rich-output img,
.snapshot-rich-output svg,
.snapshot-rich-output video,
.snapshot-rich-output iframe {
    height: auto;
    max-width: 100%;
}
.snapshot-rich-output a {
    overflow-wrap: anywhere;
    word-break: break-word;
}
.ticker-chart-card {
    width: min(96vw, 64rem) !important;
    max-width: min(96vw, 64rem) !important;
}
.ticker-chart-link {
    color: var(--q-primary);
    cursor: pointer;
    text-decoration: underline;
    text-underline-offset: 0.18em;
}
.ticker-chart-link:focus-visible {
    outline: 2px solid currentColor;
    outline-offset: 2px;
}
@media (max-width: 639px) {
    .snapshot-viewer-card {
        width: calc(100vw - 16px) !important;
        max-width: calc(100vw - 16px) !important;
        height: calc(100dvh - 16px);
        max-height: calc(100dvh - 16px);
    }
    .ticker-chart-card {
        width: calc(100vw - 16px) !important;
        max-width: calc(100vw - 16px) !important;
        height: calc(100dvh - 16px);
        max-height: calc(100dvh - 16px);
    }
}
"""
EMPTY_STATE = "w-full rounded-lg border border-dashed border-gray-300 bg-gray-50 p-4 text-sm text-gray-600 break-words dark:border-gray-700 dark:bg-gray-900 dark:text-gray-300"
