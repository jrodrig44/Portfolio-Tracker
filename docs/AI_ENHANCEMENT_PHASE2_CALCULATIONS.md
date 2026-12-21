# Phase 2 deterministic financial calculations

Version 2.3.0 remains under development. These are local hypothetical analytics, separate from existing financial outputs, Health scoring and the linear Snowball Tracker. They generate no recommendations and execute no purchases.

## Services and inputs

- `portfolio_stress.stress_tests(rows, profile, as_of=..., snapshot=..., lookthrough=...)`
- `portfolio_projection.projections(rows, profile, scenarios=..., purchase_frequency=..., as_of=..., snapshot=...)`
- `portfolio_allocation.validate_allocation(rows, profile, proposed, mode='dollars'|'percent', ...)`
- `portfolio_financial_calculations.build_financial_calculations(...)` connects resolved local report data to these pure services; `compact_calculations(...)` prepares the AI supplement.
- `financial_calculation_common` supplies finite-number handling, snapshot references, dated-evidence checks and common metadata.

No service imports a provider or writes a database. The report adapter reads the existing resolved frame and saved profile supplied by the shared export builder. It reuses `beneficial_metrics_frame` for reconciled economic exposure and `reliable_per_share_dividend` for per-share input precedence. Merrill custody and external Equate holdings are counted once. Incomplete combined cost basis withholds full-portfolio yield on cost.

Rows use ticker, current shares/price, market value, annual dividend income, cost basis, asset type and optional typed evidence. Missing inputs remain `null`; an imputed display zero is not accepted as a verified price or dividend suspension. Explicit source zero dividends remain valid zero income. Closed positions follow existing positive-share eligibility.

The saved profile supplies regular biweekly budget, ESPP biweekly payroll, discount percentage, employer ticker and investment horizon. No personal defaults or new configuration store are introduced. Missing saved contribution settings make affected comparisons unavailable; they are not replaced by personal literals. Existing authoritative ESPP purchase-frequency settings are reused (holding months first, then existing export assumption).

## Independent stress scenarios

| Scenario | Method |
| --- | --- |
| Correction / bear / severe decline | Uniform eligible invested-value shock of -10% / -20% / -35% |
| Employer decline | -30% to the configured direct employer position, plus separately disclosed verified fund slices |
| Dividend reduction | -15% to eligible annual dividend/distribution income; prices unchanged |
| Rates up / down | +0.02 / -0.02 absolute yield change; verified modified-duration approximation for supported fixed income |

Cash/cash-equivalent rows and explicitly `stress_excluded` rows are outside uniform price shocks. This is a uniform **hypothesis**, not a claim that all asset classes historically respond identically. Price declines do not reduce dividend payments. The dividend-only shock does not reduce market values.

For original value `V`, shock `s` and original annual income `I`:

```text
new market value = V × (1+s)                 [price scenario]
new annual income = I × (1+s)                [income scenario]
monthly income impact = (new income-I)/12
value change = new value-V
value change percentage = (new value-V)/V ×100
recovery required = max(0, V/new value-1) ×100
new yield = new annual income/new portfolio value ×100
new yield on cost = new annual income/complete known basis ×100
```

Recovery and yields with zero denominators are unavailable, not infinite or invented percentages. Capital and income weights are recomputed from their corresponding scenario values. Holdings retain their individual impacts, including duplicate custody lots; concentration aggregates a ticker's lots.

Modified duration uses `price change fraction = -modified_duration × yield_change`. It is a first-order approximation without convexity/spread/default/behavioral effects. No duration, REIT response or equity rate sensitivity is invented. Missing/expired/unverified duration produces explicit missing-input records; a partial bond estimate has `projected_portfolio_value=null` when other invested holdings have no modeled sensitivity. `modeled_value_change` remains available for the supported subset. Cash is outside that denominator.

Typed cached evidence is supplied in `external_context.calculation_evidence`:

```text
durations: {TICKER: {value, measure: "modified_duration", status: "Verified",
                     source, as_of, valid_until}}
employer_lookthrough: [{fund_ticker, employer_ticker, weight [fraction],
                        security_id [ISIN:/CUSIP:], identity_verified: true,
                        status: "Verified", source, as_of, valid_until}]
```

