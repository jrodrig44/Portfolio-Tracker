# v2.3.0 Phase 3A — Insights evidence and interpretation corrections

Version remains **2.3.0 under development**. Changes are available for independent review; no commit or push was performed. All financial fixtures and quoted assertions in this report are synthetic. No live research, live AI credit consumption, production database migration or production data edit occurred.

## 1. Original defect reproduction

The reviewed baseline was `dd271963460747b9cc320071365445f0ca825841`. Before changing production code, `tests/test_phase3a_interpretations.py` was added and executed against that baseline. Its four initial tests produced **22 failing subcases**, including both reported plain-text bypasses and the missing useful structured interpretation. The fabricated claims included:

- “Data is incomplete. HD has cut its dividend.”
- “Data is incomplete. The fund contains HD.”
- The five additional fabricated dividend/ownership/guarantee/history examples in the request.

The regression also exercises reversed sentence order, uppercase, alternate punctuation and digit-free assertions using known tickers. These are attack fixtures, not information about those securities. Baseline output is in ignored `.phase3a-before.log`.

## 2. Root causes

The old narrative gate searched the **whole text** for an uncertainty keyword, then used an incomplete financial-word blacklist. A valid uncertainty sentence therefore authorized an unrelated assertion elsewhere. No evidence relationship was required for that assertion. Capitalized ticker checks did not protect statements about tickers already in the portfolio or lowercase/digit-free assertions.

Separately, exact numeric findings discarded the supplied interpretation and replaced it with `metric.replace('_', ' ').capitalize()`. This avoided trusting the prose but reduced AI selection to repetitive labels. Finally, saved schema-1.2 Insights text was displayed without passing the corrected boundary again, and report exports could repeat it.

## 3. Files added and modified

Added:

- `portfolio_insights_interpretations.py`: controlled relationship catalog, candidate construction, relationship checks and local rendering.
- `tests/test_phase3a_interpretations.py`: 38 new regression test methods.
- `tests/benchmark_phase3a.py`: actual complete-request comparison with the Phase 3 Git baseline.
- `tests/browser_phase3a_interpretations.py`: desktop/mobile manual execution, safe legacy handling, exports, failure, sale/reversal, session and restart checks.
- `tests/browser_phase3a_faults.py`: discrepancy/coverage/grid-edit checks with explicit save-completion synchronization.
- `docs/AI_PHASE3A_BENCHMARK.json` and this report.

Modified: `portfolio_insights_evidence.py`, `portfolio_validation.py`, `portfolio_ai.py`, `portfolio_ai_response.py`, `nicegui_app/services/ai_snapshot.py`, `nicegui_app/services/insights_intelligence.py`, `nicegui_app/analysis_intelligence_ui.py`, `tests/manual_closed_positions.py`, `.gitignore`, `README.md`, `nicegui_app/README.md`, `CHANGELOG.md`, and a historical clarification in `docs/AI_PHASE3_COMPLETION.md`. Existing regression tests were not weakened or rewritten.

## 4. Structured interpretation architecture

The existing single manual request remains the execution boundary. The independent validator now exposes detached beneficial source positions alongside its existing findings and coverage, without changing accounting. A local builder constructs only relationships whose arithmetic and required coverage are established. Each section's grouped captured evidence contains its supported subjects, financial facts, valid limitation IDs and snapshot identity.

Schema **1.3** accepts `interpretation_type`, `evidence_ids`, `metrics`, `subject`, `severity`, `limitations`, `section` and `finding_id`. The AI chooses supported findings and their order. It does not supply calculations, numerical overrides, unconstrained observations or financial wording. Exact section/ID matching is necessary but insufficient: the requested relationship and subject must exist, required metrics must match, and local relation checks must pass. The resulting explanation is deterministic and source-specific.

Verified legacy numeric facts remain a separate `verified_fact` kind. They cannot authorize the old accompanying prose or become a dividend/ownership interpretation. An internal local-boundary marker is required by report rendering; provider JSON cannot supply it because the strict top-level schema rejects extra fields. Saved results are revalidated before that marker is used.

