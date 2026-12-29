"""v2.3.8: Strategy Lab distribution-sustainability diagnostics (pure functions, synthetic figures only)."""
import copy
import unittest

import lab_diagnostics as D


def ledger_row(**over):
    row = dict(kind='reit', price_growth=0.03, dividend_growth=0.03,
               basis=dict(price_growth=dict(value=0.04, method='blend', observed=0.02, adjusted_observed=0.02, weight=0.3, period_years=8.0),
                          dividend_growth=dict(value=0.03, method='blend', observed=0.03, weight=0.3, period_years=8.0)),
               warnings=[], projected_yield=dict(start=0.05, years={'5': 0.05, '10': 0.05, '20': 0.05}, ratio_per_year=1.0, historical_maximum=0.08,
                                                 historical_median=0.05, years_until_history_maximum_exceeded=0.0),
               modelled_total_return=dict(modelled=0.08, observed=0.08, gap=0.0))
    row.update(over)
    return row


def record(**over):
    rec = dict(source='Provider history', retrieved_at='2026-11-01T00:00:00+00:00', price_cagr=0.02, dividend_cagr=0.03, total_return_cagr_derived=0.08, complete_dividend_years=8,
               distribution_reductions=0, reductions_detail=[], last_reduction_year=None, suspensions=[], yield_history=dict(maximum=0.08, median=0.05))
    rec.update(over)
    return rec


def snap(top=20.0, top3=50.0, detail=None, top_ticker='AAA'):
    return dict(top_income_holding_pct=top, top3_income_pct=top3, top_income_sources=[dict(ticker=top_ticker, share_pct=top), dict(ticker='BBB', share_pct=15.0), dict(ticker='REITX', share_pct=10.0)],
                holdings_detail=detail or {})


def quiet_snapshots():
    return {'A': {5: snap(), 10: snap(), 20: snap()}}


def codes(warnings):
    return [w['code'] for w in warnings]


def run(ledger=None, evidence=None, snaps=None, **kw):
    return D.diagnose({'REITX': ledger_row()} if ledger is None else ledger, {'REITX': record()} if evidence is None else evidence, quiet_snapshots() if snaps is None else snaps, **kw)


class Baseline(unittest.TestCase):
    def test_quiet_inputs_produce_nothing(self):
        self.assertEqual(run(), [])

    def test_empty_inputs(self):
        self.assertEqual(D.diagnose({}, {}, {}), [])
        self.assertEqual(D.summarize([])['total'], 0)


class ProjectedYield(unittest.TestCase):
    def test_caution_and_material(self):
        row = ledger_row()
        row['projected_yield']['years'] = {'5': 0.0835, '10': 0.0961, '20': 0.0799}   # 4.4% / 20.1% / -0.1% against the 8% maximum
        out = [w for w in run({'REITX': row}) if w['code'] == 'projected_yield_above_history']
        self.assertEqual([(w['horizon'], w['severity']) for w in out], [(10, 'warning')])
        row['projected_yield']['years'] = {'5': 0.085, '10': 0.0961, '20': 0.07}
        out = [w for w in run({'REITX': row}) if w['code'] == 'projected_yield_above_history']
        self.assertEqual([(w['horizon'], w['severity']) for w in out], [(5, 'caution'), (10, 'warning')])
        self.assertIn('9.6%', out[1]['reason'])
        self.assertIn('8.0%', out[1]['reason'])
        self.assertIn('20%', out[1]['reason'])
        self.assertEqual(out[1]['thresholds']['material'], D.YIELD_MATERIAL_RELATIVE)

    def test_no_maximum_no_warning(self):
        row = ledger_row()
        row['projected_yield'].update(historical_maximum=None)
        row['projected_yield']['years'] = {'5': 0.5, '10': 0.5, '20': 0.5}
        self.assertEqual(codes(run({'REITX': row})), [])

    def test_horizons_respected(self):
        row = ledger_row()
        row['projected_yield']['years'] = {'5': 0.2, '10': 0.2, '20': 0.2}
        self.assertEqual([w['horizon'] for w in run({'REITX': row}, horizons=(10,))], [10])


