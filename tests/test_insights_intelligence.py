"""Behavioral Phase 3 checks with captured synthetic data and no providers."""
import copy
import json
import unittest
from datetime import datetime, timezone, timedelta
from tests.reproduce_phase2a import synthetic_portfolio
from portfolio_snapshot import capture_snapshot
from portfolio_validation import validate_financials, compact_validation_report
from portfolio_ai_response import response_template, validate_response
from portfolio_insights_evidence import add_insights_evidence
from nicegui_app.services.insights_intelligence import build_insights_intelligence


class InsightsTests(unittest.TestCase):
    """Exercise independent values, partial schema isolation and freshness."""
    def setUp(self):
        self.rows = [dict(ticker=t, shares=q, current_price=p, amount_invested=90,
                          annual_div_per_share=d, asset_type=a, sector=s) for t,q,p,d,a,s in
                     [('AA',10,100,4,'Stock','Technology'),('BB',5,100,0,'Stock','Energy'),('FUND',10,100,6,'ETF','Unclassified')]]
        self.snapshot, self.metrics = synthetic_portfolio(self.rows)
        self.template = response_template(self.snapshot.snapshot_id)
        self.template['portfolio_analysis']['summary'] = 'Valid Analysis survives optional section rejection.'
        self.report = validate_financials(self.snapshot.inputs, self.snapshot.payload)
        self.registry = {}
        add_insights_evidence(self.registry, self.report)

    def parse(self, template=None):
        return validate_response(json.dumps(template or self.template), self.snapshot.snapshot_id, {'AA','BB','FUND'}, self.registry)

    def view(self, payload=None, saved=None):
        captured = self.snapshot if payload is None else capture_snapshot(self.snapshot.inputs, payload, json.loads(self.snapshot.configuration_json))
        return build_insights_intelligence(captured, saved)

    def test_current_math_verified_without_ai(self):
        view = self.view()
        self.assertEqual(view.ai_status, 'Not yet analyzed')
        self.assertEqual(view.sections['allocation_diversification'].status, 'Verified')
        self.assertEqual(view.sections['yield_income'].status, 'Verified')
        self.assertEqual(view.sections['fund_lookthrough'].coverage['fund']['percentage'], 0)

    def test_wrong_insights_totals_fail_locally(self):
        for key in ('portfolio_value','annual_income','weighted_yield_pct','average_monthly_income'):
            with self.subTest(key=key):
                payload = self.snapshot.payload
                payload['insights_validation']['totals'][key] += 20
                report = validate_financials(self.snapshot.inputs,payload)
                self.assertTrue(any(f['status']=='FAIL' and f['metric']==key and f['section'].startswith('insights') for f in report['findings']))

    def test_wrong_yield_and_concentration_detected(self):
        for namespace,key in [('yield','highest_yield_pct'),('yield','yield_spread_pct'),
                              ('concentration','largest_holding_weight_pct'),('concentration','top3_income_pct'),
                              ('concentration','largest_income_weight_pct')]:
            with self.subTest(key=key):
                payload=self.snapshot.payload
                payload['insights_validation'][namespace][key]+=10
                self.assertTrue(any(f['status']=='FAIL' and f['metric']==key for f in validate_financials(self.snapshot.inputs,payload)['findings']))

    def test_wrong_missing_duplicate_and_unsupported_insights_categories(self):
        for mode in ('wrong','missing','duplicate','unsupported'):
            with self.subTest(mode=mode):
                payload=self.snapshot.payload
                records=payload['insights_validation']['allocation']
                if mode=='wrong': records[0]['market_value']+=50
                elif mode=='missing': records.pop()
                elif mode=='duplicate': records.append(copy.deepcopy(records[0]))
                else: records.append(dict(asset_type='Invented',market_value=500,allocation_pct=20))
                model=self.view(payload)
                self.assertEqual(model.sections['allocation_diversification'].status,'Calculation discrepancy')

    def test_all_failures_transmitted(self):
        payload=self.snapshot.payload
        payload['insights_validation']['totals']['annual_income']+=1
        report=validate_financials(self.snapshot.inputs,payload)
        self.assertEqual(len(compact_validation_report(report)['critical_discrepancies']),sum(f['status']=='FAIL' for f in report['findings']))

    def test_valid_numeric_claim_uses_verified_evidence(self):
        identity='verified:insights:yield_income'
        evidence=self.registry[identity]
        self.template['insights_findings']=[dict(finding_id='income',section='yield_income',observation='Captured annual income.',evidence_id=identity,metric='annual_income',value=evidence.data['metrics']['annual_income'])]
        self.assertEqual(self.parse()['insights_findings'][0]['value'],100)

    def test_unsupported_numeric_and_overlap_commentary_isolated(self):
        for text in ('Portfolio value is $99999.', 'The ETF owns HD.', 'There is zero overlap.', 'Dividend growth is reliable.', '<script>bad</script>'):
            with self.subTest(text=text):
                self.template['portfolio_insights']['fund_lookthrough']=text
                result=self.parse()
                self.assertTrue(result['portfolio_analysis']['summary'])
                self.assertFalse(result['portfolio_insights']['fund_lookthrough'])
                self.assertIn('fund_lookthrough',result['insights_validation_errors'])

    def test_malformed_subsection_keeps_other_sections(self):
        self.template['portfolio_insights']['yield_income']=[]
        self.template['portfolio_insights']['allocation_diversification']='Classification evidence remains limited.'
        result=self.parse()
        self.assertTrue(result['portfolio_insights']['allocation_diversification'])
        self.assertTrue(result['portfolio_analysis']['summary'])
        self.assertIn('yield_income',result['insights_validation_errors'])

    def test_bad_insights_claim_does_not_discard_analysis(self):
        identity=next(iter(self.registry))
        for patch in ({'evidence_id':'invented'}, {'value':99999}, {'ticker':'NVDA'}, {'section':'yield_income'}):
            metric=next(iter(self.registry[identity].data['metrics']))
            row=dict(finding_id='bad',section='allocation_diversification',observation='Captured metric.',evidence_id=identity,metric=metric,value=self.registry[identity].data['metrics'][metric])
            row.update(patch)
            self.template['insights_findings']=[row]
            result=self.parse()
            self.assertEqual(result['insights_findings'],[])
            self.assertTrue(result['portfolio_analysis']['summary'])

    def test_legacy_responses_do_not_manufacture_insights(self):
        for version in ('1.0','1.1'):
            template=copy.deepcopy(self.template)
            template['schema_version']=version
            template.pop('insights_findings')
            if version=='1.0': template.pop('analysis_findings')
            self.assertEqual(self.parse(template)['insights_findings'],[])

    def test_stale_ai_does_not_change_math(self):
        saved=dict(fingerprint='old',material_fingerprint='old',structured_result=self.parse())
        model=self.view(saved=saved)
        self.assertEqual(model.freshness,'outdated')
        self.assertEqual(model.sections['yield_income'].status,'Verified')

    def test_material_edits_sales_closures_and_reopening_are_outdated(self):
        saved=dict(fingerprint=self.snapshot.fingerprint,material_fingerprint=self.snapshot.material_fingerprint,structured_result=self.parse())
        for changes in ({'shares':5},{'shares':0},{'shares':11},{'annual_div_per_share':5},{'sector':'Energy'},{'asset_type':'REIT'}):
            rows=copy.deepcopy(self.rows);rows[0].update(changes)
            snapshot,_=synthetic_portfolio(rows)
            self.assertEqual(build_insights_intelligence(snapshot,saved).freshness,'outdated')

    def test_prices_are_market_movement(self):
        saved=dict(fingerprint=self.snapshot.fingerprint,material_fingerprint=self.snapshot.material_fingerprint,structured_result=self.parse())
        self.rows[0]['current_price']=110
        snapshot,_=synthetic_portfolio(self.rows)
        self.assertEqual(build_insights_intelligence(snapshot,saved).freshness,'market_movement')

    def test_old_snapshot_without_insights_still_readable(self):
        payload=self.snapshot.payload;payload.pop('insights_validation')
        self.assertIn('yield_income',self.view(payload).sections)

    def test_missing_dividend_is_not_confirmed_zero(self):
        rows=copy.deepcopy(self.rows); rows[1]['annual_div_per_share']=None
        snapshot,_=synthetic_portfolio(rows)
        report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertTrue(any(f['section']=='insights_yield_income' and f['status']=='UNVERIFIABLE' for f in report['findings']))

    def test_empty_portfolio_no_crash(self):
        snapshot,_=synthetic_portfolio([])
        self.assertEqual(len(build_insights_intelligence(snapshot).sections),3)

    def test_captured_inputs_are_immutable_for_late_result(self):
        saved=dict(fingerprint=self.snapshot.fingerprint,material_fingerprint=self.snapshot.material_fingerprint,structured_result=self.parse())
        self.rows[0]['shares']=1
        snapshot,_=synthetic_portfolio(self.rows)
        self.assertEqual(build_insights_intelligence(snapshot,saved).freshness,'outdated')
        self.assertEqual(self.snapshot.inputs[0]['shares'],10)

    def fund(self, weights=None, unit='fraction', stale=False):
        """Use genuine snapshot preparation with synthetic Yahoo provenance."""
        stamp=(datetime.now(timezone.utc)-timedelta(hours=2 if stale else 0)).isoformat()
        options={} if weights is None else dict(fund_weights={'FUND':weights},external_context={
            'fund_weight_metadata':{'FUND':dict(source='Yahoo Finance',weight_unit=unit,retrieved_at=stamp)}})
        return synthetic_portfolio(self.rows,**options)[0]

    def test_partial_fund_denominators_are_distinct(self):
        model=build_insights_intelligence(self.fund({'Technology':.6,'Energy':.2}))
        coverage=model.sections['fund_lookthrough'].coverage
        self.assertEqual(coverage['fund']['percentage'],80)
        info=coverage['fund_information']
        self.assertEqual(info['fund_count_pct'],100)
        self.assertEqual(info['eligible_value_with_information_pct'],100)
        self.assertEqual(info['portfolio_value_with_information_pct'],40)
        self.assertEqual(coverage['fund']['unresolved_market_value'],200)
        self.assertEqual(model.sections['fund_lookthrough'].status,'Verified')

    def test_complete_fund_coverage(self):
        model=build_insights_intelligence(self.fund({'Technology':.6,'Energy':.4}))
        self.assertEqual(model.sections['fund_lookthrough'].coverage['fund']['percentage'],100)
        self.assertEqual(model.sections['fund_lookthrough'].status,'Verified')

    def test_missing_fund_information_not_false_zero_overlap(self):
        model=build_insights_intelligence(self.fund())
        self.assertEqual(model.sections['fund_lookthrough'].coverage['overlap']['status'],'Unavailable')
        self.assertEqual(model.sections['fund_lookthrough'].coverage['fund_information']['fund_count_pct'],0)

    def test_stale_metadata_is_not_current_information(self):
        model=build_insights_intelligence(self.fund({'Technology':1},stale=True))
        self.assertEqual(model.sections['fund_lookthrough'].coverage['fund_information']['fund_count_pct'],0)

    def test_wrong_fund_units_and_invalid_weights_not_accepted(self):
        for weights,unit in [({'Technology':60},'fraction'),({'Technology':1},'guess'),({'Technology':-1},'fraction')]:
            with self.subTest(unit=unit,weights=weights):
                model=build_insights_intelligence(self.fund(weights,unit))
                self.assertEqual(model.sections['fund_lookthrough'].coverage['fund_information']['fund_count_pct'],0)

    def test_missing_residual_and_wrong_coverage_fail(self):
        snapshot=self.fund({'Technology':.6,'Energy':.2})
        for metric in ('unresolved_value','fund_lookthrough_completeness_pct','fund_total_value'):
            payload=snapshot.payload;payload['insights_validation']['fund_lookthrough'][metric]=999
            report=validate_financials(snapshot.inputs,payload)
            self.assertTrue(any(f['metric']==metric and f['status']=='FAIL' for f in report['findings']))

    def test_no_funds_have_no_applicable_fund_count_denominator(self):
        snapshot,_=synthetic_portfolio(self.rows[:2])
        info=build_insights_intelligence(snapshot).sections['fund_lookthrough'].coverage['fund_information']
        self.assertEqual(info['eligible_funds'],0)
        self.assertIsNone(info['fund_count_pct'])

    def test_hd_beneficial_income_included_with_unknown_external_basis(self):
        rows=[dict(self.rows[0],ticker='HD')]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=10,equate_shares=5,combined_beneficial_shares=15)))
        snapshot,_=synthetic_portfolio(rows,hd_historical_context=hd)
        report=validate_financials(snapshot.inputs,snapshot.payload)
        f=next(f for f in report['findings'] if f['section']=='insights_yield_income' and f['metric']=='annual_income')
        self.assertEqual(f['independently_calculated_value'],60)
        self.assertEqual(f['status'],'PASS')

    def test_single_holding_no_yield_spread(self):
        snapshot,_=synthetic_portfolio(self.rows[:1])
        report=validate_financials(snapshot.inputs,snapshot.payload)
        f=next(f for f in report['findings'] if f['section']=='insights_yield_income' and f['metric']=='yield_spread_pct')
        self.assertEqual(f['status'],'NOT_APPLICABLE')

    def test_unsupported_ticker_and_source_references_isolated(self):
        for text in ('NVDA evidence is missing.','Unknown source https://invented.example is unavailable.'):
            self.template['portfolio_insights']['yield_income']=text
            self.assertIn('yield_income',self.parse()['insights_validation_errors'])

    def test_missing_insights_fields_are_backward_compatible(self):
        self.template.pop('portfolio_insights');self.template.pop('insights_findings')
        self.assertTrue(self.parse()['portfolio_analysis']['summary'])

    def test_wrong_extreme_yield_ticker_is_detected(self):
        payload=self.snapshot.payload
        payload['insights_validation']['yield']['highest_yield_ticker']='BB'
        report=validate_financials(self.snapshot.inputs,payload)
        self.assertTrue(any(f['metric']=='highest_yield_ticker_match' and f['status']=='FAIL' for f in report['findings']))

    def test_legacy_unvalidated_insights_are_not_promoted(self):
        old=response_template(self.snapshot.snapshot_id)
        old['schema_version']='1.1';old['portfolio_insights']['yield_income']='Unsupported $99999 claim'
        model=self.view(saved=dict(structured_result=old))
        self.assertFalse(model.sections['yield_income'].observations)


if __name__=='__main__': unittest.main()
