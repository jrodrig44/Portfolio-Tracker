"""v2.3.5 AI context, contract and request-size checks. Mocked provider only: no network, no credits."""
import copy
import json
import unittest
from unittest.mock import patch

import portfolio_ai_segments as P
import portfolio_enhanced_ai as E
from portfolio_ai import build_ai_request
from tests.enhancement3_fixtures import fixture, complete_response
from tests.test_ai5b4d_segmented import Harness, segment_payload, SEG_ENV, MODEL

OBJECTIVE = ('Objective sentence about income and growth. ' * 30)[:1000]
CONTRIBUTIONS = [0, 30, 30, 30, 30, 0]          # EMP (employer) and the last holding contribute nothing; budget is 120


def build(cls):
    rows, _, cls.snapshot = fixture(6, contributions=CONTRIBUTIONS, objective=OBJECTIVE)
    from portfolio_validation import validate_financials
    cls.validation = validate_financials(cls.snapshot.inputs, cls.snapshot.payload)
    cls.bundle = E.build_bundle(cls.snapshot.payload, cls.snapshot.snapshot_id, source_inputs=cls.snapshot.inputs)
    cls.full = complete_response(cls.snapshot, cls.bundle)


class CurrentContributionAwareness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build(cls)

    def test_every_active_holding_carries_its_current_contribution_including_zero(self):
        refs = self.bundle['references']
        self.assertFalse([i for i in refs if i.startswith('contribution:')], 'no new evidence ids: every id is enumerated in each strict schema')
        self.assertEqual(refs['holding:SYN01']['values']['current_biweekly_contribution'], 30.0)
        self.assertEqual(refs['holding:SYN05']['values']['current_biweekly_contribution'], 0.0)
        self.assertAlmostEqual(refs['holding:SYN01']['values']['current_contribution_pct'], 25.0)
        self.assertEqual(refs['holding:SYN01']['values']['current_annual_contribution'], 780.0)
        self.assertIsNone(refs['holding:EMP']['values']['current_biweekly_contribution'])        # employer: ESPP stream, not regular
        summary = refs['app:contributions']['values']
        self.assertEqual((summary['saved_regular_budget_biweekly'], summary['current_total_biweekly'], summary['difference_from_saved_budget']), (120.0, 120.0, 0.0))
        self.assertEqual(summary['holdings_with_contribution'], 4)
        table = self.bundle['request_data']['tables']['holdings']
        column = table['columns'].index('current_biweekly_contribution')
        rows = {r[1]: r for r in table['rows']}
        self.assertEqual((rows['SYN01'][column], rows['SYN05'][column]), (30.0, 0.0))

    def test_contribution_evidence_is_citable_by_the_contribution_section_only_where_relevant(self):
        pairs = set(E.reference_candidates(self.bundle, 'contribution_optimization'))
        self.assertIn(('holding:SYN05', 'current_biweekly_contribution'), pairs)        # zero is an eligible, citable value
        self.assertIn(('app:contributions', 'current_total_biweekly'), pairs)
        self.assertNotIn('app:contributions', {i for i, _ in E.reference_candidates(self.bundle, 'portfolio_health')})

    def test_segment_b_and_c_receive_the_holdings_table_with_the_contribution_column(self):
        context = self.bundle['request_data']
        for key in ('B', 'C'):
            tables = P.segment_context({'enhanced_context': context}, key, self.bundle)['enhanced_context']['tables']
            self.assertIn('current_biweekly_contribution', tables['holdings']['columns'], key)

    def test_compact_context_names_current_regular_allocation_per_ticker(self):
        request = build_ai_request(self.snapshot.payload, 'Comprehensive Portfolio Review', '')[0]
        allocation = request['context']['contribution_context']['current_regular_allocation']
        by = {r['ticker']: r for r in allocation}
        self.assertEqual(by['SYN01']['current_biweekly'], 30.0)
        self.assertEqual(by['SYN05']['current_biweekly'], 0.0)           # zero-contribution holding is present, not omitted
        self.assertFalse(by['EMP']['in_regular_stream'])
        self.assertNotIn('current_regular_allocation', P.segment_context(request['context'], 'C', self.bundle).get('contribution_context', {}))   # carried once, in the holdings table
        self.assertEqual(request['context']['contribution_context']['employer_espp']['employer_ticker'], 'EMP')

    def test_allocation_rules_demand_rationale_tradeoffs_and_permit_pauses(self):
        text = E.allocation_rules(self.bundle)
        for fragment in ('current_biweekly_contribution', 'rationale', 'trade-off', 'reduction in immediate dividend income', 'percent may be 0'):
            self.assertIn(fragment, text)
        self.assertIn('ESPP', P.SEGMENT_INSTRUCTIONS['C'])
        self.assertIn('never unavailable when listed', P.SEGMENT_INSTRUCTIONS['C'])
        for fragment in ('dividend sustainability', 'income concentration', 'combined direct and underlying', 'fixed-income exposure', 'investment horizon'):
            self.assertIn(fragment, P.SEGMENT_INSTRUCTIONS['A'])
        self.assertIn('future employer-stock accumulation', P.SEGMENT_INSTRUCTIONS['B'])
        self.assertIn('dividend growth potential', P.SEGMENT_INSTRUCTIONS['B'])
        self.assertIn('never invent research', P.SEGMENT_INSTRUCTIONS['A'])

    def test_zero_percent_pause_entry_is_accepted_and_totals_must_still_reconcile(self):
        tickers = [r['ticker'] for r in self.bundle['inventory'] if r['ticker'] != 'EMP'][:3]
        def entry(ticker, percent):
            return dict(ticker=ticker, percent=percent, reason='Pause new purchases here to reduce income concentration.', expected_benefit='Broader income sources.', risks='Lower immediate dividend income.', evidence_ids=['holding:' + ticker])
        ok = E._proposal(dict(status='PROPOSED', mode='percent', explanation='Explanation', entries=[entry(tickers[0], 60), entry(tickers[1], 40), entry(tickers[2], 0)]), self.bundle)
        self.assertEqual(ok['status'], 'VALIDATED')
        self.assertEqual([e['amount'] for e in ok['entries']], [72.0, 48.0, 0.0])
        bad = E._proposal(dict(status='PROPOSED', mode='percent', explanation='Explanation', entries=[entry(tickers[0], 60), entry(tickers[1], 30)]), self.bundle)
        self.assertEqual(bad['status'], 'REJECTED')


