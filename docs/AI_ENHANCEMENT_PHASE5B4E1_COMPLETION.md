# AI Enhancement Phase 5B.4E.1 — Controlled Live Segment A Acceptance Test

Result: **PASS — READY FOR SEGMENT B REVIEW.**

Exactly one owner-authorized paid generation request was made (Segment A). Segments B and C were not submitted. No retry, discovery, balance, SEC or external-research request occurred. No correction was implemented during the test, nothing is committed, and the version remains 2.3.0 under development. The actual analysis, snapshot identifier and portfolio-specific evidence are in a private owner report outside Git.

## 1. Environment
* Reviewed commit `1f466edd690808765289bcfd64d8cf8c49a9845a` (clean tree) overlaid on the isolated application only (121 source files, hashes equal to the commit); online backups of both databases verified (`integrity_check` ok). Production and its `.env` untouched. Port 8773 restarted on the new code with the guard installed (unarmed).
* Locked environments: `dependency_validation` and `pip check` clean in both the test and the isolated-application interpreters (Python 3.12.10).
* 375 relevant AI, contract, workflow, diagnostics and guard tests passed.
* Historical admission records (5B, 5B.2, 5B.4C) byte-identical before and after.

## 2. Financial preflight
Existing Yahoo refresh functionality ran for quotes and fund sector enrichment (market closed; quotes are the 2026-12-22 close). SEC and research stayed disabled. Application validation: 333 PASS, 0 WARNING, 0 FAIL, 16 UNVERIFIABLE, 3 NOT_APPLICABLE. Independent reconciliation: 497 PASS, 0 FAIL, 1 UNAVAILABLE. Eleven holdings preserved, automatic dividend resolution preserved, Investor Profile (including the regular and separate ESPP contribution amounts and the employer-ticker exclusion) verified unchanged. Unavailable evidence: sector weights for two bond funds (not provided by Yahoo), underlying fund holdings (look-through partial), several issuer-level inputs recorded as UNVERIFIABLE (independent-source arithmetic not available). No material discrepancy.

## 3. Guard
The private installer was inspected, then installed in the isolated process. In-process probes confirmed that, unarmed, the real HTTP transport refused a request before any socket was opened (`GuardError`), that an unapproved-size request and a models-discovery call were refused, and that DNS for the provider is blocked outside the guarded call. Bypass resistance (new snapshot, restart, second click, concurrent sessions, wrong model/parameters, 504 without retry) was verified in the 5B.4D.2 rehearsal on disposable records. A defence-in-depth check additionally refuses any request more than 2% larger than the approved dry run.

## 4. Configuration and dry run
1min.AI, OpenAI-compatible, `gpt-6.2-sol`, `segmented_sequential`, segment A only, strict JSON Schema, reasoning effort low, 4,500 completion tokens, one request, no retries, no fallbacks. The blocked-transport dry run on the refreshed data gave 25,118 prompt + 4,153 schema = 29,271 counted characters (previous benchmark 29,308: no increase); privacy scan negative for prompt and schema.

## 5. Live execution (measured)
| Item | Value |
| --- | --- |
| Generation requests | 1 (one POST; guard consumed 1/1) |
| HTTP status | 200 |
| Provider time / workflow time | 26.1 s / 28.4 s |
| Prompt / schema / counted | 25,147 / 4,051 / 29,299 characters |
| Response | 10,180 bytes (9,185 characters of content) |
| Tokens reported | input 6,839; output 2,004; reasoning 0; total 8,843 |
| Credits | not reported by the provider; token-based estimate about 101k at the owner's page rates (reservation at the maximum ~179k) — unverified |
| Finish reason / model | stop / gpt-6.2-sol |
| Schema and validation | accepted; segment validator and evidence resolution passed |
| Outcome | controlled stop (`authorization_stop`), not a failure; nothing published |
| Checkpoint | validated, integrity-bound, created 5:37:08 PM EST Dec 22 2026, expires **5:37:08 PM EST Dec 23 2026**; the stored snapshot (needed for B/C continuation) expires 5:36:41 PM EST Dec 23 2026 |

## 6. Analytical quality (summary; detail in the private report)
Structural validation passed and is mechanical. Separately, every checked numerical claim matched the captured data; no unsupported claims, contradictions or unsupported assumptions were found. The profile personalisation is good, and the historical section correctly separates nominal account growth from investment performance. Limitations: the narrative is directional rather than specific by design (allocations belong to Segment C), some holdings are cited as evidence without discussion, limitation text is partly repetitive, and the health section does not discuss two of the seven scores.

## 7. Post-execution verification
Guard authorization consumed and a second admit attempt refused offline; the application ledger holds only the A record; B and C never submitted; no partial assessment or financial publication (assessment table unchanged at zero rows); the UI and logs show a controlled stop, not a failure; holdings, profile and assessment records unchanged (the only database difference is an application-generated live portfolio history row from the normal startup refresh, written before the request); old admission records intact; original response and all diagnostics preserved privately.

## 8. Readiness for Segment B
Ready for **review** (not authorized). B needs a fresh, separate owner arming with `permit_future_segments`, the original snapshot id and its own completion limit; the isolated runtime's 4,500-token cap must be raised for B; the continuation must run before 5:36 PM EST on Dec 23 2026 or a full new execution is required. Credits cannot be measured from the provider, only estimated from token usage.
