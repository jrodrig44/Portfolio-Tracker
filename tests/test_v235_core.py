"""v2.3.5 core: employer/ESPP status, employer security evidence, projections, strategy comparison, income formatting, profile.

Synthetic values only. Offline: no provider, network or production database.
"""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import employer_espp
import employer_security
import portfolio_projection as PP
import portfolio_strategy as PS
import portfolio_strategy_presentation as PR
import evidence_terms
from investor_profile import InvestorProfileService, validate_profile, objective_for_ai, OBJECTIVE_MAX_CHARS

PROFILE = dict(primary_goal='Fictional objective', risk_tolerance='Moderate', investment_horizon_years=20,
               regular_biweekly_contribution=100.0, espp_biweekly_contribution=100.0, espp_discount_pct=15.0, employer_stock_ticker='EMP')
SCENARIO = dict(capital_appreciation=.04, dividend_growth=.02, inflation=.025)


def row(ticker, value, income, **extra):
    return dict(ticker=ticker, market_value=value, annual_income=income, asset_type=extra.pop('asset_type', 'Stock'), **extra)


# ----------------------------------------------------------------------------------------------------------------------
class EmployerEsppStatus(unittest.TestCase):
    def rows(self, shares):
        return [dict(ticker='EMP', shares=shares, market_value=shares * 100.0, annual_income=shares * 3.0, employer_stock=True, espp_enabled=True,
                     espp_biweekly_contribution=100, espp_discount_pct=15, espp_purchase_frequency_months=6),
                dict(ticker='AAA', shares=10, market_value=1000.0, annual_income=40.0)]

    def test_zero_shares_active_espp_stays_active_without_manufacturing_a_position(self):
        status = employer_espp.espp_status(self.rows(0), PROFILE)
        self.assertEqual((status['employer_ticker'], status['espp_status'], status['espp_participation_active']), ('EMP', 'Active', True))
        self.assertFalse(status['holds_employer_stock'])
        self.assertEqual((status['current_employer_shares'], status['current_employer_value'], status['current_employer_income']), (0.0, 0.0, 0.0))
        self.assertEqual(status['current_employer_concentration_pct'], 0.0)
        self.assertTrue(status['future_employer_exposure'])
        self.assertEqual((status['espp_contribution_biweekly'], status['espp_contribution_annual'], status['espp_discount_pct']), (100.0, 2600.0, 15.0))
        self.assertEqual((status['purchase_frequency_months'], status['purchase_frequency_label']), (6, 'Every 6 months'))
        self.assertIn('no EMP shares', status['summary'])

    def test_reopened_position_is_active_and_concentrated(self):
        status = employer_espp.espp_status(self.rows(5), PROFILE)
        self.assertTrue(status['espp_participation_active'] and status['holds_employer_stock'])
        self.assertAlmostEqual(status['current_employer_concentration_pct'], 500 / 1500 * 100)

    def test_five_concepts_are_independent(self):
        # identified, not participating, not held
        status = employer_espp.espp_status([dict(ticker='AAA', shares=1, market_value=10)], dict(employer_stock_ticker='EMP'))
        self.assertTrue(status['employer_identified'])
        self.assertFalse(status['espp_participation_active'])
        self.assertEqual(status['espp_status'], 'Not active')
        self.assertFalse(status['future_employer_exposure'])
        # nothing identified
        none = employer_espp.espp_status([dict(ticker='AAA', shares=1, market_value=10)], {})
        self.assertFalse(none['employer_identified'])

    def test_analysis_health_insights_and_flag_semantics(self):
        from portfolio_analysis import build_analysis
        from portfolio_health import build_portfolio_health
        from portfolio_insights import build_portfolio_insights
        from beneficial_exposure import beneficial_metrics_frame
        frame = pd.DataFrame([
            dict(ticker='EMP', shares=0.0, current_price=100.0, market_value=0.0, annual_income=0.0, asset_type='Stock', sector='Industrials', employer_stock=True,
                 espp_enabled=True, espp_biweekly_contribution=100.0, espp_discount_pct=15.0, regular_biweekly_contribution=0.0, special_contribution=0.0,
                 amount_invested=0.0, cost_basis=0.0, unrealized_gain=0.0, dividend_yield_pct=3.0, espp_purchase_frequency_months=6.0),
            dict(ticker='AAA', shares=10.0, current_price=100.0, market_value=1000.0, annual_income=40.0, asset_type='Stock', sector='Technology', employer_stock=False,
                 espp_enabled=False, espp_biweekly_contribution=0.0, espp_discount_pct=0.0, regular_biweekly_contribution=50.0, special_contribution=0.0,
                 amount_invested=900.0, cost_basis=900.0, unrealized_gain=100.0, dividend_yield_pct=4.0)])
        from nicegui_app.services.calculations import metrics_frame
        metrics = metrics_frame(frame.to_dict(orient='records'))
        insights = build_portfolio_insights(metrics)
        text = ' '.join(insights['observations'])
        self.assertIn('EMP is not currently held', text)
        self.assertIn('ESPP is active', text)
        self.assertNotIn('HD', text)
        health = build_portfolio_health(metrics)
        self.assertTrue(health['employer_espp']['espp_participation_active'])
        analysis = build_analysis(metrics)
        espp = analysis['concentration']['employer_espp']
        self.assertEqual(espp['espp_status'], 'Active')
        self.assertFalse(analysis['concentration']['espp_concentration_flag'])   # concentration semantics unchanged
        self.assertTrue(analysis['concentration']['espp_participation_active'])


