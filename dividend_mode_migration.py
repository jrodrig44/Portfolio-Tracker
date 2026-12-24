"""Reversible correction of legacy zero dividend overrides in a holdings database.

Older databases stored ``annual_div_per_share = 0`` for every holding with no ``dividend_mode``.  The
dividend resolver reads that as an intentional *manual* override of $0, so projected income is zero.
Dividends are resolved automatically (provider evidence); per-share dividends are never entered by hand
in normal use, so a legacy zero with no explicit mode is a default, not a decision.

Classification (per holding):
  * LEGACY_ZERO       mode NULL/blank and annual_div_per_share == 0 (or NULL)  -> eligible
  * MANUAL_EXPLICIT   mode == 'manual' (any value)                              -> never touched
  * MANUAL_POSITIVE   mode NULL/blank and annual_div_per_share > 0              -> never touched
  * AUTOMATIC         mode == 'automatic'                                       -> nothing to do

Usage (dry run is the default; nothing is written without --apply / --revert):
    python dividend_mode_migration.py <portfolio.db>                 # report only
    python dividend_mode_migration.py <portfolio.db> --apply         # set automatic, log originals
    python dividend_mode_migration.py <portfolio.db> --revert [--batch ID]

Every applied change is logged in the ``dividend_mode_migration_log`` table of the same database, so
``--revert`` restores the exact prior values only into rows whose rowid AND ticker still match the log and whose dividend
setting has not been edited since; anything else is skipped and reported with its reason (never another holding's values).
Stop the application and keep a file backup before applying to a live database.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

LOG_TABLE = "dividend_mode_migration_log"


def _columns(connection: sqlite3.Connection) -> set[str]:
    return {str(row[1]) for row in connection.execute("PRAGMA table_info(holdings)")}


def classify(mode: object, annual: object) -> str:
    text = str(mode or "").strip().lower()
    if text == "manual":
        return "MANUAL_EXPLICIT"
    if text == "automatic":
        return "AUTOMATIC"
    try:
        value = None if annual is None else float(annual)
    except (TypeError, ValueError):
        return "MANUAL_POSITIVE"
    if value is None or value == 0.0:
        return "LEGACY_ZERO"
    return "MANUAL_POSITIVE"


def survey(path: str | Path) -> list[dict]:
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        mode = "dividend_mode" if "dividend_mode" in _columns(connection) else "NULL"
        rows = connection.execute(f"SELECT rowid, ticker, {mode}, annual_div_per_share FROM holdings ORDER BY rowid").fetchall()
    return [{"rowid": r[0], "ticker": r[1], "dividend_mode": r[2], "annual_div_per_share": r[3], "class": classify(r[2], r[3])} for r in rows]


def apply(path: str | Path) -> dict:
    batch = uuid.uuid4().hex[:12]
    changed: list[str] = []
    with closing(sqlite3.connect(Path(path), isolation_level=None)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            columns = _columns(connection)
            if "dividend_mode" not in columns:
                connection.execute("ALTER TABLE holdings ADD COLUMN dividend_mode TEXT")
                columns.add("dividend_mode")
            connection.execute(
                f"CREATE TABLE IF NOT EXISTS {LOG_TABLE} (batch TEXT, rowid_value INTEGER, ticker TEXT, prior_mode TEXT, "
                "prior_annual REAL, prior_effective REAL, prior_reported REAL, applied_at TEXT, reverted_at TEXT)"
            )
            effective = "effective_annual_div_per_share" if "effective_annual_div_per_share" in columns else "NULL"
            reported = "reported_annual_div_per_share" if "reported_annual_div_per_share" in columns else "NULL"
            rows = connection.execute(f"SELECT rowid, ticker, dividend_mode, annual_div_per_share, {effective}, {reported} FROM holdings").fetchall()
            for rowid, ticker, mode, annual, eff, rep in rows:
                if classify(mode, annual) != "LEGACY_ZERO":
                    continue
                connection.execute(
                    f"INSERT INTO {LOG_TABLE} VALUES (?,?,?,?,?,?,?,?,NULL)",
                    (batch, rowid, ticker, mode, annual, eff, rep, datetime.now(timezone.utc).isoformat()),
                )
                assignments = ["dividend_mode='automatic'", "annual_div_per_share=NULL"]
                if effective != "NULL":
                    assignments.append("effective_annual_div_per_share=NULL")
                if reported != "NULL":
                    assignments.append("reported_annual_div_per_share=NULL")
                connection.execute(f"UPDATE holdings SET {', '.join(assignments)} WHERE rowid=?", (rowid,))
                changed.append(str(ticker))
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
    return {"batch": batch, "changed": changed}


def revert(path: str | Path, batch: str | None = None) -> dict:
    restored: list[str] = []
    skipped: list[str] = []
    skipped_reasons: list[dict] = []
    with closing(sqlite3.connect(Path(path), isolation_level=None)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            if connection.execute("SELECT 1 FROM sqlite_master WHERE name=?", (LOG_TABLE,)).fetchone() is None:
                raise SystemExit("No migration log found; nothing to revert.")
            columns = _columns(connection)
            where, params = "reverted_at IS NULL", []
            if batch:
                where += " AND batch=?"
                params.append(batch)
            rows = connection.execute(
                f"SELECT rowid, rowid_value, ticker, prior_mode, prior_annual, prior_effective, prior_reported FROM {LOG_TABLE} WHERE {where}", params
            ).fetchall()
            has_effective = "effective_annual_div_per_share" in columns
            has_reported = "reported_annual_div_per_share" in columns
            for log_id, rowid, ticker, mode, annual, effective, reported in rows:
                current = connection.execute(
                    "SELECT ticker, dividend_mode, annual_div_per_share, "
                    f"{'effective_annual_div_per_share' if has_effective else 'NULL'}, "
                    f"{'reported_annual_div_per_share' if has_reported else 'NULL'} FROM holdings WHERE rowid=?", (rowid,)).fetchone()
                reason = None
                if current is None:
                    reason = "row no longer exists"
                elif str(current[0] or "").strip().upper() != str(ticker or "").strip().upper():
                    reason = f"row identity changed (now {current[0]!s})"  # removed / reordered / re-added: never hand over another holding's settings
                elif str(current[1] or "").strip().lower() != "automatic" or current[2] is not None:
                    reason = "dividend setting edited since the migration"
                if reason:
                    skipped.append(str(ticker))
                    skipped_reasons.append({"ticker": str(ticker), "rowid": rowid, "reason": reason})
                    continue
                assignments, values = ["dividend_mode=?", "annual_div_per_share=?"], [mode, annual]
                # Derived values written after the migration are newer data: restore the originals only into empty cells.
                if has_effective and current[3] is None:
                    assignments.append("effective_annual_div_per_share=?")
                    values.append(effective)
                if has_reported and current[4] is None:
                    assignments.append("reported_annual_div_per_share=?")
                    values.append(reported)
                connection.execute(f"UPDATE holdings SET {', '.join(assignments)} WHERE rowid=? AND ticker IS ?", [*values, rowid, current[0]])
                connection.execute(f"UPDATE {LOG_TABLE} SET reverted_at=? WHERE rowid=?", (datetime.now(timezone.utc).isoformat(), log_id))
                restored.append(str(ticker))
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
    return {"restored": restored, "skipped": skipped, "skipped_reasons": skipped_reasons}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reversible correction of legacy zero dividend overrides.")
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--revert", action="store_true")
    parser.add_argument("--batch")
    args = parser.parse_args(argv)
    if args.apply and args.revert:
        parser.error("choose --apply or --revert")
    if args.revert:
        print(revert(args.database, args.batch))
    elif args.apply:
        print(apply(args.database))
    else:
        for row in survey(args.database):
            print(f"{row['ticker']:<6} mode={row['dividend_mode']!s:<10} annual={row['annual_div_per_share']!s:<8} {row['class']}")
        print("Dry run only. Use --apply to correct LEGACY_ZERO rows (reversible with --revert).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
