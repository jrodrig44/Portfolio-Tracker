"""Disposable NiceGUI server for the v2.3.8 browser tests.

Synthetic data in a marked temporary root only (an employer stock with ZERO shares and an active ESPP, per-holding regular
contributions including zero, a 1,000-character multiline objective, fake Yahoo quotes/dividends). The provider transport is blocked: a
saved assessment is produced locally by the mocked segmented pipeline (no network, no credits) so the AI Analysis page can show the
current-versus-recommended comparison. No production database, provider or SEC host is reachable.

Test-only controls (loopback, fixture-only): ``POST /test-mode/employer-dividend/{ok|missing}``, ``POST /test-mode/price/{ticker}/{value}`` (the next refresh sees a changed market price), ``GET /test-mode/refresh-count`` (how many
refreshes the page timer processed and how many reported changed data; ``browser_v238_refresh.cjs`` waits on it), ``POST /test-mode/lab-delay|lab-fail`` and ``GET /test-mode/state.json``.

The page timer: ``V238_HARNESS_REFRESH_SECONDS`` (default 3600) slows it for the suites that test strategies, evidence and exports rather than the timer; the value ``production`` keeps the application's own
20-second constant, which is what the refresh suite uses.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.manual_closed_positions import SCHEMA, available_port, install_isolation, session_root  # noqa: E402

MODEL = "gpt-6.2-sol"
OBJECTIVE = ("Build dependable, growing dividend income for retirement.\nKeep income sources diversified across sectors and asset classes.\n"
             "Prefer steady dividend growth over the highest current yield; accept a modest reduction in immediate income if long-term growth improves. " * 2)[:1000]
HOLDINGS = [  # ticker, shares, invested, price, dividend/share, type, sector, regular biweekly contribution
    ("EMP", 0, 0, 310.0, 9.0, "Stock", "Industrials", 0),
    ("AAA", 40, 1800, 56.0, 4.6, "ETF", "Unclassified", 60),
    ("BBB", 150, 1900, 12.4, 1.5, "REIT", "Real Estate", 40),
    ("CCC", 70, 1700, 24.0, 2.3, "ETF", "Unclassified", 50),
    ("DDD", 40, 1200, 28.0, 1.1, "ETF", "Unclassified", 70),
    ("EEE", 6, 590, 98.0, 3.9, "Bond Fund", "Unclassified", 60),
    ("FFF", 0.5, 40, 86.0, 2.4, "ETF", "Unclassified", 0),
]
PROFILE = dict(primary_goal=OBJECTIVE, risk_tolerance="Moderate", investment_horizon_years=20, regular_biweekly_contribution=280.0,
               espp_biweekly_contribution=100.0, espp_discount_pct=15.0, employer_stock_ticker="EMP")


def seed(root: Path) -> tuple[Path, Path, Path]:
    from hd_espp_history import HDESPPHistoryService
    from stash_history import ensure_history_schema
    portfolio, history, evidence = root / "portfolio.db", root / "history.db", root / "evidence.json"
    ensure_history_schema(history)
    HDESPPHistoryService(root / "pdfs", history).state()
    evidence.write_text(json.dumps({"transactions": [], "transfer_links": [], "transfer_lots": [], "failed_transfers": [], "realized_reconstruction": {},
                                    "position_checkpoints": []}), encoding="utf-8")
    with closing(sqlite3.connect(portfolio)) as connection:
        connection.execute(f"CREATE TABLE IF NOT EXISTS holdings ({SCHEMA}, holding_identity TEXT, dividend_mode TEXT DEFAULT 'automatic')")
        if not connection.execute("SELECT 1 FROM holdings").fetchone():
            for ticker, shares, invested, price, dividend, kind, sector, contribution in HOLDINGS:
                employer = ticker == "EMP"
                connection.execute(
                    "INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,asset_type,sector,regular_biweekly_contribution,"
                    "espp_biweekly_contribution,espp_contribution_biweekly,employer_stock,espp_enabled,is_espp,espp_discount,espp_discount_pct,"
                    "espp_purchase_frequency_months,espp_purchase_frequency,holding_identity,dividend_mode) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ticker, shares, invested, None, None, kind, sector, contribution, 100.0 if employer else 0.0, 100.0 if employer else 0.0,
                     int(employer), int(employer), int(employer), .15 if employer else 0.0, 15.0 if employer else 0.0, 6, "every_6_months" if employer else "",
                     ticker.lower() + "-id", "automatic"))
        connection.commit()
    from investor_profile import InvestorProfileService
    InvestorProfileService(portfolio).save(PROFILE)
    return portfolio, history, evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-assessment", action="store_true")
    parser.add_argument("--employer-dividend", choices=("ok", "missing"), default="ok")
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--market-delay", type=float, default=0.0, help="seconds each market/refresh load takes (reproduces a slow background refresh)")
    parser.add_argument("--render-delay", type=float, default=0.0, help="seconds the Insights/Health package build takes (reproduces a slow section render)")
    args = parser.parse_args()
    root = session_root(args.root, args.reset)
    port = available_port(args.port)
    install_isolation(root)
    os.environ['PORTFOLIO_LAB_SETTINGS_PATH'] = str(root / 'lab_settings.json')
    os.environ['PORTFOLIO_SECURITY_EVIDENCE_PATH'] = str(root / 'security_projection_evidence.json')
    os.environ['PORTFOLIO_LAB_STRATEGIES_PATH'] = str(root / 'lab_strategies.json')
    os.environ['PORTFOLIO_LAB_HYPOTHETICAL_PATH'] = str(root / 'lab_hypothetical.json')
    os.environ['PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH'] = str(root / 'sustainability_evidence.json')
    portfolio, history, evidence = seed(root)
    from nicegui import app
    import nicegui_app.main as application
    # Harness only (the production constant is untouched): the 20-second page refresh timer rebuilds the Analysis page, which collapses its sections in the middle of a browser step.
    # This suite tests strategies, evidence and exports, not the timer, so the timer is slowed; the timer itself is covered by browser_refresh_preservation and browser_v237.
    # V238_HARNESS_REFRESH_SECONDS=production keeps the real constant (20 s) untouched: the refresh-preservation suite must run on the production timer.
    refresh_setting = os.environ.get("V238_HARNESS_REFRESH_SECONDS", "3600")
    if refresh_setting != "production":
        application.DB_REFRESH_INTERVAL_SECONDS = float(refresh_setting)
    from nicegui_app.process_lifecycle import start_shutdown_request_watcher
    from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
    from portfolio_statement_history import StatementHistoryService
    from hd_espp_history import HDESPPHistoryService
    from hd_sales import HDSaleService
    from portfolio_dividends import DividendYieldMap
    (root / "stop.request").unlink(missing_ok=True)
    start_shutdown_request_watcher(app.shutdown)
    application.APPLICATION_NAME = "Portfolio Tracker - v2.3.8 HARNESS"
    application.PORT = port
    prices = {row[0]: row[3] for row in HOLDINGS}
    dividends = {row[0]: row[4] for row in HOLDINGS}
    dividends_map = dividends
    control = {"employer_dividend": args.employer_dividend}
    history_calls = []

    from nicegui_app.services import yahoo as yahoo_module

    class FakeFunds:
        sector_weightings = {}

    class FakeProxy:
        def __init__(self, ticker):
            self.ticker = ticker
            self.funds_data = FakeFunds()
            # a security that is not a holding (a hypothetical fund the browser test registers) answers with a synthetic fund profile; holdings keep an empty profile
            self.info = {} if ticker in prices else dict(longName='Synthetic Total Market Fund', quoteType='ETF', category='Large Blend', netExpenseRatio=0.04)

        def history(self, **kwargs):
            """Synthetic, deterministic ten-year history (monthly): price drifts up 3% a year, distributions grow 2% a year; one cut for BBB."""
            import pandas as pd
            period = kwargs.get("period", "")
            history_calls.append((self.ticker, period))
            if period != "10y":
                return pd.DataFrame()
            index = pd.date_range("2016-01-15", periods=121, freq="MS") + pd.Timedelta(days=14)
            base = prices.get(self.ticker, 50.0)
            closes = [base * 0.75 * (1.03 ** (i / 12.0)) for i in range(121)]
            dividends = []
            for stamp in index:
                if stamp.month in (6, 12):
                    amount = dividends_map.get(self.ticker, 1.0) / 2.0 * (1.02 ** (stamp.year - 2016))
                    if self.ticker == "BBB" and stamp.year in (2020, 2021):
                        amount *= 0.5
                    dividends.append(amount)
                else:
                    dividends.append(0.0)
            return pd.DataFrame({"Close": closes, "Adj Close": [c * 1.02 for c in closes], "Dividends": dividends}, index=index)

    yahoo_module.yf.Ticker = FakeProxy
    yahoo_module.yf.download = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network in harness"))

    def market(tickers):
        if args.market_delay and control.get("slow"):
            import time
            time.sleep(args.market_delay)
            control["market_loads"] = control.get("market_loads", 0) + 1
        now = datetime.now(timezone.utc).isoformat()
        yields = DividendYieldMap()
        for ticker in tickers:
            ticker = str(ticker).upper()
            if ticker not in prices or (ticker == "EMP" and control["employer_dividend"] == "missing"):
                continue
            yields[ticker] = dividends[ticker] / prices[ticker] * 100
            yields.dividend_evidence[ticker] = dict(info=dict(dividendRate=dividends[ticker], trailingAnnualDividendRate=dividends[ticker],
                                                              quoteType="EQUITY" if ticker == "EMP" else "ETF"), retrieved_at=now)
        return dict(prices), yields

    if args.render_delay:
        import time
        import research_calculations
        original_package = research_calculations.approved_package

        def slow_package(*a, **kw):
            if control.get("slow"):
                time.sleep(args.render_delay)
            control["package_builds"] = control.get("package_builds", 0) + 1
            return original_package(*a, **kw)
        research_calculations.approved_package = slow_package
    counts = {"calls": 0, "portfolio_changed": 0, "metrics_changed": 0, "history_changed": 0}

    class CountingCoordinator(ReadOnlyRefreshCoordinator):
        """Counts refreshes so browser evidence can prove that refreshes were really processed (a processed refresh changed the data)."""
        def refresh(self, force=False):
            result = super().refresh(force)
            counts["calls"] += 1
            for key in ("portfolio_changed", "metrics_changed", "history_changed"):
                counts[key] += 1 if getattr(result, key, False) else 0
            return result
    application.ReadOnlyRefreshCoordinator = lambda **kw: CountingCoordinator(portfolio, history, market_loader=market)
    application.StatementHistoryService = lambda **kw: StatementHistoryService(source_dir=root / "statements", db_path=history)
    application.HDESPPHistoryService = lambda **kw: HDESPPHistoryService(source_dir=root / "hd-statements", db_path=history)
    application.HDSaleService = lambda p, h, *a, **kw: HDSaleService(p, h, evidence)
    application.load_hd_historical_integration_context = lambda *a, **kw: {"available": False}

    def no_ai(*a, **kw):
        raise RuntimeError("AI generation is disabled in the v2.3.8 harness; no credits can be consumed")
    application.run_ai_analysis = no_ai
    application.execute_manual_analysis = no_ai

    if not args.no_assessment:
        seed_assessment(root, portfolio, history, market)

    # v2.3.7 race tests: slow down or fail ONLY the selection-change recalculation (the page calls build_selection_sections from ``build_sections``).
    import strategy_lab_report as lab_report
    original_sections = lab_report.build_selection_sections

    def controlled_sections(*a, **kw):
        import sys, time
        if sys._getframe(1).f_code.co_name == "build_sections":
            control["section_calls"] = control.get("section_calls", 0) + 1
            if control.get("lab_delay"):
                time.sleep(float(control["lab_delay"]))
            if control.get("lab_fail"):
                raise RuntimeError("injected calculation failure")
        import time as _t
        t0 = _t.perf_counter()
        try:
            return original_sections(*a, **kw)
        finally:
            if sys._getframe(1).f_code.co_name == "build_sections":
                control["section_seconds"] = control.get("section_seconds", 0.0) + (_t.perf_counter() - t0)
    lab_report.build_selection_sections = controlled_sections

    # Instrumentation of the Strategy Lab calculation path (idle-recalculation measurements): how many full builds, selection builds and input preparations ran, how long they took and how much
    # CPU the server process used.  Read-only wrappers; results are unchanged.
    import time as _time
    lab_counts = {"builds": 0, "build_seconds": 0.0, "prepares": 0, "prepare_seconds": 0.0}
    _build = lab_report.build_lab_package

    def counted_build(*a, **kw):
        t0 = _time.perf_counter()
        try:
            return _build(*a, **kw)
        finally:
            lab_counts["builds"] += 1
            lab_counts["build_seconds"] += _time.perf_counter() - t0
    lab_report.build_lab_package = counted_build

    from nicegui_app.services import integrated_ai as _integrated
    _prepare = application.prepare_snapshot

    def counted_prepare(*a, **kw):
        t0 = _time.perf_counter()
        try:
            return _prepare(*a, **kw)
        finally:
            lab_counts["prepares"] += 1
            lab_counts["prepare_seconds"] += _time.perf_counter() - t0
    application.prepare_snapshot = counted_prepare

    @app.get("/test-mode/refresh-count")
    def refresh_count():
        try:
            import lab_calc_cache
            cache = lab_calc_cache.totals()
        except ImportError:       # the rc1 tree has no calculation cache (before/after measurements)
            cache = {"hits": 0, "misses": 0}
        return dict(counts, lab=dict(lab_counts, section_builds=control.get("section_calls", 0), section_seconds=control.get("section_seconds", 0.0), cache=cache),
                    cpu_seconds=_time.process_time())

    @app.post("/test-mode/strategies/{n}")
    def make_strategies(n: int):
        """Create D, E, ... so that the Lab compares 3 + n strategies (allocations always add up to the saved regular budget)."""
        import lab_strategies as S
        store = S.load()
        for i in range(n):
            amounts = {"AAA": 100.0 - i * 5, "BBB": 60.0 + i * 5, "CCC": 60.0, "DDD": 40.0, "EEE": 20.0}
            store, _key = S.create(store, "Measured strategy %d" % (i + 1), "instrumentation only", amounts)
        S.save(store)
        return {"strategies": [item["key"] for item in S.load()["strategies"]]}

    @app.post("/test-mode/lab-delay/{seconds}")
    def lab_delay(seconds: float):
        control["lab_delay"] = seconds
        return control

    @app.post("/test-mode/lab-fail/{mode}")
    def lab_fail(mode: str):
        control["lab_fail"] = mode == "on"
        return control

    @app.post("/test-mode/price/{ticker}/{value}")
    def set_price(ticker: str, value: float):
        """Change the (fake) provider price used by the next Refresh Data."""
        prices[ticker.upper()] = float(value)
        return prices

    @app.post("/test-mode/evidence-bump")
    def evidence_bump():
        """Change the stored historical evidence on disk (no provider request): halve every stored price growth and restamp it."""
        path = root / "security_projection_evidence.json"
        if not path.exists():
            return {"changed": 0}
        data = json.loads(path.read_text(encoding="utf-8"))
        for record in data.get("records", {}).values():
            if isinstance(record.get("price_cagr"), (int, float)):
                record["price_cagr"] = round(record["price_cagr"] * 0.5, 6)
            record["retrieved_at"] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(data), encoding="utf-8")
        return {"changed": len(data.get("records", {}))}

    @app.post("/test-mode/slow/{mode}")
    def slow(mode: str):
        control["slow"] = mode == "on"
        return control

    @app.post("/test-mode/employer-dividend/{mode}")
    def employer_dividend(mode: str):
        control["employer_dividend"] = mode
        return control

    @app.get("/test-mode/state.json")
    def state():
        with closing(sqlite3.connect(portfolio)) as connection:
            connection.row_factory = sqlite3.Row
            rows = [dict(r) for r in connection.execute("SELECT ticker,shares,regular_biweekly_contribution,espp_biweekly_contribution FROM holdings ORDER BY ticker")]
            profile = connection.execute("SELECT profile_json FROM investor_profile_settings").fetchone()
        lab = root / "lab_settings.json"
        evidence_file = root / "security_projection_evidence.json"
        return {"holdings": rows, "profile": json.loads(profile[0]) if profile else None, "control": control,
                "lab_settings": json.loads(lab.read_text(encoding="utf-8")) if lab.exists() else None,
                "history_calls": [c for c in history_calls if c[1] == "10y"], "evidence_tickers": sorted(json.loads(evidence_file.read_text(encoding="utf-8")).get("records", {})) if evidence_file.exists() else []}

    url = f"http://127.0.0.1:{port}"
    if args.state_file:
        args.state_file.write_text(json.dumps({"url": url, "root": str(root), "test_mode": True}), encoding="utf-8")
    print(f"V238 HARNESS {url} root={root}", flush=True)
    application.ui.run(host="127.0.0.1", port=port, title=application.APPLICATION_NAME, reload=False, show=False, storage_secret="harness-only", favicon=None)


def seed_assessment(root: Path, portfolio: Path, history: Path, market) -> None:
    """Run the real segmented pipeline against a mocked provider (transport blocked) and save its validated result."""
    import httpx
    from unittest.mock import patch
    import portfolio_ai_segments as P
    import portfolio_enhanced_ai as E
    from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService, save_successful_analysis_snapshot
    from nicegui_app.services.integrated_ai import prepare_snapshot
    from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
    from portfolio_ai import run_ai_analysis
    from portfolio_validation import validate_financials
    from tests.enhancement3_fixtures import complete_response
    from tests.test_ai5b4d_segmented import SEG_ENV, segment_payload

    refresh = ReadOnlyRefreshCoordinator(portfolio, history, market_loader=market).refresh(force=True)
    holdings, metrics = refresh.holdings, refresh.metrics
    runtime = root / "ai-runtime"
    runtime.mkdir(exist_ok=True)

    def blocked(*a, **k):
        raise AssertionError("Live HTTP is forbidden in the harness")
    with patch.dict(os.environ, {**SEG_ENV, "PORTFOLIO_AI_RUNTIME_DIR": str(runtime)}), patch.object(httpx, "post", blocked), patch.object(httpx, "get", blocked):
        configuration = {"analysis_type": "Comprehensive Portfolio Review", "model": MODEL, "instructions": ""}
        snapshot = prepare_snapshot(holdings, metrics, configuration["analysis_type"], MODEL, "", history=[], portfolio_db_path=portfolio,
                                    external_context={}, hd_historical_context={"available": False}, analysis_configuration=configuration, apply_research=False)
        bundle = E.build_bundle(snapshot.payload, snapshot.snapshot_id, source_inputs=snapshot.inputs)
        full = complete_response(snapshot, bundle)
        eligible = [t for t in bundle["inventory"] if t["ticker"] != "EMP"]
        # A multi-ticker proposal with a pause (0 percent) so the comparison shows increase, decrease, pause and maintain.
        names = ["AAA", "BBB", "CCC", "DDD", "EEE"]
        percents = {"AAA": 10.0, "BBB": 0.0, "CCC": 30.0, "DDD": 35.0, "EEE": 25.0}
        entries = []
        for ticker in names:
            row = next(r for r in eligible if r["ticker"] == ticker)
            entries.append(dict(ticker=ticker, percent=percents[ticker], evidence_ids=[row["evidence_id"]],
                reason={"AAA": "Trim the largest income position to reduce income concentration while keeping some exposure.",
                        "BBB": "Pause additions: direct real estate exposure is already material and the payout is not independently verified.",
                        "CCC": "Increase to broaden dividend-focused equity exposure with a distinct income source.",
                        "DDD": "Increase a lower-yield position to favor dividend growth and total-return potential over current yield.",
                        "EEE": "Hold a steady fixed-income allocation appropriate to the saved moderate risk tolerance."}[ticker],
                expected_benefit="Lower income concentration and broader diversification.",
                risks="Immediate dividend income is reduced compared with the current allocation."))
        full["enhanced_assessment"]["allocations"]["primary"] = dict(status="PROPOSED", mode="percent",
            explanation="Shift new contributions toward diversification and dividend growth; this reduces immediate dividend income.", entries=entries)
        validation = validate_financials(snapshot.inputs, snapshot.payload)

        def factory(**kw):
            def chat(**k):
                key = next(s["key"] for s in P.SEGMENTS if s["id"] in k["response_format"]["json_schema"]["schema"]["properties"]["segment"]["enum"])
                return SimpleNamespace(content=json.dumps(segment_payload(copy.deepcopy(full), key, snapshot.snapshot_id)), model=MODEL, raw_response={},
                                       response_diagnostic={"http_status": 200, "provider_finish_reason": "stop", "actual_input_tokens": 1, "actual_output_tokens": 1,
                                                            "actual_total_tokens": 2, "reasoning_tokens": 0})
            return SimpleNamespace(chat_with_ai=chat)
        state = run_ai_analysis(snapshot.payload, configuration["analysis_type"], MODEL, "", snapshot=snapshot, validation=validation,
                                client_factory=factory, enhanced=True)
    if not state.integrated_result:
        raise SystemExit("harness assessment could not be produced: " + str(state.error_message))
    if not save_successful_analysis_snapshot(AIAnalysisSnapshotService(portfolio), state):
        raise SystemExit("harness assessment was not saved")


if __name__ in {"__main__", "__mp_main__"}:
    main()
