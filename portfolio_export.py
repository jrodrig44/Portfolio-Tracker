from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any
from pathlib import Path

import pandas as pd

from portfolio_derived import active_holdings_frame, is_active_holding
from portfolio_analysis import build_analysis
from portfolio_health import build_portfolio_health
from portfolio_history import build_history_package
from portfolio_insights import build_portfolio_insights
from hd_espp_integration import load_hd_historical_integration_context
from portfolio_valuation import load_available_cash, transaction_totals
from display_formatting import money


def _sanitize(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "item"):
        return _sanitize(value.item())
    if isinstance(value, dict):
        return {str(key): _sanitize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_sanitize(item) for item in value]
    return str(value)


def build_export_payload(holdings: list[dict[str, Any]], metrics: pd.DataFrame, *, history: list[dict[str, Any]] | None = None, fund_weights: dict[str, dict[str, float]] | None = None, external_context: dict[str, Any] | None = None, hd_historical_context: dict[str, Any] | None = None, generated_at: str | None = None, use_export_json_data: bool = False, strict_export_accuracy: bool = False, current_live_export: bool = True, projection_biweekly: float = 280.0, projection_return_pct: float = 8.0, espp_biweekly: float = 100.0, espp_purchase_frequency: str = "6_months", espp_discount: float = 0.15, portfolio_db_path: str | Any = None, available_cash: float | None = None) -> dict[str, Any]:
    """Build a comprehensive read-only export from the shared portfolio packages."""
    holdings = [row for row in holdings if is_active_holding(row)]
    if portfolio_db_path is None:
        candidate = Path(__file__).resolve().parent / "data" / "portfolio.db"
    else:
        candidate = Path(portfolio_db_path)
    from investor_profile import export_profile, contribution_options
    external_context = dict(external_context) if external_context is not None else {"supplemental_investment_intelligence": [], "historical_security_context": [], "dividend_seasonality": {}, "yahoo_metadata": [], "notes": ["External Yahoo enrichment was not supplied for this export."]}
    profile = export_profile(candidate, external_context.get('investor_profile'))
    external_context['investor_profile'] = profile
    configured = contribution_options(profile)
    projection_biweekly = configured.get('projection_biweekly', projection_biweekly)
    espp_biweekly = configured.get('espp_biweekly', espp_biweekly)
    espp_discount = configured.get('espp_discount', espp_discount)
    # Phase 1D: sale proceeds and legacy cash balances are excluded from current
    # securities-only valuation. Preserve legacy records in the database but do
    # not include a cash balance in reports or allocation.
    cash = 0.0
    transaction_summary = transaction_totals(candidate)
    from investor_profile import apply_contribution_profile
    prepared_metrics = metrics.copy(deep=True)
    if not prepared_metrics.empty and "ticker" in prepared_metrics:
        hd = prepared_metrics["ticker"].fillna("").astype(str).str.upper().eq("HD")
        if hd.any():
            prepared_metrics.loc[hd, "regular_biweekly_contribution"] = 0.0
            prepared_metrics.loc[hd, "special_contribution"] = 0.0
            prepared_metrics.loc[hd, "espp_biweekly_contribution"] = float(espp_biweekly)
            prepared_metrics.loc[hd, "espp_discount_pct"] = float(espp_discount) * 100.0 if abs(float(espp_discount)) <= 1.0 else float(espp_discount)
            prepared_metrics.loc[hd, "employer_stock"] = True
            prepared_metrics.loc[hd, "espp_enabled"] = True
    prepared_metrics = apply_contribution_profile(prepared_metrics, profile)
    hd_context = hd_historical_context if isinstance(hd_historical_context, dict) else load_hd_historical_integration_context(prepared_metrics)
    # Capture one aware instant before deriving all exposure/Health/Insights
    # views. Retained cache timestamps are never updated by export or replay.
    from fund_exposure_policy import ScopedFundWeights
    exposure_at=datetime.now(timezone.utc)
    if 'fund_weight_metadata' in external_context:
        fund_weights=ScopedFundWeights(fund_weights,external_context.get('fund_weight_metadata'),exposure_at)
    analysis = build_analysis(prepared_metrics, fund_weights=fund_weights, expected_return=projection_return_pct, projection_biweekly=projection_biweekly, hd_historical_context=hd_context, available_cash=cash)
    health = build_portfolio_health(prepared_metrics, fund_weights=fund_weights, hd_historical_context=hd_context, available_cash=cash)
    insights = build_portfolio_insights(prepared_metrics, fund_weights=fund_weights, hd_historical_context=hd_context, available_cash=cash)
    # Reconcile beneficial HD from the complete custody frame first. Reports'
    # current holdings detail remains custody-only and excludes historical rows.
    from beneficial_exposure import beneficial_metrics_frame
    economic_metrics = beneficial_metrics_frame(prepared_metrics, hd_context)
    # Employer security evidence and ESPP status are read from the COMPLETE frame: closing the position must not
    # remove the facts about the security that future ESPP purchases will buy.
    from employer_espp import espp_status
    from employer_security import employer_security_evidence
    _full_records = prepared_metrics.to_dict(orient='records') if hasattr(prepared_metrics, 'to_dict') else []
    employer_status = espp_status(_full_records, profile)
    employer_evidence = employer_security_evidence(prepared_metrics, employer_status.get('employer_ticker'))
    prepared_metrics = active_holdings_frame(prepared_metrics)
    historical = build_history_package(history or [], "ALL")
    totals = analysis.get("totals", {})
    contribution = insights["contribution"]
    summary = contribution["summary"]
    contribution_rows = [dict(row) for row in contribution["rows"]]
    selected_discount_pct = float(espp_discount) * 100.0 if abs(float(espp_discount)) <= 1.0 else float(espp_discount)
    for row in contribution_rows:
        if str(row.get("ticker", "")).strip().upper() == (profile.get("employer_stock_ticker") or "HD"):
            row["espp_discount_pct"] = selected_discount_pct
    external = external_context or {"supplemental_investment_intelligence": [], "historical_security_context": [], "dividend_seasonality": {}, "yahoo_metadata": [], "notes": ["External Yahoo enrichment was not supplied for this export."]}
    data_quality = analysis.get("data_completeness", {})
    payload = {
        **({"fund_exposure_eligibility": {"evaluated_at":exposure_at.isoformat(),"policy":"Yahoo receipt TTL 3600 seconds; provider-reported coverage distinct from independently verified holdings","source_status":analysis.get("fund_lookthrough",{}).get("source_status",{})}} if 'fund_weight_metadata' in external_context else {}),
        "snapshot_timestamp": generated_at or exposure_at.isoformat(timespec="seconds"), "currency": "USD", "export_version": "2.0", "schema_version": "2.0",
        "transaction_summary": transaction_summary,
        "export_accuracy": {"use_export_json_data": bool(use_export_json_data), "strict_export_accuracy": bool(strict_export_accuracy), "current_live_export": bool(current_live_export), "market_data_resolution": "already_resolved_metrics"},
        "totals": {"portfolio_value": totals.get("securities_market_value", totals.get("total_portfolio_value", 0.0)), "securities_market_value": totals.get("securities_market_value", totals.get("total_portfolio_value", 0.0)), "cost_basis": totals.get("total_cost_basis", 0.0), "unrealized_gain": totals.get("total_unrealized_gain", 0.0), "annual_income": totals.get("total_estimated_annual_income", 0.0), "weighted_yield_pct": totals.get("weighted_portfolio_yield", 0.0), "securities_income_yield_pct": totals.get("securities_income_yield", 0.0), "holdings_count": len(prepared_metrics.index), "largest_holding": totals.get("largest_holding", "N/A"), "largest_holding_weight_pct": totals.get("largest_holding_weight", 0.0)},
        "holdings": prepared_metrics.to_dict(orient="records"),
        "allocation": {"asset_type": analysis.get("asset_allocation", []), "economic_exposure": totals.get("economic_exposure_allocation", [])},
        "exposure": {"coverage_basis":analysis.get("fund_lookthrough",{}).get("coverage_basis","Source support unavailable"), "fund_source_status":analysis.get("fund_lookthrough",{}).get("source_status",{}), "independently_verified_coverage_pct":None,"security_overlap_coverage_pct":None,"direct_sector_exposure": analysis.get("direct_sector", []), "look_through_exposure": analysis.get("fund_lookthrough", {}).get("records", []), "unresolved_fund_exposure": analysis.get("fund_lookthrough", {}).get("unresolved_records", []), "fund_status": analysis.get("fund_lookthrough", {}).get("fund_status", []), "fund_last_successful_refresh_at": analysis.get("fund_lookthrough", {}).get("last_successful_refresh_at"), "combined_sector_exposure": analysis.get("combined_sector_exposure", {}), "data_completeness": analysis.get("data_completeness", {})},
        "income": {"by_asset_type": totals.get("income_allocation_by_asset_type", []), "quality": analysis.get("income_quality", [])},
        "contributions": {"regular_biweekly": summary["regular_biweekly"], "espp_biweekly": summary["espp_biweekly"], "combined_recurring_biweekly": summary["combined_biweekly"], "regular_annual": summary["regular_annual"], "espp_annual": summary["espp_annual"], "combined_recurring_annual": summary["combined_annual"], "special_contribution": summary.get("special_contribution", 0.0), "distribution_by_holding": contribution_rows, "employer_stock_context": analysis.get("contributions", {}).get("employer_stock_rows", []), "espp_context": {"biweekly_contribution": float(espp_biweekly), "purchase_frequency": str(espp_purchase_frequency), "discount_pct": selected_discount_pct}},
        "snowball": analysis.get("snowball", {}),
        "concentration": analysis.get("concentration", {}), "projections": analysis.get("snapshot", {}), "health_score": health, "alerts": {"health_alerts": health.get("alerts", [])}, "insights": {"observations": insights["observations"]}, "historical": historical,
        "insights_validation": {key: insights[key] for key in ("totals", "yield", "allocation", "concentration", "fund_lookthrough", "data_completeness")},
        "external_context": external,
        "hd_historical_context": hd_context,
        "hd_historical_metadata": {"hd_historical_data_available": bool(hd_context.get("available")), "hd_historical_document_count": (hd_context.get("summary") or {}).get("hd_historical_document_count", 0), "hd_historical_phase3a_status": (hd_context.get("summary") or {}).get("phase3a_status"), "hd_historical_lifetime_return_status": (hd_context.get("summary") or {}).get("lifetime_return_status")},
        "dividend_data_metadata": external.get("yahoo_metadata", []),
        "supplemental_investment_intelligence": external.get("supplemental_investment_intelligence", []),
        "historical_security_context": external.get("historical_security_context", []),
        "dividend_seasonality": external.get("dividend_seasonality", {}),
        "data_quality_issues": health.get("notes", []),
        "data_completeness": data_quality,
        "analysis_guidance": ["Evaluate capital concentration and income concentration separately.", "Direct sector exposure and fund look-through exposure use distinct classifications."],
        "investor_profile": external.get("investor_profile", {}),
        "recommendation_constraints": external.get("recommendation_constraints", {}),
        "field_definitions": {"holdings": "Brokerage/custody positions; externally held Equate HD is not inserted as a holding.", "portfolio_value": "Current total beneficial market value, including reconciled externally held Equate HD.", "weighted_yield_pct": "Estimated annual income divided by current portfolio value, expressed from 0 to 100.", "special_contribution": "Separate additional contribution excluded from recurring annual totals."},
        "export_assumptions": {"projection_biweekly": float(projection_biweekly), "projection_return_pct": float(projection_return_pct), "espp_biweekly": float(espp_biweekly), "espp_purchase_frequency": str(espp_purchase_frequency), "espp_discount_pct": selected_discount_pct},
        "data_limitations": ["Historical portfolio values are nominal account values, not contribution-adjusted investment returns.", "Missing historical periods are not interpolated.", "Fund look-through is limited to supplied underlying sector weights."],
    }
    if payload["projections"]:
        payload["projections"]["projection_contribution_note"] = f"Projection calculations use the regular {money(float(projection_biweekly))} biweekly contribution assumption at {float(projection_return_pct):g}% expected annual return and exclude ESPP contributions unless otherwise stated."
    payload["totals"]["unrealized_gain_basis_scope"] = totals.get("unrealized_gain_basis_scope", "custody_only_known_basis")
    # Expose the monthly display input explicitly for independent validation.
    payload["totals"]["monthly_income"] = payload["totals"]["annual_income"] / 12
    # Preserve raw holding quantities while disclosing their independently
    # reconciled scope. A legacy combined HD row is not Merrill-only custody.
    from beneficial_exposure import hd_holding_quantity_scope
    payload['holding_quantity_scopes']={'HD':hd_holding_quantity_scope(metrics,hd_context)} if 'ticker' in metrics and 'HD' in metrics['ticker'].values else {}
    payload['field_definitions']['holdings']='Quantities as recorded; holding_quantity_scopes identifies reconciled combined HD versus Merrill-only custody. External shares are never added twice.'
    from portfolio_financial_calculations import build_financial_calculations
    payload['financial_calculations'] = build_financial_calculations(holdings, economic_metrics, profile,
        as_of=payload['snapshot_timestamp'], external=external, export_assumptions=payload['export_assumptions'],
        employer_security=employer_evidence, employer_status=employer_status)
    payload['employer_espp'] = employer_status
    payload['employer_security'] = employer_evidence
    from employer_security import material_evidence
    payload['employer_dividend_evidence'] = material_evidence(employer_evidence)
    return _sanitize(payload)


