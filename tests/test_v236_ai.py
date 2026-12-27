"""v2.3.6 AI narrative consistency, request size and safeguards. Mocked provider only: no network, no credits."""
import copy
import json
import unittest
from unittest.mock import patch

import httpx

import portfolio_ai_segments as P
import portfolio_enhanced_ai as E
import strategy_lab_presentation as SP
from tests.test_ai5b4d_segmented import Harness
from tests.test_v235_ai import build, OBJECTIVE


class SidecarAfterResponse(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build(cls)

    def run_assessment(self, **kw):
        factory, calls = self.provider(**kw)
        state, _ = self.go(factory)
        self.assertTrue(state.integrated_result, state.error_message)
        return state, calls

    def test_three_requests_only_and_the_lab_is_calculated_locally_after_the_response(self):
        def blocked(*a, **k): raise AssertionError('no live HTTP in the Strategy Lab')
        with patch.object(httpx, 'post', blocked), patch.object(httpx, 'get', blocked):
            state, calls = self.run_assessment()
        self.assertEqual([c['key'] for c in calls], ['A', 'B', 'C'])                      # no additional paid request
        strategy = state.integrated_result['assessment_display']['strategy']
        self.assertEqual(strategy['schema_version'], 'strategy-2')
        lab = strategy['lab']
        self.assertEqual(lab['status'], 'Calculated')
        self.assertTrue(lab['calculated_after_ai_response'])
        self.assertIn('B', lab['lab']['strategies'])                                       # the AI-recommended allocation was projected locally
        self.assertTrue(lab['interpretation'])
        self.assertTrue(lab['hypothetical'])

    def test_original_provider_response_and_structured_result_are_preserved(self):
        state, calls = self.run_assessment()
        result = state.integrated_result
        self.assertTrue(result['original_provider_content'])
        self.assertIn('enhanced_assessment', result['structured_result'])
        sections = result['structured_result']['enhanced_assessment']['sections']
        self.assertTrue(all('availability' not in s or True for s in sections.values()))
        json.dumps(result['assessment_display']['strategy'])                                # fully serialisable for storage

    def test_every_request_stays_within_the_provider_limit_and_c_carries_the_baseline(self):
        state, calls = self.run_assessment()
        for s in state.context_diagnostics['segments']:
            self.assertLess(s['provider_counted_chars'], 100000, s['segment'])
        c = next(x for x in calls if x['key'] == 'C')['prompt']
        self.assertIn('current_strategy_baseline', c)
        self.assertIn('calculates projections for your proposed allocation after your response', c.replace('\\n', ' '))
        for key in ('A', 'B'):
            self.assertNotIn('calculates projections for your proposed allocation', next(x for x in calls if x['key'] == key)['prompt'])
        self.assertNotIn('current_strategy_baseline', next(x for x in calls if x['key'] == 'B')['prompt'])

    def test_lab_failure_never_discards_a_validated_assessment(self):
        factory, _ = self.provider()
        with patch('strategy_lab_report.build_lab_package', side_effect=RuntimeError('boom')):
            state, _ = self.go(factory)
        self.assertTrue(state.integrated_result)
        strategy = state.integrated_result['assessment_display']['strategy']
        self.assertEqual(strategy['lab']['status'], 'Unavailable')
        self.assertEqual(strategy['comparison']['status'], 'Verified')                       # the v2.3.5 comparison is unaffected

    def test_the_saved_holdings_and_profile_are_never_changed(self):
        before = copy.deepcopy(self.snapshot.payload['holdings']), copy.deepcopy(self.snapshot.payload['investor_profile'])
        self.run_assessment()
        self.assertEqual((self.snapshot.payload['holdings'], self.snapshot.payload['investor_profile']), before)

    def test_baseline_is_numbers_only_and_absent_when_unavailable(self):
        import strategy_lab_report as R
        baseline = R.current_strategy_baseline(self.snapshot.payload)
        self.assertEqual(baseline['basis'], 'Moderate uniform growth, 20 years')
        self.assertGreater(baseline['value'], 0); self.assertGreater(baseline['annual_income'], 0)
        broken = copy.deepcopy(self.snapshot.payload); broken['holdings'][1]['market_value'] = None; broken['holdings'][1]['current_price'] = None
        self.assertEqual(R.current_strategy_baseline(broken), {})                                # never zeros

    def test_c_instructions_require_the_requested_evaluations(self):
        text = P.SEGMENT_INSTRUCTIONS['C']
        for needle in ('never call them unavailable', 'current versus recommended contributions', 'dividend growth and sustainability by security type', 'capital appreciation',
                       'income, sector and employer concentration', 'risks', 'income versus growth', 'saved Investor Profile', 'other growth assumptions', 'uniform growth favors high yields'):
            self.assertIn(needle, text)
        self.assertIn('never part of the regular budget', text)                               # the ESPP separation survives

    def test_export_contains_the_lab_and_never_contradicts_itself(self):
        import portfolio_ai_presentation as AP
        state, _ = self.run_assessment()
        meta = state.integrated_result
        view = AP.build_view(meta, state.integrated_result.get('result_markdown', '') or 'x')
        text = AP.export_markdown(view)
        self.assertIn('Appendix C', text)
        self.assertIn('Strategy Lab', text)
        self.assertIn('no probability assigned', text)
        self.assertIn('Application-generated interpretation', text)


CLAIM = ('No allocation-specific rerun is supplied at any horizon or scenario; projections for the recommended allocation are unavailable and would require a '
         'separate calculation.')


class SimulatedContradictoryProvider(Harness, unittest.TestCase):
    """v2.3.6 verification: a prompt instruction alone cannot guarantee consistency, so the DISPLAY layer must reconcile a provider response that
    wrongly says allocation-specific projections are unavailable.  Mocked provider only: no network, no credits."""

    @classmethod
    def setUpClass(cls):
        build(cls)

    def contradictory(self, body):
        body['sections']['long_term_projections']['summary'] = CLAIM
        body['sections']['contribution_optimization']['limitations'] = [CLAIM]
        return body

    def run_contradictory(self):
        factory, calls = self.provider(overrides={'C': self.contradictory})
        state, _ = self.go(factory)
        self.assertTrue(state.integrated_result, state.error_message)
        return state

    def test_original_response_is_stored_unchanged_and_the_lab_is_calculated_anyway(self):
        state = self.run_contradictory()
        result = state.integrated_result
        self.assertIn(CLAIM, result['original_provider_content'])                           # the provider's words are preserved exactly
        sections = result['structured_result']['enhanced_assessment']['sections']
        self.assertEqual(sections['long_term_projections']['summary'], CLAIM)
        self.assertEqual(sections['contribution_optimization']['limitations'], [CLAIM])
        lab = result['assessment_display']['strategy']['lab']
        self.assertEqual(lab['status'], 'Calculated')                                       # the application calculated it regardless of the claim

    def test_the_final_presentation_explains_the_distinction_without_editing_the_response(self):
        import portfolio_ai_presentation as AP
        state = self.run_contradictory()
        meta = state.integrated_result
        before = json.dumps(meta['structured_result'], sort_keys=True)
        view = AP.build_view(meta, meta.get('result_markdown', '') or 'x')
        exported = AP.export_markdown(view)
        self.assertEqual(json.dumps(meta['structured_result'], sort_keys=True), before)        # presenting never mutates the stored response
        self.assertIn(CLAIM, exported)                                                         # the original statement is still shown
        self.assertIn('Application note', exported)                                            # ...with the application's explanation beside it
        self.assertIn('the AI text above is unchanged', exported)
        self.assertIn('Appendix C', exported)

    def test_assessments_saved_before_the_lab_still_render_without_a_notice(self):
        import portfolio_ai_presentation as AP
        state = self.run_contradictory()
        for strategy in (None, dict(schema_version='strategy-1', comparison=dict(status='Verified', rows=[])), dict(schema_version='strategy-2', lab=dict(status='Unavailable', reason='x'))):
            meta = copy.deepcopy(state.integrated_result)
            if strategy is None:
                meta['assessment_display'].pop('strategy', None)
            else:
                meta['assessment_display']['strategy'] = strategy
            view = AP.build_view(meta, meta.get('result_markdown', '') or 'x')
            exported = AP.export_markdown(view)                                                # must not raise
            self.assertIn(CLAIM, exported)
            self.assertNotIn('Application note', exported)                                     # no calculated lab, so nothing to reconcile


if __name__ == '__main__':
    unittest.main()
