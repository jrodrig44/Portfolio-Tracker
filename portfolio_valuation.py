"""Shared securities, cash, yield, and withdrawal valuation helpers.

This module prevents the NiceGUI, Streamlit, snapshot, export, and AI paths
from applying different portfolio formulas.  It reads no Yahoo data and creates
no synthetic ticker.
"""

from __future__ import annotations

import math
import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping


def finite_float(value: Any, default: float = 0.0) -> float:
    """Return a finite float or a documented default."""
    try:
        number = float(value or 0.0)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def load_available_cash(db_path: Path | str) -> float:
    """Read available portfolio cash without creating or migrating a database."""
    path = Path(db_path)
    if not path.is_file():
        return 0.0
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='portfolio_cash'"
        ).fetchone()
        if table is None:
            return 0.0
        row = connection.execute(
            "SELECT balance FROM portfolio_cash WHERE account_name='available'"
        ).fetchone()
        return max(0.0, finite_float(row["balance"] if row else 0.0))
    finally:
        connection.close()


def transaction_totals(db_path: Path | str) -> dict[str, float | int]:
    """Return active realized gains and external withdrawals for exports and AI.

    Reversed transactions and reversed linked withdrawals are excluded.  Legacy
    records with NULL or unknown return percentages remain preserved and do not
    affect the active totals unless they are active SALE records.
    """
    path = Path(db_path)
    totals: dict[str, float | int] = {
        "realized_gains_ytd": 0.0,
        "realized_losses_ytd": 0.0,
        "net_realized_ytd": 0.0,
        "lifetime_realized": 0.0,
        "external_withdrawals": 0.0,
        "explicit_fees": 0.0,
        "proceeds_adjustments": 0.0,
        "transaction_count": 0,
        "recorded_sale_net_proceeds": 0.0,
        "unresolved_basis_sale_count": 0,
        "unresolved_basis_net_proceeds": 0.0,
        "broker_reported_realized_total": 0.0,
        "reconstructed_realized_total": 0.0,
    }
    if not path.is_file():
        return totals
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transactions'"
        ).fetchone()
        if table is None:
            return totals
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(transactions)").fetchall()}
        fee_column = "explicit_fees" if "explicit_fees" in columns else "fees"
        adjustment_column = "proceeds_adjustment" if "proceeds_adjustment" in columns else None
        rows = connection.execute(
            "SELECT *, 1 AS transaction_present FROM transactions "
            "WHERE transaction_status='ACTIVE'"
        ).fetchall()
        from datetime import date
        year = str(date.today().year)
        for row in rows:
            totals["transaction_count"] = int(totals["transaction_count"]) + 1
            kind = str(row["transaction_type"] or "").upper()
            if kind == "WITHDRAWAL":
                totals["external_withdrawals"] = float(totals["external_withdrawals"]) + finite_float(row["net_proceeds"])
            unresolved_basis = kind == "SELL" and str(row["cost_basis_method"] or "").upper() == "UNRESOLVED" if "cost_basis_method" in row.keys() else False
            if kind == "SELL":
                totals["recorded_sale_net_proceeds"] = float(totals["recorded_sale_net_proceeds"]) + finite_float(row["net_proceeds"])
            if unresolved_basis:
                # Sold-lot basis is unavailable: record proceeds but never invent a gain or loss.
                totals["unresolved_basis_sale_count"] = int(totals["unresolved_basis_sale_count"]) + 1
                totals["unresolved_basis_net_proceeds"] = float(totals["unresolved_basis_net_proceeds"]) + finite_float(row["net_proceeds"])
            elif kind == "SELL":
                realized = finite_float(row["realized_gain_loss"])
                method = str(row["cost_basis_method"] or "").upper() if "cost_basis_method" in row.keys() else ""
                if method == "BROKER_REPORTED":
                    totals["broker_reported_realized_total"] = float(totals["broker_reported_realized_total"]) + realized
                elif method == "RECONSTRUCTED":
                    totals["reconstructed_realized_total"] = float(totals["reconstructed_realized_total"]) + realized
                totals["lifetime_realized"] = float(totals["lifetime_realized"]) + realized
                if str(row["transaction_date"] or "").startswith(year):
                    if realized >= 0:
                        totals["realized_gains_ytd"] = float(totals["realized_gains_ytd"]) + realized
                    else:
                        totals["realized_losses_ytd"] = float(totals["realized_losses_ytd"]) - realized
            totals["explicit_fees"] = float(totals["explicit_fees"]) + finite_float(row[fee_column]) if fee_column in row.keys() else float(totals["explicit_fees"])
            if adjustment_column and adjustment_column in row.keys():
                totals["proceeds_adjustments"] = float(totals["proceeds_adjustments"]) + finite_float(row[adjustment_column])
        totals["net_realized_ytd"] = (
            float(totals["realized_gains_ytd"])
            - float(totals["realized_losses_ytd"])
        )
        return totals
    finally:
        connection.close()


def portfolio_valuation(
    securities_market_value: Any,
    remaining_securities_cost_basis: Any,
    projected_annual_income: Any,
    available_cash: Any = 0.0,
) -> dict[str, float]:
    """Calculate one canonical cash-inclusive portfolio valuation.

    Total portfolio value equals securities plus retained cash exactly once.
    Unrealized gain excludes cash and is securities value minus remaining basis.
    """
    securities = max(0.0, finite_float(securities_market_value))
    cost_basis = max(0.0, finite_float(remaining_securities_cost_basis))
    cash = max(0.0, finite_float(available_cash))
    income = max(0.0, finite_float(projected_annual_income))
    total = securities + cash
    return {
        "securities_market_value": securities,
        "available_cash": cash,
        "total_portfolio_market_value": total,
        "remaining_securities_cost_basis": cost_basis,
        "unrealized_securities_gain": securities - cost_basis,
        "projected_annual_income": income,
        "portfolio_income_yield_pct": income / total * 100.0 if total else 0.0,
        "securities_income_yield_pct": income / securities * 100.0 if securities else 0.0,
    }
