# Portfolio Tracker 2.3.8 — Expanded Strategy Analysis, Investment Research and Documentation

Status: **release candidate** (`APPLICATION_VERSION = "2.3.8"`, `APPLICATION_RELEASE_STATUS = "release-candidate"`). `v2.3.8-rc1` (`4168c42`) is published on GitHub; the corrections in section 14 are prepared for `v2.3.8-rc2` and are not committed. Baseline `v2.3.7` (`25627a2`), rollback target `v2.3.7`.
All figures in this document are **synthetic examples**. No owner holdings, allocations, prices or reports appear here.

Everything the Strategy Lab produces is a *hypothetical projection calculated by the application*. It is not a forecast, not AI output and not advice, and it never changes
Holdings, the database, the Investor Profile, contribution instructions or brokerage records.

## 1. What changed

| Area | 2.3.7 | 2.3.8 |
| --- | --- | --- |
| Strategies | A (current), B (saved AI recommendation), C (one user alternative) | A and B (read-only), C (renameable) and named strategies **D..Z**: create, edit, duplicate, delete (with confirmation), choose which to display |
| Securities in a strategy | held securities only | plus **hypothetical securities** (zero ownership), registered with evidence |
| Stress | 42 scenarios per strategy, per-strategy tables | + contribution-pause matrix; **cross-strategy comparison with full rankings** |
| ESPP | one comparison (strategy A) | **every strategy independently**, configurable employer-concentration thresholds |
| Sustainability | evidence matrix, review | + typed issuer evidence ledger (owner-entered, owner-attested and independently verified are different classes), **nine diagnostics** with reasons |
| Exports | Markdown, JSON, comparison CSV, Lab ZIP | same four, extended with every new area |
| Defect fixed | – | "Contributions paused" stresses did not pause the ESPP payroll (see 5.3) |

## 2. Architecture

```
data/strategy_lab_settings.json   (v2.3.7 file, unchanged format)   method, scenario, treatment, user alternative C, ESPP options, assumptions
data/strategy_lab_strategies.json (new)                             named strategies D..Z, C's name/description, employer-concentration thresholds
data/hypothetical_securities.json (new)                             registered hypothetical securities and their evidence
data/sustainability_evidence.json (new)                             append-only ledger of manual issuer evidence
data/security_projection_evidence.json (existing)                   stored price/distribution history (also holds a hypothetical security's history)
```

* `lab_workspace.load_settings()` composes the files into the settings dict used by the calculation; callers that **save** still use `lab_settings` for the legacy file only.
* `lab_strategies.py` — named-strategy model, exact-cent allocation checks (`Decimal`, half-up), atomic persistence, pure create/update/duplicate/delete operations.
* `lab_hypothetical.py` — registry, validation, explicit retrieval (`retrieve`), zero-value projection inputs, common-cutoff alignment.
* `strategy_lab.strategy_set` — builds the ordered strategy set (A, B, C, D..Z) with names, descriptions and withheld-strategy reasons.
* `scenario_engine.py` — the existing price-index/units engine, with per-stream contribution pauses and the employer-exposure trace. A position with zero value and an explicit starting yield is the same code path the zero-share employer already used.
* `strategy_stress.py` — stress definitions (including pauses), `compare_stress` (rankings), ESPP comparison with concentration thresholds.
* `strategy_lab_report.py` — `build_lab_package` (everything) and `build_selection_sections` (the selection-dependent sections), `build_diagnostics`.
* `sustainability_evidence.py`, `lab_diagnostics.py` — evidence ledger and diagnostics (pure, no I/O).
* `lab_comparison_presentation.py`, `strategy_lab_presentation.py` — Markdown, CSV, charts. `subset_view` limits a *display* to chosen strategies.
* `nicegui_app/strategy_manager_ui.py`, `strategy_lab_ui.py` — editors and views.

### Why separate files
Version 2.3.7 resets *every* Strategy Lab setting to defaults if its settings file contains an unknown key. Writing new keys there would make a rollback to 2.3.7 silently discard the owner's settings.
The new data therefore lives in separate files that 2.3.7 never reads and never rewrites. Rolling back loses nothing; rolling forward again finds the data intact. Delete the three new files
and 2.3.8 behaves exactly like 2.3.7.

## 3. Strategies

* **A** — current saved contributions. **B** — the latest *saved* AI recommendation (no AI request is ever made). Both are read-only; duplicate one to start a custom strategy.
* **C** — the existing user alternative (edited in "Your alternative allocation"); only its name and description are editable in the strategy manager.
* **D..Z** — custom strategies with a name (unique, case-insensitive), optional description and dollar amounts per biweekly paycheck.
* Validation (`lab_strategies.check_allocation`): amounts are exact to the cent; no negative or non-numeric amounts; no duplicate ticker; the total cannot exceed the saved regular biweekly budget; only held, contribution-eligible securities or registered hypothetical securities may be funded. `$0` is allowed and keeps a line paused. A strategy that cannot be calculated is **withheld with a stated reason**, never silently altered.
* The editor shows dollars, percent of the budget and annual dollars (×26) for every line.
* Strategies are never applied to holdings. ESPP is separate: every strategy receives the same ESPP stream.
* Adding or removing strategies never changes A, B or C results (tested bit-for-bit).

## 4. Hypothetical securities

A hypothetical security is a ticker the owner does **not** hold, for example a broad-market fund under consideration.

* Zero shares, zero cost, no transactions. It only receives the contributions a strategy assigns to it. It is never listed in Holdings and never changes valuation, income, Health or saved AI assessments.
* Required evidence: price greater than zero, trailing-twelve-month distribution per share (zero is valid, *missing* is not), and a classification. Optional: name, expense ratio, fund sector weights, history, total-return windows, source and freshness.
* If required evidence is missing the security is `incomplete`; the strategy that funds it is withheld and the message names what is missing. Nothing is estimated.
* **Retrieval is explicit.** The "Retrieve evidence" button makes at most one history request and one profile request for the one ticker. Typing a ticker, opening the Lab, changing a selection or switching the strategy subset makes no provider request. A failed retrieval stores nothing and keeps any earlier record.
* **Alignment.** The history is cut at the common valuation date of the stored holdings evidence (`lab_hypothetical.common_cutoff`) so every security is valued on the same date; the record states the cut, e.g. "History truncated at the common cutoff 2026-06-30 (the provider had data to 2026-07-02)". A window longer than the available history is reported unavailable, never shortened.
* Manual entry is supported and labelled owner-entered.
* Caches: the history lives in the existing evidence store (with its retrieval time), the profile in the registry.

