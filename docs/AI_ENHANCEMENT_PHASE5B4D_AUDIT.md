# AI Enhancement Phase 5B.4D — architecture audit (single-request assumptions)

Scope: where the application assumed exactly one provider request per comprehensive assessment, and what could be reused. Evidence for the Phase 5B.4C failure: one request of 92,329 characters returned HTTP 504 after 120.33 s (the provider's documented generation deadline); no response, credits unconfirmed.

## 1. Components reviewed and verdict
| Component | Single-request assumption | Verdict |
|---|---|---|
| `portfolio_ai.run_ai_analysis` | Builds one prompt, one limit check, one `client.chat_with_ai`, one `validate_response`. `diagnostics['provider_ai_requests']=1` hard-coded. | **Extended**: strategy switch at the provider call; prompt assembly, preflight, validation, publication reused. |
| `portfolio_enhanced_ai.validate_enhanced` | Validates all 15 sections, holdings, allocations and actions in one function. | **Refactored** (behaviour-identical) into `_validate_sections`, `_validate_holdings`, `_validate_strategy`; the full validator is still the final acceptance boundary. |
| `portfolio_enhanced_schema` | One schema for the whole response. | **Reused**: segment schemas are sliced from it and pruned. |
| `portfolio_ai_response.validate_response` / `response_template` | Expects one complete JSON text. | **Reused unchanged**: the locally assembled assessment is passed through it. |
| `ai_model_config` | No strategy concept. | **Extended**: `execution_strategy` (`single_request` default, `segmented_sequential`), with validation. |
| `onemin_openai_client` / `onemin_ai_client` | Opaque timeouts; 5xx mapped to a generic provider error. | **Extended**: gateway-timeout (504/524), connect/read timeout, DNS and request-parameter classification; `classify_failure`. |
| `nicegui_app/services/integrated_ai.execute_manual_analysis` | One snapshot, one `run_ai_analysis`, one publication guard evaluated at the end. | **Reused**; passes a pre-request staleness guard so later segments are not purchased for an unpublishable assessment. |
| Snapshot services (`capture_snapshot`) | Immutable snapshot. | **Reused**; all segments reference the same snapshot id; nothing is refreshed between requests. |
| Persistence / export (`save_successful_analysis_snapshot`, Markdown) | One saved assessment per success. | **Reused**; segments are never saved individually; execution metadata is appended to the saved result and Markdown. |
| Duplicate-click/global admission (`_REQUEST_LOCK`, state.busy) | Process-wide lock around one run. | **Reused** (covers the whole segmented run). |
| Private live-test guards (`phase5b*_guard.py`) | Single admission record, single endpoint. | Not application code; a segmented live test needs a new 3-record guard (not built; no live test authorized). |
| `portfolio_ai_presentation.failure_category` | Keyword classification of messages. | **Extended** (gateway timeout, rate limit); a provider category recorded by the executor takes precedence. |

## 2. Assumptions that required change
1. A single request-size limit applied to the whole prompt → per-request limits (100,000 characters each), enforced before the first paid request for all three.
2. One response validated as a unit → three segment validators plus cross-segment checks, then the unchanged full validator.
3. Failure = no result → partial validated work now exists (checkpoints), kept outside the published history.
4. Credit/usage = one record → per-segment records, aggregate marked partial/unavailable when any segment lacks billing data.
5. Duplicate prevention by in-process lock only → durable per-(snapshot, segment) admission records.

## 3. What was intentionally not changed
Financial formulas, calculations, evidence registry, existing validation rules, the unified transport, default single-request behaviour, the saved-assessment schema, privacy filters, the one-button UI.
