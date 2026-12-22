# AI Enhancement Phase 5B.4D.1 — Controlled Segmented Execution and Live-Test Readiness Hardening

Status: **offline only**. No live AI, discovery, balance or research request was made; no credits were consumed; no production `.env`, model setting or port 8773 process was touched. Nothing is committed. Version remains 2.3.0 (under development). Phase 5B.4E has not been started.

## 1. Controlled execution

A private acceptance mechanism (`portfolio_ai_acceptance.py`) authorizes segments independently. It is configured only by environment variables and has no UI control; the normal single-button workflow is unchanged.

| Variable | Meaning |
| --- | --- |
| `ONEMIN_AI_AUTHORIZED_SEGMENTS` | `A`, `B`, `C`, a list such as `A,B`, or `ALL`/unset (normal behaviour). Anything else is rejected before any work. |
| `ONEMIN_AI_CONTINUE_SNAPSHOT` | Snapshot id of an earlier controlled run to continue. Requires an explicit segment list. |

Rules: A-only buys A. B-only requires a valid A checkpoint. C-only requires valid A and B checkpoints. A segment that is not authorized and precedes an authorized one must be loaded from a checkpoint; it is **never regenerated**. Controlled authorization requires the `segmented_sequential` strategy and otherwise fails with a configuration error before any request.

**Intentional stop vs failure.** When the last authorized segment finishes and a later one is not authorized, the run raises `AuthorizationStop`. It is reported as `stop_type=authorization_stop`, `provider_failure_category=authorization_stop`, message "Controlled stop (not a failure)…", `publication_status=not_published`. Provider, timeout, validation and cross-check failures keep their own categories, so the two can never be confused.

## 2. Durable admission protection

One exclusive-create record per (snapshot, segment) is written **before** transport. It is not reset or retried by double clicks, refreshes, restarts, concurrent sessions, 504/524/timeouts, or a process that dies after the record is written (treated as consumed). Outcomes are appended as separate `*.outcome.json` files; the admission record itself is never edited.

**Proceeding after a failed or expired execution.** A consumed admission is permanent for that snapshot. A separately authorized new execution must start from a **new snapshot** (a fresh capture, without `ONEMIN_AI_CONTINUE_SNAPSHOT`), which gets its own three records. Old records, checkpoints and outcomes stay as history and are never deleted by the software. Operators must not delete admission files to "unlock" a run.

## 3. Checkpoint hardening

* The digest covers binding, payload, creation time and usage. Non-finite, malformed, non-positive, future (>5 min skew) and expired (24 h) timestamps are rejected.
* The binding covers snapshot, material fingerprint, provider, model, transport, schema hash, strategy and contract versions, segment, evidence hash, investor-profile hash, analysis instructions/question hash, generation-settings hash (allowance, effort, strict-output mode) and an upstream hash. Segment C is bound to the exact A/B interpretations it was shown.
* Every reused checkpoint is revalidated with the segment validator. Missing, invalid or expired checkpoints never trigger regeneration.
* Restart continuation: `SnapshotStore` persists the immutable snapshot of a controlled run (integrity digest, creation time, 24 h expiry). A continuation restores that snapshot; if the portfolio changed materially (`freshness == outdated`) or the stored snapshot is missing/corrupt/expired it is refused ("a complete new execution is required"). Market-only movement is permitted, exactly as in the existing freshness policy; the 24 h limit cannot be bypassed.

## 4. Provider-response accuracy

* The fabricated aggregate `provider_finish_reason='stop'` is removed. It is reported only when every current segment reported the same non-null reason; per-segment reasons are kept in `provider_finish_reasons`.
* Truncation (`length`), refusal, `content_filter`, empty/truncated JSON and unexpected returned model ids (anything but the requested id or `requested-<suffix>`) are rejected with distinct categories and never published or checkpointed.
* Unknown usage, credits and finish reasons remain `None`/unavailable.
* Each record carries `cost_scope` (`current_execution` or `previous_execution`); totals and credit summaries cover the current execution only, with reused-checkpoint costs reported separately.

