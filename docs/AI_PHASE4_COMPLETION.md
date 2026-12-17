# v2.3.0 Phase 4 — Portfolio Health AI integration

Status: **2.3.0 under development**. Reviewed baseline: `e0ee722` (Phase 3A), with the Phase 1, 1A, 2, 2A, 3 and 3A completion reports and architecture notes inspected. Changes remain uncommitted for independent review. No production financial records, accounting, Yahoo schedules, Snowball, providers or excluded Analysis calculations were changed. Phase 5 and live research are not implemented. All examples, benchmarks, databases and browser transactions used synthetic fixtures.

## 1. Implementation and approved corrections

One existing global manual request now supports the five Analysis sections, three Insights sections and twelve Health sections. `portfolio_health_validation.py` independently reconstructs Health from captured inputs. `portfolio_health_evidence.py` mints one shared evidence record and validates a controlled interpretation catalog. `nicegui_app/services/health_intelligence.py` provides read-only presentation using the existing section presenter. No per-tab trigger, fan-out, background AI, automatic retry or live AI request was added.

**Phase 3A warning root cause:** `clean_insights` assigned “Empty optional Insights content; no interpretation supplied.” while processing the optional limitation list, before processing valid interpretation rows. Completeness is now evaluated after all findings. Accepted interpretations with no limitations carry no missing-content warning. Genuine absence, unsupported commentary and rejected findings remain distinct. Saved false absence warnings are recomputed; legitimate historical rejection errors remain. Legacy fact and evidence protections are unchanged. Six dedicated regressions cover empty/applicable limitations, absence, invalid and mixed findings, and legacy read-time correction.

**Ranking root cause:** production sorted the component dictionary in its insertion order; canonical snapshot JSON sorted dictionary keys alphabetically. The original independent validator sorted that alphabetized dictionary, reporting a discrepancy when equivalent scores appeared in a different order. The Phase 2A two-stock fixture reproduces the tie: Total Return Potential and Data Quality both score 70, and canonical Total Return precedes Data Quality. The correction changes ranking policy only, never scores or weights.

`health_ranking.rank_components` explicitly uses Diversification, Concentration, Income Stability, Dividend Growth Potential, Total Return Potential, Risk, Data Quality as its tie order. Scores rank at two decimals; strongest descends, weakest ascends. At a tied weakest cutoff an equivalent component outside strongest is preferred when available. Each ranking contains unique components. Missing, nonfinite and out-of-range values are unavailable. All-equal eligible scores produce no relative labels. Independent ranking arithmetic is separately implemented and accepts equivalent tied orders while enforcing direction, eligibility, uniqueness, cutoff scores and avoidable overlap. Existing one-decimal ranking display remains unchanged.

Read-time review also found that multiple accepted limitation IDs had been persisted as joined local phrases. Exact phrase segmentation now preserves those valid combinations for Insights and Health without admitting any unmatched prose, duplicate IDs or false source conditions. Dedicated persistence regressions cover both boundaries.

## 2. Existing Health scoring reference

### Production source functions and data path

- `portfolio_health.build_portfolio_health`: runs shared Analysis, applies `beneficial_metrics_frame`, constructs the three data-quality ratios and invokes the Health engine. It also supplies the disclaimer, explanations, weight metadata and one-decimal ranking records.
- `beneficial_exposure.beneficial_metrics_frame`: existing current beneficial HD reconciliation, including eligible externally held Equate shares once; closed custody rows are filtered after reconciliation. No historical sold/transferred/DRIP shares are added.
- `health_engine.compute_portfolio_health`: seven components, weighted overall score, largest holding/income contributor, ranking, alerts and static disclosures.
- `health_policy.ALERT_THRESHOLDS`: unchanged existing alert thresholds, shared as captured policy inputs so new AI explanations do not hardcode an employer ticker, holding percentage or concentration threshold. Employer identity reuses the existing contribution-classification policy.
- `income_quality_engine.compute_income_quality`: distribution stability, per-holding yield/payout heuristics, income quality and additional alerts/notes.
- `portfolio_export.build_export_payload`: the shared NiceGUI/AI/export calculation path. It explicitly marks applicable HD rows as employer/ESPP and passes **empty monthly-weight and asset-type-override maps** to the Health wrapper. Cached fund weights remain supplied through the existing enrichment mechanism.
- `nicegui_app/services/integrated_ai.prepare_snapshot`: immutable allowlisted capture, including quote-yield and optional trend/volatility/employer input flags used by scoring. No additional holdings copies or private notes are transmitted.

