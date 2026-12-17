# Phase 5B.2 completion

Version **2.3.0 under development**. Implementation is available for independent review, with production research and adjustments disabled. No commit, push, production database write, paid AI call, SEC request or provider/model change was made. Phase 5C is not implemented.

## Implementation and historical correction (1–5)

`research_temporal.py` gates evidence before any historical consumer. A December 16 declaration cannot influence a December 12 assessment, even if later retrieved into the same cache. The initial historical regression run had three failing tests before the fix; the final historical module also covers payment-window cutoff. Unknown publication dates cannot leak later-retrieved disclosures backward.

`financial_source_resolution.py` centralizes eligibility and A/B/C/D decisions. [The complete precedence and fallback reference](AI_FINANCIAL_SOURCE_PRECEDENCE.md) describes every admitted target and exclusion. `research_calculations.py` captures immutable original and effective snapshots, invokes existing financial engines, and stores a source audit and original/captured values. `research_calculation_validation.py` independently reconstructs source eligibility, dividend arithmetic, disclosures, exposure and reported deltas; the existing Decimal financial validator checks actual financial/Health outputs.

## Financial behavior (6–12)

Eligible missing regular stock/REIT annual income, sector, asset type and fund sector weights can supplement calculations. A newer regular declaration can replace an estimate only with demonstrably compatible dated original metadata. Explicit personal overrides, including zero, always win. Undated Yahoo disagreements, variable fund payments, yield conventions, specials and incompatible facts remain review only.

Existing annual income, market-value-weighted yield and classification formulas recalculate from effective inputs. Current beneficial ownership uses the existing reconciliation rules, including Equate-only employer stock. Verified sector weights supply economic exposure with unresolved residuals. Identifier-based direct plus indirect security exposure and disclosed geographic weights remain transparent separate summaries; total value, basis and unrealized gain cannot change.

## Product integration and Health (13–19)

One manual global assessment collects research once, resolves finance once and sends one effective financial context to the existing AI request. Analysis, Insights and all Health outputs use the shared validated publication. Analysis concentration, ESPP context, contribution allocation and Yahoo intelligence retain their original pathways. No separate AI control or automatic AI execution was added.

All seven existing Health components are recomputed, with original/effective scores and deltas recorded: diversification consumes sector/asset exposure; concentration consumes existing value/income concentrations; income stability consumes existing income/type mix; dividend growth potential retains the existing growth-holding policy; total return retains existing returns; risk consumes existing concentration/type exposure; data quality consumes unresolved sector, dividends and look-through. A component changes only when its existing dependencies change. No researched FFO, duration or growth metric introduces a new score formula.

The UI and Markdown expose original/effective income and yield, decisions, sources, dates, freshness, evidence IDs, all seven component changes, supplemental distributions and partial exposure. Calculation updates are distinguished from the saved AI result. Rejected validation diagnostics are persisted; invalid candidates never replace current finance.

## History, failure and exports (20–25)

Captured assessment inputs, original values and evidence remain immutable. Current views revalidate locally after refresh, sales, overrides, source-policy changes and expiry. This performs no HTTP or AI. Expiry restores current original inputs. Missing/corrupt optional state fails back to original calculations. Concurrent edits reject a delayed candidate via revision guard checked within the publication transaction. Publication rollback preserves prior state. Provider failure can save validated finance without replacing the previous complete AI response.

JSON/Markdown exports share current validated effective values, preserve original totals and source audit, and retain complete historical export content. Holdings CSV keeps its original semantics. Reopening and a second browser session read the same ledger, then revalidate against their current inputs.

## Benchmarks and acceptance (26–27)

[Machine-readable benchmark](AI_PHASE5B2_BENCHMARK.json) records nine synthetic scenarios: eleven reference securities, a larger portfolio, cached/partially expired/missing/conflicting evidence, a large bond disclosure, multiple adjustments and validation failures. It compares original/effective snapshots through the same current prompt builder and links the prior phase benchmark separately. Timings are local observations; token counts are estimates, requests are mocked, paid requests and public retrieval are zero. Peak memory is unavailable and recorded as null. Full underlying datasets are not injected into prompts.

The failure-heavy benchmark injects nine actual financial output discrepancies into each request context. All nine remain in independent validation and prompt preparation; none are truncated. Its mock provider may still return a response, following the existing validation-disclosure policy. This benchmark does not attempt to publish the deliberately corrupted candidate. Publication rejection and rollback have separate workflow tests.

In the recorded run the eleven-security preparation took 0.849 seconds, with 26,934 original versus 29,296 effective prompt characters. The 110-position case took 1.063 seconds, with 34,612 versus 36,952 characters. The 13,458-row bond disclosure took 9.324 seconds, with 27,257 versus 29,619 characters: the full holdings table did not scale into the prompt. Cached/missing/expired/conflicting scenarios took approximately 0.49–0.53 seconds. These are preparation timings without real network/provider latency, not end-to-end production latency guarantees.

| Scenario | Verified result |
|---|---|
| A | 100 shares at $50, annual $4 to regular $1.10 quarterly: income $400 to $440, yield 8% to 8.8%. |
| B | Partial sale leaves 75 shares and $330. |
| C | Full sale leaves zero income and exposure. |
| D | Explicit annual override $5 remains authoritative; explicit zero is protected. |
| E | Variable fund distributions are not annualized. |
| F | $1,000 fund with 80% disclosed weights resolves $800 and leaves $200 unresolved. |
| G | $500 direct plus $50 indirect equals $550 exposure within $1,500 total value. |
| H | Undated Yahoo and incompatible currency/share/split/yield conventions cannot be replaced. |
| I | Expiry restores original income locally. |
| J | Future declaration/publication/payment facts are excluded from earlier assessments. |

