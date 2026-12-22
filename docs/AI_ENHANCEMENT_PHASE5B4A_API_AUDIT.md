# AI Enhancement Phase 5B.4A — 1min.AI API audit (documentation review only)

Sources: the two official 1min.AI documentation pages named in the brief, read without authentication. **No API call was made to 1min.AI: no generation, no model discovery, no balance request.** Anything not stated in the documentation is marked **requires future controlled verification**.

Note: the URL given in the brief for the compatible API (`/docs/api/openai-compatible-api`) returns 404. The published page is `https://docs.1min.ai/docs/api/openai-compatible`.

## 1. Side-by-side summary

| Topic | Unified chat (`/docs/api/chat-with-ai-api`) | OpenAI-compatible (`/docs/api/openai-compatible`) |
|---|---|---|
| Endpoint | `POST https://api.1min.ai/api/chat-with-ai` | `POST https://api.1min.ai/openai/v1/chat/completions` (also `GET /models`, `GET /models/{id}`) |
| Auth | `API-KEY: <1min key>` header | `Authorization: Bearer <1min key>` (a 1min.AI key, **not** an OpenAI key) |
| Request shape | `{type: "UNIFY_CHAT_WITH_AI", model, promptObject}` | OpenAI chat-completions body (`model`, `messages`, …) |
| Model ids | Not listed; examples use `gpt-4o-mini` | 73 models documented (OpenAI 29, Qwen 18, Mistral 11, GLM 5, Muse 5, Kimi 3, DeepSeek 2); `GET /models` is the source of truth and availability varies by environment |
| Structured output / JSON Schema | **None documented** | `response_format`: `text`, `json_object`, `json_schema` |
| Finish reasons | Not documented | OpenAI-style `finish_reason` |
| Request size limit | Not documented (the application enforces its own 120,000 characters) | **200 messages, 100,000 total characters** including tool definitions, schemas and tool history |
| Output limit | Not documented | `max_completion_tokens`/`max_tokens` (not both): default 4,096; cap 32,768 (16,384 for GPT-4o); over-limit requests are rejected |
| Timeouts | A request running longer than about 90 s returns `status: PROCESSING` with an empty result and **is still billed**; docs say poll `GET /api/results/{uuid}` rather than resubmit | Generation deadline **two minutes** |
| Streaming | Not documented | Optional (not used) |
| Rate limits | 180 requests/minute (scope unspecified) | 60 requests/minute per user plus a global IP limit |
| Errors | Status/`errors` envelope (existing client maps it) | `{"error":{"message","type","param","code"}}`; `429 insufficient_quota` documented; `x-request-id` header |
| Credit reporting | Credit balance defined at `/docs/api/specifications/credits-limits`; no per-model pricing | **Per-response credit reporting is not documented.** Credits are reserved for estimated input (including schemas) plus the **maximum** output, then charged on provider-reported usage; reasoning counts as output |
| Reasoning | n/a | `reasoning_effort` for OpenAI reasoning models only (`none`, `minimal`, `low`, `medium`, `high`, `xhigh`; accepted values vary by model). Reasoning text returns as `reasoning_content`; `usage.completion_tokens` includes reasoning tokens and `completion_tokens_details.reasoning_tokens` breaks them out |
| Temperature etc. | n/a | Depends on provider. Omit for OpenAI reasoning models, DeepSeek and GLM. Unsupported fields return HTTP 400 |
| Other fixed parameters | n/a | `n` must be 1; `store` must be `false` |
| Retries | No idempotency | Upstream retries are disabled; retrying a POST can incur another charge; no idempotency keys |
| Retention / training | **No statement found** | Input, schemas and outputs are retained in 1min.AI records under the existing retention policy; `store:false` is forwarded to OpenAI only. **No training-use statement found** |
| Moderation | Not documented | All text is also sent to OpenAI for content moderation, for every provider |
| Tools / web search / memory | Web search flag available (the application never enables it) | No tools on GPT-6 Astra, GPT-6.1 Sol, GPT-6.2, GPT-6.3 Astra; Responses API, embeddings, images and audio are not implemented |

## 2. GPT-6.2 Sol availability
- The compatible-API documentation names "GPT-6.2" and "GPT-6.1 Sol". **The exact identifier `gpt-6.2-sol` is not documented.** Identifying it requires an authenticated `GET /models`, which this phase was forbidden to perform. **Requires future controlled verification** (a zero-cost models request is the proposed first step of Phase 5B.4B).
- Documented for GPT-6 variants: `json_schema` supported; tools **not** supported for GPT-6.2.
- The application therefore treats `gpt-6.2-sol` as an **unverified candidate**: it is accepted only when explicitly selected, always annotated as unverified in configuration notes, never a default and never a fallback.