Let `w` be a holding's fraction of total beneficial securities market value, `L` the largest holding's percentage weight, `R` REIT weight as a fraction, and `V` mean population variance of eligible 12-month weight arrays. All components clamp to **0–100**; component outputs round to **two decimals before weighting**. Overall and income-quality aggregate outputs round as described below. Python's existing `round` behavior is preserved, including its floating-point representation at boundaries. There is no extra overall penalty, renormalization or equal average.

| Component | Actual existing formula | Overall weight |
| --- | --- | ---: |
| Diversification | `min(100, active beneficial row count / 15 * 100)` | 15% |
| Concentration | `clamp(100 - 1.2 * L)` | 20% |
| Income Stability | `clamp(0.50 * B + 0.30 * D + 0.20 * Q)`, where `B = clamp(100 - 40*R - 50*O - 100*V)` and `O` is Health option-list weight | 15% |
| Dividend Growth Potential | `clamp(50 + 40*G - 30*LG)` | 10% |
| Total Return Potential | `clamp(50 + 40*T + 20*BE - 30*HY)` | 10% |
| Risk | `clamp(100 - L - 30*R + 20*BF)`; **higher means fewer modeled risk penalties** | 20% |
| Data Quality | `clamp(100 - 50*S - 30*M - 20*U)` | 10% |

Definitions and established lists:

- `O`: JEPI, QYLD, RYLD, XYLD. Income-quality option weight `Oq` additionally includes JEPQ. This pre-existing list difference is preserved and disclosed rather than silently harmonized.
- `G`: SCHD, HD, NVDA; `LG`: SDIV, GOOD. These are ticker heuristics, without a historical growth-rate calculation.
- `T`: direct sector exactly TECHNOLOGY or INFORMATION TECHNOLOGY after uppercase normalization.
- `BE`: VTI, VOO, SPY, IVV, SCHD. `HY`: SDIV, JEPI, QYLD, RYLD, XYLD.
- `BF`: asset type exactly BOND FUND after normalization. `R`: asset type exactly REIT for aggregate penalties. No verified beta, drawdown, correlation or volatility enters the Risk component.
- `S`: count fraction with a blank sector string. A nonblank placeholder is not penalized by this formula.
- `M`: count fraction with supplied quote yield missing/nonpositive after numeric coercion. This is **not necessarily** the fraction with missing dividend evidence. Explicit zero yields also incur this existing penalty.
- `U`: unresolved eligible fund market value / eligible fund value, or zero with no eligible fund value. Shared canonical asset classification defines fund eligibility. Positive supplied weights above 1 are interpreted as percentages, other positive weights as fractions; positive totals above 1 scale to unity. Unallocated weight remains unresolved. This production normalization is audited independently; it is distinct from the stricter source/TTL/unit coverage rules for authenticated fund interpretations.

### Income-quality subformula audit

`D = clamp(100 - 100*V - 50*Oq - 30*R)`, rounded to one decimal when returned. The Health formula consumes that rounded output. For each nonblank ticker, yield-sustainability starts at 100 and subtracts 30 for quote yield **>10%**, another 15 for **>7%**, 20 for a negative dividend-trend flag and 15 for supplied volatility **>5**. Both yield thresholds apply above 10. The per-holding score clamps to 0–100. The underlying volatility unit/source is not authenticated by this heuristic.

