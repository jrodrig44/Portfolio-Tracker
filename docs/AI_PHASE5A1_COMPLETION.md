# Phase 5A.1 financial evidence validation corrections

2026-12-17. Version **2.3.0 under development**. Reviewed baseline `d9061267d98c2c8b4def54e097b133918cf5f967`. Changes are uncommitted. Phase 5B/5C, production activation and calculation overrides remain outside this change.

## 1–3. Reproduction, root causes and corrections

The three requested regression tests were written and executed before implementation: all failed. Negative annual dividend -4.20 and volatility -10 were Verified; annual dividend 4.20 with historical_growth was Verified. An offline loader executes the actual reviewed Git version and also confirms **all three produced correction_candidate=true** against differing otherwise matching records. Corrected results are Rejected, Rejected and Unsupported respectively. See [reproduction and timing data](AI_PHASE5A1_VALIDATION_BENCHMARK.json) and `tests/benchmark_phase5a1_validation.py`.

The original verifier applied nonnegative checks to an incomplete hand-picked list. Global convention membership authorized unrelated measurements. compare() trusted persisted Verified status and used generic tolerances; annualization/overlap also trusted saved status. None rechecked all current financial semantics. External disagreement incorrectly implied an application correction without a captured compatible application value.

`research_validation.py` now defines an explicit policy for every registry metric, shared by ingestion and current-use revalidation. `research_evidence.py` applies domains, conventions, securities, dates, authority and provenance. Current consumers obtain detached views. Original source bodies and saved history are preserved.

## 4–6. Complete financial metric reference

Every row below requires matching ticker, public instrument ID and share class; an approved source scope at ingestion; original source organization/HTTPS URL, content fingerprint and verification method; tier 1 issuer/SEC or tier 2 exchange/financial-data support for current eligibility. Tier 3 cannot authorize current corrections. All rows require valid financial period start/end, publication/effective dates, aware retrieval/review timestamps and current financial-effective/review age. Financial statements cannot precede the end of their reporting period. All numeric rows permit explicitly reported zero; missing data never means zero. Currency is mandatory for currency and currency_per_share; other units retain explicit comparable currency metadata but do not require money currency. Distribution and adjustment fields must use the per-row conventions below (not_applicable is explicit).

Units shown are canonical. percentage_points accepts percent or fraction with exact decimal conversion; fraction accepts percentage_points or percent. Other units accept only their canonical unit. No implicit basis-point, FX or currency-scale conversion occurs. Bounds apply after conversion. Unsupported leverage, short and derivative weight structures are not normalized into long-only weights. Empty/malformed/boolean/NaN/infinite values fail. Up to 100 significant digits, input length 128, exponent magnitude 128 and adjusted positive exponent 30 are supported; tiny legitimate values down to permitted exponent limits retain precision. Arithmetic contexts preserve permitted conversion, annualization and difference precision.

