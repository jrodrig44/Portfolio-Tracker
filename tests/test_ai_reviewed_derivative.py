"""Canonical numerical evidence, strict-schema exclusion and the auditable reviewed-derivative workflow. Offline synthetic inputs only."""
import copy,json,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
import jsonschema
import portfolio_enhanced_ai as E
import portfolio_enhanced_schema as S
import portfolio_ai_segments as P
import portfolio_ai_validation as V
import portfolio_ai_review as R
from tests.test_ai5b4d_segmented import Harness,segment_payload

SECTION='prioritized_action_plan'
CLOCK=lambda:datetime(2026,12,23,1,0,0,tzinfo=timezone.utc)


class Fixture(Harness):
    """Synthetic bundle with the legacy Health alias carried exactly as the real application carries it (value read from the app record)."""
    @classmethod
    def setUpClass(cls):
        cls.build()
        cls.bundle['references']['verified:health']=dict(values={'overall':cls.bundle['references']['app:health']['values']['health_score']},kind='existing_evidence',ticker=None,
            status='Verified arithmetic/source under existing contract',freshness='Snapshot-bound / unknown quote age',material=False)
    def bundle_copy(self):return copy.deepcopy(self.bundle)
    def payload(self,*,pair=('verified:health','health_score'),extra=None):
        d=segment_payload(copy.deepcopy(self.full),'C',self.snapshot.snapshot_id);row=d['sections'][SECTION]
        row['evidence_ids']=[i for i in row['evidence_ids'] if i not in ('app:health','verified:health')]+['verified:health']
        row['numerical_references']=[r for r in row['numerical_references'] if r['evidence_id']!='app:health']+[dict(evidence_id=pair[0],field=pair[1])]
        if extra:extra(d)
        return d
    def content(self,**k):return json.dumps(self.payload(**k))
    def derivative(self,content=None,bundle=None):
        content=content or self.content();return R.build_derivative(content,'f'*64,bundle or self.bundle,self.snapshot.snapshot_id,now=CLOCK),content


class CanonicalEvidence(Fixture,unittest.TestCase):
    def test_one_canonical_numerical_representation_per_application_metric(self):
        pairs=R.canonical_numerical_pairs(self.bundle);health=self.bundle['references']['app:health']['values']['health_score']
        self.assertIn(SECTION,pairs[('app:health','health_score')])
        self.assertEqual(health,self.bundle['references']['verified:health']['values']['overall'])
        audit=R.canonical_evidence_audit(self.bundle)
        self.assertFalse(audit['any_legacy_numerically_citable'])
        alias=audit['declared_aliases'][0]
        self.assertTrue(alias['values_agree'] and alias['canonical_numerically_citable'] and not alias['legacy_numerically_citable'])
    def test_invalid_identifier_field_combination_stays_rejected(self):
        for pair in (('verified:health','health_score'),('verified:health','overall')):
            with self.subTest(pair=pair):
                for section in E.SECTIONS:self.assertNotIn(pair,E.reference_candidates(self.bundle,section))
        with self.assertRaises(P.SegmentValidationError):P.validate_segment(self.content(),'C',self.bundle,self.snapshot.snapshot_id)
    def test_legacy_qualitative_evidence_remains_citable_as_evidence_id(self):
        d=self.payload(pair=('app:health','health_score'),extra=lambda d:d['sections'][SECTION]['evidence_ids'].append('app:health'))
        P.validate_segment(json.dumps(d),'C',self.bundle,self.snapshot.snapshot_id)
        self.assertIn('verified:health',d['sections'][SECTION]['evidence_ids'])
    def test_strict_schemas_exclude_the_exact_invalid_pair(self):
        bad=self.payload()
        for schema in (P.segment_json_schema(self.bundle,self.snapshot.snapshot_id,'C'),):
            with self.assertRaises(jsonschema.ValidationError):jsonschema.validate(bad,schema)
        good=self.payload(pair=('app:health','health_score'));jsonschema.validate(good,P.segment_json_schema(self.bundle,self.snapshot.snapshot_id,'C'))
        full=copy.deepcopy(self.full);full['enhanced_assessment']['sections'][SECTION]['numerical_references']=[dict(evidence_id='verified:health',field='health_score')]
        with self.assertRaises(jsonschema.ValidationError):jsonschema.validate(full,S.response_json_schema(self.bundle,self.snapshot.snapshot_id))
    def test_no_schema_variant_pairs_a_legacy_identifier_with_a_numerical_field(self):
        schema=S.response_json_schema(self.bundle,self.snapshot.snapshot_id);legacy={i for i,r in self.bundle['references'].items() if r['kind']=='existing_evidence'}
        for name,node in schema['$defs'].items():
            props=node.get('properties',{})
            if 'evidence_id' in props:
                node=props['evidence_id'];node=schema['$defs'][node['$ref'].rsplit('/',1)[-1]] if '$ref' in node else node      # shared enumerations are referenced (Phase 5B.5)
                self.assertTrue('enum' in node,name);self.assertFalse(legacy & set(node['enum']),name)
    def test_prompt_options_never_offer_legacy_numerical_references(self):
        options=P.numerical_reference_options(self.bundle,'C');ids={i for g in options['groups'].values() for i in g['ids']}
        self.assertNotIn('verified:health',ids);self.assertIn('app:health',ids)


