# AI Enhancement Phase 5B.4D — multi-request AI architecture and timeout resilience

Version remains **2.3.0 under development**. Implementation and offline validation only: **zero live AI requests, zero credits**, no authenticated discovery or balance request, no production/configuration/database change, no financial-formula or validation weakening, no commit or push. The isolated app on port 8773 was left running and untouched (live execution block preserved).

**Readiness: READY WITH DOCUMENTED LIMITATIONS** for a controlled segmented live test (see §8). Provider-side behaviour (schema acceptance, reasoning setting, real timings and credits) remains unverified and the Phase 5B.4C timeout does not prove any particular cause.

See [audit](AI_ENHANCEMENT_PHASE5B4D_AUDIT.md) and [architecture](AI_ENHANCEMENT_PHASE5B4D_ARCHITECTURE.md).

## 1. What was implemented
- **Execution strategy** (`ONEMIN_AI_EXECUTION_STRATEGY`: `single_request` default, `segmented_sequential`): one manual action, one execution id, one immutable snapshot, one financial preflight, three sequential requests (A portfolio, B individual investments, C strategy), per-segment validation before the next request, deterministic cross-segment checks, **local assembly**, the unchanged full validator, one transactional publication, one saved assessment and one Markdown export. No retries, fallback, concurrency or fourth AI call.
- **Segment schemas** generated from the Phase 5B.4A schema, pruned of unreferenced definitions; every section has exactly one owner (asserted at import).
- **Context slicing** so each request carries only what its sections need; C receives a bounded, explicitly untrusted block of A/B interpretations.
- **Segment validators** built by refactoring `validate_enhanced` into shared section/holding/strategy validators (behaviour-identical; the full validator remains the last gate).
- **Durable admission ledger**, **checkpoint store** (bound, integrity-checked, expiring, explicit-authorization reuse only), per-request limit enforcement (100,000 characters each, rejected locally before the first paid request) and completion allowances per segment.
- **Failure classification**: HTTP 504/524 → gateway timeout; client read/connect timeout, DNS failure, auth, rate limit, credits, unsupported schema/parameter/model, refusal, moderation, truncation, invalid response, stale snapshot, cross-segment failure. HTML/provider bodies are never shown; user text such as "Portfolio assessment stopped during Individual Holdings because the AI provider gateway timed out. No additional requests were submitted."
- **UI/export**: same single button; per-segment progress labels with the existing elapsed-time counter; "Execution details" appended to the saved assessment and Markdown (strategy, requests, durations, credits with completeness, cross-segment findings).
- Corrected the Phase 5B.4C diagnostic gap (a 504 was categorized "unknown").

## 2. Request sizes (offline, mocked)
| Scenario | Single request (strict) | A | B | C | Largest | Combined |
|---|---|---|---|---|---|---|
| eleven_holdings (11) | 76,438 | 32,121 | 29,152 | 51,218 | 51,218 | 112,491 |
| forty_holdings (40) | 91,569 | 46,727 | 43,978 | 57,672 | 57,672 | 148,377 |
| hundred_holdings (100) | rejected (121,967) | 76,504 | 75,667 | not planned | 76,504 | 152,171 |
| extensive_history (11) | 76,730 | 32,413 | 29,152 | 51,218 | 51,218 | 112,783 |
| extensive_research (40) | 91,829 | 46,987 | 44,238 | 57,932 | 57,932 | 149,157 |
| missing_financial_inputs (11) | 63,950 | 37,860 | 33,704 | 32,656 | 37,860 | 104,220 |
| partial_fund_coverage (11) | 78,070 | 32,887 | 29,749 | 52,107 | 52,107 | 114,743 |
| complete_phase2_calculations (11) | 76,333 | 32,122 | 29,153 | 51,113 | 51,113 | 112,388 |

