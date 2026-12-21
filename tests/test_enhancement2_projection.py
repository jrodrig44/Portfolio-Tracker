import copy
import math
import unittest
from portfolio_projection import projections, ProjectionAssumptions
from tests.enhancement2_fixtures import rows, PROFILE, NOW


class ProjectionTests(unittest.TestCase):
    def package(self, data=None, profile=None, **kwargs):
        return projections(rows(0) if data is None else data, PROFILE if profile is None else profile,
                           scenarios={'Test':ProjectionAssumptions(0,0,0)},as_of=NOW,**kwargs)

    def comparison(self, package, name='combined_reinvested', year=1):
        return next(r for r in package['scenarios']['Test']['comparisons'][name]['horizons'] if r['years']==year)

    def test_zero_growth_combined_reconciliation_reference(self):
        point=self.comparison(self.package())
        self.assertAlmostEqual(point['total_regular_contributions'],7280)
        self.assertAlmostEqual(point['total_espp_employee_contributions'],2600)
        self.assertAlmostEqual(point['estimated_espp_discount_benefit'],2600/.85-2600)
        self.assertAlmostEqual(point['ending_portfolio_value'],10000+7280+2600/.85)
        self.assertAlmostEqual(point['reconciliation_error'],0,places=7)
        self.assertEqual(point['total_dividends_generated'],0)

    def test_no_contributions_existing_value_not_counted_as_deposit(self):
        point=self.comparison(self.package(),'no_additional_contributions')
        self.assertEqual(point['starting_portfolio_value'],10000)
        self.assertEqual(point['ending_portfolio_value'],10000)
        self.assertEqual(point['total_regular_contributions'],0)
        self.assertEqual(point['total_espp_employee_contributions'],0)

    def test_regular_only_reference(self):
        point=self.comparison(self.package(),'regular_only')
        self.assertAlmostEqual(point['ending_portfolio_value'],17280)
        self.assertEqual(point['estimated_espp_discount_benefit'],0)

    def test_espp_only_and_purchase_discount(self):
        point=self.comparison(self.package(profile={**PROFILE,'regular_biweekly_contribution':0}))
        self.assertAlmostEqual(point['ending_portfolio_value'],10000+2600/.85)
        self.assertEqual(point['espp_pending_payroll_cash'],0)
        self.assertAlmostEqual(point['estimated_espp_discount_benefit'],458.82352941176464)

    def test_espp_timing_earns_appreciation_only_after_purchase(self):
        data=rows(0)
        assumption=ProjectionAssumptions(.1,0,0)
        p=projections(data,{**PROFILE,'regular_biweekly_contribution':0},scenarios={'Test':assumption},as_of=NOW)
        point=self.comparison(p)
        expected=10000*1.1+(1300/.85)*(1.1**.5)+1300/.85
        self.assertAlmostEqual(point['ending_portfolio_value'],expected,places=7)

    def test_all_comparisons_and_incremental_streams(self):
        p=self.package()
        self.assertEqual(len(p['scenarios']['Test']['comparisons']),5)
        incremental=p['scenarios']['Test']['incremental_impacts'][0]
        self.assertAlmostEqual(incremental['regular_impact'],7280)
        self.assertAlmostEqual(incremental['espp_impact'],2600/.85)
        self.assertEqual(incremental['reinvestment_impact'],0)

    def test_drip_independent_reference_no_double_counting(self):
        p=self.package(data=rows(1200),profile={**PROFILE,'regular_biweekly_contribution':0,'espp_biweekly_contribution':0})
        drip=self.comparison(p)
        expected=10000*(1+.12/26)**26
        self.assertAlmostEqual(drip['ending_portfolio_value'],expected,places=7)
        self.assertAlmostEqual(drip['total_dividends_generated'],expected-10000,places=7)
        self.assertAlmostEqual(drip['total_dividends_reinvested'],expected-10000,places=7)
        self.assertAlmostEqual(drip['annual_dividend_income'],expected*.12,places=7)
        self.assertAlmostEqual(drip['reconciliation_error'],0,places=7)

    def test_no_reinvestment_retains_cash_and_annual_income_stays_separate(self):
        point=self.comparison(self.package(data=rows(1200)), 'no_additional_contributions')
        self.assertAlmostEqual(point['ending_portfolio_value'],11200)
        self.assertAlmostEqual(point['total_dividends_retained_as_cash'],1200)
        self.assertAlmostEqual(point['annual_dividend_income'],1200)
        self.assertEqual(point['total_dividends_reinvested'],0)

    def test_withdrawn_dividends_leave_portfolio(self):
        p=projections(rows(1200),PROFILE,scenarios={'Test':ProjectionAssumptions(0,0,0,False,0,'withdraw')},as_of=NOW)
        point=self.comparison(p,'no_additional_contributions')
        self.assertAlmostEqual(point['ending_portfolio_value'],10000)
        self.assertAlmostEqual(point['total_dividends_withdrawn'],1200)
        self.assertEqual(point['total_dividends_retained_as_cash'],0)

    def test_capital_appreciation_not_total_return_plus_dividends(self):
        p=projections(rows(1200),PROFILE,scenarios={'Test':ProjectionAssumptions(.1,0,0)},as_of=NOW)
        point=self.comparison(p,'no_additional_contributions')
        self.assertAlmostEqual(point['ending_portfolio_value'],12200,places=7)
        self.assertAlmostEqual(point['estimated_investment_appreciation'],1000,places=7)
        self.assertAlmostEqual(point['annual_dividend_income'],1200)

    def test_dividend_growth_distinct_from_value_growth(self):
        p=projections(rows(1200),PROFILE,scenarios={'Test':ProjectionAssumptions(0,.1,0)},as_of=NOW)
        point=self.comparison(p,'no_additional_contributions')
        self.assertAlmostEqual(point['annual_dividend_income'],1320,places=7)
        self.assertEqual(point['estimated_investment_appreciation'],0)

    def test_inflation_consistent_for_income_and_value(self):
        p=projections(rows(1200),PROFILE,scenarios={'Test':ProjectionAssumptions(0,0,.025)},as_of=NOW)
        point=self.comparison(p,'no_additional_contributions',20)
        self.assertAlmostEqual(point['inflation_adjusted_portfolio_value'],34000/(1.025**20),places=6)
        self.assertAlmostEqual(point['inflation_adjusted_annual_income'],1200/(1.025**20),places=6)

    def test_negative_growth_and_zero_contributions(self):
        p=projections(rows(0),PROFILE,scenarios={'Test':ProjectionAssumptions(-.1,0,0)},as_of=NOW)
        self.assertAlmostEqual(self.comparison(p,'no_additional_contributions')['ending_portfolio_value'],9000)

    def test_horizons_configured_and_deduplicated(self):
        self.assertEqual(self.package()['horizons'],[1,3,5,7,10,15,20])
        self.assertEqual(self.package(profile={**PROFILE,'investment_horizon_years':20})['horizons'],[1,3,5,10,15,20])

    def test_contribution_growth_is_annual_not_double_compounded(self):
        p=projections(rows(0),PROFILE,scenarios={'Test':ProjectionAssumptions(0,0,0,True,.1)},as_of=NOW)
        point=self.comparison(p,year=3)
        self.assertAlmostEqual(point['total_regular_contributions'],7280*(1+1.1+1.1**2),places=6)

    def test_three_default_scenarios(self):
        self.assertEqual(set(projections(rows(),PROFILE,as_of=NOW)['scenarios']),{'Conservative','Moderate','Optimistic'})

    def test_already_achieved_milestone(self):
        milestone=self.package(data=rows(1200))['milestones']['Test'][0]
        self.assertEqual(milestone['outcome'],'Already achieved')
        self.assertEqual(milestone['estimated_years'],0)
        self.assertEqual(milestone['estimated_date'],'2026-12-01')
        self.assertEqual(milestone['portfolio_value'],10000)

    def test_future_milestone_independent_growth_reference(self):
        p=projections(rows(1000),{**PROFILE,'regular_biweekly_contribution':0,'espp_biweekly_contribution':0},scenarios={'Test':ProjectionAssumptions(0,.1,0,False)},as_of=NOW)
        milestone=p['milestones']['Test'][0]
        expected=math.ceil(math.log(1.2)/math.log(1.1)*26)/26
        self.assertAlmostEqual(milestone['estimated_years'],expected)
        self.assertIsNotNone(milestone['estimated_date'])

    def test_zero_income_and_unreachable_dates_are_not_invented(self):
        p=self.package()
        for row in p['milestones']['Test']:
            self.assertIsNone(row['estimated_date'])
            self.assertEqual(row['outcome'],'Not reached within modeled horizon')

    def test_missing_income_and_missing_configuration(self):
        data=rows();data[0]['annual_income']=None
        p=self.package(data=data,profile={})
        self.assertEqual(p['scenarios']['Test']['metadata']['status'],'Insufficient data')
        self.assertIsNone(p['milestones']['Test'][0]['estimated_date'])
        p=self.package(data=data)
        self.assertIsNone(self.comparison(p)['ending_portfolio_value'])
        self.assertIsNone(self.comparison(p)['annual_dividend_income'])

    def test_invalid_scenario_and_discount_do_not_divide_by_zero(self):
        p=projections(rows(),PROFILE,scenarios={'Test':{'capital_appreciation':float('nan'),'dividend_growth':0}},as_of=NOW)
        self.assertEqual(p['scenarios']['Test']['metadata']['status'],'Invalid input')
        self.assertEqual(self.package(profile={**PROFILE,'espp_discount_pct':100})['scenarios']['Test']['metadata']['status'],'Invalid input')

    def test_results_reconcile_at_every_horizon_and_inputs_unchanged(self):
        data=rows(); original=copy.deepcopy(data)
        p=projections(data,PROFILE,as_of=NOW)
        for scenario in p['scenarios'].values():
            for comparison in scenario['comparisons'].values():
                for row in comparison['horizons']:
                    self.assertAlmostEqual(row['reconciliation_error'],0,places=6)
                    self.assertAlmostEqual(row['total_dividends_generated'],row['total_dividends_reinvested']+row['total_dividends_retained_as_cash']+row['total_dividends_withdrawn'],places=7)
        self.assertEqual(data,original)


