# AI Enhancement Phase 5B.3 — final response schema corrections and model-upgrade readiness

**Corrections implemented and verified offline.** No live AI request, no credits, no model/provider change, no financial-calculation or validation weakening, no commit or push. Version remains **2.3.0 under development**. The isolated application (port 8773) was not modified or restarted; its live-execution block is unchanged (Phase 5B and 5B.2 admission records exhausted). Phase 5B.4 / 5C were not begun. Private financial data and provider responses stay outside Git.

## 1. Confirmed schema deficiencies (from Phase 5B.2)
| # | Deficiency | Status |
|---|---|---|
| S1 | Action, confidence and priority **enumerations were absent** from the provider prompt (the 5B.1 type-only schema removed the only place they appeared). The model returned priority `MEDIUM`. | Fixed |
| S2 | Holding `strengths/weaknesses/limitations` types not stated; the model returned bare strings in all 33 fields. | Fixed |
| S3 | Executive summary requirement (exactly 3 + 3) buried in a long ambiguous token; the model omitted both. | Fixed |
| S4 | Evidence requirements lived in a separate index far from the section entries; the model returned empty evidence in every section. | Fixed (now inside each section entry) |
| S5 | Allocation eligibility listed only eligible tickers in the checklist; no excluded list, reasons or budget; the model allocated 20% to the employer stock. | Fixed |
| S6 | Section status rules (e.g. Data Quality marked UNAVAILABLE while available) were enforced by the validator but not stated. | Fixed |
| S7 | Duplicated constants risk: enumerations/limits existed as literals in the validator and nowhere in the prompt. | Fixed (single source) |

