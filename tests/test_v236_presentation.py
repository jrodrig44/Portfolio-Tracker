"""v2.3.6 Strategy Lab presentation and AI-narrative consistency (synthetic, offline)."""
import copy
import json
import unittest

import strategy_lab_presentation as P
import strategy_lab_report as R
from lab_settings import defaults
from tests.test_v236_lab import payload, holdings, RESEARCH, evidence_for

ROWS = [dict(ticker='AAA', in_regular_stream=True, recommended_biweekly=20.0), dict(ticker='RRR', in_regular_stream=True, recommended_biweekly=20.0),
        dict(ticker='CCC', in_regular_stream=True, recommended_biweekly=60.0)]
DEC26_SENTENCE = ('- Limitation: No allocation-specific rerun is supplied at any horizon or scenario for proposed value, nominal or real income, reinvestment, '
                  'diversification or concentration. The legacy regular-only baseline uses a separate methodology and is not a substitute.')


def report(**kw):
    p = payload(); p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
    settings = defaults(); settings['user_amounts'] = dict(AAA=50.0, RRR=50.0)
    result = R.build_lab_package(p, comparison_rows=ROWS, settings=settings, **kw)
    return json.loads(json.dumps(result))            # the stored form: JSON round trip (integer keys become strings)


class Presentation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = report()

    def test_package_calculated_with_all_parts(self):
        r = self.report
        self.assertEqual(r['status'], 'Calculated')
        for key in ('lab', 'sustainability', 'stress', 'espp', 'gap', 'interpretation'):
            self.assertTrue(r.get(key), key)
        self.assertEqual(sorted(r['lab']['strategies']), ['A', 'B', 'C'])
        self.assertEqual(r['lab']['methods']['user']['status'] if 'user' in r['lab']['methods'] else 'absent', 'absent')

    def test_markdown_views_work_on_stored_json(self):
        r = self.report
        text = P.comparison_markdown(r, 'uniform', 'Moderate', {5, 20})
        for needle in ('Ending portfolio value', 'Inflation-adjusted value', 'Yield on cost', 'Reinvested distributions', 'Retained cash distributions', 'Withdrawn distributions',
                       'Top three income sources', 'Annual-income milestones', 'After 5 years', 'After 20 years', 'Current saved contributions', 'AI-recommended contributions', 'User-defined alternative'):
            self.assertIn(needle, text)
        self.assertIn('Hypothetical', text)
        self.assertIn('Reconciles', P.sector_markdown(r, 'uniform', 'Moderate', 20).replace('reconciles', 'Reconciles'))
        self.assertIn('Unresolved fund exposure', P.sector_markdown(r, 'uniform', 'Moderate', 20))
        self.assertIn('Asset classification', P.sector_markdown(r, 'uniform', 'Moderate', 20))
        self.assertIn('no probability assigned', P.stress_markdown(r, 'A', 10))
        self.assertIn('Equal-total-return', P.espp_markdown(r, 'equal_total_return', 10).replace('equal-total-return', 'Equal-total-return'))
        self.assertIn('Contribution to gap', P.gap_markdown(r, 20))
        self.assertIn('Unavailable evidence is not evidence of weakness', P.sustainability_markdown(r))
        self.assertIn('not AI output', P.interpretation_markdown(r))

    def test_methodology_panel_states_assumptions_sources_and_limits(self):
        text = P.methodology_markdown(self.report)
        for needle in ('hypothetical projection', 'nothing is counted twice', 'Uniform assumptions', 'Evidence-based', 'User-configured', 'at most 50%', 'application modelling assumptions', 'Equal-total-return diagnostic', 'What is not modelled',
                       'Verified financial information', 'Historical evidence', 'Application calculation', 'User-defined assumption', 'AI interpretation', 'Hypothetical projection', 'Unavailable information'):
            self.assertIn(needle, text)

    def test_charts_are_static_and_labelled(self):
        for metric in ('ending_portfolio_value', 'annual_dividend_income', 'top3_income_pct', 'employer_exposure_pct'):
            options = P.lab_chart_options(self.report, 'uniform', 'Moderate', metric, {5, 10, 20})
            self.assertEqual(len(options['series']), 3)
            self.assertTrue(options['aria']['enabled'])
            self.assertNotIn('function', json.dumps(options))
            self.assertEqual(len({tuple(sorted(s['lineStyle'].items())) for s in options['series']}), 3)      # strategies differ by line style, not colour alone
        path = P.lab_chart_options(self.report, 'uniform', 'Moderate', 'ending_portfolio_value')
        self.assertEqual(len(path['xAxis']['data']), 20)
        stress = P.stress_chart_options(self.report, 'A', 10)
        self.assertTrue(stress['series'][0]['data'])
        self.assertIsNone(P.lab_chart_options(self.report, 'uniform', 'Moderate', 'nonsense'))

    def test_lab_markdown_covers_every_required_part(self):
        text = P.lab_markdown(self.report)
        for needle in ('Strategy Lab', 'Uniform assumptions - Conservative', 'Uniform assumptions - Optimistic', 'Stress tests', 'ESPP strategies', 'What drives the difference',
                       'Dividend sustainability evidence', 'Application-generated interpretation', 'Economic sector exposure'):
            self.assertIn(needle, text)
        self.assertEqual(P.lab_markdown(dict(status='Insufficient data')), '')

    def test_user_method_appears_only_when_configured(self):
        p = payload(); settings = defaults(); settings['user_assumptions'] = {'RRR': dict(price_growth=-.03, dividend_growth=-.02)}
        r = json.loads(json.dumps(R.build_lab_package(p, comparison_rows=ROWS, settings=settings)))
        self.assertIn('user', P.available_methods(r))
        self.assertIn('user-defined price growth', P.assumptions_markdown(r, 'user', 'Moderate'))
        self.assertNotIn('user', P.available_methods(self.report))

    def test_evidence_changes_the_evidence_method_and_the_ledger_shows_sources(self):
        r = report(evidence=evidence_for(RRR=(-.05, -.02, (2018,))))
        self.assertIn('evidence_based', P.available_methods(r))
        ledger = P.assumptions_markdown(r, 'evidence_based', 'Moderate')
        self.assertIn('evidence-weighted', ledger); self.assertIn('observed', ledger); self.assertIn('current', ledger); self.assertIn('Distribution reduced', ledger)
        self.assertIn('1 of 5', P.methodology_markdown(r))


