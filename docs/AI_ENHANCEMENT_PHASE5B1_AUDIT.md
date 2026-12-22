# AI Enhancement Phase 5B.1 — response-contract audit

Sanitized development report. Version **2.3.0 under development**. No live or paid provider request was made in this phase; all measurements below are offline, mocked-provider or static-code observations. Private financial records and the failed provider response are not reproduced here.

## 1. Evidence reviewed

Phase 5B completion report; the private Phase 5B owner report, execution diagnostics and offline-replay artifact (read only; the original provider-response file hash was verified unchanged after replay); `portfolio_enhanced_ai.py`, `portfolio_ai_response.py`, `portfolio_ai.py`, `ai_analysis_prompt.py`, `onemin_ai_client.py`; the Phase 3 synthetic enhanced fixtures.

## 2. Confirmed application defects (reproduced in code or by offline replay)

| # | Defect | Evidence |
|---|---|---|
| C1 | The enhanced template demonstrated `status=PROPOSED` with `entries=[]` for the primary allocation. With a positive regular budget this can never be valid. | `template()` before this phase; replay of the failed response shows exactly this shape (PROPOSED, zero entries) and component rejection. |
| C2 | Every one of the fifteen template sections demonstrated `numerical_references=[]`, and the validator accepted empty references for any section. Empty lists were therefore both the example and an accepted answer for quantitative sections. | Template code; replay: all fourteen returned sections had empty references and the original validator never objected. |
| C3 | Placeholder example strings (`Supported strength`, `Interpret the supplied evidence concisely.`, `Reason for the complete regular-budget allocation.`, default `MONITOR`/`LOW`) were the only demonstrated content and nothing rejected them if copied. | Template code. |
| C4 | **Contradictory instructions.** The shared Analysis contract told the model to *“Populate the five portfolio_analysis sections”* while the enhanced validator rejects any non-empty legacy `portfolio_analysis` prose, and the enhanced contract that says to leave it empty appeared last. | Replay: the in-memory repaired copy of the live response had all five legacy `portfolio_analysis` fields populated and was rejected at that check **before** any other defect was reached. This had not been noticed in Phase 5B. |
| C5 | **Ordering.** The response template appeared about 57% of the way through the prompt, followed by ~26k characters of manifests and four contracts; the binding enhanced contract came last. Nothing summarised required section ids or tickers near the generation point. | Measured positions in an assembled 11-holding synthetic prompt. |
| C6 | Section ids were only listed implicitly as template keys; no explicit inventory or end-of-prompt completeness check existed. | Prompt inspection. |
| C7 | Validation did not tie evidence to relevance: a section could cite any supplied id, a holding assessment or allocation entry could cite another security’s holding id. | Code review; now covered by tests. |
| C8 | An allocation proposal that was `PROPOSED` with no entries and a positive budget was only a component rejection (the assessment was otherwise retained). | Code review. |
| C9 | A missing section produced the generic message *Missing analytical sections*, with no identification of which one. | Code review; now reports the section and a safe `missing_sections` diagnostic. |

## 3. Potential model limitations (hypotheses, not confirmed)

- The live response was 16,686 characters; the application’s own estimate for a complete response for eleven holdings is about 24,000. A normal finish reason with an unfinished object is consistent with the model ending early on a long structured task. Cause unproven.
- Weak asset-specific reasoning, unsupported financial assertions and a wrong HD yield commentary may be model weaknesses or partly caused by C1–C6; the data cannot separate them. Only a controlled comparison could.
- `gpt-4o-mini` capability for this task is **unproven**, not disproven, by one sample.

## 4. Provider capability findings (1min.AI)

Source: the official 1min.AI documentation pages for the Chat with AI API and AI Feature API, fetched during this phase.

- Documented `promptObject` fields: `prompt`, `conversationId`, `settings`, `attachments`. Documented `settings`: `webSearchSettings` (`webSearch`, `numOfSite`, `maxWord`), `historySettings` (`isMixed`, `historyMessageLimit`), `withMemories`.
- **Not documented** for this endpoint: JSON mode, `response_format`, JSON-Schema or structured outputs, temperature, max output tokens, output/response size limits, stop sequences, finish reasons. The page lists only record statuses `PROCESSING`/`SUCCESS`/`FAILURE`, and says `aiRecord.metadata` is nullable “additional metadata”. The finish reason the application records (`metadata.finishReason`) is observed behavior, not a documented contract.
- The documentation’s model list is loaded dynamically and was not available to this review; no per-model context window, output limit or credit pricing is documented on the fetched pages.
- A model’s original-provider features (for example OpenAI JSON mode) were **not** assumed to pass through 1min.AI.

**Decision:** no structured-output path was implemented, because no officially documented one exists. The request payload is unchanged (`type`, `model`, `promptObject.prompt`, `settings.withMemories`, `settings.webSearchSettings.webSearch`); a regression test asserts no undocumented field is sent. The prompt-based contract was optimized and the strict local parser remains the only authority. Provider/model are unchanged.

## 5. Prompt audit

Assembled enhanced prompt, eleven synthetic holdings, before this phase (61,337 chars): system 3.2k, captured data/context 31.7k, template 5.3k, validation findings 7.1k, Analysis contract 1.3k, evidence manifest 5.0k, Insights+Health contracts 3.8k, enhanced contract ≈3.7k. Duplication found: holding/portfolio/health facts appear in the enhanced tables, the compact context and the evidence manifest; the full legacy envelope is emitted in the template. Financial tables are already rendered locally and the model is not asked to reproduce them (confirmed: the schema has no table fields; local renderer inserts every financial figure). The evidence tables are not reducible without removing evidence the validator relies on, so they were preserved. Remaining redundancy is documented in the completion report rather than removed at the cost of coverage.