## 2. Corrections implemented
- **Single source of truth.** `portfolio_enhanced_ai.py` now defines every enumeration, field set and limit once (`ACTIONS`, `CONFIDENCE`, `PRIORITIES`, `GROUPS`, `STATUSES`, `ALLOCATION_STATUSES`, `ALLOCATION_MODES`, `NOTES`, `SECTION_FIELDS`, `HOLDING_FIELDS`, `ACTION_FIELDS`, `PROPOSAL_FIELDS`, `ENTRY_FIELDS`, `LIMITS`, `METHODOLOGIES`, …). The runtime validator was refactored to read them (behaviour unchanged) and the prompt is generated from the same objects; the three section-status rules became one predicate, `_status_allowed`, used by both the validator and the prompt.
- **`type_definitions(bundle)`** (sent as “Field type definitions (not output)”): exact JSON types, enumerations, cardinalities (strings, string arrays with bounds, object arrays, nested `notes` object with its eight keys, numbers for `percent|amount`, `boolean true`, fixed `methodologies`, `string[3]` for executive strengths/concerns, `action_object[5..20]`, `alternatives[0..2]`, evidence-id rules, “never a bare string” on every holding array). No example values.
- **Per-section requirements in the template.** Each of the 15 section entries states its allowed statuses (derived from data availability) and, for the 12 quantitative sections where eligible evidence exists, the minimum reference count with the exact eligible evidence families, ids and non-null fields (large families point to their local table; identical lists are spelled out once then referenced; the employer section names only the employer's own holding, matching the validator). Sections with no eligible evidence say so; Data Quality requires naming actual missing evidence.
- **Allocation eligibility.** `allocation_rules(bundle)` states the current regular budget, eligible tickers, excluded tickers **with reasons** (employer stock / ESPP-enabled, from current configuration — no issuer is hardcoded; a test enforces this), percent-mode rules (sum exactly 100, each ticker once, at least one entry, per-entry reasoning/benefit/risk, own-holding evidence only) and the no-repair statement; zero/unknown budgets get their own rules. The checklist repeats eligible/excluded tickers.
- **Contract text** tightened and extended with the analytical-quality requirements (holding-specific reasoning, honest uncertainty, REIT/option-income/bond/history/ESPP-retention/stress/projection rules, “identical actions only when individually justified; do not invent variety”). The separate eligible-reference JSON block was removed (now inline); `eligible_reference_index()` remains for compatibility.
- Prompt order: contract → type definitions → allocation rules → response template → completion checklist (last). Parser, evidence rules, privacy filter, 120,000-character limit, no-retry behaviour and provider request fields are unchanged.

## 3. Schema ↔ validator consistency results
New `tests/test_ai5b3_contract_consistency.py` (27 tests): every enumeration value appears in the final assembled prompt (and `MEDIUM` does not); the definition object keys equal the validator field sets; array types/cardinalities are explicit; **patching a constant (new action, priority, note, limit) flows into both the prompt and the validator**; no enumeration literals are duplicated in the generators; every enum/array/cardinality/completion/extra-field violation is rejected; for every availability × status combination the allowed statuses printed in the prompt equal the validator's accept/reject outcome; listed eligible ids/fields are actually eligible and null-valued fields are never advertised; every listed eligible ticker validates and every listed excluded ticker is rejected by the independent allocation validator; synthetic reproductions of each Phase 5B/5B.2 defect are each rejected independently.

## 4. Offline replay of both failed live responses (private, no network)
Original provider-response files verified byte-identical before/after; replay used the corrected code against each captured snapshot.
- **Phase 5B response:** still rejected (JSON error line 411 col 2); delimiter-repaired in-memory copy still rejected (legacy portfolio_analysis prose); one mocked call, nothing published.
- **Phase 5B.2 response:** still rejected (“Invalid analytical section”); one mocked call, nothing published.
- On each real evidence bundle a *synthetic* known-good response is accepted, and each of nine observed defects applied on its own copy (missing section, legacy prose, empty evidence ids, empty numerical references, empty executive strengths/concerns, invalid priority, strings for arrays, unsupported availability, numeric narrative) is rejected; an equal split that includes the employer stock yields a REJECTED allocation (no repair). The eligible/excluded inventory for the real configuration is 10 eligible tickers, 1 excluded (the employer stock, because of the separate ESPP stream). No repaired or reconstructed assessment was published.

## 5. Prompt size comparison (offline, mocked provider; benchmark JSON in `AI_ENHANCEMENT_PHASE5B3_BENCHMARK.json`)
| Scenario | Phase 5B | Phase 5B.1 | **5B.3** | Remaining | Template chars |
|---|---:|---:|---:|---:|---:|
| 11 holdings | 61,337 | 66,078 | **69,556** | 50,444 | 7,435 |
| 40 holdings | 75,598 | 80,745 | **84,426** | 35,574 | 7,435 |
| 100 holdings | 104,197 | 110,184 | **114,287** | **5,713** | 7,436 |
| extensive history | 61,629 | 66,370 | 69,848 | 50,152 | 7,435 |
| extensive research | 75,858 | 81,005 | 84,686 | 35,314 | 7,435 |
| missing inputs | 51,377 | 55,136 | 57,779 | 62,221 | 5,618 |
| partial fund coverage | 62,969 | 67,710 | 71,188 | 48,812 | 7,435 |
| complete Phase 2 | 61,291 | 65,926 | 69,451 | 50,549 | 7,376 |
Every scenario: 15/15 sections, full holding coverage (11/40/100), exactly one mocked provider attempt, parsing ≤0.8 ms, validation ≤16 ms. **Honest reading:** the prompt grew another ~3.5k–4.1k characters (≈5–6%) because definitions, per-section evidence lists, allocation rules and the longer contract are now explicit; the 100-holding case has only 5.7k characters of headroom under the unchanged 120,000 limit (the existing optional-context trimming and refusal still apply). Mocked results say nothing about live model behaviour.

**Actual isolated portfolio, blocked-transport dry run** (throwaway copy of the isolated app overlaid with the current source; nothing transmitted; live app untouched): **83,414 characters** (≈20,854 est. tokens; Phase 5B.2 request 82,668; dry run then 80,748), **36,586 remaining**, 11/11 holdings, 15 sections, context 516,694 → 40,754, schema 7,846, type definitions 3,196, allocation rules 758, checklist 1,361, contract 4,363 (was 6,027). All contract checks true (enumerations, arrays, 3+3, per-section minimums, “Excluded tickers: HD (employer stock…)”, budget, checklist last, old instruction absent). Privacy checks negative for credentials, e-mail, SSN, paths, usernames, 80 private identifiers, raw statements. Financial validation unchanged: 333 PASS / 0 WARNING / 0 FAIL / 16 UNVERIFIABLE / 3 NOT_APPLICABLE; independent reconciliation 497 PASS.

## 6. Regression results (locked interpreter: Python 3.12.10, pandas 2.3.3, yfinance 1.7.0, NiceGUI 3.18.0, Streamlit 1.66.1; dependency validation and `pip check` passed; repository `.venv` not used)
**Full discovery after all changes: 1,800 tests, OK — zero failures, zero errors** (339.5 s). That is the 1,766 baseline + 27 consistency tests + 7 model-readiness tests; the Phase 5B.1 contract test file was adjusted for the relocated requirement text (no assertion weakened). This single run is not combined with any other. Syntax compile and `git diff --check` clean. Zero live requests.

## 7. Model configuration audit
- **Source / precedence:** `ONEMIN_AI_MODEL` environment value (loaded from the local `.env`) → else code constant `ONEMIN_AI_DEFAULT_MODEL` (`gpt-5.6-sol`, an unverified default). `ai_options()` builds the UI list as that default plus recommended identifiers (`gpt-4.1-mini`, `gemini-2.5-flash`, `claude-haiku-4-5-20251001`, `gpt-4o-mini`); the global Run AI Analysis control passes the selected string through unchanged. A second, unused list of `gpt-5.6-*` names exists in `nicegui_app/services/configuration.py` (not wired in — a drift hazard worth consolidating later).
- **Request construction:** only `type`, `model`, `promptObject.prompt`, `settings.withMemories`, `settings.webSearchSettings.webSearch`; identical for every model (tested). No undocumented parameter exists to send.
- **Identifier handling:** no local allow-list; an unsupported id yields a provider 400/404/422 mapped to `OneMinAIUnsupportedModelError` after exactly one request (tested); no fallback, no retry, no automatic switching.
- **Parsing/metrics:** model-agnostic (`aiRecord.aiRecordDetail.resultObject` strings joined; usage from `metadata.credit/inputToken/outputToken/totalToken/finishReason`; truncation indicators `length/max_tokens/…`). Unknown metadata is simply absent from diagnostics.
- **Timeouts:** one global read timeout (180 s default, `ONEMIN_AI_TIMEOUT_SECONDS`), not model-specific; slower models may need it raised. Estimated tokens are chars/4 for every model.
- **Persistence/history:** the persisted model is the provider-resolved `aiRecord.model` (falls back to the requested id); credits/tokens/finish reason are stored as diagnostics; saved assessments carry no model-dependent enumerations, so mixed-model history remains readable (tested for resolved-model persistence).
- **Hardcoded `gpt-4o-mini`:** none in production logic (a test asserts the client, response and enhanced modules do not contain it). It appears in the recommended list, tests, and the *private* acceptance guard (`phase5b*_guard.py`), which pins the model by design and would need a deliberate, separately authorized edit for a comparison run.
- A future model change therefore needs no change to financial calculations or validation.

## 8. Alternative-model compatibility findings
Measured: none (no comparison request was authorised). Structural readiness only: the four recommended identifiers are selectable today and produce byte-identical prompts; the same strict validation applies to each. 1min.AI's documentation reviewed in Phase 5B.1 states no per-model context window, output limit, JSON mode or pricing, so suitability, latency and credit cost of any alternative are **unknown** until measured. Documented risk: the real prompt is ≈83k characters (≈21k tokens) and the required output ≈24k characters; a model with a smaller context or output cap would fail on size, not contract.

## 9. Remaining limitations
- The prompt is larger and the 100-holding headroom is small (5.7k chars).
- Two successful-structure samples of gpt-4o-mini do not show it can follow the evidence-citation requirements; this phase removes prompt-side causes it could not previously have satisfied (missing enumerations/types, distant requirements) but cannot predict model behaviour.
- Relevance families are static prefixes; the validator remains strictest-wins.
- The model list in `configuration.py` vs `portfolio_ai.py` should be reconciled.
- Success-path UI/history/export acceptance has still never run live.

## 10. Controlled model-evaluation readiness
**Ready, with owner authorization still required.** Suggested design (not executed): same captured snapshot and prompt, one request per model, no retries, models chosen from those the owner's 1min.AI account offers (e.g. the four selectable identifiers, plus the configured default if available), scored offline by the unchanged validator on JSON validity, 15/15 sections, reference compliance, allocation validity, latency and credits; a copy of the private guard parameterised by model and an exhausted-request record per run. First decide whether to attempt one more `gpt-4o-mini` run on the corrected contract as the control. Do not switch the configured model until measured evidence exists.
