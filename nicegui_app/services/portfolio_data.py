from __future__ import annotations

import math
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from portfolio_history import DEFAULT_HISTORY_RANGE, HISTORY_RANGE_OPTIONS, filter_history_range
from portfolio_derived import derive_holding_financials, reliable_per_share_dividend, is_active_holding, finite_float


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PORTFOLIO_DB_PATH = PROJECT_ROOT / "data" / "portfolio.db"
HISTORY_DB_PATH = PROJECT_ROOT / "data" / "stash_statement_history.sqlite"


def _read_only_connection(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")
    connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _number(value: Any) -> float:
    try:
        parsed = float(value or 0.0)
        return parsed if math.isfinite(parsed) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _boolean(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def load_holdings(db_path: Path = PORTFOLIO_DB_PATH) -> list[dict[str, Any]]:
    """Read all persisted holdings without creating, migrating, or updating DB.

    Includes closed historical rows for stable editor identities and reversals;
    current investment consumers apply shared positive-share eligibility.
    """
    with closing(_read_only_connection(db_path)) as connection:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'holdings'"
        ).fetchone()
        if table is None:
            raise RuntimeError("Portfolio database has no holdings table.")
        records = [dict(row) for row in connection.execute("SELECT rowid AS _holding_id, * FROM holdings")]

    holdings: list[dict[str, Any]] = []
    for raw in records:
        row = {str(key).lower(): value for key, value in raw.items()}
        shares = _number(row.get("shares"))
        amount_invested = _number(row.get("amount_invested"))
        raw_price = row.get("current_price")
        current_price = _number(raw_price) if raw_price not in (None, "") else None
        if current_price is not None and current_price < 0:
            current_price = None
        annual_per_share = reliable_per_share_dividend(row)
        derived = derive_holding_financials(
            shares=shares,
            amount_invested=amount_invested,
            current_price=current_price,
            annual_dividend_per_share=annual_per_share,
        )
        average_cost = float(derived["average_cost"] or 0.0)
        market_value = derived["market_value"]
        cost_basis = amount_invested
        annual_income = derived["annual_income"]
        dividend_yield = derived["dividend_yield_pct"]
        unrealized_gain = derived["unrealized_gain"]
        cost_status = str(row.get("cost_basis_status") or "").strip().upper()
        if cost_status == "UNRESOLVED":
            # Remaining basis is unknown after a sale without documented basis: withhold, never show zero.
            cost_basis = average_cost = unrealized_gain = None
        holdings.append(
            {
                "_holding_id": int(row["_holding_id"]),
                "holding_identity": str(row.get("holding_identity") or ""),
                "ticker": str(row.get("ticker") or "").strip().upper(),
                "company_name": str(
                    row.get("company_name")
                    or row.get("company")
                    or row.get("name")
                    or ""
                ).strip(),
                "shares": shares,
                "current_price": current_price,
                "market_value": market_value,
                "average_cost": average_cost,
                "cost_basis": cost_basis,
                "unrealized_gain": unrealized_gain,
                "cost_basis_status": cost_status,
                "annual_income": annual_income,
                "dividend_yield_pct": dividend_yield,
                "asset_type": str(row.get("asset_type") or "Unclassified"),
                "sector": str(row.get("sector") or "Unclassified"),
                "amount_invested": amount_invested,
                "dividend_mode": row.get('dividend_mode'),
                # NULL is missing evidence, whereas an explicit user zero is an
                # authoritative override. Preserve this distinction for research.
                "annual_div_per_share": None if row.get("annual_div_per_share") is None else _number(row.get("annual_div_per_share")),
                "effective_annual_div_per_share": None if row.get("effective_annual_div_per_share") is None else _number(row.get("effective_annual_div_per_share")),
                "annualized_income": annual_income,
                "regular_biweekly_contribution": _number(row.get("regular_biweekly_contribution")),
                "espp_biweekly_contribution": _number(row.get("espp_biweekly_contribution") or row.get("espp_contribution_biweekly")),
                "special_contribution": _number(row.get("special_contribution")),
                "employer_stock": _boolean(row.get("employer_stock")),
                "espp_enabled": _boolean(row.get("espp_enabled")) or _boolean(row.get("is_espp")),
                "is_espp": _boolean(row.get("is_espp")),
                "espp_acquired_shares": _number(row.get("espp_acquired_shares")),
                "espp_current_shares": min(shares, _number(row.get("espp_acquired_shares"))),
                "espp_discount": _number(row.get("espp_discount")),
                "espp_discount_pct": _number(row.get("espp_discount_pct")) or _number(row.get("espp_discount")) * 100.0,
                "espp_purchase_frequency_months": _number(row.get("espp_purchase_frequency_months")) or 6.0,
                "espp_purchase_frequency": str(row.get("espp_purchase_frequency") or ""),
            }
        )
    return sorted((row for row in holdings if row["ticker"]), key=lambda row: row["ticker"])


def portfolio_summary(holdings: list[dict[str, Any]], available_cash: float = 0.0) -> dict[str, Any]:
    """Summarize active securities, retaining historical records in storage.

    Missing prices retain membership but cannot support a largest holding.
    Empty portfolios use zero totals/ratios and N/A identification.
    """
    holdings = [row for row in holdings if is_active_holding(row)]
    total_value = sum(_number(row.get("market_value")) for row in holdings)
    cost_basis = sum(_number(row.get("cost_basis")) for row in holdings)
    known_rows = [row for row in holdings if row.get("cost_basis") is not None]
    known_value = sum(_number(row.get("market_value")) for row in known_rows)
    unresolved_rows = [row for row in holdings if row.get("cost_basis") is None]
    annual_income = sum(_number(row.get("annual_income")) for row in holdings)
    reliable_values = all(finite_float(row.get("market_value")) is not None and _number(row.get("market_value")) > 0 for row in holdings)
    largest = max(holdings, key=lambda row: _number(row.get("market_value")), default={}) if reliable_values else {}
    largest_value = _number(largest.get("market_value"))
    return {
        "portfolio_value": total_value,
        "securities_value": total_value,
        "available_cash": 0.0,
        "cost_basis": cost_basis,
        "unrealized_gain": known_value - cost_basis,
        "cost_basis_unresolved_tickers": [str(row.get("ticker")) for row in unresolved_rows],
        "cost_basis_coverage_pct": (known_value / total_value * 100) if total_value else 100.0,
        "annual_income": annual_income,
        "portfolio_total": total_value,
        "weighted_yield_pct": annual_income / total_value * 100 if total_value else 0.0,
        "securities_income_yield_pct": annual_income / total_value * 100 if total_value else 0.0,
        "holding_count": len(holdings),
        "largest_holding": largest.get("ticker", "N/A"),
        "largest_weight_pct": largest_value / total_value * 100 if total_value else 0.0,
    }


def load_history(db_path: Path = HISTORY_DB_PATH) -> list[dict[str, Any]]:
    """Read the two production history sources without running schema preparation."""
    with closing(_read_only_connection(db_path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        required = {"statement_portfolio_history", "live_portfolio_snapshots"}
        if not required.issubset(tables):
            raise RuntimeError("History database does not have the production history schema.")
        rows = connection.execute(
            "SELECT history_date, portfolio_value, source_type FROM statement_portfolio_history "
            "UNION ALL SELECT snapshot_date, portfolio_value, source_type FROM live_portfolio_snapshots "
            "ORDER BY 1"
        ).fetchall()
    history: list[dict[str, Any]] = []
    for row in rows:
        try:
            value = float(row[1])
        except (TypeError, ValueError):
            continue
        if math.isfinite(value):
            history.append({"history_date": row[0], "portfolio_value": value, "source_type": row[2]})
    return history


def filter_history(
    history: list[dict[str, Any]], selected_range: str = DEFAULT_HISTORY_RANGE
) -> list[dict[str, Any]]:
    """Backward-compatible alias for the shared production history filter."""
    return filter_history_range(history, selected_range)
