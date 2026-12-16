# v2.3.0 Phase 2A — sector validation and evidence completeness

Baseline: `4abaf69`, 765 passing tests. Version remains **2.3.0 under development**. Phase 3/4 and live research are not enabled. Changes remain uncommitted for review; no production portfolio database or live AI credits were used.

## Reproduction and root cause

`tests/reproduce_phase2a.py --baseline` loads the reviewed validator/presenter directly from `4abaf69` and constructs isolated payloads with the real preparation/export functions. AA is a Technology Stock worth $100; BB is an Energy Stock worth $100. The portfolio remains $200 throughout the output-fault tests.

| Case | Observed Phase 2 defect | Corrected result |
|---|---|---|
| Technology $150 / Energy $50 | Two source-value failures routed to Allocation; Direct Sector remained Insufficient evidence. | Both category failures route to Direct Sector; its calculation status is Calculation discrepancy. Allocation remains independently Verified. |
| Energy omitted | No sector amount failure, because only supplied rows were checked. | Missing Energy is FAIL: expected $100, actual Missing, unaccounted direct value $100. |
| Correct $100 / $100 | Direct Sector remained Insufficient evidence despite correct math. | Direct calculation Verified; source coverage and AI status have separate indicators. |

The causes were: a hard-coded allocation destination for all category market values; iteration over actual rows without the expected/actual union; and a verification reducer combining optional exposure limitations and AI freshness with mathematical accuracy. The review also found uppercase production fund fields (`Sector`, `Market_Value`, `Source_Holdings`, `Portfolio_Weight`) that the old lower-case-only checks could not interpret. These aliases are now handled explicitly.

The baseline reproduction also exposes an unrelated existing Health strongest-ranking tie discrepancy for this two-stock fixture. It appears equally in the original correct and corrupted cases. It is not caused by sector values, does not control sector/Allocation status, and is not changed in this focused phase. The replay prints the full result rather than hiding that pre-existing finding.

## Calculation path, routing and identifiers

Authoritative holdings pass through existing `metrics_frame`, the shared Analysis/export builders and current HD beneficial reconciliation. Snapshots capture those resolved inputs and outputs. The independent validator values the current positions using Decimal arithmetic; the new `portfolio_category_validation.py` compares complete classification category sets using existing asset/economic and sector alias policy. Source evidence comes from the existing registry and cached weight provenance. The full report feeds the compact provider context and the read-only Analysis presenter, then existing NiceGUI section containers.

No second provider client or production financial engine was introduced. Underlying source arithmetic remains independent of the final production output. Historical HD transaction quantities are never added to current holdings. Existing custody rows, reconciliation records, ESPP/DRIP accounting and Snowball exclusions are unchanged.

| Financial namespace | Report destination | Presentation destination |
|---|---|---|
| Asset type / economic exposure | allocation | Allocation and Economic Exposure |
| Direct sector amounts/percentages | sector | Direct Sector Exposure |
| Fund underlying/residual/source identities | exposure, scope underlying | Direct Sector Exposure, separately identified underlying calculation |
| Category income | income | Income Allocation and Quality; sector income can also be referenced in Direct Sector |
| Projection / Snowball | projections / snowball | Projections and Milestones |
| Summary | totals | Portfolio summary verification |

Each finding exists once in the detailed report. A `related_sections` reference associates a sector-income finding with both relevant views without duplicating report or transmitted failure counts. Coverage findings carry `kind=coverage`; calculations use `kind=calculation` or the legacy calculation default.

Existing indexed direct value IDs such as `allocation.portfolio.sector.0.source_market_value` remain stable, even though their explicit `section` is now `sector`. Consumers must use section/scope, not infer routing from an ID prefix. New missing-category IDs use the canonical category label, and duplicate-category IDs reflect canonical alias reconciliation. Old saved assessments/reports remain readable and are not rewritten. Current presenters recalculate local findings; new comprehensive reports explicitly display the correct destination and evidence kind alongside legacy IDs. No database migration was required.

## Category completeness and safeguards

Expected categories are built from active, independently valued current positions. Actual categories come from each supplied output table. The complete union is checked separately for asset type, economic exposure, direct sector, income by asset type and underlying sector exposure.

