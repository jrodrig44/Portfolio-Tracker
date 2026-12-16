"""Phase 2 behavioral tests with synthetic production calculations and fake AI.

All SQLite files live in temporary directories; no paid provider or Yahoo
transport is needed for evidence, scenarios, freshness or presentation tests.
"""
import copy
import json
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.integrated_ai import prepare_snapshot,execute_manual_analysis
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
from nicegui_app.services.analysis_intelligence import (
    APPROVED_SECTIONS,build_analysis_intelligence,calculate_projection_scenario,research_sector_exposure)
from portfolio_ai_response import response_template,validate_response
from portfolio_analysis_evidence import AnalysisEvidence,evidence_registry,normalize_sector_weights,validate_analysis_finding
from portfolio_snapshot import capture_snapshot


class AnalysisIntelligenceTests(unittest.TestCase):
    """Verify current math, source gates and scoped saved-result presentation."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.db'
        self.rows=[dict(ticker='JEPI',shares=100,amount_invested=5200,current_price=58.5,annual_div_per_share=4,asset_type='ETF',sector='Unclassified'),
                   dict(ticker='SCHD',shares=100,amount_invested=2500,current_price=30,annual_div_per_share=1,asset_type='ETF',sector='Unclassified')]
        self.metrics=metrics_frame(self.rows);self.options=dict(portfolio_db_path=self.path,hd_historical_context={},external_context={})
        self.snapshot=self.capture()
        self.saved=dict(fingerprint=self.snapshot.fingerprint,material_fingerprint=self.snapshot.material_fingerprint,
            generated_at=self.snapshot.generated_at,structured_result=response_template(self.snapshot.snapshot_id))
        self.stamp=datetime.now(timezone.utc).isoformat()

    def tearDown(self):
        self.tmp.cleanup()

    def capture(self):
        """Build actual production export/snapshot contracts, without enrichment."""
        return prepare_snapshot(self.rows,self.metrics,'Comprehensive Portfolio Review','mock','',**self.options)

    def view(self,snapshot=None,saved=None):
        """Return a pure presentation over fresh inputs and optional saved result."""
        return build_analysis_intelligence(snapshot or self.snapshot,self.saved if saved is None else saved,self.metrics,{})

    def finding(self,**overrides):
        """Use a valid source-referenced finding as a mutation boundary fixture."""
        return dict(dict(finding_id='allocation-1',section='allocation_economic_exposure',ticker='JEPI',
                         metric='overlap',observation='Synthetic overlap review',severity='info',evidence_ids=['portfolio:inputs']),**overrides)

    def test_required_financial_values_and_verified_cards(self):
        totals=self.snapshot.payload['totals']
        for key,value in dict(portfolio_value=8850,cost_basis=7700,unrealized_gain=1150,annual_income=500,monthly_income=500/12,weighted_yield_pct=500/8850*100).items():
            self.assertAlmostEqual(totals[key],value)
        self.assertTrue(all(v.status=='Verified' for v in self.view().metrics))
        self.assertEqual(totals['largest_holding'],'JEPI')

    def test_failure_cannot_be_overridden_by_positive_ai(self):
        p=self.snapshot.payload;p['totals']['annual_income']=99999
        s=capture_snapshot(self.snapshot.inputs,p,json.loads(self.snapshot.configuration_json))
        self.saved['structured_result']['portfolio_analysis']['summary']='Everything is perfect'
        metric=next(v for v in self.view(s).metrics if v.label=='Annual income')
        self.assertEqual(metric.status,'Calculation discrepancy')
        self.assertEqual(metric.findings[0]['independently_calculated_value'],500)

    def test_no_analysis_keeps_math_and_all_sections(self):
        model=self.view(saved={})
        self.assertEqual(set(model.sections),set(APPROVED_SECTIONS))
        self.assertTrue(all(v.status=='Verified' for v in model.metrics))
        self.assertEqual(model.ai_status,'Not yet analyzed')
        self.assertEqual(self.snapshot.payload['totals']['portfolio_value'],8850)

    def test_missing_evidence_is_not_verified(self):
        inputs=self.snapshot.inputs;inputs[0]['current_price']=None
        s=capture_snapshot(inputs,self.snapshot.payload,json.loads(self.snapshot.configuration_json))
        saved={**self.saved,'fingerprint':s.fingerprint,'material_fingerprint':s.material_fingerprint}
        metric=next(v for v in self.view(s,saved).metrics if v.label=='Valuation')
        self.assertEqual(metric.status,'Insufficient calculation evidence')

    def test_hd_known_basis_and_beneficial_scope(self):
        from tests.test_phase1a_validation import Phase1AValidationTests
        s=Phase1AValidationTests().scenario(5)
        rows=[dict(ticker='HD',shares=20,amount_invested=6000,current_price=350,annual_div_per_share=9,asset_type='Stock',sector='Consumer Cyclical'),
              dict(ticker='OTHER',shares=100,amount_invested=9000,current_price=100,annual_div_per_share=5,asset_type='Stock',sector='Technology')]
        saved={**self.saved,'fingerprint':s.fingerprint,'material_fingerprint':s.material_fingerprint}
        model=build_analysis_intelligence(s,saved,metrics_frame(rows),{})
        gain=next(v for v in model.metrics if v.label=='Unrealized gain/loss (known basis)')
        self.assertEqual(gain.status,'Verified');self.assertEqual(gain.findings[0]['independently_calculated_value'],2000)

    def test_findings_route_only_to_approved_sections(self):
        result=self.saved['structured_result']
        for section in APPROVED_SECTIONS:
            result['analysis_findings'].append(self.finding(finding_id=section,section=section,metric='evidence_limitations',observation=section))
        model=self.view()
        for section in APPROVED_SECTIONS:
            self.assertEqual(model.sections[section].observations[0]['observation'],section)
        self.assertFalse({'concentration','contribution_allocation','yahoo','portfolio_insights','portfolio_health'}&set(model.sections))

    def test_legacy_schema_remains_readable(self):
        result=response_template(self.snapshot.snapshot_id);result['schema_version']='1.0';result.pop('analysis_findings')
        result['portfolio_analysis']['income_quality']='Legacy dividend assessment'
        parsed=validate_response(json.dumps(result),self.snapshot.snapshot_id,{'JEPI','SCHD'})
        model=self.view(saved={**self.saved,'structured_result':parsed})
        self.assertEqual(model.sections['income_quality'].observations[0]['observation'],'Legacy dividend assessment')

    def test_old_markdown_only_result_is_unknown(self):
        model=self.view(saved={'schema_version':'legacy'})
        self.assertEqual(model.freshness,'unknown')
        self.assertTrue(all(v.status=='Verified' for v in model.metrics))
        self.assertEqual(model.ai_status,'Unknown')

    def test_unknown_sections_tickers_metrics_and_sources_rejected(self):
        registry=evidence_registry(self.snapshot.payload)
        for edits in (dict(section='contribution_allocation'),dict(ticker='PRIVATE'),dict(metric='arbitrary_sql'),
                      dict(evidence_ids=['https://example.com']),dict(source='https://example.com')):
            with self.subTest(edits=edits),self.assertRaises(ValueError): validate_analysis_finding(self.finding(**edits),{'JEPI','SCHD'},registry)

    def test_unsafe_text_and_nonfinite_assumptions_rejected(self):
        registry=evidence_registry(self.snapshot.payload)
        for edits in (dict(observation='<script>alert(1)</script>'),dict(proposed_return_pct=float('nan'),section='projections_milestones'),dict(evidence_ids='portfolio:inputs')):
            with self.subTest(edits=edits),self.assertRaises(ValueError): validate_analysis_finding(self.finding(**edits),{'JEPI','SCHD'},registry)

    def test_source_security_identity_checked(self):
        registry={'other':AnalysisEvidence('other','SCHD','Synthetic')}
        with self.assertRaises(ValueError): validate_analysis_finding(self.finding(evidence_ids=['other']),{'JEPI','SCHD'},registry)

    def test_unsupported_financial_output_cannot_replace_authoritative_data(self):
        registry=evidence_registry(self.snapshot.payload)
        with self.assertRaises(ValueError): validate_analysis_finding({**self.finding(),'portfolio_value':99999},{'JEPI','SCHD'},registry)
        self.assertEqual(self.snapshot.payload['totals']['portfolio_value'],8850)

    def test_unsupported_classification_rejected(self):
        with self.assertRaises(ValueError): validate_analysis_finding(self.finding(metric='economic_exposure',proposed_classification='Bonds'),{'JEPI'},evidence_registry(self.snapshot.payload))

    def test_supported_bond_etf_classification_comparison(self):
        self.options['external_context']={'supplemental_investment_intelligence':[dict(ticker='JEPI',quote_type='ETF',fund_category='Intermediate Core Bond',retrieved_at=self.stamp)]}
        s=self.capture();registry=evidence_registry(s.payload)
        finding=self.finding(metric='economic_exposure',proposed_classification='Bonds',evidence_ids=['intelligence:JEPI'])
        clean=validate_analysis_finding(finding,{'JEPI','SCHD'},registry)
        saved={**self.saved,'fingerprint':s.fingerprint,'material_fingerprint':s.material_fingerprint,
            'structured_result':{**self.saved['structured_result'],'analysis_findings':[clean]}}
        model=self.view(s,saved);comparison=model.sections['allocation_economic_exposure'].comparisons[0]
        self.assertEqual(comparison['baseline_classification'],'Equities')
        self.assertEqual(comparison['research_informed_classification'],'Bonds')
        self.assertAlmostEqual(comparison['allocation_impact_pct'],5850/8850*100)
        comparisons=model.sections['allocation_economic_exposure'].comparisons
        self.assertEqual(sum(r['research_informed_category_value'] for r in comparisons),8850)
        self.assertEqual(self.rows[0]['asset_type'],'ETF')

    def test_sector_units_and_missing_residual_preserved(self):
        for weights,unit in (({'Technology':.6,'Financial Services':.3},'fraction'),({'Technology':60,'Financial Services':30},'percent')):
            registry={'fund:JEPI':AnalysisEvidence('fund:JEPI','JEPI','Yahoo Finance',self.stamp,dict(sector_weights=weights,weight_unit=unit),True)}
            records,unresolved,_=research_sector_exposure(self.metrics,registry)
            self.assertAlmostEqual(sum(r['research_informed_market_value'] for r in records)+sum(r['unresolved_market_value'] for r in unresolved),8850)
            self.assertTrue(any(r['ticker']=='JEPI' and abs(r['unresolved_market_value']-585)<.01 for r in unresolved))

    def test_invalid_weights_timestamps_and_totals_rejected(self):
        cases=[({'Tech':1.2},'fraction',self.stamp),({'Tech':80,'Energy':40},'percent',self.stamp),
               ({'Tech':-1},'fraction',self.stamp),({'Tech':True},'fraction',self.stamp),
               ({'Tech':.5},'unknown',self.stamp),({'Tech':.5},'fraction',None),
               ({'Tech':.5},'fraction',(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat())]
        for weights,unit,stamp in cases:
            with self.subTest(weights=weights,unit=unit),self.assertRaises(ValueError): normalize_sector_weights(weights,unit,stamp)

    def test_direct_and_underlying_not_double_counted(self):
        rows=[dict(ticker='DIRECT',shares=10,amount_invested=900,current_price=100,annual_div_per_share=0,asset_type='Stock',sector='Technology')]+self.rows
        registry={'fund:JEPI':AnalysisEvidence('fund:JEPI','JEPI','Yahoo Finance',self.stamp,dict(sector_weights={'Technology':1},weight_unit='fraction'),True)}
        records,unresolved,_=research_sector_exposure(metrics_frame(rows),registry)
        self.assertEqual(records,[dict(sector='Technology',research_informed_market_value=6850)])
        self.assertEqual(sum(r['unresolved_market_value'] for r in unresolved),3000)

    def test_income_uses_security_appropriate_limitations(self):
        self.rows.extend([dict(ticker='O',shares=10,amount_invested=500,current_price=60,annual_div_per_share=3,asset_type='REIT'),
                          dict(ticker='AGG',shares=10,amount_invested=900,current_price=100,annual_div_per_share=4,asset_type='Bond Fund')])
        self.metrics=metrics_frame(self.rows);s=self.capture()
        rows={r['ticker']:r for r in self.view(s).sections['income_quality'].comparisons}
        self.assertIn('FFO/AFFO',rows['O']['reason']);self.assertIn('option',rows['JEPI']['reason']);self.assertIn('rate sensitivity',rows['AGG']['reason'])
        self.assertTrue(all(r['evidence_quality']=='Insufficient information' for r in rows.values()))

    def test_legitimate_zero_dividend_retained(self):
        self.rows[0]['annual_div_per_share']=0;self.metrics=metrics_frame(self.rows);s=self.capture()
        self.assertEqual(s.payload['totals']['annual_income'],100)
        self.assertIn('Explicit annual dividend is zero',self.view(s).sections['income_quality'].comparisons[0]['reason'])

    def test_projection_reference_zero_negative_and_positive(self):
        for rate in (0,-2,1,4,8,12):
            record=AnalysisEvidence('synthetic:return',None,'Synthetic documented assumption',self.stamp,
                dict(expected_return_pct=rate,return_unit='percentage_points',return_kind='total_return'),True)
            for years in (10,20):
                result=calculate_projection_scenario(10000,280,rate,years,record)
                expected=10000
                for _ in range(years*26): expected=expected*(1+rate/100/26)+280
                self.assertAlmostEqual(result['estimated_value'],expected,places=5)
                self.assertEqual(result['annual_contribution'],7280)
                self.assertIn('dividends included',result['dividend_growth_assumption'])

    def test_projection_missing_invalid_or_unsupported_assumptions(self):
        record=AnalysisEvidence('x',None,'Synthetic',data=dict(expected_return_pct=8,return_unit='percentage_points',return_kind='total_return'),quantitative=True)
        for rate in (None,float('nan'),-100,101,.08):
            with self.subTest(rate=rate),self.assertRaises(ValueError): calculate_projection_scenario(10000,280,rate,10,record)
        with self.assertRaises(ValueError): calculate_projection_scenario(10000,280,8,10,AnalysisEvidence('x',None,'AI output'))

    def test_baseline_projection_and_snowball_preserved(self):
        before=copy.deepcopy(self.snapshot.payload)
        self.view()
        after=self.snapshot.payload
        self.assertEqual(before['projections'],after['projections']);self.assertEqual(before['snowball'],after['snowball'])
        self.assertEqual(before['contributions'],after['contributions']);self.assertEqual(before['concentration'],after['concentration'])

    def test_outdated_research_values_withheld(self):
        self.saved['structured_result']['analysis_findings']=[self.finding(section='projections_milestones',metric='annual_return',proposed_return_pct=8,evidence_ids=['baseline:projection'])]
        self.rows[0]['shares']=75;self.metrics=metrics_frame(self.rows);s=self.capture()
        model=self.view(s)
        self.assertEqual(model.freshness,'outdated')
        self.assertEqual(model.sections['projections_milestones'].comparisons,())
        self.assertEqual(s.payload['totals']['portfolio_value'],7387.5)
        self.assertEqual(s.payload['totals']['cost_basis'],7700) # A real sale adjusts basis; direct edit intentionally does not.

    def test_sale_and_reversal_financial_values(self):
        self.rows[0].update(shares=75,amount_invested=3900);self.metrics=metrics_frame(self.rows);s=self.capture()
        totals=s.payload['totals']
        for key,value in dict(portfolio_value=7387.5,cost_basis=6400,unrealized_gain=987.5,annual_income=400,monthly_income=400/12).items(): self.assertAlmostEqual(totals[key],value)
        self.assertEqual(self.view(s).freshness,'outdated')
        self.rows[0].update(shares=100,amount_invested=5200);self.metrics=metrics_frame(self.rows)
        self.assertEqual(self.capture().payload['totals']['portfolio_value'],8850)

    def test_market_movement_and_timestamp_only_changes(self):
        self.metrics.loc[0,'current_price']=60;s=self.capture()
        self.assertEqual(self.view(s).freshness,'market_movement')
        p=self.snapshot.payload;p['external_context']['retrieved_at']='2099-01-01'
        changed=capture_snapshot(self.snapshot.inputs,p,json.loads(self.snapshot.configuration_json))
        self.assertEqual(self.view(changed).freshness,'current')

    def test_single_manual_request_persistence_failure_and_restart(self):
        service=AIAnalysisSnapshotService(self.path);calls=[]
        def factory(**kwargs):
            def chat_with_ai(model,prompt):
                calls.append(prompt)
                suffix=prompt.split('Return ONLY JSON matching this template.')[1]
                template=json.JSONDecoder().raw_decode(suffix[suffix.index('{'):])[0]
                template['analysis_findings']=[self.finding()]
                return SimpleNamespace(content=json.dumps(template),model=model)
            return SimpleNamespace(chat_with_ai=chat_with_ai)
        state=execute_manual_analysis(self.rows,self.metrics,'Comprehensive Portfolio Review','mock','',service=service,client_factory=factory,**self.options)
        self.assertEqual(state.error_message,'');self.assertEqual(len(calls),1)
        self.assertEqual(state.context_diagnostics['request_chars'],len(calls[0]))
        restored=AIAnalysisSnapshotService(self.path).load()
        self.assertEqual(self.view(saved=restored.metadata).freshness,'current')
        before=restored.result_markdown
        bad=lambda **kwargs:SimpleNamespace(chat_with_ai=lambda **kw:SimpleNamespace(content='{}',model='mock'))
        failed=execute_manual_analysis(self.rows,self.metrics,'Comprehensive Portfolio Review','mock','',service=service,client_factory=bad,**self.options)
        self.assertTrue(failed.error_message)
        self.assertEqual(service.load().result_markdown,before)

    def test_render_has_no_provider_or_yahoo_request(self):
        with patch('onemin_ai_client.OneMinAIClient.chat_with_ai',side_effect=AssertionError('No provider during presentation')),patch('yfinance.Ticker',side_effect=AssertionError('No Yahoo during presentation')):
            self.view();self.view(saved={})

    def test_duplicate_finding_identity_rejected(self):
        result=response_template(self.snapshot.snapshot_id);result['analysis_findings']=[self.finding(),self.finding()]
        with self.assertRaises(ValueError): validate_response(json.dumps(result),self.snapshot.snapshot_id,{'JEPI','SCHD'},evidence_registry(self.snapshot.payload))

    def test_expired_classification_evidence_rejected(self):
        self.options['external_context']={'supplemental_investment_intelligence':[dict(ticker='JEPI',quote_type='ETF',fund_category='Treasury Bond',retrieved_at=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat())]}
        registry=evidence_registry(self.capture().payload)
        with self.assertRaises(ValueError): validate_analysis_finding(self.finding(metric='economic_exposure',proposed_classification='Bonds',evidence_ids=['intelligence:JEPI']),{'JEPI'},registry)

    def test_sector_aliases_and_rounding_have_explicit_accounting(self):
        weights=normalize_sector_weights({'technology':.5,'Technology':.50001},'fraction',self.stamp)
        self.assertEqual(weights,{'Technology':1})
        with self.assertRaises(ValueError): normalize_sector_weights({'technology':.5},'fraction',(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())

    def test_bad_weights_leave_entire_fund_unresolved(self):
        registry={'fund:JEPI':AnalysisEvidence('fund:JEPI','JEPI','Yahoo Finance',self.stamp,dict(sector_weights={'Technology':120},weight_unit='percent'),True)}
        records,unresolved,limits=research_sector_exposure(self.metrics,registry)
        self.assertEqual(records,[]);self.assertEqual(sum(r['unresolved_market_value'] for r in unresolved),8850)
        self.assertTrue(any('JEPI' in reason and 'Invalid' in reason for reason in limits))

    def test_user_baseline_is_not_rebranded_as_new_research(self):
        self.saved['structured_result']['analysis_findings']=[self.finding(section='projections_milestones',metric='annual_return',proposed_return_pct=8,evidence_ids=['baseline:projection'])]
        self.assertEqual(self.view().sections['projections_milestones'].comparisons,())

    def test_saved_source_attribution_preserves_original_timestamp(self):
        self.saved['analysis_evidence']={'portfolio:inputs':dict(ticker=None,source='Original captured inputs',source_timestamp='2020-01-01T00:00:00+00:00')}
        self.assertEqual(self.view().evidence['portfolio:inputs'].source_timestamp,'2020-01-01T00:00:00+00:00')

    def test_corporate_payout_requires_current_source_and_has_limits(self):
        self.rows=[dict(ticker='CORP',shares=10,current_price=100,amount_invested=900,annual_div_per_share=4,asset_type='Stock',sector='Technology')]
        self.metrics=metrics_frame(self.rows)
        for timestamp,expected in ((self.stamp,'Moderate supporting evidence'),(None,'Insufficient information')):
            self.options['external_context']={'yahoo_metadata':[dict(ticker='CORP',payout_ratio=.5,retrieved_at=timestamp)]}
            s=self.capture();row=self.view(s).sections['income_quality'].comparisons[0]
            self.assertEqual(row['evidence_quality'],expected)
            self.assertNotIn('probability=',row['reason'])

    def test_yahoo_provenance_preserves_excluded_table_columns(self):
        import pandas as pd
        from nicegui_app.services import yahoo
        from nicegui_app.services.exports import yahoo_export_enrichment
        proxy=SimpleNamespace(info=dict(quoteType='ETF',category='Treasury Bond',dividendRate=4),
            history=lambda **kwargs:pd.DataFrame(),funds_data=SimpleNamespace(sector_weightings={'technology':.6}))
        yahoo.clear_market_data_cache()
        try:
            with patch.object(yahoo.yf,'Ticker',return_value=proxy):package=yahoo.yahoo_intelligence_package(self.metrics)
            self.assertNotIn('quote_type',package['investment_intelligence'][0])
            self.assertNotIn('fund_category',package['investment_intelligence'][0])
            self.assertNotIn('retrieved_at',package['investment_intelligence'][0])
            self.assertEqual(package['analysis_provenance']['JEPI']['quote_type'],'ETF')
            weights,external=yahoo_export_enrichment(package)
            self.options.update(fund_weights=weights,external_context=external)
            registry=evidence_registry(self.capture().payload)
            self.assertTrue(registry['intelligence:JEPI'].quantitative)
            self.assertIsNotNone(registry['fund:JEPI'].source_timestamp)
        finally:yahoo.clear_market_data_cache()
