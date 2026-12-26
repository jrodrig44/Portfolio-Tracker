"""v2.3.5 projection audit: an independent share-and-price reference model checks the production ledger.

The reference deliberately does NOT import portfolio_projection.  It models each holding as shares, a market price and a
dividend per share, so that it cannot share the production engine's aggregate-yield shortcut.

Growth semantics being verified:
  capital_appreciation = annual PRICE appreciation only (dividends are paid in addition, never inside this rate)
  dividend_growth      = annual growth of the dividend PER SHARE
  => total return = price change + dividends; nothing is counted twice.
Synthetic values only."""
import math
import unittest
import portfolio_projection as PP

P = 26


def reference(holdings, employer, regular, espp, discount, months, cap, divg, infl, years, *, reinvest=True, retain=True,
              espp_yield=None, regular_yield_alloc=None):
    """holdings: list of (ticker, shares, price, dividend_per_share).  Regular deposits go to a pooled 'regular' lot priced like
    the regular sleeve; the employer sleeve is separate.  Returns a dict of end-of-horizon quantities."""
    reg = [h for h in holdings if h[0] != employer]
    emp = [h for h in holdings if h[0] == employer]
    reg_value = sum(s*p for _, s, p, _ in reg); reg_income = sum(s*d for _, s, _, d in reg)
    emp_value = sum(s*p for _, s, p, _ in emp); emp_income = sum(s*d for _, s, _, d in emp)
    reg_yield = reg_income/reg_value if reg_value else 0.0
    # represent each sleeve as one security: price index 1.0 at t0 (so "shares" == value), dividend per share = yield
    sleeves = {'reg': dict(shares=reg_value, price=1.0, dps=reg_yield),
               'emp': dict(shares=emp_value, price=1.0, dps=(emp_income/emp_value if emp_value else (espp_yield or 0.0)))}
    if not emp_value and espp_yield is not None: sleeves['emp']['dps'] = espp_yield
    cash = payroll = benefit = employee = regular_total = div_total = withdrawn = 0.0
    bought = 0
    for k in range(1, years*P+1):
        for s in sleeves.values():
            s['price'] *= (1+cap)**(1/P)
            s['dps'] *= (1+divg)**(1/P)
        for s in sleeves.values():                      # dividends are paid on shares held BEFORE this period's deposits
            pay = s['shares']*s['dps']/P
            div_total += pay
            if reinvest: s['shares'] += pay/s['price']
            elif retain: cash += pay
            else: withdrawn += pay
        sleeves['reg']['shares'] += regular/sleeves['reg']['price']; regular_total += regular
        payroll += espp; employee += espp
        if int(k*12/(P*months)) > bought:
            bought = int(k*12/(P*months))
            sleeves['emp']['shares'] += (payroll/(1-discount))/sleeves['emp']['price']   # shares priced at (1-discount) x market
            benefit += payroll/(1-discount)-payroll; payroll = 0.0
    value = sum(s['shares']*s['price'] for s in sleeves.values())+cash+payroll
    income = sum(s['shares']*s['dps'] for s in sleeves.values())
    return dict(value=value, income=income, regular=regular_total, employee=employee, benefit=benefit, dividends=div_total,
                cash=cash, withdrawn=withdrawn, real=value/(1+infl)**years, emp_value=sleeves['emp']['shares']*sleeves['emp']['price'])


def holdings():
    return [('AAA', 100.0, 50.0, 2.0), ('BBB', 40.0, 25.0, 1.5), ('EMP', 10.0, 200.0, 4.0)]


def rows(h=None):
    return [dict(ticker=t, market_value=s*p, annual_income=s*d, asset_type='Stock') for t, s, p, d in (h or holdings())]


PROFILE = dict(employer_stock_ticker='EMP', regular_biweekly_contribution=150.0, espp_biweekly_contribution=80.0,
               espp_discount_pct=15.0, investment_horizon_years=20)


def production(a, comparison='combined_reinvested', profile=None, **kw):
    out = PP.projections(rows(), profile or PROFILE, scenarios={'S': a}, **kw)
    return {h['years']: h for h in out['scenarios']['S']['comparisons'][comparison]['horizons']}


