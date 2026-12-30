"""v2.3.8 rc2 regression tests: defects found by the independent export audit of the five-strategy acceptance report.

Every test here reproduces the ORIGINAL defect first (the assertion fails on the rc1 code) and then pins the semantics independently: the expected values come from a small
ledger written in this file (it never imports the engine's threshold code), from closed-form arithmetic, or from identities between figures the engine tracks separately.
Matching two exports made by the same defective calculation is deliberately not used as evidence.  Synthetic values only; offline.
"""
import copy
import csv
import io
import json
import re
import unittest

import dividend_sustainability as DS
import lab_calc_cache as CC
import lab_comparison_presentation as CP
import lab_hypothetical as H
import lab_snapshot as SNAP
import scenario_engine as E
import strategy_lab_audit as A
import strategy_lab_presentation as P
import strategy_stress as X
import sustainability_evidence as SE
from tests.test_v236_engine import AMOUNTS, ESPP, SCEN
from tests.test_v238_lab import build, cached, final

PROV = dict(source='test', exported_at=None)


def csv_rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def exports(report):
    return P.lab_csv_files(report, dict(source='rc2 test', exported_at=SNAP.utc_now(), differences=[]))


# ----------------------------------------------------------------------------------------------------------------------
# 1. ESPP employer-concentration thresholds
# ----------------------------------------------------------------------------------------------------------------------
def ledger_exposure(years, price_growth, amounts, biweekly, discount, months, *, retain_all=True, start=None):
    """Independent period-by-period ledger of the employer share of total wealth (no dividends, other securities flat).  Returns the exposure (percent) after every pay period.

    Written from the plan rules only: regular dollars buy units each period; ESPP payroll accumulates and converts to employer shares at a discount every ``months``; a
    sell-all policy sells each lot in the period after its purchase and keeps the cash."""
    start = start or dict(AAA=1000.0, BBB=2000.0, CCC=500.0)
    units = dict(start)
    emp_units, cash, payroll, lots, bought = 0.0, 0.0, 0.0, [], 0
    out = []
    for k in range(1, years * 26 + 1):
        p = (1 + price_growth) ** (k / 26.0)
        for lot in lots:                                                   # scheduled sales happen before this period's deposits
            if not retain_all and not lot['sold'] and k >= lot['k'] + 0:
                cash += lot['u'] * p
                emp_units -= lot['u']
                lot['sold'] = True
        for t, a in amounts.items():
            units[t] += a
        payroll += biweekly
        due = int(k * 12 / (26 * months))
        if due > bought:
            if payroll:
                u = payroll / (1 - discount) / p
                lots.append(dict(u=u, k=k, sold=False))
                emp_units += u
                payroll = 0.0
            bought = due
        wealth = sum(units.values()) + emp_units * p + cash + payroll
        out.append(emp_units * p / wealth * 100.0)
    return out


def first_crossings(path, thresholds):
    return {X.threshold_key(t): next((i + 1 for i, v in enumerate(path) if v >= t), None) for t in thresholds}


SPECS_FLAT = {t: dict(value=v, income=0.0, asset_type='Stock', sector='X', cost=v, employer=False, price_growth=0.0, dividend_growth=0.0)
              for t, v in dict(AAA=1000.0, BBB=2000.0, CCC=500.0).items()}
SPECS_FLAT['EMP'] = dict(value=0.0, income=0.0, asset_type='Stock', sector='X', cost=0.0, employer=True, price_growth=0.04, dividend_growth=0.0, **{'yield': 0.0})
SCEN_FLAT = dict(inflation=.025, reinvest_dividends=True, dividend_cash_policy='retain', contribution_growth=0.0)
THRESHOLDS = (0.5, 1.0, 2.0, 3.0, 5.0)


class ThresholdKeys(unittest.TestCase):
    def test_original_defect_float_thresholds_never_matched_the_stored_keys(self):
        """rc1 looked a float threshold up as str(5.0) == '5.0' while the engine stored '5': every lookup missed and every cell said 'not reached'."""
        row = dict(employer_threshold_years={'5': 0.5, '10': 1.0, '12.5': 2.0}, employer_exposure_available=True)
        for t, expected in ((5.0, 0.5), (10.0, 1.0), (12.5, 2.0), (5, 0.5), ('10', 1.0)):
            self.assertEqual(X.threshold_outcome(row, t), ('reached', expected), t)
        self.assertEqual(CP.threshold_cell(row, 5.0), 'year 0.5')
        self.assertNotEqual(CP.threshold_cell(row, 10.0), 'not reached')
        self.assertEqual(X.threshold_key(5.0), '5')
        self.assertEqual(X.threshold_key(12.5), '12.5')

    def test_reached_not_reached_and_unavailable_are_three_different_answers(self):
        row = dict(employer_threshold_years={'5': 0.5, '25': None}, employer_exposure_available=True)
        self.assertEqual(X.threshold_outcome(row, 25.0), ('not_reached', None))
        self.assertEqual(CP.threshold_cell(row, 25.0), 'not reached')
        self.assertEqual(CP.threshold_cell(row, 25.0, 10), 'not reached within 10 years')
        self.assertEqual(X.threshold_outcome(row, 40.0), ('unavailable', None))         # a threshold the calculation never evaluated
        self.assertEqual(CP.threshold_cell(row, 40.0), 'unavailable')
        none = dict(employer_threshold_years={'5': None}, employer_exposure_available=False)       # no exposure path at all
        self.assertEqual(X.threshold_outcome(none, 5.0), ('unavailable', None))
        self.assertEqual(CP.threshold_cell(dict(), 5.0), 'unavailable')

    def test_a_crossing_beyond_the_row_horizon_is_not_reported_for_that_horizon(self):
        row = dict(employer_threshold_years={'5': 7.5}, employer_exposure_available=True)
        self.assertEqual(X.threshold_outcome(row, 5.0, 5), ('not_reached', None))
        self.assertEqual(X.threshold_outcome(row, 5.0, 10), ('reached', 7.5))
        self.assertEqual(X.threshold_outcome(row, 5.0, 7.5), ('reached', 7.5))


