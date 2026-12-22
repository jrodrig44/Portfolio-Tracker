# Dividend Portfolio Tracker

Dividend Portfolio Tracker is a self-contained local NiceGUI application for managing, analyzing, and exporting a dividend-focused investment portfolio. NiceGUI is the production interface; the retained Streamlit application is a temporary rollback option.

## v2.3.0 — under development

AI enhancement Phase 4A polishes the shared financial presentation: readable scenario assumption tables, percentage/currency/period formatting, human-readable financial identifiers and organized verification appendices. Captured values, evidence IDs, formulas and AI contracts remain unchanged. See [before/after examples, regenerated exports and validation](docs/AI_ENHANCEMENT_PHASE4A_COMPLETION.md).

AI enhancement Phase 4 presents the captured assessment through fifteen navigable sections, a filterable/sortable holding table, local scenario charts, saved-history selection and snapshot-consistent Markdown downloads. Detailed sections render lazily; financial calculations, response validation and the single manual request remain unchanged. See the [interface/export guide](docs/AI_ENHANCEMENT_PHASE4_UI.md) and [completion, screenshots and offline measurements](docs/AI_ENHANCEMENT_PHASE4_COMPLETION.md).

AI enhancement Phase 3 adds a snapshot-bound, fifteen-section structured assessment with exactly one assessment per active holding, evidence-addressed numerical claims, local financial tables and independently validated contribution proposals. Both existing manual UI actions use the shared enhanced contract; prior assessments and Analysis/Insights/Health evidence remain compatible. No live AI requests or formula changes were made. See the [response contract](docs/AI_ENHANCEMENT_PHASE3_RESPONSE_CONTRACT.md) and [completion, offline benchmarks and limitations](docs/AI_ENHANCEMENT_PHASE3_COMPLETION.md). Phase 4 adds the presentation described above.

AI enhancement Phase 2 adds local hypothetical stress tests, separate capital/dividend/ESPP projections, contribution comparisons, income milestones and allocation validation to shared JSON/Markdown reports and bounded AI context. Missing sensitivity data stays explicit; existing Snowball, Health and historical ESPP formulas remain unchanged. No new provider requests or response/UI redesign. See the [calculation specification](docs/AI_ENHANCEMENT_PHASE2_CALCULATIONS.md) and [completion/benchmarks](docs/AI_ENHANCEMENT_PHASE2_COMPLETION.md).

Enhanced AI analysis Phase 1 adds allowlisted report context to the existing manual request: every holding, supplied profile, cached Yahoo fundamentals and commentary, dividend seasonality, nominal history, documented ESPP economics, and existing Snowball/projection outputs. Optional reductions and unavailable data are disclosed; private identifiers are filtered. Provider/model and calculation rules remain unchanged. See the [audit](docs/AI_ENHANCEMENT_PHASE1_AUDIT.md) and [Phase 1 results and limitations](docs/AI_ENHANCEMENT_PHASE1_COMPLETION.md). Phase 3 extends the response contract as described above.

Phase 1A adds the **Investor Profile** person icon in the NiceGUI header. Save objective, risk, horizon and separate regular/ESPP assumptions in the existing local portfolio database; Cancel discards edits. Blank fields remain unavailable. Saved changes preserve the previous assessment and require a manual AI run to update it. Streamlit and JSON/Markdown reports share these settings. See [configuration, privacy coverage and validation](docs/AI_ENHANCEMENT_PHASE1A_COMPLETION.md).

Controlled live validation now distinguishes Merrill-only HD quantities from legacy holdings that already record reconciled combined beneficial ownership. Snapshots and JSON exports preserve the quantity scope; independent valuation checks both custodians without double-counting or changing holdings/basis. Missing or inconsistent reconciliation still withholds validation. Fund look-through remains unresolved until valid sector evidence is supplied; a first AI assessment is not itself a coverage guarantee.

Phase 5B.3 resolves dividend program events before selecting recurring income, preserving pending/paid history, explicit overrides and immutable original inputs. Production research and adjustments remain disabled. See the [completion report](docs/AI_PHASE5B3_COMPLETION.md) and [dividend event policy](docs/AI_DIVIDEND_EVENT_POLICY.md).

