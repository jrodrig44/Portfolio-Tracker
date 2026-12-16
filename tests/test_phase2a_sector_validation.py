"""Phase 2A production-payload regressions using synthetic financial evidence.

Arithmetic routing, complete category unions, independent coverage denominators
and saved-AI freshness are tested through the real validator and presenter.
No provider, external market request or private database is needed.
"""
import copy
import json
import unittest
from datetime import datetime,timezone,timedelta
from tests.reproduce_phase2a import synthetic_portfolio
from portfolio_validation import validate_financials,compact_validation_report
from portfolio_snapshot import capture_snapshot
from portfolio_ai_response import response_template
from nicegui_app.services.analysis_intelligence import build_analysis_intelligence,verification_status


class SectorValidationTests(unittest.TestCase):
    """Exercise missing output, wrong category values and evidence independence."""
    def setUp(self):
        self.stamp=datetime.now(timezone.utc).isoformat()
        self.snapshot,self.metrics=synthetic_portfolio()

    def report(self,payload=None,inputs=None,snapshot=None):
        """Validate captured sources against detached application output."""
        s=snapshot or self.snapshot
        return validate_financials(inputs if inputs is not None else s.inputs,payload if payload is not None else s.payload)

    def view(self,snapshot=None,payload=None,metrics=None,saved='current',hd=None):
        """Build the actual presentation with independent math and AI state."""
        s=snapshot or self.snapshot
        if payload is not None:s=capture_snapshot(s.inputs,payload,json.loads(s.configuration_json))
        metadata=dict(fingerprint=s.fingerprint,material_fingerprint=s.material_fingerprint,structured_result=response_template(s.snapshot_id))
        if saved=='none':metadata={}
        elif saved=='outdated':metadata['material_fingerprint']='old'
        elif saved=='unknown':metadata.pop('fingerprint');metadata.pop('material_fingerprint')
        elif saved=='market_movement':metadata['fingerprint']='old-market-price'
        return build_analysis_intelligence(s,metadata,metrics if metrics is not None else self.metrics,hd or {})

    def fund(self,weights=None,*,direct=False,unit='fraction',stamp='current'):
        """Prepare real fund outputs with explicit synthetic cache provenance."""
        rows=[dict(ticker='FUND',shares=10,current_price=100,amount_invested=900,annual_div_per_share=4,asset_type='ETF',sector='')]
        if direct:
            rows+=[dict(ticker=t,shares=5,current_price=100,amount_invested=450,annual_div_per_share=1,asset_type='Stock',sector=sector) for t,sector in [('AA','Technology'),('BB','Energy')]]
        options={}
        if weights is not None:
            options=dict(fund_weights={'FUND':weights},external_context={'fund_weight_metadata':{'FUND':dict(source='Yahoo Finance',weight_unit=unit,retrieved_at=self.stamp if stamp=='current' else stamp)}})
        return synthetic_portfolio(rows,**options)

    def test_wrong_values_route_to_direct_sector_only(self):
        p=self.snapshot.payload
        for r in p['exposure']['direct_sector_exposure']:r['market_value']=150 if r['sector']=='Technology' else 50
        report=self.report(p);failures=[f for f in report['findings'] if f['status']=='FAIL' and f['metric'].endswith('source_market_value')]
        self.assertEqual(len(failures),2);self.assertTrue(all(f['section']=='sector' for f in failures))
        model=self.view(payload=p)
        self.assertEqual(model.sections['direct_sector'].status,'Calculation discrepancy')
        self.assertEqual(model.sections['allocation_economic_exposure'].status,'Verified')
        self.assertEqual(p['totals']['portfolio_value'],200)

    def test_missing_energy_reports_actual_missing_and_unaccounted_value(self):
        p=self.snapshot.payload;p['exposure']['direct_sector_exposure']=[r for r in p['exposure']['direct_sector_exposure'] if r['sector']!='Energy']
        finding=next(f for f in self.report(p)['findings'] if f.get('category')=='Energy' and f['metric'].endswith('source_market_value'))
        self.assertEqual(finding['status'],'FAIL');self.assertIsNone(finding['application_value'])
        self.assertEqual(finding['independently_calculated_value'],100);self.assertEqual(finding['unaccounted_market_value'],100)
        self.assertEqual(self.view(payload=p).sections['direct_sector'].status,'Calculation discrepancy')

    def test_entire_missing_and_empty_direct_table(self):
        for remove in (True,False):
            p=self.snapshot.payload
            if remove:p['exposure'].pop('direct_sector_exposure')
            else:p['exposure']['direct_sector_exposure']=[]
            failures=[f for f in self.report(p)['findings'] if f['section']=='sector' and f['status']=='FAIL']
            self.assertEqual({f['category'] for f in failures},{'Technology','Energy'})

    def test_unexpected_sector_detected(self):
        p=self.snapshot.payload;p['exposure']['direct_sector_exposure'].append(dict(sector='Utilities',market_value=10,portfolio_weight_pct=5,annualized_income=0))
        self.assertTrue(any(f['status']=='FAIL' and f.get('category')=='Utilities' for f in self.report(p)['findings']))

    def test_duplicate_sector_not_hidden_by_correct_sum(self):
        p=self.snapshot.payload;rows=p['exposure']['direct_sector_exposure'];tech=next(r for r in rows if r['sector']=='Technology')
        tech['market_value']=50;tech['annualized_income']=.5;rows.append(copy.deepcopy(tech))
        self.assertTrue(any(f['status']=='FAIL' and 'duplicate_categories' in f['metric'] for f in self.report(p)['findings']))

    def test_duplicate_aliases_detected(self):
        rows=[dict(ticker='AA',shares=1,current_price=100,amount_invested=90,annual_div_per_share=1,asset_type='REIT',sector='Real Estate')]
        s,m=synthetic_portfolio(rows);p=s.payload;p['exposure']['direct_sector_exposure'].append(dict(sector='realestate',market_value=0,annualized_income=0,portfolio_weight_pct=0))
        self.assertTrue(any(f['status']=='FAIL' and 'duplicate_categories' in f['metric'] for f in self.report(p,snapshot=s)['findings']))

    def test_equivalent_sector_aliases_are_not_failures(self):
        for row in self.snapshot.payload['exposure']['direct_sector_exposure']:self.assertIn(row['sector'],('Technology','Energy'))
        p=self.snapshot.payload
        for row in p['exposure']['direct_sector_exposure']:row['sector']=row['sector'].lower()
        self.assertEqual([f for f in self.report(p)['findings'] if f['section']=='sector' and f['status']=='FAIL'],[])

    def test_correct_total_in_wrong_categories_detected(self):
        p=self.snapshot.payload
        for row in p['exposure']['direct_sector_exposure']:row['sector']='Utilities' if row['sector']=='Technology' else 'Industrials'
        self.assertEqual(sum(r['market_value'] for r in p['exposure']['direct_sector_exposure']),200)
        self.assertGreaterEqual(sum(f['section']=='sector' and f['status']=='FAIL' for f in self.report(p)['findings']),2)

    def test_incorrect_percentage_uses_source_value(self):
        p=self.snapshot.payload;p['exposure']['direct_sector_exposure'][0]['portfolio_weight_pct']=90
        self.assertTrue(any(f['section']=='sector' and f['status']=='FAIL' and f['metric'].endswith('portfolio_weight_pct') for f in self.report(p)['findings']))

    def test_missing_asset_category(self):
        s,m=self.fund(direct=True);p=s.payload;p['allocation']['asset_type']=[r for r in p['allocation']['asset_type'] if r['asset_type']!='ETF']
        self.assertTrue(any(f['section']=='allocation' and f.get('category')=='ETF' and f['status']=='FAIL' for f in self.report(p,snapshot=s)['findings']))

    def test_missing_bond_economic_category(self):
        rows=[dict(ticker='BOND',shares=10,current_price=100,amount_invested=900,annual_div_per_share=4,asset_type='Bond Fund',sector='')]
        s,m=synthetic_portfolio(rows);p=s.payload;p['allocation']['economic_exposure']=[]
        self.assertTrue(any(f['section']=='allocation' and f.get('category')=='Bonds' and f['status']=='FAIL' for f in self.report(p,snapshot=s)['findings']))

    def test_missing_income_category(self):
        p=self.snapshot.payload;p['income']['by_asset_type']=[]
        self.assertTrue(any(f['section']=='income' and f['metric'].startswith('income_asset_type') and f['status']=='FAIL' for f in self.report(p)['findings']))

    def test_asset_and_economic_namespaces_independent(self):
        p=self.snapshot.payload;p['allocation']['economic_exposure'][0]['market_value']=999
        failures=[f for f in self.report(p)['findings'] if f['section']=='allocation' and f['status']=='FAIL']
        self.assertTrue(any('economic_exposure' in f['metric'] for f in failures))
        self.assertFalse(any(f['metric'].startswith('asset_type') for f in failures))

    def test_sector_income_shared_without_duplicate_report_counts(self):
        p=self.snapshot.payload;p['exposure']['direct_sector_exposure'][0]['annualized_income']=99
        report=self.report(p);model=self.view(payload=p)
        f=next(f for f in report['findings'] if f['status']=='FAIL' and f['metric'].startswith('sector.') and 'source_annual_income' in f['metric'])
        self.assertIn('direct_sector',f['related_sections']);self.assertIn('income_quality',f['related_sections'])
        self.assertEqual(sum(x['validation_id']==f['validation_id'] for x in report['findings']),1)
        self.assertTrue(any(x['validation_id']==f['validation_id'] for x in model.sections['direct_sector'].validation))
        self.assertTrue(any(x['validation_id']==f['validation_id'] for x in model.sections['income_quality'].validation))
        self.assertEqual(report['summary']['FAIL'],sum(f['status']=='FAIL' for f in report['findings']))

    def test_direct_market_math_independent_of_missing_dividend(self):
        inputs=self.snapshot.inputs
        for row in inputs:
            for key in ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share'):row[key]=None
        s=capture_snapshot(inputs,self.snapshot.payload,json.loads(self.snapshot.configuration_json))
        self.assertEqual(self.view(snapshot=s).sections['direct_sector'].status,'Verified')

    def test_local_verification_before_ai_and_when_outdated(self):
        for status in ('none','current','outdated','market_movement','unknown'):
            with self.subTest(status=status):self.assertEqual(self.view(saved=status).sections['direct_sector'].status,'Verified')
        self.assertEqual(self.view(saved='none').ai_status,'Not yet analyzed')
        self.assertEqual(self.view(saved='outdated').ai_status,'Outdated')

    def test_confirmed_failure_takes_priority_over_coverage(self):
        status=verification_status([dict(status='FAIL'),dict(status='UNVERIFIABLE',kind='coverage')],state='outdated',analyzed=False)
        self.assertEqual(status,'Calculation discrepancy')
        self.assertEqual(verification_status([dict(status='PASS'),dict(status='UNVERIFIABLE',kind='coverage')]),'Verified')

    def test_complete_direct_coverage_excludes_entire_fund(self):
        s,m=self.fund(direct=True);model=self.view(snapshot=s,metrics=m,saved='none')
        coverage=model.sections['direct_sector'].coverage
        self.assertEqual(coverage['direct']['percentage'],100);self.assertEqual(coverage['direct']['eligible_market_value'],1000)
        self.assertEqual(coverage['fund']['percentage'],0);self.assertEqual(coverage['fund']['unresolved_market_value'],1000)
        self.assertEqual(model.sections['direct_sector'].status,'Verified')

    def test_unclassified_direct_in_denominator(self):
        inputs=self.snapshot.inputs;inputs[0]['sector']='Unclassified';p=self.snapshot.payload
        for row in p['exposure']['direct_sector_exposure']:
            if row['sector']=='Technology':row['sector']='Unclassified'
        s=capture_snapshot(inputs,p,json.loads(self.snapshot.configuration_json))
        model=self.view(snapshot=s);coverage=model.sections['direct_sector'].coverage['direct']
        self.assertEqual(coverage['percentage'],50);self.assertEqual(coverage['unresolved_market_value'],100)
        self.assertEqual(model.sections['direct_sector'].status,'Verified')

    def test_no_direct_positions_not_applicable(self):
        s,m=self.fund();view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        self.assertEqual(view.status,'Not applicable');self.assertEqual(view.coverage['direct']['status'],'Not applicable')

    def test_missing_price_prevents_unsupported_coverage_percentage(self):
        inputs=self.snapshot.inputs;inputs[0]['current_price']=None
        s=capture_snapshot(inputs,self.snapshot.payload,json.loads(self.snapshot.configuration_json))
        view=self.view(snapshot=s).sections['direct_sector']
        self.assertEqual(view.status,'Insufficient calculation evidence');self.assertIsNone(view.coverage['direct']['percentage'])
        self.assertIn(inputs[0]['ticker'],view.coverage['direct']['missing_valuation_tickers'])

    def test_prepared_zero_does_not_manufacture_missing_quote(self):
        rows=[dict(ticker='MISSING',shares=1,current_price=None,amount_invested=90,annual_div_per_share=1,asset_type='Stock',sector='Technology')]
        s,m=synthetic_portfolio(rows)
        self.assertIsNone(s.inputs[0]['current_price'])
        self.assertIsNone(self.view(snapshot=s,metrics=m).sections['direct_sector'].coverage['direct']['percentage'])

    def test_known_category_validated_when_another_price_is_missing(self):
        inputs=self.snapshot.inputs;inputs[0]['current_price']=None
        report=self.report(inputs=inputs)
        self.assertTrue(any(f['section']=='sector' and f.get('category')==inputs[1]['sector'] and f['metric'].endswith('source_market_value') and f['status']=='PASS' for f in report['findings']))

    def test_complete_fund_weights(self):
        s,m=self.fund({'Technology':.6,'Energy':.2,'Healthcare':.2})
        model=self.view(snapshot=s,metrics=m);coverage=model.sections['direct_sector'].coverage['fund']
        self.assertEqual(coverage['percentage'],100);self.assertEqual(coverage['resolved_market_value'],1000);self.assertEqual(coverage['unresolved_market_value'],0)
        self.assertEqual(model.sections['direct_sector'].underlying_status,'Verified')

    def test_partial_fund_weights_correct_math_and_partial_coverage(self):
        s,m=self.fund({'Technology':.6,'Energy':.2})
        view=self.view(snapshot=s,metrics=m).sections['direct_sector'];coverage=view.coverage['fund']
        self.assertEqual(coverage['percentage'],80);self.assertEqual(coverage['resolved_market_value'],800);self.assertEqual(coverage['unresolved_market_value'],200)
        self.assertEqual(coverage['status'],'Partial');self.assertEqual(view.underlying_status,'Verified')

    def test_missing_fund_weights(self):
        s,m=self.fund();view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        self.assertEqual(view.coverage['fund']['status'],'Unavailable');self.assertEqual(view.coverage['fund']['percentage'],0)
        self.assertEqual(view.coverage['fund']['unresolved_market_value'],1000);self.assertEqual(view.underlying_status,'Verified')

    def test_reliable_fund_categories_stay_verifiable_when_another_fund_is_missing(self):
        rows=[dict(ticker=t,shares=10,current_price=100,amount_invested=900,annual_div_per_share=4,asset_type='ETF',sector='') for t in ('KNOWN','MISSING')]
        s,m=synthetic_portfolio(rows,fund_weights={'KNOWN':{'Technology':.8,'Energy':.2}},
            external_context={'fund_weight_metadata':{'KNOWN':dict(source='Yahoo Finance',retrieved_at=self.stamp,weight_unit='fraction')}})
        report=self.report(snapshot=s)
        checks=[f for f in report['findings'] if f['section']=='exposure' and f['metric'].endswith('source_market_value')]
        self.assertTrue(checks);self.assertTrue(all(f['status']=='PASS' for f in checks))
        view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        self.assertEqual(view.underlying_status,'Verified');self.assertEqual(view.coverage['fund']['percentage'],50)

    def test_expired_and_invalid_fund_weights_remain_unresolved(self):
        for weights,stamp in [({'Technology':.6},(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat()),({'Technology':.8,'Energy':.4},'current'),({'Technology':-.2},'current')]:
            s,m=self.fund(weights,stamp=stamp);view=self.view(snapshot=s,metrics=m).sections['direct_sector']
            self.assertEqual(view.coverage['fund']['percentage'],0);self.assertEqual(view.coverage['fund']['unresolved_market_value'],1000)
            self.assertTrue(any(f.get('kind')=='coverage' and f['status']=='WARNING' for f in view.validation))

    def test_percentage_and_fractional_weights(self):
        for weights,unit in [({'Technology':60,'Energy':20},'percent'),({'Technology':.6,'Energy':.2},'fraction')]:
            s,m=self.fund(weights,unit=unit)
            self.assertEqual(self.view(snapshot=s,metrics=m).sections['direct_sector'].coverage['fund']['percentage'],80)

    def test_incorrect_underlying_values_and_missing_sector(self):
        s,m=self.fund({'Technology':.6,'Energy':.2,'Healthcare':.2});p=s.payload
        p['exposure']['look_through_exposure']=[r for r in p['exposure']['look_through_exposure'] if r['Sector']!='Healthcare']
        p['exposure']['look_through_exposure'][0]['Market_Value']+=100
        report=self.report(p,snapshot=s)
        self.assertTrue(any(f['section']=='exposure' and f['status']=='FAIL' and f.get('category')=='Healthcare' for f in report['findings']))
        self.assertEqual(self.view(snapshot=s,payload=p,metrics=m).sections['direct_sector'].underlying_status,'Calculation discrepancy')

    def test_missing_and_duplicate_fund_records(self):
        s,m=self.fund();p=s.payload;p['exposure']['unresolved_fund_exposure']=[]
        self.assertTrue(any(f['section']=='exposure' and f['status']=='FAIL' for f in self.report(p,snapshot=s)['findings']))
        p=s.payload;p['exposure']['unresolved_fund_exposure']*=2
        self.assertTrue(any(f['metric']=='duplicate_fund_exposure' and f['status']=='FAIL' for f in self.report(p,snapshot=s)['findings']))

    def test_combined_scenario_no_double_counting(self):
        s,m=self.fund({'Technology':.6,'Energy':.2},direct=True);view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        amounts={r['sector']:r['research_informed_market_value'] for r in view.comparisons}
        self.assertEqual(amounts,{'Energy':700,'Technology':1100,'Unresolved fund: FUND':200})
        self.assertEqual(sum(amounts.values()),2000);self.assertEqual(view.coverage['combined']['percentage'],90)
        self.assertEqual(view.coverage['direct']['percentage'],100);self.assertEqual(view.coverage['fund']['percentage'],80)

    def test_overlap_is_not_assumed_zero(self):
        s,m=self.fund({'Technology':1});view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        self.assertEqual(view.coverage['fund']['status'],'Complete');self.assertEqual(view.coverage['overlap']['status'],'Unavailable')
        self.assertIn('do not prove zero',view.coverage['overlap']['explanation'])

    def test_closed_archived_positions_excluded(self):
        rows=[dict(ticker='CLOSED',shares=0,current_price=100,amount_invested=0,annual_div_per_share=1,asset_type='Stock',sector='Energy',archived=True)]
        s,m=synthetic_portfolio(rows);view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        self.assertEqual(view.status,'Not applicable');self.assertEqual(view.coverage['direct']['status'],'Not applicable')

    def test_empty_portfolio(self):
        s,m=synthetic_portfolio([])
        self.assertEqual(self.view(snapshot=s,metrics=m).sections['direct_sector'].status,'Not applicable')
        self.assertEqual([f for f in self.report(snapshot=s)['findings'] if f['section'] in ('allocation','income','sector') and f['status']=='FAIL'],[])

    def test_zero_income_not_confused_with_missing(self):
        inputs=self.snapshot.inputs
        for r in inputs:r['annual_div_per_share']=0
        p=self.snapshot.payload
        for namespace in [p['exposure']['direct_sector_exposure'],p['allocation']['asset_type'],p['allocation']['economic_exposure'],p['income']['by_asset_type']]:
            for row in namespace:
                row['annualized_income']=0
                if 'income_allocation_pct' in row:row['income_allocation_pct']=0
        report=self.report(p,inputs=inputs)
        self.assertTrue(all(f['status']=='PASS' for f in report['findings'] if f['metric'].endswith('source_annual_income')))

    def test_missing_and_duplicate_security_exposure(self):
        p=self.snapshot.payload;p['holdings']=p['holdings'][1:]
        self.assertTrue(any(f['metric']=='missing_security' and f['status']=='FAIL' for f in self.report(p)['findings']))
        p=self.snapshot.payload;p['holdings'].append(copy.deepcopy(p['holdings'][0]))
        self.assertTrue(any(f['metric']=='duplicate_output_tickers' and f['status']=='FAIL' for f in self.report(p)['findings']))

    def test_hd_beneficial_direct_exposure_all_custody_cases(self):
        from tests.test_phase1a_validation import Phase1AValidationTests
        for equate,merrill,basis in [(0,20,None),(5,20,None),(5,0,None),(5,20,1500)]:
            with self.subTest(equate=equate,merrill=merrill):
                s=Phase1AValidationTests().scenario(equate,basis,merrill)
                report=self.report(snapshot=s)
                self.assertEqual(report['coverage']['direct']['percentage'],100)
                self.assertEqual(report['coverage']['direct']['eligible_market_value'],10000+(merrill+equate)*350)
                self.assertEqual([f for f in report['findings'] if f['section']=='sector' and f['status']=='FAIL'],[])
                historical=s.payload
                historical['hd_historical_context'].update(transferred_shares=1000,historical_sold_shares=100,historical_drip_shares=50)
                self.assertEqual(self.report(historical,snapshot=s)['coverage']['direct']['eligible_market_value'],10000+(merrill+equate)*350)

    def test_incorrect_hd_exposure_and_missing_classification(self):
        from tests.test_phase1a_validation import Phase1AValidationTests
        s=Phase1AValidationTests().scenario(5);p=s.payload
        p['exposure']['direct_sector_exposure'][0]['market_value']+=1750
        self.assertTrue(any(f['section']=='sector' and f['status']=='FAIL' for f in self.report(p,snapshot=s)['findings']))
        inputs=s.inputs;next(r for r in inputs if r['ticker']=='HD')['sector']=None
        report=self.report(inputs=inputs,snapshot=s)
        self.assertAlmostEqual(report['coverage']['direct']['percentage'],10000/18750*100)

    def test_compact_failures_keep_routing_and_unique_count(self):
        p=self.snapshot.payload;p['exposure']['direct_sector_exposure']=[]
        report=self.report(p);before=copy.deepcopy(report);compact=compact_validation_report(report)
        self.assertEqual(report,before);self.assertEqual(len(compact['critical_discrepancies']),report['summary']['FAIL'])
        self.assertTrue(any(f['section']=='direct_sector' and f['independently_calculated_value']==100 for f in compact['critical_discrepancies']))
        self.assertEqual(compact['omitted_detail_count'],0)

    def test_legacy_sector_value_ids_are_preserved(self):
        finding=next(f for f in self.report()['findings'] if f['section']=='sector' and f['metric']=='sector.0.source_market_value')
        self.assertEqual(finding['validation_id'],'allocation.portfolio.sector.0.source_market_value')

    def test_signed_classification_impact_has_opposite_category_changes(self):
        s,m=self.fund(direct=True);p=s.payload
        p['external_context']['supplemental_investment_intelligence']=[dict(ticker='FUND',quote_type='ETF',fund_category='Treasury Bond',retrieved_at=self.stamp)]
        s=capture_snapshot(s.inputs,p,json.loads(s.configuration_json))
        result=response_template(s.snapshot_id)
        result['analysis_findings']=[dict(finding_id='bond-proposal',section='allocation_economic_exposure',ticker='FUND',metric='economic_exposure',
            observation='Synthetic source-supported proposal',proposed_classification='Bonds',evidence_ids=['intelligence:FUND'])]
        saved=dict(fingerprint=s.fingerprint,material_fingerprint=s.material_fingerprint,structured_result=result)
        model=build_analysis_intelligence(s,saved,m,{})
        records={r['category']:r for r in model.sections['allocation_economic_exposure'].comparisons}
        self.assertEqual(records['Equities']['signed_change_pp'],-50);self.assertEqual(records['Bonds']['signed_change_pp'],50)
        self.assertEqual(records['Bonds']['moved_investment_weight_pct'],50)
        self.assertEqual(records['Bonds']['source_timestamp'],self.stamp)
        self.assertEqual(sum(r['research_informed_category_value'] for r in records.values()),2000)
        corrupted=s.payload;corrupted['totals']['portfolio_value']=2050
        changed=capture_snapshot(s.inputs,corrupted,json.loads(s.configuration_json))
        guarded=build_analysis_intelligence(changed,saved,m,{})
        self.assertEqual(guarded.sections['allocation_economic_exposure'].comparisons,())
        self.assertTrue(any('valuation evidence' in reason for reason in guarded.sections['allocation_economic_exposure'].limitations))

    def test_missing_asset_classification_does_not_claim_exact_coverage(self):
        inputs=self.snapshot.inputs;inputs[0]['asset_type']=None
        coverage=self.report(inputs=inputs)['coverage']
        self.assertIsNone(coverage['direct']['percentage']);self.assertIsNone(coverage['fund']['percentage'])
        self.assertEqual(coverage['direct']['unknown_eligibility_tickers'],[inputs[0]['ticker']])

    def test_invalid_source_sector_is_coverage_limitation_not_unsupported_math(self):
        rows=[dict(ticker='AA',shares=1,current_price=100,amount_invested=90,annual_div_per_share=1,asset_type='Stock',sector='Needs research')]
        s,m=synthetic_portfolio(rows);view=self.view(snapshot=s,metrics=m).sections['direct_sector']
        self.assertEqual(view.status,'Verified');self.assertEqual(view.coverage['direct']['percentage'],0)
        self.assertEqual(view.coverage['direct']['unresolved_market_value'],100)
        self.assertTrue(any(f.get('kind')=='coverage' for f in view.validation))

    def test_underlying_fund_identity_and_duplicate_source_detected(self):
        s,m=self.fund({'Technology':1});p=s.payload;p['exposure']['look_through_exposure'][0]['Source_Holdings']='OTHER'
        self.assertTrue(any(f['status']=='FAIL' and f['metric'].endswith('source_funds') for f in self.report(p,snapshot=s)['findings']))
        p=s.payload;p['exposure']['look_through_exposure'][0]['Source_Holdings']='FUND, FUND'
        self.assertTrue(any(f['status']=='FAIL' and f['metric'].endswith('duplicate_fund_sources') for f in self.report(p,snapshot=s)['findings']))

    def test_actual_sale_and_reversal_restore_direct_coverage_values(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from tests.manual_closed_positions import SCHEMA
        from portfolio_transactions import TransactionService
        from nicegui_app.services.portfolio_data import load_holdings
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'synthetic.db'
            with closing(sqlite3.connect(path)) as connection:
                connection.execute('CREATE TABLE holdings ('+SCHEMA+')')
                connection.execute("INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,asset_type,sector) VALUES ('AA',10,900,100,1,'Stock','Technology')")
                connection.commit()
            service=TransactionService(path)
            sale=service.sell(1,sale_date='2026-12-15',shares_sold='2',sale_price='100',net_proceeds='200',destination='securities',confirmed=True)
            s,m=synthetic_portfolio(load_holdings(path));coverage=self.view(snapshot=s,metrics=m).sections['direct_sector'].coverage['direct']
            self.assertEqual(coverage['eligible_market_value'],800);self.assertEqual(coverage['percentage'],100)
            service.reverse(sale['transaction_id'],confirmed=True)
            s,m=synthetic_portfolio(load_holdings(path))
            self.assertEqual(self.view(snapshot=s,metrics=m).sections['direct_sector'].coverage['direct']['eligible_market_value'],1000)
