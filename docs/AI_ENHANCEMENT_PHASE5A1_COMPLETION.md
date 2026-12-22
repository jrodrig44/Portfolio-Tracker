# Phase 5A.1 — Automatic dividend resolution and override correction

Version: **2.3.0 under development**. Scope: development workspace and the existing isolated application on `http://127.0.0.1:8773/` only. No production deployment, production dividend correction, live AI request, AI credits, provider/model change, enabled research feature, commit, push, or Phase 5B work.

## Result

Added explicit automatic/manual dividend intent across the holding writer, NiceGUI editor, Streamlit/CSV normalization, market resolution, financial derivation, snapshots, independent validation, verified-event auditing and comprehensive exports. New holdings default to automatic. Intentional positive and zero manual overrides persist through ordinary edits; selecting automatic restores provider resolution. Missing information remains separate from confirmed zero through nullable resolved rates, availability and coverage.

A numeric-default/intent mismatch caused the defect: legacy Streamlit treated nonpositive annual amounts as automatic, while the newer derivation preserved finite zero as authoritative. NiceGUI still defaulted to zero. See [the lifecycle audit](AI_ENHANCEMENT_PHASE5A1_AUDIT.md) for the schema, coercion, write, import, history, source, calculation, validation and export trace and Git attribution.

Yahoo remains the primary provider. Stocks prefer its forward annual rate. Variable funds prefer a complete-window trailing distribution total; provider annual fields and raw provider yields are labeled fallbacks. No generic latest-payment multiplication is used. Explicit special/capital-gain observations are excluded; unclassified Yahoo distribution components remain a disclosed limitation. Existing authenticated event binding, frequency, cancellation and suspension safeguards remain in force. Independent Decimal validation uses the same explicit intent contract with unchanged tolerances and separate arithmetic.

## Isolated owner correction

Created a timestamped SQLite online backup and verified integrity. Returned only the eleven owner-confirmed unintended overrides to automatic, transactionally, with original-value/identity/quantity/basis predicates. No Yahoo amounts were written into manual fields. The procedure is reversible from recorded original values and idempotent. Protected holding fields, historical records, profile and production logical table signatures were verified unchanged; expected isolated market-history refresh and preview metadata updates remain permitted.

Private owner artifacts contain original rows, backup location, per-holding comparison CSV/JSON, observed fund distributions, HD investigation, before/after income and yield, Health components, complete validation transitions, stress tests, projections, reinvestment/contribution results, Snowball and milestones. They are kept under the existing ignored private directory and are not included here.

HD's provider forward annual rate was four times its trailing annual field, consistent with a quarterly-sized figure in the trailing field. The old quoted trailing yield was therefore not accepted as annual authority. This is source-field evidence, not an independently authenticated issuer declaration. Variable funds were reviewed separately; trailing distributions are not guaranteed forward recurring payments.

## Financial verification

| Application validation | Before | After |
|---|---:|---:|
| PASS | 259 | 291 |
| WARNING | 4 | 4 |
| FAIL | 20 | 5 |
| UNVERIFIABLE | 70 | 53 |
| NOT_APPLICABLE | 3 | 3 |

Fifteen prior failures resolved. The remaining five concern fund look-through resolved/unresolved values and coverage: supplied Yahoo display weights lack sufficient current independently verified source evidence. They were not suppressed. Complete outstanding warnings and unverifiable findings remain in the private report. Independent actual-portfolio reconciliation: **497 PASS, zero FAIL, one unavailable**.

Health components were mathematically checked and did not change. Previously positive quote yields could satisfy its dividend-data heuristic despite conflicting zero income. Explicit-mode yields now follow selected income. The score is not a source-reliability certificate and does not independently penalize every override conflict; this limitation is documented without arbitrary weight changes.

## Verification and safeguards

- Final complete regression suite: **1,705 passing tests in 330.122 seconds** (baseline 1,660; 45 added dividend regressions).
- New tests cover automatic defaults, missing values, CSV compatibility, share/basis edits, persistence/reload, manual positive/zero, restore automatic, legacy zero preservation, schema idempotency, source/forward/trailing precedence, variable history, special exclusion, missing/stale observations, authenticated monthly/quarterly declarations and suspension, report/AI input consistency, stress, projections and milestones.
- Browser verification: 67 checks across primary/secondary sections, eight widths, profile and appearance; zero page errors. Final post-restart primary/export checks also passed.
- Actual-portfolio share-only, basis-only and combined edits passed on a disposable online database copy; the owner database was not edited by these checks.
- Blocked-transport AI context dry run: request intercepted before transport, privacy checked, zero live AI requests. Disabled research/SEC/paid worker features remain disabled.
- Python syntax validation: **257 files passed**. `git diff --check`: **passed**.

**Phase 5B readiness remains blocked** by outstanding fund evidence/validation failures and disclosed source limitations. The corrected isolated application is left running for owner review.

## Future production correction

Instructions only: follow the separately authorized production procedure in [the audit](AI_ENHANCEMENT_PHASE5A1_AUDIT.md#isolated-repair-and-future-production-procedure). Confirm current inventory and owner intent; online-backup and integrity-check; capture original stable identities and protected fields; apply only explicitly confirmed intent changes in a guarded transaction; verify protected data and all financial views; retain a reviewed reversal path. Never clear all legacy zeros, and never run the isolated repair script against production.