class TotalReturn(unittest.TestCase):
    def test_triggers_above_five_points_only(self):
        self.assertEqual(codes(run({'REITX': ledger_row(modelled_total_return=dict(modelled=0.13, observed=0.08, gap=0.05))})), [])
        out = run({'REITX': ledger_row(modelled_total_return=dict(modelled=0.131, observed=0.08, gap=0.051))})
        self.assertEqual(codes(out), ['total_return_above_history'])
        self.assertIn('13.1%', out[0]['reason'])
        self.assertIn('8.0%', out[0]['reason'])
        self.assertIn('5.1 points', out[0]['reason'])

    def test_missing_observed_no_warning(self):
        self.assertEqual(codes(run({'REITX': ledger_row(modelled_total_return=dict(modelled=0.30, observed=None, gap=None))}, {'REITX': record(total_return_cagr_derived=None)})), [])

    def test_matches_strategy_lab_constant(self):
        import strategy_lab
        self.assertEqual(D.TOTAL_RETURN_GAP, strategy_lab.TOTAL_RETURN_GAP_WARNING)


class DistributionGrowth(unittest.TestCase):
    def test_gap_over_two_points(self):
        self.assertEqual(codes(run({'REITX': ledger_row(dividend_growth=0.05)})), [])   # exactly two points is not above
        out = run({'REITX': ledger_row(dividend_growth=0.052)})
        self.assertEqual(codes(out), ['distribution_growth_above_history'])
        self.assertIn('5.2%', out[0]['reason'])
        self.assertIn('3.0%', out[0]['reason'])

    def test_non_positive_history_with_positive_assumption(self):
        for hist, severity in ((0.0, 'caution'), (-0.02, 'warning')):
            out = run({'REITX': ledger_row(dividend_growth=0.01)}, {'REITX': record(dividend_cagr=hist)})
            self.assertEqual([(w['code'], w['severity']) for w in out], [('distribution_growth_above_history', severity)])
        self.assertEqual(codes(run({'REITX': ledger_row(dividend_growth=0.0)}, {'REITX': record(dividend_cagr=-0.02)})), [])

    def test_no_history_is_skipped_not_warned(self):
        warnings, skipped = D.diagnose_with_skips({'REITX': ledger_row(dividend_growth=0.09)}, {'REITX': record(dividend_cagr=None)}, quiet_snapshots())
        self.assertEqual(warnings, [])
        self.assertEqual(skipped, [dict(code='distribution_growth_above_history', security='REITX', reason='no history')])
        self.assertEqual(run({'REITX': ledger_row(dividend_growth=0.09)}, {}), [])


class Concentration(unittest.TestCase):
    def test_single_source_rise(self):
        out = run(snaps={'A': {5: snap(top=22.0), 10: snap(top=28.5), 20: snap(top=29.0)}})
        self.assertEqual(codes(out), ['single_source_dependence_rising'])
        self.assertEqual((out[0]['horizon'], out[0]['strategy'], out[0]['scope']), (10, 'A', 'strategy'))
        for text in ('28.5%', '22.0%', '6.5 points', 'AAA'):
            self.assertIn(text, out[0]['reason'])

    def test_single_source_crossings(self):
        out = run(snaps={'A': {5: snap(top=24.0), 10: snap(top=26.0)}})
        self.assertEqual(codes(out), ['single_source_dependence_rising'])
        self.assertEqual(out[0]['severity'], 'caution')
        out = run(snaps={'A': {5: snap(top=39.0), 10: snap(top=41.0)}})
        self.assertEqual(out[0]['severity'], 'warning')
        self.assertIn('crosses 40%', out[0]['reason'])

    def test_no_warning_below_thresholds(self):
        self.assertEqual(run(snaps={'A': {5: snap(top=10.0), 10: snap(top=20.0), 20: snap(top=24.9)}}), [])   # rising 10 points but never above 25%
        self.assertEqual(run(snaps={'A': {5: snap(top=30.0), 10: snap(top=34.9)}}), [])                       # above 25% but rise under 5 points
        self.assertEqual(run(snaps={'A': {10: snap(top=90.0)}}), [])                                          # a single horizon has nothing to compare with

    def test_top3(self):
        out = run(snaps={'A': {5: snap(top3=52.0), 10: snap(top3=57.5)}})
        self.assertEqual(codes(out), ['top3_dependence_rising'])
        self.assertIn('57.5%', out[0]['reason'])
        self.assertIn('5.5 points', out[0]['reason'])
        out = run(snaps={'A': {5: snap(top3=59.0), 10: snap(top3=60.5)}})
        self.assertEqual((codes(out), out[0]['severity']), (['top3_dependence_rising'], 'warning'))
        self.assertEqual(run(snaps={'A': {5: snap(top3=50.0), 10: snap(top3=54.9)}}), [])

    def test_string_horizon_keys(self):
        out = run(snaps={'A': {'5': snap(top=22.0), '10': snap(top=30.0)}})
        self.assertEqual(codes(out), ['single_source_dependence_rising'])