# ----------------------------------------------------------------------------------------------------------------------
class EmployerSecurityEvidence(unittest.TestCase):
    def frame(self, **overrides):
        base = dict(ticker='EMP', shares=0.0, current_price=200.0, effective_annual_div_per_share=6.0, dividend_mode='automatic',
                    dividend_source='Yahoo Finance', dividend_method='Provider annual rate', dividend_status='available', dividend_retrieved_at='2026-12-01T00:00:00+00:00')
        base.update(overrides)
        return pd.DataFrame([base, dict(ticker='AAA', shares=10.0, current_price=10.0)])

    def test_closed_position_still_yields_verified_security_evidence(self):
        evidence = employer_security.employer_security_evidence(self.frame(), 'emp')
        self.assertEqual(evidence['status'], 'verified')
        self.assertAlmostEqual(evidence['dividend_yield'], .03)
        self.assertEqual((evidence['price'], evidence['annual_dividend_per_share'], evidence['source']), (200.0, 6.0, 'Yahoo Finance'))

    def test_missing_evidence_is_explicitly_unavailable_never_zero(self):
        for overrides, text in ((dict(dividend_status='missing'), 'No resolved annual dividend'), (dict(current_price=0.0), 'No current EMP quote'),
                                (dict(dividend_status='stale'), 'No resolved annual dividend')):
            evidence = employer_security.employer_security_evidence(self.frame(**overrides), 'EMP')
            self.assertEqual(evidence['status'], 'unavailable')
            self.assertIsNone(evidence['dividend_yield'])
            self.assertIn(text, evidence['reason'])
        self.assertIn('no saved security', employer_security.employer_security_evidence(self.frame(), 'ZZZ')['reason'])
        self.assertEqual(employer_security.employer_security_evidence(self.frame(), None)['status'], 'unavailable')

    def test_confirmed_zero_dividend_is_a_verified_zero_not_a_substitute(self):
        evidence = employer_security.employer_security_evidence(self.frame(effective_annual_div_per_share=0.0), 'EMP')
        self.assertEqual((evidence['status'], evidence['dividend_yield']), ('verified', 0.0))


