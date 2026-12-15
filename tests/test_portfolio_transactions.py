from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from portfolio_transactions import (
    TransactionReversalError,
    TransactionService,
    TransactionValidationError,
)


class PortfolioTransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.temp.name) / "portfolio.db"
        with sqlite3.connect(self.db) as connection:
            connection.execute(
                """
                CREATE TABLE holdings (
                    ticker TEXT, shares REAL, amount_invested REAL,
                    annual_div_per_share REAL DEFAULT 0
                )
                """
            )
            connection.execute(
                "INSERT INTO holdings(ticker, shares, amount_invested, annual_div_per_share) "
                "VALUES ('JEPI', 100, 5200, 4)"
            )
        self.service = TransactionService(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_mandatory_jepi_retained_partial_sale_preview(self) -> None:
        preview = self.service.preview_sale(
            1,
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
        )
        self.assertEqual(preview["shares_before"], 100)
        self.assertEqual(preview["shares_after"], 75)
        self.assertEqual(preview["cost_basis_before"], 5200)
        self.assertEqual(preview["cost_basis_after"], 3900)
        self.assertEqual(preview["average_cost_before"], 52)
        self.assertEqual(preview["average_cost_after"], 52)
        self.assertEqual(preview["gross_proceeds"], 1462.5)
        self.assertEqual(preview["net_proceeds"], 1462.5)
        self.assertEqual(preview["cost_basis_sold"], 1300)
        self.assertEqual(preview["realized_gain_loss"], 162.5)
        self.assertEqual(preview["realized_return_pct"], 12.5)

    def test_partial_sale_persists_and_reversal_restores(self) -> None:
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="retain",
            confirmed=True,
            submission_token="jepi-sale",
        )
        self.assertIsNotNone(sale)
        self.assertEqual(self.service.available_cash(), 1462.5)
        with sqlite3.connect(self.db) as connection:
            row = connection.execute("SELECT shares, amount_invested FROM holdings").fetchone()
            self.assertEqual(row[0], 75)
            self.assertEqual(float(row[1]), 3900)
        self.assertIsNone(self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="retain",
            confirmed=True,
            submission_token="jepi-sale",
        ))
        reversed_sale = self.service.reverse(sale["transaction_id"], confirmed=True)
        self.assertEqual(reversed_sale["transaction_status"], "REVERSED")
        self.assertEqual(self.service.available_cash(), 0)
        with sqlite3.connect(self.db) as connection:
            row = connection.execute("SELECT shares, amount_invested FROM holdings").fetchone()
            self.assertEqual(row[0], 100)
            self.assertEqual(float(row[1]), 5200)

    def test_withdrawal_keeps_cash_and_is_linked(self) -> None:
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="10",
            sale_price="50",
            net_proceeds="500",
            destination="withdraw",
            confirmed=True,
        )
        self.assertEqual(self.service.available_cash(), 0)
        transactions = self.service.list_transactions()
        withdrawal = next(row for row in transactions if row["transaction_type"] == "WITHDRAWAL")
        self.assertEqual(withdrawn := float(withdrawal["net_proceeds"]), 500)
        self.assertEqual(withdrawal["reversal_transaction_id"], sale["transaction_id"])

    def test_broker_basis_and_full_sale_conflict(self) -> None:
        preview = self.service.preview_sale(
            1,
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            broker_cost_basis="1200",
        )
        self.assertEqual(preview["cost_basis_sold"], 1200)
        self.assertEqual(preview["cost_basis_after"], 4000)
        with self.assertRaises(TransactionValidationError):
            self.service.sell(
                1,
                sale_date="2026-12-15",
                shares_sold="100",
                sale_price="50",
                net_proceeds="5000",
                destination="retain",
                broker_cost_basis="4999",
                confirmed=True,
                full_position=True,
            )

    def test_oversale_rejection_and_future_date_rejection(self) -> None:
        with self.assertRaises(TransactionValidationError):
            self.service.preview_sale(1, shares_sold="101", sale_price="50")
        with self.assertRaises(TransactionValidationError):
            self.service.sell(
                1,
                sale_date="2099-01-01",
                shares_sold="1",
                sale_price="50",
                net_proceeds="50",
                destination="retain",
                confirmed=True,
            )

    def test_full_fractional_sale_and_duplicate_migration(self) -> None:
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="100",
            sale_price="52",
            net_proceeds="5200",
            destination="retain",
            confirmed=True,
            full_position=True,
        )
        self.assertEqual(float(sale["shares_after"]), 0)
        self.assertEqual(float(sale["cost_basis_after"]), 0)
        self.service.migrate()
        self.service.migrate()
        with sqlite3.connect(self.db) as connection:
            count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
