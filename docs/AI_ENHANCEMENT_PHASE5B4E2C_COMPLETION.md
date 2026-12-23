# Phase 5B.4E.2C — Dividend Yield Reconciliation and Final Segment B Readiness Verification

Version remains **2.3.0 under development**. Offline only: no live AI request, no authorization armed, no credits, no Yahoo/SEC/research/balance/discovery request, isolated application stopped throughout. No application source file changed in this phase; nothing committed or pushed.

**Classification: READY FOR CONTROLLED REFRESH AND SEGMENT B LIVE AUTHORIZATION** (preconditions in section 7).

## 1. Origin of the "0.1421 %"

It is not a portfolio yield. In the Phase 5B.4E.2B verification script the figure was read with `frame['portfolio_yield_pct'].iloc[0]`. In the application, the per-row column `portfolio_yield_pct` (`nicegui_app/services/calculations.py`, `holding income / total portfolio market value * 100`) is each holding's **contribution** to the portfolio yield. The first row is AGG: numerator one holding's annual income, denominator the whole securities market value, units percent (0–100), no aggregation. Recomputed independently it equals 0.14208 %. The eleven row values sum to the real portfolio yield, **5.5021 %**.

Classification: **verification-script labeling error, repeated in the 5B.4E.2B completion and owner reports. Not an application, formatting or replay-fixture calculation defect.** Both 5B.4E.2B documents now carry a correction notice.

## 2. Pipeline trace and distinctions

| Measure | Definition in the application | Where |
|---|---|---|
| Security dividend yield | annual dividend per share / current price × 100 (`dividend_yield_pct`) | `metrics_frame` |
| Provider-quoted yield | Yahoo `dividendYield` etc.; kept separately (`quoted_dividend_yield_pct`), never a fallback input except the documented yield fallback | `metrics_frame`, `portfolio_dividends` |
| Estimated annual / monthly income | shares × effective annual dividend per share; monthly = annual / 12 | `metrics_frame` |
| Row `portfolio_yield_pct` | holding income / total securities value × 100 (a contribution; rows sum to the portfolio yield) | `metrics_frame:132`, Streamlit `app.py:1646` |
| Portfolio (securities income) yield | total income / total securities market value × 100 | `portfolio_totals.weighted_portfolio_yield`, Streamlit `weighted_portfolio_yield_pct`, export `weighted_yield_pct` / `securities_income_yield_pct` |
| Yield on cost | income per share / average cost × 100 | `metrics_frame` |
| Existing snowball yield | income / value **excluding HD** by design (`portfolio_analysis`) — a different denominator scope (7.5472 % on $9,670.27) | `portfolio_analysis.py` |

Weights are stored as fractions (0–1) despite the `_pct` name (`holding_weight_unit: fraction`). The NiceGUI/Streamlit tables, Portfolio Analysis, Health, Insights, JSON/Markdown exports, AI snapshot payload and the numerical references all derive from these same fields; none was found to differ.

## 3. Independent reconciliation (captured evidence only, matching scopes)

Decimal arithmetic from shares, price and annual dividend per share for all eleven holdings (table in the private owner report), compared with the application payload: maximum absolute difference **9.1e-13**.

| Scope | Income | Value | Yield |
|---|---|---|---|
| Segment A snapshot (stored) | $937.84 | $17,045.28 | **5.5021 %** |
| Same income over closing prices | $937.84 | $16,925.05 | 5.5411 % |
| Snowball scope (ex-HD) | $729.83 | $9,670.27 | 7.5472 % |

* Total income = sum of the eleven holding incomes; income / value = sum of row contributions = Σ(weight × yield) = 5.5021 %.
* The 5.5411 % figure is the same income over the closing value; it is valid only because every dividend source is rate- or history-based (not price-derived) and must not be paired with the $17,045.28 scope.
* No missing prices, cash or unavailable dividend evidence; scope differences are only the HD exclusion (snowball) and the price vintage.