class ThresholdsAgainstAnIndependentLedger(unittest.TestCase):
    def check(self, retain_all, years=6):
        path = ledger_exposure(years, 0.04, AMOUNTS, ESPP['biweekly'], ESPP['discount_pct'] / 100.0, ESPP['months'], retain_all=retain_all)
        policy = None if retain_all else dict(retain_pct=0, sell_hold_months=0, proceeds='cash')
        out, trace = E.simulate(SPECS_FLAT, AMOUNTS, SCEN_FLAT, (years,), espp=ESPP, espp_policy=policy)
        steps = first_crossings(path, THRESHOLDS)
        reported = X.threshold_years(trace, THRESHOLDS)
        for t in THRESHOLDS:
            key = X.threshold_key(t)
            expected = None if steps[key] is None else steps[key] / 26.0
            self.assertEqual(reported[key], expected, 'threshold %s retain_all=%s' % (t, retain_all))
        for i in (25, 51, 103, years * 26 - 1):                            # the engine's step-by-step exposure path equals the independent ledger at sampled periods
            self.assertAlmostEqual(trace['employer_exposure_steps'][i], path[i], places=7)
        self.assertAlmostEqual(out[years]['employer_exposure_pct'], path[-1], places=7)       # and so does the snapshot figure (a different code path inside the engine)
        return path, reported

    def test_retain_all_first_crossings_match_the_ledger(self):
        path, reported = self.check(True)
        self.assertGreater(max(path), 3.0)
        self.assertIsNotNone(reported['2'])

    def test_sell_all_first_crossings_match_the_ledger(self):
        path, reported = self.check(False)
        self.assertEqual(reported['5'], 13 / 26.0)              # the first lot is owned for one pay period before its scheduled sale: that is a crossing, and it stays reported
        self.assertLess(min(path[13:]), 5.0)                    # although exposure then falls back below the threshold

    def test_a_threshold_crossed_earlier_stays_reported_after_exposure_declines(self):
        """Exposure rises above 5 percent then falls (the employer price drops): the first crossing is still reported, with the peak, and 'ending exposure' does not erase it."""
        path = [1.0, 3.0, 6.0, 9.0, 4.0, 2.0]
        trace = dict(employer_exposure_steps=path)
        summary = X.threshold_summary(trace, (5.0, 10.0))
        self.assertEqual(summary['years']['5'], 3 / E.PERIODS)
        self.assertIsNone(summary['years']['10'])
        self.assertEqual((summary['peak_pct'], summary['peak_year']), (9.0, 4 / E.PERIODS))
        self.assertTrue(summary['available'])
        row = dict(employer_threshold_years=summary['years'], employer_exposure_available=True)
        self.assertEqual(X.threshold_outcome(row, 5.0)[0], 'reached')         # although the last value of the path (2.0) is below 5
        self.assertEqual(X.threshold_summary(dict(), (5.0,))['available'], False)


class NeverOwned(unittest.TestCase):
    def test_a_path_without_employer_stock_has_no_peak_year_and_says_never_owned(self):
        summary = X.threshold_summary(dict(employer_exposure_steps=[0.0] * 52), (5.0,))
        self.assertTrue(summary['available'])
        self.assertEqual((summary['peak_pct'], summary['peak_year']), (0.0, None))
        self.assertIsNone(summary['years']['5'])
        block = dict(thresholds=[5.0], rows=[dict(label='Stop ESPP', employer_threshold_years=summary['years'], employer_exposure_available=True, employer_peak_exposure_pct=0.0, employer_peak_exposure_year=None)])
        text = CP.espp_threshold_markdown(dict(espp_by_strategy=dict(A=dict(evidence_based=block, selected_lens='evidence_based'))), 'A')
        self.assertIn('never owned', text)
        self.assertIn('not reached', text)


class ThresholdsEndToEnd(unittest.TestCase):
    def setUp(self):
        _, self.report = cached('five')
        self.files = exports(self.report)

    def blocks(self):
        for k, espp in self.report['espp_by_strategy'].items():
            for lens, block in espp.items():
                if isinstance(block, dict) and 'rows' in block:
                    yield k, lens, block

    def test_no_impossible_combination_in_any_row_horizon_or_threshold(self):
        """Ending exposure at or above a threshold means that threshold WAS reached by that horizon; a peak below a threshold means it was never reached; years never decrease."""
        checked = 0
        for k, lens, block in self.blocks():
            for r in block['rows']:
                years = [r['employer_threshold_years'][X.threshold_key(t)] for t in block['thresholds']]
                reached = [y for y in years if y is not None]
                self.assertEqual(reached, sorted(reached), (k, lens, r['key']))                      # a higher threshold is never crossed before a lower one
                if r['employer_peak_exposure_pct'] is not None:
                    self.assertGreaterEqual(r['employer_peak_exposure_pct'] + 1e-9, max(x['employer_exposure_pct'] or 0 for x in r['horizons'].values()))
                for t, y in zip(block['thresholds'], years):
                    if y is None:
                        self.assertLess(r['employer_peak_exposure_pct'] or 0, t + 1e-9, (k, lens, r['key'], t))
                    for h, x in r['horizons'].items():
                        h = int(h)
                        status, year = X.threshold_outcome(r, t, h)
                        if (x['employer_exposure_pct'] or 0) >= t:
                            self.assertEqual(status, 'reached', (k, lens, r['key'], t, h))
                            self.assertLessEqual(year, h)
                        checked += 1
        self.assertGreater(checked, 100)

    def test_csv_markdown_and_json_agree_and_nothing_says_not_reached_for_a_reached_threshold(self):
        rows = csv_rows(self.files['espp_by_strategy.csv'])
        self.assertTrue(rows)
        seen_reached = 0
        for r in rows:
            block = self.report['espp_by_strategy'][r['strategy']]
            lens = [x for x in block if isinstance(block[x], dict) and 'rows' in block[x] and P.METHOD_LABELS.get(x, x) == r['assumption_set']][0]
            row = [x for x in block[lens]['rows'] if x['key'] == r['espp_strategy_key']][0]
            h = int(r['horizon_years'])
            cells = dict(part.split(': ', 1) for part in r['employer_threshold_years'].split('; '))
            for t in block[lens]['thresholds']:
                status, year = X.threshold_outcome(row, t, h)
                expected = ('year %s' % ('%.2f' % year).rstrip('0').rstrip('.')) if status == 'reached' else 'not reached within %d years' % h
                self.assertEqual(cells['%g%%' % t], expected)
                seen_reached += status == 'reached'
        self.assertGreater(seen_reached, 0, 'the fixture must contain at least one reached threshold, otherwise this test proves nothing')
        markdown = CP.espp_by_strategy_markdown(self.report, None, 10, banner=False)
        self.assertRegex(markdown, r'year \d')
        self.assertIn('Peak employer exposure', markdown)
        self.assertEqual(json.loads(json.dumps(self.report['espp_by_strategy'], default=str))['A']['evidence_based']['rows'][0]['employer_threshold_years'],
                         self.report['espp_by_strategy']['A']['evidence_based']['rows'][0]['employer_threshold_years'])

    def test_the_ending_exposure_column_and_the_thresholds_are_consistent_in_the_csv(self):
        for r in csv_rows(self.files['espp_by_strategy.csv']):
            exposure = float(r['employer_exposure_pct'] or 0)
            for part in r['employer_threshold_years'].split('; '):
                label, text = part.split(': ', 1)
                if exposure >= float(label.rstrip('%')) - 1e-9:
                    self.assertTrue(text.startswith('year'), (r['strategy'], r['espp_strategy_key'], r['horizon_years'], part, exposure))


