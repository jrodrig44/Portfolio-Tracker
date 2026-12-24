# v2.3.2 Windows 11 validation (manual, owner-performed)

Status: **required before relying on v2.3.2 on the Windows 11 server.** v2.3.2 was validated automatically on Windows 10 only (build 19045; Windows PowerShell 5.1 and PowerShell 7). Nothing below has been run on Windows 11 by automation. Do not record Windows 11 as validated until every step passes.

Only one production instance may run at a time. The checkout is shared through OneDrive; the virtual environment is machine-local (`%LOCALAPPDATA%\PortfolioTracker\venvs\portfolio-tracker-<hash>`) and is created on first launch from the checkout path of that machine. v2.3.2 changes no dependencies, no database schema and no data.

## Before starting

1. Confirm the other server is stopped (no `python.exe` for this checkout, port 8501 free) and that OneDrive has finished syncing the checkout; resume OneDrive yourself when you are ready.
2. Record the environment: `winver` (Windows 11 version/build) and `$PSVersionTable.PSVersion` in Windows PowerShell.
3. Take a backup outside OneDrive with SQLite's online backup API (never copy a live `.db`): both `data\portfolio.db` and `data\stash_statement_history.sqlite`; keep earlier backups.
4. `git rev-parse HEAD` must equal the `v2.3.2` tag commit; `git status --short` must show nothing unexpected.

## Checks (record pass/fail and any message text)

1. Start with `Start Portfolio Tracker.bat`: the console reports ready on port 8501; the header shows v2.3.2; Holdings shows 11 holdings, all Dividend Mode `automatic`.
2. Python discovery: `get_production_python.ps1` prints the machine-local interpreter, and `python -m pip check` is clean.
3. Hidden launch: start the application hidden (as it normally runs), then `Stop Portfolio Tracker.bat`: it must report the request acknowledged and exit code 0, the port must be released, and no `python.exe` for this checkout may remain.
4. Repeat start and stop three times; each stop must be graceful.
5. Open the application in a browser, leave the tab open, and stop with `Stop Portfolio Tracker.bat`: it must still stop gracefully within about 30 seconds.
6. Check `logs\nicegui.<date>.<pid>.jsonl` of a stop: `shutdown_requested`, `shutdown_request_acknowledged`, `protected_operation_drain_completed`, `application_shutdown_callback_completed`, `worker_shutdown_started`, `application_shutdown_workers_completed` and `shutdown_process_exit` appear in order with `shutdown_elapsed_ms`, and there is no `web_server_shutdown_stalled` or `process_exit_stalled`.
7. Ctrl+C in the launcher console (when visible) stops gracefully and the batch file reports exit code 0.
8. After each stop, `portfolio.db` and `stash_statement_history.sqlite` have no `-wal`, `-shm` or `-journal` file, and a read-only `PRAGMA integrity_check` returns `ok`.
9. If any step fails, stop, keep the logs, do not force-kill while a write may be in progress, and roll back to v2.3.1 (`git checkout v2.3.1`) as described in `docs/V231_DEPLOYMENT_RUNBOOK.md`.
