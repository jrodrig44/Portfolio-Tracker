# v2.3.6 Strategy Lab: technical notes (release; rollback target v2.3.5)

> **v2.3.7 update:** the stress tests, ESPP comparison, gap drivers, reconciliation, distribution sensitivity and interpretation now follow the single selected method, scenario and distribution treatment (they were previously calculated once for the saved method), and sector names are normalised. See `docs/V237_STRATEGY_LAB_CONSISTENCY.md`.

> **v2.3.8 correction:** the "Contributions paused" stress scenarios described here did not pause the ESPP payroll in 2.3.6 and 2.3.7 although they were labelled "regular and ESPP deposits both pause". 2.3.8 fixes this, adds regular-only and ESPP-only pauses, and ranks all strategies per stress scenario; see `docs/V238_STRATEGY_LAB_AND_RESEARCH.md`.

## Modules
| Module | Role |
|---|---|
| `scenario_engine.py` | Deterministic engine: 26 periods/year, per-security price index and distribution per unit, lots, events, reconciliation. |
| `security_evidence.py` | Security classification, price/distribution history summaries, freshness (45 days), credibility weight, atomic JSON store, manual Yahoo loader. |
| `strategy_lab.py` | Assumption resolution (uniform / evidence-based / user), strategy inputs, alternative validation, `run_lab`. |
| `strategy_stress.py` | Stress definitions and runs, ESPP policies, gap explainer. |
| `dividend_sustainability.py` | Type-specific sustainability review. |
| `lab_settings.py` | Persisted user alternative, assumptions, stress/ESPP options (`data/strategy_lab_settings.json`). |
| `strategy_lab_report.py`, `strategy_lab_presentation.py` | Package builder; Markdown/chart/CSV/JSON presentation; contradiction detector. |
| `nicegui_app/strategy_lab_ui.py` | Read-only views and editors. |

## Formulas
- Per period: `price_i *= 1 + g_i/26`; `dist_i *= 1 + dg_i/26` (per-unit distribution per period = annual/26); gain = units x price change; distributions on units held at the start of the period (reinvested at the period price, retained or withdrawn); scheduled ESPP sales after the hold; deposits last (regular contribution at price, ESPP payroll at payroll/(1-discount)).
- Total return `tr` given by the user becomes price growth `tr - yield`.
- Evidence-based: `assumption = scenario + w * (observed - scenario)`, `w = min(0.5, years/20)`, only for fields with at least 3 complete years (price: unadjusted close CAGR; distribution: calendar-year distribution CAGR). A recorded reduction above 5% caps distribution growth at 0.
- Reconciliation: ending = start + regular + ESPP payroll + discount benefit + gain + distributions - withdrawn - sale costs (must match to the cent).

## Data sources
Saved holdings, contributions and Investor Profile; verified employer security evidence; stored fund look-through weights; the latest saved AI recommendation rows (only when verified); optional stored evidence (manual Yahoo retrieval). No AI request, SEC request or market request is made by calculating the Lab.

## Safeguards
- The alternative allocation is validated (cents, non-negative, eligible securities, total <= saved budget) and stored only in the lab settings file.
- Unsaved Lab edits register with the v2.3.3 interaction guard (one token per editor instance) so a refresh never rebuilds the editor.
- Stored AI responses are never rewritten; the sidecar is computed after the validated response.

## Limitations
Hypothetical, not forecasts; taxes, ESPP eligibility rules, transaction costs and sale restrictions are not assumed unless entered; fixed-rate bond funds respond to rates only with a user-supplied duration; evidence-based equals uniform until history is refreshed.

## Rollback
No database change. Check out `v2.3.5`; the two new `data/*.json` files are ignored by 2.3.5.

## Methodology audit (v2.3.6 verification)

**The 50% ceiling.** "History never moves an assumption more than 50% of the way from the scenario value, with weight years/20" is an APPLICATION modelling
assumption. It borrows the idea of credibility weighting / shrinkage (a blend of a prior and an observed estimate, weight growing with the amount of
data) from actuarial and Bayesian practice, but the specific ceiling (50%) and divisor (20 years) are not a documented financial standard and have no
empirical calibration here. The application therefore (a) says so in the methodology panel and exports, (b) shows a 0/25/50/75/100% sensitivity table
as explicitly labelled sensitivity scenarios, and (c) never treats history as an expectation.