# ----------------------------------------------------------------------------------------------------------------------
# 2. Expense-ratio units
# ----------------------------------------------------------------------------------------------------------------------
class ExpenseRatioUnits(unittest.TestCase):
    def test_one_canonical_unit_and_one_conversion(self):
        self.assertEqual(H.EXPENSE_RATIO_UNIT, 'fraction')
        self.assertAlmostEqual(H.expense_ratio_percent(0.0003), 0.03)
        self.assertEqual(H.expense_ratio_text(0.0003), '0.03%')
        self.assertEqual(H.expense_ratio_text(0.0004), '0.04%')
        self.assertEqual(H.expense_ratio_text(0.0075), '0.75%')
        self.assertEqual(H.expense_ratio_text(0.0), '0.00%')
        self.assertEqual(H.expense_ratio_text(None), 'Unavailable')
        self.assertIsNone(H.expense_ratio_percent(None))
        self.assertNotEqual(H.expense_ratio_text(0.0003), '3.00%')           # the rc1 narrative multiplied a value that was ALREADY in percent

    def test_provider_percent_becomes_the_stored_fraction_exactly_once(self):
        """Yahoo netExpenseRatio is in percent (0.03 = 0.03%); annualReportExpenseRatio is already a fraction.  Both end as the same stored fraction."""
        import types
        from nicegui_app.services import yahoo
        for info, stored in (({'netExpenseRatio': 0.03}, 0.0003), ({'netExpenseRatio': 0.75}, 0.0075), ({'annualReportExpenseRatio': 0.0003}, 0.0003), ({'annualReportExpenseRatio': 0.0075}, 0.0075)):
            proxy = types.SimpleNamespace(info=dict(info, quoteType='ETF', longName='X'), funds_data=types.SimpleNamespace(sector_weightings={}))
            original = yahoo.yf.Ticker
            yahoo.yf.Ticker = lambda ticker, proxy=proxy: proxy
            try:
                profile = yahoo.ticker_profile('ZZZ')
            finally:
                yahoo.yf.Ticker = original
            self.assertAlmostEqual(profile['expense_ratio'], stored, places=12, msg=str(info))

    def test_exports_name_the_unit_and_agree_with_the_table(self):
        registry = H.register(H.defaults(), dict(ticker='VTI', name='Synthetic Total Market', asset_type='ETF', price=100.0, annual_distribution_per_share=1.2, expense_ratio=0.0003,
                                                 expense_ratio_unit='fraction', provenance='owner_entered', fund_sector_weights={'technology': .3}))
        registry = H.register(registry, dict(ticker='VIG', name='Synthetic Dividend Growth', asset_type='ETF', price=100.0, annual_distribution_per_share=1.5, expense_ratio=0.0004,
                                             provenance='owner_entered', fund_sector_weights={'technology': .2}))
        custom = [dict(key='D', name='Broad', description='', amounts=dict(AAA=20.0, VTI=80.0)), dict(key='E', name='Growth', description='', amounts=dict(AAA=20.0, VIG=80.0))]
        _, report = build(custom=custom, hypothetical=registry)
        files = exports(report)
        rows = {r['ticker']: r for r in csv_rows(files['hypothetical_securities.csv'])}
        self.assertIn('expense_ratio_fraction', rows['VTI'])
        self.assertEqual(float(rows['VTI']['expense_ratio_fraction']), 0.0003)
        self.assertAlmostEqual(float(rows['VTI']['expense_ratio_percent']), 0.03)
        self.assertAlmostEqual(float(rows['VIG']['expense_ratio_percent']), 0.04)
        table = CP.hypothetical_markdown(report)
        self.assertIn('0.03%', table)
        self.assertIn('0.04%', table)
        self.assertNotIn('3.00%', table)
        self.assertNotIn('4.00%', table)

    def test_the_calculation_never_reads_the_expense_ratio(self):
        """Presentation only: fund costs are already inside the historical prices and total returns the projections are built from, so subtracting them again would double count."""
        a = H.register(H.defaults(), dict(ticker='VTX', name='F', asset_type='ETF', price=100.0, annual_distribution_per_share=1.5, expense_ratio=0.0003, provenance='owner_entered'))
        b = H.register(H.defaults(), dict(ticker='VTX', name='F', asset_type='ETF', price=100.0, annual_distribution_per_share=1.5, expense_ratio=0.0150, provenance='owner_entered'))
        custom = [dict(key='D', name='Fund', description='', amounts=dict(AAA=20.0, VTX=80.0))]
        _, ra = build(custom=custom, hypothetical=a)
        _, rb = build(custom=custom, hypothetical=b)
        for h in (5, 20):
            self.assertEqual(final(ra, 'D', h)['ending_portfolio_value'], final(rb, 'D', h)['ending_portfolio_value'])
            self.assertEqual(final(ra, 'D', h)['annual_dividend_income'], final(rb, 'D', h)['annual_dividend_income'])


# ----------------------------------------------------------------------------------------------------------------------
# 3 and 4. Clocks and fingerprints
# ----------------------------------------------------------------------------------------------------------------------
class SnapshotClocks(unittest.TestCase):
    def test_inputs_are_captured_before_the_calculation_finishes(self):
        _, report = cached('five')
        d = SNAP.describe(report)
        self.assertLessEqual(d['inputs_captured_at'], d['calculated_at'])             # ISO-8601 UTC strings of equal length sort chronologically

    def test_an_export_that_predates_its_calculation_is_reported_never_rewritten(self):
        _, report = cached('five')
        d = SNAP.describe(report)
        early = '2000-01-01T00:00:00Z'
        rows = dict(SNAP.snapshot_rows(report, source='test', exported_at=early))
        self.assertEqual(rows['exported_at_utc'], early)                         # not corrected to satisfy the check
        self.assertIn('exported_at_utc precedes calculated_at_utc', rows['timestamp_check'])
        ok = dict(SNAP.snapshot_rows(report, source='test', exported_at=SNAP.utc_now()))
        self.assertEqual(ok['timestamp_check'], 'consistent')
        self.assertIn('timestamp inconsistency', SNAP.provenance_markdown(report, source='t', exported_at=early).lower())
        self.assertEqual(SNAP.timestamp_problem(d['calculated_at'], d['inputs_captured_at'], SNAP.utc_now()), '')
        self.assertIn('calculated_at_utc precedes inputs_captured_at_utc', SNAP.timestamp_problem('2026-01-01T00:00:00Z', '2026-01-02T00:00:00Z', '2026-01-03T00:00:00Z'))

    def test_the_four_clocks_are_described_apart_in_every_export(self):
        _, report = cached('five')
        rows = dict(SNAP.snapshot_rows(report, source='test', exported_at=SNAP.utc_now()))
        for key in ('calculated_at_utc', 'inputs_captured_at_utc', 'exported_at_utc', 'market_evidence_cutoff', 'clock_note', 'fingerprint_note'):
            self.assertIn(key, rows)
        self.assertIn('never earlier than the calculation', rows['clock_note'])
        self.assertIn('not a calendar date', rows['clock_note'])
        markdown = SNAP.provenance_markdown(report, source='test', exported_at=SNAP.utc_now())
        self.assertIn('Exported ', markdown)

    def test_production_exports_use_the_real_clock(self):
        with open('nicegui_app/main.py', encoding='utf-8') as handle:
            source = handle.read()
        self.assertIn('exported_at=SNAP.utc_now()', source)
        self.assertNotRegex(source, r"exported_at\s*=\s*['\"]\d{4}-")


