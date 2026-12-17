"""Synthetic regression for an already-combined HD holding, never private data."""
import copy,json,tempfile,unittest
from pathlib import Path
from decimal import Decimal
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.integrated_ai import prepare_snapshot
from portfolio_validation import validate_financials


class HDQuantityScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.rows=[dict(ticker='HD',shares=16,amount_invested=1200,current_price=100,annual_div_per_share=4,asset_type='Stock',sector='Consumer Cyclical'),
                   dict(ticker='OTHER',shares=10,amount_invested=800,current_price=100,annual_div_per_share=2,asset_type='Stock',sector='Technology')]
        self.context=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares='10',equate_shares='6',combined_beneficial_shares='16',reconciliation_complete=True,as_of_date='2026-12-01')),open_position={})

    def snapshot(self):
        return prepare_snapshot(self.rows,metrics_frame(self.rows),'Review','mock','',apply_research=False,portfolio_db_path=Path(self.tmp.name)/'portfolio.db',hd_historical_context=self.context,external_context={})

    def test_already_combined_holding_has_independent_hd_valuation(self):
        snapshot=self.snapshot();report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(report['coverage']['direct']['missing_valuation_tickers'],[])
        self.assertEqual(report['coverage']['direct']['eligible_market_value'],2600)
        self.assertEqual(report['summary']['FAIL'],0)
        for name in ('diversification','concentration','income_stability','dividend_growth_potential','total_return_potential','risk','data_quality'):
            checks=[f for f in report['findings'] if f['section']=='health' and f['metric']==name]
            self.assertEqual(checks[0]['status'],'PASS',checks)

    def test_scope_is_captured_and_original_quantity_unchanged(self):
        before=copy.deepcopy(self.rows);snapshot=self.snapshot()
        self.assertEqual(self.rows,before);self.assertEqual(snapshot.inputs[0]['shares'],16)
        self.assertEqual(snapshot.payload['validation_context']['holding_quantity_scopes']['HD'],'combined_beneficial')
        self.assertEqual(snapshot.payload['totals']['portfolio_value'],2600)
        self.assertEqual(snapshot.payload['totals']['cost_basis'],2000)

    def test_merrill_only_still_adds_equate_once(self):
        self.rows[0]['shares']=10
        snapshot=self.snapshot();report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(snapshot.payload['validation_context']['holding_quantity_scopes']['HD'],'merrill_custody')
        self.assertEqual(snapshot.payload['totals']['portfolio_value'],2600)
        self.assertEqual(report['summary']['FAIL'],0)

    def test_unrelated_quantity_mismatch_stays_unverifiable(self):
        self.rows[0]['shares']=14
        snapshot=self.snapshot();report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertIn('HD',report['coverage']['direct']['missing_valuation_tickers'])
        self.assertTrue(any(f['metric']=='merrill_custody_shares' and f['status']=='FAIL' for f in report['findings']))

    def test_false_completion_never_authorizes_combined_scope(self):
        self.context['reconciliation']['current_custody']['reconciliation_complete']=False
        snapshot=self.snapshot();self.assertEqual(snapshot.payload['holding_quantity_scopes']['HD'],'merrill_custody')
        self.assertIn('HD',validate_financials(snapshot.inputs,snapshot.payload)['coverage']['direct']['missing_valuation_tickers'])

    def test_missing_completion_is_not_complete_combined_evidence(self):
        del self.context['reconciliation']['current_custody']['reconciliation_complete']
        self.assertEqual(self.snapshot().payload['holding_quantity_scopes']['HD'],'merrill_custody')

    def test_forged_combined_scope_cannot_bypass_quantity_or_completion(self):
        for field,value in (('combined_beneficial_shares','18'),('equate_shares','7'),('reconciliation_complete',False),('merrill_shares',None)):
            with self.subTest(field=field):
                snapshot=self.snapshot();payload=snapshot.payload
                payload['validation_context']['hd_custody'][field]=value
                report=validate_financials(snapshot.inputs,payload)
                self.assertIn('HD',report['coverage']['direct']['missing_valuation_tickers'])
                self.assertTrue(any(f['metric']=='combined_scope_support' and f['status']=='FAIL' for f in report['findings']))

    def test_missing_price_remains_unverifiable(self):
        snapshot=self.snapshot();inputs=snapshot.inputs;inputs[0]['current_price']=None
        report=validate_financials(inputs,snapshot.payload)
        self.assertIn('HD',report['coverage']['direct']['missing_valuation_tickers'])

    def test_precision_mismatch_uses_unchanged_strict_tolerance(self):
        self.rows[0]['shares']=16.000001
        snapshot=self.snapshot();self.assertEqual(snapshot.payload['holding_quantity_scopes']['HD'],'merrill_custody')
        self.assertIn('HD',validate_financials(snapshot.inputs,snapshot.payload)['coverage']['direct']['missing_valuation_tickers'])

    def test_other_quantities_are_dynamic_not_reported_private_values(self):
        self.rows[0]['shares']=25
        self.context['reconciliation']['current_custody'].update(merrill_shares='18.5',equate_shares='6.5',combined_beneficial_shares='25')
        snapshot=self.snapshot();report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(report['coverage']['direct']['eligible_market_value'],3500)
        self.assertEqual(report['summary']['FAIL'],0)

    def test_declared_scope_is_immutable_and_changes_fingerprint(self):
        snapshot=self.snapshot();payload=snapshot.payload
        payload['validation_context']['holding_quantity_scopes']['HD']='merrill_custody'
        self.assertEqual(snapshot.payload['validation_context']['holding_quantity_scopes']['HD'],'combined_beneficial')
        from portfolio_snapshot import capture_snapshot
        altered=capture_snapshot(snapshot.inputs,payload,json.loads(snapshot.configuration_json))
        self.assertNotEqual(snapshot.fingerprint,altered.fingerprint)
        self.assertNotEqual(snapshot.material_fingerprint,altered.material_fingerprint)
        report=validate_financials(snapshot.inputs,payload)
        self.assertIn('HD',report['coverage']['direct']['missing_valuation_tickers'])

    def test_equate_basis_is_not_added_to_already_combined_record(self):
        self.context['open_position']['equate_cost_basis']='500'
        snapshot=self.snapshot();report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(snapshot.payload['totals']['cost_basis'],2000)
        self.assertEqual(report['summary']['FAIL'],0)

    def test_full_export_retains_quantity_scope_without_mutating_holdings(self):
        from portfolio_export import build_export_payload
        payload=build_export_payload(self.rows,metrics_frame(self.rows),portfolio_db_path=Path(self.tmp.name)/'portfolio.db',hd_historical_context=self.context,external_context={})
        self.assertEqual(payload['holding_quantity_scopes']['HD'],'combined_beneficial')
        self.assertEqual(next(r for r in payload['holdings'] if r['ticker']=='HD')['shares'],16)

    def test_fund_without_weights_is_unresolved_before_or_after_manual_ai(self):
        self.rows.append(dict(ticker='FUND',shares=5,amount_invested=400,current_price=100,annual_div_per_share=2,asset_type='ETF',sector='Unclassified'))
        report=validate_financials(self.snapshot().inputs,self.snapshot().payload)
        self.assertEqual(report['coverage']['fund']['percentage'],0)
        self.assertEqual(report['coverage']['fund']['unresolved_market_value'],500)
        self.assertEqual(report['coverage']['direct']['missing_valuation_tickers'],[])


if __name__=='__main__':unittest.main()
