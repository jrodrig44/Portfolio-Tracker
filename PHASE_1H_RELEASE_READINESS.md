# Portfolio Tracker v2.2.0 — Phase 1H release readiness

Review base: `78e2fb8`. Validation completed December 16, 2026 on Windows.
Version remains **2.2.0**. No commit, push, production deployment, or synthetic
transaction against production financial data was performed in this phase.

**Recommendation: ready for review and normal deployment approval in the tested
Windows environment. The two Phase 1G release blockers are resolved.** A browser-
discovered empty Analysis rendering defect was also corrected and verified.

## 1. Original failure reproduction and diagnostics

The unmodified startup test was run three times in the sandbox: all three failed
at Get-CimInstance with HRESULT 0x80041003 (Access denied), before the original
assertion. That is a sandbox process-inspection restriction, not a production
privilege requirement.

It was then run three times outside the sandbox with output-only instrumentation
and exception tracing. All three PowerShell subprocesses returned **0**, with
empty stderr; two runs raised **WinError 5 deleting short_root.ps1**, and one
passed. Timings were 8.547, 6.000 and 5.719 seconds. The exception trace confirms
that in these reproduced cleanup errors **there was no earlier failed assertion
or subprocess exception being masked**. Other failure paths in the old harness
could still have been masked by TemporaryDirectory.__exit__.

Examples: root PID 162100, created 2026-12-16T04:20:35.9335959Z, child PID 167244;
root PID 139508, created 2026-12-16T04:20:49.4016973Z, child PID 165720. The original
fixture did not emit child creation timestamps. Corrected runs emit and retain
both root/child creation ticks, full observed trees, termination results, return
codes, stdout/stderr, elapsed time, job drain state and file-removal attempts.

Complete original tracebacks and all ten corrected identity records are retained
in [validation/phase1h-evidence.json](validation/phase1h-evidence.json).

## 2. Confirmed cause and limits of the investigation

This is a **test-harness resource-lifetime/cleanup defect associated with executing
a temporary .ps1 file**, independent of successful launcher tree termination.
The old test had a two-second root discovery race, no deterministic ownership of
undiscovered descendants on exceptions/timeouts, no explicit Process disposal,
and immediate directory deletion that could replace the original exception.

The failing source file later allowed an exclusive read/write open and native
unlink, retained normal Archive attributes, and had full-control owner rights.
After job ownership, explicit process exit and disposal were added, one additional
file-execution run still hit access denial beyond a two-second cleanup retry.
Therefore process termination alone was insufficient. Running the same fixture
code in memory with PowerShell's normal EncodedCommand transport eliminated the
execution-associated source-file lifetime: ten consecutive runs and the full
suite then passed with first-attempt directory removal.

The exact component holding the transient file restriction was **not identified**;
no antivirus/indexer attribution is claimed. No security setting, execution
protection, process creation-time check, or original assertion was disabled.
The readable source file remains a diagnostic artifact and is still deleted by
the test; only its execution transport changed.

## 3. Test harness versus production impact

run_nicegui.ps1, production batch launchers, startup dependency repair/fingerprints,
port validation, Task Scheduler behavior, research/market worker implementations
and production shutdown behavior were inspected and left unchanged. Existing
startup tests retain exit-code assertions: 0 graceful, 1 failure, 2 confirmed
forced termination, 3 unconfirmed termination. Existing PID-reuse regression
assertions remain and passed. No administrator requirement was introduced.

The successful unrestricted token was PLEXMEDIASERVER\mediaserver with
AdministratorToken=false. Unrestricted here means outside the tool sandbox,
not an administrator/UAC elevation. Normal Windows process-inspection access is
needed to exercise the real CIM-based launcher test.

## 4. Corrections and failure-path cleanup

- tests/windows_process_fixture.py owns one private kill-on-close Windows Job
  Object. The supervising shell waits for assignment before creating children.
  Kernel ownership cannot accidentally target a reused PID or an unrelated server.
- The root waits for explicit release after descendant discovery instead of
  assuming enumeration finishes in two seconds.
- The existing production identity/tree functions and all original assertions
  still run against actual Windows processes.
- Root Process objects are disposed. The Python owner drains the job, confirms
  active count zero, closes streams/process/job handles, then removes the directory.
- Timeouts terminate only that private job and retain subprocess output. Python
  assertion failures and PowerShell/discovery exceptions use the same cleanup.
- Cleanup retries only access-denied/file-sharing failures for at most two seconds.
  Unresolved cleanup is raised, or attached to the original exception with add_note;
  it is never silently ignored or substituted for the original exception.
- New tests cover PowerShell/discovery failure with children, timeout, Python
  assertion, transient cleanup retry, unresolved cleanup with an original error,
  and unresolved cleanup without an original error.

