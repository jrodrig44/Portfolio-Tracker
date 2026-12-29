"""v2.3.6 scenario engine: independent reference verification (synthetic values only; no network).

``reference`` below never imports ``scenario_engine``.  It rebuilds each security as a scalar of units, a price and a distribution per
unit and applies events with its own multiplier arithmetic, so a defect shared with the production engine cannot hide here."""
import math
import unittest

import scenario_engine as E

P = 26


def mult(step, pct, start, duration, recovery):
    """Reference event multiplier: full effect from ``start`` for ``duration`` steps (None = forever), then a straight-line recovery."""
    if step < start:
        return 1.0
    low = 1.0 - pct
    if duration is None and not recovery:
        return low
    end = start + (duration or 0)
    if step < end:
        return low
    if recovery:
        return low + (1.0 - low) * min(1.0, (step - end) / recovery)
    return 1.0


def reference(sec, amounts, years, *, infl=.025, reinvest=True, retain=True, espp=None, retain_pct=100.0, hold_steps=0, proceeds='cash',
              events=(), start_cash=0.0, cgrowth=0.0):
    """sec: ticker -> dict(value, income, pg, dg, y0 (for unheld))."""
    st = {}
    for t, s in sec.items():
        v, i = s['value'], s['income']
        st[t] = dict(units=v, y=(i / v if v else s.get('y0', 0.0)), pg=s['pg'], dg=s['dg'], p=1.0, d=1.0, price=1.0, dps=0.0)
        st[t]['dps'] = st[t]['y']
    cash = cashsale = payroll = 0.0
    tr = dict(reg=0.0, emp=0.0, ben=0.0, gain=0.0, div=0.0, wd=0.0, cost=0.0)
    tranches = []
    bought = 0
    prev = {t: 1.0 for t in sec}
    total_amt = sum(amounts.values())
    for k in range(1, years * P + 1):
        for t, s in st.items():
            window = any(e['type'] == 'zero_dividend_growth' and e['start'] < k <= e['start'] + e['dur'] for e in events)
            s['p'] *= (1 + s['pg']) ** (1 / P)
            s['d'] *= 1.0 if window else (1 + s['dg']) ** (1 / P)
            m = 1.0
            c = 1.0
            for e in events:
                if e['type'] == 'shock' and t in e['t']:
                    m *= mult(k, e['pct'], e['start'], e['dur'], e['rec'])
                if e['type'] == 'cut' and t in e['t']:
                    c *= mult(k, e['pct'], e['start'], e['dur'], e['rec'])
            s['price'] = s['p'] * m
            s['dps'] = s['y'] * s['d'] * c
        for t, s in st.items():
            held = s['units'] + sum(x['u'] for x in tranches if x['t'] == t)
            tr['gain'] += held * (s['price'] - prev[t])
            prev[t] = s['price']
        for t, s in st.items():
            for bucket in [s] + [x for x in tranches if x['t'] == t]:
                key = 'units' if bucket is s else 'u'
                dividend = bucket[key] * s['dps'] / P
                tr['div'] += dividend
                if reinvest:
                    bucket[key] += dividend / s['price']
                elif retain:
                    cash += dividend
                else:
                    tr['wd'] += dividend
        if espp and retain_pct < 100:
            for x in tranches:
                if not x['done'] and k >= x['k'] + hold_steps:
                    f = 1 - retain_pct / 100.0
                    sold = x['u'] * f
                    gross = sold * st[x['t']]['price']
                    x['u'] -= sold
                    x['done'] = True
                    if proceeds == 'reinvest' and total_amt:
                        for tt, a in amounts.items():
                            st[tt]['units'] += gross * a / total_amt / st[tt]['price']
                    else:
                        cashsale += gross
        pause = any(e['type'] == 'pause' and e['start'] < k <= e['start'] + e['dur'] for e in events)
        g = (1 + cgrowth) ** ((k - 1) // P)
        if not pause:
            for t, a in amounts.items():
                st[t]['units'] += a * g / st[t]['price']
                tr['reg'] += a * g
        # v2.3.8: a 'both' contribution pause also pauses the ESPP payroll deduction (v2.3.7 wrongly kept it running while labelling the stress 'both pause').
        if espp and not espp.get('stopped') and not pause:
            payroll += espp['bw'] * g
            tr['emp'] += espp['bw'] * g
            due = int(k * 12 / (P * espp['months']))
            if due > bought:
                if payroll:
                    buy = payroll / (1 - espp['disc'])
                    tr['ben'] += buy - payroll
                    tranches.append(dict(t=espp['t'], u=buy / st[espp['t']]['price'], k=k, done=False))
                    payroll = 0.0
                bought = due
    end = sum((s['units'] + sum(x['u'] for x in tranches if x['t'] == t)) * s['price'] for t, s in st.items()) + cash + cashsale + payroll + start_cash
    inc = sum((s['units'] + sum(x['u'] for x in tranches if x['t'] == t)) * s['dps'] for t, s in st.items())
    return dict(end=end, income=inc, real=end / (1 + infl) ** years, cash=cash, cashsale=cashsale, **tr)


SECS = {'AAA': dict(value=1000.0, income=40.0, pg=.04, dg=.03), 'BBB': dict(value=2000.0, income=260.0, pg=-.01, dg=-.02),
        'CCC': dict(value=500.0, income=15.0, pg=.06, dg=.0), 'EMP': dict(value=0.0, income=0.0, pg=.04, dg=.03, y0=.025)}
SPECS = {t: dict(value=s['value'], income=s['income'], asset_type='Stock' if t != 'BBB' else 'REIT', sector='X' if t != 'BBB' else 'Real Estate', cost=s['value'],
                 employer=(t == 'EMP'), price_growth=s['pg'], dividend_growth=s['dg'], **({'yield': s['y0']} if 'y0' in s else {})) for t, s in SECS.items()}
AMOUNTS = {'AAA': 40.0, 'BBB': 10.0, 'CCC': 30.0}
ESPP = dict(ticker='EMP', biweekly=60.0, discount_pct=15.0, months=6)
REF_ESPP = dict(t='EMP', bw=60.0, disc=.15, months=6)
SCEN = dict(inflation=.025, reinvest_dividends=True, dividend_cash_policy='retain', contribution_growth=0.0)


def run(years=(1, 5, 20), **kw):
    kw.setdefault('espp', ESPP)
    out, trace = E.simulate(SPECS, kw.pop('amounts', AMOUNTS), kw.pop('scenario', SCEN), years, **kw)
    return out, trace


class Agreement(unittest.TestCase):
    def compare(self, out, ref_kwargs, years=(1, 5, 20), amounts=AMOUNTS):
        for y in years:
            r = reference(SECS, amounts, y, **ref_kwargs)
            with self.subTest(years=y):
                self.assertAlmostEqual(out[y]['ending_portfolio_value'], r['end'], places=6)
                self.assertAlmostEqual(out[y]['annual_dividend_income'], r['income'], places=6)
                self.assertAlmostEqual(out[y]['inflation_adjusted_value'], r['real'], places=6)
                self.assertAlmostEqual(out[y]['estimated_capital_growth'], r['gain'], places=6)
                self.assertAlmostEqual(out[y]['dividends_generated'], r['div'], places=6)
                self.assertAlmostEqual(out[y]['regular_contributions'], r['reg'], places=6)
                self.assertAlmostEqual(out[y]['estimated_espp_discount_benefit'], r['ben'], places=6)
                self.assertLess(abs(out[y]['reconciliation_error']), 1e-6)
                self.assertLess(abs(out[y]['sector_reconciliation_error']), 1e-6)

    def test_security_specific_growth_with_negative_and_zero_rates(self):
        out, _ = run()
        self.compare(out, dict(espp=REF_ESPP))

    def test_reinvested_retained_and_withdrawn_distributions(self):
        for scenario, kwargs in ((dict(SCEN, reinvest_dividends=False), dict(reinvest=False, retain=True)),
                                 (dict(SCEN, reinvest_dividends=False, dividend_cash_policy='withdraw'), dict(reinvest=False, retain=False))):
            out, _ = run(scenario=scenario)
            self.compare(out, dict(espp=REF_ESPP, **kwargs))
        self.assertGreater(out[20]['dividends_withdrawn'], 0)
        self.assertEqual(out[20]['dividends_reinvested'], 0)

    def test_contribution_growth_and_inflation(self):
        out, _ = run(scenario=dict(SCEN, contribution_growth=.03, inflation=.04))
        self.compare(out, dict(espp=REF_ESPP, cgrowth=.03, infl=.04))

    def test_dividend_cut_suspension_and_recovery(self):
        for pct, dur, rec in ((.5, None, 0), (1.0, 2.0, 0), (.4, 1.0, 3.0), (1.0, 0.0, 2.0)):
            events = [dict(type='dividend_cut', tickers=['BBB', 'AAA'], pct=pct, start_year=1.0, duration_years=dur, recovery_years=rec)]
            ref_events = [dict(type='cut', t=['BBB', 'AAA'], pct=pct, start=26, dur=None if dur is None else int(dur * 26), rec=int(rec * 26))]
            out, _ = run(events=events)
            with self.subTest(pct=pct, dur=dur, rec=rec):
                self.compare(out, dict(espp=REF_ESPP, events=ref_events))

    def test_price_shock_with_and_without_recovery(self):
        for pct, rec in ((.3, 3.0), (.3, 0.0), (-.1, 0.0)):
            events = [dict(type='price_shock', tickers=['AAA', 'BBB', 'EMP'], pct=pct, start_year=2.0, duration_years=0.0, recovery_years=rec)]
            ref_events = [dict(type='shock', t=['AAA', 'BBB', 'EMP'], pct=pct, start=52, dur=0, rec=int(rec * 26))]
            out, _ = run(events=events)
            with self.subTest(pct=pct, rec=rec):
                self.compare(out, dict(espp=REF_ESPP, events=ref_events))

    def test_contribution_pause_and_zero_growth_window(self):
        events = [dict(type='contribution_pause', start_year=1.0, duration_years=.5), dict(type='zero_dividend_growth', start_year=0.0, duration_years=5.0)]
        ref_events = [dict(type='pause', start=26, dur=13), dict(type='zero_dividend_growth', start=0, dur=130)]
        out, _ = run(events=events)
        self.compare(out, dict(espp=REF_ESPP, events=ref_events))
        self.assertLess(out[5]['regular_contributions'], 5 * 26 * sum(AMOUNTS.values()))

    def test_espp_policies(self):
        cases = (dict(retain_pct=100.0), dict(retain_pct=0.0, proceeds='cash'), dict(retain_pct=40.0, proceeds='cash'), dict(retain_pct=0.0, proceeds='reinvest'),
                 dict(retain_pct=25.0, proceeds='reinvest', sell_hold_months=6))
        for policy in cases:
            out, _ = run(espp_policy=policy)
            ref = dict(espp=REF_ESPP, retain_pct=policy['retain_pct'], proceeds=policy.get('proceeds', 'cash'), hold_steps=int(round(policy.get('sell_hold_months', 0) * 26 / 12.0)))
            with self.subTest(policy=policy):
                self.compare(out, ref)
        sold, _ = run(espp_policy=dict(retain_pct=0.0, proceeds='cash'))
        kept, _ = run()
        self.assertLess(sold[20]['employer_exposure_pct'], kept[20]['employer_exposure_pct'])
        self.assertGreater(sold[20]['espp_sale_cash_retained'], 0)
        self.assertEqual(sold[20]['espp_sale_proceeds_reinvested'], 0)

    def test_stopping_espp_removes_employee_payroll_and_benefit(self):
        out, _ = E.simulate(SPECS, AMOUNTS, SCEN, (5,), espp=ESPP, espp_policy=dict(stop_after_years=0))
        none, _ = E.simulate(SPECS, AMOUNTS, SCEN, (5,), espp=None)
        self.assertEqual(out[5]['espp_employee_contributions'], 0.0)
        self.assertEqual(out[5]['estimated_espp_discount_benefit'], 0.0)
        self.assertAlmostEqual(out[5]['ending_portfolio_value'], none[5]['ending_portfolio_value'], places=9)

    def test_sale_costs_and_taxes_are_separate_and_reconcile(self):
        out, _ = run(espp_policy=dict(retain_pct=0.0, transaction_cost_pct=1.0, tax_pct_on_gain=20.0))
        self.assertGreater(out[20]['espp_sale_costs_and_taxes'], 0)
        self.assertLess(abs(out[20]['reconciliation_error']), 1e-6)
        free, _ = run(espp_policy=dict(retain_pct=0.0))
        self.assertAlmostEqual(free[20]['ending_portfolio_value'] - out[20]['ending_portfolio_value'], out[20]['espp_sale_costs_and_taxes'], delta=out[20]['espp_sale_costs_and_taxes'] * 0.2)

    def test_zero_share_employer_needs_its_own_yield_and_is_never_zero_by_default(self):
        out, _ = run()
        self.assertGreater(out[1]['income_by_ticker']['EMP'], 0)
        specs = {k: dict(v) for k, v in SPECS.items()}
        specs.pop('EMP')
        with self.assertRaises(E.ScenarioError):
            E.simulate(specs, AMOUNTS, SCEN, (1,), espp=ESPP)


class Metrics(unittest.TestCase):
    def test_total_return_conversion_never_double_counts(self):
        self.assertAlmostEqual(E.price_growth_from_total_return(.08, .03), .05)
        flat = {'A': dict(value=1000.0, income=30.0, asset_type='Stock', sector='X', cost=1000.0, price_growth=E.price_growth_from_total_return(.08, .03), dividend_growth=E.price_growth_from_total_return(.08, .03))}
        out, _ = E.simulate(flat, {}, dict(inflation=0.0, reinvest_dividends=True), (1,))
        self.assertAlmostEqual(out[1]['ending_portfolio_value'], 1000 * 1.08, delta=3.0)    # 3 % distribution + 5 % price = ~8 % total (26 reinvestments add ~2), not 11 %

    def test_return_excludes_deposits_and_yield_on_cost(self):
        out, _ = run(years=(10,))
        r = out[10]
        self.assertAlmostEqual(r['total_investment_return_excluding_deposits'], r['estimated_capital_growth'] + r['dividends_generated'])
        self.assertAlmostEqual(r['ending_portfolio_value'], r['starting_portfolio_value'] + r['total_employee_contributions'] + r['estimated_espp_discount_benefit'] + r['total_investment_return_excluding_deposits'], places=6)
        self.assertAlmostEqual(r['yield_on_cost_pct'], r['annual_dividend_income'] / r['cost_basis_total'] * 100, places=9)
        self.assertAlmostEqual(r['cost_basis_total'], 3500.0 + r['regular_contributions'] + r['espp_employee_contributions'] + r['dividends_reinvested'], places=6)

    def test_dividend_growth_excluding_new_contributions_uses_starting_lots_only(self):
        out, _ = E.simulate(SPECS, {}, dict(inflation=0.0, reinvest_dividends=False, dividend_cash_policy='retain'), (3,), espp=None)
        # no deposits, no reinvestment: the base lots keep their units, so income per unit follows the distribution growth exactly
        expected = sum(s['income'] * (1 + s['dividend_growth']) ** 3 for s in SPECS.values())
        self.assertAlmostEqual(out[3]['income_from_starting_holdings'], expected, places=6)
        grown, _ = run(years=(3,))
        self.assertGreater(grown[3]['annual_dividend_income'], grown[3]['income_from_starting_holdings'])

    def test_real_income_and_milestones(self):
        out, _ = run(years=(10, 20))
        self.assertAlmostEqual(out[10]['real_annual_dividend_income'], out[10]['annual_dividend_income'] / 1.025 ** 10, places=9)
        self.assertAlmostEqual(out[10]['real_monthly_dividend_income'] * 12, out[10]['real_annual_dividend_income'], places=9)
        reached = [v for v in out[20]['income_milestones_years'].values() if v]
        self.assertEqual(reached, sorted(reached))

    def test_top_three_income_sources_and_concentration(self):
        out, _ = run()
        r = out[5]
        self.assertEqual(len(r['top_income_sources']), 3)
        self.assertAlmostEqual(r['top3_income_pct'], sum(s['share_pct'] for s in r['top_income_sources']), places=9)
        self.assertAlmostEqual(sum(r['income_share_pct'].values()), 100.0, places=6)
        self.assertAlmostEqual(sum(r['weights_pct'].values()), 100.0 - r['asset_allocation_pct'].get('Cash and pending payroll', 0.0), places=6)


class Sectors(unittest.TestCase):
    def test_sector_reconciliation_look_through_unresolved_cash_and_employer(self):
        specs = {'FUND': dict(value=1000.0, income=30.0, asset_type='ETF', sector='Unclassified', cost=900.0, employer=False, price_growth=.04, dividend_growth=.03),
                 'NOWT': dict(value=500.0, income=10.0, asset_type='ETF', sector='Unclassified', cost=500.0, employer=False, price_growth=.04, dividend_growth=.03),
                 'STK': dict(value=800.0, income=20.0, asset_type='Stock', sector='Industrials', cost=700.0, employer=False, price_growth=.04, dividend_growth=.03),
                 'EMP': dict(value=0.0, income=0.0, asset_type='Stock', sector='Consumer Cyclical', cost=0.0, employer=True, price_growth=.04, dividend_growth=.03, **{'yield': .02})}
        weights = {'FUND': {'Technology': .6, 'Healthcare': .3}}                      # 10 % of FUND is unresolved
        out, _ = E.simulate(specs, {'STK': 25.0}, dict(inflation=.02, reinvest_dividends=False, dividend_cash_policy='retain'), (1, 10),
                            espp=dict(ticker='EMP', biweekly=40.0, discount_pct=10.0, months=6), fund_weights=weights)
        for year, r in out.items():
            self.assertLess(abs(r['sector_reconciliation_error']), 1e-6)
            sectors = r['sector_exposure_pct']
            self.assertIn('Unresolved fund exposure', sectors)
            self.assertGreater(sectors['Unresolved fund exposure'], 0)
            self.assertIn('Cash and pending payroll', sectors)
            self.assertIn('Consumer Cyclical', sectors)                                 # the employer counts in its real economic sector ...
            self.assertNotIn('Employer stock', sectors)                                 # ... never as a sector of its own
            self.assertGreater(r['employer_exposure_pct'], 0)                           # ... and stays separately identifiable
            self.assertAlmostEqual(sum(sectors.values()), 100.0, places=6)
        self.assertIn('Stock', out[10]['asset_allocation_pct'])                          # asset classification is a separate view

    def test_fund_without_provider_weights_is_unresolved_not_zero(self):
        specs = {'F': dict(value=100.0, income=1.0, asset_type='ETF', sector='Unclassified', cost=None, employer=False, price_growth=0.0, dividend_growth=0.0)}
        totals = E.sector_exposure({'F': 100.0}, specs, {})
        self.assertEqual(totals, {'Unresolved fund exposure': 100.0})


class Events(unittest.TestCase):
    def test_window_multiplier_shapes(self):
        self.assertEqual(E.window_multiplier(5, .5, 10, 4, 0), 1.0)
        self.assertEqual(E.window_multiplier(10, .5, 10, 4, 0), .5)
        self.assertEqual(E.window_multiplier(14, .5, 10, 4, 0), 1.0)                # a finite cut simply ends
        self.assertEqual(E.window_multiplier(99, .5, 10, None, 0), .5)             # a permanent cut never ends
        self.assertAlmostEqual(E.window_multiplier(16, .5, 10, 4, 4), .75)         # halfway through the recovery (it starts when the cut ends)
        self.assertEqual(E.window_multiplier(18, .5, 10, 4, 4), 1.0)
        self.assertEqual(E.window_multiplier(14, .5, 10, 4, 4), .5)               # full effect until the recovery begins

    def test_invalid_events_are_rejected(self):
        for bad in (dict(type='nope'), dict(type='dividend_cut', pct=1.5), dict(type='price_shock', pct=.1, start_year=-1), dict(type='contribution_pause')):
            with self.assertRaises(E.ScenarioError):
                E.normalize_event(bad)

    def test_stress_never_improves_income_when_only_cutting(self):
        base, _ = run()
        cut, _ = run(events=[dict(type='dividend_cut', tickers=None, pct=.3, start_year=0.5, duration_years=None)])
        for y in (1, 5, 20):
            self.assertLess(cut[y]['annual_dividend_income'], base[y]['annual_dividend_income'])


if __name__ == '__main__':
    unittest.main()