# ----------------------------------------------------------------------------------------------------------------------
class ProjectionLedger(unittest.TestCase):
    ROWS = [row('AAA', 10000.0, 400.0)]
    SECURITY = dict(status='verified', dividend_yield=.03, source='Yahoo Finance', retrieved_at='2026-12-01T00:00:00+00:00')

    def package(self, profile=None, **kwargs):
        return PP.projections(self.ROWS, profile or PROFILE, scenarios={'S': dict(SCENARIO)}, purchase_frequency='6_months', as_of='2026-12-26T00:00:00Z', **kwargs)

    def block(self, package, name='combined_reinvested'):
        return package['scenarios']['S']['comparisons'][name]

    def test_root_cause_without_evidence_espp_yield_is_unavailable_but_independent_values_remain(self):
        package = self.package()
        combined = self.block(package)
        self.assertEqual(combined['metadata']['status'], 'Partially calculated')
        self.assertIn('employer_purchase_dividend_yield', combined['metadata']['missing_inputs'])
        point = combined['horizons'][0]
        self.assertIsNone(point['ending_portfolio_value'])
        self.assertIsNotNone(point['known_value_excluding_unavailable_dividends'])
        self.assertIsNotNone(point['annual_dividend_income_known_components'])
        self.assertEqual(point['employer_dividend_basis'], 'unavailable')
        regular = self.block(package, 'regular_only')
        self.assertEqual(regular['metadata']['status'], 'Calculated')   # independent of employer yield
        self.assertIsNotNone(regular['horizons'][0]['ending_portfolio_value'])

    def test_verified_security_evidence_works_with_zero_employer_shares(self):
        package = self.package(employer_security=self.SECURITY)
        combined = self.block(package)
        self.assertEqual(combined['metadata']['status'], 'Calculated')
        self.assertEqual(combined['metadata']['missing_inputs'], [])
        self.assertEqual(combined['metadata']['assumptions']['employer_dividend_basis'], 'verified_security_evidence')
        self.assertAlmostEqual(combined['metadata']['assumptions']['employer_dividend_yield_pct'], 3.0)
        for point in combined['horizons']:
            self.assertIsNotNone(point['ending_portfolio_value'])
            self.assertAlmostEqual(point['reconciliation_error'], 0, places=6)
        # preserved accounting: 26 x 100 employee dollars a year, 15% discount, two purchases a year
        one = combined['horizons'][0]
        self.assertAlmostEqual(one['total_espp_employee_contributions'], 2600.0)
        self.assertAlmostEqual(one['estimated_espp_discount_benefit'], 2600 / .85 - 2600, places=6)
        self.assertAlmostEqual(one['total_regular_contributions'], 2600.0)

    def test_scenario_assumption_is_explicitly_labelled(self):
        package = self.package(employer_yield_assumption=.02)
        combined = self.block(package)
        self.assertEqual(combined['metadata']['assumptions']['employer_dividend_basis'], 'scenario_assumption')
        self.assertTrue(any('labelled scenario assumption' in text for text in combined['metadata']['limitations']))
        self.assertEqual(combined['metadata']['status'], 'Calculated')

    def test_invalid_or_out_of_range_evidence_never_becomes_a_yield(self):
        self.assertEqual(PP.employer_yield_basis(None, dict(status='verified', dividend_yield=.9), None), (None, 'unavailable'))
        self.assertEqual(PP.employer_yield_basis(None, dict(status='unavailable', dividend_yield=.03), None), (None, 'unavailable'))
        self.assertEqual(PP.employer_yield_basis(None, None, None), (None, 'unavailable'))
        self.assertEqual(PP.employer_yield_basis(.01, self.SECURITY, .02), (.01, 'held_position'))
        self.assertEqual(PP.employer_yield_basis(None, dict(status='verified', dividend_yield=0.0), .02), (0.0, 'verified_security_evidence'))

    def test_held_employer_position_keeps_its_own_basis(self):
        rows = [row('AAA', 10000.0, 400.0), row('EMP', 2000.0, 80.0)]
        package = PP.projections(rows, PROFILE, scenarios={'S': dict(SCENARIO)}, purchase_frequency='6_months', as_of='2026-12-26T00:00:00Z', employer_security=self.SECURITY)
        meta = package['scenarios']['S']['comparisons']['combined_reinvested']['metadata']
        self.assertEqual(meta['assumptions']['employer_dividend_basis'], 'held_position')
        self.assertAlmostEqual(meta['assumptions']['employer_dividend_yield_pct'], 4.0)

    def test_independent_reference_for_the_employer_stream(self):
        # Independent reference: employer sleeve only (no other holdings, no regular stream, no reinvestment).
        rows = [row('AAA', 0.0, 0.0)]
        profile = {**PROFILE, 'regular_biweekly_contribution': 0}
        package = PP.projections(rows, profile, scenarios={'S': dict(capital_appreciation=0.0, dividend_growth=0.0, inflation=0.0)}, purchase_frequency='6_months',
                                 as_of='2026-12-26T00:00:00Z', employer_security=self.SECURITY)
        point = package['scenarios']['S']['comparisons']['regular_and_espp']['horizons'][0]   # no reinvestment, flat growth
        purchases = [100 * 13 / .85, 100 * 13 / .85]          # two purchases of 13 pay periods each at a 15% discount
        # Dividends: first purchase earns 13 periods, second earns 0 of year 1 (made at the last period)
        dividend_per_period = purchases[0] * .03 / 26
        expected_dividends = dividend_per_period * 13
        self.assertAlmostEqual(point['ending_portfolio_value'], sum(purchases) + expected_dividends, places=6)
        self.assertAlmostEqual(point['total_dividends_generated'], expected_dividends, places=6)
        self.assertAlmostEqual(point['estimated_espp_discount_benefit'], sum(purchases) - 2600, places=6)

    def test_all_horizons_scenarios_and_dividend_treatments_are_present(self):
        package = self.package(employer_security=self.SECURITY)
        self.assertEqual(package['horizons'][:6], [1, 3, 5, 10, 15, 20])
        block = package['scenarios']['S']
        for key in ('no_additional_contributions', 'regular_only', 'regular_and_espp', 'combined_reinvested', 'combined_without_reinvestment'):
            self.assertEqual([p['years'] for p in block['comparisons'][key]['horizons']][:6], [1, 3, 5, 10, 15, 20])
        for key in ('no_additional_contributions_reinvested', 'regular_only_reinvested', 'regular_and_espp_reinvested'):
            self.assertEqual(len(block['reinvestment_variants'][key]['horizons']), len(block['horizons']))
        required = ('starting_portfolio_value', 'total_regular_contributions', 'total_espp_employee_contributions', 'estimated_espp_discount_benefit',
                    'estimated_investment_appreciation', 'total_dividends_generated', 'total_dividends_reinvested', 'ending_portfolio_value',
                    'monthly_dividend_income', 'annual_dividend_income', 'inflation_adjusted_portfolio_value', 'inflation_adjusted_annual_income')
        for point in block['horizons']:
            for field in required:
                self.assertIsNotNone(point[field], field)

    def test_no_double_counting_across_every_variant_and_horizon(self):
        package = self.package(employer_security=self.SECURITY)
        block = package['scenarios']['S']
        for data in [*block['comparisons'].values(), *block['reinvestment_variants'].values()]:
            for point in data['horizons']:
                self.assertAlmostEqual(point['reconciliation_error'], 0, places=5)
        drip = block['reinvestment_variants']['regular_only_reinvested']['horizons'][-1]
        plain = block['comparisons']['regular_only']['horizons'][-1]
        self.assertGreater(drip['ending_portfolio_value'], plain['ending_portfolio_value'])
        self.assertEqual(plain['total_dividends_reinvested'], 0)
        self.assertAlmostEqual(plain['total_regular_contributions'], drip['total_regular_contributions'])

    def test_unavailable_market_inputs_and_zero_contributions(self):
        package = PP.projections([row('AAA', None, 400.0)], PROFILE, scenarios={'S': dict(SCENARIO)}, purchase_frequency='6_months', as_of='2026-12-26T00:00:00Z')
        self.assertEqual(package['scenarios']['S']['comparisons']['regular_only']['metadata']['status'], 'Insufficient data')
        zero = self.package(profile={**PROFILE, 'regular_biweekly_contribution': 0, 'espp_biweekly_contribution': 0})
        point = zero['scenarios']['S']['comparisons']['combined_reinvested']['horizons'][0]
        self.assertEqual((point['total_regular_contributions'], point['total_espp_employee_contributions'], point['estimated_espp_discount_benefit']), (0, 0, 0))
        self.assertEqual(zero['scenarios']['S']['comparisons']['combined_reinvested']['metadata']['status'], 'Calculated')

    def test_dec26_regression_reference_discount_benefit(self):
        # Reference: the Dec 26 report showed these ESPP discount benefits (2,600 a year at 15%).
        package = PP.projections([row('AAA', 10000.00, 700.00)], {**PROFILE}, scenarios={'S': dict(SCENARIO)}, purchase_frequency='6_months', as_of='2026-12-26T00:00:00Z')
        by_year = {p['years']: p for p in package['scenarios']['S']['horizons']}
        for years, expected in ((1, 458.82), (5, 2294.12), (20, 9176.47)):
            self.assertAlmostEqual(by_year[years]['estimated_espp_discount_benefit'], expected, places=2)