- Missing supported categories produce FAIL with a missing actual value and the affected amount. Empty/missing tables are checked against eligibility; an intentionally empty direct table for fund-only or empty portfolios is Not applicable.
- The existing engine's zero-Cash placeholder for an empty securities portfolio is deliberately excluded. Nonzero unsupported exposure is not ignored; this exception does not change financial accounting.
- Unexpected categories, duplicate labels/aliases, wrong values, percentages and applicable annual income are detected. Duplicate rows are explicitly flagged and retain their indexes; aggregation cannot silently conceal them.
- Equivalent existing sector aliases, including casing/punctuation and Real Estate variants, normalize before comparison. Unsupported/unclassified source labels remain coverage limitations, not invented classifications. They stay in the eligible direct denominator.
- Missing financial inputs remain unknown. A prepared display zero no longer replaces an absent raw quote in captured validation evidence; explicit raw zero remains distinct. A known category can still be checked when another category lacks a quote.
- Missing or duplicate calculated security records are detected. Fund contributing identities, duplicate fund references and missing/duplicate residual records are checked as well as sector sums.
- One fund's unavailable evidence does not disable independent category checks for another source-identified fund with reliable evidence.

The original currency tolerance ($0.01), percentage tolerance (.01 percentage point), share tolerance (1e-8), Health rounding and aggregate display-rounding rules remain unchanged. Category amounts are compared with independently calculated amounts, not percentages recomputed from corrupted actual values. Correct overall totals or 100% displayed weights do not establish correct category membership.

## Independent math, coverage and AI status

`verification_status` now evaluates current calculation findings only. It accepts the old freshness arguments for caller compatibility but does not use them to decide math status.

| Axis | Supported states |
|---|---|
| Calculation | Verified; Calculation discrepancy; Review required; Insufficient calculation evidence; Not applicable |
| AI assessment | Not yet analyzed; Current; Market movement; Outdated; Unknown |
| Coverage | Complete; Partial; Unavailable; Not applicable |

A confirmed calculation failure takes priority. Missing required calculation inputs cannot produce Verified. Optional research/overlap limitations do not invalidate correct arithmetic. Neither a missing AI result nor an outdated assessment prevents current local verification. A readable legacy Markdown assessment without fingerprints is Unknown, distinct from never having an assessment; this display marker is not persisted.

Direct Sector Exposure now shows concise, separate direct calculation, direct coverage, fund coverage, unresolved direct/fund value, combined classified coverage, underlying calculation and overlap indicators. Denominators, missing valuation tickers, unknown eligibility and source limitations are expandable. Failures show the category, missing/actual value, expected amount and unaccounted value. Existing tables, charts, navigation and the one global Run AI Analysis control remain available.

Direct coverage denominator is **all eligible active non-fund market value**, including unresolved direct classifications. Its numerator is eligible direct value with a recognized classification. Unresolved direct value is denominator minus numerator. Whole ETFs/funds do not enter that denominator. No eligible direct positions means Not applicable; missing eligible valuations or unknown direct/fund eligibility prevent an unsupported exact percentage.

Fund coverage denominator is **eligible current fund market value**. Its numerator is underlying value supported by current validated source weights. The residual is retained as unresolved. Combined classified coverage uses recognized direct value plus resolved fund value over eligible combined value. Unknown values stay unknown, rather than being discarded to obtain 100%.

Source weight units, timezone-aware receipt timestamps, cache age, finite/nonnegative ranges, excessive totals and existing rounding allowances use the Phase 2 evidence rules. Missing weights are not redistributed. Invalid/expired evidence leaves current research-informed fund exposure unresolved, with explicit source warnings. Baseline legacy exports can still contain allocations from captured weights without reliable provenance; those specific category results are UNVERIFIABLE rather than falsely treated as proof of zero. The approved current comparison withholds unsupported weights. The excluded Yahoo baseline calculation/rendering and its cache expiration rules were not changed.

Underlying individual-security holdings are not supplied by sector weights, so overlap remains Unavailable/Insufficient evidence for funds, even with 100% sector coverage. No funds means overlap Not applicable. Sector weights never establish zero investment overlap.

## Numerical verification

| Fund case, value $1,000 | Technology | Energy | Healthcare | Resolved | Unresolved | Coverage |
|---|---:|---:|---:|---:|---:|---:|
| Complete: 60/20/20 | $600 | $200 | $200 | $1,000 | $0 | 100%, Complete |
| Partial: 60/20 | $600 | $200 | — | $800 | $200 | 80%, Partial |
| Missing evidence | — | — | — | $0 | $1,000 | 0%, Unavailable |
| Invalid 80/40 | No unsupported source allocation applied in the current comparison | — | — | $0 | $1,000 | 0%, Unavailable; source warning |

