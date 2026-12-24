# Release candidate 2.3.0 — deployment, rollback and verification record

Status: **deployed as 2.3.0** on the media server on 2026-12-23 from `v2.3.0-rc1` (`17f0df4`); see the deployment record at the end.

## Identification
| Item | Value |
| --- | --- |
| Production today | v2.2.0, inferred as commit `8432f3e` (2026-12-15): the production databases have none of the 2.3.0 AI tables. The repository has no tags or deployment marker, so confirm with the owner. |
| Release candidate | the commit containing Phase 5C on top of `e0eaa0c` (create it, then tag it `v2.3.0-rc1` before deploying). |
| Where production runs | this same checkout, via `Start Portfolio Tracker.bat` → `run_nicegui.ps1` → `nicegui_app/main.py`, port 8501 (`/healthz`). No Windows Task Scheduler entry for the application exists on this machine (all 182 tasks inspected); if an entry exists elsewhere it was not found. |
| Dependencies | `requirements.txt` and `requirements-lock.txt` are unchanged between 2.2.0 and the candidate. |

## Production configuration audit
* The launcher, `project_environment.py` and `ai_model_config.py` read AI settings only from the environment and the project-root `.env`. **Code defaults are not the release settings** (transport `unified`, strategy `single`), so the `.env` must set them. The audit could not read the production `.env` (access is denied by policy), so run `python release_config_check.py` on the production machine: it prints PASS/FAIL for the key (set/not set only), `gpt-6.2-sol`, `openai_compatible`, `json_schema_strict`, `segmented_sequential`, `low`, `8500`, validity (`resolve_config`) and the absence of the test-guard variables.
* Manual generation only: `execute_manual_analysis` has exactly one caller, the toolbar button. The market worker (`start_market_refresh_worker`, 5-minute price refresh in sessions) and the research worker (public research disabled unless `PORTFOLIO_PUBLIC_RESEARCH_ENABLED=true`) never call the provider.
* No dependency on private acceptance material: `git grep` finds no import of, or reference to, `data/phase5c-private`, the acceptance guard, review fixtures or `phase5b5` in application code; those live in the git-ignored `data/phase5c-private`.
* Credentials: only `.env.example` is tracked; `.env`, databases, logs and `data/` are ignored.

## Data compatibility (read-only snapshots of production, disposable copies only)
Production `portfolio.db` (integrity ok): holdings 11 rows/29 columns, portfolio_cash, transactions 0, supplemental research tables, `ai_analysis_snapshot` (old 6-column schema, 0 rows). `stash_statement_history.sqlite` (integrity ok): ESPP documents/transactions/lots/checkpoints, statement imports and history, live snapshots.
* **Startup needs no migration**: starting the candidate on a copy left holdings, cash, transactions and all statement/ESPP tables byte-for-byte equal (only routine market/research timestamps moved).
* **Migrations occur lazily and are additive**: the first successful AI save adds `metadata_json` to `ai_analysis_snapshot`, creates `ai_analysis_history` and archives any existing assessment into it (an online backup file `*.ai-backup-*.db` is written first); the Investor Profile table is created on first save. A rehearsal with a legacy assessment preserved it in history and left holdings untouched.
* Do not copy the isolated test assessments or databases into production.

## Deployment procedure (Windows, existing launcher)
1. Choose a quiet time. In the running app use **System → Prepare Shared Data**, then stop the server gracefully (Ctrl+C in its console, or close the launcher window); confirm port 8501 is free: `Get-NetTCPConnection -LocalPort 8501 -State Listen`.
2. Back up (service stopped) to a dated folder, for example `C:\PortfolioBackups\2.3.0-<date>\`: `data\portfolio.db`, `data\stash_statement_history.sqlite`, `data\portfolio.transactions-backup-*.db`, `data\research_sources.local.json`, `data\hd_espp_evidence.json`, `data\holdings.csv`, `data\ai_runtime\`, the `Statements\` folder, `.env` (store securely) and `data\.requirements.sha256`. Verify each database: `python -c "import sqlite3,sys;print(sqlite3.connect(sys.argv[1]).execute('pragma integrity_check').fetchone())" <copy>`.
3. Record the current commit: `git rev-parse HEAD` and `git status --short` (nothing unexpected).
4. Check out the candidate: `git fetch && git checkout v2.3.0-rc1`.
5. Dependencies: start via `Start Portfolio Tracker.bat` (it creates or repairs the machine-local environment and validates the lock), or manually `"%LOCALAPPDATA%\PortfolioTracker\venvs\<env>\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-lock.txt` then `-m dependency_validation --requirements requirements.txt --lock requirements-lock.txt` and `-m pip check`.
6. Confirm configuration: `python release_config_check.py` (all PASS).
7. Start with `Start Portfolio Tracker.bat`. Verify: `Invoke-RestMethod http://127.0.0.1:8501/healthz` returns `ok`; the header shows v2.3.0; Holdings shows 11 holdings; Analysis, Insights, Health, AI Analysis open; the AI page shows "Not yet analyzed" (or the legacy one) and **no request is sent**; `data\portfolio.db` row counts for holdings/transactions match the backup.
8. Only then, optionally, click **Run AI Analysis** once (three paid requests) and confirm one new history entry.

## Rollback
* **Code only** (databases are forward-compatible; the 2.2.0 code started and loaded all 11 holdings against a migrated database in rehearsal): stop gracefully; `git checkout 8432f3e` (or the recorded commit); start with the same launcher.
* **Restore data** (if data looks wrong): stop the server; copy the backed-up `portfolio.db` and `stash_statement_history.sqlite` over `data\`; verify with the integrity command and by comparing hashes (`Get-FileHash`); start. Rehearsed on disposable copies: a restored database matched its backup hash and integrity check.
* **Streamlit fallback** remains available: `Start Portfolio Tracker - Streamlit Rollback.bat` (use Prepare Shared Data first).

## Rehearsal record (disposable data only; production untouched)
Candidate started on copies of both production databases (healthz ok, all tabs and the AI page rendered, legacy assessment displayed); first-save migration, history archive and profile creation verified; v2.2.0 code started against the migrated copy; database restore verified by hash. Zero provider requests and zero SEC requests.

## Deployment record (media server, 2026-12-23)
* Deployed `v2.3.0-rc1` (`17f0df4`) plus the `.gitignore` update (`24f949f`) and the release commit; version label changed from "under development" to release. Rollback target `8432f3e`.
* Pre-deployment backup outside OneDrive (`C:\PortfolioBackups\Portfolio-Tracker-pre-2.3.0-<timestamp>`): both databases via the online backup API (integrity ok), local data files, Statements, configuration, with a SHA256 manifest and `ROLLBACK.txt`.
* Startup: the launcher could not use the Microsoft Store Python (it redirects `%LOCALAPPDATA%`, so the machine-local environment failed validation) and, started from a PowerShell 7 session, lost the built-in module path (`Get-FileHash`). `run_nicegui.ps1` now restores the module path and skips Store Python so the existing winget fallback installs a standard per-user Python 3.12 (done here); the launcher then created the machine-local environment and installed the locked dependencies unattended.
* Smoke tests: port 8501 and `/healthz` ok; v2.3.0; 11 holdings and cost basis $17,239.10 identical to the backup; ESPP/statement/history tables identical (only the routine live snapshot value and research timestamp changed); Analysis, Insights, Health and AI pages render; the three exports download; Yahoo sector load gives 83.84% coverage with AGG/TFLO confirmed unavailable and not re-requested; market worker running; zero AI requests and zero errors in the log.
* Task Scheduler is not configured (not requested).
