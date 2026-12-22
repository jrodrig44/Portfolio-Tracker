# AI Enhancement Phase 5B.4A — GPT-6.2 Sol and structured-output API compatibility

**Implemented and verified offline only.** Zero live AI requests, zero credits, no model discovery or balance request, no production configuration/database change, no financial-formula change, no weakening of response validation, no commit or push. Version remains **2.3.0 under development**. The isolated app on port 8773 was not touched.

**Readiness: READY WITH DOCUMENTED LIMITATIONS** (see §10). Nothing here is live verification; every provider interaction was mocked.

## 1. API audit
See [`AI_ENHANCEMENT_PHASE5B4A_API_AUDIT.md`](AI_ENHANCEMENT_PHASE5B4A_API_AUDIT.md). Key facts: the compatible endpoint is `https://api.1min.ai/openai/v1/chat/completions` with `Authorization: Bearer <1min key>`; `json_schema` is documented for GPT-6 variants; the request limit is 100,000 characters including the schema; the exact id `gpt-6.2-sol` is **not documented**; per-response credit reporting is **not documented**.

## 2. Architecture
| Piece | File | Notes |
|---|---|---|
| Central configuration | `ai_model_config.py` | Provider, transport, model, structured-output mode, timeout, optional `reasoning_effort`/`max_completion_tokens`/poll interval, request limits, model lists. No network, no secrets. |
| Unified transport (existing) | `onemin_ai_client.py` | Unchanged request path. New optional read-only polling of `PROCESSING` results (off by default); never resubmits. |
| Compatible transport (new) | `onemin_openai_client.py` | Same `chat_with_ai` interface; plain `httpx`, no SDK, exactly one POST, no loop, no retry, no fallback. |
| Strict schema | `portfolio_enhanced_schema.py` | Generated from the Phase 5B.3 validator constants. |
| Wiring | `portfolio_ai.py` | Resolves configuration, builds the prompt for the selected mode, enforces the transport limit, passes optional parameters only when configured. |

Transport selection is confined to the provider boundary; financial calculations, evidence resolution and response validation are identical for both. Model lists previously duplicated in `portfolio_ai.py`, `app.py`, `nicegui_app/services/configuration.py` and `supplemental_research.py` now come from `ai_model_config.RECOMMENDED_MODELS`.

## 3. Configuration and selecting the alternative for a future isolated test
Precedence: explicit selection > `ONEMIN_AI_MODEL` > code default (marked unverified). No model is ever substituted. Errors are explicit `AIConfigurationError`s that stop the run before anything is built or sent (unsupported transport; strict schema on unified chat; reasoning effort or token cap on unified chat; model not documented for the compatible endpoint; strict schema on DeepSeek/Qwen/GLM/Kimi; invalid effort; token cap above 32,768; polling on the compatible transport).

Isolated-environment variables (never the production `.env`):
```text
ONEMIN_AI_MODEL=gpt-6.2-sol            # only after the id is verified from the provider's model list
ONEMIN_AI_TRANSPORT=openai_compatible
ONEMIN_AI_STRUCTURED_OUTPUT=json_schema_strict
ONEMIN_AI_REASONING_EFFORT=low
ONEMIN_AI_MAX_COMPLETION_TOKENS=16000
```
Saved gpt-4o-mini assessments are unaffected; the saved model is the provider-reported model of each run.

## 4. Strict structured output
`portfolio_enhanced_schema.response_format()` returns `{"type":"json_schema","json_schema":{"name":"portfolio_assessment","strict":true,"schema":…}}`. Keywords used: `type, properties, required, additionalProperties, enum, items, anyOf, $ref, $defs`. Every object has `additionalProperties:false` with all properties required (linted by `lint_strict_subset`). It covers the schema version and snapshot id, all 15 sections and their statuses, holdings, actions, confidence/priority/group enumerations, evidence/numerical-reference objects, allocation statuses and modes, research candidates, methodologies and the completion flag.
- The inventory tickers and the eligible-allocation tickers are enumerations, so the schema itself excludes the employer stock from regular allocations (derived from current configuration, not hardcoded).
- Evidence ids stay plain strings (an enum added ~4.6k characters and grows with holdings); existence, eligibility and per-section minimums are checked locally.
- Schema size: 11,793 characters (11 holdings), 13,217 (100 holdings).
- **Schema compliance is not financial correctness**: tests show schema-valid responses with a missing or duplicate holding are still rejected locally. Malformed JSON is never repaired.

