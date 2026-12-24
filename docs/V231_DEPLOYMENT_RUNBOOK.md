# v2.3.1 production deployment and rollback runbook

Status: executed for v2.3.1 (see the deployment record in CHANGELOG.md); originally prepared for `v2.3.1-rc2`. Production runs the hidden instance on port 8501 from this OneDrive checkout
(`Start Portfolio Tracker.bat` -> `run_nicegui.ps1` -> `nicegui_app/main.py`). Rollback target for code: tag `v2.3.0` (`8d52b4d`).

## Rules that apply to every step
* **One server at a time.** `data\` lives in the OneDrive-synced checkout, so every other machine that can open this folder must have
  its tracker stopped before step 1 and must stay stopped until step 15 finishes and OneDrive shows *Up to date* everywhere. Two live
  SQLite writers on a synced folder corrupt data.
* **OneDrive.** Let it finish syncing before you begin (tray icon: *Up to date*), then **pause sync** (tray -> Pause syncing -> 2 hours)
  for steps 4-14 so a half-written database is never uploaded; resume afterwards and wait for *Up to date*. Back up **outside** OneDrive.
* **Nothing is ever force-terminated by this procedure.** If a step reports that the application did not stop, stop the runbook and
  investigate; do not kill the process while a database write may be in progress.
* Do not edit financial data by hand. The two HD sales are recorded only through the app (step 16), after the smoke tests pass.
* No paid AI request is made at any step.
* Commands are PowerShell, run from the project folder (the production checkout).

## Graceful shutdown tool (`Stop Portfolio Tracker.bat` / `stop_portfolio_tracker.ps1`)
It finds the listener on port 8501, proves it is *this checkout's* `nicegui_app\main.py` (any other process is refused and left alone),
reads the application's own shutdown-request/acknowledgement paths from that process's environment and creates the request file
(the same cooperative mechanism Ctrl+C uses). The application then rejects new protected writes, lets admitted database operations
finish (up to 20 s), acknowledges, and exits; the tool waits for acknowledgement, process exit, launcher exit and release of port 8501
(default limit 90 s, `-TimeoutSeconds`). Exit codes: `0` stopped (or nothing was running), `1` could not safely identify or signal the
instance (nothing changed), `2` timed out (not terminated; still shutting down or busy), `3` stopped but outcome unconfirmed. It contains no
kill or force path. Verified on disposable instances (hidden launcher): v2.3.1 launcher and the **v2.3.0 launcher** both stop cleanly;
an unrelated Python listener and a listener started without a launcher are refused untouched.
* **Compatibility with the running v2.3.0 launcher:** the request is received by the application itself, so the tool works. Limitation:
  the v2.3.0 launcher does not know about external stops, so it reports "NiceGUI exited unexpectedly" and exits 1; its `Start Portfolio
  Tracker.bat` then waits at `pause` in the hidden window. The stop itself was graceful; close that stray hidden `cmd` window
  (`Get-Process cmd | Where MainWindowTitle -like '*Portfolio*'` or Task Manager) after confirming port 8501 is free. v2.3.1's launcher
  treats this as a normal intentional shutdown (exit 0).
* The tool is not present in the running v2.3.0 checkout, so step 2 extracts it from the tag instead of checking the tag out under a running server.

## Procedure
1. **Confirm exclusivity.** Owner confirms no other server runs the tracker. `Get-NetTCPConnection -LocalPort 8501 -State Listen` shows only this machine's process.
2. **Stage the release tools without touching the running checkout** (read-only fetch; nothing in the working tree changes):

       git fetch --tags
       git rev-parse "v2.3.1-rc2^{commit}"                       # record the exact commit being deployed
       $S = "C:\PortfolioBackups\v2.3.1-tools"; New-Item -ItemType Directory -Force $S | Out-Null
       foreach ($f in 'stop_portfolio_tracker.ps1','get_production_python.ps1') { git show "v2.3.1-rc2:$f" | Set-Content -Encoding UTF8 "$S\$f" }

3. **Discover and validate the production Python** (read-only; safe while production runs). It recomputes the launcher's environment name
   `%LOCALAPPDATA%\PortfolioTracker\venvs\portfolio-tracker-<hash of this checkout path>`, then checks Python 3.12, `pip check` and dependency validation:

       $PY = & powershell -NoProfile -ExecutionPolicy Bypass -File "$S\get_production_python.ps1" -ProjectRoot (Get-Location).Path
       if ($LASTEXITCODE -ne 0 -or -not $PY) { throw "Production Python not validated - stop here." }
       $PY

   (Run against this machine's production environment during preparation: it resolves and validates.)
4. **Pause OneDrive sync** (see rules).
5. **Graceful shutdown of the hidden production instance:**

       powershell -NoProfile -ExecutionPolicy Bypass -File "$S\stop_portfolio_tracker.ps1" -ProjectRoot (Get-Location).Path -Port 8501
       "exit code: $LASTEXITCODE"

   Proceed only on `0`. On `2` wait, then run it again (it is safe to repeat); on `1`/`3` investigate. Then confirm independently:
   port 8501 free (`Get-NetTCPConnection -LocalPort 8501 -State Listen` returns nothing) and no `python` process has `data\portfolio.db` open
   (`Get-Process python | Select Id,Path`). Close any stray paused `cmd` window (see limitation above). Optionally use *System -> Prepare Shared Data* before this step.
6. **Timestamped backup outside OneDrive** (`$B = "C:\PortfolioBackups\Portfolio-Tracker-pre-2.3.1-$(Get-Date -Format yyyyMMdd-HHmmss)"`; `New-Item -ItemType Directory $B`):

       foreach ($n in 'portfolio.db','stash_statement_history.sqlite') {
         & $PY -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" "data\$n" "$B\$n"
       }
       Copy-Item data\portfolio.transactions-backup-*.db,data\research_sources.local.json,data\hd_espp_evidence.json,data\holdings.csv,data\.requirements.sha256 $B -ErrorAction SilentlyContinue
       Copy-Item data\ai_runtime $B\ai_runtime -Recurse -ErrorAction SilentlyContinue
       Copy-Item .env $B\env.backup          # keep secured; never commit or share
       Get-ChildItem $B -Recurse -File | Get-FileHash | Export-Csv "$B\SHA256.csv" -NoTypeInformation
       git rev-parse HEAD > "$B\code-commit.txt"; git status --short >> "$B\code-commit.txt"

7. **Integrity checks** on the live files and on the backups:

       foreach ($f in "data\portfolio.db","data\stash_statement_history.sqlite","$B\portfolio.db","$B\stash_statement_history.sqlite") {
         & $PY -c "import sqlite3,sys; c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True); print(sys.argv[1], c.execute('pragma integrity_check').fetchone()[0], c.execute('pragma foreign_key_check').fetchall())" $f }

   Every line must read `ok []`. Stop here on any other result.
8. **Check out the release candidate** (code only; data is not in Git): `git status --short` (nothing unexpected), then `git checkout v2.3.1-rc2`; confirm `git rev-parse HEAD` equals the commit recorded in step 2.
9. **Dependencies and configuration:** `& $PY -m pip check`; `& $PY release_config_check.py` (all PASS; prints no secrets).
10. **Dividend migration dry run** (read-only; opens the file with `mode=ro` and writes nothing):

       & $PY dividend_mode_migration.py data\portfolio.db

11. **Verify the eligible rows.** Expect exactly **11** lines, all `mode=None annual=0.0 LEGACY_ZERO`, one for each of JEPI, O, SDIV, GOOD, SCHD, IEFA, AGG, APLE, TFLO, HD, NVDA. No `MANUAL_*` or `AUTOMATIC` line is expected. Any other outcome: stop and investigate; do not apply.
12. **Apply and verify** (transactional: all rows or none; the original values are logged in `dividend_mode_migration_log`):

       & $PY dividend_mode_migration.py data\portfolio.db --apply     # note the printed batch id
       & $PY dividend_mode_migration.py data\portfolio.db             # now: 11 x AUTOMATIC, no LEGACY_ZERO
       & $PY dividend_mode_migration.py data\portfolio.db --apply     # idempotent: changed = []
       & $PY -c "import sqlite3; c=sqlite3.connect('data/portfolio.db'); print(c.execute('select count(*) from holdings').fetchone(), c.execute('select sum(shares),sum(amount_invested) from holdings').fetchone(), c.execute('pragma integrity_check').fetchone())"

    Holdings count, total shares and total invested must equal the backup (`$B\portfolio.db`, same query).
13. **Restart** with `Start Portfolio Tracker.bat`; `Invoke-RestMethod http://127.0.0.1:8501/healthz` returns `ok`.
14. **Smoke tests** (no AI): header shows v2.3.1; Holdings shows 11 holdings with every Dividend Mode `automatic` and non-zero estimated annual income after the first price/dividend refresh; HD shows its quantity, cost basis and **no** unresolved-basis banner; Analysis, Insights, Health open and Health shows no calculation discrepancy; Transactions shows no HD activity; HD / ESPP History opens; Holdings CSV, Portfolio report and Structured data download; the log shows zero errors and zero AI requests; cost basis and share totals equal the backup.
15. **Resume OneDrive** and wait for *Up to date*; only then may another machine be started.
16. **Record the HD activity** (separate, owner-driven, after step 15): in Transactions -> Record HD Transaction, enter the Sept reinvestment, then the Equate sale, then the Merrill sale, in execution-date order, reading each confirmation preview. Back up again before this step if desired.