## 5. Calculations

### 5.1 Projection (unchanged model)
Twenty-six periods a year; each security has a price index and a distribution per unit that grow at the assumed rates; deposits buy units at the period's price; distributions are reinvested, retained or withdrawn per the selected treatment. Methods: *uniform*, *evidence-based* (blends stored history with the scenario value; the history weight is capped by an application assumption disclosed in the app), *user-configured* and the *equal-total-return diagnostic* (not a projection). Scenarios: Conservative, Moderate, Optimistic. Horizons: 1, 3, 5, 10, 15, 20 years. Growth assumptions and Health formulas are unchanged.

### 5.2 Hypothetical funding
For a hypothetical security the starting yield is `annual distribution per share ÷ price` from stored evidence; the position starts with zero units. It is verified against an independent reference model (`tests/test_v236_engine.reference`, which does not import the engine).

### 5.3 Contribution pauses (corrected defect)
2.3.7 labelled "Contributions paused for 6/12 months" as *regular and ESPP deposits both pause*, but the ESPP payroll step ran outside the pause guard: regular deposits halved while ESPP kept depositing. 2.3.8 gives each pause an explicit stream — `both`, `regular` or `espp` — and "both" now pauses both. Consequence: **existing contribution-pause and combined-adverse stress results change** (they are lower than 2.3.7 reported for an owner with an active ESPP). The new matrix: both ×3 months, regular ×3/6/12, ESPP ×3/6/12; the ESPP variants are "not applicable" without an active ESPP stream.

Pay periods paused (start of year 2, a pause covers pay periods start+1 … start+duration): 6 months = 13 periods and 12 months = 26 periods exactly; **3 months = 6.5 periods, rounded half-to-even to 6 whole periods** (12 weeks, a little under 3 months). The deposits of every stream × length combination are asserted against a first-principles count that does not use the engine's helpers (`tests/test_v238_integrity.py`).

**Every pause scenario states the pay periods it skips (rc2).** The Strategy Lab's stress tables, the stress-comparison Markdown, `stress_scenarios.csv` (`support` and `biweekly_pay_periods_skipped`) and `stress_comparison.csv` (`biweekly_pay_periods_skipped`) say, for each pause scenario and in each paused stream, how many of the 26 biweekly pay periods a year are skipped: 6 months = exactly 13, 12 months = exactly 26, and **3 months = 6.5 periods, rounded half to even to 6, so the three-month scenarios skip six pay periods (about 2.8 months of pay), not seven**. The combined-adverse scenario contains the 6-month pause and states its 13. The number comes from the engine's own event normaliser (`strategy_stress.pause_pay_periods`), so it cannot drift from the calculation, and a test counts the deposits a paused run really misses. The methodology is unchanged since v2.3.7; no defect was found in it.

### 5.4 Stress comparison
For each horizon and each stress scenario `compare_stress` ranks all strategies on four **separate** questions: highest ending wealth, highest ending annual income, smallest percentage wealth reduction versus the unstressed baseline, smallest percentage income reduction. Ties within `$0.005` (levels) or `0.05` percentage points (changes) share a rank. It also reports three recovery measures per strategy, the most severe scenario per strategy and **first-place counts**. Counts describe only the fixed scenario list: they are not probabilities and no strategy is described as winning every scenario unless one really leads each of them.

#### First-place counts: outright, shared, total (ties)

A first place is **outright** when one strategy alone leads a scenario and **shared** when two or more tie for the lead within the stated tolerance. Every tied strategy receives a first place, so the **total first-place appearances can exceed the number of scenarios** — by exactly the extra strategies in each tie (`total = scenarios evaluated + Σ(tied strategies − 1)`). Example (synthetic): three scenarios in which A leads one alone, A and B tie in another and A, B and C tie in the third give A 3, B 2 and C 1 first places: 6 appearances for 3 scenarios.

The comparison table reads *outright + shared = total* for each strategy and also shows the **scenarios evaluated**, the **scenarios with a tie for first** and the **total first-place appearances**; the explanatory paragraph under it names the questions for which the total exceeds the scenarios. A scenario in which no strategy has a calculated value for a question is **excluded** (never ranked; it is the gap between the scenarios listed and those evaluated); an unsupported or not-calculated strategy result shows as "Not calculated" and is not ranked. The counts follow the scenarios on display (the group filter recomputes them) and are descriptive counts over a fixed list — **never probabilities** or a likelihood. The Lab ZIP adds `stress_first_places.csv` (one row per horizon × question × strategy with outright, shared, total, evaluated, excluded and tie counts); the JSON export carries `first_place_detail` next to the legacy `first_place_counts` (which equals the total).

### 5.5 ESPP per strategy
Each strategy runs the existing ESPP policies (retain all; sell and hold cash; sell and reinvest; configurable retain %; retain 50% and reinvest; stop; redirect; stop and keep cash) with its own regular allocation. "Retain all" equals that strategy's baseline run. **Employer-concentration thresholds** (default 5/10/15/20/25%; 1–8 values) report the first year the employer's share of total wealth reaches each level. They are scenario controls, not trading rules; no sale eligibility, holding rule or tax is assumed.

**Reading a threshold cell (rc2).** A cell is **year N** (the first pay period at which the share reached the level; a crossing is never forgotten, so a level crossed and later left again stays reported, with the path's peak beside it), **not reached** / **not reached within H years** (the projected path never gets there, within the row's horizon), or **unavailable** (no exposure path was produced, or the threshold was not evaluated). Threshold keys are written once, by `strategy_stress.threshold_key` (`'%g'`: `'5'`, `'12.5'`); every lookup uses `strategy_stress.threshold_outcome`, which accepts float, integer or string thresholds. `espp_by_strategy.csv` also carries the path's peak exposure and peak year, and the owned/pending split below.