These records must already come from the trusted local validation/identity layer; AI prose and raw field labels are not proof. The adapter does not retrieve or promote new evidence. Source dates must cover the calculation date. Ordinary sector weights cannot establish security-level employer ownership. Conflicting/duplicate fund weight records are not summed. Direct employer positions and indirect fund slices stay separate; the slice is never added to portfolio assets. Missing fund coverage makes the employer result partial, with unresolved fund tickers disclosed. The standard metrics schema provides no verified duration, so insufficient-data rate results are expected until appropriate cached evidence is supplied.

## Separate capital/dividend projection engine

The legacy expected-return projection is preserved. Its input does not separate capital growth from dividend returns, so Phase 2 does **not** add dividend yield to that input. The new engine instead uses explicitly distinct assumptions, centralized in `portfolio_projection.SCENARIOS`:

| Hypothetical scenario | Capital appreciation/year | Dividend-per-share growth/year | Inflation/year |
| --- | ---: | ---: | ---: |
| Conservative | 2% | 1% | 2.5% |
| Moderate | 4% | 3% | 2.5% |
| Optimistic | 6% | 5% | 2.5% |

These are generic illustrative inputs, not observed history, forecasts or guaranteed returns. Default reinvestment is enabled, contribution growth is zero, and non-reinvested dividends are retained as non-interest-bearing cash. Callers can provide validated `ProjectionAssumptions` or report-level `external_context.projection_assumptions` overrides. Report overrides merge with the standard scenarios rather than deleting them. Rates are fractions, finite within the supported -0.5 to +0.5 annual range. Invalid settings produce an invalid-input calculation without suppressing the core financial report. No additional settings database or competing saved contribution fields are created.

Supported horizons are 1, 3, 5, 10, 15, 20 years plus the configured whole-year investor horizon (1–100), deduplicated and sorted.

Two invested sleeves (regular portfolio and configured employer) plus cash are simulated over **26 end-pay-period steps per year**. This is an aggregate hypothetical allocation, not a recommendation to trade individual holdings. Initial sleeve yields come only from complete supplied income/value inputs. Cash receives no equity growth or interest. Fees, taxes, realized trading, employer benefits, lookbacks, variable payout policy changes and investment-specific return forecasts are outside the model.

For effective annual capital growth `a` and dividend growth `g`:

```text
capital factor per period = (1+a)^(1/26)
dividend-per-share growth factor per period = (1+g)^(1/26)
```

Each period first applies capital appreciation to existing invested value and dividend growth to its annual income run rate. Cash dividends are then `current annual income/26`. Reinvested dividends buy the same sleeve; otherwise they are retained as cash or explicitly withdrawn. End-period regular contributions buy the regular sleeve. New purchases earn no earlier dividends or capital growth.

New share income uses the starting sleeve yield adjusted by the ratio of dividend growth to price growth at that purchase step. This keeps dividend growth distinct from portfolio price appreciation: new capital buys shares at the modeled current price, while existing shares' income follows dividend-per-share growth. Missing purchase yield makes future income unavailable rather than zero. Ending value that depends on unavailable dividends is withheld; a clearly labeled known subtotal may remain.

ESPP payroll accumulates separately as cash. Purchases happen on the first pay period reaching the configured 3/6/12-month boundary (six months is exactly periods 13 and 26; quarterly boundaries may land at periods 7/13/20/26). Pending payroll is included once in portfolio cash and earns no modeled interest. At each purchase:

```text
purchase-date market value = employee payroll cash/(1-discount fraction)
discount benefit = purchase-date market value-employee payroll cash
```

Only purchased payroll earns the discount benefit. The new shares earn appreciation/dividends only afterward. No lookback, extra employer benefit or tax treatment is assumed. A 100% discount is invalid for an enabled ESPP stream; it does not trigger division by zero or change legacy profile validation. Historical ESPP reconciliation remains untouched.

Contribution growth, if explicitly supplied, increases each stream once at the start of a modeled year, not every pay period.

Every horizon reconciles:

```text
ending portfolio value = starting value
                       + regular contributions
                       + ESPP employee contributions
                       + ESPP discount benefit
                       + investment capital appreciation
                       + all dividends generated
                       - dividends withdrawn
```

Reinvested dividends are a **subset** of dividends generated, not a second return added to this identity. Retained cash dividends and pending ESPP payroll are assets already included in ending value. Existing portfolio value is not counted as a contribution. Local outputs retain floating-point calculation precision and report reconciliation residuals; cent rounding is presentation-only except for the allocation budget validator.