## 5. Supported interpretation catalog

All types have a fixed section, exact required metric set and permitted severity. All are neutral `observation` except `unclassified_exposure`, whose severity is `limitation`. The model cannot assign warning/critical severity to these types. Current deterministic financial failures retain their independent statuses and visibility.

| Type | Evidence relationship / coverage requirement | Explanation |
| --- | --- | --- |
| `largest_holding_concentration` | Complete beneficial value and matching verified largest holding/weight | Holding share and proportional effect of price movement |
| `top_holdings_concentration` | Complete beneficial values; top-three value sum / total value | Dependence on the largest holdings |
| `asset_allocation_concentration` | Reconciled complete Insights category union | Largest asset category's value share |
| `economic_exposure_concentration` | Reconciled economic category union | Largest economic exposure share |
| `direct_sector_concentration` | Complete supported direct classification and reconciled sector category | Largest direct sector share; not company overlap |
| `diversification_observation` | More than one known asset category; no unassigned asset category | Classification breadth, with an explicit security-diversification limitation |
| `allocation_economic_difference` | Supported asset and economic categories | Different classification dimensions and their shares |
| `unclassified_exposure` | Independently valued unassigned asset exposure > 0 | Quantified classification limitation |
| `income_concentration` | Complete income inputs and verified largest income contributor/weight | Dependence on the largest estimated income source |
| `top_income_contributors` | Complete income inputs; top-three income sum / estimated annual income | Dependence on the largest contributors |
| `income_more_concentrated` | Top-three income share exceeds top-three value share beyond existing 0.01pp precision | Neutral comparison of income versus value concentration |
| `income_vs_value` | Same holding's income share exceeds its value share beyond 0.01pp precision | Disproportionate income sensitivity, without predicting a reduction |
| `weighted_yield` | Verified annual income / beneficial securities value | Current estimated yield, not promised return |
| `high_yield_exposure` | Complete inputs; estimated yield > 10%, reusing the existing income-quality engine cutoff | Yield/value exposure and sustainability limitation |
| `dividend_paying_dependence` | Complete current distributions; positive income | Number of positions supplying estimated income |
| `zero_income_holdings` | Explicit complete distribution evidence, including all-zero portfolios | Confirmed current zero-income positions, distinct from missing inputs |
| `yield_dispersion` | At least two positive estimated yields and verified spread | Range of current income per dollar; no equal-risk claim |
| `fund_information` | Correct fund-count, eligible-value and portfolio-value denominators | Information availability, distinguished from resolved underlying exposure |
| `fund_weight_coverage` | Verified current underlying weight coverage and residual | Resolved percentage and unresolved dollars; no redistribution |
| `direct_vs_combined` | Complete current direct/fund sector evidence with positive indirect exposure | Sector share before/after underlying exposure, never company ownership |

No new Health score, materiality score, ranking rule or investment recommendation was added. The 0.01pp comparison allowance is existing percentage precision, not a new concentration threshold. Non-threshold observations remain neutral numerical comparisons. Actual historical distribution variability is not inferred from a ticker, current annual income or yield; no verified distribution-history feed was introduced.

## 6. Evidence validation methodology

Captured positions come from independent beneficial Decimal arithmetic, including applicable reconciled HD exposure. They do not come from model calculations or a second call to the display engine. Market-value and estimated-income denominators must be complete. Missing inputs remain unknown; explicit zero supports zero-income statements but not a positive-income concentration ratio.

Candidate construction checks the applicable PASS findings and complete category unions. A missing/duplicate/unsupported output category cannot supply an authoritative category comparison. Direct-sector concentration additionally requires complete direct coverage. Direct/combined comparison requires complete direct and underlying coverage. Existing fraction/percent normalization, source provenance, timestamp TTL, residual handling and double-counting protections remain in place.

