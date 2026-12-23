"""Synthetic financial acceptance scenarios; no providers or production databases."""
import copy,json,tempfile,unittest
from pathlib import Path
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch
from research_evidence import ResearchRequest,verify_row
from tests.phase5a_fixtures import source,row,NOW
from financial_source_resolution import source_bindings,resolve_sources
from research_calculations import build_adjusted,current_adjusted
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService


class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'portfolio.db'
        for target in ('research_calculations.utc_now','financial_source_resolution.utc_now','research_evidence.utc_now','financial_research.utc_now','research_temporal.utc_now','fund_exposure_policy.utc_now'):
            clock=patch(target,return_value=NOW);clock.start();self.addCleanup(clock.stop)
        self.rows=[dict(ticker='AA',shares=100,current_price=50,amount_invested=4000,annual_div_per_share=None,effective_annual_div_per_share=4,asset_type='Stock',sector='Technology')]
        self.spec=source(metrics=('dividend_per_share','dividend_frequency','sector','asset_class','sector_weight','geographic_weight','holding_weight','sec_yield'))
        self.bindings=source_bindings([self.spec]);self.request=ResearchRequest('AA','stock','ISIN:TEST-AA','Common')
        self.facts=[self.fact('dividend_per_share','1.10'),self.fact('dividend_frequency','quarterly',unit='category',measurement='point_in_time')]
        self.yahoo=replace(self.fact('dividend_per_share','4'),metric='annual_dividend_per_share',measurement='forward_annualized',source_organization='Yahoo Finance',source_type='financial_data',source_tier=2,effective_date='2026-11-01',period_start='2026-11-01',period_end='2026-11-01',declaration_date='',publication_date='2026-11-01',evidence_id='yahoo')
    def fact(self,metric,value,**kw):
        raw=row(**{**dict(ticker=self.request.ticker,instrument_id=self.request.instrument_id,share_class=self.request.share_class,metric=metric,value=value,measurement='declared',period_start='2026-12-10',period_end='2026-12-10',effective_date='2026-12-10',publication_date='2026-12-10',declaration_date='2026-12-10',payment_date='2027-01-15'),**kw})
        return verify_row(raw,self.request,self.spec,self.spec.url_for(self.request),'fixture',NOW)
    def bundle(self,facts=None):return dict(facts=[f.to_dict() for f in (facts if facts is not None else self.facts)],coverage=[],comparisons=[],outcome='Research partially completed')
    def view(self,rows=None,facts=None,yahoo=True,now=NOW):
        rows=rows if rows is not None else self.rows
        return build_adjusted(rows,metrics_frame(rows),self.bundle(facts),self.bindings,now=now,yahoo_facts=[self.yahoo] if yahoo else [],portfolio_db_path=self.path,hd_historical_context={},external_context={})
    def test_A_income_yield_value(self):
        v=self.view();t=v.effective.payload['totals'];self.assertAlmostEqual(t['annual_income'],440);self.assertEqual(t['portfolio_value'],5000);self.assertAlmostEqual(t['weighted_yield_pct'],8.8);self.assertAlmostEqual(v.state['audit']['changes']['annual_income']['difference'],40)
    def test_B_partial_sale_uses_new_shares(self):
        rows=copy.deepcopy(self.rows);rows[0]['shares']=75;rows[0]['amount_invested']=3000
        t=self.view(rows).effective.payload['totals'];self.assertEqual(t['portfolio_value'],3750);self.assertEqual(t['annual_income'],330);self.assertAlmostEqual(t['weighted_yield_pct'],8.8)
    def test_C_closed_position(self):
        rows=copy.deepcopy(self.rows);rows[0]['shares']=0;rows[0]['amount_invested']=0
        t=self.view(rows).effective.payload['totals'];self.assertEqual(t['annual_income'],0);self.assertEqual(t['portfolio_value'],0)
    def test_D_user_override(self):
        rows=copy.deepcopy(self.rows);rows[0]['annual_div_per_share']=5
        v=self.view(rows);self.assertEqual(v.effective.payload['totals']['annual_income'],500);self.assertFalse(v.state['audit']['decisions'][0]['applied'])
    def test_user_zero_override(self):
        rows=copy.deepcopy(self.rows);rows[0]['annual_div_per_share']=0
        self.assertEqual(self.view(rows).effective.payload['totals']['annual_income'],0)
    def test_E_variable_no_annualization(self):
        fs=[replace(f,security_type='option_income_etf',distribution_kind='variable_distribution') for f in self.facts]
        self.assertEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],400)
    def test_F_partial_sector_coverage(self):
        rows=[dict(ticker='AA',shares=10,current_price=100,amount_invested=1000,annual_div_per_share=None,effective_annual_div_per_share=1,asset_type='ETF',sector='')]
        q=replace(self.request,security_type='equity_etf')
        f=verify_row(row(metric='sector_weight',value='.8',unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='Technology'),q,self.spec,self.spec.url_for(q),'fixture',NOW)
        v=self.view(rows,[f],False);exposure=v.effective.payload['exposure']
        self.assertEqual(sum(r['Market_Value'] for r in exposure['look_through_exposure']),800)
        self.assertEqual(sum(r['Market_Value'] for r in exposure['unresolved_fund_exposure']),200);self.assertEqual(v.effective.payload['totals']['portfolio_value'],1000)
        selected=[d for d in v.state['audit']['decisions'] if d['field']=='fund_sector_weights'][0]
        self.assertEqual(selected['effective_value'],{'Technology':'0.8'});self.assertEqual(selected['effective_source'],'Verified official issuer')
    def test_geography_preserves_unresolved_value(self):
        rows=[dict(ticker='AA',shares=10,current_price=100,amount_invested=1000,annual_div_per_share=1,asset_type='ETF',sector='')]
        q=replace(self.request,security_type='equity_etf')
        f=verify_row(row(metric='geographic_weight',value='.8',unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='US'),q,self.spec,self.spec.url_for(q),'fixture',NOW)
        v=self.view(rows,[f],False);geo=v.state['audit']['geographic_exposure']
        self.assertEqual(float(geo['funds'][0]['resolved_value']),800);self.assertEqual(float(geo['funds'][0]['unresolved_value']),200)
    def test_G_direct_plus_indirect(self):
        rows=[dict(ticker='AA',shares=5,current_price=100,amount_invested=500,annual_div_per_share=1,asset_type='Stock',sector='Technology'),dict(ticker='BB',shares=10,current_price=100,amount_invested=1000,annual_div_per_share=1,asset_type='ETF',sector='')]
        q=replace(self.request,ticker='BB',security_type='equity_etf',instrument_id='ISIN:TEST-BB')
        f=verify_row(row(ticker='BB',metric='holding_weight',value='.05',unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='ISIN:TEST-AA'),q,self.spec,self.spec.url_for(q),'fixture',NOW)
        v=self.view(rows,[f],False);exposure=v.state['audit']['exposure']['exposures'][0]
        self.assertEqual(float(exposure['direct_value']),500);self.assertEqual(float(exposure['indirect_value']),50);self.assertEqual(float(exposure['combined_value']),550);self.assertEqual(v.effective.payload['totals']['portfolio_value'],1500)
    def test_H_undated_yahoo_retained(self):self.assertEqual(self.view(yahoo=False).effective.payload['totals']['annual_income'],400)
    def test_I_expired_fallback(self):self.assertEqual(self.view(now=NOW+timedelta(days=2)).effective.payload['totals']['annual_income'],400)
    def test_missing_income_supplement(self):
        rows=copy.deepcopy(self.rows);rows[0]['effective_annual_div_per_share']=None
        self.assertAlmostEqual(self.view(rows,yahoo=False).effective.payload['totals']['annual_income'],440)
    def test_newer_yahoo_wins(self):
        self.yahoo=replace(self.yahoo,effective_date='2026-12-15',period_start='2026-12-15',period_end='2026-12-15',publication_date='2026-12-15')
        self.assertEqual(self.view().effective.payload['totals']['annual_income'],400)
    def test_wrong_share_class(self):self.assertEqual(self.view(facts=[replace(f,share_class='Preferred') for f in self.facts]).effective.payload['totals']['annual_income'],400)
    def test_wrong_currency(self):self.assertEqual(self.view(facts=[replace(f,currency='EUR') for f in self.facts]).effective.payload['totals']['annual_income'],400)
    def test_wrong_identity(self):self.assertEqual(self.view(facts=[replace(f,instrument_id='other') for f in self.facts]).effective.payload['totals']['annual_income'],400)
    def test_rejected_not_promoted(self):self.assertEqual(self.view(facts=[replace(f,status='Unsupported') for f in self.facts]).effective.payload['totals']['annual_income'],400)
    def test_special_not_projected(self):self.assertEqual(self.view(facts=[replace(f,distribution_kind='special') for f in self.facts]).effective.payload['totals']['annual_income'],400)
    def test_sec_yield_not_income(self):self.assertEqual(self.view(facts=[self.fact('sec_yield','8',unit='percentage_points',measurement='sec_30_day')]).effective.payload['totals']['annual_income'],400)
    def test_conflicting_declarations(self):
        other=replace(self.facts[0],value='1.2',evidence_id='conflict',source_url='https://other.example/AA.json')
        self.assertEqual(self.view(facts=self.facts+[other]).effective.payload['totals']['annual_income'],400)
    def test_immutable_original(self):
        before=copy.deepcopy(self.rows);v=self.view();self.assertEqual(self.rows,before);self.assertEqual(v.original.payload['totals']['annual_income'],400)
        changed=v.state;changed['audit']['decisions'].clear();self.assertTrue(v.state['audit']['decisions'])
    def test_all_health_components_validated(self):
        v=self.view();self.assertEqual(len(v.state['audit']['health_components']),7);self.assertEqual(v.state['audit']['validation_summary']['FAIL'],0)
    def test_local_reapplication_persistence(self):
        v=self.view();service=AIAnalysisSnapshotService(self.path);service.publish_financial(v.state)
        rows=copy.deepcopy(self.rows);rows[0]['shares']=75;rows[0]['amount_invested']=3000
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'true'}):
            result=current_adjusted(rows,metrics_frame(rows),self.path,hd_historical_context={},external_context={})
        self.assertEqual(result.effective.payload['totals']['annual_income'],330)
    def test_disabled_reads_no_ledger(self):
        with patch.dict('os.environ',{'PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED':'false'}):self.assertIsNone(current_adjusted(self.rows,metrics_frame(self.rows),self.path))
        self.assertFalse(self.path.exists())
    def test_equate_only_position_retains_custody_and_recalculates_income(self):
        previous=self.spec
        self.spec=replace(previous,instruments={'HD':previous.instruments['AA']})
        self.request=replace(self.request,ticker='HD');self.bindings=source_bindings([self.spec])
        self.facts=[self.fact('dividend_per_share','1.10'),self.fact('dividend_frequency','quarterly',unit='category',measurement='point_in_time')]
        yahoo=replace(self.yahoo,ticker='HD')
        rows=[dict(ticker='HD',shares=0,current_price=50,amount_invested=0,annual_div_per_share=None,effective_annual_div_per_share=4,asset_type='Stock',sector='Technology')]
        context=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=0,equate_shares=5,combined_beneficial_shares=5,reconciliation_complete=True)))
        v=build_adjusted(rows,metrics_frame(rows),self.bundle(),self.bindings,now=NOW,yahoo_facts=[yahoo],portfolio_db_path=self.path,hd_historical_context=context,external_context={})
        self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],22)
        self.assertEqual(v.effective.payload['totals']['portfolio_value'],250);self.assertEqual(v.effective.inputs[0]['shares'],0)
    def test_reopened_position_reuses_valid_input(self):
        rows=copy.deepcopy(self.rows);rows[0]['shares']=50;rows[0]['amount_invested']=2000
        self.assertAlmostEqual(self.view(rows).effective.payload['totals']['annual_income'],220)
    def test_missing_frequency_is_review_only(self):self.assertEqual(self.view(facts=self.facts[:1]).effective.payload['totals']['annual_income'],400)
    def test_cached_invalid_sector_subject_is_rejected(self):
        f=replace(self.facts[0],metric='sector_weight',unit='fraction',value='.8',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',security_type='equity_etf',subject_id='invented')
        from research_evidence import current_evidence
        self.assertEqual(current_evidence(f,NOW).status,'Unsupported')
    def test_source_policy_missing_metric_scope_does_not_apply(self):
        for b in self.bindings.values():b['metrics']=[]
        self.assertEqual(self.view().effective.payload['totals']['annual_income'],400)
    def test_historical_cutoff_excludes_later_declaration(self):
        from datetime import date
        v=build_adjusted(self.rows,metrics_frame(self.rows),self.bundle(),self.bindings,now=NOW,as_of=date(2026,12,5),yahoo_facts=[self.yahoo],portfolio_db_path=self.path,hd_historical_context={},external_context={})
        self.assertEqual(v.effective.payload['totals']['annual_income'],400)


if __name__=='__main__':unittest.main()


class FundEligibilityClockTests(unittest.TestCase):
    """The eligibility path reads one substitutable clock; the wall clock can never leak into a fixture."""
    META={'FUND':dict(source='Yahoo Finance',retrieved_at=NOW.isoformat(),weight_unit='fraction')}
    def weights(self):
        from fund_exposure_policy import ScopedFundWeights
        return ScopedFundWeights({'FUND':{'Technology':.8}},self.META)   # no captured instant: the clock decides
    def test_fresh_evidence_is_eligible_under_controlled_clock(self):
        with patch('fund_exposure_policy.utc_now',return_value=NOW+timedelta(minutes=59)):
            valid,status=self.weights().eligible()
        self.assertEqual(valid,{'FUND':{'Technology':.8}});self.assertEqual(status['FUND']['eligibility'],'current')
    def test_expired_evidence_is_ineligible_under_controlled_clock(self):
        for age in (timedelta(hours=1),timedelta(days=7)):
            with patch('fund_exposure_policy.utc_now',return_value=NOW+age):
                valid,status=self.weights().eligible()
            self.assertEqual(valid,{});self.assertEqual(status['FUND']['eligibility'],'ineligible')
    def test_assessment_time_uses_captured_instant_else_controlled_clock(self):
        from fund_exposure_policy import assessment_time
        with patch('fund_exposure_policy.utc_now',return_value=NOW):
            self.assertEqual(assessment_time({}),NOW)
            self.assertEqual(assessment_time({'fund_exposure_eligibility':{'evaluated_at':(NOW+timedelta(hours=3)).isoformat()}}),NOW+timedelta(hours=3))
