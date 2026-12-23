"""Phase 5B.5 live finding: Segment A invented a holding evidence identifier for the data-quality section. The prompt now lists the allowed
identifiers; validation is NOT weakened. Offline synthetic inputs only."""
import copy,json,unittest
import portfolio_ai_segments as P
from tests.test_ai5b4d_segmented import Harness,segment_payload,MODEL  # noqa: F401


class EvidenceIdentifierRule(Harness,unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.build()
    def prompts(self):
        factory,calls=self.provider();state,_=self.go(factory);self.assertEqual(state.last_stage,'success')
        return {c['key']:c['prompt'] for c in calls}
    def test_every_segment_prompt_lists_the_allowed_identifiers_and_the_rule(self):
        tickers=[r['ticker'] for r in self.snapshot.inputs['holdings']] if isinstance(self.snapshot.inputs,dict) and 'holdings' in self.snapshot.inputs else None
        for key,prompt in self.prompts().items():
            with self.subTest(segment=key):
                self.assertIn('Allowed evidence identifiers:',prompt);self.assertIn('Never construct, abbreviate, guess or use a placeholder identifier',prompt)
                self.assertIn('app:portfolio',prompt);self.assertIn('copied exactly from the allowed evidence identifiers',prompt)
                for identity in self.bundle['references']:
                    if identity.startswith('holding:'):self.assertIn(identity,prompt)
    def test_rule_lists_only_supplied_identifiers(self):
        rule=P.evidence_identifier_rule(self.bundle,'A')
        self.assertNotIn('PLACEHOLDER',rule)
        for token in rule.split('holding ',1)[1].split(';')[0].split(', '):self.assertIn(token.strip(),self.bundle['references'])
    def test_invented_identifier_is_still_rejected_and_blocks_publication(self):
        payload=segment_payload(copy.deepcopy(self.full),'A',self.snapshot.snapshot_id)
        payload['sections']['data_quality_limitations']['evidence_ids']=['app:portfolio','holding:AGN_PLACEHOLDER']
        with self.assertRaises(P.SegmentValidationError) as raised:P.validate_segment(json.dumps(payload),'A',self.bundle,self.snapshot.snapshot_id)
        blocking=[f for f in raised.exception.findings if f.get('publication_blocked')]
        self.assertTrue(blocking);self.assertIn('Unknown enhanced evidence reference',blocking[0]['actual_violation'])
        payload['sections']['data_quality_limitations']['evidence_ids']=['app:portfolio','app:health']
        P.validate_segment(json.dumps(payload),'A',self.bundle,self.snapshot.snapshot_id)      # a valid identifier set passes
    def test_prompt_size_stays_within_the_provider_limit(self):
        factory,calls=self.provider();self.go(factory)
        for c in calls:self.assertLessEqual(len(c['prompt'])+len(P.S.serialized(c['response_format'])),100000)


if __name__=='__main__':unittest.main()
