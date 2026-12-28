# Changelog

This changelog adopts the product-version history now as release-convention
context. The earlier milestones below were not published GitHub releases; no
historical release dates or tags are implied.

## 2.3.7 — Strategy Lab consistency and calculation presentation corrections (release; rollback target `v2.3.6`; verified first as `v2.3.7-rc1`; baseline `v2.3.6` at `2a11bcb`)

Found during Windows 11 production validation of 2.3.6. Detail and root causes: `docs/V237_STRATEGY_LAB_CONSISTENCY.md`.

- *One selection drives every section* (`lab_selection.py`, `strategy_lab_report.build_selection_sections`): projection method, market scenario and distribution treatment are chosen once. The main comparison, chart, assumption ledger, sector and concentration tables, income milestones, stress tests, strategy-gap drivers, ESPP comparison, holding reconciliation, distribution sensitivity, weighting audit, the application-generated interpretation and the Markdown/JSON/CSV exports are all calculated for that selection and carry it. Before 2.3.7 only the main comparison followed the on-screen method; the stress tests (and the other sections) kept the method saved when the report was built. Reproduced on v2.3.6 with captured production evidence (disposable copy): the Evidence-based/Moderate/20-year stress baseline was about 4% higher in value and about 24% lower in income than the main comparison, because it used "Uniform assumptions".
- *Never stale, never networked*: changing the method or scenario recalculates the dependent sections locally (about 7 seconds in a worker, cached per selection), removes the previous results at once and shows a notice meanwhile. No Yahoo, SEC or AI request is made. The selection is saved in `data/strategy_lab_settings.json` (not Holdings, contributions or the Investor Profile), so reload, restart and exports agree. Distribution treatment (reinvested or retained as cash) is part of the selection; a requested method that cannot be calculated falls back to uniform with a stated reason. A check (`report['consistency']`) confirms every stress-test unstressed baseline equals the main comparison for the same strategy, method, scenario, horizon and treatment.
- *Explicit diagnostics* keep their own methodology and say so: the historical-weighting sensitivity and audit (evidence-based), the equal-total-return ESPP lens and gap row.
- *Largest sector* (`sector_taxonomy.py`): equivalent sector names from direct holdings and fund look-through (Real Estate / realestate / real_estate / REIT, Financials / financial_services, ...) are one sector, so the largest sector is the combined economic exposure and always shown with its name (in the production example the largest sector previously counted only the direct real-estate holdings and ignored the real estate inside funds). Provider weights rounding above 100% are scaled back so sector tables reconcile to portfolio value; unresolved and unclassified exposure stays visible and the table says when it could change the ranking; employer stock counts in its economic sector with employer concentration reported separately (also in the 2.3.5 strategy comparison).
- *Distribution-sensitivity labels*: separate Scenario and Investment strategy columns with descriptive, dynamically generated names ("Baseline", "Constant yield sensitivity", "High-yield distributions reduced 25%", "GOOD distribution reduced 50%", "No dividend reinvestment"; "Current contributions", "AI-recommended", "User-defined alternative") and readable rankings. Keys, strategy ids and raw rankings remain in the data and CSV.
- *Presentation*: rounded negative zero shows as 0.0%; a stress outcome above the unstressed baseline is "Favorable", not "No impact"; the active method and scenario head every calculation section; assumption warnings and unavailable-evidence fallbacks are visible; the layout holds from 320 to 1440 px.
- *Release-candidate safeguards*: `evidence_policy` is now validated and persisted (it was silently dropped before) and labelled wherever it is not the default; selection changes are race-safe (newest selection wins, results computed for other inputs are discarded, one calculation per selection, Retry after a failure, exports follow the displayed selection of the session); provider sector weights up to 100.1% are treated as rounding and disclosed, while negative, non-finite, missing or materially over-100% weights leave the whole fund as unresolved exposure instead of being normalised.
- *Export snapshot consistency* (`lab_snapshot.py`, final correction before release): each browser session keeps the completed Strategy Lab calculation it displays together with an immutable copy of every input it used (holdings and prices, current / AI-recommended / user-defined contribution amounts, ESPP options, stress configuration, evidence policy, stored historical evidence with retrieval stamps, fund sector weights). Markdown, JSON, the strategy-comparison CSV and the Strategy Lab ZIP are rendered from that calculation, never from inputs re-read at export time (the 2.3.7-rc1 export rebuilt the package from live inputs, so a price refresh, an evidence change or another session's saved settings could make a download differ from the page). Every export names the calculation time, a calculation fingerprint and its source; the Markdown and JSON state whether the live portfolio sections still match the snapshot and, if not, what changed. While a recalculation is pending the export waits for it; after a failure, or when the displayed selection has not been calculated, the Strategy Lab part is withheld with the reason (CSV and ZIP are not produced) instead of mixing old and new results; a session with no completed calculation (for example straight after a reload) calculates one from the live inputs and labels it as calculated at export time, listing its inputs. The page shows the same snapshot line. Fixed on the way: a Strategy Lab export or the sustainability panel from a page that had never opened Analysis failed (the missing HD context was passed as `None`). No provider request is made by an export.
- *Compatibility*: no database schema change; `data/strategy_lab_settings.json` gains `distribution_treatment` and `evidence_policy` (older files load unchanged); reports saved by 2.3.6 still render (their dependent sections are labelled with the method they were calculated for). Application version 2.3.7, release status `release`.

## 2.3.6 — Projection accuracy and strategy intelligence (release; rollback target `v2.3.5`; verified first as `v2.3.6-rc1`)

- *Scenario engine* (`scenario_engine.py`): one deterministic 26-period-per-year engine with per-security price and distribution paths, lots (base, new, ESPP), distribution reinvestment/retention/withdrawal, scheduled ESPP sales, events (distribution cut, price shock, contribution pause, zero distribution growth) and a reconciliation that must close to the cent. It reproduces the v2.3.5 `compare_strategies` values exactly under uniform assumptions.
- *Security-specific assumptions* (`strategy_lab.py`, `security_evidence.py`): uniform (retained), evidence-based (verified history moves an assumption at most half-way from the scenario value; recorded distribution reductions cap distribution growth at zero; adjusted-close total return is context only, never price growth) and user-configured methods. Missing evidence is labelled and never replaced silently. Evidence is stored in `data/security_projection_evidence.json`; retrieval is a manual button (Yahoo only).
- *Strategies and stress tests* (`strategy_lab_report.py`, `strategy_stress.py`): A/B/C over 1/3/5/10/15/20 years and three scenarios; cuts of 25/50/100% per payer, top-three, REIT and covered-call cuts, rates up/down (supported securities only), equity decline with recovery and a permanent fundamental decline, employer decline, contribution pause, zero distribution growth and combined stress. No probabilities. A gap explainer attributes the A-versus-B difference exactly by security.
- *ESPP*: retain-all, sell-after-purchase, retain a configurable percentage and stop-ESPP, with payroll, discount, appreciation, distributions, sale proceeds and reinvestment kept separate; no eligibility, tax, cost or reinvestment is assumed.
- *Sectors*: employer stock is no longer an economic sector; fund look-through, unresolved exposure and cash are reported and reconcile to portfolio value.
- *Dividend sustainability* (`dividend_sustainability.py`): methods by security type; unavailable evidence is never unfavourable.
- *AI consistency*: the Segment C instruction and compact context carry the current-strategy baseline and state that allocation-specific projections are calculated by the application after the response; a display-time notice flags stored narratives that call them unavailable (stored text is never rewritten). Three requests, no new paid calls, 100,000-character limit unchanged.
- *UI and exports*: Strategy Lab in Analysis (lazy, local, refresh-protected editors), Lab views inside AI Analysis, Appendix C in the AI export, a Strategy Lab section in the portfolio Markdown/JSON exports and `strategy_lab_comparison.csv`.
- *Compatibility*: no database schema changes; assessments saved before 2.3.6 render unchanged; new files `strategy_lab_settings.json` and `security_projection_evidence.json` live in `data/` (git-ignored). Application version 2.3.6, release status `release`.
- *Verification corrections (real historical evidence)*: one controlled Yahoo history retrieval per holding and the closed employer position exposed and fixed: calendar-year payment-timing artefacts that produced false distribution cuts (timing normalisation), endpoint-dominated growth (log-linear trend), spurious payment-gap and special-payment flags, and an over-broad "any cut caps growth" rule (now: a cut in the last three complete years sets history-implied growth to 0% before weighting). New: 1/3/5/10-year windows, derived total return (distributions added once, agrees with adjusted close), split and spin-off notes, refresh throttling (no repeat provider call within an hour), safe loading of corrupt evidence files, historical-weighting sensitivity (0/25/50/75/100%), equal-total-return diagnostic corrected to equalise the effective return (identical dollars end identical), unrealistic-assumption warnings, additional ESPP strategies (retain 50% and reinvest, stop and redirect, stop and hold cash) with total-wealth and funding columns, immediate/worst/recovery stress measures for strategies A, B and C (6- and 12-month pauses), a dividend-sustainability evidence matrix with provenance, and a Strategy Lab CSV collection (zip) plus richer Markdown and JSON exports.
- *Final calculation audit*: `strategy_lab_audit.py` adds a holding-by-holding reconciliation (price, distribution per share, shares, contributions, reinvested distributions, value, income, yield and shares of income and value at 1/5/10/15/20 years), a historical-weighting audit (coverage, applied weights, raw, adjusted and final growth, and an exact per-security reconciliation of the default weighting against a fixed 50%) and a five-variant distribution-sustainability sensitivity (matched growth, permanent 25% and 50% reductions for high-yield holdings, no reinvestment with retained cash). Projected yields that rise materially (distributions assumed to hold up better than the price) and modelled total returns far above the stored history now carry visible, non-altering warnings (`yield_history` is a new observation in the stored evidence). Stress recovery was corrected: a brief crossing of the unstressed baseline is no longer reported as a recovery; recovery is sustained-only and the baseline, pre-shock-including-deposits, pre-shock-excluding-deposits and income measures are separate. Concentration is labelled by what it measures (share of market value versus share of annual income). The engine caches per-step unit totals (bit-identical results, less computation). The distribution sensitivity also runs a permanent 50% reduction for each high-yield holding on its own (a joint reduction must not be described as "either" holding), and the browser suite proves that a stale Insights, Health or Analysis section resolves to rendered content with one tab selection while slow background refreshes overlap (test harness delay options). No schema, financial-record or production change.

## 2.3.5 — AI analysis accuracy, contribution optimization and projection improvements (release; rollback target `v2.3.4`)

Diagnostic evidence: the December 26 production AI assessment (read from a disposable copy of the saved history; private values are not in Git).

**Root causes.**
1. *"Current contributions unavailable."* The compact AI context carried only portfolio-level contribution totals; per-holding rows existed in the export but never reached any segment. They now travel once, as a `current_biweekly_contribution` column of the holdings table (Segments B and C) and on each `holding:<ticker>` record, with `app:contributions` totalling the stream. No new evidence ids were added (every id is enumerated in each strict schema).
2. *ESPP "Not active".* Analysis used `espp_concentration_flag`, which means "employer shares are currently owned". New `employer_espp.py` separates employer identification, ESPP participation, current ownership, current concentration and future exposure; an active ESPP with zero shares stays Active in Analysis, Insights, Health, exports and AI context and no position, value or income is manufactured. The employer stream row is now carried for any flagged employer ticker, not only HD.
3. *`employer_purchase_dividend_yield` missing.* The yield was derived from the held employer position (income/value), which does not exist once the position is closed. `employer_security.py` reads the employer security's resolved price and dividend from the complete (pre-filter) metrics frame, which the existing Yahoo retrieval and cache already populate; basis is `held_position`, `verified_security_evidence`, an explicitly labelled `scenario_assumption`, or `unavailable` (never an invented or zero yield; dividend-dependent results are marked unavailable while independent values remain). The saved purchase cadence is also read when the closed position is absent.
4. *Partial projection tables* were the same defect. The ledger now reports every horizon (1, 3, 5, 10, 15, 20) for every scenario with starting value, regular and ESPP contributions, discount benefit, appreciation, dividends, reinvested dividends, ending value, monthly/annual income and inflation-adjusted value/income, plus no-contribution / regular / regular+ESPP / reinvested / not-reinvested variants. The five legacy comparison keys are unchanged; the reinvestment counterparts are additive (`reinvestment_variants`).
5. *"$7.90 incremental annual income".* It was the annualized income of ONE $280 purchase, not a year of purchases. Now shown separately: income from one contribution, annual contributions (26), annualized income added after one year, estimated dividends actually received that year (12.5 purchase-periods earned), monthly equivalent.
6. *Health "Incomplete" versus Insights "Complete".* Each tab labelled its own routed subset of findings "Underlying evidence". `evidence_terms.py` gives one vocabulary (Calculation verification, Sector classification coverage, Underlying fund coverage, Security-level overlap evidence, Financial research availability, AI assessment freshness) from one shared coverage report; the Markdown export carries a glossary.

**Features.** Current-versus-recommended contribution table (every holding incl. zero, increase/decrease/maintain/pause, rationale, cent-exact reconciliation to the saved budget, ESPP separate, never applied); deterministic side-by-side strategy projections with identical documented assumptions (value, income, dividend growth, yield, asset allocation, sector, holding, employer and income concentration; unsupported comparisons withheld; higher yield not assumed better); AI contract additions (current vs proposed strategy, sustainability, income concentration, combined sector exposure, dividend growth, total return, diversification, fixed income vs risk tolerance, future ESPP accumulation, horizon/objective, rationale and trade-offs, 0 % pause entries, no invented research); Investment Objective up to 1,000 characters (multiline textarea with counter; saved profiles unchanged; sent once per request); selectable horizons/scenarios and charts in AI Analysis.

**Preserved.** Yahoo dividend resolution, sector refresh and one-hour policy, HD reconciliation, historical/reconstructed gain separation, validation safeguards, refresh preservation, graceful shutdown, Snowball methodology, manual-only AI, provider/transport/model and spending protections. The freshness fingerprint gains no keys by default, so saved assessments stay comparable. Existing tests changed only for intended behaviour: version strings, the 200-character objective limit, the objective control type and the "annualized income from one contribution" wording.

**Request sizes** (blocked transport, schema included, limit 100,000): 11 holdings A/B/C 38,631/37,799/70,253 (2.3.4) -> 41,788/40,893/74,529 with a 1,000-character objective; 40 holdings C 93,902 -> 98,312.

**Release verification (final review).**
- *Employer dividend freshness.* Employer dividend evidence used by ESPP projections now has its own price-free, timestamp-free fingerprint component (`employer_dividend_evidence`: ticker, eligibility, annual dividend per share, source, method, dividend status; an explicit scenario assumption is already part of the fingerprinted configuration). Comparison fingerprints are versioned: assessments saved before 2.3.5 (version 2) keep the version 2 algorithm and stay current, new assessments record version 3, and historical evidence and provenance are never rewritten. A regenerated retrieval timestamp or a price move is not material; a changed dividend, source, method, identity, eligibility/expiry or scenario assumption makes an assessment outdated.
- *Projection mathematical audit.* An independent share-and-price reference model (not importing the engine) agrees with the production ledger to six decimals for every scenario and horizon, reinvested, retained-cash and withdrawn dividends, and with the per-holding strategy comparison. Semantics: `capital_appreciation` is annual PRICE appreciation only; `dividend_growth` is annual growth of the dividend per share; dividends are paid in addition (never inside the price rate), so nothing is double-counted. 26 end-of-period deposits a year; ESPP payroll accumulates as cash and buys `payroll / (1 - discount)` of stock on the first pay period reaching each six-month boundary (periods 13 and 26); dividends accrue only on shares already held; new purchases and reinvested dividends earn the sleeve's initial yield adjusted by `(dividend growth / price growth)^period`; inflation is `(1+i)^years`; employee deposits are reported apart from returns and reconcile exactly. No defect was found. Limits: purchases are priced at market with no lookback, and no taxes, fees or cash interest.
- *Realistic owner-portfolio acceptance* (disposable copy; captured December 26 prices and dividends; no live data; private output kept outside Git). The employer had no captured price or dividend (position closed), so the ESPP yield was a disclosed scenario assumption, with 0 % and 4 % sensitivity. Uniform growth credits high-yield holdings with extra total return, so the strategy gap reflects the yield of the funds being bought, not a forecast; contribution-strategy results are therefore differences between modeled strategies under identical assumptions.
- *Request capacity.* The three segmented requests for the captured portfolio with a 1,000-character objective and the full schema: 37,513 / 35,171 / 54,957 characters (single request 81,854), all below 100,000 and accepted locally; requests over the limit are rejected before any client call. The 100-holding Segment B limitation remains documented.
- New tests: `tests/test_v235_employer_freshness.py`, `tests/test_v235_projection_audit.py`.

Tests: `tests/test_v235_core.py`, `tests/test_v235_ai.py`, `tests/browser_v235.cjs` (73 checks, `tests/v235_harness.py`), `tests/benchmark_v235_requests.py`.

## 2.3.4 — fund-sector refresh, presentation and financial verification (release; rollback target `v2.3.3`)

- **Automatic Yahoo fund-sector refresh.** Fund sector weights are retrieved at page start-up, by Refresh Data and by the existing market worker (checked every 60 s, requested only when due). Only `funds_data` is read: no prices, `Ticker.info`, history or Yahoo Intelligence (that stays manual). One lock plus the one-hour cache means concurrent callers make one request; unavailable (24 h), failed (5 min back-off) and expired states keep their policies, and expired data is never shown as current. Refresh intervals are unchanged. The v2.3.3 interaction guard defers any rebuild an open dialog or edit protects.
- **Fund look-through.** Zero/float-noise residuals no longer appear as unresolved rows (full precision kept); each fund shows Fully resolved / Partially resolved / Expired / Unavailable / Failed with the last successful refresh in Eastern time; bond funds with no provider sectors are explained. Analysis, Insights, Health, exports and AI context share one source.
- **Combined sector exposure** (direct + fund look-through, no double counting, unresolved shown separately, reconciled to portfolio value) in Analysis, Insights, Health evidence, exports and the AI prompt/Markdown.
- **Formatting.** New `display_formatting.py` knows each field's unit: fractions (HD coverage, discounts, `pct_unresolved_*`) versus percentage points, currency (negative as `-$x`), Unix/ISO timestamps (Eastern for display, UTC stored). No blanket x100; share precision and JSON types unchanged. A bare `value` column is no longer treated as currency.
- **Health page.** Each component shows only its own checks (the full verification table was repeated about twelve times); status line separates calculations, underlying evidence and AI state. AI status reads "Not yet analyzed" (no timestamp) until an assessment exists; viewing never triggers AI.
- **HD realized gains** are shown by source: historical documented (statements), recorded reconstructed per account, combined only when scopes are compatible and nothing overlaps; reconstructed amounts are never labelled broker-reported or tax-adjusted. Historical records are not modified.
- **Production AI findings.** (1) The independent validator reported three false failures on the recorded Equate sale: HD stores fees it could not itemise as a *positive deduction* (net = gross - fees - deduction) while the generic rule added it; HD sales carry an owner-confirmed audited fractional residual (0.000004 shares) outside the sold quantity; and the owner-provided remaining invested cost ($3,879.40) differs from stored basis minus sold-lot basis ($4,036.90) by $157.50. The first two are now validated with their real semantics; the third is reported as a visible WARNING (owner-provided, unresolved historical basis difference), never hidden or changed. Generic sales and unconfirmed residuals still fail. (2) The empty Investor Profile was never configured (no persistence defect): the AI page now warns, links to the profile, and a confirmation dialog before a comprehensive analysis lists what will be unavailable (biweekly allocation, funded 10/20-year projections, ...) and any local validation failures; nothing is guessed and no AI request is made by the preflight. (3) The export said "(under development)" regardless of release status, and apostrophes were exported as `&#x27;`; both fixed.
- **No owner-specific values in logic.** HD realized gains are computed from the records: historical documented gain from the statement lots, recorded reconstructed / broker-reported gains per account from recorded sales, and a combined figure only for eligible sales. A sale already matched to an imported statement is counted once (inside the documented figure), an ambiguous match withholds the combination, reversed sales are ignored, unresolved-basis sales contribute nothing, and missing historical evidence is reported unavailable, never substituted. Tests use synthetic portfolios, and one test scans production code for owner figures.
- **AI preflight tiers.** (A) Incomplete optional Investor Profile: missing fields and consequences are shown and the owner may Continue Anyway. (B) Documented warnings (for example the owner-provided remaining-cost difference) and unverifiable evidence are explained and do not stop the run. (C) Material independent-calculation failures block the paid request, name the affected calculations with corrective steps, and cannot be bypassed. The same gate runs on the final prepared snapshot, before any provider client is created, so a failure that appears only there also sends nothing. Preflight uses the cached sector evidence and research rows; it makes no Yahoo, research or AI request.
- Offline acceptance on a disposable copy of the latest data with the completed profile and provider transport blocked: 181 pass, 1 documented warning, 0 failures; all profile fields reach segments A, B and C; regular budget 280 biweekly, ESPP 100 biweekly and separate at 15 %, HD excluded from regular contributions; combined sector exposure in the segment-A context; requests of 43,802 / 43,186 / 61,769 characters including schema (limit 100,000).
- Tests: `tests/test_v234_features.py`, `tests/test_v234_ai_findings.py`, `tests/browser_sector_refresh.cjs` (20 checks) plus the unchanged 45-check v2.3.3 suite.

## 2.3.3 — preserve user activity during refresh (release; rollback target `v2.3.2`)

Production defect: when a refresh ran, the task the user was working on disappeared (an open transaction dialog with half-entered values closed, unsaved Holdings edits were replaced).

**Confirmed root cause.** Every dialog was created with `with ui.dialog()` inside the click handler of a button that lives inside a section area (`areas["Holdings"]`, `areas["Transactions"]`, ...), so NiceGUI made the dialog a child of that area. `refresh_data` (20 s timer and *Refresh Data*) called `invalidate_sections`, which `area.clear()`-ed the visible section whenever a price, holding or history value changed, deleting the dialog and its unsaved field values with it. The Holdings grid, the Transactions filters/sort/pagination, expanded panels and the AI instruction box lived in the same rebuilt containers. An ordinary market-price tick was enough. (Reproduced in a real browser on 2.3.2: three processed refreshes, dialog gone.)

**Fix (centralized, `nicegui_app/services/interaction_guard.py` + `main.invalidate_sections`).**
- Dialogs are hosted by the page (`managed_dialog`), outside every section, and register as an interaction for as long as they are open (every close path). All 12 dialogs use it.
- `invalidate_sections` defers any section an active interaction protects, coalesces repeated deferrals into one entry per section and applies it once when the interaction ends (Save, Cancel, Escape, backdrop). Cached holdings/metrics/history keep updating; refresh intervals and automatic refresh are unchanged. One guard per browser session.
- Holdings: the editable grid is no longer part of the data-driven container. While it holds unsaved edits only the calculated values below it update in place; *Discard unsaved edits* is an explicit action. Save compares the database with the rows the grid was loaded from (not the refreshed cache), so a change made elsewhere is refused instead of absorbed.
- Transactions: data refreshes in place; ticker/type/period/status/date filters, sorting and pagination survive.
- Expanded panels and the scroll position are carried across any in-place rebuild of the visible section. AI Analysis is protected while it holds typed instructions, non-default choices, focus or a running request.
- Financial safeguards: the sale dialog and HD dialog compare shares/cost (HD: available shares) with what the user was shown. Ordinary price moves only refresh displayed values; a material change keeps every entry, withdraws the confirmation, explains what changed and requires re-confirmation (the service still revalidates at save, and duplicate prevention is untouched). The Investor Profile dialog refuses to overwrite a profile saved in another session until reviewed.
- Also fixed: the AI Analysis section appended a second copy of every control when rebuilt (e.g. after a profile change); it now clears before rebuilding. The sale dialog showed the stored row price instead of the live market price.
- A save that runs its own refresh (`post_save_refresh`) holds back the generic post-close flush, so the sections are rebuilt once instead of twice; any deferred entry the save did not cover is re-scheduled when it finishes and is never lost.
- No database, schema, dependency or refresh-interval change (the 20 s automatic refresh and its timer are untouched).
- **Validation status.** Windows 10: full locked regression 2,209 tests, zero failures or skips, plus the 45-check disposable-database browser suite (`tests/browser_refresh_preservation.cjs`). Windows 11 (production) has not been validated by automation.
- Tests: `tests/test_interaction_guard.py` (guard, coalescing, per-session isolation, material-change rules, architecture contracts); `tests/browser_refresh_preservation.cjs` with `tests/refresh_preservation_harness.py` (disposable-database browser suite).

## 2.3.2 — bounded graceful shutdown (release; release candidate `v2.3.2-rc1`; rollback target `v2.3.1`)

**Validation status.** Windows 10 (build 19045, Windows PowerShell 5.1 and PowerShell 7.6): full locked regression 2,190 tests, zero failures, errors or skips, plus disposable-instance shutdown tests under both PowerShell versions. **Windows 11 has not been validated by automation** (no tool or AI agent runs on that server); the owner validates it manually with `docs/V232_WINDOWS11_VALIDATION.md` before relying on it. No application data, schema or migration changes; the databases are untouched by this release.

Fixes a production shutdown that was acknowledged but never completed (v2.3.1, 2026-12-24): the application acknowledged the stop request, drained zero protected operations in 16 ms, signalled the web server and closed port 8501, then stayed alive indefinitely. It never reached the web server's lifespan shutdown, so the market and research workers were never asked to stop and no shutdown status was written. No database operation was active and neither database had an open handle.

What the evidence supports: the installed uvicorn (0.54.0) waits for open connections and in-flight request tasks *without limit* when `timeout_graceful_shutdown` is unset, and only runs the lifespan shutdown (where the workers stop) afterwards. The application did not set it. The exact connection or task that was being waited on in that incident was not captured (no stack dump was available), so it is not claimed.

- `ui.run(timeout_graceful_shutdown=6)` (verified supported by NiceGUI 3.18.0 / uvicorn 0.54.0): the wait for connections and request tasks is bounded, after which uvicorn cancels the remaining request tasks and runs the lifespan shutdown. Protected database operations are drained **before** the server is signalled, so cancelling a stuck request task cannot interrupt an admitted write.
- The shutdown watcher no longer depends on the web server reaching its lifespan shutdown. If the workers have not started stopping within the server timeout plus 3 s it logs `web_server_shutdown_stalled` (open connections, running request tasks, bounded thread stacks), stops the market and research workers itself, then sets uvicorn's `force_exit` (the equivalent of a second Ctrl+C). Worker shutdown runs exactly once whichever path claims it; the other waits.
- If the process still has not exited 10 s after the workers stopped, and no protected operation is active and no worker is unconfirmed, it logs `process_exit_stalled` (with stacks) and ends itself from the inside, publishing outcome `forced` (launcher/stop exit code 2). Otherwise it declines and says so. Nothing is ever terminated from outside.
- A stalled web server is reported as outcome `forced`, never `graceful`. Existing acknowledgement files, status schema and exit codes are unchanged.
- Every shutdown stage is logged with `shutdown_elapsed_ms` (request, acknowledgement, drain, signal, lifespan reached, worker stages, outbound session close, process exit).
- `stop_portfolio_tracker.ps1` now distinguishes *not acknowledged*, *acknowledged and still draining (port listening)* and *ACKNOWLEDGED BUT STALLED (port released, process alive)*; exit codes are unchanged.
- Outbound HTTPS: this application never creates or closes an HTTP session; yfinance keeps a process-wide pooled session (`YfData`) that was never closed, consistent with the two CLOSE_WAIT sockets seen on the stalled process. `close_yahoo_sessions()` now closes an *existing* yfinance session at shutdown (it never creates one and makes no network request).
- The in-process exit decision is atomic (`LifecycleCoordinator.final_exit_cleared`): admission closed, no protected operation active, no outstanding issue, and both workers confirmed stopped; admission is refused for good once shutdown begins, so no protected write can race the exit. The yfinance session is not closed while a protected operation is active. Thread-stack diagnostics contain only `file:line function`, never values.
- `tests/run_isolated_regression.py` blocks external sockets instead of stubbing `httpx.get`/`httpx.post`, which had pre-empted the live-acceptance guard tests (six `test_ai5b4d2_guard` failures, an environment configuration problem, not an application defect); no guard, authorization or spending check was loosened.
- Tests: `tests/test_shutdown_watcher.py` (watcher fallback, claim-once, exit guard, configuration) and `tests/test_shutdown_integration.py` (the real application run as disposable, loopback-only, network-blocked instances: normal, hidden/detached, open WebSocket and keep-alive connections, active market refresh, active protected operation, stalled request task, stuck non-daemon thread, research worker, repeated cycles, unrelated processes, stop-script messaging).

## 2.3.1 — production release (release candidates `v2.3.1-rc1`, `v2.3.1-rc2`; rollback target `v2.3.0`)

Deployed to production on the media server on 2026-12-24 from commit `b7d7857` (tag `v2.3.1`); deployment record:

- Graceful stop of the hidden v2.3.0 instance with `stop_portfolio_tracker.ps1` (acknowledged, exited, port 8501 released; nothing force-terminated); OneDrive sync paused for the maintenance window; timestamped backup outside OneDrive (both databases via the online backup API, integrity ok and table counts identical, local data files, Statements, AI runtime records, SHA-256 manifest; the git-ignored `.env` was not copied because it is unchanged by this release).
- `dividend_mode_migration.py`: dry run found exactly the 11 expected `LEGACY_ZERO` holdings and no manual settings and wrote nothing; `--apply` converted those 11 to automatic; a second dry run found no eligible rows and a repeat apply changed nothing. Every other holdings column, the transactions, ESPP/history databases and contribution settings are byte-for-byte equal in content to the backup.
- Started with `Start Portfolio Tracker.bat` on port 8501: healthz ok, v2.3.1, automatic dividends resolve to non-zero income, Analysis/Insights/Health/HD history/Transactions render, HD transaction dialog shows the correct available balances (viewed only), exports download, market refresh worker running, no AI request, no transaction recorded.


HD sales and ESPP/DRIP reconciliation (offline development; zero provider requests):

- Replaced the generic-Sell rejection for HD with a specialized **Record HD Sale** dialog (Holdings *Sell HD* and Transactions *Record HD Sale*; desktop and mobile). Required: selling account (Merrill or Equate / Computershare), execution date, shares sold (exact Decimal, fractional), price per share and net proceeds; optional settlement date and itemized commission / exchange commission / payment / other fees. The dialog shows available shares, gross proceeds, total fees (gross - net), remaining account shares and remaining combined HD shares.
- A sale reduces only the selling account's custody and combined beneficial ownership exactly once; it is never a transfer. Overselling either account is refused. A sale dated on or before the account's latest documented balance checkpoint is refused so shares are never deducted twice. HD holdings are adjusted by the sale only when the holdings quantity is the combined beneficial quantity (or Merrill custody for a Merrill sale); a quantity matching neither blocks the sale.
- Proceeds are history only (destination `recorded`): never investable cash, never a contribution input. The $100 biweekly ESPP, 15% discount and regular contribution settings, the separate ESPP stream and Snowball exclusion are unchanged.
- Cost basis is never assumed: new sales start with `UNRESOLVED` sold-lot basis (no realized gain is claimed; remaining HD basis is flagged unverified in Holdings, Transactions, exports and AI context). *Reconcile basis* later attaches documented broker-reported or reconstructed basis (kept separate), reducing remaining basis exactly once.
- Atomic writes (ledger row, HD detail row, holdings, duplicate token in one `BEGIN IMMEDIATE` transaction); persistent submission tokens and an identical-sale guard prevent duplicates; statement imports that match a recorded sale are reconciled, ambiguous matches are never merged (custody is reported incomplete). Audit-preserving reversal restores holdings and custody; later activity blocks it.
- Recorded sales feed the custody roll-forward, HD history page, Analysis/Insights/Health, exports (CSV/Markdown/JSON) and AI context; saved AI assessments become outdated through the normal snapshot freshness rules. AI is never run automatically.
- Additive `hd_sale_details` table only (no transactions-table rebuild).

Final HD sales and reconciliation corrections:

- One **Record HD Transaction** dialog with seven types: ESPP purchase, Dividend reinvestment, Cash dividend, Transfer between accounts, Partial sale, Complete sale and Documented balance reconciliation. Sales need only account, execution date, shares, price and net proceeds; fees and remaining balances are calculated; settlement date, itemized fees and sold-lot basis are optional; *Use all available shares* (Sell All) and a confirmation preview are provided. Non-sale activity is stored in the additive `hd_account_events` table, is reversible with an audit trail, and feeds custody roll-forward without double counting.
- Explicit owner-confirmed full liquidation reconciles a documented fractional-precision residual (at most 0.0001 share): the original quantities are preserved and the residual is stored as a separate audited adjustment; larger leftovers and overselling stay blocked.
- A missing cost basis never blocks a sale. Unresolved remaining basis is labelled, cost basis / unrealized gain / return are withheld and excluded from totals (coverage is reported), and other calculations continue. An optional owner-entered remaining cost is supported. Full liquidation zeroes shares, value, cost basis and projected income while historical acquisition costs and dividends remain. Broker-reported and reconstructed realized gains are kept separate; `hd_basis.py` reconstructs basis independently from lot records and reports differences from the stored basis without overwriting either.
- Historical ESPP-acquired shares (lifetime) are distinguished from currently owned plan shares; silent clamping removed for HD. A liquidated HD keeps its ESPP stream ($100 biweekly, 15% discount, six-month purchases) in Analysis, Insights and Health and can be reopened; sale proceeds never become investable cash.
- Acceptance follow-up: dividend record date kept separately from the reinvestment date (and used for statement matching); remaining cost on unconfirmed fractional dust is withheld as unresolved instead of showing a fake loss; a later acquisition starts a fresh cost; recorded ESPP purchases / DRIPs feed lifetime ESPP and DRIP economics without double counting; the HD history reconciliation includes recorded activity and states the exact unexplained quantity; liquidated HD keeps its ESPP stream without being reported as a concentration; fractional shares are shown exactly in Transactions; the Streamlit rollback app no longer clamps HD's historical ESPP count; `dividend_mode_migration.py` (reversible) corrects legacy zero dividend overrides; reconstructed (not broker) is the default gain classification.
- Release-candidate review: the HD history reconciliation message now describes a documentation coverage gap (no acquisition record in the imported statements) rather than shares held, and states that ownership, value, income, cost basis and future purchases are unaffected; the Insights lifetime-return line says the same; committed HD tests use synthetic figures; `docs/V231_DEPLOYMENT_RUNBOOK.md` documents the production deployment and rollback.
- Release safety corrections: `Stop Portfolio Tracker.bat` / `stop_portfolio_tracker.ps1` stop a running (including hidden) instance through the existing cooperative shutdown request - it proves the listener is this checkout's application, lets protected database operations finish, waits for acknowledgement, exit and release of port 8501, never force-terminates anything and reports failures with distinct exit codes (verified on disposable instances, including the v2.3.0 launcher); the launcher treats such a stop as a normal graceful shutdown; `get_production_python.ps1` discovers and validates the launcher-created environment read-only; the dividend-migration rollback now requires the original row identity (rowid and ticker) to match, never hands a holding another's settings and does not overwrite newer dividend data.
- Test isolation: `PORTFOLIO_TRACKER_SKIP_DOTENV` stops the ambient production `.env` from leaking into the test suite (production configuration is neither read nor modified by tests).


## 2.3.0 — released 2026-12-23

Release summary: manual, snapshot-bound AI Analysis (three sequential, individually validated requests; fifteen sections; a recommendation for every holding; reconciled contribution recommendations with ESPP kept separate), shared presentation across Analysis, Insights and Health, assessment history and complete Markdown export, hardened Yahoo sector-data refresh, and release tooling (`release_config_check.py`). Deployed from `v2.3.0-rc1` (`17f0df4`) plus the `.gitignore` update; rollback target `8432f3e` (2.2.0). The launcher now restores the built-in PowerShell module path and skips Microsoft Store Python so the existing winget fallback installs a usable Python when none is registered. The per-phase entries below are the development record.

- Release candidate preparation (Phase 5C; offline, zero provider requests): hardened the manual-run Yahoo sector refresh (structured logging and a concise warning on failure; missing, expired, provider-confirmed-unavailable and temporarily-failed evidence are distinguished; expired evidence keeps its original receipt and is never shown as current; confirmed-unavailable funds such as AGG and TFLO are rechecked at most every 24 hours and failures after 5 minutes); added `release_config_check.py` (secret-free configuration check); rewrote the README and NiceGUI README for the finished feature set (phase notes moved to `docs/DEVELOPMENT_HISTORY_NOTES.md`); `docs/PHASE5C_RELEASE_CANDIDATE.md` records the data-compatibility audit, deployment procedure and rehearsed rollback.

- AI enhancement Phase 5B.6 (offline; zero provider requests): the Analysis, Insights and Health tabs now consume an accepted enhanced assessment directly through `portfolio_enhanced_presentation` (no legacy fields required; Insights scope exclusions kept); Analysis/Insights summaries use the same fund sector weights as the detailed views (the 0.00% versus 83.83% coverage contradiction); readable currency, percentage and label formatting (`-$169.46`, `$4.29`, `$9,176.47`, no raw identifiers) with stored values untouched; duplicate status text merged; a manual Run AI Analysis renews expired Yahoo sector receipts first (never AI); `docs/PHASE5B6_PRODUCTION_READINESS.md`.

- AI enhancement Phase 5B.5 attempt two (live; Segments A and B were accepted, C was never sent): the portfolio-changed guard compared live prices, so an ordinary background quote refresh between paid segments refused Segment C. The guard now uses a material revision (`input_revision(..., material=True)`: market movement and regenerated timestamps ignored; shares, cost, dividends, classification and contributions still count).

- AI structured-output contract (offline; no AI request): the strict schemas now enumerate every evidence identifier (shared enumerations, ticker-specific holding/allocation/candidate variants, per-section statuses, budget-aware allocation statuses) so an invented identifier is rejected by the schema itself; the redundant prompt lists were removed (Segment C worst case 90.0k characters); see `docs/AI_STRUCTURED_OUTPUT_CONTRACT_AUDIT.md`. Local validation is unchanged.

- AI enhancement Phase 5B.5 (one authorized complete live execution; Segment A consumed one paid request and was stopped by local validation because the model invented the evidence identifier `holding:<placeholder>` for the data-quality section; B and C were never sent): every segment prompt now lists the complete allowed evidence identifiers and forbids constructing or guessing one. Validation is unchanged; the invented identifier is still rejected and blocks publication.

- AI enhancement Phase 5B.4E.6 (offline; zero provider requests, no authorization armed): recorded the owner's digest-bound approval of correction C1 and published the one approved reviewed assessment through the normal validated persistence workflow (`portfolio_ai_publication.py`: eligibility that never extends expiration or overrides a material change, local replay of the original validated A/B payloads and the approved C with full current validation, exactly-once atomic persistence, provenance, honest execution records). The AI Analysis tab shows a concise reviewed-assessment notice with an expandable provenance panel (hashes, correction, rejection history, technical details); exports keep every provenance field. Display fixes: America/New_York times with EST/EDT (UTC kept internally), no duration wording when unavailable, rounded serialized Decimal/ESPP values, no raw fraction on milestone progress bars, escaped evidence identifiers, no empty "Latest analysis" box.

- AI enhancement Phase 5B.4D.1 (offline; no live request, no credits): private controlled authorization of segments A/B/C (`ONEMIN_AI_AUTHORIZED_SEGMENTS`, `ONEMIN_AI_CONTINUE_SNAPSHOT`) with an intentional-stop outcome distinct from failures, durable three-record admission protection with append-only outcomes, hardened integrity-bound checkpoints (creation time, full input binding, upstream binding, revalidation, expiry), restart-safe immutable snapshot continuation, accurate per-segment finish reasons and cost scoping, stronger blocking cross-segment checks, and an offline acceptance rehearsal. Single-button behaviour unchanged. See `docs/AI_ENHANCEMENT_PHASE5B4D1_COMPLETION.md`.

- AI enhancement Phase 5B.4D (offline; no live request): added the opt-in `segmented_sequential` strategy (three sequential, individually validated, strict-schema requests on one immutable snapshot, deterministic local assembly, durable admission ledger, bound checkpoints with explicit-authorization reuse), per-segment schemas/context/allowances/size limits, per-request diagnostics with credit-completeness reporting, and failure classification for HTTP 504/524, read/connect timeouts, DNS, schema/parameter rejection and more. `validate_enhanced` was refactored into shared validators without behaviour change. See `docs/AI_ENHANCEMENT_PHASE5B4D_COMPLETION.md`.

- AI enhancement Phase 5B.4A (offline; no live request, no credits): audited both 1min.AI APIs; added central model/transport configuration (`ai_model_config.py`), an OpenAI-compatible transport adapter (`onemin_openai_client.py`, Bearer auth, one POST, no retry/fallback), a strict JSON Schema generator derived from the validator constants (`portfolio_enhanced_schema.py`), transport-specific request-size limits with component diagnostics, usage/finish-reason parsing without fabricated credits, and optional read-only polling of unified-chat PROCESSING results. Production model selection, calculations and response validation are unchanged. See `docs/AI_ENHANCEMENT_PHASE5B4A_COMPLETION.md`.

- AI enhancement Phase 4A: replaced nested projection configuration text with side-by-side assumption tables; standardized fractional rates, currency signs/grouping, periods, purchase frequencies and scenario/strategy labels. Kept source/evidence identifiers unchanged, shared formatting across views and downloads, and organized full verification into appendices with exact-detail cross-references. Regenerated fictional reports are smaller without losing analytical or holding coverage. See [correction and validation](docs/AI_ENHANCEMENT_PHASE4A_COMPLETION.md). Presentation only; no formulas, prompts, contracts, live credits or production changes.

- AI enhancement Phase 4: added snapshot-bound overview, fifteen lazy analytical sections with navigation and persistent expansion state, complete holding filters/sorting/details, read-only scenario charts, historical selection and complete UTF-8 Markdown exports. Added allowlisted diagnostics and timing/failure/export events using existing logging/rotation. Preserved single manual execution, response/evidence validation, formulas and report/CSV contracts. Synthetic desktop/mobile screenshots and offline benchmarks are documented in [completion](docs/AI_ENHANCEMENT_PHASE4_COMPLETION.md). No live credits, deployment, production/8773 changes, dependency additions or enhancement Phase 5 work.

- AI enhancement Phase 3: added a concise, profile-aware fifteen-section contract with exact holding coverage, evidence-resolved numerical claims, confidence ceilings, independent primary/alternative allocation checks and truncation/completeness rejection. Both existing manual front ends use the enhanced shared boundary; prior saved contracts and Analysis/Insights/Health evidence remain supported. Strengthened captured-source read validation and late holding/profile publication guards. Offline fixtures, benchmarks and a fictional response are documented in [completion](docs/AI_ENHANCEMENT_PHASE3_COMPLETION.md). No live credits, formula/provider/model changes, deployment, new dependencies or enhancement Phase 4 presentation work.

- AI enhancement Phase 2: added independent hypothetical market/employer/income/duration stress tests, a separate capital/dividend/ESPP projection ledger, contribution/DRIP comparisons, absolute income milestones and cent-accurate allocation validation. Shared reports/snapshots and bounded Phase 1 context include results, assumptions and coverage. Preserved legacy Snowball/Health/history, privacy, all holdings, provider/model, manual execution and request limits; moved freshness preparation to workers with serialized rendering. Synthetic financial reference tests and offline benchmarks are documented in [completion](docs/AI_ENHANCEMENT_PHASE2_COMPLETION.md). No live credits, production changes or Phase 3 work.

- AI enhancement Phase 1A: added persistent, validated Investor Profile settings in NiceGUI, shared Streamlit/report/AI context, synchronized existing ESPP fields and profile-aware assessment freshness. Strengthened spaced Windows/UNC/Linux/file URI path filtering, quoted credentials and embedded private identifiers; preserved final outbound prompt sanitation, manual-only AI and previous successful reports. No personal defaults, deployment or live credits. See [completion report](docs/AI_ENHANCEMENT_PHASE1A_COMPLETION.md).

- Enhanced AI analysis Phase 1: audit existing integration, retain every supplied holding, capture allowlisted report history/ESPP/dividend/fundamental/Snowball/projection context before compaction, serialize it through both shared front-end paths, distinguish cached commentary eligibility from Yahoo facts, and disclose optional reductions. Filter embedded identifiers and custody attachments. Preserve manual single-request execution, provider/model, independent evidence contracts and financial formulas. Add offline context/privacy/request-budget regression coverage and synthetic benchmarks; later enhancement phases await review.

- Phase 5C live-test correction: preserve explicit HD holding quantity scope in immutable snapshots and exports. Independently validate already-combined holdings against complete Merrill/Equate reconciliation instead of treating them as Merrill-only. Keep original quantities, basis, prices and Health formulas unchanged; retain rejection of missing, inconsistent or forged reconciliation.

- Phase 5B.3: fixed newer-suspension precedence over old declarations; added deterministic program events, linked cancellations/corrections, separate pending/paid income, expired-suspension safeguards and independent chronological validation. Preserved captured event summaries in saved reports and validated tied income leaders. Production research/adjustments stay disabled. See `docs/AI_PHASE5B3_COMPLETION.md`.

- Phase 5B.2: historical cutoff protection, immutable original/effective snapshots, strict source precedence, independent validation, shared Analysis/Insights/Health publication and local sale/expiry fallback. Both production flags remain disabled; undated Yahoo disagreements stay review only. See `docs/AI_PHASE5B2_COMPLETION.md`.

- Phase 5B.1: reviewed issuer HTML/embedded JSON and spatial PDF adapters, normalized distribution events, research-only historical arithmetic, conservative Yahoo comparisons, denominator-specific coverage and identifier-based local exposure. Nine reference securities verified live; partial fund safeguards retained. SEC access, production activation and researched calculation corrections remain disabled. See `docs/AI_PHASE5B1_COMPLETION.md`.

- Phase 5A.2: recompute historical comparisons, eligibility and derived coverage; separate captured research audit from current UI/export views; validate reviewed source configuration; add explicit public-only readiness diagnostics and iShares holdings/allocation CSV parsing. Limited issuer metrics verified live; SEC live testing remains pending identification configuration. Production research, paid search and corrections remain disabled. See `docs/AI_PHASE5A2_COMPLETION.md`.

- Phase 5A.1: central financial validation, current eligibility for historical/cache evidence, precise comparison tolerances, review-only source disagreements, safe dividend/holdings handling, and deterministic lifecycle test acknowledgment. Live research remains disabled. See `docs/AI_PHASE5A1_COMPLETION.md`.

- Phase 5A: added opt-in application-managed public research, approved JSON/CSV/SEC adapters, Decimal verification, dated provenance, immutable sidecar history, cache review policies and review-only conflicts. Research joins the existing single manual assessment; native provider search remains disabled. No live credits, source activation, financial corrections or Health formula changes. See docs/AI_PHASE5A_COMPLETION.md and docs/AI_RESEARCH_POLICY.md for capabilities, simulations and limitations.

- Phase 4: integrated every Portfolio Health section into the existing single global manual AI request using schema 1.4, shared snapshot-bound evidence and controlled local explanations. No live research, additional buttons, automatic execution, provider changes or financial-record writes were introduced.
- Independently reconstruct all seven Health components, established weighted overall score, summary leaders, methodology weights, rankings, alerts, disclosures and data-quality inputs. Separate mathematical accuracy, data coverage, tracker scores and AI freshness; preserve original evidence and legacy-safe read/export behavior.
- Corrected the Phase 3A empty-limitations false warning after accepted interpretations and the Health tie discrepancy caused by canonical versus alphabetized score-key order. Rankings use two-decimal scores, canonical ties and equivalent non-overlapping cutoff selections; all-equal scores have no relative labels. Scoring formulas, weights and display precision are unchanged.
- Added synthetic Health calculation/evidence/storage regressions, actual Chromium desktop/mobile/edit/sale/reversal/export checks and offline Phase 3A comparisons. Formula audit, limitations and verification outcomes are documented in docs/AI_PHASE4_COMPLETION.md. Historical Phase 3/3A exclusions below describe those earlier phases.

- Phase 3A: closed the Insights uncertainty-language bypass; free prose no longer becomes accepted financial interpretation or limitation merely by containing missing/incomplete/unavailable keywords.
- Added a controlled catalog of evidence-backed relationships with local financial comparisons, severity/coverage gates and readable deterministic explanations. The existing single manual request uses schema 1.3; valid Analysis and sibling findings survive optional Insights rejection.
- Revalidate saved Insights on read and export, preserve original snapshot/history rows, retain verified legacy numeric facts separately from interpretations, and hide technical references behind expandable details. Added fabricated-claim regressions, synthetic browser/export checks and Phase 3 benchmark comparisons in docs/AI_PHASE3A_COMPLETION.md. Health scoring and its ranking tie defect remain unchanged.

- Phase 3: integrated the three approved Insights sections into the existing single manual Analysis request, with shared read-only presentation and separate mathematical verification, data coverage and saved-AI freshness.
- Added independent Insights totals, yield, allocation category, concentration and fund completeness checks using captured beneficial source quantities; preserved missing dividend evidence rather than manufacturing confirmed zero distributions.
- Extended the response contract to schema 1.2 with grouped verified Insights evidence, exact numeric claims and isolated optional-section rejection; legacy 1.0/1.1 records remain readable. Fund information count/value coverage is distinct from resolved underlying exposure. No storage schema change, live research or automatic AI execution was added.
- Added synthetic regression/browser checks and complete-request Phase 2A comparisons, documented in docs/AI_PHASE3_COMPLETION.md. Health AI and its existing ranking tie defect remain Phase 4 backlog.

- Phase 2A: corrected direct-sector finding routing and reconciled complete expected/actual category unions across sector, asset, economic and income allocation, detecting missing and duplicate records independently of aggregate totals.
- Separated current mathematical verification from AI freshness and direct/fund/overlap coverage; added independent coverage denominators, unresolved exposure and signed classification impact indicators while preserving baseline accounting and excluded sections.
- Preserved legacy sector amount IDs with explicit corrected destinations, complete local reports and lossless compact AI failure reporting. Added synthetic sector fault/browser fixtures and before/after request benchmarks; local verification never requires a paid request.

- Phase 2: integrated independent verification and saved AI interpretation into the five approved Portfolio Analysis sections; preserved baseline calculations and excluded Concentration/ESPP, Contribution Allocation and Yahoo context interfaces.
- Added a typed read-only Analysis presentation service, captured evidence references, validated fund weight provenance and separate classification/look-through comparisons. Income evidence uses security-appropriate limitations; unsupported return assumptions cannot produce numerical scenarios.
- Extended the locally validated response to schema 1.1 while retaining legacy 1.0 records. Successful global manual runs refresh approved inline views; failures preserve prior findings, and saved revisions propagate without paid requests. Insights and Health AI presentation remain excluded.
- Added Phase 2 production-payload, projection/evidence, browser and offline request-size regressions. Search remains disabled, provider/model/account research capabilities remain explicitly limited, and version stays 2.3.0 under development.

- Phase 1A: replaced blanket HD historical validation exclusions with independent current reconciliation and metric-specific known/complete-basis checks; retained custody detail, beneficial exposure and Snowball exclusions.
- Preserved explicit zero dividends over stale positive estimates in validation and NiceGUI preparation; added source category-sum checks and Health identifier compatibility.
- Updated rendered freshness warnings immediately after manual success using shared fingerprints, restored visible saved reports after rerender, and included research, look-through and transaction evidence in material change detection.
- Compacted AI validation evidence with complete failure preservation, grouped limitations and full local reports; measured complete final prompts, estimated tokens, output size, model and duration. Added synthetic production-payload/browser tests and offline before/after benchmarks in docs/AI_PHASE1A_COMPLETION.md.

- Expanded recursive `/data/` privacy exclusions for private SQLite databases, migration backups and auxiliary files; preserved local databases and sanitized export fixtures, and documented the previously committed database history without rewriting it.
- Phase 1: moved Run AI Analysis into the global responsive toolbar beside Refresh Data; retained AI settings and saved-report controls.
- Added manual-only shared execution admission, captured financial snapshots, stable/material fingerprints, independent Decimal validation and structured response safeguards over the existing compact 1min.AI path.
- Added backward-compatible metadata and result history with verified SQLite migration backup; preserved legacy reports and the last success after failures.
- Added synthetic mocked-provider regressions and isolated default-database regression execution. No live AI request or production database migration is part of validation.
- Documented provider search/schema limitations, data ownership, formulas, tolerances, privacy, freshness, credit safeguards and future integration boundaries in docs/AI_PHASE1_ARCHITECTURE.md.
- Live external research remains planned for a subsequent phase. Existing Yahoo, transactions, contributions and Snowball methodology are retained.

## 2.2.0

- Fixed the Windows startup regression harness: test-owned kernel job cleanup,
  explicit root/child handshake, creation-time diagnostics, bounded cleanup, and
  original-exception preservation. Fixture code executes from memory to avoid
  executable temporary-script lifetime; production launcher behavior is unchanged.
- Added isolated TEST MODE startup with automatic nonproduction port selection,
  marked temporary databases, restart/reset support and blocked production SQLite,
  external provider requests and background workers.
- Added test-only Playwright coverage of real NiceGUI sales, reversals, exports,
  empty portfolios and automatic recalculation without production dependencies.
- Fixed the empty Analysis snapshot's missing projection note, discovered by
  browser validation after all investments were sold. Projection assumptions and
  financial calculations are unchanged.
- Updated release validation evidence and manual test instructions in the Phase
  1H report; version remains 2.2.0.

- Fixed closed positions being counted as active investments or named as the
  largest holding. Shared positive-share eligibility includes fractional shares
  and does not depend on market pricing; unsupported largest rankings show N/A.
- Applied current-position filtering to shared analysis, Health, Insights,
  Snowball, research eligibility/scheduling, AI/report holdings, CSV, and the
  Streamlit calculation fallback, preserving HD beneficial reconciliation.
- Preserved closed editor rows and stable identities for manual reopening and
  safe full-sale reversal. Adding a closed ticker through the add service reuses
  its original row; duplicate closed-ticker grid additions are rejected.
- Preserved historical sale records, realized results, statements, and snapshots;
  empty current portfolios retain zero valuation and usable editing/history.
- Recalculate committed quantity changes during partial market-data outages
  rather than retaining a pre-sale metric frame.
- Added isolated behavioral closed-position regressions and a disposable manual
  NiceGUI smoke harness. Phase 1G browser validation was environment-blocked; Phase 1H uses isolated
  Playwright. See `PHASE_1H_RELEASE_READINESS.md` for current release evidence.

- Added persistent stock sale transactions with decimal-safe average-cost
  estimates, full and fractional position sales, sale proceeds, and safe
  transaction reversal.
- Simplified sales to four fields: ticker, shares sold, sale price, and actual
  proceeds. Stock selections are available from Holdings or Transactions.
- Removed active cash management and cash-inclusive portfolio valuation. Sale
  proceeds remain historical transaction data and do not increase tracked cash.
- Fixed transaction reversal safety: reversals now verify stable holding
  identity, post-sale shares, post-sale basis, and subsequent dependent
  activity before an atomic reversal.
- Fixed full-sale detection to include an actual shares-sold quantity equal to
  all owned shares without requiring a separate checkbox.
- Centralized sale preview and commit calculations in
  `portfolio_transactions.calculate_sale()`, with shared validation for
  full-sale basis reconciliation, positive prices, negative values, nonfinite
  inputs, and zero-basis returns.
- Preserved signed proceeds adjustments and historical fee data for legacy
  compatibility. New sales do not expose brokerage fee or cash controls.
- Added persisted submission idempotency and an SQLite online backup and
  integrity-check migration workflow.
- Completed Transactions filtering for ticker, type, year/date range, status,
  sorting/pagination, notes and proceeds accounting fields.
- Added a NiceGUI Transactions tab and Sell actions for eligible holdings.
  Home Depot remains excluded from generic sales because of the specialized
  ESPP/DRIP reconciliation workflow.
- Added automatic migration and an isolated migration backup for transaction
  and available-cash tables.
- Fixed legacy database migration ordering: missing transaction columns are
  now added before submission indexes are created, and the original NOT NULL
  realized-return constraint is rebuilt safely with legacy records preserved.
- Added collision-resistant, integrity-verified SQLite online backups before
  required migrations, with rollback-safe table rebuilds.
- Added a shared securities-only valuation module for securities value,
  remaining cost basis, unrealized gain, and securities income yield.
- Updated live snapshots, exports, AI context, NiceGUI and Streamlit fallback
  totals to exclude retained or legacy cash. Legacy cash records remain
  preserved but excluded from current calculations.
- Allowed valid zero-value live snapshots after a final position is sold and
  updated snapshot documentation for the securities-only portfolio model.
- Consolidated Holdings Sell and Transactions Record Sale into one shared
  dialog implementation with stable holding selectors, selection-change reset,
  frozen sale dates, and shared submission/recalculation behavior.
- Recalculated stored holdings derived values after sales, reversals, and
  manual quantity/basis changes. Stale market_value and annualized_income
  aggregates no longer override shares or per-share dividend information.
- Fixed the Phase 1C callback regression in Holdings saving: Save Holdings now
  creates an independent submission token and never references the Sell dialog
  scope.
- Stabilized sale submission tokens across repeated confirmation retries and
  database-commit/UI-refresh failures. Submission tokens are bound to exact sale
  details and changed or separate sales receive new tokens.

## 2.1.2

- Added structured shutdown-stage events for request detection and
  acknowledgement, protected-operation drain, worker stops, application
  shutdown signaling, and final process exit. Added the application/version
  startup record. Active operation names and elapsed times are recorded
  without portfolio contents or credentials.
- Bounded protected-operation draining, market-worker joins, and research
  worker termination; idle workers can now be woken promptly. Protected
  database writes remain tracked through completion if their caller is
  cancelled. Batched Yahoo price downloads now use an explicit 10-second
  request timeout where the provider API supports it.
- Added distinct launcher outcomes for graceful shutdown, confirmed forced
  termination, startup/runtime failure, and unconfirmed process-tree
  termination. The launcher checks force-termination status and waits for the
  owned process tree to exit. Observed process identities include creation
  times to avoid acting on recycled PIDs; worker outcomes are communicated in
  an invocation-specific status file. A confirmed forced research-worker stop
  maps to exit 2, while an unconfirmed worker stop maps to exit 3. Startup
  cleanup that cannot confirm process-tree termination also maps to exit 3.
  These corrections complete the 2.1.2 patch; the version remains unchanged.
- The reported multi-day shutdown delay was not reproduced. The changes improve
  observability and enforce bounded shutdown; they do not establish which
  shutdown stage caused the reported delay.

## 2.1.1

- Added the missing 240x240 Apple touch-icon aliases using the existing PNG.
- Added shared application name/version metadata and discreet version display
  in NiceGUI and the Streamlit fallback, including startup logging.
- Narrowed handling of the exact Windows Proactor socket-shutdown
  `ConnectionResetError` (WinError 10054): diagnostic endpoint/protocol evidence
  is retained and only that traceback is omitted. The originating connection
  and underlying reset cause remain unconfirmed; this is a logging change, not
  a connection fix.

## 2.1.0 — historical baseline

Represents the accumulated NiceGUI features and operational improvements before
this patch. This baseline is recorded now for versioning context, not as a
previously published GitHub release.

## 2.0 — historical milestone

NiceGUI production-generation milestone. Recorded now as historical product
context; it was not a previously published GitHub release.

## 1.x — historical generation

Original Streamlit generation. Recorded now as historical product context; it
was not a previously published GitHub release.

## Versioning convention

- **PATCH** (`2.1.x`): compatible fixes and polish.
- **MINOR** (`2.x.0`): compatible new functionality.
- **MAJOR** (`x.0.0`): a deliberate new product generation or breaking
  compatibility changes.

Increment once per intentional release. Do not increment automatically for
each commit or startup.
