# v2.3.7 Strategy Lab consistency and presentation corrections: technical notes (release; verified first as v2.3.7-rc1; baseline v2.3.6)

## What was wrong (root causes)
1. **Projection method consistency.** `build_lab_package` calculated the main comparison for every method and scenario, but the stress tests, ESPP comparison,
   strategy-gap drivers, holding reconciliation, distribution sensitivity and the application interpretation were calculated ONCE, for the method saved in the lab
   settings when the report was generated (the settings default is `uniform`; the on-screen selector was never saved). The page selector only re-rendered the main
   comparison, chart, sector table and ledger, so choosing "Evidence-based" left the stress tests on "Uniform assumptions". Reproduced on unmodified v2.3.6 with a
   disposable copy of captured production evidence: the Evidence-based, Moderate, 20-year stress baseline differed from the main comparison (about +4% value, -24% income) because it used "Uniform assumptions". Two smaller defects of the same kind: the stress ledger ignored the saved evidence policy,
   and `application_interpretation`, the ESPP "uniform" lens and the gap explainer hard-coded the uniform method (and the Moderate scenario).
2. **Largest sector.** `scenario_engine.sector_exposure` keyed direct holdings by their stored label (`Real Estate`) and fund look-through by the provider identifier
   (`realestate`, `financial_services`, ...): different dictionary keys, so a sector held directly and inside funds was never added together and `top_sector` ranked the
   separate keys. `real_estate_split` already normalised names, which is why the page showed a largest sector equal to the direct real-estate share alone, next to a separate real-estate-inside-funds figure.
   Provider weights that sum to slightly more than 100% (rounding) also left a reconciliation difference of a few dollars.
3. **Distribution sensitivity labels** were the internal variant keys and strategy letters ("A (A)", "D-GOOD (C)", rankings such as `ACB`).
4. **Presentation.** Rounded negative zero printed as `-0.0%`; a stressed path that finished above the baseline was reported as "No impact"; the active method and
   scenario were not shown above each calculation section; assumption warnings were only in the CSV/ledger data.

## The selection model (`lab_selection.py`)
A selection is `(method, scenario, distribution treatment)`: method `uniform | evidence_based | user | equal_total_return`, scenario `Conservative | Moderate | Optimistic`,
treatment `reinvest | retain` (the scenario's growth values are never altered; `retain` only switches off reinvestment and keeps distributions as cash).
The selection is saved in `data/strategy_lab_settings.json` (`method`, `scenario`, `distribution_treatment`; never Holdings, contributions or the Investor Profile), so a reload, a restart
and every export use the same one.

`strategy_lab_report.build_selection_sections(...)` calculates everything that depends on the selection for ONE selection, through `strategy_lab_audit.prepare`, the same
assumption resolution the main comparison uses (same policy, user assumptions, employer assumption and reference yield): stress tests, ESPP comparison (selected-method
lens plus the equal-total-return lens, labelled as a diagnostic), gap drivers, holding reconciliation, distribution sensitivity, weighting audit.
`build_lab_package` calls it for the saved selection; the page calls it (local worker, about 7 s) when the owner changes method or scenario and merges the result with
`merge_selection`, which also regenerates the interpretation and the baseline check.

`report['consistency']` checks every stress-test unstressed baseline against the main comparison (same strategy, method, scenario, horizon, treatment) to the cent and is
shown in the stress section. A requested method that cannot be calculated (user assumptions not saved) falls back to uniform **visibly** (`selection.fallback_reason`).

### Never stale
While a selection is being recalculated the dependent sections are removed and replaced by a notice (`lab-dependents-pending`); results are cached per selection and
evidence/assumption/allocation/ESPP fingerprint; a changed treatment (which changes the main comparison itself) or any editor save rebuilds the whole report. A saved AI
assessment (no calculation context) shows the dependent sections only for the selection they were calculated for and says so otherwise. No section makes a Yahoo, SEC or AI
request; evidence is only ever refreshed by the existing manual button.

### Explicit diagnostics (may use another method, always labelled)
Historical-weighting sensitivity and the weighting audit (always evidence-based), the equal-total-return ESPP lens and the "Equal total return diagnostic" gap row, and
`current_strategy_baseline` (the uniform Moderate 20-year baseline sent in the AI request; unchanged on purpose: it is part of the AI request fingerprint and is labelled
"Moderate uniform growth").

## Sector model (`sector_taxonomy.py`)
`canonical_sector` maps equivalent spellings and provider/GICS names to one canonical name (Real Estate/realestate/real_estate/REIT, Financials/financial_services,
Health Care/healthcare, Information Technology/technology, Materials/basic_materials, Consumer Discretionary/consumer_cyclical, Consumer Staples/consumer_defensive, ...);
unknown labels are kept as written. `fund_fractions` sums equivalent names per fund and scales a provider total above 100% back to 100% (a shortfall stays visible as
unresolved). `top_sector` ranks only economic sectors (not "Unclassified direct sector", unresolved fund exposure or cash), and reports whether unknown exposure is at least
as large as the lead (`top_sector_ranking_uncertain`), which the table states. Employer stock counts in its economic sector (`employer_exposure_pct` stays separate); the
v2.3.5 strategy comparison (`portfolio_strategy.sector_weights`) uses the same rules and no longer invents an "Employer stock" sector. Sector tables reconcile to portfolio value
(`sector_reconciliation_error`), calculated from unrounded values.

## Presentation
- Distribution sensitivity: columns Scenario and Investment strategy; names are generated from the variant's parameters ("Baseline", "Constant yield sensitivity",
  "High-yield distributions reduced N%", "<TICKER> distribution reduced N%", "No dividend reinvestment") and strategies are "Current contributions", "AI-recommended",
  "User-defined alternative"; rankings read "A > B > C" in words. Variant keys, strategy ids and the raw ranking strings stay in the data and the CSV.