class PriceDecline(unittest.TestCase):
    def test_triggers(self):
        out = run({'REITX': ledger_row(price_growth=-0.02, dividend_growth=0.0)}, {'REITX': record(dividend_cagr=0.0)})
        self.assertEqual(codes(out), ['price_declining_with_flat_or_growing_distributions'])
        self.assertIn('2.0%', out[0]['reason'])

    def test_not_when_distributions_fall_or_price_grows_or_no_income(self):
        self.assertEqual(run({'REITX': ledger_row(price_growth=-0.02, dividend_growth=-0.01)}, {'REITX': record(dividend_cagr=-0.01)}), [])
        self.assertEqual(run({'REITX': ledger_row(price_growth=0.0, dividend_growth=0.03)}), [])
        row = ledger_row(price_growth=-0.02, dividend_growth=0.0)
        row['projected_yield']['start'] = 0.0
        self.assertEqual(codes(run({'REITX': row}, {'REITX': record(dividend_cagr=0.0)})), [])


class Unsupported(unittest.TestCase):
    detail = {'REITX': dict(income_share_pct=12.0), 'AAA': dict(income_share_pct=9.9)}

    def test_triggers_for_material_source_without_evidence(self):
        out = run(snaps={'A': {5: snap(detail=self.detail), 10: snap(detail={'REITX': dict(income_share_pct=14.0)})}})
        self.assertEqual(codes(out), ['payout_sustainability_unsupported'])
        self.assertEqual((out[0]['security'], out[0]['strategy'], out[0]['horizon']), ('REITX', 'A', 10))
        self.assertIn('14.0%', out[0]['reason'])
        self.assertIn('not a finding that it is unsafe', out[0]['reason'])
        self.assertNotIn('unsafe payout', out[0]['title'])

    def test_not_when_below_ten_percent(self):
        self.assertEqual(run(snaps={'A': {5: snap(detail={'AAA': dict(income_share_pct=9.9)})}}), [])

    def test_not_when_manual_or_stored_evidence_exists(self):
        snaps = {'A': {5: snap(detail=self.detail)}}
        manual = {'REITX': [dict(key='distribution_coverage_affo', value=1.3)]}
        self.assertEqual(run(snaps=snaps, manual=manual), [])
        self.assertEqual(run(snaps=snaps, manual={'REITX': {'earnings_payout_ratio': dict(value=0.5)}}), [])
        self.assertEqual(run(evidence={'REITX': record(affo_payout=0.8)}, snaps=snaps), [])
        # a metric row that exists but has no value is not evidence
        self.assertEqual(codes(run(snaps=snaps, manual={'REITX': [dict(key='distribution_coverage_affo', value=None)]})), ['payout_sustainability_unsupported'])


class Reductions(unittest.TestCase):
    def test_two_reductions(self):
        out = run(evidence={'REITX': record(distribution_reductions=2, last_reduction_year=2015, reductions_detail=[dict(year=2009, change=-.3), dict(year=2015, change=-.1)])})
        self.assertEqual((codes(out), out[0]['severity']), (['material_historical_reductions'], 'caution'))
        self.assertIn('2 reduction(s)', out[0]['reason'])

    def test_recent_single_reduction_needs_as_of_year(self):
        rec = record(distribution_reductions=1, last_reduction_year=2024)
        out = run(evidence={'REITX': rec})   # as_of_year derived from retrieved_at (2026): 2024 is within three years
        self.assertEqual(codes(out), ['material_historical_reductions'])
        self.assertIn('last 3 complete years', out[0]['reason'])
        self.assertEqual(run(evidence={'REITX': record(distribution_reductions=1, last_reduction_year=2021)}), [])
        self.assertEqual(run(evidence={'REITX': rec}, as_of_year=2030), [])

    def test_suspension_and_combination(self):
        out = run(evidence={'REITX': record(suspensions=[dict(after='2020-03-01', resumed='2021-01-01', gap_days=306)])})
        self.assertEqual((codes(out), out[0]['severity']), (['material_historical_reductions'], 'warning'))
        out = run(evidence={'REITX': record(distribution_reductions=2, last_reduction_year=2025)})
        self.assertEqual(out[0]['severity'], 'warning')

    def test_no_history_no_warning(self):
        self.assertEqual(run(evidence={}), [])

    def test_counts_from_detail_when_count_missing(self):
        rec = record(reductions_detail=[dict(year=2010, change_pct=-12.0), dict(year=2012, change=-0.2)])
        rec.pop('distribution_reductions')
        self.assertEqual(codes(run(evidence={'REITX': rec})), ['material_historical_reductions'])


