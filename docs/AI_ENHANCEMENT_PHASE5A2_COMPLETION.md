# AI Enhancement Phase 5A.2 — Fund exposure freshness and validation consistency

Version remains **2.3.0 under development**. Scope: development code and the existing guarded isolated application on port **8773**. Phase 5B is not implemented. Actual holdings, financial figures, source timestamps, backups and owner diagnostics remain in the ignored private directory.

## Confirmed root cause

The retained Yahoo sector package outlived its one-hour source receipt policy. Analysis/Insights/Health and export calculations reused the available weights without checking age, while the independent validator rejected the same receipts. The original four equity-fund receipts were aware UTC and were genuinely several hours old at the original validation. They were not future-dated and the source rejection was not caused by local/UTC conversion. A legacy naive local export timestamp complicated inspection but did not cause those source rejections.

Per-fund investigation confirmed expired retained sector data for IEFA, JEPI, SCHD and SDIV. AGG and TFLO had no applicable Yahoo equity-sector weights, both before and after the controlled refresh. No equity sectors were manufactured for fixed-income funds. All six funds remain in the original fund exposure denominator; unavailable exposure is explicitly unresolved. The private owner report includes exact UTC/America_New_York timestamp tables, data ages, provenance limitations and each original failure's financial comparison.

## Corrections

- Added `fund_exposure_policy.py` as the shared source-eligibility definition: aware UTC, explicit units/provenance, the existing 3,600-second receipt policy and existing 60-second future-skew allowance. Expiration starts at actual successful receipt; the boundary agrees with cache expiry. Naive/invalid/missing/future/expired receipts cannot establish current provider coverage. No TTL or request limit was enlarged.
- Retained Yahoo packages now carry their original receipt metadata into Analysis, Insights, Health, exports and financial snapshots. Current provider inputs are filtered before exposure multiplication. The independent validator shares the raw-input eligibility definition, but retains separate Decimal financial arithmetic and unchanged tolerances.
- Snapshot/export preparation captures one aware comparison instant. Immutable replay uses that captured instant; a new present assessment rechecks eligibility. Receipt values are not rewritten on read, serialization, restoration or failed refresh. Expiry changes are material to assessment freshness, while evaluation-clock changes alone are not.
- The Yahoo adapter records actual successful sector receipts once. Failed/empty refresh preserves the last successful source value and its original age, so it stays available for audit without becoming current.
- The existing read-only UI poll invalidates already-rendered exposure/Health views once when receipt eligibility changes, even if holdings and prices stay unchanged. No new polling loop, automatic source refresh or AI request was added.
- Provider-reported equity-sector coverage, independent source verification and company-level holdings/overlap are explicitly distinct. Unknown independent verification and security overlap remain unknown, not zero or complete. Source status/reasons are retained in structured exports; Markdown includes source eligibility and evidence scope.
- Existing untimed legacy caller packages retain their compatibility identity and estimate semantics. They are not assigned fabricated receipt metadata or independently verified status. Current Yahoo packages always carry the companion provenance and use the strict receipt contract.
- Existing bounded alias accounting and its rounding ceiling remain intact, with combined aliases disclosed rather than silently overwritten. Unsupported units, nonfinite/negative weights and excessive totals remain ineligible. Existing Health weights, dividend resolution, ESPP, Snowball and projection methodology were not changed.

## Actual isolated validation

| Stage | PASS | WARNING | FAIL | UNVERIFIABLE | NOT_APPLICABLE |
|---|---:|---:|---:|---:|---:|
| Original Phase 5A.1 capture | 291 | 4 | 5 | 53 | 3 |
| Corrected code with the original expired package | 300 | 4 | 0 | 16 | 4 |
| After one controlled sector refresh and final restart | 333 | 0 | 0 | 16 | 3 |

All five original failures now have corresponding **PASS** findings. The displayed exposure calculations were corrected; statuses were not forcibly changed or downgraded. The expired-cache replay continues to report expiration warnings and unresolved exposure. Category-dependent finding counts change when unsupported sector rows are no longer published; the complete original reports, current remaining findings and five explicit transitions remain available privately. Missing evidence itself has not been converted into verified source coverage.

