import copy
import unittest
from portfolio_stress import stress_tests
from tests.enhancement2_fixtures import rows, PROFILE, NOW, evidence


class StressTests(unittest.TestCase):
    def test_uniform_declines_and_dividend_independence(self):
        result = stress_tests(rows(), PROFILE, as_of=NOW)
        for name, value in [('market_correction',9000), ('bear_market',8000), ('severe_decline',6500)]:
            with self.subTest(name=name):
                self.assertAlmostEqual(result[name]['projected_portfolio_value'], value)
                self.assertAlmostEqual(result[name]['original_annual_income'],1200)
                self.assertAlmostEqual(result[name]['projected_annual_income'],1200)
                self.assertEqual(result[name]['metadata']['status'],'Calculated')
                self.assertAlmostEqual(sum(result[name]['concentration_after'].values()),100)

    def test_recovery_twenty_percent_decline_requires_twenty_five_percent(self):
        self.assertAlmostEqual(stress_tests(rows(),PROFILE,as_of=NOW)['bear_market']['recovery_required_pct'],25)

    def test_configured_employer_only_and_revised_concentration(self):
        result = stress_tests(rows(),{**PROFILE,'employer_stock_ticker':'CORE'},as_of=NOW)['employer_decline']
        self.assertAlmostEqual(result['projected_portfolio_value'],7600)
        self.assertAlmostEqual(result['direct_employer_loss'],-2400)
        self.assertEqual(result['holdings'][1]['projected_value'],2000)
        self.assertAlmostEqual(result['employer_allocation_after_pct'],5600/7600*100)
        self.assertAlmostEqual(result['recovery_required_pct'],10000/7600*100-100)

    def test_missing_employer_is_not_inferred_as_hd(self):
        result = stress_tests(rows(),{},as_of=NOW)['employer_decline']
        self.assertIsNone(result['projected_portfolio_value'])
        self.assertEqual(result['metadata']['status'],'Insufficient data')

    def test_dividend_reduction_reference_and_yield_on_cost(self):
        result = stress_tests(rows(),PROFILE,as_of=NOW)['dividend_reduction']
        self.assertAlmostEqual(result['projected_annual_income'],1020)
        self.assertAlmostEqual(result['annual_income_lost'],180)
        self.assertAlmostEqual(result['monthly_income_impact'],-15)
        self.assertEqual(result['projected_portfolio_value'],10000)
        self.assertAlmostEqual(result['revised_yield_pct'],10.2)
        self.assertAlmostEqual(result['revised_yield_on_cost_pct'],1020/7500*100)

    def test_cash_and_explicit_exclusions(self):
        data = rows()+[dict(ticker='CASH',market_value=1000,annual_income=0,asset_type='Cash'),
                       dict(ticker='OUT',market_value=500,annual_income=0,asset_type='Stock',stress_excluded=True)]
        result = stress_tests(data,PROFILE,as_of=NOW)['bear_market']
        self.assertEqual(result['projected_portfolio_value'],9500)
        self.assertEqual(result['holdings'][-1]['projected_value'],500)

    def test_verified_duration_increase_and_decrease(self):
        data = [dict(ticker='BOND',market_value=10000,annual_income=400,asset_type='Bond Fund',duration=evidence())]
        result = stress_tests(data,PROFILE,as_of=NOW)
        self.assertEqual(result['rates_increase']['projected_portfolio_value'],9000)
        self.assertEqual(result['rates_decrease']['projected_portfolio_value'],11000)
        self.assertEqual(result['rates_increase']['projected_annual_income'],400)
        self.assertEqual(result['rates_increase']['metadata']['coverage_pct'],100)

    def test_missing_duration_is_explicit_not_complete_estimate(self):
        data = [dict(ticker='BOND',market_value=10000,annual_income=400,asset_type='Bond Fund')]
        result = stress_tests(data,PROFILE,as_of=NOW)['rates_increase']
        self.assertIsNone(result['projected_portfolio_value'])
        self.assertEqual(result['metadata']['status'],'Insufficient data')
        self.assertIn('BOND:verified_modified_duration',result['metadata']['missing_inputs'])

    def test_partial_rate_coverage_does_not_predict_reits(self):
        data = [dict(ticker='BOND',market_value=5000,annual_income=200,asset_type='Bond Fund',duration=evidence()),
                dict(ticker='REIT',market_value=5000,annual_income=300,asset_type='REIT')]
        result = stress_tests(data,PROFILE,as_of=NOW)['rates_increase']
        self.assertIsNone(result['projected_portfolio_value'])
        self.assertAlmostEqual(result['modeled_value_change'],-500)
        self.assertEqual(result['metadata']['coverage_pct'],50)
        self.assertEqual(result['metadata']['status'],'Partially calculated')
        self.assertIsNone(result['holdings'][1]['projected_value'])

    def test_stale_unverified_or_wrong_duration_measure_rejected(self):
        for item in [dict(evidence(),valid_until='2026-10-01'), dict(evidence(),status='Unverified'),
                     dict(evidence(),measure='macaulay_duration'),dict(evidence(),as_of='2027-01-01')]:
            with self.subTest(item=item):
                result=stress_tests([dict(ticker='B',market_value=10000,annual_income=0,asset_type='Bond',duration=item)],PROFILE,as_of=NOW)
                self.assertIsNone(result['rates_increase']['projected_portfolio_value'])

    def test_verified_indirect_exposure_changes_only_fund_slice(self):
        data=rows()+[dict(ticker='FUND',market_value=1000,annual_income=30,asset_type='ETF')]
        record=dict(evidence(),fund_ticker='FUND',employer_ticker='HD',weight=.1,security_id='ISIN:SYNTHETIC',identity_verified=True)
        result=stress_tests(data,PROFILE,as_of=NOW,lookthrough=[record])['employer_decline']
        self.assertEqual(result['projected_portfolio_value'],10370)
        self.assertEqual(result['direct_employer_loss'],-600)
        self.assertAlmostEqual(result['indirect_employer_exposure'][0]['value_change'],-30)
        self.assertEqual(result['holdings'][2]['projected_value'],970)
        self.assertEqual(result['unresolved_indirect_funds'],[])

    def test_ambiguous_or_unverified_lookthrough_not_applied(self):
        data=rows()+[dict(ticker='FUND',market_value=1000,annual_income=30,asset_type='ETF')]
        result=stress_tests(data,PROFILE,as_of=NOW,lookthrough=[dict(fund_ticker='FUND',employer_ticker='HD',weight=.5)])['employer_decline']
        self.assertEqual(result['projected_portfolio_value'],10400)
        self.assertEqual(result['unresolved_indirect_funds'],['FUND'])

    def test_missing_values_and_basis_never_become_zero(self):
        data=rows();data[0]['market_value']=None;data[1]['annual_income']=None;data[0]['cost_basis']=None
        result=stress_tests(data,PROFILE,as_of=NOW)['bear_market']
        self.assertIsNone(result['original_portfolio_value'])
        self.assertIsNone(result['projected_annual_income'])
        self.assertIsNone(result['revised_yield_on_cost_pct'])
        self.assertNotEqual(result['metadata']['status'],'Calculated')

    def test_inputs_are_immutable_and_results_repeat(self):
        data=rows();original=copy.deepcopy(data)
        a=stress_tests(data,PROFILE,as_of=NOW)
        self.assertEqual(a,stress_tests(data,PROFILE,as_of=NOW))
        self.assertEqual(data,original)

    def test_negative_inputs_and_empty_portfolio_status(self):
        data=rows();data[0]['market_value']=-1
        self.assertEqual(stress_tests(data,PROFILE,as_of=NOW)['bear_market']['metadata']['status'],'Invalid input')
        self.assertEqual(stress_tests([],PROFILE,as_of=NOW)['bear_market']['metadata']['status'],'Not applicable')