Payout score starts at 100 and subtracts 40 for classified option-income, 20 for classified REIT, 20 for negative trend, and 30 for yield **>10%**, then clamps. Classification precedence: missing identity/entirely absent classification → Unknown; option ticker list; REIT asset label; bond label; traditional dividend list SCHD/VOO/VTI/SPY/IVV; yield >10 → Variable; Stock/ETF → Traditional; otherwise Unknown. Optional type-map overrides precede asset labels. The current Health export path supplies no such override.

Negative-trend precedence is explicit `dividend_trend_negative` truth value, then negative numeric `dividend_trend_pct`, then text containing down/declin/negative/cut. Missing flags do not imply verified nonnegative dividend history. Per-holding sustainability/payout averages are **equal weighted by nonblank ticker row**, not market weighted. `Q = round(0.40*unrounded_D + 0.40*mean_sustainability + 0.20*mean_payout, 1)`. Returned sustainability/payout aggregates round to one decimal; displayed holding details round to two. A supplied valid 12-month array can override the displayed per-holding stability with `clamp(100 - 100*population_variance)`; it does not change the portfolio formula's weighting policy.

The source-column precedence itself matters: a present explicit negative-trend column takes precedence even when its value is missing. The existing engine uses Python truthiness (`None` is false, floating NaN is true); a present nonfinite numeric-trend column defaults to zero instead of falling through to text. Captured flags preserve that existing behavior, with None/NaN/false regression subcases. This is a separately disclosed heuristic limitation, not verified negative historical evidence and not a scoring-methodology change.

`V` averages population variances of supplied lists of length 12 with positive numeric sum; invalid elements coerce to zero and ineligible arrays are ignored. With none, `V=0`. **The current NiceGUI/AI/export Health path supplies no monthly arrays**, so the independent reconstruction verifies that zero default, rather than claiming measured distribution stability or a historical dividend assessment. Optional nonempty maps passed directly to the standalone wrapper/engine are documented here but are outside the captured consolidated export path and are not claimed as independently exercised by this phase.

### Overall calculation, precision and missing data

`overall = round(sum(rounded_component * weight_pct / 100), 1)`. Weights total 100. Missing components are not removed and their weights are not redistributed. The production dictionary always has all seven components; the independent validator detects missing, unexpected, canonical/legacy duplicate aliases, out-of-range and nonfinite values, wrong weights and wrong weight totals. `total_return` is an existing metadata alias for `total_return_potential`.

An empty active beneficial portfolio produces seven zeros, overall zero, empty rankings/alerts, N/A leaders and only the four base disclosures. Source row quantity/price/dividend/HD reconciliation uncertainty remains distinct from engine display defaults. Missing active eligibility or missing valuation prevents a full independent overall pass; a missing quote-yield input prevents verification of affected yield-based components. Exact captured finite scoring fields can be mathematically audited without proving their external source accuracy. Display values are never promoted into verified historical evidence.

Health component/overall checks compare the independently rounded values with a 0.000001 numerical allowance, so a wrong displayed hundredth/tenth is detected. Existing currency/percentage/quantity checks and Health display precision are unchanged. Ranking table scores retain one decimal. No financial assumptions, threshold, weight, penalty or bonus were redesigned.

## 3. Independent validation coverage

`portfolio_validation.validate_financials` passes independently reconciled Decimal beneficial position values/income and allowlisted source classifications to `validate_health`. That module does not import/call either production scoring engine. It reconstructs all seven formulas, nested income-quality aggregates, source quality ratios, overall score, weight metadata/totals, leader identity/weight, ranking eligibility/order/cutoffs/display scores, alerts, duplicate alerts, notes and disclaimer. Tests patch the production scorer to raise during validation and mutate each component independently.

Largest holding and largest income identities recognize valid tied leaders. Portfolio-wide HD and separate employer/ESPP disclosure use current evidence; accounting is unchanged. Zero-income and zero-valuation denominators follow established engine behavior and do not become invented financial ratios. Missing source quantities cannot become an allegedly verified empty portfolio. Missing score evidence leaves affected ranking checks unverified instead of inventing zero-score failures.