**Owned stock versus cash awaiting purchase (rc2).** Employer exposure counts only employer shares **owned** at the end date, at the end price, as a share of total wealth. Payroll deducted but not yet converted into shares is cash: it is excluded from owned stock and from `employer_exposure_pct`, is reported as pending payroll cash, and is added back only in `employer_economic_exposure_pct` (a separate disclosure of money committed to the next purchase). A sell policy (with the default zero-month holding period) sells each lot in the pay period after its purchase, so the lot bought in the **final** period is still owned at the end date: a sell-all row therefore shows a small residual exposure equal to exactly one purchase (months of payroll at the discount), reported as `employer_lot_value_awaiting_disposition` and `employer_value_scheduled_for_sale`. That residual is a timing property of the model, not a retained position and not a calculation defect.


**Employer-stock accounting fields (rc3).** Each field answers a different question; none is derived from another by relabelling.

| Field | Meaning |
|---|---|
| `employer_owned_value` | employer shares owned at the end date, at the end price (all lots, retained or not) |
| `employer_value_retained` | the part of the owned value the policy does not schedule for sale: owned minus scheduled |
| `employer_lot_value_awaiting_disposition` | the **whole** value of lots that a sale policy will sell (unsold at the end date); **0 for retain-all and stop policies**, because they never sell |
| `employer_value_scheduled_for_sale` | the part of those lots the policy will actually sell: awaiting disposition × (1 − retain %). 0 for retain-all; the whole lot for sell-all; half the lot for retain 50% |
| `espp_sale_proceeds_gross` | gross proceeds of employer shares already sold (before cost and tax) |
| `espp_sale_cash_retained` / `espp_sale_proceeds_reinvested` | the net sale proceeds kept as cash / reinvested in the strategy's securities |
| `pending_espp_payroll` | payroll deducted but not yet converted to shares: **cash**, never owned stock, never scheduled for sale |
| `employer_exposure_pct` / `employer_economic_exposure_pct` | owned value / total wealth, and (owned + pending payroll) / total wealth |

For a retain-all row the scheduled value is exactly zero. For retain 50% the lot bought in the final period is awaiting disposition in full, but only half of it is scheduled for sale (the other half is a retained position); both amounts are exported separately. The rc2 column `employer_value_in_lots_awaiting_scheduled_sale` is replaced by these columns. Cause of the rc2 defect: that field counted every lot whose `sold` flag was unset, and the flag is set only when a scheduled sale runs, so under retain-all every lot qualified and the value equalled the owned value. It was a report-classification defect only: no ending value, income, concentration, threshold, discount benefit or transaction amount changed (compared at every numeric leaf, 83,598 of them).