The correct partial calculation is Verified independently of Partial coverage. For $500 direct Technology + $500 direct Energy + the partially covered $1,000 fund, current combined exposure is Technology **$1,100**, Energy **$700**, unresolved fund **$200**. Total accounted value is **$2,000**, direct coverage **100%**, fund coverage **80%**, combined classified coverage **90%**. No whole fund value is added again.

HD coverage tests use the existing Phase 1A production fixtures: Merrill-only with historical context ($17,000 portfolio), combined Merrill/Equate ($18,750), Equate-only ($11,750), and verified external basis. Complete reliable direct classifications give 100% coverage in all cases. Unknown Equate basis does not alter market-value coverage; missing HD sector leaves only the $10,000 other position classified (53.3333% of $18,750). Deliberately inflated sector values fail. Historical transferred, sold and DRIP quantities added to the fixture context do not change current exposure.

Classification comparisons retain baseline and source-supported proposed values/weights and source timestamps. A synthetic $1,000 movement from Equities to Bonds in a $2,000 portfolio displays **−50 percentage points** for Equities and **+50 points** for Bonds. `moved_investment_weight_pct` is the distinct 50% movement magnitude. The old `allocation_impact_pct` API alias remains available but is hidden in the table to avoid an ambiguous duplicate column. Stored holdings/classifications are never overwritten.

Missing or discrepant current valuation evidence withholds the optional numerical classification comparison, retaining the baseline and qualitative proposal instead of dividing by an unreliable total. This is independent of optional fund look-through coverage.

## Compact AI context and benchmarks

All confirmed failures, actual/expected values, differences and corrected section identifiers are retained. Sector failures transmit the approved `direct_sector` destination; income can include related destinations once. Grouped evidence limitations distinguish coverage from calculation evidence. A concise exposure-coverage summary carries each independent state/percentage/residual. Full reports remain local in existing success/history metadata.

Identical generic failure explanations are represented once as `default_failure_explanation` when repeated; individual financial facts are not grouped away. This is lossless defaulting, not omitted evidence. `omitted_detail_count` remains zero. The existing complete-request size budget, final prompt/token diagnostics, one manual provider call, no automatic retries and disabled live research remain intact.

`tests/benchmark_phase2a.py` replays the exact `4abaf69` validator/compactor on the same synthetic inputs, then captures the actual assembled Phase 2A prompt with an in-memory fake. The shared prompt envelope/schema remain unchanged. [Machine-readable measurements](AI_PHASE2A_BENCHMARK.json):

| Case | Complete request chars, Phase 2 → 2A | Estimated input tokens | Change | Failures retained | Grouped limitations |
|---|---:|---:|---:|---:|---:|
| 11 holdings, clean | 13,518 → 14,162 | 3,380 → 3,541 | +644 / +4.76% | 0 → 0 | 8 → 9 |
| 11 holdings, failures | 15,821 → 16,262 | 3,956 → 4,066 | +441 / +2.79% | 12 → 12 | 8 → 9 |
| 110 holdings | 39,213 → 37,887 | 9,804 → 9,472 | −1,326 / −3.38% | 111 → 111 | 8 → 9 |

The small increases supply necessary routing and independent coverage information; repeated-explanation defaulting offsets that cost in the larger failure set. Every scenario used exactly **one mocked request, zero live requests**. Token estimates remain ceil(characters/4), not exact provider tokenization or credits. No provider credit value is invented.

## Automated and interactive results

New permanent coverage: **46 behavioral tests** over the 765-test baseline. They exercise routing, missing tables/categories, unexpected/duplicate/alias records, source-based percentages, separate financial namespaces, shared income findings/counts, unknown inputs, no-AI/outdated math, direct/fund/combined coverage, partial/invalid/expired/missing weights, fund identities/residuals, absent overlap, closed/archived zero-share positions, genuine sale/reversal, signed changes, compaction, legacy IDs and HD scope. The three original Phase 2 assertions that conflated missing AI with math status were updated to assert both independent math and AI states; calculation/failure assertions were retained and strengthened.

Final complete isolated regression: **811 tests, 0 failures, 0 errors, 0 skips**, 167.190 seconds (`.phase2a-verified-full.log`). Existing Phase 1/1A/2, HD, transactions/Holdings, financial, export, snapshot and launcher/lifecycle tests remained enabled. The focused combined run passed **126 tests**; the final Phase 2A/Phase 2 focused run passed **81**. Python compilation of changed root modules and all NiceGUI/tests files, root PowerShell syntax, whitespace, documentation/version/release history and private database exclusion checks passed. Windows lifecycle checks used the existing normal process-inspection permission.

