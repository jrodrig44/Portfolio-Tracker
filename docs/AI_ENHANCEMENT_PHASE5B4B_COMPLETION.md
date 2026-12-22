# AI Enhancement Phase 5B.4B — authenticated model discovery and compatibility verification

Version remains **2.3.0 under development**. No commit or push. Zero AI generation requests, zero portfolio transmissions, zero balance requests, zero automatic retries, production `.env`/database/model selection untouched, port 8773 left running.

## 1. Status of authenticated discovery
**Performed once, successfully.** One authenticated `GET /openai/v1/models` (HTTPS, TLS verified, Bearer auth, no redirects, bounded timeouts, key never printed or stored): **HTTP 200 in about 1.0 s, 58 compatible models**. Counts: discovery requests **1**, model-specific metadata requests **0**, generation requests **0**, portfolio transmissions **0**, automatic retries **0**, balance requests **0**. The response carried only rate-limit headers (600 requests per 300 s window); **no credit information is exposed**, so credit consumption is unreported rather than asserted zero. (An earlier attempt was blocked by the session's permission check before any request left the machine; the owner then authorized this exact run.)

**Result:** `gpt-6.2-sol` is **present**, `owned_by: openai`. Also present: `gpt-6.2-astra`, `gpt-6.1-sol`, `gpt-6-sol`, `gpt-6.3-astra` (plus `gpt-6-astra`, `gpt-6-luna`, `gpt-6.1-terra`, `gpt-5.6-sol`). Models are returned only with `id`, `object`, `created`, `owned_by`; no capability, limit or pricing metadata. Documented `o3`/`o3-mini` were not returned for this account. No Claude or Gemini models appear. Provider groups: openai 21, alibaba 11, mistralai 11, openrouter 8 (Meta Muse, Moonshot Kimi), zai 5, deepseek 2. The full private inventory is kept outside Git.

**Configuration corrections from discovery:** Muse and Kimi ids are returned with provider prefixes (`meta/muse-…`, `moonshotai/kimi-…`); the capability prefix lists now recognize those forms (Muse strict-schema eligible, Kimi not). The unrequested metadata request was unnecessary and was not made.

**Readiness: READY WITH DOCUMENTED LIMITATIONS.** The model-availability gate is closed. Remaining unknowns (schema acceptance, usable reasoning values, real usage fields, deadline behaviour) can only be settled by the future controlled live test (Phase 5B.4C, not begun, needs separate authorization).

## 2. Documentation reconciliation (official page re-read)
Recorded in `AI_ENHANCEMENT_PHASE5B4A_API_AUDIT.md` §7. Summary:
| Finding | Phase 5B.4A | Corrected |
|---|---|---|
| `gpt-6.2-sol` documented | "not documented" | **Listed explicitly** (also `gpt-6-astra`, `gpt-6-sol`, `gpt-6-luna`, `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6.2-astra`, `gpt-6.3-astra`, `o3`, `o3-mini`) |
| `reasoning_effort` for GPT-6.2 Sol | unknown | `none` **not accepted**; other values unlisted |
| `/models` metadata | unknown | Documented fields: `id`, `owned_by` only |
| Credits in responses | not documented | Confirmed: usage reports **tokens, not credits** |
Classification: *officially documented* — identifier, Bearer auth, `json_schema`/`strict` forwarded unchanged, 100,000-character limit, two-minute deadline, reasoning billed as output, reservation at maximum output; *account-discovered* — see §1; *model metadata* — only `id`/`owned_by`; *requires actual generation to verify* — schema acceptance, usable reasoning values, real usage fields, deadline behaviour. Model discovery is not evidence that the complete financial schema will be accepted.

## 3. Central configuration review (`ai_model_config.py`)
- `gpt-6.2-sol` handled by exact identifier; eligible for the compatible transport and strict schema (GPT-6 prefix documented); all six documented GPT-6 family ids resolve identically (tested).
- **Corrected:** the "unverified identifier" note is replaced by a documented-but-account-unconfirmed note, and `reasoning_effort=none` is now rejected for `gpt-6.2-sol` as a configuration error before any request.
- Unchanged and tested: precedence (selection > `ONEMIN_AI_MODEL` > default), no substitution, no transport fallback, no retries, undocumented models (for example Claude ids) rejected on the compatible transport.
- No discovery at startup or import: the application contains no models-endpoint call; resolving configuration makes no network call (tested). The default model and `.env` are unchanged.

## 4. Structured-output compatibility review (local inspection only)
Generated schema, measured on 11- and 100-holding fixtures: root `type: object` (no root `anyOf`); every object `additionalProperties:false` with all properties required; keywords limited to `type, properties, required, additionalProperties, enum, items, anyOf, $ref, $defs`; nesting depth 8; 120 properties; 128 (11 holdings) / 306 (100 holdings) enum values; no `pattern`, `minItems`, `format`, `default`, `oneOf`, `allOf`. These are within OpenAI's published strict-mode limits (a reviewer's note from OpenAI's own documentation, not 1min.AI's), but 1min.AI documents only "the provider's supported subset".
Unverified until the live test: acceptance of `$ref`/`$defs`/`anyOf` through the gateway; boolean `enum:[true]` and single-value `enum:[""]` members; large `enum` handling; accepted reasoning values for this model; actual `finish_reason`/usage fields; moderation interaction; behaviour at the two-minute deadline. Mitigation already in place: any provider schema rejection is a distinct, single-request failure with no fallback.