Actual isolated portfolio (blocked-transport dry run, all prompts and schemas privacy-scanned, negative): **A 29,308 / B 27,789 / C 61,335** counted characters (C includes a worst-case 1,300+80×holdings reserve for the untrusted prior block), largest **61,335 vs 90,421** for the equivalent single request (the live Phase 5B.4C request was 92,329). Combined 118,432: repeating the system prompt, contract and schemas costs about 28k characters more input in total. Completion allowances (11 holdings): A 4,500, B 8,500, C 7,500 tokens. Remaining capacity per request ≥ 38,000 characters. Engineering targets: A and B land in the preferred input ranges; **C exceeds the 25–45k target (≈ 51–61k)** because the authoritative stress/projection/comparison tables (about 18k) are its evidence; it still leaves ≥ 38k characters of headroom.
Limits found: **100 holdings** — the single request is rejected (121,967) and the segmented strategy rejects Request B locally because its expected output would exceed the provider's 32,768-token cap; no holdings are dropped and no extra segments are created. About 40 holdings is the practical segmented ceiling.

## 3. Illustrative credit estimates (not actual charges)
Owner-reported GPT-6.2 Sol rates, tokens ≈ characters/4, reasoning billed as output at 0×/1×/3× the visible output. Actual portfolio, three requests combined: about **360k / 543k / 909k** credits (low/typical/higher) versus about 318k / 501k / 867k for one request, i.e. roughly 13% more input cost for the repeated context, roughly 2.8 / 1.8 / 1.1 analyses per million credits. The reservation (input plus maximum output) peaks at about 317k credits for the largest request (C), compared with about 0.6M for the single 16,000-token request, so less credit is held at once; total reservations across the three sequential requests are about 0.79M, each released on settlement. Unknown charges (for example for a gateway timeout) are never treated as zero.

## 4. Failure, recovery and admission behaviour (tested)
A/B/C failure each stops later requests and publishes nothing; the previous accepted assessment is preserved; a second run on the same snapshot is refused by the ledger; stale-portfolio guard stops before the next paid request; corrupt/expired/mismatched checkpoints are rejected with a "complete rerun required" explanation and no request; explicit continuation reuses a valid checkpoint and buys only the missing segments. **Limitation:** each UI run captures a new snapshot, so checkpoint continuation is available programmatically for the same snapshot, not yet as a UI action.

## 5. Tests
New: `tests/test_ai5b4d_segmented.py` (27 tests: configuration, ownership, schema pruning/strictness, context slicing, three-request flow, ordering, failure in each segment, invalid segment responses, employer rejection, no retry/fallback/concurrency, ledger durability, same-snapshot refusal, stale guard, oversize, single-request unchanged, assembly equals the single-response structure, cross-checks, checkpoints, 504/524/timeout/DNS/schema/parameter classification). Full results in §7.

## 6. Privacy
Outbound sanitization applies to every prompt and every serialized schema; a schema that redaction would alter aborts the run. Only sliced context is sent; cross-segment content is limited to ticker/action/confidence and up to three concern sentences, labelled untrusted. Ledger and checkpoints live under the gitignored `data/ai_runtime/`; execution metadata stored with the assessment contains no prompts, payloads or provider bodies.

## 7. Verification
Full suite in the locked environment (Python 3.12.10, pandas 2.3.3, yfinance 1.7.0, NiceGUI 3.18.0, Streamlit 1.66.1): **1,866 tests OK** (1,839 baseline + 27 new), 374 s. `compileall` clean for all changed modules; dependency validation and `pip check` clean; `git diff --check` clean. All provider interactions mocked; httpx network calls were blocked in the benchmark. The actual-portfolio dry run used a throwaway copy of the isolated app with transport intercepted (zero provider calls reached the network). The isolated app on port 8773 (PID 5124) was not touched; no commit or push.

## 8. Limitations and recommended live strategy
1. All provider behaviour is unverified (strict schema with `$ref`/`$defs`/`anyOf`, `reasoning_effort=low`, usage and credit fields, real generation speed). A first segmented live test should be authorized with an explicit three-request budget and its own three-record guard (not built here); success of A alone is informative about schema acceptance and timing before spending on B and C.
2. Splitting reduces request size, schema size and expected output per request; it cannot prove each request finishes inside two minutes. Allowances are estimates.
3. Segment C carries the largest input; 100-holding portfolios are unsupported.
4. The executive summary is produced before the strategy segment and is not rewritten; the strategy's first action and priorities are shown in the plan section and cross-segment findings instead of a fabricated combined narrative.
5. Cross-segment checks are deterministic only; semantic contradictions are surfaced when they are structural (action vs proposal), not by text analysis.
6. No UI "continue failed run" action exists.