**Contribution reconciliation (rc2).** `holding_reconciliation.csv` separates regular contributions, ESPP payroll converted to employer shares, the employee total of the two, the purchase-discount benefit, reinvested distributions, sale proceeds reinvested into and sold out of each security, capital appreciation and a per-security ledger error (end value minus the sum of its components; should be zero to the cent). The ambiguous rc1 column `employee_contributions_cumulative` (regular deposits only, so the employer row showed zero although payroll bought its shares) is gone. `projection_bridge.csv` and the "Projection bridge" table bridge every dollar for each strategy and horizon: starting value + regular contributions + ESPP payroll + discount benefit + capital appreciation + distributions generated - distributions withdrawn - ESPP sale costs = total wealth; total wealth = invested value + retained cash + pending payroll; total employee contributions = regular + ESPP payroll (the discount benefit is the employer's, never a contribution and never added twice); ESPP purchases, sales, reinvestment and withdrawals each have their own line. The checks compare figures the engine tracks separately; the tests additionally restate regular and payroll deposits from closed-form arithmetic.

### 5.6 Diagnostics (`lab_diagnostics.py`)
Application thresholds, not market rules. Each warning shows its reason, the figures, the evidence compared with and the thresholds:

1. modelled yield above the highest observed trailing yield (caution above +5%, warning above +20%);
2. modelled total return above the observed total return (> 5 points);
3. distribution growth above the observed rate (> 2 points);
4. rising dependence on one income source;
5. rising dependence on the top three sources;
6. price declining while distributions are flat or growing;
7. payout sustainability unsupported (no evidence for a source of ≥ 10% of income);
8. material historical distribution reductions;
9. documented return of capital.

Diagnostics **never cap, reduce or hide** any figure. Each security also gets a plain-language note on how its price and distribution growth assumptions feed value and income.

## 6. Dividend-sustainability evidence

**What the application can and cannot establish (rc2 vocabulary).** The application cannot authenticate a second-party reviewer (it has no identity check) and cannot open or read any document a review cites, so **no figure in the Strategy Lab is "independently verified" or "independently authenticated"**. It distinguishes the sources of a figure and what stands behind each:

Evidence classes: `second_party_review`, `provider_reported`, `historical_observation`, `derived`, `scenario_assumption`, `owner_entered`, `owner_attested`, `unavailable`; plus `independently_authenticated`, which exists in the vocabulary only and is **never assigned** (no code path produces it; a test walks every status and record combination to prove it).

| Class | Label shown | What stands behind it | How it is reached |
| --- | --- | --- | --- |
| `owner_entered` | Owner-entered (no attestation or review) | only that the owner typed or imported it | every new entry, whatever status the input claims |
| `owner_attested` | Owner-attested (not reviewed by a second party) | the owner's statement that they compared the entry with the cited source | `attest_entry` |
| `provider_reported` | Provider-reported (not verified by the application) | a data provider's figure | provenance `provider` |
| `second_party_review` | Second-party review recorded (reviewer and document not authenticated by the application) | a **record** that a named person other than the owner reviewed a document, identified by its SHA-256 | `record_second_party_review` (legacy name `verify_entry`): a traceable reference (SEC accession number or https document link), a reviewer who is **not the owner** (nor the person who entered or attested it), one of four review methods, a review date (not before the entry, not in the future) and the **SHA-256 of the reviewed document** |
| `historical_observation` | Historical observation (provider-reported, not verified by the application) | the application's own observation of stored distribution history | computed from stored history |
| `derived` | Derived by the application | a coverage or payout ratio | only from the matching per-share metric and the distribution per share of the **same period**; names whether its input is unreviewed, owner-attested or second-party-reviewed (review not authenticated) |
| `scenario_assumption` | Scenario assumption | an owner or scenario assumption | assumptions panel |
| `unavailable` | Unavailable | nothing was entered or can be derived; the reason is shown | default |
| `independently_authenticated` | Independently authenticated (never assigned by this application) | reserved | none |

**A recorded review is not authentication.** The owner's own confirmation produces *owner-attested*, never a recorded review. A recorded review needs the elements above; owner-like reviewer names ("owner", "me", "I", ...) and the attester's own name are refused; entries whose provenance is an owner calculation or "other" cannot carry a review; a record that lacks a complete review is read back as owner-attested, so editing the data file cannot create one either. The persisted status for a recorded review remains `verified` (stores written by earlier 2.3.8 builds stay readable); it is always displayed as "Second-party review recorded". Records written by the first release candidate used the flag `independent`; they are read back as owner-attested until the review is recorded again with the rc2 build, which is deliberate (a flag that could be set by hand never counted). The metric catalogue's former "Verified" provenance in the evidence matrix is now **"Supplied"** (a coverage figure given to the application with its source; not authenticated). Every export and the Lab show this wording: `evidence_limitation.csv`, the "Evidence limitation" paragraph at the top of the sustainability section, the limitations list, the application interpretation, and an `authentication` column in `dividend_sustainability_evidence.csv`.

**The evidence limitation, in numbers.** `evidence_limitation` counts the metric cells by provenance (derived, historical observation, supplied, unavailable, not applicable) and the manual entries by class, and always states: 0 independently authenticated; modelled distribution income is a projection from assumed growth rates, never verified or sustainable income; a very high modelled yield is a warning to examine, not a result to rely on. Extreme-yield diagnostics (`projected_yield_above_history`) are unchanged: a modelled yield well above the stored history's maximum remains a visible warning in the Lab, the Markdown and `sustainability_diagnostics.csv`. No assumption was changed to make any result look more realistic or to favour a strategy.

The **AI context** carries only two application-calculated numbers about the current strategy (value and income of the Moderate uniform 20-year baseline, labelled with that basis) and no evidence class, so no evidence label can be misrepresented there; the AI instructions already forbid a dividend-sustainability claim without coverage evidence. The AI request was deliberately **not** changed in rc2: any new field changes the request payload and would mark every saved AI analysis as built from different inputs. If a limitation sentence is wanted in the request, that is a separate decision.

**History alone never establishes sustainability.** Continuity, low variability and a growing distribution produce at most "Evidence supportive (not a guarantee)" and, when payout-coverage evidence (earnings, free-cash-flow or FFO/AFFO payout, return of capital, credit-quality) is unavailable, the summary says *history-based only; coverage evidence unavailable, so sustainability is not verified* and `sustainability_verified` stays false. Manually entered evidence, even independently verified, is shown next to the review but never changes an indicator, status or summary. **FFO, Core FFO, MFFO and AFFO are separate metrics**; a coverage ratio uses only its own metric and is never substituted by another definition. Missing payout coverage or distribution composition stays *unavailable* with its reason. A conflicting entry for the same security, metric and period is refused unless a replacement reason is given; the replaced entry is kept as *superseded* and the replacement starts again as owner-entered.

Source hierarchy used throughout (strongest claim first, none authenticated): second-party review recorded → provider-reported → historical observation → derived → scenario assumption → owner-attested → owner-entered → unavailable.

## 7. Snapshots, fingerprints and exports

* The calculation fingerprint additionally covers strategy names/descriptions/allocations, hypothetical registry values and manual evidence. A plain A/B/C Lab hashes exactly as in 2.3.7.
* **Two fingerprints, intentionally different (rc2 wording).** The **input fingerprint** identifies the captured inputs only: holdings values and income (to the cent), strategy allocations, assumptions, ESPP options, stress configuration, evidence-policy, stored-evidence retrieval stamps and growth rates, manual evidence and the hypothetical registry. It excludes the method/scenario/distribution selection, every timestamp and the export time, so every selection calculated from the same inputs shares it. The **calculation fingerprint** identifies one calculation: the selection (method, scenario, distribution treatment, evidence policy) combined with the input fingerprint; it excludes the same timestamps. Comparison CSV rows and the on-screen snapshot line carry the calculation fingerprint; `calculation_snapshot.csv` carries both plus a `fingerprint_note`. Nothing here changed how either is computed, so no saved snapshot is invalidated.
* **Four clocks, never mixed (rc2).** `calculated_at_utc` is when the calculation finished; `inputs_captured_at_utc` is when its inputs were frozen (the start of the calculation, so it is never later than `calculated_at_utc`); `exported_at_utc` is the real clock when the file was produced (`lab_snapshot.utc_now()`, never earlier than the calculation); the `market_evidence_cutoff` is the date of the latest provider price used (a date, not a clock time); a projection's "year N" counts years after the captured inputs and is not a calendar date. `calculation_snapshot.csv` adds `market_evidence_cutoff`, a `timestamp_check` and a `clock_note`; an export that would predate its calculation is **reported** (`timestamp_check`, and a line in the Markdown), never silently corrected.
* The immutable calculation snapshot now carries every strategy's description and allocation, the hypothetical securities and the manual evidence used. Exports always come from the completed calculation the session displays — never from live inputs mixed with a snapshot.
* The strategy subset selector is **display-only**; exports always contain every calculated strategy.
* Markdown: "Strategies compared", "Hypothetical securities", per-horizon "Stress comparison across strategies", per-strategy ESPP, diagnostics, manual issuer evidence. Comparison CSV: one row per method × scenario × strategy × horizon. Lab ZIP: adds `strategy_definitions.csv`, `stress_comparison.csv`, `espp_by_strategy.csv` and — when they hold rows — `hypothetical_securities.csv`, `sustainability_diagnostics.csv`, `manual_issuer_evidence.csv`.

## 8. Using it

1. Analysis → Strategy Lab → *Strategies*: choose "+ New strategy", name it, enter dollars, **Create strategy**. Save is disabled until the allocation is valid.
2. To use a fund you do not own: *Hypothetical securities* → enter the ticker → **Retrieve evidence** (or enter the values) → it appears as a line in the strategy editor, labelled hypothetical.
3. Use *Strategies shown* to compare a subset (useful on a phone). Open *Stress comparison across strategies* and *ESPP strategies* for the cross-strategy tables.
4. Enter issuer figures under *Issuer evidence*. *Record owner attestation* states that you compared the figure with its source; *Record independent verification* needs someone else's review (traceable reference, reviewer, method, date and the document's SHA-256). Only the latter is shown as verified issuer evidence.

