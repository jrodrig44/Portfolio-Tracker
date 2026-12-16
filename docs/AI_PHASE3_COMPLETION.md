# v2.3.0 Phase 3 — Insights integration

Historical implementation report: subsequent independent review found an uncertainty-language narrative bypass and loss of useful interpretation. The [Phase 3A correction report](AI_PHASE3A_COMPLETION.md) supersedes this report's narrative-safety and saved-prose handling descriptions; the original measurements below remain the Phase 3 baseline.

Status: implementation available for independent review; version remains **2.3.0 under development**. No commit or push was performed. All validation used synthetic data and mocked providers, with zero live AI requests and no production database changes.

## 1. Implementation summary

The existing single manual toolbar request now supplies both Analysis and the three approved Insights sections: allocation/diversification, yield/income, and fund look-through/completeness. Existing layout and deterministic tables remain in place. Current independent calculation status, data coverage and saved assessment freshness are displayed separately. Contribution observations and the excluded Analysis sections retain their behavior.

## 2. Architecture

The flow remains toolbar click → immutable captured inputs/output snapshot → independent Decimal validation → compact shared context/evidence → one existing provider call → local response validation → existing atomic snapshot/history persistence. A new read-only Insights service builds the shared `AnalysisPresentation` and `AnalysisSection` models and uses the existing safe text/table renderer. Rendering and refresh never execute AI. The current calculation report is rebuilt independently of saved commentary.

## 3. Files added

- `portfolio_insights_validation.py`: independent Insights arithmetic and separately scoped fund information coverage.
- `portfolio_insights_evidence.py`: grouped verified metric references, exact numeric claim validation and optional-section isolation.
- `nicegui_app/services/insights_intelligence.py`: current calculation/saved assessment presentation.
- `tests/test_insights_intelligence.py`: 30 new focused behavioral tests, including parameterized fault scenarios.
- `tests/browser_insights_intelligence.py`: actual synthetic NiceGUI manual execution, sale/reversal, failure, session, mobile and restart workflow.
- `tests/browser_insights_faults.py`: actual category fault, residual/denominator and Holdings grid edit checks.
- `tests/benchmark_phase3.py`: full prompt replay against Git baseline `ad79013`.
- `docs/AI_PHASE3_BENCHMARK.json` and this report: sanitized reproducible measurements and review evidence.

## 4. Files modified

`portfolio_export.py`, `portfolio_validation.py`, `portfolio_ai.py`, `portfolio_ai_response.py`, `portfolio_category_validation.py`, `nicegui_app/main.py`, `nicegui_app/analysis_intelligence_ui.py`, `nicegui_app/services/integrated_ai.py`, `tests/manual_closed_positions.py`, `.gitignore`, `README.md`, `nicegui_app/README.md`, and `CHANGELOG.md`.

The Phase 2A helper received an explanatory comment distinguishing resolved exposure from information coverage; its behavior was preserved. Existing regression tests were not weakened or rewritten.

## 5. Allocation validation

Independent beneficial share/price arithmetic and existing Phase 2A category reconciliation cover portfolio market value, custody weights, economic categories, direct sectors and classification completeness. The actual Insights allocation table additionally receives complete category-union checks for amounts, percentages, missing/duplicate/unsupported records and its own display taxonomy (ETF/Fund, Stock, REIT, Bond/Fixed Income, Cash/Cash Equivalent, Other/Unassigned). Largest holding and concentration outputs are checked against independent beneficial values. Direct and underlying exposure remain separate; overlap is not inferred from sectors. HD is included through current reconciled Merrill plus Equate exposure, without adding historical transfers, sales or DRIP shares.

## 6. Yield and income validation

Checks cover annual and monthly income, weighted yield, highest/lowest positive yield, extreme-yield ticker association, yield spread, largest income contributor and weight, top-three income concentration, existing holding income fractions and category income. Yield ties accept a supported tied leader. Explicit annual zero is authoritative; effective and estimated distributions fill missing earlier inputs. Display-preparation zero is no longer promoted into source evidence when every captured distribution input is missing. Missing evidence produces UNVERIFIABLE rather than confirmed zero.

