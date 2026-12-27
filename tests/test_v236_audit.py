"""v2.3.6 final calculation audit: per-holding reconciliation, yield and total-return warnings, recovery definitions, weighting audit,
distribution-sustainability sensitivity and concentration labels (synthetic, offline)."""
import json
import unittest

import scenario_engine as E
import security_evidence as V
import strategy_lab as L
import strategy_lab_audit as A
import strategy_lab_presentation as P
import strategy_lab_report as R
import strategy_stress as X
from lab_settings import defaults
from tests.test_v236_lab import payload, holdings, RESEARCH, evidence_for, PROFILE
from tests.test_v236_presentation import ROWS


def stored(evidence=None, **kw):
    p = payload(); p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
    settings = defaults(); settings['user_amounts'] = dict(AAA=50.0, RRR=50.0); settings['method'] = 'evidence_based'     # v2.3.7: dependent sections follow the selected method
    return p, ROWS, settings, json.loads(json.dumps(R.build_lab_package(p, comparison_rows=ROWS, settings=settings, evidence=evidence, **kw)))


EVIDENCE = evidence_for(AAA=(.06, .05, ()), RRR=(-.05, -.02, (2023,)))


class SmallPositionIsNotAnIncomeDriver(unittest.TestCase):
    """A tiny position with no regular contribution must stay tiny: nothing may be redirected to it."""

    def setUp(self):
        self.payload = payload()
        self.payload['holdings'].append(dict(ticker='TNY', shares=0.002, market_value=0.25, annual_income=0.002, current_price=125.0, asset_type='Stock', sector='Technology',
                                             cost_basis=0.2, regular_biweekly_contribution=0.0))
        self.inputs, _ = L.holding_inputs(self.payload['holdings'], PROFILE, RESEARCH)
        self.scenario = L.SCENARIOS['Moderate']
        self.assumptions = L.resolve_assumptions(self.inputs, self.scenario, 'uniform')
        self.assumptions['TNY'] = dict(self.assumptions['TNY'], price_growth=.25, dividend_growth=.07)         # an extreme but real-looking assumption
        self.amounts = dict(AAA=60.0, RRR=40.0)

    def run20(self, inputs):
        result, _ = L.project(inputs, self.assumptions, self.amounts, self.scenario, (20,))
        return result[20]

    def test_no_deposit_reaches_a_security_without_a_contribution_and_its_share_stays_negligible(self):
        snap = self.run20(self.inputs)
        detail = snap['holdings_detail']
        self.assertEqual(detail['TNY']['deposited'], 0.0)
        self.assertLess(detail['TNY']['value_share_pct'], 0.1)
        self.assertLess(detail['TNY']['income_share_pct'], 0.01)
        for ticker, d in detail.items():                       # every dollar deposited went to a ticker with a contribution
            self.assertEqual(d['deposited'] > 0, ticker in self.amounts)

    def test_excluding_it_changes_the_result_only_by_its_own_projected_value(self):
        with_it = self.run20(self.inputs)
        without = self.run20({t: i for t, i in self.inputs.items() if t != 'TNY'})
        own = with_it['holdings_detail']['TNY']
        self.assertAlmostEqual(with_it['ending_portfolio_value'] - without['ending_portfolio_value'], own['value'], places=6)
        self.assertAlmostEqual(with_it['annual_dividend_income'] - without['annual_dividend_income'], own['income'], places=9)

    def test_holding_detail_reconciles_to_the_portfolio_totals(self):
        snap = self.run20(self.inputs)
        d = snap['holdings_detail']
        self.assertAlmostEqual(sum(x['value'] for x in d.values()), snap['invested_value'], places=6)
        self.assertAlmostEqual(sum(x['income'] for x in d.values()), snap['annual_dividend_income'], places=9)
        self.assertAlmostEqual(sum(x['deposited'] for x in d.values()), snap['regular_contributions'], places=6)
        self.assertAlmostEqual(sum(x['reinvested'] for x in d.values()), snap['dividends_reinvested'], places=6)
        self.assertAlmostEqual(sum(x['value_share_pct'] for x in d.values()), 100.0, places=6)


