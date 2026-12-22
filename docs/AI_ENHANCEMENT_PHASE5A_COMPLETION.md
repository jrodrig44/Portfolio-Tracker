# AI enhancement Phase 5A — isolated deployment and validation

Version **2.3.0 remains under development**. The updated isolated application is available at **http://127.0.0.1:8773/** for review. Live AI execution remains blocked. Phase 5B has not begun.

## Readiness

**BLOCKED — CORRECTIONS REQUIRED** before live AI acceptance.

A material disagreement between stored recurring-dividend overrides and external quote-based yields requires owner review. The application retains authoritative stored overrides and reports the consistency failures; no financial input or validation status was changed to force acceptance. The detailed findings and actual financial figures are delivered in a separate private owner summary, not this tracked document.

The deployment and local calculations are operational. The block concerns unresolved source-data meaning and readiness to spend live AI credits, rather than an inability to start the isolated application.

## Deployment inspection and isolation

- Branch at deployment: `main`; committed baseline `f0cc4b32d24178c31109c3e00285dfec343e6fb5` (reviewed Phase 4A).
- Working tree was clean before preparation. The isolated code was extracted from that committed archive into a private versioned application directory.
- Two confirmed presentation corrections are overlaid in isolation and remain uncommitted in development: `portfolio_export.py` and `portfolio_ai_presentation.py`. Their file hashes and baseline provenance are recorded privately. The running build is the committed baseline plus those explicit corrections.
- Preflight found neither the production listener nor the prior isolated listener running. No unrelated process was stopped. Production was not started, stopped or restarted; this phase cannot certify pre-existing production availability.
- The previous isolated application was preserved intact for rollback, with consistent timestamped database backups. Refreshed production data was copied using read-only SQLite online backup, not raw copying of active database files. Integrity and logical-content comparisons passed. Existing isolated-only records remain preserved in the old application/backups rather than being merged into refreshed financial history.
- Application data, statements, logs, cache, temporary files and UI storage resolve inside the private versioned session. Application paths were checked for junctions/symlinks. The supported interpreter is shared read-only; installed packages are in a separate private virtual environment.
- Runtime guards deny database access outside isolated application/cache paths, deny unsafe SQLite attachment, protect backups and external filesystem writes, prevent child paid-research execution, and block AI/SEC network destinations. Guard-denial probes passed. These are application/runtime guards, not a general OS security sandbox.
- The app binds only to IPv4 loopback on port 8773. Health/root responses, listener ownership, process identity, version, graceful shutdown/restart and persisted profile were verified privately. The final guarded instance is left running.

## Environment and dependency validation

The existing development virtual environment did not match the committed lock and included a pandas version outside the declared range. It was left unchanged. A separate private environment was created using the existing supported CPython 3.12.10 interpreter, then installed from the committed lock. Exact requirements/lock validation and `pip check` passed; no dependency specification or production environment was changed.

Process overrides take precedence over the project `.env` loaded with `override=False`, followed by application defaults. Existing authentication/model settings were read without copying credentials to disk. Session paths and safety overrides are process-local. Public-source research and research-backed adjustments remain disabled for this phase; supplemental paid work and SEC retrieval are prohibited. Ordinary Yahoo activity uses existing demand-driven actions, cache policies and the normal market worker.

## Financial and functional validation

The approved Investor Profile was saved using the authoritative service, verified in the UI and exports, and checked after restart. Regular and employer contributions remain separate. Profile changes did not alter protected holding quantities, basis or dividend source inputs. No purchases, sales, reversals, statement imports or fabricated assessments were executed.

Actual-position checks cover valuation, basis, gains, income, ownership scope and weights. Portfolio totals, employer custody/beneficial reconciliation, component membership and weighted Health aggregation were independently checked. Hypothetical stress results, recovery, contribution totals, ESPP benefits, ledger reconciliation, inflation and employer concentration were verified. For the captured distribution assumptions, an independent cash-flow reference also checks projection values and concentration. Linear Snowball and compounded milestones retain their separate methods and missing/unreachable handling.

All findings remain available privately, including source disagreements and unavailable values. Missing interest-rate duration is not treated as zero price sensitivity. Cached Yahoo/fund-sector information is distinct from complete underlying-security look-through and independently verified external financial facts. Local Health arithmetic, data coverage, score and saved-AI freshness remain separate. No verification status was forced to PASS.

Production database logical contents were compared with the pre-deployment snapshots and remain unchanged. Private backup and isolated integrity checks passed. Existing financial/history/research content was preserved. Allowed isolated changes include the approved settings, normal live-history updates, research synchronization timestamps and statement-preview validation metadata; the underlying financial records were checked separately.