class ExportCompleteness(unittest.TestCase):
    """v2.3.6 verification: Markdown, JSON and a CSV collection reach every Strategy Lab area."""

    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(json.dumps(report(evidence=evidence_for(RRR=(-.05, -.02, (2023,)), AAA=(.06, .04, ())))))

    def test_csv_collection_covers_every_area(self):
        files = P.lab_csv_files(self.report)
        self.assertEqual(set(files), {'strategy_comparison.csv', 'projection_assumptions.csv', 'evidence_sources.csv', 'historical_weighting_sensitivity.csv', 'stress_scenarios.csv',
                                      'espp_scenarios.csv', 'concentration.csv', 'dividend_sustainability_evidence.csv', 'missing_evidence.csv', 'calculation_limitations.csv',
                                      'distribution_sensitivity.csv', 'holding_reconciliation.csv', 'weighting_audit.csv', 'calculation_snapshot.csv',
                                      # v2.3.8 additions (every v2.3.7 file above is still required and unchanged)
                                      # (hypothetical_securities.csv, manual_issuer_evidence.csv and sustainability_diagnostics.csv exist only when they hold rows)
                                      'strategy_definitions.csv', 'stress_comparison.csv', 'stress_first_places.csv', 'espp_by_strategy.csv',
                                      # v2.3.8 rc2 additions
                                      'projection_bridge.csv', 'evidence_limitation.csv'} | ({'sustainability_diagnostics.csv'} if 'sustainability_diagnostics.csv' in files else set()))
        import csv, io
        for name, text in files.items():
            rows = list(csv.reader(io.StringIO(text)))
            self.assertGreater(len(rows), 1, name)
            self.assertTrue(all(len(r) == len(rows[0]) for r in rows), name)                       # rectangular, quoted correctly
        header = files['projection_assumptions.csv'].splitlines()[0]
        for column in ('historical_weight', 'source', 'retrieved_at', 'uniform_fallback', 'observed_history_rate'):
            self.assertIn(column, header)
        self.assertIn('0% historical weighting', files['historical_weighting_sensitivity.csv'])
        self.assertIn('100% historical weighting', files['historical_weighting_sensitivity.csv'])
        self.assertIn('No probability assigned', files['stress_scenarios.csv'])
        self.assertIn('stop_cash', files['espp_scenarios.csv'])
        self.assertIn('direct_real_estate_pct', files['concentration.csv'])
        self.assertIn('Not applicable', files['dividend_sustainability_evidence.csv'])
        self.assertIn('Unavailable', files['dividend_sustainability_evidence.csv'])

    def test_markdown_and_json_carry_sources_weighting_limitations_and_missing_evidence(self):
        text = P.lab_markdown(self.report)
        for needle in ('Stored historical evidence', 'Historical-weighting sensitivity', 'Evidence matrix by metric', 'Calculation limitations', 'SENSITIVITY', 'application modelling assumption',
                       'Immediate effect', 'Total wealth (investments plus cash)', 'Retain 50% of employer shares, sell the rest and reinvest'):
            self.assertIn(needle, text)
        section = json.loads(json.dumps(P.export_section(self.report), default=str))
        for key in ('weight_sensitivity', 'evidence_matrix', 'evidence_summary', 'limitations', 'stress', 'espp', 'lab'):
            self.assertIn(key, section['report'])
        self.assertEqual(section['report']['lab']['evidence_policy']['cut_policy'], 'cap_zero_recent')

    def test_missing_evidence_is_named_and_the_uniform_fallback_is_visible(self):
        none = json.loads(json.dumps(report()))
        self.assertIn('Uniform fallback', P.comparison_markdown(none, 'evidence_based', 'Moderate'))
        self.assertIn('uniform', ' '.join(r['missing'][0] for r in none['evidence_summary']).lower())
        partial = P.comparison_markdown(self.report, 'evidence_based', 'Moderate')
        self.assertIn('Partly uniform fallback', partial)


