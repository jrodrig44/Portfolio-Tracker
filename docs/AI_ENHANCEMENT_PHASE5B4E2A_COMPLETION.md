# Phase 5B.4E.2A — Snapshot Freshness Correction and Segment B Continuation Recovery

Version remains **2.3.0 under development**. Offline only. **No live AI request, no live authorization armed, no credits consumed, no balance/discovery/SEC/research request.** Nothing committed or pushed.

**Classification: BLOCKED — CORRECTIONS REQUIRED** (the code correction is complete and verified; continuation is not eligible against today's evidence — see "Readiness").

## 1. Root cause (verified independently)

`fingerprint_data()` already drops `generated_at, fetched_at, updated_at, retrieved_at, snapshot_timestamp, last_attempt_at, evaluated_at`. It does **not** drop `dividend_retrieved_at`, which is a different key name and is regenerated for every holding at every application start.

Raw vs normalized difference between the stored Segment A snapshot (`324ce30b…`) and the real capture from the Phase 5B.4E.2 restart (material rule reproduced exactly: both stored and fresh material fingerprints matched):

| | Differences |
|---|---|
| Raw snapshot data | 12: `inputs[0..10].dividend_retrieved_at` (11) + `fund_exposure_eligibility.evaluated_at` (1) |
| After existing normalization | **11**: only `inputs[].dividend_retrieved_at` |

So `evaluated_at` was a raw difference but never contributed to the mismatch (the Phase 5B.4E.2 report attributed it to the fingerprint incorrectly; corrected here). All values, quantities, cost basis, dividend amounts/source/mode/method/status/basis, profile, ESPP/employer settings and assumptions were identical.

## 2. Correction

[portfolio_snapshot.py](../portfolio_snapshot.py)

* One explicit, narrow rule: `REGENERATED_INPUT_FIELDS = {'dividend_retrieved_at'}`, applied only to the per-holding `inputs` rows of a **comparison (version 2)** fingerprint. No blanket timestamp or date removal.
* The version 1 algorithm is byte-for-byte unchanged (`_fingerprints(..., comparison=False)`), so every stored snapshot, checkpoint binding, `material_fingerprint` and saved assessment stays valid.
* The staleness that matters financially is preserved: `resolve_dividend` turns an old receipt into `dividend_status='stale'`, and `dividend_status` stays compared. Fund-weight expiry is carried by `fund_exposure_eligibility.source_status.*.eligibility` (and `ttl_seconds`), also still compared. A newer receipt therefore cannot launder expired or changed evidence.
* `comparison_fingerprints(snapshot)` rebuilds the normalized comparison **in memory** from the snapshot's own stored data. `verified_comparison(snapshot)` first reproduces the original version 1 fingerprint **and** material fingerprint from that stored data; any mismatch or parse failure raises `SnapshotReconstructionError` (fail closed).
* `freshness()` uses the comparison fields when a saved assessment carries them; otherwise it behaves exactly as before (market movement vs outdated unchanged).

[portfolio_ai_acceptance.py](../portfolio_ai_acceptance.py): `apply_snapshot_policy` loads the stored snapshot (integrity, expiry, identity checks as before), calls `verified_comparison`, and compares normalized fingerprints. It still returns the **original stored snapshot object** (original id, fingerprints, payload) so checkpoint bindings are untouched. No snapshot id, holding or value is hardcoded (tested).

[portfolio_ai.py](../portfolio_ai.py): a published assessment now also records `comparison_version/comparison_fingerprint/comparison_material_fingerprint`, so the later freshness checks (post-publication display, page load after a restart, Analysis/Health/Insights services) do not move the same false rejection downstream. A continued assessment keeps its original `fingerprint`/`material_fingerprint`.

Downstream review: the pre-request guard, publication guard, source-revision and profile checks compare within one run (unaffected by a restart); checkpoint binding uses the stored snapshot's original material fingerprint (unchanged); assembly/cross-checks/validation have no fingerprint comparison. The only other restart-sensitive comparison was the saved-assessment freshness label, now covered.

## 3. Tests

New [tests/test_ai5b4e2a_freshness.py](../tests/test_ai5b4e2a_freshness.py): **22 tests**, 8 of which fail when the correction is disabled (verified). Coverage: identical data after restart; retrieval-only and evaluation-only timestamp changes; stored legacy snapshots remain comparable; snapshot/checkpoint/admission files byte-identical; changed shares, cost basis, dividend amount, dividend source/mode/method/status/basis, profile (risk, horizon, contributions, ESPP, employer ticker), fund exposure eligibility/TTL/verification/coverage, assumptions, research, transactions, holdings inventory all refuse; a newer receipt with stale/missing status is refused; expired snapshot, corrupt/missing/tampered records and a re-signed record whose data no longer reproduces its fingerprints all fail closed; market movement keeps its treatment; a real `run_ai_analysis` A → restart → B → C sequence (mocked) reaches publication with A never regenerated and the published result stays comparable; a consumed admission cannot be reused.

Locked environment (Python 3.12.10): **1,946 tests, OK** (1,924 existing + 22 new; also 1,924 passing with the correction applied before the new tests were added). `dependency_validation` clean, `pip check` clean, `py_compile` clean, `git diff --check` clean.

## 4. Offline rehearsal on the real isolated application and original A records

Two stages, because the real application can only reproduce a *current* capture while its evidence is current:

**a. Real application, real UI click (rehearsal mode, disposable runtime copy, disposable unarmed guard, network blocked).** The isolated application was restarted with the corrected code and the Run AI Analysis button clicked once. It was refused at the first stage (1.2 s), zero requests, nothing consumed. The refusal is now **legitimate**: the remaining differences against the original A snapshot are (see section 5) expired fund-weight evidence and dividends marked stale; `dividend_retrieved_at` no longer contributes.

**b. Real `execute_manual_analysis` workflow, mocked transport, disposable copies and a disposable database.** `prepare_snapshot` was the only substitution: it returned the real capture the isolated application produced during its Phase 5B.4E.2 restart (2026-12-22 23:12 UTC, evidence still current). Everything else is the production workflow: continuation gate, stored-snapshot restoration, checkpoint revalidation, admission ledger, validation, assembly, publication guard and persistence.

| Check | Result |
|---|---|
| Legacy rule vs that capture | outdated (the original false rejection) |
| Corrected rule vs that capture | **current**; no remaining differences |
| Original snapshot restored | yes; original fingerprints unchanged |
| A checkpoint | revalidated, `checkpoint_reused` (previous execution), allowance **4,500**, never regenerated |
| B | allowance **8,500**, 27,799 counted characters on the wire, 11/11 holdings, employer ticker and ESPP present, snapshot id present |
| Transport (B-only run) | exactly 1 call (B); C `not_authorized`; controlled stop; nothing published |
| B then C run (separate disposable copy) | calls B and C only; C allowance 7,500; 62,227 counted characters (limit 100,000); final validation and cross-checks passed; published to a **disposable** database, 11 holdings |
| Published result freshness | `current` against the restart capture; `outdated` after a shares change; `outdated` against expired evidence |
| Negative controls on real data | shares, cost basis, dividend amount, dividend source, risk tolerance, ESPP, expired eligibility → all `outdated`; a 5% price move → `market_movement` |
| Original A records | all 4 files byte-identical after both runs |

The mocked responses are synthetic fixtures; no mocked result touched the isolated application's own databases.

## 5. Why live Segment B is not eligible today (distinct from the fixed defect)

Against the real capture at 2026-12-23 01:49 UTC (the corrected comparison, nothing else changed):

1. **Fund-weight evidence expired.** The stored weights were retrieved at 22:35:31 UTC (5:35:31 PM EST Dec 22) with a 3,600-second TTL, so they expired at **6:35:31 PM EST Dec 22**. They are refreshed only by the controlled sector refresh used before Segment A, not by application start. Eligibility changes `current → ineligible` ("Fund weights are expired or future-dated"). This is real evidence expiry and must refuse.
2. **Existing UTC/local date defect (not changed here).** `portfolio_dividends.resolve_dividend` compares the UTC receipt date with the *local* `date.today()`. Between local 7:00 PM EST and midnight the UTC date is already tomorrow, so a fresh receipt is treated as future-dated and the dividend becomes `stale` with no dividend amount. This affected all 11 holdings in the capture. It does not apply between 12:00 AM and 7:00 PM EST, which covers the whole remaining window. Changing it would alter an expiry safeguard, so it was not touched; it is recommended for a separate review.

## 6. Eligibility and expiration (Eastern Time)

* Stored snapshot `324ce30b922340c9aa0186de820c9bac`: effective expiration **5:36:41 PM EST, December 23, 2026** (unchanged; checkpoint expires 5:37:08 PM EST).
* Record integrity: snapshot, A checkpoint, admission and Segment A authorization/consumption records byte-identical before and after.
* Isolated databases: unchanged except the application's own daily live-valuation upsert (`live_portfolio_snapshots`, date 2026-12-22, value 17,045.28 → 16,925.05 at the next application start). No AI table changed.

## 7. Readiness — BLOCKED — CORRECTIONS REQUIRED

The fingerprint correction is done and verified. For the original Segment B live test the owner must still decide and perform, in a later phase:

1. Run after 12:00 AM EST Dec 23 and before 5:36:41 PM EST (avoids the 7:00 PM–midnight defect window).
2. Authorize a controlled, sector-only fund-weight refresh immediately before the click (as before Segment A), then re-verify the gate offline. If Yahoo's refreshed weights or dividends differ from those in the original snapshot, continuation is correctly refused and a new complete execution is required.
3. Click within the 1-hour fund-weight TTL.

State at the end of this phase: isolated application running on port 8773 (new code, live mode), guard installed, **unarmed**, 1 authorization (Segment A, consumed); no Segment B authorization exists.