## 5. Request-size safeguards
| | Unified chat | OpenAI-compatible |
|---|---|---|
| Limit | 120,000 (application) | 100,000 (documented, includes schema) |
| Counted | assembled prompt | message text + serialized `response_format` |

Reported separately: system, context/portfolio, evidence manifest, contract, section requirements, allocation rules, checklist, validation findings, schema, provider-counted characters, prompt UTF-8 bytes, estimated tokens (chars/4, an estimate), remaining capacity. Oversize requests are rejected before any transport call with a message naming the largest components; holdings are never dropped, the transport is never switched, and requests are never split. Boundary behaviour (exactly at the limit accepted, one character over rejected) and Unicode accounting are tested.

## 6. Response parsing (compatible transport)
Maps content, model, finish reason, input/output/total/reasoning tokens and `x-request-id`. Refusal, `content_filter`, `length` (truncation), empty content and unrecognized finish reasons each raise a distinct diagnostic error. **No credits are reported or inferred** (the documentation does not provide them) and OpenAI dollar pricing is never converted. `reasoning_content` is dropped before anything is stored. Transport success, valid JSON, schema compliance, financial validation, allocation validation, acceptance, publication and persistence remain separate stages in the existing pipeline.

## 7. Offline tests
New: `tests/test_ai5b4a_transport_and_schema.py` (32 tests): configuration precedence and error cases, request construction/auth, one-request/no-retry/no-fallback on timeout, 401, 429, 5xx, refusal, empty, truncation, content filter; schema lint, constants flow, structural defects rejected, schema-valid-but-wrong rejected locally, employer exclusion, size; pipeline in both modes; limit boundary/oversize/Unicode; polling. Full-suite result in §9.

## 8. Replay, dry run and benchmark
- **Replay of both failed live responses** (private, mocked, no network), under both configurations: both **still rejected** (Phase 5B at the JSON error; Phase 5B.2 "Invalid analytical section"), one mocked call each, original artifacts byte-identical afterwards. A synthetic known-good response on each real evidence bundle is accepted; each of nine single-defect copies is rejected; an equal split including the employer stock is rejected. Against the strict schema, the 5B.2 response has 38 schema errors (the 5B response is not valid JSON).
- **Actual-portfolio blocked-transport dry run** (throwaway copy of the isolated app; intercepted, never transmitted): unified **84,310** characters (35,690 remaining of 120,000); strict compatible **91,297** provider-counted characters (79,368 prompt + 11,929 schema; **8,703 remaining** of 100,000; ~96.6 KB serialized body, 79,384 prompt UTF-8 bytes; ~22.8k estimated tokens). All holdings and fifteen sections present, privacy checks all negative for prompt **and** schema, the employer ticker absent from the eligible-allocation enumeration. The 85,000-character preference is **not met** for the compatible transport (91.3k) without removing evidence; it was not traded away. Application validation reads 300 PASS / 4 WARNING / 0 FAIL: the four warnings are fund-weight expiry caused by the passage of time since the Phase 5B.2 refresh, not by code changes.
- **Benchmark** (`AI_ENHANCEMENT_PHASE5B4A_BENCHMARK.json`, mocked, not live verification):

| Scenario | Unified chat (limit 120,000) | OpenAI-compatible strict (limit 100,000, incl. schema) |
|---|---|---|
| 11 holdings | 69,602 (50,398 left) | 76,438 (23,562 left) |
| 40 holdings | 84,472 (35,528 left) | 91,569 (8,431 left) |
| 100 holdings | 114,333 (5,667 left) | **rejected locally** (121,967; 21,967 over) |
| extensive history (11) | 69,894 | 76,730 |
| extensive research (40) | 84,732 | 91,829 |
| missing inputs (11) | 57,825 | 63,950 |
| partial fund coverage (11) | 71,234 | 78,070 |
| complete calculations (11) | 69,497 | 76,333 |