**Not independently established:** issuer/source truth; real historical growth or total returns; actual dividend safety/cuts; volatility-unit authenticity; beta, correlation and drawdown; security-level fund overlap; future results; complete basis when external HD basis is unavailable; historical purchase quantity reconciliation. These are disclosed limitations. The current Health formulas do not use cost basis, freshness, historical performance, income concentration, asset-category balance or verified fund sectors in every component merely because those data appear elsewhere in the tab. Source coverage and missing-input records are separate from calculation statuses. A low score can pass the audit; a high score can fail it; old/missing AI never changes current mathematical accuracy.

## 4. Alert and disclosure audit

| Existing item | Actual trigger and category |
| --- | --- |
| Concentration alert | Largest beneficial holding strictly >40% of value; ticker and displayed percentage to one decimal. Financial exposure warning. |
| Employer stock | Active true employer flag or applicable contribution/employer context; shared export explicitly marks HD. ESPP informational risk disclosure, without changing reconciliation. |
| High yield | Any active supplied quote yield strictly >10%. Financial heuristic warning, not a dividend-cut prediction. |
| Unresolved sector exposure | Unresolved eligible fund value / eligible fund value strictly >5%. Data-coverage warning. |
| Distribution stability | Mean eligible monthly population variance strictly >0.10. No nonempty arrays reach the current consolidated Health path, so this alert is normally inapplicable there. |
| Option-income ETF | Positive income-quality option-list value weight. Classification-based variable-distribution warning. |
| REIT distribution | Positive exact REIT asset value weight. Classification-based warning, without predicting a cut. |
| Base notes | Annualized estimates; Yahoo dividend-yield attribution; ESPP evaluated separately; look-through incomplete statement. Existing static disclosures retained even when complete fund evidence might make the last wording overbroad. |
| Additional income notes | High-yield ETF variability; option monthly variability; REIT income variability; Yahoo historical dividend-trend attribution. Existing source/estimate disclosures, not proof that authenticated history was supplied. |

Validation checks the expected/actual alert union, so missing required alerts, extra alerts, duplicates, incorrect ticker/percentage and closed-security alerts are detected. The original deterministic alerts always remain visible independently of model selection. AI Markdown also retains independently established alerts/disclosures, even when AI selects none. No confirmed alert is silently removed by AI prioritization.

## 5. Controlled interpretation catalog and safeguards

Each `HealthRule` defines section, exact metrics, neutral permitted severity and mandatory limitation IDs. Candidate construction requires relevant independent PASS findings and known source relationships. The response must use the exact section, snapshot, evidence ID, subject and metrics. Extra numerical overrides, arbitrary prose, wrong direction/thresholds, unsupported severity, duplicate IDs/relationships, false limitation IDs and non-candidate subjects are withheld individually. Model order is its prioritization decision. Financial numbers, ticker symbols, scores, thresholds, formula drivers and relationships are rendered locally.

| Type | Section / required verified relationship | Required limitation beyond general tracker disclaimer |
| --- | --- | --- |
| `overall_explanation` | overall; all components/weights and overall pass | none |
| `diversification_drivers` | diversification; verified breadth score and count | none |
| `concentration_drivers` | concentration; verified score and largest holding percentage | none |
| `income_stability_drivers` | income_stability; verified score and nested exposure/distribution/quality inputs | annualized income |
| `dividend_growth_potential_drivers` | dividend_growth_potential; verified score/list weights | missing dividend history |
| `total_return_potential_drivers` | total_return_potential; verified score/sector and list weights | absent measured/forecast total returns |
| `risk_drivers` | risk; verified score, correct higher-is-better direction and modeled exposures | no measured risk statistics |
| `data_quality_drivers` | data_quality; verified score and penalty fractions | zero/missing-yield default distinction |
| `relative_strength`, `relative_weakness` | matching ranking; verified member score and relative position | none; wording distinguishes relative and objective quality |
| `verified_alert` | alerts; exact independently supported alert and trigger | general tracker disclaimer; local text explains type-specific uncertainty |
| `concentration_measurement` | improvement_observations; positive largest weight and verified concentration score | acknowledges score clamp; no hypothetical gain/trade |
| `resolve_sector_data` | improvement_observations; positive blank-sector fraction and verified Data Quality | data default distinction |
| `resolve_fund_data` | improvement_observations; positive unresolved fund fraction and verified Data Quality | incomplete fund information |
| `obtain_dividend_history` | improvement_observations; verified growth heuristic score | obtaining history enables analysis but does not directly change this ticker-based score |
| `income_dependence` | income_stability; complete positive income/value denominators, subject income share > value share +0.01pp | annualized income; concentration alone does not enter this component formula |
| `component_relationship` | overall; verified nonempty strong/weak selections | no offsetting/canceling confirmed risks |

