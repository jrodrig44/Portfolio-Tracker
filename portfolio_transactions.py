from __future__ import annotations

import logging
import shutil
import sqlite3
import threading
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping

from logging_setup import log_event


class TransactionValidationError(ValueError):
    pass


class TransactionReversalError(ValueError):
    pass


def decimal_value(value: Any) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise TransactionValidationError("Invalid numeric transaction value.") from exc
    if not result.is_finite():
        raise TransactionValidationError("Transaction values must be finite.")
    return result


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class TransactionService:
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
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if self.db_path.exists():
            backup = self.db_path.with_suffix(self.db_path.suffix + ".transactions-backup")
            if not backup.exists():
                shutil.copy2(self.db_path, backup)
                log_event(self.logger, "transaction_migration_backup_created", "Transaction migration backup created", backup=str(backup))

        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS portfolio_cash (
                    account_name TEXT PRIMARY KEY,
                    balance TEXT NOT NULL DEFAULT '0.00',
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO portfolio_cash(account_name, balance, updated_at)
                VALUES ('available', '0.00', datetime('now'))
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS transactions (
                    transaction_id TEXT PRIMARY KEY,
                    ticker TEXT,
                    transaction_type TEXT NOT NULL,
                    transaction_date TEXT NOT NULL,
                    shares TEXT NOT NULL DEFAULT '0',
                    price_per_share TEXT NOT NULL DEFAULT '0',
                    gross_proceeds TEXT NOT NULL DEFAULT '0',
                    net_proceeds TEXT NOT NULL DEFAULT '0',
                    fees TEXT NOT NULL DEFAULT '0',
                    cost_basis_sold TEXT NOT NULL DEFAULT '0',
                    cost_basis_method TEXT NOT NULL DEFAULT 'AVERAGE_COST_ESTIMATE',
                    realized_gain_loss TEXT NOT NULL DEFAULT '0',
                    realized_return_pct TEXT NOT NULL DEFAULT '0',
                    proceeds_destination TEXT,
                    shares_before TEXT NOT NULL DEFAULT '0',
                    shares_after TEXT NOT NULL DEFAULT '0',
                    cost_basis_before TEXT NOT NULL DEFAULT '0',
                    cost_basis_after TEXT NOT NULL DEFAULT '0',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    transaction_status TEXT NOT NULL DEFAULT 'ACTIVE',
                    reversed_at TEXT,
                    reversal_transaction_id TEXT
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(transaction_date)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_transactions_ticker ON transactions(ticker)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(transaction_status)")

            existing = {str(row[1]) for row in connection.execute("PRAGMA table_info(transactions)").fetchall()}
            additions = {
                "realized_return_pct": "TEXT NOT NULL DEFAULT '0'",
                "reversed_at": "TEXT",
                "reversal_transaction_id": "TEXT",
            }
            for name, definition in additions.items():
                if name not in existing:
                    connection.execute(f"ALTER TABLE transactions ADD COLUMN {name} {definition}")
        log_event(self.logger, "transaction_schema_migrated", "Transaction schema migration completed", db=str(self.db_path))

    def available_cash(self) -> Decimal:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT balance FROM portfolio_cash WHERE account_name='available'"
            ).fetchone()
            return decimal_value(row["balance"] if row else "0")

    def preview_sale(
        self,
        holding_id: int,
        *,
        shares_sold: Any,
        sale_price: Any,
        net_proceeds: Any | None = None,
        broker_cost_basis: Any | None = None,
    ) -> dict[str, Any]:
        shares = decimal_value(shares_sold)
        price = decimal_value(sale_price)
        if shares <= 0:
            raise TransactionValidationError("Shares sold must be greater than zero.")
        if price < 0:
            raise TransactionValidationError("Sale price cannot be negative.")

        with self._connect() as connection:
            row = connection.execute("SELECT rowid AS _holding_id, * FROM holdings WHERE rowid=?", (int(holding_id),)).fetchone()
            if row is None:
                raise TransactionValidationError("The holding changed or no longer exists.")
            shares_before = decimal_value(row["shares"] if row["shares"] is not None else "0")
            cost_before = decimal_value(row["amount_invested"] if row["amount_invested"] is not None else "0")
            annual_per_share = decimal_value(row["annual_div_per_share"] if row["annual_div_per_share"] is not None else "0")
            if shares_before <= 0 or shares > shares_before:
                raise TransactionValidationError("Shares sold cannot exceed shares owned.")

        gross = money(shares * price)
        net = money(gross if net_proceeds in (None, "") else decimal_value(net_proceeds))
        if net < 0:
            raise TransactionValidationError("Net proceeds cannot be negative.")
        basis_method = "AVERAGE_COST_ESTIMATE"
        if broker_cost_basis not in (None, ""):
            basis_sold = money(decimal_value(broker_cost_basis))
            if basis_sold < 0:
                raise TransactionValidationError("Broker-reported cost basis cannot be negative.")
            basis_method = "BROKER_REPORTED"
        else:
            average = cost_before / shares_before if shares_before else Decimal("0")
            basis_sold = money(average * shares)

        cost_after = cost_before - basis_sold
        if cost_after < -Decimal("0.005"):
            raise TransactionValidationError("The remaining cost basis cannot be negative.")
        cost_after = Decimal("0") if abs(cost_after) < Decimal("0.005") else money(cost_after)
        shares_after = shares_before - shares
        if shares_after == 0:
            cost_after = Decimal("0")
        realized = money(net - basis_sold)
        realized_pct = (realized / basis_sold * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if basis_sold else Decimal("0")
        dividend_reduction = money(shares * annual_per_share)
        remaining_dividend = money((shares_after * annual_per_share))
        return {
            "shares_before": shares_before,
            "shares_after": shares_after,
            "cost_basis_before": money(cost_before),
            "cost_basis_after": cost_after,
            "average_cost_before": money(cost_before / shares_before) if shares_before else Decimal("0"),
            "average_cost_after": money(cost_after / shares_after) if shares_after else Decimal("0"),
            "gross_proceeds": gross,
            "net_proceeds": net,
            "fees_difference": money(gross - net),
            "cost_basis_sold": basis_sold,
            "cost_basis_method": basis_method,
            "realized_gain_loss": realized,
            "realized_return_pct": realized_pct,
            "estimated_dividend_reduction": dividend_reduction,
            "remaining_projected_income": remaining_dividend,
        }

    def sell(
        self,
        holding_id: int,
        *,
        sale_date: str,
        shares_sold: Any,
        sale_price: Any,
        net_proceeds: Any,
        destination: str,
        broker_cost_basis: Any | None = None,
        notes: str = "",
        confirmed: bool = False,
        submission_token: str | None = None,
        full_position: bool = False,
    ) -> dict[str, Any] | None:
        if not confirmed:
            raise TransactionValidationError("Sale requires final confirmation.")
        if destination not in {"retain", "withdraw"}:
            raise TransactionValidationError("Invalid proceeds destination.")
        try:
            parsed_sale_date = date.fromisoformat(sale_date)
        except (TypeError, ValueError) as exc:
            raise TransactionValidationError("Sale date must use YYYY-MM-DD format.") from exc
        if parsed_sale_date > date.today():
            raise TransactionValidationError("Future-dated sales are not allowed.")

        def operation() -> dict[str, Any]:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    row = connection.execute("SELECT rowid AS _holding_id, * FROM holdings WHERE rowid=?", (int(holding_id),)).fetchone()
                    if row is None:
                        raise TransactionValidationError("The holding changed or no longer exists.")
                    shares_before = decimal_value(row["shares"] if row["shares"] is not None else "0")
                    cost_before = decimal_value(row["amount_invested"] if row["amount_invested"] is not None else "0")
                    shares = decimal_value(shares_sold)
                    price = decimal_value(sale_price)
                    if shares <= 0 or shares > shares_before:
                        raise TransactionValidationError("Shares sold must be positive and cannot exceed shares owned.")
                    if price < 0:
                        raise TransactionValidationError("Sale price cannot be negative.")
                    gross = money(shares * price)
                    net = money(decimal_value(net_proceeds))
                    if net < 0:
                        raise TransactionValidationError("Net proceeds cannot be negative.")

                    if full_position:
                        shares = shares_before
                        if broker_cost_basis not in (None, ""):
                            broker_basis = decimal_value(broker_cost_basis)
                            if broker_basis != money(cost_before):
                                raise TransactionValidationError(
                                    "Full-sale broker-reported cost basis conflicts with the stored total basis; reconciliation is required."
                                )
                    annual_per_share = decimal_value(row["annual_div_per_share"] if row["annual_div_per_share"] is not None else "0")
                    if broker_cost_basis not in (None, ""):
                        basis_sold = money(decimal_value(broker_cost_basis))
                        basis_method = "BROKER_REPORTED"
                    else:
                        average = cost_before / shares_before if shares_before else Decimal("0")
                        basis_sold = money(average * shares)
                        basis_method = "AVERAGE_COST_ESTIMATE"
                    if basis_sold < 0:
                        raise TransactionValidationError("Broker-reported cost basis cannot be negative.")
                    cost_after = cost_before - basis_sold
                    if cost_after < -Decimal("0.005"):
                        raise TransactionValidationError("The remaining cost basis cannot be negative.")
                    cost_after = Decimal("0") if abs(cost_after) < Decimal("0.005") else money(cost_after)
                    shares_after = shares_before - shares
                    if full_position:
                        shares_after = Decimal("0")
                        cost_after = Decimal("0")
                    realized = money(net - basis_sold)
                    realized_pct = (
                        (realized / basis_sold * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        if basis_sold else Decimal("0")
                    )
                    preview = {
                        "shares_after": shares_after,
                        "cost_basis_before": money(cost_before),
                        "cost_basis_after": cost_after,
                        "gross_proceeds": gross,
                        "net_proceeds": net,
                        "cost_basis_sold": basis_sold,
                        "cost_basis_method": basis_method,
                        "realized_gain_loss": realized,
                        "realized_return_pct": realized_pct,
                    }
                    if full_position:
                        preview["shares_after"] = Decimal("0")
                        preview["cost_basis_after"] = Decimal("0")

                    cost_after = preview["cost_basis_after"]
                    cash_row = connection.execute("SELECT balance FROM portfolio_cash WHERE account_name='available'").fetchone()
                    cash_before = decimal_value(cash_row["balance"])
                    cash_after = cash_before + net if destination == "retain" else cash_before
                    transaction_id = uuid.uuid4().hex
                    transaction_status = "ACTIVE"
                    connection.execute(
                        """
                        INSERT INTO transactions (
                            transaction_id,ticker,transaction_type,transaction_date,shares,price_per_share,
                            gross_proceeds,net_proceeds,fees,cost_basis_sold,cost_basis_method,
                            realized_gain_loss,realized_return_pct,proceeds_destination,
                            shares_before,shares_after,cost_basis_before,cost_basis_after,
                            notes,created_at,transaction_status
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            transaction_id, str(row["ticker"]).strip().upper(), "SELL", sale_date,
                            str(shares), str(pretty_decimal(price)), str(pretty_decimal(gross)),
                            str(pretty_decimal(net)), str(pretty_decimal(gross - net)),
                            str(pretty_decimal(preview["cost_basis_sold"])), preview["cost_basis_method"],
                            str(pretty_decimal(preview["realized_gain_loss"])), str(pretty_decimal(preview["realized_return_pct"])),
                            destination, str(pretty_decimal(shares_before)), str(pretty_decimal(preview["shares_after"])),
                            str(pretty_decimal(preview["cost_basis_before"])), str(pretty_decimal(cost_after)),
                            notes.strip(), "datetime_placeholder", transaction_status,
                        ),
                    )
                    # Replace placeholder with a SQLite timestamp through the SQL function.
                    connection.execute("UPDATE transactions SET created_at=datetime('now') WHERE transaction_id=?", (transaction_id,))

                    if preview["shares_after"] == 0:
                        connection.execute("UPDATE holdings SET shares=0, amount_invested=0 WHERE rowid=?", (holding_id,))
                    else:
                        connection.execute(
                            "UPDATE holdings SET shares=?, amount_invested=? WHERE rowid=?",
                            (str(pretty_decimal(preview["shares_after"])), str(pretty_decimal(cost_after)), holding_id),
                        )
                    connection.execute(
                        "UPDATE portfolio_cash SET balance=?, updated_at=datetime('now') WHERE account_name='available'",
                        (str(pretty_decimal(cash_after)),),
                    )
                    if destination == "withdraw":
                        connection.execute(
                            """
                            INSERT INTO transactions (
                                transaction_id,ticker,transaction_type,transaction_date,shares,price_per_share,
                                gross_proceeds,net_proceeds,fees,cost_basis_sold,cost_basis_method,
                                realized_gain_loss,realized_return_pct,proceeds_destination,
                                shares_before,shares_after,cost_basis_before,cost_basis_after,
                                notes,created_at,transaction_status,reversal_transaction_id
                            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                uuid.uuid4().hex, None, "WITHDRAWAL", sale_date, "0", "0",
                                "0", str(pretty_decimal(net)), "0", "0", "LINKED_TO_SALE",
                                "0", "0", "withdrawal", "0", "0", "0", "0",
                                f"Linked external withdrawal for sale {transaction_id}", "datetime_placeholder",
                                "ACTIVE", transaction_id,
                            ),
                        )
                        connection.execute("UPDATE transactions SET created_at=datetime('now') WHERE reversal_transaction_id=?", (transaction_id,))
                    connection.commit()
                    log_event(
                        self.logger,
                        "sale_created",
                        "Sale transaction committed",
                        transaction_id=transaction_id,
                        ticker=str(row["ticker"]).strip().upper(),
                        destination=destination,
                    )
                    return self.get_transaction(transaction_id)
                except Exception:
                    connection.rollback()
                    raise

        key = (str(self.db_path.resolve()), str(submission_token))
        with self._guard:
            if submission_token and key in self._completed_tokens:
                return None
            result = operation()
            if submission_token:
                self._completed_tokens.add(key)
            return result

    def get_transaction(self, transaction_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM transactions WHERE transaction_id=?", (transaction_id,)).fetchone()
            if row is None:
                raise TransactionValidationError("Transaction not found.")
            return dict(row)

    def list_transactions(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM transactions ORDER BY transaction_date DESC, created_at DESC")]

    def reverse(self, transaction_id: str, *, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise TransactionReversalError("Transaction reversal requires explicit confirmation.")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            try:
                sale = connection.execute(
                    "SELECT * FROM transactions WHERE transaction_id=? AND transaction_type='SELL'",
                    (transaction_id,),
                ).fetchone()
                if sale is None:
                    raise TransactionReversalError("Eligible sale transaction not found.")
                if sale["transaction_status"] != "ACTIVE":
                    raise TransactionReversalError("Only active transactions can be reversed.")
                later = connection.execute(
                    "SELECT 1 FROM transactions WHERE ticker=? AND transaction_status='ACTIVE' "
                    "AND (transaction_date > ? OR (transaction_date = ? AND created_at > ?)) "
                    "AND transaction_type='SELL' LIMIT 1",
                    (sale["ticker"], sale["transaction_date"], sale["transaction_date"], sale["created_at"]),
                ).fetchone()
                if later:
                    raise TransactionReversalError("This sale is followed by another sale and cannot be reversed safely.")

                holding = connection.execute("SELECT rowid AS _holding_id, * FROM holdings WHERE ticker=?", (sale["ticker"],)).fetchone()
                if sale["shares_after"] == "0" and holding is None:
                    connection.execute(
                        "INSERT INTO holdings(ticker, shares, amount_invested) VALUES(?,?,?)",
                        (sale["ticker"], sale["shares_before"], sale["cost_basis_before"]),
                    )
                elif holding is not None:
                    connection.execute(
                        "UPDATE holdings SET shares=?, amount_invested=? WHERE rowid=?",
                        (sale["shares_before"], sale["cost_basis_before"], holding["_holding_id"]),
                    )
                else:
                    raise TransactionReversalError("Cannot restore the holding safely.")

                net = decimal_value(sale["net_proceeds"])
                cash_row = connection.execute("SELECT balance FROM portfolio_cash WHERE account_name='available'").fetchone()
                cash = decimal_value(cash_row["balance"])
                if sale["proceeds_destination"] == "retain":
                    cash = cash - net
                    if cash < 0:
                        raise TransactionReversalError("Reversal would make the available cash balance negative.")
                    connection.execute(
                        "UPDATE portfolio_cash SET balance=?, updated_at=datetime('now') WHERE account_name='available'",
                        (str(pretty_decimal(cash)),),
                    )
                else:
                    connection.execute(
                        "UPDATE transactions SET transaction_status='REVERSED', reversed_at=datetime('now') "
                        "WHERE reversal_transaction_id=?",
                        (transaction_id,),
                    )

                reversal_id = uuid.uuid4().hex
                connection.execute(
                    "UPDATE transactions SET transaction_status='REVERSED', reversed_at=datetime('now'), "
                    "reversal_transaction_id=? WHERE transaction_id=?",
                    (reversal_id, transaction_id),
                )
                connection.commit()
                log_event(self.logger, "transaction_reversed", "Sale transaction reversed", transaction_id=transaction_id)
                return self.get_transaction(transaction_id)
            except Exception:
                connection.rollback()
                raise
        finally:
            connection.close()


def pretty_decimal(value: Decimal) -> str:
    return format(value, "f")
