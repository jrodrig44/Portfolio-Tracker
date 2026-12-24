@echo off
setlocal
set "SCRIPT_DIR=%~dp0"

rem Graceful, cooperative shutdown of the running (possibly hidden) Portfolio Tracker. Never force-terminates anything.
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%stop_portfolio_tracker.ps1" %*
set "STOP_EXIT_CODE=%ERRORLEVEL%"

if "%STOP_EXIT_CODE%"=="0" exit /b 0

echo.
if "%STOP_EXIT_CODE%"=="1" echo Portfolio Tracker was NOT stopped: the running instance could not be safely identified or signalled.
if "%STOP_EXIT_CODE%"=="2" echo Portfolio Tracker was NOT stopped within the time limit and was not terminated. It may still be finishing a database operation.
if "%STOP_EXIT_CODE%"=="3" echo Portfolio Tracker stopped, but the shutdown could not be fully confirmed. Review the messages above before continuing.
pause
exit /b %STOP_EXIT_CODE%
