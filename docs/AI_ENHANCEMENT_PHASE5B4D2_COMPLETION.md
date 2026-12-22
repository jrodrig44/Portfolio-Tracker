# AI Enhancement Phase 5B.4D.2 — Private Live Acceptance Guard and Final Segment A Preflight

Status: **offline preparation only.** Zero live AI, discovery, balance, research or SEC requests; zero credits; no production `.env`, port 8773 or financial-calculation changes; no external data refresh. Nothing committed (base commit `b726685`, Phase 5B.4D.1). Version remains 2.3.0 under development. Phase 5B.4E.1 is not started.

**Readiness: READY FOR OWNER AUTHORIZATION.** The guard is not armed anywhere; live execution stays disabled until the owner separately authorizes it.

## 1. Segmented acceptance guard (`portfolio_ai_live_guard.py`)

A second, independent layer at the HTTP boundary (below the application's admission ledger). `install()` wraps `httpx.Client.request`, blocks asynchronous provider calls and the unified 1min.AI transport, and passes every `*.1min.ai` request through `AcceptanceGuard.admit()`.

Admission requires all of: one intact, unexpired, unconsumed owner authorization (exactly one; zero or several fail closed); `POST` to the exact OpenAI-compatible endpoint with Bearer auth; only documented body keys; model `gpt-6.2-sol`; `stream=false`, `store=false`; strict JSON Schema; `reasoning_effort=low`; `max_completion_tokens` exactly 4500 (integer); the request's schema segment equal to the authorized segment; `ONEMIN_AI_EXECUTION_STRATEGY=segmented_sequential` and `ONEMIN_AI_AUTHORIZED_SEGMENTS` equal to the authorized segment; counted characters ≤ 100,000; outbound privacy scan (email, Windows/local paths, SSN, raw statements, configured secrets). Only then is the consumption record created by **exclusive create + fsync, before the request is released**. Any unexpected exception fails closed.

* The allowance belongs to the **approval**, not a snapshot, session, process or click: a new snapshot, restart, second click or concurrent session cannot reset it. A refused (invalid) request does not consume it.
* No retry/fallback: a second request under one approval is always refused; a 504/524/error still leaves the approval consumed. Outcome notes are append-only and cannot restore consumption.
* Missing, unreadable, corrupt, tampered, expired (max 4 h), ambiguous or mismatching records block execution. Approval ids cannot be re-used; a new approval needs a new explicit owner call while none is open.
* Disabled by default: no authorization records exist anywhere for live use; arming is an explicit owner act (`arm()` with an owner reference). Only Segment A is armable. B/C additionally require `permit_future_segments=True`, the **original validated snapshot id**, and an explicit completion limit; the guard then checks the continuation snapshot env variable and that the snapshot id appears in the request. They are not authorized now.

Private installer (outside Git, not run): `data/phase5c-private/phase5b4d2_live_guard.py`. Records live outside Git under the private session folder.

## 2. Controlled-stop reporting

An intentional stop after a validated segment is now a distinct status end to end: `run_ai_analysis` logs `ai_controlled_stop` (not `ai_request_failed`); the integrated service returns before any publication with `execution_status=controlled_stop`, `publication_status=not_published`, `persistence_status=not_saved`, no `failure_category`, `last_stage=controlled_stop`, and emits `ai_controlled_stop` instead of `ai_failed` (no partial AI assessment and no financial publication is written, and the previous assessment is untouched); the NiceGUI page shows an informational "Controlled stop" message instead of a negative failure notification. Genuine failures are unchanged.

## 3. Continuation

Covered by the guard (B/C arming rules above) and by the 5B.4D.1 checkpoint/snapshot machinery; the rehearsal confirms a B-only continuation against the original snapshot sends only B, with its own 8,500 limit, and never resends A.

## 4. Offline rehearsal (`tests/test_ai5b4d2_guard.py`, 19 tests; disposable records, socket-level send mocked below the guard)

Through the real `run_ai_analysis` → `OneMinOpenAIClient` → httpx path: one authorized A request passes (correct model/effort/limit/strict schema) and ends in a controlled stop with a validated private checkpoint; B and C cannot execute even when the app is mis-authorized for all three; a second click, a new snapshot, a restart and concurrent sessions cannot submit again; missing authorization, wrong model, wrong effort and unauthorized requests block with the allowance intact; HTTP 504 consumes the authorization with no retry; every other provider URL (models, features, async, unified client) is blocked; no partial assessment or financial record is published and existing assessments are preserved; genuine failures still log as failed.

## 5. Final Segment A preflight

See the private readiness report (kept outside Git). Summary: gpt-6.2-sol, low effort, 4,500 completion tokens, 25,155 prompt + 4,153 schema = 29,308 counted characters (~7.3k input tokens), estimated 77k / 119k / 179k credits (low / typical / reserved maximum; illustrative), one request, timeout exposure bounded by one 2-minute deadline; privacy checks negative; last financial validation FAIL 0. Market and fund-enrichment data were not refreshed and must be in the authorized preflight.

## 6. Verification

Results are appended below.

## 7. Limitations

* The guard is verified only against mocks; real-provider behaviour is untested by design.
* A consumed approval is never restored; a crash after consumption forfeits the allowance (deliberate).
* Credits and latency are estimates.

### Verification results
* Locked environment (Python 3.12.10): full suite **1,924 tests, OK** (1,905 existing + 19 new).
* `dependency_validation`: all declared and locked dependencies installed and conflict-free; `pip check`: no broken requirements.
* `py_compile` on all changed modules and `git diff --check`: clean.
* Port 8773 (PID 5124) still listening and untouched; no live-guard authorization record exists.