## AI context dry run and privacy

The actual isolated portfolio was prepared through the normal enhanced request builder with an intercepted provider transport. The final prompt was inspected only in memory and never transmitted or saved as a full prompt. All holding identities, saved profile, deterministic calculation context and fifteen response requirements were checked. The existing 120,000-character complete-prompt safeguard was respected. Actual context sizes, headroom, token/output estimates, omission reasons and financial coverage are recorded only in the private validation summary.

Privacy checks covered known account/document identifiers from isolated copies, statement filenames, personal identifiers, email/SSN patterns, local paths, credentials/tokens and raw-statement fields. Required financial data remained present. No sensitive prompt or raw provider response was logged. The dry run's intercepted call is explicitly distinguished from a live provider request: **zero live AI requests and zero credits**.

## Browser, exports and runtime

Actual isolated data was exercised in Holdings, Analysis, Insights, Health, History, Transactions, Statements, employer history, Research, System/profile and AI empty/historical presentation. The broader run recorded 52 checks; post-restart validation checked the restarted app and downloads. Requested widths 1920, 1440, 1366, 1024, 768, 430, 390 and 375 were covered. Tested views had no page-level overflow or unhandled browser exceptions. Light/dark settings, profile values, historical charts, navigation and export controls were inspected without AI/trade execution.

Holdings CSV and comprehensive JSON/Markdown reports were generated privately and inspected for complete holdings, profile, scenarios, projections, milestones, metadata and nonempty output. Existing historical AI export availability is stated privately; no synthetic result was inserted into actual assessment history. Private screenshots, reports, databases, source identifiers and portfolio values are excluded from proposed Git changes.

The normal market worker startup, final-close behavior, cache use, graceful worker shutdown and restart were observed. Runtime logs were reviewed for exceptions, locking, missing tables/columns, provider calls and rendering failures. Development regression tools produce normal ignored development test logs; isolated application logs remain session-local. Windows launchers and Task Scheduler settings were not changed.

## Defects corrected

1. **Comprehensive Markdown configuration rendering.** AI Markdown used readable assumptions, while the comprehensive report still serialized nested projection configuration as raw JSON. It now reuses the shared assumption/detail renderer for profile and deterministic calculation sections. JSON data, financial values, headings, context construction and methodologies remain intact.
2. **Health score display units.** The generic formatter could mistake income-related Health component names for monetary fields. Explicit score-field handling removes currency symbols while preserving every score and formula.

Six synthetic regressions cover these corrections, including snapshot/JSON immutability, methodology retention, no external requests, readable profile/assumptions and correct score units. No financial-source conflict was “corrected” by editing actual records.

## Automated verification

- Final full locked-runtime regression: **1,660 tests passed in 361.481 seconds**, including all **1,654 baseline tests unchanged** and **six new regressions**. The preceding full run passed 1,658 tests before the score-unit correction was added.
- Focused comprehensive export suite: **63 passed**.
- Final focused score/export/presentation suite: **60 passed**.
- Dependency requirements, committed lock and `pip check`: **passed**.
- Production logical-data preservation and private/isolated SQLite integrity: **passed**.
- Repository syntax validation: **255 Python files passed**; private bootstrap utilities also parsed successfully. **`git diff --check` passed.**

## Private handoff and rollback

A separate private owner report contains the requested actual financial totals, holding detail, profile, Health/employer concentration, stress/projection/milestone tables, context measurements, source conflicts, browser/runtime findings, paths/process identity, integrity evidence and readiness recommendation. Its sibling machine-readable files retain full audit detail. None of these private artifacts are proposed Git files.

Rollback uses the preserved prior isolated application and timestamped online database backups. Gracefully stop only the verified isolated process, confirm port release, restore an isolated database using SQLite backup, and start the chosen isolated code with the current zero-AI/path/SEC guards. Do not raw-copy a live database or reuse an older paid-capable bootstrap without those guards. No production rollback or deployment is part of this phase.

## Boundaries and remaining limitations

- Owner review of conflicting dividend source inputs is required before Phase 5B. Source evidence coverage, duration, ETF underlying holdings, historical return methodology and basis scope remain limited where recorded privately.
- No live model quality, latency or credit-consumption acceptance was attempted. The final app intentionally cannot send AI requests during Phase 5A.
- Production was already not listening at preflight; its availability was not changed or repaired here. Financial databases/settings and production processes were not modified.
- The two reviewed display corrections are pending Git review and are explicitly identified as overlays; no commit or push was made.
- Version remains **2.3.0 under development**. Phase 5B is not started. The updated isolated application remains running at **http://127.0.0.1:8773/** for review.