**Distribution cuts.** A reduction of more than 5% in timing-normalised calendar-year distributions within the last three complete years sets the
history-implied growth to 0% BEFORE weighting (so 0% weighting is exactly the uniform value). It does not claim growth stays at zero; policies
`cap_zero_any` and `none` are available as sensitivities. Older cuts are reported, not applied.

**Fund types.** Distribution growth from history is not used for bond, floating-rate and covered-call funds because their payouts follow interest rates or
option premiums; the observation is shown and the scenario value is kept (labelled uniform fallback).

**Equal-total-return diagnostic.** The first diagnostic added price growth and yield arithmetically and left about 5% of the original value gap. The
residual is compounding: distributions are reinvested 26 times a year, which adds about yield^2/2 a year, more for high yields.
The default diagnostic now equalises the EFFECTIVE annual total return, after which identical dollars end with identical value (verified to the cent); only
income and its composition differ. The arithmetic variant remains available (`mode='arithmetic'`).

**Evidence normalisation.** Annual distributions are timing-normalised when a regular payer shows one payment more or fewer than usual (an ex-date crossing
a year boundary); larger differences are never smoothed. Growth is the log-linear trend over all complete years. Windows (1/3/5/10 years) are computed
only where the retrieved prices cover them. Price growth uses the unadjusted close and total return is derived by adding distributions on their payment
dates; derived total return agrees with adjusted-close total return within 0.03 points for every security checked.

## Final calculation audit (v2.3.6 pre-release)

- **Per-holding reconciliation.** Every snapshot carries a `holdings_detail` block (price index, distribution index, units, deposits, reinvested distributions, value, income, starting and ending yield, shares of value and income). `strategy_lab_audit.holding_reconciliation` scales it to the captured price and shares. A security without a regular contribution can never receive a deposit; the block reconciles to the portfolio totals and is tested.
- **Rising yields.** Yield at a date = distribution per share / price, so distributions that grow faster than (or fall more slowly than) the price make the modelled yield rise every year. That is mathematically valid and economically questionable. The resolver adds a visible warning (starting, year-10 and year-20 yield, the highest trailing yield in the retrieved history, and whether the distribution growth is a uniform fallback while the price growth is from history). Nothing is capped or replaced.
- **Total-return check.** The modelled total return (price growth plus today's yield) is compared with the total return the stored history produced; a gap above five points is warned.
- **Weighting audit.** Coverage, applied weights, raw and adjusted observations and final growth per security, plus an exact reconciliation of the default weighting against a fixed 50% (securities are independent in the engine, so the per-security effects add up with no interaction). The 50% ceiling is an application-specific modelling assumption.
- **Distribution sensitivity.** Variants A to E (existing; distribution growth matched to price growth where the yield rises; permanent 25% and 50% reductions for holdings at or above the high-yield threshold; no reinvestment with distributions kept as cash and counted in total wealth) are run for every strategy. They are sensitivity tests, never predictions.
- **Recovery.** `Recovered` means back at the unstressed baseline and staying there. A temporary touch is reported with the years at which it touched and fell below again. Four measures are kept apart: baseline value, baseline income, the portfolio's own pre-shock value including later deposits, and the same excluding deposits (plus pre-shock income).
- **Concentration.** Largest and top-three holdings are shares of market value; largest and top-three income sources are shares of annual income. Both are shown, with unambiguous labels.
- **Single-security cuts.** Besides the joint 25% and 50% reductions, the sensitivity runs a permanent 50% reduction for each high-yield holding separately. A conclusion about what happens "if either holding is cut" must come from the single-security variants, never from the joint one.
- **Refresh placeholders.** A section that is stale when its tab is opened shows "this section will refresh when opened" and renders on its own; `browser_v236` slows the refresh and the section build (`--market-delay`, `--render-delay`, `/test-mode/slow/on`), selects the tab once and requires real content within a bounded time, with no re-selection, and then requires a second background refresh to keep working.
