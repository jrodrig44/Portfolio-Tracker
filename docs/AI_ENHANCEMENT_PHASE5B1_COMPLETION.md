# AI Enhancement Phase 5B.1 — response contract optimization and analytical reliability

**Status: corrections implemented and verified offline. No live provider request, no credits, no commit/push, no production change.** Version remains **2.3.0 under development**. Provider (1min.AI) and model (gpt-4o-mini) are unchanged; the isolated live-execution block (one admitted request) is untouched and port 8773 is left available for owner review. Phase 5B.2 / 5C were not begun. Companion document: `AI_ENHANCEMENT_PHASE5B1_AUDIT.md` (defects C1–C9, provider capability audit).

## 1. Confirmed application defects (corrected)
C1 empty PROPOSED allocation example; C2 empty `numerical_references` example *and* accepted answer; C3 copyable placeholder text; **C4 contradictory instruction — the Analysis contract told the model to populate legacy `portfolio_analysis` prose, which enhanced validation rejects (the offline replay shows the first live response had done exactly this)**; C5 binding contract placed last, template mid-prompt; C6 no explicit section/ticker inventory; C7 no evidence-relevance checks; C8 empty PROPOSED allocation was only a soft component rejection; C9 unspecific missing-section error. Details in the audit.

## 2. Potential model limitations (unproven)
One sample: stopped at 16.7k of ≈24k estimated characters with finish reason `stop`; weak asset-specific reasoning and the HD yield commentary may be model or prompt effects. See §13.

## 3. Response template findings and changes
- Provider prompts no longer use an example assessment. `prompt_schema(bundle)` is type-only (`<…>` tokens, one shared section definition, one-line holdings/actions/entry descriptions). It contains no tickers, no default action/confidence, no `PROPOSED` with empty entries, and no empty `numerical_references` list. `response_template(..., enhanced=True, schema_bundle=bundle)` returns it inside the unchanged top-level envelope.
- `template()` is kept only as a local skeleton for fixtures/legacy callers; every value is an explicit unavailable state (`UNAVAILABLE`, `completion=false`, empty lists) and it is not sent to the provider. Legacy (non-enhanced) templates are byte-identical, so saved assessments and history are unaffected.
- Dynamic, locally supplied inputs replace static examples: `eligible_references` (eligible ids and non-null fields grouped by family, with large families pointing to their local table instead of repeating ids; per-section minimum and permitted id prefixes) and an end-of-prompt completion checklist (all fifteen section ids, every inventory ticker, eligible allocation tickers, budget state, action groups, completion flag).
- `CONTRACT_INSTRUCTIONS` rewritten: states precedence over the legacy prose instruction, forbids copying schema/placeholder text, and adds the analytical-quality requirements (what the evidence shows / why it matters / action or monitoring / limiting information; HD resolved annual dividend vs trailing provider yield, ESPP participation vs retention, REIT FFO/AFFO, option-income distribution vs total return, account-value vs contribution-adjusted return, stress price vs dividend shocks and unavailable rate sensitivity, projection scenario comparison, mandatory Data Quality and Limitations).

## 4. Official provider capability findings
No documented JSON mode, JSON Schema, structured output, temperature, max-token, output-size or finish-reason controls on the Chat with AI endpoint; only the documented `prompt`, `conversationId`, `settings` (`webSearchSettings`, `historySettings`, `withMemories`) and `attachments`. Therefore **no structured-output path was added**; a test asserts the request payload contains only documented fields. Strict local parsing remains authoritative. Full notes in the audit.

## 5. Before and after prompt comparison (offline, mocked provider)
Complete assembled prompt characters, 120,000-char safeguard unchanged (benchmark JSON: `AI_PHASE5B1_CONTRACT_BENCHMARK.json`):

| Scenario | Before | After | Remaining (after) | Template before→after |
|---|---:|---:|---:|---:|
| 11 holdings | 61,337 | 66,078 | 53,922 | 5,281→2,981 |
| 40 holdings | 75,598 | 80,745 | 39,255 | same |
| 100 holdings | 104,197 | 110,184 | 9,816 | same |
| extensive history | 61,629 | 66,370 | 53,630 | same |
| extensive research | 75,858 | 81,005 | 38,995 | same |
| missing inputs | 51,377 | 55,136 | 64,864 | same |
| partial fund coverage | 62,969 | 67,710 | 52,290 | same |
| complete Phase 2 | 61,291 | 65,926 | 54,074 | same |

Honest reading: the response schema shrank 44% (−2.3k) but the prompt **grew** 4.7k–6.0k characters (≈7–9%) because the new eligible-reference index (≈2.5–3.4k), completion checklist (≈1.3–2.5k, grows with tickers) and stronger contract (+2.3k) were added. The 100-holding scenario still fits but with 9.8k rather than 15.8k characters of headroom. Holding coverage was 11/40/100 and all 15 sections in every scenario, with exactly one mocked provider attempt each; parse time ≤0.7 ms and validation ≤16 ms. Local financial tables already were, and remain, rendered by the application; the model is never asked to reproduce them. I did **not** remove evidence tables or optional context to shrink the prompt, because that would trade coverage for size. Estimated response requirement is unchanged (≈24k characters at 11 holdings, 100k at 100) — which is a risk for output capacity on a small model (§13). These mocked figures say nothing about live model behaviour.