Microsoft documents the ownership mechanism in [Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
and [JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information).

## 5. Ten-run, parent/child and temporary-file validation

**10/10 consecutive corrected startup runs passed.** Every run recorded:
PowerShell return code 0; empty stderr; root exit confirmed; child/tree termination
confirmed by the unchanged production helper; no remaining tracked PIDs; private
job active count 0; temporary directory removed on attempt 1. Full per-run PIDs,
creation ticks, timings and termination results are in the evidence JSON.
The complete startup/lifecycle/logging/research-worker/new ownership group also
passed: **59/59**. The final full suite includes these same tests.

## 6. Interactive isolation and supported browser method

The user-requested isolated Playwright alternative was used: Chromium headless,
1500x1100 viewport, fresh browser contexts, and browser requests restricted to
the supplied 127.0.0.1 TEST MODE origin. Playwright/Chromium were installed only
in a test cache; production requirements and dependency versions were unchanged.

The real NiceGUI interface and real sale/reversal services ran on test port 52469.
Both SQLite databases were under a marked OS temp directory. Fixed JEPI/SCHD
market inputs, disabled dotenv loading, removed process AI key, blocked Yahoo/AI
entry points, disabled background workers and a rejecting outside-root SQLite
connection guard prevented production financial access or provider requests.
The optional launcher independently selected available port 52928.

A synthetic saved AI snapshot was seeded locally. No analysis was generated and
no 1min.AI credits were consumed. Browser screenshots/downloads and step evidence
contain synthetic data only; artifacts are retained at
`%TEMP%\pt-phase1h-smoke-r4kzr3ui\browser-artifacts`. Headless Chromium is actual browser/UI validation,
not a claim inferred from unit tests.

## 7. Browser financial workflow — passed

| State | Holdings | Securities value | Basis | Unrealized | Annual income | Largest |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Initial | 2 | $8,850 | $7,700 | $1,150 | $500 | JEPI 66.10% |
| Sell 25 JEPI | 2 | $7,387.50 | $6,400 | $987.50 | $400 | JEPI 59.39% |
| Sell all JEPI from original | 1 | $3,000 | $2,500 | $500 | $100 | SCHD 100% |
| Sell remaining SCHD | 0 | $0 | $0 | $0 | $0 | N/A 0% |
| Reverse both full sales | 2 | $8,850 | $7,700 | $1,150 | $500 | JEPI 66.10% |

Holdings Sell preselected JEPI. The browser asserted $1,462.50 calculated
proceeds and before/after preview for 100 -> 75 shares, $400 -> $300 JEPI annual
income, then confirmed the sale. Actual Live Calculated Fields showed 75 JEPI
shares, $3,900 basis, $4,387.50 value and $300 annual income. Realized gain was
$162.50; exactly one active sale appeared. Portfolio yield changed 5.65% -> 5.41%.
These updates were verified **without Refresh Data or browser reload**.

There is no separate Dashboard tab in this base; Holdings is the landing view.
There is also no separate current monthly portfolio summary card: $500/$400
annual income corresponds to $41.67/$33.33 monthly; the sale preview independently
shows JEPI monthly income changing $33.33 -> $25.00.

## 8. Application-wide recalculation and export verification

- Analysis valuation, annual income, asset/economic allocation and dividend
  quality rows reflected the partial sale. Snowball showed $400 current annual income.
- Health rendered updated JEPI largest weight 59.39%; Insights rendered the
  corresponding concentration observation and updated allocation/income rows.
- Current live History displayed $7,387.50 after the sale.
- Downloaded Holdings CSV had JEPI shares 75. Downloaded JSON reported value
  7387.5, income 400 and one active transaction. Markdown contained matching values.
- AI Analysis displayed the real stale-context warning for the synthetic saved
  snapshot. Current active AI context was checked through a **test-only read-only
  endpoint using the real context builder**, not by issuing an AI request.
- Securities value remained $7,387.50 rather than including $1,462.50 proceeds;
  no active cash balance was introduced.

## 9. Transactions entry point — passed

The prior partial sale was safely reversed and original totals restored.
Record Sale began with no selection; searchable/readable JEPI/SCHD options worked.
Manual proceeds override and Reset to Calculated Amount worked. Switching to
SCHD cleared shares, price, proceeds, override and confirmation. Selecting JEPI
again and recording the same partial sale produced identical financial results.
It was then reversed through the real Transactions interface.

## 10. Full sales, empty state and discovered rendering correction

The browser sold all JEPI, verified only SCHD remained active, then sold all SCHD.
Transactions retained both full sales: $1,150 active realized gain and $8,850
historical proceeds. Holdings remained editable; closed positions were absent
from live calculations. Empty Analysis, Health and Insights rendered successfully.
Both sales were reversed, restoring the original two investments.

An earlier browser attempt exposed a real production rendering bug: the empty
Analysis snapshot lacked projection_contribution_note, while the NiceGUI renderer
indexed that field. portfolio_analysis.py now supplies the same existing note
in its empty snapshot. No financial formula, contribution assumption or section
layout changed. One new regression covers this renderer contract. The subsequent
complete browser workflow passed, with **no browser page errors**.

Intermediate automation attempts required locator corrections for asynchronous
checkbox updates, exact navigation labels and equivalent numeric formatting;
these were harness adjustments, not application changes. The final workflow ran
from reset synthetic data and completed every financial assertion.

## 11. Restart persistence and clean shutdown — passed

After restoring the portfolio, the isolated application was stopped and restarted
with the same marked root and no reset. A fresh browser verified $8,850 value,
$7,700 basis and $500 annual income. All four recorded sales (two partial, two
full) remained visible as REVERSED, with zero active/completed sales.

The restarted server was then stopped using the existing production shutdown
request watcher, with its request/status files redirected to the synthetic root.
The process exited **0** and wrote outcome=graceful, with both disabled workers
reported stopped. No unrelated PowerShell/Python process or production Tracker
was targeted. Test mode also supports --stop for this marked-root request path.

## 12. Modified and new files

Modified: tests/test_nicegui_startup.py; tests/manual_closed_positions.py;
portfolio_analysis.py; tests/test_closed_positions.py; README.md;
nicegui_app/README.md; CHANGELOG.md; PHASE_1G_RELEASE_READINESS.md.

New: tests/windows_process_fixture.py; tests/test_windows_process_fixture.py;
tests/test_synthetic_test_mode.py; tests/browser_closed_positions.py;
run_test_mode.ps1; Start Portfolio Tracker Test Mode.bat;
PHASE_1H_RELEASE_READINESS.md; validation/phase1h-evidence.json.

## 13. Code and user documentation

Comments/docstrings cover kernel process ownership, PID reuse, handshake ordering,
failure-path cleanup, bounded file cleanup and original exception preservation.
Test-mode documentation covers credential/provider isolation, marked-root guards,
reset/resume lifecycle, startup, shutdown and nonproduction ports. Both READMEs
provide the launcher/options and seven-step manual financial checklist. The
existing 2.2.0 changelog entry was updated without adding a duplicate release.
The Phase 1G report is retained as historical evidence and points to this report.

## 14. Exact automated results

| Validation | Executed | Passed | Failed | Errored | Skipped |
| --- | ---: | ---: | ---: | ---: | ---: |
| Consecutive corrected startup runs | 10 | 10 | 0 | 0 | 0 |
| Startup/lifecycle/logging/worker/ownership group | 59 | 59 | 0 | 0 | 0 |
| Synthetic mode safety group | 6 | 6 | 0 | 0 | 0 |
| Final complete regression suite | **685** | **685** | **0** | **0** | **0** |

Final suite time: **132.185 seconds**. New regressions: **13** (6 Windows
failure-path ownership, 6 synthetic-mode safety, 1 empty Analysis contract).
The full suite includes all transaction, closed-position, Holdings, financial,
analysis, migration and application integration tests. None were removed,
weakened or unconditionally skipped.

Python compilation passed for **136 files**. Modified PowerShell syntax validation
passed. git diff --check, centralized 2.2.0 and single changelog-entry consistency
checks passed. The final tiny test-mode stop option is also compilation-checked;
it does not change production code or financial behavior.

## 15. Environment and reproducible commands

C:\ptvenv's launcher still points at an unavailable Microsoft Store Python.
Validation reused repository CPython 3.12.13 plus C:\ptvenv\Lib\site-packages,
without dependency upgrades or production environment repair:

```powershell
$env:PYTHONPATH='C:/ptvenv/Lib/site-packages'
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m unittest discover -s tests
```

For Windows users, **Start Portfolio Tracker Test Mode.bat** selects an existing
working dependency environment, prints the test URL and opens the default browser.
`-Reset` resets the last marked synthetic session; `-Fresh` creates a new one;
`-NoBrowser` prints the URL only; `-Stop` requests graceful shutdown. Closing the
console with Ctrl+C is also supported. Python `--root` resumes the printed root.
The launcher was actually started with -Fresh -NoBrowser and its -Stop command
was smoke-tested; automatic default-browser
opening is implemented but was not separately exercised (Chromium did exercise
the UI). The manual checklist and expected results are in both READMEs.

Optional Playwright validation, installed separately from production:

```powershell
$env:UV_CACHE_DIR='.uv-cache'
uv run --isolated --python .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe --with playwright python -m playwright install chromium
uv run --offline --isolated --python .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe --with playwright python tests/browser_closed_positions.py <printed-loopback-test-URL> --output <artifact-directory>
```

## 16. Remaining limitations and deployment recommendation

No known release blocker remains in this tested Windows environment. Production
Task Scheduler execution and a live production-data deployment were intentionally
not performed; their unchanged paths were inspected and covered by startup tests.
The precise external holder of the original transient script restriction remains
unknown; the corrected test avoids that execution-associated file lifetime and
proves deterministic process/resource cleanup.

Purchases remain manual Holdings edits, generic HD sales remain restricted,
active cash management is absent, and existing Snowball/HD/AI protections remain.
Fixed synthetic market inputs verify application math/UI synchronization, not
external provider availability. Full-sale and restart browser coverage now exists.

**Ready for review and deployment approval.** No automatic commit or push was made.
