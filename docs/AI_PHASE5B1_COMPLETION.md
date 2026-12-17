# Phase 5B.1 completion and review report

**Portfolio Tracker 2.3.0 remains under development.** This is research-only expansion, not Phase 5B.2 or 5C. Production research is disabled. Yahoo remains the primary provider. No researched correction, Health formula, transaction/ESPP accounting, Snowball calculation, provider/model setting or production database was changed. No commit or push was made.

## 1. Implementation summary and baseline review

Reviewed commit `2bcb862367a8991af77c0607b0775515f1b6416d`, the Phase 5A/5A.1/5A.2 completion reports, policy, adapters, diagnostics, persistence, evidence validation, comparisons, compact AI representation, dynamic planner and regression/browser harnesses. The previous reported suite was 1,159 passing tests.

Implemented deterministic original-issuer extraction, normalized cash distribution components, research-only historical arithmetic, conservative Yahoo comparison/coverage/exposure helpers, compact history evidence and controlled public diagnostics. Existing manual orchestration and disabled activation boundary remain intact. The reference symbols occur only in reviewed catalogs, tests and diagnostics; production still discovers active holdings dynamically.

## 2–3. New adapters and existing adapter improvements

| Adapter | Source family / admitted measurements | Main rejection gates |
|---|---|---|
| `issuer_dividends_html` | Reviewed named issuer tables: HD, APLE and issuer-delegated O tool; distribution events and applicable explicit latest declaration/frequency | Exact reviewed URL, document identity/title or reviewed issuer table summary, exact headers, dates, USD amount grammar, company accordion scope, no nested/spanning financial cells; mobile duplicates excluded |
| `issuer_declaration_html` | Reviewed release sentence grammar; NVIDIA declaration, per-share amount and explicit quarterly cadence | Unique sentence, issuer/ticker mapping, named publication date, currency/per-share units; no financial statement table inference |
| `issuer_cash_release_html` | Gladstone-style named common-stock cash table | Exact common-stock caption, release date, named date/value columns, dollar markers, quarterly arithmetic; senior-common/preferred tables excluded |
| `ishares_product_html` | Official embedded JSON components; distribution history, effective duration, weighted maturity and issuer SEC yield | Product ID/ticker/currency, in-document CUSIP, reviewed fund name, unique components/columns, aligned arrays, dates, units and financial labels |
| `jpm_factsheet_pdf` | JPMorgan fact-sheet family; dated annual expense ratio and 30-day SEC yield | Exact original PDF path, bounded bytes/pages, header fund/ticker/date, spatially labelled CUSIP, aligned percent-unit expense cells, gross/net equality, explicit yield date/value columns |

All adapters accept new reviewed instrument/path mappings using the same source formats. No ticker-specific calculation branch was added. The source catalog contains twelve reviewed sources; the default example retains its old three enabled iShares entries and adds nine new entries disabled. The expanded catalog is for explicitly executed isolated diagnostics and is not installed into private configuration.

The original iShares CSV adapters and exclusions are preserved. A diagnostic now explains missing identifiers, cash/derivative/unsupported instruments and disclosed rounded weights. Transport accepts reviewed HTML/PDF types while retaining HTTPS, exact allowlists, safe redirect rejection, pinned public DNS/TLS, no environment credentials/cookies, bounded bodies, request/deadline limits and source-specific rate/timeout policies. Home Depot, Apple and JPMorgan use ten-second host intervals; O has a fifteen-second source timeout.

## 4–6. History, normalization and growth

`distribution_history.py` normalizes current verified evidence into immutable research payment records containing security/share-class identity, ticker, amount/currency, classification, declaration/ex/record/payment dates, split adjustment/factor, original value, source organization/URL/effective date/retrieval timestamp/evidence ID/status and component ID. Optional Evidence fields preserve compatibility with existing JSON sidecars; the SQLite schema remains version 1.

Ordinary, special, REIT, ETF, bond-fund, capital-gain, return-of-capital and unknown classifications stay distinct. Unsupported tax treatment is never invented. Exact authenticated corroborations deduplicate; conflicting amounts for the same event and ambiguous cross-source event associations are withheld. Separate issuer table rows on one payment date receive separate source-component IDs, even when amounts/dates match. This preserves APLE's additional same-date rows without calling them special or assigning tax treatment. Original source values remain available.

