"""v2.3.7 Strategy Lab consistency: one selection (method, scenario, distribution treatment) drives every section (synthetic, offline)."""
import json
import unittest
from unittest.mock import patch

import lab_selection as SEL
import strategy_lab as L
import strategy_lab_audit as A
import strategy_lab_presentation as P
import strategy_lab_report as R
import strategy_stress as X
from lab_settings import defaults
from tests.test_v236_lab import payload, RESEARCH, evidence_for
from tests.test_v236_presentation import ROWS

EVIDENCE = evidence_for(AAA=(.06, .05, ()), RRR=(-.05, -.02, (2023,)))
USER = dict(AAA=dict(price_growth=.03, dividend_growth=.02), RRR=dict(total_return=.08))


def settings(method='uniform', scenario='Moderate', treatment='reinvest', user=False):
    s = defaults()
    s.update(user_amounts=dict(AAA=50.0, RRR=50.0), method=method, scenario=scenario, distribution_treatment=treatment)
    if user:
        s['user_assumptions'] = USER
    return s


def package(method='uniform', scenario='Moderate', treatment='reinvest', evidence=EVIDENCE, user=False):
    p = payload()
    p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
    return p, R.build_lab_package(p, comparison_rows=ROWS, settings=settings(method, scenario, treatment, user), evidence=evidence)


def main_run(report, method, scenario, strategy, horizon):
    return report['lab']['methods'][method]['scenarios'][scenario]['strategies'][strategy][horizon]


class SelectionModel(unittest.TestCase):
    def test_normalize_never_raises_and_labels_every_part(self):
        self.assertEqual(SEL.normalize('nonsense', 'x', 'y'), dict(method='uniform', scenario='Moderate', treatment='reinvest'))
        label = SEL.label(dict(method='evidence_based', scenario='Optimistic', treatment='retain'))
        for part in ('Evidence-based', 'Optimistic', 'retained as cash'):
            self.assertIn(part, label)
        self.assertNotEqual(SEL.key(dict(method='uniform', scenario='Moderate', treatment='reinvest')), SEL.key(dict(method='uniform', scenario='Moderate', treatment='retain')))

    def test_treatment_changes_only_the_distribution_flags(self):
        base, retained = SEL.scenarios_with_treatment('reinvest'), SEL.scenarios_with_treatment('retain')
        for name in base:
            self.assertTrue(base[name]['reinvest_dividends'])
            self.assertFalse(retained[name]['reinvest_dividends'])
            self.assertEqual({k: v for k, v in base[name].items() if k not in ('reinvest_dividends', 'dividend_cash_policy')},
                             {k: v for k, v in retained[name].items() if k not in ('reinvest_dividends', 'dividend_cash_policy')})

    def test_fingerprint_changes_with_assumptions_allocation_espp_and_evidence(self):
        base = SEL.fingerprint(settings(), EVIDENCE)
        self.assertEqual(base, SEL.fingerprint(settings(), EVIDENCE))
        self.assertNotEqual(base, SEL.fingerprint(settings(user=True), EVIDENCE))
        other = settings(); other['user_amounts'] = dict(AAA=10.0, RRR=90.0)
        self.assertNotEqual(base, SEL.fingerprint(other, EVIDENCE))
        espp = settings(); espp['espp_options'] = dict(retain_pct=10.0, hold_months=0, cost_pct=0.0, tax_pct=0.0)
        self.assertNotEqual(base, SEL.fingerprint(espp, EVIDENCE))
        self.assertNotEqual(base, SEL.fingerprint(settings(), None))

    def test_settings_persist_the_selection_and_reject_invalid_values(self):
        import lab_settings
        clean = lab_settings.validate(dict(method='evidence_based', scenario='Optimistic', distribution_treatment='retain'))
        self.assertEqual((clean['method'], clean['scenario'], clean['distribution_treatment']), ('evidence_based', 'Optimistic', 'retain'))
        for bad in (dict(scenario='Nope'), dict(distribution_treatment='x'), dict(method='x')):
            with self.assertRaises(ValueError):
                lab_settings.validate(bad)
        self.assertEqual(lab_settings.validate({})['distribution_treatment'], 'reinvest')