# ----------------------------------------------------------------------------------------------------------------------
class StrategyComparison(unittest.TestCase):
    HOLDINGS = [
        dict(ticker='AAA', shares=10, market_value=1000.0, annual_income=40.0, current_price=100.0, effective_annual_div_per_share=4.0, asset_type='Stock', sector='Technology', regular_biweekly_contribution=60),
        dict(ticker='BBB', shares=20, market_value=1000.0, annual_income=100.0, current_price=50.0, effective_annual_div_per_share=5.0, asset_type='REIT', sector='Real Estate', regular_biweekly_contribution=40),
        dict(ticker='CCC', shares=5, market_value=500.0, annual_income=10.0, current_price=100.0, effective_annual_div_per_share=2.0, asset_type='ETF', sector='Unclassified', regular_biweekly_contribution=0),
        dict(ticker='DDD', shares=1, market_value=100.0, annual_income=0.0, current_price=100.0, effective_annual_div_per_share=0.0, asset_type='Stock', sector='Technology', regular_biweekly_contribution=0),
        dict(ticker='EMP', shares=3, market_value=300.0, annual_income=9.0, current_price=100.0, effective_annual_div_per_share=3.0, asset_type='Stock', sector='Industrials', regular_biweekly_contribution=0),
    ]
    PROPOSAL = dict(status='VALIDATED', entries=[
        dict(ticker='AAA', amount=30.0, reason='Trim to diversify income sources.', expected_benefit='Less income concentration', risks='Lower immediate income'),
        dict(ticker='CCC', amount=70.0, reason='Add broad exposure.', expected_benefit='Diversification', risks='Lower yield'),
        dict(ticker='BBB', amount=0.0, reason='Pause additions while REIT exposure is high.', expected_benefit='Lower REIT weight', risks='Gives up 10% yield')])

    def comparison(self, proposal=None, profile=None):
        return PS.contribution_comparison(self.HOLDINGS, profile or PROFILE, proposal or self.PROPOSAL)

    def test_current_contributions_include_zero_holdings_and_exclude_employer(self):
        rows = {r['ticker']: r for r in PS.current_contributions(self.HOLDINGS, PROFILE)}
        self.assertEqual(set(rows), {'AAA', 'BBB', 'CCC', 'DDD', 'EMP'})
        self.assertEqual((rows['AAA']['current_biweekly'], rows['CCC']['current_biweekly'], rows['DDD']['current_biweekly']), (60.0, 0.0, 0.0))
        self.assertFalse(rows['EMP']['eligible'])
        self.assertIn('ESPP', rows['EMP']['excluded_reason'])

    def test_comparison_table_is_complete_and_reconciles(self):
        result = self.comparison()
        self.assertEqual(result['status'], 'Verified')
        by = {r['ticker']: r for r in result['rows']}
        self.assertEqual(set(by), {'AAA', 'BBB', 'CCC', 'DDD', 'EMP'})
        self.assertEqual((by['AAA']['designation'], by['BBB']['designation'], by['CCC']['designation'], by['DDD']['designation']), ('DECREASE', 'PAUSE', 'INCREASE', 'MAINTAIN'))
        self.assertEqual((by['AAA']['current_biweekly'], by['AAA']['recommended_biweekly'], by['AAA']['dollar_change']), (60.0, 30.0, -30.0))
        self.assertAlmostEqual(by['AAA']['current_allocation_pct'], 60.0)
        self.assertAlmostEqual(by['AAA']['recommended_allocation_pct'], 30.0)
        self.assertAlmostEqual(by['AAA']['percentage_point_change'], -30.0)
        self.assertEqual((by['AAA']['current_annual'], by['AAA']['recommended_annual']), (60 * 26, 30 * 26))
        self.assertEqual(by['BBB']['recommended_annual'], 0.0)
        self.assertIn('Pause', by['BBB']['rationale'])
        self.assertIn('no current contribution', by['DDD']['rationale'].lower())
        self.assertFalse(by['EMP']['in_regular_stream'])
        rec = result['reconciliation']
        self.assertTrue(rec['current_reconciles'] and rec['recommended_reconciles'])
        self.assertEqual((rec['saved_regular_budget'], rec['current_total'], rec['recommended_total']), (100.0, 100.0, 100.0))
        self.assertEqual(rec['espp_stream_biweekly'], 100.0)
        # the table's own columns sum back to the budget
        self.assertAlmostEqual(sum(r['recommended_biweekly'] for r in result['rows']), 100.0)
        self.assertAlmostEqual(sum(r['dollar_change'] for r in result['rows']), 0.0)

    def test_non_reconciling_unvalidated_or_missing_budget_is_withheld(self):
        bad = dict(self.PROPOSAL, entries=[dict(e) for e in self.PROPOSAL['entries']])
        bad['entries'][0]['amount'] = 25.0
        rejected = self.comparison(bad)
        self.assertEqual(rejected['status'], 'Rejected')
        self.assertIn('do not reconcile', rejected['reason'])
        self.assertEqual(self.comparison(dict(status='REJECTED', entries=[]))['status'], 'Unavailable')
        self.assertEqual(self.comparison(profile={**PROFILE, 'regular_biweekly_contribution': None})['status'], 'Unavailable')

    def test_fractional_cent_amounts(self):
        profile = {**PROFILE, 'regular_biweekly_contribution': 280.01}
        holdings = [dict(h, regular_biweekly_contribution=0) for h in self.HOLDINGS]
        holdings[0]['regular_biweekly_contribution'] = 280.01
        proposal = dict(status='PARTIAL', entries=[dict(ticker='AAA', amount=93.34, reason='r'), dict(ticker='BBB', amount=93.34, reason='r'), dict(ticker='CCC', amount=93.33, reason='r')])
        result = PS.contribution_comparison(holdings, profile, proposal)
        self.assertEqual(result['status'], 'Verified')
        self.assertEqual(result['reconciliation']['recommended_total'], 280.01)
        self.assertEqual(result['reconciliation']['current_total'], 280.01)

    def test_zero_budget_zero_contribution_portfolio(self):
        holdings = [dict(h, regular_biweekly_contribution=0) for h in self.HOLDINGS]
        result = PS.contribution_comparison(holdings, {**PROFILE, 'regular_biweekly_contribution': 0}, dict(status='VALIDATED', entries=[]))
        self.assertEqual(result['status'], 'Verified')
        self.assertTrue(all(r['designation'] == 'MAINTAIN' for r in result['rows']))
        self.assertEqual(result['reconciliation']['recommended_total'], 0.0)


