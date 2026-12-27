"""v2.3.7 release-candidate safeguards: evidence-policy persistence, cache fingerprint coverage, sector-weight validation (synthetic, offline)."""
import json
import math
import tempfile
import unittest
from pathlib import Path

import lab_selection as SEL
import lab_settings
import scenario_engine as E
import sector_taxonomy as T
import strategy_lab as L
import strategy_lab_presentation as P
import strategy_lab_report as R
from tests.test_v236_lab import payload, RESEARCH, evidence_for
from tests.test_v236_presentation import ROWS

EVIDENCE = evidence_for(AAA=(.06, .05, ()), RRR=(-.05, -.02, (2023,)))


def spec(value, asset_type='Stock', sector='Unclassified'):
    return dict(value=value, income=value * .02, asset_type=asset_type, sector=sector, cost=value, employer=False, price_growth=.04, dividend_growth=.03)


def row(weights, years=(1,)):
    specs = {'FUND': spec(5000, 'ETF'), 'STK': spec(5000, 'Stock', 'Industrials')}
    out, _ = E.simulate(specs, {}, dict(inflation=.02, reinvest_dividends=True, dividend_cash_policy='retain'), years, fund_weights={'FUND': weights} if weights is not None else {})
    return out[years[0]]


class EvidencePolicyPersistence(unittest.TestCase):
    def test_validated_round_trip_and_backward_compatibility(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'strategy_lab_settings.json'
            old = dict(version=1, user_amounts=dict(AAA=50.0), user_assumptions={}, stress_config={}, espp_options=dict(lab_settings.ESPP_DEFAULTS), method='uniform', scenario='Moderate')
            path.write_text(json.dumps(old), encoding='utf-8')                          # a 2.3.6 file without the new keys
            loaded = lab_settings.load(path)
            self.assertEqual(loaded['user_amounts'], dict(AAA=50.0))                     # existing allocations are never lost
            self.assertEqual((loaded['evidence_policy'], loaded['distribution_treatment']), ({}, 'reinvest'))
            saved = lab_settings.save(dict(loaded, evidence_policy=dict(history_weight=0.25, cut_policy='cap_zero_any')), path)
            self.assertEqual(lab_settings.load(path)['evidence_policy'], dict(history_weight=0.25, cut_policy='cap_zero_any'))
            self.assertEqual(lab_settings.load(path)['user_amounts'], dict(AAA=50.0))
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ['strategy_lab_settings.json'])       # one file, no duplicates
            again = lab_settings.save(dict(lab_settings.load(path), method='evidence_based'), path)                  # other saves keep the policy
            self.assertEqual(again['evidence_policy'], saved['evidence_policy'])

    def test_invalid_policies_are_rejected_not_repaired(self):
        for bad in (dict(history_weight=1.5), dict(history_weight=-.1), dict(history_weight='x'), dict(cut_policy='sometimes'), dict(unknown=1), 'nope'):
            with self.assertRaises(ValueError, msg=str(bad)):
                lab_settings.validate(dict(evidence_policy=bad))
        self.assertEqual(lab_settings.validate(dict(evidence_policy=dict(history_weight=None)))['evidence_policy'], {})

    def test_default_file_location_is_the_documented_one(self):
        self.assertEqual(lab_settings.DEFAULT_PATH.name, 'strategy_lab_settings.json')
        self.assertEqual(lab_settings.DEFAULT_PATH.parent.name, 'data')

    def package(self, policy):
        p = payload()
        p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
        s = lab_settings.defaults()
        s.update(user_amounts=dict(AAA=50.0, RRR=50.0), method='evidence_based', evidence_policy=policy)
        return R.build_lab_package(p, comparison_rows=ROWS, settings=s, evidence=EVIDENCE)

    def test_policy_changes_results_consistently_and_is_labelled(self):
        default, fixed = self.package({}), self.package(dict(history_weight=1.0))
        self.assertTrue(default['selection']['evidence_policy_default'])
        self.assertFalse(fixed['selection']['evidence_policy_default'])
        a = default['lab']['methods']['evidence_based']['scenarios']['Moderate']['strategies']['A'][20]['ending_portfolio_value']
        b = fixed['lab']['methods']['evidence_based']['scenarios']['Moderate']['strategies']['A'][20]['ending_portfolio_value']
        self.assertNotAlmostEqual(a, b, places=2)
        for report in (default, fixed):                                                    # stress, ESPP, sensitivity and exports all use the same policy
            self.assertTrue(report['consistency']['ok'])
        self.assertNotIn('evidence policy', P.selection_line(default).lower())
        self.assertIn('Non-default evidence policy', P.selection_line(fixed))
        self.assertIn('fixed at 100%', P.selection_line(fixed))
        self.assertIn('Non-default evidence policy', P.lab_markdown(json.loads(json.dumps(fixed))))
        csv = P.lab_csv_files(json.loads(json.dumps(fixed)))['stress_scenarios.csv'].splitlines()
        self.assertIn('selected_evidence_policy', csv[0])
        self.assertIn('history_weight=1.0', csv[1])
        self.assertEqual(json.loads(json.dumps(fixed))['lab']['evidence_policy']['history_weight'], 1.0)

    def test_cache_fingerprint_covers_every_material_input(self):
        s = lab_settings.defaults()
        base = SEL.fingerprint(s, EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0)))
        variants = {
            'policy weight': (dict(s, evidence_policy=dict(history_weight=.3)), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))),
            'policy cut rule': (dict(s, evidence_policy=dict(cut_policy='none')), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))),
            'user assumptions': (dict(s, user_assumptions=dict(AAA=dict(price_growth=.01))), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))),
            'alternative allocation': (dict(s, user_amounts=dict(AAA=5.0)), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))),
            'espp options': (dict(s, espp_options=dict(retain_pct=1.0, hold_months=0, cost_pct=0.0, tax_pct=0.0)), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))),
            'stress config': (dict(s, stress_config=dict(dividend_cuts=dict(percents=(.1,)))), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))),
            'evidence': (s, evidence_for(AAA=(.01, .01, ())), None, dict(AAA=dict(value=100.0, income=4.0))),
            'holding value': (s, EVIDENCE, None, dict(AAA=dict(value=101.0, income=4.0))),
            'holding income': (s, EVIDENCE, None, dict(AAA=dict(value=100.0, income=5.0))),
            'saved AI allocation': (s, EVIDENCE, dict(B=dict(amounts=dict(AAA=1.0))), dict(AAA=dict(value=100.0, income=4.0))),
        }
        for name, args in variants.items():
            self.assertNotEqual(base, SEL.fingerprint(*args), name)
        # the selection itself is NOT part of the fingerprint: switching method/scenario/treatment reuses the same cache generation
        self.assertEqual(base, SEL.fingerprint(dict(s, method='evidence_based', scenario='Optimistic', distribution_treatment='retain'), EVIDENCE, None, dict(AAA=dict(value=100.0, income=4.0))))

    def test_sections_computed_for_other_inputs_carry_a_different_fingerprint(self):
        p = payload()
        s = lab_settings.defaults(); s.update(user_amounts=dict(AAA=50.0, RRR=50.0))
        sel = dict(method='uniform', scenario='Moderate', treatment='reinvest')
        one = R.build_selection_sections(p, comparison_rows=ROWS, settings=s, evidence=EVIDENCE, selection=sel)
        s2 = dict(s, user_amounts=dict(AAA=10.0, RRR=90.0))
        two = R.build_selection_sections(p, comparison_rows=ROWS, settings=s2, evidence=EVIDENCE, selection=sel)
        self.assertNotEqual(one['selection']['fingerprint'], two['selection']['fingerprint'])
        three = R.build_selection_sections(p, comparison_rows=ROWS, settings=s, evidence=EVIDENCE, selection=dict(sel, scenario='Optimistic'))
        self.assertEqual(one['selection']['fingerprint'], three['selection']['fingerprint'])