## 5. Recommended configuration for the future Phase 5B.4C live test (not executed)
```text
ONEMIN_AI_TRANSPORT=openai_compatible
ONEMIN_AI_STRUCTURED_OUTPUT=json_schema_strict
ONEMIN_AI_MODEL=gpt-6.2-sol            # only if discovery confirms it for the account
ONEMIN_AI_REASONING_EFFORT=low          # none is documented as unsupported; low is a conservative, unverified-for-this-model choice
ONEMIN_AI_MAX_COMPLETION_TOKENS=16000
```
Streaming off (the client sends `stream:false`), `store:false`, no temperature/top_p, no tools or web search, no memory, no retries, no fallback, research/SEC disabled. Output allowance rationale: the complete visible response (15 sections, 11 holdings, references, allocation) is about 6,100 tokens; 16,000 leaves roughly 9,900 for reasoning while keeping the credit reservation near 0.6M and the generation well inside two minutes only if the model produces on the order of ≤ ~100–150 tokens/second (generation speed is unknown; the deadline is the principal risk). Raising the cap raises reserved credits proportionally; lowering it risks truncation (a `length` finish is rejected and still billed).

## 6. Final offline request-size review
Unchanged because request construction was not changed: prompt 79,368 + schema 11,929 = **91,297** counted characters, **8,703** remaining of 100,000 (actual-portfolio blocked dry run, Phase 5B.4A). All eleven holdings, fifteen sections and evidence requirements are retained, privacy filtering applies to the prompt and schema, and the only request parameters are `model`, `messages`, `stream`, `store`, `response_format`, `reasoning_effort`, `max_completion_tokens`. No coverage was reduced to gain capacity.

## 7. Credit planning range (illustrative; unchanged from 5B.4A)
About 320k (visible output only), 502k (reasoning ≈ 1× visible) and 868k (≈ 3×) credits per analysis for the actual-portfolio request; reservation about 0.6M at a 16,000-token cap. The discovery endpoint reports no credits, and documentation states usage is reported in tokens only.

## 8. Validation
Full suite in the locked environment: **1,839 tests OK** (1,832 baseline + 7 new in `tests/test_ai5b4b_discovery_readiness.py`). `compileall`, dependency validation and `git diff --check` clean. Covered: unified transport unchanged, alternative transport configuration, model-id validation, GPT-6 family strict eligibility, `reasoning_effort=none` rejection, no fallback/substitution, no network call from configuration, no discovery call in application source, authorization-header/secret sanitization.
