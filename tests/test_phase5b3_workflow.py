"""Isolated publication, expiry, shared views and failure recovery for events."""
import copy,json,unittest
from datetime import timedelta
from unittest.mock import patch
from tests import test_phase5b2_workflow as previous
from tests import test_phase5b3_events as events
from tests.phase5a_fixtures import NOW,FakeRetriever
from financial_source_resolution import source_bindings
from financial_research import ResearchCollector
from research_store import ResearchStore
from research_calculations import current_adjusted,approved_package,AdjustmentValidationError
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.exports import export_package
from nicegui_app.services.integrated_ai import prepare_snapshot
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService


class EventWorkflowTests(unittest.TestCase):
    fact=events.EventTests.fact
    bundle=events.EventTests.bundle
    view=events.EventTests.view
    status=events.EventTests.status
    declaration=events.EventTests.declaration
    event=events.EventTests.event
    factory=previous.WorkflowTests.factory
    manual=previous.WorkflowTests.manual

    def setUp(self):
        events.EventTests.setUp(self)
        self.facts.append(self.status())
        self.service=AIAnalysisSnapshotService(self.path);self.calls=[];self.fail_provider=False;self.mutate=False
        self.transport=FakeRetriever({self.spec.url_for(self.request):{'records':[f.to_dict() for f in self.facts]}})
        self.collector=ResearchCollector(ResearchStore(self.path.parent/'public.sqlite'),[self.spec],retriever=self.transport,enabled=True,now_factory=lambda:NOW)

    def test_one_manual_request_propagates_everywhere(self):
        state=self.manual();self.assertFalse(state.error_message,state.error_message)
        self.assertEqual(len(self.calls),1)
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):
            frame=metrics_frame(self.rows);options=dict(hd_historical_context={},external_context={})
            a=approved_package('analysis',self.rows,frame,self.path,hd_historical_context={})
            i=approved_package('insights',self.rows,frame,self.path,hd_historical_context={})
            h=prepare_snapshot(self.rows,frame,'Review','mock','',portfolio_db_path=self.path,**options)
            export=export_package(self.rows,frame,portfolio_db_path=self.path,**options)
        self.assertEqual(a['totals']['total_estimated_annual_income'],0);self.assertEqual(i['totals']['annual_income'],0)
        self.assertEqual(h.payload['totals']['annual_income'],0);self.assertEqual(json.loads(export['portfolio_export.json'])['totals']['annual_income'],0)
        self.assertIn('Suspended',export['portfolio_export.md']);self.assertIn('400.0',export['holdings.csv'])
        self.assertEqual(len(h.payload['health_score']['subscores']),7);self.assertEqual(self.transport.requests,1)

    def test_restart_and_local_edits_never_restore_obsolete_income(self):
        self.manual();historical=copy.deepcopy(self.service.load_financial())
        reopened=AIAnalysisSnapshotService(self.path);self.assertEqual(reopened.load_financial(),historical)
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):
            for shares in (75,0,100,125):
                self.rows[0].update(shares=shares,current_price=60,amount_invested=40*shares)
                v=current_adjusted(self.rows,metrics_frame(self.rows),self.path,now=NOW,hd_historical_context={},external_context={})
                self.assertEqual(v.effective.payload['totals']['annual_income'],0)
            self.assertEqual(self.service.load_financial(),historical)
        self.assertEqual(len(self.calls),1);self.assertEqual(self.transport.requests,1)

    def test_expired_suspension_reapplication_is_explicit_not_reinstatement(self):
        self.manual()
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):
            v=current_adjusted(self.rows,metrics_frame(self.rows),self.path,now=NOW+timedelta(days=2),hd_historical_context={},external_context={})
        self.assertEqual(self.event(v)['status'],'Stale / unresolved');self.assertEqual(v.effective.payload['totals']['annual_income'],0)
        self.assertEqual(self.transport.requests,1);self.assertEqual(len(self.calls),1)

    def test_provider_failure_saves_finance_and_preserves_ai(self):
        self.manual();first=self.service.load();self.fail_provider=True
        state=self.manual();self.assertTrue(state.error_message)
        self.assertEqual(self.service.load().metadata['snapshot_id'],first.metadata['snapshot_id'])
        self.assertEqual(self.service.load_financial()['captured']['payload']['totals']['annual_income'],0)

    def test_feature_disabled_preserves_original_and_event_history(self):
        self.manual()
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'false'}):
            v=prepare_snapshot(self.rows,metrics_frame(self.rows),'Review','mock','',portfolio_db_path=self.path,hd_historical_context={},external_context={})
        self.assertEqual(v.payload['totals']['annual_income'],400);self.assertIsNotNone(self.service.load_financial())

    def test_forged_resolver_candidate_is_rejected_before_provider(self):
        from financial_source_resolution import resolve_sources,SourceResolution
        clean=self.bundle(self.facts[:-1])
        old=resolve_sources(self.rows,metrics_frame(self.rows),clean,self.bindings,enabled=True,now=NOW,yahoo_facts=[self.yahoo])
        with patch('research_calculations.resolve_sources',return_value=old):state=self.manual()
        self.assertTrue(state.error_message);self.assertEqual(len(self.calls),0);self.assertIsNone(self.service.load_financial())

    def test_delayed_edit_prevents_publication(self):
        self.mutate=True;state=self.manual()
        self.assertTrue(state.error_message);self.assertIsNone(self.service.load_financial())

    def test_summary_reports_actual_delta_and_pending_payment(self):
        self.manual();d=self.service.load_financial()['audit']['decisions'][0]
        self.assertEqual(d['dividend_event']['income_change']['difference'],-400)
        self.assertEqual(len(d['dividend_event']['pending_payments']),1)
        self.assertIn('Suspended',self.service.load().result_markdown)

    def test_failed_manual_retrieval_does_not_erase_expired_suspension(self):
        self.manual();future=NOW+timedelta(days=2)
        self.collector.now_factory=lambda:future;self.transport.fail=True
        with patch('research_calculations.utc_now',return_value=future),patch('research_evidence.utc_now',return_value=future),patch('financial_research.utc_now',return_value=future):
            state=self.manual()
        self.assertFalse(state.error_message,state.error_message)
        saved=self.service.load_financial();self.assertEqual(saved['captured']['payload']['totals']['annual_income'],0)
        self.assertEqual(saved['audit']['decisions'][0]['dividend_event']['status'],'Stale / unresolved')
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):
            v=current_adjusted(self.rows,metrics_frame(self.rows),self.path,now=future,hd_historical_context={},external_context={})
        self.assertEqual(v.effective.payload['totals']['annual_income'],0);self.assertEqual(len(self.calls),2)


if __name__=='__main__':unittest.main()
