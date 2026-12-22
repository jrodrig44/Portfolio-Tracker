# AI Enhancement Phase 5B.2 — second controlled live acceptance

**BLOCKED — CORRECTIONS REQUIRED.** The single authorized request completed and its response was syntactically valid and structurally much more complete than Phase 5B, but it **failed strict local validation**. No assessment was published or persisted. Version remains **2.3.0 under development**. No second request, retry, alternative model, paid research or SEC call was made, no code or validation rule was changed during the test, and nothing was committed. The live-execution block is restored and verified; the isolated application is left running on port 8773 for owner review. Phase 5C was not begun. Private financial data, the provider response and the owner report are outside Git.

## 1. Deployment and dependency verification
- Commit `8688ed3ee2d4efeb901645695ca66c7476b8c4d6`, clean working tree. The Phase 5B.1 sources (`portfolio_ai.py`, `portfolio_ai_response.py`, `portfolio_enhanced_ai.py`) were overlaid on the isolated copy (previous copies saved); all 114 tracked application source files then matched the commit byte for byte.
- Isolated application restarted twice (once after a controlled sector-data refresh, once after the request). Interpreter: the session's locked venv, Python 3.12.10, pandas 2.3.3, yfinance 1.7.0, NiceGUI 3.18.0, Streamlit 1.66.1. `dependency_validation` passed, `pip check` clean, runtime imports succeeded, 96 contract/workflow tests passed in that interpreter. The repository `.venv` (pandas 3.0.5) was not used; a separate disposable client environment drove the browser only.
- SQLite online backups with integrity checks were taken before any change. After the run, a logical comparison with those backups showed every table identical (holdings, profile, cash, transactions, assessment table still empty). Eleven holdings keep automatic dividend mode with NULL overrides. The Phase 5B admission record is byte-identical (hash verified); a separate Phase 5B.2 record, armed once and consumed exclusively before transport, cannot permit another request.

## 2. Financial preflight
Independent reconciliation **497 PASS, 0 FAIL, 1 unavailable**; application validation **333 PASS, 0 WARNING, 0 FAIL, 16 UNVERIFIABLE, 3 NOT_APPLICABLE** — identical to the Phase 5B baseline. A first pass showed 4 WARNING because the cached fund sector weights (IEFA, JEPI, SCHD, SDIV) had aged past the freshness policy (legitimate source expiry, not a contradiction); the existing sector-only Yahoo refresh procedure (no AI/SEC) produced new receipts for those four and the baseline counts returned. AGG and TFLO sector data remain unavailable as before. Reference values moved legitimately with prices: value ≈ $17,029, cost basis $17,239.10, income ≈ $937.84, yield ≈ 5.51%, HD ≈ 43.26%, Health 64.6.

## 3. Prompt verification (final assembled prompt, blocked-transport dry run, then the real request)
All checks true: old “populate portfolio_analysis” instruction absent and corrected instruction present; type-only schema with no PROPOSED/empty-reference example; no placeholder phrases; eligible-reference index and per-section requirements present; holding/allocation evidence rules present; 15 section ids, 11 tickers and the positive-budget rule in the final checklist, which is the last text. Dry run 80,748 chars; the real request was **82,668 chars** (≈20,667 est. tokens, 37,332 remaining, 11/11 holdings, 15/15 requirements). Context 616,829 → 40,795 chars. Schema 2,981; eligible index 4,645; checklist 1,227; evidence manifest 16,769. Optional context omitted as in Phase 5B (bounded legacy summaries, deterministic financials, non-selected comparison horizons). Privacy checks (credentials, e-mail, SSN, local paths, usernames, 80 private identifiers, raw statements) all negative.

## 4–5. Execution and side-by-side comparison
| Measurement | Phase 5B | Phase 5B.2 | Change |
|---|---:|---:|---:|
| Provider requests / retries | 1 / 0 | 1 / 0 | — |
| Total workflow | 74.391 s | 54.909 s | −26.2% |
| Provider HTTP | 72.073 s | 52.599 s | −27.0% |
| Provider client | 72.840 s | 53.341 s | −26.8% |
| Financial preparation | 1.250 s | 1.265 s | +1.2% |
| Financial validation | 0.031 s | 0.031 s | 0% |
| Prompt characters | 76,806 | 82,668 | +7.6% |
| Input / output / total tokens | 22,479 / 3,659 / 26,138 | 23,706 / 4,377 / 28,083 | +5.5% / +19.6% / +7.4% |
| Response characters | 16,686 | 24,210 | +45.1% |
| Provider envelope bytes | 103,581 | 117,351 | +13.3% |
| Credits (request-scoped) | 16,702 | 18,547 | +11.0% |
| Finish reason / truncation | stop / none | stop / none reported | — |
| JSON parse | failed (missing delimiter) | **succeeded**, 0.18 ms | — |
| Response validation, allocation validation, persistence, UI publication | n/a | not reached/not applicable (rejected at validation; duration not recorded) | — |

Under 60 s and inside the preferred 15,000–25,000 credit band. Performance is secondary to a valid result.

