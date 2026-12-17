# Phase 5B.3 completion

Version **2.3.0 under development**; baseline reviewed commit `1538c9058ed43ddf83fc464350c1b681b297a7b7`. Production live research and adjustments remain disabled. No paid AI, SEC requests, provider/model changes, production database changes, commit or push. Phase 5C is not implemented.

## Defect, architecture and precedence (1–4)

Before changing production code, `test_A_newer_suspension_blocks_older_declaration` reproduced the reported error: a December 10 $1.10 quarterly declaration and frequency plus a December 15 suspension were all Verified, yet annual income was $440.00000000000006 rather than zero for 100 shares. The failing output was retained locally in `.phase5b3-before.log`.

Root cause: Phase 5B.2 selected the newest declaration independently of `distribution_status`. Its independent validator verified the selected amount/frequency arithmetic but did not inspect all later program events. A newer suspension could therefore be omitted by both the selection and its acceptance checks.

`dividend_event_resolution.py` now resolves all authenticated program events before choosing an amount and keeps the payment ledger separate. `research_event_schema.py` validates explicit event type/scope/link metadata at ingestion and read time. `dividend_event_validation.py` independently reconstructs chronological constraints without calling the production resolver/ledger. [Complete event policy and financial examples](AI_DIVIDEND_EVENT_POLICY.md) and [financial source precedence](AI_FINANCIAL_SOURCE_PRECEDENCE.md) define eligibility, unresolved states and fallback.

## Financial events (5–13)

Effective suspensions block old declarations and stale frequency/Yahoo information. New reductions/increases use compatible current declarations, never retrieval or scheduled-payment ordering. Reinstatement requires a verified current amount or unambiguous newer recurring declaration. A reinstatement without an amount remains unknown; after suspension an explicitly labeled zero safeguard prevents revival of the old estimate. Cancellation/withdrawal affects the referenced payment, not the whole program. Corrections replace explicit targets once; unmatched or contradictory links remain conflicts.

Frequency changes require paired effective periods. Ordinary, special, one-time, capital-gain, return-of-capital, variable fund and REIT classifications remain distinct. Current amounts and comparison percentages use compatible share bases; a reviewed new-shares-per-old-share split factor can normalize the original per-share comparison. Unsupported corporate-action chains, identifier/class changes and missing split history cannot authorize unsupported conclusions or accounting writes.

Capture-time occurrence verification survives subsequent Stale cache/run views, so a manual assessment with failed retrieval cannot erase the suspension barrier. This timestamp never renews current verification or freshness. Unmatched payment actions or later contradictory program statuses also cannot reinstate a previously confirmed suspension. They remain explicitly conflicting, with the last confirmed zero safeguard retained unless a compatible newer recurring declaration establishes resumption. Originally verified expired suspension occurrences retain a **Stale / unresolved** barrier and zero recurring calculation. This is not newly verified current evidence or a claim of reinstatement. Future announced actions remain separate until effective. No automatic research or paid AI resolves uncertainty. Turning adjustments off restores original-source behavior explicitly.

## Payments, overrides and propagation (14–21)

Pending declarations remain separate from received distributions and estimated forward recurring income. A scheduled date passing does not establish receipt. Confirmed paid/historical records remain available after suspension; an individual cancellation contradicting a confirmed receipt is a conflict rather than silent historical deletion. Research records describe public per-share payments, not proof of personal brokerage cash receipts. Partial trailing histories remain observed and missing periods are not zero.

Positive and zero user overrides remain authoritative, with issuer discrepancies shown. Existing annual/monthly income, holding/weighted yields, income shares, category/sector income, quality, projections and applicable alerts recompute from effective inputs. Market value and basis cannot change from dividend events. Analysis, Insights and Health share the validated snapshot; all seven established Health components are independently checked. Excluded Analysis concentration/ESPP, contribution and Yahoo supplemental sections retain original behavior.

The established Data Quality score penalizes zero yield as missing even for confirmed suspension/zero dividends. This methodology is unchanged and disclosed in source details and independent coverage warnings. No Health or Snowball formula was redesigned.

The change summary contains original/researched/effective DPS, selected source, issuer/status dates and verification, per-holding actual income changes, comparable percentage where defined, pending treatment and limitations. Existing expandable details display event summaries. Saved-report regeneration now preserves the captured financial-event section instead of dropping it, while presenting current eligibility separately from historical selection.

## Independent validation and holdings lifecycle (22–23)

