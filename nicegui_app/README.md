# Portfolio Tracker NiceGUI Production UI

The NiceGUI interface is the production UI (port 8501 by default, started by `Start Portfolio Tracker.bat` and `run_nicegui.ps1`). Version 2.3.7 is the current release and 2.3.8 is a release candidate (2.3.7 is its rollback target; the older Windows 11 validation notes are in `docs/V232_WINDOWS11_VALIDATION.md`); see the [root README](../README.md) for the user guide and the [CHANGELOG](../CHANGELOG.md) for history.

## Strategy Lab in the NiceGUI app (v2.3.8, release candidate)

The Strategy Lab page (Analysis) gains a strategy manager (named strategies D..Z, an allocation editor showing dollars, percent of budget and annual amounts, delete confirmation), a hypothetical-securities panel (explicit one-ticker retrieval, manual entry), an issuer-evidence panel, a display-only **Strategies shown** selector, a cross-strategy stress comparison with a chart, per-strategy ESPP tables and a diagnostics section. Issuer evidence distinguishes owner attestation from independent verification (a reviewer other than the owner, a traceable reference, a review method and date, and the reviewed document's SHA-256). The editors are in `nicegui_app/strategy_manager_ui.py` and take part in the existing refresh-protection interaction guard (unsaved edits are never discarded by a background refresh). They re-read their files immediately before saving, so two sessions never overwrite each other with a stale copy. See `docs/V238_STRATEGY_LAB_AND_RESEARCH.md`.

**rc2 additions.** The Lab keeps each browser session's last completed calculation (`lab_calc_cache.py`) and shows it again, without a spinner or a recalculation, when every input is identical (the page's 20-second rebuild reports changed metrics even when only a provider retrieval stamp moved); a changed price, setting, evidence record or day recalculates and the new calculation has a new snapshot. The evidence panel's buttons are "Record owner attestation" and "Record second-party review" (a record that someone other than you reviewed a document by SHA-256; the application cannot authenticate the reviewer or read the document, so no figure is ever shown as independently verified). ESPP threshold tables, the projection bridge, the owned-versus-pending employer exposure and the skipped pay periods of each contribution-pause scenario are shown in the Lab and its exports. Employer-stock ESPP fields (owned, retained, awaiting disposition, scheduled for sale, pending payroll) are separately defined; see `docs/V238_STRATEGY_LAB_AND_RESEARCH.md` 5.5.

**Refresh behavior.** Every Strategy Lab editor (strategy name, description and allocations, hypothetical-security fields, security assumptions, ESPP scenario settings, issuer-evidence form) registers an `InteractionGuard` interaction while it differs from what is saved or holds focus; the page's 20-second refresh then defers the Analysis rebuild instead of replacing the controls, and an open confirmation dialog is protected the same way. With no edit in progress a rebuild runs and the Lab reopens its sections from per-session memory (`state['expanded']`, `analysis_ai['lab_open']`). `tests/browser_v238_refresh.cjs` verifies this on the real 20-second timer (desktop and mobile).

## AI Analysis in the NiceGUI app

* **One trigger.** The toolbar **Run AI Analysis** button is the only way generation starts. Market refresh, tab rendering, model selection and the research workers never call the AI provider.
* **Workflow.** One click captures an immutable snapshot, then sends three sequential, individually validated requests (portfolio, individual investments, strategy). A complete validated assessment is published as one history entry; any failure keeps the previous accepted assessment and stops further requests.
* **Tabs.** Analysis, Insights and Health show the relevant captured AI observations (labelled as captured, with their evidence and limitations) beside current, independently calculated values. `portfolio_enhanced_presentation.py` is the shared adapter; it maps the accepted assessment into the existing sections and never overrides a calculation. Insights keeps its scope exclusions (no contribution, employer/ESPP or opportunity sections).
* **Coverage.** Direct, fund look-through and combined coverage are separately labelled and use one shared source of Yahoo sector weights. Weights expire after one hour; a manual AI run renews missing or expired weights first, shows a warning if that fails, and never relabels old data as current. Funds Yahoo has no sector data for (AGG, TFLO) stay unresolved and are rechecked at most daily.
* **Freshness labels.** Current; Prices have moved since capture; Portfolio changed since capture.
* **Formatting.** Currency, percentages and labels are display-formatted (for example `-$169.46`); stored values and JSON keep full precision.
* **Responsive tables.** Wide tables scroll horizontally inside their container at every width from 320 px up.
* **Configuration.** See the root README; verify with `python release_config_check.py`.

NiceGUI is the production Portfolio Tracker interface. Normal Windows startup is:

```text
Start Portfolio Tracker.bat -> run_nicegui.ps1 -> nicegui_app/main.py
```

The server binds to `0.0.0.0:8501`, so it is available at `http://localhost:8501` and over the LAN when local firewall/network policy allows it. Browser auto-open is disabled. The launcher rejects an occupied production port, checks the lightweight `/healthz` endpoint over IPv4 loopback for readiness without waiting for the portfolio page's market-data fetch, and keeps the server attached.

