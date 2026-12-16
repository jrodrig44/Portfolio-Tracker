from __future__ import annotations

import sqlite3
import tempfile
import unittest
import ast
from pathlib import Path

from portfolio_transactions import (
    TransactionReversalError,
    TransactionService,
    TransactionValidationError,
)
from nicegui_app.services.portfolio_data import load_holdings
from nicegui_app.main import (
    HoldingsSubmissionState,
    SaleSubmissionState,
    eligible_sale_options,
    stable_holding_identity,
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

    def test_load_holdings_recalculates_stale_derived_values_after_sale(self) -> None:
        with sqlite3.connect(self.db) as connection:
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN avg_cost REAL"
            )
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN market_value REAL"
            )
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN unrealized_gain REAL"
            )
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN annualized_income REAL"
            )
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN effective_annual_div_per_share REAL"
            )
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN dividend_yield_pct REAL"
            )
            connection.execute(
                "ALTER TABLE holdings ADD COLUMN current_price REAL"
            )
            connection.execute(
                "UPDATE holdings SET holding_identity='jepi-identity', "
                "avg_cost=52, market_value=5850, unrealized_gain=650, "
                "annualized_income=400, effective_annual_div_per_share=4, "
                "dividend_yield_pct=6.84, current_price=58.5 "
                "WHERE ticker='JEPI'"
            )

        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="securities",
            confirmed=True,
        )
        row = load_holdings(self.db)[0]
        self.assertEqual(row["shares"], 75)
        self.assertEqual(row["cost_basis"], 3900)
        self.assertEqual(row["average_cost"], 52)
        self.assertEqual(row["market_value"], 4387.5)
        self.assertEqual(row["unrealized_gain"], 487.5)
        self.assertEqual(row["annual_income"], 300)
        self.assertEqual(float(sale["realized_gain_loss"]), 162.5)

    def test_full_sale_clears_stale_derived_columns_and_empty_portfolio(self) -> None:
        with sqlite3.connect(self.db) as connection:
            for name in ("avg_cost", "market_value", "unrealized_gain",
                         "annualized_income", "effective_annual_div_per_share",
                         "dividend_yield_pct", "current_price"):
                connection.execute(f"ALTER TABLE holdings ADD COLUMN {name} REAL")
            connection.execute(
                "UPDATE holdings SET holding_identity='jepi-identity', avg_cost=52, "
                "market_value=5850, unrealized_gain=650, annualized_income=400, "
                "effective_annual_div_per_share=4, dividend_yield_pct=6.84, "
                "current_price=58.5"
            )
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="100",
            sale_price="58.50",
            net_proceeds="5850",
            destination="securities",
            confirmed=True,
        )
        row = load_holdings(self.db)[0]
        self.assertEqual(row["shares"], 0)
        self.assertEqual(row["cost_basis"], 0)
        self.assertEqual(row["market_value"], 0)
        self.assertEqual(row["annual_income"], 0)
        self.assertEqual(row["unrealized_gain"], 0)
        self.assertEqual(float(sale["realized_gain_loss"]), 650)

    def test_missing_and_zero_dividend_and_price_values_remain_distinct(self) -> None:
        derived_db = Path(self.temp.name) / "derived.db"
        with sqlite3.connect(derived_db) as connection:
            connection.execute(
                "CREATE TABLE holdings (ticker TEXT, shares REAL, amount_invested REAL, "
                "annual_div_per_share REAL, effective_annual_div_per_share REAL, "
                "current_price REAL)"
            )
            connection.execute(
                "INSERT INTO holdings VALUES ('ZERO', 10, 100, 0, 0, 0)"
            )
            connection.execute(
                "INSERT INTO holdings VALUES ('MISSING', 10, 100, NULL, NULL, NULL)"
            )
        rows = load_holdings(derived_db)
        zero = next(row for row in rows if row["ticker"] == "ZERO")
        missing = next(row for row in rows if row["ticker"] == "MISSING")
        self.assertEqual(zero["annual_income"], 0)
        self.assertEqual(zero["market_value"], 0)
        self.assertIsNone(missing["market_value"])
        self.assertIsNone(missing["annual_income"])

    def test_multi_security_loader_recalculates_totals_after_sale(self) -> None:
        multi_db = Path(self.temp.name) / "multi.db"
        with sqlite3.connect(multi_db) as connection:
            connection.execute(
                "CREATE TABLE holdings (ticker TEXT, shares REAL, amount_invested REAL, "
                "annual_div_per_share REAL, effective_annual_div_per_share REAL, "
                "current_price REAL, market_value REAL, annualized_income REAL, "
                "unrealized_gain REAL)"
            )
            connection.execute(
                "INSERT INTO holdings VALUES ('JEPI',100,5200,4,4,58.5,5850,400,650)"
            )
            connection.execute(
                "INSERT INTO holdings VALUES ('SCHD',100,2500,1,1,30,3000,100,500)"
            )
        rows = load_holdings(multi_db)
        jepi = next(row for row in rows if row["ticker"] == "JEPI")
        schd = next(row for row in rows if row["ticker"] == "SCHD")
        self.assertEqual(jepi["market_value"], 5850)
        self.assertEqual(jepi["annual_income"], 400)
        self.assertEqual(schd["market_value"], 3000)
        self.assertEqual(schd["annual_income"], 100)
        service = TransactionService(multi_db)
        sale = service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="securities",
            confirmed=True,
        )
        after = load_holdings(multi_db)
        jepi = next(row for row in after if row["ticker"] == "JEPI")
        schd = next(row for row in after if row["ticker"] == "SCHD")
        market_total = sum(float(row["market_value"] or 0) for row in after)
        income_total = sum(float(row["annual_income"] or 0) for row in after)
        cost_total = sum(float(row["cost_basis"] or 0) for row in after)
        self.assertEqual(jepi["shares"], 75)
        self.assertEqual(jepi["market_value"], 4387.5)
        self.assertEqual(jepi["annual_income"], 300)
        self.assertEqual(schd["market_value"], 3000)
        self.assertEqual(schd["annual_income"], 100)
        self.assertEqual(market_total, 7387.5)
        self.assertEqual(cost_total, 6400)
        self.assertEqual(income_total, 400)
        self.assertEqual(float(sale["realized_gain_loss"]), 162.5)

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
        duplicate = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="retain",
            confirmed=True,
            submission_token="jepi-sale",
        )
        self.assertEqual(duplicate["transaction_id"], sale["transaction_id"])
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

    def test_reversal_is_blocked_after_manual_shares_or_cost_basis_change(self) -> None:
        sale = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
        )
        with sqlite3.connect(self.db) as connection:
            connection.execute(
                "UPDATE holdings SET shares=80, amount_invested=?",
                (sale["cost_basis_after"],),
            )
        with self.assertRaises(TransactionReversalError):
            self.service.reverse(sale["transaction_id"], confirmed=True)

    def test_reversal_uses_current_market_price_and_dividend_data(self) -> None:
        with sqlite3.connect(self.db) as connection:
            connection.execute("ALTER TABLE holdings ADD COLUMN current_price REAL")
            connection.execute("ALTER TABLE holdings ADD COLUMN market_value REAL")
            connection.execute("ALTER TABLE holdings ADD COLUMN avg_cost REAL")
            connection.execute("ALTER TABLE holdings ADD COLUMN unrealized_gain REAL")
            connection.execute("ALTER TABLE holdings ADD COLUMN annualized_income REAL")
            connection.execute("UPDATE holdings SET current_price=58.5")
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="securities",
            confirmed=True,
        )
        with sqlite3.connect(self.db) as connection:
            connection.execute("UPDATE holdings SET current_price=60")
        self.service.reverse(sale["transaction_id"], confirmed=True)
        row = load_holdings(self.db)[0]
        self.assertEqual(row["shares"], 100)
        self.assertEqual(row["cost_basis"], 5200)
        self.assertEqual(row["market_value"], 6000)
        self.assertEqual(row["unrealized_gain"], 800)
        self.assertEqual(row["annual_income"], 400)

        with sqlite3.connect(self.db) as connection:
            connection.execute("UPDATE holdings SET shares=?, amount_invested=?", (75, 3900))
        sale = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="5", sale_price="60",
            net_proceeds="300", destination="retain", confirmed=True,
        )
        with sqlite3.connect(self.db) as connection:
            connection.execute("UPDATE holdings SET amount_invested=3800")
        with self.assertRaises(TransactionReversalError):
            self.service.reverse(sale["transaction_id"], confirmed=True)

    def test_full_sale_by_quantity_rejects_conflicting_broker_basis(self) -> None:
        with self.assertRaises(TransactionValidationError):
            self.service.sell(
                1, sale_date="2026-12-15", shares_sold="100", sale_price="50",
                net_proceeds="5000", destination="retain", broker_cost_basis="4000",
                confirmed=True, full_position=False,
            )

    def test_explicit_fee_and_unclassified_adjustment_calculations(self) -> None:
        fee_preview = self.service.preview_sale(
            1, shares_sold="25", sale_price="58.50",
            net_proceeds="1460", explicit_fees="2.50",
        )
        self.assertEqual(fee_preview["realized_gain_loss"], 160)
        self.assertEqual(fee_preview["explicit_fees"], 2.5)
        self.assertEqual(fee_preview["proceeds_adjustment"], 0)

        unknown_preview = self.service.preview_sale(
            1, shares_sold="25", sale_price="58.50",
            net_proceeds="1460", explicit_fees="0",
        )
        self.assertEqual(unknown_preview["realized_gain_loss"], 160)
        self.assertEqual(unknown_preview["explicit_fees"], 0)
        self.assertEqual(unknown_preview["proceeds_adjustment"], -2.5)

    def test_zero_cost_basis_return_is_unavailable(self) -> None:
        preview = self.service.preview_sale(
            1, shares_sold="25", sale_price="50",
            net_proceeds="1250", broker_cost_basis="0",
        )
        self.assertIsNone(preview["realized_return_pct"])

    def test_duplicate_submission_across_service_instances(self) -> None:
        first = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
            submission_token="persistent-token",
        )
        second_service = TransactionService(self.db)
        duplicate = second_service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
            submission_token="persistent-token",
        )
        self.assertEqual(duplicate["transaction_id"], first["transaction_id"])

    def test_original_phase1_schema_migrates_without_submission_column_or_null_constraint(self) -> None:
        legacy_db = Path(self.temp.name) / "legacy.db"
        with sqlite3.connect(legacy_db) as connection:
            connection.execute(
                "CREATE TABLE holdings (ticker TEXT, shares REAL, amount_invested REAL, "
                "annual_div_per_share REAL DEFAULT 0)"
            )
            connection.execute(
                "INSERT INTO holdings VALUES ('ZERO', 10, 0, 2)"
            )
            connection.execute(
                """
                CREATE TABLE transactions (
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
            connection.execute(
                "INSERT INTO transactions "
                "(transaction_id,ticker,transaction_type,transaction_date,shares,"
                "price_per_share,gross_proceeds,net_proceeds,fees,cost_basis_sold,"
                "cost_basis_method,realized_gain_loss,realized_return_pct,"
                "proceeds_destination,shares_before,shares_after,cost_basis_before,"
                "cost_basis_after,notes,created_at,transaction_status)"
                " VALUES ('legacy-sale','ZERO','SELL','2026-12-15','5','20','100','100','0','0',"
                "'AVERAGE_COST_ESTIMATE','100','0','retain','10','5','0','0','',"
                "'2026-12-15 12:00:00','ACTIVE')"
            )
            connection.execute(
                "CREATE TABLE portfolio_cash "
                "(account_name TEXT PRIMARY KEY, balance TEXT NOT NULL DEFAULT '0.00', updated_at TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO portfolio_cash VALUES ('available','100.00','2026-12-15 12:00:00')"
            )

        service = TransactionService(legacy_db)
        service.migrate()
        with sqlite3.connect(legacy_db) as connection:
            return_column = next(
                row for row in connection.execute("PRAGMA table_info(transactions)")
                if row[1] == "realized_return_pct"
            )
            self.assertEqual(return_column[3], 0)
            row = connection.execute(
                "SELECT transaction_id,shares_after,realized_gain_loss,"
                "realized_return_pct,transaction_status FROM transactions "
                "WHERE transaction_id='legacy-sale'"
            ).fetchone()
            self.assertEqual(row[0], "legacy-sale")
            self.assertEqual(row[1], "5")
            self.assertEqual(float(row[2]), 100)
            self.assertIsNone(row[3])
            self.assertEqual(row[4], "ACTIVE")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 1)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM holdings WHERE holding_identity IS NOT NULL"
            ).fetchone()[0], 1)
            self.assertEqual(
                connection.execute(
                    "SELECT balance FROM portfolio_cash WHERE account_name='available'"
                ).fetchone()[0],
                "100.00",
            )

    def test_zero_cost_basis_sale_persists_after_original_schema_migration(self) -> None:
        legacy_db = Path(self.temp.name) / "zero.db"
        with sqlite3.connect(legacy_db) as connection:
            connection.execute(
                "CREATE TABLE holdings (ticker TEXT, shares REAL, amount_invested REAL, "
                "annual_div_per_share REAL DEFAULT 0)"
            )
            connection.execute("INSERT INTO holdings VALUES ('ZERO', 10, 0, 0)")
        service = TransactionService(legacy_db)
        sale = service.sell(
            1, sale_date="2026-12-15", shares_sold="5", sale_price="20",
            net_proceeds="100", destination="retain", confirmed=True,
        )
        self.assertEqual(float(sale["shares_after"]), 5)
        self.assertEqual(float(sale["cost_basis_after"]), 0)
        self.assertEqual(float(sale["realized_gain_loss"]), 100)
        self.assertIsNone(sale["realized_return_pct"])

    def test_shared_valuation_and_cash_only_portfolio(self) -> None:
        from portfolio_valuation import portfolio_valuation
        retained = portfolio_valuation(4387.50, 3900, 500, 1462.50)
        self.assertEqual(retained["total_portfolio_market_value"], 5850)
        self.assertEqual(retained["unrealized_securities_gain"], 487.5)
        self.assertEqual(retained["portfolio_income_yield_pct"], 500 / 5850 * 100)

        cash_only = portfolio_valuation(0, 0, 0, 5850)
        self.assertEqual(cash_only["total_portfolio_market_value"], 5850)
        self.assertEqual(cash_only["unrealized_securities_gain"], 0)

    def test_holdings_and_sale_submission_state_are_independent(self) -> None:
        holdings = HoldingsSubmissionState()
        first = holdings.begin_save()
        second = holdings.begin_save()
        self.assertNotEqual(first, second)

        sale = SaleSubmissionState.new()
        details = {
            "ticker": "JEPI", "shares_sold": "25", "sale_price": "58.50",
            "net_proceeds": "1462.50",
        }
        first_sale_token = sale.ensure(details)
        retry_token = sale.ensure(details)
        self.assertEqual(first_sale_token, retry_token)

        changed = dict(details, shares_sold="25", sale_price="59.00")
        changed_token = sale.ensure(changed)
        self.assertNotEqual(retry_token, changed_token)

    def test_securities_only_sale_does_not_change_available_cash(self) -> None:
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="25",
            sale_price="58.50",
            net_proceeds="1462.50",
            destination="securities",
            confirmed=True,
        )
        self.assertEqual(self.service.available_cash(), 0)
        self.assertEqual(float(sale["shares_after"]), 75)
        self.assertEqual(float(sale["cost_basis_after"]), 3900)
        self.assertEqual(float(sale["realized_gain_loss"]), 162.5)

    def test_live_snapshot_accepts_zero_securities_value(self) -> None:
        import pandas as pd
        import tempfile
        from shared_data_preparation import persist_live_snapshot_if_ready
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            history_db = Path(temp_dir) / "history.db"
            result = persist_live_snapshot_if_ready(
                pd.DataFrame(),
                history_db,
                total_value=0.0,
            )
            self.assertEqual(result, "Updated")
            import sqlite3
            with sqlite3.connect(history_db) as connection:
                row = connection.execute(
                    "SELECT portfolio_value FROM live_portfolio_snapshots "
                    "ORDER BY snapshot_date DESC LIMIT 1"
                ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(float(row[0]), 0.0)

    def test_full_securities_sale_excludes_holding_and_zeroes_basis(self) -> None:
        sale = self.service.sell(
            1,
            sale_date="2026-12-15",
            shares_sold="100",
            sale_price="58.50",
            net_proceeds="5850",
            destination="securities",
            confirmed=True,
        )
        self.assertEqual(float(sale["shares_after"]), 0)
        self.assertEqual(float(sale["cost_basis_after"]), 0)
        with sqlite3.connect(self.db) as connection:
            row = connection.execute("SELECT shares, amount_invested FROM holdings").fetchone()
        self.assertEqual(row[0], 0)
        self.assertEqual(float(row[1]), 0)

    def test_separate_identical_sale_and_jepe_duplicate_financial_validation(self) -> None:
        sale_token = "jepe-logical-token"
        first = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
            submission_token=sale_token,
        )
        # Simulate a successful commit followed by refresh failure: retrying the
        # same logical confirmation must replay the original sale record.
        retried = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
            submission_token=sale_token,
        )
        self.assertEqual(retried["transaction_id"], first["transaction_id"])
        with sqlite3.connect(self.db) as connection:
            active = connection.execute(
                "SELECT COUNT(*) FROM transactions "
                "WHERE transaction_type='SELL' AND transaction_status='ACTIVE'"
            ).fetchone()[0]
        self.assertEqual(active, 1)

        second = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
            submission_token="jepe-second-token",
        )
        self.assertNotEqual(second["transaction_id"], first["transaction_id"])
        with sqlite3.connect(self.db) as connection:
            holding = connection.execute(
                "SELECT shares, amount_invested FROM holdings"
            ).fetchone()
            active = connection.execute(
                "SELECT COUNT(*) FROM transactions "
                "WHERE transaction_type='SELL' AND transaction_status='ACTIVE'"
            ).fetchone()[0]
        self.assertEqual(holding[0], 50)
        self.assertEqual(float(holding[1]), 2600)
        self.assertEqual(active, 2)
        self.assertEqual(self.service.available_cash(), 2925)

    def test_completed_submission_rejects_material_change(self) -> None:
        sale = self.service.sell(
            1, sale_date="2026-12-15", shares_sold="25", sale_price="58.50",
            net_proceeds="1462.50", destination="retain", confirmed=True,
            submission_token="bound-token",
        )
        with self.assertRaises(TransactionValidationError):
            self.service.sell(
                1, sale_date="2026-12-15", shares_sold="10", sale_price="58.50",
                net_proceeds="585.00", destination="retain", confirmed=True,
                submission_token="bound-token",
            )

    def test_simplified_nicegui_sale_contract(self) -> None:
        source = (Path(__file__).parents[1] / "nicegui_app" / "main.py").read_text(encoding="utf-8")
        shared_dialog = source.split("def open_shared_sale_dialog", 1)[1].split("async def render_hd_espp_history", 1)[0]
        self.assertIn('"Shares sold"', shared_dialog)
        self.assertIn('"Sale price per share"', shared_dialog)
        self.assertIn('"Cash proceeds received"', shared_dialog)
        self.assertNotIn('ui.input("Sale date', shared_dialog)
        self.assertNotIn("Explicit brokerage fees", shared_dialog)
        self.assertNotIn("Broker-reported cost basis", shared_dialog)
        self.assertNotIn("Sell entire position", shared_dialog)
        self.assertNotIn("Proceeds destination", shared_dialog)
        self.assertIn('ui.button("Record Sale"', source)
        self.assertIn("open_shared_sale_dialog(stable_holding_identity(row))", source)
        self.assertIn("open_shared_sale_dialog()", source)

    def test_shared_sale_options_use_readable_sorted_labels_and_stable_identity(self) -> None:
        rows = [
            {"_holding_id": 2, "holding_identity": "schd-id", "ticker": "SCHD", "shares": 10, "company_name": "Schwab US Dividend Equity ETF"},
            {"_holding_id": 1, "holding_identity": "jepi-id", "ticker": "JEPI", "shares": 100, "company_name": "JPMorgan Equity Premium Income ETF"},
            {"_holding_id": 3, "holding_identity": "hd-id", "ticker": "HD", "shares": 20},
            {"_holding_id": 4, "holding_identity": "closed-id", "ticker": "O", "shares": 0},
        ]
        options = eligible_sale_options(rows)
        self.assertEqual(list(options), ["jepi-id", "schd-id"])
        self.assertEqual(options["jepi-id"], "JEPI - JPMorgan Equity Premium Income ETF")
        self.assertEqual(options["schd-id"], "SCHD - Schwab US Dividend Equity ETF")
        self.assertNotIn("2", options)
        self.assertEqual(stable_holding_identity(rows[0]), "schd-id")

    def test_shared_dialog_transactions_start_unselected_and_holdings_preselect_identity(self) -> None:
        source = (Path(__file__).parents[1] / "nicegui_app" / "main.py").read_text(encoding="utf-8")
        shared_dialog = source.split("def open_shared_sale_dialog", 1)[1].split("def open_sell_dialog", 1)[0]
        self.assertIn("selected_identity = initial_identity if initial_identity in options else None", shared_dialog)
        self.assertIn("open_shared_sale_dialog()", source)
        self.assertIn("open_shared_sale_dialog(stable_holding_identity(row))", source)
        self.assertIn("ui.notify", shared_dialog)
        self.assertEqual(source.count("reset_button.on_click(reset_proceeds)"), 1)

    def test_save_and_sale_callbacks_have_no_cross_scope_name_dependency(self) -> None:
        source_path = Path(__file__).parents[1] / "nicegui_app" / "main.py"
        source = source_path.read_text(encoding="utf-8")
        tree = ast.parse(source)

        save_grid_found = False
        sale_commit_found = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name in {"save_grid", "commit_sale"}:
                loaded_names = {
                    child.id
                    for child in ast.walk(node)
                    if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
                }
                if node.name == "save_grid":
                    save_grid_found = True
                    self.assertNotIn("logical_submission_token", loaded_names)
                    self.assertIn("holdings_submission", loaded_names)
                if node.name == "commit_sale":
                    sale_commit_found = True
                    self.assertIn("sale_state", loaded_names)
        self.assertTrue(save_grid_found)
        self.assertTrue(sale_commit_found)
        shared_source = source.split("def open_shared_sale_dialog", 1)[1].split("def open_sell_dialog", 1)[0]
        self.assertIn("submission_token=token", shared_source)
        self.assertNotIn("submission_token=uuid.uuid4().hex", shared_source)
        self.assertIn("sale_refresh_failed", source)
        self.assertIn("portfolio refresh failed", source.lower())


if __name__ == "__main__":
    unittest.main()
