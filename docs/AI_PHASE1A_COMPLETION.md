# v2.3.0 Phase 1A completion report

Status: **under development**. Review baseline: Phase 1 `c0bcfca`, database exclusions `37bdcc6`. Version remains 2.3.0. Changes are left uncommitted for review. Phase 2 and live research are not enabled.

## Defect, accounting and numerical evidence

The original validator was executed with synthetic HD shares (20), $350 price, $6,000 basis, $9 dividend and historical availability. An application value of $20,500 returned UNVERIFIABLE with no expected value. The root cause was a boolean historical-availability gate, which disabled totals, largest holding, weights, allocation/exposure and projections regardless of current Equate ownership. The previous positive-first dividend selector could also replace explicit zero with an older positive estimate.

Current reconciliation now establishes eligibility per metric. Merrill quantities must match captured Holdings; combined shares must equal Merrill plus current Equate shares. Custody holding detail is validated separately from beneficial portfolio aggregates. Transfers, sold historical shares and already-accounted DRIPs are never added. Existing reconciliation records and ESPP methodology are untouched. Missing/conflicting current reconciliation leaves combined value/income unavailable while custody arithmetic and known basis continue. Missing external basis leaves complete combined cost/gain unavailable while known-basis gains remain testable.

Production preparation/export functions construct the synthetic test payloads:

| Scenario | Portfolio value | Known/complete basis used | Gain on that basis | Annual income | Weighted yield |
|---|---:|---:|---:|---:|---:|
| A: Merrill 20, Equate 0, history available | $17,000 | $15,000 | $2,000 | $680 | 4.00% |
| B: Merrill 20, Equate 5, external basis missing | $18,750 | $15,000 known | $2,000 known | $725 | 3.8667% |
| C: B plus verified $1,500 Equate basis | $18,750 | $16,500 complete | $2,250 complete | $725 | 3.8667% |
| Equate only: Merrill 0, Equate 5 | $11,750 | $9,000 known | $1,000 known | $545 | 4.6383% |

A HD weight is 41.1765%; B is 46.6667%. All supported source calculations pass. B complete combined basis and gain remain UNVERIFIABLE. Incorrect portfolio value ($20,500), inflated custody HD value/income, incorrect concentration, duplicate external exposure and inconsistent combined-share evidence produce discrepancies. Closed Merrill rows retain resolved market evidence for Equate-only validation. Snowball continues to exclude all HD income and contributions and retains $280 biweekly / $7,280 annually.

## Production compatibility and dividend precedence

Export holding weights and income shares are fractions for custody. Aggregate analysis weights are percentage points for beneficial ownership. Independent checks use each correct scope and denominator. Asset/economic/sector category amounts are also summed from source shares and supplied classifications; the validator does not merely reuse final amounts as expected totals. Health keeps the engine's `total_return_potential`, accepting legacy `total_return`. Monthly income is exposed explicitly as a derived export/preparation value. Currency tolerance remains one cent, aggregate rounded amounts allow one cent per row, percentages .01 point, quantities 1e-8 and Health rounding .06.

First finite explicit annual dividend takes precedence over effective annual and estimated distributions. Explicit zero stays zero, including suspensions and conflicting older positive distributions. NiceGUI quote-yield estimates fill genuinely missing data only. Tests cover Stock, ETF and REIT inputs, zero, missing and effective/estimated fallback. The pre-existing market-map regression now uses missing dividend inputs for its fallback scenario; dedicated zero tests verify the corrected behavior. Shared preparation, Analysis and exports use this NiceGUI metric frame. The independent validator uses resolved per-share input evidence and separate Decimal arithmetic. Legacy Streamlit has a separate older estimation path; that fallback policy was inspected, not redesigned in this focused phase. Raw legacy zeros lack provenance distinguishing placeholder zeros from confirmed suspension.

## Freshness and interactive verification

Shared canonical fingerprints include shares, invested amounts, classifications, dividend evidence, research/external context, fund weights, assumptions/configuration and transaction evidence. Dictionary ordering and regeneration timestamps do not cause false changes. Cached price-derived yield, market cap, PE and historical price returns are excluded from the material research fingerprint; dividend rates, ratings and analyst targets remain material. Price-only changes remain MARKET_MOVEMENT; material changes are OUTDATED; unchanged snapshots CURRENT; legacy missing fingerprints UNKNOWN. Results retain original capture fingerprints throughout execution and persistence. A mocked provider changes live quantities during its request; the completed result retains its original fingerprint and compares OUTDATED against the changed inputs.

The UI retains the warning component and immediately changes its visibility after successful persistence using a new snapshot comparison. The visible saved report is restored when a section rerenders, preserving it across failed requests. Freshness labels and persisted final-request diagnostics remain available after restart.

Actual NiceGUI / mocked-provider browser checks verified adjacent global buttons, access across tabs, one request per deliberate click, no requests on startup/navigation/refresh/reload, report persistence, sale → visible outdated warning → one manual success → immediate warning removal, reversal → outdated, simulated failed response → prior report and warning retained, desktop and 390px mobile layout with 44px controls and no overflow. The workflow emitted no page errors and used exactly three mocked requests. Browser evidence remains ignored in `validation/phase1a-browser/` and `validation/phase1a-workflow/`. A real server restart check verifies restored report, OUTDATED status, diagnostics and zero new provider requests. No real AI credits were consumed.

## Request compaction and reproducible benchmark

