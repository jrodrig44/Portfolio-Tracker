# Phase 5B.4E.2B — Dividend Timezone Correction and Evidence Freshness Hardening

> **Correction (Phase 5B.4E.2C):** the yield originally printed in section 5 as "0.1421 %" was the first row's (AGG) holding-level contribution, a verification-script labeling error, not the portfolio yield. The portfolio income yield is **5.5021 %** ($937.84 / $17,045.28). The six fund distributions in the replay were synthetic; the EDT row is a status-only what-if, not financial parity. No application defect. See `AI_ENHANCEMENT_PHASE5B4E2C_COMPLETION.md`.

Version remains **2.3.0 under development**. Offline only. **No live AI request, no authorization armed, no credits, no Yahoo/SEC/external research request, no balance or discovery request.** The isolated application was stopped for the whole phase (an application start performs a Yahoo retrieval) and was not restarted. Nothing committed or pushed. Phase 5B.4E.2A (fingerprint correction) is unchanged.

**Classification: READY FOR CONTROLLED REFRESH AND SEGMENT B REVIEW** (preconditions in section 8).

## 1. Root cause and affected paths

`portfolio_dividends.resolve_dividend()` evaluated receipt age as `(date.today() - received_date).days > 2 or received_date > date.today()`, where `received_date` is the calendar date of a **UTC-aware** receipt and `date.today()` is the **host-local** date. When the host is behind UTC (US Eastern) the UTC date is already "tomorrow" from 7:00 PM EST (8:00 PM EDT) until local midnight, so a *fresh* receipt was classed future-dated and the dividend became `stale` with no amount. The two-calendar-day policy itself was never the problem.

Conventions verified:

| Item | Convention |
|---|---|
| Producer of dividend receipts | one place: `nicegui_app/services/yahoo.py` stores `datetime.now(timezone.utc).isoformat()` (aware, `+00:00`) |
| Evaluation date | `date.today()` (host local) — the defect |
| `as_of` | optional explicit `date`, used for historical evaluation; never supplied by any production caller |
| Date-only receipts | no production producer (legacy tests only) — a calendar date |
| Naive receipts | no producer; previously read by their own calendar date |
| Only caller | `nicegui_app/services/calculations.py:76` (`metrics_frame`), which feeds NiceGUI tables, Streamlit-side calculations that share `metrics_frame`, the export payload, AI context/snapshot inputs, financial validation inputs, and the startup/background refresh (every path that builds metrics) |

Impact: every automatic Yahoo-sourced dividend, for every holding, between 7:00 PM and midnight EST (8:00 PM–midnight EDT). Manual overrides (including manual zero) return before the receipt test and were never affected.

## 2. Correction ([portfolio_dividends.py](../portfolio_dividends.py))

* **Canonical calendar: UTC**, documented in the module. `utc_today()` is the single clock the module reads (replaceable in tests); the operating-system timezone is never consulted and nothing global is changed. No UTC offset is hardcoded.
* `calendar_date(value)` converts aware timestamps (`Z` or any offset, including EST/EDT forms) to UTC first; date-only values are already calendar dates; naive timestamps are read as UTC (no producer exists; same date as before); anything else raises `ValueError`.
* Policy unchanged: `STALE_AFTER_DAYS = 2` calendar days; a receipt dated after the evaluation date is still future-dated (`stale`); missing receipt behaves as before; a malformed receipt still resolves to `missing` with no amount; an explicit historical `as_of` keeps its calendar semantics (a `datetime` `as_of` is now accepted by converting it; an unparseable one resolves to `missing`).
* Not changed: formulas, manual/manual-zero behavior, source precedence, missing-data handling, provider requests, any stored record.
* The 365-day trailing-distribution window uses the same evaluation date (ex-dates are market calendar dates; UTC-today never lags the market date, so a same-day ex-date is never excluded).

## 3. Related timezone audit

