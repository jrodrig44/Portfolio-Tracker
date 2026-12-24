"""Shared fund look-through and combined sector exposure presenters (v2.3.4).

One presentation of the same underlying evidence for Analysis, Insights and Health, so the tabs cannot disagree. Every status is
distinguished (fully resolved, partially resolved, expired, unavailable, failed, not yet loaded); expired evidence keeps its original
receipt time and is never described as current; no sector is ever manufactured.
"""
from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from display_formatting import eastern_datetime, money, percent_points

STATUS_HELP = ("Fully resolved: every dollar of the fund is mapped to a sector. Partially resolved: some of the fund is not mapped. "
               "Expired: the provider data is older than one hour and is shown with its original time but not used as current. "
               "Unavailable: Yahoo supplies no sector allocation (typical for bond funds). Refresh failed: the last request failed; any "
               "earlier data keeps its original time. Not yet loaded: no sector data has been retrieved yet.")


def render_fund_lookthrough(fund_context: dict[str, Any], table: Callable[..., None], *, intro: str | None = None) -> None:
    """Status per fund, last successful refresh time, resolved exposure and only the MATERIAL unresolved exposure."""
    if intro:
        ui.label(intro).classes("text-sm text-gray-600 dark:text-gray-300 break-words")
    stamp = fund_context.get("last_successful_refresh_at")
    ui.label("Last successful fund sector refresh: " + (eastern_datetime(stamp) if stamp else "none yet")
             + ". Yahoo sector data is renewed automatically after one hour; if a refresh fails the earlier data is kept, labelled with its original time, and never treated as current.").classes("text-sm break-words")
    statuses = fund_context.get("fund_status") or []
    if statuses:
        table([{"ticker": row["ticker"], "fund_type": row["fund_type"], "status": row["status_label"], "market_value": row["market_value"],
                "resolved_value": row["resolved_value"], "unresolved_value": row["unresolved_value"],
                "last_successful_refresh_at": row.get("last_successful_refresh_at") or "", "note": row.get("note") or ""} for row in statuses], "Fund look-through status")
        ui.label(STATUS_HELP).classes("text-xs text-gray-500 dark:text-gray-400 break-words")
    else:
        ui.label("No funds are currently held.").classes("text-sm text-gray-500")
    table(fund_context.get("records", []), "Resolved fund exposure")
    unresolved = fund_context.get("unresolved_records", [])
    if unresolved:
        table(unresolved, "Unresolved fund exposure")
    else:
        ui.label("No material unresolved fund exposure.").classes("text-sm text-gray-600 dark:text-gray-300")


def render_combined_exposure(combined: dict[str, Any], table: Callable[..., None]) -> None:
    """Direct plus fund look-through sector exposure, each dollar counted once, with unresolved amounts kept separate."""
    records = combined.get("records") or []
    if not records and not (combined.get("unresolved") or {}).get("total_unresolved"):
        ui.label("Combined sector exposure is not available yet.").classes("text-sm text-gray-500")
        return
    ui.label(combined.get("basis", "")).classes("text-sm text-gray-600 dark:text-gray-300 break-words")
    table(records, "Combined sector exposure")
    unresolved = combined.get("unresolved") or {}
    table([{"component": "Direct holdings without a sector", "amount": unresolved.get("direct_unclassified", 0.0)},
           {"component": "Fund exposure not resolved to a sector", "amount": unresolved.get("fund_unresolved", 0.0)},
           {"component": "Total unresolved", "amount": unresolved.get("total_unresolved", 0.0), "portfolio_pct": unresolved.get("portfolio_pct", 0.0)}],
          "Unresolved (not assigned to any sector)")
    rec = combined.get("reconciliation") or {}
    if rec:
        verdict = "reconciles to" if rec.get("reconciled") else "DOES NOT reconcile to"
        ui.label(f"Sectors {money(rec.get('sectors_total'))} + unresolved {money(rec.get('unresolved_total'))} {verdict} portfolio value {money(rec.get('portfolio_value'))}.").classes("text-xs text-gray-600 dark:text-gray-300 break-words")