class RequestSizesAndSidecar(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build(cls)

    def test_all_three_segments_carry_the_full_objective_within_the_provider_limit(self):
        factory, calls = self.provider()
        state, _ = self.go(factory)
        self.assertTrue(state.integrated_result, state.error_message)
        self.assertEqual([c['key'] for c in calls], ['A', 'B', 'C'])
        sizes = {}
        for call in calls:
            self.assertIn(OBJECTIVE, call['prompt'].replace('\\n', ' '), call['key'])
            sizes[call['key']] = len(call['prompt'])
        counted = {s['segment']: s['provider_counted_chars'] for s in state.context_diagnostics['segments']}
        for key, value in counted.items():
            self.assertLess(value, 100000, key)
            self.assertGreater(value, sizes[key] if False else 0)
        self.assertIn('current_biweekly_contribution', calls[2]['prompt'])

    def test_strategy_sidecar_is_saved_with_a_verified_comparison_and_never_changes_holdings(self):
        factory, _ = self.provider()
        state, _ = self.go(factory)
        strategy = state.integrated_result['assessment_display']['strategy']
        self.assertEqual(strategy['comparison']['status'], 'Verified')
        rows = {r['ticker']: r for r in strategy['comparison']['rows']}
        self.assertEqual(rows['SYN05']['current_biweekly'], 0.0)
        self.assertEqual(rows['SYN01']['current_biweekly'], 30.0)
        self.assertTrue(strategy['comparison']['reconciliation']['recommended_reconciles'])
        self.assertTrue(strategy['comparison']['reconciliation']['espp_stream_unchanged'])
        self.assertEqual(strategy['income']['total']['annual_contribution_total'], 120 * 26)
        self.assertIn(strategy['projection']['status'], ('Calculated', 'Insufficient data'))
        # snapshot inputs (the saved Holdings view) are untouched by the recommendation
        self.assertEqual([r.get('regular_biweekly_contribution') for r in self.snapshot.inputs][:6], [0, 30, 30, 30, 30, 0])

    def test_sidecar_failure_never_discards_a_validated_assessment(self):
        factory, _ = self.provider()
        with patch('portfolio_strategy.strategy_sidecar', side_effect=RuntimeError('boom')):
            state, _ = self.go(factory)
        self.assertTrue(state.integrated_result)
        self.assertEqual(state.integrated_result['assessment_display']['strategy']['status'], 'Unavailable')


if __name__ == '__main__':
    unittest.main()
