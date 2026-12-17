"""Global manual request integration with simulated sources and temporary DBs."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tests.phase5a_fixtures import NOW,source,row,FakeRetriever
from tests.reproduce_phase2a import synthetic_portfolio
from research_store import ResearchStore
from financial_research import ResearchCollector
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
from nicegui_app.services.integrated_ai import execute_manual_analysis


class ResearchIntegrationTests(unittest.TestCase):
    """Research cannot change any Phase 1–4 calculation or execution boundary."""
    def setUp(self):
        # Collection and history views must share the explicit fixture clock.
        for target in ('research_evidence.utc_now','financial_research.utc_now'):
            clock=patch(target,return_value=NOW);clock.start();self.addCleanup(clock.stop)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'portfolio.db';self.service=AIAnalysisSnapshotService(self.path)
        self.snapshot,self.metrics=synthetic_portfolio();self.source=source()
        self.transport=FakeRetriever({'https://issuer.example/'+t+'.json':{'records':[row(ticker=t)]} for t in ('AA','BB')})
        self.collector=ResearchCollector(ResearchStore(Path(self.temp.name)/'public.sqlite'),[self.source],retriever=self.transport,enabled=True,now_factory=lambda:NOW)
        self.calls=[];self.stages=[];self.provider_fail=False;self.bad_claim=False

    def factory(self,**configuration):
        """Provider receives compact facts and cannot independently browse."""
        def chat_with_ai(model,prompt):
            self.calls.append(prompt)
            if self.provider_fail: raise TimeoutError('Synthetic provider unavailable')
            suffix=prompt.split('Return ONLY JSON matching this template.')[1]
            result=json.JSONDecoder().raw_decode(suffix[suffix.index('{'):])[0]
            result['portfolio_analysis']['summary']='Existing Analysis retained'
            if self.bad_claim:
                result['analysis_findings']=[dict(finding_id='invalid-research-correction',section='allocation_economic_exposure',
                    ticker='AA',metric='asset_type',proposed_classification='Bond Fund',observation='Invalid automatic classification proposal',
                    evidence_ids=['research:collection'])]
            return SimpleNamespace(content=json.dumps(result),model=model)
        return SimpleNamespace(chat_with_ai=chat_with_ai)

    def run_manual(self,collector=True):
        """Own exactly one deliberate global execution and its public-source stages."""
        return execute_manual_analysis(self.snapshot.inputs,self.metrics,'Review','mock','',service=self.service,
            client_factory=self.factory,portfolio_db_path=self.path,hd_historical_context={},external_context={},
            progress=self.stages.append,research_collector=self.collector if collector else None)

    def test_one_manual_request_collects_and_saves_research(self):
        state=self.run_manual();self.assertFalse(state.error_message)
        self.assertEqual(len(self.calls),1);self.assertEqual(state.context_diagnostics['provider_ai_requests'],1)
        summary=self.service.load().metadata['research']
        self.assertEqual(summary['external_requests'],2);self.assertEqual(summary['paid_research_requests'],0)
        self.assertEqual(summary['status_counts']['Verified'],2)

    def test_compact_evidence_is_not_authorized_as_phase5b_override(self):
        state=self.run_manual();registry=state.integrated_result['analysis_evidence']
        self.assertIn('research:collection',registry);self.assertFalse(registry['research:collection']['quantitative'])
        self.assertNotIn('amount_invested',json.dumps(registry['research:collection']))
        self.assertIn('Provider web search is disabled',self.calls[0])

    def test_researched_classification_proposal_cannot_apply(self):
        self.bad_claim=True;state=self.run_manual()
        self.assertTrue(state.error_message);self.assertEqual(self.service.count(),0)
        self.assertEqual(self.snapshot.inputs[0]['asset_type'],'Stock')

    def test_prices_values_scores_and_snapshot_inputs_unchanged(self):
        before=(self.snapshot.inputs_json,self.snapshot.payload_json,self.metrics.copy(deep=True))
        state=self.run_manual();self.assertFalse(state.error_message)
        self.assertEqual(before[0],self.snapshot.inputs_json);self.assertEqual(before[1],self.snapshot.payload_json)
        self.assertTrue(before[2].equals(self.metrics))
        self.assertEqual(state.integrated_result['validation']['health_basis']['overall'],self.snapshot.payload['health_score']['overall_score'])

    def test_public_failure_still_permits_one_assessment(self):
        self.transport.fail=True;state=self.run_manual()
        self.assertFalse(state.error_message);self.assertEqual(len(self.calls),1)
        self.assertEqual(state.integrated_result['research']['outcome'],'Some sources unavailable')

    def test_provider_failure_preserves_previous_success_and_research(self):
        self.run_manual();original=self.service.load().metadata
        self.provider_fail=True;failed=self.run_manual()
        self.assertTrue(failed.error_message);self.assertEqual(self.service.load().metadata['snapshot_id'],original['snapshot_id'])
        self.assertEqual(self.service.load().metadata['research'],original['research'])

    def test_fully_cached_execution_and_restart(self):
        first=self.run_manual();second=self.run_manual()
        self.assertFalse(second.error_message);self.assertEqual(len(self.calls),2)
        self.assertEqual(second.integrated_result['research']['external_requests'],0)
        restored=AIAnalysisSnapshotService(self.path).load()
        self.assertEqual(restored.metadata['research']['outcome'],'Verified cached evidence used')
        original_run=self.collector.store.load_run(first.integrated_result['research']['run_id'])
        self.assertEqual(original_run['snapshot_id'],first.integrated_result['snapshot_id'])

    def test_exports_keep_original_association_without_research_calls(self):
        state=self.run_manual();before=self.transport.requests
        export=self.service.load().to_dict()
        self.assertEqual(export['metadata']['research']['snapshot_id'],state.integrated_result['snapshot_id'])
        self.assertIn('## Public-source research',export['result_markdown'])
        self.assertEqual(self.transport.requests,before)

    def test_progress_research_stages_and_outcome(self):
        self.run_manual()
        for text in ('Checking cached financial evidence','Researching missing information','Verifying external sources',
                     'Comparing financial information','Validating financial calculations','Saving validated analysis'):
            self.assertIn(text,self.stages)

    def test_disabled_no_source_http_and_existing_schema_readable(self):
        with patch.dict('os.environ',{'PORTFOLIO_PUBLIC_RESEARCH_ENABLED':'false'}): state=self.run_manual(False)
        self.assertFalse(state.error_message);self.assertEqual(state.integrated_result['schema_version'],'1.4')
        self.assertEqual(state.integrated_result['research']['outcome'],'Research disabled');self.assertEqual(self.transport.requests,0)

    def test_bad_configuration_is_isolated(self):
        with patch('financial_research.configured_collector',side_effect=ValueError('Invalid public configuration')):
            state=self.run_manual(False)
        self.assertFalse(state.error_message);self.assertEqual(state.integrated_result['research']['outcome'],'Research unavailable')

    def test_no_paid_model_probe(self):
        state=self.run_manual();cap=state.integrated_result['provider_capabilities']
        self.assertEqual(cap['model'],'mock');self.assertFalse(cap['model_live_access_verified']);self.assertEqual(cap['paid_research_requests'],0)


if __name__=='__main__': unittest.main()