class ReferenceAgreement(unittest.TestCase):
    def check(self, a, comparison, years=(1, 3, 5, 10, 20), **ref):
        prod = production(a, comparison)
        for y in years:
            r = reference(holdings(), 'EMP', ref.get('regular', 150.0), ref.get('espp', 80.0), .15, 6, a['capital_appreciation'],
                          a['dividend_growth'], a['inflation'], y, reinvest=a.get('reinvest_dividends', True),
                          retain=a.get('dividend_cash_policy', 'retain') == 'retain')
            p = prod[y]
            with self.subTest(comparison=comparison, years=y):
                self.assertAlmostEqual(p['ending_portfolio_value'], r['value'], places=6)
                self.assertAlmostEqual(p['annual_dividend_income'], r['income'], places=6)
                self.assertAlmostEqual(p['total_regular_contributions'], r['regular'], places=6)
                self.assertAlmostEqual(p['total_espp_employee_contributions'], r['employee'], places=6)
                self.assertAlmostEqual(p['estimated_espp_discount_benefit'], r['benefit'], places=6)
                self.assertAlmostEqual(p['total_dividends_generated'], r['dividends'], places=6)
                self.assertAlmostEqual(p['inflation_adjusted_portfolio_value'], r['real'], places=6)
                self.assertAlmostEqual(p['employer_stock_concentration_pct'], r['emp_value']/r['value']*100, places=6)
                self.assertLess(abs(p['reconciliation_error']), 1e-6)

    def test_reinvested_matches_reference_for_all_horizons_and_scenarios(self):
        for cap, dg in ((.02, .01), (.04, .03), (.06, .05), (0.0, 0.0), (.10, .0), (.0, .08)):
            a = dict(capital_appreciation=cap, dividend_growth=dg, inflation=.025, reinvest_dividends=True)
            self.check(a, 'combined_reinvested')

    def test_no_reinvestment_retained_cash_matches_reference(self):
        a = dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025, reinvest_dividends=False, dividend_cash_policy='retain')
        self.check(a, 'regular_and_espp')

    def test_no_reinvestment_withdrawn_matches_reference(self):
        a = dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025, reinvest_dividends=False, dividend_cash_policy='withdraw')
        prod = production(a, 'regular_and_espp')
        for y in (1, 5, 20):
            r = reference(holdings(), 'EMP', 150.0, 80.0, .15, 6, .04, .03, .025, y, reinvest=False, retain=False)
            self.assertAlmostEqual(prod[y]['ending_portfolio_value'], r['value'], places=6)
            self.assertAlmostEqual(prod[y]['total_dividends_withdrawn'], r['withdrawn'], places=6)
            self.assertLess(abs(prod[y]['reconciliation_error']), 1e-6)

    def test_regular_only_and_espp_only_streams(self):
        a = dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025, reinvest_dividends=False, dividend_cash_policy='retain')
        prod = production(a, 'regular_only')
        r = reference(holdings(), 'EMP', 150.0, 0.0, .15, 6, .04, .03, .025, 10, reinvest=False)
        self.assertAlmostEqual(prod[10]['ending_portfolio_value'], r['value'], places=6)
        prod = production(a, 'regular_and_espp', profile=dict(PROFILE, regular_biweekly_contribution=0.0))
        r = reference(holdings(), 'EMP', 0.0, 80.0, .15, 6, .04, .03, .025, 10, reinvest=False)
        self.assertAlmostEqual(prod[10]['ending_portfolio_value'], r['value'], places=6)

    def test_zero_share_employer_uses_the_stated_assumption_and_matches_reference(self):
        h = [x for x in holdings() if x[0] != 'EMP']
        a = dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025, reinvest_dividends=True)
        out = PP.projections(rows(h), PROFILE, scenarios={'S': a}, employer_yield_assumption=.02)
        prod = {x['years']: x for x in out['scenarios']['S']['comparisons']['combined_reinvested']['horizons']}
        for y in (1, 5, 20):
            r = reference(h, 'EMP', 150.0, 80.0, .15, 6, .04, .03, .025, y, espp_yield=.02)
            self.assertAlmostEqual(prod[y]['ending_portfolio_value'], r['value'], places=6)
            self.assertAlmostEqual(prod[y]['annual_dividend_income'], r['income'], places=6)
        self.assertEqual(prod[1]['employer_dividend_basis'], 'scenario_assumption')


