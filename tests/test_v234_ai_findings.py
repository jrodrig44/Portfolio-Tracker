"""v2.3.4: production AI findings. Offline, disposable data only; no provider, no network."""
import sqlite3
import tempfile
from contextlib import closing
import unittest
from pathlib import Path

import portfolio_ai_segments as seg
from ai_preflight import build_preflight, profile_gaps
from application_metadata import APPLICATION_RELEASE_STATUS, APPLICATION_VERSION
from investor_profile import FIELDS, InvestorProfileService
from nicegui_app.services.integrated_ai import load_transaction_evidence
from portfolio_validation import validate_financials
from portfolio_ai_presentation import text
from tests.enhancement2_fixtures import PROFILE, rows as alloc_rows, NOW

SALE_COLUMNS = ("transaction_id,ticker,transaction_type,transaction_status,transaction_date,shares,price_per_share,gross_proceeds,"
                "net_proceeds,explicit_fees,proceeds_adjustment,cost_basis_sold,cost_basis_method,realized_gain_loss,"
                "shares_before,shares_after,cost_basis_before,cost_basis_after")


def build_db(path, *, confirmed_residual=1, owner_cost=True):
    with closing(sqlite3.connect(path)) as c, c:
        c.execute(f"CREATE TABLE transactions ({SALE_COLUMNS.replace(',', ' TEXT,')} TEXT)")
        c.execute("CREATE TABLE hd_sale_details (transaction_id TEXT, residual_shares TEXT, residual_confirmed INTEGER, remaining_cost_source TEXT)")
        # Synthetic HD sales mirroring the stored semantics (not owner data).
        c.execute("INSERT INTO transactions VALUES ('a','HD','SELL','ACTIVE','2026-01-10','7.25','210.00','1522.50','1510.10','0.00','12.40',"
                  "'1300.00','RECONSTRUCTED','210.10','19.500002','12.250000','4000.00','2600.00')")
        c.execute("INSERT INTO hd_sale_details VALUES ('a','0.000002',?,?)", (confirmed_residual, 'OWNER_PROVIDED' if owner_cost else ''))
        c.execute("INSERT INTO transactions VALUES ('b','HD','SELL','ACTIVE','2026-01-12','12.25','200.00','2450.00','2449.95','0.05','0.00',"
                  "'2600.00','RECONSTRUCTED','-150.05','12.25','0','2600.00','0')")
        c.execute("INSERT INTO hd_sale_details VALUES ('b','0',0,'LIQUIDATED')")


def findings(evidence):
    report = validate_financials([], {"transaction_evidence": evidence, "holdings": [], "exposure": {}})
    return {f["metric"]: f for f in report["findings"] if f["section"] == "transactions"}


class HDValidationTests(unittest.TestCase):
    def evidence(self, **kw):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "t.db"; build_db(path, **kw)
        return load_transaction_evidence(path)

    def test_captured_hd_sales_replay_has_no_failures(self):
        result = [f for f in validate_financials([], {"transaction_evidence": self.evidence(), "holdings": [], "exposure": {}})["findings"]
                  if f["section"] == "transactions"]
        self.assertEqual([f["validation_id"] for f in result if f["status"] == "FAIL"], [])

    def test_audited_fractional_residual_explains_remaining_shares(self):
        f = findings(self.evidence())["0.remaining_shares"]
        self.assertEqual(f["status"], "PASS")
        self.assertIn("residual", f["explanation"])

    def test_unconfirmed_residual_is_still_a_failure(self):
        self.assertEqual(findings(self.evidence(confirmed_residual=0))["0.remaining_shares"]["status"], "FAIL")

    def test_hd_unclassified_fee_is_a_positive_deduction(self):
        f = findings(self.evidence())["0.proceeds_accounting"]
        self.assertEqual(f["status"], "PASS")
        self.assertAlmostEqual(f["independently_calculated_value"], 1510.1000, places=2)
        self.assertEqual(findings(self.evidence())["1.proceeds_accounting"]["status"], "PASS")   # itemised fee 0.08

    def test_generic_sale_semantics_are_not_weakened(self):
        ev = [dict(e) for e in self.evidence()]
        for e in ev:
            for key in [k for k in e if k.startswith("hd_")]:
                del e[key]
        f = findings(ev)["0.proceeds_accounting"]
        self.assertEqual(f["status"], "FAIL")          # the unchanged generic rule still rejects the same numbers

    def test_wrong_net_proceeds_still_fail_for_hd(self):
        ev = [dict(e) for e in self.evidence()]
        ev[0]["net_proceeds"] = "1400.00"
        self.assertEqual(findings(ev)["0.proceeds_accounting"]["status"], "FAIL")

    def test_owner_provided_remaining_cost_is_reported_not_hidden_or_failed(self):
        f = findings(self.evidence())["0.remaining_basis"]
        self.assertEqual(f["status"], "WARNING")
        self.assertAlmostEqual(f["absolute_difference"], 100.00, places=2)
        self.assertIsNotNone(f["recommendation"])

    def test_derived_remaining_cost_mismatch_still_fails(self):
        f = findings(self.evidence(owner_cost=False))["0.remaining_basis"]
        self.assertEqual(f["status"], "FAIL")

    def test_historical_records_are_not_modified(self):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "t.db"; build_db(path)
        before = path.read_bytes()
        load_transaction_evidence(path)
        self.assertEqual(path.read_bytes(), before)