The controlled refresh used the existing Yahoo sector mechanism once for the six funds: four successful new receipts and two still-unavailable equity-sector responses. No second fund refresh was needed. Exact receipt equality after restoration/restart was checked. Source observation/publication dates remain unavailable and are not fabricated from retrieval time.

The separate actual-portfolio reconciliation remains **497 PASS, zero FAIL, one unavailable**. All eleven automatic dividend configurations retain NULL manual overrides. Shares, stored basis, the approved Investor Profile and protected historical records were verified against the isolated SQLite online backup. Existing market-worker observations and previously permitted synchronization/preview metadata may advance; protected financial records did not. Genuine market observations are separately recorded privately.

Health's data-quality component now sees the same current/unresolved sector coverage as the other views, with unchanged formula and component weights. It remains a tracker availability heuristic, not an independently authenticated financial-source score. Sector coverage never establishes complete individual-security holdings or overlap.

## Verification

- **1,727 regression tests passed in 338.383 seconds**, including **22 new freshness tests** above the 1,705-test baseline. Existing tests were not weakened.
- **123 focused compatibility/dividend/exposure tests passed** in the existing lock-matched environment.
- Coverage includes fresh/expired/future/missing/invalid/naive receipts, UTC and New York/DST offsets, expiry boundaries, original-age restoration, pre/post-source capture, successful/failed refresh, partial/complete/zero coverage, fixed-income denominator preservation, invalid totals/alias accounting, independent exposure calculations, source versus holdings scope and read-only expiry invalidation.
- Actual isolated Chromium checks passed before and after the final restart: 15 checks per run, including primary sections, eight desktop/mobile widths, profile read/cancel, existing exports and the single AI control. Zero page errors or horizontal overflow. No holdings, trades or profile values were edited by browser checks.
- Actual financial validation, comprehensive JSON/Markdown export generation and the guaranteed blocked-provider AI context dry run passed after restart. One request was intercepted locally per dry run; **zero live AI calls, zero AI credits and zero SEC requests**. Detailed prompt size/privacy findings remain private.
- Python/PowerShell syntax, whitespace, privacy and final running-instance checks are recorded in the final note below.

Early broad testing exposed compatibility regressions in package identity, deterministic legacy export timestamps and alias handling; these were corrected while preserving the existing assertions. The development environment also has an out-of-range pandas version that fails an unchanged dividend dtype test. Final regression used the existing isolated lock-matched Python 3.12.10 environment; no dependency requirement, dividend formula or production environment was changed. The inherited pandas deprecation and Streamlit bare-mode warnings remain disclosed, not hidden.

## Readiness and remaining limitations

**READY WITH DOCUMENTED LIMITATIONS** for considering Phase 5B. No Phase 5B work was begun. The five material financial contradictions are resolved; complete external coverage is not required when unknown information is accurately disclosed.

Yahoo sector weights are provider-reported, receipt-current data, not independent issuer authentication. The source's observation date is not supplied. AGG/TFLO equity-sector look-through and company-level overlap remain unavailable, with their exposure retained in the unresolved denominator. A separate reviewed fixed-income methodology would be needed to resolve those instruments beyond existing economic classification; none was invented here. The retained cache must include companion provenance to qualify as current. The source TTL, future-skew policy and request limits are unchanged.

Production was neither modified, deployed nor restarted. Research features remain disabled; provider/model and version are unchanged. The isolated guarded application is left running on **http://127.0.0.1:8773/** for owner review. Changes are uncommitted and unpushed. Private data and owner reports remain outside Git.

## Final review note

Python syntax validation passed for **259 files**, all tracked PowerShell scripts parsed, and `git diff --check` passed. The exact private failure values were checked against proposed tracked changes and are absent. Private cache/owner reports and isolated databases remain ignored. Protected isolated data and running/development source-file hashes were checked; production was not modified or restarted. The final application remains on port 8773 with paid AI/SEC disabled. No commit or push was made.
