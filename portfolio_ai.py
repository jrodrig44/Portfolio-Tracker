"""Shared compact 1min.AI requests; callers explicitly initiate all analyses."""
from __future__ import annotations

import json
import math
import os
import threading
import logging
from logging_setup import log_event
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import pandas as pd

from ai_analysis_prompt import AI_ANALYSIS_TYPES, build_ai_analysis_messages, format_ai_analysis_markdown
from onemin_ai_client import (
    ONEMIN_AI_DEFAULT_BASE_URL,
    ONEMIN_AI_DEFAULT_CONNECT_TIMEOUT_SECONDS,
    ONEMIN_AI_DEFAULT_MODEL,
    ONEMIN_AI_TIMEOUT_SECONDS,
    OneMinAIAuthenticationError,
    OneMinAIClient,
    OneMinAIConfigError,
    OneMinAIConnectionError,
    OneMinAIError,
    OneMinAIInsufficientCreditsError,
    OneMinAIRateLimitError,
    OneMinAIResponseError,
    OneMinAITimeoutError,
    OneMinAIUnsupportedModelError,
    messages_to_prompt,
)
from hd_espp_integration import compact_hd_historical_context


_REQUEST_LOCK = threading.Lock()
_LOGGER = logging.getLogger("portfolio_tracker")

from ai_model_config import RECOMMENDED_MODELS as ONEMIN_AI_RECOMMENDED_MODELS, MODEL_DETAILS as ONEMIN_AI_MODEL_DETAILS
from display_formatting import money


def ai_options() -> dict[str, Any]:
    default = str(os.environ.get("ONEMIN_AI_MODEL", "")).strip() or ONEMIN_AI_DEFAULT_MODEL
    return {
        "analysis_types": list(AI_ANALYSIS_TYPES),
        "models": list(dict.fromkeys([default, *ONEMIN_AI_RECOMMENDED_MODELS])),
        "default_model": default,
        "configured": bool(str(os.environ.get("ONEMIN_AI_API_KEY", "")).strip()),
        "model_details": {
            key: {"label": value[0], "description": value[1]} for key, value in ONEMIN_AI_MODEL_DETAILS.items()
        },
    }


def _finite(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or (isinstance(value, (list, dict)) and not value)


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): cleaned for key, item in value.items() if not _empty(cleaned := _strip(item))}
    if isinstance(value, list):
        return [cleaned for item in value if not _empty(cleaned := _strip(item))]
    return value


def _pick(source: Any, fields: list[str]) -> dict[str, Any]:
    return {field: source.get(field) for field in fields if isinstance(source, dict) and not _empty(source.get(field))}


def _profile_context(profile: Any) -> dict[str, Any]:
    """Allowlisted profile fields; the (up to 1,000 character) objective is flattened to one bounded line."""
    from investor_profile import objective_for_ai
    picked = _pick(profile, ["primary_goal", "risk_tolerance", "investment_horizon_years"])
    if "primary_goal" in picked:
        picked["primary_goal"] = objective_for_ai(picked["primary_goal"])
    return picked


def _current_allocation(payload: Any) -> list[dict[str, Any]]:
    """Per-ticker CURRENT regular biweekly contribution from application settings, zero-contribution holdings included."""
    from portfolio_strategy import current_contributions
    source = payload if isinstance(payload, dict) else {}
    return [dict(ticker=r["ticker"], current_biweekly=r["current_biweekly"], in_regular_stream=r["eligible"])
            for r in current_contributions(source.get("holdings") or [], source.get("investor_profile") or {})]


def _employer_espp_context(payload: Any) -> dict[str, Any]:
    source = payload if isinstance(payload, dict) else {}
    status = source.get("employer_espp") or {}
    security = source.get("employer_security") or {}
    picked = _pick(status, ["employer_ticker", "espp_status", "espp_contribution_biweekly", "espp_contribution_annual", "espp_discount_pct",
                            "purchase_frequency_months", "current_employer_shares", "current_employer_concentration_pct", "future_employer_exposure"])
    if security.get("status") == "verified":
        picked["employer_dividend_yield_pct"] = security["dividend_yield"] * 100
        picked["employer_annual_dividend_per_share"] = security.get("annual_dividend_per_share")
    elif security.get("ticker"):
        picked["employer_dividend_evidence"] = "unavailable"
    return picked


def _records(records: Any, fields: list[str], limit: int, sort_by: str | None = None) -> list[dict[str, Any]]:
    rows = [row for row in records if isinstance(row, dict)] if isinstance(records, list) else []
    if sort_by:
        rows.sort(key=lambda row: _finite(row.get(sort_by)), reverse=True)
    return [cleaned for row in rows[:limit] if (cleaned := _strip({key: row.get(key) for key in fields if key in row}))]


def _supplemental(records: Any, priority: list[str], limit: int) -> list[dict[str, Any]]:
    by_ticker = {str(row.get("ticker", "")).strip().upper(): row for row in records if isinstance(row, dict) and row.get("source_type")!="persisted_supplemental_research" and str(row.get("ticker", "")).strip()} if isinstance(records, list) else {}
    order = list(dict.fromkeys([*(ticker for ticker in priority if ticker in by_ticker), *by_ticker]))
    output = []
    for ticker in order[:limit]:
        row = by_ticker[ticker]
        fund = row.get("fund_data", {}) if isinstance(row.get("fund_data"), dict) else {}
        fundamental_source = row.get("fundamental_metrics", {}) if isinstance(row.get("fundamental_metrics"), dict) else {}
        if not fundamental_source:
            fundamental_source = {"trailing_pe": row.get("trailing_pe"), "market_cap": row.get("market_cap")}
        output.append(_strip({
            "ticker": ticker,
            "fundamentals": _pick(fundamental_source, ["dividend_yield", "dividend_rate", "payout_ratio", "trailing_pe", "forward_pe", "beta", "debt_to_equity", "interest_coverage", "market_cap"]),
            "growth_and_estimates": _pick(row.get("earnings_and_estimates", {}), ["earnings_growth", "revenue_growth", "eps_current_year", "eps_next_year", "next_earnings_date"]),
            "analyst_signal": _pick(row.get("analyst_targets", {}), ["recommendation_key", "target_mean_price", "target_high_price", "target_low_price"]),
            "fund_sector_weights": _records(fund.get("sector_weight_summary", []), ["sector", "weight_pct"], 4, "weight_pct"),
            "data_source": row.get("data_source", "Yahoo Finance"),
        }))
    return output


def _warnings(full: dict[str, Any]) -> list[str]:
    output = [str(item).strip() for item in full.get("data_quality_issues", []) if str(item).strip()] if isinstance(full.get("data_quality_issues"), list) else []
    warning_data = full.get("warnings", {})
    if isinstance(warning_data, dict):
        for key in ("snapshot_validation_errors", "missing_export_fields"):
            if isinstance(warning_data.get(key), list): output.extend(str(item).strip() for item in warning_data[key] if str(item).strip())
    completeness = full.get("data_completeness", {})
    if isinstance(completeness, dict):
        for key, label in (("direct_sector_classification_coverage_pct", "Direct sector classification"), ("fund_lookthrough_coverage_pct", "Fund look-through"), ("overall_resolved_exposure_coverage_pct", "Overall resolved exposure")):
            value = _finite(completeness.get(key))
            if value < 90: output.append(f"{label} coverage is low ({value:.1f}%).")
    unresolved = full.get("unresolved_exposure", {})
    if isinstance(unresolved, dict) and _finite(unresolved.get("unresolved_fund_exposure")) > 0:
        output.append(f"Unresolved fund look-through exposure remains in portfolio totals ({money(_finite(unresolved.get('unresolved_fund_exposure')))}).")
    return list(dict.fromkeys(output))