| Location | Finding | Classification |
|---|---|---|
| `portfolio_dividends.resolve_dividend` | UTC receipt date vs host-local `date.today()` | **Confirmed defect — fixed** |
| `fund_exposure_policy.normalize_weights/utc_timestamp` | instant arithmetic in UTC, aware timestamps required, 3,600 s TTL, 60 s skew | Correct (unchanged) |
| `portfolio_analysis_evidence.current_source_timestamp` | aware instants, UTC arithmetic | Correct |
| `supplemental_research*.py` | aware `utc_now()`/`astimezone()` | Correct |
| `portfolio_ai*`, checkpoints, admission ledger, snapshot store | epoch seconds (`time.time()`), timezone-free | Correct |
| `portfolio_validation`/`assessment_time` | uses captured `evaluated_at`, UTC | Correct |
| `stash_history.py:725`, `shared_data_preparation.py:121` (daily portfolio snapshot date) | host-local `date.today()` | Intentional owner-calendar behavior (one row per local day) |
| `portfolio_transactions.py:668`, `portfolio_valuation.py:83`, `nicegui_app/main.py:165,1369`, `hd_espp_history.py:288` | local dates/year for user-entered dates and YTD | Intentional / correct |
| `app.py` (Streamlit) `datetime.now()` naive generated/snapshot/export timestamps | display and metadata only; excluded from fingerprints | Correct for display; not a freshness comparison |
| `app.py:1145/1229/1295` legacy Streamlit dividend-history lookback compares naive `datetime.now()` with a Yahoo index | not a freshness safeguard; may be tz-naive/aware sensitive | **Potential defect requiring verification** (legacy path; not changed) |
| Snapshot material fingerprint: supplemental-research `last_success_at` / `next_due_at` | scheduling metadata not stripped | **Potential false-change source** (section 7; inert while the research worker is disabled) |

## 4. Tests

