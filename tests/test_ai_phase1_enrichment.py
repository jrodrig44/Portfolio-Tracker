"""Phase 1 context tests: synthetic data, frozen report facts and mocked providers."""
import copy,json,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from portfolio_ai import compact_ai_context,build_ai_request,run_ai_analysis,AIAnalysisState
from portfolio_ai_enrichment import build_enrichment,fit_enrichment,redact_text,sanitize_context
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.integrated_ai import prepare_snapshot,execute_manual_analysis
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
from portfolio_export import build_export_payload
from portfolio_validation import validate_financials
from portfolio_ai_response import response_template

NOW=datetime(2026,12,17,12,tzinfo=timezone.utc)


class Phase1ContextTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.db=Path(self.temp.name)/'portfolio.db'
        self.rows=[dict(ticker='HD',company_name='Synthetic Employer',shares=10,amount_invested=800,current_price=100,annual_div_per_share=4,sector='Consumer Cyclical',asset_type='Stock'),
                   dict(ticker='FUND',company_name='Synthetic Fund',shares=20,amount_invested=1600,current_price=100,annual_div_per_share=3,sector='Technology',asset_type='ETF',regular_biweekly_contribution=90)]
        self.hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares='10',equate_shares='6',combined_beneficial_shares='16',reconciliation_complete=True,as_of_date='2026-12-01',ignored_events=[dict(account_number='123456789',source_path='C:/private/statement.pdf')])),
            documented_economics=dict(espp_employee_contributions='1400',espp_purchase_count=3,espp_shares='6',espp_purchase_discount_benefit='250',drip_net_reinvested='12',documented_cash_dividend_total='8'),
            market_exposure=dict(combined_hd_market_value='1600'),summary=dict(phase3a_status='RECONCILED',lifetime_return_status='WITHHELD'))
        self.history=[dict(history_date='2024-01-01',portfolio_value=1000,source_path='C:/private/history.pdf'),dict(history_date='2025-01-01',portfolio_value=1800),dict(history_date='2026-01-01',portfolio_value=2500)]
        self.external=dict(investor_profile=dict(primary_goal='Income growth',risk_tolerance='Conservative',investment_horizon_years=12),
            supplemental_investment_intelligence=[dict(ticker='HD',fundamental_metrics=dict(trailing_pe=21,debt_to_equity=2),earnings_and_estimates=dict(revenue_growth=.05),data_source='Yahoo Finance'),dict(ticker='FUND',fund_data=dict(expense_ratio=.2,strategy='Index'))],
            dividend_seasonality=dict(chart_available=True,monthly_income={'January':30,'February':10},coverage_pct=.8),yahoo_metadata=[dict(ticker='HD',source='Yahoo Finance',dividend_rate=4)])

    def payload(self):
        return build_export_payload(self.rows,metrics_frame(self.rows),portfolio_db_path=self.db,history=self.history,hd_historical_context=self.hd,external_context=self.external)

    def snapshot(self):
        return prepare_snapshot(self.rows,metrics_frame(self.rows),'Comprehensive Portfolio Review','mock','',portfolio_db_path=self.db,history=self.history,hd_historical_context=self.hd,external_context=self.external,apply_research=False)

    def test_all_holdings_survive_every_analysis_type(self):
        from ai_analysis_prompt import AI_ANALYSIS_TYPES
        rows=[dict(ticker='SYN'+str(i),shares=1,current_price=10,market_value=10,cost_basis=8,annual_income=1) for i in range(65)]
        for kind in AI_ANALYSIS_TYPES:
            with self.subTest(kind=kind):
                context=compact_ai_context(dict(portfolio_snapshot=dict(holdings_count=65),calculated_metrics=rows),kind,'')
                self.assertEqual({r['ticker'] for r in context['calculated_metrics']},{r['ticker'] for r in rows})
                self.assertEqual(context['context_enrichment']['metadata']['holdings_included'],65)

    def test_last_small_holding_is_present_in_actual_prompt(self):
        p=self.payload();p['holdings']+= [dict(p['holdings'][1],ticker='SMALL'+str(i),market_value=.01) for i in range(40)]
        request,_=build_ai_request(p,'Comprehensive Portfolio Review','')
        self.assertIn('SMALL39',request['model_prompt']);self.assertEqual(len(request['context']['calculated_metrics']),42)

    def test_names_cost_return_and_yield_on_cost_reach_prompt(self):
        payload=self.payload()
        # Some callers supply this existing derived metric; NiceGUI's frame
        # currently supplies gain dollars only. Do not invent missing returns.
        payload['holdings'][0]['unrealized_gain_pct']=25.0
        request,_=build_ai_request(payload,'Comprehensive Portfolio Review','')
        for word in ('Synthetic Employer','avg_cost','yield_on_cost_pct','unrealized_gain_pct'):self.assertIn(word,request['model_prompt'])

    def test_snapshot_retains_history_and_espp_before_raw_details_removed(self):
        snapshot=self.snapshot();payload=snapshot.payload
        self.assertNotIn('historical',payload);self.assertEqual(payload['hd_historical_context'],{'available':True})
        enrichment=payload['ai_context_enrichment']['sections']
        self.assertEqual(enrichment['portfolio_history']['account_value_ranges']['ALL']['point_count'],3)
        self.assertEqual(enrichment['espp']['current_custody']['combined_beneficial_shares'],'16')
        self.assertEqual(enrichment['espp']['documented_economics']['espp_purchase_discount_benefit'],'250')
        prompt=build_ai_request(payload,'Comprehensive Portfolio Review','')[0]['model_prompt']
        self.assertIn('espp_employee_contributions',prompt);self.assertIn('account_value_ranges',prompt)

    def test_snapshot_enrichment_is_immutable(self):
        snapshot=self.snapshot();payload=snapshot.payload;payload['ai_context_enrichment']['sections']['profile']['supplied']['risk_tolerance']='Changed'
        self.hd['documented_economics']['espp_employee_contributions']='999'
        self.assertEqual(snapshot.payload['ai_context_enrichment']['sections']['profile']['supplied']['risk_tolerance'],'Conservative')
        self.assertEqual(snapshot.payload['ai_context_enrichment']['sections']['espp']['documented_economics']['espp_employee_contributions'],'1400')

    def test_existing_realized_and_reconciliation_report_sections_are_selected(self):
        self.hd['reconciliation']['phase3a_status']='RECONCILED'
        self.hd['realized']={'broker_reported_realized_gain':'75','basis_provenance':'Documented','source_path':'C:/private/source.pdf'}
        espp=build_enrichment(self.payload())['sections']['espp']
        self.assertEqual(espp['status']['phase3a_status'],'RECONCILED')
        self.assertEqual(espp['realized']['broker_reported_realized_gain'],'75')
        self.assertNotIn('source_path',espp['realized'])

    def test_cached_commentary_does_not_hide_yahoo_fundamentals(self):
        self.external['supplemental_investment_intelligence'].append(dict(ticker='HD',source_type='persisted_supplemental_research',enrolled=True,last_success_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),research_summary='A cached business assessment'))
        request,_=build_ai_request(self.payload(),'Comprehensive Portfolio Review','')
        legacy=next(row for row in request['context']['supplemental_yahoo_financial_data'] if row['ticker']=='HD')
        self.assertEqual(legacy['fundamentals']['trailing_pe'],21)
        sections=request['context']['context_enrichment']['sections']
        self.assertTrue(sections['cached_research'][0]['current_commentary_eligible'])
        self.assertIn('not independently verified',sections['cached_research'][0]['source'])

    def test_expired_research_is_labeled_not_refreshed(self):
        p=self.payload();p['supplemental_investment_intelligence']=[dict(ticker='HD',source_type='persisted_supplemental_research',enrolled=True,last_success_at=(NOW-timedelta(days=31)).isoformat(),research_summary='Old commentary')]
        row=build_enrichment(p,NOW)['sections']['cached_research'][0]
        self.assertEqual(row['freshness'],'Stale');self.assertFalse(row['current_commentary_eligible'])

    def test_unenrolled_and_archived_research_not_promoted(self):
        p=self.payload();p['supplemental_investment_intelligence']=[dict(ticker='HD',source_type='persisted_supplemental_research',enrolled=False,last_success_at=NOW.isoformat(),research_summary='Not enrolled'),dict(ticker='HD',source_type='persisted_supplemental_research',archived=True,enrolled=True,last_success_at=NOW.isoformat(),research_summary='Archived')]
        self.assertNotIn('cached_research',build_enrichment(p,NOW)['sections'])

    def test_missing_or_future_research_timestamp_is_unknown(self):
        for stamp in ('invalid',(NOW+timedelta(days=1)).isoformat()):
            p=self.payload();p['supplemental_investment_intelligence']=[dict(ticker='HD',source_type='persisted_supplemental_research',enrolled=True,last_success_at=stamp,research_summary='Uncertain age')]
            row=build_enrichment(p,NOW)['sections']['cached_research'][0]
            self.assertEqual(row['freshness'],'Unknown');self.assertFalse(row['current_commentary_eligible'])

    def test_profile_uses_supplied_values_not_personal_defaults(self):
        profile=build_enrichment(self.payload())['sections']['profile']['supplied']
        self.assertEqual(profile['investment_horizon_years'],12);self.assertEqual(profile['risk_tolerance'],'Conservative')

    def test_missing_profile_is_explicit_not_invented(self):
        self.external['investor_profile']={};profile=build_enrichment(self.payload())['sections']['profile']
        self.assertEqual(set(profile['missing']),{'primary_goal','risk_tolerance','investment_horizon_years'});self.assertEqual(profile['supplied'],{})

    def test_all_seasonality_months_preserved_when_available(self):
        months={str(i):i*10 for i in range(1,13)};self.external['dividend_seasonality']['monthly_income']=months
        actual=build_enrichment(self.payload())['sections']['dividend_intelligence']['monthly_income']
        self.assertEqual(actual,months)

    def test_contributions_espp_and_snowball_values_are_not_recomputed(self):
        p=self.payload();snapshot=self.snapshot();context=compact_ai_context(snapshot.payload,'Comprehensive Portfolio Review','')
        self.assertEqual(snapshot.payload['snowball'],p['snowball'])
        self.assertEqual(snapshot.payload['projections'],p['projections'])
        self.assertEqual(context['contribution_context']['summary']['annual_regular_contributions'],p['contributions']['regular_annual'])
        self.assertEqual(context['contribution_context']['summary']['annual_espp_contributions'],p['contributions']['espp_annual'])
        self.assertEqual(context['context_enrichment']['sections']['existing_snowball']['current_annual_income'],p['snowball']['current_annual_income'])

    def test_research_reduction_is_disclosed_and_critical_details_retained(self):
        p=self.payload();p['supplemental_investment_intelligence']=[dict(ticker='T'+str(i),source_type='persisted_supplemental_research',enrolled=True,last_success_at=NOW.isoformat(),research_summary='Commentary '*100) for i in range(40)]
        full=build_enrichment(p,NOW);limited=fit_enrichment(full,1800)
        self.assertEqual(limited['sections']['holding_details'],full['sections']['holding_details'])
        self.assertTrue(any(r['section']=='cached_research' for r in limited['metadata']['omitted']))

    def test_critical_overflow_does_not_silently_drop_holdings(self):
        full=build_enrichment(self.payload());limited=fit_enrichment(full,1)
        self.assertEqual(limited['sections']['holding_details'],full['sections']['holding_details']);self.assertTrue(limited['metadata']['critical_overflow'])

    def test_sensitive_keys_paths_and_credentials_removed(self):
        self.rows[0]['company_name']='Issuer account 123456789 SSN 123-45-6789 api_key=SECRETKEY C:/private/brokerage.pdf contact@example.com account_id=PRIVATEID'
        self.external['investor_profile'].update(account_number='ACCOUNTSECRET',api_key='CREDENTIALSECRET')
        request,_=build_ai_request(self.payload(),'Comprehensive Portfolio Review','Check account number 987654321 and /home/private/secret.pdf')
        for secret in ('123456789','123-45-6789','SECRETKEY','C:/private','contact@example.com','ACCOUNTSECRET','CREDENTIALSECRET','987654321','/home/private','PRIVATEID'):self.assertNotIn(secret,request['model_prompt'])
        self.assertNotIn('ignored_events',json.dumps(request['context']))

    def test_legacy_arbitrary_private_keys_are_removed_recursively(self):
        cleaned=sanitize_context(dict(account_value_ranges={'ALL':1},recommendation_constraints=dict(account_number='secret',avoid_forced_selling=True)))
        self.assertEqual(cleaned['account_value_ranges'],{'ALL':1});self.assertNotIn('account_number',cleaned['recommendation_constraints'])

    def test_research_excerpt_length_and_source_label(self):
        p=self.payload();p['supplemental_investment_intelligence']=[dict(ticker='HD',source_type='persisted_supplemental_research',enrolled=True,last_success_at=NOW.isoformat(),research_summary='Business '*1000)]
        row=build_enrichment(p,NOW)['sections']['cached_research'][0]
        self.assertLessEqual(len(row['excerpt']),900);self.assertTrue(row['excerpt_truncated'])

    def test_no_new_stress_or_projection_calculations(self):
        sections=build_enrichment(self.payload())['sections']
        self.assertNotIn('stress_tests',sections)
        self.assertEqual(set(sections['existing_projections']['values'])-{'projection_contribution_note'},{'projected_10y_value','projected_20y_value'})
        self.assertIn('not investment returns',sections['portfolio_history']['interpretation'])

    def test_diagnostics_include_context_sections_not_private_payload(self):
        request,diagnostics=build_ai_request(self.payload(),'Comprehensive Portfolio Review','')
        self.assertIn('holding_details',diagnostics['included_sections']);self.assertEqual(diagnostics['holdings_included'],2)
        self.assertNotIn('Synthetic Employer',json.dumps(diagnostics));self.assertGreater(diagnostics['after_chars'],0)

    def test_one_mocked_manual_request_receives_enriched_context(self):
        snapshot=self.snapshot();calls=[]
        def factory(**kwargs):
            def chat(**kw):
                calls.append(kw);return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)),model='mock')
            return SimpleNamespace(chat_with_ai=chat)
        state=run_ai_analysis(snapshot.payload,'Comprehensive Portfolio Review','mock','',snapshot=snapshot,validation=validate_financials(snapshot.inputs,snapshot.payload),client_factory=factory)
        self.assertFalse(state.error_message,state.error_message);self.assertEqual(len(calls),1)
        self.assertIn('espp_purchase_discount_benefit',calls[0]['prompt']);self.assertIn('account_value_ranges',calls[0]['prompt'])
        self.assertIn('Synthetic Employer',calls[0]['prompt'])

    def test_oversized_critical_context_refuses_without_provider_attempt(self):
        p=self.payload();p['holdings']=[dict(p['holdings'][0],ticker='BIG'+str(i),company_name='A'*600) for i in range(600)]
        factory=Mock();state=AIAnalysisState(result_markdown='Previous success')
        run_ai_analysis(p,'Comprehensive Portfolio Review','mock','',state=state,client_factory=factory)
        self.assertTrue(state.error_message);factory.assert_not_called();self.assertEqual(state.result_markdown,'Previous success')

    def test_complete_report_export_data_not_mutated_by_compaction(self):
        p=self.payload();original=copy.deepcopy(p);build_ai_request(p,'Comprehensive Portfolio Review','')
        self.assertEqual(p,original);self.assertEqual(len(p['historical']['records']),3)

    def test_shared_streamlit_messages_serialize_the_same_enrichment(self):
        from ai_analysis_prompt import build_ai_analysis_messages
        context=compact_ai_context(self.payload(),'Comprehensive Portfolio Review','')
        messages=build_ai_analysis_messages(context,'Comprehensive Portfolio Review','account 123456789')
        self.assertIn('existing_snowball',messages[1]['content']);self.assertNotIn('123456789',messages[1]['content'])


if __name__=='__main__':unittest.main()