class BaselineEqualsMainComparison(unittest.TestCase):
    """The reported defect: the stress-test baseline used the method saved when the report was generated, not the selected one."""

    def test_every_method_scenario_horizon_and_strategy_baseline_equals_the_main_comparison(self):
        for method in ('uniform', 'evidence_based', 'user', 'equal_total_return'):
            for scenario in ('Conservative', 'Moderate', 'Optimistic'):
                _p, report = package(method, scenario, user=(method == 'user'))
                self.assertEqual(report['selection']['method'], method)
                self.assertEqual(report['stress_scenario'], dict(name=scenario, method=method, treatment='reinvest'))
                self.assertTrue(report['consistency']['ok'], (method, scenario))
                self.assertGreaterEqual(report['consistency']['checked'], 9)
                for strategy, block in report['stress'].items():
                    for horizon, base in block['baseline'].items():
                        main = main_run(report, method, scenario, strategy, horizon)
                        self.assertAlmostEqual(base['ending_portfolio_value'], main['ending_portfolio_value'], places=6, msg=(method, scenario, strategy, horizon))
                        self.assertAlmostEqual(base['annual_dividend_income'], main['annual_dividend_income'], places=6, msg=(method, scenario, strategy, horizon))

    def test_distribution_treatment_is_applied_to_main_and_stress_alike(self):
        for treatment in ('reinvest', 'retain'):
            _p, report = package('evidence_based', 'Moderate', treatment)
            self.assertTrue(report['consistency']['ok'], treatment)
            self.assertEqual(report['selection']['treatment'], treatment)
            snap = main_run(report, 'evidence_based', 'Moderate', 'A', 20)
            if treatment == 'retain':
                self.assertGreater(snap['dividends_retained_cash'], 0)
                self.assertEqual(snap['dividends_reinvested'], 0)
            else:
                self.assertGreater(snap['dividends_reinvested'], 0)
        _p, a = package('evidence_based', 'Moderate', 'reinvest')
        _p, b = package('evidence_based', 'Moderate', 'retain')
        self.assertNotAlmostEqual(main_run(a, 'evidence_based', 'Moderate', 'A', 20)['annual_dividend_income'], main_run(b, 'evidence_based', 'Moderate', 'A', 20)['annual_dividend_income'], places=2)

    def test_the_selected_method_changes_the_stress_baseline_and_the_sections_follow(self):
        _p, uniform = package('uniform')
        _p, evidence = package('evidence_based')
        self.assertNotAlmostEqual(uniform['stress']['A']['baseline'][20]['ending_portfolio_value'], evidence['stress']['A']['baseline'][20]['ending_portfolio_value'], places=2)
        self.assertEqual(evidence['espp']['selected_lens'], 'evidence_based')
        self.assertIn('evidence_based', evidence['espp'])
        self.assertIn('equal_total_return', evidence['espp'])                          # the labelled diagnostic lens
        self.assertEqual(list(evidence['holding_reconciliation']), ['evidence_based'])
        self.assertEqual(evidence['distribution_sensitivity']['method'], 'evidence_based')
        self.assertEqual(uniform['distribution_sensitivity']['method'], 'uniform')
        self.assertEqual(evidence['gap'][20]['method'], 'evidence_based')
        # holding reconciliation (the selected method) ends where the main comparison ends
        rows = [r for r in evidence['holding_reconciliation']['evidence_based']['rows'] if r['strategy'] == 'A' and r['years'] == 20]
        self.assertAlmostEqual(sum(r['end_value'] for r in rows), main_run(evidence, 'evidence_based', 'Moderate', 'A', 20)['invested_value'], places=4)
        # the ESPP "retain all" row equals the main comparison of the current strategy
        retain = next(r for r in evidence['espp']['evidence_based']['rows'] if r['key'] == 'retain_all')
        self.assertAlmostEqual(retain['horizons'][20]['ending_portfolio_value'], main_run(evidence, 'evidence_based', 'Moderate', 'A', 20)['ending_portfolio_value'], places=6)
        # distribution-sensitivity baseline variant IS the main comparison
        base = next(v for v in evidence['distribution_sensitivity']['variants'] if v['key'] == 'A')
        self.assertAlmostEqual(base['results']['A'][20]['total_wealth'], main_run(evidence, 'evidence_based', 'Moderate', 'A', 20)['ending_portfolio_value'], places=6)