Phase 5A adds an opt-in public-source evidence foundation to the existing manual assessment. It remains disabled by default; verified evidence, missing coverage, stale sources and conflicts are distinct from financial validation and Health scores. No researched correction is applied. Native provider search remains disabled, and no live credits were used for validation. See [completion and validation](docs/AI_PHASE5A_COMPLETION.md) and [capabilities, source policy and activation prerequisites](docs/AI_RESEARCH_POLICY.md). Earlier phase descriptions below describe their original scope.

The global **Run AI Analysis** button sits beside **Refresh Data** and runs one consolidated assessment only on a deliberate click. Refreshing data, changing holdings, navigating tabs and restarting do not request integrated AI. Existing Supplemental Research retains its separate configuration.

Phase 1 adds an immutable financial snapshot, independent local Decimal validation, strict structured response validation, saved result history and portfolio freshness checks. Yahoo and deterministic Python calculations retain ownership of financial data. Live research is disabled; cached Yahoo/research context is distinguished from verified retrieval. Failed attempts preserve the last successful report and never retry automatically.

See [architecture, provider verification, formulas, tolerances, statuses, storage, troubleshooting and testing](docs/AI_PHASE1_ARCHITECTURE.md) and the [Phase 4 Health scoring reference and verification report](docs/AI_PHASE4_COMPLETION.md).

Phase 4 extends that same manual request to Portfolio Health: independent reconstruction of all seven tracker components and the weighted overall score, deterministic tied rankings, confirmed alerts, controlled score-driver explanations and evidence-supported improvement observations. Health scores, mathematical accuracy, source coverage and AI freshness remain separate. Saved Health interpretations retain their original evidence and are revalidated for display/export. No extra AI button, live research, automatic request or accounting change is introduced. The Phase 3A empty-limitations false warning is also corrected.

Phase 2 integrates saved AI findings inside the existing Analysis summary, allocation/economic exposure, direct sector, income quality and projections/milestones sections. Independent Python verification labels accompany the original summary figures; supported cached evidence can supply separate classification and look-through comparisons. Baseline figures, assumptions and Snowball remain authoritative. No new AI button or automatic request is added. The Concentration/ESPP, Contribution Allocation and Yahoo context sections retain their existing interfaces and calculations. See the [Phase 2 completion report](docs/AI_PHASE2_COMPLETION.md) for evidence gates, provider limitations, offline benchmarks and testing.

Phase 2A checks complete expected/actual category sets, including missing sectors, and routes sector discrepancies to Direct Sector Exposure. Local arithmetic can be Verified before AI or while an assessment is outdated. Direct classification coverage, fund look-through coverage, unresolved value and underlying-security overlap are separate indicators; partial fund evidence does not invalidate correct direct calculations. Classification comparisons show signed percentage-point changes separately from moved-investment magnitude. See the [Phase 2A report](docs/AI_PHASE2A_COMPLETION.md).

Phase 3 adds saved AI context and independent validation inside the existing Insights allocation/diversification, yield/income and fund look-through sections. The same single manual toolbar request serves Analysis and Insights. Calculation status, source coverage and AI freshness remain separate. Numeric AI claims require matching independently verified snapshot evidence; unsupported or malformed Insights content is withheld without discarding valid Analysis. Fund count with information, eligible fund value with information, portfolio value with fund information and resolved underlying exposure use distinct denominators. Explicit zero dividends remain distinct from missing distributions, and HD beneficial exposure stays included. Local math remains authoritative; no live research, automatic requests, new provider or production database migration is introduced. See the [Phase 3 implementation and verification report](docs/AI_PHASE3_COMPLETION.md).

Phase 3A corrects a prose-validation bypass and restores meaningful Insights interpretation. Uncertainty words cannot authorize financial claims. The AI selects and prioritizes controlled interpretation types; local code checks the actual snapshot relationship, required metrics, coverage, subject and severity, then renders the explanation and numbers. Limitations use identifiers tied to real evidence conditions. Old Insights prose is revalidated or withheld on display and Markdown/JSON export views without changing historical records. See the [Phase 3A corrections, supported catalog and verification report](docs/AI_PHASE3A_COMPLETION.md); Health integration follows in Phase 4 above.

