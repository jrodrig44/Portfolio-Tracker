"""Specialized Home Depot (HD) sale workflow for Merrill and Equate/Computershare.

HD is held in two custodians (Merrill and Equate/Computershare) and the tracker's
combined beneficial ownership is derived from documented custody checkpoints
rolled forward through later events.  A recorded HD sale:

* reduces exactly one custodian (the selling account) and therefore the
  combined beneficial quantity exactly once;
* is never a transfer;
* is applied to custody only when its execution date is later than that
  custodian's latest documented balance checkpoint, so a balance that already
  reflects the sale is never reduced twice;
* never creates investable cash (destination ``recorded``);
* never invents cost basis: sold-lot basis stays ``UNRESOLVED`` until the owner
  supplies broker-reported or reconstructed evidence, and the two gain sources
  remain distinct.

All amounts use ``Decimal`` and are persisted as exact decimal strings.  The
sale ledger row, the HD detail row, the holdings update and the duplicate token
are written in one ``BEGIN IMMEDIATE`` SQLite transaction.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from contextlib import closing
from datetime import date, timedelta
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
MATCH_DAY_WINDOW = 3
SHARE_EPSILON = Decimal("0.00000001")


class HDSaleError(TransactionValidationError):
    """Raised when an HD sale is invalid, blocked, or inconsistent with custody."""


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
    raise HDSaleError("Select the selling account: Merrill or Equate / Computershare.")


def _history_custodian(row: dict[str, Any]) -> str:
    source_text = f"{row.get('source_location') or ''} {row.get('source') or ''}"
    return "Merrill" if "Merrill" in source_text else "Equate"


# ---------------------------------------------------------------------------
# Recorded-sale storage (additive tables only; no transactions-table rebuild)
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
    FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id)
)
"""


def ensure_detail_table(connection: sqlite3.Connection) -> None:
    connection.execute(DETAIL_DDL)


def load_recorded_hd_sales(portfolio_path: Path | str | None, *, active_only: bool = True) -> list[dict[str, Any]]:
    """Read recorded HD sales without creating or migrating the database."""
    if portfolio_path is None:
        return []
    path = Path(portfolio_path)
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect("file:" + path.resolve().as_posix() + "?mode=ro", uri=True, timeout=30)) as connection:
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


