"""Offline regression for strict C contracts and explicit, append-only attempt two."""
import copy,json,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import portfolio_ai_segments as P
import portfolio_enhanced_ai as E
from tests.test_ai5b4d_segmented import Harness,segment_payload

class ContractFixture(Harness):
    @classmethod
    def setUpClass(cls):
        cls.build();t=cls.bundle['inventory'][0]['ticker'];cls.bundle['references']['yahoo:'+t]=dict(kind='existing_evidence',ticker=t,values={})
    def valid(self):return segment_payload(copy.deepcopy(self.full),'C',self.snapshot.snapshot_id)
    def validate(self,d):return P.validate_segment(json.dumps(d),'C',self.bundle,self.snapshot.snapshot_id)
    def wrong_family(self):
        d=self.valid();i=next(i for i in self.bundle['references'] if not i.startswith(E.SECTION_FAMILIES['investment_opportunities']) and E.eligible_fields(self.bundle,i))
        d['sections']['investment_opportunities'].update(evidence_ids=[i],numerical_references=[dict(evidence_id=i,field=E.eligible_fields(self.bundle,i)[0])]);return d

class CandidateContract(ContractFixture,unittest.TestCase):
    def test_index_matches_validator_and_schema(self):
        expected={}
        for i,r in self.bundle['references'].items():
            if r.get('kind')=='existing_evidence' and r.get('ticker'):expected.setdefault(r['ticker'],[]).append(i)
        actual=E.research_candidate_evidence_index(self.bundle)
        self.assertEqual({t:set(ids) for t,ids in actual.items()},{t:set(ids) for t,ids in expected.items()})
        schema=P.segment_json_schema(self.bundle,self.snapshot.snapshot_id,'C')
        node=schema['$defs']['Candidate'];options=node.get('anyOf',[node])
        variants=[schema['$defs'][r['$ref'].rsplit('/',1)[-1]] if '$ref' in r else r for r in options]
        self.assertEqual(sorted(v['properties']['ticker']['enum'][0] for v in variants),sorted(actual) or [''])
    def test_rejects_eleven_candidates_independently(self):
        d=self.valid();t,ids=next(iter(E.research_candidate_evidence_index(self.bundle).items()));d['research_candidates']=[dict(ticker=t,reason='Review',evidence_ids=ids)]*11
        self.validate(d)
        from portfolio_ai_validation import collect_findings
        findings=collect_findings(d,self.bundle,'C',self.snapshot.snapshot_id)
        self.assertTrue(any(f['category']=='presentation' and not f['publication_blocked'] for f in findings))
    def test_rejects_wrong_ticker_evidence_independently(self):
        d=self.valid();t=self.bundle['inventory'][0]['ticker'];d['research_candidates']=[dict(ticker=t,reason='Review',evidence_ids=['holding:'+t])]
        with self.assertRaises(P.SegmentValidationError):self.validate(d)
    def test_rejects_long_reason_independently(self):
        d=self.valid();t,ids=next(iter(E.research_candidate_evidence_index(self.bundle).items()));d['research_candidates']=[dict(ticker=t,reason='x'*301,evidence_ids=ids)]
        self.validate(d)
        from portfolio_ai_validation import collect_findings
        findings=collect_findings(d,self.bundle,'C',self.snapshot.snapshot_id)
        self.assertTrue(any(f['category']=='presentation' and not f['publication_blocked'] for f in findings))
    def test_rejects_wrong_section_family_independently(self):
        with self.assertRaises(P.SegmentValidationError):self.validate(self.wrong_family())
    def test_empty_candidates_pass(self):
        d=self.valid();d['research_candidates']=[];self.validate(d)
    def test_section_limitation_count_independently(self):
        d=self.valid();d['sections']['investment_opportunities']['limitations']=['Review']*11
        self.validate(d)
        from portfolio_ai_validation import collect_findings
        findings=collect_findings(d,self.bundle,'C',self.snapshot.snapshot_id)
        self.assertTrue(any(f['category']=='presentation' and not f['publication_blocked'] for f in findings))
    def test_section_limitation_length_independently(self):
        d=self.valid();d['sections']['investment_opportunities']['limitations']=['x'*241]
        self.validate(d)
        from portfolio_ai_validation import collect_findings
        findings=collect_findings(d,self.bundle,'C',self.snapshot.snapshot_id)
        self.assertTrue(any(f['category']=='presentation' and not f['publication_blocked'] for f in findings))
    def test_exact_numerical_options_and_bounds_in_c_prompt(self):
        text=P.build_segment_prompt(key='C',context={},analysis_type='review',custom_question='',bundle=self.bundle,snapshot_id=self.snapshot.snapshot_id,compact_validation={},manifest={},disclosure='',system_prompt_builder=lambda *a:'')
        self.assertIn(json.dumps(P.strategy_field_contract(self.bundle),separators=(',',':')),text)
        self.assertIn('preferred 0..10',text)      # readability bounds stay in the contract
        options=P.numerical_reference_options(self.bundle,'C')
        self.assertNotIn(json.dumps(options,separators=(',',':')),text)       # Phase 5B.5: the exact pairs are enforced by the response schema, not repeated in the prompt
        for name,groups in options['sections'].items():
            actual={(i,f) for g in groups for i in options['groups'][g]['ids'] for f in options['fields'][options['groups'][g]['fields']]}
            self.assertEqual(actual,set(E.reference_candidates(self.bundle,name)))