Dividend frequency, historical growth, variability and sustainability require additional source history; no such facts are invented. Existing deterministic income classifications/scores remain tracker heuristics and are not authenticated external dividend research. The presenter avoids routing unrelated custody gain/basis checks into Insights income verification.

## 7. Fund look-through validation

Existing trusted Yahoo cache provenance, explicit fraction/percent units, timezone-aware receipt timestamps, nonnegative finite weights and supported totals remain required. Missing/stale/invalid weights cannot establish current resolved exposure. Incomplete weights retain their residual; they are not expanded to 100%. Existing category union/source-membership checks prevent missing and duplicate underlying exposure from disappearing inside aggregate totals.

The four displayed measurements are distinct:

| Measurement | Numerator | Denominator |
| --- | --- | --- |
| Fund count with information | Eligible active funds with current valid sector metadata | Eligible active fund count |
| Eligible fund value with information | Entire value of funds with current valid metadata | All eligible fund market value |
| Portfolio value with fund information | Entire value of funds with current valid metadata | Independent total beneficial securities value |
| Resolved underlying fund exposure | Fund value multiplied by each resolved sector weight | All eligible fund market value |

Example: a $1,000 ETF in a $2,000 portfolio, with 60% Technology and 20% Energy weights, has 100% count/information-value coverage, 50% portfolio information coverage, 80% resolved underlying coverage and $200 unresolved value. It is counted once. Missing valuations prevent unsupported exact value percentages. With no eligible funds, the fund denominator is not applicable. Sector data never proves that a fund owns HD/NVDA, confirms security overlap, or proves zero overlap.

## 8. Independent calculation methodology

The existing validator supplies detached Decimal source rows, including reconciled beneficial HD quantities. Insights arithmetic uses those rows, not application totals or another call to the display engine. Currency tolerance remains $0.01, percentages 0.01 percentage point and share quantities 1e-8. Category definitions are shared; arithmetic is independently performed. Confirmed failures retain application value, independent value, difference, tolerance and explanation. Calculation failures, coverage limitations and assessment age have independent presentation axes.

## 9. AI response schema

Schema **1.2** retains the three reserved `portfolio_insights` string keys and adds optional `insights_findings`. A numeric finding specifies `finding_id`, `section`, `observation`, `evidence_id`, `metric`, `value` and optional `limitations`. Verified metrics share one source record per Insights section, rather than repeating provenance per number. Only matching independently verified metric values are accepted. The rendered observation uses the source-owned metric label; model prose cannot add numeric facts to it.

Free commentary is conservatively limited to evidence limitations. Unsupported numbers, unknown ticker/source references, ownership/overlap/dividend assertions, source URLs, executable content, invalid references and malformed optional content are withheld with a section warning. An invalid Insights section/finding does not discard valid Analysis or valid sibling Insights content. Contradictory numeric values cannot pass exact evidence matching. Strict top-level snapshot association and existing Analysis validation remain in force; malformed whole JSON or invalid Analysis still fails the request and preserves the prior success.

## 10. UI integration

Only the three existing approved Insights expansions receive read-only child containers. The global **Run AI Analysis** remains beside **Refresh Data**; no additional Insights execution button exists. Existing observations/tables and Contribution observations remain. The shared renderer shows current Math status, saved timestamp/freshness, accepted observations, coverage/residuals, visible failures, and an expandable independent verification table. Optional presentation errors leave the existing deterministic view available and log only the error type.

## 11. Freshness and coverage