Actual isolated portfolio, blocked-transport dry run (not transmitted): request 82,752 chars (≈20,688 est. tokens; the Phase 5B request was 76,806), 37,248 remaining; all 11 tickers and 15 section ids in the closing checklist, checklist is the final text of the prompt.

## 6. Revised numerical-evidence requirements
- Twelve quantitative sections (executive summary, health, holdings, asset-specific, dividends, diversification, employer/ESPP, history, stress, projections, milestones, contribution) must carry ≥1 `{evidence_id, field}` reference when status is ANALYZED/PARTIAL **and** eligible evidence exists in that section’s families. An empty list is rejected with the section named.
- References must be supplied, non-null, eligible fields, cited in the section’s `evidence_ids`, and in a family relevant to that section (e.g. stress cites `stress:`/`app:portfolio`; employer/ESPP may cite only the employer’s `holding:` record). Values are resolved locally; echoed values keep the existing tolerances and contradiction rejection.
- Honest PARTIAL/UNAVAILABLE/NOT_APPLICABLE remains valid when no eligible evidence exists (tested).
- Holding assessments and allocation entries may not cite another security’s evidence.
- Narratives with digits and verbatim placeholder/schema text (including `<…>` tokens and the old template phrases) are rejected.

## 7. Contribution allocation
Empty `PROPOSED` primary or alternative with a positive regular budget and at least one eligible (non-employer, non-ESPP) security is a hard rejection naming `contribution_optimization`. Prompt prefers `mode=percent` summing to exactly 100 with deterministic local cent conversion (existing Phase 2 validator, unchanged). Employer/ESPP exclusion, duplicate/unknown/negative prevention, rounding, zero-budget behaviour (NOT_APPLICABLE, empty entries) and independent alternative validation are preserved and tested. Nothing is manufactured or redistributed; unreconciled proposals stay REJECTED.

## 8. Response completeness safeguards
Strict parser unchanged: no delimiter repair, no invented sections, completion must be `true`. Added: explicit 15-id checklist, ticker inventory, closing placement, `missing_sections` + section named in safe diagnostics (never response text).

## 9. Offline replay of the original failed response (private; no network)
Replay used the unmodified original response (file hash identical before/after) through the revised application:
- Original: rejected, JSON error line 411 col 2 position 16,686; one mocked call; nothing published.
- In-memory delimiter-repaired copy: still rejected, first on **populated legacy `portfolio_analysis` prose (all five fields)**; after clearing that on a temporary copy, rejected for the missing **Data Quality and Limitations** section; after adding a diagnostic filler section, rejected for **empty numerical references** (executive summary first). All twelve quantitative sections had empty references while eligible evidence existed.
- Primary allocation: PROPOSED with zero entries against a positive regular budget → rejected (component and, now, response level).
- Unsupported numeric narrative and invalid evidence references remain covered by unchanged validators and tests. No diagnostic copy was published, persisted or exported. Details are in the private owner report only.

## 10. Benchmarks
Section 5 and `AI_PHASE5B1_CONTRACT_BENCHMARK.json` (both original and revised measured with the same script; original measured from `git archive HEAD`).

## 11. Regression tests
- **Final full discovery (`python -m unittest discover -s tests`, one run, after all changes): 1,766 tests in 398.3 seconds — 1,765 passed, 1 error.** This is not combined with any other run.
- The single error is `test_phase5a1_dividend_resolution.DividendCompatibilityTests.test_streamlit_manual_zero_does_not_use_yahoo`: a pandas 3.0.5 `LossySetitemError` raised in the existing `nicegui_app/services/calculations.py` (`frame.loc[explicit,'dividend_yield_pct']=…`). It fails identically on an unmodified `git archive HEAD` copy run with the same interpreter/venv, so it is **pre-existing and environmental/unrelated to this phase** (Phase 5B reported all tests passing, so the installed pandas likely changed since). It was not touched because it sits in financial-calculation code this phase must not change. It needs an owner decision.
- Before the final run: the 67 existing enhanced-contract/workflow tests passed after the fixture update; the 29 new tests pass.
- Syntax compile of all changed Python files and `git diff --check`: clean.

New file `tests/test_ai5b1_response_contract.py` (29 tests): schema/skeleton content, assembled-prompt order and single provider attempt, section inventory, missing final section, missing closing delimiter, empty/irrelevant/other-holding references, honest unavailable sections, numeric narrative and placeholder rejection, legacy-prose rejection, allocation cases (empty, percent, employer/unknown/duplicate/negative/unreconciled, other-holding evidence, zero budget), a synthetic reproduction of the observed failure shape, undocumented-field guard and no-network guard. `tests/enhancement3_fixtures.py` now adds eligible references to its synthetic valid response; no private data entered Git.

