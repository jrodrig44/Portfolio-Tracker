"""v2.3.6 Strategy Lab: methods, evidence, strategies, stress tests, ESPP policies, gap explanation and sustainability (synthetic, offline)."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import dividend_sustainability as DS
import portfolio_strategy as OLD
import scenario_engine as E
import security_evidence as V
import strategy_lab as L
import strategy_stress as X


def holdings():
    return [
        dict(ticker='AAA', shares=10, market_value=1000.0, annual_income=40.0, current_price=100.0, asset_type='Stock', sector='Technology', cost_basis=900.0, regular_biweekly_contribution=60.0),
        dict(ticker='RRR', shares=20, market_value=1000.0, annual_income=100.0, current_price=50.0, asset_type='REIT', sector='Real Estate', cost_basis=1100.0, regular_biweekly_contribution=40.0),
        dict(ticker='CCC', shares=5, market_value=500.0, annual_income=40.0, current_price=100.0, asset_type='ETF', sector='Unclassified', cost_basis=450.0, regular_biweekly_contribution=0.0, company_name='Synthetic Covered Call Income ETF'),
        dict(ticker='FFF', shares=8, market_value=400.0, annual_income=20.0, current_price=50.0, asset_type='Bond Fund', sector='Unclassified', cost_basis=400.0, regular_biweekly_contribution=0.0, company_name='Synthetic Floating Rate Treasury ETF'),
        dict(ticker='GGG', shares=4, market_value=400.0, annual_income=12.0, current_price=100.0, asset_type='Bond Fund', sector='Unclassified', cost_basis=400.0, regular_biweekly_contribution=0.0),
        dict(ticker='EMP', shares=0, asset_type='Stock', sector='Industrials', employer_stock=True, espp_enabled=True, regular_biweekly_contribution=0.0),
    ]


PROFILE = dict(employer_stock_ticker='EMP', regular_biweekly_contribution=100.0, espp_biweekly_contribution=50.0, espp_discount_pct=15.0, investment_horizon_years=20)
ESPP_STATUS = dict(espp_participation_active=True, espp_contribution_biweekly=50.0, espp_discount_pct=15.0, purchase_frequency_months=6, employer_ticker='EMP')
EMPLOYER = dict(status='verified', dividend_yield=.03, annual_dividend_per_share=3.0, price=100.0)


def payload():
    return dict(holdings=holdings(), investor_profile=dict(PROFILE), employer_espp=dict(ESPP_STATUS), employer_security=dict(EMPLOYER))


RESEARCH = {'CCC': 'The fund writes covered calls on a large-cap index to generate option premium income.', 'FFF': 'Invests in floating-rate Treasury notes.'}


def series(years, price0, price_growth, dividends_by_year, start=2014):
    closes, adjusted, divs = [], [], []
    for i in range(years * 12 + 1):
        day = datetime(start, 1, 15) + timedelta(days=int(i * 30.4375))
        price = price0 * (1 + price_growth) ** (i / 12.0)
        closes.append((day.date().isoformat(), price))
        adjusted.append((day.date().isoformat(), price * 1.5))
    for year, amount in dividends_by_year.items():
        divs.append(('%d-06-15' % year, amount / 2)); divs.append(('%d-12-15' % year, amount / 2))
    return closes, divs, adjusted


class Classification(unittest.TestCase):
    def test_kinds(self):
        inputs, missing = L.holding_inputs(payload()['holdings'], PROFILE, RESEARCH)
        self.assertEqual(missing, [])
        kinds = {t: i['kind'] for t, i in inputs.items()}
        self.assertEqual(kinds, dict(AAA='stock', RRR='reit', CCC='covered_call_fund', FFF='floating_rate_bond_fund', GGG='bond_fund'))
        self.assertNotIn('EMP', inputs)                       # a zero-share employer is not a holding
        self.assertTrue(all(i['kind_basis'] for i in inputs.values()))

    def test_classification_is_a_label_not_a_growth_rate(self):
        self.assertEqual(sorted(V.classify_security(dict(ticker='X', asset_type='ETF'), '')), ['basis', 'kind'])


class History(unittest.TestCase):
    def test_summary_values(self):
        closes, divs, adjusted = series(10, 100.0, .05, {y: 2.0 * 1.04 ** (y - 2014) for y in range(2014, 2025)})
        s = V.summarize_history(closes, divs, adjusted)
        self.assertAlmostEqual(s['price_cagr'], .05, places=2)
        self.assertAlmostEqual(s['dividend_cagr'], .04, places=2)
        self.assertEqual(s['distribution_reductions'], 0)
        self.assertGreater(s['total_return_cagr'], 0)                    # context only
        self.assertGreaterEqual(s['complete_dividend_years'], 9)

    def test_reductions_volatility_and_short_history(self):
        closes, divs, _ = series(10, 100.0, 0.0, {2014: 2.0, 2015: 2.2, 2016: 1.0, 2017: 1.1, 2018: 1.2, 2019: 1.3, 2020: 1.4, 2021: 1.5, 2022: 1.6, 2023: 1.7, 2024: 1.8})
        s = V.summarize_history(closes, divs)
        self.assertEqual(s['distribution_reductions'], 1)
        self.assertEqual(s['last_reduction_year'], 2016)
        self.assertGreater(s['distribution_cv'], 0)
        short = V.summarize_history(*series(1, 100.0, .05, {2014: 2.0})[:2])
        self.assertIsNone(short['price_cagr'])
        self.assertIn('Less than', short['price_cagr_reason'])
        self.assertIsNone(short['dividend_cagr'])
        self.assertTrue(short['dividend_cagr_reason'])
        self.assertIsNone(V.summarize_history([], [])['price_cagr'])

    def test_adjusted_close_is_never_used_as_price_growth(self):
        closes, divs, _ = series(10, 100.0, .0, {y: 4.0 for y in range(2014, 2025)})
        adjusted = [(day, price * 1.04 ** (i / 12.0)) for i, (day, price) in enumerate(closes)]        # a total-return series that includes the distributions
        s = V.summarize_history(closes, divs, adjusted)
        self.assertAlmostEqual(s['price_cagr'], 0.0, places=3)
        self.assertAlmostEqual(s['total_return_cagr'], .04, places=2)         # reported for context only; price growth stays the unadjusted 0 %

    def test_credibility_weight_is_capped(self):
        self.assertEqual(V.credibility_weight(None), 0.0)
        self.assertAlmostEqual(V.credibility_weight(4), .2)
        self.assertEqual(V.credibility_weight(40), V.MAX_HISTORY_WEIGHT)


class Store(unittest.TestCase):
    def test_atomic_store_survives_restart_and_failed_refresh_keeps_old_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'evidence.json'
            good = lambda t: series(10, 100.0, .05, {y: 2.0 for y in range(2014, 2025)})
            outcome = V.refresh_evidence(['AAA'], good, path=path)
            self.assertEqual(outcome, {'AAA': 'refreshed'})
            reloaded = V.load_store(path)                                                # "restart": a fresh read from disk
            self.assertIn('AAA', reloaded['records'])
            self.assertEqual(reloaded['records']['AAA']['source'], 'Yahoo Finance price and distribution history')
            def boom(ticker): raise RuntimeError('offline')
            # v2.3.6 verification: an immediate second refresh is throttled (no provider call); a forced one reaches the failing provider
            self.assertTrue(V.refresh_evidence(['AAA'], boom, path=path)['AAA'].startswith('skipped'))
            outcome = V.refresh_evidence(['AAA', 'BBB'], boom, path=path, force=True)
            self.assertTrue(outcome['AAA'].startswith('failed'))
            kept = V.load_store(path)['records']
            self.assertIn('last_refresh_failure', kept['AAA'])
            self.assertIsNotNone(kept['AAA']['price_cagr'])                              # not replaced by an empty record
            self.assertNotIn('BBB', kept)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ['evidence.json'])    # no temp file left behind

    def test_corrupt_or_missing_store_is_empty_not_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(V.load_store(Path(folder) / 'none.json')['records'], {})
            bad = Path(folder) / 'bad.json'; bad.write_text('{not json')
            self.assertEqual(V.load_store(bad)['records'], {})

    def test_freshness(self):
        now = datetime(2026, 12, 26, tzinfo=timezone.utc)
        self.assertEqual(V.freshness(dict(retrieved_at=(now - timedelta(days=3)).isoformat()), now), 'current')
        self.assertEqual(V.freshness(dict(retrieved_at=(now - timedelta(days=400)).isoformat()), now), 'stale')
        self.assertEqual(V.freshness({}, now), 'unknown')


def evidence_for(**records):
    out = {}
    for ticker, (price_g, div_g, cut_years) in records.items():
        base = {y: 2.0 * (1 + div_g) ** (y - 2014) for y in range(2014, 2025)}
        for y in cut_years:
            base[y] = base[y] * .5
        closes, divs, adjusted = series(10, 100.0, price_g, base)
        out[ticker] = V.evidence_record(ticker, V.summarize_history(closes, divs, adjusted), retrieved_at=datetime.now(timezone.utc).isoformat())
    return out


class Assumptions(unittest.TestCase):
    def setUp(self):
        self.inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)
        self.scenario = L.SCENARIOS['Moderate']

    def test_uniform_is_exactly_the_scenario(self):
        a = L.resolve_assumptions(self.inputs, self.scenario, 'uniform')
        self.assertTrue(all(r['price_growth'] == .04 and r['dividend_growth'] == .03 for r in a.values()))
        self.assertTrue(all(r['basis']['price_growth']['method'] == 'scenario value' for r in a.values()))

    def test_evidence_based_without_history_is_labelled_not_invented(self):
        a = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence={})
        for row in a.values():
            self.assertEqual(row['price_growth'], .04)
            self.assertIn('no verified history', row['basis']['price_growth']['method'])

    def test_evidence_moves_assumptions_only_part_of_the_way(self):
        evidence = evidence_for(AAA=(.12, .10, ()))
        a = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=evidence)['AAA']
        weight = V.credibility_weight(evidence['AAA']['years_of_prices'])
        self.assertLessEqual(weight, .5)
        self.assertAlmostEqual(a['price_growth'], .04 + weight * (evidence['AAA']['price_cagr'] - .04), places=9)
        self.assertLess(a['price_growth'], evidence['AAA']['price_cagr'])                # history is not adopted as the expectation
        self.assertGreater(a['price_growth'], .04)
        self.assertEqual(a['basis']['price_growth']['method'], 'evidence-weighted')
        self.assertEqual(a['basis']['price_growth']['freshness'], 'current')
        self.assertEqual(L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=evidence)['RRR']['price_growth'], .04)

    def test_a_recent_reduction_sets_history_implied_growth_to_zero_and_an_old_one_does_not(self):
        # v2.3.6 verification: the cut rule acts on the HISTORY-IMPLIED growth before weighting (so 0% weighting is exactly the uniform value);
        # default policy applies it only to a reduction within the last three complete years; cap_zero_any and none are labelled sensitivities.
        recent_ev = evidence_for(RRR=(.0, .08, (2023,)))
        recent = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=recent_ev)['RRR']
        weight = V.credibility_weight(recent_ev['RRR']['complete_dividend_years'])
        self.assertAlmostEqual(recent['dividend_growth'], .03 * (1 - weight), places=9)           # observed +8% replaced by 0% before weighting
        self.assertIn('set to 0%', recent['basis']['dividend_growth']['note'])
        self.assertIn('application assumption', recent['basis']['dividend_growth']['note'])
        old_evidence = evidence_for(RRR=(.0, .08, (2018,)))
        old = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=old_evidence)['RRR']
        self.assertGreater(old['dividend_growth'], .03)                                         # observed growth above the scenario value is used as recorded
        self.assertIn('not within the last 3 complete years', old['basis']['dividend_growth']['note'])
        any_cut = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=old_evidence, policy=dict(cut_policy='cap_zero_any'))['RRR']
        self.assertLess(any_cut['dividend_growth'], old['dividend_growth'])
        none = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=recent_ev, policy=dict(cut_policy='none'))['RRR']
        self.assertGreater(none['dividend_growth'], recent['dividend_growth'])
        zero_weight = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=recent_ev, policy=dict(history_weight=0.0))['RRR']
        self.assertEqual((zero_weight['price_growth'], zero_weight['dividend_growth']), (.04, .03))   # 0% historical weighting == uniform
        full = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=recent_ev, policy=dict(history_weight=1.0))['RRR']
        self.assertAlmostEqual(full['price_growth'], recent_ev['RRR']['price_cagr'], places=9)

    def test_negative_growth_is_supported(self):
        evidence = evidence_for(RRR=(-.08, -.05, ()))
        a = L.resolve_assumptions(self.inputs, self.scenario, 'evidence_based', evidence=evidence)['RRR']
        self.assertLess(a['price_growth'], .04); self.assertLess(a['dividend_growth'], .03)
        user = L.resolve_assumptions(self.inputs, self.scenario, 'user', user={'RRR': dict(price_growth=-.05, dividend_growth=-.10)})['RRR']
        self.assertEqual((user['price_growth'], user['dividend_growth']), (-.05, -.10))

    def test_user_method_labels_unspecified_fields_and_converts_total_return(self):
        a = L.resolve_assumptions(self.inputs, self.scenario, 'user', user={'AAA': dict(total_return=.09), 'RRR': dict(dividend_growth=0.0)})
        yield_ = 40 / 1000
        self.assertAlmostEqual(a['AAA']['price_growth'], .09 - yield_)
        self.assertEqual(a['AAA']['basis']['price_growth']['method'], 'user-defined total return converted to price growth')
        self.assertIn('not specified by the user', a['RRR']['basis']['price_growth']['method'])
        self.assertIn('not specified by the user', a['CCC']['basis']['dividend_growth']['method'])

    def test_user_cannot_give_both_price_growth_and_total_return(self):
        with self.assertRaises(E.ScenarioError):
            L.resolve_assumptions(self.inputs, self.scenario, 'user', user={'AAA': dict(price_growth=.05, total_return=.08)})

    def test_out_of_range_assumptions_are_rejected_not_clamped(self):
        with self.assertRaises(E.ScenarioError):
            L.resolve_assumptions(self.inputs, self.scenario, 'user', user={'AAA': dict(price_growth=-1.5)})
        with self.assertRaises(E.ScenarioError):
            L.resolve_assumptions(self.inputs, self.scenario, 'magic')


class Strategies(unittest.TestCase):
    def test_current_strategy_reads_saved_values_and_excludes_employer(self):
        strategies, check, budget = L.strategy_inputs(payload())
        self.assertEqual(strategies['A']['amounts'], dict(AAA=60.0, RRR=40.0))
        self.assertEqual(budget, 100.0)
        self.assertIsNone(check)

    def test_alternative_is_validated_against_the_budget_and_never_saved(self):
        before = copy.deepcopy(payload())
        p = payload()
        good = L.validate_alternative(dict(AAA=30, RRR=30, CCC=20.5), 100.0, {'AAA', 'RRR', 'CCC'})
        self.assertTrue(good['ok']); self.assertEqual(good['unallocated'], 19.5)
        over = L.validate_alternative(dict(AAA=80, RRR=30), 100.0, {'AAA', 'RRR'})
        self.assertFalse(over['ok']); self.assertIn('exceeds', over['errors'][0]); self.assertEqual(over['amounts'], {})
        for amounts, fragment in ((dict(AAA=-5), 'negative'), (dict(ZZZ=10), 'eligible'), (dict(EMP=10), 'eligible'), (dict(AAA='abc'), 'not a number')):
            r = L.validate_alternative(amounts, 100.0, {'AAA', 'RRR'})
            self.assertFalse(r['ok'], amounts); self.assertTrue(any(fragment in e for e in r['errors']), (amounts, r['errors']))
        self.assertFalse(L.validate_alternative(dict(AAA=1), None, {'AAA'})['ok'])
        strategies, check, _ = L.strategy_inputs(p, user_amounts=dict(AAA=50, RRR=50))
        self.assertTrue(check['ok']); self.assertEqual(strategies['C']['amounts'], dict(AAA=50.0, RRR=50.0))
        self.assertEqual(p['holdings'], before['holdings'])                           # saved holdings untouched
        self.assertEqual(p['investor_profile'], before['investor_profile'])
        strategies, check, _ = L.strategy_inputs(p, user_amounts=dict(AAA=500))
        self.assertNotIn('C', strategies)                                              # an invalid alternative is never projected

    def test_cent_rounding_is_exact(self):
        r = L.validate_alternative(dict(AAA=33.333, RRR=66.667), 100.0, {'AAA', 'RRR'})
        self.assertTrue(r['ok']); self.assertEqual(r['total'], 100.0)


class Lab(unittest.TestCase):
    def package(self, **kw):
        p = payload()
        strategies, _, _ = L.strategy_inputs(p, comparison_rows=[
            dict(ticker='AAA', in_regular_stream=True, recommended_biweekly=20.0), dict(ticker='RRR', in_regular_stream=True, recommended_biweekly=20.0),
            dict(ticker='CCC', in_regular_stream=True, recommended_biweekly=60.0)], user_amounts=dict(AAA=50, RRR=50))
        return L.run_lab(p, strategies=strategies, horizons=(1, 5, 20), research_text=RESEARCH, **kw), strategies

    def test_uniform_method_reproduces_v235_exactly(self):
        package, strategies = self.package(methods=('uniform',))
        inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)
        espp, employer, _ = L.employer_setup(payload(), inputs)
        old = OLD.compare_strategies(holdings(), PROFILE, strategies['A']['amounts'], strategies['B']['amounts'], {'Moderate': dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025)},
                                     horizons=(1, 5, 20), espp=dict(ticker='EMP', biweekly=50.0, discount_pct=15.0, months=6, basis='verified_security_evidence', **{'yield': .03}))
        new = package['methods']['uniform']['scenarios']['Moderate']['strategies']
        for h in (1, 5, 20):
            self.assertAlmostEqual(new['A'][h]['ending_portfolio_value'], old['scenarios']['Moderate']['horizons'][h]['current']['ending_portfolio_value'], places=6)
            self.assertAlmostEqual(new['B'][h]['annual_dividend_income'], old['scenarios']['Moderate']['horizons'][h]['recommended']['annual_dividend_income'], places=6)

    def test_every_strategy_uses_identical_conditions_and_reconciles(self):
        package, _ = self.package(methods=('uniform',))
        self.assertEqual(sorted(package['strategies']), ['A', 'B', 'C'])
        for name, scenario in package['methods']['uniform']['scenarios'].items():
            for key, runs in scenario['strategies'].items():
                for h, r in runs.items():
                    self.assertLess(abs(r['reconciliation_error']), 1e-6)
                    self.assertLess(abs(r['sector_reconciliation_error']), 1e-6)
                    self.assertEqual(r['years'], h)
            starts = {runs[1]['starting_portfolio_value'] for runs in scenario['strategies'].values()}
            self.assertEqual(len(starts), 1)

    def test_evidence_method_without_history_equals_uniform_and_says_so(self):
        package, _ = self.package(methods=('uniform', 'evidence_based'), evidence={})
        evidence = package['methods']['evidence_based']
        self.assertIn('No verified price or distribution history', evidence['note'])
        self.assertEqual(evidence['evidence_coverage']['securities_with_security_specific_assumptions'], 0)
        for name in package['methods']['uniform']['scenarios']:
            self.assertEqual(evidence['scenarios'][name]['strategies']['A'][20]['ending_portfolio_value'], package['methods']['uniform']['scenarios'][name]['strategies']['A'][20]['ending_portfolio_value'])

    def test_evidence_method_with_history_differs_and_reports_partial_coverage(self):
        package, _ = self.package(methods=('uniform', 'evidence_based'), evidence=evidence_for(RRR=(-.08, -.04, (2018,))))
        evidence = package['methods']['evidence_based']
        self.assertEqual(evidence['evidence_coverage']['tickers'], ['RRR'])
        self.assertIn('1 of 5', evidence['note'])
        uniform = package['methods']['uniform']['scenarios']['Moderate']['strategies']['A'][20]['ending_portfolio_value']
        self.assertLess(evidence['scenarios']['Moderate']['strategies']['A'][20]['ending_portfolio_value'], uniform)

    def test_user_method_requires_configuration(self):
        package, _ = self.package(methods=('user',))
        self.assertEqual(package['methods']['user']['status'], 'Not configured')
        package, _ = self.package(methods=('user',), user_assumptions={'RRR': dict(price_growth=-.02, dividend_growth=-.03)})
        self.assertEqual(package['methods']['user']['status'], 'Calculated')

    def test_missing_inputs_are_never_substituted(self):
        p = payload()
        p['holdings'][0]['market_value'] = None; p['holdings'][0]['current_price'] = None; p['holdings'][0]['shares'] = 10
        package = L.run_lab(p, strategies={'A': dict(label='A', amounts={}, source='x')}, methods=('uniform',), research_text=RESEARCH)
        self.assertEqual(package['status'], 'Insufficient data')
        self.assertIn('AAA:market_value', package['missing_inputs'])
        self.assertEqual(package['methods'], {})

    def test_employer_without_yield_omits_espp_and_says_why(self):
        p = payload(); p['employer_security'] = dict(status='unavailable', reason='no dividend evidence')
        package = L.run_lab(p, strategies=L.strategy_inputs(p)[0], methods=('uniform',), horizons=(1,), research_text=RESEARCH)
        self.assertFalse(package['espp']['included'])
        self.assertIn('unavailable', package['espp']['reason'])
        self.assertEqual(package['methods']['uniform']['scenarios']['Moderate']['strategies']['A'][1]['espp_employee_contributions'], 0.0)

    def test_package_is_json_serialisable_and_labelled_hypothetical(self):
        package, _ = self.package(methods=('uniform', 'evidence_based'))
        text = json.dumps(package)
        self.assertIn('Hypothetical scenarios, not forecasts', text)
        self.assertIn('assumed equal to the current provider-reported weights', text)


class Stress(unittest.TestCase):
    def setUp(self):
        self.inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)
        self.scenario = L.SCENARIOS['Moderate']
        self.assumptions = L.resolve_assumptions(self.inputs, self.scenario, 'uniform')
        self.espp, self.employer, _ = L.employer_setup(payload(), self.inputs)
        stub = {'EMP': dict(value=0.0, income=0.0, kind='employer_stock')}
        self.emp = dict(self.employer, assumption=L.resolve_assumptions(stub, self.scenario, 'uniform', employer_yield=self.employer['yield'])['EMP'])
        self.amounts = dict(AAA=60.0, RRR=40.0)

    def definitions(self, **kw):
        return X.stress_definitions(self.inputs, employer=self.employer, **kw)

    def test_catalogue_covers_every_requested_scenario_and_assigns_no_probability(self):
        defs = self.definitions()
        keys = {d['key'] for d in defs}
        for needed in ('cut_AAA_25', 'cut_AAA_50', 'cut_AAA_100', 'top3_cut', 'reit_cut', 'covered_call_cut', 'rates_down', 'rates_up', 'equity_decline', 'equity_decline_permanent',
                       'employer_decline', 'contribution_pause', 'zero_growth', 'combined'):
            self.assertIn(needed, keys)
        for d in defs:
            self.assertIn('No probability', d['disclosure'])
            self.assertNotIn('probability_pct', d)
        self.assertEqual(len([d for d in defs if d['group'] == 'Individual distribution cut']), 3 * 5)

    def test_rate_stress_support_is_stated_per_security(self):
        d = {x['key']: x for x in self.definitions()}
        self.assertIn('FFF', d['rates_down']['support'])
        self.assertIn('GGG (duration and rate sensitivity unavailable)', d['rates_down']['support'])
        self.assertTrue(d['rates_down']['support'].startswith('partial'))
        supported = {x['key']: x for x in self.definitions(user={'GGG': dict(duration_years=6.0)})}
        self.assertNotIn('unsupported', supported['rates_down']['support'].replace('partial', ''))
        event = next(e for e in supported['rates_down']['events'] if e['tickers'] == ['GGG'])
        self.assertEqual(event['type'], 'price_shock'); self.assertAlmostEqual(event['pct'], -.06)            # falling rates raise a bond price
        up = next(e for e in {x['key']: x for x in self.definitions(user={'GGG': dict(duration_years=6.0)})}['rates_up']['events'] if e['tickers'] == ['GGG'])
        self.assertAlmostEqual(up['pct'], .06)

    def test_floating_rate_income_follows_the_rate_change(self):
        d = {x['key']: x for x in self.definitions()}
        down = next(e for e in d['rates_down']['events'] if e['tickers'] == ['FFF'])
        self.assertAlmostEqual(down['pct'], .01 / (20 / 400))                    # a 1 point fall against a 5 % yield removes 20 % of income
        up = next(e for e in d['rates_up']['events'] if e['tickers'] == ['FFF'])
        self.assertAlmostEqual(up['pct'], -.2)

    def test_not_applicable_when_nothing_matches(self):
        inputs = {k: v for k, v in self.inputs.items() if v['kind'] not in ('reit', 'covered_call_fund')}
        d = {x['key']: x for x in X.stress_definitions(inputs)}
        self.assertTrue(d['reit_cut']['support'].startswith('not applicable'))
        self.assertEqual(d['reit_cut']['events'], [])
        self.assertTrue(d['employer_decline']['support'].startswith('not applicable'))

    def test_dividend_cut_impact_and_recovery_semantics(self):
        defs = [d for d in self.definitions() if d['key'] in ('cut_RRR_50', 'contribution_pause', 'equity_decline', 'zero_growth')]
        out = X.run_stress(self.inputs, self.assumptions, self.amounts, self.scenario, (1, 5, 20), defs, espp=self.espp, employer=self.emp)
        rows = {r['key']: r for r in out['stresses']}
        cut = rows['cut_RRR_50']
        self.assertLess(cut['impact'][5]['income_change'], 0)
        self.assertEqual(cut['income_recovery']['status'], 'Not recovered within the modelled horizon')      # a permanent cut never catches up
        self.assertIn('No probability', cut['disclosure'])
        pause = rows['contribution_pause']
        self.assertLess(pause['impact'][20]['value_change'], 0)
        decline = rows['equity_decline']
        self.assertLess(decline['impact'][1]['value_change_pct'], -5)                                            # an immediate loss ...
        self.assertEqual(decline['value_recovery']['status'], 'Recovered')                                       # ... that the assumed recovery reverses
        self.assertIn('lower prices', decline['explanation'])
        self.assertLess(rows['zero_growth']['impact'][5]['income_change'], 0)

    def test_recovery_function(self):
        base = [100, 101, 102, 103, 104]
        self.assertEqual(X._recovery(base, base)['status'], 'No impact')
        r = X._recovery(base, [100, 90, 95, 104, 105])
        self.assertEqual(r['status'], 'Recovered'); self.assertAlmostEqual(r['recovered_after_years'], 4 / 26)
        self.assertTrue(X._recovery(base, [100, 90, 91, 92, 93])['status'].startswith('Not recovered'))

    def test_stress_does_not_change_the_baseline(self):
        defs = [d for d in self.definitions() if d['key'] == 'top3_cut']
        out = X.run_stress(self.inputs, self.assumptions, self.amounts, self.scenario, (5,), defs, espp=self.espp, employer=self.emp)
        base, _ = L.project(self.inputs, self.assumptions, self.amounts, self.scenario, (5,), espp=self.espp, employer=self.emp)
        self.assertAlmostEqual(out['baseline'][5]['ending_portfolio_value'], base[5]['ending_portfolio_value'], places=9)
        self.assertLess(out['stresses'][0]['impact'][5]['value_change'], 0)

    def test_configurable_timing(self):
        a = X.run_stress(self.inputs, self.assumptions, self.amounts, self.scenario, (5,), [d for d in self.definitions(config={'cut_RRR': {}}) if d['key'] == 'cut_RRR_50'], espp=self.espp, employer=self.emp)
        defs = [d for d in X.stress_definitions(self.inputs, config={'dividend_cuts': dict(start_year=3.0, duration_years=1.0, recovery_years=1.0)}) if d['key'] == 'cut_RRR_50']
        b = X.run_stress(self.inputs, self.assumptions, self.amounts, self.scenario, (5,), defs, espp=self.espp, employer=self.emp)
        self.assertNotEqual(a['stresses'][0]['impact'][5]['income_change'], b['stresses'][0]['impact'][5]['income_change'])
        self.assertGreater(b['stresses'][0]['impact'][5]['income_change'], a['stresses'][0]['impact'][5]['income_change'])     # temporary is less harmful than permanent
        # the distribution recovers per unit, but the cut-year distributions were never reinvested, so income stays slightly below the baseline
        self.assertEqual(b['stresses'][0]['income_recovery']['status'], 'Not recovered within the modelled horizon')
        self.assertLess(b['stresses'][0]['impact'][5]['income_change'], 0)


class EsppAndGap(unittest.TestCase):
    def setUp(self):
        self.inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)
        self.scenario = L.SCENARIOS['Moderate']
        self.espp, self.employer, _ = L.employer_setup(payload(), self.inputs)

    def test_espp_comparison_keeps_streams_separate(self):
        lenses = X.espp_comparison_lenses(self.inputs, self.scenario, dict(AAA=60.0, RRR=40.0), (5, 20), espp=self.espp, employer=self.employer)
        for lens in ('uniform', 'equal_total_return'):
            rows = {r['key']: r for r in lenses[lens]['rows']}
            self.assertEqual(set(rows), {'retain_all', 'sell_all_cash', 'sell_all_reinvest', 'retain_pct_cash', 'retain_pct_reinvest', 'stop_espp', 'stop_redirect', 'stop_cash'})
            self.assertIn('NOT verified or assumed', lenses[lens]['not_modelled'])
            keep, sell, part, stop = (rows[k]['horizons'][20] for k in ('retain_all', 'sell_all_cash', 'retain_pct_cash', 'stop_espp'))
            self.assertAlmostEqual(keep['espp_employee_contributions'], sell['espp_employee_contributions'])
            self.assertAlmostEqual(keep['estimated_espp_discount_benefit'], sell['estimated_espp_discount_benefit'])
            self.assertEqual(stop['espp_employee_contributions'], 0.0); self.assertEqual(stop['estimated_espp_discount_benefit'], 0.0)
            self.assertGreater(sell['espp_sale_cash_retained'], 0); self.assertEqual(keep['espp_sale_proceeds_gross'], 0)
            self.assertLess(part['employer_exposure_pct'], keep['employer_exposure_pct']); self.assertGreater(part['employer_exposure_pct'], sell['employer_exposure_pct'])
            for r in rows.values():
                for h in r['horizons'].values():
                    self.assertLess(abs(h['reconciliation_error']), 1e-6)
        self.assertIn('equal-total-return lens', lenses['lens_note'])

    def test_espp_wealth_separates_funding_from_performance(self):
        """v2.3.6 verification: reduced funding (stop ESPP) is distinguishable from stopping with the same dollars redirected or held as cash."""
        for lens in ('uniform', 'equal_total_return'):
            rows = {r['key']: r for r in X.espp_comparison_lenses(self.inputs, self.scenario, dict(AAA=60.0, RRR=40.0), (5, 20), espp=self.espp, employer=self.employer)[lens]['rows']}
            w = {k: r['wealth'][20] for k, r in rows.items()}
            payroll = self.espp['biweekly'] * 26 * 20
            self.assertAlmostEqual(w['retain_all']['employee_deposits'] - w['stop_espp']['employee_deposits'], payroll, places=4)    # stop_espp funds less
            self.assertAlmostEqual(w['stop_redirect']['employee_deposits'], w['retain_all']['employee_deposits'], places=4)           # same employee dollars
            self.assertAlmostEqual(w['stop_cash']['employee_deposits'], w['retain_all']['employee_deposits'], places=4)
            self.assertAlmostEqual(w['stop_cash']['cash_held'], payroll, places=4)                                                  # cash earns nothing here
            self.assertEqual(w['stop_cash']['discount_benefit'], 0.0); self.assertEqual(w['stop_redirect']['discount_benefit'], 0.0)
            self.assertGreater(w['retain_all']['discount_benefit'], 0.0)
            for k, row in rows.items():                                                                                              # wealth = start + deposits + gains
                self.assertAlmostEqual(w[k]['total_wealth'], w[k]['starting_value'] + w[k]['employee_deposits'] + w[k]['net_gain_after_deposits'], places=4)
            self.assertLess(w['stop_espp']['total_wealth'], w['stop_redirect']['total_wealth'])
            self.assertLess(w['stop_cash']['total_wealth'], w['stop_redirect']['total_wealth'])      # redirect compounds the same dollars; cash earns nothing

    def test_no_historical_sale_proceeds_become_cash(self):
        out, _ = L.project(self.inputs, L.resolve_assumptions(self.inputs, self.scenario, 'uniform'), dict(AAA=60.0), self.scenario, (1,), espp=None)
        self.assertEqual(out[1]['dividend_cash_balance'], 0.0)
        self.assertEqual(out[1]['espp_sale_cash_retained'], 0.0)
        self.assertAlmostEqual(out[1]['starting_portfolio_value'], 3300.0)                # holdings only; nothing else is added

    def test_gap_attribution_is_exact_and_diagnostics_behave(self):
        a, b = dict(AAA=60.0, RRR=40.0), dict(AAA=10.0, CCC=60.0, FFF=30.0)
        g = X.explain_gap(self.inputs, self.scenario, a, b, 20, espp=self.espp, employer=self.employer)
        as_is = g['rows'][0]['value_gap']
        self.assertAlmostEqual(sum(r['value_gap_contribution'] for r in g['ticker_attribution']), as_is, places=4)
        self.assertAlmostEqual(g['waterfall'][-1]['cumulative_value_gap'], as_is, places=6)
        rows = {r['name']: r for r in g['rows']}
        equal = next(r for r in g['rows'] if r['name'].startswith('Every security starts at the same yield'))
        self.assertAlmostEqual(equal['value_gap'], 0.0, places=6)                              # identical dollars + identical yields + identical growth
        parity = rows['Equal total return diagnostic']
        self.assertLess(abs(parity['value_gap']), abs(as_is))
        self.assertIn('not a forecast', parity['description'].lower())
        # v2.3.6 verification: with EFFECTIVE equalisation the value gap is exactly zero (only income composition differs); the arithmetic
        # variant leaves a small residual because reinvesting distributions 26 times a year compounds ~yield^2/2 more for high yields
        self.assertAlmostEqual(parity['value_gap'], 0.0, places=4)
        self.assertNotAlmostEqual(parity['income_gap'], 0.0, places=0)
        average = X.average_yield(self.inputs)
        arithmetic = X.parity_assumptions(self.inputs, self.scenario, average, self.employer['yield'], mode='arithmetic')
        effective = X.parity_assumptions(self.inputs, self.scenario, average, self.employer['yield'], mode='effective')
        for ticker, item in self.inputs.items():
            y = item['income'] / item['value']
            period = lambda g: (1 + g) ** (1 / 26) * (1 + y / 26)
            self.assertAlmostEqual(period(effective[ticker]['price_growth']), (1 + self.scenario['capital_appreciation'] + average) ** (1 / 26), places=12)
        self.assertGreater(max(abs(arithmetic[t]['price_growth'] - effective[t]['price_growth']) for t in self.inputs), 0.0)
        without = rows['Without the ESPP stream']
        self.assertAlmostEqual(without['value_gap'], as_is, places=6)                         # the identical employer stream cannot create a gap


class Sustainability(unittest.TestCase):
    def setUp(self):
        self.inputs, _ = L.holding_inputs(holdings(), PROFILE, RESEARCH)

    def rows(self, **kw):
        return {r['ticker']: r for r in DS.review(self.inputs, **kw)['rows']}

    def names(self, row, status=None):
        return [i['name'] for i in row['indicators'] if status is None or i['status'] == status]

    def test_unavailable_is_not_unfavorable(self):
        r = self.rows()
        for row in r.values():
            self.assertEqual(row['summary'], 'Insufficient evidence' if not any(i['status'] in ('caution', 'unfavorable', 'favorable') for i in row['indicators']) else row['summary'])
            self.assertFalse(any(i['status'] == 'unfavorable' for i in row['indicators']))
        self.assertGreater(r['AAA']['unavailable_count'], 0)

    def test_methods_differ_by_security_type(self):
        r = self.rows()
        self.assertIn('Earnings payout ratio', self.names(r['AAA']))
        self.assertIn('Earnings payout ratio', self.names(r['RRR'], 'not_applicable'))
        self.assertIn('AFFO payout', self.names(r['RRR']))
        self.assertNotIn('AFFO payout', self.names(r['AAA']))
        self.assertIn('Company payout ratios', self.names(r['CCC'], 'not_applicable'))
        self.assertIn('Interest-rate sensitivity (duration)', self.names(r['GGG']))
        self.assertIn('floating', r['FFF']['method'].lower())
        self.assertIn('NOT used for REITs', r['RRR']['method'])

    def test_adverse_and_supportive_evidence(self):
        evidence = evidence_for(AAA=(.05, .06, ()), RRR=(.0, .02, (2018,)))
        r = self.rows(evidence=evidence, coverage=dict(RRR=dict(affo_payout=1.1, source='test'), AAA=dict(payout_ratio=.5, fcf_payout=.6, source='test')))
        self.assertEqual(r['RRR']['summary'], 'Adverse evidence found')
        self.assertIn('Distribution reductions', self.names(r['RRR'], 'unfavorable'))
        self.assertIn('AFFO payout', self.names(r['RRR'], 'unfavorable'))
        self.assertTrue(r['AAA']['summary'].startswith('Evidence supportive'))

    def test_variability_is_expected_for_covered_call_and_floating(self):
        evidence = evidence_for(CCC=(-.02, .0, (2018, 2021)), FFF=(.0, .0, (2016,)))
        r = self.rows(evidence=evidence)
        vol = next(i for i in r['CCC']['indicators'] if i['name'] == 'Distribution volatility')
        self.assertEqual(vol['status'], 'informational')
        self.assertIn('expected', vol['detail'])

    def test_nav_erosion_is_a_caution_not_a_verdict(self):
        evidence = evidence_for(CCC=(-.06, .0, ()))
        r = self.rows(evidence=evidence)
        nav = next(i for i in r['CCC']['indicators'] if i['name'] == 'Price trend against distributions')
        self.assertEqual(nav['status'], 'caution')
        self.assertIn('Verified composition is needed', nav['detail'])

    def test_income_dependency_flags_concentration_without_judging_the_issuer(self):
        r = DS.review(self.inputs)
        dep = next(i for i in next(x for x in r['rows'] if x['ticker'] == 'RRR')['indicators'] if i['name'] == 'Income dependency')
        self.assertEqual(dep['status'], 'caution')
        self.assertIn('not a judgement of the issuer', dep['detail'])
        self.assertTrue(r['portfolio']['flagged'])


if __name__ == '__main__':
    unittest.main()