- `portfolio_strategy_presentation.money/pct/signed_*` and `display_formatting.percent_*` never print a rounded negative zero.
- A stress path above the unstressed baseline is "Favorable: above the unstressed baseline", not "No impact".
- Every dependent section starts with "Methodology: ... Scenario: ... Distributions: ...", in the page and in the Markdown export; the CSV files carry
  `selected_assumption_set/scenario/distribution_treatment` columns; assumption warnings and unavailable-evidence fallbacks are listed under the ledger and counted in a visible line.

## Release-candidate safeguards
**Evidence policy.** `evidence_policy` (`history_weight`: null/default years/20 capped at 50%, or a fixed 0..1; `cut_policy`: `cap_zero_recent` | `cap_zero_any` | `none`) is read by the evidence-based
resolver, the weighting audit and the sensitivity variants, and it changes evidence-based results (and therefore the stress tests, ESPP lens, gap drivers, reconciliation and exports under that method).
Through 2.3.6 `lab_settings.validate` silently dropped it, so a hand-edited value had no effect before or after a restart and the code paths reading it were unreachable. It is now an advanced,
file-only setting (no editor), validated (unknown fields, out-of-range weights and unknown rules are rejected, never repaired), persisted in `data/strategy_lab_settings.json` (the same single
file; the 2.3.6 and earlier files load unchanged and nothing is lost), part of the recalculation fingerprint, and stated on every view and export whenever it is not the default
(`Non-default evidence policy ...`, plus a `selected_evidence_policy` column in the CSV files). The harness test file is named `lab_settings.json` only because the test harness overrides the path.

**Recalculation and cache safety.** Selection changes are handled by a token (the newest selection wins; an older finished calculation is cached for its own inputs but never displayed),
one in-flight calculation per (inputs fingerprint, selection), a fingerprint check on every returned result and every cached view (inputs, evidence, allocation, ESPP options, policy,
user assumptions, stress configuration and holding values/income: a result computed for other inputs is discarded and the page rebuilds from the current ones), a Retry button after a failure,
and a re-read of the settings file before the selection is committed (so two sessions cannot overwrite each other's allocations). The displayed selection of a session is also what that
session exports. The fingerprint deliberately excludes the selection (method, scenario, treatment), which only chooses which cached view is shown.

**Sector-weight safeguards** (`sector_taxonomy.assess_fund_weights`). A provider total up to 100.1% is rounding: scaled to 100% and disclosed. Anything above, any negative, non-finite,
boolean or non-numeric weight, and missing weights make the fund's weights invalid: nothing is repaired, the whole fund stays unresolved exposure, and the sector table lists the issue.
A shortfall below 100% remains visible as unresolved exposure. Aliases are summed first and the total is validated as one.

## Export snapshot consistency (`lab_snapshot.py`)
**Root cause.** The 2.3.7-rc1 export (`nicegui_app/main.py`) re-read the live portfolio inputs and rebuilt the Strategy Lab package, while the page used the snapshot prepared when it was calculated. A background market refresh, a stored-evidence change or another session's saved
allocation / ESPP settings therefore made a download differ from the page the owner reviewed.

**Correction.** `build_lab_package` records `report['snapshot']` (schema `strategy-lab-snapshot-1`): holdings with prices and values, contribution amounts of every strategy, the settings used (method, scenario, treatment, evidence policy, user assumptions, user amounts, ESPP options,
stress configuration), the stored evidence with retrieval stamps and the fund sector weights. The Strategy Lab UI publishes, per session, an `ExportState` (`ready` with the completed view, `pending`, `failed`, `unavailable`, or none). Exports use only that view:
`lab_snapshot.calculation_fingerprint` (selection + input fingerprint) and the calculation time appear in the Markdown header, the JSON `calculation_snapshot`, three extra CSV columns and `calculation_snapshot.csv` in the ZIP; the page shows the same line (`lab-snapshot`).
Markdown and JSON also compare the snapshot with the live portfolio (holdings, share counts, prices/values, contribution budget) and state the differences. Pending: the export waits (up to two minutes). Failed / unavailable: the Strategy Lab part is withheld with the reason
(CSV and ZIP are not produced); an older result is never substituted. No state (nothing calculated in this session, e.g. after a reload): a calculation is made from the live inputs and labelled `calculated at export time`, with its inputs listed; each file is calculated separately
(same fingerprint, own timestamp). Live (non-Lab) export content is unchanged. No export makes a provider request.

Revisiting the Analysis tab after a market refresh, an evidence change or another session's saved settings recalculates visibly (a new fingerprint is shown) and later exports follow the new calculation.

## Tests
`tests/test_v237_export_snapshot.py` (immutability of the captured inputs, fingerprints, numerical equality of the CSV, ZIP, JSON and Markdown with the displayed values after price, evidence, allocation and ESPP changes, methodology switching, the export state) and the `exportsSuite` section of `tests/browser_v237.cjs`
(real downloads compared number by number with the page: price change, evidence change, another session's allocation and ESPP changes, export during recalculation, after a failure and recovery, after a methodology switch, after a reload, and with no earlier calculation). `tests/test_v237_consistency.py`, `test_v237_sector.py`, `test_v237_presentation.py`, `test_v237_rc_safeguards.py` and `tests/browser_v237.cjs` (with `tests/v237_harness.py`).
