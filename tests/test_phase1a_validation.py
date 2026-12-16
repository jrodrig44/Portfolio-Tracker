"""Phase 1A synthetic production payloads; no private DBs or paid requests."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.integrated_ai import prepare_snapshot
from portfolio_validation import validate_financials, compact_validation_report
from portfolio_snapshot import capture_snapshot, freshness


class Phase1AValidationTests(unittest.TestCase):
    """Exercise independent math against real preparation/export functions."""
    def scenario(self, equate=0, basis=None, merrill=20):
        """Use the requested $350 HD / $10,000 other security scenario."""
        rows=[dict(ticker='HD',shares=merrill,amount_invested=6000 if merrill else 0,
                   current_price=350,annual_div_per_share=9,asset_type='Stock',sector='Consumer Cyclical'),
              dict(ticker='OTHER',shares=100,amount_invested=9000,current_price=100,
                   annual_div_per_share=5,asset_type='Stock',sector='Technology')]
        context=dict(available=True,reconciliation=dict(current_custody=dict(
            merrill_shares=merrill,equate_shares=equate,combined_beneficial_shares=merrill+equate,
            reconciliation_complete=True)),open_position={'equate_cost_basis':basis})
        with tempfile.TemporaryDirectory() as folder:
            return prepare_snapshot(rows,metrics_frame(rows),'Comprehensive Portfolio Review','mock','',
                portfolio_db_path=Path(folder)/'synthetic.db',hd_historical_context=context,external_context={})

    def findings(self,snapshot,payload=None):
        """Index portfolio findings without discarding holding-level evidence."""
        return {f['metric']:f for f in validate_financials(snapshot.inputs,payload or snapshot.payload)['findings'] if f['section']=='totals'}

    def test_merrill_historical_zero_equate(self):
        s=self.scenario(); f=self.findings(s)
        for metric,value in dict(portfolio_value=17000,cost_basis=15000,unrealized_gain=2000,annual_income=680,weighted_yield_pct=4).items():
            self.assertEqual(f[metric]['status'],'PASS',f[metric])
            self.assertAlmostEqual(f[metric]['independently_calculated_value'],value)

    def test_combined_unknown_basis(self):
        s=self.scenario(5); f=self.findings(s)
        for metric,value in dict(portfolio_value=18750,cost_basis=15000,unrealized_gain=2000,annual_income=725).items():
            self.assertEqual(f[metric]['status'],'PASS',f[metric])
            self.assertAlmostEqual(f[metric]['independently_calculated_value'],value)
        limited=[f for f in validate_financials(s.inputs,s.payload)['findings'] if f['metric'].startswith('complete_')]
        self.assertTrue(all(f['status']=='UNVERIFIABLE' for f in limited))

    def test_complete_basis(self):
        s=self.scenario(5,1500); f=self.findings(s)
        self.assertEqual(f['cost_basis']['independently_calculated_value'],16500)
        self.assertEqual(f['unrealized_gain']['independently_calculated_value'],2250)
        self.assertEqual(f['unrealized_gain']['status'],'PASS')

    def test_corrupt_total_and_duplicate_equate(self):
        s=self.scenario(5)
        for value in (20500,20500+1750):
            payload=s.payload;payload['totals']['portfolio_value']=value
            self.assertEqual(self.findings(s,payload)['portfolio_value']['status'],'FAIL')

    def test_equate_only(self):
        s=self.scenario(5,merrill=0); f=self.findings(s)
        self.assertEqual(f['portfolio_value']['independently_calculated_value'],11750)
        self.assertEqual(f['annual_income']['independently_calculated_value'],545)
        self.assertEqual(f['annual_income']['status'],'PASS')

    def test_conflicting_reconciliation(self):
        s=self.scenario(5);p=s.payload;p['validation_context']['hd_custody']['combined_beneficial_shares']=30
        f=validate_financials(s.inputs,p)['findings']
        self.assertTrue(any(x['metric']=='combined_beneficial_shares' and x['status']=='FAIL' for x in f))
        self.assertEqual(self.findings(s,p)['portfolio_value']['status'],'UNVERIFIABLE')

    def test_zero_precedes_stale_positive_distribution(self):
        s=self.scenario(); inputs=s.inputs
        inputs[0].update(annual_div_per_share=0,effective_annual_div_per_share=9,estimated_annual_distribution_per_share=12)
        f=validate_financials(inputs,s.payload)['findings']
        self.assertTrue(any(x['ticker']=='HD' and x['metric']=='annual_income' and x['independently_calculated_value']==0 for x in f))

    def test_production_dividend_precedence(self):
        """Suspensions, missing values, ETFs and REITs follow the same rule."""
        for asset in ('Stock','ETF','REIT'):
            for annual,effective,estimate,expected in ((0,9,12,0),(None,9,12,90),(None,None,12,120)):
                with self.subTest(asset=asset,annual=annual,effective=effective):
                    row=dict(ticker='SYN',shares=10,amount_invested=900,current_price=100,asset_type=asset,
                        annual_div_per_share=annual,effective_annual_div_per_share=effective,
                        estimated_annual_distribution_per_share=estimate,dividend_yield_pct=8)
                    metrics=metrics_frame([row])
                    self.assertEqual(metrics.iloc[0]['annual_income'],expected)

    def test_compaction_preserves_failures_and_local_report(self):
        s=self.scenario(5);p=s.payload;p['totals']['portfolio_value']=20500
        report=validate_financials(s.inputs,p);before=copy.deepcopy(report)
        compact=compact_validation_report(report)
        self.assertEqual(report,before)
        self.assertEqual(len(compact['critical_discrepancies']),report['summary']['FAIL'])
        self.assertEqual(compact['omitted_detail_count'],0)
        self.assertNotIn('validation_id',json.dumps(compact))

    def test_material_context_and_unknown_legacy(self):
        s=self.scenario(); saved=dict(fingerprint=s.fingerprint,material_fingerprint=s.material_fingerprint)
        p=s.payload;p['external_context']={'research':{'rating':'changed'}}
        changed=capture_snapshot(s.inputs,p,json.loads(s.configuration_json))
        self.assertEqual(freshness(saved,changed),'outdated')
        self.assertEqual(freshness({'schema_version':'legacy'},s),'unknown')

    def test_cached_market_fields_are_not_structural_research_changes(self):
        s=self.scenario();p=s.payload
        p['external_context']={'yahoo_metadata':[{'ticker':'HD','dividend_yield_pct':3,'dividend_rate':9,'market_cap':1000}]}
        original=capture_snapshot(s.inputs,p,json.loads(s.configuration_json))
        saved=dict(fingerprint=original.fingerprint,material_fingerprint=original.material_fingerprint)
        p['external_context']['yahoo_metadata'][0].update(dividend_yield_pct=2.9,market_cap=1100)
        moved=capture_snapshot(s.inputs,p,json.loads(s.configuration_json))
        self.assertEqual(freshness(saved,moved),'market_movement')
        p['external_context']['yahoo_metadata'][0]['dividend_rate']=0
        suspended=capture_snapshot(s.inputs,p,json.loads(s.configuration_json))
        self.assertEqual(freshness(saved,suspended),'outdated')

    def test_production_combined_payload_has_no_false_failures(self):
        for equate,basis,merrill in ((0,None,20),(0,1500,20),(5,None,20),(5,1500,20),(5,None,0)):
            with self.subTest(equate=equate,basis=basis,merrill=merrill):
                s=self.scenario(equate,basis,merrill)
                failures=[f for f in validate_financials(s.inputs,s.payload)['findings'] if f['status']=='FAIL']
                self.assertEqual(failures,[])

    def test_snowball_hd_excluded(self):
        s=self.scenario(5)
        findings=validate_financials(s.inputs,s.payload)['findings']
        f=next(f for f in findings if f['section']=='snowball' and f['metric']=='current_annual_income')
        self.assertEqual(f['independently_calculated_value'],500)
        self.assertEqual(f['status'],'PASS')

    def test_corrupt_concentration_and_hd_income(self):
        s=self.scenario(5)
        p=s.payload;p['totals']['largest_holding_weight_pct']=80
        self.assertEqual(self.findings(s,p)['largest_holding_weight_pct']['status'],'FAIL')
        p=s.payload;next(r for r in p['holdings'] if r['ticker']=='HD')['annual_income']=225
        self.assertTrue(any(f['ticker']=='HD' and f['metric']=='annual_income' and f['status']=='FAIL' for f in validate_financials(s.inputs,p)['findings']))

    def test_corrupt_hd_value_and_category_amount(self):
        s=self.scenario(5);p=s.payload
        next(r for r in p['holdings'] if r['ticker']=='HD')['market_value']=8750
        p['allocation']['asset_type'][0]['market_value']+=1750
        findings=validate_financials(s.inputs,p)['findings']
        self.assertTrue(any(f['ticker']=='HD' and f['metric']=='market_value' and f['status']=='FAIL' for f in findings))
        self.assertTrue(any(f['metric'].endswith('source_market_value') and f['status']=='FAIL' for f in findings))

    def test_fraction_and_percentage_weight_units(self):
        s=self.scenario(5);p=s.payload
        for row in p['holdings']:
            for key in ('portfolio_weight_pct','income_allocation_pct'): row[key]*=100
        p['holding_weight_unit']='percentage'
        findings=validate_financials(s.inputs,p)['findings']
        self.assertEqual([f for f in findings if f['section']=='allocation' and f['status']=='FAIL'],[])

    def test_missing_reconciliation_preserves_custody_checks(self):
        s=self.scenario(5);p=s.payload;p['validation_context']['hd_custody']={}
        findings=validate_financials(s.inputs,p)['findings']
        self.assertEqual(self.findings(s,p)['portfolio_value']['status'],'UNVERIFIABLE')
        self.assertTrue(any(f['ticker']=='HD' and f['metric']=='market_value' and f['status']=='PASS' for f in findings))
        self.assertEqual(self.findings(s,p)['cost_basis']['status'],'PASS')

    def test_grouped_limitations_keep_all_tickers(self):
        findings=[dict(status='UNVERIFIABLE',section='classification',metric='sector',ticker=t,explanation='Missing sector') for t in ('HD','O','NVDA')]
        compact=compact_validation_report(dict(findings=findings,summary={'UNVERIFIABLE':3}))
        self.assertEqual(len(compact['grouped_evidence_limitations']),1)
        self.assertEqual(compact['grouped_evidence_limitations'][0]['tickers'],['HD','O','NVDA'])
        self.assertEqual(compact['grouped_evidence_limitations'][0]['count'],3)

    def test_all_failures_retained_beyond_previous_limit(self):
        findings=[dict(status='FAIL',metric=f'value{i}',ticker=f'SYN{i}',application_value=10,independently_calculated_value=5,absolute_difference=5,explanation='Independent arithmetic') for i in range(200)]
        compact=compact_validation_report(dict(findings=findings,summary={'FAIL':200}))
        self.assertEqual(len(compact['critical_discrepancies']),200)
        self.assertEqual(compact['omitted_detail_count'],0)

    def test_warning_retained_and_pass_excluded(self):
        report=dict(summary={'WARNING':1,'PASS':1},findings=[dict(status='WARNING',metric='duplicate',ticker='HD',explanation='Review event'),dict(status='PASS',metric='secret_pass_marker')])
        compact=compact_validation_report(report)
        self.assertEqual(len(compact['actionable_warnings']),1)
        self.assertNotIn('secret_pass_marker',json.dumps(compact))

    def test_final_request_diagnostics_and_active_change(self):
        from types import SimpleNamespace
        from portfolio_ai import run_ai_analysis
        from portfolio_ai_response import response_template
        s=self.scenario(5);prompts=[];live_inputs=s.inputs
        def factory(**kwargs):
            """Capture only a synthetic prompt and emulate a concurrent edit."""
            def chat_with_ai(model,prompt):
                prompts.append(prompt)
                live_inputs[0]['shares']+=1
                return SimpleNamespace(content=json.dumps(response_template(s.snapshot_id)),model=model)
            return SimpleNamespace(chat_with_ai=chat_with_ai)
        report=validate_financials(s.inputs,s.payload)
        state=run_ai_analysis(s.payload,'Comprehensive Portfolio Review','mock','Synthetic instructions',
            snapshot=s,validation=report,client_factory=factory)
        self.assertEqual(state.error_message,'')
        self.assertEqual(len(prompts),1)
        self.assertEqual(state.context_diagnostics['request_chars'],len(prompts[0]))
        self.assertEqual(state.context_diagnostics['estimated_request_tokens'],(len(prompts[0])+3)//4)
        self.assertEqual(state.integrated_result['validation'],report)
        current=capture_snapshot(live_inputs,s.payload,json.loads(s.configuration_json))
        self.assertEqual(freshness(state.integrated_result,current),'outdated')
        self.assertEqual(state.integrated_result['fingerprint'],s.fingerprint)