def build_portfolio_history_summary(history: Any) -> dict[str, Any]:
    if not isinstance(history, list):
        return {}
    points = []
    for row in history:
        if not isinstance(row, dict):
            continue
        date = pd.to_datetime(row.get("history_date"), errors="coerce")
        value = pd.to_numeric(row.get("portfolio_value"), errors="coerce")
        if not pd.isna(date) and not pd.isna(value):
            points.append((date.normalize(), float(value)))
    if not points:
        return {}
    points.sort(key=lambda item: item[0])
    earliest_date, earliest_value = points[0]
    latest_date, latest_value = points[-1]

    def baseline(months: int, minimum_days: int) -> dict[str, Any]:
        if (latest_date - earliest_date).days < minimum_days:
            return {}
        target = latest_date - pd.DateOffset(months=months)
        date, value = min(points, key=lambda item: (abs((item[0] - target).days), item[0]))
        if abs((date - target).days) > 35:
            return {}
        return {"date": date.date().isoformat(), "value": round(value, 2), "nominal_change_pct": round((latest_value / value - 1) * 100, 2) if value else None}

    result = {
        "latest_date": latest_date.date().isoformat(), "latest_value": round(latest_value, 2),
        "earliest_date": earliest_date.date().isoformat(), "earliest_value": round(earliest_value, 2),
        "point_count": len(points),
        "interpretation": "Nominal account-value change includes contributions/withdrawals and is not investment return.",
    }
    if value := baseline(12, 330):
        result["one_year_baseline"] = value
    if value := baseline(3, 75):
        result["three_month_baseline"] = value
    return result


def build_seasonality_summary(seasonality: Any) -> dict[str, Any]:
    if not isinstance(seasonality, dict) or not seasonality.get("chart_available") or not isinstance(seasonality.get("monthly_income"), dict):
        return {}
    monthly = {str(month): _finite(value) for month, value in seasonality["monthly_income"].items()}
    if not monthly:
        return {}
    high, low = max(monthly.values()), min(monthly.values())
    return {"highest_income_months": [m for m, v in monthly.items() if v == high], "lowest_income_months": [m for m, v in monthly.items() if v == low], "highest_month_income": round(high, 2), "lowest_month_income": round(low, 2), "timing_coverage_pct": round(_finite(seasonality.get("coverage_pct")) * 100, 2), "uncovered_annual_income": round(_finite(seasonality.get("uncovered_annual_income")), 2)}


