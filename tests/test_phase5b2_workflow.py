"""One mocked AI assessment, atomic persistence, local reads and failures."""
import json,unittest,copy,sqlite3
from types import SimpleNamespace
from unittest.mock import patch
import tests.test_phase5b2_calculations as fixtures
from tests.phase5a_fixtures import FakeRetriever,NOW
from financial_research import ResearchCollector
from research_store import ResearchStore
from nicegui_app.services.integrated_ai import execute_manual_analysis,prepare_snapshot
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.exports import export_package
from research_calculations import current_adjusted,approved_package


class WorkflowTests(unittest.TestCase):
    fact=fixtures.AdjustmentTests.fact
    bundle=fixtures.AdjustmentTests.bundle
    view=fixtures.AdjustmentTests.view
    def setUp(self):
        fixtures.AdjustmentTests.setUp(self)
        self.service=AIAnalysisSnapshotService(self.path);self.calls=[];self.fail_provider=False;self.mutate=False
        self.transport=FakeRetriever({self.spec.url_for(self.request):{'records':[f.to_dict() for f in self.facts]}})
        self.collector=ResearchCollector(ResearchStore(self.path.parent/'public.sqlite'),[self.spec],retriever=self.transport,enabled=True,now_factory=lambda:NOW)
    def factory(self,**kw):
        def chat_with_ai(model,prompt):
            self.calls.append(prompt)
            if self.mutate:self.rows[0]['shares']=75
            if self.fail_provider:raise TimeoutError('simulated unavailable interpretation')
            suffix=prompt.split('Return ONLY JSON matching this template.')[1]
            result=json.JSONDecoder().raw_decode(suffix[suffix.index('{'):])[0]
            return SimpleNamespace(content=json.dumps(result),model=model)
        return SimpleNamespace(chat_with_ai=chat_with_ai)
    def manual(self,**kw):
        return execute_manual_analysis(self.rows,metrics_frame(self.rows),'Review','mock','',service=self.service,
            client_factory=self.factory,research_collector=self.collector,adjustments=True,yahoo_facts=[self.yahoo],
            portfolio_db_path=self.path,hd_historical_context={},external_context={},**kw)
    def test_one_consolidated_request_and_saved_original(self):
        state=self.manual();self.assertFalse(state.error_message,state.error_message);self.assertEqual(len(self.calls),1)
        saved=self.service.load_financial();self.assertAlmostEqual(saved['captured']['payload']['totals']['annual_income'],440)
        self.assertEqual(saved['original']['payload']['totals']['annual_income'],400);self.assertEqual(self.service.count(),1)
    def test_provider_failure_publishes_valid_finance_only(self):
        self.fail_provider=True;state=self.manual();self.assertTrue(state.error_message)
        saved=self.service.load_financial();self.assertAlmostEqual(saved['captured']['payload']['totals']['annual_income'],440);self.assertEqual(saved['ai_status'],'Unavailable');self.assertEqual(self.service.count(),0)
    def test_delayed_response_rejected_after_edit(self):
        self.mutate=True;state=self.manual();self.assertTrue(state.error_message);self.assertIsNone(self.service.load_financial())
    def test_explicit_publication_guard(self):
        state=self.manual(publication_guard=lambda:False);self.assertTrue(state.error_message);self.assertEqual(self.service.count(),0)
    def test_persistence_failure_leaves_previous(self):
        first=self.manual();original=self.service.load_financial()['revision']
        with patch.object(self.service,'_insert_financial',side_effect=sqlite3.OperationalError('simulated disk write failure')):
            second=self.manual()
        self.assertTrue(second.error_message);self.assertEqual(self.service.load_financial()['revision'],original);self.assertEqual(self.service.load().metadata['snapshot_id'],first.integrated_result['snapshot_id'])
    def test_tabs_exports_and_csv_consistent(self):
        self.manual();before=self.transport.requests
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):
            frame=metrics_frame(self.rows);options=dict(portfolio_db_path=self.path,hd_historical_context={},external_context={})
            capture=prepare_snapshot(self.rows,frame,'Review','mock','',**options)
            export=export_package(self.rows,frame,**options)
            analysis=approved_package('analysis',self.rows,frame,self.path,hd_historical_context={})
            insights=approved_package('insights',self.rows,frame,self.path,hd_historical_context={})
        self.assertAlmostEqual(capture.payload['totals']['annual_income'],440)
        self.assertAlmostEqual(json.loads(export['portfolio_export.json'])['totals']['annual_income'],440)
        self.assertAlmostEqual(analysis['totals']['total_estimated_annual_income'],440)
        self.assertIn('Research-backed financial changes',export['portfolio_export.md'])
        self.assertIn('400.0',export['holdings.csv']);self.assertEqual(self.transport.requests,before);self.assertEqual(len(self.calls),1)
    def test_excluded_sections_use_original(self):
        self.manual()
        from portfolio_analysis import build_analysis
        frame=metrics_frame(self.rows);baseline=build_analysis(frame)
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):package=approved_package('analysis',self.rows,frame,self.path,hd_historical_context={})
        self.assertEqual(package['concentration'],baseline['concentration']);self.assertEqual(package['contributions'],baseline['contributions'])
    def test_disabled_restores_yahoo_without_deleting_history(self):
        self.manual()
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'false'}):capture=prepare_snapshot(self.rows,metrics_frame(self.rows),'Review','mock','',portfolio_db_path=self.path,hd_historical_context={},external_context={})
        self.assertEqual(capture.payload['totals']['annual_income'],400);self.assertIsNotNone(self.service.load_financial())


if __name__=='__main__':unittest.main()