Current/Market movement/Outdated/Unknown fingerprint semantics are reused. No saved assessment displays Not yet analyzed. Holdings edits, dividend/classification changes, sales, closures/reopening and transaction/research/fund context changes are material; quote-only movement has its existing separate state. Saved observations remain reference material when not current. Current financial values and verification do not depend on AI age. Late responses retain their captured fingerprint. The UI stores the revision actually rendered, so a concurrent save during an await remains detectable on the next read-only refresh.

## 12. Persistence and compatibility

Existing snapshot metadata/history JSON stores the additional fields; no schema migration was added. Existing atomic success persistence, request admission, failed-request preservation and restart behavior remain. Schemas 1.0/1.1 and missing optional Insights fields remain readable. Pre-Phase-3 Insights strings are not promoted to validated inline findings; their original saved report remains accessible. A partial new response stores accepted content plus explicit rejection diagnostics; it does not relabel older section content with a new snapshot fingerprint.

## 13. Payload benchmarks against Phase 2A

`python -m tests.benchmark_phase3` replays complete assembled prompts, with the reviewed `ad79013` AI/schema/validator code as the Phase 2A baseline. Identical synthetic holdings and equivalent failures are used; Phase 3 additionally injects an Insights-specific annual-income failure in failure-heavy cases. Every response is a local fake. Tokens are estimates `ceil(chars/4)`, not provider usage or credit claims. Full machine-readable results are in [AI_PHASE3_BENCHMARK.json](AI_PHASE3_BENCHMARK.json).

| Scenario | Holdings | Phase 2A chars / tokens | Phase 3 chars / tokens | Change | Failures retained: 2A → 3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 11 | 14,162 / 3,541 | 16,379 / 4,095 | +2,217 / 15.65% | 0/0 → 0/0 |
| Failure-heavy | 11 | 16,262 / 4,066 | 18,626 / 4,657 | +2,364 / 14.54% | 12/12 → 13/13 |
| Large | 110 | 37,887 / 9,472 | 40,261 / 10,066 | +2,374 / 6.27% | 111/111 → 112/112 |

All scenarios retain nine grouped limitations, zero actionable warnings, one fake provider call per measured version and zero live requests. Shared per-section evidence reduced the initial ungrouped Insights overhead by approximately 5,000 characters. Additional validated scope increases final request size; no savings over Phase 2A or actual provider credits are claimed. Existing request budget rejection remains in place rather than removing financial failures.

## 14. Financial failure retention

The complete local report persists unchanged beside accepted AI commentary. Compact reporting retains every FAIL/WARNING, including Insights discrepancies, and groups only equivalent evidence limitations. Benchmarks explicitly count local versus transmitted failures. Actual browser faults confirmed that incorrect direct-sector values and a missing Energy record remain visible in Insights even with partial fund coverage and without running AI.

## 15. New regression tests

Thirty new focused tests cover independent math without AI, incorrect totals/yields/concentration/categories, missing/duplicate/unsupported exposure, exact numeric claims, malformed siblings, unsupported references/claims, legacy compatibility, stale/late results, market movement, input immutability, sales/closures/reopening inputs, missing dividends, empty/single portfolios, HD beneficial income, complete/partial/missing/stale/invalid-unit fund evidence, residuals and distinct denominators. Existing integrated execution/storage, timeout/admission, sales/reversal/reopening, Analysis, export and Health suites remain part of full discovery. Browser scripts are additional execution checks, not included in unittest counts.

## 16. Complete regression suite

The prior baseline was 811 tests. An intermediate full run passed **839/839** after the first 28 additions. Final full-run verification is recorded after the final two compatibility/ticker tests below. The isolated runner redirects implicit production SQLite paths to temporary fixtures, disables project dotenv loading and blocks live HTTP. The only initial baseline regression was a legacy template adaptation containing an empty new optional field; compatibility was fixed without weakening its test.

Final run: **841 tests passed in 166.429 seconds** (811 baseline + 30 new tests), with no failures or errors. The focused 30-test Insights suite also passed independently.

## 17. Desktop and mobile browser results

