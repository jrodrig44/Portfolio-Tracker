"""Shared gated HD historical integration payload for reporting surfaces."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from hd_espp_analytics import analyze_hd_economics
from hd_espp_history import HDESPPHistoryService, HD_HISTORY_DB_PATH
from hd_espp_lifetime import build_hd_lifetime_economics
from hd_espp_reconciliation import build_hd_phase3a_reconciliation
from hd_ownership import reconstruct_hd_ownership
from hd_espp_evidence import merge_hd_evidence
from hd_sales import apply_recorded_activity, reconstruct_hd_ownership_with_recorded, load_recorded_hd_events, load_recorded_hd_sales, summarize_recorded_events, summarize_recorded_sales


LOGGER = logging.getLogger("portfolio_tracker")
SAFE_UNAVAILABLE_REASON = "HD historical context is temporarily unavailable"


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _hd_live_values(metrics: pd.DataFrame | None) -> tuple[Decimal | None, Decimal | None]:
    if not isinstance(metrics, pd.DataFrame) or metrics.empty or "ticker" not in metrics:
        return None, None
    rows = metrics[metrics["ticker"].astype(str).str.upper().eq("HD")]
    if rows.empty:
        return None, None
    row = rows.iloc[0]
    shares = _decimal(row.get("shares"))
    price = _decimal(row.get("current_price"))
    return shares, price


def _performance_status(lifetime: dict[str, Any], metric: str) -> dict[str, Any]:
    for row in lifetime.get("performance_gating", []):
        if row.get("metric") == metric:
            return dict(row)
    return {"metric": metric, "status": "WITHHELD", "value": None, "reason": "Unavailable", "gating_reasons": ["HD_HISTORICAL_DATA_UNAVAILABLE"]}


def _realized_sale_events(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build immutable realized events from normalized aggregate and lot rows."""
    aggregates = [row for row in transactions if row.get("transaction_type") == "SALE" and row.get("source_account_type") != "Realized lot"]
    lots = [row for row in transactions if row.get("transaction_type") == "SALE" and row.get("source_account_type") == "Realized lot"]
    events: list[dict[str, Any]] = []
    for sale in sorted(aggregates, key=lambda row: (str(row.get("transaction_date") or ""), str(row.get("event_id") or row.get("transaction_fingerprint") or ""))):
        event_id = str(sale.get("event_id") or f"sale:{sale.get('transaction_date')}:{sale.get('shares')}")
        lot = next((row for row in lots if sale.get("event_id") and row.get("event_id") == sale.get("event_id")), None)
        if lot is None:
            lot = next((row for row in lots if row.get("transaction_date") == sale.get("transaction_date") and _decimal(row.get("shares")) == _decimal(sale.get("shares"))), None)
        net = _decimal(sale.get("amount")); fees = _decimal(sale.get("fees")) or Decimal("0"); basis = _decimal((lot or {}).get("cost_basis"))
        events.append({"event_id": event_id, "trade_date": sale.get("transaction_date"), "settlement_date": sale.get("settlement_date"), "shares": _decimal(sale.get("shares")), "gross_proceeds": net + fees if net is not None else None, "fees": fees, "net_proceeds": net, "basis": basis, "realized_gain_loss": net - basis if net is not None and basis is not None else None, "basis_provenance": (lot or {}).get("basis_provenance") or ("documented_lot_basis" if basis is not None else "unknown"), "accounting_status": "reconstructed" if basis is not None else "broker_reported_partial"})
    return events


def unavailable_hd_historical_context(reason: str = "No HD historical data imported") -> dict[str, Any]:
    return {
        "available": False,
        "summary": {
            "hd_historical_data_available": False,
            "reason": reason,
            "hd_historical_document_count": 0,
            "normalized_transaction_count": 0,
        },
        "documented_economics": {},
        "realized": {"by_origin": []},
        "coverage": {},
        "reconciliation": {},
        "performance_availability": [],
        "issues": [],
    }


