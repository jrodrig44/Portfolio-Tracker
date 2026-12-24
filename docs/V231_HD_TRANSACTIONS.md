# v2.3.1 HD transactions, cost-basis handling and dividend-mode correction

Status: under development (not released or deployed). No figures here belong to any individual portfolio.

## Recording HD activity

Holdings > *Sell HD* and Transactions > *Record HD Transaction* open one dialog with seven types:
ESPP purchase, Dividend reinvestment, Cash dividend, Transfer between accounts, Partial sale, Complete sale and
Documented balance reconciliation. A sale needs only the account, execution date, shares, price and net proceeds
(*Use all available shares* fills Sell All); fees and remaining balances are calculated; settlement date, itemized fees and
cost basis are optional. Every type shows a confirmation preview before saving, is idempotent per submission, blocks an
identical repeat unless acknowledged, and is reversed from Transactions (the row stays, marked REVERSED).

* **Dates.** A reinvestment keeps two meanings: the *reinvestment (acquisition) date* is the transaction date; the optional
  *dividend record date* is stored separately and also used to match an imported statement that lists the record date,
  so an acquisition is never counted twice. Imported Equate dividend rows carry the statement's first date, which is the record
  date column.
* **Fractional residual.** A leftover of at most 0.0001 share after a full sale is kept (never silently rounded). The owner may
  confirm full liquidation: original quantities stay intact and the residual is stored as a separate audited adjustment.
  Larger leftovers and overselling stay blocked.
* **Cost basis.** A missing basis never blocks a sale. Gains are recorded as *reconstructed* unless a broker document states the
  realized gain (*broker-reported*). When the remaining cost is unknown (or only fractional dust remains) it is labelled unresolved
  and withheld from cost, unrealized gain, return and totals; all other calculations continue. After complete liquidation shares,
  value, cost, projected income and concentration are zero while history stays intact and ESPP contributions continue. A new
  acquisition after unresolved dust starts a fresh cost (reversible).
* **Lifetime analytics.** Recorded ESPP purchases and DRIPs that no imported statement contains yet are added to the documented
  ESPP / DRIP economics (separately); matched ones are not counted again.
* **History page.** "Difference Requires Review" reports a *documentation coverage gap*, not shares held: the imported statements contain no
  acquisition record for some shares that were held at some point (opening balances before the first statement and transfers whose
  source lots are not in the imported history). The difference is identical before and after sales, reopening and new purchases because
  recorded activity moves the statement-derived balance and the live holding by the same quantity. Current ownership, valuation, income,
  cost basis and future purchases come from checkpoint-reconciled custody and the holdings record and are unaffected; the gap only
  withholds lifetime-return metrics. No historical record is created or altered to close it.
  activity) differs from the live holding; the page states the exact quantity. Custody balances reconcile separately via checkpoints.

## Correcting legacy zero dividend overrides

Older databases stored `annual_div_per_share = 0` with no `dividend_mode`; the resolver reads that as an intentional manual $0.
Dividends are resolved automatically, so a legacy zero is a default. `dividend_mode_migration.py` reports (default dry run),
applies and reverts the correction:

    python dividend_mode_migration.py data\portfolio.db            # report: LEGACY_ZERO / MANUAL_* / AUTOMATIC per holding
    python dividend_mode_migration.py data\portfolio.db --apply    # mode -> automatic, override cleared, originals logged
    python dividend_mode_migration.py data\portfolio.db --revert   # restores the logged values (skips rows edited since)

Explicit manual rows and positive legacy values are never touched; the manual-override feature is unchanged. Stop the app and back
up `portfolio.db` before applying to the live database.

## Tests and isolation

`PORTFOLIO_TRACKER_SKIP_DOTENV` (set by `tests/__init__.py`, `tests/test_00_environment_isolation.py` and the isolated runner) keeps the
ambient production `.env` out of the suite without reading or changing it.