class ReturnOfCapital(unittest.TestCase):
    def manual(self, value):
        return {'REITX': [dict(key='return_of_capital_pct', value=value, period='2025', source='Issuer tax notice', display_label='Second-party review recorded (reviewer and document not authenticated by the application)', verification_status='verified')]}

    def test_documented_only(self):
        out = run(manual=self.manual(35.0))
        self.assertEqual((codes(out), out[0]['severity']), (['return_of_capital_documented'], 'info'))
        for text in ('35.0%', 'Issuer tax notice', '2025', 'Second-party review recorded'):
            self.assertIn(text, out[0]['reason'])
        self.assertEqual(run(manual=self.manual(60.0))[0]['severity'], 'caution')

    def test_not_when_zero_missing_or_unavailable(self):
        self.assertEqual(run(manual=self.manual(0.0)), [])
        self.assertEqual(run(manual=self.manual(None)), [])
        self.assertEqual(run(manual=None), [])
        # price decline alone never implies return of capital
        self.assertNotIn('return_of_capital_documented', codes(run({'REITX': ledger_row(price_growth=-0.05, dividend_growth=0.0)})))


class General(unittest.TestCase):
    def full_inputs(self):
        row = ledger_row(price_growth=-0.02, dividend_growth=0.08, modelled_total_return=dict(modelled=0.2, observed=0.08, gap=0.12))
        row['projected_yield']['years'] = {'5': 0.1, '10': 0.12, '20': 0.2}
        rec = record(distribution_reductions=3, last_reduction_year=2025, suspensions=[dict(after='2020-01-01', resumed=None, gap_days=900)])
        snaps = {'A': {5: snap(top=20.0, top3=50.0, detail={'REITX': dict(income_share_pct=15.0)}), 10: snap(top=30.0, top3=62.0), 20: snap(top=45.0, top3=70.0)}}
        return {'REITX': row}, {'REITX': rec}, snaps, {'REITX': [dict(key='return_of_capital_pct', value=20.0, period='FY2025', source='S')]}

    def test_all_nine_codes_and_shape(self):
        ledger, ev, snaps, manual = self.full_inputs()
        out = D.diagnose(ledger, ev, snaps, manual=manual)
        self.assertEqual(sorted(set(codes(out))), sorted(D.CODES))
        for w in out:
            self.assertEqual(set(w), {'code', 'severity', 'scope', 'security', 'strategy', 'horizon', 'title', 'reason', 'basis', 'thresholds'})
            self.assertIn(w['severity'], D.SEVERITIES)
            self.assertIn(w['scope'], ('security', 'strategy'))
            self.assertTrue(w['reason'] and w['basis'] and any(ch.isdigit() for ch in w['reason']), w)

    def test_inputs_not_mutated_and_deterministic(self):
        args = self.full_inputs()
        frozen = copy.deepcopy(args)
        first = D.diagnose(args[0], args[1], args[2], manual=args[3])
        second = D.diagnose(args[0], args[1], args[2], manual=args[3])
        self.assertEqual(first, second)
        self.assertEqual(args, frozen)
        D.explain_assumption_effect(args[0]['REITX'], args[1]['REITX'])
        self.assertEqual(args, frozen)

    def test_summarize(self):
        ledger, ev, snaps, manual = self.full_inputs()
        out = D.diagnose(ledger, ev, snaps, manual=manual)
        s = D.summarize(out)
        self.assertEqual(s['total'], len(out))
        self.assertEqual(sum(s['by_code'].values()), len(out))
        self.assertEqual(sum(s['by_severity'].values()), len(out))
        self.assertEqual(s['by_code']['return_of_capital_documented'], 1)


class Explain(unittest.TestCase):
    def test_paragraph_with_history(self):
        text = D.explain_assumption_effect(ledger_row(price_growth=0.02, dividend_growth=0.04), record())
        for fragment in ('Price growth is modelled at 2.0%', 'scenario value 4.0%', 'observed history of 2.0%', 'weight of 30%', '8.0 years', 'Distribution growth is modelled at 4.0%', 'rises'):
            self.assertIn(fragment, text)

    def test_without_history_and_without_assumption(self):
        row = ledger_row(basis=dict(price_growth=dict(value=0.03, weight=0.0), dividend_growth=dict(value=0.03, weight=0.0)))
        text = D.explain_assumption_effect(row, {})
        self.assertIn('scenario value alone', text)
        self.assertIn('no assumption on file', D.explain_assumption_effect(dict(price_growth=None, dividend_growth=None), None))
        self.assertIn('falls', D.explain_assumption_effect(ledger_row(price_growth=0.06, dividend_growth=0.01), None))


if __name__ == '__main__':
    unittest.main()
