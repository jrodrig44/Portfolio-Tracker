# Dividend Portfolio Tracker

Dividend Portfolio Tracker is a self-contained local NiceGUI application for managing, analyzing, and exporting a dividend-focused investment portfolio. NiceGUI is the production interface; the retained Streamlit application is a temporary rollback option.

## v2.3.8 (current release)

Version 2.3.8 expands the **Strategy Lab** and its research evidence. Strategies A (current saved contributions) and B (latest saved AI recommendation) stay read-only and C keeps its allocation (now renameable); you can add **named strategies D, E and beyond** with descriptions and dollar allocations (create, edit, duplicate, delete with confirmation, and choose which strategies a comparison shows). Allocations are checked to the cent against the saved regular budget; ESPP stays separate; nothing is ever applied to Holdings. A strategy may fund a **hypothetical security** (zero ownership, zero cost, never a holding) whose price, distribution, expense ratio and fund sector weights come from an explicit, cached, one-ticker retrieval or from manual entry; missing evidence withholds the calculation rather than inventing a value. The stress tests gain a contribution-pause matrix and a **cross-strategy comparison with full rankings** (first-place counts are split into outright, shared and total because ties count for every tied strategy, so a total can exceed the number of scenarios; they are never probabilities); every strategy gets its own **ESPP comparison** with configurable employer-concentration thresholds; issuer evidence can be entered, **attested by you** (labelled "Owner-attested, not independently verified") or **independently verified** (only with a traceable reference, a reviewer other than you, a review method and date, and the SHA-256 of the reviewed document; your own confirmation never produces "Verified issuer evidence"); nine **diagnostics** explain where an assumption exceeds the stored history (nothing is capped). The "Contributions paused" stress scenarios now really pause the ESPP payroll as their labels always said (a 2.3.7 defect, so those results change). Exports (Markdown, JSON, comparison CSV, Lab ZIP) carry every new area. New data lives in separate files (`strategy_lab_strategies.json`, `hypothetical_securities.json`, `sustainability_evidence.json`) that version 2.3.7 ignores, so rolling back loses nothing. Details: `docs/V238_STRATEGY_LAB_AND_RESEARCH.md`.

While you edit in the Strategy Lab, the 20-second page refresh keeps updating market data underneath but defers rebuilding the Analysis page, so typed values, the selected strategy, open sections, scroll position and open confirmation dialogs are untouched; when nothing is being edited, a rebuild reopens the sections you had opened. A full five-strategy calculation takes about 14 seconds and a three-strategy one about 8.5 seconds on the development machine (it runs locally in a worker; no provider request is made).

**Production status and known limitations.** v2.3.8 is accepted for production use. Known limitations: the ESPP employer-concentration threshold table shows the full modelled path whatever horizon is selected (the exports are per horizon); a first Strategy Lab calculation after server start can take about 35 to 40 seconds; and the ESPP tables are tall on narrow phone screens. Planned, not implemented: `docs/ROADMAP.md` (candidates for v2.3.9).

**ESPP lot accounting (rc3: follow-up to rc2):** the ESPP table no longer reports a retain-all strategy as having value "awaiting scheduled sale"; owned, retained, awaiting-disposition, scheduled-for-sale and pending-payroll values are separate, defined fields (`docs/V238_STRATEGY_LAB_AND_RESEARCH.md` section 5.5). No projection changed.

**rc2 corrections after the independent export audit** (prepared after `v2.3.8-rc1`): ESPP employer-concentration thresholds now show the year each level was first reached (they all read "not reached" because of a lookup-key mismatch, though the calculation was correct); hypothetical-fund expense ratios state one unit; exports distinguish the calculation time, the time the inputs were captured, the real export time and the market-data cutoff; the two fingerprints are explained; a projection bridge reconciles every dollar (regular and ESPP payroll contributions, the employer purchase discount benefit, pending payroll cash, purchases and sales, distributions, appreciation) to total wealth; employer exposure separates owned stock from payroll cash awaiting purchase; evidence is labelled honestly ("second-party review recorded" is a record, not authentication, and nothing is ever "independently verified" by the application); each contribution-pause scenario states how many biweekly pay periods it skips; and an idle Analysis page no longer recalculates the Strategy Lab every 20 seconds. No calculated value changed.