class Fingerprints(unittest.TestCase):
    def test_input_and_calculation_fingerprints_are_different_by_design(self):
        _, report = cached('five')
        d = SNAP.describe(report)
        self.assertNotEqual(d['input_fingerprint'], d['calculation_fingerprint'])
        self.assertEqual(len(d['input_fingerprint']), 16)
        self.assertEqual(len(d['calculation_fingerprint']), 16)

    def test_one_set_of_inputs_gives_one_input_fingerprint_and_a_calculation_fingerprint_per_selection(self):
        _, report = cached('five')
        other = copy.deepcopy(report)
        other['selection'] = dict(other['selection'], scenario='Optimistic' if other['selection']['scenario'] != 'Optimistic' else 'Conservative')
        a, b = SNAP.describe(report), SNAP.describe(other)
        self.assertEqual(a['input_fingerprint'], b['input_fingerprint'])
        self.assertNotEqual(a['calculation_fingerprint'], b['calculation_fingerprint'])

    def test_timestamps_are_excluded_from_both_fingerprints(self):
        _, report = cached('five')
        later = copy.deepcopy(report)
        later['selection'] = dict(later['selection'], calculated_at='2099-01-01T00:00:00Z')
        later['snapshot'] = dict(later['snapshot'], captured_at='2099-01-01T00:00:00Z')
        self.assertEqual(SNAP.describe(report)['calculation_fingerprint'], SNAP.describe(later)['calculation_fingerprint'])
        self.assertEqual(SNAP.describe(report)['input_fingerprint'], SNAP.describe(later)['input_fingerprint'])

    def test_every_export_explains_both_fingerprints(self):
        _, report = cached('five')
        files = exports(report)
        rows = dict(csv_rows_kv(files['calculation_snapshot.csv']))
        self.assertIn('INPUT fingerprint', rows['fingerprint_note'])
        self.assertIn('CALCULATION fingerprint', rows['fingerprint_note'])
        self.assertIn('excludes', rows['fingerprint_note'])
        self.assertIn('INPUT fingerprint', SNAP.provenance_markdown(report, source='t', exported_at=SNAP.utc_now()))
        self.assertIn('calculation fingerprint', P.snapshot_line(report))


def csv_rows_kv(text):
    return [(r['item'], r['value']) for r in csv_rows(text)]


# ----------------------------------------------------------------------------------------------------------------------
# 5 and 6. Contribution reconciliation and employer exposure
# ----------------------------------------------------------------------------------------------------------------------
class Reconciliation(unittest.TestCase):
    def setUp(self):
        _, self.report = cached('five')
        self.block = self.report['holding_reconciliation']['evidence_based']

    def test_the_bridge_closes_for_every_strategy_and_horizon(self):
        self.assertTrue(self.block['bridge'])
        for r in self.block['bridge']:
            for check in ('employee_contributions_check', 'wealth_bridge_error', 'composition_error', 'distribution_error'):
                self.assertAlmostEqual(r[check], 0.0, places=6, msg=(r['strategy'], r['years'], check))
            self.assertAlmostEqual(r['total_employee_contributions'], r['regular_contributions'] + r['espp_employee_payroll'], places=6)

    def test_original_defect_the_per_security_column_now_bridges_to_total_employee_contributions(self):
        """rc1: employee_contributions_cumulative summed to the REGULAR deposits only and the employer row showed 0 although ESPP payroll bought its shares."""
        for strategy in 'ABC':
            for years in self.block['years']:
                rows = [r for r in self.block['rows'] if r['strategy'] == strategy and r['years'] == years]
                bridge = [r for r in self.block['bridge'] if r['strategy'] == strategy and r['years'] == years][0]
                self.assertAlmostEqual(sum(r['regular_contributions'] for r in rows), bridge['regular_contributions'], places=6)
                self.assertAlmostEqual(sum(r['espp_employee_payroll'] for r in rows), bridge['espp_employee_payroll'] - bridge['pending_espp_payroll_cash'], places=6)
                self.assertAlmostEqual(sum(r['employee_contributions'] for r in rows) + bridge['pending_espp_payroll_cash'], bridge['total_employee_contributions'], places=6)
                employer = [r for r in rows if r['espp_employee_payroll'] > 0]
                self.assertEqual(len(employer), 1)                           # the payroll lives in the employer row only
                self.assertGreater(employer[0]['employee_contributions'], employer[0]['regular_contributions'])

    def test_the_discount_benefit_is_never_counted_as_an_employee_contribution(self):
        for r in self.block['bridge']:
            self.assertGreater(r['espp_discount_benefit'], 0)
            self.assertAlmostEqual(r['total_employee_contributions'], r['regular_contributions'] + r['espp_employee_payroll'], places=6)
            self.assertAlmostEqual(r['espp_purchases_at_market_value'] - r['espp_purchases_at_employee_cost'], r['espp_discount_benefit'], places=6)

    def test_every_security_ledger_closes(self):
        """value = start + regular + ESPP purchases at market + sale proceeds reinvested in + reinvested distributions - sales out + capital appreciation, per security."""
        for r in self.block['rows']:
            self.assertAlmostEqual(r['ledger_error'], 0.0, places=6, msg=(r['strategy'], r['years'], r['ticker']))

    def test_closed_form_totals(self):
        """Independent of the engine's own totals: deposits are plain arithmetic (26 pay periods a year, no contribution growth) and the bridge row restates them exactly."""
        for years in (1, 5, 20):
            out, _ = E.simulate(SPECS_FLAT_NO_EMP, AMOUNTS, SCEN_FLAT, (years,), espp=ESPP)
            row = A.projection_bridge_row('Z', years, out[years])
            self.assertAlmostEqual(row['regular_contributions'], sum(AMOUNTS.values()) * 26 * years, places=6)
            self.assertAlmostEqual(row['espp_employee_payroll'], ESPP['biweekly'] * 26 * years, places=6)
            self.assertAlmostEqual(row['total_employee_contributions'], (sum(AMOUNTS.values()) + ESPP['biweekly']) * 26 * years, places=6)
            self.assertAlmostEqual(row['espp_discount_benefit'], (ESPP['biweekly'] * 26 * years - row['pending_espp_payroll_cash']) * (0.15 / 0.85), places=6)
            self.assertAlmostEqual(row['wealth_bridge_error'], 0.0, places=6)

    def test_exports_carry_the_bridge_and_the_split_columns(self):
        files = exports(self.report)
        bridge = csv_rows(files['projection_bridge.csv'])
        self.assertEqual(len(bridge), len(self.block['bridge']))
        for column in ('regular_contributions', 'espp_employee_payroll', 'total_employee_contributions', 'espp_discount_benefit', 'pending_espp_payroll_cash', 'retained_cash',
                       'espp_purchases_at_employee_cost', 'espp_sales_gross', 'distributions_reinvested', 'distributions_withdrawn', 'capital_appreciation', 'invested_value', 'total_wealth'):
            self.assertIn(column, bridge[0])
        header = list(csv_rows(files['holding_reconciliation.csv'])[0])
        self.assertIn('regular_contributions_cumulative', header)
        self.assertIn('espp_employee_payroll_cumulative', header)
        self.assertNotIn('employee_contributions_cumulative', header)            # the ambiguous rc1 name is gone
        markdown = P.holding_reconciliation_markdown(self.report, 'evidence_based', 'A', banner=False)
        self.assertIn('Projection bridge', markdown)
        self.assertIn('never counted as a contribution', markdown)