The validator checks original facts, including omitted suspension records, against actual selected values. An intentionally forged old-declaration selection fails independent suspension precedence; the publication workflow rejects it before any provider call. Existing arithmetic, protected inputs, allocations and seven Health components remain independently validated. Provider failure can publish valid finance while preserving the previous complete AI result. Revision guards prevent delayed results from overwriting edits; rollback and prior Phase 5B.2 failure tests remain intact.

Sales, reversals, reopened/closed positions, refreshed prices and overrides use current ownership and cached evidence without AI/HTTP. A reversed sale cannot restore pre-suspension income. Restart and observer sessions read the same immutable financial ledger and revalidate under current policy.

## Thirteen acceptance scenarios (24)

| Scenario | Isolated result |
|---|---|
| A suspension | 100 shares, $50 price: $5,000 value, zero recurring annual DPS/income/yield, historical records preserved. |
| B reduction | Quarterly $0.75: $300 annual income, -$100 difference, 6% yield. |
| C increase | Quarterly $1.10: $440 income, 8.8% yield, comparable +10%. |
| D reinstatement | Newly supported $0.60 quarterly: $240 income, 4.8% yield. |
| E cadence | Monthly $0.10 and quarterly $0.30 both annualize to $1.20. |
| F special | $1 regular quarterly plus $5 special retains $4 recurring annual DPS. |
| G pending | Old payable declaration survives suspension as a separate pending item, not received income. |
| H paid after suspension | Explicit later receipt remains historical; current program stays suspended. |
| I override | Explicit $5 annual DPS keeps $500 selected income and a suspension discrepancy. |
| J expired suspension | Explicit stale/current uncertainty, zero safeguard, no inferred reinstatement or automatic calls. |
| K partial sale | 75 remaining shares at $3 annual DPS produce $225 without AI. |
| L sale/reversal | Closed position excluded; actual reversal restores shares with current suspension and zero recurring income. |
| M two securities | $10,000 total value, $300 income, 3% yield; remaining earner supplies 100%, suspended security 0%. |

## Benchmarks and validation (25–30)

[Benchmark JSON](AI_PHASE5B3_BENCHMARK.json) includes the eleven-security reference, 5,000 paid-history components, conflicting events, multiple suspensions/reinstatements, cached/expired evidence, 110 positions and injected financial failures. Timings separate event resolution, independent event validation and overall calculation (which already includes validation). Tokens are estimated. Original/effective contexts use the same current builder; archived Phase 5B.2 timings are linked as a reference, not an identical-run control. All external retrieval and paid AI counts are zero; one mocked consolidated request per measured assessment. All nine injected financial failures remain visible. Peak memory was unavailable and is null. Full payment histories do not scale into AI prompts.

Benchmarking exposed a pre-existing validator tie defect after suspension: equally high remaining income contributors could fail because only one ticker was accepted. Validation now independently accepts the complete maximum-income set; a new test proves a lower-income ticker still fails. No scoring or concentration formula changed. Historical payment validation uses evidence-ID indexing to avoid quadratic scans.

Recorded final timings: the eleven-security case resolved events in 0.000190 seconds, independently checked event decisions in 0.014538 seconds and calculated the full snapshot in 0.637356 seconds. Its effective AI context was approximately 7,549 input tokens. The 5,000-component history case used 7,816 input tokens, with 0.213948-second event resolution, 0.820685-second independent event validation and 4.702643-second full calculation. The 110-position case took 0.772005 seconds and approximately 12,779 input tokens. Output estimates were 234 tokens for the mocked template, not a real model completion. Archived Phase 5B.2 eleven-security preparation was 0.848939 seconds; different event content and workload mean this is context, not proof of a speed improvement.

New regressions cover ordering, duplicates, conflicts, future/missing dates, linked cancellation/correction, expired statuses, share class/currency/splits, user overrides, variable funds/REITs, chronology cutoffs, independent rejection, all-zero income, publication, local edits, saved reports and failure recovery. The final new-test inventory contains 63 tests (54 event/calculation cases and nine workflow cases). The final focused run passed 162 tests in 47.149 seconds, including the then-current 61 new tests plus prior distribution/history regressions. The preceding complete run passed 1,386 tests in 337.216 seconds before the last one-time classification test was added. Two further conflict-preserves-suspension regressions bring the final inventory to 63; all 63 passed in 48.480 seconds, and the added conflicting-cadence subcase also passed. The final complete isolated suite passed **1,389 tests in 335.237 seconds**, with zero failures, errors or skips. This includes all 63 new cases, every previous research phase, AI/financial/Health/transaction tests and Windows startup/lifecycle checks. A final three-case audit/status check also passed after retaining the inactive latest verified declaration as a separate audit value.