class StressEdgeTests(unittest.TestCase):
    def test_duplicate_fund_lots_apply_slice_once_per_lot(self):
        data=rows()+[dict(ticker='FUND',market_value=1000,annual_income=30,asset_type='ETF'),dict(ticker='FUND',market_value=2000,annual_income=60,asset_type='ETF')]
        record=dict(evidence(),fund_ticker='FUND',employer_ticker='HD',weight=.1,security_id='ISIN:SYNTHETIC',identity_verified=True)
        p=stress_tests(data,PROFILE,as_of=NOW,lookthrough=[record])['employer_decline']
        self.assertEqual(p['projected_portfolio_value'],12310)
        self.assertEqual(p['holdings'][-2]['projected_value'],970)
        self.assertEqual(p['holdings'][-1]['projected_value'],1940)
        self.assertEqual(p['indirect_employer_exposure'][0]['employer_exposure'],300)

    def test_unresolved_fund_exposure_is_not_fully_calculated(self):
        p=stress_tests(rows()+[dict(ticker='FUND',market_value=1000,annual_income=0,asset_type='ETF')],PROFILE,as_of=NOW)['employer_decline']
        self.assertEqual(p['metadata']['status'],'Partially calculated')
        self.assertIn('FUND:verified_employer_fund_weight',p['metadata']['missing_inputs'])

    def test_nonfinite_inputs_are_invalid(self):
        data=rows();data[0]['market_value']=float('nan')
        self.assertEqual(stress_tests(data,PROFILE,as_of=NOW)['bear_market']['metadata']['status'],'Invalid input')
