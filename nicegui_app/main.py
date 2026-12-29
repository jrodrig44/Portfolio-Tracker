"""NiceGUI interface; authoritative calculations and AI presentation stay separate."""
from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
import os
import sys
import uuid
import calendar
import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Literal

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from project_environment import ai_provider_status, initialize_project_environment
from application_metadata import APPLICATION_NAME, APPLICATION_VERSION

ENVIRONMENT_STATUS = initialize_project_environment(PROJECT_ROOT)

from nicegui import app, run, ui
from nicegui import background_tasks
from network_diagnostics import install_client_diagnostics
from nicegui_app.process_lifecycle import (
    SERVER_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
    ShutdownInProgress,
    configure_nicegui_logging,
    REQUIRED_WORKERS,
    lifecycle,
    log_shutdown_stage,
    start_launcher_watchdog,
    start_shutdown_request_watcher,
    write_shutdown_status,
)
from nicegui_app.research_worker_lifecycle import (
    ResearchWorkerStopOutcome,
    start_research_worker,
    stop_research_worker,
)
from nicegui_app.market_refresh_worker import start_market_refresh_worker, stop_market_refresh_worker
from nicegui_app.services.ai_context import AIAnalysisState,ai_options,run_ai_analysis
from nicegui_app.services.integrated_ai import execute_manual_analysis, prepare_snapshot
from portfolio_snapshot import freshness
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService, friendly_eastern_timestamp, resolve_analysis_download, save_successful_analysis_snapshot
from nicegui_app.services.appearance import APPEARANCE_OPTIONS, APPEARANCE_STORAGE_KEY, restore_appearance
from nicegui_app.services.analysis import analysis_package
from nicegui_app.services.analysis_intelligence import build_analysis_intelligence
from nicegui_app.analysis_intelligence_ui import render_metric_verification, render_section_intelligence
from nicegui_app.fund_exposure_ui import render_combined_exposure, render_fund_lookthrough
from nicegui_app.services.configuration import DB_REFRESH_INTERVAL_SECONDS
from nicegui_app.services.exports import YahooExportEnrichmentState,export_package
from nicegui_app.services.formatting import CONFIRM_DIALOG_CARD, DIALOG_CARD, EMPTY_STATE, FULL_WIDTH_CONTROL, HEADER_FOREGROUND, HEADER_ICON_CONTROL, HEADER_PRIMARY_TAB, RESPONSIVE_ACTIONS, RESPONSIVE_CARD_GRID, RICH_OUTPUT_CSS, SAFE_RICH_OUTPUT, SCROLL_TABLE, SNAPSHOT_RICH_OUTPUT, SNAPSHOT_VIEWER_BODY, SNAPSHOT_VIEWER_CARD, SYSTEM_CARD, SYSTEM_CARD_GRID, SYSTEM_LABEL, SYSTEM_PATH_VALUE, SYSTEM_VALUE, TICKER_CHART_BODY, TICKER_CHART_CARD, dividend_seasonality_chart_options, format_count, format_currency, format_field_value, format_percentage, format_score, format_status, format_table_records, human_label
from nicegui_app.services.health import health_package
from portfolio_enhanced_presentation import freshness_label as readable_freshness
from nicegui_app.services.history import history_package
from nicegui_app.services.insights import insights_package
from nicegui_app.services.portfolio_data import DEFAULT_HISTORY_RANGE,HISTORY_RANGE_OPTIONS,portfolio_summary
from nicegui_app.services.page_runtime import PageRefreshGuard, client_is_alive, notify_live_page
from nicegui_app.services.interaction_guard import (
    InteractionGuard,
    available_shares_changed,
    group_by_message,
    holding_changes,
    holding_snapshot,
)
from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
from nicegui_app.services.ui_state import (
    NAVIGATION_AREAS,
    PRIMARY_NAVIGATION_AREAS,
    SECONDARY_NAVIGATION_AREAS,
    PageUIState,
    canonical_navigation,
    invalidate_section_views,
    refresh_view_plan,
    primary_navigation_value,
)
from nicegui_app.services.yahoo import cached_fund_sector_package,clear_market_data_cache,current_market_data,refresh_fund_sector_weights,yahoo_intelligence_package
from nicegui_app.services.ticker_chart import DEFAULT_TICKER_CHART_RANGE, TICKER_CHART_RANGES, load_ticker_chart
from portfolio_holdings_write import ASSET_TYPES, HoldingsWriteService, summarize_contributions
from portfolio_transactions import TransactionService, TransactionValidationError
from decimal import Decimal
from hd_sales import BASIS_METHODS, BASIS_UNRESOLVED, EVENT_LABELS, HDSaleService, HD_ACCOUNT_LABELS, apply_recorded_activity, reconstruct_hd_ownership_with_recorded, load_recorded_hd_events, load_recorded_hd_sales, summarize_recorded_sales
from nicegui_app.services.operations import format_interval, operational_status
from portfolio_research import PortfolioResearchService, research_contexts, research_viewer_record
from portfolio_statement_history import StatementHistoryService, statement_scan_diagnostic_records, statement_verified_display_records
from hd_espp_analytics import analyze_hd_economics
from hd_espp_history import HDESPPHistoryService, transaction_record_type
from hd_ownership import SHARE_TOLERANCE, reconstruct_hd_ownership
from hd_espp_reconciliation import build_hd_phase3a_reconciliation
from hd_espp_lifetime import build_hd_lifetime_economics
from hd_espp_integration import load_hd_historical_integration_context
from hd_espp_evidence import merge_hd_evidence
from shared_data_preparation import prepare_shared_data
from logging_setup import log_event

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORTFOLIO_TRACKER_PORT", "8501"))
STORAGE_SECRET = os.environ.get("NICEGUI_STORAGE_SECRET", "portfolio-tracker-local-appearance-storage")
STATIC_DIR = Path(__file__).resolve().parent / "static"
FAVICON_PATH = STATIC_DIR / "favicon.ico"
APPLE_TOUCH_ICON_PATH = STATIC_DIR / "apple-touch-icon.png"
# Browser favicons, Apple filename probes, and the PWA manifest all stay on the
# Portfolio Tracker origin. Multiple Apple aliases deliberately serve one file;
# relative routes need neither device sniffing nor a separate static service.
APPLE_TOUCH_ICON_ROUTES = (
    "/apple-touch-icon.png",
    "/apple-touch-icon-precomposed.png",
    "/apple-touch-icon-120x120.png",
    "/apple-touch-icon-120x120-precomposed.png",
    "/apple-touch-icon-240x240.png",
    "/apple-touch-icon-240x240-precomposed.png",
    "/apple-touch-icon-152x152.png",
    "/apple-touch-icon-152x152-precomposed.png",
    "/apple-touch-icon-167x167.png",
    "/apple-touch-icon-167x167-precomposed.png",
    "/apple-touch-icon-180x180.png",
    "/apple-touch-icon-180x180-precomposed.png",
)
HOLDING_EDITABLE_FIELDS = (
    "ticker", "shares", "espp_acquired_shares", "amount_invested",
    "annual_div_per_share", "dividend_mode", "regular_biweekly_contribution",
    "espp_contribution_biweekly", "special_contribution", "is_espp",
    "espp_discount", "espp_purchase_frequency_months", "sector", "asset_type",
)
HOLDING_FIELD_LABELS = {
    "ticker": "Ticker", "shares": "Shares", "espp_acquired_shares": "ESPP-Acquired Shares",
    "dividend_mode": "Dividend Mode", "amount_invested": "Amount Invested", "annual_div_per_share": "Annual Div/Share (Manual Override)",
    "regular_biweekly_contribution": "Regular Bi-Weekly Contribution",
    "espp_contribution_biweekly": "ESPP Bi-Weekly Contribution", "special_contribution": "Special Contribution",
    "is_espp": "ESPP Holding", "espp_discount": "ESPP Discount (decimal)",
    "espp_purchase_frequency_months": "ESPP Purchase Frequency (months)", "sector": "Sector", "asset_type": "Asset Type",
}
HOLDING_NUMERIC_FIELDS = set(HOLDING_EDITABLE_FIELDS) - {"ticker", "sector", "asset_type", "is_espp", "dividend_mode"}
HOLDING_NUMERIC_VALUE_PARSER = (
    "params => { const input = String(params.newValue).trim(); "
    "const parsed = Number(input); return input !== '' && Number.isFinite(parsed) ? parsed : params.oldValue; }"
)


@dataclass
class HoldingsSubmissionState:
    """One independent browser-click token for a legitimate Holdings save."""

    token: str | None = None

    def begin_save(self) -> str:
        """Create a new token for each new Save Holdings confirmation.

        The grid save has no relationship to an open or completed sale dialog.
        Retrying a failed Save Holdings call is represented by a new UI action,
        and the existing HoldingsWriteService remains responsible for stale-row
        validation and database-side duplicate protection.
        """
        self.token = uuid.uuid4().hex
        return self.token


@dataclass
class SaleSubmissionState:
    """Stable token and details fingerprint for one logical sale confirmation.

    A token is stable across repeated confirmation/retry attempts only while
    the sale details fingerprint is unchanged.  Material input changes or a
    newly opened dialog create a different token.  A completed token is retired
    by opening a new dialog or changing details.
    """

    token: str
    fingerprint: str | None = None
    committed: bool = False
    sale_date: str = ""

    @classmethod
    def new(cls) -> "SaleSubmissionState":
        return cls(token=uuid.uuid4().hex, sale_date=date.today().isoformat())

    def reset(self) -> None:
        """Retire confirmation state when the holding or transaction details change."""
        self.token = uuid.uuid4().hex
        self.fingerprint = None
        self.committed = False

    def ensure(self, details: dict[str, Any]) -> str:
        normalized = json.dumps(details, sort_keys=True, default=str)
        if self.fingerprint is not None and self.fingerprint != normalized:
            self.token = uuid.uuid4().hex
            self.committed = False
        self.fingerprint = normalized
        return self.token


def stable_holding_identity(row: dict[str, Any]) -> str:
    """Return a stable identity for selector values without exposing database row IDs."""
    identity = str(row.get("holding_identity") or "").strip()
    if identity:
        return identity
    ticker = str(row.get("ticker") or "").strip().upper()
    holding_id = row.get("_holding_id")
    return f"holding:{ticker}:{holding_id}" if holding_id is not None else f"holding:{ticker}"


def eligible_sale_options(holding_rows: list[dict[str, Any]]) -> dict[str, str]:
    """Build alphabetical, readable NiceGUI select options for active holdings."""
    options: dict[str, str] = {}
    for row in sorted(
        holding_rows,
        key=lambda item: str(item.get("ticker") or "").strip().upper(),
    ):
        ticker = str(row.get("ticker") or "").strip().upper()
        shares = float(row.get("shares") or 0)
        if ticker == "HD" or not ticker or shares <= 0:
            continue
        company = str(
            row.get("company_name")
            or row.get("company")
            or row.get("name")
            or ""
        ).strip()
        label = f"{ticker} - {company}" if company else ticker
        options[stable_holding_identity(row)] = label
    return options


install_client_diagnostics(app)
app.on_startup(start_research_worker)
app.on_startup(start_market_refresh_worker)


WORKER_SHUTDOWN_WAIT_SECONDS = 45.0


async def stop_background_workers() -> None:
    """Stop independent workers without blocking NiceGUI's event loop.

    Exactly one caller performs the shutdown: normally the web server's lifespan handler, or the shutdown watcher
    when the web server stalls before reaching that handler. A later caller waits for the first to finish.
    """
    if not lifecycle.claim_worker_shutdown():
        await asyncio.to_thread(lifecycle.wait_worker_shutdown_done, WORKER_SHUTDOWN_WAIT_SECONDS)
        return
    try:
        await _stop_background_workers_once()
    finally:
        lifecycle.mark_worker_shutdown_done()


def stop_background_workers_blocking() -> None:
    """Run the worker shutdown from a non-event-loop thread (the shutdown watcher's fallback)."""
    asyncio.run(stop_background_workers())


def force_web_server_exit() -> None:
    """Ask uvicorn to stop waiting for connections and tasks (what a second Ctrl+C does)."""
    from nicegui.server import Server

    Server.instance.force_exit = True


def describe_web_server_state() -> dict[str, object]:
    """Evidence about what the web server was waiting on when shutdown stalled."""
    from nicegui.server import Server

    server = Server.instance
    state = server.server_state

    def snapshot(collection: object) -> list[object]:
        # The event loop mutates these sets while this runs on another thread; retry instead of failing.
        for _ in range(5):
            try:
                return list(collection)  # type: ignore[call-overload]
            except RuntimeError:
                continue
        return []

    tasks = snapshot(state.tasks)
    return {
        "should_exit": server.should_exit,
        "force_exit": server.force_exit,
        "open_connections": len(snapshot(state.connections)),
        # Coroutine names only: no arguments, locals or request data.
        "running_request_tasks": [getattr(task.get_coro(), "__qualname__", "unknown") for task in tasks[:20]],
        "running_request_task_count": len(tasks),
    }


async def _stop_background_workers_once() -> None:
    log_shutdown_stage("worker_shutdown_started", "Background worker shutdown started")
    outcomes = await asyncio.gather(
        asyncio.to_thread(stop_market_refresh_worker),
        asyncio.to_thread(stop_research_worker),
        return_exceptions=True,
    )
    names = REQUIRED_WORKERS
    failures: list[BaseException] = []
    worker_outcomes: dict[str, str] = {}
    for name, outcome in zip(names, outcomes):
        if isinstance(outcome, BaseException):
            worker_outcomes[name] = "failed"
            lifecycle.record_shutdown_issue(name)
            log_event(
                logging.getLogger("portfolio_tracker"),
                "worker_shutdown_failed",
                "Background worker shutdown raised an exception",
                worker=name,
                error_type=type(outcome).__name__,
            )
            failures.append(outcome)
        elif name == "market_refresh_worker" and outcome is True:
            worker_outcomes[name] = "stopped"
        elif name == "market_refresh_worker" and outcome is False:
            worker_outcomes[name] = "unconfirmed"
            lifecycle.record_shutdown_issue(name)
            log_event(
                logging.getLogger("portfolio_tracker"),
                "worker_shutdown_incomplete",
                "Background worker did not confirm shutdown",
                worker=name,
            )
        elif name == "supplemental_" + "research_worker" and outcome is ResearchWorkerStopOutcome.STOPPED:
            worker_outcomes[name] = "stopped"
        elif name == "supplemental_" + "research_worker" and outcome is ResearchWorkerStopOutcome.FORCE_STOPPED:
            worker_outcomes[name] = "force_stopped"
            lifecycle.record_forced_shutdown(name)
            log_event(
                logging.getLogger("portfolio_tracker"),
                "worker_shutdown_force_stopped",
                "Background worker required forced termination",
                worker=name,
            )
        elif name == "supplemental_" + "research_worker" and outcome is ResearchWorkerStopOutcome.UNCONFIRMED:
            worker_outcomes[name] = "unconfirmed"
            lifecycle.record_shutdown_issue(name)
            log_event(
                logging.getLogger("portfolio_tracker"),
                "worker_shutdown_incomplete",
                "Background worker termination could not be confirmed",
                worker=name,
            )
        else:
            worker_outcomes[name] = "failed"
            lifecycle.record_shutdown_issue(name)
            failures.append(RuntimeError(f"{name} returned an invalid shutdown outcome"))
    for name, outcome in zip(names, outcomes):
        lifecycle.record_worker_termination(
            name,
            outcome is True or outcome in (ResearchWorkerStopOutcome.STOPPED, ResearchWorkerStopOutcome.FORCE_STOPPED),
        )
    if "web_server" in lifecycle.forced_shutdown_stages():
        # The web server stalled and had to be told to stop waiting; the workers themselves stopped normally.
        worker_outcomes["web_server"] = "stalled"
    try:
        if lifecycle.active_operations:
            # A protected operation outlived the drain budget; leave its network session alone.
            log_shutdown_stage(
                "outbound_http_sessions_close_skipped",
                "Not closing the Yahoo HTTP session while a protected operation is still active",
                active_operation_count=lifecycle.active_operations,
            )
        else:
            from nicegui_app.services.yahoo import close_yahoo_sessions

            closed_sessions = await asyncio.to_thread(close_yahoo_sessions)
            log_shutdown_stage(
                "outbound_http_sessions_closed",
                "Closed the Yahoo market-data HTTP session",
                closed_session_count=closed_sessions,
            )
    except Exception as exc:
        log_event(
            logging.getLogger("portfolio_tracker"),
            "outbound_http_session_close_failed",
            "Unable to close the Yahoo market-data HTTP session",
            error_type=type(exc).__name__,
        )
    status_outcome = (
        "failed"
        if failures
        else "unconfirmed"
        if "unconfirmed" in worker_outcomes.values()
        else "forced"
        if "force_stopped" in worker_outcomes.values() or "web_server" in lifecycle.forced_shutdown_stages()
        else "graceful"
    )
    if not write_shutdown_status(status_outcome, worker_outcomes):
        failures.append(RuntimeError("Application shutdown status could not be reported"))
    if failures:
        raise BaseExceptionGroup("One or more Portfolio Tracker workers did not stop cleanly", failures)
    log_event(
        logging.getLogger("portfolio_tracker"),
        "application_shutdown_workers_completed",
        "Portfolio Tracker worker shutdown attempts completed",
        workers=list(names),
        shutdown_outcome=status_outcome,
    )


app.on_shutdown(stop_background_workers)
app.add_static_files("/branding", STATIC_DIR)
app.add_static_file(local_file=FAVICON_PATH, url_path="/favicon.ico")
for icon_route in APPLE_TOUCH_ICON_ROUTES:
    app.add_static_file(local_file=APPLE_TOUCH_ICON_PATH, url_path=icon_route)


@app.get("/healthz", include_in_schema=False)
def health_check() -> dict[str, str]:
    return {"status": "ok"}


def currency(value: Any) -> str:
    return format_currency(value)


def percent(value: Any) -> str:
    return format_percentage(value)


def percent_fraction(value: Any) -> str:
    """A 0-1 ratio (HD coverage) shown as a percentage; values in percentage points use percent()."""
    from display_formatting import percent_fraction as _fraction
    return _fraction(value)