Actual NiceGUI browser validation used explicit `--sector-validation --mock-integrated-ai` and a marked temporary AA/BB/FUND portfolio. Test-only controls corrupt calculated output, not source financial records, and are not registered in production. Verified through the UI: local Verified before AI; 100% direct/80% fund coverage; $200 residual; unavailable overlap; wrong amounts routed only to Direct Sector; missing Energy/$500 unaccounted exposure; one manual mock receiving all four direct amount/percentage failures; correct renewed assessment; genuine AA sale to $1,900 with current math Verified/AI Outdated; no automatic request; reversal to $2,000/90% combined; one global execution button; desktop and 390px mobile with no horizontal overflow. **Zero page errors and zero console errors** were recorded. AST comparison confirms all three excluded section rendering blocks are unchanged from `4abaf69`, and the excluded Yahoo control retained its DOM identity through manual completion.

A final real server restart restored the saved assessment as Outdated while current direct math remained Verified and direct/fund coverage stayed 100%/80%, with **zero new provider requests**. Screenshots and browser JSON remain ignored in `validation/phase2a-browser/`. An initial browser attempt was not executed because automatic approval review hit a usage limit; the normal approval retry succeeded after the user's continue instruction. A test-only SQLite fixture connection was explicitly closed to resolve Windows cleanup locking. A Windows asyncio connection-reset message was observed after a browser disconnected; it did not appear as a page/console error or affect the workflow.

The final server shut down normally. Two earlier synthetic helpers had released the test port but remained alive; their exact commands, parent PIDs and creation times were verified before targeted termination. No production process was stopped.

## Files, documentation and remaining boundaries

New files: `portfolio_category_validation.py`, `tests/test_phase2a_sector_validation.py`, `tests/reproduce_phase2a.py`, `tests/benchmark_phase2a.py`, `tests/browser_sector_validation.py`, this report and benchmark JSON. Modified implementation: `portfolio_validation.py`, `portfolio_ai_response.py`, `nicegui_app/services/analysis_intelligence.py`, `nicegui_app/analysis_intelligence_ui.py`, `nicegui_app/services/integrated_ai.py`, and the legacy-assessment display bridge in `nicegui_app/main.py`. Existing test updates: `tests/test_analysis_intelligence.py`, `tests/manual_closed_positions.py`. Documentation/config: both READMEs, existing v2.3.0 CHANGELOG entry, Phase 1 architecture, Phase 2 historical follow-up and `.gitignore`.

Comments/docstrings explain category-union proof, missing versus zero values, alias/duplicate handling, callback/report ownership, stable IDs and explicit destinations, separate denominators/coverage, independent freshness, signed changes, HD input scope, lossless compaction and synthetic-only fault injection. No production dependency, schema, launcher, brokerage reconciliation, contribution setting, cache lifetime or worker scheduling change is made. Database/backup exclusions are preserved. No private records, credentials or private generated reports are added to Git. No commit or push is performed.

```powershell
$env:PYTHONPATH='C:/ptvenv/Lib/site-packages'
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m tests.reproduce_phase2a --baseline
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m tests.reproduce_phase2a
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m unittest tests.test_phase2a_sector_validation tests.test_analysis_intelligence tests.test_phase1a_validation tests.test_integrated_ai_foundation
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe tests/run_isolated_regression.py
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m tests.benchmark_phase2a
```

Browser server: `tests/manual_closed_positions.py --mock-integrated-ai --sector-validation --port 8768`. Browser test: `tests/browser_sector_validation.py http://127.0.0.1:8768 --output validation/phase2a-browser`. Restart the same marked root without reset, then repeat with `--restart`. All paid providers remain blocked in the isolated environment.

Remaining limitations: arithmetic does not prove source accuracy; cache receipt is not issuer publication; unsupported sector vocabulary is unresolved rather than guessed; missing valuations/eligibility prevent exact coverage; sector data cannot establish security-level overlap; legacy allocations without provenance cannot be independently authenticated; the baseline Health tie-ranking issue noted above remains outside this phase. Live Yahoo responses, live AI capabilities, broker imports and real research-supported alternative-return scenarios were not exercised. Phase 3 recommendation: review this corrective layer and its evidence limitations before extending Insights presentation; preserve independent math/coverage/freshness and manual-only admission. Insights/Health AI integration and Phase 3/4 remain unimplemented.