def _production_shape(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize the Phase 1F canonical export to the production AI-export shape."""
    if "portfolio_snapshot" in payload:
        return payload
    totals, contributions = payload.get("totals", {}), payload.get("contributions", {})
    health, exposure = payload.get("health_score", {}), payload.get("exposure", {})
    income = payload.get("income", {}) if isinstance(payload.get("income"), dict) else {}
    concentration = payload.get("concentration", {})
    employer_rows = contributions.get("employer_stock_context", []) if isinstance(contributions, dict) else []
    employer = employer_rows[0] if employer_rows else {}
    annual_regular = _finite(contributions.get("regular_annual"))
    annual_espp = _finite(contributions.get("espp_annual"))
    external = payload.get("external_context", {}) if isinstance(payload.get("external_context"), dict) else {}
    history = payload.get("historical", {}) if isinstance(payload.get("historical"), dict) else {}
    canonical_quality = income.get("quality")
    quality_rows = canonical_quality if isinstance(canonical_quality, list) else []
    quality_summary = canonical_quality if isinstance(canonical_quality, dict) else health.get("income_quality", {})
    quality_by_ticker = {
        str(row.get("ticker", "")).strip().upper(): row
        for row in quality_rows
        if isinstance(row, dict) and str(row.get("ticker", "")).strip()
    }
    calculated_metrics = []
    for holding in payload.get("holdings", []):
        if not isinstance(holding, dict):
            continue
        quality = quality_by_ticker.get(str(holding.get("ticker", "")).strip().upper(), {})
        calculated_metrics.append({**holding, **_pick(quality, ["income_quality_classification", "option_income", "income_type", "notes"])})
    largest_income_weight = concentration.get("largest_income_weight_pct")
    if largest_income_weight is None:
        largest_income_weight = concentration.get("largest_income_weight")
    employer_capital_concentration = employer.get("capital_concentration_pct")
    if employer_capital_concentration is None:
        employer_capital_concentration = employer.get("portfolio_weight_pct")
    return {
        "portfolio_snapshot": {**totals, "top_holding": totals.get("largest_holding"), "top_holding_weight_pct": totals.get("largest_holding_weight_pct"), **(payload.get("projections", {}) or {})},
        "transaction_summary": payload.get("transaction_summary", {}),
        "calculated_metrics": calculated_metrics,
        "asset_allocation": (payload.get("allocation", {}) or {}).get("asset_type", []),
        "economic_exposure_allocation": (payload.get("allocation", {}) or {}).get("economic_exposure", []),
        "direct_sector_exposure": exposure.get("direct_sector_exposure", []),
        "look_through_sector_exposure": exposure.get("look_through_exposure", []),
        "unresolved_fund_look_through_exposure": exposure.get("unresolved_fund_exposure", []),
        "combined_sector_exposure": exposure.get("combined_sector_exposure", {}),
        "fund_look_through_status": [{k: row.get(k) for k in ("ticker", "fund_type", "status", "last_successful_refresh_at")} for row in exposure.get("fund_status", []) if isinstance(row, dict)],
        "data_completeness": exposure.get("data_completeness", payload.get("data_completeness", {})),
        "unresolved_exposure": {"unresolved_fund_exposure": sum(_finite(row.get("market_value", row.get("Market_Value"))) for row in exposure.get("unresolved_fund_exposure", []) if isinstance(row, dict))},
        "income_allocation_by_holding": [{"ticker": row.get("ticker"), "annual_income": row.get("annual_income"), "market_value": row.get("market_value")} for row in payload.get("holdings", []) if isinstance(row, dict)],
        "income_quality": quality_summary,
        "portfolio_health": {**health, "health_score_breakdown": health.get("subscores", health.get("health_score_breakdown", {})), "context_summary": {"score": health.get("health_score", health.get("overall_score", 0)), "score_label": "Tracker-generated score", "strongest_areas": health.get("strongest_areas", []), "weakest_areas": health.get("weakest_areas", []), "primary_alert": health.get("primary_alert", "")}},
        "concentration_context": {"largest_holding_by_value": concentration.get("largest_holding", totals.get("largest_holding")), "largest_holding_value_weight_pct": concentration.get("largest_holding_weight", totals.get("largest_holding_weight_pct")), "largest_income_contributor": concentration.get("largest_income_contributor"), "largest_income_weight_pct": largest_income_weight, "guidance": "Capital concentration and income concentration should be evaluated separately."},
        "contribution_context": {"summary": {"total_regular_biweekly_contribution": contributions.get("regular_biweekly"), "total_espp_biweekly_contributions": contributions.get("espp_biweekly"), "estimated_annual_regular_contributions": annual_regular, "estimated_annual_espp_contributions": annual_espp, "estimated_combined_annual_contributions": contributions.get("combined_recurring_annual"), "special_contribution": contributions.get("special_contribution"), "hd_espp_purchase_frequency": (contributions.get("espp_context", {}) or {}).get("purchase_frequency"), "hd_espp_discount_pct": (contributions.get("espp_context", {}) or {}).get("discount_pct")}, "employer_stock_concentration_context": {"primary_employer_ticker": employer.get("ticker", "HD" if employer_rows else ""), "primary_employer_capital_concentration_pct": employer_capital_concentration, "is_concentration_alert": bool(employer_rows)}, "current_regular_allocation": _current_allocation(payload), "employer_espp": _employer_espp_context(payload)},
        "supplemental_yahoo_financial_data": payload.get("supplemental_investment_intelligence", external.get("supplemental_investment_intelligence", [])),
        "historical_context": payload.get("historical_security_context", external.get("historical_security_context", [])),
        "portfolio_history_summary": build_portfolio_history_summary(history.get("records", [])),
        "dividend_seasonality_summary": build_seasonality_summary(payload.get("dividend_seasonality", external.get("dividend_seasonality", {}))),
        "investor_profile": payload.get("investor_profile", external.get("investor_profile", {})),
        "recommendation_constraints": payload.get("recommendation_constraints", external.get("recommendation_constraints", {})),
        "recommendation_context": payload.get("recommendation_context", {}),
        "data_quality_issues": payload.get("data_quality_issues", []),
        "hd_historical_context": payload.get("hd_historical_context", {}),
    }


def compact_ai_context(payload: dict[str, Any], analysis_type: str, custom_question: str, portfolio_history_summary: dict[str, Any] | None = None, dividend_seasonality_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    """Select bounded, analysis-relevant context from the prepared portfolio.

    Compaction limits sensitive/current data sent to the provider and keeps
    requests predictable. It performs no external call; rendering controls or
    changing a model therefore cannot consume AI credits.
    """
    full = _production_shape(payload)
    selected = analysis_type if analysis_type in AI_ANALYSIS_TYPES else AI_ANALYSIS_TYPES[0]
    question = str(custom_question or "").lower()
    limits = {"holdings": 18, "income": 10, "exposure": 8, "history": 6, "supplemental": 6}
    profiles = {
        "Comprehensive Portfolio Review": (24, 14, 12, 8, 8), "Income and Dividend Analysis": (16, 16, 5, 6, 8),
        "Diversification and Concentration": (18, 8, 14, 4, 5), "Risk Analysis": (18, 10, 12, 6, 6),
        "Contribution Allocation Review": (14, 10, 6, 4, 4), "Long-Term Outlook": (16, 10, 8, 8, 6),
    }
    if selected in profiles:
        limits = dict(zip(limits, profiles[selected]))
    if selected == "Custom Question":
        if any(word in question for word in ("income", "dividend", "yield", "payout")): limits["income"], limits["supplemental"] = 16, 8
        if any(word in question for word in ("divers", "sector", "allocation", "concentration", "weight")): limits["exposure"] = 14
        if any(word in question for word in ("risk", "drawdown", "volatility")): limits["history"] = 8
        if any(word in question for word in ("contribution", "espp", "biweekly", "outlook", "projection")): limits["holdings"] = 20
    snapshot = full.get("portfolio_snapshot", {}); health = full.get("portfolio_health", {}); context = health.get("context_summary", {}) if isinstance(health, dict) else {}
    contribution = full.get("contribution_context", {}); source_summary = contribution.get("summary", {}) if isinstance(contribution, dict) else {}
    holding_fields = ["ticker", "shares", "current_price", "market_value", "portfolio_weight_pct", "cost_basis", "unrealized_gain", "annual_income", "portfolio_yield_pct", "dividend_yield_pct", "income_quality_classification", "option_income", "income_type", "regular_biweekly_contribution", "espp_biweekly_contribution", "special_contribution", "total_contribution", "sector", "asset_type", "employer_stock", "espp_enabled", "espp_acquired_shares"]
    # Every supplied holding is critical, including small positions. The final
    # request guard refuses oversized critical context rather than omitting it.
    source_holdings=full.get("calculated_metrics", [])
    holding_count=len(source_holdings) if isinstance(source_holdings,list) else 0
    holdings = _records(source_holdings, holding_fields, holding_count, "market_value")
    supplemental = _supplemental(full.get("supplemental_yahoo_financial_data", []), [str(row.get("ticker", "")).strip().upper() for row in holdings], limits["supplemental"])
    history_summary = portfolio_history_summary if portfolio_history_summary is not None else full.get("portfolio_history_summary", {})
    seasonality = dividend_seasonality_summary if dividend_seasonality_summary is not None else full.get("dividend_seasonality_summary", {})
    result = {
        "portfolio_snapshot": _pick(snapshot, ["portfolio_value", "cost_basis", "unrealized_gain", "annual_income", "weighted_yield_pct", "holdings_count", "top_holding", "top_holding_weight_pct", "projection_contribution_note", "projected_10y_value", "projected_20y_value"]),
        "investor_profile": _profile_context(full.get("investor_profile", {})),
        "calculated_metrics": holdings,
        "income_allocation_by_holding": _records(full.get("income_allocation_by_holding", []), ["ticker", "annual_income", "market_value", "income_allocation_pct"], limits["income"], "annual_income"),
        "asset_allocation": _records(full.get("asset_allocation", []), ["asset_type", "market_value", "annual_income", "portfolio_weight_pct"], limits["exposure"], "market_value"),
        "direct_sector_exposure": _records(full.get("direct_sector_exposure", []), ["sector", "market_value", "annual_income", "portfolio_weight_pct"], limits["exposure"], "market_value"),
        "look_through_sector_exposure": _records(full.get("look_through_sector_exposure", []), ["sector", "source_holdings", "market_value", "portfolio_weight_pct"], max(4, limits["exposure"] // 2), "market_value"),
        "combined_sector_exposure": {"records": _records((full.get("combined_sector_exposure") or {}).get("records", []), ["sector", "direct_exposure", "fund_lookthrough_exposure", "combined_market_value", "combined_portfolio_pct"], limits["exposure"], "combined_market_value"),
                                     "unresolved": _pick((full.get("combined_sector_exposure") or {}).get("unresolved", {}), ["direct_unclassified", "fund_unresolved", "total", "portfolio_pct"])},
        "fund_look_through_status": _records(full.get("fund_look_through_status", []), ["ticker", "fund_type", "status", "last_successful_refresh_at"], max(4, limits["exposure"] // 2)),
        "concentration_context": _pick(full.get("concentration_context", {}), ["largest_holding_by_value", "largest_holding_value_weight_pct", "largest_holding_income_weight_pct", "largest_income_contributor", "largest_income_weight_pct", "guidance"]),
        "portfolio_health": {"health_score_breakdown": _pick(health.get("health_score_breakdown", {}), ["diversification", "concentration", "income_stability", "dividend_growth_potential", "total_return_potential", "risk", "data_quality"]), "context_summary": _pick(context, ["score", "score_label", "strongest_areas", "weakest_areas", "primary_alert"])},
        "tracker_health_score_metadata": _pick(full.get("tracker_health_score_metadata", {}), ["income_stability_explanation", "data_quality_explanation", "risk_explanation"]),
        "income_quality_summary": _pick(full.get("income_quality", {}), ["income_quality_score", "distribution_stability_score", "yield_sustainability_score", "payout_risk_score", "alerts"]) if selected in {"Comprehensive Portfolio Review", "Income and Dividend Analysis"} else {},
        "contribution_context": {"summary": {"total_regular_biweekly_contribution": source_summary.get("total_regular_biweekly_contribution"), "total_espp_biweekly_contributions": source_summary.get("total_espp_biweekly_contributions"), "annual_regular_contributions": source_summary.get("estimated_annual_regular_contributions"), "annual_espp_contributions": source_summary.get("estimated_annual_espp_contributions"), "estimated_combined_annual_contributions": source_summary.get("estimated_combined_annual_contributions"), "special_contribution": source_summary.get("special_contribution"), "hd_espp_purchase_frequency": source_summary.get("hd_espp_purchase_frequency"), "hd_espp_discount_pct": source_summary.get("hd_espp_discount_pct")}, "employer_stock_concentration_context": _pick(contribution.get("employer_stock_concentration_context", {}), ["primary_employer_ticker", "primary_employer_capital_concentration_pct", "primary_employer_income_concentration_pct", "is_concentration_alert"]),
                                 "current_regular_allocation": _records(contribution.get("current_regular_allocation", []) if isinstance(contribution, dict) else [], ["ticker", "current_biweekly", "in_regular_stream"], 100),
                                 "current_strategy_baseline": __import__("strategy_lab_report").current_strategy_baseline(payload if isinstance(payload, dict) else {}),
                                 "employer_espp": _pick(contribution.get("employer_espp", {}) if isinstance(contribution, dict) else {}, ["employer_ticker", "espp_status", "espp_contribution_biweekly", "espp_contribution_annual", "espp_discount_pct", "purchase_frequency_months", "current_employer_shares", "current_employer_concentration_pct", "future_employer_exposure", "employer_dividend_yield_pct", "employer_annual_dividend_per_share", "employer_dividend_evidence"])},
        "hd_historical_context": compact_hd_historical_context(full.get("hd_historical_context", {})),
        "data_completeness": _pick(full.get("data_completeness", {}), ["direct_sector_classification_coverage_pct", "fund_lookthrough_coverage_pct", "overall_resolved_exposure_coverage_pct"]),
        "unresolved_exposure": _pick(full.get("unresolved_exposure", {}), ["unresolved_fund_exposure", "resolved_lookthrough_value", "fund_total_value"]),
        "supplemental_yahoo_financial_data": supplemental,
        "historical_context": _records(full.get("historical_context", []), ["ticker", "return_pct", "drawdown", "volatility", "52w_high", "52w_low"], limits["history"]),
        "portfolio_history_summary": history_summary if selected in {"Comprehensive Portfolio Review", "Long-Term Outlook"} or selected == "Custom Question" and any(word in question for word in ("history", "historical", "outlook", "growth")) else {},
        "dividend_seasonality_summary": seasonality if selected in {"Comprehensive Portfolio Review", "Income and Dividend Analysis"} else {},
        "recommendation_context": _pick(full.get("recommendation_context", {}), ["decision_objective"]),
        "recommendation_constraints": full.get("recommendation_constraints", {}),
        "warnings": {"important": _warnings(full)[:8]},
    }
    alerts = result["income_quality_summary"].get("alerts") if isinstance(result["income_quality_summary"], dict) else None
    if isinstance(alerts, list): result["income_quality_summary"]["alerts"] = alerts[:3]
    summary = result["contribution_context"]["summary"]; employer = result["contribution_context"]["employer_stock_concentration_context"]
    annual_total, annual_regular, annual_espp = _finite(summary.get("estimated_combined_annual_contributions")), _finite(summary.get("annual_regular_contributions")), _finite(summary.get("annual_espp_contributions"))
    if annual_total > 0:
        summary["employer_stock_contribution_pct"] = round(annual_espp / annual_total * 100, 2); summary["non_employer_contribution_pct"] = round(100 - annual_espp / annual_total * 100, 2)
        raw_discount = summary.get("hd_espp_discount_pct")
        discount = _finite(raw_discount, float("nan")); discount = discount * 100 if math.isfinite(discount) and 0 <= discount <= 1 else discount
        current = _finite(employer.get("primary_employer_capital_concentration_pct"), float("nan"))
        if math.isfinite(discount) and 0 <= discount < 100 and math.isfinite(current) and 0 <= current <= 100:
            espp_value = annual_espp / (1 - discount / 100); new_total = annual_regular + espp_value
            weight = espp_value / new_total * 100 if new_total else current
            summary["concentration_direction"] = "increase employer-stock concentration" if weight > current else "dilute employer-stock concentration" if weight < current else "neutral"
        else: summary["concentration_direction"] = "indeterminate"
    else: summary["concentration_direction"] = "indeterminate"
    from portfolio_ai_enrichment import enrichment_for,fit_enrichment,sanitize_context
    enrichment=enrichment_for(payload)
    for key in ('asset_allocation','direct_sector_exposure','look_through_sector_exposure','historical_context','income_allocation_by_holding','supplemental_yahoo_financial_data'):
        supplied=full.get(key,[]);kept=result.get(key,[])
        if isinstance(supplied,list) and isinstance(kept,list) and len(supplied)>len(kept):
            enrichment['metadata']['omitted'].append(dict(section=key,reason='Legacy display summary bounded; additional available detail retained in enrichment where supported',records=len(supplied)-len(kept)))
    enrichment['metadata']['holdings_supplied']=holding_count
    enrichment['metadata']['holdings_included']=len(holdings)
    result['context_enrichment']=fit_enrichment(enrichment)
    # The report helper retains a full custody record. AI requests need only
    # the reconciled quantities/status, never its statement/event attachments.
    if isinstance(result.get('hd_historical_context'),dict):
        custody=result['hd_historical_context'].get('current_custody')
        if isinstance(custody,dict):
            result['hd_historical_context']['current_custody']=_pick(custody,['merrill_shares','equate_shares','combined_beneficial_shares','reconciliation_complete','as_of_date'])
    return sanitize_context(_strip(result))


def build_ai_request(payload: dict[str, Any], analysis_type: str, custom_question: str, *, enhanced_bundle=None) -> tuple[dict[str, Any], dict[str, Any]]:
    compact = compact_ai_context(payload, analysis_type, custom_question)
    if enhanced_bundle is not None:
        compact['enhanced_context']=enhanced_bundle['request_data']
    before = json.dumps(payload, default=str, separators=(",", ":"), allow_nan=False)
    after = json.dumps(compact, default=str, separators=(",", ":"), allow_nan=False)
    diagnostics = {"before_chars": len(before), "before_tokens": math.ceil(len(before) / 4), "after_chars": len(after), "after_tokens": math.ceil(len(after) / 4), "reduction_pct": round((len(before) - len(after)) / len(before) * 100, 1) if before else 0.0}
    from portfolio_ai_enrichment import redact_text
    metadata=compact.get('context_enrichment',{}).get('metadata',{})
    diagnostics['included_sections']=metadata.get('included_sections',[])
    diagnostics['excluded_sections']=[{k:v for k,v in row.items() if k in ('section','reason','records')} for row in metadata.get('omitted',[])]
    diagnostics['holdings_supplied']=metadata.get('holdings_supplied',0)
    diagnostics['holdings_included']=metadata.get('holdings_included',0)
    messages = build_ai_analysis_messages(compact, analysis_type, redact_text(custom_question))
    diagnostics['system_prompt_chars']=len(messages[0]['content'])
    if enhanced_bundle is not None:
        diagnostics['after_chars']=len(messages[1]['content'])
        diagnostics['after_tokens']=math.ceil(diagnostics['after_chars']/4)
        diagnostics['estimated_output_chars']=15000+850*len(enhanced_bundle['inventory'])
        diagnostics['enhanced_holding_count']=len(enhanced_bundle['inventory'])
        diagnostics['enhanced_omissions']=[{k:v for k,v in row.items() if k!='scenario'} for row in enhanced_bundle['request_data']['omissions']]
    return {"model_prompt": messages_to_prompt(messages), "context": compact}, diagnostics


@dataclass
class AIAnalysisState:
    """Per-page request/result state, separate from comprehensive export state."""
    busy: bool = False
    last_attempt_at: str = ""
    last_stage: str = ""
    result_markdown: str = ""
    response_diagnostic: dict[str, Any] = field(default_factory=dict)
    result_model: str = ""
    result_type: str = ""
    generated_at: str = ""
    context_diagnostics: dict[str, Any] = field(default_factory=dict)
    error_message: str = ""
    error_detail: str = ""
    integrated_result: dict[str, Any] = field(default_factory=dict)

    def clear(self) -> None:
        self.__dict__.update(AIAnalysisState().__dict__)


_USAGE_KEYS=('actual_input_tokens','actual_output_tokens','actual_total_tokens','reasoning_tokens','provider_finish_reason','provider_request_id')
def _transport_usage(diag):
    return {k:diag[k] for k in _USAGE_KEYS if isinstance(diag,dict) and diag.get(k) is not None}


def _capacity_report(diagnostics, prompt, config):
    """Measure request capacity by component (characters; tokens are estimates, never credit claims)."""
    schema=diagnostics.get('schema_chars',0)
    counted=len(prompt)+schema
    components={k:diagnostics[k] for k in ('system_prompt_chars','analysis_contract_chars','analysis_evidence_chars','enhanced_contract_chars','type_definition_chars','allocation_rules_chars','section_requirement_chars','completion_checklist_chars','response_template_chars','schema_chars','validation_after_chars') if diagnostics.get(k)}
    components['portfolio_context_and_other_chars']=max(0,counted-sum(components.values()))
    return dict(provider_counted_chars=counted,request_limit_chars=config.request_limit_chars,remaining_chars=config.request_limit_chars-counted,
        prompt_chars=len(prompt),prompt_utf8_bytes=len(prompt.encode('utf-8')),schema_chars=schema,estimated_request_tokens=math.ceil(counted/4),
        components=components,largest_components=sorted(components.items(),key=lambda kv:-kv[1])[:3])


def _oversize_message(report, config):
    top=', '.join('%s=%d'%kv for kv in report['largest_components'])
    return "Prepared context exceeds the %s request limit of %d characters (%d prepared, %d over); no request sent, nothing dropped or split. Largest components: %s."%(config.transport,report['request_limit_chars'],report['provider_counted_chars'],-report['remaining_chars'],top)


def _safe_error(exc: Exception) -> tuple[str, str]:
    from ai_model_config import AIConfigurationError
    from onemin_ai_client import OneMinAIPreflightError
    mappings = ((AIConfigurationError, "The configured AI model or transport is not supported. Nothing was sent."), (OneMinAIPreflightError, "The request was rejected locally before sending (size or sanitization limit). Nothing was sent."), (OneMinAIConfigError, "Set ONEMIN_AI_API_KEY in your local environment to run AI Analysis."), (OneMinAIAuthenticationError, "1min.AI rejected the API key. Check ONEMIN_AI_API_KEY and try again."), (OneMinAIInsufficientCreditsError, "1min.AI reports insufficient credits."), (OneMinAIRateLimitError, "1min.AI rate limited the request. Try again later."), (OneMinAIUnsupportedModelError, "The selected 1min.AI model is not supported. Choose another model."), (OneMinAITimeoutError, "The 1min.AI request timed out. Try again or reduce the analysis context."), (OneMinAIConnectionError, "Could not reach 1min.AI. Check your connection or base URL."), (OneMinAIResponseError, "1min.AI returned an invalid or empty response."), (OneMinAIError, "1min.AI provider failure."))
    from portfolio_ai_segments import SegmentedExecutionError, AuthorizationStop
    if isinstance(exc, AuthorizationStop): return 'Controlled stop (not a failure): segment(s) %s validated and checkpointed; segment %s is not authorized, so execution ended here. Nothing was published.' % (', '.join(exc.completed) or 'none', exc.next_segment), 'authorization_stop'
    if isinstance(exc, SegmentedExecutionError): return str(exc), 'Failure category: %s; failed segment: %s.' % (exc.category, exc.segment)
    for error_type, message in mappings:
        if isinstance(exc, error_type): return message, str(exc)
    return "Unexpected error while running AI Analysis.", "No additional provider diagnostics were available."


def run_ai_analysis(payload: dict[str, Any], analysis_type: str, model: str, custom_question: str, *, state: AIAnalysisState | None = None, client_factory: Callable[..., OneMinAIClient] = OneMinAIClient, snapshot: Any = None, validation: dict | None = None, research: dict | None = None, enhanced: bool = False, previous_assessment: dict | None = None, progress=None, config=None, before_request=None, reuse_checkpoints: bool = False, admission_ledger=None, checkpoint_store=None, authorized_segments=None) -> AIAnalysisState:
    """Run one explicitly requested analysis with duplicate-click protection."""
    state = state or AIAnalysisState()
    if state.busy: return state
    # Process-wide admission protects all browser sessions and the fallback UI.
    # Never retry an ambiguous outcome; another explicit click is required.
    if not _REQUEST_LOCK.acquire(blocking=False):
        state.error_message = "AI Analysis is already running in another session."
        log_event(_LOGGER, "ai_duplicate_prevented", "Duplicate AI request prevented")
        return state
    state.busy = True; state.last_attempt_at = datetime.now().isoformat(timespec="seconds"); state.last_stage = "preparing"; state.error_message = ""; state.error_detail = ""; state.response_diagnostic = {}
    try:
        from ai_model_config import resolve_config, TRANSPORT_OPENAI, AIConfigurationError
        from onemin_ai_client import OneMinAIPreflightError
        response_format_payload=None
        # Explicit, validated configuration. An unsupported model/transport/option stops here, before anything is built or sent.
        config = config or resolve_config(model)
        segmented = config.execution_strategy == 'segmented_sequential'
        from portfolio_ai_acceptance import controlled_plan, AcceptancePlanError
        try: acceptance = controlled_plan(authorized=authorized_segments)
        except AcceptancePlanError as exc: raise AIConfigurationError(str(exc)) from exc
        if acceptance.active and not segmented: raise AIConfigurationError('Controlled segment authorization requires the segmented_sequential strategy.')
        if segmented and not (enhanced and snapshot is not None): raise OneMinAIResponseError('The segmented strategy applies only to the comprehensive enhanced assessment.')
        # Segmented runs enforce the transport limit per request inside the executor; the single-request equivalent is only measured.
        request_limit = 10**9 if segmented else config.request_limit_chars
        if config.strict_schema and not enhanced: raise OneMinAIResponseError('Strict structured output is available only for the enhanced assessment.')
        if enhanced and snapshot is None:
            from portfolio_snapshot import capture_snapshot
            from portfolio_validation import validate_financials
            if 'holdings' not in payload or 'totals' not in payload: raise OneMinAIResponseError('Enhanced analysis requires a canonical financial snapshot.')
            snapshot=capture_snapshot(payload['holdings'],payload,{'analysis_type':analysis_type,'model':model,'instructions':custom_question})
            validation=validate_financials(snapshot.inputs,snapshot.payload)
        enhanced_bundle=None
        request, diagnostics = build_ai_request(payload, analysis_type, custom_question); state.context_diagnostics = diagnostics
        initial_prompt=request["model_prompt"]
        if snapshot is not None:
            from portfolio_ai_response import response_template, ANALYSIS_INSTRUCTIONS
            from portfolio_analysis_evidence import evidence_registry
            registry=evidence_registry(snapshot.payload)
            if snapshot.payload.get('research_adjustments'):
                from portfolio_analysis_evidence import AnalysisEvidence
                adjusted=snapshot.payload['research_adjustments']
                compact={k:adjusted[k] for k in ('changes','health_overall','health_components','limitations')}
                compact['decisions']=[]
                for decision in adjusted['decisions']:
                    record=dict(decision);event=record.get('dividend_event')
                    if event:
                        # Full history/payment documents stay local. Every security
                        # discrepancy survives as a compact calculated status summary.
                        record['dividend_event']={k:event[k] for k in ('status','recurring_annual','selected_evidence_ids','status_effective_date','event_type','verification_status','explanation','limitations','income_change')}
                        record['dividend_event'].update(pending_payment_count=len(event['pending_payments']),historical_paid_count=len(event['historical_paid']),payment_conflicts=event['payment_conflicts'])
                    compact['decisions'].append(record)
                registry['research:calculation']=AnalysisEvidence('research:calculation',None,'Validated local effective financial snapshot',data=compact,quantitative=False)
            from portfolio_insights_evidence import add_insights_evidence, INSIGHTS_INSTRUCTIONS
            add_insights_evidence(registry,validation,snapshot)
            from portfolio_health_evidence import add_health_evidence, HEALTH_INSTRUCTIONS
            add_health_evidence(registry,validation,snapshot)
            # Phase 5A evidence cannot authorize numerical/classification/return
            # overrides in the Phase 1–4 contracts. Phase 5B remains separate.
            # Hold one current eligibility timestamp throughout this assessment.
            from research_evidence import utc_now
            research_evaluation_time=utc_now()
            if research and research.get('application_managed_retrieval'):
                from financial_research import compact_research
                from portfolio_analysis_evidence import AnalysisEvidence
                registry['research:collection']=AnalysisEvidence('research:collection',None,
                    'Public evidence accompanying Python-validated effective calculations' if snapshot.payload.get('research_adjustments') else 'Application-managed public evidence; Phase 5A only',data=compact_research(research,now=research_evaluation_time),quantitative=False)
            disclosure='Provider web search is disabled. Use only supplied public evidence; Phase 5A does not authorize corrections or new score assumptions.' if research and research.get('application_managed_retrieval') else 'No live research was performed.'
            if snapshot.payload.get('research_adjustments'):
                disclosure='Provider web search is disabled. Python has already validated source resolution and effective financial inputs. Interpret the effective snapshot; never supply new financial values, overrides or score formulas.'
            if enhanced:
                from portfolio_enhanced_ai import build_bundle, CONTRACT_INSTRUCTIONS
                enhanced_bundle=build_bundle(snapshot.payload,snapshot.snapshot_id,registry,previous=previous_assessment,enrichment=request['context'].get('context_enrichment'),source_inputs=snapshot.inputs)
                request, diagnostics=build_ai_request(payload,analysis_type,custom_question,enhanced_bundle=enhanced_bundle)
                state.context_diagnostics=diagnostics
                initial_prompt=request['model_prompt']
                if diagnostics['estimated_output_chars']>200_000:
                    raise OneMinAIResponseError('Estimated complete holding coverage exceeds the local response budget; no request sent.')
            envelope="\nReturn ONLY JSON matching this template. No executable content or generated sources. "+disclosure+" Preserve deterministic failures.\n"
            if enhanced:
                # Instructions and evidence precede the type-only schema; a compact
                # checklist closes the prompt (nearest the generated output).
                schema_json=json.dumps(response_template(snapshot.snapshot_id,enhanced=True,schema_bundle=enhanced_bundle),separators=(',',':')) if not config.strict_schema else ''
            else:
                request["model_prompt"] += envelope + json.dumps(response_template(snapshot.snapshot_id,enhanced=enhanced))
            from portfolio_validation import compact_validation_report
            review_findings=[f for f in validation["findings"] if f["status"] != "PASS"]
            previous_review={"summary":validation["summary"],"findings":review_findings[:150],
                "omitted_findings":max(0,len(review_findings)-150)}
            compact_review=json.dumps(compact_validation_report(validation),allow_nan=False,separators=(',',':'))
            diagnostics['validation_before_chars']=len(json.dumps(previous_review,allow_nan=False))
            diagnostics['validation_after_chars']=len(compact_review)
            diagnostics['response_template_chars']=(0 if config.strict_schema else len(schema_json)) if enhanced else len(json.dumps(response_template(snapshot.snapshot_id,enhanced=enhanced)))
            request["model_prompt"] += "\nLocal validation findings:\n" + compact_review
            # IDs are minted from captured sources; models may reference them,
            # never create authoritative sources or access records through IDs.
            manifest={key:dict(ticker=value.ticker,source=value.source,source_timestamp=value.source_timestamp,
                               data=value.data,quantitative=value.quantitative) for key,value in registry.items()}
            evidence_json=json.dumps(manifest,allow_nan=False,separators=(',',':'))
            analysis_instructions=ANALYSIS_INSTRUCTIONS
            if enhanced: analysis_instructions=analysis_instructions.replace('Populate the five portfolio_analysis sections using supplied evidence only. ','Leave portfolio_analysis values empty in the enhanced response; use supplied evidence only. ')
            request['model_prompt']+='\nAnalysis contract: '+analysis_instructions+'\nCaptured evidence manifest: '+evidence_json
            diagnostics['analysis_contract_chars']=len(analysis_instructions)
            request['model_prompt']+='\nInsights contract: '+INSIGHTS_INSTRUCTIONS
            request['model_prompt']+='\nHealth contract: '+HEALTH_INSTRUCTIONS
            if enhanced:
                from portfolio_enhanced_ai import type_definitions, allocation_rules, completion_checklist
                rules=allocation_rules(enhanced_bundle)
                if config.strict_schema:
                    # Structure, enumerations and tickers are carried by the strict JSON Schema sent as response_format.
                    from portfolio_enhanced_ai import section_requirement_lines
                    from portfolio_enhanced_schema import response_format as _response_format, serialized as _serialized
                    response_format_payload=_response_format(enhanced_bundle,snapshot.snapshot_id)
                    schema_text=_serialized(response_format_payload)
                    from portfolio_ai_enrichment import redact_text as _redact
                    if _redact(schema_text)!=schema_text:
                        raise OneMinAIPreflightError('Outbound sanitization would alter the response schema; no request sent.',{'component':'schema'})
                    checklist=completion_checklist(enhanced_bundle,compact=True)
                    requirements=section_requirement_lines(enhanced_bundle)
                    request['model_prompt']+='\nEnhanced interpretation contract: '+CONTRACT_INSTRUCTIONS+'\nPer-section requirements:\n'+requirements+'\n'+rules+'\nReturn ONLY JSON conforming to the response format supplied with this request. '+disclosure+' Preserve deterministic failures.\nSnapshot id (use exactly): '+snapshot.snapshot_id+'\n'+checklist
                    diagnostics.update(type_definition_chars=0,allocation_rules_chars=len(rules),enhanced_contract_chars=len(CONTRACT_INSTRUCTIONS),completion_checklist_chars=len(checklist),section_requirement_chars=len(requirements),schema_chars=len(schema_text))
                else:
                    definitions_json=json.dumps(type_definitions(enhanced_bundle),allow_nan=False,separators=(',',':'))
                    request['model_prompt']+='\nEnhanced interpretation contract: '+CONTRACT_INSTRUCTIONS+'\nField type definitions (not output): '+definitions_json+'\n'+rules+envelope+schema_json+'\n'+completion_checklist(enhanced_bundle)
                    diagnostics.update(type_definition_chars=len(definitions_json),allocation_rules_chars=len(rules),enhanced_contract_chars=len(CONTRACT_INSTRUCTIONS),completion_checklist_chars=len(completion_checklist(enhanced_bundle)))
            diagnostics['analysis_evidence_chars']=len(evidence_json)
            diagnostics["request_chars"]=len(request["model_prompt"])
            diagnostics["estimated_request_tokens"]=math.ceil(diagnostics["request_chars"]/4)
            budget_chars=request_limit-diagnostics.get('schema_chars',0)
            if diagnostics["request_chars"] > budget_chars:
                from portfolio_ai_enrichment import fit_enrichment,redact_text
                supplement=request['context'].get('context_enrichment')
                if supplement:
                    original_size=len(json.dumps(supplement,separators=(',',':')))
                    budget=max(0,original_size-(diagnostics['request_chars']-budget_chars)-1024)
                    request['context']['context_enrichment']=fit_enrichment(supplement,budget)
                    suffix=request['model_prompt'][len(initial_prompt):]
                    request['model_prompt']=messages_to_prompt(build_ai_analysis_messages(request['context'],analysis_type,redact_text(custom_question)))+suffix
                    metadata=request['context']['context_enrichment']['metadata']
                    diagnostics['included_sections']=metadata.get('included_sections',[])
                    diagnostics['excluded_sections']=metadata.get('omitted',[])
                    diagnostics['after_chars']=len(json.dumps(request['context'],separators=(',',':')))
                    diagnostics['after_tokens']=math.ceil(diagnostics['after_chars']/4)
                    diagnostics['reduction_pct']=round((diagnostics['before_chars']-diagnostics['after_chars'])/diagnostics['before_chars']*100,1) if diagnostics['before_chars'] else 0
            diagnostics['request_chars']=len(request['model_prompt'])
            if len(request['model_prompt']) > budget_chars:
                report=_capacity_report(diagnostics,request['model_prompt'],config);diagnostics.update(report)
                raise OneMinAIPreflightError(_oversize_message(report,config),report)
        # Measure the complete assembled provider prompt, including instructions,
        # template and local evidence. Tokens are estimates, never credit claims.
        from portfolio_ai_enrichment import redact_text
        request['model_prompt']=redact_text(request['model_prompt'])
        diagnostics['request_chars']=len(request['model_prompt'])
        diagnostics['estimated_request_tokens']=math.ceil(diagnostics['request_chars']/4)
        diagnostics.update(_capacity_report(diagnostics,request['model_prompt'],config))
        if diagnostics['provider_counted_chars']>request_limit:
            raise OneMinAIPreflightError(_oversize_message(diagnostics,config),diagnostics)
        log_event(_LOGGER, "ai_context_prepared", "Compact AI context prepared", **diagnostics)
        timeout = _finite(os.environ.get("ONEMIN_AI_TIMEOUT_SECONDS"), ONEMIN_AI_TIMEOUT_SECONDS)
        if timeout <= 0: timeout = ONEMIN_AI_TIMEOUT_SECONDS
        if config.timeout_seconds: timeout=config.timeout_seconds
        factory_kwargs={}
        if config.transport==TRANSPORT_OPENAI and client_factory is OneMinAIClient:
            from onemin_openai_client import OneMinOpenAIClient
            client_factory=OneMinOpenAIClient
        elif config.result_poll_seconds and client_factory is OneMinAIClient: factory_kwargs['result_poll_seconds']=config.result_poll_seconds
        client = client_factory(api_key=os.environ.get("ONEMIN_AI_API_KEY"), base_url=str(os.environ.get("ONEMIN_AI_BASE_URL", "")).strip().rstrip("/") or ONEMIN_AI_DEFAULT_BASE_URL, timeout_seconds=timeout, connect_timeout_seconds=ONEMIN_AI_DEFAULT_CONNECT_TIMEOUT_SECONDS, **factory_kwargs)
        diagnostics['transport']=config.transport; diagnostics['structured_output']=config.structured_output
        state.last_stage = "requesting"
        log_event(_LOGGER, "ai_provider_request", "One manual provider request started")
        # Count provider attempts separately from public HTTP requests and paid
        # research operations. A count is not a claim about charged credits.
        diagnostics['provider_ai_requests']=1
        import time
        if progress: progress('Waiting for AI response')
        provider_started=time.perf_counter()
        try:
            extras={}
            if segmented:
                from portfolio_ai_segments import execute_segments, aggregate_response
                from portfolio_validation import compact_validation_report as _cvr
                from portfolio_ai_enrichment import redact_text as _rt
                diagnostics['single_request_equivalent_chars']=diagnostics.get('provider_counted_chars')
                outcome=execute_segments(client=client,config=config,model=config.model,snapshot=snapshot,bundle=enhanced_bundle,context=request['context'],analysis_type=analysis_type,
                    custom_question=custom_question,compact_validation=_cvr(validation),manifest=manifest,disclosure=disclosure,
                    prompt_builder=lambda ctx,at,cq: messages_to_prompt(build_ai_analysis_messages(ctx,at,_rt(cq))),redact=_rt,diagnostics=diagnostics,
                    ledger=admission_ledger,checkpoints=checkpoint_store,reuse_checkpoints=reuse_checkpoints,progress=progress,before_request=before_request,authorized_segments=acceptance.authorized)
                response=aggregate_response(outcome,config.model)
                diagnostics['actual_provider_credits']=outcome.summary['credits_reported_total']
                diagnostics['provider_ai_requests']=outcome.summary['provider_requests']
                segmented_outcome=outcome
            else:
              if config.transport==TRANSPORT_OPENAI:
                  if response_format_payload: extras['response_format']=response_format_payload
                  if config.reasoning_effort: extras['reasoning_effort']=config.reasoning_effort
                  if config.max_completion_tokens: extras['max_completion_tokens']=config.max_completion_tokens
              response = client.chat_with_ai(model=config.model, prompt=request["model_prompt"], **extras)
        finally:
            diagnostics['provider_seconds']=round(time.perf_counter()-provider_started,6)
        # Preserve safe transport measurements even when model JSON is rejected.
        state.response_diagnostic = getattr(response, 'response_diagnostic', {}) or {}
        from onemin_ai_client import _usage_diagnostic
        raw_response = getattr(response, 'raw_response', {})
        record = raw_response.get('aiRecord') if isinstance(raw_response, dict) else None
        diagnostics.update(_usage_diagnostic(record if isinstance(record, dict) else {}))
        diagnostics.update(_transport_usage(state.response_diagnostic))
        content = getattr(response, "content", "")
        if isinstance(content, str):
            diagnostics.update(response_characters=len(content),response_bytes=len(content.encode()),estimated_output_tokens=math.ceil(len(content)/4))
        diagnostics['truncation_status']='not_reported'
        from onemin_ai_client import response_truncated
        if response_truncated(getattr(response,'raw_response',{})) or response_truncated(getattr(response,'response_diagnostic',{})):
            diagnostics['truncation_status']='detected'
            raise OneMinAIResponseError('Provider indicated truncated output; previous successful assessment preserved.')
        content = getattr(response, "content", "")
        if not isinstance(content, str) or not content.strip(): raise OneMinAIResponseError("1min.AI returned an empty analysis result.")
        if enhanced and not segmented:
            from portfolio_ai_validation import preserve_provider_response
            diagnostics['response_archive']=preserve_provider_response(content,'ALL')
        if snapshot is not None:
            if progress: progress('Validating combined assessment' if segmented else 'Validating response')
            from portfolio_ai_response import validate_response, render_report
            try:
                structured = validate_response(content, snapshot.snapshot_id, {r.get("ticker") for r in snapshot.inputs},registry,enhanced_bundle=enhanced_bundle,require_enhanced=enhanced,metrics=diagnostics)
            except (ValueError,TypeError,KeyError) as exc:
                # Treat schema/evidence rejection as an invalid response, not a
                # generic crash. The saved success remains untouched.
                section=getattr(exc,'section',None) or 'response_contract'
                from portfolio_enhanced_ai import SECTIONS as ENHANCED_SECTIONS
                if section not in (*ENHANCED_SECTIONS,'response_contract'): section='response_contract'
                diagnostics['response_validation_failure']={'section':section,'error_type':type(exc).__name__}
                diagnostics['validation_findings']=getattr(exc,'findings',[])
                if getattr(exc,'missing_sections',None): diagnostics['response_validation_failure']['missing_sections']=list(exc.missing_sections)
                raise OneMinAIResponseError('Structured analysis failed local validation in '+section+'; prior successful report preserved.') from exc
            enhanced_source=structured.pop('enhanced_source',None)
            state.integrated_result = dict(schema_version=structured['schema_version'], snapshot_id=snapshot.snapshot_id,
                fingerprint=snapshot.fingerprint, material_fingerprint=snapshot.material_fingerprint,
                **__import__('portfolio_snapshot').comparison_metadata(snapshot),
                generated_at=snapshot.generated_at, provider="1min.AI", model=str(getattr(response,"model",model) or model),
                application_version=__import__('application_metadata').APPLICATION_VERSION,
                research_capabilities={"live_research_performed":False,"web_search_enabled":False},
                validation=validation, structured_result=structured, completion_status="success",
                investor_profile=snapshot.payload.get('investor_profile', {}),
                credit_usage=diagnostics.get('actual_provider_credits'), context_diagnostics=diagnostics, analysis_configuration=json.loads(snapshot.configuration_json),
                analysis_evidence=manifest)
            if enhanced:
                from portfolio_ai_presentation import capture_display
                state.integrated_result.update(assessment_contract='enhanced-v2',enhanced_source=enhanced_source,enhanced_evidence=enhanced_bundle,original_provider_content=content)
                state.integrated_result['assessment_display']=capture_display(snapshot.payload)
                try:
                    from portfolio_strategy import strategy_sidecar
                    state.integrated_result['assessment_display']['strategy']=strategy_sidecar(snapshot.payload,structured['enhanced_assessment'],enhanced_bundle)
                except Exception as sidecar_error:
                    # The deterministic comparison is a local presentation aid: its failure must never discard a paid, validated assessment.
                    state.integrated_result['assessment_display']['strategy']=dict(status='Unavailable',reason='Local strategy comparison could not be calculated ('+type(sidecar_error).__name__+').')
                diagnostics['enhanced_coverage']=structured['enhanced_assessment']['coverage']
                diagnostics['validation_findings']=structured['enhanced_assessment'].get('validation_findings',[])
                state.integrated_result['validation_findings']=diagnostics['validation_findings']
            else: state.integrated_result['assessment_contract']='legacy'
            if research is not None:
                from financial_research import research_summary
                from research_policy import provider_capabilities
                state.integrated_result['research']=research_summary(research,now=research_evaluation_time)
                state.integrated_result['research_capabilities']['application_managed_retrieval']=bool(research.get('application_managed_retrieval'))
                state.integrated_result['research_capabilities']['live_research_performed']=bool(research.get('external_requests') and not research.get('simulated'))
                state.integrated_result['provider_capabilities']=provider_capabilities(model,credentials_present=bool(os.environ.get('ONEMIN_AI_API_KEY')))
                diagnostics['external_retrievals']=research.get('external_requests',0)
                diagnostics['research_cache_hits']=research.get('cache_hits',0)
                diagnostics['paid_research_requests']=0
            state.integrated_result['estimated_output_tokens']=math.ceil(len(content)/4)
            state.integrated_result['market_data_timestamp']=payload.get('market_data_timestamp')
            content = render_report(structured, validation,research=state.integrated_result.get('research'),financial_audit=snapshot.payload.get('research_adjustments') if snapshot else None)
            if segmented:
                from portfolio_ai_segments import execution_markdown, public_execution
                state.integrated_result['execution']=public_execution(segmented_outcome)
                content += execution_markdown(state.integrated_result['execution'])
            structured.pop('enhanced_bundle',None)
        else:
            from portfolio_ai_response import safe_text
            content = safe_text(content)
        state.result_markdown = format_ai_analysis_markdown(content.strip()); state.response_diagnostic = getattr(response, "response_diagnostic", {}) or {}; state.result_model = str(getattr(response, "model", model) or model); state.result_type = analysis_type; state.generated_at = datetime.now().isoformat(timespec="seconds"); state.last_stage = "success"
    except Exception as exc:
        state.error_message, state.error_detail = _safe_error(exc); state.last_stage = "error"
        from onemin_failures import classify_failure
        from portfolio_ai_segments import SegmentedExecutionError as _SEE, AuthorizationStop as _STOP
        _category = 'authorization_stop' if isinstance(exc, _STOP) else exc.category if isinstance(exc, _SEE) else classify_failure(exc)
        if _category != 'unknown': state.context_diagnostics['provider_failure_category'] = _category
        if isinstance(exc, _STOP): state.context_diagnostics['stop_type'] = 'authorization_stop'; state.context_diagnostics['publication_status'] = 'not_published'
        if isinstance(exc, (_SEE, _STOP)):
            _records = state.context_diagnostics.get('segments') or []
            state.context_diagnostics['provider_ai_requests'] = sum(r.get('cost_scope') == 'current_execution' and r.get('status') in ('accepted', 'failed', 'submitted') for r in _records)
            state.context_diagnostics['publication_status'] = 'not_published'
        if isinstance(exc, _STOP):
            state.context_diagnostics['execution_status'] = 'controlled_stop'
            log_event(_LOGGER, "ai_controlled_stop", "Controlled stop after validated segment; not a failure", completed_segments=','.join(exc.completed))
        else:
            log_event(_LOGGER, "ai_request_failed", "Manual AI request failed", error_type=type(exc).__name__)
    finally:
        state.busy = False
        _REQUEST_LOCK.release()
    return state
