"""Disposable NiceGUI server for the v2.3.3 refresh-preservation browser tests.

Synthetic HD/JEPI/SCHD data in a marked temporary root only. No provider, AI or production
database is reachable. Test-only controls (loopback, fixture-only):

* ``POST /test-mode/price/{ticker}/{value}``  - change the fixture market price (a market-only change)
* ``POST /test-mode/external-shares/{ticker}/{shares}`` - another session changes a position in the database
* ``POST /test-mode/external-hd-drip`` - another session records an HD dividend reinvestment via the service
* ``POST /test-mode/profile/{objective}`` - another session saves the Investor Profile
* ``GET  /test-mode/state.json`` - committed holdings, HD events and sales (for exactly-once assertions)
* ``--refresh-seconds`` shortens only this harness's automatic refresh timer; application code is untouched.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.manual_closed_positions import SCHEMA, available_port, install_isolation, session_root  # noqa: E402


def seed(root: Path) -> tuple[Path, Path, Path]:
    from hd_espp_history import HDESPPHistoryService
    from stash_history import ensure_history_schema
    portfolio, history, evidence = root / "portfolio.db", root / "history.db", root / "evidence.json"
    ensure_history_schema(history)
    HDESPPHistoryService(root / "pdfs", history).state()
    evidence.write_text(json.dumps({
        "transactions": [], "transfer_links": [], "transfer_lots": [], "failed_transfers": [], "realized_reconstruction": {},
        "position_checkpoints": [
            {"checkpoint_date": "2025-12-31", "custodian": "Computershare", "shares": "decimal:10.25",
             "source_document": "fixture", "source_type": "fixture", "confidence": "HIGH"},
            {"checkpoint_date": "2026-03-31", "custodian": "Merrill", "shares": "decimal:12",
             "source_document": "fixture", "source_type": "fixture", "confidence": "HIGH"}]}), encoding="utf-8")
    with closing(sqlite3.connect(portfolio)) as connection:
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='holdings'").fetchone():
            connection.execute(f"CREATE TABLE holdings ({SCHEMA}, holding_identity TEXT)")
            connection.executemany(
                "INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,asset_type,sector,holding_identity) VALUES (?,?,?,?,?,?,?,?)",
                [("HD", 22.25, 7100, 340, 9, "Stock", "Consumer Cyclical", "hd-id"),
                 ("JEPI", 100, 5200, 58.5, 4, "ETF", "Unclassified", "jepi-id"),
                 ("SCHD", 100, 2500, 30, 1, "ETF", "Unclassified", "schd-id"),
                 ("SDIV", 50, 1100, 24, 2.4, "ETF", "Unclassified", "sdiv-id"),
                 ("AGG", 40, 3900, 98, 3.5, "Bond Fund", "Unclassified", "agg-id"),
                 ("O", 60, 3300, 56, 3.1, "Stock", "Real Estate", "o-id"),
                 ("KO", 30, 1800, 62, 1.9, "Stock", "Consumer Defensive", "ko-id"),
                 ("ZZZ", 10, 400, 41, 0.5, "Stock", "", "zzz-id")])
            connection.commit()
    return portfolio, history, evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--refresh-seconds", type=float, default=0.0, help="harness-only automatic refresh interval")
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--worker", action="store_true", help="run the real MarketRefreshWorker (2 s check interval, exchange treated as closed)")
    args = parser.parse_args()
    root = session_root(args.root, args.reset)
    port = available_port(args.port)
    install_isolation(root)
    portfolio, history, evidence = seed(root)
    from nicegui import app
    import nicegui_app.main as application
    from nicegui_app.process_lifecycle import start_shutdown_request_watcher
    from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
    from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService  # noqa: F401
    from portfolio_statement_history import StatementHistoryService
    from hd_espp_history import HDESPPHistoryService
    from hd_sales import HDSaleService
    from investor_profile import InvestorProfileService
    (root / "stop.request").unlink(missing_ok=True)
    start_shutdown_request_watcher(app.shutdown)
    application.APPLICATION_NAME = "Portfolio Tracker - REFRESH HARNESS"
    application.PORT = port
    prices = {"HD": 340.0, "JEPI": 58.5, "SCHD": 30.0, "SDIV": 24.0, "AGG": 98.0, "O": 56.0, "KO": 62.0, "ZZZ": 41.0}
    # ---- fake Yahoo fund sector weights: no network, request counters, failure/aging controls ------------------------------
    from nicegui_app.services import yahoo as yahoo_module
    sector_fixture = {
        "JEPI": {"technology": 0.15, "financial_services": 0.12, "healthcare": 0.14, "real_estate": 0.04, "consumer_defensive": 0.2, "industrials": 0.1},
        "SCHD": {"technology": 0.2, "financial_services": 0.1, "healthcare": 0.15, "energy": 0.2, "consumer_defensive": 0.2, "industrials": 0.15},
        "SDIV": {"real_estate": 0.3, "financial_services": 0.3, "energy": 0.2, "utilities": 0.2},
        "AGG": {},
    }
    sector_control = {"mode": "ok", "requests": {}}

    class FakeFundsData:
        def __init__(self, ticker):
            self.ticker = ticker

        @property
        def sector_weightings(self):
            sector_control["requests"][self.ticker] = sector_control["requests"].get(self.ticker, 0) + 1
            if sector_control["mode"] == "fail":
                raise ConnectionError("synthetic Yahoo failure")
            if sector_control["mode"] == "empty":
                return {}
            return dict(sector_fixture.get(self.ticker, {}))

    class FakeProxy:
        def __init__(self, ticker):
            self.funds_data = FakeFundsData(ticker)
            self.info = {}

        def history(self, **kwargs):
            import pandas as pd
            return pd.DataFrame()

    yahoo_module.yf.Ticker = FakeProxy
    yahoo_module.yf.download = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network in harness"))
    counts = {"calls": 0, "portfolio_changed": 0, "metrics_changed": 0, "history_changed": 0}

    class CountingCoordinator(ReadOnlyRefreshCoordinator):
        """Counts refreshes so browser evidence can prove that refreshes really ran."""
        def refresh(self, force=False):
            result = super().refresh(force)
            counts["calls"] += 1
            for key in ("portfolio_changed", "metrics_changed", "history_changed"):
                counts[key] += 1 if getattr(result, key, False) else 0
            return result

    application.ReadOnlyRefreshCoordinator = lambda **kw: CountingCoordinator(portfolio, history, market_loader=lambda tickers: (dict(prices), {}))
    application.StatementHistoryService = lambda **kw: StatementHistoryService(source_dir=root / "statements", db_path=history)
    application.HDESPPHistoryService = lambda **kw: HDESPPHistoryService(source_dir=root / "hd-statements", db_path=history)
    application.HDSaleService = lambda p, h, *a, **kw: HDSaleService(p, h, evidence)
    application.load_hd_historical_integration_context = lambda *a, **kw: {"available": False}

    def no_ai(*a, **kw):
        raise RuntimeError("AI generation is disabled in the refresh harness; no credits can be consumed")
    application.run_ai_analysis = no_ai
    application.execute_manual_analysis = no_ai
    if args.refresh_seconds:
        application.DB_REFRESH_INTERVAL_SECONDS = args.refresh_seconds  # harness only; production constant untouched

    if args.worker:
        from nicegui_app.market_refresh_worker import MarketRefreshWorker, MarketSessionState
        from datetime import timezone

        def closed(now, close_grace_seconds=0.0, calendar=None):
            return MarketSessionState(now.astimezone(timezone.utc), None, None, None, False, False)
        worker = MarketRefreshWorker(coordinator=CountingCoordinator(portfolio, history, market_loader=lambda tickers: (dict(prices), {})),
                                     check_interval_seconds=2.0, state_loader=closed)
        app.on_startup(worker.start)
        app.on_shutdown(worker.stop)

    @app.post("/test-mode/yahoo-mode/{mode}")
    def yahoo_mode(mode: str):
        sector_control["mode"] = mode
        return sector_control

    @app.post("/test-mode/age-sectors")
    def age_sectors():
        """Make every cached sector receipt older than the one-hour policy (monotonic cache and wall-clock receipt)."""
        from datetime import timedelta
        for key, (stamp, value) in list(yahoo_module._cache.items()):
            if key[1] == "fund_sector_weights":
                yahoo_module._cache[key] = (stamp - 7200, value)
        for ticker in list(yahoo_module._fund_receipts):
            yahoo_module._fund_receipts[ticker] -= timedelta(hours=2)
        yahoo_module._sector_outcomes.clear()
        return {"aged": True}

    @app.post("/test-mode/clear-sector-outcomes")
    def clear_outcomes():
        yahoo_module._sector_outcomes.clear()
        return {}

    @app.get("/test-mode/sector-requests")
    def sector_requests():
        return {"requests": dict(sector_control["requests"]), "mode": sector_control["mode"], "renewal_calls": getattr(yahoo_module, "_sector_request_count", None)}

    @app.get("/test-mode/refresh-count")
    def refresh_count():
        return counts

    @app.post("/test-mode/price/{ticker}/{value}")
    def set_price(ticker: str, value: float):
        prices[ticker.upper()] = float(value)
        return prices

    @app.post("/test-mode/external-shares/{ticker}/{shares}")
    def external_shares(ticker: str, shares: float):
        with closing(sqlite3.connect(portfolio)) as connection:
            connection.execute("UPDATE holdings SET shares=? WHERE ticker=?", (shares, ticker.upper()))
            connection.commit()
        return {"ticker": ticker, "shares": shares}

    @app.post("/test-mode/external-hd-drip")
    def external_drip():
        result = HDSaleService(portfolio, history, evidence).record_event(
            event_type="DIVIDEND_REINVESTMENT", account="Equate", event_date="2026-09-17", shares="0.05", gross_amount="15.00",
            fees="0.60", amount="14.40", unit_price="288.00", confirmed=True, submission_token="external-session-drip")
        return {"event_id": result["event_id"]}

    @app.post("/test-mode/profile/{objective}")
    def external_profile(objective: str):
        from investor_profile import ProfileDraft
        editor = ProfileDraft(InvestorProfileService(portfolio))
        values = dict(editor.values)
        values["primary_goal"] = objective
        editor.save(values)
        return {"primary_goal": objective}

    @app.get("/test-mode/state.json")
    def state():
        with closing(sqlite3.connect(portfolio)) as connection:
            connection.row_factory = sqlite3.Row
            holdings = [dict(r) for r in connection.execute("SELECT ticker,shares,amount_invested FROM holdings ORDER BY ticker")]
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            events = [dict(r) for r in connection.execute("SELECT event_id,event_type,account,shares,status FROM hd_account_events")] if "hd_account_events" in tables else []
            sales = [dict(r) for r in connection.execute("SELECT transaction_id,ticker,shares,transaction_status FROM transactions")] if "transactions" in tables else []
        return {"holdings": holdings, "hd_events": events, "sales": sales, "prices": prices}

    url = f"http://127.0.0.1:{port}"
    if args.state_file:
        args.state_file.write_text(json.dumps({"url": url, "root": str(root), "test_mode": True}), encoding="utf-8")
    print(f"REFRESH HARNESS {url} root={root}", flush=True)
    application.ui.run(host="127.0.0.1", port=port, title=application.APPLICATION_NAME, reload=False, show=False,
                       storage_secret="harness-only", favicon=None)


if __name__ in {"__main__", "__mp_main__"}:
    main()