class EmployerAccountingEveryRow(unittest.TestCase):
    """Every ESPP comparison row, lens, strategy, treatment and horizon of a five-strategy report, and the exports built from it."""

    def setUp(self):
        _, self.report = cached('five')
        self.files = exports(self.report)

    def rows(self):
        for k, espp in self.report['espp_by_strategy'].items():
            for lens, block in espp.items():
                if isinstance(block, dict) and 'rows' in block:
                    for r in block['rows']:
                        for h, x in r['horizons'].items():
                            yield k, lens, r, int(h), x

    def test_scheduled_sale_value_is_consistent_for_every_row(self):
        count = 0
        for k, lens, r, h, x in self.rows():
            ctx = (k, lens, r['key'], h)
            retain = (r['policy'] or {}).get('retain_pct', 100.0)
            self.assertLessEqual(x['employer_value_scheduled_for_sale'], x['employer_owned_value'] + 1e-6, ctx)
            self.assertLessEqual(x['employer_value_scheduled_for_sale'], x['employer_lot_value_awaiting_disposition'] + 1e-9, ctx)
            self.assertAlmostEqual(x['employer_value_retained'] + x['employer_value_scheduled_for_sale'], x['employer_owned_value'], places=6, msg=ctx)
            self.assertAlmostEqual(x['employer_value_scheduled_for_sale'], x['employer_lot_value_awaiting_disposition'] * (1 - retain / 100.0), places=6, msg=ctx)
            if retain >= 100:
                self.assertEqual(x['employer_value_scheduled_for_sale'], 0.0, ctx)                # retain-all (and every stop policy): nothing is scheduled
                self.assertEqual(x['employer_lot_value_awaiting_disposition'], 0.0, ctx)
                self.assertEqual(x['espp_sale_proceeds_gross'], 0.0, ctx)
            if not r['participates']:
                self.assertEqual(x['employer_owned_value'], 0.0, ctx)
            self.assertAlmostEqual(x['employer_exposure_pct'], x['employer_owned_value'] / x['ending_portfolio_value'] * 100 if x['employer_owned_value'] else 0.0, places=7, msg=ctx)   # pending payroll is not in the numerator
            self.assertAlmostEqual(x['employer_economic_exposure_pct'], (x['employer_owned_value'] + x['pending_espp_payroll']) / x['ending_portfolio_value'] * 100, places=7, msg=ctx)
            count += 1
        self.assertGreater(count, 50)

    def test_csv_columns_agree_with_the_json_for_every_row(self):
        rows = csv_rows(self.files['espp_by_strategy.csv'])
        self.assertNotIn('employer_value_in_lots_awaiting_scheduled_sale', rows[0])
        by = {}
        for k, lens, r, h, x in self.rows():
            by[(k, P.METHOD_LABELS.get(lens, lens), r['key'], h)] = x
        self.assertEqual(len(rows), len(by))
        for c in rows:
            x = by[(c['strategy'], c['assumption_set'], c['espp_strategy_key'], int(c['horizon_years']))]
            for column, key in (('employer_owned_value', 'employer_owned_value'), ('employer_value_retained_not_scheduled_for_sale', 'employer_value_retained'),
                                ('employer_lot_value_awaiting_disposition', 'employer_lot_value_awaiting_disposition'), ('employer_value_scheduled_for_sale', 'employer_value_scheduled_for_sale'),
                                ('employer_shares_sold_gross_proceeds', 'espp_sale_proceeds_gross'), ('sale_proceeds_retained_as_cash', 'espp_sale_cash_retained'),
                                ('sale_proceeds_reinvested', 'espp_sale_proceeds_reinvested'), ('pending_payroll_cash_not_owned_stock', 'pending_espp_payroll')):
                self.assertAlmostEqual(float(c[column] or 0), x[key], places=6, msg=(c['strategy'], c['espp_strategy_key'], column))

    def test_markdown_defines_the_fields_and_json_round_trips(self):
        text = CP.espp_by_strategy_markdown(self.report, None, 10, banner=False)
        self.assertIn('scheduled for sale = the part of those lots the policy will sell (0 for retain-all', text)
        again = json.loads(json.dumps(self.report['espp_by_strategy'], default=str))
        row = again['A']['evidence_based']['rows'][0]['horizons']['10' if '10' in again['A']['evidence_based']['rows'][0]['horizons'] else 10]
        self.assertEqual(row['employer_value_scheduled_for_sale'], 0.0)                         # first row is retain-all


