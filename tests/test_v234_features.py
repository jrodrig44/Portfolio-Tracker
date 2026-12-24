"""v2.3.4 regression tests: sector refresh, fund look-through, combined exposure, formatting, AI status, HD gains."""
import threading
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

import pandas as pd

import display_formatting as fmt
from hd_sales import combined_realized_gains
from nicegui_app.services import yahoo
from nicegui_app.services.exports import YahooExportEnrichmentState
from portfolio_analysis import combined_sector_exposure, normalize_sector, resolve_fund_lookthrough
from portfolio_enhanced_presentation import assessment_status_text


def metrics(*rows):
    return pd.DataFrame([dict(shares=1.0, current_price=r["market_value"], amount_invested=r["market_value"], annual_income=0.0, **r) for r in rows])


class FakeProxy:
    requests = []
    mode = "ok"
    weights = {"JEPI": {"Technology": 0.6, "Real Estate": 0.4}}
    delay = threading.Event()

    def __init__(self, ticker):
        outer = type(self)
        class Funds:
            @property
            def sector_weightings(self_inner):
                outer.requests.append(ticker)
                if outer.mode == "fail":
                    raise ConnectionError("synthetic")
                return {} if outer.mode == "empty" else dict(outer.weights.get(ticker, {}))
        self.funds_data = Funds(); self.info = {}