Actual headless Chromium exercised the production NiceGUI UI on explicitly isolated loopback fixtures with fake AI. Completed checks: startup; one adjacent global button; no automatic requests on navigation/Refresh Data; one manual request updating Analysis and all three Insights contexts; visible incomplete coverage and financial faults; actual Holdings grid edit/Save; partial sale; reversal; stale warnings with current math; provider-failure preservation; light/dark themes; 1440px desktop and 390px mobile; 44px toolbar control and no horizontal page overflow; functional Health, Holdings, Transactions and Analysis navigation. Recorded page/console errors were zero for the main workflow; the fault fixture recorded zero page errors.

Artifacts are ignored under `validation/phase3-browser/`: `desktop.png`, `mobile.png`, `wrong-sector.png`, `results.json`, `faults.json`, `restart.json`. Initial test-only selector mistakes (drawer versus primary tab and sale controls) were corrected, and the complete workflows were rerun successfully. Full sale and position reopening were covered by automated input/lifecycle regression tests, not newly repeated as interactive browser actions; these are not claimed as executed browser checks. No live provider/research/browser authentication check was performed.

## 18. Restart and cross-session results

A second independent browser session received the saved Insights revision through the existing read-only refresh timer, without an additional fake provider request. Gracefully stopping and starting a fresh synthetic app process with the same marked temporary root restored saved Insights, Outdated association and current verification; the reset fake-provider request counter remained zero. Synthetic partial sale followed by reversal changed transaction evidence, preserving the appropriate outdated association even when quantities returned to their earlier values.

## 19. Security and privacy

No new provider, credentials, dependency or live research path was introduced. Snapshot filtering still excludes private notes, identifiers, paths and credentials. Model text uses safe labels, never executable HTML/code or trusted generated citations. Numeric observations require source-owned references; source URLs cannot authenticate facts. Test fixtures use temporary databases, and private production SQLite files remain untracked/ignored recursively. `git ls-files data` found no tracked SQLite databases; ignore probes confirmed nested databases, migration backups and browser artifacts are excluded. No commit, push, production migration or production data edit occurred.

## 20. Comments, docs and final checks

New modules/public functions document independent arithmetic, missing versus zero distributions, beneficial exposure, fund denominator separation, metadata TTL/units/residuals, exact-claim validation, optional-section isolation and legacy handling. Phase 2A category/normalization comments were reviewed; the fund resolved-value numerator received a clarification without changing behavior. README files and the existing 2.3.0 changelog entry now describe Insights and defer Health appropriately. Python compilation, root PowerShell parsing, `git diff --check`, documentation consistency, repository status and privacy exclusions were checked. Harmless Git LF/CRLF conversion warnings do not indicate whitespace errors.

## 21. Known limitations

No live web search/retrieval, issuer fund holdings, complete dividend history, alternative supported long-term returns, provider-enforced schema, actual token/credit usage or automatic research is available. Fund evidence is cached sector-level data and may be absent/stale. AI prose is deliberately conservative; unsupported otherwise-plausible assertions are withheld. Full reports remain available even when optional Insights content is rejected. Existing deterministic observations/classifications are not upgraded to authenticated research. No unsupported security overlap, dividend safety or future-performance conclusion is presented as verified.

## 22. Outstanding defects

The previously documented **Health strongest/weakest ranking tie defect remains unchanged and deferred to Phase 4**. Health formulas, weights/ranking, Contribution Allocation, Concentration/ESPP, Yahoo intelligence/supplemental scheduling, Snowball and transaction/ESPP accounting were outside scope. No Phase 3 production-data or live-provider validation was attempted.

## 23. Phase 4 readiness

The shared immutable snapshot, independent validation, scoped optional results, evidence references, freshness, atomic storage/history and safe presenter are available for a later Health integration. Phase 4 must separately address the Health ranking tie defect and define/test its approved math and evidence scope. Live research would require an independently designed verified retrieval/provenance path; Phase 3 does not enable or imply one.