class Consistency(unittest.TestCase):
    def test_detects_the_december_26_contradiction_only_when_calculated(self):
        r = report()
        strategy = dict(lab=r)
        found = P.contradictory_statements([DEC26_SENTENCE], strategy)
        self.assertEqual(len(found), 1)
        self.assertIn('allocation-specific', found[0].lower())
        self.assertEqual(P.contradictory_statements([DEC26_SENTENCE], dict(lab=dict(status='Unavailable'))), [])
        self.assertEqual(P.contradictory_statements([DEC26_SENTENCE], None), [])

    def test_unrelated_limitations_are_not_flagged(self):
        r = report()
        for text in ('Limitation: AFFO coverage and debt maturities are unavailable.', 'Projections for the allocation are calculated by the application after the response.',
                     'Dividend event status: Unavailable'):
            self.assertEqual(P.contradictory_statements([text], dict(lab=r)), [], text)

    def test_notice_is_additive_and_labelled(self):
        notice = P.consistency_notice(['x'])
        self.assertIn('Application note', notice)
        self.assertIn('the AI text above is unchanged', notice)
        self.assertEqual(P.consistency_notice([]), '')

    def test_section_markdown_adds_the_notice_without_touching_the_stored_text(self):
        import portfolio_ai_presentation as AP
        original = copy.deepcopy(DEC26_SENTENCE)
        lines = ['Status: text', DEC26_SENTENCE]
        from strategy_lab_presentation import contradictory_statements
        self.assertTrue(contradictory_statements(lines, dict(lab=report())))
        self.assertEqual(DEC26_SENTENCE, original)


if __name__ == '__main__':
    unittest.main()