[tests/test_ai5b4e2b_dividend_timezone.py](../tests/test_ai5b4e2b_dividend_timezone.py): **19 deterministic tests**, controlled clock, explicit `ZoneInfo`, independent of wall clock/machine timezone/current date. Covered: 6:59, 7:00, 9:00 and 11:59 PM EST; midnight Eastern; EDT 7:59/8:00/11:59 PM and midnight; spring-forward (2026-03-08) and fall-back (2026-11-01, both folds); identical evidence in `+00:00`, `Z`, `-05:00`, `-04:00`, `+09:00`; the two-calendar-day boundary and 3-day expiry; 48-hours-vs-calendar-days; month, year, leap-day and common-year boundaries; genuinely future-dated evidence (+1/+2 days, 2099, tomorrow's date); date-only, naive, missing and malformed values; historical `as_of` (date, aware datetime, before-receipt, invalid); the trailing-history window; manual override, manual zero, automatic resolution and source precedence in the failing evening. The evening cases also assert the verbatim **original** logic (reference copy) returns `stale` at the same instants, documenting the defect. The pre-existing `test_phase5a1_dividend_resolution` helper used the host-local date for its receipts (flaky east of UTC); it now uses the canonical date.

The original implementation was also exercised directly from `git HEAD` in the real pipeline (section 5): 11 of 11 dividends stale in every evening case, 0 of 11 after the correction.

Locked environment (Python 3.12.10): **1,965 tests, OK** (1,946 existing + 19 new). `dependency_validation` clean, `pip check` clean, `py_compile` clean, `git diff --check` clean.

## 5. Actual isolated portfolio (disposable copies, replayed captured evidence)

Real `metrics_frame` pipeline, all eleven holdings automatic, receipts stamped at the evaluation instant, host-local calendar emulated as US Eastern for the original implementation. Replay evidence used the captured Yahoo quote values; for the six history-based funds it used four SYNTHETIC equal distributions whose total equals the captured amount (not actual payment history — see the Phase 5B.4E.2C correction).

| Evaluation instant | Original: stale / annual / monthly / yield | Corrected: stale / annual / monthly / yield |
|---|---|---|
| Noon EST (daytime) | 0 / $937.84 / $78.15 / 5.5021 % | 0 / $937.84 / $78.15 / 5.5021 % |
| 7:00 PM EST | 11 / $0 / $0 / n/a | 0 / $937.84 / $78.15 / 5.5021 % |
| 9:00 PM EST | 11 / $0 / $0 / n/a | 0 / $937.84 / $78.15 / 5.5021 % |
| 11:59 PM EST | 11 / $0 / $0 / n/a | 0 / $937.84 / $78.15 / 5.5021 % |
| 9:00 PM EDT | 11 / $0 / $0 / n/a | 0 stale (status-only what-if; see correction) |

The corrected evening results are identical to the daytime results and to the captured values for every holding: amounts, sources, bases, automatic mode. (The EDT row's amounts differ only because my replay fixture's fund distribution dates are December 2026 and fall outside a July evaluation window; statuses are the point of that row.)

Fund weights: unchanged module. Retrieved 22:35:31 UTC: eligible at +59 min, **ineligible at +61 min and at 01:49 UTC** — legitimately expired weights remain expired.

## 6. Segment A continuation (disposable copies, mocked transport)

Original snapshot `324ce30b922340c9aa0186de820c9bac`, effective expiration **5:36:41 PM EST, December 23, 2026** (checkpoint 5:37:08 PM EST), neither rewritten nor extended.

| Scenario | Gate | Workflow |
|---|---|---|
| Original 23:12 UTC capture | current / accepted | — |
| Fresh equivalent fund weights, new receipts | **current / accepted** | B only: A reused (4,500), B 8,500 (27,799 chars, 11/11 holdings), C `not_authorized`, controlled stop; B+C: C 7,500, final validation and publication to a disposable DB, published result `current` vs the equivalent capture |
| Changed material fund weight (IEFA / basic_materials +0.05) | outdated / **refused** | refused before any request |
| Changed weight unit | outdated / refused | — |
| Expired fund weights (01:49 UTC capture) | outdated / **refused** | refused before any request |

Original snapshot, checkpoint, admission and authorization records byte-identical throughout; no frozen file changed; A never regenerated; nothing in the isolated databases changed this phase (before/after hash comparison: 20 tables, 109 files).

## 7. Fund-weight refresh readiness (nothing was refreshed)

Mechanism: the owner-approved private `phase5b4e1_refresh.py` seeds the app's retained enrichment package (`private-reports/yahoo-enrichment.json`) previous receipts, calls the existing `yahoo._load_fund_sector_weights` through the existing cache for the six fund tickers only (sector data only: no positions, AI or SEC), and rewrites only `fund_weights` and `fund_weight_metadata`, asserting every other key identical. TTL stays 3,600 s.

Comparison after a refresh (verified by test): actual weight **values** (`validation_context.fund_weights`), weight **unit** (`external_context.fund_weight_metadata`), source **eligibility/reason/TTL** (`fund_exposure_eligibility`) are all fingerprinted; retrieval/evaluation timestamps are not. A refresh returning identical values passes; any changed value, unit or eligibility refuses.

Regeneration-only metadata still in the fingerprint: `last_success_at` and `next_due_at` of supplemental-research records (scan of all 9 timestamp-bearing paths: 5 already normalized, these 4 not). They change only when the research worker runs; the isolated application has it disabled, so no action was taken. Recommended hardening for a later phase if the worker is ever enabled.

**Recommendation on automatic refresh.** Do not auto-refresh for controlled continuation (it would change evidence under a fixed snapshot). For ordinary manual analysis, add an opt-in, user-visible "refresh expired fund weights first" stage, executed once, before snapshot creation, with a timeout, no retries, a minimum remaining-TTL margin (for example 15 minutes) and a clear disclosure when evidence is still expired — not implemented here.

## 8. Prerequisites for the controlled refresh and Segment B (next authorized phase)

1. Owner authorizes a **sector-only** Yahoo refresh and one paid Segment B request, in writing.
2. Begin after 12:00 AM EST December 23 (with this correction the 7 PM–midnight window no longer matters, but keep the margin) and finish so the click happens **before 5:36:41 PM EST** and **within 60 minutes of the refresh receipts**; allow time for restart, offline gate check and click (suggest start by about 1:00 PM EST at the latest).
3. Hash baseline; online DB backups; deploy the committed code (commit phases 5B.4E.2A/2B first); stop and restart the isolated app only as needed (each start refreshes Yahoo quotes, dividends and writes the daily live-valuation row).
4. Run the controlled sector refresh; restart the app so it loads the refreshed package.
5. **Offline gate verification before arming**: rehearsal-mode UI click against disposable records must pass the continuation gate (it must not be refused `stale_snapshot`); if refused, stop — a changed weight or value legitimately requires a new full execution.
6. Only then arm exactly one Segment B authorization (original snapshot id, 8,500 allowance), click once, no retries.
7. Do not extend or bypass any expiration.

State at the end of the phase: isolated application **stopped**; guard state on disk unchanged (1 authorization, Segment A, consumed); no Segment B authorization exists.