def build_hd_historical_integration_context(state: dict[str, Any], metrics: pd.DataFrame | None = None) -> dict[str, Any]:
    transactions = list(state.get("transactions") or [])
    summary = dict(state.get("summary") or {})
    if not transactions:
        return unavailable_hd_historical_context("No HD historical transactions are available")

    live_shares, current_price = _hd_live_values(metrics)
    ownership = reconstruct_hd_ownership_with_recorded(transactions, live_shares, state.get("transfer_lots") or [])
    phase2 = analyze_hd_economics(transactions, ownership, live_shares, current_price)
    phase3a = build_hd_phase3a_reconciliation(transactions, state.get("transfer_lots") or [], state.get("documents") or [], state.get("position_checkpoints") or [], ownership, live_shares, state.get("failed_transfers") or [])
    lifetime = build_hd_lifetime_economics(transactions, ownership, phase2, phase3a, live_shares, current_price)
    evidence = state.get("evidence", {})
    evidence_lots = evidence.get("transfer_lots", [])
    reconstructed_transfer_basis = sum(((_decimal(row.get("transferred_shares")) or Decimal()) * (_decimal(row.get("reported_value")) or Decimal()) for row in evidence_lots), Decimal())
    realized_evidence = evidence.get("realized_reconstruction", {})
    february = realized_evidence.get("february_transfer_sale", {})
    broker_reported_gain = _decimal(february.get("broker_reported_gain"))
    unknown_basis_proceeds = _decimal(february.get("previously_unknown_basis_lot_proceeds"))
    # The broker gain covered known-basis lots; reconstruction adds proceeds for
    # the formerly N/A-basis lots, then subtracts their Equate-derived basis.
    reconstructed_gain = None if broker_reported_gain is None or unknown_basis_proceeds is None else broker_reported_gain + unknown_basis_proceeds - reconstructed_transfer_basis
    sale_events = _realized_sale_events(transactions)
    corrected_realized = ({
        "broker_reported_realized_gain": broker_reported_gain,
        "previously_unknown_basis_lot_proceeds": unknown_basis_proceeds,
        "reconstructed_realized_gain": reconstructed_gain,
        "february_transfer_lot_basis": reconstructed_transfer_basis,
        "basis_provenance": "reconstructed_from_equate_allocations",
        "broker_basis_provenance": "merrill_reported",
        "february_basis_coverage_pct": Decimal("1"),
        "remaining_unknown_basis_shares": Decimal("0"),
        # Historical sale events are append-only; a later sale cannot replace June 2026.
        "events": sale_events,
    } if evidence else {})
    lifetime_total_return = _performance_status({"performance_gating": lifetime.performance_gating}, "Lifetime Total Return")
    irr = _performance_status({"performance_gating": lifetime.performance_gating}, "IRR")
    xirr = _performance_status({"performance_gating": lifetime.performance_gating}, "XIRR")
    current_custody = phase3a.summary.get("current_custody") or {}
    combined_shares = _decimal(current_custody.get("combined_beneficial_shares"))
    equate_shares = _decimal(current_custody.get("equate_shares")) or Decimal("0")
    custody_value = Decimal(str(pd.to_numeric(metrics.get("market_value", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())) if isinstance(metrics, pd.DataFrame) else Decimal("0")
    market_exposure = {
        "hd_price": current_price,
        "combined_hd_market_value": combined_shares * current_price if combined_shares is not None and current_price is not None else None,
        "external_equate_market_value": equate_shares * current_price if current_price is not None else None,
        "total_beneficial_portfolio_value": custody_value + equate_shares * current_price if current_price is not None else None,
    }

    return {
        "available": True,
        "summary": {
            "hd_historical_data_available": True,
            "hd_historical_document_count": summary.get("documents", 0),
            "normalized_transaction_count": len(transactions),
            "phase3a_status": phase3a.summary.get("phase3a_status"),
            "lifetime_return_status": lifetime_total_return.get("status"),
            "irr_status": irr.get("status"),
            "xirr_status": xirr.get("status"),
        },
        "documented_economics": {
            "espp_employee_contributions": lifetime.espp_lifetime.get("total_employee_contributions"),
            "espp_purchase_count": lifetime.espp_lifetime.get("purchase_count"),
            "espp_shares": lifetime.espp_lifetime.get("total_espp_shares"),
            "weighted_average_espp_purchase_price": lifetime.espp_lifetime.get("weighted_average_purchase_price"),
            "espp_purchase_discount_benefit": lifetime.espp_lifetime.get("total_purchase_discount_benefit"),
            "effective_documented_discount_pct": lifetime.espp_lifetime.get("weighted_effective_discount_pct"),
            "drip_event_count": lifetime.drip_lifetime.get("event_count"),
            "drip_gross_dividends": lifetime.drip_lifetime.get("total_gross_dividend"),
            "drip_fees": lifetime.drip_lifetime.get("total_dividend_fees"),
            "drip_taxes": lifetime.drip_lifetime.get("total_dividend_taxes"),
            "drip_net_reinvested": lifetime.drip_lifetime.get("total_net_reinvested"),
            "drip_shares": lifetime.drip_lifetime.get("total_drip_shares"),
            "documented_cash_dividend_count": lifetime.dividend_lifetime.get("documented_cash_dividend_event_count"),
            "documented_cash_dividend_total": lifetime.dividend_lifetime.get("total_documented_cash_dividends"),
            "documented_sale_proceeds": lifetime.sales_lifetime.get("aggregate_documented_sale_proceeds"),
            "documented_realized_gain": lifetime.sales_lifetime.get("documented_realized_gain"),
        },
        "realized": {
            **corrected_realized,
            "aggregate_shares_sold": lifetime.sales_lifetime.get("aggregate_shares_sold"),
            "aggregate_sale_proceeds": lifetime.sales_lifetime.get("aggregate_documented_sale_proceeds"),
            "shares_with_documented_basis": lifetime.sales_lifetime.get("shares_with_documented_basis"),
            "shares_without_documented_basis": lifetime.sales_lifetime.get("shares_without_documented_basis"),
            "documented_basis_total": lifetime.sales_lifetime.get("documented_basis_total"),
            "documented_realized_gain": lifetime.sales_lifetime.get("documented_realized_gain"),
            "by_origin": list(lifetime.realized_by_origin),
        },
        "coverage": {
            "basis_coverage_pct": corrected_realized.get("february_basis_coverage_pct", lifetime.coverage.get("share_basis_coverage_pct")),
            "origin_coverage_pct": lifetime.coverage.get("origin_coverage_pct"),
            "basis_status": "COMPLETE" if corrected_realized else lifetime.coverage.get("basis_status"),
            "origin_status": lifetime.coverage.get("origin_status"),
        },
        "market_exposure": market_exposure,
        "reconciliation": {
            "current_custody": phase3a.summary.get("current_custody"),
            "as_of_date": (phase3a.summary.get("current_custody") or {}).get("as_of_date"),
            "historical_reconstructed_shares": phase3a.summary.get("historical_reconstructed_shares"),
            "live_hd_shares": phase3a.summary.get("live_hd_shares"),
            "historical_live_difference": phase3a.summary.get("raw_historical_live_difference"),
            "remaining_unexplained_difference": phase3a.summary.get("remaining_unexplained_difference"),
            "phase3a_status": phase3a.summary.get("phase3a_status"),
            "reconciliation_categories": phase3a.summary.get("reconciliation_categories"),
        },
        "performance_availability": list(lifetime.performance_gating),
        "issues": list(lifetime.issues),
    }


def augment_documented_economics(context: dict[str, Any], events: list[dict[str, Any]], matches: dict[str, Any]) -> dict[str, Any]:
    """Add owner-recorded ESPP purchases / DRIPs to the lifetime documented economics.

    Only events still awaiting their statement (``PENDING_STATEMENT``) are added: a matched event is
    already inside the imported history (counting it again would double-count) and an ambiguous one is
    left to the statement.  ESPP and DRIP totals stay separate.
    """
    economics = context.get("documented_economics")
    if not isinstance(economics, dict) or not context.get("available"):
        return context
    added = {"espp_purchases": 0, "drip_events": 0}
    zero = Decimal("0")
    for event in events:
        kind = event.get("event_type")
        if kind not in ("ESPP_PURCHASE", "DIVIDEND_REINVESTMENT"):
            continue
        if (matches.get(str(event.get("event_id"))) or {}).get("status") != "PENDING_STATEMENT":
            continue
        shares, amount = _decimal(event.get("shares")) or zero, _decimal(event.get("amount")) or zero
        if kind == "ESPP_PURCHASE":
            old_shares, old_avg = _decimal(economics.get("espp_shares")) or zero, _decimal(economics.get("weighted_average_espp_purchase_price")) or zero
            price = _decimal(event.get("unit_price")) or (amount / shares if shares else zero)
            market = _decimal(event.get("market_price"))
            economics["espp_employee_contributions"] = (_decimal(economics.get("espp_employee_contributions")) or zero) + amount
            economics["espp_purchase_count"] = int(economics.get("espp_purchase_count") or 0) + 1
            economics["espp_shares"] = old_shares + shares
            total = old_shares + shares
            economics["weighted_average_espp_purchase_price"] = ((old_avg * old_shares + price * shares) / total) if total else old_avg
            if market is not None and market > price:
                economics["espp_purchase_discount_benefit"] = (_decimal(economics.get("espp_purchase_discount_benefit")) or zero) + shares * (market - price)
            added["espp_purchases"] += 1
        else:
            economics["drip_event_count"] = int(economics.get("drip_event_count") or 0) + 1
            economics["drip_shares"] = (_decimal(economics.get("drip_shares")) or zero) + shares
            economics["drip_net_reinvested"] = (_decimal(economics.get("drip_net_reinvested")) or zero) + amount
            gross, fees = _decimal(event.get("gross_amount")), _decimal(event.get("fees"))
            economics["drip_gross_dividends"] = (_decimal(economics.get("drip_gross_dividends")) or zero) + (gross if gross is not None else amount)
            economics["drip_fees"] = (_decimal(economics.get("drip_fees")) or zero) + (fees or zero)
            added["drip_events"] += 1
    if any(added.values()):
        economics["recorded_additions"] = added
    return context


DEFAULT_PORTFOLIO_DB_PATH = Path(HD_HISTORY_DB_PATH).parent / "portfolio.db"


def load_hd_historical_integration_context(metrics: pd.DataFrame | None = None, db_path: Path = HD_HISTORY_DB_PATH, portfolio_db_path: Path | str | None = None) -> dict[str, Any]:
    path = Path(db_path)
    if not path.is_file():
        return unavailable_hd_historical_context("HD history database is unavailable")
    try:
        service = HDESPPHistoryService(db_path=path)
        state = merge_hd_evidence(service.state())
        # The default history database pairs with the default portfolio database; custom
        # (test/disposable) history paths only see recorded sales when a path is given.
        if portfolio_db_path is None and path == Path(HD_HISTORY_DB_PATH):
            portfolio_db_path = DEFAULT_PORTFOLIO_DB_PATH
        sales = load_recorded_hd_sales(portfolio_db_path)
        events = load_recorded_hd_events(portfolio_db_path)
        if sales or events:
            state = apply_recorded_activity(state, sales, events)
        context = build_hd_historical_integration_context(state, metrics)
        context["recorded_sales"] = summarize_recorded_sales(sales)
        context["recorded_events"] = summarize_recorded_events(events)
        context["recorded_sale_matches"] = state.get("recorded_sale_matches", {})
        augment_documented_economics(context, events, context["recorded_sale_matches"])
        if sales:
            from hd_sales import combined_realized_gains
            context["realized_gain_reconciliation"] = combined_realized_gains(
                (context.get("realized") or {}).get("documented_realized_gain"), sales, context["recorded_sale_matches"])
        return context
    except Exception:
        LOGGER.exception("HD historical integration context loading failed")
        return unavailable_hd_historical_context(SAFE_UNAVAILABLE_REASON)


def _compact_recorded_sales(summary: Any) -> dict[str, Any] | None:
    if not isinstance(summary, dict) or not summary.get("sale_count"):
        return None
    keys = ("sale_count", "shares_sold", "gross_proceeds", "total_fees", "net_proceeds", "unresolved_basis_sale_count",
            "unresolved_basis_shares", "broker_reported_realized_gain", "reconstructed_realized_gain",
            "basis_verification_status", "by_account")
    compact = {key: summary.get(key) for key in keys}
    compact["proceeds_treatment"] = "recorded_only_not_investable_cash_not_contribution"
    return compact


def compact_hd_historical_context(context: dict[str, Any]) -> dict[str, Any]:
    if not context.get("available"):
        return {"available": False, "reason": (context.get("summary") or {}).get("reason", "No HD historical data imported")}
    economics = context.get("documented_economics", {})
    realized = context.get("realized", {})
    coverage = context.get("coverage", {})
    reconciliation = context.get("reconciliation", {})
    summary = context.get("summary", {})
    market = context.get("market_exposure", {})
    return {
        "available": True,
        "source_bounded": True,
        "espp_employee_contributions": economics.get("espp_employee_contributions"),
        "espp_shares": economics.get("espp_shares"),
        "purchase_discount_benefit": economics.get("espp_purchase_discount_benefit"),
        "documented_realized_gain": realized.get("documented_realized_gain"),
        "basis_coverage_pct": coverage.get("basis_coverage_pct"),
        "origin_coverage_pct": coverage.get("origin_coverage_pct"),
        "historical_live_difference": reconciliation.get("historical_live_difference"),
        "phase3a_status": reconciliation.get("phase3a_status"),
        "current_custody": reconciliation.get("current_custody"),
        "reconciliation_as_of": str(reconciliation.get("as_of_date")) if reconciliation.get("as_of_date") is not None else None,
        "combined_beneficial_shares": (reconciliation.get("current_custody") or {}).get("combined_beneficial_shares"),
        "recorded_sales": _compact_recorded_sales(context.get("recorded_sales")),
        "realized_gain_reconciliation": context.get("realized_gain_reconciliation"),
        "broker_reported_realized_gain": realized.get("broker_reported_realized_gain"),
        "previously_unknown_basis_lot_proceeds": realized.get("previously_unknown_basis_lot_proceeds"),
        "reconstructed_realized_gain": realized.get("reconstructed_realized_gain"),
        "reconstructed_basis": realized.get("february_transfer_lot_basis"),
        "basis_provenance": realized.get("basis_provenance"),
        "remaining_unknown_basis_shares": realized.get("remaining_unknown_basis_shares"),
        "combined_hd_market_value": market.get("combined_hd_market_value"),
        "total_beneficial_portfolio_value": market.get("total_beneficial_portfolio_value"),
        "lifetime_return_status": summary.get("lifetime_return_status"),
        "withheld_metrics": [row.get("metric") for row in context.get("performance_availability", []) if row.get("status") == "WITHHELD"],
        "issue_types": [row.get("issue_type") for row in context.get("issues", []) if isinstance(row, dict)],
        "realized_by_origin": [
            {
                "origin": row.get("origin"),
                "shares_sold": row.get("shares_sold"),
                "documented_realized_gain": row.get("documented_realized_gain"),
                "basis_status": row.get("basis_status"),
                "basis_coverage_pct": row.get("basis_coverage_pct"),
                "provenance_status": row.get("provenance_status"),
            }
            for row in context.get("realized", {}).get("by_origin", [])
        ],
    }


__all__ = [
    "build_hd_historical_integration_context",
    "compact_hd_historical_context",
    "load_hd_historical_integration_context",
    "unavailable_hd_historical_context",
    "SAFE_UNAVAILABLE_REASON",
]