## 3. Structured output (JSON Schema)
- Format: `{"type":"json_schema","json_schema":{"name":…,"schema":…,"strict":true}}`. `strict: true` is forwarded unchanged; 1min.AI does not parse or repair output.
- Supported for OpenAI (except GPT-3.5 and GPT-4 Turbo), Mistral, Muse and GPT-6 variants; **not** for DeepSeek, Qwen, GLM or Kimi.
- 1min.AI states that it uses "the provider's JSON Schema subset". **The exact list of supported and unsupported keywords for GPT-6.2 is not documented.** Native OpenAI strict mode (documented by OpenAI, not by 1min.AI) requires `additionalProperties:false` and every property in `required`, and restricts keywords (no `minItems`, `pattern`, `format` guarantees, etc.). The generated schema is therefore confined to `type, properties, required, additionalProperties, enum, items, anyOf, $ref, $defs`. **Whether GPT-6.2 accepts `$ref`/`$defs`/`anyOf` through the gateway requires future controlled verification.**
- Schema compliance is syntactic. It does not establish financial correctness; local validation stays authoritative.

## 4. Native OpenAI behaviour versus what 1min.AI exposes
| Capability | OpenAI natively | Exposed by 1min.AI compatible endpoint |
|---|---|---|
| Strict structured outputs | Yes (documented by OpenAI) | `json_schema` forwarded; keyword subset undocumented |
| Responses API | Yes | **No** |
| Server-side retries/idempotency | SDK-level | Disabled upstream; none offered |
| Per-response cost | Dollar pricing | **Credits only**; per-response credit figures not documented. OpenAI dollar pricing is never interpreted as credits |
| `store` | Configurable | Must be `false` |
| Moderation | Separate endpoint | Applied to all text before routing |

## 5. Limits and credit behaviour
- Compatible request limit: **100,000 characters** counted over message text plus serialized schema and tool definitions. The application measures the same sum, rejects locally above it, and also reports serialized body size, UTF-8 bytes and estimated tokens (chars/4, an estimate).
- Credit reservation uses `max_completion_tokens` (or the 32,768 default cap) at the output rate, so an unbounded request reserves a very large amount. The application sends `max_completion_tokens` only when configured; the recommended live configuration bounds it.
- Owner-reported GPT-6.2 Sol rates (planning only, not hardcoded in the application): 4,002 credits per input page, 20,010 per output page, about 500 words per page.

## 6. Items that require future controlled verification
1. Exact model identifier and presence in `GET /models`.
2. Acceptance of the generated strict schema (`$ref`/`$defs`/`anyOf`, `enum` sizes) by GPT-6.2 through the gateway.
3. Accepted `reasoning_effort` values for GPT-6.2 Sol.
4. Response credit/usage fields actually returned; reservation versus settlement amounts.
5. Whether `finish_reason` and refusal fields appear as in OpenAI's format.
6. Behaviour at the two-minute deadline (partial output? billing?) under reasoning.
7. Unified-chat `PROCESSING` polling semantics for chat text results (the Get Result page is ambiguous for text; `result_poll_seconds` is off by default).
8. Retention duration and any training-use policy (not stated).

## 7. Phase 5B.4B reconciliation (documentation re-read; supersedes the statements above where they differ)
- **Corrected:** the compatible-API page **does list `gpt-6.2-sol`** explicitly (alongside `gpt-6-astra`, `gpt-6-sol`, `gpt-6-luna`, `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6.2-astra`, `gpt-6.3-astra`, `o3`, `o3-mini`). §2's statement that the identifier is "not documented" was wrong. The page still says `GET /openai/v1/models` is the source of truth and that availability varies by environment, so **account availability is separate from documentation** and is established only by authenticated discovery.
- **New:** GPT-6.2 Sol does **not** accept `reasoning_effort: "none"`; no other accepted values are listed for it (`low`/`medium`/`high` remain unverified for this model).
- **Clarified:** `GET /models` documents only `id` and `owned_by` ("identifies the configured provider"); no capability metadata is documented. `usage` "reports tokens, not 1min credits"; `completion_tokens_details.reasoning_tokens` appears "when supplied by the provider"; `prompt_tokens`/`total_tokens` are not named. The JSON Schema "supported subset" is not enumerated and `$ref`, `$defs` and `anyOf` are not mentioned. `store:false` does not disable 1min.AI accounting records. Disconnecting cancels upstream generation. Unused reservation is released after settlement.
- Documentation does not change the retained conclusions: 100,000-character limit, two-minute deadline, reasoning billed as output, reservation at maximum output, OpenAI moderation of all text.