| Metric | Unit | Measurements | Securities | Minimum | Maximum | Absolute tolerance |
|---|---|---|---|---|---|---|
| dividend_per_share | currency_per_share | declared, paid, historical | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.00000001 |
| annual_dividend_per_share | currency_per_share | forward_annualized, trailing_twelve_month, annual | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.00000001 |
| distribution_per_share | currency_per_share | declared, paid, historical, trailing_twelve_month, annual | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.00000001 |
| return_of_capital | currency_per_share | paid, historical, annual | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.00000001 |
| dividend_growth | percentage_points | historical_growth | stock, reit, equity_etf, option_income_etf, bond_fund | -100 | no financial ceiling | 0.000001 |
| dividend_yield | percentage_points | point_in_time, forward_annualized, trailing_twelve_month | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.000001 |
| distribution_yield | percentage_points | point_in_time, trailing_twelve_month | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.000001 |
| sec_yield | percentage_points | sec_30_day | equity_etf, option_income_etf, bond_fund | signed / none | no financial ceiling | 0.000001 |
| price_return | percentage_points | historical | stock, reit, equity_etf, option_income_etf, bond_fund | -100 | no financial ceiling | 0.000001 |
| total_return | percentage_points | historical | stock, reit, equity_etf, option_income_etf, bond_fund | -100 | no financial ceiling | 0.000001 |
| volatility | percentage_points | historical | stock, reit, equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.000001 |
| holding_weight | fraction | point_in_time | equity_etf, option_income_etf, bond_fund | 0 | 1 | 0.00000001 |
| sector_weight | fraction | point_in_time | equity_etf, option_income_etf, bond_fund | 0 | 1 | 0.00000001 |
| geographic_weight | fraction | point_in_time | equity_etf, option_income_etf, bond_fund | 0 | 1 | 0.00000001 |
| expense_ratio | percentage_points | point_in_time, annual | equity_etf, option_income_etf, bond_fund | 0 | no financial ceiling | 0.000001 |
| duration | years | point_in_time | bond_fund | signed / none | no financial ceiling | 0.000001 |
| maturity | years | point_in_time | bond_fund | 0 | no financial ceiling | 0.000001 |
| issuer_revenue | currency | historical, annual, quarterly | stock, reit | signed / none | no financial ceiling | 0 |
| issuer_revenue_excluding_assessed_tax | currency | historical, annual, quarterly | stock, reit | signed / none | no financial ceiling | 0 |
| issuer_net_income | currency | historical, annual, quarterly | stock, reit | signed / none | no financial ceiling | 0 |
| operating_cash_flow | currency | historical, annual, quarterly | stock, reit | signed / none | no financial ceiling | 0 |
| ffo | currency | historical, annual, quarterly | reit | signed / none | no financial ceiling | 0 |
| affo | currency | historical, annual, quarterly | reit | signed / none | no financial ceiling | 0 |
| payout_ratio | percentage_points | historical, annual, quarterly | stock | signed / none | no financial ceiling | 0.000001 |
| ffo_payout_ratio | percentage_points | historical, annual, quarterly | reit | signed / none | no financial ceiling | 0.000001 |
| affo_payout_ratio | percentage_points | historical, annual, quarterly | reit | signed / none | no financial ceiling | 0.000001 |
| asset_class | category | point_in_time | stock, reit, equity_etf, option_income_etf, bond_fund | signed / none | no financial ceiling | 0 |
| sector | category | point_in_time | stock, reit, equity_etf, option_income_etf, bond_fund | signed / none | no financial ceiling | 0 |
| strategy | category | point_in_time | equity_etf, option_income_etf, bond_fund | signed / none | no financial ceiling | 0 |
| credit_quality | category | point_in_time | bond_fund | signed / none | no financial ceiling | 0 |
| dividend_frequency | category | point_in_time | stock, reit, equity_etf, option_income_etf, bond_fund | signed / none | no financial ceiling | 0 |

Signed SEC yield can reflect a negative interest-rate environment. Duration may be negative for supported risk conventions; maturity cannot. Negative earnings/cash flows/FFO/AFFO and payout ratios are retained; loss denominators can produce negative ratios and ratios above 100%. Revenue is retained as signed because restatements/adjustments can be negative. Conventional historical security returns and dividend growth have a -100% floor and no positive ceiling; leveraged/short exposure-return products need a future distinct policy. Volatility, expense ratios and distribution amounts are nonnegative. No universal 100% ceiling is applied to yield or payout ratios.

| Metric group | Required distribution | Required adjustment |
|---|---|---|
| dividend_per_share, annual_dividend_per_share, distribution_per_share | ordinary, special, capital_gain, return_of_capital, reit_distribution or variable_distribution (explicitly distinguished; annualization is narrower) | unadjusted or split_adjusted |
| return_of_capital | return_of_capital | unadjusted or split_adjusted |
| dividend_growth | ordinary, reit_distribution or variable_distribution | split_adjusted or unadjusted |
| total_return | reinvested | split_adjusted |
| price_return | not_applicable | split_adjusted or unadjusted |
| dividend_frequency | explicit applicable distribution kind as for amounts | unadjusted or split_adjusted |
| all remaining metrics | not_applicable | not_applicable |