The response boundary checks snapshot and section association, exact metric sets, supported subject, permitted severity, limitation IDs and duplicate identities/relationships. Relationship checks recheck direction, finite values, counts and percentage bounds even for saved candidates. Fund interpretations with expired captured fund receipt timestamps are withheld rather than presented as current. Saved observations use their original captured numbers; current math and AI freshness remain separate.

## 7. Unsupported claim handling and limitations

There is no uncertainty-keyword authorization and no claim of unrestricted semantic validation. Free Insights prose is withheld. A narrow compatibility alias for the exact historical sentence “Classification evidence remains limited.” is accepted only when incomplete fund coverage is actually established; prefixes/suffixes or extra assertions do not match it.

`missing_dividend_history`, `incomplete_fund_coverage`, `unresolved_sector_exposure`, `missing_security_level_holdings`, `stale_fund_metadata`, `missing_dividend_inputs` and `insufficient_historical_evidence` map to approved local wording and actual evidence conditions. Unsupported limitation IDs, false missing-data claims, or appended financial assertions are rejected. Current captured inputs contain no authenticated distribution history; price history is not dividend history.

Dividend cuts/increases, guarantees, safety, future growth, payout ratios/frequency, earnings coverage, sustainability, company ownership, security overlap and future performance are not supported interpretation types. Sector weights cannot establish those facts. Generic `research_findings`/`discrepancies` tagged to Insights are also withheld, preventing an alternate legacy array from bypassing the contract. Untagged Analysis prose retains its existing unverified-commentary contract; this phase does not claim semantic verification of arbitrary Analysis narrative.

Each invalid optional finding is isolated. Valid siblings and Analysis survive. Entire malformed provider JSON still follows the existing failed-request preservation path. Duplicate or contradictory relationships cannot introduce reversed numbers or unapproved conclusions.

## 8. Meaningful interpretation examples

Synthetic regression fixtures establish these actual source-derived examples:

- HD at 50.00% of synthetic portfolio value: “Its price changes therefore affect the portfolio in proportion to this exposure.”
- JEPI at 25.00% of synthetic portfolio value and 83.33% of estimated annual income: “A distribution reduction could therefore affect income disproportionately; no reduction is predicted.”
- Technology at 50.00% direct and 100.00% including fully verified fund sectors: the comparison explicitly describes indirect **sector** exposure and disclaims company ownership/security overlap.

These figures are not hardcoded in product logic. The AI selects a type/subject/order; local financial evidence supplies numbers, tickers, factual clauses and implications. Unsupported additional wording is rejected. Legacy flat numeric facts remain labeled as captured facts rather than promoted into these interpretations.

## 9. Legacy record compatibility

Schemas 1.0, 1.1 and 1.2, Analysis-only records, saved Phase 3 facts, history and immutable snapshots remain readable. Read-time revalidation builds a detached safe view using the **saved** evidence and snapshot identity, not today's replacement inputs. Older unrestricted Insights prose is withheld; exact legacy numeric facts are checked independently. Missing older evidence causes a limitation, not an automatic request.

Neither original snapshot rows nor historical rows are rewritten/deleted to sanitize presentation. Tests verify the fabricated legacy assertion is absent from loaded/JSON/Markdown views while its original history bytes remain unchanged. Legacy tagged Markdown Insights blocks are withheld when there is insufficient structured evidence to regenerate them. The saved snapshot identity and fingerprint are not reassigned to a newer portfolio.

## 10. UI behavior

The same three Insights expansions use the existing read-only presenter and styling. It shows readable observations and implications, supporting figures, local coverage/limitations, math status and AI freshness. Internal references for new interpretations and verified legacy facts are behind an expandable evidence control. No new AI button, background execution, source fetch or refresh schedule was added. Missing/outdated AI does not change independent calculation verification.

## 11. Export compatibility