Phase 1A validates current HD beneficial exposure using current Merrill/Equate reconciliation, independently for each metric. Unknown Equate basis limits complete gains, while value, income, concentration and known-basis gains remain testable. Explicit zero dividends take precedence over positive estimates. Successful manual analysis updates the visible freshness warning immediately; failures preserve the saved report. Compact validation evidence reduces transmitted context while the full report stays local. Diagnostics measure the complete request and label token estimates separately from unavailable provider credits. See the [Phase 1A completion report and offline benchmark](docs/AI_PHASE1A_COMPLETION.md).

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

### Built-in AI Analysis

AI Analysis is optional and runs only after **Analyze Portfolio** is selected. It sends compact portfolio-analysis context already loaded in memory to 1min.AI; it does not upload an exported file. Model selection alone does not make an API request. Its **Download Markdown** output is the saved/generated AI result and is separate from the comprehensive **Portfolio report** Markdown export.

Create or update the project-root `.env` with generic local values:

```text
ONEMIN_AI_API_KEY=your_key_here
ONEMIN_AI_MODEL=gpt-5.6-sol
ONEMIN_AI_BASE_URL=https://api.1min.ai
ONEMIN_AI_TIMEOUT_SECONDS=180
```

Restart after changing `.env`. The repository ignores `.env`; never commit real credentials or place them in `.env.example`.

#### Model and transport configuration (Phase 5B.4A, offline-prepared)

All AI model/transport settings resolve in one module, `ai_model_config.py` (selection in the app > `ONEMIN_AI_MODEL` > code default). The default remains the existing unified chat transport with prompt-only JSON; nothing changes unless you opt in. An unsupported combination stops with a clear configuration error before any request; models and transports are never switched automatically and there are no automatic retries.

For a future, separately authorized isolated test of the OpenAI-compatible 1min.AI endpoint (still your 1min.AI key and credits, `Authorization: Bearer`), set in the isolated environment only:

```text
ONEMIN_AI_TRANSPORT=openai_compatible
ONEMIN_AI_STRUCTURED_OUTPUT=json_schema_strict
ONEMIN_AI_REASONING_EFFORT=low
ONEMIN_AI_MAX_COMPLETION_TOKENS=16000
```

`gpt-6.2-sol` is listed by the provider documentation and was returned by the account's model list; strict-schema acceptance, the reasoning setting and generation time are still unverified (the first single-request live attempt ended in an HTTP 504 gateway time-out). That transport allows 100,000 characters per request (schema included); oversize requests are rejected locally with the components that consumed capacity. #### Segmented sequential strategy (Phase 5B.4D, opt-in)

Phase 5B.4D.1 adds a private, environment-only way to authorize segments A, B and C one at a time with durable admission records; see `docs/AI_ENHANCEMENT_PHASE5B4D1_COMPLETION.md`. The normal button is unchanged.

`ONEMIN_AI_EXECUTION_STRATEGY=segmented_sequential` (requires the transport and strict structured-output settings above) makes the same single **Run AI Analysis** click perform three smaller, sequential, individually validated requests against one immutable snapshot (portfolio, individual investments, strategy), assemble them locally, run the full validator and publish one assessment. No retries, fallback or concurrency; each snapshot/segment has a durable one-submission admission record under the gitignored `data/ai_runtime/`. Default remains `single_request`. See [`docs/AI_ENHANCEMENT_PHASE5B4D_ARCHITECTURE.md`](docs/AI_ENHANCEMENT_PHASE5B4D_ARCHITECTURE.md).

See [`docs/AI_ENHANCEMENT_PHASE5B4A_API_AUDIT.md`](docs/AI_ENHANCEMENT_PHASE5B4A_API_AUDIT.md) and [`docs/AI_ENHANCEMENT_PHASE5B4A_COMPLETION.md`](docs/AI_ENHANCEMENT_PHASE5B4A_COMPLETION.md).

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


### Isolated sale/reversal test mode (v2.2.0 Phase 1H)

