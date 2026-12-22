# Portfolio Tracker NiceGUI Production UI

Enhancement Phase 4A uses the shared financial formatter for readable assumption tables, scenario labels, currency/rate/period values and holding display cells. Numeric sorting retains original values; Markdown exports keep full verification in cross-referenced appendices. See [presentation correction and validation](../docs/AI_ENHANCEMENT_PHASE4A_COMPLETION.md).

Enhancement Phase 4 adds progressive assessment navigation, complete holding filters/sorting, captured scenario charts, existing-history selection and timestamped snapshot Markdown exports to the existing AI tab. Technical diagnostics remain hidden by default; elapsed-stage feedback uses the existing manual toolbar action. No provider/model, financial formula, launcher or production change. See the [UI and export guide](../docs/AI_ENHANCEMENT_PHASE4_UI.md) and [completion/validation](../docs/AI_ENHANCEMENT_PHASE4_COMPLETION.md).

Enhancement Phase 3 extends the existing global manual action with a fifteen-section enhanced assessment, complete holding inventory, locally resolved numerical evidence and independently validated primary/alternative contributions. Saved enhanced reports revalidate against captured evidence, and holding/profile edits during requests reject stale publication while preserving prior success. Existing tab evidence contracts, UI controls, formulas and provider settings remain intact. Version 2.3.0 stays under development; no production deployment or port 8773 changes. See the [contract](../docs/AI_ENHANCEMENT_PHASE3_RESPONSE_CONTRACT.md) and [completion/benchmarks](../docs/AI_ENHANCEMENT_PHASE3_COMPLETION.md).

Enhancement Phase 2 supplies deterministic hypothetical stress tests, separate capital/dividend/ESPP ledgers, income milestones and allocation validation through the shared report and bounded context path. Existing linear Snowball and Health formulas stay unchanged. Calculation-heavy freshness preparation uses the existing worker mechanism; initial async AI-view rendering is serialized. No new automatic AI action or interface redesign was added. See [methodology and limitations](../docs/AI_ENHANCEMENT_PHASE2_CALCULATIONS.md) and [completion/verification](../docs/AI_ENHANCEMENT_PHASE2_COMPLETION.md).

Enhanced analysis Phase 1 captures allowlisted report details before immutable snapshot compaction and includes them in the shared manual request. All supplied holdings survive; optional context reductions are disclosed, cached commentary is labeled by age, and missing investor profile fields remain unavailable. No new financial formulas, automatic analysis, provider/model changes or UI controls are introduced. See [Phase 1 results](../docs/AI_ENHANCEMENT_PHASE1_COMPLETION.md).

Phase 5B.3 adds chronological dividend-event resolution and separate recurring, pending and historical income. Analysis, Insights and Health share the validated effective snapshot; local sales, reversals and expiry never trigger AI or HTTP. Expired suspension verification remains visibly unresolved and cannot silently restore old income. Production flags remain disabled. See [completion](../docs/AI_PHASE5B3_COMPLETION.md) and [event policy](../docs/AI_DIVIDEND_EVENT_POLICY.md).

Phase 5A adds disabled-by-default public-source research to the same global manual AI action. Its progress and saved status distinguish verified, partial, missing, stale and conflicting evidence. The existing read-only session refresh never retrieves sources. Desktop/mobile, exports, sales/reversals and restart checks used simulated public sources and a mocked assessment; no live credits were consumed. Portfolio values and Health formulas remain unchanged. See [Phase 5A completion](../docs/AI_PHASE5A_COMPLETION.md) and [source policy/configuration](../docs/AI_RESEARCH_POLICY.md).

Version **2.3.0 remains under development**. Phase 4 integrates Portfolio Health into the same global manual AI request used by Analysis and Insights. Current Health cards/tables/alerts remain deterministic; expandable details separate independently reconstructed calculations, source/data limitations and saved AI freshness. The seven components retain their existing formulas and 15/20/15/10/10/20/10 percent overall weights. Higher Risk means fewer modeled risk penalties; no score is an objective investment rating. Ties use canonical component order at two decimals, avoid equivalent strongest/weakest overlap, and omit relative labels when all eligible scores are equal. See the [Health formula audit, supported interpretation catalog, tests and limitations](../docs/AI_PHASE4_COMPLETION.md).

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

