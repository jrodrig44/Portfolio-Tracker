# Portfolio Tracker v2.2.0 Phase 1G release readiness

Review base: `a1ba03cb30f32e820525a32c3adb35caca62bf8a`.
Version remains 2.2.0. GitHub publication was requested after this validation.

**Historical Phase 1G evidence.** Its startup cleanup and browser-validation
blockers are resolved by Phase 1H. See [the current release readiness report](PHASE_1H_RELEASE_READINESS.md)
for repeated Windows tests, isolated Playwright workflow, restart verification
and the final regression count. Statements below describe the earlier checkpoint.

## 1. Confirmed root cause

Reproduced before editing, using a temporary SQLite database and the real
TransactionService, load_holdings and portfolio_summary. Summary counted all
persisted rows using len(holdings), and max() selected a zero-valued row when
all holdings were closed. Observed counts were 2 -> 2 -> 2, with JEPI named
largest after the final sale. Values correctly went $8,850 -> $3,000 -> $0.
(The initial reproduction's temporary-directory cleanup encountered an open
SQLite handle after the financial results had been printed.)

## 2. Filtering implementation

portfolio_derived.py now supplies is_active_holding and active_holdings_frame.
Active requires finite positive shares; positive fractions count. Missing,
invalid, negative and zero quantities do not. Pricing never determines activity.
Quantity-bearing calculations filter closed rows; even frames missing a shares
column cannot establish active positions. Database loading intentionally retains
all historical rows. HD reconciliation runs before analysis filtering, retaining
external Equate exposure when Merrill custody is zero. Missing or zero-valued
active market data cannot support a largest-holding determination: N/A and 0%
are returned instead. Existing missing-value/zero-ratio conventions remain.

## 3. Changed files

Application code:

- portfolio_derived.py: shared eligibility, with documented historical distinction.
- nicegui_app/services/portfolio_data.py: active-only summary and safe ranking.
- beneficial_exposure.py: filter after HD reconciliation.
- portfolio_analysis.py: active contributions and Snowball, safe value ranking.
- nicegui_app/services/calculations.py: active totals and safe ranking.
- nicegui_app/main.py: active live Holdings display; preserve complete editor rows.
- portfolio_export.py: current CSV/JSON/Markdown holdings and counts, retained transaction summary.
- portfolio_research.py: active research synchronization contexts.
- supplemental_research_worker.py: background eligibility excludes closed holdings.
- nicegui_app/services/yahoo.py: current intelligence/seasonality excludes closed holdings.
- nicegui_app/services/refresh.py: committed share changes recalculate during partial price outages.
- portfolio_holdings_write.py: reuse closed identity through add; prevent duplicate closed-ticker grid additions.
- app.py: Streamlit calculation and research context filtering; editor inputs remain complete.

Tests and documentation:

- NEW tests/test_closed_positions.py: 29 behavioral regressions.
- NEW tests/manual_closed_positions.py: disposable synthetic NiceGUI smoke server.
- tests/test_nicegui_phase2e_research.py, tests/test_supplemental_research_worker.py,
  tests/test_structured_logging.py, tests/test_nicegui_yahoo_resilience.py and
  tests/test_nicegui_phase2f_system.py: existing research/Yahoo cache fixtures now
  explicitly have positive shares. Existing expected outputs/assertions were not weakened.
- README.md, nicegui_app/README.md, CHANGELOG.md and this report.

## 4. Financial validation (automated, isolated synthetic databases)

| Scenario | Count | Value | Remaining basis | Unrealized gain | Annual income | Largest |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| A Original | 2 | $8,850 | $7,700 | $1,150 | $500 | JEPI, 66.1017% |
| B Sell JEPI | 1 | $3,000 | $2,500 | $500 | $100 | SCHD, 100% |
| C Sell SCHD | 0 | $0 | $0 | $0 | $0 | N/A, 0% |
| D Reverse SCHD | 1 | $3,000 | $2,500 | $500 | $100 | SCHD, 100% |
| E Reverse JEPI | 2 | $8,850 | $7,700 | $1,150 | $500 | JEPI |

