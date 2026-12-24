"""HD transaction types, optional basis, audited residual liquidation and basis withholding (v2.3.1)."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pandas as pd

from hd_basis import compare_basis, reconstruct_basis
from hd_sales import (
    HDSaleError, apply_recorded_activity, hd_custody, load_recorded_hd_events, load_recorded_hd_sales,
    summarize_recorded_sales,
)
from nicegui_app.services.calculations import metrics_frame, portfolio_totals
from nicegui_app.services.portfolio_data import load_holdings, portfolio_summary
from portfolio_holdings_write import normalize_holding_input
from portfolio_transactions import TransactionReversalError
from tests.test_hd_sales import hd_row, make_environment


def num(row, key):
    return None if row[key] is None else Decimal(str(row[key]))


def custody(service, portfolio, history, evidence):
    from hd_espp_evidence import merge_hd_evidence
    from hd_espp_history import HDESPPHistoryService
    state = merge_hd_evidence(HDESPPHistoryService(db_path=history).state(), evidence)
    return hd_custody(apply_recorded_activity(state, load_recorded_hd_sales(portfolio), load_recorded_hd_events(portfolio)))


class Base(unittest.TestCase):
    holdings = "22.25"
    equate = "10.25"

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.directory.cleanup)
        self.service, self.portfolio, self.history, self.evidence = make_environment(
            Path(self.directory.name), holdings_shares=self.holdings, equate=self.equate)

    def custody(self):
        return custody(self.service, self.portfolio, self.history, self.evidence)

    def drip(self, **overrides):
        values = dict(event_type="DIVIDEND_REINVESTMENT", account="Equate", event_date="2026-09-17", shares="0.05",
                      gross_amount="15.00", fees="0.60", amount="14.40", unit_price="288.00", confirmed=True)
        values.update(overrides)
        return self.service.record_event(**values)


class EventTests(Base):
    def test_dividend_reinvestment_updates_custody_holdings_and_history_once(self):
        event = self.drip()
        c = self.custody()
        self.assertEqual((c["equate_shares"], c["merrill_shares"]), (Decimal("10.3"), Decimal("12")))
        row = hd_row(self.portfolio)
        self.assertEqual((num(row, "shares"), num(row, "amount_invested"), num(row, "espp_acquired_shares")), (Decimal("22.3"), Decimal("7114.40"), Decimal("0.05")))
        self.assertEqual(event["status"], "ACTIVE")
        with self.assertRaisesRegex(HDSaleError, "possible duplicate"):
            self.drip(submission_token="again")
        service_again = self.service.record_event(event_type="CASH_DIVIDEND", account="Merrill", event_date="2026-09-30",
                                                  amount="20.00", confirmed=True, submission_token="t1")
        repeat = self.service.record_event(event_type="CASH_DIVIDEND", account="Merrill", event_date="2026-09-30",
                                           amount="20.00", confirmed=True, submission_token="t1")
        self.assertEqual(service_again["event_id"], repeat["event_id"])
        self.assertEqual(len([e for e in load_recorded_hd_events(self.portfolio) if e["event_type"] == "CASH_DIVIDEND"]), 1)

    def test_event_reversal_restores_everything_and_blocks_after_later_activity(self):
        event = self.drip()
        self.service.reverse_event(event["event_id"], confirmed=True)
        row = hd_row(self.portfolio)
        self.assertEqual((num(row, "shares"), num(row, "amount_invested")), (Decimal("22.25"), Decimal("7100.00")))
        self.assertEqual(self.custody()["equate_shares"], Decimal("10.25"))
        again = self.drip()
        self.service.record_sale(account="Merrill", trade_date="2026-12-16", shares="1", price="300", net_proceeds="300.00", confirmed=True)
        with self.assertRaisesRegex(TransactionReversalError, "followed by another"):
            self.service.reverse_event(again["event_id"], confirmed=True)

    def test_dividend_arithmetic_and_checkpoint_guards(self):
        with self.assertRaisesRegex(HDSaleError, "must equal the reinvested amount"):
            self.drip(amount="23.00")
        with self.assertRaisesRegex(HDSaleError, "count it twice"):
            self.drip(event_date="2025-12-31")

    def test_espp_purchase_cash_dividend_transfer_and_reconciliation(self):
        self.service.record_event(event_type="ESPP_PURCHASE", account="Equate", event_date="2026-07-01", shares="4",
                                  unit_price="300", amount="1200.00", market_price="350", confirmed=True)
        self.assertEqual(num(hd_row(self.portfolio), "amount_invested"), Decimal("8300.00"))
        before = hd_row(self.portfolio)["shares"]
        self.service.record_event(event_type="CASH_DIVIDEND", account="Merrill", event_date="2026-09-30", amount="27.96", confirmed=True)
        self.assertEqual(hd_row(self.portfolio)["shares"], before)  # cash only: ownership unchanged
        c = self.custody()
        self.assertEqual(c["merrill_shares"], Decimal("12"))
        self.service.record_event(event_type="TRANSFER", account="Equate", counter_account="Merrill", event_date="2026-10-01", shares="2", confirmed=True)
        c = self.custody()
        self.assertEqual((c["merrill_shares"], c["equate_shares"]), (Decimal("14"), Decimal("12.25")))
        self.assertEqual(hd_row(self.portfolio)["shares"], before)  # a transfer never changes combined ownership
        with self.assertRaisesRegex(HDSaleError, "only 12.25"):
            self.service.record_event(event_type="TRANSFER", account="Equate", counter_account="Merrill", event_date="2026-10-02", shares="13", confirmed=True)
        self.service.record_event(event_type="BALANCE_RECONCILIATION", account="Equate", event_date="2026-11-01", shares="12.4", confirmed=True)
        c = self.custody()
        self.assertEqual(c["equate_shares"], Decimal("12.4"))
        self.assertEqual(num(hd_row(self.portfolio), "shares"), Decimal("26.4"))

    def test_statement_matching_acquisition_is_reconciled_and_ambiguity_is_not_merged(self):
        event = self.drip()
        recorded = load_recorded_hd_events(self.portfolio)
        row = lambda day: {"transaction_type": "DIVIDEND_REINVESTMENT", "source_account_type": "ESPP", "source": "EquatePlus/Computershare",  # noqa: E731
                           "shares": "0.05", "transaction_date": day, "transaction_fingerprint": "d" + day}
        merged = apply_recorded_activity({"transactions": [row("2026-09-17")], "position_checkpoints": []}, (), recorded)
        self.assertEqual(merged["recorded_sale_matches"][event["event_id"]]["status"], "MATCHED")
        ambiguous = apply_recorded_activity({"transactions": [row("2026-09-17"), row("2026-09-18")], "position_checkpoints": []}, (), recorded)
        self.assertEqual(ambiguous["recorded_sale_matches"][event["event_id"]]["status"], "AMBIGUOUS")


    def test_record_date_is_kept_and_matches_a_statement_dated_on_the_record_date(self):
        event = self.drip(record_date="2026-09-02")
        self.assertEqual((event["event_date"], event["record_date"]), ("2026-09-17", "2026-09-02"))
        with self.assertRaisesRegex(HDSaleError, "record date cannot be after"):
            self.drip(event_date="2026-09-17", record_date="2026-09-20", submission_token="late-record")
        recorded = load_recorded_hd_events(self.portfolio)
        statement = {"transaction_type": "DIVIDEND_REINVESTMENT", "source_account_type": "ESPP", "source": "EquatePlus/Computershare",
                     "shares": "0.05", "transaction_date": "2026-09-02", "transaction_fingerprint": "rec"}
        merged = apply_recorded_activity({"transactions": [statement], "position_checkpoints": []}, (), recorded)
        self.assertEqual(merged["recorded_sale_matches"][event["event_id"]]["status"], "MATCHED")

    def test_recorded_acquisitions_feed_lifetime_economics_without_double_counting(self):
        from hd_espp_integration import augment_documented_economics
        espp = self.service.record_event(event_type="ESPP_PURCHASE", account="Equate", event_date="2026-07-01", shares="4",
                                         unit_price="300", amount="1200.00", market_price="350", confirmed=True)
        drip = self.drip()
        events = load_recorded_hd_events(self.portfolio)
        base = lambda: {"available": True, "documented_economics": {"espp_employee_contributions": Decimal("1000"), "espp_purchase_count": 2,  # noqa: E731
                        "espp_shares": Decimal("4"), "weighted_average_espp_purchase_price": Decimal("250"), "espp_purchase_discount_benefit": Decimal("100"),
                        "drip_event_count": 1, "drip_shares": Decimal("0.1"), "drip_net_reinvested": Decimal("30"), "drip_gross_dividends": Decimal("31"), "drip_fees": Decimal("1")}}
        pending = {espp["event_id"]: {"status": "PENDING_STATEMENT"}, drip["event_id"]: {"status": "PENDING_STATEMENT"}}
        out = augment_documented_economics(base(), events, pending)["documented_economics"]
        self.assertEqual((out["espp_employee_contributions"], out["espp_purchase_count"], out["espp_shares"]), (Decimal("2200.00"), 3, Decimal("8")))
        self.assertEqual(out["espp_purchase_discount_benefit"], Decimal("300"))  # 4 x (350 - 300)
        self.assertEqual(out["weighted_average_espp_purchase_price"], Decimal("275"))
        self.assertEqual((out["drip_event_count"], out["drip_shares"], out["drip_fees"]), (2, Decimal("0.15"), Decimal("1.60")))  # DRIP stays separate from ESPP
        matched = {k: {"status": "MATCHED"} for k in pending}
        untouched = augment_documented_economics(base(), events, matched)["documented_economics"]
        self.assertEqual((untouched["espp_employee_contributions"], untouched["drip_event_count"]), (Decimal("1000"), 1))


class SaleOptionTests(Base):
    equate = "8.15"
    holdings = "20.15"

    def equate_sale(self, **overrides):
        values = dict(account="Equate", trade_date="2026-12-14", settlement_date="2026-12-15", shares="8.149996",
                      price="300", net_proceeds="2440.00", fees={"commission": "3.00", "exchange_commission": "0.50", "payment_fee": "1.50"},
                      confirmed=True)
        values.update(overrides)
        return self.service.record_sale(**values)

    def test_residual_is_preserved_unless_owner_confirms_liquidation(self):
        preview = self.service.preview(account="Equate", trade_date="2026-12-14", shares="8.149996", price="300", net_proceeds="2440.00")
        self.assertEqual(preview["residual_candidate"], Decimal("0.000004"))
        sale = self.equate_sale()
        self.assertEqual(self.custody()["equate_shares"], Decimal("0.000004"))
        self.assertEqual(Decimal(sale["shares"]), Decimal("8.149996"))
        blocked = self.service.preview(account="Merrill", trade_date="2026-12-16", shares="11", price="300", net_proceeds="3300",
                                       confirm_full_liquidation=True)
        self.assertTrue(any("more than a fractional" in m for m in blocked["blocking"]))

    def test_unconfirmed_residual_dust_withholds_its_cost_instead_of_a_fake_loss(self):
        self.equate_sale(sold_basis="2000.00", basis_method="RECONSTRUCTED")
        self.service.record_sale(account="Merrill", trade_date="2026-12-16", shares="12", price="300", net_proceeds="3600.00",
                                 sold_basis="3600.00", basis_method="RECONSTRUCTED", confirmed=True)
        row = hd_row(self.portfolio)
        self.assertEqual(num(row, "shares"), Decimal("0.000004"))
        self.assertEqual(row["cost_basis_status"], "UNRESOLVED")  # no cost claimed on a worthless residual

    def test_purchase_after_unresolved_dust_starts_a_fresh_cost_and_reverses_cleanly(self):
        self.equate_sale()
        self.service.record_sale(account="Merrill", trade_date="2026-12-16", shares="12", price="300", net_proceeds="3600.00", confirmed=True)
        self.assertEqual(hd_row(self.portfolio)["cost_basis_status"], "UNRESOLVED")
        stale_cost = num(hd_row(self.portfolio), "amount_invested")
        event = self.service.record_event(event_type="ESPP_PURCHASE", account="Equate", event_date="2026-12-22", shares="2.5",
                                          unit_price="300", amount="750.00", confirmed=True)
        row = hd_row(self.portfolio)
        self.assertEqual((num(row, "amount_invested"), row["cost_basis_status"]), (Decimal("750.00"), None))
        self.service.reverse_event(event["event_id"], confirmed=True)
        row = hd_row(self.portfolio)
        self.assertEqual((num(row, "amount_invested"), row["cost_basis_status"]), (stale_cost, "UNRESOLVED"))

    def test_confirmed_full_liquidation_records_separate_audited_adjustment(self):
        sale = self.equate_sale(confirm_full_liquidation=True)
        self.assertEqual(Decimal(sale["shares"]), Decimal("8.149996"))  # original quantity preserved
        detail = load_recorded_hd_sales(self.portfolio)[0]
        self.assertEqual((detail["residual_shares"], detail["residual_confirmed"]), ("0.000004", 1))
        self.assertEqual(self.custody()["equate_shares"], Decimal("0"))
        self.assertEqual(num(hd_row(self.portfolio), "shares"), Decimal("12"))  # sold + residual leave the combined holding
        self.assertEqual(summarize_recorded_sales([detail])["residual_shares_adjusted"], Decimal("0.000004"))

    def test_chronological_shape_drip_then_equate_then_merrill(self):
        service, portfolio, history, evidence = make_environment(Path(tempfile.mkdtemp()), holdings_shares="20.1", equate="8.1")
        service.record_event(event_type="DIVIDEND_REINVESTMENT", account="Equate", event_date="2026-09-17", shares="0.05",
                             amount="15.00", confirmed=True)
        service.record_sale(account="Equate", trade_date="2026-12-14", settlement_date="2026-12-15", shares="8.149996", price="300",
                            net_proceeds="2440.00", fees={"commission": "3.00", "exchange_commission": "0.50", "payment_fee": "1.50"},
                            confirm_full_liquidation=True, sold_basis="2000.00", basis_method="RECONSTRUCTED", confirmed=True)
        service.record_sale(account="Merrill", trade_date="2026-12-16", shares="12", price="310", net_proceeds="3719.95",
                            fees={"other_fees": "0.05"}, sold_basis="3600.00", basis_method="BROKER_REPORTED", confirmed=True)
        summary = summarize_recorded_sales(load_recorded_hd_sales(portfolio))
        self.assertEqual((summary["shares_sold"], summary["gross_proceeds"], summary["total_fees"], summary["net_proceeds"]),
                         (Decimal("20.149996"), Decimal("6165.00"), Decimal("5.05"), Decimal("6159.95")))
        self.assertEqual(summary["broker_reported_realized_gain"], Decimal("119.95"))
        self.assertEqual(summary["reconstructed_realized_gain"], Decimal("440.00"))
        row = hd_row(portfolio)
        self.assertEqual((num(row, "shares"), num(row, "amount_invested"), row["cost_basis_status"]), (Decimal("0"), Decimal("0"), None))
        self.assertEqual(num(row, "espp_acquired_shares"), Decimal("0.05"))  # lifetime history is preserved
        c = custody(service, portfolio, history, evidence)
        self.assertEqual((c["merrill_shares"], c["equate_shares"], c["combined_beneficial_shares"]), (Decimal("0"), Decimal("0"), Decimal("0")))
        # A later ESPP purchase reopens the same position.
        service.record_event(event_type="ESPP_PURCHASE", account="Equate", event_date="2026-12-20", shares="3", unit_price="300", amount="900.00", confirmed=True)
        reopened = hd_row(portfolio)
        self.assertEqual((num(reopened, "shares"), num(reopened, "amount_invested")), (Decimal("3"), Decimal("900.00")))

    def test_unknown_basis_never_blocks_and_is_withheld(self):
        sale = self.equate_sale(shares="4", net_proceeds="1200.00", price="300", fees={})
        self.assertEqual(sale["cost_basis_method"], "UNRESOLVED")
        row = hd_row(self.portfolio)
        self.assertEqual(row["cost_basis_status"], "UNRESOLVED")
        holdings = [h for h in load_holdings(self.portfolio) if h["ticker"] == "HD"][0]
        self.assertIsNone(holdings["cost_basis"])
        self.assertIsNone(holdings["unrealized_gain"])
        summary = portfolio_summary(load_holdings(self.portfolio))
        self.assertEqual(summary["cost_basis"], 1000.0)  # only the known-basis holding
        self.assertEqual(summary["cost_basis_unresolved_tickers"], ["HD"])
        frame = metrics_frame(load_holdings(self.portfolio), {"HD": 340.0, "VTI": 250.0})
        hd = frame[frame["ticker"] == "HD"].iloc[0]
        self.assertTrue(pd.isna(hd["cost_basis"]) and pd.isna(hd["unrealized_gain"]))
        totals = portfolio_totals(frame)
        self.assertEqual(totals["total_cost_basis"], 1000.0)
        self.assertAlmostEqual(totals["total_unrealized_gain"], 5 * 250.0 - 1000.0)
        # Owner-provided remaining cost resolves it.
        self.service.set_remaining_cost("6000.00", source_note="statement", confirmed=True)
        self.assertEqual(hd_row(self.portfolio)["cost_basis_status"], "OWNER_PROVIDED")
        frame = metrics_frame(load_holdings(self.portfolio), {"HD": 340.0, "VTI": 250.0})
        self.assertEqual(float(frame[frame["ticker"] == "HD"].iloc[0]["cost_basis"]), 6000.0)

    def test_owner_remaining_cost_and_derived_cost_paths(self):
        sale = self.equate_sale(shares="4", net_proceeds="1200.00", price="300", fees={}, remaining_cost="5000.00")
        self.assertEqual(hd_row(self.portfolio)["cost_basis_status"], "OWNER_PROVIDED")
        self.assertEqual(Decimal(sale["cost_basis_after"]), Decimal("5000.00"))
        service, portfolio, *_ = make_environment(Path(tempfile.mkdtemp()))
        service.record_sale(account="Equate", trade_date="2026-06-15", shares="1", price="300", net_proceeds="300.00",
                            sold_basis="250.00", basis_method="BROKER_REPORTED", confirmed=True)
        self.assertEqual(num(hd_row(portfolio), "amount_invested"), Decimal("6850.00"))
        with self.assertRaisesRegex(HDSaleError, "Choose the basis source"):
            service.record_sale(account="Equate", trade_date="2026-06-16", shares="1", price="300", net_proceeds="300.00", sold_basis="250.00", confirmed=True)

    def test_sell_all_uses_the_available_balance(self):
        sale = self.equate_sale(shares=None, sell_all=True, net_proceeds="2445.00", price="300", fees={})
        self.assertEqual(Decimal(sale["shares"]), Decimal("8.15"))
        self.assertEqual(self.custody()["equate_shares"], Decimal("0"))


class BasisReconstructionTests(unittest.TestCase):
    def test_independent_reconstruction_and_comparison(self):
        result = reconstruct_basis([
            {"account": "Equate", "shares": "2", "unit_cost": "100.50"},
            {"account": "Equate", "shares": "1.5", "total_basis": "160.00"},
            {"account": "Merrill", "shares": "3", "unit_cost": "10"},
            {"account": "Merrill", "shares": "1"},
        ])
        self.assertEqual(result["basis"], Decimal("391.00"))
        self.assertEqual(result["shares"], Decimal("7.5"))
        self.assertFalse(result["complete"])
        self.assertEqual(result["unpriced_shares"], Decimal("1"))
        self.assertEqual(result["by_account"]["Equate"]["basis"], Decimal("361.00"))
        comparison = compare_basis(result["basis"], "400.00")
        self.assertEqual(comparison["difference"], Decimal("9.00"))
        self.assertEqual(comparison["status"], "STORED_EXCEEDS_RECONSTRUCTED")


class HoldingsSemanticsTests(unittest.TestCase):
    def test_historical_espp_shares_may_exceed_current_shares(self):
        normalized = normalize_holding_input({"ticker": "HD", "shares": 10, "espp_acquired_shares": 22, "amount_invested": 100, "espp_purchase_frequency_months": 6})
        self.assertEqual(normalized["espp_acquired_shares"], 22.0)
        frame = metrics_frame([{"ticker": "HD", "shares": 10, "espp_acquired_shares": 22, "amount_invested": 100, "current_price": 5,
                                "employer_stock": 1, "espp_enabled": 1}], {"HD": 5.0})
        row = frame.iloc[0]
        self.assertEqual((row["espp_acquired_shares"], row["espp_current_shares"], row["regular_shares"]), (22.0, 10.0, 0.0))

    def test_liquidated_hd_keeps_espp_contract(self):
        frame = metrics_frame([{"ticker": "HD", "shares": 0, "espp_acquired_shares": 22, "amount_invested": 0, "current_price": 5}], {"HD": 5.0})
        row = frame.iloc[0]
        self.assertEqual((float(row["espp_biweekly_contribution"]), float(row["espp_discount_pct"]), float(row["regular_biweekly_contribution"])),
                         (100.0, 15.0, 0.0))
        self.assertEqual(row["espp_acquired_shares"], 22.0)


if __name__ == "__main__":
    unittest.main()


class LiquidatedEmployerStreamTests(unittest.TestCase):
    def test_zero_share_hd_keeps_espp_stream_without_adding_value(self):
        import pandas as pd
        from beneficial_exposure import beneficial_metrics_frame
        from portfolio_analysis import contribution_context
        frame = pd.DataFrame([
            {"ticker": "HD", "shares": 0.0, "market_value": 0.0, "annual_income": 0.0, "employer_stock": True, "espp_enabled": True, "espp_biweekly_contribution": 100.0},
            {"ticker": "AAA", "shares": 5.0, "market_value": 300.0, "annual_income": 30.0, "regular_biweekly_contribution": 280.0},
        ])
        active = beneficial_metrics_frame(frame, None)
        self.assertEqual(list(active["ticker"]), ["AAA"])
        ctx = contribution_context(active)
        self.assertEqual(ctx["espp_biweekly"], 100.0)
        self.assertEqual(ctx["regular_biweekly"], 280.0)


class StreamlitRollbackTests(unittest.TestCase):
    def test_rollback_save_keeps_hd_lifetime_espp_count_when_the_editor_only_clamped_it(self):
        import app
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = Path(root) / "p.db"
            original = app.DEFAULT_DB_PATH
            app.DEFAULT_DB_PATH = path
            try:
                app._save_holdings(pd.DataFrame([{"ticker": "HD", "shares": 5.0, "amount_invested": 500.0, "espp_acquired_shares": 5.0, "dividend_mode": "automatic"}]))
                with sqlite3.connect(path) as c:
                    c.execute("UPDATE holdings SET shares=0, espp_acquired_shares=22.4 WHERE ticker='HD'")
                # the editor shows the clamped value (shares 0 -> acquired 0)
                app._save_holdings(pd.DataFrame([{"ticker": "HD", "shares": 0.0, "amount_invested": 0.0, "espp_acquired_shares": 0.0, "dividend_mode": "automatic"}]))
                with sqlite3.connect(path) as c:
                    self.assertEqual(c.execute("SELECT espp_acquired_shares FROM holdings WHERE ticker='HD'").fetchone()[0], 22.4)
            finally:
                app.DEFAULT_DB_PATH = original

class OwnershipWithRecordedTests(unittest.TestCase):
    def test_recorded_activity_adjusts_the_reconstruction_once(self):
        from hd_sales import reconstruct_hd_ownership_with_recorded
        rows = [
            {"transaction_type": "RECORDED_ACQUISITION", "recorded_sale_id": "a1", "shares": "0.5", "transaction_date": "2026-09-17"},
            {"transaction_type": "RECORDED_SALE", "recorded_sale_id": "s1", "shares": "3", "transaction_date": "2026-12-14"},
            {"transaction_type": "RECORDED_RESIDUAL", "recorded_sale_id": "s1", "shares": "0.000004", "transaction_date": "2026-12-14"},
            {"transaction_type": "RECORDED_SALE", "recorded_sale_id": "s2", "shares": "9", "transaction_date": "2026-12-16"},
            {"transaction_type": "SALE", "recorded_sale_match": "s2", "shares": "9", "transaction_date": "2026-12-16"},  # statement already holds s2
        ]
        summary = reconstruct_hd_ownership_with_recorded(rows, "0").summary
        self.assertEqual(summary["recorded_activity_shares"], Decimal("-2.500004"))  # s2 excluded: already in the statement