class YieldPathAndTotalReturnWarnings(unittest.TestCase):
    def setUp(self):
        self.inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)

    def test_rising_yield_is_warned_visibly_and_nothing_is_capped(self):
        scenario = dict(L.SCENARIOS['Moderate'], capital_appreciation=-.03, dividend_growth=.0)
        rows = L.resolve_assumptions(self.inputs, scenario, 'uniform')
        row = rows['RRR']
        self.assertEqual(row['price_growth'], -.03); self.assertEqual(row['dividend_growth'], .0)          # the assumption itself is untouched
        warning = [w for w in row['warnings'] if w.startswith('Modelled yield rises')]
        self.assertTrue(warning)
        self.assertIn('arithmetically valid but economically questionable', warning[0])
        yield0 = row['projected_yield']['start']
        self.assertAlmostEqual(row['projected_yield']['years']['20'], yield0 * (1 / .97) ** 20, places=9)

    def test_falling_yield_has_no_yield_warning(self):
        rows = L.resolve_assumptions(self.inputs, L.SCENARIOS['Moderate'], 'uniform')                       # price 4% > distributions 3%
        self.assertFalse(any(w.startswith('Modelled yield rises') for r in rows.values() for w in r['warnings']))

    def test_total_return_above_the_observed_history_is_flagged(self):
        evidence = evidence_for(RRR=(-.05, .0, ()))
        rows = L.resolve_assumptions(self.inputs, L.SCENARIOS['Moderate'], 'uniform', evidence=evidence)
        info = rows['RRR']['modelled_total_return']
        self.assertGreater(info['gap'], .05)
        self.assertTrue(any(w.startswith('Modelled annual total return') for w in rows['RRR']['warnings']))
        self.assertNotIn('modelled_total_return', rows['AAA'])                                               # no stored history, nothing to compare

    def test_yield_history_is_an_observation_from_the_retrieved_prices(self):
        history = EVIDENCE['RRR']['yield_history']
        self.assertTrue(history['minimum'] <= history['median'] <= history['maximum'])
        self.assertGreater(history['samples'], 12)


class RecoveryDefinitions(unittest.TestCase):
    def trace(self, values, incomes=None, deposits=None):
        incomes = incomes or [1.0] * len(values)
        return dict(value_steps=values, income_path=incomes, deposit_steps=deposits or [0.0] * len(values), start_value=values[0], start_income=incomes[0])

    def test_a_brief_touch_of_the_baseline_is_not_a_recovery(self):
        base = [100.0] * 10
        stressed = [100, 100, 80, 90, 101, 101, 95, 90, 88, 85]
        r = X._recovery(base, [float(x) for x in stressed])
        self.assertEqual(r['status'], 'Not recovered within the modelled horizon')
        self.assertEqual(r['temporary_touch_years'], 5 / E.PERIODS)
        self.assertEqual(r['below_again_after_years'], 7 / E.PERIODS)
        self.assertIn('not a recovery', r['note'])

    def test_a_sustained_return_is_a_recovery(self):
        r = X._recovery([100.0] * 8, [100.0, 80.0, 90.0, 100.0, 101.0, 102.0, 103.0, 104.0])
        self.assertEqual(r['status'], 'Recovered')
        self.assertEqual(r['recovered_after_years'], 4 / E.PERIODS)

    def test_pre_shock_recovery_with_and_without_new_deposits(self):
        values = [100.0, 100.0, 70.0, 90.0, 115.0, 140.0, 165.0, 190.0]
        deposits = [0.0, 0.0, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0]                         # deposits help the nominal value back sooner
        detail = X.recovery_detail(self.trace([100.0] * 8), self.trace(values, deposits=deposits), 2)
        incl, excl = detail['pre_shock_value_including_deposits'], detail['pre_shock_value_excluding_deposits']
        self.assertEqual(incl['status'], 'Recovered'); self.assertEqual(excl['status'], 'Recovered')
        self.assertLess(incl['recovered_after_years'], excl['recovered_after_years'])

    def test_no_stress_ever_reports_recovery_while_ending_below_the_baseline(self):
        inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)
        scenario = L.SCENARIOS['Moderate']
        assumptions = L.resolve_assumptions(inputs, scenario, 'uniform')
        espp, employer, _ = L.employer_setup(payload(), inputs)
        stub = {'EMP': dict(value=0.0, income=0.0, kind='employer_stock')}
        emp = dict(employer, assumption=L.resolve_assumptions(stub, scenario, 'uniform', employer_yield=employer['yield'])['EMP'])
        defs = X.stress_definitions(inputs, employer=employer)
        block = X.run_stress(inputs, assumptions, dict(AAA=60.0, RRR=40.0), scenario, (5, 20), defs, espp=espp, employer=emp)
        checked = 0
        for row in block['stresses']:
            if row['status'] != 'Calculated':
                continue
            checked += 1
            if row['impact'][20]['value_change_pct'] < -1e-7:
                self.assertNotEqual(row['value_recovery']['status'], 'Recovered', row['key'])
            if row['impact'][20]['income_change_pct'] < -1e-7:
                self.assertNotEqual(row['income_recovery']['status'], 'Recovered', row['key'])
            self.assertEqual(set(row['recovery']), {'baseline_value', 'baseline_income', 'pre_shock_value_including_deposits', 'pre_shock_income', 'pre_shock_value',
                                                    'pre_shock_income_level', 'pre_shock_value_excluding_deposits'} if row['recovery'].get('pre_shock_value') is not None else set(row['recovery']))
        self.assertGreater(checked, 10)


class AuditViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload, cls.rows, cls.settings, cls.report = stored(EVIDENCE)
        cls.strategies, _, _ = L.strategy_inputs(cls.payload, cls.rows, cls.settings['user_amounts'])

    def test_weighting_audit_lists_each_security_and_reconciles_exactly(self):
        block = self.report['weighting_audit']
        tickers = {r['ticker'] for r in block['rows']}
        self.assertTrue({'AAA', 'RRR', 'CCC', 'FFF', 'GGG'} <= tickers)
        row = next(r for r in block['rows'] if r['ticker'] == 'RRR')
        for key in ('price_weight', 'distribution_weight', 'raw_price_growth', 'raw_distribution_growth', 'adjusted_distribution_growth', 'scenario_price_growth', 'final_price_growth',
                    'final_distribution_growth', 'fixed50_price_growth', 'years_of_prices', 'first_date'):
            self.assertIn(key, row)
        self.assertLessEqual(row['price_weight'], .5)
        self.assertEqual(row['adjusted_distribution_growth'], min(row['raw_distribution_growth'], 0.0) if row['raw_distribution_growth'] > 0 else row['raw_distribution_growth'])
        for key, rec in block['reconciliation'].items():
            self.assertAlmostEqual(rec['interaction_value'], 0.0, places=5)                 # securities are independent, so the per-security effects add up exactly
            self.assertAlmostEqual(rec['interaction_income'], 0.0, places=7)
        self.assertIn('APPLICATION-SPECIFIC MODELLING ASSUMPTION', block['disclosure'])

    def test_fixed_fifty_matches_the_weight_sensitivity_table(self):
        fifty = next(v for v in self.report['weight_sensitivity']['variants'] if v['key'] == 'weight_50')
        for key, rec in self.report['weighting_audit']['reconciliation'].items():
            self.assertAlmostEqual(rec['fixed50_value'], fifty['results']['Moderate'][key]['20']['ending_value'], places=4)
            default = next(v for v in self.report['weight_sensitivity']['variants'] if v['key'] == 'default_rule')
            self.assertAlmostEqual(rec['default_value'], default['results']['Moderate'][key]['20']['ending_value'], places=4)

    def test_distribution_sensitivity_variants(self):
        block = self.report['distribution_sensitivity']
        self.assertEqual([v['key'] for v in block['variants']][:4] + [v['key'] for v in block['variants']][-1:], list('ABCD') + ['E'])
        self.assertTrue(all(k.startswith('D-') for k in [v['key'] for v in block['variants']][4:-1]))
        by = {v['key']: v for v in block['variants']}
        for key in 'ABC':
            a, c, d = by['A']['results'][key]['20'], by['C']['results'][key]['20'], by['D']['results'][key]['20']
            self.assertLess(c['annual_income'], a['annual_income'])
            self.assertLess(d['annual_income'], c['annual_income'])
            self.assertLess(d['total_wealth'], c['total_wealth'])
            e = by['E']['results'][key]['20']
            self.assertGreater(e['retained_cash'], 0)
            self.assertAlmostEqual(e['total_wealth'], e['invested_value'] + e['retained_cash'], places=6)    # cash is included in total wealth
            self.assertEqual(by['A']['results'][key]['20']['retained_cash'], 0.0)
        lab_value = self.report['lab']['methods']['evidence_based']['scenarios']['Moderate']['strategies']['A']['20']['ending_portfolio_value']
        self.assertAlmostEqual(by['A']['results']['A']['20']['total_wealth'], lab_value, places=6)           # variant A IS the primary model
        self.assertIn('RRR', block['high_yield_holdings'])
        self.assertTrue(all(len(v['ranking']['20']['wealth']) == 3 for v in block['variants']))

    def test_single_security_cuts_are_isolated_from_the_joint_cut(self):
        p = payload()
        for h in p['holdings']:
            if h['ticker'] == 'CCC':
                h['annual_income'] = 60.0                                  # 12% yield: a second high-yield holding
        p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
        strategies, _, _ = L.strategy_inputs(p, ROWS, dict(AAA=50.0, RRR=50.0))
        block = A.distribution_sensitivity(p, strategies, EVIDENCE, research=RESEARCH)
        self.assertEqual(block['high_yield_holdings'], ['CCC', 'RRR'])
        by = {v['key']: v for v in block['variants']}
        self.assertTrue({'D', 'D-CCC', 'D-RRR'} <= set(by))
        for key in 'AB':
            joint = by['D']['results'][key][20]['annual_income']
            only_ccc, only_rrr = by['D-CCC']['results'][key][20]['annual_income'], by['D-RRR']['results'][key][20]['annual_income']
            base = by['A']['results'][key][20]['annual_income']
            self.assertTrue(joint < only_ccc <= base and joint < only_rrr <= base, key)       # one cut costs less than both together

    def test_matched_growth_variant_stops_the_yield_rising(self):
        block = self.report['distribution_sensitivity']
        rising = block['rising_yield_holdings']
        prepared = A.prepare(self.payload, 'evidence_based', 'Moderate', evidence=EVIDENCE, research=R.research_text_from_payload(self.payload))
        for t in rising:
            a = prepared['assumptions'][t]
            self.assertGreater(a['dividend_growth'], a['price_growth'])

    def test_holding_reconciliation_rows_and_markdown(self):
        block = self.report['holding_reconciliation']['evidence_based']
        self.assertEqual(block['years'], [1, 5, 10, 15, 20])
        rows = [r for r in block['rows'] if r['strategy'] == 'A' and r['years'] == 20]
        self.assertTrue({'AAA', 'RRR', 'EMP'} <= {r['ticker'] for r in rows})
        aaa = next(r for r in rows if r['ticker'] == 'AAA')
        self.assertAlmostEqual(aaa['start_price'], 100.0)
        self.assertGreater(aaa['end_shares'], aaa['start_shares'])
        self.assertAlmostEqual(sum(r['value_share_pct'] for r in rows), 100.0, places=6)
        text = P.holding_reconciliation_markdown(self.report, 'evidence_based', 'A', tickers={'RRR'})
        for needle in ('Distribution per share', 'Reinvested distributions (cumulative)', 'Share of portfolio income', 'Yield (start to year)'):
            self.assertIn(needle, text)

    def test_concentration_is_labelled_by_what_it_measures(self):
        text = P.comparison_markdown(self.report, 'uniform', 'Moderate', {20})
        for needle in ('Largest holding (share of market value)', 'Top-three holdings (share of market value)', 'Largest income source (share of annual income)',
                       'Top-three income sources (share of annual income)', 'Top three holdings (each as share of market value)', 'Top three income sources (each as share of annual income)'):
            self.assertIn(needle, text)
        snap = self.report['lab']['methods']['uniform']['scenarios']['Moderate']['strategies']['A']['20']
        self.assertNotEqual(snap['top3_value_pct'], snap['top3_income_pct'])

    def test_stress_markdown_separates_the_recovery_measures(self):
        text = P.stress_markdown(self.report, 'A', 10)
        for needle in ('Value vs unstressed baseline', 'Back to pre-shock value (incl. new deposits)', 'Back to pre-shock value (excl. deposits)', 'Back to pre-shock income',
                       'brief crossing is shown as "touched", not recovered'):
            self.assertIn(needle, text)

    def test_markdown_and_csv_carry_the_new_sections(self):
        text = P.lab_markdown(self.report)
        for needle in ('Historical weighting audit', 'Distribution-sustainability sensitivity', 'Holding-by-holding reconciliation', 'Reconciliation: default weighting versus fixed 50'):
            self.assertIn(needle, text)
        self.assertIn('is NOT the same as a reduction applied to one of them', P.distribution_sensitivity_markdown(self.report, 20))
        files = P.lab_csv_files(self.report)
        self.assertIn('ending_investment_value', files['distribution_sensitivity.csv'].splitlines()[0])
        self.assertIn('reinvested_distributions_cumulative', files['holding_reconciliation.csv'].splitlines()[0])
        self.assertIn('adjusted_distribution_growth', files['weighting_audit.csv'].splitlines()[0])


if __name__ == '__main__':
    unittest.main()