## 12. Remaining limitations
- Prompt-only contract; output-length and finish behaviour are not controllable through documented 1min.AI fields.
- Required output (≈24k chars at 11 holdings) may exceed what a small model reliably emits in one pass; 100-holding portfolios leave ~9.8k characters of request headroom.
- Prompt grew; redundancy between enhanced tables, compact context and manifests remains and is a candidate for a later, evidence-preserving reduction.
- Relevance families are static prefixes; legitimate cross-section citations outside them would be rejected (conservative).
- Hard-rejecting empty-quantitative-reference responses increases strictness; fewer first attempts may pass until the model complies. Differentiation between holdings and generic commentary are only partly detectable deterministically (digits, placeholders, empty references); the rest needs owner review.
- Nothing here shows improved live behaviour.

## 13. Recommended model strategy
Measured: one gpt-4o-mini sample — 22,479 input / 3,659 output tokens, 16,686 chars, 74 s, 16,702 credits, finish `stop`, incomplete JSON. Not measured: any other model. 1min.AI’s public pages did not expose a model list, limits or pricing to this review, so no alternative is claimed available or better. Recommendation: after owner authorization, run one **controlled comparison** — same captured prompt (revised contract) on 2–3 models chosen from the owner’s account model list, one request each, no retries, scored offline on JSON validity, 15/15 sections, reference compliance, allocation validity, latency, credits. Keep the current model as control; evaluate larger-output/stronger-instruction-following models first. Do not switch the configured model before that evidence exists. (The client’s built-in default identifier `gpt-5.6-sol` is an unverified configuration constant, not a recommendation.)

## 14. Readiness for a second controlled live test
**Ready from an application-contract standpoint; not yet authorized.** A second run requires fresh explicit owner authorization (the existing guard blocks it). Recommended before authorizing: review this report and the private owner report, decide on the model comparison, and accept that the strict validation may still reject the response — a rejected response is a correct outcome, not a failure to repair.

## 15. Phase 5B.1A — supported-environment validation (final)

**Root cause of the earlier failure: unsupported dependency environment, not an application defect.** The Phase 5B.1 full run used the repository's in-tree `.venv`, which holds pandas **3.0.5** (also nicegui 3.16.0, streamlit 1.60.0, yfinance 1.5.2) — outside `requirements.txt` (`pandas>=2.2.2,<3.0`) and not matching `requirements-lock.txt` (pandas 2.3.3, nicegui 3.18.0, streamlit 1.66.1, yfinance 1.7.0). `pip check` is clean in that venv (it checks consistency, not the lock) and I ran the tests with its bare `python`, bypassing the launcher's `dependency_validation` step. The launcher's machine-local environment (`%LOCALAPPDATA%\PortfolioTracker\venvs\…`) does not exist on this machine, so nothing enforced the lock. Phase 5B's 1,736-pass result predates that venv's drift.

**Corrected environment.** A disposable venv outside the repository (Python 3.12.10 from the system install, no global changes) with `pip install -r requirements.txt -r requirements-lock.txt` (the launcher's own command). Verified: pandas 2.3.3, yfinance 1.7.0, nicegui 3.18.0, streamlit 1.66.1; required imports succeed; `python -m dependency_validation --requirements requirements.txt --lock requirements-lock.txt` → “All declared and locked dependencies are installed and conflict-free”; `pip check` clean; the interpreter path printed by the test process is the disposable venv. Requirements/lock files untouched; the running port-8773 environment untouched.

**Previously failing test** (`test_streamlit_manual_zero_does_not_use_yahoo`) **passes** in the locked environment: manual zero stays zero, Yahoo not called, annual income 0, yield 0, source “Manual override”, no `LossySetitemError`. A pre-existing pandas `FutureWarning` (`fillna` downcasting, `app.py:1663`) is shown, not suppressed; it is unrelated and a candidate for a later cleanup. **No source change was needed**; no test was weakened or skipped.

**Final full regression (locked interpreter, one run after all changes): 1,766 tests, OK — zero failures, zero errors, no skips.** (339.7 s.) Syntax compile and `git diff --check` clean. The earlier 1,766-test/1-error run under pandas 3.0.5 is superseded and not combined.

**Correct command** (from the project root, PowerShell):
```
$py = "<locked venv>\Scripts\python.exe"
& $py -m dependency_validation --requirements requirements.txt --lock requirements-lock.txt
& $py -m pip check
& $py -m unittest discover -s tests
```
Create the locked venv with `python -m venv <path>` then `<path>\Scripts\python.exe -m pip install -r requirements.txt -r requirements-lock.txt`. Never test with the in-tree `.venv` until it is rebuilt from the lock (recommended; not done here). All Phase 5B.1 changes were confirmed intact by the 29 dedicated tests inside this run.