class ContributionIncome(unittest.TestCase):
    def test_the_four_quantities_are_distinct_and_correct(self):
        # The Dec 26 report: $280 allocated across two securities; single-contribution annualized income $7.90.
        income = PS.contribution_income(280.0, 7.90)
        self.assertEqual(income['income_per_single_contribution'], 7.90)
        self.assertEqual(income['annual_contribution_total'], 280 * 26)
        self.assertAlmostEqual(income['annualized_income_added_after_one_year'], 7.90 * 26)
        self.assertAlmostEqual(income['estimated_dividends_received_during_year'], 7.90 * 12.5)
        self.assertAlmostEqual(income['monthly_income_equivalent_after_one_year'], 7.90 * 26 / 12)
        self.assertLess(income['estimated_dividends_received_during_year'], income['annualized_income_added_after_one_year'])
        # independent derivation of the received fraction: sum over pay periods of the part of the year each purchase earns
        self.assertAlmostEqual(sum((26 - k) / 26 for k in range(1, 27)), 12.5)

    def test_unavailable_inputs_stay_unavailable(self):
        self.assertIsNone(PS.contribution_income(None, 1.0))
        self.assertIsNone(PS.contribution_income(100.0, None))
        rows, total = PS.income_breakdown_rows([dict(ticker='A', amount=168.0, incremental_annual_income=5.10), dict(ticker='B', amount=112.0, incremental_annual_income=2.80)])
        self.assertAlmostEqual(total['income_per_single_contribution'], 7.90)
        self.assertAlmostEqual(total['annualized_income_added_after_one_year'], 7.90 * 26)
        self.assertEqual(total['single_contribution_amount'], 280.0)