class SectorRefresh(unittest.TestCase):
    def setUp(self):
        yahoo.clear_market_data_cache(); self.addCleanup(yahoo.clear_market_data_cache)
        FakeProxy.requests = []; FakeProxy.mode = "ok"
        patcher = patch.object(yahoo.yf, "Ticker", FakeProxy); patcher.start(); self.addCleanup(patcher.stop)
        self.frame = metrics(dict(ticker="JEPI", asset_type="ETF", sector="", market_value=1000.0))

    def test_fresh_entry_issues_no_second_request(self):
        yahoo.refresh_fund_sector_weights(self.frame); yahoo.refresh_fund_sector_weights(self.frame)
        self.assertEqual(FakeProxy.requests, ["JEPI"])

    def test_concurrent_callers_make_one_request(self):
        threads = [threading.Thread(target=yahoo.refresh_fund_sector_weights, args=(self.frame,)) for _ in range(8)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(FakeProxy.requests, ["JEPI"])

    def test_cached_read_never_uses_the_network(self):
        package = yahoo.cached_fund_sector_package(self.frame)
        self.assertEqual(FakeProxy.requests, [])
        self.assertFalse(package.get("fund_weights"))

    def test_only_fund_sector_weights_are_read(self):
        yahoo.refresh_fund_sector_weights(self.frame)
        package = yahoo.cached_fund_sector_package(self.frame)
        self.assertEqual(package["fund_weights"]["JEPI"]["Technology"], 0.6)
        self.assertNotIn("investment_intelligence", package)

    def test_failure_keeps_policy_backoff_and_no_retry_storm(self):
        FakeProxy.mode = "fail"
        yahoo.refresh_fund_sector_weights(self.frame); yahoo.refresh_fund_sector_weights(self.frame)
        self.assertEqual(len(FakeProxy.requests), 1)          # failure back-off: not retried within five minutes
        self.assertEqual(yahoo.sector_outcomes()["JEPI"]["status"], "failed")

    def test_unavailable_is_recorded_and_not_asked_again(self):
        FakeProxy.mode = "empty"
        yahoo.refresh_fund_sector_weights(self.frame); yahoo.refresh_fund_sector_weights(self.frame)
        self.assertEqual(len(FakeProxy.requests), 1)
        self.assertEqual(yahoo.sector_outcomes()["JEPI"]["status"], "unavailable")

    def test_expired_entry_is_renewed_and_never_reported_current(self):
        yahoo.refresh_fund_sector_weights(self.frame)
        key = ("JEPI", "fund_sector_weights")
        stamp, value = yahoo._cache[key]
        yahoo._cache[key] = (stamp - 7200, value)
        self.assertTrue(yahoo.sector_renewal_due(self.frame))
        yahoo.refresh_fund_sector_weights(self.frame)
        self.assertEqual(len(FakeProxy.requests), 2)

    def test_state_merge_reports_change_once(self):
        state = YahooExportEnrichmentState()
        yahoo.refresh_fund_sector_weights(self.frame)
        package = yahoo.cached_fund_sector_package(self.frame)
        self.assertTrue(state.merge_sector_weights(self.frame, package))
        self.assertFalse(state.merge_sector_weights(self.frame, package))


class LookThrough(unittest.TestCase):
    def test_float_noise_residual_is_not_listed(self):
        frame = metrics(dict(ticker="NOISE", asset_type="ETF", sector="", market_value=1234.56))
        result = resolve_fund_lookthrough(frame, {"NOISE": {f"S{i}": 0.1 for i in range(10)}})
        self.assertEqual(result["unresolved_records"], [])
        self.assertAlmostEqual(result["resolved_value"], 1234.56, places=6)

    def test_material_residual_is_listed_and_status_partial(self):
        frame = metrics(dict(ticker="PART", asset_type="ETF", sector="", market_value=1000.0))
        result = resolve_fund_lookthrough(frame, {"PART": {"Technology": 0.9}})
        self.assertEqual(len(result["unresolved_records"]), 1)
        self.assertAlmostEqual(result["unresolved_value"], 100.0, places=6)
        self.assertEqual(result["fund_status"][0]["status"], "partial")

    def test_missing_bond_fund_is_explained_not_zero_filled(self):
        frame = metrics(dict(ticker="AGG", asset_type="Bond Fund", sector="", market_value=500.0))
        result = resolve_fund_lookthrough(frame, {})
        row = result["fund_status"][0]
        self.assertIn(row["status"], ("missing", "unavailable"))
        self.assertIn("bond", (row.get("note") or "").lower())


class Combined(unittest.TestCase):
    def build(self):
        frame = metrics(
            dict(ticker="O", asset_type="Stock", sector="Real Estate", market_value=2500.00),
            dict(ticker="KO", asset_type="Stock", sector="Consumer Defensive", market_value=2000.0),
            dict(ticker="ETFX", asset_type="ETF", sector="", market_value=8000.0),
            dict(ticker="ZZZ", asset_type="Stock", sector="", market_value=100.0))
        look = resolve_fund_lookthrough(frame, {"ETFX": {"Real Estate": 0.05, "Technology": 0.95}})
        return frame, look, combined_sector_exposure(frame, look, float(frame["market_value"].sum()))

    def test_real_estate_combines_direct_and_fund_without_double_counting(self):
        frame, look, combined = self.build()
        row = next(r for r in combined["records"] if r["sector"] == "Real Estate")
        self.assertAlmostEqual(row["direct_exposure"], 2500.00, places=2)
        self.assertAlmostEqual(row["fund_lookthrough_exposure"], 400.00, places=2)
        self.assertAlmostEqual(row["combined_market_value"], 2900.00, places=2)
        self.assertAlmostEqual(row["combined_portfolio_pct"], 2900.00 / float(frame["market_value"].sum()) * 100, places=6)

    def test_reconciles_to_portfolio_value_with_unclassified_separate(self):
        frame, look, combined = self.build()
        self.assertTrue(combined["reconciliation"]["reconciled"])
        self.assertAlmostEqual(combined["unresolved"]["direct_unclassified"], 100.0, places=6)
        self.assertNotIn("Unresolved Direct Sector", [r["sector"] for r in combined["records"]])

    def test_placeholder_sectors_are_unresolved(self):
        for value in (None, "", "Unclassified", "unknown", "N/A"):
            self.assertEqual(normalize_sector(value), "Unresolved Direct Sector")


class Formatting(unittest.TestCase):
    def test_fraction_coverage_is_percent_not_currency(self):
        self.assertEqual(fmt.format_metric("share_basis_coverage_pct", 1), "100.00%")
        self.assertEqual(fmt.format_metric("pct_unresolved_lookthrough", 0.0039), "0.39%")

    def test_percentage_points_are_not_scaled(self):
        self.assertEqual(fmt.percent_points(42.46), "42.46%")

    def test_money(self):
        self.assertEqual(fmt.money(3650.713648640595), "$3,650.71")
        self.assertEqual(fmt.money(-12.5), "-$12.50")

    def test_unix_timestamp_and_utc_to_eastern(self):
        self.assertEqual(fmt.calendar_date(1796169600), "Dec 2, 2026")
        self.assertEqual(fmt.eastern_datetime("2026-12-24T18:32:00+00:00"), "Dec 24, 2026 1:32 PM EST")


class AIStatus(unittest.TestCase):
    def test_not_yet_analyzed_has_no_timestamp(self):
        text = assessment_status_text("Not yet analyzed", "Not yet analyzed", None)
        self.assertEqual(text, "AI assessment: Not yet analyzed")

    def test_timestamp_only_when_one_exists(self):
        text = assessment_status_text("Current", "Current", "2026-12-24T18:32:00+00:00")
        self.assertIn("Captured", text)


class HDGains(unittest.TestCase):
    """Synthetic portfolios only: every figure is computed from the supplied records, never from a stored constant."""

    def sale(self, account, gain, status="PENDING_STATEMENT", basis="RECONSTRUCTED", tid=None, state="ACTIVE"):
        return dict(transaction_id=tid or account, account=account, execution_date="2026-02-03", basis_status=basis,
                    realized_gain_loss=gain, statement_match=status, net_proceeds="1000", transaction_status=state)

    def test_components_are_computed_from_the_inputs(self):
        for documented, a, b in [("100.00", "10.10", "20.20"), ("-55.50", "300.00", "-40.00"), ("0", "1.01", "2.02")]:
            with self.subTest(documented=documented):
                r = combined_realized_gains(Decimal(documented), [self.sale("Equate", a), self.sale("Merrill", b)])
                self.assertEqual(r["historical_documented_gain"], Decimal(documented))
                self.assertEqual(r["recorded_reconstructed_gain"], Decimal(a) + Decimal(b))
                self.assertEqual(r["combined_documented_and_recorded_gain"], Decimal(documented) + Decimal(a) + Decimal(b))
                self.assertIsNone(r["recorded_broker_reported_gain"])

    def test_broker_reported_and_reconstructed_stay_separate(self):
        r = combined_realized_gains(Decimal("50"), [self.sale("Equate", "7.00", basis="BROKER_REPORTED"), self.sale("Merrill", "3.00")])
        self.assertEqual(r["recorded_broker_reported_gain"], Decimal("7.00"))
        self.assertEqual(r["recorded_reconstructed_gain"], Decimal("3.00"))
        self.assertEqual(r["combined_documented_and_recorded_gain"], Decimal("60.00"))

    def test_additional_sale_changes_the_result(self):
        one = combined_realized_gains(Decimal("10"), [self.sale("Equate", "5")])
        two = combined_realized_gains(Decimal("10"), [self.sale("Equate", "5"), self.sale("Merrill", "6", tid="m2")])
        self.assertEqual(two["combined_documented_and_recorded_gain"] - one["combined_documented_and_recorded_gain"], Decimal("6"))

    def test_statement_import_counts_a_matched_sale_once(self):
        before = combined_realized_gains(Decimal("100"), [self.sale("Equate", "40")])
        # The later statement now contains that sale: documented gain includes it and the recorded sale is MATCHED.
        after = combined_realized_gains(Decimal("140"), [self.sale("Equate", "40", status="MATCHED")])
        self.assertEqual(before["combined_documented_and_recorded_gain"], Decimal("140"))
        self.assertEqual(after["combined_documented_and_recorded_gain"], Decimal("140"))
        self.assertEqual(after["recorded_total_gain"], Decimal("0"))
        self.assertEqual(len(after["overlapping_recorded_sales"]), 1)

    def test_ambiguous_match_withholds_combination(self):
        r = combined_realized_gains(Decimal("100"), [self.sale("Equate", "40", status="AMBIGUOUS")])
        self.assertIsNone(r["combined_documented_and_recorded_gain"])
        self.assertIn("uniquely", r["combined_unavailable_reason"])

    def test_reversed_sale_is_ignored(self):
        r = combined_realized_gains(Decimal("100"), [self.sale("Equate", "40", state="REVERSED"), self.sale("Merrill", "2")])
        self.assertEqual(r["recorded_total_gain"], Decimal("2"))

    def test_missing_historical_evidence_is_unavailable_never_substituted(self):
        r = combined_realized_gains(None, [self.sale("Equate", "40")])
        self.assertIsNone(r["historical_documented_gain"])
        self.assertIsNone(r["combined_documented_and_recorded_gain"])
        self.assertEqual(r["recorded_total_gain"], Decimal("40"))
        self.assertIn("no historical", r["combined_unavailable_reason"])

    def test_unresolved_basis_is_listed_and_withholds_combination(self):
        r = combined_realized_gains(Decimal("10"), [self.sale("Equate", None, basis="UNRESOLVED")])
        self.assertIsNone(r["combined_documented_and_recorded_gain"])
        self.assertEqual(len(r["unresolved_recorded_sales"]), 1)

    def test_no_sales_documented_only(self):
        r = combined_realized_gains(Decimal("25"), [])
        self.assertEqual(r["combined_documented_and_recorded_gain"], Decimal("25"))
        self.assertIn("not broker-reported", r["basis_note"])

    def test_production_code_contains_no_owner_figures(self):
        import re, pathlib
        root = pathlib.Path(__file__).resolve().parents[1]
        for name in ("hd_sales.py", "hd_espp_integration.py", "ai_preflight.py", "portfolio_validation.py", "portfolio_analysis.py"):
            source = (root / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\b(1481\.59|487\.15|52\.56|539\.71|2021\.30|3605\.45|537\.47|4142\.92)\b", source), name)


if __name__ == "__main__":
    unittest.main()