The normal launcher creates/repairs `.venv` and installs changed `requirements.txt` dependencies automatically. A usable Python 3 installation is still required on a new machine.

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
The [Phase 1H release report](../PHASE_1H_RELEASE_READINESS.md) distinguishes browser,
automated regression and inspection evidence. Optional Playwright automation is
in `tests/browser_closed_positions.py`; Playwright/Chromium are test-only tools,
not additions to production requirements.


## v2.3.0 Phase 1 (under development)

Use the global **Run AI Analysis** beside **Refresh Data** from any tab. The toolbar wraps on mobile and shows loading/progress; the AI tab retains model/type/instructions and saved-report controls. Refresh Data and background recalculation never trigger integrated AI. Duplicate submissions across browser sessions are refused, with no queued retries.

Each manual run captures resolved data, validates it locally, reuses compact 1min.AI context, validates structured JSON and saves only a successful report. Prior reports remain available after failures and become outdated after material portfolio changes. Normal price movement is tracked separately. No live research or financial overrides occur in Phase 1.

See the [Phase 1 architecture and operating notes](../docs/AI_PHASE1_ARCHITECTURE.md) for provider limitations, status meanings, formulas/tolerances, privacy, SQLite migration/recovery, credit protection and synthetic testing commands. Phases 3/3A add Insights and Phase 4 adds Health; live research remains disabled.
## Phase 1A corrective validation (v2.3.0 under development)

HD history no longer disables portfolio validation. Current reconciled Merrill plus Equate shares establish beneficial exposure; custody holding details retain custody weights and basis. Unknown external basis limits complete gains independently of market value, income and concentration. Explicit annual zero dividends remain zero, including suspensions; missing inputs fall back to effective/distribution information.

The global Run AI Analysis button remains the only integrated trigger. The existing warning component updates immediately after success using snapshot fingerprints, including changes during a request. Failed requests retain the visible saved report. Freshness labels distinguish CURRENT, MARKET_MOVEMENT, OUTDATED and UNKNOWN. Saved complete-request diagnostics survive restart; tokens are estimates and unreported credits remain unavailable. Live research stays disabled.

See [Phase 1A completion, limitations, commands and benchmark](../docs/AI_PHASE1A_COMPLETION.md).

## Phase 2: inline Portfolio Analysis intelligence

One successful toolbar run updates the five approved Analysis sections inline. Compact summary verification labels reflect current independent math, never AI agreement. Contextual findings, source receipt timestamps, missing evidence, and separate research comparisons appear beside existing tables and projections. Current values stay visible during market movement; outdated assessments remain reference material, with numerical research scenarios withheld. Failures retain the last successful assessment and baseline values. Saved results restore on restart; another session's saved revision is picked up by read-only refresh.

Concentration/ESPP, Contribution Allocation and Yahoo context are excluded; their controls, visible columns and refresh behavior remain intact. Phase 2 did not add Insights or Health presenters; Phase 3 adds the three approved Insights contexts below. Cached Yahoo fund weights need valid units, receipt timestamps and totals; missing exposure remains unresolved. REIT, bond, option-income ETF and stock income limitations are assessed separately. A scenario uses Python's existing projection engine only with matching source-owned total-return evidence; current feeds supply no supported alternative long-term returns, so normal operation uses qualitative assumption review without inventing scenarios. Live web search remains disabled.

See [Phase 2 architecture, capabilities, benchmarks and verification](../docs/AI_PHASE2_COMPLETION.md).

## Phase 2A: sector accuracy and coverage

Local mathematical verification now runs independently of AI availability or freshness. Direct Sector Exposure separately shows calculation verification, direct classification coverage, eligible fund look-through coverage, unresolved values and overlap availability. Missing source prices prevent unsupported exact coverage percentages. Missing output categories, unexpected or duplicate records and incorrect amounts/percentages are reconciled against current source holdings; sector failures stay in Direct Sector, while sector-income findings can also appear in Income without duplicate report counts.

Valid partial fund weights retain their residual: $1,000 at 60% Technology and 20% Energy yields $800 resolved/$200 unresolved and 80% coverage, with Verified arithmetic. No fund is counted twice or missing weights redistributed. Saved AI freshness remains Current/Market movement/Outdated/Unknown; no analysis is Not yet analyzed, while current math can still be Verified. The toolbar remains the only integrated AI trigger. See [Phase 2A numerical results, compatibility, benchmarks and tests](../docs/AI_PHASE2A_COMPLETION.md).