The engine returns latest declared/listed paid records, observed trailing/prior twelve-month sums, classification totals, historical-year observations, observed cadence and amount range. Cash windows use payment dates, a start-exclusive/end-inclusive anniversary basis and Decimal precision 50. The as-of date cannot be in the future. “Paid” means the official history's listed payment date has arrived, not independent verification of brokerage settlement.

Complete annual/TTM totals require an independently reviewed full payment schedule with matching security/currency, evidence references, bounds, all expected dates and compatible split information. Missing months/quarters/years remain unknown. A source can make two December payments and no January payment; month counting alone does not establish missing income. Current-year partial totals are never labelled complete. No live source in this phase establishes certified complete historical periods.

Unadjusted amounts divide by a verified positive cumulative new-shares/old-share factor; original values are retained. APLE history is scoped after its disclosed 2015 reverse split and excludes predecessor-company tables. SCHD split-aware history remains blocked/unimplemented. The research helper supports 1/3/5-year regular-payment CAGR with all intervening annual periods complete and positive endpoints. Special/capital-gain/return-of-capital components are excluded from regular growth. Complete comparable annual increases, split-reviewed amount changes and explicit source-backed suspension status are supported/tested. Missing history never implies a cut/suspension. **Live long-term growth remains withheld.**

Regular HD/NVDA declaration/frequency evidence can support research-only forward estimates through the existing annualization gate: 9.32 and 1.00 USD/share/year respectively at the reviewed declaration dates. These are conditional estimates, not guaranteed income. JEPI/SDIV/other variable fund payments are not multiplied by twelve.

## 7–11. Stocks, REITs and fund coverage

The complete per-holding identity, listing, source, income, statement, sector, geography, holdings, characteristic and limitation matrix is [AI_RESEARCH_COVERAGE.md](AI_RESEARCH_COVERAGE.md).

- **Stocks:** HD has observed history and explicit latest declaration/frequency. NVDA has its current upcoming declared amount and quarterly cadence; the rejected history URL redirected to a quote page. NVIDIA's one upcoming declaration is not verified paid history. Earnings releases are accessible, but financial statement table extraction remains unsupported.
- **REITs:** O has an official delegated dividend table; APLE has scoped current-company history; GOOD has three older common-stock declarations. GOOD's client-side history shell was not substituted for actual data. FFO/AFFO, occupancy/property-sector figures, issuer-specific non-GAAP conventions and comparable-period coverage remain unsupported; conventional earnings do not establish REIT dividend safety.
- **Equity ETFs:** IEFA has partial sector/geographic aggregates and historical distributions. SCHD returned 403; SDIV returned 429. No restriction/rate-limit bypass or paid source was introduced. Their official identities/strategies were reviewed separately from application extraction.
- **Option-income ETF:** JEPI's official November 30 fact sheet verified expense ratio and 30-day SEC yield. Its product shell/literature references are not holdings or distribution history. The inspected distribution notice is a calendar with dates, not cash amounts. Equity/ELN/option/cash decomposition, full holdings identifiers, distribution tax composition and overlap remain unsupported. Top-ten names are not security identity evidence.
- **Bond funds:** AGG/TFLO retain identified long-only holdings and add historical distributions, duration, maturity and issuer SEC yield. Government/corporate/MBS/credit-quality percentages are not fabricated from equity sector labels or names. Published SEC yield is independent of deferred EDGAR access.

## 12–13. Look-through, overlap and incompleteness

`research_analytics.py` provides local, research-only fund-value × authenticated-weight arithmetic, direct/indirect separation, combined identifier exposure, compatible dates/currencies and unresolved residual value. Multiple disclosures for one fund, duplicate/excess weights, derivatives, ambiguous identifiers and incompatible dates cannot be summed as supported ownership. Coverage separately reports value-weighted resolved underlying/sector/geographic fund exposure. No production exposure calculation imports these helpers.

The preserved actual live datasets remain incomplete:

| Fund | Current verified records / disclosed rounded weights | Why incomplete |
|---|---|---|
| TFLO | 8 identified weights, 99.75% | 2 cash/derivative/unsupported rows, 0.25%; source never asserts full supported economic exposure |
| AGG | 13,463 identified weights, 80.80% | 24 missing-identifier rows, 0.02%; 12 excluded cash/derivative/unsupported rows, 0.98%; extensive per-row rounding and residual exposure remain unresolved |
| IEFA | 32 sector/country aggregates; equities sum 98.25% | ISIN column absent for 2,594 equity rows, so no verified individual ownership; 34 excluded rows, 0.43%; aggregate rounding/unmapped residuals remain |

AGG's prior 13,458 records were from the earlier disclosure; the new count is the actual newer download, not a loosened exclusion. No weight is normalized to 100%. No positive shared-security overlap was established in the combined AGG/TFLO trial. Their partial lists cannot prove zero overlap. Direct/fund overlap and combined-value arithmetic are regression-tested with synthetic authenticated IDs and values; no user portfolio values were accessed.

## 14–15. Yahoo comparisons and authority

The new research-only Yahoo comparison helper calls the corrected Phase 5A.2 comparison engine. It distinguishes Confirmed, Conflicting, missing Yahoo/external data, different convention, stale, unsupported and incomplete evidence. It requires authenticated Yahoo source/identity/share class/currency/dates/periods/split/distribution conventions. Tolerances remain metric-specific. Current correction candidates remain false; a future-review flag is not permission to apply a value.

No live Yahoo discrepancy was certified: the application's captured annual estimates do not authenticate all those conventions, and no new primary Yahoo ingestion was introduced. Declared DPS/event amounts, explicit frequency, dated holdings/sector/geographic weights, duration, maturity, expense ratio and issuer SEC yield can be independently checked when genuinely compatible Yahoo metadata is available. Forward estimates and trailing totals are not automatic discrepancies. Source evidence never gains authority over ownership, transactions, ESPP or user overrides.

## 16–18. Coverage matrix, actual live trials and missing information

[Live per-source results](AI_PHASE5B1_LIVE_RESULTS.json) record HTTP/content identity, fingerprints, units, effective dates, counts, parser/validation/retrieval timings, cache persistence and review expiry. [The final combined reference trial](AI_PHASE5B1_REFERENCE_RUN.json) verified all nine supported symbols: **14,649 verified records**, one withheld future IEFA historical record, twelve public requests in **21.437 seconds**, and a second collector/store instance reused all twelve sources with **zero HTTP requests in 2.703 seconds**. Original fact IDs survived persistence; the eight-day view expired all distribution/short-review facts while the one thirty-day JEPI expense record remained current. Compact research was **16,331 characters**. Earlier O trials timed out; final per-source and combined trials succeeded. Successful HTTP alone is never counted as financial coverage.

**Nine of eleven reference securities have at least one verified live metric:** HD, NVDA, JEPI, IEFA, O, GOOD, APLE, AGG and TFLO. **Eight** have distribution records/declarations; **seven** have already-dated history, while NVDA's current record is upcoming. **Two** funds have verified identified holdings (AGG/TFLO), and **one** has verified sector/geographic aggregates (IEFA). **SCHD/SDIV** have no validated live metric. None has complete research coverage.

Remaining unsupported areas include complete schedules/split histories and long-term growth, JEPI/SCHD/SDIV cash histories, full JEPI/IEFA/SCHD/SDIV identified holdings, derivatives/ELN look-through, tax composition, full fund credit/sector/maturity distributions, reliable current undated expense facts, annual/quarterly statement parsing, FFO/AFFO and REIT coverage, verified occupancy/property types, historical financial growth and total returns. Source format/access, absent identifiers/dates and incomplete financial relationships prevent further coverage; unavailable information was not invented. No user credentials are requested to work around those limitations.

## 19–20. Security, privacy and cache behavior

No production portfolio database was opened. Explicit source diagnostics own temporary research sidecars, and UI/regression tests use marker-checked synthetic databases. Only public paths/tickers/identifiers reach the anonymous HTTPS boundary; quantities, values, prices, basis, private statements/transactions/ESPP/accounts/credentials/configuration are not request parameters. SEC live access remains skipped and its implementation/tests preserved. The ordinary manual assessment and unrelated Supplemental Research behavior remain unchanged.

