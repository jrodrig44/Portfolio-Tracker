"""Phase 5B.3: provider schema and runtime validator must agree. Synthetic, offline, no private data."""
import copy
import inspect
import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import portfolio_enhanced_ai as E
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import response_template, validate_response
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture, complete_response


def validate(data, snapshot, bundle):
    return validate_response(json.dumps(data), snapshot.snapshot_id, {r['ticker'] for r in bundle['inventory']},
                             enhanced_bundle=bundle, require_enhanced=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.snapshot = fixture(4)
        cls.bundle = E.build_bundle(cls.snapshot.payload, cls.snapshot.snapshot_id)
        seen = []
        def factory(**k):
            def chat(**kw):
                seen.append(kw['prompt']); return SimpleNamespace(content='{}', model='m')
            return SimpleNamespace(chat_with_ai=chat)
        run_ai_analysis(cls.snapshot.payload, 'Comprehensive Portfolio Review', 'gpt-4o-mini', '', snapshot=cls.snapshot,
            validation=validate_financials(cls.snapshot.inputs, cls.snapshot.payload), client_factory=factory, enhanced=True)
        cls.prompt = seen[0]
        cls.contract_region = cls.prompt[cls.prompt.index('Enhanced interpretation contract:'):]

    def setUp(self):
        self.data = complete_response(self.snapshot, self.bundle)
        self.raw = self.data['enhanced_assessment']

    def rejected(self, data=None, bundle=None):
        with self.assertRaises(ValueError):
            validate(self.data if data is None else data, self.snapshot, bundle or self.bundle)


class SchemaMatchesConstants(Base):
    def test_every_enumeration_value_is_in_the_final_prompt(self):
        groups = dict(ACTIONS=E.ACTIONS, CONFIDENCE=E.CONFIDENCE, PRIORITIES=E.PRIORITIES, GROUPS=E.GROUPS, STATUSES=E.STATUSES,
                      ALLOCATION_STATUSES=E.ALLOCATION_STATUSES, ALLOCATION_MODES=E.ALLOCATION_MODES, SECTIONS=E.SECTIONS, NOTES=E.NOTES)
        for name, values in groups.items():
            for value in values:
                with self.subTest(constant=name, value=value):
                    self.assertIn(value, self.contract_region)
        for value in ('ACCUMULATE','HOLD','MONITOR','REDUCE','CONSIDER_REPLACEMENT','INSUFFICIENT_DATA','HIGH','MODERATE','LOW','CRITICAL'):
            self.assertIn(value, self.contract_region)
        self.assertNotIn('MEDIUM', self.contract_region)

    def test_object_field_names_match_validator_field_sets(self):
        d = E.type_definitions(self.bundle)
        self.assertEqual(set(d['section_object']), set(E.SECTION_FIELDS))
        self.assertEqual(set(d['executive_summary_extra']), set(E.EXECUTIVE_FIELDS))
        self.assertEqual(set(d['holding_object']), set(E.HOLDING_FIELDS))
        self.assertEqual(set(d['action_object']), set(E.ACTION_FIELDS))
        self.assertEqual(set(d['allocation_proposal']), set(E.PROPOSAL_FIELDS))
        self.assertEqual(set(E.prompt_schema(self.bundle)), set(E.TOP_FIELDS))
        for field in E.ENTRY_FIELDS: self.assertIn(field, d['allocation_proposal']['entries'])
        for field in E.CANDIDATE_FIELDS: self.assertIn(field, d['research_candidates'])
        for key in ('evidence_id', 'field'): self.assertIn(key, d['section_object']['numerical_references'])

    def test_array_types_and_cardinalities_are_explicit(self):
        d = E.type_definitions(self.bundle); h = d['holding_object']
        for field in ('strengths', 'weaknesses', 'limitations'):
            self.assertIn('JSON array', h[field]); self.assertIn('never a bare string', h[field])
        self.assertIn('string[3]', d['executive_summary_extra']['strengths'])
        self.assertIn('string[3]', d['executive_summary_extra']['concerns'])
        self.assertIn('minimum %d; preferred maximum %d' % (E.LIMITS['actions_min'], E.LIMITS['actions_max']), d['actions'])
        self.assertIn('0..%d' % E.LIMITS['alternatives'], d['allocations'])
        self.assertIn('boolean true', d['completion']); self.assertIn('LINEAR_SNOWBALL', d['methodologies'])
        self.assertIn('holding:<this ticker>', h['evidence_ids'])
        self.assertIn('notes', h); [self.assertIn(n, h['notes']) for n in E.NOTES]
        self.assertIn('ticker', d['holding_object']); self.assertIn('exactly once', h['ticker'])

    def test_changed_constants_flow_into_schema_and_validator(self):
        with patch.object(E, 'ACTIONS', (*E.ACTIONS, 'TRIM_ONLY')):
            self.assertIn('TRIM_ONLY', json.dumps(E.type_definitions(self.bundle)))
            self.raw['holdings'][0]['action'] = 'TRIM_ONLY'
            validate(self.data, self.snapshot, self.bundle)
        self.rejected()  # unlisted outside the patch
        with patch.object(E, 'PRIORITIES', (*E.PRIORITIES, 'SOMETIMES')):
            self.assertIn('SOMETIMES', json.dumps(E.type_definitions(self.bundle)))
        with patch.dict(E.LIMITS, {'actions_min': 6}):
            self.assertIn('minimum 6;', json.dumps(E.type_definitions(self.bundle)))
            self.rejected(complete_response(self.snapshot, self.bundle) if len(self.raw['actions']) < 6 else None)
        with patch.object(E, 'NOTES', (*E.NOTES, 'extra_aspect')):
            self.assertIn('extra_aspect', json.dumps(E.type_definitions(self.bundle)))

    def test_no_enumeration_literals_duplicated_outside_constants(self):
        source = inspect.getsource(E.type_definitions) + inspect.getsource(E.prompt_schema) + inspect.getsource(E.completion_checklist)
        for value in ('ACCUMULATE', 'CONSIDER_REPLACEMENT', 'NEXT_90_DAYS', 'data_quality_limitations'):
            self.assertNotIn(value, source)


class ValidatorEnforcesWhatSchemaStates(Base):
    def test_values_outside_enumerations_rejected(self):
        self.raw['actions'][0]['priority'] = 'MEDIUM'; self.rejected(); self.setUp()
        self.raw['holdings'][0]['action'] = 'SELL'; self.rejected(); self.setUp()
        self.raw['holdings'][0]['confidence'] = 'VERY_HIGH'; self.rejected(); self.setUp()
        self.raw['actions'][0]['group'] = 'TODAY'; self.rejected()

    def test_holding_arrays_must_be_arrays(self):
        for field in ('strengths', 'weaknesses', 'limitations'):
            with self.subTest(field=field):
                self.setUp(); self.raw['holdings'][0][field] = 'A bare string.'; self.rejected()

    def test_executive_summary_requires_three_and_three_distinct(self):
        for field in E.EXECUTIVE_FIELDS:
            for value in ([], ['One finding.'], ['A finding.', 'A finding.', 'Another finding.'], ['A.', 'B.', 'C.', 'D.']):
                with self.subTest(field=field, value=len(value)):
                    self.setUp(); self.raw['sections']['executive_summary'][field] = value
                    if len(value)<3:self.rejected()
                    else:self.assertTrue(E.validate_enhanced(self.raw,self.bundle)['validation_findings'])

    def test_empty_evidence_ids_rejected_for_analysed_and_partial(self):
        for name in E.SECTIONS:
            row = self.raw['sections'][name]
            if row['status'] not in ('ANALYZED', 'PARTIAL'): continue
            with self.subTest(section=name):
                self.setUp(); self.raw['sections'][name]['evidence_ids'] = []; self.raw['sections'][name]['numerical_references'] = []; self.rejected()

    def test_action_plan_cardinality_groups_and_first_action(self):
        self.raw['actions'] = self.raw['actions'][:E.LIMITS['actions_min'] - 1]; self.rejected(); self.setUp()
        for action in self.raw['actions']: action['group'] = 'IMMEDIATE'
        self.rejected(); self.setUp()
        self.raw['first_action_id'] = 'missing'; self.rejected()

    def test_completion_and_methodology_markers(self):
        for value in (False, None, 1, 'true'):
            self.setUp(); self.raw['completion'] = value; self.rejected()
        self.setUp(); self.raw['methodologies'] = ['COMPOUNDED', 'LINEAR_SNOWBALL']; self.rejected()

    def test_extra_or_missing_fields_rejected(self):
        self.raw['holdings'][0]['bonus'] = 1; self.rejected(); self.setUp()
        del self.raw['sections']['portfolio_health']['limitations']; self.rejected(); self.setUp()
        self.raw['surprise'] = []; self.rejected()


class StatusAvailabilityRules(Base):
    def test_prompt_statuses_equal_validator_outcome_for_every_combination(self):
        for availability in ('AVAILABLE', 'UNAVAILABLE', 'NOT_APPLICABLE'):
            bundle = copy.deepcopy(self.bundle); bundle['availability']['investment_opportunities'] = availability
            listed = E.section_requirements(bundle)['investment_opportunities']['statuses']
            for status in E.STATUSES:
                with self.subTest(availability=availability, status=status):
                    data = complete_response(self.snapshot, bundle)
                    row = data['enhanced_assessment']['sections']['investment_opportunities']
                    row.update(status=status, evidence_ids=['app:portfolio'], numerical_references=[], limitations=['A concrete limitation about missing evidence.'])
                    try: validate(data, self.snapshot, bundle); accepted = True
                    except ValueError: accepted = False
                    self.assertEqual(accepted, status in listed)

    def test_silent_unavailable_marking_of_available_section_rejected(self):
        row = self.raw['sections']['data_quality_limitations']
        row.update(status='UNAVAILABLE', limitations=[]); self.rejected()


class EvidenceRequirementsInSectionDefinitions(Base):
    def test_requirement_sits_with_its_section_and_matches_eligibility(self):
        schema = E.prompt_schema(self.bundle)['sections']
        for name in E.REFERENCE_REQUIRED:
            candidates = E.reference_candidates(self.bundle, name)
            token = schema[name]
            with self.subTest(section=name):
                if not candidates:
                    self.assertNotIn('at least 1', token); continue
                self.assertIn('at least 1 {evidence_id,field}', token)
                for identity, field in candidates[:1]: self.assertIn(identity.split(':')[0], token)
        self.assertNotIn('at least', schema['data_quality_limitations'])

    def test_every_listed_id_and_field_is_actually_eligible(self):
        requirements = E.section_requirements(self.bundle)
        for name, row in requirements.items():
            eligible = {(i, f) for i, f in E.reference_candidates(self.bundle, name)}
            fields = {f for i, f in eligible}
            for source in row['sources']:
                head, _, listed = source.partition('; fields: ')
                if listed.startswith('same as in'): continue
                for field in [x.strip().split(' ')[0] for x in listed.split(',')]:
                    with self.subTest(section=name, field=field): self.assertIn(field, fields)

    def test_employer_section_names_only_employer_holding(self):
        text = ' '.join(E.section_requirements(self.bundle)['employer_espp']['sources'])
        self.assertIn('holding:EMP', text); self.assertNotIn('holding:<ticker>', text)
        data = self.data
        row = data['enhanced_assessment']['sections']['employer_espp']
        row['evidence_ids'] = ['holding:SYN01']; row['numerical_references'] = [dict(evidence_id='holding:SYN01', field='market_value')]
        self.rejected(data)

    def test_status_rules_and_null_field_rule_for_missing_inputs(self):
        _, _, snapshot = fixture(4, missing=True)
        bundle = E.build_bundle(snapshot.payload, snapshot.snapshot_id)
        text = json.dumps(E.prompt_schema(bundle))
        self.assertIn('null value in the local table is not an eligible field', text)
        for identity, record in bundle['references'].items():
            for field, value in record['values'].items():
                if value is None: self.assertNotIn((identity, field), E.reference_candidates(bundle, 'individual_holdings'))


class AllocationEligibility(Base):
    def test_rules_name_budget_eligible_and_excluded_with_reasons(self):
        text = E.allocation_rules(self.bundle)
        self.assertIn('120.00', text); self.assertIn('Excluded tickers: EMP (employer stock', text)
        for ticker in E.allocation_context(self.bundle)['eligible_tickers']: self.assertIn(ticker, text)
        for phrase in ('sum to exactly 100', 'mode percent', 'never repaired or redistributed', 'holding:<that ticker> only'): self.assertIn(phrase, text)
        self.assertIn(text, self.prompt)

    def test_configuration_not_hardcoded_to_any_issuer(self):
        source = inspect.getsource(E.allocation_context) + inspect.getsource(E.allocation_rules)
        self.assertNotIn("'HD'", source); self.assertNotIn('"HD"', source)
        bundle = copy.deepcopy(self.bundle); bundle['profile']['employer_stock_ticker'] = 'SYN01'
        context = E.allocation_context(bundle)
        self.assertIn('SYN01', [t for t, _ in context['excluded']]); self.assertNotIn('SYN01', context['eligible_tickers'])

    def test_listed_eligible_validate_and_listed_excluded_are_rejected(self):
        context = E.allocation_context(self.bundle)
        def check(ticker):
            data = complete_response(self.snapshot, self.bundle); primary = data['enhanced_assessment']['allocations']['primary']
            entry = dict(ticker=ticker, percent=100, reason='Security-specific reasoning.', expected_benefit='A distinct benefit.', risks='A material risk.', evidence_ids=['holding:' + ticker])
            primary.update(mode='percent', entries=[entry])
            return validate(data, self.snapshot, self.bundle)['enhanced_assessment']['allocations']['primary']['status']
        for ticker in context['eligible_tickers']: self.assertEqual(check(ticker), 'VALIDATED')
        for ticker, _ in context['excluded']:
            with self.assertRaises(ValueError):check(ticker)

    def test_zero_and_unknown_budget_rules(self):
        for value, phrase in ((0, 'NOT_APPLICABLE'), (None, 'UNAVAILABLE')):
            bundle = copy.deepcopy(self.bundle); bundle['profile']['regular_biweekly_contribution'] = value
            self.assertIn(phrase, E.allocation_rules(bundle)); self.assertFalse(E.allocation_context(bundle)['proposal_required'])

    def test_equal_split_including_excluded_ticker_rejected_without_repair(self):
        primary = self.raw['allocations']['primary']
        tickers = ['EMP', 'SYN01']
        primary.update(mode='percent', entries=[dict(ticker=t, percent=50, reason='Reasoning.', expected_benefit='Benefit.', risks='Risk.', evidence_ids=['holding:' + t]) for t in tickers])
        with self.assertRaises(ValueError):
            validate(self.data, self.snapshot, self.bundle)


class ObservedLiveFailureReproductions(Base):
    """Each confirmed Phase 5B / 5B.2 failure, independently, on synthetic copies."""
    def test_each_failure_is_rejected(self):
        def mutate(fn):
            data = copy.deepcopy(self.data); fn(data, data['enhanced_assessment']); return data
        cases = {
            'missing section': lambda d, e: e['sections'].pop('data_quality_limitations'),
            'legacy portfolio_analysis prose': lambda d, e: d['portfolio_analysis'].update(summary='Legacy prose.'),
            'empty evidence references': lambda d, e: e['sections']['portfolio_health'].update(evidence_ids=[], numerical_references=[]),
            'no numerical references': lambda d, e: e['sections']['stress_testing'].update(numerical_references=[]),
            'empty executive strengths': lambda d, e: e['sections']['executive_summary'].update(strengths=[], concerns=[]),
            'invalid priority': lambda d, e: e['actions'][0].update(priority='MEDIUM'),
            'strings instead of arrays': lambda d, e: e['holdings'][0].update(strengths='Text.', weaknesses='Text.', limitations='Text.'),
            'unsupported availability': lambda d, e: e['sections']['data_quality_limitations'].update(status='UNAVAILABLE', limitations=[]),
            'numeric narrative': lambda d, e: e['sections']['portfolio_health'].update(summary='Score is 64.'),
        }
        for name, fn in cases.items():
            with self.subTest(failure=name): self.rejected(mutate(fn))
        with self.subTest(failure='malformed json'):
            with self.assertRaises(json.JSONDecodeError):
                validate_response(json.dumps(self.data)[:-1], self.snapshot.snapshot_id, {r['ticker'] for r in self.bundle['inventory']}, enhanced_bundle=self.bundle, require_enhanced=True)

    def test_equal_weight_allocation_with_employer_and_dollar_mismatch_withheld(self):
        for entries in (
            [dict(ticker=t, percent=20, reason='R.', expected_benefit='B.', risks='K.', evidence_ids=['holding:' + t]) for t in ('EMP', 'SYN01', 'SYN02', 'SYN03')],
            [dict(ticker='SYN01', amount=-1, reason='R.', expected_benefit='B.', risks='K.', evidence_ids=['holding:SYN01'])]):
            with self.subTest(entries=len(entries)):
                data = copy.deepcopy(self.data); primary = data['enhanced_assessment']['allocations']['primary']
                primary.update(mode='percent' if 'percent' in entries[0] else 'dollars', entries=entries)
                with self.assertRaises(ValueError):validate(data, self.snapshot, self.bundle)


class BoundariesPreserved(Base):
    def test_size_limit_and_provider_parameters_unchanged(self):
        self.assertLess(len(self.prompt), 120_000)
        source = open('onemin_ai_client.py', encoding='utf-8').read()
        self.assertIn('"settings": {', source)
        for forbidden in ('temperature', 'response_format', 'maxTokens', 'top_p'): self.assertNotIn(forbidden, source)

    def test_legacy_template_unchanged(self):
        self.assertNotIn('enhanced_assessment', response_template('x'))
        self.assertEqual(response_template('x')['schema_version'], '1.4')


if __name__ == '__main__':
    unittest.main()
