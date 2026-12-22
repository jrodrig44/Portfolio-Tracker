# AI Enhancement Phase 5B.4D — segmented sequential architecture

Selected with `ONEMIN_AI_EXECUTION_STRATEGY=segmented_sequential` (default `single_request`). It requires `openai_compatible` + `json_schema_strict`. Nothing about the production model, `.env` or the single-request behaviour changed.

## 1. Flow (one manual action)
1. Capture one immutable snapshot; validate financials once. `run_ai_analysis` builds the evidence bundle once.
2. **Preflight all three requests** (sizes, schema sanitization, completion allowances) before any paid request; an oversize or impossible segment aborts with nothing sent and names the segment.
3. For A, B, C in order: progress label → pre-request staleness guard → durable admission record → exactly one provider call → immediate validation → checkpoint of the validated segment.
4. Deterministic cross-segment checks, then local assembly into the existing unified enhanced response, then the **unchanged** full `validate_response` (final acceptance boundary), then the existing transactional publication. One saved assessment, one Markdown export.
No concurrency, no retries, no fallback, no fourth AI request. A failed segment stops everything and never replaces the previously accepted assessment.

## 2. Responsibilities
| Request | Sections (exactly one owner each) | Extra parts | Context slice |
|---|---|---|---|
| A `portfolio_assessment` | Executive Summary, Portfolio Health, Dividend Sustainability, Diversification, Historical Performance, Data Quality | — | portfolio/profile/health/history/holding table, income and exposure, validation report (full) |
| B `individual_investments` | Individual Holdings, Asset-Specific Analysis, Employer/ESPP | `holdings` (one per active ticker) | per-holding metrics, holding details, cached fundamentals, employer context, validation limitations |
| C `strategy_recommendations` | Stress Testing, Projections, Snowball, Contribution Optimization, Opportunities, Action Plan | `allocations`, `actions`, `first_action_id`, `research_candidates`, `methodologies` | stress/projection/comparison/milestone tables, profile and budget, allocation rules, compact AI interpretations of A and B |
Ownership is asserted at import time (every one of the 15 sections has exactly one owner).

## 3. Segment schemas
Each segment has its own strict schema, generated from the full Phase 5B.4A schema (itself generated from the 5B.3 validator constants): `segment` (enum of its id), `snapshot_id`, its `sections` object, its extra parts and `completion`. Unreferenced `$defs` are pruned, so A carries no holding/proposal definitions. Same conservative keyword subset (`type, properties, required, additionalProperties, enum, items, anyOf, $ref, $defs`); `$ref`/`$defs`/`anyOf` acceptance is still unverified at the provider.

## 4. Validation
- **Per segment:** JSON syntax (duplicate keys rejected, no repair), exact field set, segment identity, snapshot identity, completion flag, exact section inventory, then the same section/holding/strategy validators the full assessment uses (evidence existence/eligibility, minimum numerical references, status vs availability, holding coverage and evidence, employer exclusion and allocation reconciliation, action priorities and review groups).
- **Cross-segment (deterministic):** one snapshot, no duplicated or missing or foreign sections, holdings exactly once, no employer ticker in any proposal. **Blocking** failures stop publication. Semantic conflicts that text cannot settle (a holding classified REDUCE/CONSIDER_REPLACEMENT that a proposal accumulates, a research candidate conflicting with a reduce classification) are kept as explicit unresolved findings, shown in the export and never resolved by another AI call. This is not complete contradiction detection.
- Prior-segment content given to C is a bounded block labelled untrusted AI interpretation (holding actions, up to three concerns); it is not evidence, supplies no numbers and cannot override instructions.

## 5. Output allowances
`ceil((2.5 × expected_output_tokens + 1500) / 500) × 500`, minimum 3,000, with expected output chars A = 4,500, B = 1,500 + 850 × holdings, C = 9,000 (the existing 15,000 + 850 × holdings heuristic, split). For 11 holdings: A 4,500, B 8,500, C 7,500 tokens. A requirement above the provider cap (32,768 tokens) is rejected locally (≈ 40+ holdings in B at this heuristic is the practical limit; 100 holdings is rejected). `ONEMIN_AI_MAX_COMPLETION_TOKENS`, if set, caps every segment. These are engineering estimates, not measurements of GPT-6.2 Sol.

## 6. Admission control
`AdmissionLedger`: an exclusive-create JSON file per (snapshot, segment) written **before** transport, fsynced, never deleted or reset by failure, timeout or restart. Maximum one submission per segment and three per snapshot; a second run on the same snapshot is refused. Together with the existing global lock this prevents duplicate paid submissions across sessions, clicks and restarts. Files live under `data/ai_runtime/` (gitignored; `PORTFOLIO_AI_RUNTIME_DIR` overrides). A new manual run is a new snapshot and a new budget; future live tests still require an explicit owner-authorized request budget (not built into the app).

## 7. Checkpoints
`CheckpointStore`: validated raw segment JSON plus a binding to snapshot id, material fingerprint, provider, model, transport, segment schema hash, strategy version and contract version, an integrity digest and a 24-hour expiry. Reuse happens only when the caller passes `reuse_checkpoints=True` (explicit authorization; the UI does not). A checkpoint that is corrupt, tampered with, expired or bound to anything different stops the run with an explanation that a complete rerun is required and sends nothing; absent checkpoints are simply the segments still to be purchased. Checkpoints are never shown as assessments and are never published. Limitation: because every UI run captures a new snapshot, checkpoint continuation applies to a programmatic continuation of the same snapshot; a UI-level "continue" is future work.

## 8. Failure classification and messages
`classify_failure` distinguishes gateway timeout (504/524), client read timeout, connection timeout, DNS failure, authentication, rate limit, insufficient credits, unsupported model/schema/parameter, refusal, moderation, truncated/invalid response, request too large, financial validation, cross-segment failure and stale snapshot. Messages follow "Portfolio assessment stopped during Individual Holdings because the AI provider gateway timed out. No additional requests were submitted." Raw HTML and provider bodies are never exposed. A gateway timeout is not assumed to prove the model exceeded its deadline, and no failed request is assumed free.

## 9. Credits and diagnostics
Per segment: ids, provider/model/transport, characters (request, schema, counted), estimated and actual tokens, allowance, duration, HTTP status, finish reason, validation status, reported credits (the compatible endpoint does not report any), failure category. Assessment level: submitted/completed/failed counts, combined size and tokens, credit total marked `complete`/`partial`/`unavailable` (unknown is never zero), duration and checkpoint reuse. No prompts, payloads or provider bodies are logged or persisted.

## 10. UI and export
The single Run AI Analysis button and global admission are unchanged. Progress shows Preparing → per-segment labels ("… (1 of 3)") → Validating combined assessment → Saving, with the existing real elapsed-time counter. The saved result carries an `execution` block and the Markdown gains an "Execution details" section; assessments from single-request runs are unaffected.
