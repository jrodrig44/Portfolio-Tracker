# v2.3.1 production deployment and rollback runbook

Status: prepared for `v2.3.1-rc1`; **not executed**. Production runs the hidden instance on port 8501 from this OneDrive checkout
(`Start Portfolio Tracker.bat` -> `run_nicegui.ps1` -> `nicegui_app/main.py`). Rollback target for code: tag `v2.3.0` (`8d52b4d`).

## Rules that apply to every step
* **One server at a time.** `data\` lives in the OneDrive-synced checkout, so every other machine that can open this folder must have
  its tracker stopped before step 1 and must stay stopped until step 13 finishes and OneDrive shows *Up to date* everywhere. Two live
  SQLite writers on a synced folder corrupt data.
* **OneDrive.** Let it finish syncing before you begin (tray icon: *Up to date*), then **pause sync** (tray -> Pause syncing -> 2 hours)
  for steps 3-12 so a half-written database is never uploaded; resume afterwards and wait for *Up to date*. Back up **outside** OneDrive.
* Do not edit financial data by hand. The two HD sales are recorded only through the app (step 14), after the smoke tests pass.
* No paid AI request is made at any step.
* Commands are PowerShell, run from the project folder. `$PY` is the production interpreter
  (`%LOCALAPPDATA%\PortfolioTracker\venvs\<env>\Scripts\python.exe`, created by the launcher).

## Procedure
1. **Confirm exclusivity.** Owner confirms no other server runs the tracker. `Get-NetTCPConnection -LocalPort 8501 -State Listen` shows only this machine's process.
2. **Graceful shutdown.** In the app use *System -> Prepare Shared Data*, then stop the hidden instance gracefully (Ctrl+C in its console, or close the launcher window; if hidden, `Stop-Process -Id <pid of the process listening on 8501>` without `/F` first, then verify). Confirm port 8501 is free and no `python` process still has `data\portfolio.db` open (`Get-Process python | Select Id,Path`).
3. **Pause OneDrive sync** (see rules).
4. **Timestamped backup outside OneDrive** (`$B = "C:\PortfolioBackups\Portfolio-Tracker-pre-2.3.1-$(Get-Date -Format yyyyMMdd-HHmmss)"`; `New-Item -ItemType Directory $B`):

       foreach ($n in 'portfolio.db','stash_statement_history.sqlite') {
         & $PY -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" "data\$n" "$B\$n"
       }
       Copy-Item data\portfolio.transactions-backup-*.db,data\research_sources.local.json,data\hd_espp_evidence.json,data\holdings.csv,data\.requirements.sha256 $B -ErrorAction SilentlyContinue
       Copy-Item data\ai_runtime $B\ai_runtime -Recurse -ErrorAction SilentlyContinue
       Copy-Item .env $B\env.backup          # keep secured; never commit or share
       Get-ChildItem $B -Recurse -File | Get-FileHash | Export-Csv "$B\SHA256.csv" -NoTypeInformation
       git rev-parse HEAD > "$B\code-commit.txt"; git status --short >> "$B\code-commit.txt"

5. **Integrity checks** on the live files and on the backups:

       foreach ($f in "data\portfolio.db","data\stash_statement_history.sqlite","$B\portfolio.db","$B\stash_statement_history.sqlite") {
         & $PY -c "import sqlite3,sys; c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True); print(sys.argv[1], c.execute('pragma integrity_check').fetchone()[0], c.execute('pragma foreign_key_check').fetchall())" $f }

   Every line must read `ok []`. Stop here on any other result.
6. **Fetch the release candidate** (code only; data is not in Git): `git fetch --tags; git status --short` (nothing unexpected), `git checkout v2.3.1-rc1`.
7. **Dependencies and configuration:** `& $PY -m pip check`; `& $PY release_config_check.py` (all PASS; prints no secrets).
8. **Dividend migration dry run** (read-only; opens the file with `mode=ro` and writes nothing):

       & $PY dividend_mode_migration.py data\portfolio.db

9. **Verify the eligible rows.** Expect exactly **11** lines, all `mode=None annual=0.0 LEGACY_ZERO`, one for each of JEPI, O, SDIV, GOOD, SCHD, IEFA, AGG, APLE, TFLO, HD, NVDA. No `MANUAL_*` or `AUTOMATIC` line is expected. Any other outcome: stop and investigate; do not apply.
10. **Apply and verify** (transactional: all rows or none; the original values are logged in `dividend_mode_migration_log`):

       & $PY dividend_mode_migration.py data\portfolio.db --apply     # note the printed batch id
       & $PY dividend_mode_migration.py data\portfolio.db             # now: 11 x AUTOMATIC, no LEGACY_ZERO
       & $PY dividend_mode_migration.py data\portfolio.db --apply     # idempotent: changed = []
       & $PY -c "import sqlite3; c=sqlite3.connect('data/portfolio.db'); print(c.execute('select count(*) from holdings').fetchone(), c.execute('select sum(shares),sum(amount_invested) from holdings').fetchone(), c.execute('pragma integrity_check').fetchone())"

    Holdings count, total shares and total invested must equal the backup (`$B\portfolio.db`, same query).
11. **Restart** with `Start Portfolio Tracker.bat`; `Invoke-RestMethod http://127.0.0.1:8501/healthz` returns `ok`.
12. **Smoke tests** (no AI): header shows v2.3.1; Holdings shows 11 holdings with every Dividend Mode `automatic` and non-zero estimated annual income after the first price/dividend refresh; HD shows its quantity, cost basis and **no** unresolved-basis banner; Analysis, Insights, Health open and Health shows no calculation discrepancy; Transactions shows no HD activity; HD / ESPP History opens; Holdings CSV, Portfolio report and Structured data download; the log shows zero errors and zero AI requests; cost basis and share totals equal the backup.
13. **Resume OneDrive** and wait for *Up to date*; only then may another machine be started.
14. **Record the HD activity** (separate, owner-driven, after step 13): in Transactions -> Record HD Transaction, enter the Sept reinvestment, then the Equate sale, then the Merrill sale, in execution-date order, reading each confirmation preview. Back up again before this step if desired.

## Rollback
* **Undo only the dividend migration** (service stopped, OneDrive paused): `& $PY dividend_mode_migration.py data\portfolio.db --revert [--batch <id>]`. It restores the logged values and skips any row edited since; re-run the survey to confirm `LEGACY_ZERO` returns.
* **Code only:** stop gracefully; `git checkout v2.3.0`; start with the same launcher (databases are forward-compatible; the added `hd_sale_details`, `hd_account_events` and `dividend_mode_migration_log` tables and the `holdings.cost_basis_status` / `dividend_mode` columns are ignored by 2.3.0).
* **Restore data** (anything looks wrong, including after HD entries): stop gracefully; pause OneDrive; copy `$B\portfolio.db` and `$B\stash_statement_history.sqlite` over `data\` (and the other backed-up data files if changed); verify with the step 5 command and `Get-FileHash` against `$B\SHA256.csv`; start; resume OneDrive. HD entries made after the backup are lost by this path, so note them first.
* **Streamlit fallback:** `Start Portfolio Tracker - Streamlit Rollback.bat` after *Prepare Shared Data*; it no longer overwrites HD's historical ESPP count.
* After any rollback: wait for OneDrive *Up to date* before starting a server anywhere else.