## 5. Cross-segment consistency (blocking unless noted)

REDUCE/CONSIDER_REPLACEMENT holdings receiving contributions; the employer ticker in any proposal (primary or alternative); an employer holding marked ACCUMULATE at ≥25% allocation; percent proposals ≠100; amount proposals ≠ budget; negative/duplicate entries; foreign/duplicate/missing sections; snapshot mismatch; incomplete holding coverage. Recorded as findings (not blocking): employer ACCUMULATE below the threshold, employer research candidates, research-candidate vs REDUCE conflicts. Unsupported numerical claims fail segment validation. Model output is never rewritten.

## 6. Offline acceptance rehearsal

`tests/test_ai5b4d1_controlled.py` (39 tests; blocked transport, synthetic responses): A-only submits exactly one request and stops; B-only and C-only continue across restarts without resubmitting earlier segments; full sequential only when authorized; missing upstream checkpoints send nothing; A failure blocks B/C and B failure blocks C; 504/524 consume admission with exactly one POST and no retry; changed portfolio, corrupt/expired/future snapshots and checkpoints block continuation; concurrent/double-click admission yields one winner; binding mismatches (model, instructions, settings, profile, evidence, upstream) are rejected; finish reasons/usage are not fabricated; current vs previous costs separated; the end-to-end `execute_manual_analysis` path publishes exactly one assessment only after C, and partial or failed runs leave the previously published assessment intact.

## 7. Blocked-transport benchmark (authorized isolated portfolio, 11 holdings, repeated)

| Segment | Counted chars | Schema chars | Completion allowance | Expected visible output | Tokens/s needed to use the full allowance in ~110 s |
| --- | --- | --- | --- | --- | --- |
| A | 29,308 | 4,153 | 4,500 | ~1.1k tok | ~41 |
| B | 27,789 | 4,625 | 8,500 | ~2.7k tok | ~77 |
| C | 61,335 | 6,587 | 7,500 | ~2.3k tok | ~68 |
| Single request (failed 5B.4C) | 90,421 est. / 92,329 live | 11,929 | 16,000 | — | ~136 |

Illustrative credits (owner rates, tokens≈chars/4, **estimates only**): about 360k / 543k / 909k combined (low/typical/higher) versus about 318k / 501k / 867k single; peak reservation (C) ≈ 317k, sum of reservations ≈ 793k. A-only is the cheapest and smallest-risk first step. The segmented total costs more than the single request, in exchange for a much lower per-request timeout risk. Timing risk is unmeasured: the only live data point is a 120 s gateway timeout for the single request. 100 holdings is rejected locally for segment B (output cap). Details: `docs/AI_ENHANCEMENT_PHASE5B4D1_BENCHMARK.json`.

## 8. Verification

See the final section of the owner report for command results. Full-suite, dependency validation, `pip check`, compile and `git diff --check` results are recorded at the end of this file.

## 9. Limitations

* No live segmented guard harness exists yet (a private three-record guard bound to the live endpoint is a prerequisite for any live step).
* An admission written before a crash is treated as consumed, which can forfeit a segment that was never sent. That is deliberate.
* Provider credit use, real latency and model compliance with the strict per-segment schemas are unverified.
* Unauthorized-segment checkpoints expire after 24 h, so A→B→C must complete within that window.

## Verification results

* Locked environment (Python 3.12.10): full suite **1,905 tests, OK** (1,866 existing + 39 new in `tests/test_ai5b4d1_controlled.py`; the 27 segmented tests were updated for the stricter rules).
* `dependency_validation`: all declared and locked dependencies installed and conflict-free. `pip check`: no broken requirements.
* `py_compile` on all changed modules and `git diff --check`: clean.
* Port 8773 / PID 5124 still listening and untouched. No live, discovery, balance or research request was made.
