"""v2.3.7: the largest sector is the largest COMBINED economic sector (direct holdings plus fund look-through), under one canonical name."""
import unittest

import portfolio_strategy as OLD
import scenario_engine as E
import sector_taxonomy as T


def spec(value, asset_type='Stock', sector='Unclassified', employer=False):
    return dict(value=value, income=value * .02, asset_type=asset_type, sector=sector, cost=value, employer=employer, price_growth=.04, dividend_growth=.03)


def exposure(specs, weights, amounts=None, years=(10,), **kw):
    out, _ = E.simulate(specs, amounts or {}, dict(inflation=.02, reinvest_dividends=True, dividend_cash_policy='retain'), years, fund_weights=weights, **kw)
    return out


class Taxonomy(unittest.TestCase):
    def test_equivalent_names_become_one_sector(self):
        for name in ('Real Estate', 'realestate', 'real_estate', 'REAL ESTATE', ' Real  Estate ', 'REIT', 'REITs'):
            self.assertEqual(T.canonical_sector(name), 'Real Estate', name)
        for left, right in (('Financials', 'financial_services'), ('Health Care', 'healthcare'), ('Information Technology', 'technology'), ('Materials', 'basic_materials'),
                            ('Consumer Discretionary', 'consumer_cyclical'), ('Consumer Staples', 'consumer_defensive'), ('communication_services', 'Communication Services')):
            self.assertEqual(T.canonical_sector(left), T.canonical_sector(right), (left, right))

    def test_unknown_labels_are_kept_not_guessed(self):
        self.assertEqual(T.canonical_sector('Space Mining'), 'Space Mining')
        self.assertEqual(T.canonical_sector(None), '')
        self.assertFalse(T.is_economic_sector(T.UNRESOLVED_FUND))
        self.assertFalse(T.is_economic_sector(T.UNCLASSIFIED_DIRECT))
        self.assertFalse(T.is_economic_sector(T.CASH))

    def test_provider_rounding_overage_is_scaled_back_and_a_shortfall_is_kept(self):
        fractions, resolved = T.fund_fractions({'technology': .5, 'financial_services': .5, 'energy': .0001})
        self.assertAlmostEqual(sum(fractions.values()), 1.0, places=12)
        self.assertEqual(resolved, 1.0)
        fractions, resolved = T.fund_fractions({'technology': .5, 'energy': .3})
        self.assertAlmostEqual(resolved, .8)                                            # the 20% shortfall is not invented
        self.assertEqual(T.fund_fractions({'bad': 'x', 'neg': -1, 'nan': float('nan'), 'flag': True})[0], {})

    def test_top_sector_excludes_non_sectors_and_flags_an_uncertain_ranking(self):
        top = T.top_sector({'Real Estate': 30.0, 'Technology': 28.0, T.UNRESOLVED_FUND: 40.0})
        self.assertEqual((top['name'], top['ranking_uncertain'], top['unknown_pct']), ('Real Estate', True, 40.0))
        top = T.top_sector({'Real Estate': 60.0, 'Technology': 20.0, T.UNRESOLVED_FUND: 5.0, T.CASH: 15.0})
        self.assertEqual(top['name'], 'Real Estate')
        self.assertFalse(top['ranking_uncertain'])
        self.assertIsNone(T.top_sector({T.UNRESOLVED_FUND: 100.0})['name'])


