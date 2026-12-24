from __future__ import annotations

import math
from typing import Any
import pandas as pd
from portfolio_derived import derive_holding_financials, reliable_per_share_dividend

from nicegui_app.services.configuration import ESPP_CONTRIB_BIWEEKLY


def _percentage(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return number * 100.0 if 0 < number <= 1 else number


def _valid_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def metrics_frame(
    holdings: list[dict[str, Any]],
    price_map: dict[str, float] | None = None,
    yield_map: dict[str, float] | None = None,
) -> pd.DataFrame:
    frame = pd.DataFrame(holdings).copy()
    if frame.empty:
        return frame
    numeric = ["shares", "current_price", "amount_invested", "annual_div_per_share", "effective_annual_div_per_share", "dividend_yield_pct", "regular_biweekly_contribution", "espp_biweekly_contribution", "special_contribution", "espp_acquired_shares", "espp_discount_pct"]
    for column in numeric:
        # Dividend absence must survive coercion so effective/distribution data
        # can fill a gap without replacing an explicit suspended-dividend zero.
        dividend_input = column in ('annual_div_per_share','effective_annual_div_per_share')
        source = frame[column] if column in frame else pd.Series(float('nan') if dividend_input else 0.0, index=frame.index)
        converted = pd.to_numeric(source, errors="coerce")
        frame[column] = converted if dividend_input else converted.fillna(0.0)
    frame["ticker"] = frame["ticker"].fillna("").astype(str).str.strip().str.upper()
    if price_map is not None:
        live_prices = frame["ticker"].map(price_map).map(_valid_positive)
        valid_prices = live_prices.notna()
        if valid_prices.any():
            frame.loc[valid_prices, "current_price"] = live_prices[valid_prices].astype(float)
    if yield_map is not None:
        live_yields = frame["ticker"].map(yield_map).map(_valid_positive)
        valid_yields = live_yields.notna()
        if valid_yields.any():
            frame.loc[valid_yields, "dividend_yield_pct"] = live_yields[valid_yields].astype(float)
    employer = frame["employer_stock"] if "employer_stock" in frame else pd.Series(False, index=frame.index)
    espp = frame["espp_enabled"] if "espp_enabled" in frame else pd.Series(False, index=frame.index)
    frame["employer_stock"] = employer.fillna(False).astype(bool)
    frame["espp_enabled"] = espp.fillna(False).astype(bool)
    hd = frame["ticker"].eq("HD")
    frame.loc[hd, ["employer_stock", "espp_enabled"]] = True
    frame.loc[hd & frame["espp_biweekly_contribution"].le(0), "espp_biweekly_contribution"] = ESPP_CONTRIB_BIWEEKLY
    frame.loc[hd, ["regular_biweekly_contribution", "special_contribution"]] = 0.0
    frame.loc[hd, "espp_discount_pct"] = 15.0
    frame["espp_discount_pct"] = frame["espp_discount_pct"].map(_percentage)
    # ``espp_acquired_shares`` is the HISTORICAL lifetime count and is never clamped to current shares;
    # the currently owned plan shares are a separate, explicit derived value.
    frame["espp_acquired_shares"] = frame["espp_acquired_shares"].clip(lower=0.0)
    frame.loc[hd & frame["espp_acquired_shares"].le(0) & frame["shares"].gt(0), "espp_acquired_shares"] = frame.loc[hd, "shares"]
    frame["espp_current_shares"] = frame[["shares", "espp_acquired_shares"]].min(axis=1).clip(lower=0.0)
    frame["regular_shares"] = (frame["shares"] - frame["espp_current_shares"]).clip(lower=0.0)
    frame["cost_basis"] = frame["amount_invested"]
    from portfolio_dividends import resolve_dividend
    evidence_map = getattr(yield_map, 'dividend_evidence', {})
    resolutions = []
    for row in frame.to_dict(orient='records'):
        replay = not evidence_map.get(row['ticker']) and reliable_per_share_dividend(row) is not None and row.get('dividend_source')
        if not replay and (str(row.get('dividend_mode') or '').lower() in ('automatic', 'manual') or reliable_per_share_dividend(row) is None and row.get('ticker') in evidence_map):
            resolved = resolve_dividend(row, evidence_map.get(row['ticker']))
            resolved['effective_annual_div_per_share'] = resolved.pop('resolved_annual_div_per_share')
        else:
            resolved = {}
        resolutions.append(resolved)
    for field in {k for r in resolutions for k in r}:
        frame[field] = [r.get(field, row.get(field)) for r, row in zip(resolutions, frame.to_dict(orient='records'))]
    if 'quoted_dividend_yield_pct' not in frame:
        frame['quoted_dividend_yield_pct'] = frame['dividend_yield_pct']
    derived_rows = []
    for row in frame.to_dict(orient="records"):
        derived = derive_holding_financials(
            shares=row.get("shares"),
            amount_invested=row.get("amount_invested"),
            current_price=row.get("current_price"),
            annual_dividend_per_share=reliable_per_share_dividend(row),
        )
        derived_rows.append(derived)
    derived_frame = pd.DataFrame(derived_rows, index=frame.index)
    frame["avg_cost"] = derived_frame["average_cost"]
    frame["market_value"] = derived_frame["market_value"].fillna(0.0)
    frame["current_value"] = frame["market_value"]
    frame["unrealized_gain"] = frame["market_value"] - frame["cost_basis"]
    # An unresolved remaining basis (after a sale without documented basis) is unknown, not zero:
    # withhold cost, gain and basis-derived ratios instead of showing misleading results.
    status = frame["cost_basis_status"] if "cost_basis_status" in frame else pd.Series("", index=frame.index)
    frame["cost_basis_unresolved"] = status.astype(str).str.upper().eq("UNRESOLVED")
    frame.loc[frame["cost_basis_unresolved"], ["cost_basis", "unrealized_gain", "avg_cost"]] = float("nan")
    effective_values = []
    annual_income_values = []
    yield_on_cost_values = []
    for row, derived in zip(frame.to_dict(orient="records"), derived_rows):
        dividend_per_share = reliable_per_share_dividend(row)
        if dividend_per_share is None and str(row.get('dividend_mode') or '').lower() not in ('automatic', 'manual'):
            estimated = float(row.get("current_price") or 0) * float(row.get("dividend_yield_pct") or 0) / 100.0
            dividend_per_share = estimated if estimated > 0 else None
        effective_values.append(dividend_per_share if dividend_per_share is not None else (None if row.get('dividend_mode') == 'automatic' else 0.0))
        annual_income_values.append(
            float(row.get("shares") or 0) * dividend_per_share
            if dividend_per_share is not None
            else (None if row.get('dividend_mode') == 'automatic' else 0.0)
        )
        cost = 0.0 if str(row.get("cost_basis_status") or "").upper() == "UNRESOLVED" else float(row.get("amount_invested") or 0)
        yield_on_cost_values.append(
            annual_income_values[-1] / cost * 100.0 if cost > 0 and annual_income_values[-1] is not None else (None if row.get('dividend_mode') == 'automatic' else 0.0)
        )
    frame["effective_annual_div_per_share"] = effective_values
    explicit = frame.get('dividend_mode', pd.Series('', index=frame.index)).isin(['automatic', 'manual'])
    if explicit.any():
        frame.loc[explicit, 'dividend_yield_pct'] = [
            (rate / price * 100 if rate is not None and price > 0 else float('nan'))
            for rate, price in zip(frame.loc[explicit, 'effective_annual_div_per_share'].map(lambda v: None if pd.isna(v) else v), frame.loc[explicit, 'current_price'])
        ]
    frame["annual_income"] = annual_income_values
    # Monthly income is a current derived value, never a historical authority.
    frame["monthly_income"] = frame["annual_income"] / 12.0
    frame["annualized_income"] = frame["annual_income"]
    frame["estimated_annual_distribution_per_share"] = frame["effective_annual_div_per_share"]
    total_value = float(frame["market_value"].sum())
    total_income = float(frame["annual_income"].sum())
    frame["portfolio_weight_pct"] = frame["market_value"] / total_value if total_value else 0.0
    frame["portfolio_yield_pct"] = frame["annual_income"] / total_value * 100 if total_value else 0.0
    frame["income_allocation_pct"] = frame["annual_income"] / total_income if total_income else 0.0
    frame["yield_on_cost_pct"] = yield_on_cost_values
    return frame.fillna({"asset_type": "Other", "sector": "Unclassified"})


def portfolio_totals(metrics: pd.DataFrame) -> dict[str, Any]:
    from portfolio_derived import active_holdings_frame
    metrics = active_holdings_frame(metrics)
    value = float(metrics.get("market_value", pd.Series(dtype=float)).sum())
    cost = float(metrics.get("cost_basis", pd.Series(dtype=float)).sum())
    known = metrics["cost_basis"].notna() if "cost_basis" in metrics else pd.Series(True, index=metrics.index)
    known_value = float(metrics.loc[known, "market_value"].sum()) if "market_value" in metrics else value
    income = float(metrics.get("annual_income", pd.Series(dtype=float)).sum())
    largest = metrics.sort_values("market_value", ascending=False).iloc[0] if not metrics.empty and value > 0 and metrics["market_value"].gt(0).all() else {}
    largest_value = float(largest.get("market_value", 0.0) or 0.0)
    return {"total_portfolio_value": value, "total_cost_basis": cost, "total_unrealized_gain": known_value-cost, "cost_basis_coverage_pct": (known_value/value*100 if value else 100.0), "cost_basis_unresolved_value": value-known_value, "total_estimated_annual_income": income, "weighted_portfolio_yield": income/value*100 if value else 0.0, "largest_holding": largest.get("ticker", "N/A"), "largest_holding_weight": largest_value/value*100 if value else 0.0}


def future_value(current: float, annual_return: float, biweekly: float, years: int) -> float:
    periods = years * 26
    rate = annual_return / 26
    return current * (1 + rate) ** periods + biweekly * (((1 + rate) ** periods - 1) / rate) if rate else current + biweekly * periods