Limitation identifiers are `tracker_heuristics`, `annualized_income`, `no_dividend_history`, `no_return_history`, `no_measured_risk`, `fund_information`, `data_defaults`. Fund incompleteness is allowed when unresolved fund value exists or independent source coverage is incomplete, even if permissive production scoring normalized its weights to complete. Growth/return explanations explicitly identify ticker/classification assumptions. No dividend growth rate, dividend forecast, expected return, target price, ownership, overlap or trading action is an accepted type. Improvements distinguish financial measurements from information completeness, never promise uncomputed score changes, and explicitly account for clamping.

## 6. Schema, persistence, freshness, UI and exports

Response schema **1.4** adds `health_findings` and controlled limitation lists in `portfolio_health`, including improvement observations. Older schemas 1.0–1.3 remain readable. Malformed Health subsections/rows are isolated; accepted Analysis, Insights and other Health findings survive. Legacy generic Health findings cannot bypass this boundary. Existing Analysis contracts and excluded sections remain unchanged.

The existing atomic success/history store persists the validated response, original snapshot identity/fingerprints, local validation and source-owned registry. No storage schema migration is added. Failed requests leave prior success/history untouched. `revalidate_saved_health` returns a detached safe display/export view using original evidence; it never rewrites saved rows or silently recomputes older reports against current holdings. Known unsupported legacy Health prose is withheld.

Current mathematical checks, source coverage, saved assessment age and tracker score are separate. Full/material fingerprints retain the established current/market-movement/outdated/unknown distinction. Captured quote yield participates in the full fingerprint; its price-derived movement does not independently turn market movement into structural change. Other scoring flags are materially captured. Late responses retain original association and are labeled against current inputs. The existing process-wide admission prevents concurrent integrated runs from overwriting one another.

The Health view uses the same captured package as independent validation, including available cached fund weights. Current cards, component/ranking tables and confirmed alerts remain. Compact visible status/overall observations are supplemented by expandable component explanations, ranking context, alert/source disclosures, data completeness, improvements, formula/weight reference and numerical discrepancies. Stale observations are prefixed “Saved snapshot” and keep original numbers. The existing read-only refresh/invalidation mechanisms handle edits, sales/reversals/reopened positions, quote/dividend/sector updates and cross-session saved revisions. A changed cached-enrichment identity also invalidates Health on reopening. There is no Health AI button.

Current portfolio JSON/Markdown exports continue through the corrected shared engine/ranking policy. The existing AI Markdown and safe snapshot JSON exports include only revalidated Health observations, independent discrepancies, limitations, original snapshot timestamps/fingerprints and source evidence. The report keeps independently established financial alerts even when the model omits alert commentary. Legacy history stays unchanged on disk.

## 7. Offline Phase 3A comparison and financial failure retention

`tests/benchmark_phase4.py` replays actual prompt assembly from Git baseline `e0ee722` against current code using identical synthetic captured source/output packages. It measures assembled input, including contracts, response template, compact local findings and source manifest. Synthetic responses select one Insights relationship per eligible section and all eligible Health choices. Token estimates use `ceil(chars/4)`; they are not provider billing measurements. No live credits were consumed.