`compact_validation_report` excludes PASS records and internal IDs, retains every confirmed failure and actionable warning with financial values/differences, and groups repeated unavailable evidence only by identical section/metric/reason with ticker coverage and counts. Full reports remain local in existing successful snapshot/history metadata. No fixed 150-item truncation remains. All represented findings have detail coverage, omitted_detail_count is zero, and the complete request budget rejects oversized requests without silently dropping failures. Tests retain 200 failures and verify local reports are unchanged.

The offline benchmark executes the original validator from `c0bcfca` and the improved validator on identical synthetic production payloads, using the same request builder, instructions and response-template envelope. Baseline serialization reproduces the former first-150 non-PASS payload. Thus this is a controlled replay of validation/prompt construction, not a paid historical provider measurement. The synthetic eleven tickers are HD, JEPI, SCHD, O, SDIV, GOOD, IEFA, AGG, APLE, TFLO and NVDA. Cases include HD history, missing external basis/classifications/look-through, repeated limitations, zero confirmed failures, multiple failures and a larger 110-position case.

| Case | Validation chars before → after | Complete request chars before → after | Estimated input tokens before → after | Request reduction |
|---|---:|---:|---:|---:|
| 11 holdings, no failures | 29,213 → 1,769 | 39,205 → 11,761 | 9,802 → 2,941 | 70.00% |
| 11 holdings, 12 failures | 34,196 → 4,072 | 44,188 → 14,064 | 11,047 → 3,516 | 68.17% |
| 110 holdings, 111 failures | 69,064 → 24,415 | 82,105 → 37,456 | 20,527 → 9,364 | 54.38% |

Estimated savings are 6,861, 7,531 and 11,163 input tokens respectively. Every improved-case failure is retained. Machine-readable measurements: [AI_PHASE1A_BENCHMARK.json](AI_PHASE1A_BENCHMARK.json).

Final transmitted prompt diagnostics include original/compact context sizes, before/after validation sizes, response template size, complete prompt characters and ceil(characters/4) estimated input tokens. Success metadata adds estimated output tokens, model and elapsed preparation/provider time before persistence. These values survive restart and are displayed. Actual request-scoped credits are unavailable from the retained transport and remain unknown; no credit amount is invented. Complete private prompts are not logged.

## Regression, privacy and review scope

Twenty-one new behavioral unittest cases supplement the 709-test baseline. Existing HD, transaction, financial, AI, snapshot, compaction and lifecycle coverage remains enabled. The isolated runner redirects implicit production databases and blocks live HTTP. The initial sandbox run's only failure was the existing Windows CIM permission check; normal process-inspection permissions allow that check. Final complete regression: **730 tests, 0 failures, 0 errors, 0 skips**, 163.373 seconds (`.phase1a-final-full.log`). Focused new/foundation tests: **45 passed**, including the strengthened in-request edit assertion. Python compilation of all changed Python files, PowerShell parsing of the unchanged root launchers, database exclusion checks and documentation/version consistency were also verified. `git diff --check` passed after removing a trailing documentation blank line.

No schema change was needed. Existing verified migration backups, snapshot history and failed-success preservation remain intact. No production database was modified. No tracked database files were found under data; recursive database/backup exclusions from `37bdcc6` are preserved, with only local test tooling/evidence exclusions added. No credentials, private records or generated private reports were added to Git. No commit or push was made. Synthetic servers were shut down; one old synthetic helper that had released its port but survived shutdown was identified by exact command line, parent PID and creation time and stopped directly. Intermediate browser assertions were refined to select the latest rerendered component when hidden prior panels retained matching text; the final workflow and restart checks passed.

Modified implementation: `portfolio_validation.py`, `portfolio_snapshot.py`, `portfolio_ai.py`, `portfolio_export.py`, `beneficial_exposure.py`, `nicegui_app/main.py`, `nicegui_app/services/calculations.py`, `nicegui_app/services/integrated_ai.py`. Test changes: `tests/manual_closed_positions.py`, `tests/test_nicegui_phase1_parity.py`; new `tests/test_phase1a_validation.py`, `tests/benchmark_phase1a.py`, `tests/browser_phase1a.py`. Documentation: both READMEs, existing v2.3.0 CHANGELOG entry, architecture/completion notes, this report, benchmark JSON and `.gitignore`. Meaningful comments explain custody/beneficial scope, known basis, zero precedence, source category sums, retained warning behavior, complete-request estimates and evidence grouping.

Reproduce with the existing isolated interpreter:

```powershell
$env:PYTHONPATH='C:/ptvenv/Lib/site-packages'
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m unittest tests.test_phase1a_validation tests.test_integrated_ai_foundation
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe tests/run_isolated_regression.py
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m tests.benchmark_phase1a
```

Browser commands use the existing test server with `--mock-integrated-ai`; run `tests/browser_integrated_ai.py URL --output validation/phase1a-browser` and `tests/browser_phase1a.py URL --output validation/phase1a-workflow`. Restart the same marked temporary root, then use `--restart-check` on the latter script. Playwright was installed only into ignored temporary tooling, without production dependency changes.

Remaining limitations: source evidence quality cannot be proved by arithmetic; incomplete historical purchase/reversal history and unavailable look-through remain evidence limitations. Missing reconciliation prevents complete beneficial verification. Price-only recognition assumes structural inputs are stable; optional cache disappearance can conservatively mark results outdated. Legacy zero-dividend provenance is unavailable. Exact provider tokenization, request-scoped credits and live retrieval are unverified. Full semantic verification of Health explanations and overlapping look-through is future work. Phase 2 readiness recommendation: review these corrective changes and preserve manual execution, source scopes and freshness checks before any later presenter integration; Phase 2 is not implemented here.
