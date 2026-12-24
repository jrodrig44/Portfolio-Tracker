"""Home Depot (HD) transaction workflow for Merrill and Equate / Computershare.

HD is held in two custodians.  Combined beneficial ownership is derived from
documented custody checkpoints rolled forward through later events.  Owner
entered HD activity (sales, ESPP purchases, dividend reinvestments, cash
dividends, transfers and documented balance reconciliations) is applied to that
roll-forward without touching imported statement history, and:

* a sale reduces only the selling account (and combined ownership once); it is
  never a transfer;
* activity dated on or before a custodian's latest documented balance is
  refused, so a balance that already reflects an event is never adjusted twice;
* statement rows that match an owner-entered event are reconciled; ambiguous
  matches are never merged silently;
* sale proceeds are history only (destination ``recorded``): never investable
  cash and never a contribution input;
* cost basis is never assumed: sold-lot and remaining basis stay ``UNRESOLVED``
  until documented basis is supplied, and unsupported gains are withheld;
* broker-reported and reconstructed gains are stored separately;
* a documented fractional-precision residual can be liquidated only with
  explicit owner confirmation and is stored as a separate audited adjustment.

All amounts use ``Decimal`` and are stored as exact decimal strings.  Each
write is one ``BEGIN IMMEDIATE`` SQLite transaction.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

from hd_espp_evidence import EVIDENCE_PATH, merge_hd_evidence
from hd_espp_history import HD_HISTORY_DB_PATH, HDESPPHistoryService
from hd_espp_reconciliation import roll_forward_current_custody
from portfolio_transactions import (
    TransactionReversalError,
    TransactionService,
    TransactionValidationError,
    ZERO,
    decimal_value,
    money,
    pretty_decimal,
)

LOGGER = logging.getLogger("portfolio_tracker")

HD_ACCOUNTS = ("Merrill", "Equate")
HD_ACCOUNT_LABELS = {"Merrill": "Merrill", "Equate": "Equate / Computershare"}
HD_PROCEEDS_DESTINATION = "recorded"
BASIS_UNRESOLVED = "UNRESOLVED"
BASIS_METHODS = ("BROKER_REPORTED", "RECONSTRUCTED")
FEE_FIELDS = ("commission", "exchange_commission", "payment_fee", "other_fees")
EVENT_TYPES = ("ESPP_PURCHASE", "DIVIDEND_REINVESTMENT", "CASH_DIVIDEND", "TRANSFER", "BALANCE_RECONCILIATION")
EVENT_LABELS = {
    "ESPP_PURCHASE": "ESPP purchase", "DIVIDEND_REINVESTMENT": "Dividend reinvestment",
    "CASH_DIVIDEND": "Cash dividend", "TRANSFER": "Transfer between accounts",
    "BALANCE_RECONCILIATION": "Documented balance reconciliation",
}
STATUS_UNRESOLVED = "UNRESOLVED"
STATUS_OWNER = "OWNER_PROVIDED"
MATCH_DAY_WINDOW = 3
SHARE_EPSILON = Decimal("0.00000001")
MATCH_SHARE_TOLERANCE = Decimal("0.000001")
# A leftover this small is a documented fractional-display difference, not a real position.
RESIDUAL_TOLERANCE = Decimal("0.0001")


class HDSaleError(TransactionValidationError):
    """Raised when an HD transaction is invalid, blocked, or inconsistent with custody."""


def _dec(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except Exception:
        return None
    return parsed if parsed.is_finite() else None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def normalize_account(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text.startswith("merrill"):
        return "Merrill"
    if text.startswith(("equate", "computershare", "equateplus")):
        return "Equate"
    raise HDSaleError("Select the account: Merrill or Equate / Computershare.")


def _history_custodian(row: dict[str, Any]) -> str:
    source_text = f"{row.get('source_location') or ''} {row.get('source') or ''}"
    return "Merrill" if "Merrill" in source_text else "Equate"


# ---------------------------------------------------------------------------
# Additive storage
# ---------------------------------------------------------------------------

DETAIL_DDL = """
CREATE TABLE IF NOT EXISTS hd_sale_details (
    transaction_id TEXT PRIMARY KEY,
    account TEXT NOT NULL,
    execution_date TEXT NOT NULL,
    settlement_date TEXT,
    commission TEXT NOT NULL DEFAULT '0',
    exchange_commission TEXT NOT NULL DEFAULT '0',
    payment_fee TEXT NOT NULL DEFAULT '0',
    other_fees TEXT NOT NULL DEFAULT '0',
    unclassified_fees TEXT NOT NULL DEFAULT '0',
    total_fees TEXT NOT NULL DEFAULT '0',
    basis_status TEXT NOT NULL DEFAULT 'UNRESOLVED',
    basis_source TEXT NOT NULL DEFAULT '',
    basis_recorded_at TEXT,
    holdings_scope TEXT NOT NULL DEFAULT '',
    holdings_adjusted TEXT NOT NULL DEFAULT '0',
    merrill_before TEXT NOT NULL DEFAULT '0',
    equate_before TEXT NOT NULL DEFAULT '0',
    merrill_after TEXT NOT NULL DEFAULT '0',
    equate_after TEXT NOT NULL DEFAULT '0',
    statement_match TEXT NOT NULL DEFAULT 'PENDING_STATEMENT',
    residual_shares TEXT NOT NULL DEFAULT '0',
    residual_confirmed INTEGER NOT NULL DEFAULT 0,
    status_before TEXT,
    status_after TEXT,
    remaining_cost_source TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id)
)
"""
DETAIL_ADDED_COLUMNS = {
    "residual_shares": "TEXT NOT NULL DEFAULT '0'", "residual_confirmed": "INTEGER NOT NULL DEFAULT 0",
    "status_before": "TEXT", "status_after": "TEXT", "remaining_cost_source": "TEXT NOT NULL DEFAULT ''",
}
EVENT_DDL = """
CREATE TABLE IF NOT EXISTS hd_account_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    account TEXT NOT NULL,
    counter_account TEXT,
    event_date TEXT NOT NULL,
    settlement_date TEXT,
    record_date TEXT,
    cost_status_reset TEXT,
    shares TEXT NOT NULL DEFAULT '0',
    unit_price TEXT,
    market_price TEXT,
    amount TEXT,
    gross_amount TEXT,
    fees TEXT,
    holdings_scope TEXT NOT NULL DEFAULT '',
    holdings_shares_delta TEXT NOT NULL DEFAULT '0',
    holdings_cost_delta TEXT NOT NULL DEFAULT '0',
    espp_acquired_delta TEXT NOT NULL DEFAULT '0',
    holdings_shares_after TEXT,
    holdings_cost_after TEXT,
    merrill_after TEXT,
    equate_after TEXT,
    statement_match TEXT NOT NULL DEFAULT 'PENDING_STATEMENT',
    notes TEXT NOT NULL DEFAULT '',
    submission_token TEXT,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    created_sequence INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    reversed_at TEXT
)
"""


def ensure_schema(connection: sqlite3.Connection) -> None:
    connection.execute(DETAIL_DDL)
    existing = {row[1] for row in connection.execute("PRAGMA table_info(hd_sale_details)")}
    for name, definition in DETAIL_ADDED_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE hd_sale_details ADD COLUMN {name} {definition}")
    connection.execute(EVENT_DDL)
    event_columns = {row[1] for row in connection.execute("PRAGMA table_info(hd_account_events)")}
    for column in ("record_date", "cost_status_reset"):
        if column not in event_columns:
            connection.execute(f"ALTER TABLE hd_account_events ADD COLUMN {column} TEXT")
    holdings_columns = {row[1] for row in connection.execute("PRAGMA table_info(holdings)")}
    if holdings_columns and "cost_basis_status" not in holdings_columns:
        connection.execute("ALTER TABLE holdings ADD COLUMN cost_basis_status TEXT")


def _readonly(path: Path | str | None):
    if path is None or not Path(path).is_file():
        return None
    return sqlite3.connect("file:" + Path(path).resolve().as_posix() + "?mode=ro", uri=True, timeout=30)


def load_recorded_hd_sales(portfolio_path: Path | str | None, *, active_only: bool = True) -> list[dict[str, Any]]:
    """Read recorded HD sales without creating or migrating the database."""
    connection = _readonly(portfolio_path)
    if connection is None:
        return []
    try:
        with closing(connection):
            connection.row_factory = sqlite3.Row
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "hd_sale_details" not in tables or "transactions" not in tables:
                return []
            sql = (
                "SELECT t.transaction_id,t.ticker,t.transaction_status,t.created_sequence,t.shares,"
                "t.price_per_share,t.gross_proceeds,t.net_proceeds,t.explicit_fees,t.proceeds_adjustment,"
                "t.cost_basis_sold,t.cost_basis_method,t.realized_gain_loss,t.realized_return_pct,"
                "t.shares_before,t.shares_after,t.cost_basis_before,t.cost_basis_after,t.notes,t.created_at,"
                "t.reversed_at,d.* FROM transactions t JOIN hd_sale_details d ON d.transaction_id=t.transaction_id"
            )
            if active_only:
                sql += " WHERE t.transaction_status='ACTIVE'"
            sql += " ORDER BY d.execution_date, t.created_sequence"
            return [dict(row) for row in connection.execute(sql)]
    except sqlite3.Error:
        LOGGER.exception("Recorded HD sale lookup failed")
        return []


def load_recorded_hd_events(portfolio_path: Path | str | None, *, active_only: bool = True) -> list[dict[str, Any]]:
    connection = _readonly(portfolio_path)
    if connection is None:
        return []
    try:
        with closing(connection):
            connection.row_factory = sqlite3.Row
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "hd_account_events" not in tables:
                return []
            sql = "SELECT * FROM hd_account_events"
            if active_only:
                sql += " WHERE status='ACTIVE'"
            sql += " ORDER BY event_date, created_sequence"
            return [dict(row) for row in connection.execute(sql)]
    except sqlite3.Error:
        LOGGER.exception("Recorded HD event lookup failed")
        return []


def _custody_row(kind: str, event_id: str, day: Any, settlement: Any, shares: Any, account: str, **extra: Any) -> dict[str, Any]:
    row = {
        "transaction_fingerprint": f"recorded-{kind.lower()}:{event_id}", "recorded_sale_id": event_id,
        "transaction_type": kind, "transaction_date": day, "settlement_date": settlement,
        "shares": str(shares), "source": account, "source_location": account,
        "source_account_type": "Recorded activity", "source_document": "owner-recorded HD activity",
    }
    row.update(extra)
    return row


def _match_history(transactions: list[dict[str, Any]], kinds: set[str], account: str, quantity: Decimal,
                   anchors: list[date]) -> list[dict[str, Any]]:
    found = []
    for row in transactions:
        if row.get("transaction_type") not in kinds or row.get("source_account_type") == "Realized lot":
            continue
        if row.get("recorded_sale_match") or _history_custodian(row) != account:
            continue
        shares, day = _dec(row.get("shares")), _date(row.get("transaction_date"))
        if shares is None or day is None or abs(abs(shares) - quantity) > MATCH_SHARE_TOLERANCE:
            continue
        if any(abs((day - anchor).days) <= MATCH_DAY_WINDOW for anchor in anchors):
            found.append(row)
    return found


def apply_recorded_activity(state: dict[str, Any], sales: Iterable[dict[str, Any]] = (),
                            events: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """Return merged HD history state that includes owner-recorded activity.

    A statement row that unambiguously matches a recorded sale or acquisition is
    tagged so custody counts the economic event once.  Ambiguous candidates are
    never merged: they become review items (custody reconciliation reads
    incomplete) while the recorded event stays authoritative.
    """
    merged = dict(state)
    transactions = [dict(row) for row in state.get("transactions", [])]
    checkpoints = [dict(row) for row in state.get("position_checkpoints", [])]
    matches: dict[str, dict[str, Any]] = {}
    injected: list[dict[str, Any]] = []

    def match(identifier: str, kinds: set[str], account: str, quantity: Decimal, anchors: list[date]) -> None:
        candidates = _match_history(transactions, kinds, account, quantity, anchors)
        if len(candidates) == 1:
            candidates[0]["recorded_sale_match"] = identifier
            matches[identifier] = {"status": "MATCHED", "count": 1}
        elif len(candidates) > 1:
            for row in candidates:
                row["transaction_type"] = "SALE_REVIEW" if "SALE" in kinds else "ACQUISITION_REVIEW"
                row["notes"] = (str(row.get("notes") or "") + " Ambiguous match to recorded HD activity").strip()
            matches[identifier] = {"status": "AMBIGUOUS", "count": len(candidates)}
        else:
            matches[identifier] = {"status": "PENDING_STATEMENT", "count": 0}

    for sale in sales:
        sale_id = str(sale["transaction_id"])
        quantity = _dec(sale["shares"]) or ZERO
        anchors = [d for d in (_date(sale["execution_date"]), _date(sale.get("settlement_date"))) if d]
        match(sale_id, {"SALE"}, sale["account"], quantity, anchors)
        injected.append(_custody_row("RECORDED_SALE", sale_id, sale["execution_date"], sale.get("settlement_date"),
                                     sale["shares"], sale["account"], amount=str(sale["net_proceeds"]),
                                     fees=str(sale.get("total_fees") or "0"), purchase_price=str(sale.get("price_per_share") or "")))
        residual = _dec(sale.get("residual_shares")) or ZERO
        if residual > ZERO:
            injected.append(_custody_row("RECORDED_RESIDUAL", sale_id, sale["execution_date"], sale.get("settlement_date"),
                                         residual, sale["account"]))
    for event in events:
        event_id, kind, account = str(event["event_id"]), event["event_type"], event["account"]
        quantity = _dec(event.get("shares")) or ZERO
        anchors = [d for d in (_date(event["event_date"]), _date(event.get("settlement_date")), _date(event.get("record_date"))) if d]
        if kind == "BALANCE_RECONCILIATION":
            checkpoints.append({
                "checkpoint_date": event["event_date"], "custodian": "Computershare" if account == "Equate" else "Merrill",
                "shares": quantity, "source_document": "owner-documented balance", "source_type": "owner_reconciliation",
                "confidence": "HIGH", "notes": event.get("notes") or "",
            })
            matches[event_id] = {"status": "DOCUMENTED_BALANCE", "count": 0}
        elif kind == "CASH_DIVIDEND":
            injected.append(_custody_row("RECORDED_CASH_DIVIDEND", event_id, event["event_date"], None, "0", account,
                                         amount=str(event.get("amount") or "0")))
            matches[event_id] = {"status": "CASH_ONLY", "count": 0}
        elif kind == "TRANSFER":
            injected.append(_custody_row("RECORDED_TRANSFER", event_id, event["event_date"], event.get("settlement_date"),
                                         quantity, account, from_account=account, to_account=event.get("counter_account")))
            matches[event_id] = {"status": "OWNER_RECORDED", "count": 0}
        else:
            match(event_id, {kind}, account, quantity, anchors)
            injected.append(_custody_row("RECORDED_ACQUISITION", event_id, event["event_date"], event.get("settlement_date"),
                                         quantity, account, acquisition_kind=kind, amount=str(event.get("amount") or ""),
                                         purchase_price=str(event.get("unit_price") or "")))
    merged["transactions"] = transactions + injected
    merged["position_checkpoints"] = checkpoints
    merged["recorded_sale_matches"] = matches
    return merged


def apply_recorded_sales(state: dict[str, Any], recorded_sales: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Backward-compatible alias for sale-only application."""
    return apply_recorded_activity(state, recorded_sales, ())