SEC yield requires sec_30_day, not a point-in-time trailing distribution yield. Historical risk/returns/growth require a nonempty interval. Annual dividend amounts accept only forward_annualized, trailing_twelve_month or annual; historical_growth cannot authorize an amount. Each metric's allowed conventions are independently tested through ingestion and current revalidation. Unknown metrics fail closed.

## 7. Financial dates and event states

Malformed/future historical dates and reversed intervals fail; reporting cannot be published before its period ends. Declaration/ex/payment dates are optional source facts but, when supplied, must be valid and ordered. A declaration must already exist; future announced ex/payment dates may remain schedule evidence for declared payments. Future events cannot be paid/historical income. Forward_annualized is an estimate, not received income. point_in_time is an effective-date claim, historical/paid are past observations. Generic announced/projected/estimated measurements are unsupported unless the exact registry convention permits them. There is no promotion from a missing date or missing payment into a suspension or received payment.

## 8. Freshness and current consumers

current_evidence() rechecks financial domains, conventions, identity, security scope, authority, provenance, currency, dates and review/effective age. A saved Verified status grants no exemption. Comparison, annualization, overlap, cache and current_bundle() use this gate. AI payload and summary construction share one evaluation timestamp; references independently authenticate current support. Invalid or expired facts cannot enter current correction eligibility. Summaries explicitly label expired counts as captured verified facts with a freshness warning. Unsupported counts are visible in the global status.

Original saved run loading is historical, not a current financial assessment. Current consumers must call current_bundle(); it recalculates coverage, filters invalid comparisons and recomputes overlap. Original records and report associations remain unchanged. Failed retrieval retains the last successful source record with original dates; failed provider assessment retains the successful report. Exports remain saved snapshot artifacts and include the research freshness disclosure; no current portfolio correction is inferred from an exported historical status.

## 9–10. Comparison tolerances and correction safeguards

Per-share amounts and weights use 0.00000001 absolute tolerance; rates and years use 0.000001; reported statement amounts and categories compare exactly. This retains meaningful small distributions and fee/weight differences rather than ignoring an entire cent or basis point. No relative tolerance hides small-denominator effects. Comparison arithmetic uses Decimal; no percentage difference is invented when a denominator is zero. These are source-reconciliation tolerances, not promises of publisher precision or materiality.

Both records must pass current validation and match security, class, metric, canonical units, currency, financial periods, distribution/adjustment conventions, effective date and underlying subject. Incompatible or invalid records remain Incomparable. Compatible external disagreements are source_to_source with supporting IDs and an eligibility reason. **No actionable application candidates are emitted** because existing Yahoo/application values lack the matching external conventions. The captured-application mismatch path remains Incomparable. This prevents two external sources from authorizing each other or inventing a missing application target. All review remains read-only.

A future Phase 5B candidate must identify its actual captured application value/missing field, external value, absolute/signed difference, percentage where defined, instrument/metric, source organization/URL/tier, publication/effective dates, verification convention and status, supporting IDs, eligibility reason and limitations. That application relationship is intentionally not fabricated here; source conflict, incompatible data, unsupported comparison, missing/stale application data and invalid source data remain distinct states rather than actionable corrections.

## 11. Annualization

Only a current verified ordinary declared stock dividend can be annualized. Separate current verified frequency evidence must match instrument, ticker, share class, currency and effective date. Missing/irregular/none frequency, negative ordinary payments, special/capital-gain/ROC/variable payments and fund/REIT extrapolation are excluded. Explicit zero remains a source-supported zero; absence is not a suspension. The output remains a local forward estimate, never an automatic Yahoo replacement.

## 12. Holdings and overlap

