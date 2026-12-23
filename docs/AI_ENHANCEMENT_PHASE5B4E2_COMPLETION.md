# AI Enhancement Phase 5B.4E.2 — Controlled Live Segment B Acceptance Test

Result: **BLOCKED — CORRECTIONS REQUIRED.** The continuation was refused by the existing freshness check before any request was built, so **no paid request was made, the Segment B authorization was never armed, and nothing was consumed.** Exactly as instructed, the test stopped and no code, validation or expiry was modified or bypassed. Nothing is committed; the version remains 2.3.0 under development.

## Request counts
| Segment | Provider requests this phase |
| --- | --- |
| A | 0 (reused from checkpoint in the offline diagnostic only) |
| B | 0 |
| C | 0 |

No balance, discovery, SEC or research request was made. The live guard still holds only the consumed Segment A authorization; the new Segment B approval was never created.

## Environment and preflight
Reviewed code `1f466ed` plus documentation commit `76b8ccb` (the only difference is one documentation file); clean tree; 121 source files byte-identical in the isolated application; both databases backed up (`integrity_check` ok); locked dependencies and `pip check` clean; historical admission records, the Segment A checkpoint, snapshot, admission and authorization records and the provider evidence were hashed before and after and are byte-identical; protected tables unchanged. Continuation window checked: at 2026-12-22 23:08 UTC the deadline (2026-12-23 22:36:41 UTC = 5:36:41 PM EST) was about 23.5 hours away, so time eligibility was satisfied.

## Cause of the block (exact)
The isolated application was restarted with the Segment B settings (`ONEMIN_AI_AUTHORIZED_SEGMENTS=B`, `ONEMIN_AI_CONTINUE_SNAPSHOT=<original snapshot>`, cap 8,500), in a rehearsal mode with a disposable copy of the runtime records and a never-armed disposable guard. The single rehearsal click was refused in 1.2 s at the first stage: the stored snapshot is `outdated` (`material_fingerprint` differs). A field-by-field comparison of the stored and the freshly captured snapshot shows that **the only differences are regenerated retrieval timestamps**: `dividend_retrieved_at` on each of the eleven holdings and `fund_exposure_eligibility.evaluated_at`. All prices, quantities, dividend values, profile, ESPP/employer settings, assumptions, validation context and research context are identical.

These timestamps are inside the material fingerprint, and the application re-retrieves them on every start (and on background refreshes). Therefore **any application restart changes the material fingerprint and invalidates continuation of an otherwise unchanged snapshot.** Because the environment switch from Segment A to Segment B requires a restart, the continuation as specified cannot pass the existing freshness check without a code correction. This is a defect in the design of the material fingerprint for controlled continuation, not a data change and not an expiry problem. The freshness check was not bypassed in any live or rehearsal run.

## Diagnostic rehearsal (disposable records, blocked transport; no freshness gate involved)
To still examine the downstream path I ran `run_ai_analysis` directly with the stored snapshot (the freshness gate lives upstream in the integrated service and was neither patched nor skipped) against a disposable copy of the runtime records, with a mock transport:
* The original A checkpoint loaded and passed integrity and revalidation (`checkpoint_reused`, previous-execution cost scope); A was never submitted. Raising the runtime cap from 4,500 to 8,500 did not change A's effective 4,500-token allowance and did not invalidate its binding.
* Only Segment B reached transport (one intercepted call; C stayed `planned`); the B admission was written to the disposable copy only; the A checkpoint, snapshot and A admission files stayed byte-identical.
* Application validation on the stored snapshot: 333 pass, 0 warnings, 0 failures, 16 unverifiable, 3 not applicable.
* Segment B request: model `gpt-6.2-sol`, strict JSON Schema, effort low, `max_completion_tokens` 8,500, body keys limited to the documented set, `store=false`, `stream=false`, snapshot id present, all eleven holdings present, employer ticker and ESPP present; privacy scan clean.
* **Counted size on the wire: 27,799 characters** (message content 23,174 + response-format 4,625) versus the 27,789 benchmark (+10). The planner's figure is 27,836 (+47 against the benchmark) because it counts 37 characters of role labels that are not sent.

## Reconciliation of the Segment A count (29,299)
Wire total = message content 25,146 + response_format 4,153 = **29,299**. The recorded "prompt 25,147" is the two messages joined with one newline (+1). The recorded "schema 4,051" is the inner schema only; the surrounding `{"type":"json_schema","json_schema":{"name":…,"strict":true,"schema":…}}` wrapper adds 102 characters (4,051 + 102 = 4,153). The dry-run figure 29,271 used a prompt 29 characters shorter and included the same 4,153; the planner additionally over-counts by 37 role-label characters. These are bookkeeping differences, not hidden content. For B, wrapper overhead is 104 (schema 4,521 + 104 = 4,625).

## Not performed because the live request was not reached
The eleven-holding evaluation, the asset-class quality review and the Segment A/B consistency comparison require an actual Segment B response and could not be produced. Readiness for Segment C: not applicable.

## Remaining continuation eligibility
Time window still open until 5:36:41 PM EST on Dec 23, 2026 (checkpoint 5:37:08 PM EST), but continuation cannot pass the freshness check as long as the fingerprint includes regenerated retrieval timestamps.

## Corrections required (not implemented here, owner decision)
1. Exclude pure retrieval and evaluation timestamps (`dividend_retrieved_at`, `fund_exposure_eligibility.evaluated_at`) from the material fingerprint, as market fields already are, and let controlled continuation recompute the stored snapshot's material fingerprint from its stored data so the existing Segment A snapshot can still be continued. This needs tests showing that real material changes (quantities, profile, dividends values, assumptions) still refuse continuation; or
2. Accept a new complete controlled execution (a fresh Segment A request on a new snapshot, then B), which spends the Segment A cost again; or
3. Provide a way to switch the authorized segment without restarting the process, noting that background refresh can regenerate the same timestamps.