class PreflightTests(unittest.TestCase):
    def test_empty_profile_lists_gaps_and_unavailable_outputs(self):
        pre = build_preflight(dict.fromkeys(FIELDS))
        self.assertTrue(pre["needs_confirmation"])
        self.assertEqual(set(pre["missing_fields"]), set(FIELDS))
        joined = " ".join(pre["unavailable"])
        self.assertIn("biweekly allocation", joined)
        self.assertIn("10-year and 20-year", joined)

    def test_complete_profile_needs_no_confirmation(self):
        pre = build_preflight(dict(PROFILE))
        self.assertEqual(pre["missing_fields"], [])
        self.assertFalse(pre["needs_confirmation"])

    def test_material_failure_blocks_and_cannot_be_bypassed(self):
        validation = {"findings": [{"validation_id": "x", "section": "transactions", "status": "FAIL", "application_value": 1,
                                    "independently_calculated_value": 2, "explanation": "e"}]}
        for profile in (dict(PROFILE), dict.fromkeys(FIELDS)):        # complete or incomplete profile: still blocked
            pre = build_preflight(profile, validation)
            self.assertTrue(pre["blocked"])
            self.assertFalse(pre["needs_confirmation"])               # there is no "continue anyway" for a material failure
            self.assertEqual(pre["failures"][0]["id"], "x")
            self.assertIn("Transactions", pre["failures"][0]["remediation"])

    def test_warnings_are_visible_limitations_and_do_not_block(self):
        validation = {"findings": [{"validation_id": "w", "status": "WARNING", "explanation": "documented"},
                                   {"validation_id": "u", "status": "UNVERIFIABLE"}]}
        pre = build_preflight(dict(PROFILE), validation)
        self.assertFalse(pre["blocked"]); self.assertFalse(pre["needs_confirmation"])
        self.assertEqual([l["id"] for l in pre["limitations"]], ["w"])

    def test_incomplete_profile_alone_needs_confirmation_not_a_block(self):
        pre = build_preflight(dict.fromkeys(FIELDS), {"findings": []})
        self.assertTrue(pre["needs_confirmation"]); self.assertFalse(pre["blocked"])

    def test_missing_profile_values_are_never_invented(self):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        service = InvestorProfileService(Path(directory.name) / "none.db")
        self.assertEqual(profile_gaps(service.load()), list(FIELDS))


class FinalGateTests(unittest.TestCase):
    def test_new_blocking_failure_in_final_snapshot_sends_no_request(self):
        from unittest.mock import patch
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        from nicegui_app.services.calculations import metrics_frame
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        import portfolio_validation
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "g.db"
        service = AIAnalysisSnapshotService(path)
        holdings = [dict(ticker="AAA", shares=10, amount_invested=500, current_price=60, annual_div_per_share=2, asset_type="Stock", sector="Energy")]
        created = []
        def factory(**kwargs):
            created.append(1); raise AssertionError("provider transport must not be reached")
        real = portfolio_validation.validate_financials
        def failing(inputs, payload, *a, **k):
            report = real(inputs, payload, *a, **k)
            report["findings"].append({"validation_id": "transactions.X.0.proceeds_accounting", "section": "transactions", "status": "FAIL"})
            return report
        with patch("nicegui_app.services.integrated_ai.validate_financials", failing):
            state = execute_manual_analysis(holdings, metrics_frame(holdings), "Comprehensive Portfolio Review", "mock", "", service=service,
                                            client_factory=factory, portfolio_db_path=path, history=[], hd_historical_context={}, external_context={})
        self.assertEqual(created, [])
        self.assertIn("not sent", state.error_message)
        self.assertEqual(state.context_diagnostics["provider_requests_sent"], 0)
        self.assertEqual(state.context_diagnostics["blocking_validation_failures"], ["transactions.X.0.proceeds_accounting"])
        self.assertFalse(state.result_markdown)


class SavedProfileTests(unittest.TestCase):
    def test_saved_profile_persists_and_reaches_every_segment(self):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "p.db"
        sqlite3.connect(path).close()
        InvestorProfileService(path).save(dict(PROFILE))
        loaded = InvestorProfileService(path).load()               # a fresh service models a restart
        for field in FIELDS:
            self.assertEqual(loaded[field], PROFILE[field])
        self.assertEqual(profile_gaps(loaded), [])
        for key in ("A", "B", "C"):
            self.assertIn("investor_profile", seg.CONTEXT_TOP[key])

    def test_complete_profile_makes_allocation_and_projection_eligible(self):
        from portfolio_allocation import validate_allocation
        from portfolio_projection import projections
        result = validate_allocation(alloc_rows(), dict(PROFILE), [dict(ticker="CORE", amount=280)], as_of=NOW)
        self.assertTrue(result["verified"])
        self.assertEqual(result["remaining_unallocated"], 0)
        empty = validate_allocation(alloc_rows(), {}, [dict(ticker="CORE", amount=280)], as_of=NOW)
        self.assertFalse(empty["verified"])
        proj = projections(alloc_rows(), dict(PROFILE), as_of=NOW)
        self.assertIn(7, proj["horizons"])
        self.assertIn(10, proj["horizons"]); self.assertIn(20, proj["horizons"])


class ExportPresentationTests(unittest.TestCase):
    def test_apostrophes_are_not_html_escaped_but_markup_is(self):
        out = text("portfolio's profile <b>bold</b> & more")
        self.assertIn("portfolio's", out)
        self.assertNotIn("&#x27;", out)
        self.assertIn("&lt;b&gt;", out)

    def test_release_label_matches_metadata(self):
        from portfolio_ai_presentation import export_markdown  # noqa: F401  (import must succeed)
        import inspect, portfolio_ai_presentation as p
        self.assertNotIn("(under development)", inspect.getsource(p))
        self.assertEqual(APPLICATION_RELEASE_STATUS, "release-candidate")          # v2.3.8 release candidate; publishing the release flips this to "release"
        self.assertEqual(APPLICATION_VERSION, "2.3.8")


if __name__ == "__main__":
    unittest.main()