`AIAnalysisSnapshotService.load`, dataclass `to_dict`, successful-state Markdown downloads and direct report rendering now apply the corrected boundary or withhold unvalidated legacy Insights. Existing valid Analysis and local discrepancies remain. Normal portfolio Markdown/JSON exports retain their existing deterministic behavior and were downloaded successfully in the browser. Snapshot JSON sanitation is also tested directly. Historical raw storage remains available for audit, not silently rewritten.

## 12. Phase 3 versus Phase 3A benchmarks

`python -m tests.benchmark_phase3a` loads the actual AI/response/evidence/validator code from `dd27196` for the baseline, then compares identical captured synthetic portfolios and equivalent failures. No live provider is used. The clean baseline reproduces the requested **16,379 characters / 4,095 estimated tokens**. Tokens use `ceil(chars/4)`, not provider accounting. Each mock output selects at most one supported finding per section; response measurements are fixture estimates, not forecasts of live model verbosity.

| Scenario | Holdings | Phase 3 chars / tokens | Phase 3A chars / tokens | Change | Failures retained (both versions) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 11 | 16,379 / 4,095 | 19,108 / 4,777 | +2,729 / 16.66% | 0/0 |
| Failure-heavy | 11 | 18,626 / 4,657 | 20,284 / 5,071 | +1,658 / 8.90% | 13/13 |
| Large | 110 | 40,261 / 10,066 | 41,920 / 10,480 | +1,659 / 4.12% | 112/112 |

| Scenario | Phase 3 mock response chars / tokens | Phase 3A mock response chars / tokens |
| --- | ---: | ---: |
| Clean | 1,548 / 387 | 1,801 / 451 |
| Failure-heavy | 1,551 / 388 | 1,173 / 294 |
| Large | 1,553 / 389 | 1,173 / 294 |

Each scenario/version makes **one mocked request**, zero live requests, retains nine grouped evidence limitations and zero actionable warnings. Failure-heavy responses are shorter because failed applicable math gates withhold affected candidates. Full data is in [AI_PHASE3A_BENCHMARK.json](AI_PHASE3A_BENCHMARK.json).

The increase supplies the controlled metric/type contract, snapshot association, true limitation IDs and compact supported relationships. Human-readable rendering templates are not sent. Existing holdings and source metadata are not separately copied into a second AI request. Shared section records avoid per-finding provenance duplication. Failure-heavy/large overhead remains approximately constant; no failure was removed to meet the budget. No actual credit saving is claimed.

## 13. Financial failure retention

The full independent report and existing compact FAIL/WARNING retention remain. Benchmarks retain every confirmed failure. Browser fault injection showed incorrect sector amounts/percentages and a missing Energy record with unaccounted dollars in Insights while partial fund evidence stayed separately labeled. Model rejection cannot hide or override these local discrepancies.

## 14. New regression tests

There are **38 new methods**, with additional parameterized subcases. Coverage includes every reported fabricated example, mixed casing/order/punctuation, unsupported types without digits, valid/unknown subjects, evidence/snapshot/section mismatch, reversed relationships, finite/range/count checks, false limitations, required coverage, unsupported classifications, stale metadata, duplicates, priorities, useful wording and numbers, legacy facts/prose, read-only history preservation, inline views and Markdown/JSON exports.

Existing Phase 3, Phase 2A and prior AI integration tests were retained. Existing sale/closure/reopen/reversal, provider failure/timeout/admission, refresh and accounting regressions remain part of full discovery. The focused Phase 3A plus Phase 3 run passed **68 tests**. Browser scripts are additional checks, not included in unittest counts.

## 15. Complete regression results

The baseline was 841 passing tests. Intermediate full runs passed **875/875** and **877/877** while the last direct-export/classification tests were being added. Final 879-test results are recorded after collection below. The isolated runner redirects production-default SQLite paths to temporary fixtures, blocks live HTTP and disables project dotenv loading. The initial new storage test had a Windows file-handle cleanup error; explicitly closing its synthetic SQLite inspection connection corrected the test without changing production behavior.

