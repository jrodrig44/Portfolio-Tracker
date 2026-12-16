"""Synthetic Phase 1 behavior: independent arithmetic, strict responses and recovery.

All provider requests use an in-memory fake. Every SQLite write uses a temporary
portfolio; these tests cannot spend credits or alter production financial data.
"""
import copy
from contextlib import closing
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import pandas as pd
from portfolio_validation import validate_financials
from portfolio_snapshot import capture_snapshot, freshness
from portfolio_ai_response import response_template, validate_response
from nicegui_app.services.integrated_ai import prepare_snapshot, execute_manual_analysis
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
from nicegui_app.services.calculations import metrics_frame
from onemin_ai_client import OneMinAITimeoutError, OneMinAIAuthenticationError, OneMinAIInsufficientCreditsError


class IntegratedFoundationTests(unittest.TestCase):
    """Validate end-to-end foundation contracts without financial side effects."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.db'
        self.service=AIAnalysisSnapshotService(self.path)
        self.holdings=[dict(ticker='JEPI',shares=100,amount_invested=5200,current_price=58.5,annual_div_per_share=4,asset_type='ETF',sector=''),
                       dict(ticker='SCHD',shares=100,amount_invested=2500,current_price=30,annual_div_per_share=1,asset_type='ETF',sector='')]
        self.metrics=metrics_frame(self.holdings)
        self.options=dict(portfolio_db_path=self.path,history=[],hd_historical_context={},external_context={})
        self.snapshot=prepare_snapshot(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)

    def tearDown(self):
        self.tmp.cleanup()

    def run_manual(self,factory=None,**kwargs):
        return execute_manual_analysis(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',
            service=self.service,client_factory=factory or self.fake,**self.options,**kwargs)

    @staticmethod
    def fake(**kwargs):
        class Client:
            def chat_with_ai(self,model,prompt):
                # Read the requested association without manufacturing a second request.
                marker='Return ONLY JSON matching this template.'
                suffix=prompt.split(marker)[1]
                template=json.JSONDecoder().raw_decode(suffix[suffix.index('{'):])[0]
                template['comprehensive_assessment']='Synthetic assessment'
                assert 'Local validation findings:' in prompt and '8850' in prompt
                return SimpleNamespace(content=json.dumps(template),model=model,response_diagnostic={})
        return Client()

    def validation(self,payload=None,inputs=None):
        return validate_financials(inputs or self.snapshot.inputs,payload or self.snapshot.payload)

    def test_required_synthetic_totals(self):
        findings=self.validation()['findings'];by_metric={f['metric']:f for f in findings if f['section']=='totals'}
        for key,value in dict(portfolio_value=8850,cost_basis=7700,unrealized_gain=1150,annual_income=500,weighted_yield_pct=500/8850*100,largest_holding_weight_pct=5850/8850*100).items():
            self.assertAlmostEqual(by_metric[key]['independently_calculated_value'],value)
            self.assertEqual(by_metric[key]['status'],'PASS',by_metric[key])
        self.assertEqual(self.snapshot.payload['totals']['largest_holding'],'JEPI')
        self.assertEqual(by_metric['monthly_income']['independently_calculated_value'],500/12)

    def test_corrupt_financial_outputs_are_detected(self):
        changes=[('totals','portfolio_value',9850),('totals','annual_income',600),('totals','unrealized_gain',0),
                 ('totals','largest_holding','SCHD'),('holding','shares',110),('holding','annual_income',500),
                 ('holding','unrealized_gain',0),('holding','portfolio_weight_pct',10)]
        for section,key,value in changes:
            with self.subTest(key=key):
                payload=self.snapshot.payload
                (payload['totals'] if section=='totals' else payload['holdings'][0])[key]=value
                self.assertTrue(any(f['status']=='FAIL' for f in self.validation(payload)['findings']))

    def test_stale_income_after_sale(self):
        inputs=self.snapshot.inputs;inputs[0]['shares']=75
        findings=self.validation(inputs=inputs)['findings']
        self.assertTrue(any(f['metric']=='annual_income' and f['status']=='FAIL' for f in findings))

    def test_rounded_allocation_aggregation(self):
        payload=self.snapshot.payload;payload['allocation']={'asset_type':[{'market_value':5850.01},{'market_value':3000}]}
        finding=next(f for f in self.validation(payload)['findings'] if f['metric']=='asset_type')
        self.assertEqual(finding['status'],'PASS')

    def test_missing_and_zero_dividend_are_distinct(self):
        inputs=self.snapshot.inputs
        for key in ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share'): inputs[0][key]=None
        missing=self.validation(inputs=inputs)['findings']
        self.assertTrue(any(f['ticker']=='JEPI' and f['metric']=='annual_income' and f['status']=='UNVERIFIABLE' for f in missing))
        inputs[0]['annual_div_per_share']=0
        self.assertTrue(any(f['ticker']=='JEPI' and f['metric']=='annual_income' and f['independently_calculated_value']==0 for f in self.validation(inputs=inputs)['findings']))

    def test_closed_holding_and_legacy_cash_exclusion(self):
        rows=self.holdings+[dict(ticker='CLOSED',shares=0,amount_invested=100,current_price=10)]
        s=prepare_snapshot(rows,metrics_frame(rows),'Comprehensive Portfolio Review','mock','',available_cash=1000,**self.options)
        self.assertEqual(s.payload['totals']['portfolio_value'],8850)
        self.assertEqual(s.payload['totals']['holdings_count'],2)

    def test_immutable_snapshot(self):
        self.holdings[0]['shares']=7;self.metrics.loc[0,'current_price']=5
        detached=self.snapshot.payload;detached['totals']['portfolio_value']=0
        self.assertEqual(self.snapshot.payload['totals']['portfolio_value'],8850)
        self.assertEqual(self.snapshot.inputs[0]['shares'],100)

    def test_timestamp_independent_fingerprint(self):
        again=prepare_snapshot(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)
        self.assertNotEqual(again.snapshot_id,self.snapshot.snapshot_id)
        self.assertEqual(again.fingerprint,self.snapshot.fingerprint)

    def test_freshness_separates_prices_and_holdings(self):
        saved=dict(fingerprint=self.snapshot.fingerprint,material_fingerprint=self.snapshot.material_fingerprint)
        self.assertEqual(freshness(saved,self.snapshot),'current')
        self.metrics.loc[0,'current_price']=60
        changed=prepare_snapshot(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)
        self.assertEqual(freshness(saved,changed),'market_movement')
        self.holdings[0]['shares']=50
        changed=prepare_snapshot(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)
        self.assertEqual(freshness(saved,changed),'outdated')

    def test_strict_json_and_snapshot_association(self):
        valid=response_template(self.snapshot.snapshot_id)
        self.assertIsInstance(validate_response(json.dumps(valid),self.snapshot.snapshot_id,{'JEPI','SCHD'}),dict)
        for value in ('bad','{}','[]',json.dumps({**valid,'snapshot_id':'other'})):
            with self.subTest(value=value),self.assertRaises((ValueError,TypeError)):
                validate_response(value,self.snapshot.snapshot_id,{'JEPI'})

    def test_untrusted_findings_sources_and_executable_content(self):
        cases=[{'ticker':'UNKNOWN','observation':'x'}, {'observation':'x','score':101},
               {'observation':'x','percentage':float('nan')},{'observation':'<script>alert(1)</script>'},
               {'observation':'x','source':'https://example.com'},{'observation':'x','section':'contribution_allocation'}]
        for finding in cases:
            value=response_template(self.snapshot.snapshot_id);value['research_findings']=[finding]
            with self.subTest(finding=finding),self.assertRaises(ValueError):
                validate_response(json.dumps(value),self.snapshot.snapshot_id,{'JEPI'})

    def test_single_request_persist_restart_and_history(self):
        count=[]
        def factory(**kwargs):
            count.append(1);return self.fake(**kwargs)
        state=self.run_manual(factory)
        self.assertFalse(state.error_message,state.error_message)
        self.assertEqual(count,[1])
        saved=AIAnalysisSnapshotService(self.path).load()
        self.assertEqual(saved.metadata['validation']['summary'],state.integrated_result['validation']['summary'])
        self.assertIn('No live external research',saved.result_markdown)
        self.service.migrate_integrated();self.assertEqual(len(list(self.path.parent.glob('*.ai-backup-*'))),1)
        self.run_manual()
        import sqlite3
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM ai_analysis_history').fetchone()[0],2)

    def test_failed_attempt_preserves_last_success(self):
        good=self.run_manual();self.assertFalse(good.error_message)
        saved=self.service.load()
        for error in (OneMinAITimeoutError,OneMinAIAuthenticationError,OneMinAIInsufficientCreditsError):
            def failure(**kwargs): raise error('synthetic')
            state=self.run_manual(failure)
            self.assertTrue(state.error_message)
            self.assertEqual(self.service.load(),saved)
        def malformed(**kwargs):return SimpleNamespace(chat_with_ai=lambda **kw:SimpleNamespace(content='{}'))
        self.assertTrue(self.run_manual(malformed).error_message)
        self.assertEqual(self.service.load(),saved)

    def test_concurrent_browser_submissions_are_not_queued(self):
        entered=threading.Event();release=threading.Event();results=[]
        def slow(**kwargs):
            entered.set();release.wait(10);return self.fake(**kwargs)
        thread=threading.Thread(target=lambda:results.append(self.run_manual(slow)))
        thread.start()
        try:
            self.assertTrue(entered.wait(10))
            blocked=self.run_manual()
            self.assertIn('already running',blocked.error_message)
        finally:release.set();thread.join(15)
        self.assertFalse(thread.is_alive());self.assertFalse(results[0].error_message)

    def test_private_holding_fields_excluded(self):
        self.holdings[0].update(notes='PRIVATE_NOTE',account_number='SECRET_ACCOUNT',_holding_id=123,path='C:/private')
        snapshot=prepare_snapshot(self.holdings,metrics_frame(self.holdings),'Comprehensive Portfolio Review','mock','',**self.options)
        self.assertNotIn('PRIVATE_NOTE',snapshot.payload_json+snapshot.inputs_json)
        self.assertNotIn('SECRET_ACCOUNT',snapshot.payload_json+snapshot.inputs_json)
        self.assertNotIn('C:/private',snapshot.payload_json+snapshot.inputs_json)

    def test_render_refresh_export_have_no_execution_side_effect(self):
        with patch('portfolio_ai.OneMinAIClient.chat_with_ai',side_effect=AssertionError('Unexpected provider')):
            prepare_snapshot(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)
            self.validation()
            self.service.load()
        self.assertFalse(self.path.exists())

    def test_valid_synthetic_outputs_have_no_arithmetic_failures(self):
        self.assertEqual([f for f in self.validation()['findings'] if f['status']=='FAIL'],[])

    def test_hd_external_basis_is_unverifiable(self):
        inputs=self.snapshot.inputs;inputs[0]['ticker']='HD'
        payload=self.snapshot.payload;payload['hd_historical_context']={'available':True}
        finding=next(f for f in self.validation(payload,inputs)['findings'] if f['section']=='totals' and f['metric']=='unrealized_gain')
        self.assertEqual(finding['status'],'UNVERIFIABLE')

    def test_transaction_arithmetic_and_reversed_exclusion(self):
        payload=self.snapshot.payload
        sale=dict(ticker='JEPI',transaction_type='SELL',transaction_status='ACTIVE',shares=25,price_per_share=58.5,
            gross_proceeds=1462.5,net_proceeds=1462.5,explicit_fees=0,proceeds_adjustment=0,cost_basis_sold=1300,
            cost_basis_method='AVERAGE_COST_ESTIMATE',realized_gain_loss=162.5,shares_before=100,shares_after=75,
            cost_basis_before=5200,cost_basis_after=3900)
        payload['transaction_evidence']=[sale,{**sale,'transaction_status':'REVERSED','realized_gain_loss':9000}]
        payload['transaction_summary']={'lifetime_realized':162.5}
        self.assertFalse(any(f['status']=='FAIL' for f in self.validation(payload)['findings'] if f['section']=='transactions'))
        sale['realized_gain_loss']=500
        self.assertTrue(any(f['status']=='FAIL' for f in self.validation(payload)['findings'] if f['metric'].endswith('realized_gain_loss')))

    def test_response_size_and_html_sanitization(self):
        template=response_template(self.snapshot.snapshot_id);template['comprehensive_assessment']='<b>Observation</b>'
        result=validate_response(json.dumps(template),self.snapshot.snapshot_id,{'JEPI'})
        self.assertIn('&lt;b&gt;',result['comprehensive_assessment'])
        with self.assertRaises(ValueError):validate_response(' '*200001,self.snapshot.snapshot_id,{'JEPI'})

    def test_migration_preserves_legacy_report_history(self):
        self.service.save('Old','legacy','Legacy report')
        self.service.migrate_integrated();self.service.migrate_integrated()
        self.assertEqual(self.service.load().result_markdown,'Legacy report')
        import sqlite3
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute('SELECT result_markdown FROM ai_analysis_history').fetchone()[0],'Legacy report')

    def test_failure_logging_excludes_payload_and_secrets(self):
        def failure(**kwargs):raise OneMinAIAuthenticationError('PRIVATE_RAW_KEY')
        with self.assertLogs('portfolio_tracker',level='INFO') as logs:self.run_manual(failure)
        self.assertNotIn('PRIVATE_RAW_KEY',' '.join(logs.output))
        self.assertNotIn('5200',' '.join(logs.output))


    def test_equivalent_numeric_inputs_have_same_fingerprint(self):
        self.holdings[0]['shares']=100.0
        again=prepare_snapshot(self.holdings,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)
        self.assertEqual(again.fingerprint,self.snapshot.fingerprint)

    def test_regenerated_research_timestamp_does_not_invalidate(self):
        payload=self.snapshot.payload
        payload['supplemental_investment_intelligence']=[{'ticker':'JEPI','generated_at':'2026-01-01','fundamental_metrics':{'beta':1}}]
        first=capture_snapshot(self.snapshot.inputs,payload,{})
        payload['supplemental_investment_intelligence'][0]['generated_at']='2026-02-01'
        second=capture_snapshot(self.snapshot.inputs,payload,{})
        self.assertEqual(first.fingerprint,second.fingerprint)



if __name__=='__main__':unittest.main()
