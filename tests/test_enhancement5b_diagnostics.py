"""Synthetic reproduction of rejected JSON losing request-scoped measurements."""
from contextlib import closing
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from onemin_ai_client import _parse_success_response,_usage_diagnostic,OneMinAITimeoutError
from portfolio_ai import AIAnalysisState,run_ai_analysis
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture,complete_response,PROFILE


class AcceptanceDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows,cls.metrics,cls.snapshot=fixture(2)
        cls.validation=validate_financials(cls.snapshot.inputs,cls.snapshot.payload)

    def response(self,content,metadata=None):
        return _parse_success_response({'aiRecord':{'status':'SUCCESS','model':'gpt-4o-mini',
            'metadata':metadata or {},'teamUser':{'usedCredit':999,'email':'private@example.test'},
            'aiRecordDetail':{'resultObject':[content]}}},'gpt-4o-mini',200)

    def run_response(self,response,state=None):
        chat=Mock(return_value=response)
        result=run_ai_analysis(self.snapshot.payload,'Comprehensive Portfolio Review','gpt-4o-mini','',
            snapshot=self.snapshot,validation=self.validation,enhanced=True,state=state,
            client_factory=lambda **k:SimpleNamespace(chat_with_ai=chat))
        chat.assert_called_once()
        return result

    def test_only_request_scoped_usage_and_known_finish_reason_are_captured(self):
        response=self.response('{}',dict(credit=37.5,inputToken=80,outputToken=25,totalToken=105,finishReason='stop',prompt='secret',email='private@example.test'))
        diag=response.response_diagnostic
        self.assertEqual(diag['actual_provider_credits'],37.5)
        self.assertEqual(diag['actual_input_tokens'],80)
        self.assertEqual(diag['actual_output_tokens'],25)
        self.assertEqual(diag['actual_total_tokens'],105)
        self.assertEqual(diag['provider_finish_reason'],'stop')
        self.assertNotIn('secret',str(diag));self.assertNotIn('private@example.test',str(diag))
        self.assertNotIn('usedCredit',str(diag))

    def test_missing_usage_is_unknown_never_account_balance_or_estimated_credits(self):
        self.assertEqual(_usage_diagnostic({'teamUser':{'usedCredit':999},'metadata':{'creditReservation':{'usedCredit':10}}}),{})
        for metadata in (None,[], 'unknown'):
            self.assertEqual(_usage_diagnostic({'metadata':metadata}),{})

    def test_invalid_usage_cannot_break_valid_transport_or_become_credit_claim(self):
        for value in (True,-1,float('nan'),float('inf'),'42',{},10**1000):
            with self.subTest(value_type=type(value).__name__):
                self.assertEqual(_usage_diagnostic({'metadata':dict(credit=value,inputToken=value)}),{})
        self.assertEqual(_usage_diagnostic({'metadata':dict(inputToken=1.5,finishReason='private secret')}),{})

    def test_zero_usage_is_reported_as_zero(self):
        self.assertEqual(_usage_diagnostic({'metadata':{'credit':0}})['actual_provider_credits'],0)

    def test_comprehensive_markdown_formats_health_methodology_without_python_dicts(self):
        from portfolio_export import build_export_markdown
        payload=self.snapshot.payload
        payload['health_score']['methodology']={'version':'synthetic','weights':{'concentration':20},'alert_thresholds':{'concentration_pct':40}}
        before=json.dumps(payload,sort_keys=True)
        markdown=build_export_markdown(payload)
        self.assertIn('Health Score Basis: \n|',markdown)
        self.assertIn('Concentration',markdown)
        self.assertNotIn("{'version':",markdown)
        self.assertNotIn("{'concentration':",markdown)
        self.assertEqual(json.dumps(payload,sort_keys=True),before)
        payload['health_score']['methodology']='Legacy engine explanation'
        self.assertIn('Health Score Basis: Legacy engine explanation',build_export_markdown(payload))

    def test_incomplete_json_retains_usage_sizes_offsets_and_prior_success_without_retry(self):
        content=json.dumps(complete_response(self.snapshot))[:-1]
        previous=AIAnalysisState(result_markdown='Previous success',integrated_result={'previous':True})
        state=self.run_response(self.response(content,{'credit':37.5,'inputToken':80,'outputToken':25,'finishReason':'stop'}),previous)
        self.assertTrue(state.error_message)
        self.assertEqual(state.result_markdown,'Previous success')
        self.assertEqual(state.integrated_result,{'previous':True})
        diag=state.context_diagnostics
        self.assertEqual(diag['actual_provider_credits'],37.5)
        self.assertEqual(diag['response_bytes'],len(content.encode()))
        self.assertEqual(diag['response_characters'],len(content))
        self.assertEqual(diag['response_validation_failure']['error_type'],'JSONDecodeError')
        self.assertIn('position',diag['json_error_location'])
        self.assertGreaterEqual(diag['response_parsing_seconds'],0)
        self.assertNotIn(content,str(diag))
        self.assertEqual(diag['provider_finish_reason'],'stop')

    def test_valid_json_missing_required_section_still_rejected_with_usage(self):
        data=complete_response(self.snapshot);data['enhanced_assessment']['sections'].pop('data_quality_limitations')
        state=self.run_response(self.response(json.dumps(data),{'credit':37.5}))
        self.assertTrue(state.error_message)
        self.assertFalse(state.integrated_result)
        self.assertEqual(state.context_diagnostics['actual_provider_credits'],37.5)

    def test_success_credit_measurements_survive_snapshot_save_restore_and_export(self):
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        from portfolio_ai_presentation import build_view,export_markdown
        state=self.run_response(self.response(json.dumps(complete_response(self.snapshot)),{'credit':37.5,'inputToken':80}))
        self.assertFalse(state.error_message,state.error_detail)
        self.assertEqual(state.integrated_result['credit_usage'],37.5)
        with tempfile.TemporaryDirectory() as folder:
            service=AIAnalysisSnapshotService(Path(folder)/'portfolio.db')
            service.save('Comprehensive Portfolio Review','gpt-4o-mini',state.result_markdown,metadata=state.integrated_result)
            saved=service.load()
            markdown=export_markdown(build_view(saved.metadata,saved.result_markdown))
            self.assertIn('Actual provider credits: 37.5',markdown)
            self.assertEqual(saved.metadata['context_diagnostics']['actual_input_tokens'],80)

    def test_timeout_is_measured_without_retry_or_stale_response_diagnostics(self):
        chat=Mock(side_effect=OneMinAITimeoutError('Synthetic timeout'))
        state=AIAnalysisState(response_diagnostic={'actual_provider_credits':999})
        state=run_ai_analysis(self.snapshot.payload,'Comprehensive Portfolio Review','gpt-4o-mini','',snapshot=self.snapshot,
            validation=self.validation,enhanced=True,state=state,client_factory=lambda **k:SimpleNamespace(chat_with_ai=chat))
        self.assertTrue(state.error_message);chat.assert_called_once()
        self.assertGreaterEqual(state.context_diagnostics['provider_seconds'],0)
        self.assertNotIn('actual_provider_credits',state.context_diagnostics)
        self.assertEqual(state.response_diagnostic,{})

    def test_manual_workflow_keeps_success_usage_and_failure_duration(self):
        import sqlite3
        from investor_profile import InvestorProfileService
        from financial_research import disabled_bundle
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        for valid in (True,False):
            with self.subTest(valid=valid),tempfile.TemporaryDirectory() as folder:
                db=Path(folder)/'portfolio.db'
                with closing(sqlite3.connect(db)) as c,c:
                    c.execute('CREATE TABLE holdings (ticker TEXT,shares REAL,current_price REAL,amount_invested REAL,annual_div_per_share REAL)')
                    c.executemany('INSERT INTO holdings VALUES (?,?,?,?,?)',[(r['ticker'],r['shares'],r['current_price'],r['amount_invested'],r['annual_div_per_share']) for r in self.rows])
                InvestorProfileService(db).save(PROFILE);service=AIAnalysisSnapshotService(db)
                data=json.dumps(complete_response(self.snapshot));data=data if valid else data[:-1]
                response=self.response(data,{'credit':37.5})
                with patch('nicegui_app.services.integrated_ai.prepare_snapshot',return_value=self.snapshot):
                    state=execute_manual_analysis(self.rows,self.metrics,'Comprehensive Portfolio Review','gpt-4o-mini','',service=service,
                        portfolio_db_path=db,enhanced=True,adjustments=False,research_collector=SimpleNamespace(enabled=False,collect=lambda snapshot,stage:disabled_bundle(snapshot)),
                        client_factory=lambda **k:SimpleNamespace(chat_with_ai=lambda **k:response))
                self.assertEqual(bool(state.error_message),not valid,state.error_detail)
                self.assertEqual(state.context_diagnostics['actual_provider_credits'],37.5)
                self.assertGreaterEqual(state.context_diagnostics['request_duration_seconds'],0)
                if valid:self.assertEqual(service.load().metadata['credit_usage'],37.5)
                else:
                    self.assertIsNone(service.load())
                    self.assertEqual(state.context_diagnostics['persistence_status'],'not_saved')


if __name__=='__main__':unittest.main()