## Phase 3: Portfolio Insights integration

The existing allocation/diversification, yield/income and fund completeness expansions now show current independent checks beside saved AI observations. Contribution observations retain their existing behavior. One toolbar click updates both Analysis and Insights through the existing provider and immutable snapshot. Navigation, editing, sales, reversal, refresh and restart never request integrated AI.

Python compares beneficial market values, annual/monthly income, weighted and extreme yields, largest holding and income concentration, category unions and fund residuals independently of AI. Source precedence remains explicit manual annual distribution (including zero), then resolved effective distribution, then estimates. Missing source distributions remain unknown even when a display preparation fills zero. Calculation failures show application/independent values, differences and tolerances. Coverage is distinct from calculation status and from Current/Market movement/Outdated/Unknown assessment age.

Fund information coverage displays eligible fund count, eligible fund value and whole-portfolio value separately from resolved underlying exposure. Cached weights require source provenance, current receipt timestamps and explicit fraction/percent units. Incomplete weights retain residuals; sector weights cannot establish security ownership or overlap. Dividend history, growth and sustainability remain limited by supplied evidence. New Insights numbers require exact verified evidence; unsupported optional content is withheld while valid Analysis survives. Private files, credentials and notes stay excluded from captured context. Live research remains disabled and no database schema migration is required. See [Phase 3 verification, benchmarks and limitations](../docs/AI_PHASE3_COMPLETION.md) and the Phase 4 Health report linked above.

## Phase 3A: evidence-backed Insights interpretations

The original Phase 3 narrative gate could accept an unsupported assertion when another sentence contained uncertainty language. It has been replaced by structured interpretation types and condition-checked limitation IDs. A matching evidence ID alone cannot establish an unrelated financial conclusion. Required metrics, snapshot association, subject, relationship direction, coverage, source freshness and severity are checked locally. The AI selects and orders supported findings; local wording supplies the factual numbers and explains why the relationship matters. No unrestricted semantic validation is claimed.

Examples include largest-holding dependence, income contribution versus value, income concentration, category comparisons, yield dispersion and direct versus combined sector exposure when coverage supports it. Current annual income is an estimate. Current yield does not prove dividend changes, guarantees, sustainability, payout frequency or fund company ownership. Old prose is withheld or revalidated in all saved-result display/Markdown/JSON views while original database/history bytes stay unchanged. Technical evidence is expandable; the existing toolbar remains the only integrated AI execution control. See [Phase 3A catalog, reproduction, benchmarks and tests](../docs/AI_PHASE3A_COMPLETION.md).

Phase 5A.1 (v2.3.0 under development) adds versioned financial domains, metric-specific conventions and current evidence revalidation. Source disagreements alone cannot authorize application corrections. Research stays disabled; no portfolio or Health formula changes. See [completion and metric reference](../docs/AI_PHASE5A1_COMPLETION.md).

Phase 5A.2 (v2.3.0 under development) reconstructs historical comparisons and current report/export research from immutable evidence. Isolated live tests verified limited iShares TFLO/AGG weights and IEFA equity allocation aggregates; production research stays disabled. SEC remains available, with live testing pending configuration. See [setup](../docs/AI_RESEARCH_SETUP.md), [holding coverage](../docs/AI_RESEARCH_COVERAGE.md) and [completion](../docs/AI_PHASE5A2_COMPLETION.md).

## AI model and transport configuration (v2.3.0 Phase 5B.4A)

Model lists, transport and structured-output settings come from the single module `ai_model_config.py`; the NiceGUI settings page reads the same recommended-model list. Selection precedence is explicit selection, then `ONEMIN_AI_MODEL`, then the code default. The alternative OpenAI-compatible transport is opt-in through environment variables only (see the root README) and is not selectable from the UI in this phase. No request is made by configuration.

When the segmented strategy is configured (environment only), the same Run AI Analysis button shows per-segment progress (for example "Analyzing individual holdings (2 of 3)") with the existing elapsed-time counter, and a stopped run reports the failed segment without publishing partial results.