Research documents remain untrusted. Parsers select reviewed numeric/date/category structures and never execute embedded scripts, PDF actions or external instructions. No raw downloaded report, PDF or dataset is tracked. `.env`, local runtime source JSON, financial databases/backups, temporary public inspections and browser artifacts are ignored. No new environment variable, dependency or database migration was required.

The existing append-only store preserves source fingerprints, original values/timestamps, immutable run associations and history. Optional evidence fields are backward-compatible. Current reads recompute status/comparisons/history; stale/rejected evidence cannot regain eligibility through reuse. Successful missing fields remain explicitly missing. Public transport failures do not freshen old evidence. Per-source tests showed cache reads with zero additional HTTP. A failed uncached source may be attempted on a later deliberate diagnostic/run; it is not a cache hit or automatic retry.

## 21–22. Performance and AI credits

[Benchmark JSON](AI_PHASE5B1_BENCHMARK.json) contains eleven-security, 110-security, 13,458-bond-row, failure-heavy, incomplete-fund and conflicting-distribution scenarios, each initial/cached/partially expired. They use simulated unbilled/unthrottled HTTP and temporary sidecars. Live transport timings are in the source diagnostics, not invented from mock requests.

| Synthetic scenario | Initial / cached / partly expired seconds | Compact research input |
|---|---|---|
| 11 securities | 0.278 / 0.054 / 0.162 | about 7,817 characters, 1,955 estimated input tokens |
| 110 securities | 3.244 / 0.908 / 2.247 | about 67,199 characters |
| 13,458 bond rows | 6.801 / 4.240 / 5.574 | about 1,510 characters; individual holdings stay local |
| Failure-heavy | 0.231 / 0.196 / 0.196 | about 1,658 characters; failures remain explicit |
| Conflicting distributions | 0.335 / 0.064 / 0.187 | about 21,999 characters; all 11 confirmed conflicts retained |

Full cache hit rate is 100% for successful synthetic cases and 0% for unavailable sources; partly expired mixed eleven-security data has six hits and five simulated refreshes. Detailed parse, ingestion validation and current compaction times and record/request counts are recorded. Peak memory was unavailable in this runtime and is null, not fabricated. Compact research size is not the entire assessment prompt. No model response was generated for these benchmarks, so estimated output tokens and actual credit price are unknown. **Paid AI requests: zero; SEC EDGAR requests: zero.** The configured provider/model and one consolidated manual assessment architecture are unchanged.

## 23–26. Regression, browser, restart and cross-session validation

There are **122 explicitly added Phase 5B.1 tests**, plus **two** existing registry-generated domain/compatibility tests for the new explicit distribution-status category: **124 more tests than the 1,159 baseline**. Tests exercise monthly/quarterly/annual/variable events, specials, separate same-day components, duplicate/cross-source ambiguity, record-date ordering, splits, complete/missing years, TTM boundaries, growth, nonpositive CAGR, explicit suspensions, source layouts/identity/units/dates, PDF coordinates, expiry/persistence, Yahoo conventions, coverage denominators, direct/indirect ownership, residuals, duplicates and derivatives.

Older Phase 5A tests used a fixed December 16 fixture with one-day evidence but read the real current clock. Their fixture-clock setup is now explicit while expiry tests continue to advance time. The integration fixture's boolean `self.fail` also shadowed `unittest.TestCase.fail`; it was renamed `provider_fail`. No financial assertion was removed or weakened. The first restricted full suite exposed a Windows `Get-CimInstance` permission failure in the existing launcher test; the complete isolated suite was rerun with process-inspection permission rather than skipping the lifecycle assertion.

Final complete regression and exact timing are recorded in the final validation note below. Python compilation covered 207 project/test files; all tracked PowerShell scripts parsed successfully. Git whitespace/status and private-file exclusion checks are part of the final review.

Actual automated Chromium interactions against a synthetic NiceGUI server passed startup/navigation/ordinary refresh with zero AI/public calls, the single toolbar control and progress, concurrent-run rejection, observer session refresh, cached reuse, missing/partial/conflicting evidence, provider/source failure preservation, unchanged Health/financial results, JSON/Markdown exports, mobile 390px layout, sales/reversals and no automatic execution. A separate historical-audit case preserved captured legacy bytes while recomputing current conflicts and withholding candidates. A real server stop/restart restored current history in a second session with zero AI/public retrievals.