class AttemptTwo(ContractFixture,unittest.TestCase):
    def setup_attempt(self):
        ledger=P.AdmissionLedger(Path(self.tmp.name)/'admissions');cp=P.CheckpointStore(Path(self.tmp.name)/'checkpoints');sid=self.snapshot.snapshot_id
        ledger.reserve(execution_id='first',snapshot_id=sid,key='C',model='model',transport='openai_compatible');ledger.record_outcome(sid,'C','failed',dict(category='financial_validation_failure'))
        args=dict(snapshot_id=sid,authorization_id='owner-attempt-two',owner_reference='explicit owner request',rejected_content=json.dumps(self.wrong_family()),bundle=self.bundle,checkpoints=cp,prompt_hash='corrected-prompt',contract_hash='corrected-contract')
        ctx={k:args[k] for k in ('authorization_id','bundle','checkpoints','prompt_hash','contract_hash')};return ledger,cp,args,ctx
    def test_concurrency_restart_and_originals(self):
        ledger,cp,args,ctx=self.setup_attempt();before={p:p.read_bytes() for p in ledger.directory.glob('*')};ledger.arm_attempt2(**args)
        def submit(n):
            try:ledger.reserve(execution_id=str(n),snapshot_id=self.snapshot.snapshot_id,key='C',model='model',transport='openai_compatible',attempt_context=ctx);return True
            except P.AdmissionError:return False
        with ThreadPoolExecutor(max_workers=4) as pool:self.assertEqual(sum(pool.map(submit,range(8))),1)
        ledger.record_outcome(self.snapshot.snapshot_id,'C','failed',dict(category='invalid_response'))
        for p,b in before.items():self.assertEqual(p.read_bytes(),b)
        with self.assertRaises(P.AdmissionError):P.AdmissionLedger(ledger.directory).reserve(execution_id='restart',snapshot_id=self.snapshot.snapshot_id,key='C',model='model',transport='openai_compatible',attempt_context=ctx)
        with self.assertRaises(P.AdmissionError):ledger.arm_attempt2(**{**args,'authorization_id':'third-attempt'})
    def test_owner_prompt_checkpoint_guards(self):
        ledger,cp,args,ctx=self.setup_attempt()
        with self.assertRaises(P.AdmissionError):ledger.arm_attempt2(**{**args,'owner_reference':''})
        ledger.arm_attempt2(**args)
        with self.assertRaises(P.AdmissionError):ledger.reserve(execution_id='wrong',snapshot_id=self.snapshot.snapshot_id,key='C',model='model',transport='openai_compatible',attempt_context={**ctx,'prompt_hash':'wrong'})
        cp.directory.mkdir();cp._path(self.snapshot.snapshot_id,'C').write_text('{}')
        with self.assertRaises(P.AdmissionError):ledger.reserve(execution_id='checkpoint',snapshot_id=self.snapshot.snapshot_id,key='C',model='model',transport='openai_compatible',attempt_context=ctx)
    def test_default_single_submission(self):
        ledger,cp,args,ctx=self.setup_attempt();ledger.arm_attempt2(**args)
        with self.assertRaises(P.AdmissionError):ledger.reserve(execution_id='default',snapshot_id=self.snapshot.snapshot_id,key='C',model='model',transport='openai_compatible')