## 4. Replay fixture review

* The 5B.4E.2B replay used **synthetic** equal quarterly distributions for AGG, IEFA, JEPI, SCHD, SDIV and TFLO. They are not historical evidence and are now labeled so.
* **Actual distribution history is available** in captured Phase 5A.1 evidence (4–24 dated payments per fund). Its trailing-365-day sum on 2026-12-22 equals the captured effective amount **exactly for all six funds**.
* The verification was repeated with the actual payments and dates, each evaluation using only payments on or before its own date. Original logic at 7:00 PM, 9:00 PM and 11:59 PM EST: 11/11 stale, $0. Corrected: 0 stale, $937.84, 5.5021 %, per-holding amounts, sources and bases equal to the captured Segment A values. Noon EST: identical under both.
* The EDT case is a **status-only what-if** (December quotes with a July instant) and is not claimed as financial parity.

## 5. Corrections and coverage

Scope was confined to scripts and reports: the verification script was replaced by `phase5b4e2c_verify.py` (note: it loads the *pre-correction* dividend logic from commit `a795203`, since `HEAD` now contains the fix), and the 5B.4E.2B documents were corrected. No production formula, denominator or record changed.

New independent coverage, [tests/test_ai5b4e2c_yield_reconciliation.py](../tests/test_ai5b4e2c_yield_reconciliation.py) (4 tests, synthetic holdings, Decimal arithmetic, no hardcoded results): totals vs independent arithmetic, row contribution never equals the portfolio figure and sums to it, Σ(weight × yield) = portfolio yield, and an explained different-scope yield.

## 6. Segment A financial integrity

**Determined intact.** Stored snapshot values reconcile exactly with independent arithmetic; the application totals equal the independent values; the Segment A checkpoint contains no 0.14 % or 5.50 % figure (no numeric yield text). No incorrect financial evidence reached Segment A, so continuation is **not** blocked on financial grounds. Original snapshot `324ce30b922340c9aa0186de820c9bac` (effective expiration **5:36:41 PM EST, Dec 23, 2026**), checkpoint, admission and authorization records are byte-identical before and after; expiration was not extended; no synthetic data was written to the isolated databases.

## 7. Evening readiness

The UTC correction removes the midnight restriction; no independent technical reason for it remains. Controlled-clock simulation with disposable copies, mocked transport and fresh equivalent sector evidence generated through the real eligibility policy:

| Case | Result |
|---|---|
| 7:00 PM, 9:00 PM, 11:59 PM EST, corrected | current / accepted; all dividends `available`, equal to Segment A values |
| B only | A reused (4,500, never regenerated), only B reaches transport (8,500; 27,799 counted characters; 11/11 holdings), C `not_authorized` |
| B then C | final validation and publication to a disposable DB; original fingerprints preserved |
| Original dividend logic at 9 PM | refused (`stale_snapshot`) before any request |
| Fund weights 2 hours old | refused |
| One changed fund weight | refused |

Remaining independent constraints: fund-weight TTL of one hour (weights are currently expired, so a controlled sector-only refresh is required) and the 5:36:41 PM EST Dec 23 snapshot expiration (checkpoint 5:37:08 PM EST).

Prerequisites: (1) written owner authorization for the Yahoo sector-only refresh and one paid Segment B request; (2) start in time to finish refresh, restart, offline gate check (a rehearsal click must not be refused `stale_snapshot`) and the single click within 60 minutes of the refresh receipts and before 5:36:41 PM EST (any time before roughly 1:00 PM EST Dec 23, no midnight wait); (3) arm exactly one B authorization only after the offline gate passes; changed weights or values require a new complete execution.

## 8. Validation

Locked environment (Python 3.12.10): **1,969 tests, OK** (1,965 existing + 4 new). `dependency_validation`, `pip check`, `py_compile` and `git diff --check` clean.