class Proposals(Fixture,unittest.TestCase):
    def test_exact_health_correction_is_proposed_with_evidence_and_original_findings(self):
        result=R.propose_corrections(self.content(),self.bundle,self.snapshot.snapshot_id)
        self.assertTrue(result['derivative_possible']);self.assertEqual(len(result['corrections']),1)
        c=result['corrections'][0]
        self.assertEqual((c['original'],c['proposed']),(dict(evidence_id='verified:health',field='health_score'),dict(evidence_id='app:health',field='health_score')))
        self.assertEqual(c['evidence_ids_edit']['append'],'app:health');self.assertEqual(c['state'],R.PROPOSED);self.assertIsNone(c['approval'])
        self.assertEqual(c['basis']['canonical_value'],c['basis']['legacy_evidence']['value']);self.assertTrue(c['original_findings'][0]['publication_blocked'])
        self.assertIn(str(c['basis']['canonical_value']),c['justification'])
    def test_value_is_read_from_captured_evidence_never_hardcoded(self):
        bundle=self.bundle_copy();bundle['references']['app:health']['values']['health_score']=12.3;bundle['references']['verified:health']['values']['overall']=12.3
        c=R.propose_corrections(self.content(),bundle,self.snapshot.snapshot_id)['corrections'][0];self.assertEqual(c['basis']['canonical_value'],12.3)
    def test_unsupported_and_ambiguous_mappings_are_rejected(self):
        cases=[]
        b=self.bundle_copy();b['references']['verified:health']['values']['overall']=1.0;cases.append(('legacy_and_canonical_values_disagree',b,self.content()))
        b=self.bundle_copy();del b['references']['verified:health']['values']['overall'];cases.append(('no_corroborating_legacy_value',b,self.content()))
        b=self.bundle_copy();b['references']['app:health']['values']['health_score']=None;cases.append(('canonical_field_unavailable',b,self.content()))
        b=self.bundle_copy();b['references']['app:health']['status']='Insufficient data';cases.append(('canonical_field_unavailable',b,self.content()))
        cases.append(('intended_metric_ambiguous_or_unsupported',self.bundle,self.content(pair=('verified:health','fabricated'))))
        cases.append(('unknown_evidence_identifier',self.bundle,self.content(pair=('fabricated:source','health_score'))))
        b=self.bundle_copy();b['references']['verified:other']=dict(values={'overall':1.0},kind='existing_evidence',ticker=None,status='Calculated',freshness='x',material=False)
        cases.append(('no_declared_canonical_record',b,self.content(pair=('verified:other','overall'))))
        for reason,bundle,content in cases:
            with self.subTest(reason=reason):
                result=R.propose_corrections(content,bundle,self.snapshot.snapshot_id);self.assertFalse(result['derivative_possible']);self.assertFalse(result['corrections'])
                self.assertTrue(result['unsupported'] or result['uncorrectable_blocking_findings'])
                if result['unsupported']:self.assertIn(reason,[u['reason'] for u in result['unsupported']])
                with self.assertRaises(R.ReviewError):R.build_derivative(content,'a'*64,bundle,self.snapshot.snapshot_id)
    def test_echoed_value_must_agree(self):
        content=self.content(extra=lambda d:d['sections'][SECTION]['numerical_references'][-1].update(value=1.0))
        result=R.propose_corrections(content,self.bundle,self.snapshot.snapshot_id);self.assertFalse(result['corrections'])
        self.assertEqual(result['unsupported'][0]['reason'],'echoed_value_disagrees_with_canonical_evidence')
    def test_pair_not_eligible_for_that_exact_section_is_rejected(self):
        def move(d):
            row=d['sections']['long_term_projections'];row['evidence_ids'].append('verified:health');row['numerical_references'].append(dict(evidence_id='verified:health',field='health_score'))
        result=R.propose_corrections(json.dumps(self.payload(pair=('app:health','health_score'),extra=move)),self.bundle,self.snapshot.snapshot_id)
        self.assertFalse(result['corrections']);self.assertEqual(result['unsupported'][0]['reason'],'canonical_pair_not_eligible_for_section')
    def test_duplicate_after_correction_is_rejected(self):
        content=self.content(extra=lambda d:(d['sections'][SECTION]['evidence_ids'].append('app:health'),d['sections'][SECTION]['numerical_references'].append(dict(evidence_id='app:health',field='health_score'))))
        result=R.propose_corrections(content,self.bundle,self.snapshot.snapshot_id);self.assertEqual(result['unsupported'][0]['reason'],'duplicate_after_correction')
    def test_other_blocking_findings_prevent_any_derivative(self):
        content=self.content(extra=lambda d:d['sections']['stress_testing'].update(evidence_ids=['fabricated:source']))
        result=R.propose_corrections(content,self.bundle,self.snapshot.snapshot_id);self.assertTrue(result['uncorrectable_blocking_findings']);self.assertFalse(result['derivative_possible'])
        with self.assertRaises(R.ReviewError):R.build_derivative(content,'a'*64,self.bundle,self.snapshot.snapshot_id)
    def test_clean_response_has_nothing_to_correct(self):
        with self.assertRaises(R.ReviewError):R.build_derivative(json.dumps(self.payload(pair=('app:health','health_score'),extra=lambda d:d['sections'][SECTION]['evidence_ids'].append('app:health'))),'a'*64,self.bundle,self.snapshot.snapshot_id)


