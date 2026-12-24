"""v2.3.3: per-session interaction protection and material-change detection."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from nicegui_app.services.interaction_guard import (
    GLOBAL_SCOPE,
    InteractionGuard,
    available_shares_changed,
    group_by_message,
    holding_changes,
    holding_snapshot,
)

MAIN = Path(__file__).resolve().parents[1] / "nicegui_app" / "main.py"


class InteractionGuardTests(unittest.TestCase):
    def test_global_interaction_protects_every_section_until_ended(self):
        guard = InteractionGuard()
        token = guard.begin("dialog:sale")
        self.assertTrue(guard.protects("Holdings"))
        self.assertTrue(guard.protects("Transactions"))
        self.assertTrue(guard.end(token))
        self.assertFalse(guard.protects("Holdings"))
        self.assertFalse(guard.end(token), "ending twice is a harmless no-op")

    def test_section_scoped_interaction_protects_only_that_section(self):
        guard = InteractionGuard()
        guard.begin("holdings-editor", "Holdings")
        self.assertTrue(guard.protects("Holdings"))
        self.assertFalse(guard.protects("Portfolio Analysis"))

    def test_repeated_deferrals_coalesce_into_one_application_with_the_newest_message(self):
        guard = InteractionGuard()
        token = guard.begin("dialog:hd")
        for index in range(25):  # 25 automatic refreshes while the user is entering a transaction
            guard.defer("Holdings", f"change {index}")
            guard.defer("Transactions", "Data changed")
        self.assertEqual(guard.deferred_count, 50)
        self.assertEqual(guard.release_ready(), {}, "nothing is applied while the dialog is open")
        guard.end(token)
        ready = guard.release_ready()
        self.assertEqual(ready, {"Holdings": "change 24", "Transactions": "Data changed"})
        self.assertEqual(guard.applied_batches, 1)
        self.assertEqual(guard.release_ready(), {}, "a pending refresh is applied exactly once")
        self.assertEqual(group_by_message(ready), [(("Holdings",), "change 24"), (("Transactions",), "Data changed")])

    def test_only_unprotected_sections_are_released(self):
        guard = InteractionGuard()
        guard.begin("holdings-editor", "Holdings")
        guard.defer("Holdings", "a")
        guard.defer("Portfolio Health", "b")
        self.assertEqual(guard.release_ready(), {"Portfolio Health": "b"})
        self.assertEqual(guard.pending, {"Holdings": "a"})

    def test_direct_invalidation_discards_stale_pending_entries(self):
        guard = InteractionGuard()
        token = guard.begin("dialog:x")
        guard.defer("Holdings", "stale")
        guard.end(token)
        guard.discard(["Holdings"])
        self.assertEqual(guard.release_ready(), {})

    def test_guards_are_isolated_per_browser_session(self):
        session_a, session_b = InteractionGuard(), InteractionGuard()
        session_a.begin("dialog:sale")
        self.assertTrue(session_a.protects("Holdings"))
        self.assertFalse(session_b.protects("Holdings"))
        session_b.defer("Holdings", "refresh")
        self.assertEqual(session_a.pending, {})
        self.assertEqual(session_b.release_ready(), {"Holdings": "refresh"})

    def test_global_scope_constant_is_not_a_section_name(self):
        from nicegui_app.services.ui_state import NAVIGATION_AREAS
        self.assertNotIn(GLOBAL_SCOPE, NAVIGATION_AREAS)


class MaterialChangeTests(unittest.TestCase):
    ROW = {"ticker": "JEPI", "shares": 100.0, "amount_invested": 5200.0, "current_price": 58.5, "annual_div_per_share": 4.0}

    def test_market_price_and_yield_changes_are_not_material(self):
        baseline = holding_snapshot(self.ROW)
        moved = dict(self.ROW, current_price=61.0, annual_div_per_share=4.5)
        self.assertEqual(holding_changes(baseline, holding_snapshot(moved)), [])

    def test_share_or_cost_changes_are_explained(self):
        baseline = holding_snapshot(self.ROW)
        changes = holding_changes(baseline, holding_snapshot(dict(self.ROW, shares=60.0, amount_invested=3120.0)))
        self.assertEqual(len(changes), 2)
        self.assertIn("100 to 60", changes[0])
        self.assertIn("5200 to 3120", changes[1])

    def test_a_vanished_holding_is_material(self):
        self.assertEqual(len(holding_changes(holding_snapshot(self.ROW), None)), 1)

    def test_rounding_noise_is_not_material(self):
        baseline = holding_snapshot(self.ROW)
        self.assertEqual(holding_changes(baseline, holding_snapshot(dict(self.ROW, shares=100.0000000001))), [])

    def test_hd_available_shares(self):
        self.assertIsNone(available_shares_changed("22.25", "22.250"))
        self.assertIsNone(available_shares_changed(None, "22"))
        self.assertIn("22.25 to 22.3", available_shares_changed("22.25", "22.3"))


class SourceContractTests(unittest.TestCase):
    """The architecture must not regress to section-owned dialogs or unguarded rebuilds."""

    @classmethod
    def setUpClass(cls):
        cls.source = MAIN.read_text(encoding="utf-8")

    def test_no_dialog_is_created_inside_a_refreshable_section(self):
        self.assertEqual(re.findall(r"with ui\.dialog\(\)", self.source), [], "use managed_dialog (page-hosted, guard-registered)")
        self.assertGreaterEqual(len(re.findall(r"with managed_dialog\(", self.source)), 12)

    def test_managed_dialog_is_hosted_outside_the_section_areas(self):
        host = self.source.index('dialog_host = ui.element("div")')
        areas = self.source.index("areas: dict[str, Any] = {}")
        self.assertLess(host, areas)
        self.assertIn("with dialog_host:", self.source)

    def test_invalidate_sections_defers_protected_sections(self):
        body = self.source[self.source.index("async def invalidate_sections"):self.source.index("async def select_navigation")]
        self.assertIn("interaction_guard.protects(name)", body)
        self.assertIn("interaction_guard.defer(name, message)", body)
        self.assertIn("render_lock", body)

    def test_direct_section_refreshes_in_refresh_data_are_guarded(self):
        body = self.source[self.source.index("async def refresh_data"):self.source.index("async def refresh_after_holding_write")]
        for section in ("Portfolio Analysis", "Portfolio Insights", "Portfolio Health"):
            self.assertIn(f"interaction_guard.protects('{section}')", body)

    def test_holdings_save_compares_against_the_loaded_baseline_not_the_refreshed_cache(self):
        self.assertIn("expected_rows=baseline_rows", self.source)
        self.assertNotIn("expected_rows=list(holdings)", self.source)

    def test_save_refresh_holds_back_the_generic_flush_and_never_loses_pending_entries(self):
        flush = self.source[self.source.index("async def apply_pending_refreshes"):self.source.index("def schedule_pending_refreshes")]
        self.assertIn('post_save["depth"]', flush)
        helper = self.source[self.source.index("def post_save_refresh"):self.source.index("def end_interaction")]
        self.assertIn("finally:", helper)
        self.assertIn("schedule_pending_refreshes()", helper, "entries the save did not cover must be re-scheduled on exit")
        after_write = self.source[self.source.index("async def refresh_after_holding_write"):self.source.index("async def refresh_history_after_statement_write")]
        self.assertIn("with post_save_refresh():", after_write)

    def test_timer_interval_and_auto_refresh_are_untouched(self):
        self.assertIn("ui.timer(DB_REFRESH_INTERVAL_SECONDS, lambda: refresh_data(False, timer_tick=True))", self.source)
        from nicegui_app.services.configuration import DB_REFRESH_INTERVAL_SECONDS
        self.assertEqual(DB_REFRESH_INTERVAL_SECONDS, 20.0)


if __name__ == "__main__":
    unittest.main()
