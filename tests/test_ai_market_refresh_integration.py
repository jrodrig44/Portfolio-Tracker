"""Phase 5B.5 attempt-three gate: the complete orchestration path with mocked transport and disposable databases.

A normal background market refresh (new prices on several holdings, regenerated retrieval timestamps) must never stop a segmented run or its
publication; real material changes must. The refresh is injected between A and B, between B and C, during C and immediately before persistence."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import portfolio_ai_segments as P
from portfolio_ai import AIAnalysisState
from tests.enhancement3_fixtures import PROFILE, complete_response, fixture
from tests.test_ai5b4d_segmented import MODEL, SEG_ENV, segment_payload

COLUMNS = ('ticker TEXT,shares REAL,current_price REAL,amount_invested REAL,annual_div_per_share REAL,dividend_retrieved_at TEXT,'
           'regular_biweekly_contribution REAL,special_contribution REAL')
PREVIOUS = 'Previous successful report'
HOOKS = ('after_A', 'after_B', 'during_C', 'before_persist')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.rows, self.metrics, _ = fixture(11)
        for i, r in enumerate(self.rows): r['dividend_retrieved_at'] = '2026-12-01T00:00:00+00:00'; r['regular_biweekly_contribution'] = 0; r['special_contribution'] = 0
        self.metrics = self.metrics.astype({c: 'float64' for c in ('current_price', 'shares', 'amount_invested', 'annual_div_per_share') if c in self.metrics.columns})
        self.db = Path(self.tmp.name) / 'portfolio.db'
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('CREATE TABLE holdings (%s)' % COLUMNS)
            conn.executemany('INSERT INTO holdings VALUES (?,?,?,?,?,?,?,?)', [(r['ticker'], r['shares'], r['current_price'], r['amount_invested'], r['annual_div_per_share'],
                r['dividend_retrieved_at'], 0, 0) for r in self.rows])
        from investor_profile import InvestorProfileService
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        self.profiles = InvestorProfileService(self.db); self.profiles.save(PROFILE)
        self.service = AIAnalysisSnapshotService(self.db); self.service.save('Old', 'gpt-4o-mini', PREVIOUS)
        self.runtime = str(Path(self.tmp.name) / 'rt'); self.calls = []; self.captured = {}; self.fired = []

    # ---- simulated background activity -------------------------------------------------------------------------------------------------
    def db_update(self, sql, *args):
        with closing(sqlite3.connect(self.db)) as conn, conn: conn.execute(sql, args)

    def refresh(self):
        """Ordinary Yahoo refresh: new prices on several holdings and regenerated retrieval timestamps, in memory and in the database."""
        stamp = '2026-12-23T19:%02d:20+00:00' % (len(self.fired) + 10)
        for i, r in enumerate(self.rows):
            if i % 2 == 0:
                r['current_price'] = r['current_price'] * (1.013 + i / 1000); self.metrics.loc[i, 'current_price'] = r['current_price']
            r['dividend_retrieved_at'] = stamp
            self.db_update('UPDATE holdings SET current_price=?,dividend_retrieved_at=? WHERE rowid=?', r['current_price'], stamp, i + 1)
        self.fired.append('refresh')

    def change_shares(self):
        self.rows[0]['shares'] += 1; self.metrics.loc[0, 'shares'] = self.rows[0]['shares']; self.db_update('UPDATE holdings SET shares=shares+1 WHERE rowid=1')

    def change_cost(self):
        self.rows[1]['amount_invested'] += 25; self.metrics.loc[1, 'amount_invested'] = self.rows[1]['amount_invested']; self.db_update('UPDATE holdings SET amount_invested=amount_invested+25 WHERE rowid=2')

    def change_dividend(self):
        self.rows[2]['annual_div_per_share'] += 0.5; self.metrics.loc[2, 'annual_div_per_share'] = self.rows[2]['annual_div_per_share']
        self.db_update('UPDATE holdings SET annual_div_per_share=annual_div_per_share+0.5 WHERE rowid=3')

    def change_contribution(self):
        self.rows[3]['regular_biweekly_contribution'] = 15; self.db_update('UPDATE holdings SET regular_biweekly_contribution=15 WHERE rowid=4')

    def change_special(self):
        self.rows[3]['special_contribution'] = 500; self.db_update('UPDATE holdings SET special_contribution=500 WHERE rowid=4')

    def add_holding(self):
        row = dict(self.rows[-1], ticker='NEW99'); self.rows.append(row)
        self.metrics.loc[len(self.metrics)] = self.metrics.iloc[-1]; self.metrics.loc[len(self.metrics) - 1, 'ticker'] = 'NEW99'
        self.db_update("INSERT INTO holdings VALUES ('NEW99',10,100,800,4,'2026-12-01T00:00:00+00:00',0,0)")

    def remove_holding(self):
        self.rows.pop(); self.metrics.drop(self.metrics.index[-1], inplace=True); self.db_update('DELETE FROM holdings WHERE rowid=(SELECT MAX(rowid) FROM holdings)')

    def change_profile(self):
        self.profiles.save(dict(PROFILE, regular_biweekly_contribution=PROFILE['regular_biweekly_contribution'] + 5))

    def db_only_shares(self):
        self.db_update('UPDATE holdings SET shares=shares+1 WHERE rowid=5')

    def memory_only_shares(self):
        self.rows[5]['shares'] += 1; self.metrics.loc[5, 'shares'] = self.rows[5]['shares']

    # ---- orchestration -----------------------------------------------------------------------------------------------------------------
    def run_workflow(self, action=None, hook='after_A', extra_env=None):
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        from financial_research import disabled_bundle
        def fire(point):
            if action is not None and point == hook: action()
        def collect(snapshot, stage): self.captured['snapshot'] = snapshot; return disabled_bundle(snapshot)
        def factory(**kw):
            def chat(**k):
                key = next(s['key'] for s in P.SEGMENTS if s['id'] in k['response_format']['json_schema']['schema']['properties']['segment']['enum']); self.calls.append(key)
                payload = json.dumps(segment_payload(complete_response(self.captured['snapshot']), key, self.captured['snapshot'].snapshot_id))
                fire({'A': 'after_A', 'B': 'after_B', 'C': 'during_C'}[key]); return SimpleNamespace(content=payload, model=MODEL, raw_response={}, response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat)
        original = AIAnalysisSnapshotService.save
        def save(inner, *a, **k): fire('before_persist'); return original(inner, *a, **k)
        env = {**SEG_ENV, 'PORTFOLIO_AI_RUNTIME_DIR': self.runtime, 'ONEMIN_AI_MODEL': MODEL, **(extra_env or {})}
        with patch.dict('os.environ', env), patch.object(AIAnalysisSnapshotService, 'save', save):
            return execute_manual_analysis(self.rows, self.metrics, 'Comprehensive Portfolio Review', MODEL, '', service=self.service,
                client_factory=factory, research_collector=SimpleNamespace(enabled=False, collect=collect), portfolio_db_path=self.db, hd_historical_context={},
                external_context={}, enhanced=True, adjustments=False, state=AIAnalysisState(result_markdown=PREVIOUS))

    def history_count(self):
        return len(self.service.history_options())      # 0 until a publication archives the legacy singleton and adds the new assessment


class OrdinaryMarketRefresh(Base):
    def assert_published(self, state, hooks_fired=1):
        self.assertFalse(state.error_message, state.error_detail); self.assertEqual(self.calls, ['A', 'B', 'C']); self.assertEqual(len(self.fired), hooks_fired)
        saved = self.service.load(); self.assertNotIn(PREVIOUS, saved.result_markdown); self.assertIn('# Enhanced portfolio assessment', saved.result_markdown)
        self.assertEqual(self.history_count(), 2)       # the previous report plus exactly one new assessment
        self.assertEqual(state.integrated_result['snapshot_id'], self.captured['snapshot'].snapshot_id)
        return saved

    def test_baseline_without_any_refresh(self):
        self.assert_published(self.run_workflow(), 0)

    def test_refresh_at_every_stage_completes_all_segments_and_publishes_one_assessment(self):
        for hook in HOOKS:
            with self.subTest(hook=hook):
                self.tearDown(); self.setUp()
                state = self.run_workflow(self.refresh, hook); saved = self.assert_published(state)
                # calculations stay tied to the immutable snapshot taken before any refresh
                snap = self.captured['snapshot']; self.assertEqual(snap.inputs[0]['current_price'], 100)
                self.assertEqual(saved.metadata['snapshot_id'], snap.snapshot_id)

    def test_repeated_refreshes_at_every_stage(self):
        def many(): self.refresh(); self.refresh(); self.refresh()
        for hook in HOOKS:
            with self.subTest(hook=hook):
                self.tearDown(); self.setUp(); self.assert_published(self.run_workflow(many, hook), 3)

    def test_saved_assessment_reports_market_movement_not_outdated(self):
        from portfolio_snapshot import freshness
        from nicegui_app.services.integrated_ai import prepare_snapshot
        self.run_workflow(self.refresh, 'after_B')
        saved = self.service.load()
        current = prepare_snapshot(self.rows, self.metrics, 'Comprehensive Portfolio Review', MODEL, '', portfolio_db_path=self.db, hd_historical_context={}, external_context={},
                                   analysis_configuration=saved.metadata.get('analysis_configuration'))
        self.assertEqual(freshness(saved.metadata, current), 'market_movement')

    def test_saved_assessment_becomes_outdated_after_a_later_material_change(self):
        from portfolio_snapshot import freshness
        from nicegui_app.services.integrated_ai import prepare_snapshot
        self.run_workflow(self.refresh, 'after_B'); self.change_shares(); saved = self.service.load()
        current = prepare_snapshot(self.rows, self.metrics, 'Comprehensive Portfolio Review', MODEL, '', portfolio_db_path=self.db, hd_historical_context={}, external_context={},
                                   analysis_configuration=saved.metadata.get('analysis_configuration'))
        self.assertEqual(freshness(saved.metadata, current), 'outdated')

    def test_stored_revision_ignores_prices_and_timestamps_but_not_material_fields(self):
        from portfolio_snapshot import stored_holding_revision as rev
        before_material, before_full = rev(self.db, material=True), rev(self.db)
        self.refresh()
        self.assertEqual(rev(self.db, material=True), before_material); self.assertNotEqual(rev(self.db), before_full)
        for change in (self.change_shares, self.change_cost, self.change_dividend, self.change_contribution, self.change_special, self.add_holding):
            with self.subTest(change=change.__name__):
                before = rev(self.db, material=True); change(); self.assertNotEqual(rev(self.db, material=True), before)


class MaterialChangeStops(Base):
    CHANGES = ('change_shares', 'change_cost', 'change_dividend', 'change_contribution', 'change_special', 'add_holding', 'remove_holding', 'change_profile',
               'db_only_shares', 'memory_only_shares')

    def assert_nothing_published(self, state, expected_calls):
        self.assertTrue(state.error_message); self.assertEqual(self.calls, expected_calls)
        self.assertEqual(self.service.load().result_markdown, PREVIOUS); self.assertLessEqual(self.history_count(), 1)   # at most the one-time archive copy of the previous report

    def test_material_change_between_segments_stops_spending(self):
        for name in self.CHANGES:
            for hook, calls in (('after_A', ['A']), ('after_B', ['A', 'B'])):
                with self.subTest(change=name, hook=hook):
                    self.tearDown(); self.setUp(); state = self.run_workflow(getattr(self, name), hook); self.assert_nothing_published(state, calls)

    def test_material_change_during_last_segment_or_before_persistence_prevents_publication(self):
        for name in self.CHANGES:
            for hook in ('during_C', 'before_persist'):
                with self.subTest(change=name, hook=hook):
                    self.tearDown(); self.setUp(); state = self.run_workflow(getattr(self, name), hook); self.assert_nothing_published(state, ['A', 'B', 'C'])

    def test_refresh_plus_material_change_still_blocks(self):
        def both(): self.refresh(); self.change_shares()
        for hook, calls in (('after_A', ['A']), ('after_B', ['A', 'B']), ('before_persist', ['A', 'B', 'C'])):
            with self.subTest(hook=hook):
                self.tearDown(); self.setUp(); self.assert_nothing_published(self.run_workflow(both, hook), calls)


class SectorEvidenceExpiry(Base):
    def test_sector_evidence_expiring_mid_run_does_not_change_the_immutable_snapshot_or_corrupt_publication(self):
        # Sector receipts only affect eligibility at snapshot preparation; expiry during execution must neither stop a run on the admitted snapshot nor
        # let a differently-evidenced snapshot be published.
        import fund_exposure_policy as F
        from datetime import datetime, timedelta, timezone
        base = datetime(2026, 12, 23, 19, 0, tzinfo=timezone.utc)
        calls = []
        def clock():                                    # first reading is admission; every later reading is two hours on (receipts last one hour)
            calls.append(1); return base if len(calls) == 1 else base + timedelta(hours=2)
        with patch.object(F, 'utc_now', side_effect=clock):
            state = self.run_workflow()
        self.assertGreater(len(calls), 1)
        self.assertFalse(state.error_message, state.error_detail); self.assertEqual(self.calls, ['A', 'B', 'C'])
        saved = self.service.load(); self.assertEqual(saved.metadata['snapshot_id'], self.captured['snapshot'].snapshot_id); self.assertEqual(self.history_count(), 2)


if __name__ == '__main__':
    unittest.main()