class ImmutabilityAndApproval(Fixture,unittest.TestCase):
    def test_original_is_preserved_and_only_the_listed_citation_differs(self):
        d,content=self.derivative();before=content
        self.assertEqual(content,before);self.assertEqual(R._sha(content),d['original']['content_sha256'])
        original,derived=json.loads(content),json.loads(d['derived_content'])
        self.assertEqual(set(R._diff_paths(original,derived)),{'$.sections.%s.evidence_ids'%SECTION,'$.sections.%s.numerical_references.%d.evidence_id'%(SECTION,len(original['sections'][SECTION]['numerical_references'])-1)})
        for key in ('allocations','actions','research_candidates','first_action_id','methodologies'):self.assertEqual(original[key],derived[key])
        self.assertEqual({k:v['summary'] for k,v in original['sections'].items()},{k:v['summary'] for k,v in derived['sections'].items()})
        with self.assertRaises(P.SegmentValidationError):P.validate_segment(content,'C',self.bundle,self.snapshot.snapshot_id)   # the original is still rejected
        P.validate_segment(d['derived_content'],'C',self.bundle,self.snapshot.snapshot_id)
    def test_tampering_with_narrative_allocation_or_numbers_is_refused(self):
        d,content=self.derivative()
        for mutate in (lambda x:x['sections'][SECTION].__setitem__('summary','Changed narrative'),lambda x:x['allocations']['primary']['entries'][0].__setitem__('amount',1.0),
                       lambda x:x['actions'][0].__setitem__('priority','LOW'),lambda x:x['sections']['stress_testing']['numerical_references'][0].__setitem__('field','recovery_required_pct')):
            with self.subTest():
                forged=copy.deepcopy(d);data=json.loads(forged['derived_content']);mutate(data);forged['derived_content']=json.dumps(data,separators=(',',':'));forged['derived_content_sha256']=R._sha(forged['derived_content'])
                with self.assertRaises(R.ReviewError):R.verify_derivative(forged,content)
        with self.assertRaises(R.ReviewError):R.verify_derivative(d,content.replace('"completion": true','"completion":true')+' ')
    def test_derivative_has_its_own_identity_and_is_never_a_provider_response(self):
        d,content=self.derivative();self.assertTrue(d['derivative_id'].startswith('rd-'));self.assertNotEqual(d['derived_content_sha256'],d['original']['content_sha256'])
        self.assertFalse(d['representation']['untouched_provider_response']);self.assertFalse(d['representation']['independently_validated_live_generation'])
        self.assertEqual(d['status'],R.PROPOSED);self.assertEqual(d['approvals'],[]);self.assertIn('not an untouched provider response',d['statement'])
        again,_=self.derivative(content);self.assertEqual(again['derivative_id'],d['derivative_id'])
    def test_approval_requires_explicit_named_digest_bound_confirmation(self):
        d,_=self.derivative();c=d['corrections'][0]
        for kwargs in (dict(reviewer='Owner',digest=c['digest'],confirm=False),dict(reviewer='Owner',digest=c['digest'],confirm=None),dict(reviewer='',digest=c['digest'],confirm=True),
                       dict(reviewer='x',digest=c['digest'],confirm=True),dict(reviewer='Owner',digest='0'*64,confirm=True),dict(reviewer='<b>Owner</b>',digest=c['digest'],confirm=True)):
            with self.subTest(kwargs=kwargs),self.assertRaises(R.ReviewError):R.approve_correction(d,'C1',now=CLOCK,**kwargs)
        with self.assertRaises(R.ReviewError):R.approve_correction(d,'C9',reviewer='Owner',digest=c['digest'],confirm=True)
        self.assertEqual(d['status'],R.PROPOSED);self.assertEqual(d['corrections'][0]['state'],R.PROPOSED)
        approved=R.approve_correction(d,'C1',reviewer='Owner',digest=c['digest'],confirm=True,now=CLOCK)
        self.assertEqual(approved['status'],R.APPROVED);self.assertEqual(approved['corrections'][0]['approval'],dict(reviewer='Owner',approved_at='2026-12-23T01:00:00+00:00',digest=c['digest']))
        self.assertEqual(d['status'],R.PROPOSED)   # approval never mutates the proposal it was given
        with self.assertRaises(R.ReviewError):R.approve_correction(approved,'C1',reviewer='Owner',digest=c['digest'],confirm=True)
    def test_rejection_is_recorded_and_not_publishable(self):
        d,_=self.derivative();rejected=R.reject_correction(d,'C1',reviewer='Owner',now=CLOCK);self.assertEqual(rejected['status'],R.REJECTED)
        self.assertTrue(R.publication_blockers(rejected,snapshot_expired=False))
    def test_store_is_immutable_append_only_and_replays_after_restart(self):
        d,content=self.derivative()
        with tempfile.TemporaryDirectory() as tmp:
            original=Path(tmp)/'original.json';original.write_text(content,encoding='utf-8');before=original.read_bytes();store=R.ReviewStore(Path(tmp)/'reviews');store.create(d,content,extra_protected=[original])
            with self.assertRaises(R.ReviewError):store.create(d,content)
            self.assertEqual(R.ReviewStore(store.directory).load(d['derivative_id'])['status'],R.PROPOSED)
            store.approve(d['derivative_id'],'C1',reviewer='Owner',digest=d['corrections'][0]['digest'],confirm=True,now=CLOCK)
            restarted=R.ReviewStore(store.directory).load(d['derivative_id']);self.assertEqual(restarted['status'],R.APPROVED);self.assertEqual(restarted['approvals'][0]['reviewer'],'Owner')
            self.assertEqual(store.original_response(d['derivative_id']),content);self.assertEqual(original.read_bytes(),before)
            with self.assertRaises(R.ReviewError):store.approve(d['derivative_id'],'C1',reviewer='Owner',digest=d['corrections'][0]['digest'],confirm=True)
            proposal=store._file(d['derivative_id'],'.proposal.json');proposal.write_text(proposal.read_text().replace('app:health','app:portfolio'),encoding='utf-8')
            with self.assertRaises(R.ReviewError):store.load(d['derivative_id'])      # a tampered proposal is detected on load
    def test_store_rejects_forged_identifiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ('../x','rd-123','C:/x'):
                with self.assertRaises(R.ReviewError):R.ReviewStore(tmp).load(bad)
    def test_publication_requires_approval_and_never_extends_expiration(self):
        d,_=self.derivative();self.assertTrue(R.publication_blockers(d,snapshot_expired=False))
        approved=R.approve_correction(d,'C1',reviewer='Owner',digest=d['corrections'][0]['digest'],confirm=True,now=CLOCK)
        self.assertEqual(R.publication_blockers(approved,snapshot_expired=False),[]);self.assertTrue(R.publication_blockers(approved,snapshot_expired=True))