Real isolated NiceGUI/Playwright validation executed startup, the single global manual control, suspension/reduction/increase/reinstatement/special/paid/pending cases, override conflicts, income/yield/allocation propagation, all three tabs, source explanations, partial/full sales and actual reversals, JSON/Markdown downloads, provider failure, expiry, disable/reenable, observer session, desktop and 390px mobile layout. Restart restored stale-suspension uncertainty with zero income and zero AI calls. JavaScript page-error lists were empty. Original inputs and captured event selections were checked in exports and saved-report tests. Historical date travel was validated in isolated regression tests; no historical-date picker was added or tested in the browser. Initial harness assertions were corrected where they assumed percentages instead of the existing fractional income-share storage or passed an unsupported view argument; no existing tests were weakened.

The screenshots deliberately capture the mocked provider-failure case: the AI error banner and outdated interpretation coexist with verified current financial calculations. Synthetic server logs also contain existing missing-HD-history-context and Windows closed-connection diagnostics; fixture financial assertions and page-error checks were not disabled. These runs do not establish real provider or live issuer adapter availability.

Final static validation passed: all 223 tracked/new Python files compiled, all three PowerShell scripts parsed, documentation/benchmark consistency checks passed, and `git diff --check` was clear. Git status contains the 32 review files listed below. No tracked private database or `.env` was added; private/browser exclusions were verified. The synthetic UI listener was stopped. No outstanding defect was observed in the validated isolated paths; the live-source and methodology limitations below remain material.

## Security, files and readiness (31–36)

Synthetic roots under OS temporary storage own all test databases, evidence and backups. The full regression runner redirects production paths and blocks live HTTP. Browser routing restricts page traffic to the loopback fixture. Credentials, private configuration, statements and production records were not read into reports, prompts or benchmark artifacts. Git exclusions cover private `.env`, databases and browser artifacts. Source documents cannot alter formulas or instructions; event fields are controlled source data, never AI-authenticated claims.

Developer comments explain the original defect, chronology and state transitions, cancellation and receipt rules, frequency/split conventions, override and expiry safeguards, independent validation, current-share recalculation and historical report preservation. Prior Phase 5B.2 comments were reviewed and extended where behavior required clarification. README, app README, changelog, source precedence, research policy/setup/coverage link the current policy under the existing version.

Remaining limitations: live adapters are not newly certified to extract every event type; the new linked metadata contract is validated with reviewed synthetic JSON evidence. Typed compatible Yahoo dates/conventions remain necessary for ordinary replacement unless a confirmed program transition directly supersedes the old estimate. Unsupported corporate actions, unclear payment linkage and incomplete history remain unresolved. Historical public payment evidence does not reconstruct past personal ownership. Existing zero-yield Data Quality treatment remains a disclosed limitation. Source-policy revocation means unsupported evidence/original-source fallback, not proof of financial reinstatement. Broad production activation is not ready without separate source review and controlled live evaluation. No Phase 5C work is included.

Operational answers: an old declaration cannot override an applicable verified newer suspension; paid history cannot trigger reinstatement; payable pending records remain separate; compatible reductions calculate correctly; recurring/trailing/paid income are distinct; user overrides are protected; expired suspension verification cannot silently restore income while the reviewed event remains authenticated; all three approved tabs and exports share current validated values. Controlled isolated live-source evaluation is supported after review, but production activation remains disabled and unapproved.

## Review inventory

- `.gitignore`
- `CHANGELOG.md`
- `README.md`
- `distribution_history.py`
- `dividend_event_resolution.py`
- `dividend_event_validation.py`
- `docs/AI_DIVIDEND_EVENT_POLICY.md`
- `docs/AI_FINANCIAL_SOURCE_PRECEDENCE.md`
- `docs/AI_PHASE5B3_BENCHMARK.json`
- `docs/AI_PHASE5B3_COMPLETION.md`
- `docs/AI_RESEARCH_COVERAGE.md`
- `docs/AI_RESEARCH_POLICY.md`
- `docs/AI_RESEARCH_SETUP.md`
- `financial_source_resolution.py`
- `nicegui_app/README.md`
- `nicegui_app/main.py`
- `nicegui_app/services/integrated_ai.py`
- `portfolio_ai.py`
- `portfolio_ai_response.py`
- `portfolio_insights_evidence.py`
- `portfolio_insights_validation.py`
- `research_calculation_validation.py`
- `research_calculations.py`
- `research_event_schema.py`
- `research_evidence.py`
- `research_policy.py`
- `research_validation.py`
- `tests/benchmark_phase5b3.py`
- `tests/browser_phase5b3.py`
- `tests/manual_closed_positions.py`
- `tests/test_phase5b3_events.py`
- `tests/test_phase5b3_workflow.py`