class StrategyProjection(unittest.TestCase):
    HOLDINGS = StrategyComparison.HOLDINGS

    def amounts(self, current, recommended):
        return current, recommended

    def run_compare(self, current, recommended, **kwargs):
        return PS.compare_strategies(self.HOLDINGS, PROFILE, current, recommended, {'S': dict(SCENARIO, reinvest_dividends=True), 'T': dict(capital_appreciation=.06, dividend_growth=.05, inflation=.03, reinvest_dividends=False)}, **kwargs)

    def test_identical_strategies_have_zero_differences(self):
        same = {'AAA': 60.0, 'BBB': 40.0}
        result = self.run_compare(same, same)
        self.assertEqual(result['status'], 'Calculated')
        for block in result['scenarios'].values():
            for entry in block['horizons'].values():
                for field, value in entry['difference'].items():
                    if isinstance(value, dict):
                        self.assertTrue(all(abs(v) < 1e-9 for v in value.values()), field)
                    elif value is not None:
                        self.assertAlmostEqual(value, 0, places=9, msg=field)

    def test_cross_validated_against_the_long_term_ledger_when_yields_are_equal(self):
        # With identical yields the per-holding model and the aggregate-sleeve ledger describe the same economics.
        holdings = [dict(ticker=t, shares=s, market_value=v, annual_income=v * .05, current_price=p, effective_annual_div_per_share=p * .05, asset_type='Stock', sector='X')
                    for t, s, v, p in (('A', 10, 1000.0, 100.0), ('B', 40, 2000.0, 50.0), ('C', 5, 500.0, 100.0))]
        profile = dict(regular_biweekly_contribution=80.0, espp_biweekly_contribution=0)
        scenario = dict(capital_appreciation=.05, dividend_growth=.03, inflation=.02, reinvest_dividends=True)
        local = PS.compare_strategies(holdings, profile, {'A': 50.0, 'B': 30.0}, {'B': 10.0, 'C': 70.0}, {'S': scenario})
        ledger = PP.projections([row(h['ticker'], h['market_value'], h['annual_income']) for h in holdings], profile, scenarios={'S': dict(scenario)},
                                purchase_frequency='6_months', as_of='2026-12-26T00:00:00Z')
        reference = {p['years']: p for p in ledger['scenarios']['S']['reinvestment_variants']['regular_only_reinvested']['horizons']}
        for years, entry in local['scenarios']['S']['horizons'].items():
            for side in ('current', 'recommended'):   # equal yields, same total budget: both equal the aggregate ledger
                self.assertAlmostEqual(entry[side]['ending_portfolio_value'], reference[years]['ending_portfolio_value'], places=6)
                self.assertAlmostEqual(entry[side]['annual_dividend_income'], reference[years]['annual_dividend_income'], places=6)
                self.assertAlmostEqual(entry[side]['reconciliation_error'], 0, places=6)

    def test_higher_yield_is_not_assumed_better_and_tradeoffs_are_stated(self):
        # BBB yields 10%, CCC 2%. Moving contributions from BBB to CCC lowers income.
        result = self.run_compare({'AAA': 0.0, 'BBB': 100.0}, {'AAA': 0.0, 'CCC': 100.0})
        entry = result['scenarios']['S']['horizons'][20]
        self.assertLess(entry['difference']['annual_dividend_income'], 0)
        self.assertTrue(any('LOWER annual dividend income' in n or 'lower' in n.lower() for n in entry['interpretation']))
        self.assertTrue(any('does not by itself produce a better' in n for n in result['notes']))
        self.assertTrue(any('applied uniformly' in n for n in result['notes']))

    def test_differences_cover_every_requested_dimension(self):
        result = self.run_compare({'AAA': 60.0, 'BBB': 40.0}, {'AAA': 30.0, 'CCC': 70.0}, espp=dict(ticker='EMP', biweekly=100.0, discount_pct=15.0, months=6, **{'yield': .03}, basis='verified_security_evidence'))
        entry = result['scenarios']['S']['horizons'][10]
        d = entry['difference']
        for field in ('ending_portfolio_value', 'annual_dividend_income', 'dividend_growth_pct', 'portfolio_yield_pct', 'top_sector_pct', 'top_holding_pct',
                      'holding_concentration_hhi', 'employer_exposure_pct', 'top_income_holding_pct', 'top3_income_pct'):
            self.assertIsNotNone(d[field], field)
        self.assertIn('ETF', d['asset_allocation_difference_pct'])
        self.assertTrue(d['sector_exposure_difference_pct'])
        self.assertGreater(entry['current']['employer_exposure_pct'], 0)
        self.assertTrue(result['espp_included'])
        # identical separate ESPP stream in both strategies
        self.assertEqual(entry['current']['espp_employee_contributions'], entry['recommended']['espp_employee_contributions'])
        self.assertEqual(entry['current']['regular_contributions'], entry['recommended']['regular_contributions'])

    def test_withheld_when_inputs_unsupported(self):
        holdings = [dict(h) for h in self.HOLDINGS]
        holdings[2]['current_price'] = None
        result = PS.compare_strategies(holdings, PROFILE, {'AAA': 100.0}, {'CCC': 100.0}, {'S': dict(SCENARIO)})
        self.assertEqual(result['status'], 'Insufficient data')
        self.assertIn('CCC:current_price', result['missing_inputs'])
        self.assertEqual(result['scenarios'], {})
        self.assertIn('Unsupported comparison withheld', ' '.join(result['notes']))

    def test_espp_omitted_from_both_when_employer_yield_unavailable(self):
        result = self.run_compare({'AAA': 100.0}, {'BBB': 100.0}, espp=dict(ticker='EMP', biweekly=100.0, discount_pct=15.0, months=6, **{'yield': None}, basis='unavailable'))
        self.assertFalse(result['espp_included'])
        self.assertEqual(result['scenarios']['S']['horizons'][1]['current']['espp_employee_contributions'], 0.0)
        self.assertIn('omitted from BOTH', ' '.join(result['notes']))

    def test_sector_exposure_counts_each_dollar_once(self):
        values = {'AAA': 100.0, 'FUND': 100.0, 'OTHER': 50.0}
        info = {'AAA': dict(asset_type='Stock', sector='Technology'), 'FUND': dict(asset_type='ETF', sector='Unclassified'), 'OTHER': dict(asset_type='ETF', sector='Unclassified')}
        totals = PS.sector_weights(values, info, {'FUND': {'Technology': .5, 'Utilities': .3}})
        self.assertAlmostEqual(sum(totals.values()), 250.0)
        self.assertAlmostEqual(totals['Technology'], 150.0)
        self.assertAlmostEqual(totals['Unresolved fund exposure'], 20.0 + 50.0)