The strict mode removes the field-type definitions and template (~11k) but adds the schema (~12k) and compact section requirements (~6k), so it is slightly larger than the unified prompt. **A 100-holding portfolio does not fit the compatible endpoint** and is rejected locally, naming the validation findings (39,550) and portfolio context as the largest components.

## 9. Regression and verification
- Full suite in the locked environment (Python 3.12.10, pandas 2.3.3): **1,832 tests OK** (1,800 baseline + 32 new), 365 s.
- `compileall` clean for all changed modules; `python -m dependency_validation` clean; `pip check` clean; `git diff --check` clean.
- Compatibility covered by the unchanged baseline suites: saved assessments and exports, contribution calculations, Snowball, Yahoo integration, duplicate-click protection, persistence, freshness, privacy.
- Zero live AI requests, zero credits; no authenticated discovery or balance request; the isolated app on port 8773 (PID 5824) remained running and untouched.

## 10. Limitations and unverified items
1. `gpt-6.2-sol` identifier, strict-schema acceptance of `$ref`/`$defs`/`anyOf`, accepted reasoning-effort values and usage/credit fields are unverified (API audit §6).
2. The compatible-endpoint request for the actual portfolio leaves 8.7k characters of headroom; portfolios beyond ~45 holdings with full context will be rejected on that transport.
3. The two-minute generation deadline is the principal risk for a reasoning model.
4. Per-response credits are not reported by the documentation; reconciliation needs the balance before and after a controlled run.
5. Retention and training-use for both endpoints are not stated; the compatible endpoint additionally routes all text through OpenAI moderation.

## 11. Credit planning (illustrative; not actual charges)
Owner-reported GPT-6.2 Sol rates: 4,002 credits per input page and 20,010 per output page, ~500 words per page. Method: tokens ≈ characters/4, words ≈ 0.75 × tokens, reasoning billed as output. Estimates assume the visible response is the benchmarked ~24k characters (~6.1k tokens) and a stated reasoning multiple of 0, 1× or 3× the visible output, which is **an assumption, not a measurement**.

| Scenario (actual-portfolio request, 91,297 counted characters) | Input | Output | Total | Analyses per 1M credits |
|---|---|---|---|---|
| Low (visible output only) | ~137,000 | ~183,000 | ~320,000 | ~3.1 |
| Typical (reasoning ≈ 1× visible) | ~137,000 | ~365,000 | ~502,000 | ~2.0 |
| Higher (reasoning ≈ 3× visible) | ~137,000 | ~731,000 | ~868,000 | ~1.2 |

Reference only (not hardcoded): at the previously observed ~24.45M-credit balance, that is roughly 76 / 48 / 28 analyses. **Reservation**: the endpoint reserves input plus the *maximum* output; with `max_completion_tokens=16000` that reservation is ~0.6M credits for the 11-holding case (held, then settled on actual usage). Uncertainty: the token estimate is chars/4, hidden reasoning volume is unknown, and the actual charging formula is unverified. The measured gpt-4o-mini run (23,706 input tokens = 10,668 credits; 4,377 output tokens = 7,879 credits) shows the whitespace-word method undercounts compact JSON, which is why token-equivalent words are used.

## 12. Privacy comparison
| | Unified | Compatible |
|---|---|---|
| Recipients | 1min.AI, then the routed model provider | 1min.AI, the routed provider, and **OpenAI moderation for all text** |
| Retention | Not stated | Input, schemas and outputs retained in 1min.AI records |
| Training use | Not stated | Not stated |
| Authentication | `API-KEY` header | `Authorization: Bearer` |
| Memory / web search / tools | Web search available but never enabled | None used |
Local safeguards are unchanged and apply to both: the same outbound redaction runs on the whole prompt, the serialized schema is checked and the request is rejected if redaction would alter it, only aggregate sizes and field names are logged (never prompts, responses or keys), and `reasoning_content` is never stored.

## 13. Recommended configuration for the future live test (Phase 5B.4B, separately authorized)
Verify the model id from the provider's model list first; `openai_compatible` + `json_schema_strict`; `reasoning_effort=low` (raise only after a first result; accepted values unverified); `max_completion_tokens=16000` (bounded reservation, above the ~6k-token visible response with room for reasoning); the existing one-attempt guard; no temperature/top_p; one request only.