Ctrl+C starts a bounded shutdown: protected operations receive up to 20 seconds to drain inside a 45-second total graceful deadline. Market-worker stop waits at most 5 seconds; the research child receives a stop-file request, then bounded 10-second graceful, 2-second terminate, and 2-second kill waits. Worker joins and subprocess waits run outside NiceGUI's event loop. Research-worker stop outcomes are written atomically to a unique temporary status file for this launcher invocation. The launcher retains observed descendant process identities (PID plus creation time), so a child observed before its parent exits remains eligible for bounded cleanup without risking a recycled PID.

Launcher outcomes are distinct: exit code 0 means intentional graceful shutdown completed; exit code 2 means a worker or server process tree required forced termination and all required exits were confirmed; exit code 1 means startup failure or unexpected application/runtime failure; exit code 3 means shutdown of a worker or process tree could not be confirmed, including startup cleanup failure. A forced stop is not described as safe. Shutdown stage events are in `logs/nicegui.YYYY-MM-DD.PID.jsonl`; active operation names and elapsed durations identify a stalled drain. No process selected merely by port or executable name is terminated.

NiceGUI owns two browser-independent background lifecycles:

- An in-process Market Refresh worker checks the local `exchange-calendars` XNYS schedule every 60 seconds, refreshes Yahoo prices approximately every 5 minutes during regular sessions, and performs one final price refresh about 2 minutes after the actual close. It handles holidays, weekends, early closes, and timezone/DST changes without a market-hours web API.
- One Supplemental Research child process checks persisted, enrolled research jobs approximately every 6 hours. SQLite leases prevent overlapping research work, and AI credits are used only when eligible work runs.

Both start with NiceGUI and stop with it. They continue with zero connected browser clients, but the PowerShell/NiceGUI server process must remain running. The connected browser's separate 20-second UI timer only keeps that page visually current.

NiceGUI and the temporary Streamlit rollback interface share the same project-root `.env` and authoritative databases:

- `data/portfolio.db`
- `data/stash_statement_history.sqlite`

No database synchronization or copy is required. Use **System → Prepare Shared Data** before stopping NiceGUI and launching `Start Portfolio Tracker - Streamlit Rollback.bat`. The rollback interface uses `http://localhost:8502`; run its **Prepare Shared Data** action before returning to production.

The normal launcher creates/repairs a machine-local virtual environment (under `%LOCALAPPDATA%\PortfolioTracker\venvs`) and installs changed `requirements.txt` dependencies automatically. A usable Python 3 installation is still required on a new machine.

Runtime databases, `.env`, `.nicegui/`, logs, statements, process files, and user-specific state remain local and Git-ignored. Never commit real credentials or private portfolio data.

## Stock sale workflow

Open **Holdings** and select **Sell Ticker**, or open **Transactions** and click
**Record Sale**. The sale dialog requires only:

1. Stock/ticker
2. Shares sold
3. Sale price per share
4. Cash proceeds received

Proceeds calculate automatically from shares multiplied by sale price. The
fourth field may be overridden for an actual brokerage amount. Sales record
the local date automatically and do not create or update a portfolio cash
balance. Remaining shares and amount invested update automatically and every
visible derived section is refreshed.

Both entry points open the same shared dialog. Changing the selected stock
resets shares, price, proceeds, override, confirmation, preview, and
submission state. The selector is searchable, alphabetical, and limited to
active non-HD holdings.


### Closed positions and manual reopening

An active ordinary security has a finite share quantity greater than zero,
including fractional shares. Zero-share positions are historical records, not
current investments. Missing prices do not close a position; when active prices
are incomplete, the app does not identify an unsupported largest holding.
HD beneficial exposure is reconciled before filtering analysis positions.

Selling an entire position removes it from active summaries, allocation, income,
Health, Insights, research scheduling, AI current context, and Holdings CSV.
The original holding row, stable identity, legacy columns, recorded dividends,
statements, and sale transactions remain stored. The editable Holdings grid
continues to show closed rows. Save retains those rows unless explicitly removed.

To reopen JEPI after a complete sale, edit its existing row to **10 shares** and
**$550 Amount Invested**, then save. Its current average cost becomes **$55**;
previous sale proceeds and realized gains remain historical. Do not add a second
grid row for that closed ticker: the grid directs you to reopen the existing row.
The existing add service also reuses an unambiguous closed record. An earlier
sale cannot be reversed over a subsequently reopened position.

A complete sale can be reversed from Transactions when the original identity,
post-sale shares/basis, and subsequent-activity checks still pass. Restoration
uses current price and per-share dividend inputs and keeps the sale marked as
reversed; reversed realized gains no longer count in active transaction totals.

With no active securities, current value, remaining basis, unrealized gain,
projected annual/monthly income, counts, and largest weight are zero. Largest
holding is N/A. Charts and analysis receive empty current-position datasets;
the editor and Transactions remain available. Today's live snapshot can be zero
without erasing older historical values. Reports retain historical transaction
summary information. Sales, reversals, and Holdings saves trigger shared financial
recalculation; market-data outages do not reuse pre-sale quantities.

Supported transactions remain sales and safe reversals. Purchases are entered
manually through Holdings; purchase transaction management and active cash
management are not implemented. Sale proceeds are historical, outside tracked
securities value. Missing prices can leave valuation incomplete and suppress
live snapshots. Existing HD ESPP/DRIP restrictions and Snowball contribution
assumptions remain in effect. Interactive release verification is documented in
[the current Phase 1H release readiness report](../PHASE_1H_RELEASE_READINESS.md); automated tests alone do not establish browser
workflow readiness.