## Validation (28–32)

The Phase 5B.1 baseline was 1,283 tests. Phase 5B.2 adds 43 tests across history, calculation and workflow modules. The focused 43-test run passed. The final complete isolated suite passed **1,326 tests in 338.492 seconds**, with zero failures, errors or skips. This includes earlier research phases, AI integration, existing financial/Health calculations, transactions, startup and Windows lifecycle checks. All 216 tracked/new Python files compiled; all three PowerShell scripts passed AST syntax validation. Documentation/benchmark consistency checks and `git diff --check` passed. Git status contains the 35 review files listed below, with no tracked private databases or `.env`. The synthetic port 8772 listener was stopped after validation.

The first final full run executed 1,326 tests and found one configuration-failure fallback regression: a collector variable was uninitialized when configuration construction raised. It was initialized before the guarded operation. The subsequent affected integration plus new-test run passed all 55 tests. No assertions were weakened.

Real isolated Playwright desktop and 390px mobile checks passed: one manual request, all three tabs, observer session, JSON/Markdown/CSV downloads, partial/full sales and reversals, provider failure, expiry, explicit override and feature disable. Restart restored the current $500 explicit-override calculation with zero AI requests, while retaining earlier publications. Browser JavaScript error lists were empty. Initial harness failures involved console encoding and selecting the older reversal; these were corrected before the successful run. Synthetic server logs include existing bare-mode/Windows connection warnings; no validation was suppressed.

All test financial databases and evidence live in marked OS-temporary roots. The regression harness redirects production database paths and blocks live HTTP. Private `.env`, runtime source settings, API keys and production financial records were not changed. Generated browser downloads/screenshots are ignored. No private data or credentials are included in benchmark/report artifacts.

## Files, comments and readiness (33–37)

Added temporal gating, source resolution, calculation overlay and independent validation modules; three regression modules; browser and benchmark harnesses; this report and source policy. Modified research collection/analytics/validation, distribution history, AI snapshot/publication/context, portfolio evidence/export, NiceGUI views/services, isolated fixtures, regression runner, environment example and ignore rules. README, app README, changelog, research policy/setup/coverage now describe the new disabled boundary. Comments explain immutable originals, read-only reapplication, source revalidation, independent fund validation and transaction guards.

Metrics available only as supplemental evidence include distributions/history/growth, issuer yields, expense, duration/maturity and supported earnings/FFO/AFFO. Unsupported source/metric combinations and incomplete history remain unavailable; the prior live coverage matrix is not upgraded by synthetic tests. Current Yahoo enrichment lacks typed date/convention evidence for automatic replacement. Exposure is partial, current-valued and disclosure-dated; it does not reconstruct past personal ownership or infer undisclosed holdings. Existing baseline validation defects remain reported rather than silently repaired.

No outstanding defect was observed in the tested isolated Phase 5B.2 paths. Controlled **isolated** live-source evaluation is the next readiness step after human review of source mappings and operational settings. Production activation and broad automatic Yahoo replacements are not approved by this implementation; live transport availability and typed Yahoo provenance remain material limitations. Both flags remain disabled. No Phase 5C work was started.

The requested operational answers are: research can update only eligible approved calculation inputs; other metrics stay supplemental or unavailable; missing Yahoo fields can be supplemented and only proven compatible dated estimates replaced; expiry returns to original sources; sales recalculate with current shares; refreshed Yahoo is re-resolved; Health may change through existing dependencies; personal records cannot be overwritten; one manual assessment updates all three tabs; disabling the flag restores original-source behavior. Controlled isolated testing is supported, subject to the limitations above.

## Review inventory

- `.env.example`
- `.gitignore`
- `CHANGELOG.md`
- `README.md`
- `distribution_history.py`
- `docs/AI_FINANCIAL_SOURCE_PRECEDENCE.md`
- `docs/AI_PHASE5B2_BENCHMARK.json`
- `docs/AI_PHASE5B2_COMPLETION.md`
- `docs/AI_RESEARCH_COVERAGE.md`
- `docs/AI_RESEARCH_POLICY.md`
- `docs/AI_RESEARCH_SETUP.md`
- `financial_research.py`
- `financial_source_resolution.py`
- `nicegui_app/README.md`
- `nicegui_app/main.py`
- `nicegui_app/services/ai_snapshot.py`
- `nicegui_app/services/exports.py`
- `nicegui_app/services/integrated_ai.py`
- `nicegui_app/services/portfolio_data.py`
- `portfolio_ai.py`
- `portfolio_analysis_evidence.py`
- `portfolio_export.py`
- `research_analytics.py`
- `research_calculation_validation.py`
- `research_calculations.py`
- `research_evidence.py`
- `research_temporal.py`
- `research_validation.py`
- `tests/benchmark_phase5b2.py`
- `tests/browser_phase5b2.py`
- `tests/manual_closed_positions.py`
- `tests/run_isolated_regression.py`
- `tests/test_phase5b2_calculations.py`
- `tests/test_phase5b2_history.py`
- `tests/test_phase5b2_workflow.py`