Browser validation runs under a local stall watchdog (90 seconds without progress, 180 seconds only for an active calculation; diagnostics are captured and only the suite's own processes are ended): `python tests/run_browser_suites.py --python <app python.exe> --node <node.exe> --playwright-modules <node_modules> --out <dir>` runs all seven suites consecutively and reports `CHAIN COMPLETE` only when every suite's exit status, completion marker and assertion lines verify (a missing or incomplete result is `INCOMPLETE`); `node tests/watchdog_selftest.cjs <python.exe>` proves the watchdog. See `docs/V238_STRATEGY_LAB_AND_RESEARCH.md` section 11.1.

## v2.3.7

Version 2.3.7 corrects three issues found while validating 2.3.6 on Windows 11 production. (1) The Strategy Lab now has **one selection** (projection method, scenario, distribution treatment): the stress tests, strategy-gap drivers, ESPP comparison, holding reconciliation, distribution sensitivity, interpretation and every export are calculated for the same selection as the main comparison, recalculated locally (no Yahoo, SEC or AI request) when you change it, never shown under a selection they were not calculated for, and saved in the lab settings so reload and restart keep it. (2) The **largest sector** combines direct holdings and fund look-through under one canonical sector name and always shows the sector name beside its percentage. (3) The distribution-sensitivity table uses separate, descriptive Scenario and Investment strategy columns. Also: rounded negative zero shows as 0.0%, favorable stress outcomes are no longer "No impact", and the active methodology and scenario are labelled above each calculation section. (4) **Exports carry the calculation you reviewed**: Markdown, JSON, the strategy-comparison CSV and the Strategy Lab ZIP are produced from the completed calculation your browser session displays (with the inputs captured when it was calculated, its calculation time and fingerprint), not from inputs re-read at export time; a later price refresh, evidence change or another session's saved settings cannot change them, and the report says when the live portfolio has since changed. Nothing changes holdings, contributions or the Investor Profile. See CHANGELOG.md and docs/V237_STRATEGY_LAB_CONSISTENCY.md. Windows 11 production has not been validated by automation.

## v2.3.6

Version 2.3.6 adds the **Strategy Lab** (Analysis): security-specific projections with three assumption methods (uniform, evidence-based using only verified stored price and distribution history, and your own per-security assumptions), side-by-side strategies A (current saved contributions), B (latest saved AI recommendation) and C (your alternative, validated against the saved budget and never written to Holdings), 1/3/5/10/15/20-year horizons under Conservative/Moderate/Optimistic scenarios, configurable stress tests with no probabilities, ESPP retain/sell/partial/stop comparisons, type-specific dividend sustainability evidence, an economic-sector model that counts the employer in its own sector and keeps unresolved fund exposure visible, and an explanation of what drives the gap between strategies. The AI narrative is never rewritten: the application calculates the Lab after the validated AI response and shows it alongside, and the AI instruction no longer calls allocation-specific projections unavailable. Lab content is included in the AI Analysis export, the portfolio Markdown and JSON exports and a comparison CSV. Nothing in the Lab changes holdings, contributions or the Investor Profile; AI stays manual and the request architecture is unchanged. See CHANGELOG.md and docs/V236_STRATEGY_LAB.md. Windows 11 production has not been validated by automation.

## v2.3.5

Version 2.3.5 fixes the December 26 AI assessment findings: per-holding current contributions reach the AI and a validated current-versus-recommended table is shown (never applied automatically); an active ESPP stays active with zero employer shares and its projections use verified employer security evidence (or an explicitly labelled assumption, never an invented yield); complete 1-20 year projection ledgers with dividend reinvestment variants; side-by-side strategy projections; income from one contribution versus a year of contributions; one evidence vocabulary across Analysis, Insights, Health and exports; and a 1,000-character multiline Investment Objective. See CHANGELOG.md. Windows 11 production has not been validated by automation.

## v2.3.4

Version 2.3.4 refreshes Yahoo fund-sector data automatically (start-up, Refresh Data and the market worker, one request per fund per hour, never AI), shows fund look-through status and a combined direct-plus-fund sector exposure table, formats percentages, currency and timestamps by each field's real unit, removes the repeated Health verification tables, labels AI status "Not yet analyzed" when no assessment exists, and shows HD realized gains by source. Running a comprehensive AI analysis first shows a local preflight: an incomplete Investor Profile (with a link to complete it) needs an explicit Continue Anyway, documented warnings are explained, and a material financial calculation failure blocks the paid request until it is corrected. The same check guards the final prepared snapshot. **Validation status:** validated automatically on Windows 10 only; not validated on Windows 11 by automation.

## v2.3.3

Version 2.3.3 fixes a defect where a refresh (the 20-second automatic refresh or **Refresh Data**) made the task you were working on disappear: an open transaction dialog with half-entered values closed, and unsaved Holdings edits were replaced. Open dialogs (HD transactions, sales, Investor Profile, statement review, confirmations), unsaved Holdings grid edits and typed AI instructions now survive refreshes. Background market updates and cached financial data keep updating; only the rebuilding of the screen you are using is deferred, applied once after Save, Cancel or Discard. Transactions filters, sorting and pagination, expanded panels and scroll position are kept. If a holding, the HD shares available to an entry, or the Investor Profile changed in another session while you were entering data, your input is kept, the change is explained, and you must review and confirm again before anything is saved. Refresh intervals are unchanged and no database changes are made.

**Validation status:** v2.3.3 was validated automatically on Windows 10 (full locked regression and a disposable-database browser suite). It has **not** been validated on Windows 11 by automation.

## v2.3.2

Version 2.3.2 fixes a shutdown that could be acknowledged but never complete: the web server's graceful shutdown is now time-bounded, the market and research workers are stopped even if the server stalls, an idle process whose workers are confirmed stopped can end itself safely, and every shutdown stage is logged with elapsed times. `Stop Portfolio Tracker.bat` now says whether a request was not acknowledged, is still draining a protected operation, or was acknowledged but stalled. No data, schema or financial behavior changed and no migration is needed. See CHANGELOG.md.

**Validation status:** v2.3.2 was validated automatically on Windows 10 (2,190 tests, disposable-instance shutdown tests under Windows PowerShell 5.1 and PowerShell 7). It has **not** been validated on Windows 11 by automation; that validation is performed manually by the owner using [docs/V232_WINDOWS11_VALIDATION.md](docs/V232_WINDOWS11_VALIDATION.md). Version 2.3.2 is the current release; 2.3.1 is the rollback target.

## v2.3.1

HD activity is recorded through one **Record HD Transaction** dialog (ESPP purchase, dividend reinvestment, cash dividend, transfer, partial or complete sale, documented balance reconciliation); see [docs/V231_HD_TRANSACTIONS.md](docs/V231_HD_TRANSACTIONS.md) for dates, fractional-residual liquidation, unresolved-basis handling and the reversible `dividend_mode_migration.py` correction for legacy zero dividend overrides. `Stop Portfolio Tracker.bat` stops a running (even hidden) instance gracefully; see [docs/V231_DEPLOYMENT_RUNBOOK.md](docs/V231_DEPLOYMENT_RUNBOOK.md). HD sales are supported for both Merrill and Equate / Computershare. Each sale reduces only the selling account (and combined ownership once), records proceeds without creating investable cash, and keeps sold-lot basis `UNRESOLVED` until documented basis is supplied (Transactions > Reconcile basis). See CHANGELOG.md. Version 2.3.1 is the current production release; 2.3.0 is the rollback target.

## v2.3.0

Version 2.3.0 added the manual, snapshot-bound **AI Analysis** described below: three sequential, individually validated requests produce one fifteen-section assessment with a recommendation for every holding. The Analysis, Insights and Health tabs show the relevant parts of the saved assessment next to their independently calculated values, and every assessment is kept in a browsable history and can be downloaded as Markdown. Per-phase development notes are in [docs/DEVELOPMENT_HISTORY_NOTES.md](docs/DEVELOPMENT_HISTORY_NOTES.md) and the [CHANGELOG](CHANGELOG.md).

## Core Features

- Spreadsheet-style holdings management backed by local SQLite storage.
- Yahoo Finance prices, dividend-yield estimates, and optional supplemental investment intelligence.
- Server-maintained market values and live portfolio history during market sessions, even with no browser connected.
- Cost basis, unrealized gain/loss, yield on cost, portfolio yield, allocation, concentration, and weighted calculations.
- Regular, special, and HD ESPP contribution tracking.
- HD reconciliation separates Equate/Computershare and Merrill custody and reports combined beneficial ownership. Successful transfers change custody, not ownership; failed transfers have no effect. Transfer detail is aggregated once to prevent duplicate counting. Broker-reported realized gain remains separate from reconstructed gain, and Equate-derived replacement basis retains `reconstructed_from_equate_allocations` provenance.
- Growth projections, income estimates, milestones, dividend timing, insights, and methodology-based health views.
- Optional, explicitly triggered 1min.AI analysis and Supplemental Research.
- Manual/read-only exports: **Holdings CSV**, **Portfolio report** (Markdown), and **Structured data** (JSON).
- Mobile-friendly layouts and a browser UI refresh that keeps connected pages visually current.

## Architecture

```text
NiceGUI server
├── Browser/UI sessions
│   └── 20-second UI refresh while connected
├── Market Refresh Worker
│   ├── NYSE calendar check every 60 seconds
│   ├── Yahoo price refresh every ~5 minutes while open
│   └── one final post-close refresh
└── Supplemental Research Worker
    └── due AI research checks approximately every 6 hours

Shared services/data
├── Yahoo/yfinance in-process cache
├── portfolio calculations
├── data/portfolio.db
└── data/stash_statement_history.sqlite
```

The in-process Market Refresh worker, connected browser refreshes, and explicit shared-data preparation use a process-wide market-refresh lock. This coordinates overlapping Yahoo, calculation, and live-snapshot work without introducing another database or distributed lock.

## Persistent Market Refresh

The server-level Market Refresh worker starts and stops with NiceGUI. It does not use a browser timer or require any connected clients: after the server is ready, the Portfolio Tracker webpage may be closed while market data and the current live-history point continue to advance. The PowerShell/server process must remain running; shutdown, sleep, or stopping NiceGUI stops background work.

The worker:

- checks market state every 60 seconds;
- refreshes Yahoo prices approximately every 5 minutes during regular NYSE sessions;
- uses the local `exchange-calendars` `XNYS` calendar for sessions, weekends, exchange holidays, early closes, Eastern/UTC conversion, and daylight-saving changes;
- performs one final Yahoo refresh approximately 2 minutes after the actual regular-session close;
- avoids repeated Yahoo polling overnight, on weekends, and on exchange holidays; and
- logs temporary Yahoo/database failures and retries on a later check without terminating NiceGUI.

No market-hours web API or new market-data provider is used. Yahoo/yfinance remains the market-data source. The worker reuses `current_market_data`, `ReadOnlyRefreshCoordinator`, the existing in-process Yahoo cache, portfolio calculations, and live-snapshot persistence. Refreshed prices feed current prices, market values, total value, unrealized gain/loss, allocation percentages, concentration and weighted calculations, and the current History/Performance live point.

The final closing refresh invalidates only cached price entries. Longer-lived dividend/fundamental metadata, investment intelligence, historical context, and fund-sector-weight caches retain their configured TTL behavior.

The two refresh mechanisms have separate responsibilities:

- **Server Market Refresh worker:** maintains Yahoo-backed portfolio calculations and today's live snapshot with zero browser clients.
- **NiceGUI browser refresh:** every 20 seconds while that client is connected, detects changed state, invalidates dependent views, and rerenders the active section. It stops for that client on disconnect.

The market worker does not render expensive tabs or automatically trigger AI Analysis, Supplemental Research, Yahoo Investment Intelligence enrichment, fund-sector look-through downloads, historical downloads, or ticker charts. Those remain controlled by explicit actions and their existing caches.

The NiceGUI header keeps Holdings, Portfolio Analysis, Portfolio Insights, and Portfolio Health in the primary navigation. Other application sections are available from the compact side drawer, while System status and settings are opened from the header gear icon.

## Application Tabs

1. **Holdings** — add, edit, remove, and save holdings; configure dividends, contributions, ESPP, asset type, and sector; download **Holdings CSV**, **Portfolio report**, or **Structured data**.
2. **Portfolio Analysis** — review summaries, allocation, income, yield, growth projections, the contribution-based Snowball Tracker and milestones, and available dividend timing/seasonality analysis. Snowball excludes HD employer stock/ESPP holdings, uses regular portfolio contributions, and excludes ESPP and special contributions.
3. **AI Analysis** — explicitly run optional 1min.AI analysis, select its model and analysis type, view saved/generated output, and use its separate **Download Markdown** control.
4. **Portfolio Insights** — compare holdings, yields, contribution allocations, concentration, and prioritized observations with cached supplemental market context.
5. **Portfolio Health** — review tracker-methodology health scores, alerts, goals, and filtered views. Scores are heuristics, not objective investment ratings.
6. **History** — select **1M**, **3M**, **1Y**, or **ALL** and view imported statement history together with the current live portfolio point.
7. **Statement History** — explicitly scan local PDFs, inspect diagnostics and monthly continuity, resolve missing months through manual review, import ready statements, clear scan previews, or delete imported history. Original PDFs are never moved or deleted; deleting imported history leaves live snapshots intact.
8. **Supplemental Research** — manage its model, enrollment, per-holding research, archived results, and worker status.
9. **System** — view operational, cache, database, statement-folder, and AI configuration status without displaying credentials. **Prepare Shared Data** performs an explicit Yahoo/portfolio refresh, updates the live snapshot, verifies/checkpoints the shared databases, and prepares a safe interface handoff.

## Portfolio History

History combines the long-term imported brokerage statement baseline with `live_portfolio_snapshots`. Historical brokerage statement points are immutable custody records. The live table stores one row per calendar date and represents current total beneficial exposure, including normalized, reconciled Equate-held HD. Repeated market refreshes update today's row rather than creating a five-minute or intraday tick series.

The Holdings table and Holdings CSV are custody-oriented: HD held at Merrill remains the normal HD position, and no synthetic Equate row is inserted. Portfolio Analysis, Insights, Health, concentration, reports, AI context, and the current live History point use total beneficial exposure, supplementing Merrill custody with externally held Equate HD exactly once. Unrealized gain remains custody/known-basis scoped until complete Equate open-position basis is available; the app does not subtract Merrill-only basis from combined HD value. Normalized local HD evidence drives purchases, DRIPs, transfers, sales, custody, and basis provenance. Price refreshes reuse the cached HD price to update market-derived values without changing shares, basis, transfers, realized results, or other accounting history.

Personal production evidence lives at `data/hd_espp_evidence.json`, is ignored by Git, and remains on the local machine. Automated tests use the sanitized source-controlled fixture under `tests/fixtures/`.

## AI Analysis, Supplemental Research, and Exports

### Built-in AI Analysis (manual only)

**Run AI Analysis** (beside **Refresh Data**) is the only thing that ever sends portfolio data to 1min.AI. Refreshing data, opening a tab, choosing a model, the background market worker and page rendering never generate anything and never spend credits.

**What one click does.** It captures one immutable snapshot of your holdings, calculations and Investor Profile, then sends three sequential requests (portfolio, individual investments, strategy). Each response must pass strict JSON Schema, evidence and financial validation before the next request is made; if any step fails, later requests are not sent and your previous accepted assessment is kept untouched. Only a complete, validated assessment is published, as one new history entry.

**Duration and credits.** A complete run took about 2 to 2.5 minutes in acceptance testing and makes exactly three paid requests. The provider does not report the credits a request used, so the application shows "Actual credits: Unavailable"; check your 1min.AI account for usage. Plan on three requests per click.

**Configuration** (project-root `.env`, never committed; restart after changing). Required values:

```text
ONEMIN_AI_API_KEY=your_key_here
ONEMIN_AI_MODEL=gpt-6.2-sol
ONEMIN_AI_TRANSPORT=openai_compatible
ONEMIN_AI_STRUCTURED_OUTPUT=json_schema_strict
ONEMIN_AI_EXECUTION_STRATEGY=segmented_sequential
ONEMIN_AI_REASONING_EFFORT=low
ONEMIN_AI_MAX_COMPLETION_TOKENS=8500
ONEMIN_AI_TIMEOUT_SECONDS=150
```

Run `python release_config_check.py` to verify these values; it prints PASS/FAIL per requirement and never prints the key. Leave `ONEMIN_AI_AUTHORIZED_SEGMENTS` and `ONEMIN_AI_CONTINUE_SNAPSHOT` unset. All settings resolve in `ai_model_config.py`; an unsupported combination stops with a clear error before any request.

**Freshness.** Each saved assessment is labelled against your current portfolio: *Current*, *Prices have moved since capture* (ordinary market movement; the AI text stays visible and current figures are calculated separately), or *Portfolio changed since capture* (shares, cost basis, dividends, holdings, contributions or Investor Profile changed; treat the text as reference only). AI text is always marked as a captured observation and never replaces an application calculation.

**Yahoo fund sector data.** Look-through coverage uses Yahoo sector weights, which are valid for one hour. They are loaded by explicit actions only (the Yahoo intelligence section, exports, and at the start of a manual AI run, which renews missing or expired data first; never by the background worker). If a refresh fails you see a warning and the earlier data keeps its original timestamp; expired data is never treated as current. Funds for which Yahoo supplies no sector data (for example AGG and TFLO) stay unresolved and are not re-requested for 24 hours; failed requests are retried after 5 minutes.

**Assessment history.** The AI Analysis page lists every saved assessment, newest first, including reviewed and legacy ones; selecting one shows it as captured without regenerating anything.

**Markdown export.** **Download Markdown** exports the displayed assessment: all fifteen sections, every holding, contribution recommendations with ESPP shown separately, evidence references, limitations, and generation/snapshot timestamps and provider details. Stored values keep full precision; only the displayed text is rounded.

**Known limitations.** AI interpretations never verify financial facts; the provider reports no credit usage; some narrative sentences exceed the preferred length (non-blocking warnings); fund look-through is limited to provider-reported sector weights (no security-level overlap); no live external research or SEC retrieval is performed unless separately enabled.

**Recovery and rollback.** See [docs/PHASE5C_RELEASE_CANDIDATE.md](docs/PHASE5C_RELEASE_CANDIDATE.md): back up both databases before upgrading, restore them if needed, and the Streamlit launcher remains a maintenance fallback.


### Supplemental Research

Supplemental Research has its own dedicated tab. Yahoo remains the primary source for prices, dividends, fundamentals, classifications, market values, cost basis, income, projections, and portfolio calculations. Research supplies missing descriptive/contextual information and never overwrites Yahoo or user-entered financial values.

The tab provides:

- **Supplemental Research Model** and **Save Research Model**;
- per-holding status, enrollment, last success, next refresh, model used, verified facts, and applicable errors;
- **Enroll & Research** for holdings not enrolled and **Refresh Research** for enrolled holdings;
- expandable **Existing Research**, **Archived Research**, and **Background Worker Status**.

The Supplemental Research worker is a child process, separate from the in-process Market Refresh worker. It checks for due research approximately every six hours, uses persisted leases/jobs to prevent overlaps, and operates without a browser. AI credits are used only when eligible research actually runs. It can be exercised once without sleeping:

```text
python.exe supplemental_research_worker.py --once
```

### Manual/Read-only Exports

The Holdings workflow provides **Holdings CSV**, **Portfolio report** (Markdown), and **Structured data** (JSON). These exports are manual, do not require a 1min.AI API key, and do not trigger AI Analysis. A saved export can be uploaded manually to another service; no external analysis occurs automatically.

## Running the Application

Production startup chain:

```text
Start Portfolio Tracker.bat -> run_nicegui.ps1 -> nicegui_app/main.py -> http://localhost:8501
```

### Recommended: Double-click launcher

On Windows, double-click [Start Portfolio Tracker.bat](Start%20Portfolio%20Tracker.bat).

The launcher:

1. Resolves the project directory and runs `run_nicegui.ps1` without detaching the server.
2. Finds a usable Python 3 installation, or installs Python 3.12 for the current Windows user with `winget` if none is available. It creates or repairs a machine-local virtual environment under `%LOCALAPPDATA%\PortfolioTracker\venvs` so a synced project folder never shares a machine-specific `.venv`.
3. Checks every declared and locked package version, import name, and dependency conflict before startup. It installs or repairs packages only when the machine-local environment is new, the dependency fingerprint changes, or validation fails. The fingerprint covers both `requirements.txt` and `requirements-lock.txt`; successful validation is required before it is updated. The tested Windows/Python 3.12 lock pins pandas 2.3.3 with yfinance 1.7.0 to avoid pandas 3.x `Pandas4Warning` output. This includes `exchange-calendars`; normal launcher use does not require installing it separately.
4. Refuses to replace another listener on production port 8501.
5. Starts NiceGUI, checks `http://localhost:8501` readiness, and starts one Supplemental Research child plus one in-process Market Refresh worker through the NiceGUI lifecycle.

First-time setup requires internet access to install Python (when needed) and the project dependencies. If `winget` is unavailable or blocked by device policy, install Python 3.12 manually and start the launcher again. Keep the PowerShell window/server process running. Browser auto-open is disabled, and the browser may remain closed after readiness while both background systems continue. Ctrl+C starts shutdown with up to 20 seconds for protected writes to drain and a 45-second total graceful deadline. If that expires, only this launcher's process tree is force-terminated, with up to 8 seconds to confirm exit; launcher outcomes are documented in [nicegui_app/README.md](nicegui_app/README.md).

PowerShell alternative:

```powershell
.\run_nicegui.ps1
```

Manual startup remains available with `pip install -r requirements.txt -r requirements-lock.txt` followed by `python nicegui_app\main.py`. The Streamlit rollback launcher uses the same tested lock and validation. When changing dependency declarations, regenerate and test the complete `requirements-lock.txt` against the supported Windows/Python runtime before committing.

## Shared Data and Temporary Streamlit Rollback

NiceGUI and Streamlit use the same authoritative local databases:

- `data/portfolio.db`
- `data/stash_statement_history.sqlite`

There is no database copying or import/export synchronization. The databases, `.env`, NiceGUI user storage, logs, statements, and other runtime files remain local and Git-ignored.

Database privacy: recursive `/data/` exclusions cover `.db`, `.sqlite` and `.sqlite3` files, migration backups with those extensions, and SQLite auxiliary files such as `-wal`, `-shm` and `-journal`, including nested folders. These rules leave local financial files untouched. Intentional sanitized fixtures outside these patterns, including the tracked `data/sample_export.json` and `data/sample_export.md`, remain versioned. Verify a database path with `git check-ignore -v -- <path>`; check already tracked files separately with `git ls-files` because ignore rules do not untrack files.

Historical exposure: `data/portfolio.db` and `data/stash_statement_history.sqlite` were previously committed and were removed from tracking in `e2aeb34`. Their earlier versions remain in Git history. Ignore rules protect future additions; they do not remove past commits. No history cleanup is performed by this privacy update.

Before switching interfaces, use **System → Prepare Shared Data**, wait for **Shared data is ready**, stop the active server gracefully, and then start the other launcher. Streamlit rollback uses `http://localhost:8502`; production NiceGUI uses `http://localhost:8501`. Never run the handoff as a database copy.

NiceGUI remains the production interface. Streamlit is a supported maintenance and rollback fallback: keep its launcher, imports, shared-data reads, core analysis, holdings CRUD, history, supplemental research, and exports operational. New product features should be implemented in NiceGUI first and need not be duplicated in Streamlit unless they change shared persisted data or are required for safe rollback compatibility. Streamlit saves must preserve database columns it does not own so newer NiceGUI metadata survives a fallback edit.

## Stock Sales and Transactions

NiceGUI provides an eligible-holding **Sell** action in **Holdings** and a
**Transactions** tab in the secondary navigation.  Home Depot (`HD`) generic
sales are intentionally disabled because its ESPP and DRIP records use the
specialized reconciliation workflow.

To record a sale:

1. Open **Holdings** and select **Sell Ticker**, or open **Transactions** and
   click **Record Sale**.
2. Select the stock when using the Transactions dialog.
3. Enter the shares sold.
4. Enter the sale price per share.
5. Verify **Cash proceeds received**. It initially equals gross proceeds.
6. Override the proceeds only when actual brokerage proceeds differ.
7. Review the live before-and-after preview and confirm the sale.
8. Verify the updated holdings and transaction in **Transactions**.

Both entry points use the same four-field sale dialog. Changing the selected
stock resets shares, sale price, proceeds, manual override state,
confirmation, preview, and submission state. The selector is searchable,
alphabetical, and limited to active non-HD holdings. Company names are shown
when available.

Estimated cost basis sold is average cost multiplied by shares sold. Average
cost is the stored cost basis divided by stored shares. A full sale is detected
automatically when the quantity sold equals all owned shares. A zero cost basis
produces an unavailable realized-return percentage rather than infinity.

Cash proceeds are preserved in historical sale records for audit and realized
gain calculations. They do not increase an available cash balance and do not
increase the securities-only total portfolio value.

```text
JEPI example:
100 shares, $5,200 basis, 25 shares sold at $58.50
Remaining shares: 75
Remaining basis: $3,900
Realized gain: $162.50
Realized return: 12.50%
Securities value: $4,387.50
Total portfolio value: $4,387.50
```

### Transaction Corrections

Transactions can be reversed only when confirmed, active, and safe. Reversal
is blocked if shares or cost basis changed after the sale, a subsequent
dependent transaction exists, or the holding cannot be identified safely.
New securities-only reversals restore shares and amount invested without
changing legacy cash balances. Original transaction records remain in the audit
ledger.

### Financial recalculation

After a sale or reversal, stored market value and dividend aggregates are
recalculated from current shares, amount invested, current price, and
per-share dividend data. Missing market or dividend data is not replaced with
a stale aggregate. When available, market value, unrealized gain, annual
income, monthly income, yield, and portfolio weights are refreshed immediately
for the Holdings, Analysis, Health, Insights, Snowball, History, export, and AI
contexts.

When a Holdings edit or sale changes shares or amount invested, previously
stored `market_value`, `annualized_income`, `unrealized_gain`, and
`dividend_yield_pct` fields are recalculated from authoritative values. Stored
aggregates are not used as current income after share quantities change.

### Holdings and sale submission retries

The NiceGUI Holdings editor and Sell dialog use independent submission tokens.
Each new **Save Holdings** action creates a fresh Holdings token and does not
depend on whether a sale dialog was opened. This prevents stale or undefined
dialog state from affecting holdings saves.

Each new Sell dialog creates one logical sale token. The token remains stable
while the user retries the same confirmation or the database commit succeeds
but a presentation refresh fails. Material changes to the sale create a new
token; a genuinely separate identical sale also uses a new token. The database
submission table binds the token to the exact sale details, so a retry cannot
silently create a second sale or replay a changed transaction.

If a sale is committed but interface refresh fails, the application reports
that the sale succeeded and asks the user to use **Refresh Data**. It does not
reverse the sale or write it again.

### Database and Backups

The transaction migration uses `data/portfolio.db`, creates
`portfolio_cash` and `transactions`, adds a stable `holding_identity` to
holdings where needed, and preserves existing data. It uses the SQLite online
backup API to create `portfolio.db.transactions-backup.sqlite`, then verifies
backup integrity before additive schema changes. Backups are created only when
the migration is needed. Repeated migration launches remain idempotent.

Transaction writes use `BEGIN IMMEDIATE`, Decimal financial calculations,
persisted submission tokens, and one atomic rollback boundary for the holding,
cash, and ledger.

### Migration compatibility and recovery

The transaction migration supports fresh databases, the original Phase 1
schema, Phase 1A databases, partially upgraded databases, and repeated
launches. It:

1. inspects the existing tables and constraints;
2. creates an online SQLite backup with collision-resistant naming;
3. verifies backup integrity;
4. acquires `BEGIN IMMEDIATE` write protection;
5. rechecks and applies additive changes or a compatible table rebuild;
6. preserves transaction identifiers, timestamps, status, reversals, linked
   withdrawals, fees, and historical financial values;
7. makes `realized_return_pct` nullable; and
8. validates transaction totals before committing.

Migration backups are written beside `data/portfolio.db`, for example
`data/portfolio.db.transactions-backup-<unique>.sqlite`. To recover, stop the
app and replace `data/portfolio.db` only after opening the backup and verifying
it with SQLite integrity checks. An original database is never intentionally
deleted during migration failure.

The original `realized_return_pct TEXT NOT NULL DEFAULT '0'` constraint is
replaced when necessary because a zero-cost-basis sale must persist a valid
gain with an unavailable/`N/A` return rather than inserting a zero or dividing
by zero.

### Securities-only portfolio valuation

The shared valuation formula is:

- Total portfolio value = securities market value
- Unrealized securities gain = securities market value - remaining securities cost basis
- Securities income yield = projected annual income / securities market value

Cash is included in totals, asset allocation, live snapshots, exports, AI
context and applicable fallback calculations exactly once. It is not a
synthetic ticker and does not generate Yahoo requests. Reversed transactions
do not affect active realized totals. Withdrawals are external cash flows, not
investment losses.

## Application Versioning

The current product version is **v2.2.0**, sourced from `application_metadata.py`.
The 1.x Streamlit generation, 2.0 NiceGUI production generation, and 2.1.0
pre-patch NiceGUI baseline are historical context adopted in
[CHANGELOG.md](CHANGELOG.md); they were not previously published GitHub releases.
Use PATCH for compatible fixes and polish, MINOR for compatible new
functionality, and MAJOR for a new product generation or breaking compatibility
changes. Increment once per intentional release, not per commit or startup.

## Local Logs

Structured application logs use JSONL, switch to new date-and-process-stamped files at local midnight, retain 14 calendar days, and redact sensitive fields. The configured filename patterns are:

- `logs/nicegui.YYYY-MM-DD.PID.jsonl` for the application/version startup
  record, shutdown requests and acknowledgements, protected-operation drain
  durations, worker stop stages, callback signaling, and final process-exit
  outcomes.
- `logs/streamlit.YYYY-MM-DD.PID.jsonl` for the temporary Streamlit rollback lifecycle and its Yahoo/cache events.
- `logs/supplemental_research_worker.YYYY-MM-DD.PID.jsonl` for independent research-worker checks, leases, outcomes, and sleep/shutdown events.

The in-process Market Refresh worker uses the shared `portfolio_tracker` logger and appears with NiceGUI/server logging; it does not create a separate `market_refresh_worker.jsonl` file. Logs remain local and Git-ignored.

```powershell
$workerLog = Get-ChildItem ".\logs\supplemental_research_worker.*.jsonl" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Get-Content $workerLog.FullName -Wait
$streamlitLog = Get-ChildItem ".\logs\streamlit.*.jsonl" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Get-Content $streamlitLog.FullName -Wait
```

### Optional network diagnostics

Network diagnostics are disabled by default. Enable them to correlate rare
Windows/NiceGUI/network connection-reset events. Only the exact Proactor socket
shutdown callback for `WinError 10054` is recorded with endpoint/protocol details
and omitted from full traceback logging; other reset and network errors are
preserved:

```powershell
$env:PORTFOLIO_NETWORK_DIAGNOSTICS = '1'
.\run_nicegui.ps1
```

Logs are written to `logs/network_diagnostics.YYYY-MM-DD.PID.jsonl`. Diagnostics
intentionally omit API keys, authorization headers, cookies, request/response
bodies, holdings, and statement contents. Installation is idempotent per app,
including retries after a partial setup failure: successfully registered
middleware and hooks are retained and skipped on retry. See the
[Windows network investigation](docs/windows-network-investigation.md) for details.

## Notes

- Yahoo price and supplemental-data lookups require internet access and may be incomplete for some holdings.
- A legacy `data/holdings.csv` is migrated once when detected.
- Never commit credentials, account identifiers, statements, or other private portfolio runtime data.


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
[the current Phase 1H release readiness report](PHASE_1H_RELEASE_READINESS.md); automated tests alone do not establish browser
workflow readiness.


Developer test-mode instructions (the synthetic sale/reversal launcher) are in [docs/DEVELOPMENT_HISTORY_NOTES.md](docs/DEVELOPMENT_HISTORY_NOTES.md).