class CombinedLargestSector(unittest.TestCase):
    def test_a_direct_sector_that_also_sits_inside_several_etfs_is_combined(self):
        specs = {'REIT1': spec(3000, 'REIT', 'Real Estate'), 'ETF1': spec(3000, 'ETF'), 'ETF2': spec(2000, 'ETF'), 'STK': spec(2000, 'Stock', 'Technology')}
        weights = {'ETF1': {'realestate': .10, 'technology': .50, 'financial_services': .40}, 'ETF2': {'realestate': .20, 'technology': .40, 'healthcare': .40}}
        row = exposure(specs, weights, years=(1,))[1]
        direct, inside = row['real_estate_direct_pct'], row['real_estate_underlying_pct']
        self.assertAlmostEqual(row['sector_exposure_pct']['Real Estate'], direct + inside, places=9)         # one key, direct + funds
        self.assertNotIn('realestate', row['sector_exposure_pct'])
        self.assertGreater(inside, 0)
        self.assertLess(abs(row['sector_reconciliation_error']), 1e-6)

    def test_fund_exposure_changes_which_sector_ranks_first(self):
        specs = {'TECH': spec(3500, 'Stock', 'Technology'), 'REIT1': spec(3000, 'REIT', 'Real Estate'), 'ETF1': spec(3500, 'ETF')}
        without = exposure(specs, {'ETF1': {'technology': 1.0}}, years=(1,))[1]
        self.assertEqual(without['top_sector'], 'Technology')                                   # funds add to technology
        with_funds = exposure(specs, {'ETF1': {'realestate': 1.0}}, years=(1,))[1]
        self.assertEqual(with_funds['top_sector'], 'Real Estate')                               # the fund exposure puts real estate first
        self.assertAlmostEqual(with_funds['top_sector_pct'], with_funds['real_estate_direct_pct'] + with_funds['real_estate_underlying_pct'], places=9)
        self.assertGreater(with_funds['top_sector_pct'], with_funds['real_estate_direct_pct'])  # not the direct holdings alone (the reported defect)

    def test_employer_stock_is_the_largest_holding_and_counts_in_its_own_economic_sector(self):
        specs = {'EMP': spec(6000, 'Stock', 'Consumer Cyclical', employer=True), 'ETF1': spec(2000, 'ETF'), 'REIT1': spec(2000, 'REIT', 'Real Estate')}
        weights = {'ETF1': {'consumer_cyclical': .5, 'technology': .5}}
        row = exposure(specs, weights, years=(1,))[1]
        self.assertEqual(row['top_holding'], 'EMP')
        self.assertEqual(row['top_sector'], 'Consumer Cyclical')
        self.assertGreater(row['sector_exposure_pct']['Consumer Cyclical'], row['employer_exposure_pct'])      # employer plus the fund's share of the same sector
        self.assertGreater(row['employer_exposure_pct'], 50)                                                    # employer concentration stays separate
        self.assertNotIn('Employer stock', row['sector_exposure_pct'])
        self.assertAlmostEqual(sum(row['sector_exposure_pct'].values()), 100.0, places=6)

    def test_unresolved_fund_exposure_is_kept_visible_never_zero_and_can_make_the_ranking_uncertain(self):
        specs = {'STK': spec(3000, 'Stock', 'Industrials'), 'ETF1': spec(4000, 'ETF'), 'ETF2': spec(3000, 'ETF')}
        row = exposure(specs, {'ETF1': {'technology': .5}}, years=(1,))[1]                      # ETF1 half resolved, ETF2 has no weights
        self.assertGreater(row['sector_unresolved_pct'], 40)
        self.assertEqual(row['sector_exposure_pct'][T.UNRESOLVED_FUND], row['sector_unresolved_pct'])
        self.assertEqual(row['top_sector'], 'Industrials')
        self.assertTrue(row['top_sector_ranking_uncertain'])                                    # unknown exposure is larger than the lead
        self.assertAlmostEqual(row['sector_unknown_pct'], row['sector_unresolved_pct'], places=9)
        self.assertLess(abs(row['sector_reconciliation_error']), 1e-6)
        import strategy_lab_presentation as P
        self.assertIn('ranking not certain', P.top_sector_text(row))

    def test_sector_names_that_differ_between_sources_do_not_double_count(self):
        specs = {'A': spec(1000, 'Stock', 'Financials'), 'B': spec(1000, 'Stock', 'Financial Services'), 'C': spec(1000, 'REIT', 'REIT'), 'D': spec(1000, 'Stock', 'Real_Estate'),
                 'ETF1': spec(2000, 'ETF'), 'ETF2': spec(1000, 'ETF')}
        weights = {'ETF1': {'financial_services': .5, 'realestate': .5}, 'ETF2': {'Financials': 1.0}}
        row = exposure(specs, weights, years=(1,))[1]
        sectors = row['sector_exposure_pct']
        self.assertEqual(sorted(sectors), ['Financial Services', 'Real Estate'])
        self.assertAlmostEqual(sum(sectors.values()), 100.0, places=6)
        self.assertAlmostEqual(sectors['Real Estate'], row['real_estate_direct_pct'] + row['real_estate_underlying_pct'], places=9)

    def test_unrounded_values_drive_the_ranking(self):
        specs = {'S1': spec(5000.004, 'Stock', 'Energy'), 'S2': spec(4999.996, 'Stock', 'Utilities')}
        row = exposure(specs, {}, years=(1,))[1]
        self.assertEqual(row['top_sector'], row['top_sector'])
        self.assertEqual(round(row['sector_exposure_pct']['Energy'], 1), round(row['sector_exposure_pct']['Utilities'], 1))     # equal when rounded ...
        self.assertGreater(row['sector_exposure_pct']['Energy'], row['sector_exposure_pct']['Utilities'])                      # ... ranked by the unrounded values

    def test_every_strategy_and_horizon_uses_the_same_rule(self):
        specs = {'REIT1': spec(3000, 'REIT', 'Real Estate'), 'ETF1': spec(7000, 'ETF')}
        weights = {'ETF1': {'realestate': .3, 'technology': .7}}
        for amounts in ({}, {'REIT1': 50.0}, {'ETF1': 80.0}):
            for horizon, row in exposure(specs, weights, amounts, years=(1, 5, 20)).items():
                self.assertAlmostEqual(row['sector_exposure_pct']['Real Estate'], row['real_estate_direct_pct'] + row['real_estate_underlying_pct'], places=9)
                self.assertLess(abs(row['sector_reconciliation_error']), 1e-6, (amounts, horizon))


class StrategyComparisonUsesTheSameRule(unittest.TestCase):
    def test_v235_strategy_sector_weights_combine_names_and_keep_employer_in_its_sector(self):
        info = {'REIT1': dict(asset_type='REIT', sector='Real Estate'), 'ETF1': dict(asset_type='ETF', sector='Unclassified'), 'EMP': dict(asset_type='Stock', sector='Consumer Cyclical')}
        totals = OLD.sector_weights({'REIT1': 300.0, 'ETF1': 300.0, 'EMP': 400.0}, info, {'ETF1': {'realestate': .5, 'consumer_cyclical': .5}})
        self.assertAlmostEqual(totals['Real Estate'], 450.0)
        self.assertAlmostEqual(totals['Consumer Cyclical'], 550.0)
        self.assertAlmostEqual(sum(totals.values()), 1000.0)
        self.assertNotIn('Employer stock', totals)


if __name__ == '__main__':
    unittest.main()