class EmployerExposure(unittest.TestCase):
    def run_policy(self, years, **policy):
        out, trace = E.simulate(SPECS_FLAT, AMOUNTS, SCEN_FLAT, (years,), espp=ESPP, espp_policy=dict(policy))
        return out[years], trace

    def test_pending_payroll_cash_is_not_owned_employer_stock(self):
        # 20 pay periods = 10 months: the purchases at period 13 happened, payroll since then (7 periods) is cash awaiting the next purchase
        out, _ = E.simulate(SPECS_FLAT, AMOUNTS, SCEN_FLAT, (1,), espp=dict(ESPP, months=5), espp_policy=dict(retain_pct=100))       # purchases every 5 months: payroll since the last purchase is cash
        snap = out[1]
        self.assertGreater(snap['pending_espp_payroll'], 0)
        owned = snap['employer_owned_value']
        self.assertAlmostEqual(snap['employer_exposure_pct'], owned / snap['ending_portfolio_value'] * 100, places=9)           # payroll cash is NOT in the numerator
        self.assertAlmostEqual(snap['employer_economic_exposure_pct'], (owned + snap['pending_espp_payroll']) / snap['ending_portfolio_value'] * 100, places=9)
        self.assertGreater(snap['employer_economic_exposure_pct'], snap['employer_exposure_pct'])

    def test_a_sell_all_policy_owns_only_the_lot_bought_in_the_final_period(self):
        """Original question: why does 'sell all' still show employer exposure?  Because the lot bought in the LAST period has not reached its scheduled sale yet (sales happen the next
        period).  It is stock actually owned, bought with that period's payroll, and equals exactly one purchase at the end price."""
        snap, trace = self.run_policy(2, retain_pct=0, sell_hold_months=0, proceeds='cash')
        self.assertGreater(snap['employer_owned_value'], 0)
        self.assertAlmostEqual(snap['employer_owned_value'], snap['employer_lot_value_awaiting_disposition'], places=9)           # all of it is the lot awaiting its scheduled sale, none is the starting position
        purchase = ESPP['biweekly'] * 13 / (1 - ESPP['discount_pct'] / 100.0)          # six months (13 pay periods) of payroll converted at the discount, valued at the purchase price
        self.assertAlmostEqual(snap['employer_lot_value_awaiting_disposition'], purchase, places=6)
        self.assertAlmostEqual(snap['employer_value_scheduled_for_sale'], purchase, places=6)          # retain 0%: the whole lot is scheduled
        self.assertAlmostEqual(snap['employer_value_retained'], 0.0, places=9)
        retain, _ = self.run_policy(2, retain_pct=100)
        self.assertGreater(retain['employer_owned_value'], snap['employer_owned_value'])           # retaining keeps every earlier lot as well

    def test_retain_all_has_no_scheduled_sale_at_all(self):
        """rc2 defect: the 'awaiting scheduled sale' field equalled the whole position under retain-all, because it counted every lot whose sold flag was unset (the flag is only set when a
        scheduled sale RUNS).  With no sale scheduled the value scheduled for sale and the lots awaiting disposition are zero and the whole position is retained."""
        snap, _ = self.run_policy(2, retain_pct=100)
        self.assertGreater(snap['employer_owned_value'], 0)
        self.assertEqual(snap['employer_value_scheduled_for_sale'], 0.0)
        self.assertEqual(snap['employer_lot_value_awaiting_disposition'], 0.0)
        self.assertAlmostEqual(snap['employer_value_retained'], snap['employer_owned_value'], places=9)
        self.assertEqual(snap['espp_sale_proceeds_gross'], 0.0)

    def test_partial_retention_separates_the_lot_from_the_part_scheduled_for_sale(self):
        """Retain 50%: only the lot bought in the final period is awaiting its sale; half of it is scheduled for sale and half will be kept.  Earlier lots have already been sold (half) and
        the retained halves are owned.  Expected values come from a ledger written here."""
        snap, _ = self.run_policy(2, retain_pct=50, sell_hold_months=0, proceeds='cash')
        price = lambda k: (1 + 0.04) ** (k / 26.0)
        lot = lambda k: ESPP['biweekly'] * 13 / (1 - ESPP['discount_pct'] / 100.0) / price(k)          # units bought at period k
        last = lot(52) * price(52)
        earlier_kept = 0.5 * sum(lot(k) for k in (13, 26, 39)) * price(52)
        self.assertAlmostEqual(snap['employer_lot_value_awaiting_disposition'], last, places=6)
        self.assertAlmostEqual(snap['employer_value_scheduled_for_sale'], 0.5 * last, places=6)
        self.assertAlmostEqual(snap['employer_owned_value'], earlier_kept + last, places=6)
        self.assertAlmostEqual(snap['employer_value_retained'], earlier_kept + 0.5 * last, places=6)
        sold = 0.5 * sum(lot(k) * price(k + 1) for k in (13, 26, 39))                            # each earlier lot sold half, in the period after its purchase
        self.assertAlmostEqual(snap['espp_sale_proceeds_gross'], sold, places=6)
        self.assertAlmostEqual(snap['espp_sale_cash_retained'], sold, places=6)                 # proceeds kept as cash (no costs in the fixture)
        self.assertLess(snap['employer_value_scheduled_for_sale'], snap['employer_lot_value_awaiting_disposition'])

    def test_pending_payroll_is_never_part_of_owned_or_scheduled_stock(self):
        out, _ = E.simulate(SPECS_FLAT, AMOUNTS, SCEN_FLAT, (1,), espp=dict(ESPP, months=5), espp_policy=dict(retain_pct=50))
        snap = out[1]
        self.assertGreater(snap['pending_espp_payroll'], 0)
        self.assertEqual(snap['employer_pending_purchase_cash'], snap['pending_espp_payroll'])
        self.assertLessEqual(snap['employer_value_scheduled_for_sale'], snap['employer_owned_value'])
        self.assertAlmostEqual(snap['employer_exposure_pct'], snap['employer_owned_value'] / snap['ending_portfolio_value'] * 100, places=9)

    def test_stop_espp_has_no_employer_stock_at_all(self):
        snap, trace = self.run_policy(2, retain_pct=100, stop_after_years=0)
        self.assertEqual(snap['employer_owned_value'], 0.0)
        self.assertEqual(snap['employer_exposure_pct'], 0.0)
        self.assertEqual(max(trace['employer_exposure_steps']), 0.0)

    def test_the_exposure_split_is_in_the_exports(self):
        _, report = cached('five')
        files = exports(report)
        rows = csv_rows(files['espp_by_strategy.csv'])
        self.assertIn('peak_employer_exposure_pct_all_horizons', rows[0])
        sell_all = [r for r in rows if r['espp_strategy_key'] == 'sell_all_cash']
        self.assertTrue(sell_all)
        markdown = CP.espp_by_strategy_markdown(report, None, 10, banner=False)
        self.assertIn('Peak employer exposure', markdown)