class PresentationTables(unittest.TestCase):
    def test_comparison_and_income_markdown_show_every_required_column(self):
        package = dict(comparison=PS.contribution_comparison(StrategyComparison.HOLDINGS, PROFILE, StrategyComparison.PROPOSAL),
                       income=dict(zip(('rows', 'total'), PS.income_breakdown_rows(StrategyComparison.PROPOSAL['entries'])[:2])))
        # income rows need amount/incremental income: supply them as the validated entries do
        entries = [dict(ticker='AAA', amount=168.0, incremental_annual_income=5.10), dict(ticker='BBB', amount=112.0, incremental_annual_income=2.80)]
        rows, total = PS.income_breakdown_rows(entries)
        package['income'] = dict(rows=rows, total=total)
        text = PR.comparison_markdown(package) + PR.income_markdown(package)
        for header in PR.COMPARISON_HEADERS + PR.INCOME_HEADERS:
            self.assertIn(header, text)
        self.assertIn('Pause', text)
        self.assertIn('DDD', text)   # zero-contribution holdings are listed
        self.assertIn('Annualized income added after one year', text)
        self.assertIn('$205.40', text)    # 7.90 x 26
        self.assertIn('$98.75', text)     # 7.90 x 12.5
        self.assertNotIn('incremental annual income', text.lower())

    def test_evidence_vocabulary_is_one_set_of_names(self):
        coverage = dict(direct=dict(status='Complete', percentage=100.0), fund=dict(status='Partial', percentage=40.0), overlap=dict(status='Unavailable'))
        line = evidence_terms.status_line(coverage, calculation_status='Verified', research_status='Available for 2 of 3 holdings')
        for name in (evidence_terms.CALCULATION, evidence_terms.SECTOR, evidence_terms.FUND, evidence_terms.OVERLAP, evidence_terms.RESEARCH):
            self.assertIn(name, line)
        self.assertIn('Partial (40.00%)', line)
        self.assertEqual(line, evidence_terms.status_line(copy.deepcopy(coverage), calculation_status='Verified', research_status='Available for 2 of 3 holdings'))
        self.assertIn('Unavailable (no cached research', evidence_terms.research_availability(dict(holdings=[dict(ticker='A')])))