class CombinedValidationAndProvenance(Fixture,unittest.TestCase):
    def parts(self):return {k:segment_payload(copy.deepcopy(self.full),k,self.snapshot.snapshot_id) for k in 'AB'}
    def test_complete_validator_accepts_derivative_with_original_a_and_b(self):
        d,_=self.derivative();result=R.validate_combined(d,self.bundle,self.parts())
        self.assertTrue(result['passed'],result['errors']);self.assertEqual(result['blocking_findings'],[]);self.assertTrue(result['complete_validator']['passed'])
        self.assertEqual(result['complete_validator']['sections'],15)
    def test_valid_a_and_b_do_not_rescue_an_invalid_derivative(self):
        d,_=self.derivative();data=json.loads(d['derived_content']);data['sections']['stress_testing']['evidence_ids']=['fabricated:source'];d['derived_content']=json.dumps(data)
        self.assertFalse(R.validate_combined(d,self.bundle,self.parts())['passed'])
    def test_provenance_is_visible_in_view_and_export_and_distinguishes_history(self):
        from portfolio_ai_presentation import build_view,export_markdown
        d,_=self.derivative();state,_=self.go(self.provider(overrides={'C':lambda data:json.loads(d['derived_content'])})[0])
        self.assertFalse(state.error_message,state.error_detail)
        meta=R.mark_integrated_result(copy.deepcopy(state.integrated_result),d)
        self.assertNotIn('original_provider_content',meta);self.assertIn('assembled_content_with_reviewed_derivative',meta)
        self.assertEqual(meta['reviewed_derivative']['derivative_id'],d['derivative_id']);self.assertFalse(meta['reviewed_derivative']['untouched_provider_response'])
        self.assertEqual(meta['execution']['summary']['provider_requests'],0)
        self.assertEqual({r['segment']:r['status'] for r in meta['execution']['segments']},{'A':'original_validated_segment','B':'original_validated_segment','C':'reviewed_derivative'})
        current=export_markdown(build_view(meta,state.result_markdown,freshness='current'));old=export_markdown(build_view(meta,state.result_markdown,freshness='outdated'))
        for md in (current,old):
            for needle in ('REVIEWED DERIVATIVE — PROPOSED, NOT APPROVED','not an untouched provider response','verified:health / health_score','app:health / health_score',d['original']['source_sha256'],d['derivative_id']):self.assertIn(needle,md)
        self.assertIn('not live holdings',current);self.assertIn('must not be treated as current',old);self.assertNotIn('must not be treated as current',current)
        approved=R.approve_correction(d,'C1',reviewer='Owner',digest=d['corrections'][0]['digest'],confirm=True,now=CLOCK);meta['reviewed_derivative']=R.provenance_metadata(approved)
        md=export_markdown(build_view(meta,state.result_markdown,freshness='current'));self.assertIn('approved by Owner at December 22, 2026 at 8:00 PM EST (UTC 2026-12-23T01:00:00+00:00)',md)   # Eastern for the reader, UTC kept for audit;self.assertIn('not an untouched provider response',md)
    def test_ordinary_assessment_shows_no_derivative_banner(self):
        from portfolio_ai_presentation import build_view,export_markdown
        state,_=self.go(self.provider()[0]);self.assertFalse(state.error_message)
        view=build_view(state.integrated_result,state.result_markdown,freshness='current');self.assertIsNone(view['reviewed_derivative']);self.assertNotIn('REVIEWED DERIVATIVE',export_markdown(view))
    def test_saved_derivative_survives_persistence_and_restart(self):
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        from portfolio_ai_presentation import build_view,export_markdown
        d,_=self.derivative();state,_=self.go(self.provider(overrides={'C':lambda data:json.loads(d['derived_content'])})[0]);meta=R.mark_integrated_result(copy.deepcopy(state.integrated_result),d)
        db=Path(self.tmp.name)/'disposable.db';AIAnalysisSnapshotService(db).save('Review','offline',state.result_markdown,metadata=meta)
        saved=AIAnalysisSnapshotService(db).load();view=build_view(saved.metadata,saved.result_markdown,freshness='outdated')
        self.assertTrue(view['enhanced']);self.assertEqual(view['reviewed_derivative']['derivative_id'],d['derivative_id']);self.assertIn('REVIEWED DERIVATIVE',export_markdown(view))


if __name__=='__main__':unittest.main()