Real value and real annual income equal their nominal amounts divided by `(1+inflation)^years`, using the same inflation assumption and horizon. Projected annual income is a run rate at the horizon, separate from cumulative generated dividends.

Five comparisons share these assumptions: no further contributions, regular only, regular+ESPP, combined with reinvestment, and combined without reinvestment. The regular+ESPP and combined-without-reinvestment cases intentionally reference the same no-reinvestment ledger. Incremental regular/ESPP/reinvestment effects compare like-for-like ending values; comparison metadata identifies enabled streams and dividend treatment.

## Income milestones and allocation validation

The new income milestones are $1,200 / $3,000 / $6,000 / $12,000 / $18,000 / $24,000 / $36,000 / $60,000 annually (each divided by 12 monthly). They use the **new compounded ledger**, not Snowball. The first modeled pay-period crossing supplies estimated time/date/value and regular/ESPP contributions. Dates use the supplied as-of date plus modeled years at 365.2425 days/year, rounded to a day; they are approximate scenario dates, not actual payroll calendars.

Already-achieved targets use the current date and zero new contributions. Missing data, negative growth, zero income/contributions and targets not reached within the maximum horizon never acquire fabricated future dates. Remaining income and progress use current supplied income; progress is capped at 100%.

The allocation validator accepts a proposed **single biweekly regular-budget purchase**, not a generated recommendation. It rejects negative/nonfinite/oversized values, duplicate/unknown/ambiguous tickers, and employer/ESPP inclusion unless explicitly allowed. Missing price/dividend inputs prevent full verification. Dollar allocations round half-up to cents; percentage totals must equal 100 and cent amounts use largest-remainder rounding with deterministic ticker tie-breaking. Zero budgets are supported. Under/over-allocation returns the signed remaining amount and is not verified.

Incremental annual income is `allocated dollars/current price × current annual dividend per share`. Revised capital and income weights include the proposed purchase only. `verified` describes budget and supplied-input arithmetic, **not** independent market-source authenticity/freshness. No order, recommendation, holdings update or brokerage operation occurs.

## Metadata, reports and bounded AI context

Results expose methodology, assumptions, local input source, timestamp, snapshot input reference, availability/freshness, coverage, missing inputs, limitations and status (`Calculated`, `Partially calculated`, `Insufficient data`, `Not applicable`, `Invalid input`). Quote freshness is explicitly snapshot-bound/unknown unless dated evidence establishes it; arithmetic does not imply current market-source verification. Status and coverage have different meanings: a complete price snapshot can still have insufficient rate sensitivity or incomplete fund ownership.

Comprehensive JSON stores `financial_calculations` with stress tests, long-term ledgers/assumptions, contribution comparisons, ESPP projections and income milestones. Markdown exposes corresponding sections. Immutable analysis snapshots capture the package before legacy history removal; assumption configuration participates in freshness fingerprints. Existing financial values are not overwritten.

The Phase 1 `deterministic_financials` enrichment section sends compact, six-decimal numerical summaries and status/coverage. Full stress holdings, ledgers, provenance and missing-input inventories remain local. Truncated inventories report their full counts and point to the local details. Optional section reductions remain explicitly inventoried by Phase 1; holdings/profile remain critical and are never trimmed to fit. The existing 120,000-character complete-prompt guard, final privacy sanitation, provider/model, response/evidence contracts, manual-only execution and duplicate admission remain unchanged.

NiceGUI snapshot freshness work runs in its existing I/O worker mechanism. Async initial AI-view construction is serialized so concurrent clicks cannot duplicate controls. No market/supplemental worker, production flag, cache policy, launcher or scheduler was changed. Streamlit uses the same shared report builder.

## Validation and performance

See [audit](AI_ENHANCEMENT_PHASE2_AUDIT.md), [completion report](AI_ENHANCEMENT_PHASE2_COMPLETION.md) and [synthetic benchmark artifact](AI_ENHANCEMENT_PHASE2_BENCHMARK.json). The tests use independent numerical reference values and ledger identities, not a second call to the production formula as the sole oracle.

Run `python -m tests.benchmark_enhancement2` for synthetic 11/40/100 holdings, 5,000 history rows, missing inputs and incomplete look-through. It uses mocked providers and blocked real HTTP, measures local engine/report time, context size and complete assembled prompt size, and pairs each case with the same fixture excluding Phase 2. Timings are observations on this machine, not service-level guarantees or AI credit estimates.
