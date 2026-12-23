"""Phase 5B.5 structured-output contract: every validator-restricted value is structural in the strict schemas.

A live Segment A response invented the evidence identifier ``holding:AGN_PLACEHOLDER`` because the schema allowed any string. These tests prove the
generated schemas themselves reject invented identifiers in every evidence-bearing component, keep ticker-specific eligibility, keep valid payloads
accepted, and that local validation is unchanged. Offline synthetic inputs only."""
import copy
import json
import unittest

import jsonschema

import portfolio_ai_segments as P
import portfolio_enhanced_ai as E
import portfolio_enhanced_schema as S
from tests.test_ai5b4d_segmented import Harness, segment_payload

FAKE = 'holding:AGN_PLACEHOLDER'


def errors(schema, data):
    return list(jsonschema.Draft202012Validator(schema).iter_errors(data))


class Contract(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build()
        first = cls.bundle['inventory'][0]['ticker']      # research-candidate evidence exists for one security
        cls.bundle['references']['yahoo:' + first] = dict(kind='existing_evidence', ticker=first, values={}, status='Calculated', freshness='', material=False)
        cls.sid = cls.snapshot.snapshot_id
        cls.schemas = {k: P.segment_json_schema(cls.bundle, cls.sid, k) for k in 'ABC'}
        cls.full_schema = S.response_json_schema(cls.bundle, cls.sid)
        cls.candidate_ticker = first

    def payload(self, key):
        data = segment_payload(copy.deepcopy(self.full), key, self.sid)
        if key == 'C':
            data['research_candidates'] = [dict(ticker=self.candidate_ticker, reason='Supplied evidence warrants review.', evidence_ids=['yahoo:' + self.candidate_ticker])]
        return data

    # ---- valid responses stay accepted --------------------------------------------------------------------------------
    def test_valid_payloads_are_accepted_by_every_schema(self):
        for key in 'ABC': self.assertEqual(errors(self.schemas[key], self.payload(key)), [], key)
        full = copy.deepcopy(self.full); full['enhanced_assessment']['research_candidates'] = self.payload('C')['research_candidates']
        self.assertEqual(errors(self.full_schema, full), [])

    # ---- invented identifiers are rejected by the schema itself, in every component ---------------------------------------------
    def test_invented_identifier_is_rejected_in_every_section_of_every_segment(self):
        for key in 'ABC':
            for name in P.BY_KEY[key]['sections']:
                data = self.payload(key); data['sections'][name]['evidence_ids'] = ['app:portfolio', FAKE]
                self.assertTrue(errors(self.schemas[key], data), (key, name))
        for name in E.SECTIONS:                                                           # the single-request schema as well
            full = copy.deepcopy(self.full); full['enhanced_assessment']['sections'][name]['evidence_ids'] = [FAKE]
            self.assertTrue(errors(self.full_schema, full), name)

    def test_invented_identifier_is_rejected_for_holdings_entries_actions_and_candidates(self):
        b = self.payload('B'); b['holdings'][0]['evidence_ids'] = [b['holdings'][0]['evidence_ids'][0], FAKE]
        self.assertTrue(errors(self.schemas['B'], b))
        c = self.payload('C'); entry = c['allocations']['primary']['entries'][0]; entry['evidence_ids'] = [FAKE]
        self.assertTrue(errors(self.schemas['C'], c))
        c = self.payload('C'); c['actions'][0]['evidence_ids'] = [FAKE]; self.assertTrue(errors(self.schemas['C'], c))
        c = self.payload('C'); c['research_candidates'][0]['evidence_ids'] = [FAKE]; self.assertTrue(errors(self.schemas['C'], c))
        c = self.payload('C'); c['actions'][0]['numerical_references'] = [dict(evidence_id=FAKE, field='market_value')]; self.assertTrue(errors(self.schemas['C'], c))

    # ---- ticker-, section- and budget-specific eligibility ------------------------------------------------------------------------
    def test_holdings_and_entries_may_only_cite_their_own_security(self):
        tickers = [r['ticker'] for r in self.bundle['inventory']]
        b = self.payload('B'); row = b['holdings'][0]; other = 'holding:' + next(t for t in tickers if t != row['ticker'])
        row['evidence_ids'] = [other]; self.assertTrue(errors(self.schemas['B'], b))
        c = self.payload('C'); entry = c['allocations']['primary']['entries'][0]; other = 'holding:' + next(t for t in tickers if t != entry['ticker'] and t in E.allocation_context(self.bundle)['eligible_tickers'])
        entry['evidence_ids'] = [other]; self.assertTrue(errors(self.schemas['C'], c))

    def test_candidate_evidence_must_belong_to_the_candidate_ticker(self):
        other = next(r['ticker'] for r in self.bundle['inventory'] if r['ticker'] != self.candidate_ticker)
        c = self.payload('C'); c['research_candidates'][0]['ticker'] = other; self.assertTrue(errors(self.schemas['C'], c))
        c = self.payload('C'); c['research_candidates'][0]['ticker'] = 'NOT_HELD'; self.assertTrue(errors(self.schemas['C'], c))

    def test_employer_stock_is_not_an_allocation_ticker(self):
        context = E.allocation_context(self.bundle)
        for ticker, _ in context['excluded']:
            c = self.payload('C'); c['allocations']['primary']['entries'][0]['ticker'] = ticker; self.assertTrue(errors(self.schemas['C'], c), ticker)

    def test_enumerations_follow_the_validator_predicates(self):
        b = self.payload('B'); b['holdings'][0]['confidence'] = 'CERTAIN'; self.assertTrue(errors(self.schemas['B'], b))
        ceiling = self.bundle['inventory'][0]['confidence_ceiling']
        if ceiling != 'HIGH':
            b = self.payload('B'); b['holdings'][0]['confidence'] = 'HIGH'; self.assertTrue(errors(self.schemas['B'], b))     # above that security's ceiling
        a = self.payload('A'); a['sections']['portfolio_health']['status'] = 'MAYBE'; self.assertTrue(errors(self.schemas['A'], a))
        for status in set(E.STATUSES) - set(E.allowed_section_statuses(self.bundle, 'portfolio_health')):
            a = self.payload('A'); a['sections']['portfolio_health']['status'] = status; self.assertTrue(errors(self.schemas['A'], a), status)
        c = self.payload('C')
        for status in set(E.ALLOCATION_STATUSES) - set(E.allowed_allocation_statuses(self.bundle)):
            d = copy.deepcopy(c); d['allocations']['primary']['status'] = status; self.assertTrue(errors(self.schemas['C'], d), status)
        d = copy.deepcopy(c); d['allocations']['primary']['mode'] = 'dollars'; self.assertTrue(errors(self.schemas['C'], d))       # not offered; locally accepted
        d = copy.deepcopy(c); d['actions'][0]['priority'] = 'URGENT'; self.assertTrue(errors(self.schemas['C'], d))
        d = copy.deepcopy(c); d['actions'][0]['group'] = 'SOMEDAY'; self.assertTrue(errors(self.schemas['C'], d))
        d = copy.deepcopy(c); d['completion'] = False; self.assertTrue(errors(self.schemas['C'], d))
        d = copy.deepcopy(c); d['methodologies'] = ['MONTE_CARLO']; self.assertTrue(errors(self.schemas['C'], d))

    def test_critical_priority_and_high_confidence_need_supporting_evidence(self):
        bundle = copy.deepcopy(self.bundle)
        self.assertNotIn('CRITICAL', E.allowed_action_priorities(bundle))                      # no material record in the fixture: CRITICAL can never validate
        bundle['references']['app:portfolio']['material'] = True
        self.assertIn('CRITICAL', E.allowed_action_priorities(bundle))
        schema = P.segment_json_schema(bundle, self.sid, 'C'); c = self.payload('C'); c['actions'][0]['priority'] = 'CRITICAL'
        self.assertEqual(errors(schema, c), [])
        c['actions'][0]['priority'] = 'CRITICAL'; self.assertTrue(errors(self.schemas['C'], c))      # the unmodified registry still excludes it
        ticker = self.bundle['inventory'][0]['ticker']
        for row in bundle['inventory']: row['high_confidence_evidence'] = []
        self.assertNotIn('HIGH', E.allowed_holding_confidence(bundle, ticker))

    def test_numerical_reference_pairs_stay_exact(self):
        c = self.payload('C')
        c['sections']['stress_testing']['numerical_references'] = [dict(evidence_id='app:portfolio', field='not_a_field')]; self.assertTrue(errors(self.schemas['C'], c))
        a = self.payload('A'); a['sections']['portfolio_health']['numerical_references'] = [dict(evidence_id='holding:' + self.bundle['inventory'][0]['ticker'], field='market_value')]
        self.assertTrue(errors(self.schemas['A'], a))                                                  # a holding record is not eligible health evidence

    # ---- structure: no unrestricted evidence string can exist anywhere ----------------------------------------------------------------
    def test_no_evidence_position_resolves_to_an_unrestricted_string(self):
        def resolve(schema, node):
            if '$ref' in node: return resolve(schema, schema['$defs'][node['$ref'].rsplit('/', 1)[-1]])
            if 'anyOf' in node: return all(resolve(schema, n) for n in node['anyOf'])
            return node.get('type') == 'string' and bool(node.get('enum'))
        def walk(schema, node, path='$'):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in ('evidence_ids',) and isinstance(value, dict): self.assertTrue(resolve(schema, value['items']), path + '.' + key)
                    if key == 'evidence_id' and isinstance(value, dict): self.assertTrue(resolve(schema, value), path + '.' + key)
                    walk(schema, value, path + '.' + key)
            elif isinstance(node, list):
                for i, value in enumerate(node): walk(schema, value, '%s[%d]' % (path, i))
        for schema in (*self.schemas.values(), self.full_schema):
            walk(schema, schema['properties']); walk(schema, schema['$defs'])
            self.assertEqual(S.lint_strict_subset(schema), [])

    def test_generation_fails_loudly_without_a_registry(self):
        empty = copy.deepcopy(self.bundle); empty['references'] = {}
        with self.assertRaises((ValueError, KeyError, StopIteration)): S.response_json_schema(empty, self.sid)

    # ---- the prompt no longer repeats what the schema enforces ---------------------------------------------------------------------
    def test_prompts_carry_a_concise_rule_not_identifier_lists(self):
        factory, calls = self.provider(); state, _ = self.go(factory); self.assertEqual(state.last_stage, 'success')
        for call in calls:
            prompt = call['prompt']
            self.assertIn(P.EVIDENCE_RULE, prompt); self.assertNotIn('Allowed evidence identifiers', prompt)
            self.assertNotIn('Exact numerical reference options', prompt); self.assertNotIn('Eligible research-candidate evidence index', prompt)
            self.assertLessEqual(len(prompt) + len(S.serialized(call['response_format'])), 100000)
        self.assertEqual(P.evidence_identifier_rule(self.bundle, 'A'), P.EVIDENCE_RULE)

    # ---- local validation is unchanged ---------------------------------------------------------------------------------------------------
    def test_invented_identifier_is_still_rejected_and_blocks_publication(self):
        payload = self.payload('A'); payload['sections']['data_quality_limitations']['evidence_ids'] = ['app:portfolio', FAKE]
        with self.assertRaises(P.SegmentValidationError) as raised: P.validate_segment(json.dumps(payload), 'A', self.bundle, self.sid)
        blocking = [f for f in raised.exception.findings if f.get('publication_blocked')]
        self.assertTrue(blocking); self.assertIn('Unknown enhanced evidence reference', blocking[0]['actual_violation'])
        payload['sections']['data_quality_limitations']['evidence_ids'] = ['app:portfolio', 'app:health']
        P.validate_segment(json.dumps(payload), 'A', self.bundle, self.sid)


if __name__ == '__main__': unittest.main()
