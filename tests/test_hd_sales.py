"""HD sale workflow (v2.3.1): custody, fees, basis, duplicates, reversal, atomicity."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from unittest import mock

import pandas as pd

from hd_espp_history import HDESPPHistoryService
from hd_espp_integration import load_hd_historical_integration_context
from hd_sales import HDSaleError, HDSaleService, apply_recorded_sales, load_recorded_hd_sales, summarize_recorded_sales
from portfolio_transactions import TransactionReversalError, TransactionService
from portfolio_valuation import load_available_cash, transaction_totals

EQUATE_FEES = {"commission": "20.00", "exchange_commission": "0.07", "payment_fee": "10.00"}


def make_environment(root: Path, *, holdings_shares="22.318744", merrill="12", equate="10.318744",
                     equate_date="2025-12-31", merrill_date="2026-03-31", cost="7108.74"):
    portfolio, history, evidence = root / "portfolio.db", root / "history.sqlite", root / "evidence.json"
    HDESPPHistoryService(root / "pdfs", history).state()
    evidence.write_text(json.dumps({
        "transactions": [], "transfer_links": [], "transfer_lots": [], "failed_transfers": [],
        "realized_reconstruction": {},
        "position_checkpoints": [
            {"checkpoint_date": equate_date, "custodian": "Computershare", "shares": "decimal:" + equate,
             "source_document": "fixture", "source_type": "fixture", "confidence": "HIGH"},
            {"checkpoint_date": merrill_date, "custodian": "Merrill", "shares": "decimal:" + merrill,
             "source_document": "fixture", "source_type": "fixture", "confidence": "HIGH"},
        ]}), encoding="utf-8")
    with closing(sqlite3.connect(portfolio)) as connection:
        connection.execute(
            "CREATE TABLE holdings (ticker TEXT, shares TEXT, amount_invested TEXT, holding_identity TEXT, "
            "annual_div_per_share REAL, current_price REAL, espp_acquired_shares TEXT, avg_cost TEXT, market_value TEXT, unrealized_gain TEXT, "
            "unrealized_gain_pct TEXT, annualized_income TEXT, dividend_yield_pct TEXT, yield_on_cost_pct TEXT)")
        connection.execute("INSERT INTO holdings(ticker,shares,amount_invested,holding_identity,annual_div_per_share,current_price) "
                           "VALUES('HD',?,?,'hd-id',9.0,340)", (holdings_shares, cost))
        connection.execute("INSERT INTO holdings(ticker,shares,amount_invested,holding_identity,annual_div_per_share,current_price) "
                           "VALUES('VTI','5','1000','vti-id',3.0,250)")
        connection.commit()
    return HDSaleService(portfolio, history, evidence), portfolio, history, evidence


def hd_row(portfolio):
    with closing(sqlite3.connect(portfolio)) as connection:
        connection.row_factory = sqlite3.Row
        return dict(connection.execute("SELECT * FROM holdings WHERE ticker='HD'").fetchone())


class HDSaleServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.directory.name)
        self.service, self.portfolio, self.history, self.evidence = make_environment(self.root)
        self.addCleanup(self.directory.cleanup)

    def equate_sale(self, **overrides):
        values = dict(account="Equate", trade_date="2026-06-15", settlement_date="2026-06-16", shares="10.318744",
                      price="347.46", net_proceeds="3584.41", fees={"commission": "1.00"}, confirmed=True)
        values.update(overrides)
        return self.service.record_sale(**values)

    def test_preview_matches_acceptance_arithmetic(self):
        preview = self.service.preview(account="Merrill", trade_date="2026-06-16", shares="12", price="327.67",
                                       net_proceeds="3931.96", fees={"other_fees": "0.08"})
        self.assertEqual(preview["gross_proceeds"], Decimal("3932.04"))
        self.assertEqual(preview["total_fees"], Decimal("0.08"))
        self.assertEqual(preview["remaining_account_shares"], Decimal("0"))
        self.assertEqual(preview["remaining_combined_shares"], Decimal("10.318744"))
        self.assertEqual(preview["blocking"], [])
        equate = self.service.preview(account="Equate", trade_date="2026-06-15", shares="10.39583", price="347.46",
                                      net_proceeds="3582.07", fees=EQUATE_FEES)
        self.assertEqual(equate["gross_proceeds"], Decimal("3612.14"))
        self.assertEqual(equate["total_fees"], Decimal("30.07"))
        self.assertTrue(any("short by 0.077086" in message for message in equate["blocking"]))

    def test_account_specific_reduction_and_single_combined_reduction(self):
        self.equate_sale(shares="4.5", net_proceeds="1560.00", price="347.46", fees={})
        custody = self.custody()
        self.assertEqual(custody["equate_shares"], Decimal("5.818744"))
        self.assertEqual(custody["merrill_shares"], Decimal("12"))
        self.assertEqual(custody["combined_beneficial_shares"], Decimal("17.818744"))
        self.assertEqual(hd_row(self.portfolio)["shares"], "17.818744")
        self.service.record_sale(account="Merrill", trade_date="2026-06-16", shares="12", price="327.67",
                                 net_proceeds="3931.96", fees={"other_fees": "0.08"}, confirmed=True)
        custody = self.custody()
        self.assertEqual((custody["merrill_shares"], custody["equate_shares"]), (Decimal("0"), Decimal("5.818744")))
        self.assertEqual(hd_row(self.portfolio)["shares"], "5.818744")
        self.assertTrue(custody["reconciliation_complete"])

    def custody(self):
        from hd_sales import hd_custody
        from hd_espp_evidence import merge_hd_evidence
        state = merge_hd_evidence(HDESPPHistoryService(db_path=self.history).state(), self.evidence)
        return hd_custody(apply_recorded_sales(state, load_recorded_hd_sales(self.portfolio)))

    def test_overselling_either_account_is_refused_without_writes(self):
        before = hd_row(self.portfolio)
        with self.assertRaisesRegex(HDSaleError, "only 12 shares are available"):
            self.service.record_sale(account="Merrill", trade_date="2026-06-16", shares="12.000001", price="300",
                                     net_proceeds="3600.00", confirmed=True)
        with self.assertRaisesRegex(HDSaleError, "short by 0.000001"):
            self.equate_sale(shares="10.318745")
        self.assertEqual(hd_row(self.portfolio), before)
        self.assertEqual(self.service.ledger.list_transactions(), [])

    def test_fractional_precision_partial_and_multiple_sales(self):
        self.equate_sale(shares="0.000001", price="347.46", net_proceeds="0.00", fees={})
        self.equate_sale(shares="1.123456", price="347.46", net_proceeds="390.35", fees={})
        self.assertEqual(self.custody()["equate_shares"], Decimal("10.318744") - Decimal("0.000001") - Decimal("1.123456"))
        self.assertEqual(hd_row(self.portfolio)["shares"], "21.195287")

    def test_proceeds_never_become_cash_and_basis_stays_unresolved(self):
        cash_before = load_available_cash(self.portfolio)
        sale = self.equate_sale(shares="2", net_proceeds="694.92", fees={})
        self.assertEqual(load_available_cash(self.portfolio), cash_before)
        self.assertEqual(sale["proceeds_destination"], "recorded")
        self.assertEqual(sale["cost_basis_method"], "UNRESOLVED")
        self.assertEqual(hd_row(self.portfolio)["amount_invested"], "7108.74")
        self.assertEqual(hd_row(self.portfolio)["cost_basis_status"], "UNRESOLVED")
        totals = transaction_totals(self.portfolio)
        self.assertEqual(totals["lifetime_realized"], 0.0)
        self.assertEqual(totals["unresolved_basis_sale_count"], 1)
        self.assertAlmostEqual(totals["recorded_sale_net_proceeds"], 694.92)
        summary = summarize_recorded_sales(load_recorded_hd_sales(self.portfolio))
        self.assertEqual(summary["basis_verification_status"], "UNVERIFIED_SOLD_LOT_BASIS_PENDING")
        self.assertIsNone(summary["broker_reported_realized_gain"])

    def test_fee_breakdown_validation_and_persistence(self):
        with self.assertRaisesRegex(HDSaleError, "Itemized fees exceed"):
            self.equate_sale(shares="2", net_proceeds="694.92", fees={"commission": "5"})
        with self.assertRaisesRegex(HDSaleError, "cannot exceed gross"):
            self.equate_sale(shares="2", net_proceeds="700.00", fees={})
        sale = self.equate_sale(shares="2", net_proceeds="690.92", fees={"commission": "3.00", "payment_fee": "1.00"})
        detail = load_recorded_hd_sales(self.portfolio)[0]
        self.assertEqual((detail["commission"], detail["payment_fee"], detail["unclassified_fees"], detail["total_fees"]),
                         ("3.00", "1.00", "0.00", "4.00"))
        self.assertEqual(sale["explicit_fees"], "4.00")

    def test_duplicate_submission_token_and_identical_sale_protection(self):
        first = self.equate_sale(shares="2", net_proceeds="694.92", fees={}, submission_token="tok-1")
        again = self.equate_sale(shares="2", net_proceeds="694.92", fees={}, submission_token="tok-1")
        self.assertEqual(first["transaction_id"], again["transaction_id"])
        self.assertEqual(len(self.service.ledger.list_transactions()), 1)
        with self.assertRaisesRegex(HDSaleError, "already bound to different"):
            self.equate_sale(shares="3", net_proceeds="1042.38", fees={}, submission_token="tok-1")
        with self.assertRaisesRegex(HDSaleError, "possible duplicate"):
            self.equate_sale(shares="2", net_proceeds="694.92", fees={}, submission_token="tok-2")
        self.equate_sale(shares="2", net_proceeds="694.92", fees={}, submission_token="tok-3",
                         acknowledge_possible_duplicate=True)
        self.assertEqual(self.custody()["equate_shares"], Decimal("6.318744"))

    def test_balance_already_reflecting_sale_is_not_deducted_twice(self):
        service, portfolio, *_ = make_environment(Path(tempfile.mkdtemp()), merrill_date="2026-06-30")
        with self.assertRaisesRegex(HDSaleError, "deduct the shares twice"):
            service.record_sale(account="Merrill", trade_date="2026-06-30", shares="1", price="300",
                                net_proceeds="300.00", confirmed=True)
        self.assertEqual(hd_row(portfolio)["shares"], "22.318744")

    def test_failed_transaction_leaves_no_partial_writes(self):
        before = hd_row(self.portfolio)
        with mock.patch.object(self.service.ledger, "_update_derived_holding_columns", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.equate_sale(shares="2", net_proceeds="694.92", fees={}, submission_token="fail")
        self.assertEqual(hd_row(self.portfolio), before)
        self.assertEqual(self.service.ledger.list_transactions(), [])
        self.assertEqual(load_recorded_hd_sales(self.portfolio, active_only=False), [])
        with closing(sqlite3.connect(self.portfolio)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM transaction_submission_tokens").fetchone()[0], 0)

    def test_reversal_restores_state_and_preserves_audit(self):
        before = hd_row(self.portfolio)
        sale = self.equate_sale(shares="2", net_proceeds="694.92", fees={})
        with self.assertRaises(TransactionReversalError):
            self.service.reverse_sale(sale["transaction_id"], confirmed=False)
        reversed_row = self.service.reverse_sale(sale["transaction_id"], confirmed=True)
        self.assertEqual(reversed_row["transaction_status"], "REVERSED")
        self.assertTrue(reversed_row["reversal_transaction_id"] and reversed_row["reversed_at"])
        after = hd_row(self.portfolio)
        self.assertEqual((after["shares"], after["amount_invested"]), (before["shares"], before["amount_invested"]))
        self.assertEqual(self.custody()["equate_shares"], Decimal("10.318744"))
        self.assertEqual(len(self.service.list_sales()), 1)  # audit row preserved
        with self.assertRaises(TransactionReversalError):
            self.service.reverse_sale(sale["transaction_id"], confirmed=True)
        self.assertEqual(transaction_totals(self.portfolio)["recorded_sale_net_proceeds"], 0.0)

    def test_reversal_blocked_after_later_sale_or_manual_change(self):
        first = self.equate_sale(shares="2", net_proceeds="694.92", fees={})
        self.service.record_sale(account="Merrill", trade_date="2026-06-16", shares="1", price="327.67",
                                 net_proceeds="327.67", confirmed=True)
        with self.assertRaisesRegex(TransactionReversalError, "followed by another"):
            self.service.reverse_sale(first["transaction_id"], confirmed=True)

    def test_basis_reconciliation_once_keeps_gain_sources_distinct(self):
        sale = self.equate_sale(shares="2", net_proceeds="694.92", fees={})
        with self.assertRaisesRegex(HDSaleError, "Cite"):
            self.service.reconcile_basis(sale["transaction_id"], cost_basis_sold="500", method="BROKER_REPORTED", confirmed=True)
        updated = self.service.reconcile_basis(sale["transaction_id"], cost_basis_sold="500.00", method="RECONSTRUCTED",
                                               source_note="Equate lot detail", confirmed=True)
        self.assertEqual(updated["realized_gain_loss"], "194.92")
        # The remaining cost is never re-derived by a sold-lot reconciliation, so nothing is deducted twice.
        self.assertEqual(hd_row(self.portfolio)["amount_invested"], "7108.74")
        self.assertEqual(hd_row(self.portfolio)["cost_basis_status"], "UNRESOLVED")
        summary = summarize_recorded_sales(load_recorded_hd_sales(self.portfolio))
        self.assertEqual(summary["reconstructed_realized_gain"], Decimal("194.92"))
        self.assertIsNone(summary["broker_reported_realized_gain"])
        with self.assertRaisesRegex(HDSaleError, "already reconciled"):
            self.service.reconcile_basis(sale["transaction_id"], cost_basis_sold="1", method="BROKER_REPORTED",
                                         source_note="doc", confirmed=True)
        self.service.set_remaining_cost("6600.00", source_note="owner", confirmed=True)
        self.assertEqual(hd_row(self.portfolio)["cost_basis_status"], "OWNER_PROVIDED")
        with self.assertRaises(TransactionReversalError):  # holding changed after the sale
            self.service.reverse_sale(sale["transaction_id"], confirmed=True)

    def test_merrill_custody_scope_leaves_holdings_unchanged_for_equate_sale(self):
        service, portfolio, *_ = make_environment(Path(tempfile.mkdtemp()), holdings_shares="12")
        service.record_sale(account="Equate", trade_date="2026-06-15", shares="3", price="300", net_proceeds="900.00", confirmed=True)
        self.assertEqual(hd_row(portfolio)["shares"], "12")
        service.record_sale(account="Merrill", trade_date="2026-06-16", shares="2", price="300", net_proceeds="600.00", confirmed=True)
        self.assertEqual(hd_row(portfolio)["shares"], "10")

    def test_unreconciled_holdings_quantity_blocks(self):
        service, *_ = make_environment(Path(tempfile.mkdtemp()), holdings_shares="15")
        with self.assertRaisesRegex(HDSaleError, "matches neither"):
            service.record_sale(account="Merrill", trade_date="2026-06-16", shares="1", price="300",
                                net_proceeds="300.00", confirmed=True)

    def test_statement_import_match_is_reconciled_ambiguity_is_not_merged(self):
        sale = self.equate_sale(account="Merrill", shares="3", net_proceeds="981.00", price="327.67", fees={"other_fees": "0.01"})
        recorded = load_recorded_hd_sales(self.portfolio)
        row = lambda day: {"transaction_type": "SALE", "source_account_type": "Brokerage", "source": "Merrill",  # noqa: E731
                           "shares": "3", "transaction_date": day, "transaction_fingerprint": "s" + day}
        state = {"transactions": [row("2026-06-15")], "position_checkpoints": []}
        merged = apply_recorded_sales(state, recorded)
        self.assertEqual(merged["recorded_sale_matches"][sale["transaction_id"]]["status"], "MATCHED")
        self.assertEqual(merged["transactions"][0]["recorded_sale_match"], sale["transaction_id"])
        ambiguous = apply_recorded_sales({"transactions": [row("2026-06-15"), row("2026-06-17")], "position_checkpoints": []}, recorded)
        self.assertEqual(ambiguous["recorded_sale_matches"][sale["transaction_id"]]["status"], "AMBIGUOUS")
        self.assertEqual({r["transaction_type"] for r in ambiguous["transactions"][:2]}, {"SALE_REVIEW"})
        # A later import already containing the sale must be blocked from being entered again.
        with self.assertRaisesRegex(HDSaleError, "already contains a matching sale"):
            self._with_history_sale()

    def _with_history_sale(self):
        service = self.service
        original = service._history_state

        def patched():
            state = original()
            state["transactions"] = list(state["transactions"]) + [{
                "transaction_type": "SALE", "source_account_type": "Brokerage", "source": "Merrill",
                "shares": "1", "transaction_date": "2026-07-01", "transaction_fingerprint": "x"}]
            return state
        with mock.patch.object(service, "_history_state", patched):
            service.record_sale(account="Merrill", trade_date="2026-07-01", shares="1", price="300",
                                net_proceeds="300.00", confirmed=True)

    def test_integration_context_reflects_recorded_sales(self):
        self.equate_sale(shares="2", net_proceeds="694.92", fees={})
        with mock.patch("hd_espp_integration.merge_hd_evidence",
                        lambda state: __import__("hd_espp_evidence").merge_hd_evidence(state, self.evidence)):
            context = load_hd_historical_integration_context(
                pd.DataFrame([{"ticker": "HD", "shares": 20.318744, "current_price": 340.0, "market_value": 6908.37}]),
                self.history, self.portfolio)
        custody = context["reconciliation"]["current_custody"]
        self.assertEqual(custody["combined_beneficial_shares"], Decimal("20.318744"))
        self.assertEqual(context["recorded_sales"]["sale_count"], 1)
        self.assertEqual(context["recorded_sales"]["shares_sold"], Decimal("2"))

    def test_generic_sale_path_still_rejects_hd(self):
        ledger = TransactionService(self.portfolio)
        with closing(sqlite3.connect(self.portfolio)) as connection:
            rowid = connection.execute("SELECT rowid FROM holdings WHERE ticker='HD'").fetchone()[0]
        with self.assertRaisesRegex(Exception, "specialized HD sale workflow"):
            ledger.preview_sale(rowid, shares_sold="1", sale_price="300", net_proceeds="300")

    def test_full_liquidation_zeroes_holding(self):
        self.service.record_sale(account="Merrill", trade_date="2026-06-16", shares="12", price="300", net_proceeds="3600.00", confirmed=True)
        self.service.record_sale(account="Equate", trade_date="2026-06-17", shares="10.318744", price="300", net_proceeds="3095.62", confirmed=True)
        row = hd_row(self.portfolio)
        self.assertEqual((row["shares"], row["amount_invested"]), ("0", "0"))
        self.assertTrue(self.custody()["reconciliation_complete"])


class HDSaleWiringTests(unittest.TestCase):
    MAIN = (Path(__file__).resolve().parents[1] / "nicegui_app" / "main.py").read_text(encoding="utf-8")

    def test_generic_rejection_replaced_by_specialized_dialog(self):
        self.assertNotIn("generic Sell is not available", self.MAIN)
        self.assertIn("def open_hd_sale_dialog", self.MAIN)
        self.assertIn("open_hd_sale_dialog()", self.MAIN)
        self.assertIn("hd_sale_service.record_sale", self.MAIN)
        self.assertIn("hd_sale_service.reconcile_basis", self.MAIN)

    def test_version_is_under_development(self):
        from application_metadata import APPLICATION_RELEASE_STATUS, APPLICATION_VERSION
        self.assertEqual(APPLICATION_VERSION, "2.3.1")
        self.assertEqual(APPLICATION_RELEASE_STATUS, "under development")

    def test_refresh_passes_portfolio_path_for_recorded_sales(self):
        source = (Path(__file__).resolve().parents[1] / "nicegui_app" / "services" / "refresh.py").read_text(encoding="utf-8")
        self.assertIn("self.history_path,self.portfolio_path", source)


if __name__ == "__main__":
    unittest.main()