def recorded_sale_history_rows(recorded_sales: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Represent active recorded sales as normalized history-style rows."""
    rows = []
    for sale in recorded_sales:
        rows.append({
            "transaction_fingerprint": "recorded-sale:" + str(sale["transaction_id"]),
            "recorded_sale_id": str(sale["transaction_id"]),
            "transaction_type": "RECORDED_SALE",
            "transaction_date": sale["execution_date"],
            "settlement_date": sale.get("settlement_date"),
            "shares": str(sale["shares"]),
            "amount": str(sale["net_proceeds"]),
            "fees": str(sale.get("total_fees") or "0"),
            "purchase_price": str(sale.get("price_per_share") or ""),
            "source": sale["account"],
            "source_location": sale["account"],
            "source_account_type": "Recorded sale",
            "source_document": "owner-recorded HD sale",
        })
    return rows


def apply_recorded_sales(state: dict[str, Any], recorded_sales: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Return a copy of merged HD history state that includes recorded sales.

    A statement sale that unambiguously matches a recorded sale (same custodian,
    same quantity, execution/settlement within a few days) is tagged so custody
    counts the economic event once.  An ambiguous match is never merged: the
    candidate statement rows become review items (custody reconciliation is then
    reported incomplete) while the recorded sale stays authoritative.
    """
    sales = list(recorded_sales)
    merged = dict(state)
    transactions = [dict(row) for row in state.get("transactions", [])]
    matches: dict[str, dict[str, Any]] = {}
    for sale in sales:
        sale_id = str(sale["transaction_id"])
        quantity = _dec(sale["shares"]) or ZERO
        anchor = [d for d in (_date(sale["execution_date"]), _date(sale.get("settlement_date"))) if d]
        candidates = []
        for row in transactions:
            if row.get("transaction_type") != "SALE" or row.get("source_account_type") == "Realized lot":
                continue
            if row.get("recorded_sale_match") or _history_custodian(row) != sale["account"]:
                continue
            row_shares, row_date = _dec(row.get("shares")), _date(row.get("transaction_date"))
            if row_shares is None or row_date is None or abs(abs(row_shares) - quantity) > Decimal("0.000001"):
                continue
            if any(abs((row_date - a).days) <= MATCH_DAY_WINDOW for a in anchor):
                candidates.append(row)
        if len(candidates) == 1:
            candidates[0]["recorded_sale_match"] = sale_id
            matches[sale_id] = {"status": "MATCHED", "count": 1}
        elif len(candidates) > 1:
            for row in candidates:
                row["transaction_type"] = "SALE_REVIEW"
                row["notes"] = (str(row.get("notes") or "") + " Ambiguous match to recorded HD sale").strip()
            matches[sale_id] = {"status": "AMBIGUOUS", "count": len(candidates)}
        else:
            matches[sale_id] = {"status": "PENDING_STATEMENT", "count": 0}
    merged["transactions"] = transactions + recorded_sale_history_rows(sales)
    merged["recorded_sale_matches"] = matches
    return merged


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


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class HDSaleService:
    """Preview, record, reconcile, and reverse HD sales for both custodians."""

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
            ensure_detail_table(connection)
            connection.commit()

    # -- state ---------------------------------------------------------------
    def _history_state(self) -> dict[str, Any]:
        if not self.history_path.is_file():
            raise HDSaleError("HD custody records are unavailable; the sale cannot be validated.")
        try:
            return merge_hd_evidence(HDESPPHistoryService(db_path=self.history_path).state(), self.evidence_path)
        except Exception as exc:
            raise HDSaleError("HD custody records could not be read; the sale cannot be validated.") from exc

    def _hd_row(self, connection: sqlite3.Connection) -> sqlite3.Row:
        rows = connection.execute(
            "SELECT rowid AS _holding_id, * FROM holdings WHERE UPPER(TRIM(ticker))='HD'"
        ).fetchall()
        if len(rows) != 1:
            raise HDSaleError("Exactly one HD holding is required to record an HD sale.")
        return rows[0]

    def _active_sales(self, connection: sqlite3.Connection) -> list[dict[str, Any]]:
        ensure_detail_table(connection)
        return [dict(r) for r in connection.execute(
            "SELECT t.*, d.account, d.execution_date, d.settlement_date, d.total_fees, d.basis_status, "
            "d.statement_match FROM transactions t JOIN hd_sale_details d ON d.transaction_id=t.transaction_id "
            "WHERE t.transaction_status='ACTIVE' ORDER BY d.execution_date, t.created_sequence")]

    def _custody_with_sales(self, connection: sqlite3.Connection, history: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        merged = apply_recorded_sales(history, self._active_sales(connection))
        return hd_custody(merged), merged

    # -- preview -------------------------------------------------------------
    def preview(
        self,
        *,
        account: Any,
        trade_date: str,
        shares: Any,
        price: Any,
        net_proceeds: Any,
        settlement_date: str | None = None,
        fees: dict[str, Any] | None = None,
        acknowledge_possible_duplicate: bool = False,
    ) -> dict[str, Any]:
        """Side-effect-free calculation.  ``blocking`` lists reasons a save is refused."""
        with closing(self.ledger._connect()) as connection:
            return self._preview(connection, history=self._history_state(), account=account, trade_date=trade_date,
                                 shares=shares, price=price, net_proceeds=net_proceeds,
                                 settlement_date=settlement_date, fees=fees,
                                 acknowledge_possible_duplicate=acknowledge_possible_duplicate)

    def _preview(self, connection, *, history, account, trade_date, shares, price, net_proceeds,
                 settlement_date=None, fees=None, acknowledge_possible_duplicate=False) -> dict[str, Any]:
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
        sold, px, net = _dec(shares), _dec(price), _dec(net_proceeds)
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
        row = self._hd_row(connection)
        holdings_shares = _dec(row["shares"]) or ZERO
        custody, merged = self._custody_with_sales(connection, history)
        merrill, equate = custody.get("merrill_shares"), custody.get("equate_shares")
        result: dict[str, Any] = {
            "account": acct, "account_label": HD_ACCOUNT_LABELS[acct],
            "trade_date": trade_date, "settlement_date": settlement_date or None,
            "fee_breakdown": fee_parts, "blocking": blocking, "warnings": warnings,
            "holding_shares_before": holdings_shares, "custody_complete": bool(custody.get("reconciliation_complete")),
        }
        if not custody.get("reconciliation_complete") or merrill is None or equate is None:
            blocking.append("HD custody reconciliation is incomplete; resolve the Statement History issues before recording a sale.")
            result.update(available_shares=None, merrill_before=merrill, equate_before=equate)
            return result
        available = merrill if acct == "Merrill" else equate
        combined_before = merrill + equate
        result.update(available_shares=available, merrill_before=merrill, equate_before=equate,
                      combined_before=combined_before)
        # Holdings scope: the holdings row stores either Merrill custody or the combined beneficial quantity.
        near = lambda a, b: abs(a - b) <= SHARE_EPSILON  # noqa: E731
        if near(holdings_shares, combined_before) and not near(holdings_shares, merrill):
            scope = "combined_beneficial"
        elif near(holdings_shares, merrill):
            scope = "merrill_custody"
        else:
            scope = "unreconciled"
            blocking.append(
                f"The HD holdings quantity ({pretty_decimal(holdings_shares)}) matches neither Merrill custody "
                f"({pretty_decimal(merrill)}) nor combined beneficial ownership ({pretty_decimal(combined_before)}); "
                "reconcile Holdings before recording a sale."
            )
        result["holdings_scope"] = scope
        # Duplicate-deduction guard: the selling account's balance may already reflect this date.
        checkpoints = latest_checkpoint_dates(history)
        if execution and acct in checkpoints and execution <= checkpoints[acct]:
            blocking.append(
                f"The latest documented {HD_ACCOUNT_LABELS[acct]} balance is dated {checkpoints[acct].isoformat()}; "
                "it already includes activity through that date, so recording this sale would deduct the shares twice."
            )
        if sold is not None and sold > 0:
            if sold > available:
                blocking.append(
                    f"Cannot sell {pretty_decimal(sold)} shares from {HD_ACCOUNT_LABELS[acct]}: only "
                    f"{pretty_decimal(available)} shares are available "
                    f"(short by {pretty_decimal(sold - available)}). Record or import the missing acquisition "
                    "(for example an ESPP purchase or DRIP) from the brokerage documents first."
                )
            after_account = available - sold
            result.update(
                shares_sold=sold, remaining_account_shares=after_account,
                merrill_after=after_account if acct == "Merrill" else merrill,
                equate_after=after_account if acct == "Equate" else equate,
                combined_after=combined_before - sold,
            )
            result["remaining_combined_shares"] = combined_before - sold
            if scope == "combined_beneficial":
                result["holding_shares_after"] = holdings_shares - sold
                result["holdings_adjusted"] = sold
            elif scope == "merrill_custody":
                adjusted = sold if acct == "Merrill" else ZERO
                result["holding_shares_after"] = holdings_shares - adjusted
                result["holdings_adjusted"] = adjusted
            else:
                result["holding_shares_after"] = holdings_shares
                result["holdings_adjusted"] = ZERO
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
                    if explicit == ZERO and total_fees > 0:
                        warnings.append("Fees are not itemized; the total is recorded as unclassified.")
        # Possible duplicate against already recorded sales.
        duplicates = [s for s in self._active_sales(connection)
                      if s["account"] == acct and s["execution_date"] == trade_date
                      and _dec(s["shares"]) == sold and _dec(s["price_per_share"]) == px]
        result["possible_duplicate_ids"] = [d["transaction_id"] for d in duplicates]
        if duplicates and not acknowledge_possible_duplicate:
            blocking.append("An identical active sale is already recorded for this account and date (possible duplicate).")
        # Possible statement overlap (never merged silently).
        history_candidates = []
        for hrow in history.get("transactions", []):
            if hrow.get("transaction_type") == "SALE" and hrow.get("source_account_type") != "Realized lot" \
                    and _history_custodian(hrow) == acct and sold is not None:
                hs, hd = _dec(hrow.get("shares")), _date(hrow.get("transaction_date"))
                if hs is not None and hd and execution and abs(abs(hs) - sold) <= Decimal("0.000001") \
                        and abs((hd - execution).days) <= MATCH_DAY_WINDOW:
                    history_candidates.append(hrow)
        if history_candidates:
            blocking.append(
                "An imported statement already contains a matching sale; it is reconciled by import and must not be entered again."
            )
        # Basis status (never assumed).
        result["basis_status"] = BASIS_UNRESOLVED
        warnings.append(
            "Sold-lot cost basis is not available. The sale is recorded without a realized gain; remaining HD cost basis "
            "is unverified until the sold lots are reconciled from brokerage documents."
        )
        return result

    # -- record --------------------------------------------------------------
    @staticmethod
    def _signature(details: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(details, sort_keys=True, default=str).encode()).hexdigest()

    def record_sale(
        self,
        *,
        account: Any,
        trade_date: str,
        shares: Any,
        price: Any,
        net_proceeds: Any,
        settlement_date: str | None = None,
        fees: dict[str, Any] | None = None,
        notes: str = "",
        confirmed: bool = False,
        submission_token: str | None = None,
        acknowledge_possible_duplicate: bool = False,
    ) -> dict[str, Any]:
        if not confirmed:
            raise HDSaleError("Sale requires final confirmation.")
        acct = normalize_account(account)
        history = self._history_state()
        signature = self._signature({
            "account": acct, "trade_date": trade_date, "settlement_date": settlement_date or None,
            "shares": str(_dec(shares)), "price": str(_dec(price)), "net": str(_dec(net_proceeds)),
            "fees": {k: str(_dec((fees or {}).get(k)) or "0") for k in FEE_FIELDS}, "notes": notes.strip(),
        })
        connection = self.ledger._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_detail_table(connection)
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
            preview = self._preview(connection, history=history, account=acct, trade_date=trade_date, shares=shares,
                                    price=price, net_proceeds=net_proceeds, settlement_date=settlement_date,
                                    fees=fees, acknowledge_possible_duplicate=acknowledge_possible_duplicate)
            if preview["blocking"]:
                raise HDSaleError(" ".join(preview["blocking"]))
            row = self._hd_row(connection)
            holding_id = int(row["_holding_id"])
            columns = {str(r[1]) for r in connection.execute("PRAGMA table_info(holdings)").fetchall()}
            identity = str(row["holding_identity"]) if "holding_identity" in columns and row["holding_identity"] else None
            shares_before = decimal_value(row["shares"] if row["shares"] is not None else ZERO)
            cost_before = decimal_value(row["amount_invested"] if row["amount_invested"] is not None else ZERO)
            shares_after = preview["holding_shares_after"]
            sold = preview["shares_sold"]
            full_liquidation = preview["combined_after"] == ZERO
            cost_after = ZERO if full_liquidation else cost_before
            if full_liquidation:
                shares_after = ZERO
            transaction_id = uuid.uuid4().hex
            sequence = int(connection.execute("SELECT COALESCE(MAX(created_sequence),0)+1 FROM transactions").fetchone()[0])
            explicit, unclassified = preview["itemized_fees"], preview["unclassified_fees"]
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
                 pretty_decimal(preview["net_proceeds"]), pretty_decimal(explicit), pretty_decimal(unclassified), "0",
                 "0", BASIS_UNRESOLVED, "0", None, HD_PROCEEDS_DESTINATION,
                 pretty_decimal(shares_before), pretty_decimal(shares_after), pretty_decimal(cost_before),
                 pretty_decimal(cost_after), (f"HD sale from {HD_ACCOUNT_LABELS[acct]}. {note}").strip(),
                 " ", sequence, "ACTIVE"))
            connection.execute("UPDATE transactions SET created_at=datetime('now') WHERE transaction_id=?", (transaction_id,))
            fee_parts = preview["fee_breakdown"]
            connection.execute(
                """INSERT INTO hd_sale_details (
                    transaction_id,account,execution_date,settlement_date,commission,exchange_commission,
                    payment_fee,other_fees,unclassified_fees,total_fees,basis_status,basis_source,
                    holdings_scope,holdings_adjusted,merrill_before,equate_before,merrill_after,equate_after,
                    statement_match) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (transaction_id, acct, trade_date, settlement_date or None,
                 pretty_decimal(fee_parts["commission"]), pretty_decimal(fee_parts["exchange_commission"]),
                 pretty_decimal(fee_parts["payment_fee"]), pretty_decimal(fee_parts["other_fees"]),
                 pretty_decimal(unclassified), pretty_decimal(preview["total_fees"]), BASIS_UNRESOLVED, "",
                 preview["holdings_scope"], pretty_decimal(preview["holdings_adjusted"]),
                 pretty_decimal(preview["merrill_before"]), pretty_decimal(preview["equate_before"]),
                 pretty_decimal(preview["merrill_after"]), pretty_decimal(preview["equate_after"]),
                 "PENDING_STATEMENT"))
            if submission_token:
                connection.execute(
                    "INSERT OR IGNORE INTO transaction_submission_tokens (submission_token,transaction_id,"
                    "submission_signature,created_at) VALUES (?,?,?,datetime('now'))",
                    (submission_token, transaction_id, signature))
            if preview["holdings_adjusted"] != ZERO or full_liquidation:
                connection.execute("UPDATE holdings SET shares=?, amount_invested=? WHERE rowid=?",
                                   (pretty_decimal(shares_after), pretty_decimal(cost_after), holding_id))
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

    # -- later basis reconciliation -----------------------------------------
    def reconcile_basis(
        self, transaction_id: str, *, cost_basis_sold: Any, method: str, source_note: str = "", confirmed: bool = False
    ) -> dict[str, Any]:
        """Attach documented sold-lot basis to an unresolved sale, once.

        ``BROKER_REPORTED`` and ``RECONSTRUCTED`` are stored separately.  The
        holding's remaining basis is reduced by the sold basis exactly once.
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
            ensure_detail_table(connection)
            sale = connection.execute(
                "SELECT t.*, d.basis_status FROM transactions t JOIN hd_sale_details d "
                "ON d.transaction_id=t.transaction_id WHERE t.transaction_id=?", (transaction_id,)).fetchone()
            if sale is None or sale["transaction_status"] != "ACTIVE":
                raise HDSaleError("An active recorded HD sale is required.")
            if sale["basis_status"] != BASIS_UNRESOLVED:
                raise HDSaleError("Sold-lot basis is already reconciled; reverse the sale to change it.")
            row = self._hd_row(connection)
            current_cost = decimal_value(row["amount_invested"] or ZERO)
            if basis > current_cost:
                raise HDSaleError("Sold-lot basis exceeds the remaining HD amount invested.")
            net = decimal_value(sale["net_proceeds"])
            gain = money(net - basis)
            pct = None if basis == ZERO else pretty_decimal((gain / basis * Decimal(100)).quantize(Decimal("0.01")))
            new_cost = current_cost - basis
            connection.execute("UPDATE holdings SET amount_invested=? WHERE rowid=?",
                               (pretty_decimal(new_cost), int(row["_holding_id"])))
            self.ledger._update_derived_holding_columns(connection, row=row, holding_id=int(row["_holding_id"]),
                                                        shares=decimal_value(row["shares"] or ZERO), cost_basis=new_cost)
            connection.execute(
                "UPDATE transactions SET cost_basis_sold=?,cost_basis_method=?,realized_gain_loss=?,"
                "realized_return_pct=? WHERE transaction_id=?",
                (pretty_decimal(basis), method, pretty_decimal(gain), pct, transaction_id))
            # Every active HD ledger row from this sale onward now carries the reduced basis.
            for later in connection.execute(
                    "SELECT transaction_id,cost_basis_before,cost_basis_after,created_sequence FROM transactions "
                    "WHERE ticker='HD' AND transaction_status='ACTIVE' AND created_sequence>=?",
                    (sale["created_sequence"],)).fetchall():
                before = decimal_value(later["cost_basis_before"])
                after = decimal_value(later["cost_basis_after"])
                new_before = before - basis if later["transaction_id"] != transaction_id else before
                connection.execute(
                    "UPDATE transactions SET cost_basis_before=?,cost_basis_after=? WHERE transaction_id=?",
                    (pretty_decimal(new_before), pretty_decimal(after - basis), later["transaction_id"]))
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

    # -- reversal ------------------------------------------------------------
    def reverse_sale(self, transaction_id: str, *, confirmed: bool = False) -> dict[str, Any]:
        """Audit-preserving reversal.  The original row stays, flagged REVERSED.

        Custody and the holding revert in one transaction (the sale simply stops
        being active); a later transaction or manual holdings change blocks it.
        """
        with closing(self.ledger._connect()) as connection:
            ensure_detail_table(connection)
            if connection.execute("SELECT 1 FROM hd_sale_details WHERE transaction_id=?", (transaction_id,)).fetchone() is None:
                raise TransactionReversalError("Eligible HD sale transaction not found.")
            connection.commit()
        return self.ledger.reverse(transaction_id, confirmed=confirmed)

    def list_sales(self, *, include_reversed: bool = True) -> list[dict[str, Any]]:
        return load_recorded_hd_sales(self.portfolio_path, active_only=not include_reversed)


__all__ = [
    "BASIS_METHODS", "BASIS_UNRESOLVED", "FEE_FIELDS", "HDSaleError", "HDSaleService", "HD_ACCOUNTS",
    "HD_ACCOUNT_LABELS", "HD_PROCEEDS_DESTINATION", "apply_recorded_sales", "hd_custody",
    "latest_checkpoint_dates", "load_recorded_hd_sales", "normalize_account", "summarize_recorded_sales",
]
