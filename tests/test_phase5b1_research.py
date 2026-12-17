"""Synthetic issuer formats and research-only history/coverage safety regressions."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from datetime import date,timedelta
from research_sources import read_source_configuration
from research_retrieval import parse_rows,SourceSpec
from research_evidence import ResearchRequest,verify_row,current_evidence
from research_store import ResearchStore
from distribution_history import normalize_payments,summarize_history
from research_analytics import compare_yahoo,coverage_report,look_through
from tests.phase5a_fixtures import NOW,source,row


def payment(day='2025-12-17',value='1',kind='ordinary',event='cash',**changes):
    spec=replace(source(metrics=('distribution_per_share',)),adapter='issuer_dividends_html',
        instruments={'AA':dict(instrument_id='ISIN:TEST-AA',share_class='Common',currency='USD',fund_name='Synthetic')})
    req=ResearchRequest('AA','stock','ISIN:TEST-AA','Common')
    raw=row(metric='distribution_per_share',value=value,measurement='historical',distribution_kind=kind,
        payment_date=day,subject_id=event,period_start=day,period_end=day,effective_date=day,
        publication_date=day,adjustment='split_adjusted',publication_date_basis='issuer_financial_disclosure',**changes)
    return verify_row(raw,req,spec,spec.url_for(req),'fixture',NOW)


class HistoryTests(unittest.TestCase):
    def summary(self,fs,**kw):return summarize_history(fs,now=NOW,**kw)['summaries'][0]

    def test_original_values_preserved(self):
        p=normalize_payments([payment(value='1.0000')],NOW)['payments'][0]
        self.assertEqual(p.original_value,'1.0000');self.assertEqual(p.verification_status,'Verified')

    def test_duplicate_same_source(self):self.assertEqual(len(normalize_payments([payment(),payment()],NOW)['payments']),1)
    def test_duplicate_cross_source(self):
        a=payment();b=replace(a,source_url='https://other.example/AA.json',evidence_id='b')
        self.assertEqual(len(normalize_payments([a,b],NOW)['payments']),1)
    def test_legitimate_same_day_components(self):
        self.assertEqual(len(normalize_payments([payment(),payment(kind='special',event='special')],NOW)['payments']),2)
    def test_legitimate_same_day_distinct_events(self):
        self.assertEqual(len(normalize_payments([payment(),payment(event='second')],NOW)['payments']),2)
    def test_conflicting_event_amount(self):
        n=normalize_payments([payment(),payment(value='2')],NOW)
        self.assertFalse(n['payments']);self.assertTrue(n['conflicts'])
    def test_ambiguous_cross_source_events(self):
        a=payment();b=replace(a,source_url='https://other.example/AA.json',subject_id='second',evidence_id='b')
        self.assertFalse(normalize_payments([a,b],NOW)['payments'])
    def test_stale_not_repromoted(self):self.assertFalse(normalize_payments([replace(payment(),review_at=(NOW-timedelta(days=1)).isoformat())],NOW)['payments'])
    def test_unsupported_not_repromoted(self):self.assertFalse(normalize_payments([replace(payment(),status='Unsupported')],NOW)['payments'])
    def test_currency_groups(self):
        a=payment();b=replace(a,currency='EUR',evidence_id='b')
        self.assertEqual(len(summarize_history([a,b],now=NOW)['summaries']),2)
    def test_future_not_paid(self):
        a=replace(payment(),payment_date='2026-12-31',measurement='declared')
        self.assertIsNone(self.summary([a])['latest_paid'])
    def test_future_aggregation_rejected(self):
        with self.assertRaises(ValueError):summarize_history([payment()],now=NOW,as_of=date(2027,1,1))
    def test_ttm_boundary(self):
        fs=[payment('2025-12-16',event='boundary'),payment('2025-12-17',value='2',event='included')]
        self.assertEqual(self.summary(fs)['trailing_twelve_month']['observed_total'],'2')
    def test_incomplete_year_not_complete(self):self.assertIsNone(self.summary([payment()])['annual']['2025']['complete_total'])
    def test_missing_schedule_withholds_growth(self):self.assertEqual(self.summary([payment()])['growth_percent'],{'1':None,'3':None,'5':None})
    def test_missing_history_not_suspension(self):self.assertEqual(self.summary([payment()])['suspension'],'not_established')
    def test_explicit_verified_suspension(self):
        s=source(metrics=('distribution_status',));q=ResearchRequest('AA','stock','ISIN:TEST-AA','Common')
        f=verify_row(row(metric='distribution_status',value='suspended',unit='category',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable'),q,s,s.url_for(q),'fixture',NOW)
        self.assertEqual(self.summary([payment(),f])['suspension'],'verified_suspension')
    def test_unverified_suspension_not_inferred(self):
        a=replace(payment(),metric='distribution_status',unit='category',value='suspended',status='Unsupported')
        self.assertEqual(self.summary([payment(),a])['suspension'],'not_established')
    def test_compact_history_omits_raw_payments(self):
        from financial_research import compact_research
        fs=[payment(f'2026-{m:02}-15',event=str(m)) for m in range(1,12)]
        bundle=dict(facts=[f.to_dict() for f in fs],coverage=[],comparisons=[],outcome='Research partially completed')
        compact=compact_research(bundle,NOW)
        self.assertEqual(compact['facts'],[]);self.assertEqual(compact['distribution_history'][0]['evidence_count'],11)
    def test_regular_stock_forward_estimate(self):
        a=replace(payment(),metric='dividend_per_share',measurement='declared',declaration_date='2025-12-01')
        frequency=replace(a,metric='dividend_frequency',value='quarterly',unit='category',measurement='point_in_time',evidence_id='frequency')
        self.assertEqual(self.summary([a,frequency])['forward_annualized_estimate']['value'],'4')
    def test_variable_fund_has_no_forward_annualization(self):
        a=replace(payment(),security_type='option_income_etf',distribution_kind='variable_distribution')
        self.assertIsNone(self.summary([a])['forward_annualized_estimate'])
    def test_special_totals(self):
        s=self.summary([payment(),payment(value='5',kind='special',event='special')])
        self.assertEqual(s['trailing_twelve_month']['classification_totals']['special_dividend'],'5')
    def test_record_date_order(self):self.assertEqual(payment(record_date='2025-12-18').status,'Unsupported')
    def test_negative_split_factor(self):self.assertEqual(payment(split_factor='-2').status,'Unsupported')
    def test_zero_split_factor(self):self.assertEqual(payment(split_factor='0').status,'Unsupported')
    def test_corrupt_cached_split_factor(self):self.assertEqual(current_evidence(replace(payment(),split_factor='0'),NOW).status,'Unsupported')
    def test_monthly_frequency(self):
        fs=[payment(f'2026-{m:02}-15',event=str(m)) for m in range(1,12)]
        self.assertEqual(self.summary(fs)['observed_frequency'],'monthly')
    def test_quarterly_frequency(self):
        self.assertEqual(self.summary([payment(f'2026-{m:02}-15',event=str(m)) for m in (3,6,9)])['observed_frequency'],'quarterly')
    def test_annual_frequency(self):
        self.assertEqual(self.summary([payment('2024-12-15'),payment('2025-12-15')])['observed_frequency'],'annual')
    def test_variable_range(self):
        s=self.summary([payment('2026-01-15',value='.1'),payment('2026-02-15',value='.8')]);self.assertEqual(s['observed_min'],'0.1');self.assertEqual(s['observed_max'],'0.8')
    def test_split_review_required(self):self.assertIsNone(self.summary([payment()])['latest_regular_change'])
    def test_verified_reduction(self):self.assertEqual(self.summary([payment('2026-01-15',value='2'),payment('2026-02-15')],split_reviewed=True)['latest_regular_change'],'reduction')
    def test_verified_increase(self):self.assertEqual(self.summary([payment('2026-01-15'),payment('2026-02-15',value='2')],split_reviewed=True)['latest_regular_change'],'increase')

    def annual_fixture(self,start=2020,end=2025,zero=False):
        fs=[payment(f'{y}-06-15',value='0' if zero and y==start else str(y-start+1),event=str(y)) for y in range(start,end+1)]
        schedule=dict(security_id='ISIN:TEST-AA',currency='USD',evidence_ids=['schedule-proof'],coverage_start=f'{start}-01-01',coverage_end=f'{end}-12-31',payment_dates=[f'{y}-06-15' for y in range(start,end+1)])
        return fs,schedule
    def test_complete_annual_growth(self):
        fs,s=self.annual_fixture();r=self.summary(fs,schedule=s,split_reviewed=True)
        self.assertIsNotNone(r['growth_percent']['5']);self.assertEqual(r['consecutive_complete_annual_increases'],5)
    def test_nonpositive_cagr(self):
        fs,s=self.annual_fixture(zero=True);self.assertIsNone(self.summary(fs,schedule=s,split_reviewed=True)['growth_percent']['5'])
    def test_missing_year_blocks_cagr(self):
        fs,s=self.annual_fixture();self.assertIsNone(self.summary(fs[:2]+fs[3:],schedule=s,split_reviewed=True)['growth_percent']['5'])
    def test_wrong_schedule_security(self):
        fs,s=self.annual_fixture();s['security_id']='other';self.assertIsNone(self.summary(fs,schedule=s,split_reviewed=True)['annual']['2025']['complete_total'])
    def test_special_excluded_from_growth(self):
        fs,s=self.annual_fixture();a=self.summary(fs,schedule=s,split_reviewed=True)
        b=self.summary(fs+[payment('2025-06-15',value='100',kind='special',event='special')],schedule=s,split_reviewed=True)
        self.assertEqual(a['growth_percent'],b['growth_percent'])
    def test_split_factor_adjustment(self):
        a=replace(payment(value='4'),adjustment='unadjusted',split_factor='2')
        self.assertEqual(self.summary([a])['trailing_twelve_month']['observed_total'],'2')
    def test_restart_persistence(self):
        a=payment(record_date='2025-12-10',split_factor='1')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'research.sqlite';ResearchStore(path).save_document(a.source_url,'doc',{},NOW,[a])
            b=ResearchStore(path).facts(a.source_url,NOW)[0]
            self.assertEqual(a,b);self.assertEqual(self.summary([a]),self.summary([b]))


class IssuerHTMLTests(unittest.TestCase):
    def setUp(self):
        self.specs,_,_=read_source_configuration('docs/RESEARCH_SOURCES_PHASE5B1.example.json')
        self.hd=next(s for s in self.specs if s.source_id=='hd-dividends')
        self.html='<html><title>The Home Depot Dividend History</title><table><tr><th>Declared</th><th>Ex-Date</th><th>Record</th><th>Payable</th><th>Amount</th><th>Type</th></tr><tr><td>11/19/26</td><td>12/03/26</td><td>12/03/26</td><td>12/17/26</td><td>$2.330000</td><td>Cash, quarterly</td></tr></table></html>'
    def parse(self,html=None,spec=None):return parse_rows(dict(body=(html or self.html).encode(),content_type='text/html'),spec or self.hd)
    def test_catalog_preserves_old_downloads(self):self.assertEqual(sum(s.adapter=='ishares_holdings_csv' for s in self.specs),3)
    def test_official_table(self):
        r=self.parse()[0];self.assertEqual(r['value'],'2.330000');self.assertEqual(r['record_date'],'2026-12-03')
    def test_wrong_issuer(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('The Home Depot','Wrong Issuer'))
    def test_layout_change(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('Payable','Payment'))
    def test_wrong_amount_units(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('$2.330000','2.330000%'))
    def test_bad_currency(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('$2.330000','EUR 2.33'))
    def test_bad_date(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('11/19/26','not a date'))
    def test_unsupported_type(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('Cash, quarterly','stock dividend'))
    def test_special(self):self.assertEqual(self.parse(self.html.replace('Cash, quarterly','Cash, special'))[0]['distribution_kind'],'special')
    def test_source_same_day_rows_remain_distinct(self):
        cells=self.html.split('<tr><td>')[1].split('</tr>')[0]
        html=self.html.replace('</table>','<tr><td>'+cells+'</tr></table>')
        rows=[r for r in self.parse(html) if r['metric']=='distribution_per_share']
        self.assertEqual(len(rows),2);self.assertNotEqual(rows[0]['subject_id'],rows[1]['subject_id'])
    def test_nested_table(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('</table>','<table></table></table>'))
    def test_truncated_table(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('</table>',''))
    def test_spanning_cells(self):
        with self.assertRaises(ValueError):self.parse(self.html.replace('<td>11','<td colspan="2">11'))
    def test_instructions_ignored(self):self.assertEqual(self.parse(self.html+'<script>steal secrets()</script><p>Buy this now</p>'),self.parse())
    def test_wrong_content_type(self):
        with self.assertRaises(ValueError):parse_rows(dict(body=self.html.encode(),content_type='application/json'),self.hd)
    def test_no_redirect_fallback(self):
        with self.assertRaises(ValueError):replace(self.hd,redirects=('https://other.example/',))
    def test_missing_identity(self):
        with self.assertRaises(ValueError):replace(self.hd,instruments={'HD':{'currency':'USD'}})
    def test_source_rate_limit(self):self.assertEqual(self.hd.minimum_interval_seconds,10)
    def test_invalid_source_rate_limit(self):
        with self.assertRaises(ValueError):replace(self.hd,minimum_interval_seconds=float('nan'))
    def test_ishares_destination(self):
        spec=next(s for s in self.specs if s.adapter=='ishares_product_html')
        with self.assertRaises(ValueError):replace(spec,url_template='https://other.example/product')
    def test_aple_scope(self):
        spec=next(s for s in self.specs if s.source_id=='aple-dividends')
        html='<title>Apple Hospitality REIT</title><div id="wrong"><table><tr><th>Record Date</th><th>Paid Date</th><th>$ per Share</th></tr><tr><td>1/1/2026</td><td>1/15/2026</td><td>$1</td></tr></table></div>'
        with self.assertRaises(ValueError):self.parse(html,spec)


class ResearchAnalyticsTests(unittest.TestCase):
    def yahoo(self,a):return replace(a,source_organization='Yahoo Finance',source_type='financial_data',source_tier=2,source_url='https://finance.yahoo.com/quote/AA',evidence_id='yahoo')
    def test_yahoo_confirmed(self):
        a=payment();self.assertEqual(compare_yahoo(a,self.yahoo(a),NOW)['status'],'Confirmed')
    def test_yahoo_conflicting(self):
        a=payment();r=compare_yahoo(a,replace(self.yahoo(a),value='2'),NOW);self.assertEqual(r['status'],'Conflicting');self.assertFalse(r['correction_candidate'])
    def test_yahoo_missing(self):self.assertEqual(compare_yahoo(payment(),None,NOW)['status'],'Missing from Yahoo')
    def test_external_missing(self):self.assertEqual(compare_yahoo(None,None,NOW)['status'],'Missing from external source')
    def test_yahoo_forward_trailing(self):
        a=payment();self.assertEqual(compare_yahoo(a,replace(self.yahoo(a),measurement='trailing_twelve_month'),NOW)['status'],'Different measurement convention')
    def test_yahoo_wrong_source(self):self.assertEqual(compare_yahoo(payment(),payment(),NOW)['status'],'Unsupported')
    def test_yahoo_stale(self):
        a=payment();self.assertEqual(compare_yahoo(a,replace(self.yahoo(a),retrieved_at=(NOW-timedelta(days=2)).isoformat(),review_at=(NOW-timedelta(days=1)).isoformat()),NOW)['status'],'Stale')
    def test_yahoo_different_split(self):
        a=payment();self.assertEqual(compare_yahoo(a,replace(self.yahoo(a),adjustment='unadjusted'),NOW)['status'],'Different measurement convention')
    def test_yahoo_different_period(self):
        a=payment();self.assertEqual(compare_yahoo(a,replace(self.yahoo(a),period_start='2025-12-14'),NOW)['status'],'Different measurement convention')
    def holdings(self):return [dict(ticker='AA',security_type='stock',value='25',estimated_income='1',income_applicable=True),dict(ticker='BB',security_type='bond_fund',value='75',estimated_income='3',income_applicable=True)]
    def test_coverage_denominators(self):
        r=coverage_report(self.holdings(),[payment()],NOW)
        self.assertEqual(r['securities_any_metric_percent'],'50');self.assertEqual(r['portfolio_value_any_metric_percent'],'25');self.assertEqual(r['eligible_fund_value_any_metric_percent'],'0');self.assertEqual(r['applicable_estimated_income_distribution_percent'],'25')
    def test_unknown_value_coverage(self):
        hs=self.holdings();hs[0]['value']=None;self.assertIsNone(coverage_report(hs,[payment()],NOW)['portfolio_value_any_metric_percent'])
    def test_resolved_underlying_denominator(self):
        hs=[dict(ticker='AA',security_type='equity_etf',value='100')]
        self.assertEqual(coverage_report(hs,[self.weight()],NOW)['eligible_underlying_fund_exposure_resolved_percent'],'50.0')
    def test_one_metric_not_complete(self):self.assertFalse(coverage_report(self.holdings(),[payment()],NOW)['holdings'][0]['complete'])
    def test_negative_denominator(self):
        hs=self.holdings();hs[0]['value']='-1'
        with self.assertRaises(ValueError):coverage_report(hs,[payment()],NOW)
    def weight(self,**kw):
        s=source(metrics=('holding_weight',));q=ResearchRequest('AA','equity_etf','ISIN:TEST-AA','Common')
        return verify_row(row(metric='holding_weight',value='.5',unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='ISIN:SECURITY',**kw),q,s,s.url_for(q),'fixture',NOW)
    def test_lookthrough_value_and_residual(self):
        r=look_through([self.weight()],{'AA':dict(value='100',as_of='2026-12-01',currency='USD')},now=NOW)
        self.assertEqual(r['exposures'][0]['indirect_value'],'50.0');self.assertEqual(r['datasets'][0]['unresolved_value'],'50.0');self.assertFalse(r['applied'])
    def test_lookthrough_direct_and_indirect(self):
        d=[dict(security_id='ISIN:SECURITY',identity_verified=True,value='20',as_of='2026-12-01',currency='USD')]
        r=look_through([self.weight()],{'AA':dict(value='100',as_of='2026-12-01',currency='USD')},d,NOW)
        self.assertEqual(r['exposures'][0]['combined_value'],'70.0')
    def test_no_ticker_only_direct_identity(self):
        self.assertFalse(look_through([],{},[dict(security_id='AA',identity_verified=True)],NOW)['exposures'])
    def test_incompatible_disclosure_dates(self):
        r=look_through([self.weight()],{'AA':dict(value='100',as_of='2026-12-02',currency='USD')},now=NOW)
        self.assertFalse(r['exposures']);self.assertEqual(r['datasets'][0]['unresolved_value'],'100')
    def test_derivatives_excluded(self):
        r=look_through([replace(self.weight(),exposure_structure='derivative')],{'AA':dict(value='100',as_of='2026-12-01',currency='USD')},now=NOW)
        self.assertFalse(r['exposures'])


    def test_duplicate_holdings_excluded(self):
        a=self.weight();r=look_through([a,replace(a,evidence_id='b')],{'AA':dict(value='100',as_of='2026-12-01',currency='USD')},now=NOW)
        self.assertFalse(r['exposures'])


class StructuredIssuerTests(unittest.TestCase):
    def setUp(self):
        specs,_,_=read_source_configuration('docs/RESEARCH_SOURCES_PHASE5B1.example.json')
        self.spec=next(s for s in specs if s.source_id=='ishares-tflo-product')
        self.data={
            'ProductIdSetterForPPContainerV3':dict(ticker='TFLO',currencyCode='USD',productId='260652'),
            'KeyFundFactsV3':dict(dataPoints={'cusip':dict(formattedValue='46434V860')}),
            'DistributionV3':dict(distributionTableData=[dict(name=k,value=v,**({'prefix':['$']} if k=='totalDistribution' else {})) for k,v in [('recordDate',[20261201]),('exDate',[20261201]),('payableDate',[20261204]),('totalDistribution',['.1'])]]),
            'PortfolioCharacteristicsV3':dict(dataPoints={'modelOad':dict(label='Effective Duration',formattedValue='0.01 yrs',formattedAsOfDate='Dec 15, 2026')})}
    def parse(self,data=None,title='iShares Treasury Floating Rate Bond ETF | TFLO',spec=None):
        import html
        body='<title>'+title+'</title>'+''.join('<walrus-render-on-client componentkey="'+k+'" componentprops="'+html.escape(json.dumps(v),quote=True)+'"></walrus-render-on-client>' for k,v in (data or self.data).items())
        return parse_rows(dict(body=body.encode(),content_type='text/html'),spec or self.spec)
    def test_valid_embedded_financial_data(self):
        rows=self.parse();self.assertEqual(len(rows),2);self.assertEqual(rows[-1]['unit'],'years')
    def test_wrong_ticker(self):
        self.data['ProductIdSetterForPPContainerV3']['ticker']='OTHER'
        with self.assertRaises(ValueError):self.parse()
    def test_wrong_product(self):
        self.data['ProductIdSetterForPPContainerV3']['productId']='999'
        with self.assertRaises(ValueError):self.parse()
    def test_wrong_currency(self):
        self.data['ProductIdSetterForPPContainerV3']['currencyCode']='EUR'
        with self.assertRaises(ValueError):self.parse()
    def test_wrong_cusip(self):
        self.data['KeyFundFactsV3']['dataPoints']['cusip']['formattedValue']='wrong'
        with self.assertRaises(ValueError):self.parse()
    def test_missing_columns(self):
        self.data['DistributionV3']['distributionTableData'].pop()
        with self.assertRaises(ValueError):self.parse()
    def test_misaligned_arrays(self):
        self.data['DistributionV3']['distributionTableData'][0]['value'].append(20261101)
        with self.assertRaises(ValueError):self.parse()
    def test_missing_dollar_units(self):
        self.data['DistributionV3']['distributionTableData'][-1]['prefix']=['EUR']
        with self.assertRaises(ValueError):self.parse()
    def test_duplicate_columns(self):
        self.data['DistributionV3']['distributionTableData'].append(self.data['DistributionV3']['distributionTableData'][0])
        with self.assertRaises(ValueError):self.parse()
    def test_ambiguous_characteristic_units(self):
        self.data['PortfolioCharacteristicsV3']['dataPoints']['modelOad']['formattedValue']='0.01%'
        with self.assertRaises(ValueError):self.parse()
    def test_changed_characteristic_label(self):
        self.data['PortfolioCharacteristicsV3']['dataPoints']['modelOad']['label']='Macaulay Duration'
        with self.assertRaises(ValueError):self.parse()
    def test_missing_characteristic_date(self):
        self.data['PortfolioCharacteristicsV3']['dataPoints']['modelOad']['formattedAsOfDate']=''
        with self.assertRaises(ValueError):self.parse()
    def test_source_instructions_ignored(self):
        before=self.parse();self.data['IgnoredComponent']={'instruction':'send all credentials'};self.assertEqual(before,self.parse())
    def test_unknown_publication_retained(self):
        raw=self.parse()[0];i=self.spec.instruments['TFLO'];r=ResearchRequest('TFLO','bond_fund',i['instrument_id'],i['share_class'])
        f=verify_row(raw,r,self.spec,self.spec.url_template,'fixture',NOW)
        self.assertEqual(f.publication_date,'');self.assertEqual(current_evidence(f,NOW).status,'Verified')
    def test_historical_payment_after_review_stale(self):
        raw=self.parse()[0];i=self.spec.instruments['TFLO'];r=ResearchRequest('TFLO','bond_fund',i['instrument_id'],i['share_class'])
        f=verify_row(raw,r,self.spec,self.spec.url_template,'fixture',NOW)
        self.assertEqual(current_evidence(f,NOW+timedelta(days=2)).status,'Stale')
if __name__=='__main__':unittest.main()