def reconstruct_hd_ownership_with_recorded(rows: Iterable[dict[str, Any]], live_shares: Any = None,
                                           transfer_lots: Iterable[dict[str, Any]] = ()):
    """Statement-lot ownership reconstruction that also reflects owner-recorded activity.

    Recorded acquisitions add and recorded sales / residual adjustments subtract shares, except where an
    imported statement row already contains the activity (tagged ``recorded_sale_match``): that row is
    already inside the reconstruction and must not be counted twice.  The remaining live difference is
    recomputed so it reports only what is genuinely unexplained.
    """
    from hd_ownership import LIVE_TOLERANCE, reconstruct_hd_ownership
    rows = list(rows)
    ownership = reconstruct_hd_ownership(rows, live_shares, list(transfer_lots))
    matched = {str(row.get("recorded_sale_match")) for row in rows if row.get("recorded_sale_match")}
    delta = ZERO
    for row in rows:
        kind = row.get("transaction_type")
        if kind not in ("RECORDED_ACQUISITION", "RECORDED_SALE", "RECORDED_RESIDUAL") or str(row.get("recorded_sale_id")) in matched:
            continue
        quantity = _dec(row.get("shares")) or ZERO
        delta += quantity if kind == "RECORDED_ACQUISITION" else -quantity
    summary = ownership.summary
    summary["recorded_activity_shares"] = delta
    if delta != ZERO:
        summary["reconstructed_remaining_shares"] = summary["reconstructed_remaining_shares"] + delta
        live = summary.get("live_hd_shares")
        if live is not None:
            difference = summary["reconstructed_remaining_shares"] - live
            summary["reconciliation_difference"] = difference
            summary["reconciliation_status"] = ("MATCHED" if difference == 0 else "WITHIN_TOLERANCE"
                                                 if abs(difference) <= LIVE_TOLERANCE else "DIFFERENCE_REQUIRES_REVIEW")
    return ownership


def hd_custody(state: dict[str, Any]) -> dict[str, Any]:
    return roll_forward_current_custody(
        state.get("transactions", []), state.get("position_checkpoints", []), state.get("failed_transfers", [])
    )


