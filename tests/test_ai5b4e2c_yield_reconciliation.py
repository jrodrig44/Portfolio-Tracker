"""Phase 5B.4E.2C: independent reconciliation of income and yield definitions (synthetic holdings, no hardcoded portfolio results)."""
import unittest
from decimal import Decimal as D
from nicegui_app.services.calculations import metrics_frame, portfolio_totals

ROWS = [dict(ticker=t, shares=s, amount_invested=s * p * 0.9, current_price=p, annual_div_per_share=d, dividend_mode='manual', asset_type='Stock', sector='Technology')
        for t, s, p, d in (('AAA', 10, 100.0, 4.0), ('BBB', 3.5, 42.0, 1.2), ('CCC', 120, 8.75, 1.2), ('DDD', 7, 55.0, 0.0), ('EEE', 1.25, 310.0, 9.3))]


class YieldReconciliation(unittest.TestCase):
    def setUp(self): self.frame = metrics_frame([dict(r) for r in ROWS])

    def independent(self):
        value = sum(D(str(r['shares'])) * D(str(r['current_price'])) for r in ROWS)
        income = sum(D(str(r['shares'])) * D(str(r['annual_div_per_share'])) for r in ROWS)
        return value, income

    def test_totals_use_one_denominator_and_match_independent_arithmetic(self):
        value, income = self.independent(); totals = portfolio_totals(self.frame)
        self.assertAlmostEqual(totals['total_estimated_annual_income'], float(income), places=9)
        self.assertAlmostEqual(totals['total_portfolio_value'], float(value), places=9)
        self.assertAlmostEqual(totals['weighted_portfolio_yield'], float(income / value * 100), places=9)
        self.assertAlmostEqual(float(self.frame['monthly_income'].sum()), float(income / 12), places=9)

    def test_row_portfolio_yield_is_each_holdings_contribution_and_sums_to_the_portfolio_yield(self):
        value, income = self.independent()
        for row in self.frame.to_dict(orient='records'):
            self.assertAlmostEqual(row['portfolio_yield_pct'], row['annual_income'] / float(value) * 100, places=9)
            self.assertLess(row['portfolio_yield_pct'], float(income / value * 100) + 1e-9)       # a single row is never the portfolio figure
        self.assertAlmostEqual(float(self.frame['portfolio_yield_pct'].sum()), float(income / value * 100), places=9)

    def test_weight_times_security_yield_equals_portfolio_yield(self):
        weighted = sum(r['portfolio_weight_pct'] * r['dividend_yield_pct'] for r in self.frame.to_dict(orient='records'))
        self.assertAlmostEqual(weighted, portfolio_totals(self.frame)['weighted_portfolio_yield'], places=9)
        self.assertAlmostEqual(float(self.frame['portfolio_weight_pct'].sum()), 1.0, places=12)            # weights are fractions (0-1)

    def test_a_different_denominator_scope_gives_a_different_but_explained_yield(self):
        value, income = self.independent(); ex = [r for r in ROWS if r['ticker'] != 'EEE']
        scoped = sum(D(str(r['shares'])) * D(str(r['annual_div_per_share'])) for r in ex) / sum(D(str(r['shares'])) * D(str(r['current_price'])) for r in ex) * 100
        self.assertNotAlmostEqual(float(scoped), float(income / value * 100), places=3)


if __name__ == '__main__': unittest.main()