Final full suite: **879 tests passed in 203.731 seconds**, with **zero failures, zero errors and zero skips** (841 baseline + 38 new tests). No existing regression was weakened.

## 16. Browser validation

Actual headless Chromium against marked temporary NiceGUI fixtures completed: adjacent single global button, one request updating Analysis and all three Insights sections, meaningful source-backed explanations, fabricated type/prose rejection with valid findings retained, functional existing Analysis, safe legacy UI and AI Markdown download, functional portfolio Markdown/JSON downloads, no AI on Refresh Data, partial sale, reversal, provider-failure preservation, light/dark themes, desktop and 390px mobile with no horizontal page overflow and a 44px toolbar control.

The separate fault fixture checks visible financial discrepancies, missing categories, 80% resolved fund coverage versus 100% fund information/50% portfolio information, a real Holdings grid edit/Save to a $2,100 denominator, current math, and Health navigation. Test synchronization was tightened to await completed saves before navigation. An initially failed run left modified synthetic shares; the final rerun uses a fresh fixture. An initial first-session click raced a client navigation; explicitly selecting the intended tab before clicking resolved the test race. No production navigation/accounting behavior was changed to mask these test issues.

Artifacts are ignored under `validation/phase3a-browser/`. Main workflow and restart page/console errors were zero; the final financial-fault fixture also completed with zero page errors. Full sale and reopening were not newly executed interactively; existing automated lifecycle/input regressions cover them. Historical browser assertions expecting the old free-prose synthetic prefixes were replaced by the new Phase 3A workflow, not claimed as independently rerun. Live provider and live research checks were deliberately not performed. These unexecuted browser cases are not marked passed.

## 17. Restart and cross-session results

A second independent browser session received the supported saved interpretation through the existing read-only refresh mechanism, without another provider request. After stopping and starting a fresh process with the same marked synthetic root, saved explanations and Outdated association restored with current independent verification and a zero reset request counter. Reversal restored quantities while transaction evidence appropriately kept the prior result outdated. No automatic regeneration occurred.

## 18. Comments, docs and validation checks

New/modified code explains the original vulnerability, why generic references are insufficient, required evidence relationships, missing versus zero inputs, denominator/coverage gates, permitted severity, deterministic local wording, legacy isolation, read-only exports and compact prompting. Phase 3 comments were reviewed; read-time versus historical storage and saved-fund TTL handling now have explicit notes. README files and the existing 2.3.0 changelog entry document the correction; the original Phase 3 report has a historical supersession note.

Final checks include Python compilation, root PowerShell syntax parsing, documentation consistency, `git diff --check`, Git status and recursive database/browser-artifact privacy exclusions. No private SQLite database is staged or tracked by these changes. Source/reference details remain in expandable technical views. No commit or push is part of this phase.

## 19. Remaining limitations and defects

No unrestricted semantic validation is claimed. Only supported controlled relationships/limitations are accepted as Insights interpretation. Untagged Analysis commentary retains its prior contract and is not newly authenticated research. Historical raw records remain unchanged, although display/export views are sanitized. Current income is estimated; actual historical changes, distribution safety/frequency/coverage, company-level fund holdings/overlap and future returns need additional authenticated source evidence. No such retrieval capability was enabled.

Conservative gates can withhold an otherwise plausible finding when applicable math, source classification, snapshot binding or coverage is insufficient. Old flat facts may remain readable without enough evidence for a richer new interpretation. The **Health strongest/weakest ranking tie defect remains unchanged for Phase 4**, as requested. No new Health scoring/ranking, accounting, Yahoo replacement, Snowball or automatic AI execution was introduced.

## 20. Phase 4 readiness

The reusable rule model, snapshot-bound evidence, explicit relationships/limitations, local renderer and read-time export boundary provide a safer foundation for a separately scoped Health phase. Phase 4 must define its own approved rules and tests and address the deferred ranking tie defect. A future live-research feature would also require authenticated retrieval, time/coverage semantics and security-level provenance. This phase implements neither Health nor live research.
