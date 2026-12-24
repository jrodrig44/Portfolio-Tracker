from __future__ import annotations

import atexit
import logging
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd
from application_metadata import APPLICATION_NAME, APPLICATION_VERSION
from network_diagnostics import network_operation, diagnostic
from logging_setup import log_event
from nicegui_app.process_lifecycle import ShutdownInProgress, lifecycle

from nicegui_app.services.configuration import (
    MARKET_BACKGROUND_CHECK_INTERVAL_SECONDS,
    MARKET_BACKGROUND_REFRESH_INTERVAL_SECONDS,
    MARKET_CLOSE_GRACE_SECONDS,
)
from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator, RefreshResult
from nicegui_app.services.yahoo import (
    active_fund_tickers,
    clear_price_cache,
    current_market_data,
    refresh_fund_sector_weights,
    sector_renewal_due,
)


LOGGER = logging.getLogger("portfolio_tracker")
EASTERN = ZoneInfo("America/New_York")
WORKER_STOP_TIMEOUT_SECONDS = 5.0


@dataclass(frozen=True)
class MarketSessionState:
    now: datetime
    session_date: date | None
    session_open: datetime | None
    session_close: datetime | None
    is_open: bool
    final_refresh_due: bool


def market_session_state(
    now: datetime,
    *,
    calendar=None,
    close_grace_seconds: float = MARKET_CLOSE_GRACE_SECONDS,
) -> MarketSessionState:
    """Return today's NYSE regular-session state using timezone-aware UTC times."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    calendar = calendar or xcals.get_calendar("XNYS")
    now_utc = now.astimezone(timezone.utc)
    local_date = now.astimezone(EASTERN).date()
    session = pd.Timestamp(local_date)
    if not calendar.is_session(session):
        return MarketSessionState(now_utc, None, None, None, False, False)
    session_open = calendar.session_open(session).to_pydatetime().astimezone(timezone.utc)
    session_close = calendar.session_close(session).to_pydatetime().astimezone(timezone.utc)
    final_due = now_utc >= session_close + timedelta(seconds=close_grace_seconds)
    return MarketSessionState(
        now_utc,
        local_date,
        session_open,
        session_close,
        session_open <= now_utc < session_close,
        final_due,
    )


class MarketRefreshWorker:
    """Server-owned, browser-independent market and live-history refresher.

    The worker follows the NYSE calendar, refreshes at the configured roughly
    five-minute cadence while open, and performs one final post-close refresh.
    It shares the process refresh coordinator with connected clients but does
    not render UI or trigger expensive AI, intelligence, or research enrichment.
    Its lifetime belongs to the NiceGUI server rather than any browser session.
    """

    def __init__(
        self,
        *,
        coordinator: ReadOnlyRefreshCoordinator | None = None,
        refresh_interval_seconds: float = MARKET_BACKGROUND_REFRESH_INTERVAL_SECONDS,
        check_interval_seconds: float = MARKET_BACKGROUND_CHECK_INTERVAL_SECONDS,
        close_grace_seconds: float = MARKET_CLOSE_GRACE_SECONDS,
        clock: Callable[[], datetime] | None = None,
        state_loader: Callable[..., MarketSessionState] = market_session_state,
        price_cache_clearer: Callable[[], None] = clear_price_cache,
    ) -> None:
        self.coordinator = coordinator or ReadOnlyRefreshCoordinator(market_loader=current_market_data)
        self.refresh_interval_seconds = refresh_interval_seconds
        self.check_interval_seconds = check_interval_seconds
        self.close_grace_seconds = close_grace_seconds
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.state_loader = state_loader
        self.price_cache_clearer = price_cache_clearer
        self.last_refresh_at: datetime | None = None
        self.final_refresh_session: date | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lifecycle_lock = threading.Lock()
        self._last_logged_session: date | None = None

    def run_once(self) -> RefreshResult | None:
        now = self.clock()
        state = self.state_loader(now, close_grace_seconds=self.close_grace_seconds)
        if state.session_date != self._last_logged_session and state.session_date is not None:
            LOGGER.info(
                "NYSE session detected: session=%s open=%s close=%s",
                state.session_date, state.session_open, state.session_close,
            )
            self._last_logged_session = state.session_date
        closing = bool(
            state.session_date is not None
            and state.final_refresh_due
            and self.final_refresh_session != state.session_date
        )
        # The final refresh is tracked per exchange session so repeated polling
        # after close cannot repeatedly clear caches and rewrite today's row.
        regular_due = bool(
            state.is_open
            and (
                self.last_refresh_at is None
                or (state.now - self.last_refresh_at).total_seconds() >= self.refresh_interval_seconds
            )
        )
        if not regular_due and not closing:
            return None
        try:
            if closing:
                self.price_cache_clearer()
            with network_operation("market_refresh"):
                result = self.coordinator.refresh(force=True)
        except Exception:
            LOGGER.exception("Background market refresh temporarily failed; a later check will retry.")
            return None
        if closing:
            self.final_refresh_session = state.session_date
            LOGGER.info("Final NYSE closing market refresh completed: session=%s", state.session_date)
        else:
            self.last_refresh_at = state.now
            LOGGER.info("Background market refresh completed: session=%s", state.session_date)
        return result

    def run_sector_maintenance(self) -> list[str]:
        """Renew missing/expired Yahoo fund sector weights (v2.3.4), independent of the market session.

        Sector evidence expires after one hour whether or not the exchange is open, and it must exist at start-up, so this
        runs on every worker check - but it only makes a request when a fund is actually due. Funds confirmed unavailable
        (24 h) or recently failed (5 min) are skipped by the shared policy, and a lock shared with Refresh Data and page
        start-up prevents duplicate concurrent retrievals. Only ``funds_data`` is read: no prices, info or intelligence.
        """
        from nicegui_app.services.portfolio_data import load_holdings
        holdings = load_holdings(self.coordinator.portfolio_path)
        due = sector_renewal_due(holdings)
        if not due:
            return []
        with network_operation("fund_sector_renewal"):
            refresh_fund_sector_weights(holdings)
        LOGGER.info("Fund sector weights renewed in the background for %d fund(s).", len(due))
        return due

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                with lifecycle.critical_operation("market_refresh"):
                    self.run_once()
                    try:
                        self.run_sector_maintenance()
                    except ShutdownInProgress:
                        raise
                    except Exception:
                        LOGGER.exception("Background fund sector renewal failed; the next check retries within its backoff policy.")
            except ShutdownInProgress:
                break
            except Exception:
                LOGGER.exception("Background market worker check failed; a later check will retry.")
            self._stop_event.wait(self.check_interval_seconds)

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run, name="market-refresh-worker", daemon=True)
            self._thread.start()
        LOGGER.info(
            "Background market refresh worker started for %s v%s.",
            APPLICATION_NAME,
            APPLICATION_VERSION,
        )
        diagnostic(
            "market_worker_started",
            application_name=APPLICATION_NAME,
            application_version=APPLICATION_VERSION,
        )

    def stop(self, timeout_seconds: float = WORKER_STOP_TIMEOUT_SECONDS) -> bool:
        with self._lifecycle_lock:
            thread = self._thread
            self._stop_event.set()
        if thread is None:
            return True

        started = time.monotonic()
        log_event(
            LOGGER,
            "market_worker_stop_started",
            "Background market refresh worker stop started",
            timeout_seconds=timeout_seconds,
        )
        if thread is not threading.current_thread():
            thread.join(timeout=max(timeout_seconds, 0.0))
        stopped = not thread.is_alive()
        elapsed_ms = round((time.monotonic() - started) * 1000, 3)
        if stopped:
            with self._lifecycle_lock:
                if self._thread is thread:
                    self._thread = None
            log_event(
                LOGGER,
                "market_worker_stop_completed",
                "Background market refresh worker stopped",
                duration_ms=elapsed_ms,
            )
            diagnostic("market_worker_stopped", duration_ms=elapsed_ms)
            return True

        lifecycle.record_shutdown_issue("market_refresh_worker")
        log_event(
            LOGGER,
            "market_worker_stop_timed_out",
            "Background market refresh worker remains active after its stop timeout",
            duration_ms=elapsed_ms,
            timeout_seconds=timeout_seconds,
            thread_name=thread.name,
        )
        diagnostic(
            "market_worker_stop_timed_out",
            duration_ms=elapsed_ms,
            timeout_seconds=timeout_seconds,
            thread_name=thread.name,
        )
        return False


_worker = MarketRefreshWorker()


def start_market_refresh_worker() -> None:
    _worker.start()


def stop_market_refresh_worker(timeout_seconds: float = WORKER_STOP_TIMEOUT_SECONDS) -> bool:
    return _worker.stop(timeout_seconds)


atexit.register(stop_market_refresh_worker)
