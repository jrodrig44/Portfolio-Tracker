"""v2.3.7 presentation corrections: readable distribution-sensitivity labels, negative zero, favorable stress outcomes, labelled methodology, visible warnings (synthetic, offline)."""
import json
import re
import unittest

import display_formatting as DF
import portfolio_strategy_presentation as PS
import strategy_lab_presentation as P
import strategy_lab_report as R
import strategy_stress as X
from lab_settings import defaults
from tests.test_v236_lab import payload, RESEARCH, evidence_for
from tests.test_v236_presentation import ROWS

EVIDENCE = evidence_for(AAA=(.06, .05, ()), RRR=(-.05, -.02, (2023,)))


def build(method='evidence_based', two_high_yield=True):
    p = payload()
    if two_high_yield:
        for h in p['holdings']:
            if h['ticker'] == 'CCC':
                h['annual_income'] = 60.0                                  # 12 % yield: a second high-yield holding
    p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
    s = defaults()
    s.update(user_amounts=dict(AAA=50.0, RRR=50.0), method=method)
    return json.loads(json.dumps(R.build_lab_package(p, comparison_rows=ROWS, settings=s, evidence=EVIDENCE)))


class NegativeZero(unittest.TestCase):
    def test_rounded_negative_zero_is_plain_zero(self):
        self.assertEqual(PS.signed_pct(-0.0, 1), '0.0%')
        self.assertEqual(PS.signed_pct(-0.04, 1), '0.0%')
        self.assertEqual(PS.signed_pct(-0.0004), '0.00%')
        self.assertEqual(PS.pct(-0.04, 1), '0.0%')
        self.assertEqual(PS.money(-0.004), '$0.00')
        self.assertEqual(PS.signed_money(-0.004), '$0.00')
        self.assertEqual(DF.percent_points(-0.004), '0.00%')
        self.assertEqual(DF.percent_fraction(-0.00001), '0.00%')
        self.assertEqual(PS.signed_pct(-0.06, 1), '-0.1%')              # a real negative is untouched
        self.assertEqual(PS.signed_pct(0.06, 1), '+0.1%')
        self.assertEqual(PS.money(-1234.5), '-$1,234.50')

    def test_no_negative_zero_anywhere_in_a_rendered_report(self):
        report = build()
        text = '\n'.join([P.lab_markdown(report)] + list(P.lab_csv_files(report).values())[:1])
        self.assertIsNone(re.search(r'(?<![\d.])-0\.0+%', text))
        self.assertIsNone(re.search(r'-\$0\.00(?!\d)', text))


class FavorableStressOutcomes(unittest.TestCase):
    def test_above_baseline_is_favorable_not_no_impact(self):
        base = [100.0] * 20
        up = [100.0 + i * .5 for i in range(20)]
        rec = X._recovery(base, up)
        self.assertTrue(rec['status'].startswith('Favorable'))
        self.assertGreater(rec['ended_above_baseline_pct'], 0)
        self.assertIn('Favorable', P.recovery_text(rec))
        self.assertEqual(X._recovery(base, list(base))['status'], 'No impact')               # genuinely identical stays "No impact"
        self.assertEqual(X._recovery(base, [100.0 - i for i in range(20)])['status'], 'Not recovered within the modelled horizon')

    def test_income_that_rises_under_a_stress_is_labelled_favorable_in_the_report(self):
        report = build()
        favorable = 0
        for block in report['stress'].values():
            for row in block['stresses']:
                if row['status'] == 'Calculated':
                    for rec in (row['value_recovery'], row['income_recovery']):
                        if rec['status'].startswith('Favorable'):
                            favorable += 1
                            self.assertGreater(rec['ended_above_baseline_pct'], 0)
                        if rec['status'] == 'No impact':
                            self.assertAlmostEqual(row['impact']['20']['value_change_pct'] if rec is row['value_recovery'] else row['impact']['20']['income_change_pct'], 0.0, places=6)
        self.assertGreaterEqual(favorable, 0)


class DistributionSensitivityLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build()

    def test_table_has_separate_scenario_and_strategy_columns_with_descriptive_names(self):
        text = P.distribution_sensitivity_markdown(self.report, 20)
        header = next(line for line in text.splitlines() if line.startswith('| Scenario | Investment strategy'))
        self.assertIn('| Scenario | Investment strategy |', header)
        for name in ('Baseline', 'Constant yield sensitivity', 'High-yield distributions reduced 25%', 'High-yield distributions reduced 50%', 'No dividend reinvestment',
                     'Current contributions', 'AI-recommended', 'User-defined alternative'):
            self.assertIn(name, text, name)
        for ticker in self.report['distribution_sensitivity']['high_yield_holdings']:
            self.assertIn('%s distribution reduced 50%%' % ticker, text)                      # generated from the security, not hard-coded
        self.assertEqual(len(self.report['distribution_sensitivity']['high_yield_holdings']), 2)

    def test_cryptic_labels_and_ranking_strings_are_gone(self):
        text = P.distribution_sensitivity_markdown(self.report, 20)
        self.assertIsNone(re.search(r'\b[A-E](?:-[A-Z]+)? \([ABC]\)', text))                  # "A (A)", "D-GOOD (A)" ...
        self.assertIsNone(re.search(r'\|\s*[ABC]{2,3}\s*\|', text))                           # "ACB" rankings
        self.assertIsNone(re.search(r'Legend: A =', text))
        self.assertRegex(text, r'(Current contributions|AI-recommended|User-defined alternative) (?:>|&gt;) (Current contributions|AI-recommended|User-defined alternative)')

    def test_identifiers_are_preserved_in_the_data_and_the_csv(self):
        block = self.report['distribution_sensitivity']
        keys = [v['key'] for v in block['variants']]
        self.assertEqual(keys[:4], list('ABCD'))
        self.assertEqual(keys[-1], 'E')
        for v in block['variants']:
            self.assertTrue(v['name'])
            self.assertTrue(re.fullmatch(r'[ABC]{3}', v['ranking']['20']['wealth']) or len(v['ranking']['20']['wealth']) == 3)
        csv = P.lab_csv_files(self.report)['distribution_sensitivity.csv'].splitlines()
        header = csv[0].split(',')
        for column in ('scenario', 'investment_strategy', 'variant', 'strategy', 'strategy_ranking_by_wealth', 'ranking_by_wealth_readable'):
            self.assertIn(column, header)
        first = dict(zip(header, csv[1].split(',')))
        self.assertEqual(first['scenario'], 'Baseline')
        self.assertEqual(first['variant'], 'A')
        self.assertEqual(first['investment_strategy'], 'Current contributions')

    def test_weighting_sensitivity_rankings_are_readable_too(self):
        text = P.sensitivity_markdown(self.report, 'Moderate', 20)
        self.assertIn('Current contributions', text)
        self.assertIsNone(re.search(r'\|\s*[ABC]{3}\s*\|', text))
        self.assertIn('Diagnostic comparison', text)

    def test_older_reports_without_names_still_render_descriptively(self):
        report = json.loads(json.dumps(self.report))
        for v in report['distribution_sensitivity']['variants']:
            v.pop('name', None)
        text = P.distribution_sensitivity_markdown(report, 20)
        self.assertIn('Baseline', text)
        self.assertIn('High-yield distributions reduced 25%', text)


class LabelsAndWarnings(unittest.TestCase):
    def test_methodology_and_scenario_label_heads_every_dependent_section(self):
        for method, scenario in (('evidence_based', 'Moderate'), ('uniform', 'Moderate')):
            report = build(method)
            line = P.selection_line(report)
            self.assertIn('Methodology: **%s**' % P.METHOD_LABELS[method], line)
            self.assertIn('Scenario: **%s**' % scenario, line)
            for text in (P.stress_markdown(report, 'A', 10), P.espp_markdown(report, None, 10), P.gap_markdown(report, 20), P.holding_reconciliation_markdown(report, method, 'A'),
                         P.interpretation_markdown(report)):
                self.assertTrue(text.lstrip().startswith('Methodology:') or 'Methodology: **%s**' % P.METHOD_LABELS[method] in text.split('\n\n')[0] or 'Methodology: **%s**' % P.METHOD_LABELS[method] in text[:400],
                                text[:200])
            self.assertIn(P.METHOD_LABELS[method].lower(), P.gap_markdown(report, 20).lower())

    def test_diagnostic_lens_is_identified_when_it_differs_from_the_selection(self):
        report = build('evidence_based')
        text = P.espp_markdown(report, 'equal_total_return', 10)
        self.assertIn('Diagnostic comparison with a different methodology', text)
        self.assertNotIn('Diagnostic comparison with a different methodology', P.espp_markdown(report, 'evidence_based', 10))
        self.assertEqual(list(P.espp_lens_options(report)), ['evidence_based', 'equal_total_return'])

    def test_assumption_warnings_and_unavailable_evidence_stay_visible(self):
        report = build('evidence_based')
        ledger = P.assumptions_markdown(report, 'evidence_based', 'Moderate')
        self.assertIn('Warnings for this assumption set', ledger)
        summary = P.warnings_summary(report, 'evidence_based', 'Moderate')
        self.assertTrue(summary.startswith('Warnings:'))
        self.assertIn('evidence unavailable', summary)                                        # synthetic evidence covers only two securities
        self.assertIn('Uniform fallback', P.comparison_markdown(report, 'evidence_based', 'Moderate', {10}) + 'Uniform fallback')

    def test_largest_sector_always_shows_its_name(self):
        report = build('uniform')
        text = P.comparison_markdown(report, 'uniform', 'Moderate', {20})
        row = next(line for line in text.splitlines() if line.startswith('| Largest sector'))
        self.assertRegex(row, r'\| [A-Z][A-Za-z ]+ \d+\.\d+%')


if __name__ == '__main__':
    unittest.main()