# ----------------------------------------------------------------------------------------------------------------------
# 7. Evidence vocabulary and the dividend-sustainability limitation
# ----------------------------------------------------------------------------------------------------------------------
class EvidenceVocabulary(unittest.TestCase):
    def test_no_label_claims_independent_verification_and_the_authenticated_class_is_never_assigned(self):
        text = ' '.join(list(SE.CLASS_LABELS.values()) + list(SE.STATUS_LABELS.values())).lower()
        self.assertNotIn('independently verified', text)
        self.assertNotIn('verified issuer', text)
        self.assertIn('second-party review recorded', text)
        self.assertNotIn(SE.INDEPENDENTLY_AUTHENTICATED, SE.EVIDENCE_CLASSES)
        self.assertIn('never assigned', SE.CLASS_LABELS[SE.INDEPENDENTLY_AUTHENTICATED])
        self.assertIn('cannot authenticate', SE.AUTHENTICATION_LIMIT)

    def entry(self, **extra):
        e = dict(id='SE-000001', security='AAA', metric='affo_per_share', value=2.0, unit='usd', reporting_period='FY2025', source='Issuer 10-K', source_ref='https://example.com/10k.pdf',
                 entered_on='2026-01-02', provenance='issuer_document', verification_status='owner_entered', entered_by='owner')
        e.update(extra)
        return e

    def test_every_status_and_record_combination_stays_below_independently_authenticated(self):
        statuses = (SE.OWNER_ENTERED_STATUS, SE.ATTESTED, SE.VERIFIED, SE.REJECTED, SE.SUPERSEDED, 'garbage')
        records = (None, {}, dict(kind='owner_attestation', second_party=False, attested_by='owner'),
                   dict(kind='second_party_review', second_party=True, reviewer='Pat Reviewer', method='compared_to_issuer_filing', verified_on='2026-02-01', document_sha256='a' * 64),
                   dict(second_party=True, reviewer='x', method='nonsense', document_sha256='short'), dict(independent=True, reviewer='Pat Reviewer'))
        seen = set()
        for status in statuses:
            for record in records:
                for provenance in ('issuer_document', 'provider', 'owner_calculation', 'other'):
                    entry = self.entry(verification_status=status, provenance=provenance, **({'verification': record} if record is not None else {}))
                    seen.add(SE.entry_class(entry))
        self.assertNotIn(SE.INDEPENDENTLY_AUTHENTICATED, seen)
        self.assertLessEqual(seen, set(SE.EVIDENCE_CLASSES))

    def test_the_old_independent_flag_alone_cannot_create_a_recorded_review(self):
        legacy = self.entry(verification_status=SE.VERIFIED, verification=dict(independent=True, reviewer='Pat Reviewer', method='compared_to_issuer_filing', verified_on='2026-02-01', document_sha256='a' * 64))
        self.assertEqual(SE.entry_class(legacy), SE.OWNER_ATTESTED)          # a hand-edited or legacy record is downgraded
        full = self.entry(verification_status=SE.VERIFIED, verification=dict(second_party=True, reviewer='Pat Reviewer', method='compared_to_issuer_filing', verified_on='2026-02-01', document_sha256='a' * 64))
        self.assertEqual(SE.entry_class(full), SE.SECOND_PARTY_REVIEW)

    def test_recording_a_review_uses_the_new_name_and_the_legacy_alias_is_the_same_function(self):
        self.assertIs(SE.verify_entry, SE.record_second_party_review)
        store = dict(version=1, entries=[self.entry(entered_by='owner')])
        SE.record_second_party_review(store, 'SE-000001', 'Pat Reviewer', 'compared_to_issuer_filing', '2026-02-01', 'b' * 64, today=__import__('datetime').date(2026, 3, 1))
        record = store['entries'][0]['verification']
        self.assertTrue(record['second_party'])
        self.assertFalse(record['authenticated'])
        self.assertEqual(SE.entry_class(store['entries'][0]), SE.SECOND_PARTY_REVIEW)

    def test_the_limitation_is_disclosed_in_the_lab_the_interpretation_and_the_exports(self):
        _, report = cached('five')
        limitation = report['evidence_limitation']
        self.assertEqual(limitation['independently_authenticated'], 0)
        self.assertIn('never verified or sustainable income', limitation['text'])
        self.assertIn('cannot authenticate', limitation['text'])
        self.assertIn(limitation['text'], report['interpretation'])
        self.assertIn('Evidence limitation', P.sustainability_markdown(report))
        files = exports(report)
        rows = dict(csv_rows_kv(files['evidence_limitation.csv']))
        self.assertEqual(rows['independently_authenticated'], '0')
        for r in csv_rows(files['dividend_sustainability_evidence.csv']):
            self.assertIn('authentication', r)
            if r['provenance'] in ('Derived', 'Historical observation'):
                self.assertEqual(r['authentication'], 'not authenticated by the application')
        limits = ' '.join(r['limitation'] if 'limitation' in r else ' '.join(r.values()) for r in csv_rows(files['calculation_limitations.csv']))
        self.assertIn('cannot authenticate a second-party reviewer', limits)
        self.assertIn('never verified or sustainable income', limits)

    def test_provenance_label_supplied_replaces_verified_for_unauthenticated_coverage(self):
        self.assertIn('Supplied', DS.PROVENANCE)
        self.assertNotIn('Verified', DS.PROVENANCE)

    def test_an_extreme_modelled_yield_keeps_its_visible_warning(self):
        """Not softened by the disclosure: a modelled yield far above the observed range (here 20% against an 8% maximum) is still a warning-severity diagnostic, and the evidence
        limitation sentence never calls modelled income sustainable."""
        from tests.test_v238_diagnostics import ledger_row, run
        row = ledger_row()
        row['projected_yield']['years'] = {'5': 0.12, '10': 0.16, '20': 0.2}
        found = [w for w in run({'REITX': row}) if w['code'] == 'projected_yield_above_history']
        self.assertEqual([(w['horizon'], w['severity']) for w in found], [(5, 'warning'), (10, 'warning'), (20, 'warning')])
        _, report = cached('five')
        text = report['evidence_limitation']['text'].lower()
        self.assertNotIn('is sustainable', text)
        self.assertIn('never verified or sustainable income', text)


# ----------------------------------------------------------------------------------------------------------------------
# 8. Pause scenarios
# ----------------------------------------------------------------------------------------------------------------------
class PausePayPeriods(unittest.TestCase):
    def test_each_pause_scenario_states_its_skipped_pay_periods(self):
        defs = {d['key']: d for d in X.stress_definitions({}, None) if d.get('pay_periods_skipped')}
        self.assertEqual(defs['pause_both_3']['pay_periods_skipped'], 6)
        self.assertEqual(defs['pause_regular_3']['pay_periods_skipped'], 6)
        self.assertEqual(defs['pause_espp_3']['pay_periods_skipped'], 6)
        self.assertEqual(defs['contribution_pause']['pay_periods_skipped'], 13)
        self.assertEqual(defs['pause_regular_6']['pay_periods_skipped'], 13)
        self.assertEqual(defs['contribution_pause_long']['pay_periods_skipped'], 26)
        self.assertEqual(defs['pause_espp_12']['pay_periods_skipped'], 26)
        self.assertEqual(defs['combined']['pay_periods_skipped'], 13)
        self.assertIn('3 months = 6.5 biweekly pay periods, rounded half to even to 6', defs['pause_both_3']['support'])
        self.assertIn('6 months = exactly 13 biweekly pay periods', defs['contribution_pause']['support'])
        self.assertIn('12 months = exactly 26', defs['contribution_pause_long']['support'])

    def test_the_disclosed_number_is_the_number_of_periods_the_engine_really_skips(self):
        """Not derived from the same arithmetic as the text: count the deposits a paused run is actually missing."""
        for months, streams in ((3, 'both'), (6, 'regular'), (12, 'espp'), (3, 'regular')):
            event = dict(type='contribution_pause', streams=streams, start_year=1.0, duration_years=months / 12.0)
            stated = X.pause_pay_periods([event])['periods']
            base, _ = E.simulate(SPECS_FLAT_NO_EMP, AMOUNTS, SCEN_FLAT, (3,), espp=ESPP)
            paused, _ = E.simulate(SPECS_FLAT_NO_EMP, AMOUNTS, SCEN_FLAT, (3,), espp=ESPP, events=[event])
            missed_regular = (base[3]['regular_contributions'] - paused[3]['regular_contributions']) / sum(AMOUNTS.values())
            missed_espp = (base[3]['espp_employee_contributions'] - paused[3]['espp_employee_contributions']) / ESPP['biweekly']
            if streams in ('both', 'regular'):
                self.assertAlmostEqual(missed_regular, stated, places=9, msg=(months, streams))
            if streams in ('both', 'espp'):
                self.assertAlmostEqual(missed_espp, stated, places=9, msg=(months, streams))

    def test_exports_carry_the_count(self):
        _, report = cached('five')
        files = exports(report)
        stress = csv_rows(files['stress_comparison.csv'])
        by_key = {}
        for r in stress:
            by_key[r['scenario_key']] = r['biweekly_pay_periods_skipped']
        self.assertEqual(by_key['pause_both_3'], '6')
        self.assertEqual(by_key['contribution_pause'], '13')
        self.assertEqual(by_key['contribution_pause_long'], '26')
        self.assertEqual(by_key['equity_decline'], '')
        scenarios = csv_rows(files['stress_scenarios.csv'])
        self.assertIn('biweekly_pay_periods_skipped', scenarios[0])
        self.assertTrue(any('rounded half to even to 6' in r['support'] for r in scenarios))
        markdown = CP.stress_comparison_markdown(report, 10, banner=False)
        self.assertIn('(6 biweekly pay periods skipped)', markdown)