class ProjectionEdgeTests(unittest.TestCase):
    def test_declining_income_unreachable_and_missing_market_data(self):
        p=projections(rows(1000),{**PROFILE,'regular_biweekly_contribution':0,'espp_biweekly_contribution':0},scenarios={'Down':ProjectionAssumptions(-.1,-.1,0,False)},as_of=NOW)
        self.assertTrue(all(r['estimated_date'] is None for r in p['milestones']['Down']))
        data=rows();data[0]['market_value']=None
        p=projections(data,PROFILE,as_of=NOW)
        self.assertEqual(p['scenarios']['Moderate']['metadata']['status'],'Insufficient data')

    def test_cash_does_not_receive_equity_appreciation(self):
        data=rows(0)+[dict(ticker='CASH',market_value=1000,annual_income=0,asset_type='Cash')]
        p=projections(data,PROFILE,scenarios={'Test':ProjectionAssumptions(.1,0,0)},as_of=NOW)
        row=p['scenarios']['Test']['comparisons']['no_additional_contributions']['horizons'][0]
        self.assertAlmostEqual(row['ending_portfolio_value'],12000)

    def test_quarterly_and_annual_purchase_cadence(self):
        for frequency in ('3_months','12_months'):
            p=projections(rows(0),PROFILE,scenarios={'Test':ProjectionAssumptions(0,0,0)},purchase_frequency=frequency,as_of=NOW)
            row=p['scenarios']['Test']['horizons'][0]
            self.assertAlmostEqual(row['estimated_espp_discount_benefit'],2600/.85-2600)
            self.assertEqual(row['espp_pending_payroll_cash'],0)

    def test_discount_not_applied_when_espp_stream_disabled(self):
        p=projections(rows(0),{**PROFILE,'espp_discount_pct':100},scenarios={'Test':ProjectionAssumptions(0,0,0)},as_of=NOW)
        self.assertEqual(p['scenarios']['Test']['comparisons']['regular_only']['horizons'][0]['ending_portfolio_value'],17280)