def build_export_json(payload: dict[str, Any]) -> str:
    return json.dumps(_sanitize(payload), indent=2, allow_nan=False)


def _money(value: Any) -> str:
    return f"{money(float(value or 0.0))}"


def _display(value: Any) -> str:
    return "Unknown" if value is None or value == "" else str(value)


def _pct(value: Any) -> str:
    if value is None or value == "":
        return "Unknown"
    # Every caller passes a 0-1 HD ratio (coverage, effective discount); percentage-point values never reach this helper.
    return f"{float(value) * 100:.2f}%"


def build_export_markdown(payload: dict[str, Any]) -> str:
    payload = _sanitize(payload); totals = payload["totals"]; health = payload["health_score"]; contributions = payload["contributions"]; history = payload["historical"]
    transaction_summary = payload.get("transaction_summary", {})
    health_basis = health.get('methodology', health.get('health_score_methodology', 'Shared production health engine'))
    if isinstance(health_basis, (dict, list)):
        from portfolio_ai_presentation import detail_markdown
        health_basis = '\n' + detail_markdown(health_basis, payload.get('currency', 'USD'))
    sections = ["# Dividend Portfolio Tracker Export", "", "## AI Context Summary", f"- Securities Market Value: {_money(totals.get('securities_market_value', 0.0))}", f"- Total Portfolio Value: {_money(totals['portfolio_value'])}", f"- Cost Basis: {_money(totals['cost_basis'])}", f"- Unrealized Securities Gain/Loss: {_money(totals['unrealized_gain'])}", f"- Estimated Annual Income: {_money(totals['annual_income'])}", f"- Securities Income Yield: {float(totals.get('securities_income_yield_pct', 0.0) or 0.0):.2f}%", f"- Number of Holdings: {totals['holdings_count']}", f"- Largest Holding: {totals['largest_holding']} ({float(totals['largest_holding_weight_pct'] or 0.0):.2f}%)", "", "## Recorded Transactions", f"- Active transaction count: {int(transaction_summary.get('transaction_count', 0))}", f"- Realized gains YTD: {_money(transaction_summary.get('realized_gains_ytd', 0.0))}", f"- Realized losses YTD: {_money(transaction_summary.get('realized_losses_ytd', 0.0))}", f"- Net realized gains YTD: {_money(transaction_summary.get('net_realized_ytd', 0.0))}", f"- Lifetime realized net: {_money(transaction_summary.get('lifetime_realized', 0.0))}", f"- External withdrawals: {_money(transaction_summary.get('external_withdrawals', 0.0))}", f"- Explicit brokerage fees: {_money(transaction_summary.get('explicit_fees', 0.0))}", f"- Unclassified proceeds adjustments: {_money(transaction_summary.get('proceeds_adjustments', 0.0))}", f"- Recorded sale net proceeds (not investable cash): {_money(transaction_summary.get('recorded_sale_net_proceeds', 0.0))}", f"- Sales with unresolved sold-lot basis (no gain recorded): {int(transaction_summary.get('unresolved_basis_sale_count', 0))}", f"- Broker-reported realized gain/loss (official basis): {_money(transaction_summary.get('broker_reported_realized_total', 0.0))}", f"- Reconstructed realized gain/loss (not broker or tax reported): {_money(transaction_summary.get('reconstructed_realized_total', 0.0))}", "", "## Portfolio Health", f"- Tracker Health Score: {float(health.get('health_score', 0.0) or 0.0):.1f}/100", f"- Health Score Basis: {health_basis}", f"- Strongest Areas: {json.dumps(health.get('strongest_areas', []), allow_nan=False)}", f"- Weakest Areas: {json.dumps(health.get('weakest_areas', []), allow_nan=False)}", f"- Disclaimer: {health.get('disclaimer', '')}", "", "## Employer Stock / ESPP Context", f"- Regular recurring biweekly: {_money(contributions['regular_biweekly'])}", f"- ESPP recurring biweekly: {_money(contributions['espp_biweekly'])}", f"- Combined recurring annual: {_money(contributions['combined_recurring_annual'])}", f"- Special contribution (not annualized): {_money(contributions['special_contribution'])}", "", "## History / Performance Context", "- Historical change below is nominal portfolio value change, not investment return.", f"- Starting portfolio value: {_money(history['summary']['starting_portfolio_value'])}", f"- Ending portfolio value: {_money(history['summary']['ending_portfolio_value'])}", f"- Nominal value change: {_money(history['summary']['absolute_change'])} ({float(history['summary']['percentage_change'] or 0.0):.2f}%)"]
    json_sections = (("Combined Sector Exposure (direct holdings plus fund look-through)",payload.get("exposure",{}).get("combined_sector_exposure",{})),("Fund Look-Through Status",{"last_successful_refresh_at":payload.get("exposure",{}).get("fund_last_successful_refresh_at"),"funds":payload.get("exposure",{}).get("fund_status",[])}),("Fund Sector Source Eligibility",payload.get("fund_exposure_eligibility",{})),("Exposure Evidence Scope", {k:payload.get("exposure",{}).get(k) for k in ("coverage_basis","independently_verified_coverage_pct","security_overlap_coverage_pct")}), ("Investor Profile", payload.get("investor_profile", {})), ("Holdings Detail", payload["holdings"]), ("Asset Allocation", payload["allocation"]["asset_type"]), ("Economic Exposure Allocation", payload["allocation"]["economic_exposure"]), ("Exposure Interpretation", payload["analysis_guidance"]), ("Direct Sector Exposure", payload["exposure"]["direct_sector_exposure"]), ("Direct Holdings by Sector", payload["holdings"]), ("Look-Through Sector Exposure", payload["exposure"]["look_through_exposure"]), ("Unresolved Fund Look-Through Exposure", payload["exposure"]["unresolved_fund_exposure"]), ("Data Completeness", payload["exposure"]["data_completeness"]), ("Concentration", payload["concentration"]), ("Income Allocation and Quality", payload["income"]), ("Income Allocation by Holding", payload["holdings"]), ("Income Allocation by Asset Type", payload["income"]["by_asset_type"]), ("Income Quality", payload["income"]["quality"]), ("Contribution Allocation", contributions["distribution_by_holding"]), ("Projections", payload["projections"]), ("Historical Portfolio Values", history["records"]), ("Dividend Data Metadata", payload["dividend_data_metadata"]), ("Supplemental Investment Intelligence", payload["supplemental_investment_intelligence"]), ("Historical Security Context", payload["historical_security_context"]), ("Dividend Seasonality", payload["dividend_seasonality"]), ("Supplemental External Context", payload["external_context"]))
    hd_context = payload.get("hd_historical_context", {}) if isinstance(payload.get("hd_historical_context"), dict) else {}
    if hd_context.get("available"):
        economics = hd_context.get("documented_economics", {})
        realized = hd_context.get("realized", {})
        coverage = hd_context.get("coverage", {})
        reconciliation = hd_context.get("reconciliation", {})
        summary = hd_context.get("summary", {})
        custody = reconciliation.get("current_custody", {})
        sections.extend(["", "## HD / ESPP Historical Economics", "- Coverage: Source-bounded documented HD / ESPP history.", f"- Equate custody: {_display(custody.get('equate_shares'))} shares", f"- Merrill custody: {_display(custody.get('merrill_shares'))} shares", f"- Combined beneficial ownership: {_display(custody.get('combined_beneficial_shares'))} shares", f"- Reconciliation as-of: {_display(custody.get('as_of_date'))}", f"- Documented ESPP contributions: {_money(economics.get('espp_employee_contributions'))}", f"- ESPP shares purchased: {_display(economics.get('espp_shares'))}", f"- Purchase discount benefit: {_money(economics.get('espp_purchase_discount_benefit'))}", f"- Effective documented discount: {_pct(economics.get('effective_documented_discount_pct'))}", f"- DRIP gross dividends: {_money(economics.get('drip_gross_dividends'))}; net reinvested: {_money(economics.get('drip_net_reinvested'))}; shares: {_display(economics.get('drip_shares'))}", f"- Documented cash dividends: {_money(economics.get('documented_cash_dividend_total'))}", f"- Broker-reported realized gain: {_money(realized.get('broker_reported_realized_gain'))}", f"- Reconstructed realized gain: {_money(realized.get('reconstructed_realized_gain'))}", f"- Reconstructed transferred-lot basis: {_display(realized.get('february_transfer_lot_basis'))}", f"- Basis provenance: {_display(realized.get('basis_provenance'))}", f"- Basis coverage: {_pct(coverage.get('basis_coverage_pct'))}", f"- Unknown basis shares: {_display(realized.get('remaining_unknown_basis_shares'))}", f"- Origin coverage: {_pct(coverage.get('origin_coverage_pct'))}", f"- Phase 3A status: {reconciliation.get('phase3a_status')}", f"- Historical/live difference: {_display(reconciliation.get('historical_live_difference'))} shares", f"- Lifetime total return: {summary.get('lifetime_return_status')}", "", "### HD Realized By Origin", "```json", json.dumps(hd_context.get('realized', {}).get('by_origin', []), indent=2, allow_nan=False), "```", "", "### HD Performance Availability", "```json", json.dumps(hd_context.get('performance_availability', []), indent=2, allow_nan=False), "```", "", "### HD Historical Issues", "```json", json.dumps(hd_context.get('issues', []), indent=2, allow_nan=False), "```"])
    else:
        sections.extend(["", "## HD / ESPP Historical Economics", f"- {_display((hd_context.get('summary') or {}).get('reason', 'No HD historical data imported'))}"])
    calculations = payload.get('financial_calculations')
    if calculations:
        from portfolio_ai_presentation import assumptions_markdown, detail_markdown
        presentation = {'display': {'financial_calculations': calculations},
                        'bundle': {'profile': payload.get('investor_profile', {}), 'request_data': {}},
                        'currency': payload.get('currency', 'USD')}
        for title, key in (('Calculation Coverage and Limitations','metadata'), ('Projection Assumptions','configuration'),
                           ('Stress Testing','stress_testing'), ('Long-Term Projections','long_term_projections'),
                           ('Contribution Comparisons','contribution_comparisons'), ('ESPP Projections','espp_projections'),
                           ('Dividend Income Milestones','dividend_income_milestones')):
            rendered = assumptions_markdown(presentation) if key == 'configuration' else detail_markdown(calculations.get(key), presentation['currency'])
            sections.extend(['', '## '+title, rendered])
    for title, content in json_sections:
        if title == 'Investor Profile':
            from portfolio_ai_presentation import detail_markdown
            sections.extend(['', f'## {title}', detail_markdown(content, payload.get('currency', 'USD'))])
        else:
            sections.extend(["", f"## {title}", "```json", json.dumps(content, indent=2, allow_nan=False), "```"])
    espp_state = payload.get("employer_espp") or {}
    if espp_state.get("employer_identified"):
        security = payload.get("employer_security") or {}
        dividend_text = (f"verified {security.get('source')} evidence, annual dividend {money(security['annual_dividend_per_share'])} per share ({security['dividend_yield'] * 100:.2f}% yield)"
                         if security.get("status") == "verified" else f"unavailable ({security.get('reason') or 'no verified evidence'}); no yield assumed")
        sections.extend(["", "## Employer Stock and ESPP Status",
            f"- Employer ticker: {espp_state.get('employer_ticker')}",
            f"- ESPP participation: {espp_state.get('espp_status')}",
            f"- ESPP contribution: {money(espp_state.get('espp_contribution_biweekly') or 0.0)} biweekly ({money(espp_state.get('espp_contribution_annual') or 0.0)} per year); purchase discount {espp_state.get('espp_discount_pct') if espp_state.get('espp_discount_pct') is not None else 'not configured'}%; purchases {str(espp_state.get('purchase_frequency_label', 'not configured')).lower()}",
            f"- Current employer shares owned: {espp_state.get('current_employer_shares', 0):g}; current employer concentration {espp_state.get('current_employer_concentration_pct', 0.0):.2f}%",
            f"- Future employer exposure: {'expected from continuing ESPP purchases' if espp_state.get('future_employer_exposure') else 'none configured'}",
            f"- Employer dividend evidence for projections: {dividend_text}"])
    from evidence_terms import glossary_markdown
    sections.extend(["", "## Evidence Terminology", glossary_markdown()])
    sections.extend(["", "## Data Limitations", *[f"- {note}" for note in payload["data_limitations"]]])
    if payload.get('research_adjustments'):
        from nicegui_app.services.integrated_ai import json_change_summary
        sections.extend(['','## Research-backed financial changes',json_change_summary(payload['research_adjustments'])])
    sections.extend(["", "## Unrealized Gain Basis", f"- Scope: {str(totals.get('unrealized_gain_basis_scope', 'custody_only_known_basis')).replace('_', ' ')}"])
    return "\n".join(sections)


def build_export_package(holdings: list[dict[str, Any]], metrics: pd.DataFrame, **kwargs: Any) -> dict[str, str]:
    payload = build_export_payload(holdings, metrics, **kwargs)
    return {"holdings.csv": active_holdings_frame(metrics).to_csv(index=False), "portfolio_export.md": build_export_markdown(payload), "portfolio_export.json": build_export_json(payload)}
