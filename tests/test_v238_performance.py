"""v2.3.8 performance safeguards: the per-calculation simulation memo changes no number, is never shared between calculations and cannot leak a mutation (synthetic, offline)."""
import copy
import json
import unittest

import strategy_lab as L
import strategy_lab_report as R
from lab_settings import defaults
from tests.test_v236_lab import payload, RESEARCH, PROFILE, evidence_for
from tests.test_v236_presentation import ROWS


class SimulationMemo(unittest.TestCase):
    def setUp(self):
        self.inputs, _ = L.holding_inputs(payload()['holdings'], PROFILE, RESEARCH)
        self.scenario = L.SCENARIOS['Moderate']
        self.assumptions = L.resolve_assumptions(self.inputs, self.scenario, 'uniform')
        self.amounts = dict(AAA=60.0, RRR=40.0)

    def run_(self, amounts=None, horizons=(5, 10)):
        return L.project(self.inputs, self.assumptions, amounts or self.amounts, self.scenario, horizons)

    def test_a_hit_returns_exactly_what_a_fresh_run_returns(self):
        fresh = self.run_()
        with L.simulation_memo() as memo:
            first = self.run_()
            second = self.run_()
        self.assertEqual((memo['misses'], memo['hits']), (1, 1))
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(fresh, sort_keys=True))
        self.assertEqual(json.dumps(second, sort_keys=True), json.dumps(fresh, sort_keys=True))

    def test_a_caller_that_changes_its_result_cannot_change_a_later_hit(self):
        with L.simulation_memo():
            first = self.run_()
            expected = copy.deepcopy(first)
            first[0][5]['ending_portfolio_value'] = -1.0
            first[1]['value_steps'].append(0.0)
            again = self.run_()
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(expected, sort_keys=True))

    def test_different_inputs_are_different_runs(self):
        with L.simulation_memo() as memo:
            a = self.run_()
            b = self.run_(amounts=dict(AAA=61.0, RRR=40.0))
            c = self.run_(horizons=(5, 20))
        self.assertEqual((memo['misses'], memo['hits']), (3, 0))
        self.assertNotEqual(a[0][5]['ending_portfolio_value'], b[0][5]['ending_portfolio_value'])
        self.assertIn(20, c[0])

    def test_dictionary_order_is_part_of_the_key(self):
        with L.simulation_memo() as memo:
            self.run_(amounts=dict(AAA=60.0, RRR=40.0))
            self.run_(amounts=dict(RRR=40.0, AAA=60.0))               # a float sum can depend on order: never treated as the same run
        self.assertEqual((memo['misses'], memo['hits']), (2, 0))

    def test_nothing_is_remembered_outside_a_calculation_or_between_calculations(self):
        self.run_(); self.run_()
        with L.simulation_memo() as first:
            self.run_()
        with L.simulation_memo() as second:
            self.run_()
        self.assertEqual((first['hits'], second['hits']), (0, 0))
        self.assertIsNone(L._MEMO.get())

    def test_a_calculation_inside_another_shares_the_outer_memo(self):
        with L.simulation_memo() as outer:
            self.run_()
            with L.simulation_memo() as inner:
                self.assertIs(inner, outer)
                self.run_()
        self.assertEqual(outer['hits'], 1)


class PackageUnchanged(unittest.TestCase):
    def test_the_package_is_identical_with_and_without_the_memo(self):
        evidence = evidence_for(AAA=(.06, .05, ()), RRR=(-.05, -.02, (2023,)))
        p = payload()
        settings = defaults(); settings['user_amounts'] = dict(AAA=50.0, RRR=50.0)
        memoized = R.build_lab_package(p, comparison_rows=ROWS, settings=settings, evidence=evidence)
        self.assertIsNone(L._MEMO.get())
        # the same calculation with the memo disabled (every projection simulated)
        saved = L._memo_key
        L._memo_key = lambda *a: None
        try:
            plain = R.build_lab_package(p, comparison_rows=ROWS, settings=settings, evidence=evidence)
        finally:
            L._memo_key = saved
        strip = lambda report: json.dumps({k: v for k, v in report.items() if k not in ('snapshot', 'selection')}, sort_keys=True, default=repr)
        self.assertEqual(strip(memoized), strip(plain))


if __name__ == '__main__':
    unittest.main()