| Case | Input chars Phase 3A → Phase 4 | Estimated input tokens | Estimated response tokens | Input change | Failures retained |
| --- | ---: | ---: | ---: | ---: | ---: |
| Normal, 11 holdings | 18,928 → 24,041 | 4,732 → 6,011 | 453 → 2,118 | +27.01% | 0/0 |
| Larger, 110 holdings | 24,405 → 30,220 | 6,102 → 7,555 | 453 → 2,119 | +23.83% | 0/0 |
| Failure-heavy, 110 holdings | 41,091 → 46,892 | 10,273 → 11,723 | 295 → 1,818 | +14.12% | 113/113 |

One mocked manual request per version/case; **zero live requests**. Added request size supplies the compact Health rule contract (including explicit type-to-section mapping), mandatory limitations, shared scores/drivers/ranking/alert/threshold relationships and independent coverage checks. It does not send a second holdings table or another full export. One shared Health evidence record avoids copying portfolio inputs per component. Full local reports remain persisted; no confirmed failure is truncated. Oversized complete requests retain the existing fail-before-transmission budget. Machine-readable measurements: [AI_PHASE4_BENCHMARK.json](AI_PHASE4_BENCHMARK.json).

## 8. Automated, browser and operational verification

There are **68 new regression methods**, with additional subcases, over the 879-test baseline. They cover every component, weights/ranges/rounding, missing/duplicate/unsupported components and inputs, HD/closed/zero-income/empty/single positions, deterministic/valid-equivalent/invalid rankings and tied cutoffs, alert predicates/values/duplicates/source wording, controlled interpretation attacks, missing/partial/malformed optional content, source/snapshot binding, separate freshness/math, one consolidated request, failed/late requests, history/storage and safe exports. Six methods specifically cover the Phase 3A completeness correction. The focused Health/Phase 3A/Insights/foundation run passed **167 tests**. All previous AI, financial, transaction and startup suites remain enabled in full discovery.

Complete isolated discovery passed **947 tests, zero failures/errors/skips**; the final full run completed in **208.733 seconds** (`.phase4-regression-release.log`). Earlier 947-test runs also passed in 219.335 and 212.760 seconds. The final targeted Health run passed all **68 tests**, and a targeted current-prompt test again verified one manual request for all three tabs. A separate deterministic 75-portfolio random input audit produced zero Health calculation discrepancies; an additional Equate-only HD reconstruction also produced zero Health failures. The initial full run collected 934 tests and passed 933; the only failure was the existing Windows startup process-ownership test denied access to CIM inside the sandbox. Its isolated rerun with normal process-inspection access passed, and complete subsequent runs used that access. An earlier intermediate run encountered an encoding mistake in inserted UI text; it was corrected to UTF-8 and the full suite rerun. One focused invocation also named a nonexistent historical test module; it was corrected to the actual `test_portfolio_insights_accuracy` module and rerun. No existing test was weakened.

Actual Chromium workflow (`tests/browser_phase4_health.py`) completed startup, adjacent single global button, one mocked successful request for all three tabs, independent second-session Health propagation, overall/seven components/rankings/alerts/improvements, the Phase 3A false-warning correction, unsupported Health claim rejection, existing AI and portfolio exports, partial/full sales, reversals/reopened positions, empty/single states, real grid edit/Save, stale association, provider-failure preservation, injected overall-score discrepancy, light/dark and 1440px desktop/390px mobile layouts. Zero page/console errors and no horizontal page overflow; the global control meets 44px minimum height. Initial test selector assumptions (ranked table names versus disclosure headers, and a nonexistent Edit button) were corrected in the harness and the full workflow rerun successfully.

Desktop browser-host access through CUA was unavailable; actual Chromium tests ran through the existing installed Playwright test tooling. This does not claim testing with a live provider or production portfolio. A fresh-server-process persistence check with the same marked temporary root passed: saved Health observations/original snapshot association restored with Outdated age, current Verified math and a zero reset request counter. The full browser workflow and restart were repeated after source-policy/relationship safeguards. Browser artifacts remain ignored under `validation/phase4-browser/`, and logs under ignored `.phase4-*.log`.

The final read-only Health presentation additionally uses the existing Phase 2A direct/fund/combined source-coverage grid and denominator details once in the overall section, keeping incomplete source coverage separate from a mathematically correct score. A final browser restart/mobile check after this presentation change passed, including the visible fund-coverage label, no horizontal overflow and zero new provider calls (`.phase4-coverage-browser.log`).

