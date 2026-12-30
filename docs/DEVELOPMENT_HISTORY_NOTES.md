# Development history notes (moved from the README)

These per-phase development notes, the pre-release AI configuration notes and the isolated test-mode checklist were moved out of the user-facing README. The CHANGELOG remains the release record.

## v2.3.0 phase notes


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


## Earlier AI configuration notes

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


## Isolated sale/reversal test mode (v2.2.0 Phase 1H)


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


## Later phase notes

Phase 5A.1 (v2.3.0 under development) adds versioned financial domains, metric-specific conventions and current evidence revalidation. Source disagreements alone cannot authorize application corrections. Research stays disabled; no portfolio or Health formula changes. See [completion and metric reference](docs/AI_PHASE5A1_COMPLETION.md).

Phase 5A.2 (v2.3.0 under development) reconstructs historical comparisons and current report/export research from immutable evidence. Isolated live tests verified limited iShares TFLO/AGG weights and IEFA equity allocation aggregates; production research stays disabled. SEC remains available, with live testing pending configuration. See [setup](docs/AI_RESEARCH_SETUP.md), [holding coverage](docs/AI_RESEARCH_COVERAGE.md) and [completion](docs/AI_PHASE5A2_COMPLETION.md).



# Moved from nicegui_app/README.md

## Per-phase notes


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


## v2.3.8 (release candidate): expanded Strategy Lab and research evidence

Built from `v2.3.7` (`25627a2`). Scope, formulas, storage and limitations: `docs/V238_STRATEGY_LAB_AND_RESEARCH.md`. Design decisions worth remembering:

* New data is stored in separate files because v2.3.7 resets every Strategy Lab setting when its settings file holds an unknown key; separate files make a rollback lossless.
* A hypothetical security reuses the engine path of the zero-share employer (zero value plus an explicit starting yield); no engine fork was needed.
* The contribution-pause defect (ESPP payroll kept running during a "both" pause in 2.3.6 and 2.3.7) was found by an independent reference calculation and is documented as a correction, not a model change; the 3-month pause is 6 whole pay periods (6.5 rounded half-to-even).
* Strategy keys stay single letters because rankings are stored as concatenated strings in older saved reports.
* Deferred: lazy per-panel calculation (measured: it would move the cost, not remove it, and complicates the immutable snapshot), process-level parallel simulation, issuer-document retrieval for hypothetical securities, per-strategy ESPP configuration.
* Release-candidate review findings (all corrected, tests added): (1) the real 20-second refresh collapsed every opened Lab section when no edit was in progress; the browser suites that "retried" controls had hidden this, so refresh behavior is now tested only by `browser_v238_refresh.cjs`, which reopens nothing; (2) an owner could type an issuer-document provenance and a reference, then "verify" it under any name and obtain "Verified issuer evidence": attestation and independent verification are now different classes with different requirements; (3) first-place counts summed above the number of scenarios because ties count for every tied strategy: outright, shared and total are now shown and exported; (4) the validation runner printed no line for a suite it never finished and nothing flagged the gap: results are now verified and a chain is complete only when every suite verifies; (5) five-strategy calculation time: profiled, 95%+ is distinct projections, a safe per-calculation memo and two lookups saved about 10%.
* rc2 (independent export audit, `v2.3.8-rc1` already published, corrections published as v2.3.8-rc2): (1) the ESPP threshold defect was a lookup-key mismatch (`'%g'` stored versus `str(5.0)` looked up) that the rc1 test hid by repeating the same fallback; the lesson is to test against a ledger written inside the test, and over every row (never reached next to an ending exposure above the threshold is an impossible combination, so assert its absence); (2) two audit findings (the 3.00% expense narrative, the frozen 2026-12-28 export time) came from the PRIVATE acceptance builder, not the product; the product conversions were checked end to end anyway and the builder now uses the product helpers and clock; (3) `lab_snapshot.capture` takes `captured_at`, set when the calculation starts, so `calculated_at` follows it; (4) the per-security `deposited` ledger is regular deposits only by design, ESPP payroll lives on the employer lots, so reconciliation needs the bridge rather than a renamed column; (5) the engine's horizons must be whole years (`int(h)`), so per-period verification uses the reference model, not fractional horizons; (6) calculation reuse is keyed on EVERYTHING `build_lab_package` reads except regenerated stamps (found by diffing two `prepare_snapshot` payloads taken a second apart: `calculated_at`, `snapshot_timestamp`, `dividend_retrieved_at`, `employer_dividend_retrieved_at`, the employer security's `retrieved_at`), plus the UTC day; a test proves the report does not depend on them. Evidence vocabulary: persisted status `verified` kept for compatibility but displayed as a recorded second-party review; the flag is now `second_party` (rc1's `independent` flag is read back as owner-attested). Measurement method: frozen copies of the rc1 and rc2 trees run the same harness script on separate ports one after the other (`/test-mode/refresh-count` returns Lab build counts, input preparations, cache hits and process CPU).
* rc3 (employer lot accounting, follow-up to rc2): an audit of the rc2 CSVs found `employer_value_in_lots_awaiting_scheduled_sale` equal to `employer_owned_value` in all 30 retain-all rows. Cause: a lot counted as awaiting when its `sold` flag was unset, and the flag is only set by a scheduled sale. Fix in `scenario_engine._snapshot` (new `retain_pct` argument; report-only fields `employer_lot_value_awaiting_disposition`, `employer_value_scheduled_for_sale`, `employer_value_retained`) and the CSV/Markdown in `lab_comparison_presentation.py`. Sale, purchase and payroll logic untouched; the whole package is numerically identical apart from the new fields. Verified against the independent reference model (960 cells) and by `tests/test_v238_rc2.py` (every row of the 240-row table).
* Future improvements (deliberately NOT in rc2; owner-approved list): (1) avoid the duplicate Strategy Lab input preparation (the page's AI-snapshot preparation and the Lab's own run twice per Analysis rebuild, about 0.85 s each) and the remaining idle "Preparing" notice; (2) evaluate AI evidence disclosures with backward-compatible snapshot-fingerprint versioning, so a limitation sentence can enter the AI request without marking saved AI assessments as built from different inputs (the AI request payload is unchanged in rc2); (3) evaluate additional independently sourced dividend-sustainability evidence (the application cannot authenticate reviewers or documents today).
* Validation lesson: the 20-second page refresh timer re-renders the Analysis page and collapses the Lab in the middle of a browser step, and a selection already calculated is shown from a per-page cache (so a failure injected for it is never reached). Suites now retry controls on fresh elements, start failure tests from a fresh page, and run under a stall watchdog (`tests/suite_watchdog.cjs`) instead of waiting silently; see section 11.1 of the technical document.

## v2.3.8 production acceptance and follow-up (closeout)

* **Release and acceptance.** v2.3.8 (candidates rc1 to rc3 first) was deployed to the production checkout and accepted for production use after a read-only browser acceptance run on the Windows 11 server with documented follow-up items. Healthy endpoint, header "v2.3.8" without a suffix, no console, page-error or failed-request findings, saved financial records, contributions, Investor Profile and Strategy C preserved, 144 ESPP accounting rows and 48 export checks passed, no layout overflow at 320 to 1440 px. The evidence (report, screenshots, exports, diagnostics, SHA-256 manifest) is private and lives outside Git and OneDrive.
* **Follow-up items found.** (1) The ESPP employer-concentration threshold table in the UI and Markdown ignores the selected horizon: `lab_comparison_presentation.espp_threshold_markdown` calls `threshold_cell` without a horizon, so it shows full-path crossings and peak while `espp_by_strategy.csv` truncates each row at its horizon. No figure is wrong; it is a labelling and consistency issue. (2) Cold Strategy Lab calculation on the production server about 35 to 40 seconds (about 9 seconds warm) and about 3.3 seconds of input preparation on return to Analysis. (3) The ESPP tables are very tall at 320 to 430 px. (4) The browser cannot show timer ticks, processed refreshes or the running build, so three processed refreshes could not be proven outside market hours. (5) Opening some pages refreshes timestamps in derived, non-financial tables.
* **Lessons.** Acceptance scripts must not assume element names from an earlier version (a stale locator and a silent observation loop each triggered the stall watchdog, which behaved as designed); compare UI and export values only while the displayed fingerprint is unchanged; a check that mis-measures a nested scroll container needs the outer overflow wrapper, not the inner one.
* **Plan.** The candidates for v2.3.9 (P1 to P6) are recorded in `docs/ROADMAP.md`. They are planned, not implemented, and no v2.3.9 work has started.