## Rollback
* **Undo only the dividend migration** (service stopped, OneDrive paused): `& $PY dividend_mode_migration.py data\portfolio.db --revert [--batch <id>]`. It restores a row only if its rowid **and** ticker still match the log and its dividend setting is unedited; anything else (removed, re-ordered, re-added or edited rows) is skipped and listed with the reason, never given another holding's values, and newer derived dividend values are not overwritten. Re-run the survey to confirm `LEGACY_ZERO` returns for the restored rows.
* **Code only:** stop gracefully (`Stop Portfolio Tracker.bat`, which exists once the candidate is checked out; for the v2.3.0 checkout use the staged copy from step 2); `git checkout v2.3.0`; start with the same launcher (databases are forward-compatible; the added `hd_sale_details`, `hd_account_events` and `dividend_mode_migration_log` tables and the `holdings.cost_basis_status` / `dividend_mode` columns are ignored by 2.3.0).
* **Restore data** (anything looks wrong, including after HD entries): stop gracefully (as above); pause OneDrive; copy `$B\portfolio.db` and `$B\stash_statement_history.sqlite` over `data\` (and the other backed-up data files if changed); verify with the step 7 command and `Get-FileHash` against `$B\SHA256.csv`; start; resume OneDrive. HD entries made after the backup are lost by this path, so note them first.
* **Streamlit fallback:** `Start Portfolio Tracker - Streamlit Rollback.bat` after *Prepare Shared Data*; it no longer overwrites HD's historical ESPP count.
* After any rollback: wait for OneDrive *Up to date* before starting a server anywhere else.