Python compilation of root modules, NiceGUI and tests, root PowerShell parser checks, `git diff --check`, version/documentation consistency and private-file checks passed. No SQLite files are tracked; representative database, backup, WAL/SHM and synthetic-export paths remain ignored. Harmless Git line-ending conversion warnings do not indicate whitespace failures. Some synthetic helpers acknowledged shutdown/released their ports but remained alive after Windows pipe-reset messages; verified retained helpers required targeted native termination using exact PID, creation time and mock-only command-line checks. A failed `Stop-Process` attempt was not treated as proof of cleanup; subsequent `taskkill` succeeded. Other fixture processes stopped normally. This existing test-harness shutdown limitation is retained accurately; no production process was stopped.

Not newly executed interactively: a real Yahoo response/dividend/sector/fund-source update, a delayed live-provider response, a deployed multi-server race, or a nonempty-seasonality standalone engine call. Existing/new automated source/fingerprint/provider tests cover relevant local input and late-result semantics; these are not described as live/browser checks. Tied ordering is exercised by the original two-stock regression and ranking subcases; the browser checks the rendered rankings and empty/all-zero state, without claiming a separate every-tie browser fixture.

## 9. Security, files, remaining limits and Phase 5 readiness

No API key, credentials, personal notes, account numbers, database paths, statement contents or application logs are added to provider context. New optional scoring flags are allowlisted. All provider responses are local fakes; isolated regression/browser guards block live providers and production SQLite paths. Production records were not edited or migrated. Private databases/backups/SQLite auxiliaries and synthetic artifacts remain excluded from Git; final tracked-file checks are recorded below. No commit/push is performed.

Added: `health_policy.py`, `health_ranking.py`, `portfolio_health_validation.py`, `portfolio_health_evidence.py`, `nicegui_app/services/health_intelligence.py`, `tests/test_phase4_health.py`, `tests/benchmark_phase4.py`, `tests/browser_phase4_health.py`, this report and `docs/AI_PHASE4_BENCHMARK.json`.

Modified: `health_engine.py`, `portfolio_health.py`, `portfolio_validation.py`, `portfolio_ai_response.py`, `portfolio_ai.py`, `portfolio_snapshot.py`, `portfolio_insights_evidence.py`, `nicegui_app/main.py`, `nicegui_app/services/integrated_ai.py`, `nicegui_app/services/insights_intelligence.py`, `tests/manual_closed_positions.py`, `.gitignore`, both READMEs and CHANGELOG. Developer comments/docstrings explain formulas/weights/direction, independent input reconstruction, missing evidence, ranking, source assumptions, response rules, original snapshot association, read-time persistence protection and payload grouping. Phase 3A comments were reviewed; the completeness and historical-error merge now explain their corrected ordering explicitly.

Remaining methodology limitations, separately documented and **not redesigned**: ticker-list growth/return assumptions; inconsistent JEPQ list membership between nested engines; equal row weighting for some income heuristics; nonpositive quote yields penalized as “missing”; blank-only sector completeness; unconditional “incomplete fund look-through” and historical-source notes; production permissive fund normalization versus stricter authenticated research coverage. Source-age/cost-basis/history availability do not enter Data Quality merely because they matter to analytical confidence. Optional direct-engine monthly maps are outside the consolidated captured export scope. These limits are surfaced rather than interpreted as verified forecasts, historical performance or source authenticity.

General comprehensive/Analysis narrative retains its previous unverified-commentary contract. Only the controlled, evidence-bound Health fields are promoted to validated Health interpretations; arbitrary semantic verification of unrelated free narrative is not claimed.

The two approved defects are corrected; no additional confirmed Phase 4 implementation defect remains known. The disclosed methodology/source/test-harness limitations remain for review. Phase 5 may be separately reviewed after this implementation; authenticated external research, actual historical distribution/return analysis, richer risk models or scoring-methodology revisions require their own scope and source policy. None is enabled here.
