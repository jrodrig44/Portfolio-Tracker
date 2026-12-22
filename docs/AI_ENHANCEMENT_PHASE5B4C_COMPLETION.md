# AI Enhancement Phase 5B.4C — controlled GPT-6.2 Sol live acceptance assessment

Version remains **2.3.0 under development**. No source change, no commit or push, no production change. Exactly **one** paid generation request was submitted through the normal **Run AI Analysis** workflow of the isolated application (port 8773). Retries: 0. Alternative model/transport requests: 0. Authenticated discovery/balance requests this phase: 0. SEC and extra research: disabled.

**Outcome: the provider gateway returned HTTP 504 (Cloudflare "Gateway time-out") after 120.3 s. No assessment was produced, so nothing was published or persisted.**

**Readiness: BLOCKED — CORRECTIONS REQUIRED** (a complete financial assessment could not be obtained within the provider's two-minute generation deadline with this configuration).

## 1. Deployment and preflight (all passed)
- Commit `2c56a37` with a clean working tree; the isolated copy was updated from it (117 source files, all hashes equal to the repository files). The running app contained the Phase 5B.3 contract, the 5B.4A compatible transport and strict-schema generator and the 5B.4B configuration corrections.
- Timestamped online SQLite backups with integrity checks taken before deployment. Previous Phase 5B/5B.2 request-admission records verified byte-identical before and after; a separate Phase 5B.4C one-request authorization record was created.
- Locked environment: Python 3.12.10, pandas 2.3.3, yfinance 1.7.0, NiceGUI 3.18.0, Streamlit 1.66.1; dependency validation and `pip check` clean; 102 transport/schema/contract tests passed before execution.
- Financial preflight: independent reconciliation 497 PASS / 0 FAIL / 1 unavailable; application validation first showed 4 expired fund-weight warnings, cleared by the existing sector-only Yahoo refresh to the baseline **333 / 0 / 0 / 16 / 3**. Eleven active holdings, all with automatic dividend mode; saved Investor Profile matched the authorized values exactly.
- Blocked-transport dry run: 90,384 counted characters (schema 11,929; schema valid against the JSON Schema metaschema, strict-subset lint clean), body keys exactly `model, messages, stream, store, response_format, reasoning_effort, max_completion_tokens`, privacy checks negative for prompt and schema, employer ticker absent from the eligible-allocation enumeration.

## 2. Execution
Configuration (process-local overrides, production `.env` untouched): `openai_compatible`, `gpt-6.2-sol`, `json_schema_strict`, `reasoning_effort=low`, `max_completion_tokens=16000`, stream off, `store:false`, no temperature/top_p/tools/web search/memory, client timeout 150 s (transport grace over the provider's 120 s deadline).
The in-application request measured 92,329 provider-counted characters (prompt 80,437 + schema 11,929 less framing), 7,671 under the 100,000 limit, with privacy checks negative. The admission record was created exclusively before transport; the guard blocked everything else.

| Measurement | Value |
|---|---|
| Endpoint / auth | `POST https://api.1min.ai/openai/v1/chat/completions`, Bearer |
| HTTP status | **504**, `text/html` (Cloudflare page naming api.1min.ai as the failing host) |
| Provider HTTP duration | 120.33 s |
| Whole workflow | 122.5 s (preparation 1.2 s, financial validation 0.03 s) |
| Response body | 6,395 bytes of HTML; no JSON, no usage, no finish reason, no request id |
| Credits | **Not reported.** Whether credits were reserved or charged is unknown; no balance request was permitted, so nothing is asserted |
| Retries | 0 |

## 3. Failure analysis (offline)
- **Failure stage:** provider/gateway, before any model output reached the application. The response never reached JSON parsing, schema conformance, local validation, allocation validation or publication.
- **Most likely cause (inference, not proof):** the generation did not finish within the documented two-minute deadline; the 504 arrived at 120.3 s, matching the deadline. A rejected schema, unsupported `reasoning_effort`, unsupported model or oversized request would be expected to return a fast 4xx JSON error, and none did, so those are *not indicated*. The response contains no information that would allow stating that the schema or reasoning setting was *accepted*.
- The required output (15 sections, 11 holdings, references, allocation) is about 6,000+ visible tokens before reasoning; whether GPT-6.2 Sol can emit that within ~118 s on this route is the open question.
- Classification: **generation deadline / output capacity** (probable); provider compatibility, schema incompatibility, model configuration and application defects are not evidenced; financial-evidence compliance and analytical quality could not be assessed.
- Application behaviour was correct and safe: the HTML body was not exposed, the message was "1min.AI provider failure (HTTP 504)", no result was saved, and the guard refused further requests. Minor gap: the run was categorized "unknown" rather than as a timeout.

## 4. Items that could not be verified (no response)
Acceptance of `$defs`/`$ref`/`anyOf`/strict schema, `reasoning_effort=low`, `max_completion_tokens=16000`, actual usage and credits, reasoning-token volume, finish reason, and every response-quality item in the brief (JSON validity, 15-section review, holding review, allocation, financial reasoning, comparison with the two GPT-4o-mini attempts). The previous GPT-4o-mini attempts completed in 54.9–74.4 s and cost 16,702 and 18,547 credits; no GPT-6.2 Sol figure exists.

## 5. Integrity and state after the run
- Isolated databases are logically identical to the pre-run backups; no assessment rows exist; holdings, profile and dividend settings unchanged.
- After a controlled restart the exhausted admission was re-verified (a blocked probe call, no transport); the isolated app runs on port 8773 with the live execution block restored.
- Suite baseline (1,839 tests) untouched: no repository file changed.

## 6. Recommended corrections before any further paid attempt (not executed)
1. Obtain provider guidance (documentation or support) on whether 504 at the deadline is billed and whether streaming keeps long generations alive within the two-minute deadline.
2. Reduce generation time: a faster eligible model, or a smaller response (shorter prose fields, fewer free-text strings) so a complete JSON finishes well inside ~100 s; consider lowering `max_completion_tokens` only together with a shorter response, since a `length` finish is rejected.
3. Consider splitting the assessment into smaller sequential requests (each separately authorized and validated) if one response cannot fit the deadline.
4. Map HTTP 504/524 to the application's timeout category and keep HTML bodies out of diagnostics.
5. Any further live attempt needs a new, separate authorization; this one is consumed.