class Semantics(unittest.TestCase):
    def test_zero_dividends_are_never_inside_price_appreciation(self):
        """price growth alone: with no dividend growth and no income the portfolio compounds at exactly the price rate."""
        h = [('AAA', 100.0, 50.0, 0.0)]
        out = PP.projections(rows(h), dict(regular_biweekly_contribution=0, espp_biweekly_contribution=0, investment_horizon_years=10),
                             scenarios={'S': dict(capital_appreciation=.05, dividend_growth=0.0, inflation=.0, reinvest_dividends=True)})
        end = {x['years']: x for x in out['scenarios']['S']['horizons']}[10]
        self.assertAlmostEqual(end['ending_portfolio_value'], 5000*1.05**10, places=6)

    def test_total_return_is_price_plus_dividends(self):
        """No contributions, dividends retained: value = start*(1+g)^n  +  accumulated cash dividends, i.e. income is additive."""
        h = [('AAA', 100.0, 50.0, 2.0)]
        out = PP.projections(rows(h), dict(regular_biweekly_contribution=0, espp_biweekly_contribution=0, investment_horizon_years=5),
                             scenarios={'S': dict(capital_appreciation=.04, dividend_growth=0.0, inflation=.0, reinvest_dividends=False,
                                                  dividend_cash_policy='retain')})
        end = {x['years']: x for x in out['scenarios']['S']['horizons']}[5]
        self.assertAlmostEqual(end['ending_portfolio_value'], 5000*1.04**5 + 200*5, places=6)      # price path + 5 x $200 dividends
        self.assertAlmostEqual(end['total_dividends_generated'], 1000.0, places=6)

    def test_employee_deposits_are_separate_from_returns(self):
        a = dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025, reinvest_dividends=True)
        end = production(a, 'combined_reinvested')[10]
        self.assertAlmostEqual(end['total_regular_contributions'], 150*26*10, places=9)
        self.assertAlmostEqual(end['total_espp_employee_contributions'], 80*26*10, places=9)
        returns = end['estimated_investment_appreciation']+end['total_dividends_generated']
        self.assertAlmostEqual(end['ending_portfolio_value'], end['starting_portfolio_value']+150*260+80*260+end['estimated_espp_discount_benefit']+returns, places=6)

    def test_espp_discount_math_and_cadence(self):
        a = dict(capital_appreciation=0.0, dividend_growth=0.0, inflation=0.0, reinvest_dividends=False, dividend_cash_policy='retain')
        out = PP.projections(rows([('AAA', 1.0, 1.0, 0.0)]), dict(PROFILE, regular_biweekly_contribution=0), scenarios={'S': a}, employer_yield_assumption=0.0)
        end = {x['years']: x for x in out['scenarios']['S']['comparisons']['regular_and_espp']['horizons']}[1]
        self.assertAlmostEqual(end['total_espp_employee_contributions'], 80*26)
        self.assertAlmostEqual(end['estimated_espp_discount_benefit'], 80*26/.85-80*26, places=9)  # two purchases, each payroll/0.85
        self.assertEqual(end['espp_pending_payroll_cash'], 0.0)
        quarterly = PP.projections(rows([('AAA', 1.0, 1.0, 0.0)]), PROFILE, scenarios={'S': a}, purchase_frequency='3_months', employer_yield_assumption=0.0)
        self.assertIsNotNone(quarterly['scenarios']['S']['horizons'])

    def test_unpurchased_payroll_is_cash_not_shares_before_the_purchase(self):
        a = dict(capital_appreciation=0.0, dividend_growth=0.0, inflation=0.0, reinvest_dividends=False)
        out = PP.projections(rows([('AAA', 1.0, 1.0, 0.0)]), dict(PROFILE, regular_biweekly_contribution=0, investment_horizon_years=1),
                             scenarios={'S': a}, employer_yield_assumption=0.0)
        tail = out['scenarios']['S']['comparisons']['regular_and_espp']['horizons'][0]
        self.assertEqual(tail['espp_pending_payroll_cash'], 0.0)             # a purchase falls exactly on period 26


class StrategyComparisonAgreement(unittest.TestCase):
    """portfolio_strategy.compare_strategies (per-holding sleeves) against an independent per-holding share/price simulation."""
    HOLD = [('AAA', 100.0, 50.0, 4.0, 'REIT'), ('BBB', 40.0, 25.0, 0.5, 'ETF'), ('CCC', 10.0, 80.0, 1.0, 'Bond Fund')]

    @staticmethod
    def simulate(hold, amounts, espp, cap, dg, years, hd_yield):
        sh = {t: s for t, s, *_ in hold}; px = {t: p for t, _, p, *_ in hold}; dps = {t: d for t, _, _, d, _ in hold}
        sh['EMP'] = 0.0; px['EMP'] = 100.0; dps['EMP'] = 100.0*hd_yield
        payroll = 0.0; bought = 0
        for k in range(1, years*26+1):
            for t in px: px[t] *= (1+cap)**(1/26); dps[t] *= (1+dg)**(1/26)
            for t in sh: sh[t] += sh[t]*dps[t]/26/px[t]
            for t, a in amounts.items(): sh[t] += a/px[t]
            payroll += espp
            if int(k*12/(26*6)) > bought:
                bought = int(k*12/(26*6)); sh['EMP'] += payroll/.85/px['EMP']; payroll = 0.0
        return sum(sh[t]*px[t] for t in sh)+payroll, sum(sh[t]*dps[t] for t in sh)

    def test_matches_for_two_strategies_and_three_horizons(self):
        import portfolio_strategy as S
        holdings = [dict(ticker=t, shares=s, current_price=p, market_value=s*p, annual_income=s*d, asset_type=a, sector='X', employer_stock=0)
                    for t, s, p, d, a in self.HOLD]
        cur, rec = dict(AAA=60.0, BBB=40.0), dict(BBB=70.0, CCC=30.0)
        scen = dict(Moderate=dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025))
        espp = dict(ticker='EMP', biweekly=50.0, discount_pct=15.0, months=6, basis='scenario_assumption'); espp['yield'] = .03
        out = S.compare_strategies(holdings, dict(employer_stock_ticker='EMP'), cur, rec, scen, horizons=(5, 10, 20), espp=espp)
        self.assertEqual(out['status'], 'Calculated')
        for years in (5, 10, 20):
            row = out['scenarios']['Moderate']['horizons'][years]
            for key, amounts in (('current', cur), ('recommended', rec)):
                value, income = self.simulate(self.HOLD, amounts, 50.0, .04, .03, years, .03)
                self.assertAlmostEqual(row[key]['ending_portfolio_value'], value, places=6)
                self.assertAlmostEqual(row[key]['annual_dividend_income'], income, places=6)
                self.assertLess(abs(row[key]['reconciliation_error']), 1e-6)


if __name__ == '__main__':
    unittest.main()