## 6. Acceptance result
| First-attempt deficiency | Phase 5B.2 |
|---|---|
| Missing outer JSON delimiter | **Fixed** — valid JSON, correct schema version/snapshot, completion true |
| 14/15 sections, no Data Quality | **Fixed** — 15/15 present |
| Legacy portfolio_analysis populated | **Fixed** — empty |
| Empty contribution allocation | **Partly fixed** — 5 entries, but invalid (below) |
| Empty numerical references | **Not fixed** — all sections: zero references and zero evidence ids |
| Generic, unsupported commentary | **Not fixed** — short generic summaries, all eleven holdings HOLD/MODERATE |

**Confirmed rejection causes (offline replay of the unmodified response; 103 component-level issues in the diagnostic pass collapse to these):**
1. Every section has empty `evidence_ids` and `numerical_references` despite the minimum-reference requirement (all 12 quantitative sections are ANALYZED; executive summary also lacks its three strengths and three concerns, so the first strict failure is “Invalid analytical section”).
2. Holding `strengths`, `weaknesses` and `limitations` were returned as strings, not lists (33 of 33 fields).
3. Action plan: five actions, all with empty evidence; priority value `MEDIUM` is not permitted.
4. `data_quality_limitations` returned UNAVAILABLE although the section is available (silent omission), with the right content but no limitation items.
5. Allocation: five equal 20% entries (AGG, O, HD, APLE, GOOD), including **HD, the employer stock, which is forbidden**; the application validator reports `unintended_espp_inclusion`, and the proposal reconciled to $0 allocated of $280 — rejected without repair.

## 7. Classification of the failure
- **Confirmed application defect (introduced by Phase 5B.1):** the type-only schema omitted the *types* of holding list fields and **removed every enumerated value** (action, confidence, priority were never listed once the example template was removed; a prompt scan confirms `ACCUMULATE`, `MONITOR`, `MEDIUM` alternatives are absent). The model had to guess (`MEDIUM` is wrong; the others were valid by luck). The executive-summary description was also verbose and ambiguous. These are prompt-contract faults, not model faults.
- **Model instruction adherence:** the model ignored the explicit eligible-reference/evidence requirements, the employer exclusion repeated three times (contract, checklist, ticker list) and the “no generic text” rule. Partly attributable to the contract growing to ~6k characters and ~83k total; not provable which.
- Not responsible: JSON syntax, section inventory, truncation, response size, application parsing/validation defects (strict validation behaved as designed; a diagnostic-only check of the replay showed each rejection is legitimate), contradictory legacy instructions (gone).
- Quality (informational; the response was rejected): unsupported claims such as “sustainable payout ratios” for a REIT, “P/E reasonable compared to sector” for HD, an unqualified “significant increase in portfolio value” (account value not return), no use of the resolved HD dividend or any scenario numbers; REIT, option-income and bond notes are plausible but non-quantitative. Overall section ratings: Insufficient for all analytical sections; Data Quality content Adequate; Contribution Optimization Insufficient (invalid). Per-section and per-holding detail is in the private owner report.

## 8. Browser, export, persistence, restart
Read-only checks after the failure: Analysis, Insights, Health, AI Analysis, Holdings at 1920/1366/430/390/375 px — **26 checks, 0 page errors, 0 console errors, 0 overflow**. The AI Markdown export correctly refuses (“No AI analysis is available to download”). Actual comprehensive JSON (847,675 B), Markdown (389,415 B) and holdings CSV downloaded with no local paths, file URIs or e-mail. Controlled restart: guard exhausted-request probe passed, submitted count stays 1 across reload/restart/exports, no assessment or history record created, financial tables unchanged. Success-path checks (assessment display, charts, history selection, AI export) remain **blocked for acceptance** because no response passed validation; synthetic coverage is not substituted.

## 9. Remaining defects and recommendation
1. Restore enumerations and list types to the schema (action, confidence, priority, group, notes object, strengths/weaknesses/limitations lists, executive strengths/concerns) — a small deterministic fix, **application correction**.
2. Make evidence requirements impossible to miss: shorter contract, per-section id/field suggestions resolved locally, and fewer duplicated employer-exclusion statements; consider percentage-based allocation over a locally supplied eligible ticker list only.
3. Add offline regression tests reproducing every confirmed cause above (including `MEDIUM`, string lists, empty evidence, HD allocation).
4. Only after 1–3: a **controlled model comparison** (same captured prompt, separate owner authorization), because two samples show gpt-4o-mini completing structure but not following evidence instructions. Do not change the model on this evidence alone. An alternative structured strategy (multi-step local assembly of deterministic fields) should be considered if a second prompt revision also fails.
Any further live execution requires separate owner authorization; none was attempted.

**Readiness: BLOCKED — CORRECTIONS REQUIRED.**

## 10. Verification
No source or test changes were made in this phase (documentation only). The 1,766-test baseline from Phase 5B.1A was not re-run, as no code changed; the 96 contract/workflow tests were re-run in the isolated locked interpreter and passed.
