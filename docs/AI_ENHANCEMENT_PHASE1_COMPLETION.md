# Enhanced AI analysis — Phase 1

Follow-up: [Phase 1A](AI_ENHANCEMENT_PHASE1A_COMPLETION.md) adds persistent profile settings and strengthens privacy filtering. The results and limitations below describe the original Phase 1 baseline.

Version 2.3.0 remains under development. Phase 1 implements audit and context enrichment only. The [ten-finding audit](AI_ENHANCEMENT_PHASE1_AUDIT.md) was completed and reported before implementation. Phase 2 and the later response/UI redesign are deferred for review.

## Result

The shared compactor previously retained at most 24 holdings for comprehensive analysis (fewer for some other analyses). It now retains every supplied holding for every analysis type. Small positions remain visible; a request that cannot fit with all critical data is refused locally rather than silently dropping positions.

NiceGUI now captures a detached, allowlisted context supplement before immutable snapshot preparation removes bulky history and HD statement details. The shared request formatter serializes that supplement for both NiceGUI and Streamlit callers. It includes available company names, purchase costs, supplied return/yield-on-cost metrics, dividend metadata and all supplied seasonality months, Yahoo fundamentals, supplied profile, transaction summaries, nominal account-value ranges, reconciled custody quantities, documented ESPP economics, partial geographic/company exposure, existing projections and existing Snowball outputs. It does not read new sources or create new financial calculations.

Persisted supplemental commentary no longer overwrites same-ticker Yahoo fundamentals during selection. Exported enrollment, timestamps and existing 30-day expiry determine Current/Stale/Unknown labels. Archived or explicitly unenrolled rows are excluded. Eligible cached commentary remains explicitly unverified commentary; it cannot authorize financial corrections, classifications, assumptions or Health changes. No enrollment, refresh or paid research is triggered by context preparation.

Context selection removes private keys and statement attachments, and filters embedded account identifiers, SSNs, credentials, email addresses and local paths. These filters operate on detached request copies; original report exports and financial records remain intact. This is schema selection plus defensive text filtering, not a guarantee that arbitrary prose can never contain personal information.

## Bounds and behavior

- Critical holding/profile/fundamental detail survives the 24,000-character optional supplement target. Lower-priority cached prose is reduced before other optional detail; reductions are disclosed by section and record count.
- The complete provider prompt, including existing validation/evidence/response contracts, retains its 120,000-character guard. Optional enrichment may be reduced locally before that guard; this is preparation, not a provider retry. Critical overflow causes zero provider attempts and preserves the prior success.
- Existing provider/model selection remains 1min.AI / gpt-4o-mini in this installation. One manual request, submission locking, no automatic retries, disabled provider web search and existing output limits remain unchanged.
- Diagnostics record section inclusion/omission, holding counts and character/token estimates without logging financial payloads. Tokens are estimated as characters divided by four; credits and real provider latency were not measured.
- Existing snapshot financial freshness semantics remain unchanged. Cached commentary has its own explicit freshness labels. This phase adds no settings, enrollment controls or profile defaults.

## Validation

The complete isolated regression suite passes: **1,428 tests in 346.237 seconds**, with production SQLite paths redirected to disposable fixtures, credentials excluded and real HTTP/provider requests blocked. The final targeted privacy/cache run also passes all 36 tests. Python syntax checks pass for 227 files; all three tracked PowerShell scripts parse successfully; `git diff --check` reports no whitespace errors.

The first full run identified nine outdated contract assertions: seven sample-size bounds, one raw-history name check and one exact cached-export key set. Updated tests preserve the original legacy-context and legacy-prompt bounds, separately enforce the enrichment bound, assert complete holding retention, check exclusion of actual raw history, and verify exported eligibility under a fixed clock. No financial validation assertions or reconciliation safeguards were relaxed.

The 25 new focused tests pass: complete holding retention across analysis types, actual prompt serialization, immutable snapshots, history and ESPP preservation, cached source precedence/expiry, supplied/missing profiles, all seasonality months, privacy, optional reductions, critical overflow, unchanged report data and one mocked integrated request.

The [reproducible offline benchmark](AI_ENHANCEMENT_PHASE1_BENCHMARK.json) uses synthetic fixtures and mocked providers. Run with `python -m tests.benchmark_ai_phase1` in the repository environment.

| Scenario | Holdings | Full prompt characters | Mock provider attempts |
|---|---:|---:|---:|
| Ordinary | 11 | 58,230 | 1 |
| Expanded holdings | 40 | 93,492 | 1 |
| 2,000 history records | 11 | 58,476 | 1 |
| Cached research heavy | 40 | 103,302 | 1 |
| Oversized critical context | 600 | 1,157,979 originally assembled, then locally reduced/rejected | 0 |

These synthetic runs exercise request construction, not the analytical quality of a real model response. They do not establish credit usage or the under-60-second live response target. No live assessment, balance probe or paid request was performed.

## Available-data limitations

NiceGUI currently supplies no saved investor profile; objectives, risk tolerance and horizon remain explicitly missing unless the caller supplies them. No personal defaults were introduced. Some callers provide gain dollars but no percentage return; this phase forwards supplied return metrics without manufacturing missing ones. Historical account values include contributions/withdrawals and are not time-weighted returns. Verified historical income growth, benchmarks, new 6M/YTD calculations, stress tests, inflation, new projection horizons and compounded Snowball calculations remain outside Phase 1. Unresolved fund exposure remains unresolved; commentary does not establish look-through coverage.

Production databases/configuration, the isolated server on port 8773 and application version were not changed or restarted. This code has not been deployed to that private running copy. No commit or push was made.