Use **Start Portfolio Tracker Test Mode.bat** to launch the real NiceGUI UI with
synthetic JEPI and SCHD holdings. The console displays an available loopback URL
and opens the default browser. The header and browser title say **TEST MODE**.
This launcher reuses an existing validated Python environment; it does not alter
production startup, install production dependencies, or change production data.

Test mode uses marked temporary portfolio/history databases, fixed prices and
dividends, no external Yahoo/AI requests and no research/market workers. An
outside-root SQLite guard rejects accidental production database access. A
synthetic saved analysis allows testing the stale-analysis warning without credits.

Close the test server with Ctrl+C in its console, or run the test launcher with
`-Stop` in another console to request its normal graceful shutdown. Relaunching preserves the last
synthetic session for deliberate restart checks. Options (append to the batch
filename when running in a console):

- `-Reset`: reset the last marked synthetic session to the original two holdings.
- `-Fresh`: create a separate new temporary session.
- `-NoBrowser`: print the URL without opening a browser.

The Python utility also accepts `--root <printed temporary directory>` to resume,
`--reset` to reset that marked directory, and `--port` for an explicit available
nonproduction port. Port 8501 and unmarked/outside-temp reset roots are rejected.
Synthetic files are retained under the OS temp directory for persistence testing;
use Reset/Fresh or normal OS temp cleanup after stopping the test server.

Concise manual checklist:

1. Initial Holdings landing view: 2 investments, $8,850 value, $7,700 basis,
   $1,150 unrealized gain, $500 annual income, 5.65% yield; JEPI largest at 66.10%.
2. Sell JEPI: 25 shares at $58.50; proceeds $1,462.50. Preview: 75 shares,
   $3,900 basis, $4,387.50 value, $300 annual income, $162.50 realized gain.
3. Confirm once. Without Refresh Data or browser reload: portfolio $7,387.50,
   basis $6,400, unrealized $987.50, annual income $400 (monthly $33.33), yield 5.41%.
4. Check Analysis allocation/income, Snowball $400 current annual income,
   Health/Insights JEPI concentration 59.39%, live History $7,387.50, CSV/JSON/Markdown,
   stale saved-analysis warning, and exactly one active sale. Do not click Analyze.
5. Reverse JEPI in Transactions; verify original totals. Open Record Sale: selection
   starts empty. Search/select JEPI, enter the partial sale, override proceeds,
   reset them, select SCHD and verify inputs/confirmation clear. Re-select JEPI,
   record the same partial sale, verify matching results, then reverse it.
6. Sell all JEPI: only SCHD active, $3,000 value, $2,500 basis, $100 annual income,
   SCHD weight 100%, realized $650. Sell all SCHD: no active investments, zero
   value/basis/income, N/A largest, $1,150 realized and $8,850 historical proceeds.
   Check empty Analysis, Health and Insights; keep Transactions/editor available.
7. Reverse SCHD then JEPI. Verify original totals. Stop/restart the test server;
   restored holdings and reversed transactions must persist.

There is no separate Dashboard tab in this version; Holdings is the landing view.
The [Phase 1H release report](PHASE_1H_RELEASE_READINESS.md) distinguishes browser,
automated regression and inspection evidence. Optional Playwright automation is
in `tests/browser_closed_positions.py`; Playwright/Chromium are test-only tools,
not additions to production requirements.

Phase 5A.1 (v2.3.0 under development) adds versioned financial domains, metric-specific conventions and current evidence revalidation. Source disagreements alone cannot authorize application corrections. Research stays disabled; no portfolio or Health formula changes. See [completion and metric reference](docs/AI_PHASE5A1_COMPLETION.md).

Phase 5A.2 (v2.3.0 under development) reconstructs historical comparisons and current report/export research from immutable evidence. Isolated live tests verified limited iShares TFLO/AGG weights and IEFA equity allocation aggregates; production research stays disabled. SEC remains available, with live testing pending configuration. See [setup](docs/AI_RESEARCH_SETUP.md), [holding coverage](docs/AI_RESEARCH_COVERAGE.md) and [completion](docs/AI_PHASE5A2_COMPLETION.md).