class SectionsFollowTheSelection(unittest.TestCase):
    """merge_selection is what the page uses after a selection change: every dependent section is replaced, none is left over."""

    @classmethod
    def setUpClass(cls):
        cls.payload, cls.base = package('uniform', 'Moderate')

    def sections(self, method, scenario, treatment='reinvest', user=False):
        return R.build_selection_sections(self.payload, comparison_rows=ROWS, settings=settings('uniform', 'Moderate', 'reinvest', user), evidence=EVIDENCE,
                                          selection=dict(method=method, scenario=scenario, treatment=treatment))

    def test_transitions_in_both_directions_never_leave_a_stale_section(self):
        view = self.base
        for method, scenario in (('evidence_based', 'Moderate'), ('uniform', 'Moderate'), ('evidence_based', 'Conservative'), ('evidence_based', 'Optimistic'), ('uniform', 'Optimistic')):
            view = R.merge_selection(view, self.sections(method, scenario))
            self.assertEqual((view['selection']['method'], view['selection']['scenario']), (method, scenario))
            self.assertTrue(view['consistency']['ok'], (method, scenario))
            for strategy in view['stress']:
                for horizon, base in view['stress'][strategy]['baseline'].items():
                    main = main_run(view, method, scenario, strategy, horizon)
                    self.assertAlmostEqual(base['ending_portfolio_value'], main['ending_portfolio_value'], places=6)
            self.assertIn(SEL.METHOD_LABELS[method], P.stress_markdown(view, 'A', 10))
            self.assertIn(scenario, P.stress_markdown(view, 'A', 10))
            self.assertTrue(any(METHOD in s for s in view['interpretation'] for METHOD in [SEL.METHOD_LABELS[method]]))
            self.assertIn('matches the main strategy comparison', P.stress_markdown(view, 'A', 10))

    def test_evidence_based_to_user_defined(self):
        view = R.merge_selection(self.base, self.sections('evidence_based', 'Moderate'))
        user = R.merge_selection(view, self.sections('user', 'Moderate', user=True))
        # the 'user' method needs saved user assumptions in the SETTINGS the lab was built with
        _p, built = package('user', 'Moderate', user=True)
        self.assertEqual(user['selection']['method'], 'user')
        self.assertTrue(built['consistency']['ok'])
        self.assertEqual(built['selection']['fallback_reason'], None)

    def test_unavailable_user_method_falls_back_visibly_not_silently(self):
        _p, report = package('user', 'Moderate', user=False)
        self.assertEqual(report['selection']['requested_method'], 'user')
        self.assertEqual(report['selection']['method'], 'uniform')
        self.assertIn('not saved', report['selection']['fallback_reason'])
        self.assertIn('not saved', P.selection_line(report))

    def test_selection_change_makes_no_market_or_ai_request(self):
        import socket
        with patch.object(socket.socket, 'connect', side_effect=AssertionError('network used')), patch('socket.getaddrinfo', side_effect=AssertionError('dns used')):
            for method in ('uniform', 'evidence_based', 'equal_total_return'):
                R.merge_selection(self.base, self.sections(method, 'Optimistic'))

    def test_exports_carry_the_selection_for_every_dependent_section(self):
        _p, report = package('evidence_based', 'Optimistic')
        report = json.loads(json.dumps(report))
        text = P.lab_markdown(report)
        self.assertIn('Active selection', text)
        self.assertIn('Methodology: **Evidence-based**. Scenario: **Optimistic**', text)
        for heading in ('### Stress tests', '### ESPP strategies', '### Distribution-sustainability sensitivity', '### Holding-by-holding reconciliation'):
            index = text.index(heading)
            self.assertIn('Evidence-based', text[index:index + 900], heading)
        files = P.lab_csv_files(report)
        for name in ('stress_scenarios.csv', 'espp_scenarios.csv', 'distribution_sensitivity.csv', 'holding_reconciliation.csv'):
            head = files[name].splitlines()[:2]
            self.assertIn('selected_assumption_set', head[0], name)
            self.assertIn('Evidence-based', head[1], name)
            self.assertIn('Optimistic', head[1], name)
        section = P.export_section(report)
        self.assertEqual(section['report']['selection']['method'], 'evidence_based')


class NoNetworkOrWrites(unittest.TestCase):
    def test_building_sections_never_touches_holdings_or_the_settings_file(self):
        import copy
        p = payload()
        before = copy.deepcopy(p)
        R.build_selection_sections(p, comparison_rows=ROWS, settings=settings('evidence_based'), evidence=EVIDENCE, selection=dict(method='evidence_based', scenario='Moderate', treatment='reinvest'))
        self.assertEqual(p, before)


if __name__ == '__main__':
    unittest.main()