def build_hd_transaction_display_records(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build stable table rows from heterogeneous normalized HD events."""
    records: list[dict[str, Any]] = []
    for row in transactions:
        source_location = row.get("source_location")
        destination_location = row.get("destination_location")
        records.append({
            "date": row.get("transaction_date"),
            "record_type": transaction_record_type(row),
            "type": row.get("transaction_type"),
            "source": row.get("source"),
            "shares": row.get("shares"),
            "amount": row.get("amount"),
            "purchase_price": row.get("purchase_price"),
            "fmv": row.get("fair_market_value"),
            "fees": row.get("fees"),
            "cost_basis": row.get("cost_basis"),
            "transfer_value": row.get("transfer_value"),
            "acquisition_date": row.get("acquisition_date"),
            "settlement_date": row.get("settlement_date"),
            "source_destination": " → ".join(
                str(part) for part in (source_location, destination_location) if part
            ),
            "basis_provenance": row.get("basis_provenance"),
            "transfer_match_id": row.get("transfer_match_id"),
            "status": row.get("status"),
        })
    return records


def metric_cards(items: list[tuple[str, str]], verification=None) -> None:
    """Render existing card values, with optional independent Analysis badges."""
    with ui.element("div").classes(RESPONSIVE_CARD_GRID):
        for label, value in items:
            with ui.card().classes("w-full min-w-0"):
                ui.label(label).classes("text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400")
                ui.label(value).classes("text-xl sm:text-2xl font-semibold break-words")
                if verification and label in verification:
                    render_metric_verification(verification[label])


def detail_cards(items: list[tuple[str, Any]]) -> None:
    with ui.element("div").classes(RESPONSIVE_CARD_GRID):
        for label, value in items:
            with ui.card().classes("w-full min-w-0 py-3"):
                ui.label(label).classes("text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400")
                ui.label(str(value)).classes("text-base font-medium break-words")


def system_detail_cards(items: list[tuple[str, Any, bool]]) -> None:
    with ui.element("div").classes(SYSTEM_CARD_GRID):
        for label, value, is_path in items:
            with ui.card().classes(SYSTEM_CARD):
                ui.label(label).classes(SYSTEM_LABEL)
                ui.label(str(value)).classes(SYSTEM_PATH_VALUE if is_path else SYSTEM_VALUE)


def guidance_text(text: Any) -> None:
    if str(text or "").strip():
        ui.label(str(text).strip()).classes("w-full rounded-lg bg-blue-50 p-3 text-sm leading-relaxed text-blue-900 dark:bg-blue-950 dark:text-blue-100")


def render_financial_changes(audit) -> None:
    """Compact local changes and expandable source evidence; no approval buttons."""
    if not audit:return
    changes=audit['changes']
    source_label='Research supplemented' if any(d['applied'] for d in audit['decisions']) else 'Existing sources retained'
    ui.label(f"{source_label} · annual income change {currency(changes['annual_income']['difference'])} · yield change {changes['weighted_yield_pct']['difference']:+.2f} points · Health change {audit['health_overall']['difference']:+.1f}").classes('text-sm break-words')
    with ui.expansion('Financial sources and research changes').classes('w-full'):
        events=[dict(ticker=d['ticker'],status=d['dividend_event']['status'],verification=d['dividend_event']['verification_status'],effective_date=d['dividend_event']['status_effective_date'],explanation=d['dividend_event']['explanation'],income_difference=d['dividend_event'].get('income_change',{}).get('difference'),comparable_change_percent=d.get('comparable_change_percent')) for d in audit['decisions'] if d.get('dividend_event')]
        if events:
            records_table(events,'Dividend program status and recurring income')
            pending=[dict(ticker=d['ticker'],**r) for d in audit['decisions'] for r in d.get('dividend_event',{}).get('pending_payments',[])]
            records_table(pending,'Previously declared pending payments: separate from recurring and received income')
        records_table(audit['decisions'],'Original and effective financial inputs')
        records_table([dict(component=k,**v) for k,v in audit['health_components'].items()],'Independently calculated Health changes')
        records_table(audit.get('exposure',{}).get('datasets',[]),'Underlying coverage and residuals')
        records_table(audit.get('geographic_exposure',{}).get('records',[]),'Verified fund geographic exposure')
        records_table(audit.get('geographic_exposure',{}).get('funds',[]),'Unresolved fund geography and disclosure dates')
        records_table([dict(status=k,records=v) for k,v in audit.get('source_status_counts',{}).items()],'Evidence freshness and unresolved conflicts')
        records_table(audit.get('coverage',[]),'Research coverage and missing fields')
        records_table(audit.get('supplemental_metrics',[]),'Verified supplemental facts: no unsupported scoring changes')
        records_table(audit.get('distribution_history',{}).get('summaries',[]),'Historical distributions: forward and trailing income remain distinct')
        exposures=audit.get('exposure',{}).get('exposures',[])
        records_table(sorted(exposures,key=lambda r:float(r['combined_value']),reverse=True)[:20],'Material verified direct and indirect exposure')
        for text in audit.get('limitations',[]):ui.label(text).classes('text-sm break-words')


def records_table(records: list[dict[str, Any]], title: str | None = None) -> None:
    if title:
        ui.label(title).classes("text-lg font-semibold mt-3")
    if not records:
        ui.label("No records are available for this section yet.").classes(EMPTY_STATE)
        return
    columns, rows = format_table_records(records)
    if not columns:
        ui.label("No displayable values are available.").classes("text-gray-500 dark:text-gray-400")
        return
    with ui.element("div").classes(SCROLL_TABLE):
        ui.table(columns=columns, rows=rows, pagination=15).classes("w-full min-w-max").props("dense flat bordered")


async def critical_io(name: str, operation: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run one admitted mutation to completion, including its blocking worker."""
    try:
        with lifecycle.critical_operation(name):
            task = asyncio.create_task(run.io_bound(operation, *args, **kwargs))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                # Shielding alone would release the operation context while the
                # executor thread could still be writing to the database.
                while not task.done():
                    try:
                        await asyncio.shield(task)
                    except asyncio.CancelledError:
                        continue
                task.result()
                raise
    except ShutdownInProgress as exc:
        ui.notify(str(exc), type="warning")
        raise


async def current_aggrid_rows(grid: Any) -> list[dict[str, Any]]:
    """Commit the active editor and return the browser's authoritative row data."""
    await grid.run_grid_method("stopEditing")
    rows = await grid.get_client_data(method="all_unsorted")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Holdings grid data could not be read from the browser. Please try again.")
    return rows


def new_holding_grid_row() -> dict[str, Any]:
    return {
        "_holding_id": None, "_grid_key": f"new-{uuid.uuid4().hex}", "ticker": "", "shares": 0.0, "espp_acquired_shares": 0.0,
        "amount_invested": 0.0, "annual_div_per_share": None, "dividend_mode": "automatic",
        "regular_biweekly_contribution": 0.0, "espp_contribution_biweekly": 0.0,
        "special_contribution": 0.0, "is_espp": False, "espp_discount": 0.0,
        "espp_purchase_frequency_months": 6.0, "sector": "", "asset_type": "Stock",
    }


def holding_grid_column_defs() -> list[dict[str, Any]]:
    column_defs: list[dict[str, Any]] = [{"field": "_holding_id", "hide": True}, {"field": "_grid_key", "hide": True}]
    for field in HOLDING_EDITABLE_FIELDS:
        definition: dict[str, Any] = {"field": field, "headerName": HOLDING_FIELD_LABELS[field], "editable": True, "minWidth": 145}
        if field in HOLDING_NUMERIC_FIELDS:
            definition["type"] = "numericColumn"
            definition[":valueParser"] = HOLDING_NUMERIC_VALUE_PARSER
        elif field == "is_espp":
            definition.update({"cellDataType": "boolean", "cellEditor": "agCheckboxCellEditor", "cellRenderer": "agCheckboxCellRenderer"})
        elif field == "asset_type":
            definition.update({"cellEditor": "agSelectCellEditor", "cellEditorParams": {"values": sorted(ASSET_TYPES)}})
        if field == 'dividend_mode':
            definition.update({'cellEditor': 'agSelectCellEditor', 'cellEditorParams': {'values': ['automatic', 'manual']}})
        if field == 'annual_div_per_share':
            definition.pop('editable', None)
            definition[':editable'] = "params => params.data.dividend_mode === 'manual'"
        column_defs.append(definition)
    for field, label in [('effective_annual_div_per_share', 'Resolved Annual Div/Share'), ('dividend_source', 'Dividend Source'), ('dividend_status', 'Dividend Availability'), ('dividend_method', 'Dividend Method')]:
        column_defs.append({'field': field, 'headerName': label, 'editable': False, 'minWidth': 190})
    return column_defs


def release_save_guard(saving: dict[str, bool], button: Any, *, ui_will_be_rebuilt: bool) -> None:
    """Release double-submit protection without touching an element about to be deleted."""
    saving["value"] = False
    if not ui_will_be_rebuilt:
        button.enable()


async def add_aggrid_holding_row(grid: Any) -> dict[str, Any]:
    row = new_holding_grid_row()
    with grid.props.suspend_updates():
        grid.options["rowData"].append(row)
    grid.run_grid_method("applyTransaction", {"add": [row]})
    return row


async def remove_selected_aggrid_rows(grid: Any) -> int:
    selected = await grid.get_selected_rows()
    if selected:
        selected_keys = {row["_grid_key"] for row in selected}
        with grid.props.suspend_updates():
            row_data = grid.options["rowData"]
            for index in range(len(row_data) - 1, -1, -1):
                if row_data[index].get("_grid_key") in selected_keys:
                    del row_data[index]
        grid.run_grid_method("applyTransaction", {"remove": selected})
    return len(selected)


@ui.page("/")
async def index() -> None:
    page_client = ui.context.client

    def notify_page(
        message: Any,
        *,
        notification_type: Literal["positive", "negative", "warning", "info", "ongoing"],
        timeout: int | None = None,
    ) -> None:
        notify_live_page(
            page_client,
            lifecycle,
            message,
            notification_type=notification_type,
            timeout=timeout,
        )

    ui.add_head_html(
        '<link rel="icon" href="/favicon.ico" sizes="any">'
        '<link rel="icon" type="image/png" sizes="16x16" href="/branding/favicon-16x16.png">'
        '<link rel="icon" type="image/png" sizes="32x32" href="/branding/favicon-32x32.png">'
        '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">'
        '<link rel="manifest" href="/branding/site.webmanifest">'
        '<meta name="theme-color" content="#071f4d">'
    )
    ui.colors(primary="#1d4ed8", secondary="#0f766e", accent="#d97706")
    appearance_storage = app.storage.user
    appearance_mode = restore_appearance(appearance_storage)
    ui.dark_mode(value=appearance_mode).bind_value(appearance_storage, APPEARANCE_STORAGE_KEY)
    ui.add_css(RICH_OUTPUT_CSS)
    ui.query("body").classes("overflow-x-hidden")
    holdings: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    ui_state = PageUIState(history_range=DEFAULT_HISTORY_RANGE)
    history_range = ui_state.history_range
    metrics = None
    coordinator = ReadOnlyRefreshCoordinator(market_loader=current_market_data)
    refresh_guard = PageRefreshGuard(lifecycle)
    holdings_writer = HoldingsWriteService(coordinator.portfolio_path)
    transaction_service = TransactionService(coordinator.portfolio_path)
    hd_sale_service = HDSaleService(coordinator.portfolio_path, coordinator.history_path)
    snapshot_service = AIAnalysisSnapshotService(coordinator.portfolio_path)
    statement_service = StatementHistoryService(db_path=coordinator.history_path)
    hd_history_service = HDESPPHistoryService(db_path=coordinator.history_path)
    research_service = PortfolioResearchService(coordinator.portfolio_path)
    yahoo_export_state = YahooExportEnrichmentState()
    loaded = {name: False for name in NAVIGATION_AREAS}
    ai_context_stale = {"value": False}
    from investor_profile import InvestorProfileService
    profile_service = InvestorProfileService(coordinator.portfolio_path)
    profile_revision = {"value": profile_service.load()}

    # ---- v2.3.3 interaction protection (one set of these per browser session) -------------------------
    # Dialogs are hosted here, outside every section area, so a section rebuild can never delete one.
    # While any interaction protects a section, invalidate_sections() defers (and coalesces) its rebuild.
    interaction_guard = InteractionGuard()
    render_lock = asyncio.Lock()
    data_listeners: dict[str, Callable[[], Any]] = {}
    section_state: dict[str, dict[str, Any]] = {}
    dialog_host = ui.element("div").classes("hidden")

    def notify_data_listeners() -> None:
        """Let open dialogs react to refreshed cached data (material changes), without rebuilding anything."""
        for listener in list(data_listeners.values()):
            try:
                listener()
            except Exception as exc:  # a dialog's review hook must never break a refresh
                log_event(logging.getLogger("portfolio_tracker"), "dialog_data_listener_failed",
                          "Open dialog could not review refreshed data", error_type=type(exc).__name__)

    async def apply_pending_refreshes() -> None:
        """Apply, once, the refreshes deferred behind interactions that have now ended."""
        if not client_is_alive(page_client, lifecycle) or post_save["depth"]:
            return  # a save in progress re-schedules this when it finishes
        for names, message in group_by_message(interaction_guard.release_ready()):
            await invalidate_sections(names, message)

    def schedule_pending_refreshes() -> None:
        if interaction_guard.pending:
            background_tasks.create(apply_pending_refreshes(), name="apply-pending-refreshes")

    post_save = {"depth": 0}

    @contextmanager
    def post_save_refresh():
        """A save that performs its own invalidation holds back the generic flush, then releases anything left.

        The dialog's close schedules a flush; without this the flush and the save's own refresh would rebuild the
        same sections twice. Entries not covered by the save's invalidation stay pending and are scheduled on exit,
        so a deferred refresh is never lost.
        """
        post_save["depth"] += 1
        try:
            yield
        finally:
            post_save["depth"] -= 1
            if post_save["depth"] == 0:
                schedule_pending_refreshes()

    def end_interaction(token: int | None) -> None:
        if interaction_guard.end(token):
            schedule_pending_refreshes()

    @contextmanager
    def managed_dialog(kind: str):
        """A dialog owned by the page (never by a refreshable section) that registers as an interaction.

        The interaction starts when the dialog opens and ends on every close path (Save, Cancel, Escape,
        backdrop click) because it follows the dialog's server-side value.
        """
        with dialog_host:
            dialog = ui.dialog()
        state: dict[str, Any] = {"token": None}

        def on_state(event: Any) -> None:
            if event.value:
                if not interaction_guard.is_active(state["token"]):
                    state["token"] = interaction_guard.begin(f"dialog:{kind}")
                return
            data_listeners.pop(dialog.id, None)
            end_interaction(state["token"])
            state["token"] = None
            try:  # remove the closed dialog after its close animation; never while a handler may still use it
                asyncio.get_running_loop().call_later(3.0, lambda: dialog.delete() if not dialog.value else None)
            except RuntimeError:
                pass

        dialog.on_value_change(on_state)
        with dialog:
            yield dialog

    def register_dialog_listener(dialog: Any, listener: Callable[[], Any]) -> None:
        data_listeners[dialog.id] = listener

    def capture_expansions(container: Any) -> dict[str, list[bool]]:
        found: dict[str, list[bool]] = {}
        for element in container.descendants():
            if isinstance(element, ui.expansion):
                found.setdefault(str(element.props.get("label", "")), []).append(bool(element.value))
        return found

    def restore_expansions(container: Any, saved: dict[str, list[bool]]) -> None:
        seen: dict[str, int] = {}
        for element in container.descendants():
            if isinstance(element, ui.expansion):
                label = str(element.props.get("label", ""))
                index = seen.get(label, 0)
                seen[label] = index + 1
                values = saved.get(label) or []
                if index < len(values) and bool(element.value) != values[index]:
                    element.set_value(values[index])

    async def read_scroll() -> float | None:
        try:
            return await page_client.run_javascript("window.scrollY", timeout=2.0)
        except Exception:
            return None

    async def write_scroll(position: float | None) -> None:
        if position:
            try:
                await page_client.run_javascript(f"window.scrollTo(0, {float(position)})", timeout=2.0)
            except Exception:
                pass
    # Only approved child containers refresh after AI completion. Excluded
    # section controls, expansion state and Yahoo content are never rebuilt.
    analysis_ai = dict(dirty=True,containers={},summary=None,package=None,hd_context=None,revision=None)
    insights_ai = dict(dirty=True,containers={},hd_context=None,revision=None)
    health_ai = dict(revision=None,enrichment_revision=None)

    def open_investor_profile() -> None:
        from investor_profile import InvestorProfileService, ProfileDraft, FIELDS, validate_profile
        service = InvestorProfileService(coordinator.portfolio_path)
        try:
            editor = ProfileDraft(service)
            draft = editor.values
            profile_baseline = {"value": dict(draft)}
        except Exception:
            ui.notify('Investor profile could not be loaded.', type='negative')
            return
        with managed_dialog("investor-profile") as dialog, ui.card().classes('w-full max-w-xl max-h-[90vh] overflow-y-auto'):
            ui.label('Investor Profile').classes('text-xl font-semibold')
            ui.label('Blank fields remain unavailable. Saving preserves the previous assessment; run AI manually to update it.').classes('text-sm text-gray-500')
            controls = {}
            with ui.column().classes('w-full gap-3'):
                controls['primary_goal'] = ui.textarea('Investment objective', value=draft['primary_goal'] or '').classes('w-full').props('maxlength=1000 counter autogrow rows=3 data-testid=profile-objective')
                controls['risk_tolerance'] = ui.select(['Conservative', 'Moderate', 'Aggressive'], label='Risk tolerance', value=draft['risk_tolerance']).classes('w-full').props('clearable')
                for field, label, maximum in (
                    ('investment_horizon_years', 'Investment horizon (years)', 100),
                    ('regular_biweekly_contribution', 'Regular biweekly contribution ($)', 1000000),
                    ('espp_biweekly_contribution', 'ESPP biweekly contribution ($)', 1000000),
                    ('espp_discount_pct', 'ESPP discount (%)', 100)):
                    controls[field] = ui.number(label, value=draft[field], min=1 if field=='investment_horizon_years' else 0, max=maximum).classes('w-full')
                controls['employer_stock_ticker'] = ui.input('Employer stock ticker', value=draft['employer_stock_ticker']).classes('w-full')
            ui.label('Regular contributions set the projection and Snowball budget. Per-holding allocations remain editable in Holdings. ESPP stays separate.').classes('text-sm text-gray-500')
            review_note = ui.label("").classes("text-sm text-red-700 dark:text-red-300 break-words")
            review_note.set_visibility(False)

            def profile_changed_elsewhere() -> bool:
                """Another session saved the profile after this dialog opened: never overwrite it silently."""
                try:
                    current = dict(service.load())
                except Exception:
                    return False
                if current == profile_baseline["value"]:
                    return False
                profile_baseline["value"] = current
                review_note.set_text(
                    "The Investor Profile was saved in another session while you were editing. Your entries are unchanged and "
                    "nothing was overwritten. Review them against the current saved profile, then press Save again to replace it."
                )
                review_note.set_visibility(True)
                return True

            register_dialog_listener(dialog, profile_changed_elsewhere)

            async def save_profile():
                if profile_changed_elsewhere():
                    ui.notify("The profile changed elsewhere; review your entries and press Save again.", type="warning")
                    return
                try:
                    values = validate_profile({key: controls[key].value for key in FIELDS})
                except ValueError as exc:
                    ui.notify(str(exc), type='warning')
                    return
                save_button.disable()
                try:
                    await critical_io('investor_profile_save', editor.save, values)
                except Exception:
                    ui.notify('Investor profile could not be saved.', type='negative')
                    save_button.enable()
                    return
                with post_save_refresh():
                    dialog.close()
                    profile_revision['value'] = profile_service.load()
                    ai_context_stale['value'] = True
                    analysis_ai['dirty'] = True
                    await invalidate_sections(('Portfolio Analysis', 'Portfolio Insights', 'Portfolio Health', 'AI Analysis'), 'Investor profile changed; previous AI assessment may be outdated. Run AI manually to update it.')
                ui.notify('Investor profile saved. Previous AI assessment may be outdated.', type='positive')
            with ui.row().classes('w-full flex-wrap justify-end'):
                ui.button('Cancel', on_click=dialog.close).props('flat').classes('min-h-11')
                save_button = ui.button('Save', on_click=save_profile).classes('min-h-11')
        dialog.open()

    def open_hd_sale_dialog(initial_type: str = "Partial sale") -> None:
        """One simple HD transaction dialog for both custodians.

        Sales need only account, execution date, shares, price and net proceeds; fees and
        remaining balances are calculated.  Settlement date, itemized fees, sold-lot basis
        and remaining cost are optional.  The preview comes from the same service that
        validates the save, so the dialog cannot promise something the service refuses.
        Sale proceeds are history only: never investable cash or future contributions.
        """
        from decimal import Decimal as _D
        state = SaleSubmissionState.new()
        saving = {"value": False}
        TYPES = ["Partial sale", "Complete sale", "ESPP purchase", "Dividend reinvestment", "Cash dividend",
                 "Transfer between accounts", "Documented balance reconciliation"]
        EVENT_KEY = {"ESPP purchase": "ESPP_PURCHASE", "Dividend reinvestment": "DIVIDEND_REINVESTMENT",
                     "Cash dividend": "CASH_DIVIDEND", "Transfer between accounts": "TRANSFER",
                     "Documented balance reconciliation": "BALANCE_RECONCILIATION"}

        def plain(value: Any) -> str:
            return "N/A" if value is None else format(_D(str(value)).normalize(), "f")

        def usd(value: Any) -> str:
            return "N/A" if value is None else currency(float(value))

        def text(control: Any) -> str:
            return str(control.value or "").strip()

        with managed_dialog("hd-transaction") as dialog, ui.card().classes(DIALOG_CARD):
            ui.label("Record HD Transaction").classes("text-xl font-semibold")
            ui.label(
                "A sale reduces only the selling account (and combined ownership once). Sale proceeds are "
                "recorded in Transactions only; they never become investable cash or future contributions."
            ).classes("text-sm text-gray-600 dark:text-gray-300")
            kind = ui.select(TYPES, value=initial_type if initial_type in TYPES else TYPES[0], label="Transaction type").classes(FULL_WIDTH_CONTROL)
            account = ui.select({key: label for key, label in HD_ACCOUNT_LABELS.items()}, value=None, label="Selling account").classes(FULL_WIDTH_CONTROL)
            counter = ui.select({key: label for key, label in HD_ACCOUNT_LABELS.items()}, value=None, label="To account").classes(FULL_WIDTH_CONTROL)
            with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 gap-2"):
                trade = ui.input("Execution date", value=date.today().isoformat()).props("inputmode=numeric placeholder=YYYY-MM-DD").classes(FULL_WIDTH_CONTROL)
                shares = ui.input("Shares sold").props("inputmode=decimal").classes(FULL_WIDTH_CONTROL)
                price = ui.input("Sale price per share").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                net = ui.input("Net proceeds").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                gross_dividend = ui.input("Gross dividend").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                fee_total = ui.input("Fees").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                amount = ui.input("Amount").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                unit_price = ui.input("Purchase price per share").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                market_price = ui.input("Market price (optional)").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                settle = ui.input("Settlement date (optional)").props("inputmode=numeric placeholder=YYYY-MM-DD").classes(FULL_WIDTH_CONTROL)
                record_date = ui.input("Dividend record date (optional)").props("inputmode=numeric placeholder=YYYY-MM-DD").classes(FULL_WIDTH_CONTROL)
            sell_all_button = ui.button("Use all available shares", icon="select_all").props("outline").classes("w-full sm:w-auto")
            fee_panel = ui.expansion("Itemized fees (optional)", icon="receipt_long").classes("w-full")
            with fee_panel:
                with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 gap-2"):
                    fee_inputs = {
                        "commission": ui.input("Commission").props("inputmode=decimal prefix=$"),
                        "exchange_commission": ui.input("Exchange commission").props("inputmode=decimal prefix=$"),
                        "payment_fee": ui.input("Payment fee").props("inputmode=decimal prefix=$"),
                        "other_fees": ui.input("Other fees").props("inputmode=decimal prefix=$"),
                    }
                    for control in fee_inputs.values():
                        control.classes(FULL_WIDTH_CONTROL)
            basis_panel = ui.expansion("Cost basis (optional)", icon="calculate").classes("w-full")
            with basis_panel:
                ui.label("Leave blank when unknown: the sale is still recorded, no gain is claimed, and remaining cost is shown as unresolved.").classes("text-xs text-gray-500")
                sold_basis = ui.input("Cost basis of the shares sold").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
                basis_method = ui.select({"RECONSTRUCTED": "Reconstructed from documented lots/statements", "BROKER_REPORTED": "Broker-reported (a broker document states the realized gain)"}, value="RECONSTRUCTED", label="Basis source").classes(FULL_WIDTH_CONTROL)
                remaining_cost = ui.input("Remaining invested cost (if shares remain)").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
            notes_input = ui.input("Notes (optional)").classes(FULL_WIDTH_CONTROL)
            preview_box = ui.column().classes("w-full gap-1")
            liquidate = ui.checkbox("Treat the remaining fractional shares as fully liquidated (audited adjustment).", value=False)
            liquidate.set_visibility(False)
            duplicate_ack = ui.checkbox("This is a separate transaction identical to one already recorded.", value=False)
            duplicate_ack.set_visibility(False)
            confirmed = ui.checkbox("I confirm this HD transaction.", value=False)
            review_note = ui.label("").classes("text-sm text-red-700 dark:text-red-300 break-words")
            review_note.set_visibility(False)
            shown = {"available": None}  # HD shares available in the selected account when the user last saw the preview
            confirmed.on_value_change(lambda event: review_note.set_visibility(False) if event.value else None)

            def is_sale() -> bool:
                return kind.value in ("Partial sale", "Complete sale")

            def sync_fields(_event: Any = None) -> None:
                k = str(kind.value)
                sale = is_sale()
                account.props(f'label="{"Selling account" if sale else "From account" if k == "Transfer between accounts" else "Account"}"')
                counter.set_visibility(k == "Transfer between accounts")
                for control, visible in (
                    (shares, k != "Cash dividend"), (price, sale), (net, sale), (gross_dividend, k == "Dividend reinvestment"),
                    (fee_total, k == "Dividend reinvestment"), (amount, k in ("ESPP purchase", "Dividend reinvestment", "Cash dividend")),
                    (unit_price, k in ("ESPP purchase", "Dividend reinvestment")), (market_price, k == "ESPP purchase"),
                    (settle, k in ("Partial sale", "Complete sale", "ESPP purchase", "Dividend reinvestment")),
                    (record_date, k == "Dividend reinvestment"),
                    (fee_panel, sale), (basis_panel, sale), (sell_all_button, sale),
                ):
                    control.set_visibility(visible)
                shares.props(f'label="{"Shares sold" if sale else "Documented balance (shares)" if k.startswith("Documented") else "Shares"}"')
                amount.props(f'label="{"Employee contribution" if k == "ESPP purchase" else "Reinvested amount" if k == "Dividend reinvestment" else "Dividend amount"}"')
                trade.props(f'label="{"As-of date" if k.startswith("Documented") else "Reinvestment (acquisition) date" if k == "Dividend reinvestment" else "Execution date"}"')

            def available_now() -> Any:
                if not account.value:
                    return None
                try:
                    result = hd_sale_service.preview(account=account.value, trade_date=text(trade) or date.today().isoformat(),
                                                     shares="0", price="1", net_proceeds="0")
                    return result.get("available_shares")
                except Exception:
                    return None

            def use_all() -> None:
                available = available_now()
                if available is None:
                    ui.notify("Select the selling account first.", type="warning")
                    return
                shares.set_value(plain(available))

            sell_all_button.on_click(use_all)

            def sale_args() -> dict[str, Any]:
                return dict(
                    account=account.value, trade_date=text(trade), settlement_date=text(settle) or None,
                    shares=text(shares) or "0", price=text(price) or "0", net_proceeds=text(net) or "0",
                    fees={name: text(control) for name, control in fee_inputs.items()},
                    sold_basis=text(sold_basis) or None, basis_method=str(basis_method.value) if text(sold_basis) else None,
                    remaining_cost=text(remaining_cost) or None, confirm_full_liquidation=bool(liquidate.value),
                    acknowledge_possible_duplicate=bool(duplicate_ack.value),
                )

            def event_args() -> dict[str, Any]:
                k = str(kind.value)
                return dict(
                    event_type=EVENT_KEY[k], account=account.value, event_date=text(trade),
                    shares=text(shares) or None, unit_price=text(unit_price) or None, amount=text(amount) or None,
                    gross_amount=text(gross_dividend) or None, fees=text(fee_total) or None,
                    market_price=text(market_price) or None, counter_account=counter.value,
                    settlement_date=text(settle) or None, record_date=text(record_date) or None,
                    acknowledge_possible_duplicate=bool(duplicate_ack.value),
                )

            def required_filled() -> bool:
                k = str(kind.value)
                if not account.value or not text(trade):
                    return False
                if is_sale():
                    return all(text(c) for c in (shares, price, net))
                if k == "Cash dividend":
                    return bool(text(amount))
                if k == "Transfer between accounts":
                    return bool(counter.value) and bool(text(shares))
                if k == "Documented balance reconciliation":
                    return bool(text(shares))
                return bool(text(shares)) and bool(text(amount))

            def refresh_preview() -> None:
                shown["available"] = available_now()
                preview_box.clear()
                with preview_box:
                    if not account.value:
                        ui.label("Select the account to see its available HD shares.").classes("text-sm text-gray-500")
                        confirm_button.disable()
                        return
                    ready = required_filled()
                    try:
                        result = hd_sale_service.preview(**sale_args()) if is_sale() else hd_sale_service.preview_event(**event_args()) if ready else None
                        if result is None:
                            result = hd_sale_service.preview(account=account.value, trade_date=text(trade) or date.today().isoformat(), shares="0", price="1", net_proceeds="0")
                    except Exception as exc:
                        ui.label(str(exc)).classes("text-red-600 dark:text-red-400")
                        confirm_button.disable()
                        return
                    with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1"):
                        if is_sale() or not ready:
                            ui.label(f"Available in {result['account_label']}: {plain(result.get('available_shares'))} shares").classes("font-semibold")
                        if ready and is_sale() and result.get("gross_proceeds") is not None:
                            ui.label(f"Gross proceeds: {usd(result.get('gross_proceeds'))}")
                            ui.label(f"Total fees (gross - net): {usd(result.get('total_fees'))}")
                            remaining = result.get("remaining_account_shares")
                            if remaining is not None and remaining >= 0:
                                ui.label(f"Remaining in {result['account_label']}: {plain(remaining)} shares")
                                ui.label(f"Remaining combined HD shares: {plain(result.get('remaining_combined_shares'))}")
                                state_text = {"LIQUIDATED": "zero (fully liquidated)", "OWNER_PROVIDED": "owner-provided", "DERIVED": "derived from sold basis"}.get(result.get("remaining_cost_state"), "unresolved")
                                if result.get("combined_after") is not None:
                                    ui.label(f"Remaining invested cost: {usd(result.get('cost_after')) if result.get('remaining_cost_state') != 'UNRESOLVED' else 'unresolved'} ({state_text})")
                            if result.get("realized_gain") is not None:
                                ui.label(f"Realized gain/loss ({result.get('basis_method', '').replace('_', ' ').lower()}): {usd(result['realized_gain'])}")
                        elif ready and not is_sale():
                            ui.label(f"{result['event_label']} - {result['account_label']}").classes("font-semibold")
                            ui.label(f"{result['account_label']} after: {plain(result['merrill_after'] if result['account'] == 'Merrill' else result['equate_after'])} shares")
                            ui.label(f"Combined HD shares: {plain(result.get('combined_after'))}")
                            if result.get("holding_cost_delta"):
                                ui.label(f"Invested amount added: {usd(result['holding_cost_delta'])}")
                    if not ready:
                        ui.label("Enter the required fields to see the full preview.").classes("text-sm text-gray-500")
                    blocking = list(result.get("blocking") or []) if ready else []
                    for message in blocking:
                        ui.label(message).classes("text-red-600 dark:text-red-400 text-sm")
                    liquidate.set_visibility(bool(is_sale() and result.get("residual_candidate")))
                    duplicate_ack.set_visibility(bool(result.get("possible_duplicate_ids")))
                    for message in (result.get("warnings") or []) if ready else []:
                        ui.label(message).classes("text-amber-700 dark:text-amber-300 text-xs")
                    if ready and not blocking:
                        confirm_button.enable()
                    else:
                        confirm_button.disable()

            def review_available() -> str | None:
                """Explain (and require re-confirmation of) a material change in the shares available to this entry.

                Ordinary market-price movement never reaches this check: only custody/holdings facts are compared.
                """
                if saving["value"] or not account.value:
                    return None
                message = available_shares_changed(shown["available"], available_now())
                if message:
                    confirmed.set_value(False)
                    state.reset()
                    refresh_preview()  # re-baselines on the current shares
                    review_note.set_text(f"{message} Your entries were kept and nothing was saved. Review the updated preview, then confirm again.")
                    review_note.set_visibility(True)
                return message

            register_dialog_listener(dialog, review_available)

            def on_change(_event: Any = None) -> None:
                if saving["value"]:
                    return
                confirmed.set_value(False)
                state.reset()
                refresh_preview()

            def on_kind_change(_event: Any = None) -> None:
                sync_fields()
                if str(kind.value) == "Complete sale" and account.value and not text(shares):
                    use_all()
                on_change()

            kind.on_value_change(on_kind_change)
            for control in (account, counter, trade, settle, record_date, shares, price, net, gross_dividend, fee_total, amount, unit_price,
                            market_price, sold_basis, basis_method, remaining_cost, liquidate, duplicate_ack, *fee_inputs.values()):
                control.on_value_change(on_change)

            async def commit() -> None:
                if saving["value"]:
                    return
                if not confirmed.value:
                    ui.notify("Confirm the transaction before recording it.", type="warning")
                    return
                if review_available():
                    ui.notify("Available HD shares changed while you were entering this transaction; review it and confirm again.", type="warning")
                    return
                saving["value"] = True
                confirm_button.disable()
                try:
                    if is_sale():
                        details = sale_args()
                        token = state.ensure(details)
                        sale_note = text(notes_input)
                        result = await critical_io(
                            "hd_sale_commit", hd_sale_service.record_sale, **details, notes=sale_note,
                            confirmed=True, submission_token=token)
                        ident = result["transaction_id"]
                    else:
                        details = event_args()
                        token = state.ensure(details)
                        result = await critical_io(
                            "hd_event_commit", hd_sale_service.record_event, **details, notes=text(notes_input),
                            confirmed=True, submission_token=token)
                        ident = result["event_id"]
                    state.committed = True
                    ui.notify(f"HD transaction recorded: {ident}", type="positive")
                    dialog.close()
                    try:
                        await refresh_after_holding_write()
                    except Exception:
                        ui.notify("HD transaction recorded. Portfolio refresh failed; use Refresh Data to reload.", type="warning", timeout=0)
                except Exception as exc:
                    ui.notify(str(exc), type="negative", timeout=0)
                    saving["value"] = False
                    refresh_preview()

            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                ui.button("Cancel", on_click=dialog.close).props("outline").classes("w-full sm:w-auto min-h-11")
                confirm_button = ui.button("Confirm HD Transaction", icon="sell", on_click=commit).classes("w-full sm:w-auto min-h-11")
            sync_fields()
            refresh_preview()
        dialog.open()

    def open_hd_remaining_cost_dialog() -> None:
        """Owner-provided remaining HD invested cost (resolves an unresolved remaining basis)."""
        with managed_dialog("hd-remaining-cost") as dialog, ui.card().classes(DIALOG_CARD):
            ui.label("Remaining HD invested cost").classes("text-xl font-semibold")
            ui.label("Enter the cost basis of the HD shares you still own. It is stored as owner-provided.").classes("text-sm text-gray-600 dark:text-gray-300")
            value = ui.input("Remaining invested cost").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
            note = ui.input("Source / reference (optional)").classes(FULL_WIDTH_CONTROL)
            ok = ui.checkbox("I confirm this amount.", value=False)

            async def save() -> None:
                if not ok.value:
                    ui.notify("Confirm the amount before saving.", type="warning")
                    return
                try:
                    await critical_io("hd_remaining_cost", hd_sale_service.set_remaining_cost, str(value.value or "").strip(),
                                      source_note=str(note.value or ""), confirmed=True)
                    ui.notify("Remaining HD cost recorded.", type="positive")
                    dialog.close()
                    await refresh_after_holding_write()
                except Exception as exc:
                    ui.notify(str(exc), type="negative", timeout=0)

            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                ui.button("Cancel", on_click=dialog.close).props("outline").classes("w-full sm:w-auto min-h-11")
                ui.button("Save", icon="check", on_click=save).classes("w-full sm:w-auto min-h-11")
        dialog.open()

    def open_hd_basis_dialog(transaction_id: str) -> None:
        """Attach documented sold-lot basis to an unresolved HD sale."""
        with managed_dialog("hd-basis") as dialog, ui.card().classes(DIALOG_CARD):
            ui.label("Reconcile HD sold-lot basis").classes("text-xl font-semibold")
            ui.label(
                "Enter only basis that a brokerage document reports or that you reconstructed from documented lots. "
                "Broker-reported and reconstructed gains are kept separate."
            ).classes("text-sm text-gray-600 dark:text-gray-300")
            basis = ui.input("Cost basis of the shares sold").props("inputmode=decimal prefix=$").classes(FULL_WIDTH_CONTROL)
            method = ui.select({"RECONSTRUCTED": "Reconstructed from documented lots/statements", "BROKER_REPORTED": "Broker-reported (a broker document states the realized gain)"}, value="RECONSTRUCTED", label="Basis source type").classes(FULL_WIDTH_CONTROL)
            note = ui.input("Document / evidence reference").classes(FULL_WIDTH_CONTROL)
            ok = ui.checkbox("I confirm this basis is documented.", value=False)

            async def save() -> None:
                if not ok.value:
                    ui.notify("Confirm the basis before saving.", type="warning")
                    return
                try:
                    await critical_io("hd_basis_reconcile", hd_sale_service.reconcile_basis, transaction_id,
                                      cost_basis_sold=str(basis.value or "").strip(), method=str(method.value),
                                      source_note=str(note.value or ""), confirmed=True)
                    ui.notify("Sold-lot basis recorded.", type="positive")
                    dialog.close()
                    await refresh_after_holding_write()
                except Exception as exc:
                    ui.notify(str(exc), type="negative", timeout=0)

            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                ui.button("Cancel", on_click=dialog.close).props("outline").classes("w-full sm:w-auto min-h-11")
                ui.button("Save basis", icon="check", on_click=save).classes("w-full sm:w-auto min-h-11")
        dialog.open()

    def open_shared_sale_dialog(initial_identity: str | None = None) -> None:
        """Open the one sale dialog used by Holdings and Transactions.

        The dialog is initialized from the authoritative in-memory holdings
        snapshot, while every confirmation revalidates the database identity,
        shares, and cost basis. Selection changes retire all prior inputs and
        create a new logical submission state.
        """
        options = eligible_sale_options(holdings)
        if not options:
            ui.notify("No eligible holdings are available for sale.", type="warning")
            return

        def live_price(row: dict[str, Any]) -> float:
            """Latest market price from the refreshed metrics; the stored row price is only a fallback."""
            ticker = str(row.get("ticker") or "").strip().upper()
            if metrics is not None and ticker:
                try:
                    match = metrics[metrics["ticker"].astype(str).str.strip().str.upper() == ticker]
                    if len(match):
                        live = float(match.iloc[0].get("current_price") or 0)
                        if live > 0:
                            return live
                except Exception:
                    pass
            return float(row.get("current_price") or 0)

        def selected_holding(identity: object) -> dict[str, Any] | None:
            key = str(identity or "").strip()
            return next(
                (
                    row for row in holdings
                    if stable_holding_identity(row) == key
                ),
                None,
            )

        if initial_identity is not None and initial_identity not in options:
            ui.notify("The requested holding is no longer available. Select a valid stock.", type="warning")
        selected_identity = initial_identity if initial_identity in options else None
        sale_state = SaleSubmissionState.new()

        with managed_dialog("sale") as dialog, ui.card().classes(DIALOG_CARD):
            ui.label("Record Sale").classes("text-xl font-semibold")
            ui.label("Estimated calculations are not verified tax-lot reporting.").classes(
                "text-sm text-amber-700 dark:text-amber-300"
            )
            ticker_select = ui.select(
                options,
                value=selected_identity,
                label="Stock / Ticker",
                with_input=True,
            ).classes(FULL_WIDTH_CONTROL)
            shares_input = ui.number(
                "Shares sold", value=0, min=0, step=0.000000001
            ).classes(FULL_WIDTH_CONTROL)
            price_input = ui.number(
                "Sale price per share", value=0, min=0, step=0.01
            ).classes(FULL_WIDTH_CONTROL)
            proceeds_input = ui.number(
                "Cash proceeds received", value=0, min=0, step=0.01
            ).classes(FULL_WIDTH_CONTROL)
            reset_button = ui.button(
                "Reset to Calculated Amount",
                icon="restart_alt",
            ).props("outline").classes("w-full sm:w-auto")
            holding_info = ui.column().classes("w-full grid grid-cols-1 sm:grid-cols-2 gap-2")
            override_label = ui.label(
                "Calculated from sale price and quantity."
            ).classes("text-xs text-gray-500")
            preview = ui.column().classes("w-full gap-1")
            review_note = ui.label("").classes("text-sm text-red-700 dark:text-red-300 break-words")
            review_note.set_visibility(False)
            confirmed = ui.checkbox("I confirm this sale.", value=False)
            confirmed.on_value_change(lambda event: review_note.set_visibility(False) if event.value else None)
            manual_override = {"value": False}
            suppress_event = {"value": False}
            saving = {"value": False}

            def reset_dialog_for_selection() -> None:
                """Clear all transaction-specific state after a security change."""
                if saving["value"]:
                    return
                manual_override["value"] = False
                suppress_event["value"] = True
                shares_input.set_value(0)
                price_input.set_value(0)
                proceeds_input.set_value(0)
                suppress_event["value"] = False
                confirmed.set_value(False)
                override_label.set_text("Calculated from sale price and quantity.")
                sale_state.reset()

            def current_row() -> dict[str, Any] | None:
                return selected_holding(ticker_select.value)

            def refresh_preview() -> None:
                preview.clear()
                row = current_row()
                if row is None:
                    with preview:
                        ui.label("Select an active holding to preview the sale.").classes(
                            "text-sm text-gray-500"
                        )
                    return
                ticker = str(row.get("ticker") or "").strip().upper()
                shares_before = float(row.get("shares") or 0)
                cost_before = float(row.get("cost_basis") or row.get("amount_invested") or 0)
                current_price = live_price(row)
                annual_income = float(row.get("annual_income") or row.get("annualized_income") or 0)
                annual_per_share = annual_income / shares_before if shares_before > 0 else 0.0
                sold = float(shares_input.value or 0)
                price = float(price_input.value or 0)
                net = float(proceeds_input.value or 0) if manual_override["value"] else sold * price
                if not manual_override["value"]:
                    suppress_event["value"] = True
                    proceeds_input.set_value(max(0.0, net))
                    suppress_event["value"] = False
                try:
                    impact = transaction_service.preview_sale(
                        int(row["_holding_id"]),
                        shares_sold=sold,
                        sale_price=price,
                        net_proceeds=net,
                        full_position=sold == shares_before,
                    )
                except Exception as exc:
                    with preview:
                        ui.label(str(exc)).classes("text-red-600 dark:text-red-400")
                    return

                shares_after = float(impact["shares_after"])
                cost_after = float(impact["cost_basis_after"])
                avg_before = cost_before / shares_before if shares_before else 0
                avg_after = cost_after / shares_after if shares_after else 0
                market_before = current_price * shares_before if current_price > 0 else None
                market_after = current_price * shares_after if current_price > 0 else None
                unrealized_before = market_before - cost_before if market_before is not None else None
                unrealized_after = market_after - cost_after if market_after is not None else None
                annual_after = annual_per_share * shares_after
                monthly_before = annual_income / 12
                monthly_after = annual_after / 12

                with preview:
                    ui.label(f"{ticker} before and after").classes("font-semibold")
                    ui.label(
                        f"Shares: {format_count(shares_before)} -> {format_count(shares_after)}"
                    )
                    ui.label(
                        f"Amount invested: {currency(cost_before)} -> {currency(cost_after)}"
                    )
                    ui.label(
                        f"Average cost: {currency(avg_before)} -> {currency(avg_after)}"
                    )
                    ui.label(
                        f"Market value: "
                        f"{currency(market_before) if market_before is not None else 'N/A'} -> "
                        f"{currency(market_after) if market_after is not None else 'N/A'}"
                    )
                    ui.label(
                        f"Unrealized gain/loss: "
                        f"{currency(unrealized_before) if unrealized_before is not None else 'N/A'} -> "
                        f"{currency(unrealized_after) if unrealized_after is not None else 'N/A'}"
                    )
                    ui.label(
                        f"Annual income: {currency(annual_income)} -> {currency(annual_after)}"
                    )
                    ui.label(
                        f"Monthly income: {currency(monthly_before)} -> {currency(monthly_after)}"
                    )
                    ui.separator()
                    ui.label(f"Gross proceeds: {currency(float(impact['gross_proceeds']))}")
                    ui.label(f"Actual proceeds: {currency(float(impact['net_proceeds']))}")
                    ui.label(
                        f"Unclassified proceeds adjustment: "
                        f"{currency(float(impact['proceeds_adjustment']))}"
                    )
                    ui.label(
                        f"Estimated cost basis sold: "
                        f"{currency(float(impact['cost_basis_sold']))}"
                    )
                    ui.label(
                        f"Estimated realized gain/loss: "
                        f"{currency(float(impact['realized_gain_loss']))}"
                    )
                    if impact["realized_return_pct"] is None:
                        ui.label("Estimated realized return: N/A")
                    else:
                        ui.label(
                            f"Estimated realized return: "
                            f"{percent(float(impact['realized_return_pct']))}"
                        )

            def refresh_holding_info() -> None:
                holding_info.clear()
                row = current_row()
                if row is None:
                    return
                ticker = str(row.get("ticker") or "").strip().upper()
                company = str(
                    row.get("company_name") or row.get("company") or row.get("name") or ""
                ).strip()
                shares = float(row.get("shares") or 0)
                cost = float(row.get("cost_basis") or row.get("amount_invested") or 0)
                price = live_price(row)
                market = shares * price if price > 0 else None
                with holding_info:
                    ui.label(f"Ticker: {ticker}")
                    ui.label(f"Company: {company or 'Unavailable'}")
                    ui.label(f"Shares owned: {format_count(shares)}")
                    ui.label(f"Amount invested: {currency(cost)}")
                    ui.label(f"Average cost: {currency(cost / shares if shares else 0)}")
                    ui.label(f"Current market price: {currency(price) if price > 0 else 'N/A'}")
                    ui.label(f"Current market value: {currency(market) if market is not None else 'N/A'}")

            def reset_proceeds() -> None:
                if saving["value"]:
                    return
                manual_override["value"] = False
                confirmed.set_value(False)
                sale_state.reset()
                refresh_preview()
                override_label.set_text("Calculated from sale price and quantity.")

            def on_manual_override(_event: Any) -> None:
                if suppress_event["value"] or saving["value"]:
                    return
                manual_override["value"] = True
                confirmed.set_value(False)
                sale_state.reset()
                override_label.set_text("Manual override active; reset to calculated amount to resynchronize.")
                refresh_preview()

            def on_calculated_input_change(_event: Any) -> None:
                if saving["value"]:
                    return
                confirmed.set_value(False)
                sale_state.reset()
                refresh_preview()

            baseline = {"value": holding_snapshot(selected_holding(selected_identity))}

            def review_holding() -> list[str]:
                """Compare the holding with what the user was shown; refresh displayed values in place.

                Only shares and amount invested are material. A market-price move refreshes the displayed
                price/value but keeps every entered field and the confirmation.
                """
                if saving["value"]:
                    return []
                row = current_row()
                changes = holding_changes(baseline["value"], holding_snapshot(row))
                refresh_holding_info()
                refresh_preview()
                if changes:
                    baseline["value"] = holding_snapshot(row)
                    confirmed.set_value(False)
                    sale_state.reset()
                    review_note.set_text("This holding changed while the sale was being entered. " + " ".join(changes)
                                         + " Your entries were kept and nothing was saved. Review the updated preview, then confirm again.")
                    review_note.set_visibility(True)
                return changes

            register_dialog_listener(dialog, review_holding)

            def on_selection_change(_event: Any) -> None:
                reset_dialog_for_selection()
                refresh_holding_info()
                refresh_preview()
                baseline["value"] = holding_snapshot(current_row())
                review_note.set_visibility(False)

            ticker_select.on_value_change(on_selection_change)
            shares_input.on_value_change(on_calculated_input_change)
            price_input.on_value_change(on_calculated_input_change)
            proceeds_input.on_value_change(on_manual_override)
            reset_button.on_click(reset_proceeds)

            refresh_holding_info()
            refresh_preview()

            async def commit_sale() -> None:
                if saving["value"]:
                    return
                if not confirmed.value:
                    ui.notify("Confirm the sale before recording it.", type="warning")
                    return
                if review_holding():
                    ui.notify("The holding changed while you were entering this sale; review it and confirm again.", type="warning")
                    return
                row = current_row()
                if row is None:
                    ui.notify("Select an active holding.", type="negative")
                    return
                sold = float(shares_input.value or 0)
                price = float(price_input.value or 0)
                net = (
                    float(proceeds_input.value or 0)
                    if manual_override["value"]
                    else sold * price
                )
                details = {
                    "holding_identity": stable_holding_identity(row),
                    "ticker": str(row.get("ticker") or "").strip().upper(),
                    "sale_date": sale_state.sale_date,
                    "shares_sold": sold,
                    "sale_price": price,
                    "net_proceeds": net,
                    "destination": "securities",
                    "explicit_fees": 0,
                    "broker_cost_basis": None,
                    "full_position": sold == float(row.get("shares") or 0),
                    "notes": "",
                }
                saving["value"] = True
                ticker_select.disable()
                shares_input.disable()
                price_input.disable()
                proceeds_input.disable()
                reset_button.disable()
                try:
                    token = sale_state.ensure(details)
                    result = await critical_io(
                        "sale_commit",
                        transaction_service.sell,
                        int(row["_holding_id"]),
                        sale_date=sale_state.sale_date,
                        shares_sold=sold,
                        sale_price=price,
                        net_proceeds=net,
                        destination="securities",
                        explicit_fees=0,
                        broker_cost_basis=None,
                        notes="",
                        confirmed=True,
                        full_position=sold == float(row.get("shares") or 0),
                        submission_token=token,
                        expected_identity=stable_holding_identity(row),
                        expected_shares=float(row.get("shares") or 0),
                        expected_cost_basis=float(row.get("cost_basis") or row.get("amount_invested") or 0),
                    )
                    sale_state.committed = True
                    ui.notify(
                        f"Sale recorded successfully: {result['transaction_id']}",
                        type="positive",
                    )
                    dialog.close()
                    try:
                        await refresh_after_holding_write()
                    except Exception as refresh_exc:
                        log_event(
                            logging.getLogger("portfolio_tracker"),
                            "sale_refresh_failed",
                            "Sale committed but portfolio refresh failed",
                            transaction_id=str(result["transaction_id"]),
                            error_type=type(refresh_exc).__name__,
                        )
                        ui.notify(
                            "Sale recorded successfully. Portfolio refresh failed."
                            " Use Refresh Data to reload your portfolio.",
                            type="warning",
                            timeout=0,
                        )
                except Exception as exc:
                    ui.notify(str(exc), type="negative", timeout=0)
                    saving["value"] = False
                    ticker_select.enable()
                    shares_input.enable()
                    price_input.enable()
                    proceeds_input.enable()
                    reset_button.enable()

            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                ui.button(
                    "Cancel", on_click=dialog.close
                ).props("outline").classes("w-full sm:w-auto")
                ui.button(
                    "Confirm Sale", icon="sell", on_click=commit_sale
                ).classes("w-full sm:w-auto")
        dialog.open()

    async def render_hd_espp_history() -> None:
        if loaded["HD / ESPP History"]:
            return
        area = areas["HD / ESPP History"]
        area.clear()
        # This page consumes the same normalized evidence merge as Analysis so
        # custody reconciliation cannot diverge between the two surfaces.
        raw_state = await run.io_bound(hd_history_service.state)
        state = await run.io_bound(merge_hd_evidence, raw_state)
        recorded_hd_sales = await run.io_bound(load_recorded_hd_sales, coordinator.portfolio_path)
        recorded_hd_events = await run.io_bound(load_recorded_hd_events, coordinator.portfolio_path)
        if recorded_hd_sales or recorded_hd_events:
            # Owner-recorded activity is applied to custody once and never double-counts a matching statement row.
            state = apply_recorded_activity(state, recorded_hd_sales, recorded_hd_events)
        summary = state["summary"]
        live_hd_shares = next((row.get("shares") for row in holdings if str(row.get("ticker", "")).upper() == "HD"), None)
        ownership = reconstruct_hd_ownership_with_recorded(state["transactions"], live_hd_shares, state["transfer_lots"])
        ownership_summary = ownership.summary
        current_hd_price = next((row.get("current_price") for row in holdings if str(row.get("ticker", "")).upper() == "HD"), None)
        analytics = analyze_hd_economics(state["transactions"], ownership, live_hd_shares, current_hd_price)
        phase3a = build_hd_phase3a_reconciliation(state["transactions"], state["transfer_lots"], state.get("documents", []), state.get("position_checkpoints", []), ownership, live_hd_shares)
        lifetime = build_hd_lifetime_economics(state["transactions"], ownership, analytics, phase3a, live_hd_shares, current_hd_price)
        with area:
            ui.label("HD / ESPP History").classes("text-2xl font-semibold")
            if recorded_hd_sales:
                sale_summary = summarize_recorded_sales(recorded_hd_sales)
                ui.label("Recorded HD sales (owner-entered, applied to custody once)").classes("text-lg font-semibold")
                metric_cards([
                    ("Sales recorded", format_count(sale_summary["sale_count"])),
                    ("Shares sold", format(sale_summary["shares_sold"].normalize(), "f")),
                    ("Net proceeds (not cash)", currency(float(sale_summary["net_proceeds"]))),
                    ("Total fees", currency(float(sale_summary["total_fees"]))),
                    ("Sold-lot basis", "Unresolved" if sale_summary["unresolved_basis_sale_count"] else "Resolved"),
                ])
                for item in recorded_hd_sales:
                    match = state.get("recorded_sale_matches", {}).get(item["transaction_id"], {}).get("status", "PENDING_STATEMENT")
                    ui.label(
                        f"{item['execution_date']} · {HD_ACCOUNT_LABELS.get(item['account'], item['account'])} · "
                        f"{format(Decimal(str(item['shares'])).normalize(), 'f')} sh · net {currency(float(item['net_proceeds']))} · "
                        f"basis {item['basis_status'].lower()} · statement match: {match.lower()}"
                    ).classes("text-sm break-words")
            ui.label("Local transaction reconstruction only. Live HD quantity, cost basis, portfolio history, and forward contribution assumptions remain authoritative and unchanged.").classes("text-sm text-gray-600 dark:text-gray-300")
            metric_cards([
                ("Employee ESPP Contributions", currency(analytics.espp_summary["total_employee_contributions"])),
                ("ESPP Shares Purchased", str(analytics.espp_summary["total_espp_shares"])),
                ("Weighted Avg ESPP Purchase Price", currency(analytics.espp_summary["weighted_average_purchase_price"])),
                ("Purchase Discount Benefit", currency(analytics.discount_summary["total_discount_value"])),
                ("DRIP Cash Reinvested", currency(analytics.drip_summary["total_net_reinvested"])),
                ("DRIP Shares Acquired", str(analytics.drip_summary["total_drip_shares"])),
                ("Documented Cash Dividends", currency(analytics.dividend_summary["total_documented_cash_dividends"])),
                ("Known-Basis Realized Gain", currency(analytics.realized_summary["documented_realized_gain"])),
            ])
            if ownership_summary["reconciliation_status"] == "DIFFERENCE_REQUIRES_REVIEW":
                _diff = ownership_summary.get("reconciliation_difference")
                _gap_text = "" if _diff is None else f" Documentation coverage gap: the imported statements contain no acquisition record for {format(abs(_diff).normalize(), 'f')} shares that were held at some point (opening balances and transfers from before or outside the imported history). This affects only lot-level history and lifetime return metrics; current ownership, value, income, cost basis and future purchases come from checkpoint-reconciled custody and are unaffected."
                ui.label("Historical analytics are based on documented reconstructed transactions, and the statement lots cannot be tied to the live HD holding, so lifetime/open-position return metrics are intentionally withheld." + _gap_text).classes("rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100")
            ui.label(f"Reconciliation: {ownership_summary['reconciliation_status'].replace('_', ' ').title()}").classes("text-sm font-medium")
            ui.separator()
            ui.label("HD / ESPP Economics").classes("text-xl font-semibold")
            ui.label("Source-bounded historical economics only. No synthetic return history, no Yahoo lookups, and no tax or lifetime-return claims are produced here.").classes("text-sm text-gray-600 dark:text-gray-300")
            ui.label(f"ESPP Contribution Reconciliation: {analytics.reconciliation['contribution_reconciliation_status'].replace('_', ' ').title()} · DRIP Reconciliation: {analytics.reconciliation['drip_reconciliation_status'].replace('_', ' ').title()}").classes("text-sm font-medium")
            metric_cards([
                ("ESPP Contributions", currency(summary["total_espp_contributions"])),
                ("ESPP Shares", str(summary["total_espp_shares"])),
                ("DRIP Shares", str(summary["total_drip_shares"])),
                ("Dividends Reinvested", currency(summary["total_dividends_reinvested"])),
                ("Shares Transferred", str(summary["total_shares_transferred"])),
                ("Shares Sold", str(summary["total_shares_sold"])),
                ("Documents", str(summary["documents"])),
                ("Unresolved", str(summary["issues"])),
            ])
            if current_hd_price is not None or live_hd_shares is not None:
                ui.label("Current Snapshot").classes("text-lg font-semibold")
                metric_cards([
                    ("Current HD Price", currency(current_hd_price) if current_hd_price is not None else "Unavailable"),
                    ("Live HD Shares", str(live_hd_shares) if live_hd_shares is not None else "Unavailable"),
                    ("Current HD Market Value", currency(analytics.current_snapshot["current_hd_market_value"]) if analytics.current_snapshot["current_hd_market_value"] is not None else "Unavailable"),
                ])
            ui.label("Coverage").classes("text-lg font-semibold")
            metric_cards([
                ("Total Shares Sold", str(analytics.coverage["total_shares_sold"])),
                ("Shares With Documented Basis", str(analytics.coverage["shares_with_documented_basis"])),
                ("Shares Without Documented Basis", str(analytics.coverage["shares_without_documented_basis"])),
                ("Basis Share Coverage", percent_fraction(analytics.coverage["share_basis_coverage_pct"])),
                ("Proceeds Coverage", percent_fraction(analytics.coverage["proceeds_coverage_pct"])),
                ("Known-Origin Sold Shares", str(analytics.coverage["known_origin_sold_shares"])),
                ("Unresolved-Origin Sold Shares", str(analytics.coverage["unresolved_origin_sold_shares"])),
                ("Origin Coverage", percent_fraction(analytics.coverage["origin_coverage_pct"])),
            ])
            ui.label("ESPP Purchase Economics").classes("text-lg font-semibold")
            records_table(analytics.per_purchase_discount, "ESPP Purchase Economics")
            ui.label("DRIP Economics").classes("text-lg font-semibold")
            records_table(analytics.drip_detail, "DRIP Economics")
            ui.label("Documented Realized Gain").classes("text-lg font-semibold")
            records_table(analytics.realized_detail, "Documented Realized Gain")
            ui.label("Realized Gain by Origin").classes("text-lg font-semibold")
            records_table(analytics.realized_by_origin.get("records", []), "Realized Gain by Origin")
            if analytics.issues:
                records_table([{"issue": issue} for issue in analytics.issues], "Analytics Issues")
            import_status = ui.label("").classes("text-sm")
            importing = {"value": False}
            async def import_hd_statements() -> None:
                if importing["value"]:
                    return
                importing["value"] = True
                import_button.disable()
                import_status.set_text("Importing local HD statements…")
                rebuilt = False
                try:
                    result = await critical_io("hd_espp_import", hd_history_service.import_statements)
                    ui.notify(f"Rebuilt {result['inserted']} unique HD transactions from {result['documents']} documents.", type="positive")
                    loaded["HD / ESPP History"] = False
                    await render_hd_espp_history()
                    rebuilt = True
                except Exception as exc:
                    import_status.set_text(f"HD statement import failed: {exc}")
                    ui.notify("HD statement import failed; live portfolio data was not changed.", type="negative")
                finally:
                    importing["value"] = False
                    if not rebuilt:
                        import_button.enable()
            import_button = ui.button("Import HD Statements", icon="document_scanner", on_click=import_hd_statements).classes("w-full sm:w-auto min-h-11")
            ui.separator()
            ui.label("Historical Ownership Reconstruction").classes("text-xl font-semibold")
            ui.label("Derived deterministically from normalized statement transactions. Custody transfers do not change economic ownership; the live portfolio quantity is shown read-only for reconciliation.").classes("text-sm text-gray-600 dark:text-gray-300")
            metric_cards([
                ("ESPP Acquired", str(ownership_summary["total_espp_shares"])),
                ("DRIP Acquired", str(ownership_summary["total_drip_shares"])),
                ("Restricted Acquired", str(ownership_summary["total_restricted_shares"])),
                ("Other / Unknown", str(ownership_summary["total_other_unknown_shares"])),
                ("Total Sold", str(ownership_summary["total_shares_sold"])),
                ("Known Open Lots", str(ownership_summary["known_open_lot_shares"])),
                ("Unresolved Sold Offset", str(ownership_summary["unresolved_sold_lot_shares"])),
                ("Reconstructed Remaining", str(ownership_summary["reconstructed_remaining_shares"])),
                ("Live HD Shares", str(ownership_summary["live_hd_shares"] if ownership_summary["live_hd_shares"] is not None else "Unavailable")),
                ("Difference", str(ownership_summary["reconciliation_difference"] if ownership_summary["reconciliation_difference"] is not None else "Unavailable")),
            ])
            ui.label(f'Reconciliation: {ownership_summary["reconciliation_status"].replace("_", " ").title()}').classes("text-sm font-medium")
            ui.label(f'Lot ledger: {ownership_summary["lot_ledger_status"].replace("_", " ").title()}').classes("text-sm font-medium")
            ui.separator()
            ui.label("Historical → Live Reconciliation").classes("text-xl font-semibold")
            metric_cards([
                ("Historical Reconstructed Shares", str(phase3a.summary["historical_reconstructed_shares"])),
                ("Live HD Shares", str(phase3a.summary["live_hd_shares"] if phase3a.summary["live_hd_shares"] is not None else "Unavailable")),
                ("Difference", str(phase3a.summary["raw_historical_live_difference"] if phase3a.summary["raw_historical_live_difference"] is not None else "Unavailable")),
                ("Latest Documented Position", str(phase3a.summary["latest_documented_checkpoint_date"] or "Unavailable")),
                ("Last Fully Reconciled Position", str(phase3a.summary["last_fully_reconciled_date"] or "Unavailable")),
                ("Unresolved Sold Shares", str(phase3a.summary["unresolved_sold_shares"])),
                ("Coverage Status", str(phase3a.summary["phase3a_status"]).replace("_", " ").title()),
            ])
            records_table(phase3a.share_bridge, "Historical-to-Live Share Bridge")
            records_table(phase3a.coverage_timeline, "Statement Coverage / Custody Timeline")
            records_table(phase3a.custody_timeline, "Documented Custody Movements")
            records_table(phase3a.checkpoint_reconciliation, "HD Position Checkpoint Reconciliation")
            records_table(phase3a.surviving_lots, "Surviving Lots / Difference Audit")
            if phase3a.issues:
                records_table(phase3a.issues, "Phase 3A Reconciliation Issues")
            ui.separator()
            ui.label("Lifetime Documented Economics").classes("text-xl font-semibold")
            ui.label("Source-bounded documented economics only. Complete lifetime total return, IRR, XIRR, CAGR, and reconstructed-lot current unrealized return remain gated by reconciliation coverage.").classes("text-sm text-gray-600 dark:text-gray-300")
            metric_cards([
                ("Employee ESPP Contributions", currency(lifetime.summary["total_employee_cash_contributed"])),
                ("ESPP Purchase Discount Benefit", currency(lifetime.summary["espp_purchase_discount_benefit"])),
                ("Documented DRIP Dividends", currency(lifetime.drip_lifetime["total_gross_dividend"])),
                ("Documented Cash Dividends", currency(lifetime.dividend_lifetime["total_documented_cash_dividends"])),
                ("Documented Sale Proceeds", currency(lifetime.sales_lifetime["aggregate_documented_sale_proceeds"])),
                ("Known-Basis Realized Gain", currency(lifetime.sales_lifetime["documented_realized_gain"])),
                ("Open Economic Acquisition Cash", currency(lifetime.open_economic_cost["open_lot_economic_cash"])),
                ("Lifetime Return Status", str(lifetime.summary["lifetime_total_return_status"]).title()),
            ])
            records_table(lifetime.cash_flows, "Documented Cash Flow Ledger")
            records_table(lifetime.performance_gating, "Performance Availability / Coverage")
            records_table(lifetime.realized_by_origin, "Lifetime Realized Economics by Origin")
            if lifetime.issues:
                records_table(lifetime.issues, "Phase 3B Lifetime Economics Issues")
            records_table(ownership.origin_breakdown, "Share Origin Breakdown")
            records_table(state["transfer_lots"], "Normalized Custody Transfer Lot Details")
            open_lots = [lot.display() for lot in ownership.lots if lot.remaining_shares > SHARE_TOLERANCE]
            records_table(open_lots, "Documented Lot Balances Before Unresolved-Sale and Precision Offsets")
            records_table([lot.display() for lot in ownership.sold_lots], "Realized Lot Provenance")
            if ownership.issues:
                records_table([{"issue": issue} for issue in ownership.issues], "Ownership Reconstruction Issues")
            ui.separator()
            display = build_hd_transaction_display_records(state["transactions"])
            records_table(display, "Normalized HD Transactions")
            if state["issues"]:
                records_table(state["issues"], "Review Issues")
        loaded["HD / ESPP History"] = True

    with ui.left_drawer(value=False, bordered=True).classes("w-[min(86vw,20rem)]") as navigation_drawer:
        with ui.row().classes("w-full items-center justify-between gap-2 px-1"):
            ui.label("More sections").classes("text-lg font-semibold")
            ui.button(icon="close", on_click=lambda: navigation_drawer.set_value(False)).props("flat round aria-label='Close navigation menu'")
        ui.separator()
        drawer_buttons = {
            name: ui.button(name).props("flat no-caps align=left").classes("w-full min-h-11 justify-start")
            for name in SECONDARY_NAVIGATION_AREAS
        }

    with ui.header().classes("flex-wrap items-center gap-2 shadow-sm px-2 sm:px-4"):
        with ui.row().classes("items-center gap-2 shrink-0"):
            menu_button = ui.button(icon="menu", on_click=navigation_drawer.toggle).props("flat round color=white aria-label='More sections'").classes(HEADER_ICON_CONTROL)
            menu_button.tooltip("More sections")
            ui.label(APPLICATION_NAME).classes(f"{HEADER_FOREGROUND} text-base sm:text-xl font-semibold whitespace-nowrap")
            ui.label(f"v{APPLICATION_VERSION}").classes(f"{HEADER_FOREGROUND} text-xs opacity-75 whitespace-nowrap")
        primary_tabs = ui.tabs(value=primary_navigation_value(ui_state.selected_navigation)).classes(f"{HEADER_FOREGROUND} order-3 md:order-none w-full md:w-auto md:flex-1 min-w-0").props("dense no-caps align=justify active-color=white indicator-color=accent")
        primary_labels = {
            "Holdings": "Holdings",
            "Portfolio Analysis": "Analysis",
            "Portfolio Insights": "Insights",
            "Portfolio Health": "Health",
        }
        with primary_tabs:
            primary_tab_objects = {
                name: ui.tab(name=name, label=primary_labels[name]).classes(f"{HEADER_PRIMARY_TAB} min-w-0 px-1 sm:px-3 text-xs sm:text-sm")
                for name in PRIMARY_NAVIGATION_AREAS
            }
        secondary_active_label = ui.label("").classes(f"{HEADER_FOREGROUND} hidden lg:block text-xs rounded bg-white/20 px-2 py-1")
        ui.button(icon="person", on_click=open_investor_profile).props("flat round color=white aria-label=\"Investor Profile\"").classes(HEADER_ICON_CONTROL).tooltip("Investor Profile")
        system_button = ui.button(icon="settings").props("flat round color=white aria-label='System status and settings'").classes(HEADER_ICON_CONTROL)
        system_button.tooltip("System status and settings")
    with ui.column().classes("w-full max-w-screen-2xl mx-auto p-2 sm:p-4 gap-4"):
        with ui.row().classes("w-full flex-wrap items-center gap-2"):
            spinner = ui.spinner(size="lg")
            status = ui.label("Loading portfolio and history from read-only databases…").classes("grow text-sm break-words")
            refresh_button = ui.button("Refresh Data", icon="refresh").classes("min-h-11")
            # Adjacent, wrapping toolbar actions stay accessible on every tab.
            global_ai_button = ui.button("Run AI Analysis", icon="auto_awesome").classes("min-h-11 w-full sm:w-auto")
            ai_progress_label = ui.label("").classes("w-full text-sm break-words")
            research_status_label = ui.label("").classes("w-full text-xs text-gray-600 dark:text-gray-300 break-words")
            def refresh_research_status() -> None:
                """Read persisted source status only; never retrieve on a UI timer."""
                from financial_research import summary_text
                try:
                    saved_research=snapshot_service.load()
                    metadata=(saved_research.metadata or {}) if saved_research else {}
                    research_text = summary_text(metadata.get('current_research') or metadata.get('research'))
                    from financial_source_resolution import adjustments_enabled
                    if adjustments_enabled():
                        research_text = research_text.replace('Evidence only; portfolio values and Health scores are unchanged.', 'Eligible validated evidence may supplement calculations; see the current financial change summary.')
                    research_status_label.set_text(research_text)
                except Exception:
                    research_status_label.set_text('Public-source research: saved status unavailable; portfolio calculations remain available.')
            refresh_research_status()
        with ui.tab_panels(value=ui_state.selected_navigation).classes("w-full") as section_panels:
            areas: dict[str, Any] = {}
            for name in NAVIGATION_AREAS:
                with ui.tab_panel(name):
                    areas[name] = ui.column().classes("w-full gap-3")

    holdings_ctl: dict[str, Any] = {}
    ai_protection: dict[str, Any] = {"token": None, "focused": False}

    async def refresh_holdings_live_in_place() -> None:
        """Update calculated Holdings values while unsaved grid edits stay untouched."""
        live = holdings_ctl.get("live")
        if live is not None and interaction_guard.is_active(holdings_ctl.get("token")):
            live()

    def render_holdings() -> None:
        """Render the production-style single-grid holdings workflow."""
        area = areas["Holdings"]
        # A full rebuild is only reached when no editor is protecting this section (Save, Discard, first load).
        interaction_guard.end(holdings_ctl.get("token"))
        data_listeners.pop("holdings-editor", None)
        holdings_ctl.clear()
        area.clear()
        # Keep all persisted editor rows so reopening preserves identity and saves
        # cannot interpret hidden historical positions as deletions.
        from portfolio_derived import is_active_holding
        display_holdings = [row for row in (metrics.to_dict(orient="records") if metrics is not None else holdings) if is_active_holding(row)]
        summary = portfolio_summary(display_holdings)
        from portfolio_dividends import dividend_mode
        resolved_by_id = {r.get('_holding_id'): r for r in display_holdings}
        editor_rows = []
        for stored in holdings:
            editor_rows.append({
                "_holding_id": stored["_holding_id"],
                "_grid_key": f"existing-{stored['_holding_id']}",
                **{field: stored.get(field, "") for field in HOLDING_EDITABLE_FIELDS},
                "dividend_mode": dividend_mode(stored),
                **{field: resolved_by_id.get(stored['_holding_id'], {}).get(field) for field in ('effective_annual_div_per_share', 'dividend_source', 'dividend_status', 'dividend_method')},
                "espp_contribution_biweekly": stored.get("espp_biweekly_contribution", stored.get("espp_contribution_biweekly", 0.0)),
                "is_espp": bool(stored.get("espp_enabled", stored.get("is_espp", False))),
            })
        column_defs = holding_grid_column_defs()
        with area:
            ui.label("Holdings").classes("text-2xl font-semibold")
            ui.label("Manage Holdings").classes("text-xl font-semibold")
            ui.label("Dividends update automatically. Select manual only for an intentional annual override (including zero); select automatic to restore provider resolution.").classes("text-gray-500 dark:text-gray-400")
            ui.label("Add, edit, or remove rows, then click Save when finished.").classes("text-gray-500 dark:text-gray-400")
            ui.label("Closed positions remain in this editor. To reopen one, edit its existing Shares and Amount Invested, then Save.").classes("text-gray-500 dark:text-gray-400")
            ui.label("HD rows are normalized on Save: regular/special contributions are zero, ESPP is enabled with a 15% discount and six-month cadence, and a non-positive ESPP contribution uses $100.").classes("w-full rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100")
            grid = ui.aggrid({
                "columnDefs": column_defs,
                "rowData": editor_rows,
                ":getRowId": "params => params.data._grid_key",
                "defaultColDef": {"resizable": True, "sortable": True},
                "rowSelection": {"mode": "multiRow"},
                "stopEditingWhenCellsLoseFocus": True,
            }).classes("w-full h-96")
            saving = {"value": False}
            holdings_submission = HoldingsSubmissionState()
            # The rows the grid was loaded from. Save compares the database to THIS snapshot, not to whatever
            # a later refresh cached, so a change made elsewhere while editing is detected instead of absorbed.
            baseline_rows = [dict(row) for row in holdings]
            holdings_ctl.update(token=None, baseline=baseline_rows)

            def review_external_changes() -> None:
                if not interaction_guard.is_active(holdings_ctl.get("token")):
                    return
                from portfolio_holdings_write import _editable_comparison_values
                before = {int(r["_holding_id"]): _editable_comparison_values(r) for r in baseline_rows if r.get("_holding_id") not in (None, "")}
                now = {int(r["_holding_id"]): _editable_comparison_values(r) for r in holdings if r.get("_holding_id") not in (None, "")}
                if before != now:
                    changed = sorted({int(k) for k in set(before) | set(now) if before.get(k) != now.get(k)})
                    edit_notice.set_text(
                        f"Holdings changed in the database while you were editing ({len(changed)} row(s)). Your edits are kept "
                        "and nothing was overwritten. Save will refuse to apply them over the changed rows; use "
                        "Discard unsaved edits to reload the current data, then re-enter what is still needed."
                    )
                    edit_notice.classes(replace="text-sm text-red-700 dark:text-red-300 break-words")

            def mark_editing(_event: Any = None) -> None:
                if not interaction_guard.is_active(holdings_ctl.get("token")):
                    holdings_ctl["token"] = interaction_guard.begin("holdings-editor", "Holdings")
                    data_listeners["holdings-editor"] = review_external_changes
                    edit_notice.set_text("Unsaved edits are protected: refreshes update the calculated values below but never this grid.")
                    edit_notice.classes(replace="text-sm text-amber-700 dark:text-amber-300 break-words")
                    edit_notice.set_visibility(True)
                    discard_button.set_visibility(True)
                review_external_changes()

            async def discard_edits() -> None:
                """Explicit user action: drop unsaved edits and reload the current data."""
                interaction_guard.end(holdings_ctl.get("token"))
                interaction_guard.discard(("Holdings",))
                loaded["Holdings"] = False
                await refresh_section("Holdings")
                schedule_pending_refreshes()

            grid.on("cellValueChanged", mark_editing)

            async def add_grid_row() -> None:
                await add_aggrid_holding_row(grid)
                mark_editing()

            async def remove_grid_rows() -> None:
                removed = await remove_selected_aggrid_rows(grid)
                if not removed:
                    ui.notify("Select one or more grid rows to remove.", type="warning")
                else:
                    mark_editing()

            async def save_grid() -> None:
                if saving["value"]:
                    return
                saving["value"] = True
                save_button.disable()
                try:
                    client_rows = await current_aggrid_rows(grid)
                    result = await critical_io(
                        "holdings_save",
                        holdings_writer.save_grid,
                        client_rows,
                        expected_rows=baseline_rows,
                        # Holdings save tokens are independent of every Sale dialog
                        # token. Each legitimate Save action gets a fresh token.
                        submission_token=holdings_submission.begin_save(),
                    )
                except ShutdownInProgress:
                    release_save_guard(saving, save_button, ui_will_be_rebuilt=False)
                except Exception as exc:
                    ui.notify(str(exc), type="negative", timeout=0)
                    release_save_guard(saving, save_button, ui_will_be_rebuilt=False)
                else:
                    result = result or {"added": 0, "updated": 0, "deleted": 0}
                    ui.notify(f"Holdings saved: {result['added']} added, {result['updated']} updated, {result['deleted']} removed.", type="positive")
                    release_save_guard(saving, save_button, ui_will_be_rebuilt=True)
                    interaction_guard.end(holdings_ctl.get("token"))  # saved: nothing left to protect
                    data_listeners.pop("holdings-editor", None)
                    await refresh_after_holding_write()

            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                ui.button("Add Row", icon="add", on_click=add_grid_row).classes("w-full sm:w-auto min-h-11")
                ui.button("Remove Selected Rows", icon="delete", color="negative", on_click=remove_grid_rows).classes("w-full sm:w-auto min-h-11")
                save_button = ui.button("Save Holdings", icon="save", on_click=save_grid).classes("w-full sm:w-auto min-h-11")
            ui.label("Removed rows are not deleted from the database until you click Save Holdings.").classes("text-xs text-gray-500 dark:text-gray-400")
            edit_notice = ui.label("").classes("text-sm text-amber-700 dark:text-amber-300 break-words")
            edit_notice.set_visibility(False)
            discard_button = ui.button("Discard unsaved edits", icon="undo", on_click=discard_edits).props("outline").classes("w-full sm:w-auto min-h-11")
            discard_button.set_visibility(False)

            live_container = ui.column().classes("w-full gap-3")

            def build_live() -> None:
                """(Re)build everything derived from market/portfolio data below the editor.

                The editable grid is NOT part of this container, so it can be refreshed while the user is
                editing without touching their unsaved values.
                """
                live_container.clear()
                display_holdings = [row for row in (metrics.to_dict(orient="records") if metrics is not None else holdings) if is_active_holding(row)]
                summary = portfolio_summary(display_holdings)
                with live_container:
                    _unresolved_hd = [r for r in load_recorded_hd_sales(coordinator.portfolio_path) if r.get("basis_status") == BASIS_UNRESOLVED]
                    _unresolved_remaining = [r for r in holdings if str(r.get("cost_basis_status") or "").upper() == "UNRESOLVED"]
                    if _unresolved_remaining:
                        ui.label(
                            "HD remaining cost basis is unresolved after a sale: its cost basis, gain/loss and return are withheld "
                            "and excluded from the portfolio totals below. Enter the remaining invested cost when you have it."
                        ).classes("text-sm text-amber-700 dark:text-amber-300 break-words")
                        ui.button("Enter remaining HD cost", icon="calculate", on_click=open_hd_remaining_cost_dialog).props("outline").classes("w-full sm:w-auto min-h-11")
                    if _unresolved_hd:
                        ui.label(
                            f"Sold-lot basis is pending for {len(_unresolved_hd)} recorded HD sale(s); no realized gain is claimed "
                            "until documented basis is supplied (Transactions > Reconcile basis)."
                        ).classes("text-sm text-amber-700 dark:text-amber-300 break-words")
                    metric_cards([("Portfolio value", currency(summary["portfolio_value"])), ("Cost basis", currency(summary["cost_basis"])), ("Unrealized gain/loss", currency(summary["unrealized_gain"])), ("Estimated annual income", currency(summary["annual_income"])), ("Weighted yield", percent(summary["weighted_yield_pct"])), ("Holdings", format_count(summary["holding_count"])), ("Largest holding", str(summary["largest_holding"])), ("Largest weight", percent(summary["largest_weight_pct"]))])
                    ui.label("Live Calculated Fields").classes("text-xl font-semibold mt-3")
                    ui.label("Read-only market and portfolio calculations refresh after a successful Save.").classes("text-sm text-gray-500 dark:text-gray-400")
                    live_fields = (("ticker", "Ticker"), ("shares", "Shares"), ("current_price", "Current Price"), ("market_value", "Market Value"), ("average_cost", "Average Cost"), ("cost_basis", "Cost Basis"), ("unrealized_gain", "Unrealized G/L"), ("dividend_yield_pct", "Dividend Yield %"), ("annual_income", "Annual Income"), ("employer_stock", "Employer Stock"), ("espp_enabled", "ESPP"))
                    live_rows = [{key: row.get(key) for key, _label in live_fields} for row in display_holdings]
                    live_columns, formatted_live_rows = format_table_records(live_rows)
                    live_labels = dict(live_fields)
                    for column in live_columns:
                        column["label"] = live_labels.get(column["name"], column["label"])
                    current_prices = {str(row.get("ticker") or "").strip().upper(): row.get("current_price") for row in live_rows}

                    async def open_ticker_chart(ticker: str) -> None:
                        normalized_ticker = str(ticker or "").strip().upper()
                        if not normalized_ticker:
                            return
                        with managed_dialog("ticker-chart") as chart_dialog, ui.card().classes(TICKER_CHART_CARD):
                            with ui.row().classes("w-full shrink-0 items-start justify-between gap-3"):
                                with ui.column().classes("min-w-0 gap-0"):
                                    ui.label(f"{normalized_ticker} Price Chart").classes("text-xl sm:text-2xl font-semibold break-words")
                                    ui.label(f"Current price: {currency(current_prices.get(normalized_ticker))}").classes("text-sm text-gray-500 dark:text-gray-400")
                                ui.button(icon="close", on_click=chart_dialog.close).props("flat round aria-label='Close price chart'")
                            range_selector = ui.toggle(list(TICKER_CHART_RANGES), value=DEFAULT_TICKER_CHART_RANGE).classes("w-full shrink-0 overflow-x-auto")
                            chart_body = ui.column().classes(TICKER_CHART_BODY)

                            async def load_chart_range(range_name: str) -> None:
                                chart_body.clear()
                                with chart_body:
                                    ui.spinner(size="lg")
                                    ui.label(f"Loading {normalized_ticker} price history…").classes("text-sm text-gray-500 dark:text-gray-400")
                                package = await run.io_bound(load_ticker_chart, normalized_ticker, range_name)
                                chart_body.clear()
                                with chart_body:
                                    if package["error"]:
                                        ui.label("Price history is not available for this ticker.").classes(EMPTY_STATE)
                                        return
                                    summary = package["summary"]
                                    metric_cards([
                                        ("First price", currency(summary["first_price"])),
                                        ("Latest price", currency(summary["latest_price"])),
                                        ("Period change", currency(summary["change"])),
                                        ("Period change %", percent(summary["change_pct"])),
                                    ])
                                    ui.echart(package["options"]).classes("w-full min-w-0 h-72 sm:h-96")

                            range_selector.on_value_change(lambda event: load_chart_range(str(event.value)))
                            with ui.element("div").classes(f"{RESPONSIVE_ACTIONS} shrink-0 justify-end"):
                                ui.button("Close", on_click=chart_dialog.close).props("outline").classes("w-full sm:w-auto min-h-11")
                        chart_dialog.open()
                        await load_chart_range(DEFAULT_TICKER_CHART_RANGE)

                    if formatted_live_rows:
                        with ui.element("div").classes(SCROLL_TABLE):
                            live_table = ui.table(columns=live_columns, rows=formatted_live_rows, pagination=25).classes("w-full min-w-max").props("dense flat bordered")
                            live_table.add_slot("body-cell-ticker", r'''
                                <q-td :props="props">
                                    <q-btn
                                        :label="props.value"
                                        :title="'View ' + props.value + ' price chart'"
                                        flat dense no-caps
                                        class="ticker-chart-link"
                                        @click.stop="$parent.$emit('ticker-chart', props.value)"
                                    />
                                </q-td>
                            ''')
                            live_table.on("ticker-chart", lambda event: open_ticker_chart(str(event.args)))
                    else:
                        ui.label("Your portfolio has no holdings. Add a row in Manage Holdings to begin.").classes(EMPTY_STATE)

                    def open_sell_dialog(row: dict[str, Any]) -> None:
                        """Compatibility entry point delegating to the single shared sale dialog."""
                        ticker = str(row.get("ticker") or "").strip().upper()
                        if ticker == "HD":
                            open_hd_sale_dialog()
                            return
                        open_shared_sale_dialog(stable_holding_identity(row))
                        return

                    ui.label("Sell holdings").classes("text-lg font-semibold mt-3")
                    with ui.element("div").classes(RESPONSIVE_ACTIONS):
                        for row in holdings:
                            ticker = str(row.get("ticker") or "").strip().upper()
                            if ticker and float(row.get("shares") or 0) > 0:
                                priced = next((priced_row for priced_row in display_holdings if str(priced_row.get("ticker") or "").upper() == ticker), row)
                                sell_row = {"_holding_id": int(row["_holding_id"]), **priced}
                                ui.button(f"Sell {ticker}", icon="sell", on_click=lambda _event, r=sell_row: open_sell_dialog(r)).classes("w-full sm:w-auto min-h-11")
                    ui.label("Read-only exports").classes("text-lg font-semibold mt-3")
                    async def download_export(filename: str) -> None:
                        try:
                            export_kwargs: dict[str, Any] = {"history": history, "portfolio_db_path": coordinator.portfolio_path}
                            if filename != "holdings.csv":
                                tickers = [str(row.get("ticker") or "") for row in holdings]
                                research_rows = await run.io_bound(research_service.successful_export_rows, tickers)
                                fund_weights, external_context = yahoo_export_state.export_inputs(metrics, research_rows)
                                export_kwargs.update(fund_weights=fund_weights, external_context=external_context)
                            if filename in ("strategy_lab_csv_files.zip", "strategy_lab_comparison.csv"):
                                content, note = await lab_export("zip" if filename.endswith(".zip") else "csv")
                                if content is None:
                                    with page_client:
                                        ui.notify(note, type="warning")
                                    return
                            else:
                                package = await run.io_bound(export_package, holdings, metrics, **export_kwargs)
                                content = package[filename]
                                if filename in ("portfolio_export.md", "portfolio_export.json"):
                                    content, _note = await lab_export("md" if filename.endswith(".md") else "json", content)
                            page_client.download(content if isinstance(content, bytes) else content.encode("utf-8"), filename)  # the button may be rebuilt while the (worker-thread) export is prepared
                        except Exception as exc:
                            with page_client:
                                ui.notify(f"Export failed: {exc}", type="negative")
                    with ui.element("div").classes(RESPONSIVE_ACTIONS):
                        ui.button("Holdings CSV", icon="table_view", on_click=lambda: download_export("holdings.csv")).classes("w-full sm:w-auto min-h-11")
                        ui.button("Portfolio report", icon="description", on_click=lambda: download_export("portfolio_export.md")).classes("w-full sm:w-auto min-h-11")
                        ui.button("Structured data", icon="data_object", on_click=lambda: download_export("portfolio_export.json")).classes("w-full sm:w-auto min-h-11")
                        ui.button("Strategy comparison (CSV)", icon="compare_arrows", on_click=lambda: download_export("strategy_lab_comparison.csv")).props('data-testid=export-lab-csv').classes("w-full sm:w-auto min-h-11")
                        ui.button("Strategy Lab CSV files (zip)", icon="folder_zip", on_click=lambda: download_export("strategy_lab_csv_files.zip")).props('data-testid=export-lab-zip').classes("w-full sm:w-auto min-h-11")

            holdings_ctl["live"] = build_live
            build_live()
        loaded["Holdings"] = True

    def render_transactions() -> None:
        area = areas["Transactions"]
        existing = section_state.get("Transactions")
        if existing is not None:
            # The page, its filters, sorting and pagination already exist: refresh only the data views in place.
            existing["rebuild"]()
            loaded["Transactions"] = True
            return
        area.clear()
        hd_detail: dict[str, Any] = {}
        table_view: dict[str, Any] = {"pagination": {"rowsPerPage": 25, "page": 1}}
        events_view: dict[str, Any] = {"pagination": None}
        now = date.today()
        with area:
            ui.label("Transactions").classes("text-2xl font-semibold")
            summary_container = ui.column().classes("w-full gap-3")

            def rebuild_summary() -> None:
                summary_container.clear()
                all_transactions = transaction_service.list_transactions()
                active_sales = [row for row in all_transactions if row["transaction_status"] == "ACTIVE" and row["transaction_type"] == "SELL"]
                ytd_sales = [row for row in active_sales if str(row["transaction_date"]).startswith(str(now.year))]
                # Sales whose sold-lot basis is unresolved carry no gain/loss; never count them as zero-basis results.
                basis_known = lambda row: str(row["cost_basis_method"]).upper() != "UNRESOLVED"  # noqa: E731
                realized = sum((float(row["realized_gain_loss"]) for row in ytd_sales if basis_known(row) and float(row["realized_gain_loss"]) >= 0), 0.0)
                losses = sum((-float(row["realized_gain_loss"]) for row in ytd_sales if basis_known(row) and float(row["realized_gain_loss"]) < 0), 0.0)
                lifetime = sum((float(row["realized_gain_loss"]) for row in active_sales if basis_known(row)), 0.0)
                unresolved_sales = [row for row in active_sales if not basis_known(row)]
                hd_detail.clear()
                hd_detail.update({row["transaction_id"]: row for row in load_recorded_hd_sales(coordinator.portfolio_path, active_only=False)})
                with summary_container:
                    metric_cards([
                        ("Realized gains YTD", currency(realized)),
                        ("Realized losses YTD", currency(losses)),
                        ("Net realized gains YTD", currency(realized - losses)),
                        ("Lifetime net realized gains", currency(lifetime)),
                        ("Total recorded sale proceeds", currency(sum((float(row["net_proceeds"]) for row in active_sales), 0.0))),
                        ("Completed sales", format_count(len(active_sales))),
                        ("Sales with unresolved basis", format_count(len(unresolved_sales))),
                        ("Broker-reported realized", currency(sum((float(row["realized_gain_loss"]) for row in active_sales if str(row["cost_basis_method"]).upper() == "BROKER_REPORTED"), 0.0))),
                        ("Reconstructed realized (not broker/tax)", currency(sum((float(row["realized_gain_loss"]) for row in active_sales if str(row["cost_basis_method"]).upper() == "RECONSTRUCTED"), 0.0))),
                    ])
                    if unresolved_sales:
                        ui.label("Sold-lot basis is unresolved for some sales: proceeds are recorded but no realized gain is claimed, "
                                 "and remaining cost basis is unverified until the lots are reconciled from brokerage documents.").classes("text-sm text-amber-700 dark:text-amber-300")

            rebuild_summary()

            def open_transaction_record_sale() -> None:
                """Compatibility entry point for the shared shared sale dialog."""
                open_shared_sale_dialog()

            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                ui.button("Record Sale", icon="sell", on_click=open_transaction_record_sale).classes("w-full sm:w-auto min-h-11")
                ui.button("Record HD Transaction", icon="sell", on_click=open_hd_sale_dialog).classes("w-full sm:w-auto min-h-11")

            ticker_filter = ui.input("Ticker filter").classes(FULL_WIDTH_CONTROL)
            type_filter = ui.select(["All", "SELL", "WITHDRAWAL"], value="All", label="Transaction type").classes(FULL_WIDTH_CONTROL)
            period_filter = ui.select(["All", "Current year", "Previous year", "Custom"], value="All", label="Date period").classes(FULL_WIDTH_CONTROL)
            status_filter = ui.select(["All", "ACTIVE", "REVERSED"], value="All", label="Status").classes(FULL_WIDTH_CONTROL)
            date_from = ui.input("From date (YYYY-MM-DD)").classes(FULL_WIDTH_CONTROL)
            date_to = ui.input("To date (YYYY-MM-DD)").classes(FULL_WIDTH_CONTROL)
            table_container = ui.column().classes("w-full")

            def remember_table_view(event: Any) -> None:
                if isinstance(event.value, dict):
                    table_view["pagination"] = dict(event.value)

            def remember_events_view(event: Any) -> None:
                if isinstance(event.value, dict):
                    events_view["pagination"] = dict(event.value)

            def apply_filters(*, reset_page: bool = False) -> None:
                if reset_page:
                    table_view["pagination"] = {**table_view["pagination"], "page": 1}
                table_container.clear()
                year = None
                date_start = date_from.value or None
                date_end = date_to.value or None
                if period_filter.value == "Current year":
                    year = now.year
                elif period_filter.value == "Previous year":
                    year = now.year - 1
                if period_filter.value != "Custom":
                    date_start = date_end = None
                transactions = transaction_service.list_transactions(
                    ticker=ticker_filter.value or None,
                    transaction_type=None if type_filter.value == "All" else str(type_filter.value),
                    status=None if status_filter.value == "All" else str(status_filter.value),
                    date_from=date_start,
                    date_to=date_end,
                    year=year,
                )
                rows = [{
                    "Date": row["transaction_date"],
                    "Ticker": row["ticker"] or "—",
                    "Type": row["transaction_type"],
                    "Shares": format(Decimal(str(row["shares"])).normalize(), "f"),  # exact fractional quantity, never rounded to whole shares
                    "Execution price": currency(float(row["price_per_share"])),
                    "Gross proceeds": currency(float(row["gross_proceeds"])),
                    "Net proceeds": currency(float(row["net_proceeds"])),
                    "Account": HD_ACCOUNT_LABELS.get((hd_detail.get(row["transaction_id"]) or {}).get("account"), "—"),
                    "Settled": (hd_detail.get(row["transaction_id"]) or {}).get("settlement_date") or "—",
                    "Total fees": currency(float(row["explicit_fees"]) + float(row["proceeds_adjustment"])) if row["transaction_id"] in hd_detail else "—",
                    "Cost basis sold": "Unresolved" if str(row["cost_basis_method"]).upper() == "UNRESOLVED" else currency(float(row["cost_basis_sold"])),
                    "Realized gain/loss": "Unresolved" if str(row["cost_basis_method"]).upper() == "UNRESOLVED" else currency(float(row["realized_gain_loss"])),
                    "Return %": "Unavailable" if row["realized_return_pct"] is None else percent(float(row["realized_return_pct"])),
                    "Basis method": row["cost_basis_method"],
                    "Statement match": (hd_detail.get(row["transaction_id"]) or {}).get("statement_match") or "—",
                    "Status": row["transaction_status"],
                    "Notes": row["notes"],
                    "_transaction_id": row["transaction_id"],
                } for row in transactions]
                with table_container:
                    if rows:
                        columns = [{"name": key, "label": key, "field": key, "align": "left", "sortable": True} for key in rows[0] if not key.startswith("_")]
                        ui.table(columns=columns, rows=rows, pagination=dict(table_view["pagination"]), on_pagination_change=remember_table_view).classes("w-full").props("dense flat bordered")
                        for row in rows:
                            if row["Type"] == "SELL" and row["Status"] == "ACTIVE":
                                ui.button(
                                    f"Reverse {row['Ticker']} sale" + (f" {row['Date']} ({row['Account']})" if row.get("Account") not in (None, "—") else ""),
                                    icon="undo",
                                    on_click=lambda _event, transaction_id=row["_transaction_id"]: reverse_transaction(transaction_id),
                                ).classes("w-full sm:w-auto min-h-11")
                            if row["_transaction_id"] in hd_detail and row["Status"] == "ACTIVE" and row["Basis method"] == BASIS_UNRESOLVED:
                                ui.button(
                                    f"Reconcile basis for HD sale {row['Date']}",
                                    icon="fact_check",
                                    on_click=lambda _event, transaction_id=row["_transaction_id"]: open_hd_basis_dialog(transaction_id),
                                ).props("outline").classes("w-full sm:w-auto min-h-11")
                    else:
                        ui.label("No transactions match the selected filters.").classes(EMPTY_STATE)

            def clear_filters() -> None:
                ticker_filter.set_value("")
                type_filter.set_value("All")
                period_filter.set_value("All")
                status_filter.set_value("All")
                date_from.set_value("")
                date_to.set_value("")
                apply_filters(reset_page=True)

            with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2"):
                ticker_filter
                type_filter
                period_filter
                status_filter
                date_from
                date_to
            ui.button("Clear filters", icon="filter_alt_off", on_click=clear_filters).props("outline").classes("w-full sm:w-auto min-h-11")
            for control in (ticker_filter, type_filter, period_filter, status_filter, date_from, date_to):
                control.on_value_change(lambda _event: apply_filters(reset_page=True))
            async def reverse_transaction(transaction_id: str) -> None:
                with managed_dialog("reverse-confirm") as confirm, ui.card().classes(CONFIRM_DIALOG_CARD):
                    ui.label("Reverse transaction").classes("text-xl font-semibold")
                    ui.label("A reversal is blocked if the holding or dependent transactions changed after the sale.").classes("text-sm")
                    async def confirm_reverse() -> None:
                        try:
                            await run.io_bound(hd_sale_service.reverse_sale if transaction_id in hd_detail else transaction_service.reverse, transaction_id, confirmed=True)
                            ui.notify("Transaction reversed.", type="positive")
                            confirm.close()
                            await refresh_after_holding_write()
                            render_transactions()
                        except Exception as exc:
                            ui.notify(str(exc), type="negative", timeout=0)
                    with ui.element("div").classes(RESPONSIVE_ACTIONS):
                        ui.button("Cancel", on_click=confirm.close).props("outline").classes("w-full sm:w-auto")
                        ui.button("Reverse", icon="undo", on_click=confirm_reverse).classes("w-full sm:w-auto")
                confirm.open()

            events_container = ui.column().classes("w-full gap-2")

            def rebuild_events() -> None:
                events_container.clear()
                hd_events = load_recorded_hd_events(coordinator.portfolio_path, active_only=False)
                if not hd_events:
                    return
                with events_container:
                    ui.label("HD account activity (ESPP, dividends, transfers, reconciliations)").classes("text-lg font-semibold mt-3")
                    event_rows = [{
                        "Date": e["event_date"] + (f" (record {e['record_date']})" if e.get("record_date") else ""), "Type": EVENT_LABELS.get(e["event_type"], e["event_type"]),
                        "Account": HD_ACCOUNT_LABELS.get(e["account"], e["account"]) + (f" -> {HD_ACCOUNT_LABELS.get(e['counter_account'])}" if e.get("counter_account") else ""),
                        "Shares": format(Decimal(str(e["shares"])).normalize(), "f"), "Amount": currency(float(e["amount"])) if e.get("amount") else "—",
                        "Statement match": e.get("statement_match") or "—", "Status": e["status"], "Notes": e.get("notes") or "",
                    } for e in hd_events]
                    with ui.element("div").classes(SCROLL_TABLE):
                        ui.table(columns=[{"name": k, "label": k, "field": k, "align": "left"} for k in event_rows[0]], rows=event_rows,
                                 pagination=dict(events_view["pagination"]) if events_view["pagination"] else None,
                                 on_pagination_change=remember_events_view).classes("w-full").props("dense flat bordered")
                    for e in hd_events:
                        if e["status"] == "ACTIVE":
                            async def reverse_event(event_id=e["event_id"]) -> None:
                                try:
                                    await run.io_bound(hd_sale_service.reverse_event, event_id, confirmed=True)
                                    ui.notify("HD transaction reversed.", type="positive")
                                    await refresh_after_holding_write()
                                    render_transactions()
                                except Exception as exc:
                                    ui.notify(str(exc), type="negative", timeout=0)
                            ui.button(f"Reverse {EVENT_LABELS.get(e['event_type'])} {e['event_date']}", icon="undo", on_click=reverse_event).classes("w-full sm:w-auto min-h-11")

            def rebuild() -> None:
                rebuild_summary()
                apply_filters()
                rebuild_events()

            apply_filters()
            rebuild_events()
            section_state["Transactions"] = {"rebuild": rebuild}
        loaded["Transactions"] = True

    async def render_statement_history() -> None:
        if loaded["Statement History"]:
            return
        area = areas["Statement History"]
        area.clear()
        with area:
            ui.spinner(size="lg")
            ui.label("Loading statement history status…")
        try:
            state = await run.io_bound(statement_service.state)
        except Exception as exc:
            area.clear()
            with area:
                ui.label("Statement history status could not be loaded.").classes("text-red-600 dark:text-red-400")
                ui.label(str(exc)).classes("text-sm text-gray-600 dark:text-gray-300 break-words")
            loaded["Statement History"] = True
            return
        area.clear()
        folder = state["folder"]
        continuity = state["monthly_continuity"]
        diagnostics = state["diagnostics"]
        records = state["records"]
        manual_records = [row for row in records if row.get("source_type") == "manual_statement_review"]
        with area:
            ui.label("Statement History").classes("text-2xl font-semibold")
            ui.label("Scanning and importing occur only when explicitly requested. Original PDFs are never moved or deleted.").classes("text-gray-500 dark:text-gray-400")
            metric_cards([
                ("Folder", str(folder["status"])),
                ("PDFs detected", format_count(state["detected_pdf_count"] or folder["pdf_count"])),
                ("Unique PDFs", format_count(state["unique_pdf_count"])),
                ("Processed unique", f"{state['processed_unique_count']} of {state['unique_pdf_count']}"),
                ("Duplicate files", format_count(state["duplicate_file_count"])),
                ("Ready", format_count(state["ready"])),
                ("Needs review", format_count(state["needs_review"])),
                ("Manually resolved", format_count(state["manually_resolved"])),
                ("Unparseable", format_count(state["unparseable"])),
                ("Missing months", format_count(continuity["missing_month_count"])),
                ("Duplicate months", format_count(continuity["duplicate_month_count"])),
                ("Monthly continuity", "Complete" if continuity["complete"] else "Needs review"),
                ("Previously imported", format_count(state["history_summary"]["imported"])),
            ])
            detail_cards([
                ("Accounted for", f"{state['processed_count']} of {state['detected_pdf_count'] or folder['pdf_count']}"),
                ("Remaining", max((state["detected_pdf_count"] or folder["pdf_count"]) - state["processed_count"], 0)),
                ("Scan status", state["scan_status"]),
                ("Header markers found", diagnostics["header_found"]),
                ("Nearby date ranges found", diagnostics["nearby_date_range_found"]),
                ("Nearby account markers found", diagnostics["nearby_account_marker_found"]),
                ("Account summaries found", diagnostics["account_summary_found"]),
                ("Balance rows found", diagnostics["balance_rows_found"]),
                ("Accounting equations passed", diagnostics["accounting_equation_passed"]),
                ("Parser review flags", state["parser_review_flags"]),
            ])
            action_busy = {"value": False}
            async def reload_statement_area() -> None:
                loaded["Statement History"] = False
                await render_statement_history()
            async def scan_statements(restart: bool) -> None:
                if action_busy["value"]:
                    return
                action_busy["value"] = True
                scan_button.disable()
                resume_button.disable()
                scan_status.set_text("Scanning statements…")
                ui_will_be_rebuilt = False
                try:
                    await critical_io("statement_scan", statement_service.scan, restart=restart)
                    ui.notify("Statement scan completed.", type="positive")
                    action_busy["value"] = False
                    ui_will_be_rebuilt = True
                    await reload_statement_area()
                except ShutdownInProgress:
                    pass
                except Exception as exc:
                    scan_status.set_text("The statement scan could not complete. Prior scan results were retained where production supports resume.")
                    ui.notify(str(exc), type="negative", timeout=0)
                finally:
                    if not ui_will_be_rebuilt:
                        action_busy["value"] = False
                        scan_button.enable()
                        if state["scan_status"] in {"interrupted", "running"}:
                            resume_button.enable()
            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                scan_button = ui.button("Scan Statements", icon="document_scanner", on_click=lambda: scan_statements(True)).classes("w-full sm:w-auto min-h-11")
                resume_button = ui.button("Resume Scan", icon="play_arrow", on_click=lambda: scan_statements(False)).classes("w-full sm:w-auto min-h-11")
                if state["scan_status"] not in {"interrupted", "running"}:
                    resume_button.disable()
                async def clear_preview() -> None:
                    try:
                        await critical_io("statement_scan_clear", statement_service.clear_scan)
                    except ShutdownInProgress:
                        return
                    await reload_statement_area()
                ui.button("Clear Scan Preview", icon="clear", on_click=clear_preview).classes("w-full sm:w-auto min-h-11")
            scan_status = ui.label("").classes("text-sm text-gray-600 dark:text-gray-300")
            verified_records = state.get("verified_records", [])
            if verified_records:
                records_table(statement_verified_display_records(verified_records), "Verified / Resolved Statements")
            else:
                ui.label("No verified or resolved statement history is available yet.").classes(EMPTY_STATE)
            scan_diagnostics = state.get("scan_diagnostics", [])
            if scan_diagnostics:
                records_table(statement_scan_diagnostic_records(scan_diagnostics), "Scan Diagnostics")
            else:
                ui.label("No statement scan has been run. Statements are scanned only when you choose Scan Statements.").classes(EMPTY_STATE)

            def review_dialog(existing: dict[str, Any] | None = None) -> None:
                missing = list(continuity.get("missing_months", []))
                existing_month = str(existing.get("review_month", "")) if existing else ""
                options = sorted(set(missing + ([existing_month] if existing_month else [])))
                if not options:
                    ui.notify("There are no missing months available for manual review.", type="warning")
                    return
                selected_default = existing_month or options[0]
                year, month = (int(part) for part in selected_default.split("-"))
                default_date = str(existing.get("statement_end_date")) if existing else date(year, month, calendar.monthrange(year, month)[1]).isoformat()
                with managed_dialog("statement-review") as dialog, ui.card().classes(DIALOG_CARD):
                    ui.label("Edit Manual Statement Review" if existing else "Manual Statement Review").classes("text-xl font-semibold")
                    ui.label("Enter only values verified against the original statement. Total Priced Portfolio plus Net Account Balance must equal Total Equity Holdings.").classes("text-sm text-gray-600 dark:text-gray-300")
                    review_month = ui.select(options, value=selected_default, label="Missing month").classes(FULL_WIDTH_CONTROL)
                    ending_date = ui.input("Statement ending date (YYYY-MM-DD)", value=default_date).classes(FULL_WIDTH_CONTROL)
                    invested = ui.number("Closing Total Priced Portfolio", value=float(existing.get("invested_value", 0) if existing else 0), min=0, step=0.01).classes(FULL_WIDTH_CONTROL)
                    cash = ui.number("Closing Net Account Balance", value=float(existing.get("cash_value", 0) if existing else 0), min=0, step=0.01).classes(FULL_WIDTH_CONTROL)
                    total = ui.number("Closing Total Equity Holdings", value=float(existing.get("portfolio_value", 0) if existing else 0), min=0, step=0.01).classes(FULL_WIDTH_CONTROL)
                    confirmed = ui.checkbox("I verified these values against the original statement.", value=bool(existing.get("confirmed", False)) if existing else False)
                    saving = {"value": False}
                    async def save_review() -> None:
                        if saving["value"]:
                            return
                        saving["value"] = True
                        save_button.disable()
                        ui_will_be_rebuilt = False
                        try:
                            await critical_io("statement_review_save", statement_service.save_review, str(review_month.value), str(ending_date.value), float(invested.value), float(cash.value), float(total.value), bool(confirmed.value), manual_id=str(existing["source_hash"]) if existing else None)
                            dialog.close()
                            ui.notify("Manual review saved as Ready.", type="positive")
                            saving["value"] = False
                            ui_will_be_rebuilt = True
                            await reload_statement_area()
                        except ShutdownInProgress:
                            pass
                        except Exception as exc:
                            ui.notify(str(exc), type="negative", timeout=0)
                        finally:
                            if not ui_will_be_rebuilt:
                                saving["value"] = False
                                save_button.enable()
                    with ui.element("div").classes(RESPONSIVE_ACTIONS):
                        save_button = ui.button("Save Manual Review", icon="save", on_click=save_review).classes("w-full sm:w-auto min-h-11")
                        ui.button("Cancel", on_click=dialog.close).props("flat").classes("w-full sm:w-auto min-h-11")
                dialog.open()
            with ui.expansion("Manual Statement Review").classes("w-full"):
                missing_months = continuity.get("missing_months", [])
                ui.label("Missing months: " + (", ".join(missing_months) if missing_months else "None")).classes("text-sm break-words")
                ui.button("Add Manual Review", icon="fact_check", on_click=lambda: review_dialog()).classes("w-full sm:w-auto min-h-11")
                for manual in manual_records:
                    with ui.card().classes("w-full"):
                        ui.label(str(manual.get("review_month", ""))).classes("font-semibold")
                        ui.label(f"{currency(manual.get('portfolio_value'))} · {manual.get('warning', '')}").classes("text-sm text-gray-600 dark:text-gray-300 break-words")
                        with ui.element("div").classes(RESPONSIVE_ACTIONS):
                            ui.button("Edit Review", icon="edit", on_click=lambda row=manual: review_dialog(row)).classes("w-full sm:w-auto min-h-11")
                            async def remove_review(row: dict[str, Any] = manual) -> None:
                                try:
                                    await critical_io("statement_review_remove", statement_service.remove_review, str(row["source_hash"]))
                                except ShutdownInProgress:
                                    return
                                await reload_statement_area()
                            ui.button("Remove Review", icon="delete", on_click=remove_review).classes("w-full sm:w-auto min-h-11")

            async def import_ready() -> None:
                if action_busy["value"]:
                    return
                action_busy["value"] = True
                import_button.disable()
                ui_will_be_rebuilt = False
                try:
                    result = await critical_io("statement_import", statement_service.import_ready, submission_token=uuid.uuid4().hex)
                    await refresh_history_after_statement_write()
                    ui.notify(f"Imported {int((result or {}).get('imported', 0))} statement history records.", type="positive")
                    action_busy["value"] = False
                    ui_will_be_rebuilt = True
                    await reload_statement_area()
                except ShutdownInProgress:
                    pass
                except Exception as exc:
                    ui.notify(str(exc), type="negative", timeout=0)
                finally:
                    if not ui_will_be_rebuilt:
                        action_busy["value"] = False
                        import_button.enable()
            import_button = ui.button("Import Ready Statements", icon="publish", on_click=import_ready).classes("w-full sm:w-auto min-h-11")
            if not state["can_import"]:
                import_button.disable()
                ui.label("Import remains disabled until the scan is complete, all PDFs are accounted for, and monthly continuity is complete.").classes("text-sm text-amber-700 dark:text-amber-300")

            def confirm_delete_history() -> None:
                with managed_dialog("statement-delete") as dialog, ui.card().classes(CONFIRM_DIALOG_CARD):
                    ui.label("Delete all imported statement history?").classes("text-lg font-semibold")
                    ui.label("Original PDFs and holdings will not be changed. Live snapshots remain intact.").classes("text-sm text-gray-600 dark:text-gray-300")
                    async def remove_imported() -> None:
                        try:
                            await critical_io("statement_history_delete", statement_service.delete_imported, confirmed=True)
                        except ShutdownInProgress:
                            return
                        dialog.close()
                        await refresh_history_after_statement_write()
                        await reload_statement_area()
                    with ui.element("div").classes(RESPONSIVE_ACTIONS):
                        ui.button("Delete Imported History", icon="delete_forever", color="negative", on_click=remove_imported).classes("w-full sm:w-auto min-h-11")
                        ui.button("Cancel", on_click=dialog.close).props("flat").classes("w-full sm:w-auto min-h-11")
                dialog.open()
            ui.button("Delete Imported History…", icon="delete", on_click=confirm_delete_history).classes("w-full sm:w-auto min-h-11")
        loaded["Statement History"] = True

    async def render_supplemental_research(force: bool = False) -> None:
        if loaded["Supplemental Research"] and not force:
            return
        area = areas["Supplemental Research"]
        area.clear()
        metric_records = metrics.to_dict(orient="records") if metrics is not None else []
        contexts = research_contexts(holdings, metric_records)
        try:
            package = await run.io_bound(research_service.state, contexts)
        except Exception as exc:
            with area:
                ui.label("Supplemental Research").classes("text-2xl font-semibold")
                ui.label("Research state could not be loaded.").classes("text-red-700 dark:text-red-300")
                ui.label(str(exc)).classes("text-sm break-words")
            loaded["Supplemental Research"] = True
            return
        with area:
            ui.label("Supplemental Research").classes("text-2xl font-semibold")
            ui.label("Yahoo remains the primary financial-data source. Research runs only after an explicit action and supplements missing descriptive context.").classes("text-gray-500 dark:text-gray-400")
            metric_cards([
                ("Active holdings", format_count(len(package["active"]))),
                ("Enrolled", format_count(sum(bool(row["enrolled"]) for row in package["active"]))),
                ("Archived", format_count(len(package["archived"]))),
                ("Research expiry", f'{package["expiry_days"]} days'),
                ("Failure retry", f'{package["retry_hours"]} hours'),
                ("Worker check", f'{package["worker_check_hours"]} hours'),
            ])
            with ui.card().classes("w-full min-w-0"):
                ui.label("Research Settings").classes("text-lg font-semibold")
                ui.label("Only the production supplemental-research model setting is managed here. The existing background worker and cadence are unchanged.").classes("text-sm text-gray-500 dark:text-gray-400")
                model = ui.select(package["models"], value=package["model"], label="Supplemental Research Model").classes(FULL_WIDTH_CONTROL)
                async def save_model() -> None:
                    try:
                        await critical_io("research_settings_save", research_service.set_model, str(model.value or ""))
                        notify_page("Supplemental research model saved.", notification_type="positive")
                    except ShutdownInProgress:
                        pass
                    except Exception as exc:
                        notify_page(str(exc), notification_type="negative", timeout=0)
                ui.button("Save Research Model", icon="save", on_click=save_model).classes("w-full sm:w-auto min-h-11")

            async def update_ticker(ticker: str, button: Any) -> None:
                button.disable()
                try:
                    result = await critical_io("research_update", research_service.update, ticker, contexts[ticker], str(model.value or ""))
                    if result.get("status") == "current":
                        notify_page(f"Supplemental research completed for {ticker}.", notification_type="positive")
                    elif result.get("reason") == "already running":
                        notify_page(f"Research for {ticker} is already running.", notification_type="warning")
                    else:
                        notify_page(
                            str(result.get("error") or result.get("reason") or "Research did not complete."),
                            notification_type="negative",
                            timeout=0,
                        )
                    await render_supplemental_research(True)
                except ShutdownInProgress:
                    button.enable()
                except Exception as exc:
                    notify_page(str(exc), notification_type="negative", timeout=0)
                    button.enable()

            def open_existing_research(row: dict[str, Any]) -> None:
                viewer_record = research_viewer_record(row)
                if viewer_record is None:
                    ui.notify(f'No stored supplemental research is available for {row.get("ticker") or "this holding"}.', type="info")
                    return
                with managed_dialog("research-viewer") as viewer, ui.card().classes(SNAPSHOT_VIEWER_CARD):
                    with ui.row().classes("w-full shrink-0 items-start justify-between gap-3"):
                        ui.label(f'{viewer_record["ticker"]} Existing Research').classes("text-xl sm:text-2xl font-semibold break-words")
                        ui.button(icon="close", on_click=viewer.close).props("flat round aria-label='Close existing research viewer'")
                    with ui.element("div").classes("w-full shrink-0 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-800"):
                        for label, value in [
                            ("Last updated", viewer_record["last_success_at"]),
                            ("Model", viewer_record["model_used"]),
                            ("Freshness", viewer_record["status"]),
                            ("Next refresh", viewer_record["next_due_at"]),
                        ]:
                            with ui.column().classes("min-w-0 gap-1"):
                                ui.label(label).classes("text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400")
                                ui.label(value).classes("font-medium break-words")
                    ui.separator().classes("shrink-0")
                    with ui.element("div").classes(SNAPSHOT_VIEWER_BODY):
                        ui.markdown(viewer_record["research_markdown"]).classes(SNAPSHOT_RICH_OUTPUT)
                    with ui.element("div").classes(f"{RESPONSIVE_ACTIONS} shrink-0"):
                        ui.button("Close", on_click=viewer.close).props("outline").classes("w-full sm:w-auto min-h-11")
                viewer.open()

            ui.label("Portfolio Holdings").classes("text-xl font-semibold mt-2")
            if not package["active"]:
                ui.label("Add a holding before requesting supplemental research.").classes("text-gray-500 dark:text-gray-400")
            with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-2 gap-3"):
                for row in package["active"]:
                    ticker = row["ticker"]
                    with ui.card().classes("w-full min-w-0 overflow-hidden"):
                        with ui.row().classes("w-full flex-wrap items-center justify-between gap-2"):
                            ui.label(ticker).classes("text-xl font-semibold")
                            ui.badge(row["status"], color="positive" if row["status"] == "Current" else "warning")
                        detail_cards([
                            ("Enrollment", "Enrolled" if row["enrolled"] else "Manual research required"),
                            ("Last success", row["last_success_at"]),
                            ("Next refresh", row["next_due_at"]),
                            ("Model", row["model_used"]),
                            ("Verified facts", row["verified_facts"]),
                        ])
                        if row["error"]:
                            ui.label(f'Latest attempt: {row["error"]}').classes("w-full rounded bg-red-50 p-2 text-sm text-red-800 dark:bg-red-950 dark:text-red-200 break-words")
                        action = ui.button("Refresh Research" if row["enrolled"] else "Enroll & Research", icon="science").classes("w-full sm:w-auto min-h-11")
                        action.on_click(lambda _event, t=ticker, b=action: update_ticker(t, b))
                        if not row["can_update"]:
                            action.disable()
                        existing = ui.button("Existing Research", icon="description").props("outline").classes("w-full sm:w-auto min-h-11")
                        existing.on_click(lambda _event, research_row=row: open_existing_research(research_row))
            if package["archived"]:
                ui.label("Archived Research").classes("text-xl font-semibold mt-2")
                ui.label("Production retains research when a holding leaves the portfolio. Re-adding that ticker restores it through the normal holding synchronization path.").classes("text-sm text-gray-500 dark:text-gray-400")
                records_table([{key: row[key] for key in ("ticker", "status", "last_success_at", "model_used", "verified_facts")} for row in package["archived"]])
            with ui.expansion("Background Worker Status", icon="schedule").classes("w-full"):
                ui.label(f'The existing worker checks every {package["worker_check_hours"]} hours. This page does not start or schedule a worker.').classes("text-sm text-gray-500 dark:text-gray-400")
                records_table(package["jobs"])
        loaded["Supplemental Research"] = True

    def saved_analysis_revision():
        """Read the saved success identity without generating or migrating data."""
        saved=snapshot_service.load()
        revision=(saved.metadata or {}).get('snapshot_id',saved.completed_at_utc) if saved else None
        from financial_source_resolution import adjustments_enabled
        if adjustments_enabled():
            financial=snapshot_service.load_financial()
            if financial:
                from research_evidence import utc_now
                from research_evidence import Evidence,current_evidence
                from collections import Counter
                now=utc_now()
                statuses=Counter(current_evidence(Evidence(**f),now).status for f in financial['research'].get('facts',[]))
                return (revision,financial['revision'],tuple(sorted(statuses.items())))
        return revision

    async def lab_live_inputs() -> dict[str, Any]:
        """The live captured payload, fund weights and the latest saved AI recommendation (read only; every blocking step runs in a worker)."""
        research=await run.io_bound(research_service.successful_export_rows,[str(r.get('ticker','')) for r in holdings])
        weights,external=await run.io_bound(yahoo_export_state.export_inputs,metrics,research)
        captured=await run.io_bound(prepare_snapshot,holdings,metrics,'Comprehensive Portfolio Review','not-requested','',history=history,portfolio_db_path=coordinator.portfolio_path,
            fund_weights=weights,external_context=external,**({'hd_historical_context':analysis_ai['hd_context']} if analysis_ai.get('hd_context') else {}))     # absent: prepared loads the local HD context itself (a page that never opened Analysis has none)
        saved=await run.io_bound(snapshot_service.load)
        strategy=((((saved.metadata or {}) if saved else {}).get('assessment_display') or {}).get('strategy') or {})
        comparison=strategy.get('comparison') or {}
        rows=comparison.get('rows') if comparison.get('status')=='Verified' else None
        return dict(payload=captured.payload,weights=weights or {},rows=rows)

    def lab_fresh_view(prepared: dict[str, Any]) -> dict[str, Any]:
        """Worker thread: a Strategy Lab calculation made at export time (only when this session has no completed calculation); read only, no AI, no market request."""
        import lab_workspace,security_evidence
        from strategy_lab_report import build_lab_package
        settings=lab_workspace.load_settings()
        shown=(analysis_ai.get('lab_state') or {}).get('lab') or {}
        if shown.get('method'):       # this session's chosen selection (another session may have saved a different one)
            settings=dict(settings,method=shown['method'],scenario=shown.get('scenario') or settings.get('scenario'),distribution_treatment=shown.get('treatment') or settings.get('distribution_treatment'))
        return build_lab_package(prepared['payload'],comparison_rows=prepared['rows'],settings=settings,evidence=security_evidence.load_store().get('records'),fund_weights=prepared['weights'])

    def lab_export_content(view: dict[str, Any] | None, kind: str, base: str = "", provenance: dict[str, Any] | None = None, reason: str = "") -> Any:
        """Worker thread: render a Strategy Lab export from ONE completed calculation (``view``) - never from inputs re-read now.  ``view`` None: nothing is
        exported for the Strategy Lab and ``reason`` says why."""
        import json
        import strategy_lab_presentation as P
        calculated = bool(view) and view.get('status')=='Calculated'
        status_text=(reason or (view or {}).get('reason') or (view or {}).get('status') or 'not calculated')
        if kind=="zip":
            import io,zipfile
            files=P.lab_csv_files(view,provenance) if calculated else {'strategy_lab_status.csv':'strategy_lab_status\n%s\n'%status_text.replace('\n',' ')}
            buffer=io.BytesIO()
            with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
                for name,text in files.items(): archive.writestr(name,text)
            return buffer.getvalue()
        if kind=="csv":
            return P.comparison_csv(view,provenance) if calculated else 'strategy_lab_status\n%s\n'%status_text.replace('\n',' ')
        if kind=="md":
            section=P.lab_markdown(view,provenance=provenance) if calculated else ''
            section=section or '## Strategy Lab\n\nNot included: %s'%status_text
            return base.rstrip('\n')+'\n\n'+section+'\n'
        data=json.loads(base)
        data['strategy_lab']=json.loads(json.dumps(P.export_section(view if calculated else dict(status='Unavailable',reason=status_text),provenance),default=str,allow_nan=False))
        return json.dumps(data,indent=2,allow_nan=False)

    async def lab_export(kind: str, base: str = "") -> tuple[Any, str]:
        """(content, note).  The export carries the completed calculation this session displays (its own immutable inputs, timestamp and fingerprint);
        while a recalculation is pending it waits for it; after a failure or when the displayed selection was not calculated the Strategy Lab part is
        withheld with the reason, so old and new results are never mixed.  With no calculation in this session a new one is made from the live inputs and labelled so."""
        import asyncio,lab_snapshot as SNAP
        exp=(analysis_ai.get('lab_state') or {}).get('lab_export')
        if exp is not None and exp.status==SNAP.STATUS_PENDING:
            with page_client:
                ui.notify("Waiting for the Strategy Lab calculation to finish so the export matches what is displayed.",type="info")
            for _ in range(400):
                if exp.status!=SNAP.STATUS_PENDING: break
                await asyncio.sleep(0.3)
        exported_at=SNAP.utc_now()
        if exp is not None and exp.status==SNAP.STATUS_READY and exp.view is not None:
            view=exp.view; differences=None
            if kind in ("md","json"):               # the live portfolio sections are generated now: say whether they still match the calculation's inputs
                live=await lab_live_inputs()
                differences=SNAP.live_differences(view.get('snapshot'),live['payload'],(live['payload'].get('investor_profile') or {}).get('regular_biweekly_contribution'))
            provenance=dict(source='the calculation displayed in this session (inputs as captured with it)',exported_at=exported_at,differences=differences)
            return await run.io_bound(lab_export_content,view,kind,base,provenance), ''
        if exp is not None and exp.status!='none':
            labels={SNAP.STATUS_PENDING:'the Strategy Lab recalculation had not finished',SNAP.STATUS_FAILED:'the Strategy Lab calculation for the displayed selection failed (%s); use Retry in Portfolio Analysis'%(exp.detail or 'error'),
                    SNAP.STATUS_UNAVAILABLE:'the displayed selection has not been calculated for the dependent sections'}
            reason='Strategy Lab results are not included because '+labels.get(exp.status,exp.status)+'; nothing from an earlier calculation is substituted.'
            if kind in ("csv","zip"):
                return None, reason
            return await run.io_bound(lab_export_content,None,kind,base,None,reason), ''
        prepared=await lab_live_inputs()
        view=await run.io_bound(lab_fresh_view,prepared)
        provenance=dict(source='calculated at export time from the live portfolio inputs (no completed Strategy Lab calculation existed in this session)',exported_at=exported_at,differences=[] if kind in ("md","json") else None)
        return await run.io_bound(lab_export_content,view,kind,base,provenance), ''

    def sustainability_panel(testid: str) -> None:
        """Lazy, read-only dividend sustainability evidence by security type (Insights and Health). No AI, no market request."""
        with ui.expansion("Dividend sustainability evidence by security type").props(f'data-testid={testid}').classes("w-full min-w-0") as expansion:
            body=ui.column().classes('w-full min-w-0')
        state={'done':False}
        async def open_panel(event, body=body, state=state) -> None:
            if not event.value or state['done']: return
            state['done']=True
            with body:
                ui.spinner(size='md')
            try:
                prepared=await lab_live_inputs()
                def compute():
                    import security_evidence
                    from strategy_lab_report import sustainability_only
                    return sustainability_only(prepared['payload'],security_evidence.load_store().get('records'))
                report=await run.io_bound(compute)
            except Exception as exc:
                state['done']=False
                log_event(logging.getLogger('portfolio_tracker'),'sustainability_unavailable','Dividend sustainability unavailable',error_type=type(exc).__name__)
                body.clear()
                with body: ui.label('Dividend sustainability evidence is unavailable (%s). The rest of this page is unaffected.'%type(exc).__name__).classes('text-sm')
                return
            body.clear()
            import strategy_lab_presentation as P
            with body:
                ui.label('Evidence by security type. Unavailable evidence is shown as unavailable, never as unfavorable. Application-calculated; not AI output and not advice.').classes('text-sm break-words')
                ui.markdown(P.sustainability_markdown(report)).classes('w-full min-w-0 max-w-full break-words overflow-x-auto [&_table]:text-sm')
        expansion.on_value_change(open_panel)

    def lab_calc_cache_module():
        import lab_calc_cache
        return lab_calc_cache

    def lab_context(prepared: dict[str, Any]) -> dict[str, Any]:
        import lab_settings,security_evidence
        from portfolio_strategy import current_contributions
        from strategy_lab_report import build_lab_package
        payload=prepared['payload']
        tickers=sorted(str(r.get('ticker','')).strip().upper() for r in (payload.get('holdings') or []) if (r.get('shares') or 0)>0)
        eligible={r['ticker']:r['current_biweekly'] or 0.0 for r in current_contributions(payload.get('holdings') or [],payload.get('investor_profile') or {}) if r['eligible']}
        def calculation_key(settings):
            import lab_calc_cache
            return lab_calc_cache.inputs_key(payload,prepared['rows'],settings,security_evidence.load_store().get('records'),prepared['weights'])
        def peek(settings):
            """The completed calculation of this session when EVERY input is unchanged (see lab_calc_cache), else None.  Reads local files only."""
            return analysis_ai.setdefault('lab_calc_cache',lab_calc_cache_module().CalculationCache()).peek(calculation_key(settings))
        def build(settings):
            cache=analysis_ai.setdefault('lab_calc_cache',lab_calc_cache_module().CalculationCache())
            key=calculation_key(settings)
            report=cache.peek(key)
            if report is not None: return report
            report=build_lab_package(payload,comparison_rows=prepared['rows'],settings=settings,evidence=security_evidence.load_store().get('records'),fund_weights=prepared['weights'])
            cache.store(key,report)
            return report
        def build_sections(settings,selection):
            from strategy_lab_report import build_selection_sections
            return build_selection_sections(payload,comparison_rows=prepared['rows'],settings=settings,evidence=security_evidence.load_store().get('records'),fund_weights=prepared['weights'],selection=selection)
        def refresh_evidence(selected):
            from security_evidence import refresh_evidence as refresh,yahoo_history_loader
            return refresh(selected,yahoo_history_loader)
        def retrieve_hypothetical(ticker,asset_type):
            """Explicit, owner-requested retrieval for ONE hypothetical security (history and profile, one Yahoo request each), aligned to the holdings' evidence date."""
            import lab_hypothetical
            from security_evidence import yahoo_history_loader
            cutoff=lab_hypothetical.common_cutoff(security_evidence.load_store().get('records',{}))
            return lab_hypothetical.retrieve(ticker,history_loader=yahoo_history_loader,profile_loader=lab_hypothetical.yahoo_profile_loader,cutoff=cutoff,asset_type=asset_type)
        employer_ticker=str(((payload.get('employer_security') or {}).get('ticker')) or (payload.get('investor_profile') or {}).get('employer_stock_ticker') or '').strip().upper()
        evidence_tickers=tickers+([employer_ticker] if employer_ticker and employer_ticker not in tickers else [])    # a closed employer position keeps its history
        return dict(build=build,peek=peek,build_sections=build_sections,eligible=lambda:eligible,budget=(payload.get('investor_profile') or {}).get('regular_biweekly_contribution'),tickers=tickers,evidence_tickers=evidence_tickers,
            evidence_records=lambda:security_evidence.load_store().get('records',{}),refresh_evidence=refresh_evidence,retrieve_hypothetical=retrieve_hypothetical,
            notify=lambda message,kind='info':ui.notify(message,type=kind),protect=make_lab_protect())

    def make_lab_protect():
        """One interaction-guard token per Strategy Lab editor instance, so a clean instance can never release a dirty one."""
        lab_protection: dict[str, Any] = {"token": None}

        def lab_protect(active: bool) -> None:
            is_active = interaction_guard.is_active(lab_protection["token"])
            if active and not is_active:
                lab_protection["token"] = interaction_guard.begin("strategy-lab-editor", "Portfolio Analysis")
            elif not active and is_active:
                end_interaction(lab_protection["token"])
                lab_protection["token"] = None
        return lab_protect

    async def refresh_analysis_intelligence() -> None:
        """Refresh approved child views only; never rebuild excluded controls."""
        if analysis_ai['summary'] is None or metrics is None: return
        from financial_source_resolution import adjustments_enabled
        if adjustments_enabled() and not analysis_ai.get('_rebuilding',False):
            if interaction_guard.protects('Portfolio Analysis'):
                interaction_guard.defer('Portfolio Analysis','Analysis refresh deferred while an edit is in progress.')
                return
            analysis_ai['_rebuilding']=True
            try:
                loaded['Portfolio Analysis']=False
                await render_analysis()
            finally:analysis_ai['_rebuilding']=False
            return
        try:
            saved=snapshot_service.load()
            metadata=saved.metadata if saved else None
            if saved and not metadata:
                # A readable legacy Markdown report is an unknown assessment,
                # distinct from never having run AI. This marker is not saved.
                metadata={'legacy_report_available':True}
            research=research_service.successful_export_rows([str(r.get('ticker','')) for r in holdings])
            weights,external=yahoo_export_state.export_inputs(metrics,research)
            captured=await run.io_bound(prepare_snapshot,holdings,metrics,
                saved.analysis_type if saved else 'Comprehensive Portfolio Review',saved.model if saved else 'not-requested','',
                history=history,portfolio_db_path=coordinator.portfolio_path,fund_weights=weights,external_context=external,
                hd_historical_context=analysis_ai['hd_context'],analysis_configuration=(metadata or {}).get('analysis_configuration'))
            model=await run.io_bound(build_analysis_intelligence,captured,metadata,metrics,analysis_ai['hd_context'])
            summary_area=analysis_ai['summary'];summary_area.clear()
            totals=analysis_ai['package']['totals']
            with summary_area:
                metric_cards([('Valuation',currency(totals['total_portfolio_value'])),('Cost basis',currency(totals['total_cost_basis'])),
                    ('Unrealized gain/loss (known basis)',currency(totals['total_unrealized_gain'])),('Annual income',currency(totals['total_estimated_annual_income'])),
                    ('Weighted yield',percent(totals['weighted_portfolio_yield'])),('Largest holding',str(totals['largest_holding']))],
                    {metric.label:metric for metric in model.metrics})
            for section,container in analysis_ai['containers'].items():
                container.clear()
                with container: render_section_intelligence(model,section,records_table)
            analysis_ai['dirty']=False
            analysis_ai['revision']=saved_analysis_revision() if adjustments_enabled() else (metadata or {}).get('snapshot_id',saved.completed_at_utc) if saved else None
        except Exception as exc:
            # Analysis remains usable if optional saved evidence is unavailable.
            log_event(logging.getLogger('portfolio_tracker'),'analysis_presentation_unavailable','Analysis presentation unavailable',error_type=type(exc).__name__)
            for container in analysis_ai['containers'].values():
                container.clear()
                with container: ui.label('AI presentation unavailable; existing financial calculations remain available.').classes('text-sm text-gray-500')

    async def render_analysis() -> None:
        """Render baseline sections; only approved children receive AI context."""
        if loaded["Portfolio Analysis"]:
            analysis_ai['dirty']=analysis_ai['dirty'] or analysis_ai['revision']!=saved_analysis_revision()
            if analysis_ai['dirty']: await refresh_analysis_intelligence()
            return
        analysis_ai['containers']={}
        area = areas["Portfolio Analysis"]
        with area:
            ui.spinner(size="lg")
            ui.label("Calculating portfolio analysis…")
        try:
            hd_context = await run.io_bound(load_hd_historical_integration_context, metrics)
            from research_calculations import approved_package
            # One authoritative fund look-through: the same cached, eligibility-scoped Yahoo weights feed this summary, the detailed sections,
            # Health, validation, exports and AI context (previously this summary omitted them and reported 0% coverage).
            summary_weights,_summary_external=yahoo_export_state.export_inputs(metrics,research_service.successful_export_rows([str(r.get('ticker','')) for r in holdings]))
            package = await run.io_bound(
                approved_package,'analysis',holdings,metrics,coordinator.portfolio_path,
                hd_historical_context=hd_context,fund_weights=summary_weights or None,
            )
            area.clear()
            totals, summary = package["totals"], package["summary"]
            analysis_ai.update(package=package,hd_context=hd_context)
            with area:
                ui.label("Portfolio Analysis").classes("text-2xl font-semibold")
                render_financial_changes(package.get('research_adjustments'))
                analysis_ai['summary']=ui.column().classes('w-full')
                with analysis_ai['summary']:
                    metric_cards([("Valuation", currency(totals["total_portfolio_value"])), ("Cost basis", currency(totals["total_cost_basis"])), ("Unrealized gain/loss (known basis)", currency(totals["total_unrealized_gain"])), ("Annual income", currency(totals["total_estimated_annual_income"])), ("Weighted yield", percent(totals["weighted_portfolio_yield"])), ("Largest holding", str(totals["largest_holding"]))])
                analysis_ai['containers']['summary']=ui.column().classes('w-full')
                with ui.expansion("Allocation and economic exposure", value=True).classes("w-full"):
                    records_table(package["asset_allocation"], "Asset allocation")
                    records_table(totals["economic_exposure_allocation"], "Economic exposure")
                    analysis_ai['containers']['allocation_economic_exposure']=ui.column().classes('w-full')
                with ui.expansion("Direct sector exposure").classes("w-full"):
                    records_table(package["direct_sector"])
                    analysis_ai['containers']['direct_sector']=ui.column().classes('w-full')
                with ui.expansion("Combined sector exposure (direct holdings plus fund look-through)").classes("w-full"):
                    render_combined_exposure(package.get("combined_sector_exposure", {}), records_table)
                with ui.expansion("Fund look-through").classes("w-full"):
                    render_fund_lookthrough(package.get("fund_lookthrough", {}), records_table, intro="Sector exposure inside funds comes from Yahoo's provider-reported allocation; it is not independently verified company-level holdings.")
                with ui.expansion("Concentration and ESPP context").classes("w-full"):
                    concentration = package.get("concentration", {})
                    employers = concentration.get("employer_stock", []) if isinstance(concentration, dict) else []
                    employer = employers[0] if employers and isinstance(employers[0], dict) else {}
                    espp_identity = concentration.get("employer_espp") or {}
                    employer_label = employer.get("ticker") or (f"{espp_identity.get('employer_ticker')} (no shares owned)" if espp_identity.get("employer_identified") else "None identified")
                    detail_cards([
                        ("Largest holding", f"{concentration.get('largest_holding_by_value', 'N/A')} — {percent(concentration.get('largest_holding_weight_pct'))}"),
                        ("Largest income source", f"{concentration.get('largest_income_contributor', 'N/A')} — {percent(concentration.get('largest_income_weight_pct'))}"),
                        ("Employer stock", employer_label),
                        ("Capital concentration", percent(employer.get("capital_concentration_pct")) if employer else percent(0) if espp_identity.get("employer_identified") else "Not applicable"),
                        ("Income concentration", percent(employer.get("income_concentration_pct")) if employer else percent(0) if espp_identity.get("employer_identified") else "Not applicable"),
                        ("ESPP", (concentration.get("employer_espp") or {}).get("espp_status") or format_status(bool(concentration.get("espp_concentration_flag")), enabled="Active", disabled="Not active")),
                    ])
                    espp_state = concentration.get("employer_espp") or {}
                    if espp_state.get("employer_identified"):
                        detail_cards([
                            ("Employer ticker", espp_state.get("employer_ticker") or "Not configured"),
                            ("ESPP participation", espp_state.get("espp_status", "Not active")),
                            ("Current employer shares", f"{espp_state.get('current_employer_shares', 0):,.4f}".rstrip('0').rstrip('.') if espp_state.get("holds_employer_stock") else "0 (none owned)"),
                            ("Current employer concentration", percent(espp_state.get("current_employer_concentration_pct"))),
                            ("ESPP contribution (biweekly)", currency(espp_state.get("espp_contribution_biweekly")) if espp_state.get("espp_contribution_biweekly") is not None else "Not configured"),
                            ("Purchase discount", percent(espp_state.get("espp_discount_pct")) if espp_state.get("espp_discount_pct") is not None else "Not configured"),
                            ("Purchase frequency", espp_state.get("purchase_frequency_label", "Not configured")),
                            ("Future employer exposure", "Expected from continuing purchases" if espp_state.get("future_employer_exposure") else "None configured"),
                        ])
                        guidance_text(espp_state.get("summary"))
                    guidance_text(concentration.get("guidance"))
                    historical = package.get("hd_historical_context", {})
                    if historical.get("available"):
                        economics = historical.get("documented_economics", {})
                        realized = historical.get("realized", {})
                        coverage = historical.get("coverage", {})
                        custody = historical.get("reconciliation", {}).get("current_custody", {})
                        reconciliation = historical.get("reconciliation", {})
                        ui.label("HD / ESPP Historical Context").classes("text-lg font-semibold mt-3")
                        ui.label(f"Custody reconciliation as of {custody.get('as_of_date', 'unknown')}").classes("text-sm text-gray-600 dark:text-gray-300")
                        detail_cards([
                            ("Documented ESPP Contributions", currency(economics.get("espp_employee_contributions"))),
                            ("Purchase Discount Benefit", currency(economics.get("espp_purchase_discount_benefit"))),
                            ("Documented Realized Gain", currency(realized.get("documented_realized_gain"))),
                            ("Broker-reported Realized Gain", currency(realized.get("broker_reported_realized_gain"))),
                            ("Reconstructed Realized Gain", currency(realized.get("reconstructed_realized_gain"))),
                            ("Equate HD Shares", str(custody.get("equate_shares", "Unknown"))),
                            ("Merrill HD Shares", str(custody.get("merrill_shares", "Unknown"))),
                            ("Combined Beneficial HD Shares", str(custody.get("combined_beneficial_shares", "Unknown"))),
                            ("Basis Coverage", percent_fraction(coverage.get("basis_coverage_pct"))),
                            ("Custody Reconciliation", str(reconciliation.get("phase3a_status", "Unavailable")).replace("_", " ").title()),
                            ("Lifetime Return Status", str((historical.get("summary") or {}).get("lifetime_return_status", "Unavailable")).title()),
                        ])
                        gains = historical.get("realized_gain_reconciliation")
                        if gains:
                            ui.label("HD realized gains by source").classes("text-base font-semibold mt-2")
                            cards = [("Historical documented gain (statements)", currency(gains.get("historical_documented_gain")))]
                            for account, parts in sorted((gains.get("recorded_by_account") or {}).items()):
                                for kind, label in (("reconstructed", "reconstructed"), ("broker_reported", "broker-reported")):
                                    if parts.get(kind):
                                        cards.append((f"{account} recorded gain ({label})", currency(parts[kind])))
                            cards.append(("Recorded gains total", currency(gains.get("recorded_total_gain"))))
                            cards.append(("Documented + recorded", currency(gains.get("combined_documented_and_recorded_gain")) if gains.get("combined_documented_and_recorded_gain") is not None else "Not combined"))
                            detail_cards(cards)
                            ui.label(gains.get("combined_unavailable_reason") or gains.get("basis_note", "")).classes("text-xs text-gray-500 dark:text-gray-400")
                            if gains.get("unresolved_recorded_sales"):
                                ui.label(f"{len(gains['unresolved_recorded_sales'])} recorded sale(s) have unresolved basis documentation and contribute no gain.").classes("text-xs text-amber-700")
                with ui.expansion("Contribution allocation").classes("w-full"):
                    records_table(package["contributions"].get("holdings", []))
                with ui.expansion("Income allocation and quality").classes("w-full"):
                    records_table(totals["income_allocation_by_asset_type"], "Income by asset type")
                    records_table(package["income_quality"], "Income quality")
                    analysis_ai['containers']['income_quality']=ui.column().classes('w-full')
                with ui.expansion("Projections and milestones").classes("w-full"):
                    snapshot = package["snapshot"]
                    metric_cards([("Projected 10-year value", currency(snapshot["projected_10y_value"])), ("Projected 20-year value", currency(snapshot["projected_20y_value"])), ("Active contributors", format_count(summary.get("active_contributors", 0)))])
                    ui.label(snapshot["projection_contribution_note"]).classes("text-gray-500 dark:text-gray-400")
                    snowball = package["snowball"]
                    ui.label("Snowball Tracker").classes("text-xl font-semibold mt-3")
                    ui.label("Snowball calculations exclude HD employer stock and ESPP activity. Regular portfolio contributions are used; ESPP and special contributions are excluded.").classes("text-sm text-gray-500 dark:text-gray-400")
                    metric_cards([
                        ("Annual Contributions", currency(snowball["annual_contribution"])),
                        ("Current Annual Income", currency(snowball["current_annual_income"])),
                        ("Income as % of Contributions", percent(snowball["income_vs_contribution_pct"])),
                    ])
                    ui.label("Milestones and Your Progress").classes("text-lg font-semibold mt-2")
                    for milestone in snowball["milestones"]:
                        with ui.card().classes("w-full min-w-0 gap-2"):
                            with ui.row().classes("w-full justify-between items-start gap-2"):
                                ui.label(milestone["name"]).classes("font-medium break-words")
                                ui.label(currency(milestone["target_annual_income"])).classes("font-medium")
                            ui.linear_progress(value=milestone["display_progress_pct"] / 100, show_value=False).classes("w-full")
                            years = milestone["years_to_reach"]
                            years_text = "N/A" if math.isinf(years) else f"{years:,.1f}"
                            ui.label(f'Progress: {percent(milestone["display_progress_pct"])} · Estimated years to reach: {years_text}').classes("text-sm text-gray-500 dark:text-gray-400")
                    next_milestone = snowball["next_milestone"]
                    ui.label("Next Milestone").classes("text-lg font-semibold mt-2")
                    detail_cards([
                        ("Your Next Target", next_milestone["name"]),
                        ("Amount Still Needed", currency(next_milestone["amount_still_needed"])),
                        ("Estimated Months Away", "N/A" if next_milestone["estimated_months_away"] is None else format_count(next_milestone["estimated_months_away"])),
                    ])
                    analysis_ai['containers']['projections_milestones']=ui.column().classes('w-full')
                with ui.expansion("Strategy Lab: projection methods, strategies, stress tests and ESPP (hypothetical)",value=False).props('data-testid=strategy-lab-expansion').classes("w-full min-w-0") as lab_expansion:
                    lab_area=ui.column().classes('w-full min-w-0')
                lab_expansion.on_value_change(lambda e: analysis_ai.__setitem__('lab_open',bool(e.value)))      # a rebuilt Analysis page reopens the Lab the owner had open (v2.3.8)
                lab_loaded={'done':False}
                async def open_strategy_lab(event, lab_area=lab_area, lab_loaded=lab_loaded) -> None:
                    # The Lab is calculated only on request (offline, local): opening the page, refreshing data or expanding sections never starts it.
                    if not event.value or lab_loaded['done'] or lab_loaded.get('button'): return
                    lab_loaded['button']=True
                    if analysis_ai.get('lab_requested'):
                        await calculate_strategy_lab(); return          # already requested in this session: a rebuilt page recalculates when reopened
                    with lab_area:
                        ui.label('The Strategy Lab compares strategies locally from your saved data. It makes no AI, SEC or market request and changes nothing you have saved.').classes('text-sm break-words')
                        ui.button('Calculate Strategy Lab', icon='calculate', on_click=lambda: calculate_strategy_lab()).props('data-testid=lab-calculate').classes('min-h-11')
                async def calculate_strategy_lab(lab_area=lab_area, lab_loaded=lab_loaded) -> None:
                    if lab_loaded['done']: return
                    lab_loaded['done']=True
                    analysis_ai['lab_requested']=True
                    lab_area.clear()
                    with lab_area:
                        spinner_row=ui.row().classes('items-center gap-2')
                        with spinner_row:
                            ui.spinner(size='md'); ui.label('Preparing the Strategy Lab from your saved data (no AI or market request)...').classes('text-sm')
                    try:
                        prepared=await lab_live_inputs()
                    except Exception as exc:
                        lab_loaded['done']=False
                        log_event(logging.getLogger('portfolio_tracker'),'strategy_lab_unavailable','Strategy Lab unavailable',error_type=type(exc).__name__)
                        lab_area.clear()
                        with lab_area: ui.label('Strategy Lab unavailable (%s). The rest of Analysis is unaffected.'%type(exc).__name__).classes('text-sm').props('data-testid=lab-error')
                        return
                    lab_area.clear()
                    from nicegui_app.strategy_lab_ui import render_strategy_lab
                    render_strategy_lab(lab_area, lab_context(prepared), analysis_ai.setdefault('lab_state',{}))
                lab_expansion.on_value_change(open_strategy_lab)
                if analysis_ai.get('lab_open') and analysis_ai.get('lab_requested'):
                    lab_expansion.set_value(True)             # fires open_strategy_lab, which recalculates locally (no AI, SEC or market request) because the owner had requested the Lab
                with ui.expansion("Yahoo intelligence and supplemental historical context").classes("w-full"):
                    ui.label("Network-heavy Yahoo intelligence is demand-driven. No research refresh controls are exposed.")
                    yahoo_area = ui.column().classes("w-full")
                    async def load_yahoo_intelligence() -> None:
                        yahoo_button.disable()
                        with yahoo_area:
                            pending = ui.label("Loading existing Yahoo-backed intelligence…")
                        try:
                            intelligence = await run.io_bound(yahoo_intelligence_package, metrics)
                            yahoo_export_state.retain(metrics, intelligence)
                            yahoo_area.clear()
                            with yahoo_area:
                                fund_context = intelligence.get("fund_lookthrough", {})
                                metric_cards([("Fund look-through coverage", percent(fund_context.get("fund_lookthrough_completeness_pct", 0.0))), ("Resolved fund exposure", currency(fund_context.get("resolved_value", 0.0))), ("Unresolved fund exposure", currency(fund_context.get("unresolved_value", 0.0)))])
                                records_table(intelligence["lookthrough"], "Fund look-through exposure")
                                records_table(intelligence["unresolved_lookthrough"], "Unresolved fund exposure")
                                records_table(intelligence["investment_intelligence"], "Investment intelligence")
                                records_table(intelligence["historical_context"], "Historical security context")
                                seasonality = intelligence["seasonality"]
                                if seasonality.get("chart_available"):
                                    monthly = seasonality.get("monthly_income", {})
                                    ui.label("Dividend Seasonality shows how your portfolio's estimated annual dividend income is distributed throughout the year based on expected payment timing. Taller bars indicate months when more dividend income is expected. This estimate uses available dividend data and may differ from actual payments.").classes("w-full text-sm leading-relaxed text-gray-600 dark:text-gray-300")
                                    ui.echart(dividend_seasonality_chart_options(monthly)).classes("w-full min-w-0 h-64 sm:h-80")
                                else:
                                    ui.label(str(seasonality.get("message", "Dividend seasonality is unavailable."))).classes("text-gray-500 dark:text-gray-400")
                        except Exception as exc:
                            pending.set_text(f"Yahoo intelligence could not be loaded: {exc}")
                        finally:
                            yahoo_button.enable()
                    yahoo_button = ui.button("Load Yahoo intelligence", on_click=load_yahoo_intelligence).classes("w-full sm:w-auto min-h-11")
            previous_rebuild=analysis_ai.get('_rebuilding',False)
            analysis_ai['_rebuilding']=True
            try:await refresh_analysis_intelligence()
            finally:analysis_ai['_rebuilding']=previous_rebuild
        except Exception as exc:
            area.clear()
            with area:
                ui.label(f"Analysis could not be loaded: {exc}").classes("text-red-600 dark:text-red-400")
        loaded["Portfolio Analysis"] = True

    ai_controls = {}

    async def run_global_ai() -> None:
        """Only this global click admits integrated provider execution."""
        if metrics is None:
            ui.notify("Portfolio data is still loading.", type="warning")
            return
        await render_ai()
        await ai_controls["analyze"]()

    ai_render_lock = asyncio.Lock()

    async def render_ai() -> None:
        # Freshness preparation yields to a worker. Serialize initial rendering
        # so simultaneous navigation/clicks cannot construct duplicate controls.
        async with ai_render_lock:
            await render_ai_content()

    async def render_ai_content() -> None:
        """Restore report/settings without requesting AI or changing financial data."""
        if loaded["AI Analysis"]:
            return
        options = ai_options()
        area = areas["AI Analysis"]
        interaction_guard.end(ai_protection.get("token"))  # this rebuild replaces the controls that held it
        ai_protection.update(token=None, focused=False)
        # Rebuilds replace the section (v2.3.2 appended a second copy of every control on a profile change).
        area.clear()
        with area:
            ui.label("AI Analysis").classes("text-2xl font-semibold")
            financial_summary_area=ui.column().classes('w-full min-w-0')
            async def render_current_financial_summary():
                from financial_source_resolution import adjustments_enabled
                financial_summary_area.clear()
                financial=snapshot_service.load_financial() if adjustments_enabled() else None
                if financial:
                    from research_calculations import current_adjusted
                    view=await run.io_bound(current_adjusted,holdings,metrics,coordinator.portfolio_path,hd_historical_context={})
                    with financial_summary_area:
                        render_financial_changes(view.state['audit'] if view else financial.get('audit'))
                        ui.label('AI interpretation: '+financial.get('ai_status','Unavailable')+'; saved commentary remains associated with its captured snapshot.').classes('text-sm')
            ai_controls['render_financial_summary']=render_current_financial_summary
            await render_current_financial_summary()
            ui.label("No request is sent until Run AI Analysis in the toolbar is clicked. Uses existing compact context and the 1min.AI provider.").classes("text-gray-500 dark:text-gray-400")
            saved = await run.io_bound(snapshot_service.load)
            current_freshness = 'unknown'
            if saved and saved.metadata and metrics is not None:
                research_rows = research_service.successful_export_rows([str(r.get("ticker", "")) for r in holdings])
                fw, external = yahoo_export_state.export_inputs(metrics, research_rows)
                current_snapshot = await run.io_bound(prepare_snapshot,holdings, metrics, saved.analysis_type, saved.model,
                    ai_controls.get("instructions", ""), history=history, portfolio_db_path=coordinator.portfolio_path,
                    fund_weights=fw, external_context=external, hd_historical_context=load_hd_historical_integration_context(metrics),
                    analysis_configuration=saved.metadata.get("analysis_configuration"))
                current_freshness = freshness(saved.metadata, current_snapshot)
                ai_context_stale["value"] = current_freshness == "outdated"
            # Retain the rendered component so a successful manual run can
            # immediately remove its warning without navigation or reload.
            stale_warning = ui.label(
                    "Portfolio information has changed since the last AI analysis. "
                    "Run AI Analysis to update the assessment."
                ).classes(
                    "w-full rounded-lg border border-amber-300 bg-amber-50 p-3 "
                    "text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 "
                    "dark:text-amber-100"
                )
            stale_warning.set_visibility(ai_context_stale["value"])
            from portfolio_enhanced_presentation import assessment_status_text
            freshness_label = ui.label(assessment_status_text("Not yet analyzed" if not saved else current_freshness, current_freshness, saved.completed_at_utc if saved else None)).classes("text-sm text-gray-500")
            review_area = ui.column().classes('w-full min-w-0')
            if not options["configured"]:
                ui.label("1min.AI is not configured. ONEMIN_AI_API_KEY is missing from the local environment.").classes("text-amber-700 dark:text-amber-300")
            from ai_preflight import FIELD_LABELS as _PROFILE_LABELS, profile_consequences as _profile_consequences, profile_gaps as _profile_gaps
            from investor_profile import InvestorProfileService as _ProfileService
            _gaps = _profile_gaps(_ProfileService(coordinator.portfolio_path).load())
            if _gaps:
                with ui.element("div").classes("w-full rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100").props('data-testid="profile-incomplete"'):
                    ui.label("Investor Profile incomplete: " + ", ".join(_PROFILE_LABELS[g] for g in _gaps) + ".").classes("font-medium")
                    ui.label("Unavailable until completed: " + "; ".join(_profile_consequences(_gaps)) + ".")
                    ui.button("Complete Investor Profile", icon="person", on_click=open_investor_profile).props("flat dense").classes("self-start")
            with ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-2 gap-3"):
                analysis_type = ui.select(options["analysis_types"], value=options["analysis_types"][0], label="Analysis type").classes(FULL_WIDTH_CONTROL)
                model = ui.select(options["models"], value=options["default_model"], label="Model").classes(FULL_WIDTH_CONTROL)
            instructions = ui.textarea(label="Optional instructions").classes("w-full").props("autogrow")

            def sync_ai_protection(_event: Any = None) -> None:
                """Protect the AI form from rebuilds while it holds typed instructions, non-default choices or focus."""
                needed = bool(instructions.value) or ai_protection["focused"] or model.value != options["default_model"] or analysis_type.value != options["analysis_types"][0]
                active = interaction_guard.is_active(ai_protection["token"])
                if needed and not active:
                    ai_protection["token"] = interaction_guard.begin("ai-instructions", "AI Analysis")
                elif not needed and active:
                    end_interaction(ai_protection["token"])
                    ai_protection["token"] = None

            def ai_focus(focused: bool) -> None:
                ai_protection["focused"] = focused
                sync_ai_protection()

            for ai_control in (instructions, model, analysis_type):
                ai_control.on_value_change(sync_ai_protection)
            instructions.on("focus", lambda _event: ai_focus(True))
            instructions.on("blur", lambda _event: ai_focus(False))
            with ui.card().classes("w-full min-w-0 min-h-32 overflow-hidden") as latest_card:
                ui.label("Latest analysis").classes("text-lg font-semibold")
                output = ui.markdown("No analysis has been run yet. Choose settings and use Run AI Analysis in the toolbar when ready.").classes(SAFE_RICH_OUTPUT)
                # Section invalidation must not replace the last successful
                # visible report with a placeholder before a failed new request.
                if saved:
                    from portfolio_ai_presentation import text as presentation_text
                    output.set_content(presentation_text(saved.result_markdown))
            from portfolio_ai_presentation import build_view, export_markdown, export_filename
            from nicegui_app.ai_assessment_ui import render_assessment
            assessment_area=ui.column().classes('w-full min-w-0 max-w-full')
            presentation_state=ai_controls.setdefault('assessment_presentation',{})
            current_view={'value':None}
            async def show_assessment(metadata,markdown,completed_at=None,view_freshness='unknown'):
                view=await run.io_bound(build_view,metadata,markdown,freshness=view_freshness,completed_at=completed_at)
                current_view['value']=view
                output.set_visibility(False)
                latest_card.set_visibility(False)   # the structured assessment replaces the plain-text card (no empty placeholder box)
                assessment_area.clear()
                with assessment_area: render_assessment(view,presentation_state)
            if saved:
                await show_assessment(saved.metadata,saved.result_markdown,saved.completed_at_utc,current_freshness)
            status = ui.label("").classes("w-full text-sm text-gray-600 dark:text-gray-300 break-words")
            with ui.expansion('Latest request diagnostics',value=False).classes('w-full min-w-0'):
                context_size = ui.label("").classes("w-full text-xs text-gray-500 dark:text-gray-400 break-words")
                validation_details = ui.markdown('').classes(SAFE_RICH_OUTPUT)
            def show_request_diagnostics(stats):
                """Display persisted complete-request estimates without private prompts."""
                if stats:
                    from portfolio_ai_presentation import table
                    findings=stats.get('validation_findings',[])
                    validation_details.set_content(('### Validation findings — blocking errors and nonblocking warnings\n'+table(findings)) if findings else '')
                    from portfolio_ai_presentation import duration_text
                    duration_phrase=(f"duration: {duration_text(stats.get('request_duration_seconds'))}; " if duration_text(stats.get('request_duration_seconds')) else "")
                    reviewed_note=("No AI request was made for this reviewed assessment; the sizes below describe the original, already completed generation. " if stats.get('publication_status')=='published_reviewed_derivative' else "")
                    context_size.set_text(
                        f"{reviewed_note}Complete AI request: {int(stats.get('request_chars', 0)):,} chars "
                        f"(~{int(stats.get('estimated_request_tokens', 0)):,} estimated input tokens). "
                        f"Portfolio context: {int(stats.get('before_chars', 0)):,} → {int(stats.get('after_chars', 0)):,} chars; "
                        f"validation: {int(stats.get('validation_before_chars', 0)):,} → {int(stats.get('validation_after_chars', 0)):,} chars; "
                        f"response template: {int(stats.get('response_template_chars', 0)):,} chars. "
                        f"Analysis contract: {int(stats.get('analysis_contract_chars', 0)):,} chars; source manifest: {int(stats.get('analysis_evidence_chars', 0)):,} chars. "
                        f"Estimated output tokens: {stats.get('estimated_output_tokens', 'unavailable')}; "
                        f"{duration_phrase}"
                        f"model: {stats.get('selected_model', 'unavailable')}; "
                        f"provider credits: {stats.get('actual_provider_credits') if stats.get('actual_provider_credits') is not None else 'unavailable'}.")
            if saved and saved.metadata:
                show_request_diagnostics(saved.metadata.get('context_diagnostics',{}))
            state = AIAnalysisState()
            request_active = {"value": False}
            snapshot_area = ui.column().classes("w-full min-w-0 gap-2")

            def render_snapshot(snapshot) -> None:
                if snapshot is not None:
                    from dataclasses import replace
                    from portfolio_ai_presentation import text as presentation_text
                    snapshot=replace(snapshot,result_markdown=presentation_text(snapshot.result_markdown))
                snapshot_area.clear()
                with snapshot_area:
                    ui.label("Last Analysis Snapshot").classes("text-lg font-semibold mt-2")
                    if snapshot is None:
                        with ui.card().classes("w-full min-w-0"):
                            ui.label("No saved AI analysis yet.").classes("font-medium")
                            ui.label("Run an analysis to create the first snapshot.").classes("text-sm text-gray-500 dark:text-gray-400")
                        return

                    def confirm_clear_snapshot(viewer: Any | None = None) -> None:
                        with managed_dialog("snapshot-clear") as dialog, ui.card().classes(CONFIRM_DIALOG_CARD):
                            ui.label("Clear the saved AI Analysis snapshot?").classes("text-lg font-semibold")
                            ui.label("This removes the saved last analysis result. It does not affect your portfolio data.").classes("text-sm text-gray-600 dark:text-gray-300")

                            async def clear_snapshot() -> None:
                                try:
                                    await critical_io("ai_analysis_snapshot_clear", snapshot_service.clear)
                                except ShutdownInProgress:
                                    return
                                except Exception as exc:
                                    ui.notify(f"Snapshot could not be cleared: {exc}", type="negative", timeout=0)
                                    return
                                dialog.close()
                                if viewer is not None:
                                    viewer.close()
                                render_snapshot(None)
                                ui.notify("Last AI Analysis snapshot cleared.", type="positive")

                            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                                ui.button("Clear Snapshot", icon="delete", color="negative", on_click=clear_snapshot).classes("w-full sm:w-auto min-h-11")
                                ui.button("Cancel", on_click=dialog.close).props("flat").classes("w-full sm:w-auto min-h-11")
                        dialog.open()

                    def open_snapshot_viewer() -> None:
                        with managed_dialog("snapshot-viewer") as viewer, ui.card().classes(SNAPSHOT_VIEWER_CARD):
                            with ui.row().classes("w-full shrink-0 items-start justify-between gap-3"):
                                ui.label("Last Analysis Snapshot").classes("text-xl sm:text-2xl font-semibold")
                                ui.button(icon="close", on_click=viewer.close).props("flat round aria-label='Close snapshot viewer'")
                            with ui.element("div").classes("w-full shrink-0 grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-800"):
                                with ui.column().classes("min-w-0 gap-1"):
                                    ui.label("Analysis Type").classes("text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400")
                                    ui.label(snapshot.analysis_type).classes("font-medium break-words")
                                with ui.column().classes("min-w-0 gap-1"):
                                    ui.label("Run Date/Time").classes("text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400")
                                    ui.label(friendly_eastern_timestamp(snapshot.completed_at_utc)).classes("break-words")
                                with ui.column().classes("min-w-0 gap-1"):
                                    ui.label("Model").classes("text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400")
                                    ui.label(snapshot.model).classes("break-words")
                            ui.separator().classes("shrink-0")
                            with ui.element("div").classes(SNAPSHOT_VIEWER_BODY):
                                ui.markdown(snapshot.result_markdown).classes(SNAPSHOT_RICH_OUTPUT)
                            with ui.element("div").classes(f"{RESPONSIVE_ACTIONS} shrink-0"):
                                ui.button("Clear Snapshot…", icon="delete_outline", on_click=lambda: confirm_clear_snapshot(viewer)).props("outline color=negative").classes("w-full sm:w-auto min-h-11")
                                ui.button("Close", on_click=viewer.close).props("outline").classes("w-full sm:w-auto min-h-11")
                        viewer.open()

                    with ui.card().classes("w-full min-w-0 overflow-hidden p-0"):
                        with ui.element("div").classes("hidden md:grid w-full grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1fr)_auto] gap-3 border-b px-4 py-2 text-xs font-semibold uppercase tracking-wide text-gray-500 dark:border-gray-700 dark:text-gray-400"):
                            for heading in ("Analysis Type", "Run Date/Time", "Model", "Action"):
                                ui.label(heading)
                        with ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1fr)_auto] items-center gap-3 px-4 py-3"):
                            with ui.column().classes("min-w-0 gap-0"):
                                ui.label("Analysis Type").classes("md:hidden text-xs uppercase text-gray-500 dark:text-gray-400")
                                ui.label(snapshot.analysis_type).classes("font-medium break-words")
                            with ui.column().classes("min-w-0 gap-0"):
                                ui.label("Run Date/Time").classes("md:hidden text-xs uppercase text-gray-500 dark:text-gray-400")
                                ui.label(friendly_eastern_timestamp(snapshot.completed_at_utc)).classes("text-sm break-words")
                            with ui.column().classes("min-w-0 gap-0"):
                                ui.label("Model").classes("md:hidden text-xs uppercase text-gray-500 dark:text-gray-400")
                                ui.label(snapshot.model).classes("text-sm break-words")
                            with ui.element("div").classes("flex flex-col sm:flex-row md:flex-col lg:flex-row gap-2"):
                                ui.button("View", icon="visibility", on_click=open_snapshot_viewer).classes("min-h-11")
                                ui.button("Clear…", icon="delete_outline", on_click=confirm_clear_snapshot).props("flat color=negative").classes("min-h-11")

            async def confirm_ai_preflight() -> bool:
                """Local, network-free check shown before credits are spent; explicit confirmation if anything is incomplete."""
                import copy
                from ai_preflight import build_preflight, local_validation
                from investor_profile import InvestorProfileService
                profile = InvestorProfileService(coordinator.portfolio_path).load()
                validation = None
                try:
                    # Same inputs the real run uses (cached Yahoo sector evidence and research rows): no new request is made.
                    research_rows = research_service.successful_export_rows([str(r.get("ticker", "")) for r in holdings])
                    pf_weights, pf_context = yahoo_export_state.export_inputs(metrics, research_rows)
                    validation = await run.io_bound(local_validation, copy.deepcopy(holdings), metrics.copy(deep=True),
                                                    copy.deepcopy(history), coordinator.portfolio_path,
                                                    fund_weights=pf_weights, external_context=pf_context)
                except Exception as exc:
                    logging.getLogger("portfolio_tracker").warning("AI preflight validation unavailable (%s).", type(exc).__name__)
                pre = build_preflight(profile, validation)
                ai_controls["preflight"] = pre
                if not pre["needs_confirmation"] and not pre["blocked"]:
                    return True
                decision: asyncio.Future = asyncio.get_running_loop().create_future()

                def finish(value: bool) -> None:
                    if not decision.done():
                        decision.set_result(value)

                with managed_dialog("ai-preflight") as preflight_dialog:
                    preflight_dialog.on_value_change(lambda e: None if e.value else finish(False))
                    with ui.card().classes("w-full max-w-xl").props('data-testid="ai-preflight"'):
                        ui.label("Before you spend AI credits").classes("text-xl font-semibold")
                        if pre["missing_fields"]:
                            ui.label("Your Investor Profile is incomplete. Missing: " + ", ".join(pre["missing_labels"]) + ".").classes("text-sm")
                            ui.label("These will be unavailable in this assessment (nothing is guessed):").classes("text-sm font-medium")
                            for text in pre["unavailable"]:
                                ui.label("• " + text).classes("text-sm")
                        if pre["failures"]:
                            ui.label("AI request blocked: these financial calculations fail independent verification. No credits will be spent until they are corrected.").classes("text-sm font-medium text-red-700")
                            for item in pre["failures"][:8]:
                                ui.label(f"• {item['id']}: application {item['application']} vs independent {item['expected']}").classes("text-sm break-words")
                                ui.label(item["remediation"]).classes("text-xs text-gray-500 ml-3")
                        if pre["limitations"]:
                            ui.label("Documented limitations (analysis can proceed; they are reported, not hidden):").classes("text-sm font-medium")
                            for item in pre["limitations"][:6]:
                                ui.label(f"• {item['id']}: {item['explanation']}").classes("text-xs break-words")
                        with ui.row().classes("w-full justify-end gap-2"):
                            if pre["missing_fields"]:
                                def complete_profile() -> None:
                                    finish(False)
                                    preflight_dialog.close()
                                    open_investor_profile()
                                ui.button("Complete Investor Profile", icon="person", on_click=complete_profile).props('data-testid="ai-preflight-profile"')
                            ui.button("Cancel", on_click=lambda: (finish(False), preflight_dialog.close())).props("flat")
                            if not pre["blocked"]:
                                ui.button("Continue anyway", icon="auto_awesome", on_click=lambda: (finish(True), preflight_dialog.close())).props('color=primary data-testid="ai-preflight-continue"')
                    preflight_dialog.open()
                return await decision

            async def analyze() -> None:
                if request_active["value"]:
                    return
                if not await confirm_ai_preflight():
                    return
                if request_active["value"]:
                    return
                request_active["value"] = True
                # An in-flight AI request owns this section's controls: never rebuild it underneath the request.
                ai_run_token = interaction_guard.begin("ai-run", "AI Analysis")
                progress_state = {"stage": "Preparing portfolio data"}
                import time
                execution_started=time.monotonic()
                progress_timer = ui.timer(.25, lambda: ai_progress_label.set_text(progress_state["stage"]+f' · {time.monotonic()-execution_started:.0f}s elapsed'))
                global_ai_button.disable()
                global_ai_button.props("loading")
                try:
                    status.set_text("Analyzing through 1min.AI…")
                    # Copy page data before yielding so a background refresh cannot
                    # mix a new holding frame with the captured market frame.
                    import copy
                    captured_holdings = copy.deepcopy(holdings)
                    captured_metrics = metrics.copy(deep=True)
                    from financial_source_resolution import input_revision
                    captured_revision=input_revision(captured_holdings,captured_metrics,material=True)
                    captured_history = copy.deepcopy(history)
                    research_rows = research_service.successful_export_rows([str(r.get("ticker", "")) for r in captured_holdings])
                    if yahoo_export_state.sector_sources_stale(captured_metrics):
                        # Explicit user action only: renew expired/missing Yahoo fund sector receipts (market data, never AI) so a one-hour
                        # lifetime cannot silently remove fund look-through from the assessment. Failure keeps the existing evidence.
                        progress_state["stage"] = "Refreshing fund sector data"
                        try:
                            renewed = await run.io_bound(yahoo_intelligence_package, captured_metrics)
                            yahoo_export_state.retain(captured_metrics, renewed)
                        except Exception as exc:
                            logging.getLogger("portfolio_tracker").warning("Fund sector refresh before the manual AI run failed (%s); existing evidence keeps its original receipt.", type(exc).__name__)
                    sector_warning = yahoo_export_state.sector_warning(captured_metrics)
                    if sector_warning:
                        logging.getLogger("portfolio_tracker").warning("Sector evidence for the manual AI run: %s", sector_warning)
                        ui.notify(sector_warning, type="warning", multi_line=True)
                    fund_weights, external_context = yahoo_export_state.export_inputs(captured_metrics, research_rows)
                    await critical_io("integrated_ai_analysis", execute_manual_analysis,
                        captured_holdings, captured_metrics, analysis_type.value, model.value, instructions.value or "",
                        service=snapshot_service, state=state, history=captured_history, enhanced=True,
                        publication_guard=lambda:input_revision(holdings,metrics,material=True)==captured_revision,
                        progress=lambda name: progress_state.update(stage=name),
                        portfolio_db_path=coordinator.portfolio_path,
                        fund_weights=fund_weights, external_context=external_context)

                    stats = state.context_diagnostics
                    show_request_diagnostics(stats)
                    if state.context_diagnostics.get('execution_status')=='controlled_stop':
                        status.set_text('Controlled stop: validated segment(s) checkpointed; nothing was published. Any previous assessment remains unchanged.')
                        ui.notify(state.error_message, type="info")
                    elif state.error_message:
                        from portfolio_ai_presentation import failure_message
                        previous_stamp=(current_view['value'] or {}).get('generated_at')
                        status.set_text(failure_message(state.context_diagnostics.get('failure_category'))+(' Previous successful assessment from '+str(previous_stamp)+' remains displayed.' if previous_stamp else ''))
                        ui.notify(state.error_message, type="negative")
                    else:
                        ai_controls["instructions"] = instructions.value or ""
                        current_research = research_service.successful_export_rows([str(r.get("ticker", "")) for r in holdings])
                        current_fw, current_external = yahoo_export_state.export_inputs(metrics, current_research)
                        current_snapshot = await run.io_bound(prepare_snapshot,holdings, metrics, analysis_type.value, model.value,
                            instructions.value or "", history=history, portfolio_db_path=coordinator.portfolio_path,
                            fund_weights=current_fw, external_context=current_external,
                            analysis_configuration=state.integrated_result.get("analysis_configuration"))
                        current_freshness = freshness(state.integrated_result, current_snapshot)
                        ai_context_stale["value"] = current_freshness == "outdated"
                        freshness_label.set_text(f"AI assessment: {readable_freshness(current_freshness)}")
                        stale_warning.set_visibility(ai_context_stale["value"])
                        from portfolio_ai_presentation import text as presentation_text
                        output.set_content(presentation_text(state.result_markdown))
                        await show_assessment(state.integrated_result,state.result_markdown,state.integrated_result.get('completed_at_utc'),current_freshness)
                        render_snapshot(await run.io_bound(snapshot_service.load))
                        analysis_ai['dirty']=True
                        insights_ai['dirty']=True
                        if ui_state.selected_navigation=='Portfolio Health':
                            loaded['Portfolio Health']=False
                            await render_health()
                        if ui_state.selected_navigation=='Portfolio Insights':
                            await refresh_insights_intelligence()
                        if ui_state.selected_navigation=='Portfolio Analysis':
                            await refresh_analysis_intelligence()
                        status.set_text(f"Completed with {state.result_model} at {state.generated_at}.")
                        ui.notify(f"Analysis completed with {state.result_model}", type="positive")
                except ShutdownInProgress:
                    state.error_message = "AI Analysis was not started because shutdown is in progress."
                except Exception as exc:
                    status.set_text("AI Analysis could not be completed and saved.")
                    ui.notify('Analysis could not be completed. Previous successful results are preserved.', type="negative", timeout=0)
                finally:
                    request_active["value"] = False
                    end_interaction(ai_run_token)
                    await render_current_financial_summary()
                    progress_timer.deactivate()
                    ai_progress_label.set_text(state.error_message or "AI Analysis completed. View the report in AI Analysis.")
                    refresh_research_status()
                    global_ai_button.enable()
                    global_ai_button.props(remove="loading")
            async def render_review_panel() -> None:
                """Owner-approved reviewed assessment: show its eligibility and publish exactly one through the normal validated workflow.
                Present only when the application was started with a reviewed derivative; never contacts the AI provider."""
                from portfolio_ai_publication import configured_review, eligibility, publish_reviewed_derivative, PublicationRefused, PublishingService
                from portfolio_ai_review import ReviewStore
                from portfolio_ai_segments import runtime_dir
                from portfolio_ai_presentation import eastern_timestamp
                review_area.clear()
                config = configured_review()
                if config is None or metrics is None: return
                try:
                    derivative = await run.io_bound(ReviewStore(config['store']).load, config['derivative_id'])
                    published = await run.io_bound(PublishingService(coordinator.portfolio_path, derivative, {}).published_ids)
                except Exception:
                    with review_area: ui.label('The reviewed assessment record could not be verified; nothing can be published.').classes('text-sm text-red-700')
                    return
                if derivative['derivative_id'] in published: return
                from portfolio_ai_acceptance import SnapshotStore
                configuration = {}
                current = None
                try:
                    stored = await run.io_bound(lambda: SnapshotStore(config['source_runtime'] / 'acceptance', ttl=10**9).load(derivative['snapshot_id']))
                    configuration = json.loads(stored.configuration_json)
                    research_rows = research_service.successful_export_rows([str(r.get("ticker", "")) for r in holdings])
                    fw, external = yahoo_export_state.export_inputs(metrics, research_rows)
                    current = await run.io_bound(prepare_snapshot, holdings, metrics, configuration.get('analysis_type'), configuration.get('model'), configuration.get('instructions', ''),
                        history=history, portfolio_db_path=coordinator.portfolio_path, fund_weights=fw, external_context=external,
                        hd_historical_context=load_hd_historical_integration_context(metrics), analysis_configuration=configuration)
                except Exception: current = None
                decision = eligibility(derivative, source_runtime=config['source_runtime'], runtime=runtime_dir(), current_snapshot=current, published_ids=published)
                approval = next((c['approval'] for c in derivative['corrections'] if c.get('approval')), None) or {}
                with review_area:
                    with ui.card().classes('w-full min-w-0 gap-1 border-l-4 border-sky-600').props('data-testid=reviewed-publication-panel'):
                        ui.label('Approved reviewed assessment ready for publication' if decision['eligible'] else 'Approved reviewed assessment — not publishable as current').classes('font-semibold break-words')
                        ui.label('Approved by %s on %s. Segment C citation correction only; no AI request will be made.' % (approval.get('reviewer', 'unknown'), eastern_timestamp(approval.get('approved_at')))).classes('text-sm break-words')
                        if decision.get('expires_at'): ui.label('Original snapshot expiration: ' + eastern_timestamp(decision['expires_at'])).classes('text-sm')
                        for reason in decision['reasons']: ui.label(reason).classes('text-sm text-amber-800 dark:text-amber-300 break-words')
                        async def publish() -> None:
                            if request_active["value"]: return
                            request_active["value"] = True; publish_button.disable()
                            try:
                                import copy
                                from financial_source_resolution import input_revision
                                captured_holdings = copy.deepcopy(holdings); captured_metrics = metrics.copy(deep=True)
                                captured_revision = input_revision(captured_holdings, captured_metrics, material=True)
                                research_rows = research_service.successful_export_rows([str(r.get("ticker", "")) for r in captured_holdings])
                                fw, external = yahoo_export_state.export_inputs(captured_metrics, research_rows)
                                await critical_io("reviewed_assessment_publication", publish_reviewed_derivative, review_store=ReviewStore(config['store']), derivative_id=config['derivative_id'],
                                    db_path=coordinator.portfolio_path, source_runtime=config['source_runtime'], runtime=runtime_dir(), holdings=captured_holdings, metrics=captured_metrics,
                                    current_snapshot=current, history=copy.deepcopy(history), publication_guard=lambda: input_revision(holdings, metrics, material=True) == captured_revision,
                                    portfolio_db_path=coordinator.portfolio_path, fund_weights=fw, external_context=external)
                                saved_now = await run.io_bound(snapshot_service.load)
                                research_rows = research_service.successful_export_rows([str(r.get("ticker", "")) for r in holdings])
                                current_fw, current_external = yahoo_export_state.export_inputs(metrics, research_rows)
                                after = await run.io_bound(prepare_snapshot, holdings, metrics, saved_now.analysis_type, saved_now.model, configuration.get('instructions', ''), history=history,
                                    portfolio_db_path=coordinator.portfolio_path, fund_weights=current_fw, external_context=current_external,
                                    analysis_configuration=saved_now.metadata.get("analysis_configuration"))
                                fresh_now = freshness(saved_now.metadata, after)
                                freshness_label.set_text(f"AI assessment: {readable_freshness(fresh_now)}")
                                ai_context_stale["value"] = fresh_now == "outdated"; stale_warning.set_visibility(ai_context_stale["value"])
                                await show_assessment(saved_now.metadata, saved_now.result_markdown, saved_now.completed_at_utc, fresh_now)
                                show_request_diagnostics(saved_now.metadata.get('context_diagnostics', {}))
                                render_snapshot(saved_now)
                                analysis_ai['dirty'] = True; insights_ai['dirty'] = True
                                review_area.clear()
                                status.set_text('Reviewed assessment published. No AI request was made.')
                                ui.notify('Reviewed assessment published (no AI request).', type='positive')
                            except PublicationRefused as exc:
                                status.set_text('Publication refused: ' + '; '.join(exc.reasons)); ui.notify('Publication refused. Nothing was changed.', type='warning', timeout=0)
                                publish_button.enable()
                            except Exception:
                                status.set_text('The reviewed assessment could not be published. Nothing was changed.'); ui.notify('Publication failed. Nothing was changed.', type='negative', timeout=0)
                                publish_button.enable()
                            finally:
                                request_active["value"] = False
                        publish_button = ui.button('Publish approved reviewed assessment', icon='publish', on_click=publish).classes('w-full sm:w-auto min-h-11').props('data-testid=publish-reviewed')
                        if not decision['eligible']: publish_button.disable()
            def clear_analysis() -> None:
                state.clear()
                assessment_area.clear()
                current_view['value']=None
                latest_card.set_visibility(True)
                output.set_visibility(True)
                output.set_content("No analysis has been run yet. Choose settings and use Run AI Analysis in the toolbar when ready.")
                status.set_text("")
                context_size.set_text("")
            async def download_analysis() -> None:
                view=current_view['value']
                if view is None:
                    fallback=await run.io_bound(lambda:resolve_analysis_download(snapshot_service, state))
                    if fallback:
                        selected=await run.io_bound(snapshot_service.load)
                        view=await run.io_bound(build_view,selected.metadata if selected else {},fallback,
                            completed_at=selected.completed_at_utc if selected else None)
                if view is None:
                    ui.notify("No AI analysis is available to download.", type="warning")
                    return
                try:
                    markdown=await run.io_bound(export_markdown,view)
                    ui.download(markdown.encode('utf-8'),export_filename(view))
                except Exception:
                    from portfolio_ai_presentation import event
                    event('export_failed',view.get('metadata'),export_status='failed')
                    ui.notify('Assessment export could not be prepared.',type='negative')
            history_options=await run.io_bound(snapshot_service.history_options)
            if history_options:
                async def select_history(e):
                    historical=await run.io_bound(snapshot_service.load_history,e.value)
                    if historical:
                        await show_assessment(historical.metadata,historical.result_markdown,historical.completed_at_utc,'historical selection; current freshness not evaluated')
                ui.select(history_options,label='Saved assessment history',on_change=select_history).classes('w-full min-w-0')
            with ui.element("div").classes(RESPONSIVE_ACTIONS):
                # Execution lives exclusively in the global toolbar.
                ai_controls["analyze"] = analyze
                ui.button("Clear analysis", icon="clear", on_click=clear_analysis).classes("w-full sm:w-auto min-h-11")
                ui.button("Download Markdown", icon="download", on_click=download_analysis).classes("w-full sm:w-auto min-h-11")
            render_snapshot(saved)
            await render_review_panel()
        loaded["AI Analysis"] = True

    async def refresh_insights_intelligence() -> None:
        """Rebuild approved Insights children using captured local inputs only."""
        try:
            await update_insights_intelligence()
        except Exception as exc:
            log_event(logging.getLogger('portfolio_tracker'),'insights_presentation_unavailable','Insights presentation unavailable',error_type=type(exc).__name__)
            for container in insights_ai['containers'].values():
                container.clear()
                with container: ui.label('AI presentation unavailable; existing financial calculations remain available.').classes('text-sm text-gray-500')

    async def update_insights_intelligence() -> None:
        """Capture current inputs without fetching or rebuilding baseline controls."""
        if not insights_ai['containers'] or metrics is None: return
        from financial_source_resolution import adjustments_enabled
        if adjustments_enabled() and not insights_ai.get('_rebuilding',False):
            insights_ai['_rebuilding']=True
            try:
                loaded['Portfolio Insights']=False
                await render_insights()
            finally:insights_ai['_rebuilding']=False
            return
        from nicegui_app.services.insights_intelligence import build_insights_intelligence
        saved=snapshot_service.load()
        metadata=saved.metadata if saved else None
        if saved and not metadata: metadata={'legacy_report_available':True}
        research=research_service.successful_export_rows([str(r.get('ticker','')) for r in holdings])
        weights,external=yahoo_export_state.export_inputs(metrics,research)
        captured=await run.io_bound(prepare_snapshot,holdings,metrics,
            saved.analysis_type if saved else 'Comprehensive Portfolio Review',saved.model if saved else 'not-requested','',
            history=history,portfolio_db_path=coordinator.portfolio_path,fund_weights=weights,external_context=external,
            hd_historical_context=insights_ai['hd_context'],analysis_configuration=(metadata or {}).get('analysis_configuration'))
        model=await run.io_bound(build_insights_intelligence,captured,metadata)
        for section,container in insights_ai['containers'].items():
            container.clear()
            with container: render_section_intelligence(model,section,records_table)
        insights_ai['dirty']=False
        # Store the revision actually rendered. A concurrent save during this
        # await must remain detectable by the next read-only refresh.
        insights_ai['revision']=saved_analysis_revision() if adjustments_enabled() else (metadata or {}).get('snapshot_id',saved.completed_at_utc) if saved else None

    async def render_insights() -> None:
        """Preserve deterministic layout and add three read-only AI contexts."""
        if loaded["Portfolio Insights"]:
            if insights_ai['dirty'] or insights_ai['revision']!=saved_analysis_revision():
                await refresh_insights_intelligence()
            return
        insights_ai['containers']={}
        area = areas["Portfolio Insights"]
        with area:
            ui.spinner(size="lg")
        hd_context = await run.io_bound(load_hd_historical_integration_context, metrics)
        insights_ai['hd_context']=hd_context
        from research_calculations import approved_package
        # One authoritative fund look-through: the same cached, eligibility-scoped Yahoo weights feed this summary, the detailed sections,
        # Health, validation, exports and AI context (previously this summary omitted them and reported 0% coverage).
        summary_weights,_summary_external=yahoo_export_state.export_inputs(metrics,research_service.successful_export_rows([str(r.get('ticker','')) for r in holdings]))
        package = await run.io_bound(
            approved_package,'insights',holdings,metrics,coordinator.portfolio_path,
            hd_historical_context=hd_context,fund_weights=summary_weights or None,
        )
        area.clear()
        with area:
            ui.label("Portfolio Insights").classes("text-2xl font-semibold")
            render_financial_changes(package.get('research_adjustments'))
            for observation in package["observations"]:
                ui.label(f"• {observation}")
            with ui.expansion("Allocation and diversification", value=True).classes("w-full"):
                insights_ai['containers']['allocation_diversification']=ui.column().classes('w-full')
                records_table(package["allocation"])
                records_table(package.get("economic_exposure", []), "Economic exposure")
                records_table(package.get("direct_sector", []), "Direct sector exposure")
            with ui.expansion("Contribution observations").classes("w-full"):
                records_table(package["contribution"]["rows"])
                historical = package.get("hd_historical_context", {})
                if historical.get("available"):
                    ui.label("HD / ESPP Historical Summary").classes("text-lg font-semibold mt-3")
                    detail_cards([
                        ("Documented ESPP Contributions", currency(historical.get("documented_economics", {}).get("espp_employee_contributions"))),
                        ("Discount Benefit", currency(historical.get("documented_economics", {}).get("espp_purchase_discount_benefit"))),
                        ("Basis Coverage", percent_fraction(historical.get("coverage", {}).get("basis_coverage_pct"))),
                        ("Lifetime Return", str(historical.get("summary", {}).get("lifetime_return_status", "Unavailable")).title()),
                    ])
            with ui.expansion("Yield and income observations").classes("w-full"):
                insights_ai['containers']['yield_income']=ui.column().classes('w-full')
                yield_context = package.get("yield", {})
                detail_cards([(human_label(key), format_field_value(key, value)) for key, value in yield_context.items() if not isinstance(value, (dict, list))])
                records_table(package.get("income_allocation", []), "Income allocation by asset type")
                records_table(package.get("income_quality", []), "Income quality")
            with ui.expansion("Fund look-through and completeness").classes("w-full"):
                insights_ai['containers']['fund_lookthrough']=ui.column().classes('w-full')
                fund_context = package.get("fund_lookthrough", {})
                render_fund_lookthrough(fund_context, records_table, intro="Sector coverage uses current provider-reported weights. It is not independently verified company-level holdings or overlap. Fixed-income funds without equity-sector data remain unresolved in the fund denominator.")
                ui.label("Combined sector exposure").classes("text-lg font-semibold mt-3")
                render_combined_exposure(package.get("combined_sector_exposure", {}), records_table)
                completeness = package.get("data_completeness", {})
                ui.label("Data completeness").classes("text-lg font-semibold mt-3")
                detail_cards([(human_label(key), format_field_value(key, value)) for key, value in completeness.items()])
            sustainability_panel('insights-sustainability')
        loaded["Portfolio Insights"] = True
        previous_rebuild=insights_ai.get('_rebuilding',False)
        insights_ai['_rebuilding']=True
        try:await refresh_insights_intelligence()
        finally:insights_ai['_rebuilding']=previous_rebuild

    async def render_health() -> None:
        """Share current captured Health with local checks and original saved AI.

        The global manual trigger remains the only execution path. Rebuilding
        this view on saved revisions or input invalidation performs local reads.
        """
        if (loaded["Portfolio Health"] and health_ai['revision']==saved_analysis_revision()
                and health_ai['enrichment_revision']==id(yahoo_export_state.package)):
            return
        area = areas["Portfolio Health"]
        area.clear()
        with area:
            ui.spinner(size="lg")
            ui.label("Calculating tracker health…")
        try:
            from nicegui_app.services.health_intelligence import build_health_intelligence
            hd_context = await run.io_bound(load_hd_historical_integration_context, metrics)
            saved=snapshot_service.load()
            metadata=saved.metadata if saved else None
            research=research_service.successful_export_rows([str(r.get('ticker','')) for r in holdings])
            weights,external=yahoo_export_state.export_inputs(metrics,research)
            captured=await run.io_bound(prepare_snapshot,holdings,metrics,
                saved.analysis_type if saved else 'Comprehensive Portfolio Review',saved.model if saved else 'not-requested','',
                history=history,portfolio_db_path=coordinator.portfolio_path,fund_weights=weights,external_context=external,
                hd_historical_context=hd_context,analysis_configuration=(metadata or {}).get('analysis_configuration'))
            package=captured.payload['health_score']
            intelligence=await run.io_bound(build_health_intelligence,captured,metadata)
            area.clear()
            with area:
                ui.label("Portfolio Health").classes("text-2xl font-semibold")
                render_financial_changes(captured.payload.get('research_adjustments'))
                ui.label(str(package.get("disclaimer", "Tracker-generated and not an objective investment rating."))).classes("w-full rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm font-medium text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100 break-words")
                metric_cards([("Overall health score", format_score(package.get("health_score"), out_of_100=True)), ("Largest holding", str(package.get("largest_holding", "N/A"))), ("Largest holding weight", percent(package.get("largest_holding_weight", 0.0)))])
                render_section_intelligence(intelligence,'overall',records_table)
                records_table([{"component": key, "score": value} for key, value in package.get("subscores", {}).items()], "Component scores")
                with ui.expansion('Component explanations and score drivers').classes('w-full'):
                    from health_ranking import COMPONENTS
                    for component in COMPONENTS:
                        with ui.expansion(component.replace('_',' ').title()).classes('w-full'):
                            render_section_intelligence(intelligence,component,records_table)
                records_table(package.get("strongest_areas", []), "Strongest areas")
                records_table(package.get("weakest_areas", []), "Weakest areas")
                if not package.get('strongest_areas') and package.get('subscores'):
                    ui.label('No distinct relative strongest or weakest areas: scores are equal or unavailable.').classes('text-sm')
                with ui.expansion('Relative ranking explanations').classes('w-full'):
                    render_section_intelligence(intelligence,'strongest_areas',records_table)
                    render_section_intelligence(intelligence,'weakest_areas',records_table)
                ui.label("Alerts").classes("text-lg font-semibold")
                for alert in package.get("alerts", []) or ["No health alerts."]:
                    ui.label(f"• {alert}").classes('break-words')
                health_espp = package.get("employer_espp") or {}
                if health_espp.get("employer_identified"):
                    ui.label(f"Employer stock and ESPP: {health_espp.get('summary', '')}").classes('text-sm break-words').props('data-testid=health-espp-status')
                sustainability_panel('health-sustainability')
                with ui.expansion('Alert evidence and source disclosures').classes('w-full'):
                    render_section_intelligence(intelligence,'alerts',records_table)
                    for note in package.get("notes", []): ui.label(f"• {note}").classes('break-words')
                    for key in ('data_quality_explanation','income_stability_explanation','risk_explanation'):
                        ui.label(str(package.get(key, ""))).classes('text-sm break-words')
                    from display_formatting import metric_unit
                    from nicegui_app.services.formatting import human_label
                    records_table([dict(metric=human_label(k),value=v,_unit=metric_unit(k)) for k,v in package.get('data_quality',{}).items()],'Data completeness')
                    exposure_view=captured.payload.get('exposure',{})
                    ui.label('Fund look-through and sector exposure evidence').classes('text-lg font-semibold mt-3')
                    render_fund_lookthrough(dict(fund_status=exposure_view.get('fund_status',[]),last_successful_refresh_at=exposure_view.get('fund_last_successful_refresh_at'),
                        records=exposure_view.get('look_through_exposure',[]),unresolved_records=exposure_view.get('unresolved_fund_exposure',[])),records_table)
                    render_combined_exposure(exposure_view.get('combined_sector_exposure',{}),records_table)
                with ui.expansion('Improvement observations and evidence limitations').classes('w-full'):
                    render_section_intelligence(intelligence,'improvement_observations',records_table,show_evidence=False)
                with ui.expansion('Scoring formula reference').classes('w-full'):
                    ui.label('Components clamp to 0–100 and round to two decimals before the weighted sum rounds to one decimal. Higher Risk means fewer modeled risk penalties.').classes('text-sm break-words')
                    ui.label('Canonical ties: Diversification, Concentration, Income Stability, Dividend Growth Potential, Total Return Potential, Risk, Data Quality. Tied cutoff selections avoid overlap when equivalent alternatives exist; all-equal scores have no relative labels.').classes('text-sm break-words')
                    records_table([dict(component=k,weight_pct=v) for k,v in package.get('health_score_methodology',{}).get('weights',{}).items()])
            from financial_source_resolution import adjustments_enabled
            health_ai['revision']=saved_analysis_revision() if adjustments_enabled() else (metadata or {}).get('snapshot_id',saved.completed_at_utc) if saved else None
            # Demand-loaded fund information can change Health even when stored
            # holdings and the last successful AI revision remain identical.
            health_ai['enrichment_revision']=id(yahoo_export_state.package)
        except Exception as exc:
            area.clear()
            with area:
                ui.label(f"Health could not be loaded: {exc}").classes("text-red-600 dark:text-red-400")
        loaded["Portfolio Health"] = True

    def render_history(selected_range: str = DEFAULT_HISTORY_RANGE) -> None:
        nonlocal history_range
        history_range = selected_range
        ui_state.history_range = selected_range
        area = areas["History"]
        area.clear()
        with area:
            ui.label("Historical Portfolio Value").classes("text-2xl font-semibold")
            ui.label("Nominal account value only—not investment return. No interpolation; monthly and live snapshot points are retained.").classes("text-gray-500 dark:text-gray-400")
            with ui.element("div").classes("w-full max-w-full overflow-x-auto"):
                selector = ui.toggle(list(HISTORY_RANGE_OPTIONS), value=selected_range).classes("min-w-max")
            chart_area = ui.column().classes("w-full")
            def update_chart(range_name: str) -> None:
                nonlocal history_range
                history_range = range_name
                ui_state.history_range = range_name
                chart_area.clear()
                package = history_package(history, range_name)
                with chart_area:
                    if not package["records"]:
                        ui.label("No portfolio history is available yet. Import verified statements or wait for a live snapshot.").classes(EMPTY_STATE)
                        return
                    summary = package["summary"]
                    metric_cards([("Starting value", currency(summary["starting_portfolio_value"])), ("Ending value", currency(summary["ending_portfolio_value"])), ("Value change", currency(summary["absolute_change"])), ("Value change %", percent(summary["percentage_change"])), ("History points", format_count(summary["point_count"]))])
                    ui.echart({"tooltip": {"trigger": "axis"}, "grid": {"left": 56, "right": 16, "top": 24, "bottom": 48, "containLabel": True}, "xAxis": {"type": "category", "data": package["series"]["dates"], "axisLabel": {"hideOverlap": True}}, "yAxis": {"type": "value", "scale": True, "axisLabel": {"formatter": "${value}"}}, "series": [{"name": "Portfolio value", "type": "line", "data": package["series"]["portfolio_values"], "areaStyle": {"opacity": 0.12}}]}).classes("w-full min-w-0 h-72 sm:h-96")
            selector.on_value_change(lambda event: update_chart(str(event.value)))
            update_chart(selected_range)
        loaded["History"] = True

    def render_system() -> None:
        if loaded["System"]:
            return
        package = operational_status(
            coordinator.portfolio_path,
            statement_service.source_dir,
            coordinator.history_path,
            application_port=PORT,
            database_refresh_interval_seconds=DB_REFRESH_INTERVAL_SECONDS,
        )
        portfolio_db = package["portfolio_database"]
        storage = package["statement_storage"]
        statement_folder = storage["folder"]
        history_db = storage["history_database"]
        application = package["application"]
        ai_status = ai_provider_status(ENVIRONMENT_STATUS)
        area = areas["System"]
        with area:
            ui.label("System").classes("text-2xl font-semibold")
            ui.label("Production application and shared local-storage status. Use the global Refresh Data action to refresh portfolio data.").classes("text-gray-500 dark:text-gray-400")
            system_detail_cards([
                ("Application", APPLICATION_NAME, False),
                ("Version", APPLICATION_VERSION, False),
            ])
            ui.label("Appearance").classes("text-lg font-semibold mt-2")
            ui.toggle(APPEARANCE_OPTIONS, value=appearance_storage[APPEARANCE_STORAGE_KEY]).bind_value(
                appearance_storage, APPEARANCE_STORAGE_KEY
            ).classes("w-full sm:w-auto")
            ui.label("System follows your device's appearance setting.").classes("text-sm text-gray-500 dark:text-gray-400")
            ui.label("Shared Data").classes("text-lg font-semibold mt-2")
            ui.label("Refreshes and verifies shared Portfolio Tracker data before switching between NiceGUI and Streamlit.").classes("text-sm text-gray-500 dark:text-gray-400")
            preparation_status = ui.column().classes("w-full min-w-0 gap-1")
            preparation_active = {"value": False}

            async def prepare_for_switch() -> None:
                if preparation_active["value"]:
                    return
                if lifecycle.active_operations:
                    ui.notify("Another protected write is active. Try preparing shared data again when it finishes.", type="warning")
                    return
                preparation_active["value"] = True
                prepare_button.disable()
                preparation_status.clear()
                with preparation_status:
                    ui.label("Preparing shared Portfolio Tracker data...").classes("text-sm text-blue-700 dark:text-blue-300")
                try:
                    result = await critical_io(
                        "prepare_shared_data",
                        prepare_shared_data,
                        coordinator.portfolio_path,
                        coordinator.history_path,
                        market_loader=current_market_data,
                        market_cache_clearer=clear_market_data_cache,
                    )
                    preparation_status.clear()
                    with preparation_status:
                        ui.label("Shared data is ready.").classes("font-semibold text-green-700 dark:text-green-300")
                        system_detail_cards([
                            ("Holdings", f"{result.holdings_status} ({result.holdings_count})", False),
                            ("Portfolio database", result.portfolio_database_status, False),
                            ("History database", result.history_database_status, False),
                            ("Market refresh", result.market_refresh_status, False),
                            ("Live snapshot", result.live_snapshot_status, False),
                            ("SQLite checkpoint", result.sqlite_checkpoint_status, False),
                        ])
                        ui.label("You can safely stop this app and start the other Portfolio Tracker interface.").classes("text-sm text-green-700 dark:text-green-300")
                    ui.notify("Shared data is ready.", type="positive")
                except ShutdownInProgress:
                    pass
                except Exception as exc:
                    preparation_status.clear()
                    stage = getattr(exc, "stage", "Shared data preparation")
                    with preparation_status:
                        ui.label("Shared data preparation did not complete.").classes("font-semibold text-red-600 dark:text-red-400")
                        ui.label(f"{stage} failed. Your existing data was not replaced.").classes("text-sm text-red-600 dark:text-red-400 break-words")
                    ui.notify(f"{stage} failed.", type="negative", timeout=0)
                finally:
                    preparation_active["value"] = False
                    prepare_button.enable()

            prepare_button = ui.button("Prepare Shared Data", icon="fact_check", on_click=prepare_for_switch).classes("w-full sm:w-auto min-h-11")
            ui.label("Runtime").classes("text-lg font-semibold mt-2")
            system_detail_cards([
                ("Application", application["framework"], False),
                ("Application port", application["port"], False),
                ("Database refresh interval", f'{application["database_refresh_interval_seconds"]} seconds', False),
            ])
            ui.label("AI Analysis").classes("text-lg font-semibold mt-2")
            system_detail_cards([
                ("Provider", ai_status["provider"], False),
                ("API configuration", ai_status["api_configuration"], False),
                ("Status", ai_status["status"], False),
                ("Current/default model", ai_status["model"], False),
                ("Configuration source", ai_status["configuration_source"], False),
            ])
            ui.label("Portfolio database").classes("text-lg font-semibold mt-2")
            system_detail_cards([
                ("Status", portfolio_db["status"], False),
                ("Configured path", portfolio_db["path"], True),
            ])
            ui.label("Statement storage").classes("text-lg font-semibold mt-2")
            system_detail_cards([
                ("Statements folder", statement_folder["status"], False),
                ("Statements folder path", statement_folder["path"], True),
                ("PDFs detected", format_count(statement_folder["pdf_count"]), False),
                ("Statement history database", history_db["status"], False),
                ("Statement history database path", history_db["path"], True),
            ])
            ui.label("Cache behavior").classes("text-lg font-semibold mt-2")
            ui.label("These intervals are informational. Cache refreshes continue to use the application’s existing behavior.").classes("text-gray-500 dark:text-gray-400")
            system_detail_cards([(name, format_interval(seconds), False) for name, seconds in package["cache_intervals_seconds"].items()])
        loaded["System"] = True

    async def refresh_section(name: str) -> None:
        """Render one section through its single lazy-render entry point.

        Centralizing dispatch prevents post-write refreshes from appending a
        second Holdings block. History is rebuilt with the range retained in
        page state rather than resetting the user's selection.
        """
        if name == "Holdings" and not loaded["Holdings"]: render_holdings()
        elif name == "Transactions" and not loaded["Transactions"]: render_transactions()
        elif name == "Portfolio Analysis": await render_analysis()
        elif name == "AI Analysis": await render_ai()
        elif name == "Portfolio Insights": await render_insights()
        elif name == "Portfolio Health": await render_health()
        elif name == "History" and not loaded["History"]: render_history(history_range)
        elif name == "Statement History": await render_statement_history()
        elif name == "HD / ESPP History": await render_hd_espp_history()
        elif name == "Supplemental Research": await render_supplemental_research()
        elif name == "System": render_system()

    async def invalidate_sections(names: Any, message: str) -> None:
        """Mark derived sections stale, immediately rebuilding only the visible one.

        v2.3.3: a section that an active interaction protects (an open dialog, unsaved holdings edits, AI
        instructions being typed) is never cleared. Its refresh is deferred, coalesced with later requests
        for the same section, and applied once when the interaction ends (``apply_pending_refreshes``).
        Sections that are not protected behave exactly as before, with expanded panels and the scroll
        position carried across the in-place rebuild.
        """
        ordered = tuple(dict.fromkeys(names))
        deferred = tuple(name for name in ordered if interaction_guard.protects(name))
        for name in deferred:
            interaction_guard.defer(name, message)
        runnable = tuple(name for name in ordered if name not in deferred)
        if "Holdings" in deferred and loaded["Holdings"]:
            await refresh_holdings_live_in_place()
        if not runnable:
            return
        interaction_guard.discard(runnable)

        def replace_with_placeholder(name: str) -> None:
            if name == "Transactions" and name in section_state:
                return  # keep the page (filters, sort, pagination); it refreshes its data in place when opened
            section_state.pop(name, None)
            areas[name].clear()
            with areas[name]:
                ui.label(message).classes("text-gray-500 dark:text-gray-400")

        async with render_lock:
            visible = canonical_navigation(ui_state.selected_navigation)
            rebuilding_visible = visible in runnable
            expansions = capture_expansions(areas[visible]) if rebuilding_visible else {}
            scroll = await read_scroll() if rebuilding_visible else None
            await invalidate_section_views(
                runnable,
                ui_state.selected_navigation,
                loaded,
                refresh_section,
                replace_with_placeholder,
            )
            if rebuilding_visible:
                restore_expansions(areas[visible], expansions)
                await write_scroll(scroll)

    async def select_navigation(value: object) -> None:
        name = canonical_navigation(value)
        ui_state.selected_navigation = name
        section_panels.value = name
        primary_tabs.value = primary_navigation_value(name)
        secondary_active_label.set_text(name if name not in PRIMARY_NAVIGATION_AREAS else "")
        secondary_active_label.set_visibility(name not in PRIMARY_NAVIGATION_AREAS)
        navigation_drawer.set_value(False)
        await refresh_section(name)

    async def navigate_primary(event: Any) -> None:
        if event.value is not None:
            await select_navigation(event.value)

    primary_tabs.on_value_change(navigate_primary)
    for drawer_name, drawer_button in drawer_buttons.items():
        drawer_button.on_click(lambda _event, name=drawer_name: select_navigation(name))
    system_button.on_click(lambda: select_navigation("System"))
    async def refresh_data(force: bool = False, *, timer_tick: bool = False) -> None:
        nonlocal holdings,history,metrics
        result = await refresh_guard.run(
            lambda: run.io_bound(coordinator.refresh, force),
            wait_if_busy=not timer_tick,
        )
        if result is None or not client_is_alive(page_client, lifecycle):
            return
        # Read-only propagation of profile edits from another browser session.
        current_profile = await run.io_bound(profile_service.load)
        if current_profile != profile_revision['value']:
            profile_revision['value'] = current_profile
            ai_context_stale['value'] = True
            analysis_ai['dirty'] = True
            await invalidate_sections(('Portfolio Analysis', 'Portfolio Insights', 'Portfolio Health', 'AI Analysis'), 'Investor profile changed; previous AI assessment may be outdated. Run AI manually to update it.')
        # Propagate research status/history from another manual session using
        # the existing read-only timer; cache expiry never launches research.
        refresh_research_status()
        # Another browser session may complete a manual analysis without any
        # holdings change. The existing read-only timer propagates its saved
        # revision, refreshing only approved visible child containers.
        if loaded['Portfolio Analysis'] and analysis_ai['revision']!=saved_analysis_revision():
            analysis_ai['dirty']=True
            if ui_state.selected_navigation=='Portfolio Analysis':
                if interaction_guard.protects('Portfolio Analysis'): interaction_guard.defer('Portfolio Analysis','Saved analysis changed in another session; refreshing.')
                else: await refresh_analysis_intelligence()
        if loaded['Portfolio Insights'] and insights_ai['revision']!=saved_analysis_revision():
            insights_ai['dirty']=True
            if ui_state.selected_navigation=='Portfolio Insights':
                if interaction_guard.protects('Portfolio Insights'): interaction_guard.defer('Portfolio Insights','Saved analysis changed in another session; refreshing.')
                else: await refresh_insights_intelligence()
        if loaded['Portfolio Health'] and health_ai['revision']!=saved_analysis_revision():
            if ui_state.selected_navigation=='Portfolio Health':
                if interaction_guard.protects('Portfolio Health'): interaction_guard.defer('Portfolio Health','Saved analysis changed in another session; refreshing.')
                else: await render_health()
        # Fund sector evidence: Refresh Data (force) renews missing/expired weights through the shared one-hour policy; the 20 s
        # timer only reads what the server's background worker has already renewed. Either way the views are rebuilt once,
        # through invalidate_sections, so open dialogs and unsaved entries stay protected. Never runs AI or full Yahoo Intelligence.
        await renew_fund_sectors(network=force)
        if not result.portfolio_changed and not result.history_changed and not result.metrics_changed:
            notify_data_listeners()
            return
        if result.portfolio_changed:
            holdings=result.holdings or []
        if result.metrics_changed:
            metrics=result.metrics
            yahoo_export_state.invalidate_if_changed(metrics)
        if result.history_changed:
            history=result.history or []
        # Cached financial data is current from here on; open dialogs review it (material changes are
        # explained, ordinary price moves only refresh displayed values) before any rendering is deferred.
        notify_data_listeners()
        plan = refresh_view_plan(
            ui_state.selected_navigation,
            metrics_changed=result.metrics_changed,
            history_changed=result.history_changed,
        )
        await invalidate_sections(
            plan["stale"],
            "Data changed; this section will refresh when opened.",
        )
        if client_is_alive(page_client, lifecycle):
            status.set_text(f"Refreshed {len(holdings)} holding records and {len(history)} history points")
    async def renew_fund_sectors(*, network: bool) -> None:
        """Bring this session's fund sector evidence up to date and rebuild dependent views once if it changed.

        ``network=True`` (start-up, Refresh Data) may request missing/expired weights - deduplicated process-wide and bounded by the
        existing freshness, unavailable and failure policies. ``network=False`` only reads the process cache.
        """
        captured = metrics
        if captured is None or getattr(captured, "empty", True):
            return
        try:
            package = await run.io_bound(refresh_fund_sector_weights if network else cached_fund_sector_package, captured)
        except Exception as exc:
            log_event(logging.getLogger("portfolio_tracker"), "fund_sector_renewal_failed", "Fund sector renewal failed; existing evidence keeps its receipt",
                      error_type=type(exc).__name__)
            return
        if not client_is_alive(page_client, lifecycle):
            return
        merged = yahoo_export_state.merge_sector_weights(captured, package)
        if yahoo_export_state.eligibility_changed(captured) or merged:
            ai_context_stale['value']=True
            analysis_ai['dirty']=True
            insights_ai['dirty']=True
            await invalidate_sections(('Portfolio Analysis','Portfolio Insights','Portfolio Health','AI Analysis'), 'Fund sector source evidence changed; coverage was recalculated without running AI.')
    async def refresh_after_holding_write() -> None:
        """Complete validate -> persist -> forced refresh -> view invalidation.

        The forced refresh reloads the committed rows and recalculates metrics.
        ``invalidate_sections`` immediately rebuilds visible Holdings while
        leaving hidden derived views lazy; this ordering prevents the former
        blank-placeholder-until-tab-switch regression.
        """
        ai_context_stale["value"] = True
        with post_save_refresh():
            await refresh_data(True)
            if not client_is_alive(page_client, lifecycle):
                return
            await invalidate_sections(
                ("Holdings", "Transactions", "Portfolio Analysis", "Portfolio Insights",
                 "Portfolio Health", "History", "AI Analysis", "Supplemental Research"),
                "Holdings changed; prior prepared output is stale and this section will refresh when opened.",
            )
    async def refresh_history_after_statement_write() -> None:
        """Reload only history-derived state; do not reload holdings or Yahoo data."""
        nonlocal history
        if lifecycle.is_shutting_down:
            return
        history = await run.io_bound(statement_service.performance_history)
        if not client_is_alive(page_client, lifecycle):
            return
        await invalidate_sections(
            ("History", "AI Analysis"),
            "Statement history changed; prior AI history context is stale and will refresh when opened.",
        )
        status.set_text(f"History refreshed with {len(history)} points; holdings were not reloaded")
    refresh_button.on_click(lambda: refresh_data(True))
    global_ai_button.on_click(run_global_ai)
    refresh_timer = ui.timer(DB_REFRESH_INTERVAL_SECONDS, lambda: refresh_data(False, timer_tick=True))
    page_client.on_disconnect(refresh_timer.deactivate)
    try:
        initial = await refresh_guard.run(
            lambda: run.io_bound(coordinator.refresh, True),
            wait_if_busy=True,
        )
        if initial is None or not client_is_alive(page_client, lifecycle):
            return
        holdings=initial.holdings or [];history=initial.history or [];metrics=initial.metrics
        render_holdings()
        status.set_text(f"Loaded {len(holdings)} holding records and {len(history)} history points")
        # Start-up renewal runs behind the first render (never blocking it) through the same deduplicated sector-only path.
        background_tasks.create(renew_fund_sectors(network=True), name="startup-fund-sector-renewal")
    except Exception as exc:
        if client_is_alive(page_client, lifecycle):
            status.set_text("Unable to load the read-only portfolio sources.")
            ui.notify(str(exc), type="negative", timeout=0)
    finally:
        if client_is_alive(page_client, lifecycle):
            spinner.set_visibility(False)


if __name__ in {"__main__", "__mp_main__"}:
    configure_nicegui_logging()
    log_event(
        logging.getLogger("portfolio_tracker"),
        "application_starting",
        f"{APPLICATION_NAME} v{APPLICATION_VERSION} starting",
        application_name=APPLICATION_NAME,
        application_version=APPLICATION_VERSION,
    )
    start_launcher_watchdog()
    start_shutdown_request_watcher(
        app.shutdown,
        worker_shutdown_callback=stop_background_workers_blocking,
        force_exit_callback=force_web_server_exit,
        server_state_callback=describe_web_server_state,
        final_exit_callback=lambda: os._exit(0),
    )
    ui.run(
        host=HOST,
        port=PORT,
        title=APPLICATION_NAME,
        favicon=FAVICON_PATH,
        reload=False,
        show=False,
        storage_secret=STORAGE_SECRET,
        # Passed through to uvicorn.Config: bound the wait for open connections and request tasks so the
        # lifespan shutdown (which stops the workers) always runs.
        timeout_graceful_shutdown=SERVER_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
    )
