"""Phase 5B.1 response-contract regression tests. Synthetic, offline, no private data."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx
import portfolio_enhanced_ai as E
from onemin_ai_client import OneMinAIClient
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import response_template, validate_response
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture, complete_response


def run(data, snapshot, bundle, tickers, *, text=None):
    return validate_response(text if text is not None else json.dumps(data), snapshot.snapshot_id, tickers,
                             enhanced_bundle=bundle, require_enhanced=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.snapshot = fixture(4)
        cls.bundle = E.build_bundle(cls.snapshot.payload, cls.snapshot.snapshot_id)
        cls.tickers = {r['ticker'] for r in cls.bundle['inventory']}

    def setUp(self):
        self.data = complete_response(self.snapshot, self.bundle)
        self.raw = self.data['enhanced_assessment']

    def check(self, data=None, bundle=None, text=None):
        return run(self.data if data is None else data, self.snapshot, bundle or self.bundle, self.tickers, text=text)

    def rejected(self, section=None, **kw):
        with self.assertRaises(ValueError) as ctx:
            self.check(**kw)
        if section: self.assertEqual(getattr(ctx.exception, 'section', None), section)
        return ctx.exception


class PromptSchemaTests(Base):
    def schema_text(self):
        return json.dumps(response_template(self.snapshot.snapshot_id, enhanced=True, schema_bundle=self.bundle))

    def test_schema_has_complete_section_inventory_and_no_example_values(self):
        schema = response_template(self.snapshot.snapshot_id, enhanced=True, schema_bundle=self.bundle)['enhanced_assessment']
        self.assertEqual(list(schema['sections']), list(E.SECTIONS))
        self.assertEqual(len(E.SECTIONS), 15)
        text = self.schema_text()
        for phrase in ('Supported strength', 'Supported concern', 'Interpret the supplied', 'Reason for the complete', 'Evidence-backed consideration'):
            self.assertNotIn(phrase, text)
        for ticker in self.tickers: self.assertNotIn('"' + ticker + '"', text)

    def test_no_misleading_empty_proposed_allocation_or_empty_references(self):
        schema = response_template(self.snapshot.snapshot_id, enhanced=True, schema_bundle=self.bundle)['enhanced_assessment']
        self.assertNotEqual(schema['allocations']['primary'], [])
        self.assertIn('at least one entry', json.dumps(E.type_definitions(self.bundle)) + E.allocation_rules(self.bundle))
        self.assertNotIn('"numerical_references": []', self.schema_text())
        self.assertNotIn('"numerical_references":[]', self.schema_text().replace('[] unless', ''))
        self.assertNotIn('"status": "PROPOSED"', self.schema_text())

    def test_skeleton_never_proposes_or_defaults_classifications(self):
        skeleton = E.template('x')
        self.assertEqual(skeleton['allocations']['primary']['status'], 'UNAVAILABLE')
        self.assertFalse(skeleton['completion'])
        self.assertEqual(skeleton['holdings'], [])

    def test_legacy_template_unchanged(self):
        self.assertEqual(response_template('abc')['schema_version'], '1.4')
        self.assertNotIn('enhanced_assessment', response_template('abc'))

    def test_eligible_index_is_compact_and_non_null(self):
        index = E.eligible_reference_index(self.bundle)
        self.assertLess(len(json.dumps(index)), 9000)
        for identity in ('app:portfolio', 'app:profile'):
            self.assertTrue(set(index['families']['app'][identity]) <= set(self.bundle['references'][identity]['values']))
        requirements = index['section_requirements_min_one_reference_from_id_prefixes']
        self.assertIn('stress_testing', requirements)
        self.assertNotIn('data_quality_limitations', requirements)

    def test_checklist_lists_sections_tickers_and_allocation_rule(self):
        text = E.completion_checklist(self.bundle)
        for name in E.SECTIONS: self.assertIn(name, text)
        for ticker in self.tickers: self.assertIn(ticker, text)
        self.assertIn('at least one entry', text)
        self.assertNotIn('EMP, SYN01', text.split('6.')[1].split('7.')[0])  # employer is not an allocation candidate


class AssembledPromptTests(unittest.TestCase):
    def test_order_checklist_last_and_no_conflicting_legacy_instruction(self):
        _, _, snapshot = fixture(3)
        seen = []
        def factory(**k):
            def chat(**kw):
                seen.append(kw['prompt']); return SimpleNamespace(content='{}', model='m')
            return SimpleNamespace(chat_with_ai=chat)
        state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', 'gpt-4o-mini', '', snapshot=snapshot,
                                validation=validate_financials(snapshot.inputs, snapshot.payload), client_factory=factory, enhanced=True)
        self.assertEqual(len(seen), 1)  # exactly one provider request, no retry after rejection
        self.assertTrue(state.error_message)
        prompt = seen[0]
        self.assertNotIn('Populate the five portfolio_analysis sections', prompt)
        contract = prompt.index('Enhanced interpretation contract:')
        self.assertLess(prompt.index('Captured evidence manifest:'), contract)
        self.assertLess(contract, prompt.index('Field type definitions'))
        self.assertLess(prompt.index('Field type definitions'), prompt.index('Return ONLY JSON matching this template.'))
        self.assertTrue(prompt.rstrip().endswith('first_action_id is a highest-priority action.'))
        self.assertLess(len(prompt), 120_000)
        self.assertEqual(state.context_diagnostics['provider_ai_requests'], 1)


class ValidationTests(Base):
    def test_valid_complete_assessment_and_local_value_resolution(self):
        result = self.check()['enhanced_assessment']
        self.assertEqual(result['coverage']['holding_count'], 4)
        ref = result['sections']['executive_summary']['numerical_references'][0]
        self.assertEqual(ref['value'], self.bundle['references'][ref['evidence_id']]['values'][ref['field']])

    def test_missing_final_section_identified(self):
        del self.raw['sections']['data_quality_limitations']
        error = self.rejected('data_quality_limitations')
        self.assertEqual(error.missing_sections, ['data_quality_limitations'])

    def test_missing_json_closing_delimiter_rejected_not_repaired(self):
        with self.assertRaises(json.JSONDecodeError):
            self.check(text=json.dumps(self.data)[:-1])

    def test_empty_numerical_references_not_sufficient(self):
        for name in E.REFERENCE_REQUIRED:
            with self.subTest(section=name):
                data = copy.deepcopy(self.data)
                row = data['enhanced_assessment']['sections'][name]
                if row['status'] not in ('ANALYZED', 'PARTIAL'): continue
                row['numerical_references'] = []
                with self.assertRaises(ValueError) as ctx: self.check(data=data)
                self.assertEqual(ctx.exception.section, name)

    def test_unavailable_evidence_allows_honest_unreferenced_section(self):
        bundle = copy.deepcopy(self.bundle)
        for key in [k for k in bundle['references'] if k.startswith('history:')]: del bundle['references'][key]
        bundle['availability']['historical_performance'] = 'UNAVAILABLE'
        row = self.raw['sections']['historical_performance']
        row.update(status='UNAVAILABLE', evidence_ids=[], numerical_references=[], limitations=['No contribution-adjusted history is available.'])
        self.assertEqual(self.check(bundle=bundle)['enhanced_assessment']['sections']['historical_performance']['status'], 'UNAVAILABLE')

    def test_reference_irrelevant_to_section_rejected(self):
        row = self.raw['sections']['stress_testing']
        row['evidence_ids'] = sorted({*row['evidence_ids'], 'holding:SYN01'})
        row['numerical_references'] = [dict(evidence_id='holding:SYN01', field='market_value')]
        self.rejected('stress_testing')

    def test_employer_section_cannot_cite_other_holding(self):
        row = self.raw['sections']['employer_espp']
        row['evidence_ids'] = ['holding:SYN01']
        row['numerical_references'] = [dict(evidence_id='holding:SYN01', field='market_value')]
        self.rejected('employer_espp')

    def test_holding_assessment_cannot_cite_another_holding(self):
        self.raw['holdings'][1]['evidence_ids'].append('holding:SYN02' if self.raw['holdings'][1]['ticker'] != 'SYN02' else 'holding:SYN01')
        self.rejected()

    def test_unsupported_numeric_narrative_and_placeholders_rejected(self):
        self.raw['sections']['portfolio_health']['summary'] = 'Health improved by 12 points.'
        self.rejected('portfolio_health')
        self.setUp()
        self.raw['sections']['portfolio_health']['summary'] = 'Interpret the supplied evidence concisely.'
        self.rejected('portfolio_health')
        self.setUp()
        self.raw['sections']['portfolio_health']['summary'] = '<portfolio-specific interpretation, no digits>'
        self.rejected('portfolio_health')

    def test_numeric_contradiction_still_rejected(self):
        self.raw['sections']['executive_summary']['numerical_references'][0]['value'] = 1
        self.rejected()

    def test_legacy_prose_rejected_in_enhanced_response(self):
        self.data['portfolio_analysis']['summary'] = 'Legacy prose.'
        self.rejected()


class AllocationTests(Base):
    def primary(self): return self.raw['allocations']['primary']

    def test_empty_proposed_allocation_with_positive_budget_rejected(self):
        self.primary()['entries'] = []
        self.rejected('contribution_optimization')

    def test_empty_proposed_alternative_rejected(self):
        self.raw['allocations']['alternatives'] = [dict(status='PROPOSED', mode='dollars', explanation='Alternative.', entries=[])]
        self.rejected('contribution_optimization')

    def test_percent_mode_converts_locally_and_reconciles(self):
        entry = self.primary()['entries'][0]
        entry.pop('amount'); entry['percent'] = 100
        self.primary()['mode'] = 'percent'
        result = self.check()['enhanced_assessment']['allocations']['primary']
        self.assertEqual(result['status'], 'VALIDATED')
        self.assertEqual(result['entries'][0]['amount'], 120.0)

    def test_percent_not_summing_to_hundred_rejected_without_redistribution(self):
        entry = self.primary()['entries'][0]
        entry.pop('amount'); entry['percent'] = 60
        self.primary()['mode'] = 'percent'
        result = self.check()['enhanced_assessment']['allocations']['primary']
        self.assertEqual(result['status'], 'REJECTED'); self.assertEqual(result['entries'], [])

    def test_employer_unknown_duplicate_negative_and_unreconciled_rejected(self):
        base = self.primary()['entries'][0]
        cases = {'employer': dict(base, ticker='EMP', evidence_ids=['holding:EMP']),
                 'unknown': dict(base, ticker='ZZZ'), 'negative': dict(base, amount=-5), 'short': dict(base, amount=100)}
        for name, entry in cases.items():
            with self.subTest(name):
                data = copy.deepcopy(self.data)
                data['enhanced_assessment']['allocations']['primary']['entries'] = [entry]
                self.assertEqual(self.check(data=data)['enhanced_assessment']['allocations']['primary']['status'], 'REJECTED')
        data = copy.deepcopy(self.data)
        data['enhanced_assessment']['allocations']['primary']['entries'] = [base, copy.deepcopy(base)]
        self.assertEqual(self.check(data=data)['enhanced_assessment']['allocations']['primary']['status'], 'REJECTED')

    def test_allocation_entry_citing_other_holding_rejected(self):
        entry = self.primary()['entries'][0]
        other = next(t for t in self.tickers if t not in (entry['ticker'], 'EMP'))
        entry['evidence_ids'] = [*entry['evidence_ids'], 'holding:' + other]
        self.assertEqual(self.check()['enhanced_assessment']['allocations']['primary']['status'], 'REJECTED')

    def test_zero_budget_behavior_preserved(self):
        bundle = copy.deepcopy(self.bundle)
        bundle['profile']['regular_biweekly_contribution'] = 0
        self.raw['allocations']['primary'] = dict(status='NOT_APPLICABLE', mode='dollars', explanation='No regular budget is saved.', entries=[])
        self.assertEqual(self.check(bundle=bundle)['enhanced_assessment']['allocations']['primary']['status'], 'NOT_APPLICABLE')
        self.assertFalse(E.allocation_context(bundle)['proposal_required'])

    def test_unavailable_with_positive_budget_not_a_success(self):
        self.raw['allocations']['primary'] = dict(status='UNAVAILABLE', mode='dollars', explanation='Evidence is insufficient.', entries=[])
        self.assertEqual(self.check()['enhanced_assessment']['allocations']['primary']['status'], 'REJECTED')


class ObservedFailureReplayTests(Base):
    """Synthetic reproduction of the first live failure shape; contains no private data."""
    def failed(self):
        data = copy.deepcopy(self.data)
        raw = data['enhanced_assessment']
        del raw['sections']['data_quality_limitations']
        for section in raw['sections'].values(): section['numerical_references'] = []
        raw['allocations']['primary'] = dict(status='PROPOSED', mode='dollars', explanation='Complete budget.', entries=[])
        data['portfolio_analysis']['summary'] = 'Legacy prose.'
        return data

    def test_original_shape_rejected_before_and_after_in_memory_repair(self):
        data = self.failed()
        text = json.dumps(data)
        with self.assertRaises(json.JSONDecodeError): self.check(text=text[:-1])
        self.rejected(data=data)
        self.assertEqual(self.rejected(data=data).args[0].startswith('Unbound legacy'), True)
        data['portfolio_analysis']['summary'] = ''
        self.assertEqual(self.rejected(data=data).missing_sections, ['data_quality_limitations'])
        data['enhanced_assessment']['sections']['data_quality_limitations'] = dict(status='PARTIAL', summary='Diagnostic copy only.',
            evidence_ids=['app:portfolio'], numerical_references=[], limitations=['Filler.'])
        self.assertEqual(self.rejected(data=data).section, 'executive_summary')  # empty references
        for section in data['enhanced_assessment']['sections'].values():
            section['numerical_references'] = []
        # Component check: even with references restored, the empty proposal is still refused.
        good = complete_response(self.snapshot, self.bundle)['enhanced_assessment']
        for name in E.REFERENCE_REQUIRED: data['enhanced_assessment']['sections'][name] = good['sections'][name]
        self.assertEqual(self.rejected(data=data).section, 'contribution_optimization')


class CapabilityAndBoundaryTests(unittest.TestCase):
    def test_provider_request_contains_only_documented_fields(self):
        captured = {}
        def post(url, headers=None, json=None, timeout=None):
            captured.update(json)
            return httpx.Response(200, json={'aiRecord': {'status': 'SUCCESS', 'uuid': 'u', 'model': 'm', 'aiRecordDetail': {'resultObject': ['{}']}}}, request=httpx.Request('POST', url))
        with patch.object(httpx, 'post', post):
            OneMinAIClient(api_key='k').chat_with_ai(model='gpt-4o-mini', prompt='p')
        self.assertEqual(set(captured), {'type', 'model', 'promptObject'})
        self.assertEqual(set(captured['promptObject']), {'prompt', 'settings'})
        self.assertEqual(set(captured['promptObject']['settings']), {'withMemories', 'webSearchSettings'})
        self.assertFalse(captured['promptObject']['settings']['withMemories'])
        self.assertFalse(captured['promptObject']['settings']['webSearchSettings']['webSearch'])

    def test_no_provider_execution_during_validation(self):
        def blocked(*a, **k): raise AssertionError('network forbidden')
        with patch.object(httpx, 'post', blocked), patch.object(httpx, 'get', blocked):
            _, _, snapshot = fixture(3)
            bundle = E.build_bundle(snapshot.payload, snapshot.snapshot_id)
            run(complete_response(snapshot, bundle), snapshot, bundle, {r['ticker'] for r in bundle['inventory']})


if __name__ == '__main__':
    unittest.main()