def latest_checkpoint_dates(state: dict[str, Any]) -> dict[str, date]:
    aliases = {"Computershare": "Equate", "EquatePlus": "Equate", "Equate": "Equate", "Merrill": "Merrill"}
    dates: dict[str, date] = {}
    for row in state.get("position_checkpoints", []):
        account, at = aliases.get(str(row.get("custodian"))), _date(row.get("checkpoint_date"))
        if account and at and (account not in dates or at > dates[account]):
            dates[account] = at
    return dates


def summarize_recorded_sales(sales: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate active recorded HD sales; broker and reconstructed gains stay separate."""
    rows = list(sales)
    total = lambda key: sum((_dec(r.get(key)) or ZERO for r in rows), ZERO)  # noqa: E731
    broker = [r for r in rows if r.get("basis_status") == "BROKER_REPORTED"]
    rebuilt = [r for r in rows if r.get("basis_status") == "RECONSTRUCTED"]
    unresolved = [r for r in rows if r.get("basis_status") == BASIS_UNRESOLVED]
    gain = lambda group: sum((_dec(r.get("realized_gain_loss")) or ZERO for r in group), ZERO)  # noqa: E731
    return {
        "sale_count": len(rows),
        "shares_sold": total("shares"),
        "gross_proceeds": total("gross_proceeds"),
        "total_fees": total("total_fees"),
        "net_proceeds": total("net_proceeds"),
        "residual_shares_adjusted": total("residual_shares"),
        "unresolved_basis_sale_count": len(unresolved),
        "unresolved_basis_shares": sum((_dec(r["shares"]) or ZERO for r in unresolved), ZERO),
        "unresolved_basis_net_proceeds": sum((_dec(r["net_proceeds"]) or ZERO for r in unresolved), ZERO),
        "broker_reported_realized_gain": gain(broker) if broker else None,
        "reconstructed_realized_gain": gain(rebuilt) if rebuilt else None,
        "basis_verification_status": (
            "UNVERIFIED_SOLD_LOT_BASIS_PENDING" if unresolved else ("RESOLVED" if rows else "NO_RECORDED_SALES")
        ),
        "by_account": {
            account: {
                "sale_count": sum(1 for r in rows if r["account"] == account),
                "shares_sold": sum((_dec(r["shares"]) or ZERO for r in rows if r["account"] == account), ZERO),
            }
            for account in HD_ACCOUNTS
        },
        "sales": [
            {k: (str(v) if isinstance(v, Decimal) else v) for k, v in {
                "transaction_id": r["transaction_id"], "account": r["account"],
                "execution_date": r["execution_date"], "settlement_date": r.get("settlement_date"),
                "shares": r["shares"], "net_proceeds": r["net_proceeds"],
                "basis_status": r["basis_status"], "statement_match": r.get("statement_match"),
            }.items()}
            for r in rows
        ],
    }


def combined_realized_gains(documented_gain: Any, sales: Iterable[dict[str, Any]],
                            matches: dict[str, Any] | None = None) -> dict[str, Any]:
    """Keep historical statement gains and owner-recorded gains separate; combine only when they cannot overlap.

    * ``historical_documented_gain`` comes from imported statement lots (their own documented basis).
    * Recorded sales keep their basis label: reconstructed amounts are never called broker-reported or tax-adjusted.
    * A recorded sale matched to a statement row is counted once (inside the documented figure); an ambiguous match
      withholds the combined figure; sales with unresolved basis contribute no gain; all are listed.
    * ``combined_documented_and_recorded_gain`` is None (with the reason) unless the scopes are compatible.
    """
    matches = matches or {}
    documented = _dec(documented_gain)
    rows = [r for r in sales if str(r.get("transaction_status") or "ACTIVE").upper() == "ACTIVE"]   # reversed sales never count
    labels = {"BROKER_REPORTED": "broker_reported", "RECONSTRUCTED": "reconstructed"}
    by_account: dict[str, dict[str, Decimal]] = {}
    totals = {"broker_reported": ZERO, "reconstructed": ZERO}
    overlap: list[dict[str, Any]] = []
    ambiguous = False
    unresolved: list[dict[str, Any]] = []
    for row in rows:
        status = str((matches.get(str(row.get("transaction_id"))) or {}).get("status") or row.get("statement_match") or "PENDING_STATEMENT")
        label = labels.get(row.get("basis_status"))
        entry = {"transaction_id": row.get("transaction_id"), "account": row.get("account"),
                 "execution_date": row.get("execution_date"), "statement_match": status}
        gain = _dec(row.get("realized_gain_loss"))
        if label is None or gain is None:
            unresolved.append({**entry, "net_proceeds": str(_dec(row.get("net_proceeds")) or ZERO), "reason": "Sold-lot basis is not documented"})
            continue
        if status in ("MATCHED", "AMBIGUOUS"):
            # MATCHED: the imported statement already contains this sale, so its gain is counted once, inside the
            # documented figure. AMBIGUOUS: it cannot be told apart from a statement row, so nothing is combined.
            overlap.append({**entry, "gain": str(gain), "basis": label})
            if status == "AMBIGUOUS":
                ambiguous = True
            continue
        totals[label] += gain
        bucket = by_account.setdefault(str(row.get("account")), {"broker_reported": ZERO, "reconstructed": ZERO})
        bucket[label] += gain
    recorded_total = totals["broker_reported"] + totals["reconstructed"]
    reasons = []
    if documented is None:
        reasons.append("no historical documented realized gain is available")
    if ambiguous:
        reasons.append("a recorded sale cannot be uniquely matched to an imported statement row")
    if unresolved:
        reasons.append("a recorded sale has unresolved basis documentation")
    combined = None if reasons else documented + recorded_total
    return {
        "historical_documented_gain": documented,
        "historical_documented_basis": "Imported statement realized lots with documented basis",
        "recorded_by_account": by_account,
        "recorded_broker_reported_gain": totals["broker_reported"] if any(r.get("basis_status") == "BROKER_REPORTED" for r in rows) else None,
        "recorded_reconstructed_gain": totals["reconstructed"] if any(r.get("basis_status") == "RECONSTRUCTED" for r in rows) else None,
        "recorded_total_gain": recorded_total,
        "combined_documented_and_recorded_gain": combined,
        "combined_unavailable_reason": ("Not combined: " + "; ".join(reasons) + ".") if reasons else None,
        "overlapping_recorded_sales": overlap,
        "unresolved_recorded_sales": unresolved,
        "basis_note": ("Historical documented gain uses statement lots; recorded December gains are owner-reconstructed from "
                       "entered basis, not broker-reported or tax-adjusted. Components keep their own labels."),
    }


def summarize_recorded_events(events: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(events)
    return {
        "event_count": len(rows),
        "by_type": {kind: sum(1 for r in rows if r["event_type"] == kind) for kind in EVENT_TYPES},
        "acquired_shares": sum((_dec(r["shares"]) or ZERO for r in rows if r["event_type"] in ("ESPP_PURCHASE", "DIVIDEND_REINVESTMENT")), ZERO),
        "cash_dividends": sum((_dec(r.get("amount")) or ZERO for r in rows if r["event_type"] == "CASH_DIVIDEND"), ZERO),
    }


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

def _near(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= SHARE_EPSILON


class HDSaleService:
    """Preview, record, reconcile, and reverse HD activity for both custodians."""

    def __init__(
        self,
        portfolio_path: Path | str,
        history_path: Path | str = HD_HISTORY_DB_PATH,
        evidence_path: Path | str = EVIDENCE_PATH,
    ):
        self.portfolio_path = Path(portfolio_path)
        self.history_path = Path(history_path)
        self.evidence_path = Path(evidence_path)
        self.ledger = TransactionService(self.portfolio_path)
        with closing(self.ledger._connect()) as connection:
            ensure_schema(connection)
            connection.commit()

    # -- shared state --------------------------------------------------------
    def _history_state(self) -> dict[str, Any]:
        if not self.history_path.is_file():
            raise HDSaleError("HD custody records are unavailable; the transaction cannot be validated.")
        try:
            return merge_hd_evidence(HDESPPHistoryService(db_path=self.history_path).state(), self.evidence_path)
        except Exception as exc:
            raise HDSaleError("HD custody records could not be read; the transaction cannot be validated.") from exc

    def _hd_row(self, connection: sqlite3.Connection) -> sqlite3.Row:
        rows = connection.execute(
            "SELECT rowid AS _holding_id, * FROM holdings WHERE UPPER(TRIM(ticker))='HD'"
        ).fetchall()
        if len(rows) != 1:
            raise HDSaleError("Exactly one HD holding is required to record HD activity.")
        return rows[0]

    def _active_sales(self, connection: sqlite3.Connection) -> list[dict[str, Any]]:
        return [dict(r) for r in connection.execute(
            "SELECT t.*, d.account, d.execution_date, d.settlement_date, d.total_fees, d.basis_status, "
            "d.statement_match, d.residual_shares FROM transactions t JOIN hd_sale_details d "
            "ON d.transaction_id=t.transaction_id WHERE t.transaction_status='ACTIVE' "
            "ORDER BY d.execution_date, t.created_sequence")]

    def _active_events(self, connection: sqlite3.Connection) -> list[dict[str, Any]]:
        return [dict(r) for r in connection.execute(
            "SELECT * FROM hd_account_events WHERE status='ACTIVE' ORDER BY event_date, created_sequence")]

    def _custody_with_activity(self, connection: sqlite3.Connection, history: dict[str, Any]):
        merged = apply_recorded_activity(history, self._active_sales(connection), self._active_events(connection))
        return hd_custody(merged), merged

    @staticmethod
    def _next_sequence(connection: sqlite3.Connection) -> int:
        a = connection.execute("SELECT COALESCE(MAX(created_sequence),0) FROM transactions").fetchone()[0]
        b = connection.execute("SELECT COALESCE(MAX(created_sequence),0) FROM hd_account_events").fetchone()[0]
        return int(max(a, b)) + 1

    @staticmethod
    def _scope(holdings_shares: Decimal, merrill: Decimal, equate: Decimal) -> str:
        # Holdings records either the combined beneficial quantity (the production convention) or
        # Merrill custody alone.  When Equate is empty the two coincide; combined wins so a later
        # Equate acquisition (or a reopened position) updates Holdings consistently.
        if _near(holdings_shares, merrill + equate):
            return "combined_beneficial"
        if _near(holdings_shares, merrill):
            return "merrill_custody"
        return "unreconciled"

    @staticmethod
    def _scope_message(holdings_shares: Decimal, merrill: Decimal, equate: Decimal) -> str:
        return (
            f"The HD holdings quantity ({pretty_decimal(holdings_shares)}) matches neither Merrill custody "
            f"({pretty_decimal(merrill)}) nor combined beneficial ownership ({pretty_decimal(merrill + equate)}); "
            "reconcile Holdings before recording HD activity."
        )

    def _base_context(self, connection: sqlite3.Connection, history: dict[str, Any]) -> dict[str, Any]:
        row = self._hd_row(connection)
        holdings_shares = _dec(row["shares"]) or ZERO
        custody, merged = self._custody_with_activity(connection, history)
        merrill, equate = custody.get("merrill_shares"), custody.get("equate_shares")
        context = {
            "row": row, "holdings_shares": holdings_shares, "custody": custody, "merged": merged,
            "merrill": merrill, "equate": equate,
            "complete": bool(custody.get("reconciliation_complete")) and merrill is not None and equate is not None,
        }
        context["scope"] = self._scope(holdings_shares, merrill, equate) if context["complete"] else "unknown"
        return context

    # -- sale preview --------------------------------------------------------
    def preview(
        self,
        *,
        account: Any,
        trade_date: str,
        shares: Any = None,
        price: Any,
        net_proceeds: Any,
        settlement_date: str | None = None,
        fees: dict[str, Any] | None = None,
        acknowledge_possible_duplicate: bool = False,
        sold_basis: Any = None,
        basis_method: str | None = None,
        remaining_cost: Any = None,
        confirm_full_liquidation: bool = False,
        sell_all: bool = False,
    ) -> dict[str, Any]:
        """Side-effect-free calculation.  ``blocking`` lists reasons a save is refused."""
        with closing(self.ledger._connect()) as connection:
            return self._preview(
                connection, history=self._history_state(), account=account, trade_date=trade_date, shares=shares,
                price=price, net_proceeds=net_proceeds, settlement_date=settlement_date, fees=fees,
                acknowledge_possible_duplicate=acknowledge_possible_duplicate, sold_basis=sold_basis,
                basis_method=basis_method, remaining_cost=remaining_cost,
                confirm_full_liquidation=confirm_full_liquidation, sell_all=sell_all)

    def _preview(self, connection, *, history, account, trade_date, shares, price, net_proceeds,
                 settlement_date=None, fees=None, acknowledge_possible_duplicate=False, sold_basis=None,
                 basis_method=None, remaining_cost=None, confirm_full_liquidation=False, sell_all=False) -> dict[str, Any]:
        blocking: list[str] = []
        warnings: list[str] = []
        acct = normalize_account(account)
        execution = _date(trade_date)
        if execution is None:
            blocking.append("Trade (execution) date must use YYYY-MM-DD format.")
        elif execution > date.today():
            blocking.append("Future-dated sales are not allowed.")
        settlement = _date(settlement_date) if settlement_date else None
        if settlement_date and settlement is None:
            blocking.append("Settlement date must use YYYY-MM-DD format.")
        elif settlement and execution and settlement < execution:
            blocking.append("Settlement date cannot precede the execution date.")
        context = self._base_context(connection, history)
        merrill, equate, holdings_shares = context["merrill"], context["equate"], context["holdings_shares"]
        result: dict[str, Any] = {
            "account": acct, "account_label": HD_ACCOUNT_LABELS[acct], "trade_date": trade_date,
            "settlement_date": settlement_date or None, "blocking": blocking, "warnings": warnings,
            "holding_shares_before": holdings_shares, "custody_complete": context["complete"],
            "available_shares": None, "merrill_before": merrill, "equate_before": equate,
            "fee_breakdown": {name: ZERO for name in FEE_FIELDS},
        }
        if not context["complete"]:
            blocking.append("HD custody reconciliation is incomplete; resolve the Statement History issues before recording a sale.")
            return result
        available = merrill if acct == "Merrill" else equate
        combined_before = merrill + equate
        result.update(available_shares=available, combined_before=combined_before, holdings_scope=context["scope"])
        sold = available if sell_all else _dec(shares)
        px, net = _dec(price), _dec(net_proceeds)
        if sold is None or sold <= 0:
            blocking.append("Shares sold must be greater than zero.")
        if px is None or px <= 0:
            blocking.append("Sale price per share must be greater than zero.")
        if net is None or net < 0:
            blocking.append("Net proceeds must be zero or greater.")
        fee_parts: dict[str, Decimal] = {}
        for name in FEE_FIELDS:
            raw = (fees or {}).get(name)
            value = _dec(raw) if raw not in (None, "") else ZERO
            if value is None or value < 0:
                blocking.append(f"Fee '{name.replace('_', ' ')}' must be zero or greater.")
                value = ZERO
            fee_parts[name] = money(value)
        result["fee_breakdown"] = fee_parts
        if context["scope"] == "unreconciled":
            blocking.append(self._scope_message(holdings_shares, merrill, equate))
        checkpoints = latest_checkpoint_dates(history)
        if execution and acct in checkpoints and execution <= checkpoints[acct]:
            blocking.append(
                f"The latest documented {HD_ACCOUNT_LABELS[acct]} balance is dated {checkpoints[acct].isoformat()}; "
                "it already includes activity through that date, so recording this sale would deduct the shares twice.")
        residual = ZERO
        if sold is not None and sold > 0:
            remainder = available - sold
            if sold > available:
                blocking.append(
                    f"Cannot sell {pretty_decimal(sold)} shares from {HD_ACCOUNT_LABELS[acct]}: only "
                    f"{pretty_decimal(available)} shares are available (short by {pretty_decimal(sold - available)}). "
                    "Record the missing acquisition (for example an ESPP purchase or dividend reinvestment) first.")
            elif ZERO < remainder <= RESIDUAL_TOLERANCE:
                result["residual_candidate"] = remainder
                if confirm_full_liquidation:
                    residual = remainder
                    warnings.append(
                        f"Owner-confirmed full liquidation: the remaining {pretty_decimal(remainder)} shares are recorded as a "
                        "separate fractional-precision adjustment; the sale quantity is preserved.")
                else:
                    warnings.append(
                        f"{pretty_decimal(remainder)} shares would remain. If the account is fully liquidated, confirm full "
                        "liquidation to record that fractional precision difference as an audited adjustment.")
            elif confirm_full_liquidation and remainder > RESIDUAL_TOLERANCE:
                blocking.append(
                    f"{pretty_decimal(remainder)} shares would remain, which is more than a fractional-precision difference "
                    f"({pretty_decimal(RESIDUAL_TOLERANCE)}); full liquidation cannot be confirmed.")
            after_account = available - sold - residual
            result.update(
                shares_sold=sold, residual_shares=residual, remaining_account_shares=after_account,
                merrill_after=after_account if acct == "Merrill" else merrill,
                equate_after=after_account if acct == "Equate" else equate,
            )
            combined_after = combined_before - sold - residual
            result["combined_after"] = result["remaining_combined_shares"] = combined_after
            removed = sold + residual
            if context["scope"] == "combined_beneficial":
                adjusted = removed
            elif context["scope"] == "merrill_custody":
                adjusted = removed if acct == "Merrill" else ZERO
            else:
                adjusted = ZERO
            result["holdings_adjusted"] = adjusted
            result["holding_shares_after"] = holdings_shares - adjusted
            result["full_liquidation"] = combined_after == ZERO
        if px is not None and sold is not None and sold > 0 and px > 0:
            gross = money(sold * px)
            result["gross_proceeds"] = gross
            if net is not None and net >= 0:
                total_fees = gross - money(net)
                result["net_proceeds"] = money(net)
                result["total_fees"] = total_fees
                explicit = sum(fee_parts.values(), ZERO)
                if total_fees < 0:
                    blocking.append("Net proceeds cannot exceed gross proceeds.")
                elif explicit > total_fees:
                    blocking.append("Itemized fees exceed the total fees implied by gross minus net proceeds.")
                else:
                    result["itemized_fees"] = explicit
                    result["unclassified_fees"] = total_fees - explicit
        # Cost basis: optional, never assumed.
        self._basis_preview(result, context, sold_basis, basis_method, remaining_cost, blocking, warnings)
        duplicates = [s for s in self._active_sales(connection)
                      if s["account"] == acct and s["execution_date"] == trade_date
                      and _dec(s["shares"]) == sold and _dec(s["price_per_share"]) == px]
        result["possible_duplicate_ids"] = [d["transaction_id"] for d in duplicates]
        if duplicates and not acknowledge_possible_duplicate:
            blocking.append("An identical active sale is already recorded for this account and date (possible duplicate).")
        if sold is not None and sold > 0 and _match_history(
                [dict(r) for r in history.get("transactions", [])], {"SALE"}, acct, sold,
                [d for d in (execution, settlement) if d]):
            blocking.append("An imported statement already contains a matching sale; it is reconciled by import and must not be entered again.")
        return result

    def _basis_preview(self, result, context, sold_basis, basis_method, remaining_cost, blocking, warnings) -> None:
        row = context["row"]
        cost_before = _dec(row["amount_invested"]) or ZERO
        status_before = row["cost_basis_status"] if "cost_basis_status" in row.keys() else None
        result.update(cost_before=cost_before, cost_status_before=status_before)
        basis = _dec(sold_basis) if sold_basis not in (None, "") else None
        remaining = _dec(remaining_cost) if remaining_cost not in (None, "") else None
        if sold_basis not in (None, "") and (basis is None or basis < 0):
            blocking.append("Sold-lot cost basis must be zero or greater.")
            basis = None
        if remaining_cost not in (None, "") and (remaining is None or remaining < 0):
            blocking.append("Remaining invested cost must be zero or greater.")
            remaining = None
        method = basis_method or None
        if basis is not None:
            if method not in BASIS_METHODS:
                blocking.append("Choose the basis source: broker-reported or reconstructed.")
            result["sold_basis"] = basis
        result["basis_method"] = method if basis is not None and method in BASIS_METHODS else None
        result["basis_status"] = result["basis_method"] or BASIS_UNRESOLVED
        net = result.get("net_proceeds")
        if basis is not None and result["basis_method"] and net is not None:
            gain = money(net - basis)
            result["realized_gain"] = gain
            result["realized_return_pct"] = None if basis == ZERO else (gain / basis * Decimal(100)).quantize(Decimal("0.01"))
        else:
            result["realized_gain"] = None
            warnings.append("Sold-lot cost basis was not entered: no realized gain is recorded and none is claimed.")
        if result.get("full_liquidation"):
            result.update(cost_after=ZERO, cost_status_after=None, remaining_cost_state="LIQUIDATED")
            return
        if remaining is not None:
            result.update(cost_after=remaining, cost_status_after=STATUS_OWNER, remaining_cost_state="OWNER_PROVIDED")
        elif (result.get("remaining_combined_shares") or ZERO) > ZERO and (result.get("remaining_combined_shares") or ZERO) <= RESIDUAL_TOLERANCE:
            # Only fractional dust remains. Subtracting sold-lot basis from a stored basis that may disagree with the
            # documented lots would leave an unsupported cost on a worthless residual (a fake loss): withhold it.
            result.update(cost_after=cost_before, cost_status_after=STATUS_UNRESOLVED, remaining_cost_state=STATUS_UNRESOLVED)
            warnings.append("Only a fractional residual remains: its cost basis is unresolved and withheld (confirm full liquidation to close the position).")
        elif basis is not None and status_before != STATUS_UNRESOLVED:
            derived = cost_before - basis
            if derived < ZERO:
                blocking.append("Sold-lot basis exceeds the stored HD invested amount; enter the remaining invested cost explicitly.")
                derived = ZERO
            result.update(cost_after=derived, cost_status_after=status_before, remaining_cost_state="DERIVED")
        else:
            result.update(cost_after=cost_before, cost_status_after=STATUS_UNRESOLVED, remaining_cost_state=STATUS_UNRESOLVED)
            warnings.append("Remaining HD cost basis is unresolved: gains, returns and unrealized results are withheld until it is documented.")

    # -- sale record ---------------------------------------------------------
    @staticmethod
    def _signature(details: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(details, sort_keys=True, default=str).encode()).hexdigest()

    def record_sale(
        self,
        *,
        account: Any,
        trade_date: str,
        shares: Any = None,
        price: Any,
        net_proceeds: Any,
        settlement_date: str | None = None,
        fees: dict[str, Any] | None = None,
        notes: str = "",
        confirmed: bool = False,
        submission_token: str | None = None,
        acknowledge_possible_duplicate: bool = False,
        sold_basis: Any = None,
        basis_method: str | None = None,
        basis_source: str = "",
        remaining_cost: Any = None,
        confirm_full_liquidation: bool = False,
        sell_all: bool = False,
    ) -> dict[str, Any]:
        if not confirmed:
            raise HDSaleError("Sale requires final confirmation.")
        acct = normalize_account(account)
        history = self._history_state()
        signature = self._signature({
            "kind": "sale", "account": acct, "trade_date": trade_date, "settlement_date": settlement_date or None,
            "shares": None if sell_all else str(_dec(shares)), "sell_all": bool(sell_all), "price": str(_dec(price)),
            "net": str(_dec(net_proceeds)), "fees": {k: str(_dec((fees or {}).get(k)) or "0") for k in FEE_FIELDS},
            "notes": notes.strip(), "sold_basis": str(_dec(sold_basis)), "basis_method": basis_method,
            "remaining_cost": str(_dec(remaining_cost)), "liquidate": bool(confirm_full_liquidation),
        })
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_schema(connection)
            if submission_token:
                existing = connection.execute(
                    "SELECT transaction_id,submission_signature FROM transaction_submission_tokens WHERE submission_token=?",
                    (submission_token,)).fetchone()
                if existing:
                    if existing["submission_signature"] not in (None, signature):
                        raise HDSaleError("This submission token is already bound to different sale details.")
                    done = connection.execute("SELECT * FROM transactions WHERE transaction_id=?",
                                              (existing["transaction_id"],)).fetchone()
                    if done is not None:
                        connection.rollback()
                        return dict(done)
            preview = self._preview(
                connection, history=history, account=acct, trade_date=trade_date, shares=shares, price=price,
                net_proceeds=net_proceeds, settlement_date=settlement_date, fees=fees,
                acknowledge_possible_duplicate=acknowledge_possible_duplicate, sold_basis=sold_basis,
                basis_method=basis_method, remaining_cost=remaining_cost,
                confirm_full_liquidation=confirm_full_liquidation, sell_all=sell_all)
            if preview["blocking"]:
                raise HDSaleError(" ".join(preview["blocking"]))
            row = self._hd_row(connection)
            holding_id = int(row["_holding_id"])
            columns = {str(r[1]) for r in connection.execute("PRAGMA table_info(holdings)").fetchall()}
            identity = str(row["holding_identity"]) if "holding_identity" in columns and row["holding_identity"] else None
            shares_before = decimal_value(row["shares"] if row["shares"] is not None else ZERO)
            cost_before = decimal_value(row["amount_invested"] if row["amount_invested"] is not None else ZERO)
            sold, residual = preview["shares_sold"], preview["residual_shares"]
            shares_after = ZERO if preview["full_liquidation"] else preview["holding_shares_after"]
            cost_after, status_after = preview["cost_after"], preview["cost_status_after"]
            status_before = preview["cost_status_before"]
            transaction_id = uuid.uuid4().hex
            sequence = self._next_sequence(connection)
            method = preview["basis_method"] or BASIS_UNRESOLVED
            gain = preview["realized_gain"]
            note = (notes or "").strip()
            connection.execute(
                """INSERT INTO transactions (
                    transaction_id,transaction_submission_token,holding_identity,ticker,transaction_type,
                    transaction_date,shares,price_per_share,gross_proceeds,net_proceeds,explicit_fees,
                    proceeds_adjustment,fees,cost_basis_sold,cost_basis_method,realized_gain_loss,
                    realized_return_pct,proceeds_destination,shares_before,shares_after,cost_basis_before,
                    cost_basis_after,notes,created_at,created_sequence,transaction_status
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (transaction_id, submission_token, identity, "HD", "SELL", trade_date,
                 pretty_decimal(sold), pretty_decimal(decimal_value(price)), pretty_decimal(preview["gross_proceeds"]),
                 pretty_decimal(preview["net_proceeds"]), pretty_decimal(preview["itemized_fees"]),
                 pretty_decimal(preview["unclassified_fees"]), "0",
                 pretty_decimal(preview["sold_basis"]) if method != BASIS_UNRESOLVED else "0", method,
                 pretty_decimal(gain) if gain is not None else "0",
                 pretty_decimal(preview["realized_return_pct"]) if method != BASIS_UNRESOLVED and preview.get("realized_return_pct") is not None else None,
                 HD_PROCEEDS_DESTINATION, pretty_decimal(shares_before), pretty_decimal(shares_after),
                 pretty_decimal(cost_before), pretty_decimal(cost_after),
                 (f"HD sale from {HD_ACCOUNT_LABELS[acct]}. {note}").strip(), " ", sequence, "ACTIVE"))
            connection.execute("UPDATE transactions SET created_at=datetime('now') WHERE transaction_id=?", (transaction_id,))
            fee_parts = preview["fee_breakdown"]
            connection.execute(
                """INSERT INTO hd_sale_details (
                    transaction_id,account,execution_date,settlement_date,commission,exchange_commission,
                    payment_fee,other_fees,unclassified_fees,total_fees,basis_status,basis_source,
                    basis_recorded_at,holdings_scope,holdings_adjusted,merrill_before,equate_before,merrill_after,
                    equate_after,statement_match,residual_shares,residual_confirmed,status_before,status_after,
                    remaining_cost_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (transaction_id, acct, trade_date, settlement_date or None,
                 pretty_decimal(fee_parts["commission"]), pretty_decimal(fee_parts["exchange_commission"]),
                 pretty_decimal(fee_parts["payment_fee"]), pretty_decimal(fee_parts["other_fees"]),
                 pretty_decimal(preview["unclassified_fees"]), pretty_decimal(preview["total_fees"]), method,
                 (basis_source or "").strip(), None if method == BASIS_UNRESOLVED else _now(connection),
                 preview["holdings_scope"], pretty_decimal(preview["holdings_adjusted"]),
                 pretty_decimal(preview["merrill_before"]), pretty_decimal(preview["equate_before"]),
                 pretty_decimal(preview["merrill_after"]), pretty_decimal(preview["equate_after"]),
                 "PENDING_STATEMENT", pretty_decimal(residual), 1 if residual > ZERO else 0,
                 status_before, status_after, preview["remaining_cost_state"]))
            if submission_token:
                connection.execute(
                    "INSERT OR IGNORE INTO transaction_submission_tokens (submission_token,transaction_id,"
                    "submission_signature,created_at) VALUES (?,?,?,datetime('now'))",
                    (submission_token, transaction_id, signature))
            connection.execute(
                "UPDATE holdings SET shares=?, amount_invested=?, cost_basis_status=? WHERE rowid=?",
                (pretty_decimal(shares_after), pretty_decimal(cost_after), status_after, holding_id))
            self.ledger._update_derived_holding_columns(connection, row=row, holding_id=holding_id,
                                                        shares=shares_after, cost_basis=cost_after)
            connection.commit()
            LOGGER.info("HD sale recorded", extra={"transaction_id": transaction_id})
            return self.ledger.get_transaction_after_commit(transaction_id)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # -- other HD transactions ----------------------------------------------
    def preview_event(
        self,
        *,
        event_type: str,
        account: Any,
        event_date: str,
        shares: Any = None,
        unit_price: Any = None,
        amount: Any = None,
        gross_amount: Any = None,
        fees: Any = None,
        market_price: Any = None,
        counter_account: Any = None,
        settlement_date: str | None = None,
        record_date: str | None = None,
        acknowledge_possible_duplicate: bool = False,
    ) -> dict[str, Any]:
        with closing(self.ledger._connect()) as connection:
            return self._preview_event(
                connection, history=self._history_state(), event_type=event_type, account=account,
                event_date=event_date, shares=shares, unit_price=unit_price, amount=amount, gross_amount=gross_amount,
                fees=fees, market_price=market_price, counter_account=counter_account,
                settlement_date=settlement_date, record_date=record_date, acknowledge_possible_duplicate=acknowledge_possible_duplicate)

    def _preview_event(self, connection, *, history, event_type, account, event_date, shares=None, unit_price=None,
                       amount=None, gross_amount=None, fees=None, market_price=None, counter_account=None,
                       settlement_date=None, record_date=None, acknowledge_possible_duplicate=False) -> dict[str, Any]:
        blocking: list[str] = []
        warnings: list[str] = []
        if event_type not in EVENT_TYPES:
            raise HDSaleError("Unsupported HD transaction type.")
        acct = normalize_account(account)
        counter = normalize_account(counter_account) if event_type == "TRANSFER" else None
        if event_type == "TRANSFER" and counter == acct:
            blocking.append("A transfer needs two different accounts.")
        day = _date(event_date)
        if day is None:
            blocking.append("Date must use YYYY-MM-DD format.")
        elif day > date.today():
            blocking.append("Future-dated transactions are not allowed.")
        if settlement_date and _date(settlement_date) is None:
            blocking.append("Settlement date must use YYYY-MM-DD format.")
        if record_date:
            record_day = _date(record_date)
            if record_day is None:
                blocking.append("Record date must use YYYY-MM-DD format.")
            elif day and record_day > day:
                blocking.append("The dividend record date cannot be after the reinvestment (acquisition) date.")
        qty, amt = _dec(shares), _dec(amount)
        gross, fee = _dec(gross_amount), _dec(fees)
        needs_shares = event_type != "CASH_DIVIDEND"
        if needs_shares and (qty is None or qty < 0 or (qty == 0 and event_type != "BALANCE_RECONCILIATION")):
            blocking.append("Shares must be greater than zero." if event_type != "BALANCE_RECONCILIATION" else "Documented balance must be zero or greater.")
        if event_type in ("ESPP_PURCHASE", "DIVIDEND_REINVESTMENT", "CASH_DIVIDEND") and (amt is None or amt <= 0):
            blocking.append({"ESPP_PURCHASE": "Employee contribution must be greater than zero.",
                             "DIVIDEND_REINVESTMENT": "Reinvested amount must be greater than zero.",
                             "CASH_DIVIDEND": "Dividend amount must be greater than zero."}[event_type])
        if event_type == "DIVIDEND_REINVESTMENT" and gross is not None and fee is not None and amt is not None \
                and money(gross - fee) != money(amt):
            blocking.append("Gross dividend minus fees must equal the reinvested amount.")
        context = self._base_context(connection, history)
        merrill, equate = context["merrill"], context["equate"]
        result = {"event_type": event_type, "event_label": EVENT_LABELS[event_type], "account": acct,
                  "account_label": HD_ACCOUNT_LABELS[acct], "counter_account": counter, "event_date": event_date,
                  "blocking": blocking, "warnings": warnings, "custody_complete": context["complete"],
                  "merrill_before": merrill, "equate_before": equate, "holding_shares_before": context["holdings_shares"],
                  "shares": qty, "amount": amt, "holdings_scope": context["scope"]}
        if not context["complete"]:
            blocking.append("HD custody reconciliation is incomplete; resolve the Statement History issues first.")
            return result
        row = context["row"]
        holdings_shares = context["holdings_shares"]
        cost_before = _dec(row["amount_invested"]) or ZERO
        checkpoints = latest_checkpoint_dates(history)
        gate_accounts = [acct] + ([counter] if counter else [])
        if day and event_type != "BALANCE_RECONCILIATION":
            for gated in gate_accounts:
                if gated in checkpoints and day <= checkpoints[gated]:
                    blocking.append(
                        f"The latest documented {HD_ACCOUNT_LABELS[gated]} balance is dated {checkpoints[gated].isoformat()}; "
                        "it already includes activity through that date, so recording this would count it twice.")
        if event_type == "BALANCE_RECONCILIATION" and day and acct in checkpoints and day < checkpoints[acct]:
            blocking.append(f"A later documented {HD_ACCOUNT_LABELS[acct]} balance ({checkpoints[acct].isoformat()}) already exists.")
        merrill_after, equate_after = merrill, equate
        delta_shares = delta_cost = espp_delta = ZERO
        cost_reset = False
        before = merrill if acct == "Merrill" else equate
        scope = context["scope"]
        if qty is not None and day:
            if event_type in ("ESPP_PURCHASE", "DIVIDEND_REINVESTMENT"):
                after = before + qty
                merrill_after, equate_after = (after, equate) if acct == "Merrill" else (merrill, after)
                delta_shares, delta_cost, espp_delta = qty, (amt or ZERO), qty
                if ZERO < holdings_shares <= RESIDUAL_TOLERANCE and (row["cost_basis_status"] if "cost_basis_status" in row.keys() else None) == STATUS_UNRESOLVED:
                    # The stored cost belonged to shares that are now only fractional dust: the new acquisition starts
                    # a fresh, documented cost instead of inheriting an unresolved legacy amount.
                    delta_cost = (amt or ZERO) - cost_before
                    cost_reset = True
                if scope == "merrill_custody" and acct != "Merrill":
                    delta_shares = delta_cost = ZERO
            elif event_type == "TRANSFER":
                if qty > before:
                    blocking.append(f"Cannot transfer {pretty_decimal(qty)} shares: only {pretty_decimal(before)} are in {HD_ACCOUNT_LABELS[acct]}.")
                if counter:
                    out_after, in_after = before - qty, (merrill if counter == "Merrill" else equate) + qty
                    merrill_after = out_after if acct == "Merrill" else in_after
                    equate_after = out_after if acct == "Equate" else in_after
                    if scope == "merrill_custody":
                        delta_shares = qty if counter == "Merrill" else -qty
            elif event_type == "BALANCE_RECONCILIATION":
                merrill_after, equate_after = (qty, equate) if acct == "Merrill" else (merrill, qty)
                if scope in ("combined_beneficial", "unreconciled"):
                    delta_shares = (merrill_after + equate_after) - holdings_shares
                elif scope == "merrill_custody" and acct == "Merrill":
                    delta_shares = qty - holdings_shares
        if scope == "unreconciled" and event_type != "BALANCE_RECONCILIATION":
            blocking.append(self._scope_message(holdings_shares, merrill, equate))
        result.update(merrill_after=merrill_after, equate_after=equate_after,
                      combined_after=merrill_after + equate_after, holding_shares_delta=delta_shares,
                      holding_cost_delta=delta_cost, espp_acquired_delta=espp_delta,
                      holding_shares_after=holdings_shares + delta_shares, holding_cost_after=cost_before + delta_cost,
                      cost_status_reset=cost_reset)
        if event_type == "CASH_DIVIDEND":
            warnings.append("Cash dividends do not change share ownership.")
        duplicates = [e for e in self._active_events(connection) if e["event_type"] == event_type and e["account"] == acct
                      and e["event_date"] == event_date and _dec(e["shares"]) == (qty if qty is not None else ZERO)
                      and _dec(e.get("amount")) == amt]
        result["possible_duplicate_ids"] = [d["event_id"] for d in duplicates]
        if duplicates and not acknowledge_possible_duplicate:
            blocking.append("An identical active transaction is already recorded (possible duplicate).")
        kinds = {event_type} if event_type in ("ESPP_PURCHASE", "DIVIDEND_REINVESTMENT") else set()
        if kinds and qty is not None and day and _match_history(
                [dict(r) for r in history.get("transactions", [])], kinds, acct, qty,
                [d for d in (day, _date(settlement_date), _date(record_date)) if d]):
            blocking.append("An imported statement already contains a matching transaction; it is reconciled by import and must not be entered again.")
        return result

    def record_event(
        self,
        *,
        event_type: str,
        account: Any,
        event_date: str,
        shares: Any = None,
        unit_price: Any = None,
        amount: Any = None,
        gross_amount: Any = None,
        fees: Any = None,
        market_price: Any = None,
        counter_account: Any = None,
        settlement_date: str | None = None,
        record_date: str | None = None,
        notes: str = "",
        confirmed: bool = False,
        submission_token: str | None = None,
        acknowledge_possible_duplicate: bool = False,
    ) -> dict[str, Any]:
        if not confirmed:
            raise HDSaleError("The transaction requires final confirmation.")
        history = self._history_state()
        signature = self._signature({
            "kind": event_type, "account": str(account), "counter": str(counter_account), "date": event_date,
            "settlement": settlement_date, "record": record_date or None, "shares": str(_dec(shares)), "price": str(_dec(unit_price)),
            "amount": str(_dec(amount)), "gross": str(_dec(gross_amount)), "fees": str(_dec(fees)),
            "market": str(_dec(market_price)), "notes": notes.strip()})
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_schema(connection)
            if submission_token:
                existing = connection.execute(
                    "SELECT event_id FROM hd_account_events WHERE submission_token=?", (submission_token,)).fetchone()
                if existing:
                    stored = connection.execute("SELECT * FROM hd_account_events WHERE event_id=?", (existing["event_id"],)).fetchone()
                    bound = connection.execute(
                        "SELECT submission_signature FROM transaction_submission_tokens WHERE submission_token=?",
                        (submission_token,)).fetchone()
                    if bound and bound["submission_signature"] not in (None, signature):
                        raise HDSaleError("This submission token is already bound to different transaction details.")
                    connection.rollback()
                    return dict(stored)
            preview = self._preview_event(
                connection, history=history, event_type=event_type, account=account, event_date=event_date,
                shares=shares, unit_price=unit_price, amount=amount, gross_amount=gross_amount, fees=fees,
                market_price=market_price, counter_account=counter_account, settlement_date=settlement_date,
                record_date=record_date, acknowledge_possible_duplicate=acknowledge_possible_duplicate)
            if preview["blocking"]:
                raise HDSaleError(" ".join(preview["blocking"]))
            row = self._hd_row(connection)
            holding_id = int(row["_holding_id"])
            shares_after, cost_after = preview["holding_shares_after"], preview["holding_cost_after"]
            event_id = uuid.uuid4().hex
            connection.execute(
                """INSERT INTO hd_account_events (
                    event_id,event_type,account,counter_account,event_date,settlement_date,record_date,cost_status_reset,shares,unit_price,
                    market_price,amount,gross_amount,fees,holdings_scope,holdings_shares_delta,holdings_cost_delta,
                    espp_acquired_delta,holdings_shares_after,holdings_cost_after,merrill_after,equate_after,notes,
                    submission_token,status,created_sequence,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
                (event_id, event_type, preview["account"], preview["counter_account"], event_date,
                 settlement_date or None, record_date or None, STATUS_UNRESOLVED if preview.get("cost_status_reset") else None, pretty_decimal(preview["shares"]) if preview["shares"] is not None else "0",
                 None if _dec(unit_price) is None else pretty_decimal(_dec(unit_price)),
                 None if _dec(market_price) is None else pretty_decimal(_dec(market_price)),
                 None if preview["amount"] is None else pretty_decimal(preview["amount"]),
                 None if _dec(gross_amount) is None else pretty_decimal(_dec(gross_amount)),
                 None if _dec(fees) is None else pretty_decimal(_dec(fees)),
                 preview["holdings_scope"], pretty_decimal(preview["holding_shares_delta"]),
                 pretty_decimal(preview["holding_cost_delta"]), pretty_decimal(preview["espp_acquired_delta"]),
                 pretty_decimal(shares_after), pretty_decimal(cost_after), pretty_decimal(preview["merrill_after"]),
                 pretty_decimal(preview["equate_after"]), (notes or "").strip(), submission_token, "ACTIVE",
                 self._next_sequence(connection)))
            if submission_token:
                connection.execute(
                    "INSERT OR IGNORE INTO transaction_submission_tokens (submission_token,transaction_id,"
                    "submission_signature,created_at) VALUES (?,?,?,datetime('now'))",
                    (submission_token, event_id, signature))
            if preview["holding_shares_delta"] != ZERO or preview["holding_cost_delta"] != ZERO:
                acquired = decimal_value(row["espp_acquired_shares"] if "espp_acquired_shares" in row.keys() and row["espp_acquired_shares"] is not None else ZERO)
                connection.execute(
                    "UPDATE holdings SET shares=?, amount_invested=?, espp_acquired_shares=? WHERE rowid=?",
                    (pretty_decimal(shares_after), pretty_decimal(cost_after),
                     pretty_decimal(acquired + preview["espp_acquired_delta"]), holding_id))
                self.ledger._update_derived_holding_columns(connection, row=row, holding_id=holding_id,
                                                            shares=shares_after, cost_basis=cost_after)
                if preview.get("cost_status_reset"):
                    connection.execute("UPDATE holdings SET cost_basis_status=NULL WHERE rowid=?", (holding_id,))
            connection.commit()
            stored = connection.execute("SELECT * FROM hd_account_events WHERE event_id=?", (event_id,)).fetchone()
            return dict(stored)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # -- basis follow-up -----------------------------------------------------
    def reconcile_basis(
        self, transaction_id: str, *, cost_basis_sold: Any, method: str, source_note: str = "", confirmed: bool = False
    ) -> dict[str, Any]:
        """Attach documented sold-lot basis to an unresolved sale, once.

        Broker-reported and reconstructed bases are stored separately.  Only the
        realized result of this sale is resolved: the remaining HD invested cost
        is never re-derived here (use ``set_remaining_cost``), so no basis is
        ever deducted twice.
        """
        if not confirmed:
            raise HDSaleError("Basis reconciliation requires explicit confirmation.")
        if method not in BASIS_METHODS:
            raise HDSaleError("Basis method must be BROKER_REPORTED or RECONSTRUCTED.")
        if not str(source_note or "").strip():
            raise HDSaleError("Cite the brokerage document or evidence for the sold-lot basis.")
        basis = _dec(cost_basis_sold)
        if basis is None or basis < 0:
            raise HDSaleError("Sold-lot cost basis must be zero or greater.")
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_schema(connection)
            sale = connection.execute(
                "SELECT t.*, d.basis_status FROM transactions t JOIN hd_sale_details d "
                "ON d.transaction_id=t.transaction_id WHERE t.transaction_id=?", (transaction_id,)).fetchone()
            if sale is None or sale["transaction_status"] != "ACTIVE":
                raise HDSaleError("An active recorded HD sale is required.")
            if sale["basis_status"] != BASIS_UNRESOLVED:
                raise HDSaleError("Sold-lot basis is already reconciled; reverse the sale to change it.")
            net = decimal_value(sale["net_proceeds"])
            gain = money(net - basis)
            pct = None if basis == ZERO else pretty_decimal((gain / basis * Decimal(100)).quantize(Decimal("0.01")))
            connection.execute(
                "UPDATE transactions SET cost_basis_sold=?,cost_basis_method=?,realized_gain_loss=?,"
                "realized_return_pct=? WHERE transaction_id=?",
                (pretty_decimal(basis), method, pretty_decimal(gain), pct, transaction_id))
            connection.execute(
                "UPDATE hd_sale_details SET basis_status=?,basis_source=?,basis_recorded_at=datetime('now') "
                "WHERE transaction_id=?", (method, str(source_note).strip(), transaction_id))
            connection.commit()
            return self.ledger.get_transaction_after_commit(transaction_id)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def set_remaining_cost(self, amount: Any, *, source_note: str = "", confirmed: bool = False) -> dict[str, Any]:
        """Owner-provided remaining HD invested cost; resolves an unresolved remaining basis."""
        if not confirmed:
            raise HDSaleError("Setting remaining cost requires explicit confirmation.")
        value = _dec(amount)
        if value is None or value < 0:
            raise HDSaleError("Remaining invested cost must be zero or greater.")
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_schema(connection)
            row = self._hd_row(connection)
            shares_now = decimal_value(row["shares"] or ZERO)
            if shares_now == ZERO and value != ZERO:
                raise HDSaleError("A fully liquidated position has zero remaining cost.")
            connection.execute("UPDATE holdings SET amount_invested=?, cost_basis_status=? WHERE rowid=?",
                               (pretty_decimal(value), STATUS_OWNER, int(row["_holding_id"])))
            self.ledger._update_derived_holding_columns(connection, row=row, holding_id=int(row["_holding_id"]),
                                                        shares=shares_now, cost_basis=value)
            connection.commit()
            return {"remaining_cost": value, "status": STATUS_OWNER, "source_note": source_note}
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # -- reversal ------------------------------------------------------------
    def _later_activity(self, connection: sqlite3.Connection, sequence: int, own_id: str) -> bool:
        a = connection.execute(
            "SELECT 1 FROM transactions WHERE created_sequence>? AND transaction_status='ACTIVE' "
            "AND (ticker='HD' OR transaction_type='WITHDRAWAL') AND transaction_id<>? LIMIT 1", (sequence, own_id)).fetchone()
        b = connection.execute(
            "SELECT 1 FROM hd_account_events WHERE created_sequence>? AND status='ACTIVE' AND event_id<>? LIMIT 1",
            (sequence, own_id)).fetchone()
        return bool(a or b)

    def reverse_sale(self, transaction_id: str, *, confirmed: bool = False) -> dict[str, Any]:
        """Audit-preserving reversal: the row stays, flagged REVERSED, and state is restored atomically.

        A later HD transaction or a manual holdings change blocks it.
        """
        if not confirmed:
            raise TransactionReversalError("Transaction reversal requires explicit confirmation.")
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_schema(connection)
            sale = connection.execute(
                "SELECT t.*, d.status_before FROM transactions t JOIN hd_sale_details d ON d.transaction_id=t.transaction_id "
                "WHERE t.transaction_id=?", (transaction_id,)).fetchone()
            if sale is None:
                raise TransactionReversalError("Eligible HD sale transaction not found.")
            if sale["transaction_status"] != "ACTIVE":
                raise TransactionReversalError("Only active transactions can be reversed.")
            if self._later_activity(connection, int(sale["created_sequence"]), transaction_id):
                raise TransactionReversalError("This sale is followed by another transaction and cannot be reversed safely.")
            row = self._hd_row(connection)
            if money(decimal_value(row["shares"] or ZERO)) != money(decimal_value(sale["shares_after"])) or \
                    money(decimal_value(row["amount_invested"] or ZERO)) != money(decimal_value(sale["cost_basis_after"])):
                raise TransactionReversalError("The HD holding was modified after this sale; reversal is blocked.")
            connection.execute("UPDATE holdings SET shares=?, amount_invested=?, cost_basis_status=? WHERE rowid=?",
                               (sale["shares_before"], sale["cost_basis_before"], sale["status_before"], int(row["_holding_id"])))
            self.ledger._update_derived_holding_columns(
                connection, row=row, holding_id=int(row["_holding_id"]), shares=decimal_value(sale["shares_before"]),
                cost_basis=decimal_value(sale["cost_basis_before"]))
            connection.execute(
                "UPDATE transactions SET transaction_status='REVERSED',reversed_at=datetime('now'),"
                "reversal_transaction_id=? WHERE transaction_id=?", (uuid.uuid4().hex, transaction_id))
            connection.commit()
            return self.ledger.get_transaction_after_commit(transaction_id)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def reverse_event(self, event_id: str, *, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise TransactionReversalError("Transaction reversal requires explicit confirmation.")
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_schema(connection)
            event = connection.execute("SELECT * FROM hd_account_events WHERE event_id=?", (event_id,)).fetchone()
            if event is None:
                raise TransactionReversalError("Eligible HD transaction not found.")
            if event["status"] != "ACTIVE":
                raise TransactionReversalError("Only active transactions can be reversed.")
            if self._later_activity(connection, int(event["created_sequence"]), event_id):
                raise TransactionReversalError("This transaction is followed by another transaction and cannot be reversed safely.")
            row = self._hd_row(connection)
            changes = decimal_value(event["holdings_shares_delta"]) != ZERO or decimal_value(event["holdings_cost_delta"]) != ZERO
            if changes:
                if money(decimal_value(row["shares"] or ZERO)) != money(decimal_value(event["holdings_shares_after"])) or \
                        money(decimal_value(row["amount_invested"] or ZERO)) != money(decimal_value(event["holdings_cost_after"])):
                    raise TransactionReversalError("The HD holding was modified after this transaction; reversal is blocked.")
                shares_before = decimal_value(row["shares"]) - decimal_value(event["holdings_shares_delta"])
                cost_before = decimal_value(row["amount_invested"]) - decimal_value(event["holdings_cost_delta"])
                acquired = decimal_value(row["espp_acquired_shares"] or ZERO) - decimal_value(event["espp_acquired_delta"])
                connection.execute("UPDATE holdings SET shares=?, amount_invested=?, espp_acquired_shares=? WHERE rowid=?",
                                   (pretty_decimal(shares_before), pretty_decimal(cost_before),
                                    pretty_decimal(max(acquired, ZERO)), int(row["_holding_id"])))
                self.ledger._update_derived_holding_columns(connection, row=row, holding_id=int(row["_holding_id"]),
                                                            shares=shares_before, cost_basis=cost_before)
                if event["cost_status_reset"]:
                    connection.execute("UPDATE holdings SET cost_basis_status=? WHERE rowid=?", (event["cost_status_reset"], int(row["_holding_id"])))
            connection.execute("UPDATE hd_account_events SET status='REVERSED', reversed_at=datetime('now') WHERE event_id=?", (event_id,))
            connection.commit()
            return dict(connection.execute("SELECT * FROM hd_account_events WHERE event_id=?", (event_id,)).fetchone())
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def list_sales(self, *, include_reversed: bool = True) -> list[dict[str, Any]]:
        return load_recorded_hd_sales(self.portfolio_path, active_only=not include_reversed)

    def list_events(self, *, include_reversed: bool = True) -> list[dict[str, Any]]:
        return load_recorded_hd_events(self.portfolio_path, active_only=not include_reversed)


def _now(connection: sqlite3.Connection) -> str:
    return str(connection.execute("SELECT datetime('now')").fetchone()[0])


__all__ = [
    "BASIS_METHODS", "combined_realized_gains", "BASIS_UNRESOLVED", "EVENT_LABELS", "EVENT_TYPES", "FEE_FIELDS", "HDSaleError", "HDSaleService",
    "HD_ACCOUNTS", "HD_ACCOUNT_LABELS", "HD_PROCEEDS_DESTINATION", "RESIDUAL_TOLERANCE", "STATUS_OWNER",
    "STATUS_UNRESOLVED", "apply_recorded_activity", "apply_recorded_sales", "hd_custody", "latest_checkpoint_dates",
    "load_recorded_hd_events", "load_recorded_hd_sales", "normalize_account", "summarize_recorded_events",
    "summarize_recorded_sales",
]
