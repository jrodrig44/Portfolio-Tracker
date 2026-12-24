"""Persistent stock-sale transactions and portfolio cash accounting.

This module is the shared financial and database authority for recorded sales.
NiceGUI and the Streamlit fallback must use it rather than duplicating proceeds,
cost-basis, or reversal calculations.  Monetary values and share quantities use
``Decimal`` until persistence: the application stores exact decimal strings and
only formats values for display.

The service deliberately does not execute brokerage trades or create tax lots.
Estimated basis uses stored average cost; broker-reported basis remains a
separate, explicitly labeled method.  Reversals are constrained so they cannot
overwrite subsequent manual holdings changes.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import uuid
import json
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping
from portfolio_derived import derive_holding_financials, reliable_per_share_dividend

from logging_setup import log_event


ZERO = Decimal("0")
MONEY_QUANTUM = Decimal("0.01")


class TransactionValidationError(ValueError):
    """Raised when sale input or the authoritative holding state is invalid."""


class TransactionReversalError(ValueError):
    """Raised when a reversal would overwrite or reverse dependent activity."""


def decimal_value(value: Any) -> Decimal:
    """Convert a numeric input to a finite Decimal."""
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise TransactionValidationError("Invalid numeric transaction value.") from exc
    if not result.is_finite():
        raise TransactionValidationError("Transaction values must be finite.")
    return result


def money(value: Decimal) -> Decimal:
    """Round a monetary value only at display/persistence boundaries."""
    return value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


class TransactionService:
    """Atomically calculate, persist, and reverse portfolio sales.

    Sales update the holding, available-cash row, and transaction ledger in one
    SQLite transaction.  ``BEGIN IMMEDIATE`` serializes concurrent writers.
    Submission keys are persisted, so duplicate clicks and cross-process retries
    remain idempotent after application restart.
    """

    _guard = threading.Lock()
    _completed_tokens: set[tuple[str, str]] = set()

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.logger = logging.getLogger("portfolio_tracker")
        self.migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def migrate(self) -> None:
        """Apply an ordered, atomic transaction-schema migration.

        The migration first inspects the legacy schema, creates and verifies an
        online SQLite backup, then acquires ``BEGIN IMMEDIATE`` and rechecks
        dependencies.  Missing tables and columns are additive.  A NOT NULL
        ``realized_return_pct`` column is replaced atomically through a temporary
        table so legacy values are preserved and zero-basis returns remain NULL.
        """
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        inspection = sqlite3.connect(self.db_path, timeout=30)
        inspection.row_factory = sqlite3.Row
        try:
            inspection.execute("PRAGMA foreign_keys=ON")
            tables = {row["name"] for row in inspection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()}
            rebuild_needed = False
            migration_needed = "portfolio_cash" not in tables or "transactions" not in tables
            if "transactions" in tables:
                legacy_columns = {
                    row["name"]: row for row in inspection.execute(
                        "PRAGMA table_info(transactions)"
                    ).fetchall()
                }
                required = {
                    "transaction_submission_token", "holding_identity", "explicit_fees",
                    "proceeds_adjustment", "realized_return_pct", "created_sequence",
                    "reversed_at", "reversal_transaction_id",
                }
                migration_needed |= not required.issubset(legacy_columns)
                return_column = legacy_columns.get("realized_return_pct")
                rebuild_needed = bool(return_column is not None and return_column["notnull"] != 0)
        finally:
            inspection.close()

        if migration_needed or rebuild_needed:
            backup = self.db_path.with_name(
                f"{self.db_path.stem}.transactions-backup-{uuid.uuid4().hex}{self.db_path.suffix}"
            )
            source = sqlite3.connect(self.db_path, timeout=30)
            destination = sqlite3.connect(backup, timeout=30)
            try:
                source.backup(destination)
                check = destination.execute("PRAGMA integrity_check").fetchone()
                if not check or str(check[0]).lower() != "ok":
                    raise sqlite3.DatabaseError("Transaction migration backup integrity check failed")
            except Exception:
                destination.close()
                source.close()
                backup.unlink(missing_ok=True)
                raise
            destination.close()
            source.close()
            log_event(self.logger, "transaction_migration_backup_created",
                      "Verified transaction migration backup created", backup=str(backup))

        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            try:
                tables = {row["name"] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()}

                connection.execute(
                    "CREATE TABLE IF NOT EXISTS portfolio_cash "
                    "(account_name TEXT PRIMARY KEY, balance TEXT NOT NULL DEFAULT '0.00', "
                    "updated_at TEXT NOT NULL)"
                )
                connection.execute(
                    "INSERT OR IGNORE INTO portfolio_cash(account_name, balance, updated_at) "
                    "VALUES ('available', '0.00', datetime('now'))"
                )

                if "transactions" not in tables:
                    connection.execute(
                        """
                        CREATE TABLE transactions (
                            transaction_id TEXT PRIMARY KEY,
                            transaction_submission_token TEXT,
                            holding_identity TEXT,
                            ticker TEXT,
                            transaction_type TEXT NOT NULL,
                            transaction_date TEXT NOT NULL,
                            shares TEXT NOT NULL DEFAULT '0',
                            price_per_share TEXT NOT NULL DEFAULT '0',
                            gross_proceeds TEXT NOT NULL DEFAULT '0',
                            net_proceeds TEXT NOT NULL DEFAULT '0',
                            explicit_fees TEXT NOT NULL DEFAULT '0',
                            proceeds_adjustment TEXT NOT NULL DEFAULT '0',
                            fees TEXT NOT NULL DEFAULT '0',
                            cost_basis_sold TEXT NOT NULL DEFAULT '0',
                            cost_basis_method TEXT NOT NULL DEFAULT 'AVERAGE_COST_ESTIMATE',
                            realized_gain_loss TEXT NOT NULL DEFAULT '0',
                            realized_return_pct TEXT,
                            proceeds_destination TEXT,
                            shares_before TEXT NOT NULL DEFAULT '0',
                            shares_after TEXT NOT NULL DEFAULT '0',
                            cost_basis_before TEXT NOT NULL DEFAULT '0',
                            cost_basis_after TEXT NOT NULL DEFAULT '0',
                            notes TEXT NOT NULL DEFAULT '',
                            created_at TEXT NOT NULL,
                            created_sequence INTEGER NOT NULL DEFAULT 0,
                            transaction_status TEXT NOT NULL DEFAULT 'ACTIVE',
                            reversed_at TEXT,
                            reversal_transaction_id TEXT
                        )
                        """
                    )

                column_rows = connection.execute("PRAGMA table_info(transactions)").fetchall()
                existing = {row["name"]: row for row in column_rows}
                return_column = existing.get("realized_return_pct")
                rebuild_needed = bool(return_column is not None and return_column["notnull"] != 0)

                if rebuild_needed:
                    before_count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
                    before_realized = connection.execute(
                        "SELECT COALESCE(SUM(CAST(realized_gain_loss AS REAL)),0) FROM transactions"
                    ).fetchone()[0]
                    before_withdrawals = connection.execute(
                        "SELECT COALESCE(SUM(CASE WHEN transaction_type='WITHDRAWAL' "
                        "THEN CAST(net_proceeds AS REAL) ELSE 0 END),0) FROM transactions"
                    ).fetchone()[0] if "net_proceeds" in existing and "transaction_type" in existing else 0.0

                    connection.execute("ALTER TABLE transactions RENAME TO transactions_legacy")
                    connection.execute(
                        """
                        CREATE TABLE transactions (
                            transaction_id TEXT PRIMARY KEY,
                            transaction_submission_token TEXT,
                            holding_identity TEXT,
                            ticker TEXT,
                            transaction_type TEXT NOT NULL,
                            transaction_date TEXT NOT NULL,
                            shares TEXT NOT NULL DEFAULT '0',
                            price_per_share TEXT NOT NULL DEFAULT '0',
                            gross_proceeds TEXT NOT NULL DEFAULT '0',
                            net_proceeds TEXT NOT NULL DEFAULT '0',
                            explicit_fees TEXT NOT NULL DEFAULT '0',
                            proceeds_adjustment TEXT NOT NULL DEFAULT '0',
                            fees TEXT NOT NULL DEFAULT '0',
                            cost_basis_sold TEXT NOT NULL DEFAULT '0',
                            cost_basis_method TEXT NOT NULL DEFAULT 'AVERAGE_COST_ESTIMATE',
                            realized_gain_loss TEXT NOT NULL DEFAULT '0',
                            realized_return_pct TEXT,
                            proceeds_destination TEXT,
                            shares_before TEXT NOT NULL DEFAULT '0',
                            shares_after TEXT NOT NULL DEFAULT '0',
                            cost_basis_before TEXT NOT NULL DEFAULT '0',
                            cost_basis_after TEXT NOT NULL DEFAULT '0',
                            notes TEXT NOT NULL DEFAULT '',
                            created_at TEXT NOT NULL,
                            created_sequence INTEGER NOT NULL DEFAULT 0,
                            transaction_status TEXT NOT NULL DEFAULT 'ACTIVE',
                            reversed_at TEXT,
                            reversal_transaction_id TEXT
                        )
                        """
                    )
                    legacy_columns = {row["name"] for row in connection.execute(
                        "PRAGMA table_info(transactions_legacy)"
                    ).fetchall()}
                    def column(name: str, fallback: str) -> str:
                        return name if name in legacy_columns else fallback

                    connection.execute(
                        f"""
                        INSERT INTO transactions (
                            transaction_id,transaction_submission_token,holding_identity,ticker,
                            transaction_type,transaction_date,shares,price_per_share,gross_proceeds,
                            net_proceeds,explicit_fees,proceeds_adjustment,fees,cost_basis_sold,
                            cost_basis_method,realized_gain_loss,realized_return_pct,
                            proceeds_destination,shares_before,shares_after,cost_basis_before,
                            cost_basis_after,notes,created_at,created_sequence,transaction_status,
                            reversed_at,reversal_transaction_id
                        )
                        SELECT
                            {column('transaction_id', "''")},
                            {column('transaction_submission_token', 'NULL')},
                            {column('holding_identity', 'NULL')},
                            {column('ticker', 'NULL')},
                            {column('transaction_type', "'SALE'")},
                            {column('transaction_date', "strftime('%Y-%m-%d','now')")},
                            {column('shares', "'0'")},
                            {column('price_per_share', "'0'")},
                            {column('gross_proceeds', "'0'")},
                            {column('net_proceeds', "'0'")},
                            {column('explicit_fees', "'0'")},
                            {column('proceeds_adjustment', "'0'")},
                            {column('fees', "'0'")},
                            {column('cost_basis_sold', "'0'")},
                            {column('cost_basis_method', "'AVERAGE_COST_ESTIMATE'")},
                            {column('realized_gain_loss', "'0'")},
                            CASE
                                WHEN CAST({column('cost_basis_sold', "'0'")} AS REAL)=0 THEN NULL
                                ELSE {column('realized_return_pct', 'NULL')}
                            END,
                            {column('proceeds_destination', 'NULL')},
                            {column('shares_before', "'0'")},
                            {column('shares_after', "'0'")},
                            {column('cost_basis_before', "'0'")},
                            {column('cost_basis_after', "'0'")},
                            {column('notes', "''")},
                            {column('created_at', "datetime('now')")},
                            {column('created_sequence', '0')},
                            {column('transaction_status', "'ACTIVE'")},
                            {column('reversed_at', 'NULL')},
                            {column('reversal_transaction_id', 'NULL')}
                        FROM transactions_legacy
                        """
                    )
                    connection.execute("DROP TABLE transactions_legacy")

                    after_count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
                    after_realized = connection.execute(
                        "SELECT COALESCE(SUM(CAST(realized_gain_loss AS REAL)),0) FROM transactions"
                    ).fetchone()[0]
                    after_withdrawals = connection.execute(
                        "SELECT COALESCE(SUM(CASE WHEN transaction_type='WITHDRAWAL' "
                        "THEN CAST(net_proceeds AS REAL) ELSE 0 END),0) FROM transactions"
                    ).fetchone()[0]
                    if (before_count != after_count or
                        abs(before_realized - after_realized) > 0.005 or
                        abs(before_withdrawals - after_withdrawals) > 0.005):
                        raise sqlite3.DatabaseError("Transaction rebuild validation failed")
                else:
                    additions = {
                        "transaction_submission_token": "TEXT",
                        "holding_identity": "TEXT",
                        "explicit_fees": "TEXT NOT NULL DEFAULT '0'",
                        "proceeds_adjustment": "TEXT NOT NULL DEFAULT '0'",
                        "fees": "TEXT NOT NULL DEFAULT '0'",
                        "created_sequence": "INTEGER NOT NULL DEFAULT 0",
                        "reversed_at": "TEXT",
                        "reversal_transaction_id": "TEXT",
                    }
                    for name, definition in additions.items():
                        if name not in existing:
                            connection.execute(f"ALTER TABLE transactions ADD COLUMN {name} {definition}")

                connection.execute(
                    "CREATE TABLE IF NOT EXISTS transaction_submission_tokens "
                    "(submission_token TEXT PRIMARY KEY, transaction_id TEXT NOT NULL, "
                    "submission_signature TEXT, created_at TEXT NOT NULL)"
                )
                token_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(transaction_submission_tokens)"
                    ).fetchall()
                }
                if "submission_signature" not in token_columns:
                    connection.execute(
                        "ALTER TABLE transaction_submission_tokens "
                        "ADD COLUMN submission_signature TEXT"
                    )
                connection.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_submission "
                    "ON transactions(transaction_submission_token) "
                    "WHERE transaction_submission_token IS NOT NULL"
                )
                connection.execute("CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(transaction_date)")
                connection.execute("CREATE INDEX IF NOT EXISTS idx_transactions_ticker ON transactions(ticker)")
                connection.execute("CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(transaction_status)")

                if "holdings" in tables:
                    holding_columns = {row["name"] for row in connection.execute(
                        "PRAGMA table_info(holdings)"
                    ).fetchall()}
                    if "holding_identity" not in holding_columns:
                        connection.execute("ALTER TABLE holdings ADD COLUMN holding_identity TEXT")
                    for row in connection.execute(
                        "SELECT rowid, holding_identity FROM holdings"
                    ).fetchall():
                        if not row["holding_identity"]:
                            connection.execute(
                                "UPDATE holdings SET holding_identity=? WHERE rowid=?",
                                (uuid.uuid4().hex, row["rowid"]),
                            )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            log_event(self.logger, "transaction_schema_migrated",
                      "Transaction schema migration completed", db=str(self.db_path))
        finally:
            connection.close()

    def _update_derived_holding_columns(
        self,
        connection: sqlite3.Connection,
        *,
        row: sqlite3.Row | Mapping[str, Any],
        holding_id: int,
        shares: Decimal,
        cost_basis: Decimal,
    ) -> None:
        """Persist recalculated derived columns in the sale/reversal transaction.

        The authoritative values are the current shares, amount invested, existing
        current price, and per-share dividend.  Stored aggregates are never used
        to recalculate income or market value.
        """
        columns = {str(r[1]) for r in connection.execute("PRAGMA table_info(holdings)").fetchall()}
        mapping = dict(row)
        per_share = reliable_per_share_dividend(mapping)
        derived = derive_holding_financials(
            shares=pretty_decimal(shares),
            amount_invested=pretty_decimal(cost_basis),
            current_price=mapping.get("current_price"),
            annual_dividend_per_share=per_share,
        )
        assignments: list[str] = []
        parameters: list[Any] = []
        for name, value in (
            ("avg_cost", derived["average_cost"]),
            ("market_value", derived["market_value"]),
            ("unrealized_gain", derived["unrealized_gain"]),
            ("unrealized_gain_pct", derived["unrealized_gain_pct"]),
            ("annualized_income", derived["annual_income"]),
            ("dividend_yield_pct", derived["dividend_yield_pct"]),
            ("yield_on_cost_pct", derived["yield_on_cost_pct"]),
        ):
            if name in columns:
                assignments.append(f"{name}=?")
                parameters.append(None if value is None else str(pretty_decimal(Decimal(str(value)))))
        if assignments:
            parameters.append(holding_id)
            connection.execute(
                f"UPDATE holdings SET {', '.join(assignments)} WHERE rowid=?",
                parameters,
            )

    def available_cash(self) -> Decimal:
        """Return the persisted available-cash balance."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT balance FROM portfolio_cash WHERE account_name='available'"
            ).fetchone()
            return decimal_value(row["balance"] if row else "0")

    @staticmethod
    def _normalize_full_sale(
        shares_before: Decimal,
        shares_sold: Decimal,
        full_position: bool,
    ) -> tuple[Decimal, bool]:
        """Return effective shares and full-sale status.

        Full-sale status is determined by quantity as well as the checkbox:
        entering exactly ``shares_before`` is a full sale even if the UI checkbox
        was left unchecked.
        """
        if shares_sold <= ZERO:
            raise TransactionValidationError("Shares sold must be greater than zero.")
        if shares_sold > shares_before:
            raise TransactionValidationError("Shares sold cannot exceed shares owned.")
        effective_full = bool(full_position or shares_sold == shares_before)
        effective_shares = shares_before if effective_full else shares_sold
        return effective_shares, effective_full

    def calculate_sale(
        self,
        *,
        shares_before: Decimal,
        cost_before: Decimal,
        annual_per_share: Decimal,
        shares_sold: Decimal,
        sale_price: Decimal,
        net_proceeds: Decimal,
        explicit_fees: Decimal = ZERO,
        broker_cost_basis: Decimal | None = None,
        full_position: bool = False,
    ) -> dict[str, Any]:
        """Centralize and validate every sale financial calculation.

        Formulas:

        - gross = shares * sale price
        - adjustment = net - (gross - explicit fees)
        - average cost = cost_before / shares_before
        - estimated or broker basis sold
        - remaining cost = cost_before - basis sold
        - realized gain = net - basis sold

        ``realized_return_pct`` is ``None`` when basis sold is zero.  Fees are
        never deducted twice; explicit fees reduce proceeds conceptually but
        only the actual net proceeds affect realized gain and cash.
        """
        if shares_before < ZERO or cost_before < ZERO:
            raise TransactionValidationError("Holding shares and cost basis cannot be negative.")
        if sale_price <= ZERO:
            raise TransactionValidationError("Sale price must be greater than zero.")
        if net_proceeds < ZERO:
            raise TransactionValidationError("Net proceeds cannot be negative.")
        if explicit_fees < ZERO:
            raise TransactionValidationError("Explicit brokerage fees cannot be negative.")

        effective_shares, effective_full = self._normalize_full_sale(
            shares_before, shares_sold, full_position
        )
        gross = money(effective_shares * sale_price)
        adjustment = money(net_proceeds - (gross - explicit_fees))

        if broker_cost_basis is not None:
            if broker_cost_basis < ZERO:
                raise TransactionValidationError("Broker-reported cost basis cannot be negative.")
            basis_sold = money(broker_cost_basis)
            method = "BROKER_REPORTED"
        else:
            average = cost_before / shares_before if shares_before else ZERO
            basis_sold = money(average * effective_shares)
            method = "AVERAGE_COST_ESTIMATE"

        if effective_full and broker_cost_basis is not None:
            if basis_sold != money(cost_before):
                raise TransactionValidationError(
                    "Full-sale broker-reported cost basis conflicts with the stored total basis; "
                    "reconciliation is required."
                )

        cost_after = cost_before - basis_sold
        if cost_after < -Decimal("0.005"):
            raise TransactionValidationError("The remaining cost basis cannot be negative.")
        cost_after = ZERO if abs(cost_after) < Decimal("0.005") else money(cost_after)
        shares_after = shares_before - effective_shares
        if effective_full:
            shares_after = ZERO
            cost_after = ZERO

        realized = money(net_proceeds - basis_sold)
        realized_pct = (
            (realized / basis_sold * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if basis_sold != ZERO
            else None
        )
        dividend_reduction = money(effective_shares * annual_per_share)
        remaining_income = money(shares_after * annual_per_share)
        return {
            "is_full_sale": effective_full,
            "shares_before": shares_before,
            "shares_after": shares_after,
            "effective_shares": effective_shares,
            "cost_basis_before": money(cost_before),
            "cost_basis_after": cost_after,
            "average_cost_before": money(cost_before / shares_before) if shares_before else ZERO,
            "average_cost_after": money(cost_after / shares_after) if shares_after else ZERO,
            "gross_proceeds": gross,
            "net_proceeds": money(net_proceeds),
            "explicit_fees": money(explicit_fees),
            "proceeds_adjustment": adjustment,
            "cost_basis_sold": basis_sold,
            "cost_basis_method": method,
            "realized_gain_loss": realized,
            "realized_return_pct": realized_pct,
            "estimated_dividend_reduction": dividend_reduction,
            "remaining_projected_income": remaining_income,
        }

    def _holding_snapshot(self, connection: sqlite3.Connection, holding_id: int) -> Mapping[str, Any]:
        row = connection.execute(
            "SELECT rowid AS _holding_id, * FROM holdings WHERE rowid=?",
            (int(holding_id),),
        ).fetchone()
        if row is None:
            raise TransactionValidationError("The holding changed or no longer exists.")
        return row

    def preview_sale(
        self,
        holding_id: int,
        *,
        shares_sold: Any,
        sale_price: Any,
        net_proceeds: Any | None = None,
        explicit_fees: Any = ZERO,
        broker_cost_basis: Any | None = None,
        full_position: bool = False,
    ) -> dict[str, Any]:
        """Read an authoritative holding and return a side-effect-free preview."""
        with self._connect() as connection:
            row = self._holding_snapshot(connection, holding_id)
            shares_before = decimal_value(row["shares"] if row["shares"] is not None else ZERO)
            cost_before = decimal_value(row["amount_invested"] if row["amount_invested"] is not None else ZERO)
            annual_per_share = decimal_value(row["annual_div_per_share"] if "annual_div_per_share" in row.keys() and row["annual_div_per_share"] is not None else ZERO)

            sold = decimal_value(shares_sold)
            price = decimal_value(sale_price)
            net = money(decimal_value(net_proceeds))
            fees = decimal_value(explicit_fees)
            broker_basis = None if broker_cost_basis in (None, "") else decimal_value(broker_cost_basis)
            net = money(gross if net_proceeds in (None, "") else decimal_value(net_proceeds))
            fees = decimal_value(explicit_fees)
            broker_basis = None if broker_cost_basis in (None, "") else decimal_value(broker_cost_basis)
            if str(row["ticker"]).strip().upper() == "HD":
                raise TransactionValidationError(
                    "HD sales use the specialized HD sale workflow (account-level custody, fees and basis reconciliation); the generic sale path is not available for HD."
                )
        return self.calculate_sale(
            shares_before=shares_before,
            cost_before=cost_before,
            annual_per_share=annual_per_share,
            shares_sold=sold,
            sale_price=price,
            net_proceeds=net,
            explicit_fees=fees,
            broker_cost_basis=broker_basis,
            full_position=full_position,
        )

    @staticmethod
    def submission_signature(
        *,
        holding_identity: str | None,
        ticker: str,
        sale_date: str,
        shares_sold: Decimal,
        sale_price: Decimal,
        net_proceeds: Decimal,
        explicit_fees: Decimal,
        destination: str,
        broker_cost_basis: Decimal | None,
        full_position: bool,
        notes: str,
    ) -> str:
        """Bind a submission token to the exact logical sale details.

        The signature excludes derived values and timestamps, but includes all
        user-controlled financial inputs and the stable holding identity.  It
        prevents a materially changed transaction from replaying an earlier
        sale that reused a browser token.
        """
        payload = {
            "holding_identity": holding_identity,
            "ticker": ticker,
            "sale_date": sale_date,
            "shares_sold": pretty_decimal(shares_sold),
            "sale_price": pretty_decimal(sale_price),
            "net_proceeds": pretty_decimal(net_proceeds),
            "explicit_fees": pretty_decimal(explicit_fees),
            "destination": destination,
            "broker_cost_basis": None if broker_cost_basis is None else pretty_decimal(broker_cost_basis),
            "full_position": bool(full_position),
            "notes": notes,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def sell(
        self,
        holding_id: int,
        *,
        sale_date: str,
        shares_sold: Any,
        sale_price: Any,
        net_proceeds: Any,
        destination: str = "securities",
        explicit_fees: Any = ZERO,
        broker_cost_basis: Any | None = None,
        notes: str = "",
        confirmed: bool = False,
        submission_token: str | None = None,
        full_position: bool = False,
        expected_identity: str | None = None,
        expected_shares: Any | None = None,
        expected_cost_basis: Any | None = None,
    ) -> dict[str, Any] | None:
        """Persist a confirmed sale atomically after stale-state revalidation.

        The optional preview snapshot fields identify stale dialogs.  The
        authoritative holding is reloaded under ``BEGIN IMMEDIATE`` and must
        match ticker identity, shares, and stored cost basis before write.
        """
        if not confirmed:
            raise TransactionValidationError("Sale requires final confirmation.")
        if destination not in {"retain", "withdraw", "securities"}:
            raise TransactionValidationError("Invalid proceeds destination.")
        try:
            parsed_sale_date = date.fromisoformat(sale_date)
        except (TypeError, ValueError) as exc:
            raise TransactionValidationError("Sale date must use YYYY-MM-DD format.") from exc
        if parsed_sale_date > date.today():
            raise TransactionValidationError("Future-dated sales are not allowed.")

        def operation() -> dict[str, Any]:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = self._holding_snapshot(connection, holding_id)
                ticker = str(row["ticker"]).strip().upper()
                if ticker == "HD":
                    raise TransactionValidationError(
                        "HD sales use the specialized HD sale workflow (account-level custody, fees and basis reconciliation); the generic sale path is not available for HD."
                    )
                holdings_columns = {str(r[1]) for r in connection.execute("PRAGMA table_info(holdings)").fetchall()}
                identity = str(row["holding_identity"]) if "holding_identity" in holdings_columns and row["holding_identity"] else None
                shares_before = decimal_value(row["shares"] if row["shares"] is not None else ZERO)
                cost_before = decimal_value(row["amount_invested"] if row["amount_invested"] is not None else ZERO)
                annual_per_share = decimal_value(row["annual_div_per_share"] if "annual_div_per_share" in row.keys() and row["annual_div_per_share"] is not None else ZERO)

                sold = decimal_value(shares_sold)
                price = decimal_value(sale_price)
                net = money(decimal_value(net_proceeds))
                fees = decimal_value(explicit_fees)
                broker_basis = None if broker_cost_basis in (None, "") else decimal_value(broker_cost_basis)
                fingerprint = self.submission_signature(
                    holding_identity=identity,
                    ticker=ticker,
                    sale_date=sale_date,
                    shares_sold=sold,
                    sale_price=price,
                    net_proceeds=net,
                    explicit_fees=fees,
                    destination=destination,
                    broker_cost_basis=broker_basis,
                    full_position=full_position,
                    notes=notes,
                )
                if submission_token:
                    existing = connection.execute(
                        "SELECT transaction_id,submission_signature "
                        "FROM transaction_submission_tokens WHERE submission_token=?",
                        (submission_token,),
                    ).fetchone()
                    if existing:
                        stored_fingerprint = existing["submission_signature"] if "submission_signature" in existing.keys() else None
                        if stored_fingerprint is not None and stored_fingerprint != fingerprint:
                            raise TransactionValidationError(
                                "This submission token is already bound to different sale details."
                            )
                        existing_transaction = connection.execute(
                            "SELECT * FROM transactions WHERE transaction_id=?",
                            (existing["transaction_id"],),
                        ).fetchone()
                        if existing_transaction is not None:
                            if stored_fingerprint is None:
                                legacy_signature = self.submission_signature(
                                    holding_identity=existing_transaction["holding_identity"],
                                    ticker=existing_transaction["ticker"] or "",
                                    sale_date=existing_transaction["transaction_date"],
                                    shares_sold=decimal_value(existing_transaction["shares"]),
                                    sale_price=decimal_value(existing_transaction["price_per_share"]),
                                    net_proceeds=decimal_value(existing_transaction["net_proceeds"]),
                                    explicit_fees=decimal_value(existing_transaction["explicit_fees"]) if "explicit_fees" in existing_transaction.keys() else decimal_value(existing_transaction["fees"]),
                                    destination=existing_transaction["proceeds_destination"] or "retain",
                                    broker_cost_basis=decimal_value(existing_transaction["cost_basis_sold"]) if existing_transaction["cost_basis_method"] == "BROKER_REPORTED" else None,
                                    full_position=decimal_value(existing_transaction["shares"]) == decimal_value(existing_transaction["shares_before"]),
                                    notes=existing_transaction["notes"] or "",
                                )
                                if legacy_signature != fingerprint:
                                    raise TransactionValidationError(
                                        "This submission token is already bound to different sale details."
                                    )
                                connection.execute(
                                    "UPDATE transaction_submission_tokens "
                                    "SET submission_signature=? WHERE submission_token=?",
                                    (fingerprint, submission_token),
                                )
                                connection.commit()
                            return dict(existing_transaction)

                if expected_identity is not None and identity is not None and expected_identity != identity:
                    raise TransactionValidationError("The holding identity changed after the preview was generated.")
                if expected_shares is not None and decimal_value(expected_shares) != shares_before:
                    raise TransactionValidationError("The holding shares changed after the preview was generated.")
                if expected_cost_basis is not None and money(decimal_value(expected_cost_basis)) != money(cost_before):
                    raise TransactionValidationError("The holding cost basis changed after the preview was generated.")

                preview = self.calculate_sale(
                    shares_before=shares_before,
                    cost_before=cost_before,
                    annual_per_share=annual_per_share,
                    shares_sold=sold,
                    sale_price=price,
                    net_proceeds=net,
                    explicit_fees=fees,
                    broker_cost_basis=broker_basis,
                    full_position=full_position,
                )

                cash_row = connection.execute(
                    "SELECT balance FROM portfolio_cash WHERE account_name='available'"
                ).fetchone()
                cash_before = decimal_value(cash_row["balance"] if cash_row else ZERO)
                cash_after = cash_before + preview["net_proceeds"] if destination == "retain" else cash_before
                transaction_id = uuid.uuid4().hex
                sequence = int(connection.execute(
                    "SELECT COALESCE(MAX(created_sequence), 0) + 1 FROM transactions"
                ).fetchone()[0])
                connection.execute(
                    """
                    INSERT INTO transactions (
                        transaction_id,transaction_submission_token,holding_identity,ticker,
                        transaction_type,transaction_date,shares,price_per_share,gross_proceeds,
                        net_proceeds,explicit_fees,proceeds_adjustment,fees,cost_basis_sold,
                        cost_basis_method,realized_gain_loss,realized_return_pct,
                        proceeds_destination,shares_before,shares_after,cost_basis_before,
                        cost_basis_after,notes,created_at,created_sequence,transaction_status
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        transaction_id, submission_token, identity, ticker, "SELL", sale_date,
                        str(preview["effective_shares"]), str(pretty_decimal(price)),
                        str(pretty_decimal(preview["gross_proceeds"])),
                        str(pretty_decimal(preview["net_proceeds"])),
                        str(pretty_decimal(preview["explicit_fees"])),
                        str(pretty_decimal(preview["proceeds_adjustment"])),
                        "0", str(pretty_decimal(preview["cost_basis_sold"])),
                        preview["cost_basis_method"],
                        str(pretty_decimal(preview["realized_gain_loss"])),
                        None if preview["realized_return_pct"] is None else str(pretty_decimal(preview["realized_return_pct"])),
                        destination, str(pretty_decimal(shares_before)),
                        str(pretty_decimal(preview["shares_after"])),
                        str(pretty_decimal(preview["cost_basis_before"])),
                        str(pretty_decimal(preview["cost_basis_after"])), notes.strip(),
                        " ", sequence, "ACTIVE",
                    ),
                )
                connection.execute(
                    "UPDATE transactions SET created_at=datetime('now') WHERE transaction_id=?",
                    (transaction_id,),
                )
                if submission_token:
                    connection.execute(
                        "INSERT OR IGNORE INTO transaction_submission_tokens "
                        "(submission_token,transaction_id,submission_signature,created_at) "
                        "VALUES (?,?,?,datetime('now'))",
                        (submission_token, transaction_id, fingerprint),
                    )
                if preview["shares_after"] == ZERO:
                    connection.execute(
                        "UPDATE holdings SET shares=0, amount_invested=0 WHERE rowid=?",
                        (holding_id,),
                    )
                else:
                    connection.execute(
                        "UPDATE holdings SET shares=?, amount_invested=? WHERE rowid=?",
                        (str(pretty_decimal(preview["shares_after"])),
                         str(pretty_decimal(preview["cost_basis_after"])), holding_id),
                    )
                self._update_derived_holding_columns(
                    connection,
                    row=row,
                    holding_id=holding_id,
                    shares=preview["shares_after"],
                    cost_basis=preview["cost_basis_after"],
                )
                if destination in {"retain", "withdraw"}:
                    connection.execute(
                        "UPDATE portfolio_cash SET balance=?, updated_at=datetime('now') "
                        "WHERE account_name='available'",
                        (str(pretty_decimal(cash_after)),),
                    )
                if destination == "withdraw":
                    withdrawal_id = uuid.uuid4().hex
                    connection.execute(
                        """
                        INSERT INTO transactions (
                            transaction_id,holding_identity,ticker,transaction_type,transaction_date,
                            shares,price_per_share,gross_proceeds,net_proceeds,explicit_fees,
                            proceeds_adjustment,fees,cost_basis_sold,cost_basis_method,
                            realized_gain_loss,realized_return_pct,proceeds_destination,
                            shares_before,shares_after,cost_basis_before,cost_basis_after,
                            notes,created_at,created_sequence,transaction_status,
                            reversal_transaction_id
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            withdrawal_id, identity, None, "WITHDRAWAL", sale_date,
                            "0", "0", "0", str(pretty_decimal(preview["net_proceeds"])),
                            "0", "0", "0", "0", "LINKED_TO_SALE", "0", None,
                            "withdrawal", "0", "0", "0", "0",
                            f"Linked external withdrawal for sale {transaction_id}",
                            " ", sequence + 1, "ACTIVE", transaction_id,
                        ),
                    )
                    connection.execute(
                        "UPDATE transactions SET created_at=datetime('now') WHERE transaction_id=?",
                        (withdrawal_id,),
                    )
                connection.commit()
                log_event(
                    self.logger, "sale_created", "Sale transaction committed",
                    transaction_id=transaction_id, ticker=ticker, destination=destination,
                )
                return self.get_transaction_after_commit(transaction_id)
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

        key = (str(self.db_path.resolve()), str(submission_token))
        with self._guard:
            result = operation()
            if submission_token:
                self._completed_tokens.add(key)
            return result

    def get_transaction_after_commit(self, transaction_id: str) -> dict[str, Any]:
        """Read a transaction after the write connection has committed."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM transactions WHERE transaction_id=?",
                (transaction_id,),
            ).fetchone()
            if row is None:
                raise TransactionValidationError("Transaction not found.")
            return dict(row)

    def get_transaction(self, transaction_id: str) -> dict[str, Any]:
        """Return one transaction record for audit or UI refresh."""
        return self.get_transaction_after_commit(transaction_id)

    def list_transactions(
        self,
        *,
        ticker: str | None = None,
        transaction_type: str | None = None,
        status: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        year: int | None = None,
        sort_by: str = "created_sequence",
        descending: bool = True,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Filter and paginate the persisted transaction ledger.

        Filters are exact for ticker/type/status and inclusive for dates.  Sorting
        uses the deterministic ``created_sequence`` fallback for multiple sales
        recorded in the same second.
        """
        conditions: list[str] = []
        parameters: list[Any] = []
        if ticker:
            conditions.append("ticker=?")
            parameters.append(ticker.strip().upper())
        if transaction_type:
            conditions.append("transaction_type=?")
            parameters.append(transaction_type)
        if status:
            conditions.append("transaction_status=?")
            parameters.append(status)
        if date_from:
            conditions.append("transaction_date>=?")
            parameters.append(date_from)
        if date_to:
            conditions.append("transaction_date<=?")
            parameters.append(date_to)
        if year is not None:
            conditions.append("substr(transaction_date,1,4)=?")
            parameters.append(str(year))

        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        allowed_sort = {
            "created_sequence": "created_sequence",
            "transaction_date": "transaction_date",
            "ticker": "ticker",
            "transaction_type": "transaction_type",
            "transaction_status": "transaction_status",
        }
        order = allowed_sort.get(sort_by, "created_sequence")
        direction = "DESC" if descending else "ASC"
        sql = f"SELECT * FROM transactions{where} ORDER BY {order} {direction}"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            parameters.extend([max(0, int(limit)), max(0, int(offset))])
        with self._connect() as connection:
            return [
                dict(row)
                for row in connection.execute(sql, parameters).fetchall()
            ]

    def reverse(self, transaction_id: str, *, confirmed: bool = False) -> dict[str, Any]:
        """Reverse only when the post-sale holding state is still unchanged.

        The current holding must match the recorded stable identity, shares_after,
        and cost_basis_after.  A later sale or withdrawal (deterministic
        ``created_sequence`` ordering) blocks reversal.  Cash and holdings are
        changed in the same ``BEGIN IMMEDIATE`` transaction.
        """
        if not confirmed:
            raise TransactionReversalError("Transaction reversal requires explicit confirmation.")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            sale = connection.execute(
                "SELECT * FROM transactions WHERE transaction_id=? "
                "AND transaction_type='SELL'",
                (transaction_id,),
            ).fetchone()
            if sale is None:
                raise TransactionReversalError("Eligible sale transaction not found.")
            if sale["transaction_status"] != "ACTIVE":
                raise TransactionReversalError("Only active transactions can be reversed.")
            if str(sale["ticker"] or "").upper() == "HD":
                raise TransactionReversalError("HD sales are reversed through the HD sale workflow.")

            later = connection.execute(
                "SELECT 1 FROM transactions "
                "WHERE created_sequence>? AND transaction_status='ACTIVE' "
                "AND (ticker=? OR holding_identity=? OR transaction_type='WITHDRAWAL') "
                "LIMIT 1",
                (
                    sale["created_sequence"],
                    sale["ticker"],
                    sale["holding_identity"],
                ),
            ).fetchone()
            if later:
                raise TransactionReversalError(
                    "This sale is followed by another transaction and cannot be reversed safely."
                )

            holding = None
            if sale["holding_identity"]:
                holding = connection.execute(
                    "SELECT rowid AS _holding_id, * FROM holdings "
                    "WHERE holding_identity=?",
                    (sale["holding_identity"],),
                ).fetchone()
            if holding is None:
                holding = connection.execute(
                    "SELECT rowid AS _holding_id, * FROM holdings "
                    "WHERE ticker=?",
                    (sale["ticker"],),
                ).fetchone()
                if holding is not None and sale["holding_identity"]:
                    raise TransactionReversalError(
                        "The holding identity changed after the sale; reversal is blocked."
                    )

            if holding is None:
                if money(decimal_value(sale["shares_after"])) != ZERO:
                    raise TransactionReversalError(
                        "The post-sale holding is missing and cannot be restored safely."
                    )
                connection.execute(
                    "INSERT INTO holdings(ticker,shares,amount_invested,holding_identity) "
                    "VALUES(?,?,?,?)",
                    (
                        sale["ticker"], sale["shares_before"], sale["cost_basis_before"],
                        sale["holding_identity"] or uuid.uuid4().hex,
                    ),
                )
            else:
                current_shares = decimal_value(
                    holding["shares"] if holding["shares"] is not None else ZERO
                )
                current_cost = decimal_value(
                    holding["amount_invested"] if holding["amount_invested"] is not None else ZERO
                )
                if money(current_shares) != money(decimal_value(sale["shares_after"])):
                    raise TransactionReversalError(
                        "The holding shares were modified after this sale; reversal is blocked."
                    )
                if money(current_cost) != money(decimal_value(sale["cost_basis_after"])):
                    raise TransactionReversalError(
                        "The holding cost basis was modified after this sale; reversal is blocked."
                    )
                connection.execute(
                    "UPDATE holdings SET shares=?,amount_invested=? WHERE rowid=?",
                    (sale["shares_before"], sale["cost_basis_before"], holding["_holding_id"]),
                )
                self._update_derived_holding_columns(
                    connection,
                    row=holding,
                    holding_id=holding["_holding_id"],
                    shares=decimal_value(sale["shares_before"]),
                    cost_basis=decimal_value(sale["cost_basis_before"]),
                )

            net = decimal_value(sale["net_proceeds"])
            cash_row = connection.execute(
                "SELECT balance FROM portfolio_cash WHERE account_name='available'"
            ).fetchone()
            cash = decimal_value(cash_row["balance"] if cash_row else ZERO)
            if sale["proceeds_destination"] == "retain":
                reversed_cash = cash - net
                if reversed_cash < ZERO:
                    raise TransactionReversalError(
                        "Available cash is insufficient to reverse this retained sale."
                    )
                connection.execute(
                    "UPDATE portfolio_cash SET balance=?,updated_at=datetime('now') "
                    "WHERE account_name='available'",
                    (str(pretty_decimal(reversed_cash)),),
                )
            elif sale["proceeds_destination"] == "withdraw":
                connection.execute(
                    "UPDATE transactions SET transaction_status='REVERSED',"
                    "reversed_at=datetime('now') WHERE reversal_transaction_id=?",
                    (transaction_id,),
                )

            reversal_id = uuid.uuid4().hex
            connection.execute(
                "UPDATE transactions SET transaction_status='REVERSED',"
                "reversed_at=datetime('now'),reversal_transaction_id=? "
                "WHERE transaction_id=?",
                (reversal_id, transaction_id),
            )
            connection.commit()
            log_event(
                self.logger, "transaction_reversed",
                "Sale transaction reversed", transaction_id=transaction_id,
            )
            return self.get_transaction_after_commit(transaction_id)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def pretty_decimal(value: Decimal) -> str:
    """Format a Decimal as a stable decimal string for SQLite TEXT storage."""
    return format(value, "f")