Troubleshooting: a strategy missing from the comparison is listed with its reason in the report's strategy issues (over budget, unknown or incomplete hypothetical security). If a calculation takes long, it runs in a worker; the page stays usable and the previous results are removed rather than shown under the wrong selection.

## 9. Compatibility, deployment and rollback

* No database change. No change to the legacy settings file format. Older saved reports still render.
* Deploy: copy the 2.3.8 tree over the checkout (the three new data files are created on first use and are git-ignored), restart. Roll back: restore the 2.3.7 tree and restart; the new files are ignored by 2.3.7 and stay on disk.
* **New local data files** (all in `data/`, all git-ignored; each can be relocated with an environment variable, which the tests use): `strategy_lab_strategies.json` (`PORTFOLIO_LAB_STRATEGIES_PATH`), `hypothetical_securities.json` (`PORTFOLIO_LAB_HYPOTHETICAL_PATH`) and `sustainability_evidence.json` (`PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH`). Back them up with the rest of `data/`; they hold only what the owner entered or explicitly retrieved. No personal financial figures belong in committed documentation, code or test fixtures; the tests use synthetic data.
* **Procedure** (a production update needs separate approval and is not part of this commit): follow the generic steps of `docs/V231_DEPLOYMENT_RUNBOOK.md` — stop the instance with `Stop Portfolio Tracker.bat`, pause OneDrive sync, back up `data\` outside OneDrive, update the tree, restart, then verify `/healthz`, the Analysis page and the Strategy Lab. Roll back by restoring tag `v2.3.7` and restarting; nothing is migrated, and the three data files above stay on disk unused.
* **rc2 deployment and rollback.** rc2 changes no database table, no settings-file format and no new data file; it adds the module `lab_calc_cache.py` (in memory only, nothing persisted). Deploy and roll back exactly as above (`v2.3.8-rc2` over `v2.3.8-rc1`, or back to `v2.3.7`). Rolling back to rc1 is lossless: stored manual-evidence entries keep their fields (rc2 adds `second_party` and `authenticated` to a review record; rc1 ignores them), saved Lab calculations are not persisted, and no saved AI assessment or snapshot fingerprint changes (the input and calculation fingerprints are computed exactly as before). A review recorded by rc1 (flag `independent`) is shown by rc2 as owner-attested until the review is recorded again; a review recorded by rc2 is read by rc1 as owner-attested for the same reason. Exports from rc2 have additional columns and files (`projection_bridge.csv`, `evidence_limitation.csv`, renamed reconciliation and hypothetical-security columns); consumers that read the CSVs by position should read them by header.
* The fingerprint of a saved assessment is unaffected: `portfolio_strategy` reads plain Lab settings, so saved AI assessments never depend on the new files.

## 10. Limitations and deferred items

* Hypothetical retrieval uses the application's existing Yahoo adapter only; fund characteristics are provider-reported (expense ratio, sector weights) and are not verified against issuer documents. No SEC retrieval exists for hypothetical securities.
* Fund look-through weights are today's weights applied to the future.
* Taxes, fees, sale eligibility and holding rules are not modelled unless entered as scenario inputs.
* Cash earns nothing. Provider history is not independently verified.
* Strategy keys are single letters (D..Z, at most 23 custom strategies).
* Deferred: lazy per-panel calculation (all sections are still calculated together; measured in section 13 — it would move, not remove, the cost and complicate the immutable snapshot), process-level parallel simulation, issuer-document retrieval, per-strategy ESPP configuration.
* Independent verification is a recorded second-party review: the application cannot authenticate the reviewer or read the document.
* A three-month pause is 6 whole pay periods (5.3).

## 11. Testing

* Unit and integration: `tests/test_v238_strategies.py` (allocation arithmetic, store operations, settings compatibility and rollback safety, hypothetical retrieval with injected loaders), `tests/test_v238_lab.py` (N strategies, isolation, pause matrix, rankings, ESPP thresholds, snapshot/fingerprint/cache invalidation, exports, no provider requests), `tests/test_v238_sustainability.py` and `tests/test_v238_diagnostics.py` (evidence ledger and diagnostics).
* Independent references: `tests/test_v236_engine.reference` re-implements the projection without importing the engine; the corrected pause semantics are asserted against it.
* Release-candidate safeguards: `tests/test_v238_integrity.py` (owner attestation versus independent verification, history alone, FFO-family separation, unavailable evidence, tie-aware first-place counts, first-principles pause deposits), `tests/test_v238_performance.py` (the per-calculation simulation memo changes no number and never leaks), `tests/test_v238_runner.py` (the browser-suite runner never reports a missing or incomplete suite as a complete chain).
* Browser: `tests/browser_v238.cjs` with the disposable `tests/v238_harness.py` (synthetic data, faked provider; widths 320/390/430/768/1440, two sessions, restart persistence, exports, owner attestation versus independent verification) and `tests/browser_v238_refresh.cjs` (section 12: the real 20-second refresh).
* rc2 audit corrections: `tests/test_v238_rc2.py` (51 tests, offline, synthetic; includes the employer lot accounting checks over all 240 ESPP rows): threshold keys and outcomes, first crossings against a ledger written inside the test (retain-all and sell-all, crossed-then-declined, never-owned, impossible combinations rejected over every row, horizon and threshold of a five-strategy report, CSV/Markdown/JSON agreement), expense-ratio units and the provider-to-storage conversion, the calculation never reading the expense ratio, snapshot clocks (an early export is reported, not rewritten) and the production clock source, the two fingerprints, the contribution bridge and per-security ledger, owned versus pending employer stock, the evidence vocabulary (every status and record combination stays below `independently_authenticated`), the evidence limitation in the Lab, interpretation and exports, pause pay periods against a deposit count, and calculation reuse (volatile stamps ignored, every real input changes the key, the report does not depend on the ignored fields). `tests/browser_v238_refresh.cjs` adds the unchanged-input and genuine-price-change checks at the real 20-second timer (no calculation, same snapshot, sections and scroll preserved; a price change recalculates with a new snapshot).
* Full validation: `python tests/run_isolated_regression.py` (locked regression with production database paths redirected), then every browser suite through the verifying runner (`python tests/run_browser_suites.py ...`; each suite is `node tests/browser_<name>.cjs <python.exe> <output-dir>`), `pip check`, `dependency_validation.py --requirements requirements.txt --lock requirements-lock.txt`, `python -m compileall`, PowerShell syntax checks and `git diff --check`.

### 11.1 Browser-suite stall detection and timeouts

Every browser suite loads `tests/suite_watchdog.cjs` (before Playwright) and starts it when the browser launches.  It runs inside the suite's own node process; it makes no network request and needs no AI.

* **Checks** every 30 seconds.  Progress is a new `PASS`/`FAIL` line, growth of the application log, or (while a calculation is pending) a change of the visible page.
* **Stall limits**: 90 seconds without progress.  Up to 180 seconds are allowed only while a calculation is demonstrably active (the Lab shows its calculating notice, or the disposable application process used CPU in the last interval).  Beyond the limit the suite is ended; nothing waits indefinitely and nothing is retried blindly.
* **Diagnostics** are written to `<output-dir>/stall-diagnostics/` before anything is ended: `summary.txt` (last passed and last failed assertion, the current Playwright call, assertion counts), `playwright-calls.txt` (the last 60 Playwright calls, so the pending wait is named), `last-output.txt`, `browser-console.txt` (console and page errors), `application-log-tail.txt`, `processes.txt`, and `page-N.png` / `page-N-text.txt` for every open page.
* **Termination** is by process id and limited to the suite's own descendants (its browser and its disposable application process).  Production, unrelated processes and other suites are never touched; the suite exits with status 3.
* `tests/run_browser_suites.py` runs the seven suites consecutively, writes every log to a file, checks every 30 seconds, adds an outer guard (no output for 300 seconds, or 50 minutes per suite, ends that suite's process tree by process id) and prints one line per suite (`PASS`, `FAIL`, `INCOMPLETE` or `STALL`).  It stops on a stall and never retries.
* **A suite passes only when** its process exited with status 0, its log ends with the completion marker `<n>/<n> passed`, and the `PASS`/`FAIL` lines in the log add up to that count with no `FAIL` and no `STALL` line. A missing log, a missing marker, a runner or suite killed part-way, or assertion lines that do not match the marker is `INCOMPLETE`, never a pass. Every requested suite is written to `chain-summary.json` as `not run` before the first starts and updated after each; the last line is `CHAIN COMPLETE: n of n suites verified` only when all passed, otherwise `CHAIN FAILED`, `CHAIN INCOMPLETE` or `CHAIN INTERRUPTED` naming the suites, with exit status 1, 4 (incomplete) or 3 (stall). `--verify-only <dir>` re-verifies the logs of an earlier run. (The v2.3.8 development chain once ended without a `sector_refresh` line because the runner process itself was stopped part-way through that suite while the suite's own log showed 20/20; nothing in the old runner flagged the missing result.)
* `tests/watchdog_selftest.cjs` proves the watchdog on a deliberately stalled synthetic suite: detection, diagnostics, the active-calculation allowance, termination of only its own processes, and that an unrelated process survives.

What the watchdog does not do: it does not raise a timeout, skip a test or hide a failure.  A suite that really is slow but active is allowed its 180 seconds; anything else is reported with its diagnostics.

**Timer interaction (test design).**  `browser_v238.cjs` tests strategies, evidence and exports rather than the timer, so `tests/v238_harness.py` slows the page timer there (`V238_HARNESS_REFRESH_SECONDS`, default 3600; the production constant is untouched) and its helpers may reopen a section. That suite is therefore **not** the evidence for refresh behavior. `browser_v238_refresh.cjs` runs the harness with `V238_HARNESS_REFRESH_SECONDS=production` (the real 20-second timer), reopens nothing and replaces nothing during an editing session (section 12). The timer is also covered by `browser_refresh_preservation` and `browser_v237`.

**Cache reuse and calculation failure are tested independently** (`browser_v238.cjs`, section "cache reuse and genuine calculation-failure recovery"): the harness counts every selection calculation (`control.section_calls`) and can make one fail.  The suite asserts (1) a first request is calculated, returning to it with unchanged inputs makes no new calculation and shows identical figures; (2) a selection that has to be calculated while a failure is injected shows an error notice, no stale result, and the calculation really ran; Retry then calculates it and shows figures equal to an independent calculation of the same selection; (3) a selection already calculated is still shown from the cache while failures are injected, and one never calculated in the session fails again and recovers.

## 12. Refresh behavior (Analysis page rebuild and the Strategy Lab)

The page refreshes every 20 seconds; a refresh that finds changed market data rebuilds the cached views. How the Lab behaves:

* **Editing in progress** — an editor that differs from what is saved, or holds focus, registers an interaction (`strategy-lab-editor`) with the per-session interaction guard. The Analysis rebuild is *deferred* (not performed) while it is active, so the typed values, the selected strategy, the open sections, the scroll position and any open confirmation dialog stay exactly as they are; the deferred rebuild runs once when the edit ends. Market data keeps refreshing underneath. This covers the strategy name, description and partial dollar allocations, hypothetical-security fields, per-security assumptions, ESPP scenario settings and the issuer-evidence form (including an unsaved verification attempt). Open dialogs are protected the same way (a pending Delete confirmation still names the same strategy after a refresh).
* **No edit in progress** — the rebuild runs (the Lab recalculates locally, with no AI, SEC or market request, because the owner had requested it). Before 2.3.8 this collapsed every section the owner had opened inside the Lab; the sections the owner opened, and the Lab itself, now reopen as they were left (`state['expanded']`, `analysis_ai['lab_open']`, both per browser session). Scroll position is restored by the existing refresh path.
* **Unchanged inputs reuse the calculation (rc2, `lab_calc_cache.py`).** The page timer's refresh marks the Analysis view stale whenever the refreshed metrics differ, and the metrics table carries per-call provider retrieval stamps (`dividend_retrieved_at`), so an otherwise idle page rebuilt Analysis on **every** 20-second tick and, with the Lab open, recalculated the whole Lab (about 8.5 s for three strategies and 14 s for five on real data) from identical inputs. The retrieval stamps are a freshness disclosure and are not suppressed; instead each browser session keeps its **last completed calculation** and shows it again, with no spinner and no calculation, when the key of every input of `build_lab_package` is identical: the captured payload (holdings, prices, profile, employer data) *without its regenerated timestamps*, the comparison rows, the complete lab settings (strategies, assumptions, amounts, ESPP options, stress configuration, evidence policy, hypothetical securities, manual evidence), the stored security-evidence records **including their retrieval stamps**, the fund weights, and the UTC calendar day (evidence-freshness labels are relative to today). The excluded stamps are exactly `calculated_at`, `snapshot_timestamp`, `dividend_retrieved_at`, `employer_dividend_retrieved_at` and the employer security's `retrieved_at` (the same idea as `portfolio_snapshot.REGENERATED_INPUT_FIELDS`); a test perturbs every one and compares the complete report, and another changes each real input one at a time and requires a different key. A changed price, share count, setting, strategy, evidence record or day always recalculates; the reused report keeps its **original calculated-at time, inputs-captured time and fingerprints** (it is the same immutable snapshot, not a refreshed copy), so the freshness disclosures stay truthful. Nothing is shared between sessions, no provider request is added or avoided, a failed calculation is never cached, and the selection-dependent sections keep their own per-selection cache. What still happens each rebuild: the local input preparation (about 0.85 s, twice per rebuild: the page's AI-snapshot preparation and the Lab's own), during which the Lab shows its "Preparing" notice.
* **Duplicate and Delete** act on the strategy shown: the selected strategy is remembered per session across a rebuild, the save re-reads the strategy file (another session's changes are kept), and a pending confirmation is a protected interaction.
* **Another session** saving a strategy never changes this session's unsaved edit; saving afterwards keeps both sessions' strategies.

Evidence (`browser_v238_refresh.cjs`, 48 assertions, desktop 1400×1000 and mobile 390×844, at least four processed refreshes per editing session, counted by the harness): with no edit, three processed refreshes left all six opened sections expanded (before the fix: none); during an edit every field value, the selection, the expansion state, scroll (4,258 px desktop, 7,355 px mobile, unchanged) and the DOM nodes of the edited controls survived; a Delete dialog survived three refreshes, Cancel left the strategy, Duplicate copied the strategy shown and a confirmed Delete removed only the displayed copy.

## 13. Performance characteristics

Measured on the development machine (one process, no parallelism) with a real portfolio of typical size and its stored evidence (the figures vary by machine and portfolio; nothing here is a target):

| Calculation | Before | After |
| --- | --- | --- |
| Full Lab, three strategies | 9.2 s | 8.5 s |
| Full Lab, five strategies | 15.7 s | 14.1 s |
| Selection change (recalculation of the stress, ESPP, gap and diagnostic sections), three / five strategies | 6.9 s / 11.7 s | 6.6 s / 10.5 s |

**Idle recalculation (rc2).** Measured with the 20-second production timer on the synthetic harness portfolio (so the build times are smaller than the real-data figures above), 120-second windows, one process, release candidate `rc1` code versus the rc2 code, Lab open with its sections expanded. The harness re-stamps its provider answers on every call, exactly as the production adapter does, so every timer refresh reports "metrics changed":

| Scenario | Refreshes | Full Lab builds rc1 → rc2 | Build seconds rc1 → rc2 | Server CPU (share of one core) rc1 → rc2 | Seconds a session showed a spinner rc1 → rc2 |
| --- | --- | --- | --- | --- | --- |
| 3 strategies, idle, 1 session | 6 | 6 → 0 | 15.9 → 0 | 24% → 12% | 24 → 7.6 |
| 3 strategies, idle, 3 sessions | 18 | 19 → 0 | 50.4 → 0 | 75% → 36% | 24-26 → 7.6-8.1 |
| 5 strategies, idle, 1 session | 6 | 6 → 0 | 29.1 → 0 | 36% → 11% | 38 → 7.6 |
| 3 strategies, a price change every 15 s | 6 | 6 → 6 | 15.5 → 16.7 | 24% → 26% | 24 → 26 |
| 5 strategies, a price change every 15 s | 6 | 6 → 6 | 28.8 → 30.0 | 35% → 37% | 37 → 38 |

Idle pages no longer recalculate; a genuine market-price change still recalculates every time (the changed price is a changed input, the new calculation gets a new snapshot), so the last two rows are the same work as before. The remaining idle CPU is the local input preparation (about 0.85 s, twice per rebuild). Not measured here: the real-data build time per calculation (8.5 s / 14.1 s above) is unchanged because the calculation itself is untouched.

Profile of the five-strategy build: **about 95% or more of the time is projections** — 692 projection calls, 643 of them distinct, about 21 ms each: 265 in the stress tests (5 strategies × 53), 120 in the historical-weighting sensitivity, 80 in the ESPP lenses, 70 in the weighting audit, 72 in the strategy-gap drivers, 45 in the main comparison, 35 in distribution sensitivity, 5 in the holding reconciliation. Report building, Markdown and CSV generation (about 0.1 s), JSON serialization (about 75 ms) and the Markdown-to-HTML conversion of the displayed sections (about 0.1 s in total) are negligible, so lazy *rendering* would save almost nothing.

What was done (all outputs bit-identical, asserted by comparing complete packages before and after): an identical projection inside one calculation is simulated once (`strategy_lab.simulation_memo`; 49 of 692 calls were duplicates); two lookups that ran thousands of times (the real-estate split and canonical sector names) are memoized; one per-step pass replaced three. The memo is private to one calculation (one `build_lab_package` or `build_selection_sections` call): its key is the complete input including dictionary order, every caller receives its own copy, and it is discarded when the calculation ends — nothing is shared between sessions, refreshes or evidence versions, so evidence freshness, session isolation and snapshot consistency are unaffected, and no provider request is made.

What was not done, and why: **lazy calculation** of the diagnostic sections (historical-weighting sensitivity, weighting audit, distribution sensitivity are about 35% of the build) would move the cost to the first expansion or export and make an export depend on a calculation that may not have run, against the immutable-snapshot rule; **process-level parallelism** would roughly divide the time by the core count but adds worker lifecycle, memory and Windows start-up risk for a local single-owner tool. Both remain possible future work; the application was not redesigned to reach a target.

## 14. rc2 corrections after the independent export audit

An independent review of the five-strategy acceptance report and its 20 exported CSV files found the discrepancies below. Each was first **reproduced** from the private acceptance inputs, then corrected, then re-checked against a calculation that does not share the code under test. **No calculated ending value, annual income, stress result or reconciliation figure changed**: the main projection cells, all 780 stress-comparison rows and all 300 holding-reconciliation rows are identical to the rc1 output (largest difference 0), and no saved snapshot was invalidated (the input and calculation fingerprints of the acceptance are unchanged). The defects were in presentation, labelling and one validation harness.

| # | Finding | Root cause | Correction | Financial impact |
| --- | --- | --- | --- | --- |
| 1 | Every ESPP employer-concentration threshold read "not reached", although the same rows had ending exposure of 5% to 25%+ | The engine stored first-crossing years under `'%g'` keys (`'5'`) while the Markdown and CSV looked them up with `str(5.0)` (`'5.0'`); every lookup missed and fell through to "not reached". The rc1 test repeated the same fallback, so it could not fail. | One canonical key function and one outcome function (`threshold_key`, `threshold_outcome`) used by every consumer; three distinct answers (reached in year N / not reached within the horizon / unavailable); first crossings are never forgotten after exposure declines; peak exposure and peak year added | none (the engine's numbers were right); 90 audited rows now show their crossings |
| 2 | Contradictory hypothetical-fund expense ratios (0.0003 in the CSV, 0.03% in the table, 3.00% in the narrative) | The application stores a **fraction** (0.0003) and converts the provider's percent exactly once (`ticker_profile`); the CSV exported the bare fraction without naming its unit; the narrative came from the **private acceptance builder**, which read the raw provider percent (0.03) from its retrieval log and multiplied it by 100 again | one canonical unit (`lab_hypothetical.EXPENSE_RATIO_UNIT`), one conversion for display (`expense_ratio_percent`, `expense_ratio_text`), CSV columns `expense_ratio_fraction` and `expense_ratio_percent`, `expense_ratio_unit` recorded with each retrieved record | **presentation only**: no calculation reads the expense ratio, and none may subtract it again because fund costs are already inside the historical prices and total returns the projections use |
| 3 | `exported_at_utc` 40+ hours before `calculated_at_utc` | A hard-coded `2026-12-28T00:00:00Z` in the **private acceptance builder** (a frozen-clock harness). Production exports use the real clock (`lab_snapshot.utc_now()` at export time; a test asserts it and forbids a literal timestamp). | The builder uses the same clock; exports now carry `market_evidence_cutoff`, `timestamp_check` and a `clock_note`; an impossible order is reported, never rewritten; `inputs_captured_at` is taken when the calculation starts, so it differs from `calculated_at` by the calculation time | none |
| 4 | "Calculation fingerprint" used for the input fingerprint in the acceptance report | The two are intentionally different (section 7); the private report labelled the input fingerprint as the calculation fingerprint | Labels corrected; both fingerprints and what each includes and excludes are stated in the snapshot CSV, the Markdown provenance block and the on-screen line; computation unchanged | none; no snapshot invalidated |
| 5 | The 20-year per-security column summed to the regular deposits only and the employer row showed zero although ESPP payroll bought its shares | `holdings_detail.deposited` is a per-security ledger of regular deposits; ESPP payroll is bookkept on the employer's lots and as pending cash, with no per-security contribution field | explicit regular / ESPP-payroll / total columns, the discount benefit on its own line, a per-security ledger error and the **projection bridge** (section 5.5) | none: employee contributions were always right in the main projection (regular + ESPP payroll); the discount benefit is not counted as a contribution anywhere |
| 6 | Sell-all rows still showed employer exposure (a fraction of one percent) | Not a defect (see also item 8): the lot bought in the **final** pay period is still owned at the end date because its scheduled sale is the next period; payroll cash awaiting purchase was already excluded from owned stock | owned value, lot value awaiting disposition, value scheduled for sale, pending payroll cash and the economic exposure including pending payroll are separate columns, with an explanation in the ESPP section (section 5.5) | none |
| 7 | Evidence limitation (no independently verified issuer evidence) not stated everywhere | Vocabulary overstated ("Verified issuer evidence", "independently verified") what a recorded review is | section 6: new vocabulary, `evidence_limitation` in the Lab, interpretation, limitations list and exports; extreme-yield warnings unchanged | none; no assumption changed |
| 8 | (rc3) `employer_value_in_lots_awaiting_scheduled_sale` equalled the owned value in all 30 retain-all rows | Classification defect in the report field: it counted every lot whose `sold` flag was unset, and that flag is only set by a scheduled sale | fields split into lot awaiting disposition, scheduled for sale and retained (table in section 5.5); retain-all shows 0 scheduled; 50% retention exposes the whole lot and the half to be sold | none (all 83,598 numeric leaves identical) |

Additional rc2 changes: skipped pay periods stated for every pause scenario (section 5.3); calculation reuse for unchanged inputs (sections 12 and 13, the "idle recalculation" finding).

**Verification that does not rely on the code under test.** (a) Every ESPP projection of the acceptance (80 projections: 5 strategies, the evidence-based and equal-total-return assumption sets, 8 ESPP policies) was re-run through the test suite's reference model, which never imports the production engine, patched only to record the employer share of wealth after each of the 520 pay periods: all 400 first-crossing cells, the path peaks and the ending exposure at every horizon agree, and all 1,200 cells of `espp_by_strategy.csv` agree with that ledger (114 crossings in total). (b) `tests/test_v238_rc2.py` repeats this on synthetic data with a ledger written inside the test, including a sell-all path that crosses a level and falls back below it, and rejects impossible combinations (ending exposure above a threshold that is "not reached", a first crossing before a lower threshold's, a peak below a reached threshold, an export earlier than its calculation, a recorded review without its elements). (c) The contribution bridge identities are checked per strategy and horizon, and regular and payroll deposits are restated from closed-form arithmetic. Agreement of two exports produced by the same calculation is not used as evidence.

### Remaining limitations and assumptions (rc2)

* The application cannot authenticate a second-party reviewer or read a cited document; a recorded review is a record, not a verification.
* The 3-month pause is six whole pay periods (6.5 rounded half to even); this is a documented approximation, unchanged.
* After the reuse change an idle rebuild still prepares the page's inputs twice (about 1.7 s in the harness) and shows the Lab's "Preparing" notice for that time.
* Calculation reuse is per browser session and in memory only; a restart or a new day recalculates.
* A sell-all ESPP row shows the final period's purchase until the next scheduled sale; this follows from selling in the period after each purchase.
* The AI request payload was not changed (section 6).
