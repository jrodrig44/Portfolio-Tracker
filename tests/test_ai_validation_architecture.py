"""General-purpose validation policy; offline synthetic inputs only."""
import copy,json,tempfile,unittest
from pathlib import Path
import jsonschema
import portfolio_enhanced_ai as E
import portfolio_enhanced_schema as S
import portfolio_ai_segments as P
import portfolio_ai_validation as V
from tests.test_ai5b4d_segmented import Harness,segment_payload

class ValidationArchitecture(Harness,unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.build()
    def raw(self):return copy.deepcopy(self.full['enhanced_assessment'])
    def test_reasonable_excess_retained_across_contract(self):
        d=self.raw();d['sections']['investment_opportunities']['summary']='x'*701;d['sections']['investment_opportunities']['limitations']=['x'*241]*11
        d['holdings'][0]['notes']['purpose']='x'*201;d['actions'][0]['reasoning']='x'*401;d['actions'][0]['dependencies']=['Review the supplied evidence']*6
        d['allocations']['primary']['explanation']='x'*501
        result=E.validate_enhanced(d,self.bundle)
        self.assertEqual(result['sections']['investment_opportunities']['limitations'],d['sections']['investment_opportunities']['limitations'])
        self.assertEqual(result['holdings'][0]['notes']['purpose'],d['holdings'][0]['notes']['purpose'])
        self.assertGreaterEqual(len(result['validation_findings']),15);self.assertTrue(all(not f['publication_blocked'] for f in result['validation_findings']))
    def test_original_second_failure_pattern_reports_all(self):
        d=segment_payload(copy.deepcopy(self.full),'C',self.snapshot.snapshot_id);r=d['sections']['investment_opportunities'];r['limitations']=['Review']*11;r['limitations'][3]='x'*252;r['limitations'][5]='x'*265;r['limitations'][9]='x'*296
        self.bundle_copy=copy.deepcopy(self.bundle);self.bundle_copy['references']['verified:health']=dict(values={'overall':64.6},kind='existing_evidence',ticker=None,status='Calculated',material=False)
        row=d['sections']['prioritized_action_plan'];row['evidence_ids'].append('verified:health');row['numerical_references'].append(dict(evidence_id='verified:health',field='health_score'))
        f=V.collect_findings(d,self.bundle_copy,'C',self.snapshot.snapshot_id)
        self.assertEqual(sum(x['category']=='presentation' for x in f),4);self.assertTrue(any(x['publication_blocked'] and x['field'].endswith('.field') for x in f))
        with self.assertRaises(P.SegmentValidationError) as ctx:P.validate_segment(json.dumps(d),'C',self.bundle_copy,self.snapshot.snapshot_id)
        self.assertEqual(ctx.exception.findings,f)
    def test_canonical_health_not_alias_is_eligible(self):
        d=self.raw();r=d['sections']['prioritized_action_plan'];r.update(evidence_ids=['app:health'],numerical_references=[dict(evidence_id='app:health',field='health_score')]);E.validate_enhanced(d,self.bundle)
        schema=S.response_json_schema(self.bundle,self.snapshot.snapshot_id);payload=copy.deepcopy(self.full);payload['enhanced_assessment']=d;jsonschema.validate(payload,schema)
        r['numerical_references'][0]['field']='fabricated';payload['enhanced_assessment']=d
        with self.assertRaises(jsonschema.ValidationError):jsonschema.validate(payload,schema)
        with self.assertRaises(V.AssessmentValidationError):E.validate_enhanced(d,self.bundle)
    def test_excessively_long_content_still_rejected(self):
        d=self.raw();d['sections']['investment_opportunities']['summary']='x'*(V.HARD_TEXT_CHARS+1)
        with self.assertRaises(V.AssessmentValidationError):E.validate_enhanced(d,self.bundle)
    def test_hard_text_boundary_retained(self):
        d=self.raw();d['sections']['investment_opportunities']['summary']='x'*V.HARD_TEXT_CHARS
        self.assertEqual(len(E.validate_enhanced(d,self.bundle)['sections']['investment_opportunities']['summary']),V.HARD_TEXT_CHARS)
    def test_oversized_list_and_deep_tree_are_blocked(self):
        d=self.raw();d['sections']['investment_opportunities']['limitations']=['Review']*101
        with self.assertRaises(V.AssessmentValidationError):E.validate_enhanced(d,self.bundle)
        v={};top=v
        for _ in range(25):v['nested']={};v=v['nested']
        self.assertFalse(V.bounded_tree(top))
    def test_invalid_allocation_blocks_whole_assessment_without_repair(self):
        d=self.raw();d['allocations']['primary']['entries'][0]['percent']=1
        before=copy.deepcopy(d)
        with self.assertRaises(V.AssessmentValidationError):E.validate_enhanced(d,self.bundle)
        self.assertEqual(d,before)
    def test_material_recommendation_contradiction_blocks_single_request(self):
        d=self.raw();ticker=d['allocations']['primary']['entries'][0]['ticker'];next(r for r in d['holdings'] if r['ticker']==ticker)['action']='REDUCE'
        with self.assertRaises(V.AssessmentValidationError) as ctx:E.validate_enhanced(d,self.bundle)
        self.assertTrue(any('Contradiction' in f['actual_violation'] for f in ctx.exception.findings))
    def test_missing_holdings_sections_snapshot_and_fabricated_evidence_block(self):
        d=self.raw();d['holdings'].pop();del d['sections']['portfolio_health'];d['sections']['investment_opportunities']['evidence_ids']=['fabricated:source']
        f=V.collect_findings(d,self.bundle);self.assertGreaterEqual(sum(x['publication_blocked'] for x in f),3)
        seg=segment_payload(self.full,'C','wrong-snapshot')
        self.assertTrue(any(x['field']=='snapshot_id' and x['publication_blocked'] for x in V.collect_findings(seg,self.bundle,'C',self.snapshot.snapshot_id)))
    def test_wrong_echo_and_unavailable_reference_report_independently(self):
        d=self.raw();r=d['sections']['investment_opportunities'];r.update(evidence_ids=['app:portfolio'],numerical_references=[dict(evidence_id='app:portfolio',field='fabricated',value=3)])
        f=V.collect_findings(d,self.bundle);self.assertTrue(any(x['field'].endswith('.field') for x in f));self.assertTrue(any(x['field'].endswith('.value') for x in f))
    def test_privacy_and_unsupported_numerical_claim_remain_blocking(self):
        d=self.raw();d['sections']['investment_opportunities']['summary']='Contact owner@example.com for an expected 99 percent return'
        f=V.collect_findings(d,self.bundle);self.assertTrue(any('Privacy' in x['actual_violation'] for x in f));self.assertTrue(any('Numerical narrative' in x['actual_violation'] for x in f))
    def test_malformed_rows_report_without_crashing(self):
        for field,value in [('holdings',[{'ticker':[]}]),('actions',[{'id':{}}]),('research_candidates',[{}]),('allocations',{})]:
            with self.subTest(field=field):
                d=self.raw();d[field]=value;self.assertTrue(any(x['publication_blocked'] for x in V.collect_findings(d,self.bundle)))
        with self.assertRaises(P.SegmentValidationError) as ctx:P.validate_segment('{broken','C',self.bundle,self.snapshot.snapshot_id)
        self.assertTrue(ctx.exception.findings[0]['publication_blocked']);self.assertEqual(ctx.exception.findings[0]['field'],'$')

    def test_no_financial_content_rewritten_for_warning(self):
        d=self.raw();d['sections']['investment_opportunities']['summary']='A & B '+('review '*140)
        before=copy.deepcopy(d);r=E.validate_enhanced(d,self.bundle)
        self.assertEqual(d,before);self.assertEqual(__import__('html').unescape(r['sections']['investment_opportunities']['summary']),d['sections']['investment_opportunities']['summary'])
    def test_warning_persistence_and_markdown_export(self):
        d=self.raw();d['sections']['investment_opportunities']['limitations']=['A retained longer limitation '+('x'*240)]*11
        factory,calls=self.provider(overrides={'C':lambda data:{**data,'sections':{**data['sections'],'investment_opportunities':d['sections']['investment_opportunities']}}})
        state,_=self.go(factory);self.assertFalse(state.error_message,state.error_detail)
        meta=state.integrated_result;self.assertTrue(meta['validation_findings']);self.assertIn('original_provider_content',meta)
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        from portfolio_ai_presentation import build_view,export_markdown
        db=Path(self.tmp.name)/'disposable.db';svc=AIAnalysisSnapshotService(db);svc.save('Review','offline',state.result_markdown,metadata=meta)
        saved=AIAnalysisSnapshotService(db).load();view=build_view(saved.metadata,saved.result_markdown);md=export_markdown(view)
        self.assertIn('Presentation and analytical-quality warnings',md);self.assertIn(d['sections']['investment_opportunities']['limitations'][0],md)
        self.assertEqual(len(view['sections']['investment_opportunities']['limitations']),11)
    def test_schema_uses_supported_keywords(self):
        self.assertEqual(S.lint_strict_subset(S.response_json_schema(self.bundle,self.snapshot.snapshot_id)),[])

    def test_additional_actions_and_alternatives_retained(self):
        d=self.raw();d['allocations']['alternatives']=[copy.deepcopy(d['allocations']['primary']) for _ in range(3)]
        source=copy.deepcopy(d['actions'])
        while len(d['actions'])<21:
            row=copy.deepcopy(source[len(d['actions'])%len(source)]);row['id']='extra-'+str(len(d['actions']));d['actions'].append(row)
        result=E.validate_enhanced(d,self.bundle)
        self.assertEqual(len(result['actions']),21);self.assertEqual(len(result['allocations']['alternatives']),3)
        self.assertTrue(any(f['field']=='actions' and f['category']=='presentation' for f in result['validation_findings']))