class InvestorProfileObjective(unittest.TestCase):
    def test_limit_multiline_and_ai_flattening(self):
        text = 'Income now.\r\nGrowth later.\n' + 'x' * 900
        profile = validate_profile({'primary_goal': text})
        self.assertNotIn('\r', profile['primary_goal'])
        self.assertIn('\n', profile['primary_goal'])
        self.assertEqual(len(validate_profile({'primary_goal': 'y' * 1000})['primary_goal']), 1000)
        for bad in ('y' * 1001, 'bad\x00', 'bad\x07bell'):
            with self.assertRaises(ValueError):
                validate_profile({'primary_goal': bad})
        flat = objective_for_ai('a\n\n b\t c')
        self.assertEqual(flat, 'a b c')
        self.assertLessEqual(len(objective_for_ai('z ' * 2000)), OBJECTIVE_MAX_CHARS)
        with self.assertRaises(ValueError):
            validate_profile({'employer_stock_ticker': 'EM\nP'})

    def test_existing_saved_profile_is_preserved_and_round_trips(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / 'portfolio.db'
            service = InvestorProfileService(db)
            saved = service.save(dict(PROFILE, primary_goal='Line one\nLine two ' + 'w' * 950))
            self.assertEqual(InvestorProfileService(db).load(), saved)
            self.assertTrue(len(saved['primary_goal']) <= 1000)
            legacy = service.save(dict(PROFILE, primary_goal='Short legacy objective'))
            self.assertEqual(legacy['primary_goal'], 'Short legacy objective')


if __name__ == '__main__':
    unittest.main()