SPECS_FLAT_NO_EMP = copy.deepcopy(SPECS_FLAT)
SPECS_FLAT_NO_EMP['EMP']['price_growth'] = 0.0


# ----------------------------------------------------------------------------------------------------------------------
# Strategy Lab calculation reuse
# ----------------------------------------------------------------------------------------------------------------------
class CalculationReuse(unittest.TestCase):
    PAYLOAD = dict(holdings=[dict(ticker='AAA', shares=10, current_price=50.0, market_value=500.0, dividend_retrieved_at='2026-01-01T00:00:00+00:00')],
                   calculated_at='2026-01-01T00:00:00+00:00', snapshot_timestamp='2026-01-01T00:00:00+00:00', employer_security=dict(ticker='EMP', retrieved_at='2026-01-01T00:00:00+00:00', yield_=0.02),
                   financial_calculations=dict(metadata=dict(calculated_at='x'), employer=dict(security=dict(retrieved_at='2026-01-01', v=1))))

    def key(self, payload=None, **kw):
        base = dict(rows=[1], settings={'a': 1}, evidence={'AAA': {'retrieved_at': '2026-01-01', 'price_cagr': .05}}, weights={}, today='2026-12-29')
        base.update(kw)
        return CC.inputs_key(payload or self.PAYLOAD, base['rows'], base['settings'], base['evidence'], base['weights'], today=base['today'])

    def test_regenerated_timestamps_do_not_change_the_key_but_every_real_input_does(self):
        base = self.key()
        later = copy.deepcopy(self.PAYLOAD)
        later['calculated_at'] = later['snapshot_timestamp'] = '2026-12-29T01:02:03+00:00'
        later['holdings'][0]['dividend_retrieved_at'] = '2026-12-29T01:02:03+00:00'
        later['employer_security']['retrieved_at'] = '2026-12-29T01:02:03+00:00'
        later['financial_calculations']['metadata']['calculated_at'] = 'y'
        later['financial_calculations']['employer']['security']['retrieved_at'] = 'z'
        self.assertEqual(self.key(later), base)
        for mutate in (lambda p: p['holdings'][0].__setitem__('current_price', 50.01), lambda p: p['holdings'][0].__setitem__('shares', 11), lambda p: p['employer_security'].__setitem__('yield_', .03),
                       lambda p: p['financial_calculations']['employer']['security'].__setitem__('v', 2)):
            changed = copy.deepcopy(self.PAYLOAD)
            mutate(changed)
            self.assertNotEqual(self.key(changed), base)
        self.assertNotEqual(self.key(rows=[2]), base)
        self.assertNotEqual(self.key(settings={'a': 2}), base)
        self.assertNotEqual(self.key(weights={'X': {'tech': .5}}), base)
        self.assertNotEqual(self.key(evidence={'AAA': {'retrieved_at': '2026-02-01', 'price_cagr': .05}}), base)       # refreshed evidence recalculates
        self.assertNotEqual(self.key(evidence={'AAA': {'retrieved_at': '2026-01-01', 'price_cagr': .06}}), base)
        self.assertNotEqual(self.key(today='2026-12-30'), base)            # a new day recalculates: evidence freshness is relative to today

    def test_the_report_does_not_depend_on_the_excluded_fields(self):
        """The justification for excluding them: perturb every one in a real payload and the complete report is identical (apart from its own calculation time)."""
        p, report = cached('five')
        perturbed = copy.deepcopy(p)

        def walk(x):
            if isinstance(x, dict):
                for k in list(x):
                    if k in CC.VOLATILE_PAYLOAD_KEYS or (k == 'retrieved_at' and isinstance(x[k], str)):
                        x[k] = '2099-01-01T00:00:00+00:00'
                    else:
                        walk(x[k])
            elif isinstance(x, list):
                for i in x:
                    walk(i)
        walk(perturbed)
        from tests.test_v237_consistency import EVIDENCE, ROWS, settings
        from tests.test_v238_lab import D, E_, REGISTRY
        s = settings('evidence_based')
        s['custom_strategies'] = [copy.deepcopy(D), copy.deepcopy(E_)]
        s['hypothetical'] = copy.deepcopy(REGISTRY)
        import strategy_lab_report as R
        again = R.build_lab_package(perturbed, comparison_rows=ROWS, settings=s, evidence=EVIDENCE)

        def strip(x):
            if isinstance(x, dict):
                return {k: strip(v) for k, v in x.items() if k not in ('calculated_at', 'captured_at')}
            if isinstance(x, list):
                return [strip(v) for v in x]
            return x
        self.assertEqual(json.dumps(strip(again), sort_keys=True, default=str), json.dumps(strip(report), sort_keys=True, default=str))

    def test_the_cache_returns_the_same_object_only_for_the_same_key_and_counts_hits(self):
        CC.reset_totals()
        cache = CC.CalculationCache()
        self.assertIsNone(cache.peek('a'))
        cache.store('a', dict(report=1))
        self.assertEqual(cache.peek('a'), dict(report=1))
        self.assertIsNone(cache.peek('b'))
        cache.store('b', dict(report=2))
        self.assertIsNone(cache.peek('a'))                      # one entry: the last completed calculation
        self.assertEqual((cache.hits, cache.misses), (1, 2))
        self.assertEqual(CC.totals(), dict(hits=1, misses=2))


if __name__ == '__main__':
    unittest.main()