The real summary and shared analysis outputs are asserted at each stage.
Active realized results are $650 after B, $1,150 after C, $650 after D and $0
after E. Historical sale proceeds after both sales total $8,850. Monthly income
is annual income / 12: $8.3333 after B and $0 after C.

Phase 1F partial-sale regression remains: 25 JEPI shares sold leave 75 shares,
$3,900 basis, $4,387.50 value, $487.50 unrealized gain, $300 annual/$25 monthly
income, and $162.50 estimated realized gain. Stale stored aggregate columns
cannot replace these recalculated outputs. portfolio_derived.py is retained.

## 5. Empty portfolio

Tested all-closed and physically empty holdings, zero current totals/count,
N/A largest, zero weight, empty shared analysis/Insights, zero Health score,
valid CSV/JSON/Markdown generation, and a real zero live snapshot that preserves
an earlier $8,850 snapshot. Reopening the database/TransactionService preserves
the closed state. No schema or historical-data deletion implements filtering.
UI empty rendering and navigation are code-inspected, not browser-verified.

## 6. Full-sale reversal

Real TransactionService sale/reversal sequence restores both investments,
basis, value, allocation and income. A separate test changes current JEPI price
to $60 and dividend/share to $5 while closed: reversal uses those current inputs
($9,000 combined value, $600 annual income). Existing transaction tests cover
reversed status, identity checks, duplicate submissions and atomicity. Historical
sale records remain in the ledger; reversed gains are excluded from export totals.

## 7. Manual reopening

Tested reopening the original JEPI grid row with 10 shares and $550 basis:
average cost $55, original stable identity retained, historical $650 gain retained,
no extra holding record. The add service also reuses an unambiguous closed row.
Grid additions for an already-closed ticker direct the user to edit that row.
An original sale reversal after reopening raises TransactionReversalError.
Saving an active-only subset with the same expected-row subset retains closed
records outside that subset. The actual editor continues to include all rows.

## 8. Application-wide audit

Behavioral tests verify shared Analysis income/allocation, Snowball income,
Health equivalence to only the remaining active row, empty Insights, AI snapshot
count/current calculated rows, research contexts, worker eligibility, CSV and
report counts, transaction totals, live snapshots and HD reconciliation.
The 89-test financial/Analysis/Health/Insights/export/AI/research focused run passed.

Code inspection confirms NiceGUI derives these views from the shared packages;
exports and AI share the report payload, Yahoo seasonality consumes filtered
current metrics, and forced write refresh invalidates dependent views. Streamlit
filters its calculated frame and research context while loading complete editor
records. Existing assumptions, statement history, cache lifecycle, logging,
credit protection and transaction schemas were not refactored. There is no
separate Dashboard navigation entry in this base: Holdings is the landing view.
These inspection findings are not claims of interactive validation.

## 9. Database compatibility

No schema or migration changes. Ordinary filtering is read-only and leaves
legacy fields, holding identities, transactions, cash records, statements and
historical values intact. Temporary-database tests exercise current and legacy
transaction migration/backup behavior through the existing suite. Writes for
new regressions use synthetic databases. Production financial data was not used
for synthetic sale/reversal operations. No production deployment was performed.

## 10. Code documentation

New comments/docstrings define current versus historical holdings, quantity-based
eligibility, missing-price ranking, empty datasets, reconcile-before-filter HD
handling, identity-preserving reopening, duplicate prevention, and stale metric
avoidance during market outages. New tests document their Phase 1G scope.

## 11. README and changelog

Both READMEs explain complete sales, current filtering, stored history, full-sale
reversal, 10-share/$550 manual reopening, zero portfolios, recalculation, supported
sales/reversals, manual purchases and limitations. The existing 2.2.0 changelog
entry was updated; there is exactly one such entry. Installation, recovery and
deployment instructions were retained. Central metadata remains 2.2.0.

## 12. New regression count

29 new behavioral tests, using temporary SQLite databases and synthetic holdings.
Includes actual financial results and persisted history; not source-only checks.
Older research fixtures were corrected to include their active share quantity.

## 13. Validation results

