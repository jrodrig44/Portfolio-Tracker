"""Phase 5B.4E.2A: a regenerated retrieval receipt is not a material portfolio change.

Offline only: no network, no provider, no credits. Every real change must still refuse continuation."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import portfolio_ai_acceptance as A
import portfolio_ai_segments as P
import portfolio_snapshot as PS
from portfolio_snapshot import capture_snapshot, freshness, comparison_fingerprints, verified_comparison, SnapshotReconstructionError
from portfolio_ai import run_ai_analysis
from portfolio_enhanced_ai import build_bundle
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture, complete_response
from tests.test_ai5b4d_segmented import Harness, MODEL

T0 = '2026-12-01T10:00:00+00:00'
T1 = '2026-12-01T11:30:00+00:00'
ELIGIBILITY = lambda stamp, state='current': {'evaluated_at': stamp, 'policy': 'ttl', 'source_status': {'FUND': {
    'eligibility': state, 'retrieved_at': stamp, 'ttl_seconds': 3600, 'independently_verified': False, 'weight_unit': 'fraction'}}}


def build(count=3, stamp=T0, eligibility='current'):
    rows, _, base = fixture(count)
    for row in rows:
        row.update(dividend_retrieved_at=stamp, dividend_mode='automatic', dividend_source='Yahoo Finance distribution history',
                   dividend_method='trailing', dividend_status='available', dividend_basis='trailing')
    payload = copy.deepcopy(base.payload); payload['fund_exposure_eligibility'] = ELIGIBILITY(stamp, eligibility)
    config = json.loads(base.configuration_json)
    return rows, payload, config


def snap(rows, payload, config): return capture_snapshot(rows, payload, config)


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.rows, self.payload, self.config = build()
        self.stored = snap(self.rows, self.payload, self.config)

    def current(self, mutate_rows=None, mutate_payload=None, stamp=T1, eligibility='current'):
        rows = copy.deepcopy(self.rows); payload = copy.deepcopy(self.payload); config = copy.deepcopy(self.config)
        for row in rows: row['dividend_retrieved_at'] = stamp
        payload['fund_exposure_eligibility'] = ELIGIBILITY(stamp, eligibility)
        if mutate_rows: mutate_rows(rows)
        if mutate_payload: mutate_payload(payload)
        return snap(rows, payload, config)

    def saved(self, snapshot):
        full, material = verified_comparison(snapshot)
        return dict(fingerprint=snapshot.fingerprint, material_fingerprint=snapshot.material_fingerprint, comparison_version=PS.COMPARISON_VERSION,
                    comparison_material_fingerprint=material, comparison_fingerprint=full)


class RestartEquivalence(Fixtures):
    def test_original_algorithm_is_unchanged_so_the_retrieval_receipt_was_the_whole_false_difference(self):
        restarted = self.current()
        self.assertNotEqual(self.stored.material_fingerprint, restarted.material_fingerprint)                  # the version 1 value still sees it
        self.assertEqual(freshness(dict(fingerprint=self.stored.fingerprint, material_fingerprint=self.stored.material_fingerprint), restarted), 'outdated')

    def test_identical_data_after_restart_is_current(self):
        self.assertEqual(freshness(self.saved(self.stored), self.current()), 'current')

    def test_retrieval_timestamp_alone_does_not_invalidate(self):
        only = self.current(mutate_payload=lambda p: p.__setitem__('fund_exposure_eligibility', ELIGIBILITY(T0)))
        self.assertEqual(freshness(self.saved(self.stored), only), 'current')

    def test_evaluation_timestamp_alone_does_not_invalidate(self):
        rows = copy.deepcopy(self.rows); payload = copy.deepcopy(self.payload)
        payload['fund_exposure_eligibility']['evaluated_at'] = '2026-12-02T00:00:00+00:00'
        self.assertEqual(freshness(self.saved(self.stored), snap(rows, payload, self.config)), 'current')

    def test_only_the_named_receipt_is_normalized_not_arbitrary_timestamp_fields(self):
        rows = copy.deepcopy(self.rows); rows[0]['dividend_retrieved_at'] = T1
        self.assertEqual(comparison_fingerprints(snap(rows, self.payload, self.config)), comparison_fingerprints(self.stored))
        self.assertEqual(PS.REGENERATED_INPUT_FIELDS, frozenset({'dividend_retrieved_at'}))
        payload = copy.deepcopy(self.payload); payload['investor_profile'] = dict(payload.get('investor_profile', {}), reviewed_on='2026-12-09')
        self.assertNotEqual(comparison_fingerprints(snap(self.rows, payload, self.config))[1], comparison_fingerprints(self.stored)[1])

    def test_market_movement_keeps_its_existing_treatment(self):
        moved = self.current(mutate_rows=lambda rows: rows[0].update(current_price=rows[0]['current_price'] + 5))
        self.assertEqual(freshness(self.saved(self.stored), moved), 'market_movement')

    def test_legacy_saved_assessments_without_comparison_fields_behave_as_before(self):
        saved = dict(fingerprint=self.stored.fingerprint, material_fingerprint=self.stored.material_fingerprint)
        self.assertEqual(freshness(saved, self.stored), 'current')
        self.assertEqual(freshness(saved, self.current(mutate_rows=lambda r: r[0].update(shares=99))), 'outdated')
        self.assertEqual(freshness({}, self.stored), 'unknown')


class MaterialChangesStillRefuse(Fixtures):
    def refused(self, **kw):
        self.assertEqual(freshness(self.saved(self.stored), self.current(**kw)), 'outdated')

    def test_holdings_and_inventory(self):
        self.refused(mutate_rows=lambda r: r.pop())
        self.refused(mutate_rows=lambda r: r.append(dict(r[0], ticker='NEWX')))
        self.refused(mutate_rows=lambda r: r[1].update(ticker='RENAMED'))

    def test_shares_cost_basis_and_dividend_amounts(self):
        self.refused(mutate_rows=lambda r: r[0].update(shares=r[0]['shares'] + 1))
        self.refused(mutate_rows=lambda r: r[0].update(amount_invested=r[0]['amount_invested'] + 1))
        self.refused(mutate_rows=lambda r: r[0].update(annual_div_per_share=r[0]['annual_div_per_share'] + 0.5))
        self.refused(mutate_rows=lambda r: r[0].update(effective_annual_div_per_share=1.25))

    def test_dividend_source_mode_method_status_basis_and_override(self):
        for field, value in (('dividend_source', 'Manual override'), ('dividend_mode', 'manual'), ('dividend_method', 'forward'),
                             ('dividend_status', 'stale'), ('dividend_basis', 'forward')):
            with self.subTest(field=field): self.refused(mutate_rows=lambda r, f=field, v=value: r[0].update({f: v}))

    def test_a_refreshed_receipt_cannot_launder_stale_evidence(self):
        # A newer receipt with a stale/missing dividend status (the application sets it from the receipt's age) is still refused.
        self.refused(mutate_rows=lambda r: [row.update(dividend_status='stale') for row in r], stamp=T1)
        self.refused(mutate_rows=lambda r: [row.update(dividend_status='missing', annual_div_per_share=None) for row in r])

    def test_investor_profile_horizon_contribution_and_espp(self):
        for key, value in (('risk_tolerance', 'Aggressive'), ('investment_horizon_years', 3), ('regular_biweekly_contribution', 999), ('espp_biweekly_contribution', 1),
                           ('espp_discount_pct', 15), ('employer_stock_ticker', 'OTHER')):
            with self.subTest(key=key):
                self.refused(mutate_payload=lambda p, k=key, v=value: p.setdefault('investor_profile', {}).__setitem__(k, v))
        self.refused(mutate_rows=lambda r: r[0].update(espp_biweekly_contribution=77))

    def test_fund_exposure_eligibility_and_coverage(self):
        self.refused(eligibility='expired')
        self.refused(mutate_payload=lambda p: p['fund_exposure_eligibility']['source_status']['FUND'].update(ttl_seconds=60))
        self.refused(mutate_payload=lambda p: p['fund_exposure_eligibility']['source_status']['FUND'].update(independently_verified=True))
        self.refused(mutate_payload=lambda p: p['fund_exposure_eligibility']['source_status'].pop('FUND'))

    def test_historical_research_assumptions_and_transactions(self):
        self.refused(mutate_payload=lambda p: p.__setitem__('export_assumptions', dict(p.get('export_assumptions', {}), growth=0.99)))
        self.refused(mutate_payload=lambda p: p.__setitem__('supplemental_investment_intelligence', [{'ticker': 'SYN01', 'rating': 'changed'}]))
        self.refused(mutate_payload=lambda p: p.__setitem__('transaction_summary', {'count': 99}))
        self.refused(mutate_payload=lambda p: p.__setitem__('validation_context', dict(p.get('validation_context', {}), extra='x')))


class StoredSnapshotContinuation(Fixtures):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.clock = [50_000.0]
        self.store = A.SnapshotStore(Path(self.tmp.name), clock=lambda: self.clock[0])
        A.apply_snapshot_policy(self.stored, A.controlled_plan(authorized=('A',)), self.store)
        self.plan = A.AcceptancePlan(('B',), self.stored.snapshot_id)

    def digest(self): return hashlib.sha256(self.store._path(self.stored.snapshot_id).read_bytes()).hexdigest()

    def test_unchanged_portfolio_after_restart_returns_the_original_immutable_snapshot(self):
        before = self.digest()
        again = A.apply_snapshot_policy(self.current(), self.plan, A.SnapshotStore(Path(self.tmp.name), clock=lambda: self.clock[0]))
        self.assertEqual(again.snapshot_id, self.stored.snapshot_id)
        self.assertEqual((again.fingerprint, again.material_fingerprint), (self.stored.fingerprint, self.stored.material_fingerprint))   # original binding values
        self.assertEqual(again.payload_json, self.stored.payload_json); self.assertEqual(self.digest(), before)                            # byte-identical file

    def test_every_material_change_refuses_through_the_real_gate(self):
        cases = {'shares': dict(mutate_rows=lambda r: r[0].update(shares=11)), 'cost': dict(mutate_rows=lambda r: r[0].update(amount_invested=1)),
                 'dividend': dict(mutate_rows=lambda r: r[0].update(annual_div_per_share=9)), 'source': dict(mutate_rows=lambda r: r[0].update(dividend_source='Manual override')),
                 'profile': dict(mutate_payload=lambda p: p.setdefault('investor_profile', {}).__setitem__('risk_tolerance', 'Aggressive')),
                 'espp': dict(mutate_rows=lambda r: r[0].update(espp_biweekly_contribution=1)), 'exposure': dict(eligibility='expired')}
        before = self.digest()
        for name, change in cases.items():
            with self.subTest(change=name), self.assertRaises(A.AcceptancePlanError) as ctx: A.apply_snapshot_policy(self.current(**change), self.plan, self.store)
            self.assertIn('outdated', str(ctx.exception))
        self.assertEqual(self.digest(), before)

    def test_market_movement_is_still_allowed(self):
        moved = self.current(mutate_rows=lambda r: r[0].update(current_price=r[0]['current_price'] + 5))
        self.assertEqual(A.apply_snapshot_policy(moved, self.plan, self.store).snapshot_id, self.stored.snapshot_id)

    def test_expired_missing_and_corrupt_records_remain_rejected(self):
        self.clock[0] += A.SNAPSHOT_TTL_SECONDS + 1
        with self.assertRaises(A.AcceptancePlanError): A.apply_snapshot_policy(self.current(), self.plan, self.store)
        self.clock[0] -= A.SNAPSHOT_TTL_SECONDS + 1
        path = self.store._path(self.stored.snapshot_id); good = path.read_text()
        path.write_text('{broken')
        with self.assertRaises(A.AcceptancePlanError): A.apply_snapshot_policy(self.current(), self.plan, self.store)
        record = json.loads(good); record['snapshot']['inputs_json'] = record['snapshot']['inputs_json'].replace('800', '801', 1); path.write_text(json.dumps(record))
        with self.assertRaises(A.AcceptancePlanError): A.apply_snapshot_policy(self.current(), self.plan, self.store)
        path.write_text(good); self.assertEqual(A.apply_snapshot_policy(self.current(), self.plan, self.store).snapshot_id, self.stored.snapshot_id)

    def test_data_that_does_not_reproduce_its_recorded_fingerprints_fails_closed(self):
        # A record whose digest is valid (re-signed) but whose data no longer reproduces the recorded fingerprints.
        path = self.store._path(self.stored.snapshot_id); record = json.loads(path.read_text())
        record['snapshot']['inputs_json'] = record['snapshot']['inputs_json'].replace('"shares":10', '"shares":11', 1)
        record['digest'] = A._digest(record); path.write_text(json.dumps(record))
        with self.assertRaises(A.AcceptancePlanError) as ctx: A.apply_snapshot_policy(self.current(), self.plan, self.store)
        self.assertIn('cannot be reliably compared', str(ctx.exception))
        with self.assertRaises(SnapshotReconstructionError): verified_comparison(self.store.load(self.stored.snapshot_id))
        broken = PS.FinancialSnapshot(**{**self.stored.__dict__, 'payload_json': '{not json'})
        with self.assertRaises(SnapshotReconstructionError): verified_comparison(broken)
        self.assertEqual(freshness(self.saved(self.stored), broken), 'unknown')

    def test_no_snapshot_identifier_or_value_is_hardcoded(self):
        source = Path(PS.__file__).read_text(encoding='utf-8') + Path(A.__file__).read_text(encoding='utf-8')
        self.assertNotIn('324ce30b', source)


class ContinuationThroughTheWorkflow(Harness, unittest.TestCase):
    """A checkpointed, then a 'restart' with regenerated receipts, then B, then C: the real run_ai_analysis path with a mocked provider."""
    @classmethod
    def setUpClass(cls):
        rows, _, base = fixture(11)
        for row in rows: row.update(dividend_retrieved_at=T0, dividend_mode='automatic', dividend_source='Yahoo Finance distribution history', dividend_status='available', dividend_basis='trailing')
        payload = copy.deepcopy(base.payload); payload['fund_exposure_eligibility'] = ELIGIBILITY(T0)
        cls.rows, cls.payload, cls.config = rows, payload, json.loads(base.configuration_json)
        cls.snapshot = capture_snapshot(rows, payload, cls.config)
        cls.validation = validate_financials(cls.snapshot.inputs, cls.snapshot.payload)
        cls.bundle = build_bundle(cls.snapshot.payload, cls.snapshot.snapshot_id); cls.full = complete_response(cls.snapshot, cls.bundle)

    def restarted(self):
        rows = copy.deepcopy(self.rows)
        for row in rows: row['dividend_retrieved_at'] = T1
        payload = copy.deepcopy(self.payload); payload['fund_exposure_eligibility'] = ELIGIBILITY(T1)
        return capture_snapshot(rows, payload, self.config)

    def test_a_then_restart_then_b_then_c_reaches_publication_with_a_never_regenerated(self):
        store = A.SnapshotStore(Path(self.tmp.name) / 'acceptance'); A.apply_snapshot_policy(self.snapshot, A.controlled_plan(authorized=('A',)), store)
        factory, calls_a = self.provider(); state_a, _ = self.go(factory, authorized_segments=('A',))
        self.assertEqual([c['key'] for c in calls_a], ['A']); self.assertEqual(state_a.context_diagnostics['stop_type'], 'authorization_stop')
        files = {p.name: p.read_bytes() for p in Path(self.tmp.name).rglob('*.json')}
        for authorized, expect in ((('B',), ['B']), (('C',), ['C'])):
            current = self.restarted(); self.assertEqual(freshness(dict(material_fingerprint=self.snapshot.material_fingerprint, fingerprint=self.snapshot.fingerprint), current), 'outdated')
            stored = A.apply_snapshot_policy(current, A.AcceptancePlan(authorized, self.snapshot.snapshot_id), store)      # the corrected gate
            self.assertEqual(stored.snapshot_id, self.snapshot.snapshot_id)
            factory, calls = self.provider()
            state, _ = self.go(factory, authorized_segments=authorized)
            self.assertEqual([c['key'] for c in calls], expect)
            if authorized == ('B',):
                self.assertEqual(state.context_diagnostics['stop_type'], 'authorization_stop')
                plan = {r['segment']: r for r in state.context_diagnostics['segments']}
                self.assertEqual(plan['A']['status'], 'checkpoint_reused'); self.assertEqual(plan['A']['completion_allowance'], 4500)
        self.assertFalse(state.error_message, state.error_message); self.assertTrue(state.integrated_result)
        for name, content in files.items(): self.assertEqual({q.name: q.read_bytes() for q in Path(self.tmp.name).rglob('*.json')}[name], content) if name.endswith('.A.json') else None
        meta = state.integrated_result
        self.assertEqual((meta['fingerprint'], meta['material_fingerprint']), (self.snapshot.fingerprint, self.snapshot.material_fingerprint))
        self.assertEqual(meta['comparison_version'], PS.COMPARISON_VERSION)
        # Final publication freshness: the saved result is current against a later restart and outdated against a real change.
        self.assertEqual(freshness(meta, self.restarted()), 'current')
        changed = copy.deepcopy(self.rows); changed[0]['shares'] += 1
        self.assertEqual(freshness(meta, capture_snapshot(changed, self.payload, self.config)), 'outdated')

    def test_consumed_admissions_cannot_be_reused_after_a_corrected_continuation(self):
        factory, _ = self.provider(); self.go(factory, authorized_segments=('A',))
        ledger = P.AdmissionLedger(Path(self.tmp.name) / 'admissions')
        self.assertEqual(ledger.submitted(self.snapshot.snapshot_id), ['A'])
        factory, calls = self.provider(); state, _ = self.go(factory, authorized_segments=('A',))
        self.assertEqual(calls, []); self.assertEqual(state.context_diagnostics['provider_failure_category'], 'admission_refused')


if __name__ == '__main__': unittest.main()
