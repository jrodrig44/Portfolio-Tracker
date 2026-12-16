# Portfolio Tracker NiceGUI Production UI

NiceGUI is the production Portfolio Tracker interface. Normal Windows startup is:

```text
Start Portfolio Tracker.bat -> run_nicegui.ps1 -> nicegui_app/main.py
```

The server binds to `0.0.0.0:8501`, so it is available at `http://localhost:8501` and over the LAN when local firewall/network policy allows it. Browser auto-open is disabled. The launcher rejects an occupied production port, checks the lightweight `/healthz` endpoint over IPv4 loopback for readiness without waiting for the portfolio page's market-data fetch, and keeps the server attached.

Ctrl+C starts a bounded shutdown: protected operations receive up to 20 seconds to drain inside a 45-second total graceful deadline. Market-worker stop waits at most 5 seconds; the research child receives a stop-file request, then bounded 10-second graceful, 2-second terminate, and 2-second kill waits. Worker joins and subprocess waits run outside NiceGUI's event loop. Research-worker stop outcomes are written atomically to a unique temporary status file for this launcher invocation. The launcher retains observed descendant process identities (PID plus creation time), so a child observed before its parent exits remains eligible for bounded cleanup without risking a recycled PID.

Launcher outcomes are distinct: exit code 0 means intentional graceful shutdown completed; exit code 2 means a worker or server process tree required forced termination and all required exits were confirmed; exit code 1 means startup failure or unexpected application/runtime failure; exit code 3 means shutdown of a worker or process tree could not be confirmed, including startup cleanup failure. A forced stop is not described as safe. Shutdown stage events are in `logs/nicegui.YYYY-MM-DD.PID.jsonl`; active operation names and elapsed durations identify a stalled drain. No process selected merely by port or executable name is terminated.

NiceGUI owns two browser-independent background lifecycles:

- An in-process Market Refresh worker checks the local `exchange-calendars` XNYS schedule every 60 seconds, refreshes Yahoo prices approximately every 5 minutes during regular sessions, and performs one final price refresh about 2 minutes after the actual close. It handles holidays, weekends, early closes, and timezone/DST changes without a market-hours web API.
- One Supplemental Research child process checks persisted, enrolled research jobs approximately every 6 hours. SQLite leases prevent overlapping research work, and AI credits are used only when eligible work runs.

Both start with NiceGUI and stop with it. They continue with zero connected browser clients, but the PowerShell/NiceGUI server process must remain running. The connected browser's separate 20-second UI timer only keeps that page visually current.

NiceGUI and the temporary Streamlit rollback interface share the same project-root `.env` and authoritative databases:

- `data/portfolio.db`
- `data/stash_statement_history.sqlite`

No database synchronization or copy is required. Use **System → Prepare Shared Data** before stopping NiceGUI and launching `Start Portfolio Tracker - Streamlit Rollback.bat`. The rollback interface uses `http://localhost:8502`; run its **Prepare Shared Data** action before returning to production.

The normal launcher creates/repairs `.venv` and installs changed `requirements.txt` dependencies automatically. A usable Python 3 installation is still required on a new machine.

Runtime databases, `.env`, `.nicegui/`, logs, statements, process files, and user-specific state remain local and Git-ignored. Never commit real credentials or private portfolio data.

## Stock sale workflow

Open **Holdings** and select **Sell Ticker**, or open **Transactions** and click
**Record Sale**. The sale dialog requires only:

1. Stock/ticker
2. Shares sold
3. Sale price per share
4. Cash proceeds received

Proceeds calculate automatically from shares multiplied by sale price. The
fourth field may be overridden for an actual brokerage amount. Sales record
the local date automatically and do not create or update a portfolio cash
balance. Remaining shares and amount invested update automatically and every
visible derived section is refreshed.

Both entry points open the same shared dialog. Changing the selected stock
resets shares, price, proceeds, override, confirmation, preview, and
submission state. The selector is searchable, alphabetical, and limited to
active non-HD holdings.


### Closed positions and manual reopening

An active ordinary security has a finite share quantity greater than zero,
including fractional shares. Zero-share positions are historical records, not
current investments. Missing prices do not close a position; when active prices
are incomplete, the app does not identify an unsupported largest holding.
HD beneficial exposure is reconciled before filtering analysis positions.

Selling an entire position removes it from active summaries, allocation, income,
Health, Insights, research scheduling, AI current context, and Holdings CSV.
The original holding row, stable identity, legacy columns, recorded dividends,
statements, and sale transactions remain stored. The editable Holdings grid
continues to show closed rows. Save retains those rows unless explicitly removed.

To reopen JEPI after a complete sale, edit its existing row to **10 shares** and
**$550 Amount Invested**, then save. Its current average cost becomes **$55**;
previous sale proceeds and realized gains remain historical. Do not add a second
grid row for that closed ticker: the grid directs you to reopen the existing row.
The existing add service also reuses an unambiguous closed record. An earlier
sale cannot be reversed over a subsequently reopened position.

A complete sale can be reversed from Transactions when the original identity,
post-sale shares/basis, and subsequent-activity checks still pass. Restoration
uses current price and per-share dividend inputs and keeps the sale marked as
reversed; reversed realized gains no longer count in active transaction totals.

With no active securities, current value, remaining basis, unrealized gain,
projected annual/monthly income, counts, and largest weight are zero. Largest
holding is N/A. Charts and analysis receive empty current-position datasets;
the editor and Transactions remain available. Today's live snapshot can be zero
without erasing older historical values. Reports retain historical transaction
summary information. Sales, reversals, and Holdings saves trigger shared financial
recalculation; market-data outages do not reuse pre-sale quantities.

Supported transactions remain sales and safe reversals. Purchases are entered
manually through Holdings; purchase transaction management and active cash
management are not implemented. Sale proceeds are historical, outside tracked
securities value. Missing prices can leave valuation incomplete and suppress
live snapshots. Existing HD ESPP/DRIP restrictions and Snowball contribution
assumptions remain in effect. Interactive release verification is documented in
[the Phase 1G release readiness report](../PHASE_1G_RELEASE_READINESS.md); automated tests alone do not establish browser
workflow readiness.