Current eligible security-level weights use exact underlying IDs; sector rows cannot prove ownership. Individual weights are 0–1. Duplicate underlying rows and excess totals invalidate a dataset; duplicate disclosures from different sources cannot silently overwrite a fund/security pair and remain unresolved. Dataset identity includes fund instrument, class, source and financial period. Shared ownership requires matching effective date and reporting interval. A complete flag requires all rows explicitly complete and total within 0.00000001 of one. Partial lists report residual exposure, never absence-as-zero. Different disclosure periods do not establish contemporaneous overlap. Incomplete/expired data cannot claim complete verified holdings.

## 13. Historical compatibility

New JSON evidence includes validation_version=5A.1, security_type, optional declaration/ex/payment dates and exposure_structure. Existing SQLite schema version 1 remains compatible: missing JSON fields have safe defaults, no database migration rewrites source evidence. Legacy records lacking security type are conservatively Unsupported for current use until source-backed review/retrieval. Existing invalid records retain their original historical status/body, with an understandable current-policy reason on detached views. An isolated temporary-database test inserts an actual older JSON shape, checks rejection and verifies the serialized original body is byte-for-byte unchanged.

## 14–17. Actual capability and live-source readiness

Readiness preflight examined only safe configuration fields: **local configured model gpt-4o-mini**, native base https://api.1min.ai and /api/chat-with-ai; unchanged. The checked-in fallback gpt-5.6-sol is not the local configured model. Public research is disabled; no source file or approved organizational user agent is configured.