Distribution-specific inline cards for normalized variable-history summaries were **not added or interactively tested**; the existing product has no such new cards in this phase. Their normalization, compaction, conflicts, cache persistence and history math are tested locally, while existing browser research states and exports are exercised. No live issuer/paid AI call was used in browser validation. Browser artifacts remain ignored under `validation/phase5b1-browser/`. The pre-existing Windows Proactor disconnect logging behavior remains a harness limitation; no new suppression or arbitrary delay was added.

## 27–28. Files, comments and documentation

Added: `distribution_history.py`, `research_analytics.py`, `research_issuer_formats.py`, `research_pdf_formats.py`; three `tests/test_phase5b1_*.py` modules, `tests/benchmark_phase5b1.py`, `tests/live_phase5b1.py`; the completion/live/benchmark/reference-run documents and expanded public source example.

Modified: `.gitignore`, `README.md`, `nicegui_app/README.md`, `CHANGELOG.md`, existing research policy/setup/coverage/source-example documents; `financial_research.py`, `research_diagnostic.py`, `research_evidence.py`, `research_policy.py`, `research_retrieval.py`, `research_sources.py`, `research_validation.py`; two existing Phase 5A fixture-clock test modules. `.env.example` needs no change because no new environment variable was introduced. Application metadata remains 2.3.0.

Developer comments/docstrings explain issuer grammars, spatial extraction, units/dates/identity, same-day components, normalization, complete-period/split/growth gates, explicit suspensions, REIT measurement boundaries, unresolved fund exposure, source authority, Yahoo conventions, denominators, cache revalidation and compact processing. The Phase 5A.2 audit/revalidation separation and original source safeguards are retained rather than replaced.

## 29–30. Limitations and Phase 5B.2 readiness

This phase provides independently verified facts and cautious local research tools. It is **not ready for general research-backed calculation replacement**. Narrow declarations, dated weights, expense ratio, duration/maturity and published SEC yield are candidates for a future controlled integration review when identity/date/convention compatibility and application precedence are explicitly established. Research-only HD/NVDA annualized estimates remain conditional. Complete historical income/growth, REIT safety/coverage, option-income ownership and full portfolio exposure remain insufficiently supported.

SEC EDGAR is deliberately deferred; nothing further is requested now. Additional source mappings and future production activation are separate decisions. Access blocks, missing identifiers, dynamic/unreviewed formats, uncertain taxonomy/periods, incomplete schedules/splits and transient transport failures prevent broader coverage. Do not remove incomplete-data safeguards to increase a coverage percentage. Phase 5B.2/5C, automatic research, paid research and researched corrections remain unimplemented.

## Final validation note

- **Complete final isolated suite: 1,283 passed in 265.730 seconds; no failures, errors or skips.**
- Explicit new tests: **122 passed in 0.924 seconds**. Existing Phase 5A/5A.1/5A.2, AI/financial/Health/transaction/startup/lifecycle tests are included in the complete suite. No test was weakened or skipped.
- Python compilation: **207 project/test files passed**. All three tracked PowerShell scripts passed AST syntax parsing.
- Chromium desktop/mobile, one manual control, cache/failure/export/accounting behavior, historical revalidation, real restart and observer-session checks passed. Page errors and browser console errors: **zero**. Distribution-specific new inline cards were not implemented/tested, as disclosed above.
- Final public-reference collector: **9/11 symbols**, **14,649 verified records**, **12 initial HTTP requests**, **12 cache hits with zero repeated HTTP**, immutable fact associations restored. All storage was temporary/synthetic; SEC EDGAR and paid AI requests: **zero**.
- Final synthetic browser server was gracefully stopped. Read-only process/listener inspection found no Python test helper or listener for its test port. No production process was stopped.
- `git diff --check` passed; Git's existing LF/CRLF normalization advisories are not whitespace defects. Final status contains reviewable code/tests/docs only; private configuration, databases, backups, raw downloads and temporary inspection/browser artifacts are excluded. Documentation links and JSON consistency were checked.
- Version **2.3.0 under development**, production activation disabled, no financial correction/accounting/provider/model change, no commit and no push. Changes remain available for independent review.