class SectorWeightSafeguards(unittest.TestCase):
    def test_rounding_overage_is_scaled_and_disclosed(self):
        weights = {'technology': .5, 'financial_services': .5006}                        # 100.06 %
        result = T.assess_fund_weights(weights)
        self.assertEqual(result['status'], 'rounding_scaled')
        self.assertAlmostEqual(sum(result['fractions'].values()), 1.0, places=12)
        r = row(weights)
        self.assertLess(abs(r['sector_reconciliation_error']), 1e-6)
        self.assertEqual(r['sector_data_issues'][0]['status'], 'rounding_scaled')
        self.assertIn('provider rounding', P.sector_markdown(dict(lab=dict(strategies={'A': dict(label='A')}, methods=dict(uniform=dict(scenarios=dict(Moderate=dict(strategies={'A': {1: r}})))))), 'uniform', 'Moderate', 1))

    def test_materially_invalid_weights_are_not_normalised_and_the_fund_stays_unresolved(self):
        for weights in ({'technology': .8, 'energy': .6},                                 # 140 %
                        {'technology': 1.2},
                        {'technology': .5, 'energy': -.1},                                # negative
                        {'technology': float('nan'), 'energy': .5}, {'technology': float('inf')}, {'technology': True}, {'technology': 'x'},
                        {}, None):
            r = row(weights)
            self.assertAlmostEqual(r['sector_unresolved_pct'], 50.0, places=6, msg=str(weights))      # the whole fund (half the portfolio) stays unresolved
            self.assertNotIn('Technology', r['sector_exposure_pct'])                       # nothing was invented from unusable data
            self.assertLess(abs(r['sector_reconciliation_error']), 1e-6)
            if weights:
                self.assertEqual(r['sector_data_issues'][0]['status'], 'invalid')
                self.assertTrue(r['sector_data_issues'][0]['reason'])
            self.assertEqual(r['real_estate_underlying_pct'], 0.0)

    def test_incomplete_weights_keep_the_shortfall_visible(self):
        r = row({'technology': .5, 'energy': .3})
        self.assertAlmostEqual(r['sector_unresolved_pct'], 10.0, places=6)                 # 20 % of the 50 % fund weight
        self.assertAlmostEqual(r['sector_exposure_pct']['Technology'], 25.0, places=6)
        self.assertEqual(r['sector_data_issues'], [])

    def test_duplicate_aliases_are_summed_once_and_checked_as_one_total(self):
        r = row({'realestate': .3, 'Real Estate': .3, 'real_estate': .4})                  # three spellings of one sector, total 100 %
        self.assertAlmostEqual(r['sector_exposure_pct']['Real Estate'], 50.0, places=6)
        self.assertEqual(sorted(r['sector_exposure_pct']), ['Industrials', 'Real Estate'])
        over = row({'realestate': .6, 'Real Estate': .6})                                  # the aliases together exceed 100 %: invalid, not "two valid sectors"
        self.assertAlmostEqual(over['sector_unresolved_pct'], 50.0, places=6)
        self.assertEqual(over['sector_data_issues'][0]['status'], 'invalid')

    def test_missing_sector_evidence_stays_unresolved(self):
        r = row(None)
        self.assertAlmostEqual(r['sector_unresolved_pct'], 50.0, places=6)
        self.assertTrue(r['top_sector_ranking_uncertain'] or r['top_sector'] == 'Industrials')

    def test_tolerance_boundary(self):
        self.assertEqual(T.assess_fund_weights({'technology': 1.001})['status'], 'rounding_scaled')
        self.assertEqual(T.assess_fund_weights({'technology': 1.0011})['status'], 'invalid')
        self.assertEqual(T.assess_fund_weights({'technology': 1.0})['status'], 'ok')

    def test_v235_strategy_comparison_follows_the_same_safeguards(self):
        import portfolio_strategy as OLD
        info = {'ETF1': dict(asset_type='ETF', sector='Unclassified')}
        bad = OLD.sector_weights({'ETF1': 1000.0}, info, {'ETF1': {'technology': 1.5}})
        self.assertEqual(bad, {'Unresolved fund exposure': 1000.0})
        ok = OLD.sector_weights({'ETF1': 1000.0}, info, {'ETF1': {'technology': .5, 'energy': .3}})
        self.assertAlmostEqual(ok['Unresolved fund exposure'], 200.0)


if __name__ == '__main__':
    unittest.main()