The [native provider API](https://docs.1min.ai/docs/api/chat-with-ai-api), checked 2026-12-17, documents webSearch, numOfSite and maxWord. These are provider-documentation-only capabilities. Configured account/model native search, authenticated citations, reliable publication/period metadata, model limits and research pricing remain unverified. Provider search stays false. [Credit documentation](https://docs.1min.ai/docs/api/specifications/credits-limits) discusses balance availability, not per-search price. No paid request or account capability probe was sent.

Built-in adapters: SEC ticker directory at www.sec.gov and companyfacts at data.sec.gov; selected US-GAAP USD/USD-per-share mappings only. Generic reviewed JSON/CSV parsers are implemented, but no actual issuer financial endpoint/mapping is installed. Synthetic issuer.example/other.example/benchmark.example are test fixtures, not production-approved financial sources. Configurable sources require reviewed exact URLs, domains, metric/type scope, identity/class/currency mapping, field conventions and access terms. HTML, PDF, paywalls, authenticated feeds, arbitrary browser retrieval, custom FFO/AFFO taxonomy and universal issuer parsing are unsupported.

| Security type | Native implemented retrieval mapping | Other fixture-tested coverage | Actual readiness |
|---|---|---|---|
| Individual stock | SEC revenue, tax-exclusive revenue, net income, operating cash flow; reported dividend is partial without share-class attribution | stock profile amounts/frequency/growth/classification/payout; other explicit metric policies | SEC parser tested with fixtures only; organizational contact absent; no issuer endpoint |
| REIT | Same SEC issuer statements; no native FFO/AFFO mapping | REIT distributions/frequency/FFO/AFFO | Fixture only; FFO/AFFO require reviewed issuer-specific extraction |
| Equity ETF | No installed financial endpoint | holdings, sector/geography, distributions/frequency, expense/classification/strategy | Generic JSON/CSV fixtures only |
| Option-income ETF | No installed financial endpoint | holdings/sectors, variable distributions, ROC, expense/strategy | Generic JSON/CSV fixtures only; no repeating-payment assumption |
| Bond fund | No installed financial endpoint | holdings, credit category, duration/maturity, distributions and SEC-yield convention | Generic JSON/CSV fixtures only |

Live-source smoke results: both implemented SEC adapters were invoked with public-only identifiers (companyfacts used AAPL CIK0000320193) and stopped by the existing organizational-contact requirement **before DNS/HTTP: zero HTTP requests**. No contact was invented. Official issuer adapters had no configured endpoints to test. Thus connectivity, real response format, live instrument/period/metric extraction and provenance are **not independently live-verified**. Accessing SEC/provider documentation with a research tool is not application adapter verification. [SEC access guidance](https://www.sec.gov/about/developer-resources) limits total traffic to 10 requests/second and can block unclassified bots; application rate limits remain one second per host with bounded request/deadline/size/redirect policies. Fixture tests independently exercise approved destinations, pinning, formats, identity and failures.

## 18–19. Lifecycle investigation and 25 consecutive runs

Exact test: LifecycleCoordinatorTests.test_request_watcher_drains_before_callback. Original exception: AssertionError on waiting.is_file(), while is_shutting_down was already true. begin_shutdown() publishes the shutdown state, then logging and marker creation happen later. The old test treated those separate events as atomic. The production watcher correctly stops admissions and drains protected work before its callback.

`tests/reproduce_phase5a1_lifecycle.py` holds the watcher at marker creation using explicit events, reproduces that exact observation/assertion, releases it and verifies callback completion and temporary-directory cleanup. No arbitrary sleep creates or hides the failure. The corrected test observes marker completion with an event around Path.touch, then retains the marker, shutdown-state, callback-blocking and worker-drain assertions. Research changes are not in this path; increased scheduling activity can expose the old assumption, but there is no evidence research changes production shutdown order.

`git diff 2b59b99 d9061267d98c2c8b4def54e097b133918cf5f967 -- nicegui_app/process_lifecycle.py tests/test_nicegui_lifecycle.py` is empty: both production and test logic predate Phase 5A. This is a **test synchronization** defect. No production shutdown ordering, launch exit code, logging, workers or task compatibility was changed. The reproduction contains no SQLite; no database lock/file-handle failure is implicated. Existing worker/SQLite/process cleanup is separately covered by the full suite and graceful synthetic browser shutdown.

Final affected regression: **25/25 consecutive passes in 1.880 seconds**. The explicit-event reproduction completed and its temporary directory cleaned. No failed-test retry loop was substituted for correction.

## 20. Performance and credit benchmarks

[Complete-request benchmark](AI_PHASE5A1_BENCHMARK.json) repeats the existing normal (11), larger (110) and failure-heavy (110) portfolios at initial, fully cached and partially expired stages. The simulated clock is now shared by retrieval and all current-use consumers; future fixture timestamps cannot accidentally suppress payloads. [Additional benchmark](AI_PHASE5A1_VALIDATION_BENCHMARK.json) includes invalid and conflicting evidence, exact reviewed-commit reproductions and before/after validation timing.

Every full assessment makes one mocked provider call, zero live paid calls and zero paid research calls. Token counts are characters/4 estimates, not charged credits. Public counts are fixture requests; larger scenarios retain the 24-request ceiling and disclose cache warmup separately. All **113** injected financial failures remain in every failure-heavy payload. More input can cost more assessment credits; provider-native research pricing is unknown, not assumed free. No extra assessment or hidden paid retries were added.

| Scenario/stage | Characters | Input tokens | Output tokens | Public fixtures | Seconds | Failures retained |
|---|---|---|---|---|---|---|
| normal/initial | 32872 | 8218 | 2118 | 11 | 0.344 | 0 |
| normal/cached | 32882 | 8221 | 2118 | 0 | 0.047 | 0 |
| normal/partially_expired | 32872 | 8218 | 2118 | 11 | 0.297 | 0 |
| larger/initial | 47401 | 11851 | 2119 | 24 | 2.282 | 0 |
| larger/cached | 92970 | 23243 | 2119 | 0 | 1.531 | 0 |
| larger/partially_expired | 81439 | 20360 | 2119 | 24 | 3.36 | 0 |
| failure_heavy/initial | 64073 | 16019 | 1818 | 24 | 2.844 | 113 |
| failure_heavy/cached | 109642 | 27411 | 1818 | 0 | 1.578 | 113 |
| failure_heavy/partially_expired | 98111 | 24528 | 1818 | 24 | 3.875 | 113 |
| invalid_evidence | 21339 | 5335 | 1748 | 2 | 0.094 | 0 |
| conflicting_evidence | 23344 | 5836 | 1748 | 4 | 0.14 | 0 |

Validation microbenchmark (2,000 records each): 5A 0.25414 seconds, 2000 accepted/0 rejected, 5A.1 0.169509 seconds, 500 accepted/1500 rejected. 5A incorrectly accepts all 1,500 invalid cases; 5A.1 retains all 500 valid cases and rejects the invalid cases. The invalid full-request case retains one valid fact, rejects one supplied invalid row (two diagnostic failure events), and creates no candidates; the conflict case retains four disputed facts and creates no candidates.

Against the recorded Phase 5A complete requests, normal initial input grows from 32,767 to 32,872 characters (+105); larger initial 47,296 to 47,401 (+105); failure-heavy initial 63,968 to 64,073 (+105). Cached increases are also +105. Rich provenance stays local; the extra payload does not remove failures. Local timings vary with concurrent test load and are not live-source latency. Financial metric domain/convention tests additionally cover all 31 registry metrics.

## 21–22. Automated validation

Final validation results are appended below after completion. The isolated runner redirects default financial databases to temporary fixtures, disables dotenv/live research, removes the provider key and blocks real HTTP. New tests cover all metric domains and compatible/incompatible conventions, reported defects, signed/zero/high-precision inputs, resource/format limits, date schedules, expiry, small differences, identity/authority, annualization, complete/partial/duplicate/conflicting/expired holdings, historical JSON shape and original database-body preservation. Existing Phase 5A assertions were updated only for the required behavior changes: external conflicts are still asserted, but no application candidate is invented; fund allocation fixtures now identify actual funds and explicit not_applicable conventions. No old test was disabled or marked expected-failure.

Initial 1,085-test sandbox run had one failure: test_observed_research_child_is_stopped_after_root_exits received Get-CimInstance Access denied (0x80041003). This is a sandbox process-query permission failure, unrelated to financial code. The same full isolated suite with CIM access passed **1,085 tests in 279.405 seconds**. Final expanded-suite results follow below. Streamlit bare-mode missing ScriptRunContext warnings are test-environment diagnostics, not test failures. The invalid .venv interpreter launcher was bypassed using the existing managed CPython 3.12.13 and installed .venv site-packages; no application interpreter/provider setting was changed.

## 23–24. Browser, restart and cross-session validation

Actual headless Chromium: desktop 1440px and mobile 390px. Passed normal startup, one global AI control and progress presentation; zero startup/navigation/Refresh Data AI calls; valid evidence; cached reuse with zero public retrieval; partial/failed sources; source conflicts; stale-source presentation; provider failure preserving last report; unchanged portfolio/Health values; existing Analysis/Insights; JSON/Markdown/AI exports; sales/reversals; no horizontal overflow; one 44px global control; concurrent duplicate refusal and read-only observer-session consistency. Base browser run recorded no page/console errors. A process restart restored research/source history with zero new provider/public calls and passed mobile layout.

A separate marker-checked test appended a fabricated legacy Verified negative distribution to the temporary research sidecar, preserving every original row. The UI run revalidated it, showed the unsupported warning on desktop/mobile, and emitted no correction candidates. The reproduction is retained as `tests/browser_phase5a1_legacy.py` (run against the loopback fixture harness and its marked root). New source-negative ingestion is covered by automated tests; the legacy browser path specifically exercises cached negative evidence. Previously accepted records lacking required policy metadata are not silently trusted.

Artifacts are ignored under validation/phase5a1-browser/. Graceful shutdown results are recorded in the final note. No production browser/database/process was used. No separate interactive user-driven browser session or live financial-source UI trial was performed; automated Chromium provided the desktop/mobile interaction. Native provider browsing was not tested because paid credits were prohibited.

## 25–27. Security, files and developer documentation

No production database, Health formula, transaction/ESPP/Snowball calculation, Yahoo primary feed, provider/model setting or automatic trigger was changed. Requests remain public identifiers only and paid calls mocked. Source activation stays disabled. No commit/push was made. Live source configuration/credentials are neither created nor included. Exact file list is the final git status below. New/modified comments explain the domains, conventions, current eligibility, historical preservation, candidate boundary, precise arithmetic, duplicate/residual holdings, simulated clock and acknowledgment synchronization. README files, existing 2.3.0 changelog and source policy were updated.

## 28–30. Limitations, outstanding defects and Phase 5B readiness

**The application is not ready to let researched values influence actual portfolio calculations.** It can retrieve public JSON/CSV/SEC information when reviewed configuration and source access requirements are supplied, but no financial source was successfully live-tested in this phase. All financial extraction coverage remains simulated. No actual issuer endpoint is configured; generic parsing is not full financial research. SEC companyfacts lacks guaranteed dividend share-class attribution and native FFO/AFFO extraction. Model-native web research/citation authentication/pricing remain unverified. Configuration still requires reviewed source URLs/mappings/access terms, organizational contact user agent and deliberate activation after live testing. Current historical records lacking security type must be source-reviewed again. Completeness flags remain publisher assertions checked against totals, not independent proof that a publisher disclosed every exposure. Unmodeled derivative/leveraged/short exposure remains unsupported.

No outstanding reproduced defect remains from the three reported validation failures or the lifecycle acknowledgment test. The initial CIM permission failure was resolved by running isolated launcher checks with their required process-query access. Successful fixture and browser results do not close the live-source readiness gap. Phase 5B still needs live adapter coverage/identity validation, convention-aware captured application values, explicit candidate review design and approved interpretation rules. Phase 5C remains unimplemented.

## Final validation and review state

- **1,116 tests passed in 235.633 seconds**, no failures/errors/skips. This comprises the previous 1,034-test baseline plus **82 new Phase 5A.1 regressions**. All previous AI, calculation, Health, transaction, research, startup, lifecycle and export coverage ran through the isolated runner.
- Focused release run: **169 tests passed in 15.407 seconds** (82 new + 87 existing Phase 5A).
- Affected lifecycle regression: **25 consecutive passes**; deterministic original-assertion reproduction and cleanup also passed.
- Desktop/mobile, observer session, restart persistence, exports, sales/reversals and cached legacy-invalid rejection passed as detailed above. All three synthetic helper processes exited successfully after graceful shutdown requests (exit code 0); no targeted termination or production shutdown was needed.
- Python compilation, tracked PowerShell syntax validation, documentation/policy review and git diff --check passed. Only developer-comment/docstring changes followed the complete regression run; compilation was repeated afterward.
- Git tracked/pending file review contains no database, .env, credential or local research configuration. Database and local-source ignore checks passed. No production financial database was opened by validation. No commit or push was made; version remains 2.3.0 under development.

Added files: research_validation.py; tests/test_phase5a1_validation.py; tests/benchmark_phase5a1_validation.py; tests/reproduce_phase5a1_lifecycle.py; tests/browser_phase5a1_legacy.py; tests/check_phase5a1_readiness.py; this report; AI_PHASE5A1_BENCHMARK.json; AI_PHASE5A1_VALIDATION_BENCHMARK.json.

Modified files: .gitignore; README.md; nicegui_app/README.md; CHANGELOG.md; docs/AI_RESEARCH_POLICY.md; research_policy.py; research_evidence.py; financial_research.py; portfolio_ai.py; tests/test_phase5a_research.py; tests/test_nicegui_lifecycle.py; tests/phase5a_fixtures.py; tests/manual_closed_positions.py; tests/benchmark_phase5a.py.

The explicit readiness answers are: retrieval infrastructure exists but has no successful live financial-source verification here; **no financial source tested live successfully**; **all metric extraction remains fixture-tested**; configured AI native research is **unverified**; reviewed source configuration and organizational contact remain missing; larger assessment input and optional provider search may consume additional credits, with exact search pricing unknown; **verified research is not yet ready to influence actual calculations**.