- New regressions: 29/29 passed.
- Focused Holdings, transactions, reopening and Streamlit compatibility: 74/74 passed
  at the preceding checkpoint; subsequent focused shared financial checks also passed.
- Financial/Analysis/Health/Insights/export/AI/research focus: 89/89 passed.
- Compilation: 132 Python files passed.
- git diff --check: passed.
- Version/documentation consistency: passed, centralized 2.2.0 and one changelog entry.
- Final complete regression result: 672 tests in 133.937 seconds; 671 passed,
  1 error. All 29 new regressions passed in that full run. The sole error is
  test_observed_research_child_is_stopped_after_root_exits in
  tests/test_nicegui_startup.py: Windows denied deletion of its temporary
  short_root.ps1 file (WinError 5). The startup test and launcher were not changed.
  No test was skipped or weakened to obtain this result.
- Final UI text-only clarification labels loaded rows as holding records and
  explains reopening closed editor rows; Python compilation and diff checks
  were repeated after that caption change.

C:\ptvenv's launcher cannot find its original Microsoft Store Python executable.
Validation uses the existing repository CPython 3.12.13 interpreter with
C:\ptvenv\Lib\site-packages on PYTHONPATH. The first sandboxed suite run hit
read/process access errors. Elevated runs avoid those access restrictions but
have exposed Windows process identity/temporary-file cleanup failures in the
unchanged startup test. A transient lifecycle timing assertion passed on rerun.
The tests were not weakened to suppress those failures.

## 14. Interactive results

NOT VERIFIED. Direct browser discovery returned "The browser access host is
unavailable." Windows automation discovered Firefox, then stopped with:
"Computer Use has been stopped for this turn because browser URL policy
enforcement is not yet supported for the current Windows browser."
No browser transaction or UI validation is claimed. A synthetic NiceGUI instance
was launched, but no workflow was completed through its browser. The initial
harness worker isolation ordering was corrected before leaving the reviewable
harness. The corrected server started with workers disabled and returned HTTP
200 from its local landing endpoint; this is server validation, not browser
validation. It supports --root with its printed, marked synthetic directory for
restart testing. Neither that restart nor the browser workflow was exercised.

Still unverified interactively: landing/Dashboard load; Holdings display; JEPI
Sell preselection; four-field partial sale input, proceeds and preview; confirmation;
updated values, allocations, dividends, Snowball and Health; one transaction;
partial reversal; full JEPI then SCHD sales; empty-state charts/navigation;
both full reversals; restart/persistence; and Transactions Record Sale dialog.
The backend equivalents listed above were tested independently of the browser.

## 15. Remaining limitations

Purchases remain manual Holdings edits; no purchase transaction management or
active cash management. Existing active duplicate-ticker rows retain legacy
behavior; this change prevents adding another row for an existing closed ticker
and reuses unambiguous closed rows through add. Multiple historical rows for one
ticker require choosing the intended editor row. Missing market data leaves
current valuation incomplete and prevents supported largest-position ranking;
snapshot pricing guards remain. HD sales still use the specialized workflow.
Comprehensive exports retain transaction summaries; detailed sale history remains
in Transactions/database rather than introducing a new ledger export format.

## 16. Production deployment readiness

Ready for code review, not cleared for final production release. No commit or
push was made. No deployment was performed. Resolve the full-suite status and
complete the required isolated interactive smoke workflow before release approval.

## 17. Phase 1G blockers (resolved in Phase 1H)

- Required browser workflow could not run under available URL-policy support.
- The unchanged Windows startup test still errors on temporary-file cleanup;
  establish a clean supported-environment result before release clearance.


Reproduce the automated suite in this environment from the repository root:

```powershell
$env:PYTHONPATH='C:/ptvenv/Lib/site-packages'
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m unittest discover -s tests
```

Synthetic UI server (market/AI background workers disabled; fixed prices):

```powershell
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe tests/manual_closed_positions.py
```

To test application restart, stop that server, then run it with `--root` and the
printed synthetic database's parent directory. The marker check prevents
accidentally using an arbitrary database directory.
