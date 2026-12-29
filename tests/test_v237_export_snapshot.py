"""v2.3.7 export snapshot consistency: an export carries the completed calculation the owner reviewed (its own immutable inputs, timestamp and fingerprint),
never inputs re-read later (synthetic, offline; no network, database or provider)."""
import copy
import csv
import io
import json
import unittest
import zipfile

import lab_selection as SEL
import lab_settings
import lab_snapshot as SNAP
import strategy_lab_presentation as P
import strategy_lab_report as R
from tests.test_v236_lab import payload, RESEARCH, evidence_for
from tests.test_v236_presentation import ROWS

EVIDENCE = evidence_for(AAA=(.06, .05, ()), RRR=(-.05, -.02, (2023,)))
WEIGHTS = {}


def build(pl=None, evidence=None, **overrides):
    pl = pl or payload()
    pl['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=s) for t, s in RESEARCH.items()]
    settings = lab_settings.defaults()
    settings.update(user_amounts=dict(AAA=50.0, RRR=50.0), method='evidence_based', scenario='Moderate')
    settings.update(overrides)
    return R.build_lab_package(pl, comparison_rows=ROWS, settings=settings, evidence=EVIDENCE if evidence is None else evidence, fund_weights=WEIGHTS), pl, settings


def provenance(**kw):
    return dict(dict(source='the calculation displayed in this session', exported_at='2026-12-28T10:00:00Z', differences=None), **kw)


def displayed_value(view, method, scenario, strategy='A', horizon=10, metric='ending_portfolio_value'):
    return P.hz(P.runs(view, method, scenario)['strategies'][strategy], horizon)[metric]


def csv_value(text, method_label, scenario, strategy='A', horizon=10, metric='ending_portfolio_value'):
    for r in csv.DictReader(io.StringIO(text)):
        if r['assumption_set'] == method_label and r['scenario'] == scenario and r['strategy'] == strategy and int(r['horizon_years']) == horizon:
            return float(r[metric])
    raise AssertionError('row not found')


class SnapshotCapture(unittest.TestCase):
    def test_every_required_input_is_captured_and_immutable(self):
        view, pl, settings = build()
        snap = view['snapshot']
        before = json.dumps(snap, sort_keys=True)
        self.assertEqual(snap['schema'], SNAP.SCHEMA)
        for key in ('holdings', 'contributions', 'settings', 'evidence', 'fund_weights', 'captured_at'):
            self.assertIn(key, snap)
        self.assertTrue(snap['holdings'] and all(r['ticker'] and r['shares'] > 0 for r in snap['holdings']))
        self.assertEqual(set(snap['contributions']['strategies']) >= {'A', 'B'}, True)            # current and AI-recommended allocations
        self.assertEqual(snap['settings']['user_amounts'], dict(AAA=50.0, RRR=50.0))               # user-defined alternative
        for key in ('method', 'scenario', 'distribution_treatment', 'evidence_policy', 'espp_options', 'stress_config'):
            self.assertIn(key, snap['settings'])
        self.assertEqual(sorted(r['ticker'] for r in snap['evidence']), sorted(EVIDENCE))           # historical evidence with retrieval stamps
        self.assertTrue(all('retrieved_at' in r for r in snap['evidence']))
        # mutating the live inputs afterwards cannot change the record
        for h in pl['holdings']:
            h['current_price'] = (h.get('current_price') or 1) * 2
            h['market_value'] = (h.get('market_value') or 1) * 2
        settings['user_amounts']['AAA'] = 1.0
        EVIDENCE['AAA']['price_cagr'] = 0.99
        try:
            self.assertEqual(json.dumps(snap, sort_keys=True), before)
        finally:
            EVIDENCE['AAA']['price_cagr'] = .06
        json.dumps(snap, allow_nan=False)                                                            # JSON-safe

    def test_selection_carries_the_calculation_time_and_a_stable_fingerprint(self):
        view, _pl, _s = build()
        self.assertGreaterEqual(view['selection']['calculated_at'], view['snapshot']['captured_at'])         # inputs are frozen when the calculation starts, calculated_at is when it finished (rc2)
        again, _p, _s2 = build()
        self.assertEqual(SNAP.calculation_fingerprint(view), SNAP.calculation_fingerprint(again))     # same inputs and selection: same fingerprint
        other = R.merge_selection(view, R.build_selection_sections(payload(), comparison_rows=ROWS, settings=dict(lab_settings.defaults(), user_amounts=dict(AAA=50.0, RRR=50.0)),
                                                                   evidence=EVIDENCE, fund_weights=WEIGHTS, selection=SEL.normalize('uniform', 'Optimistic', 'reinvest')))
        self.assertNotEqual(SNAP.calculation_fingerprint(view), SNAP.calculation_fingerprint(other))   # another selection: another fingerprint
        self.assertEqual(other['snapshot'], view['snapshot'])                                        # ... over the same immutable inputs
        self.assertTrue(other['selection']['calculated_at'])
        changed, _p3, _s3 = build(user_amounts=dict(AAA=70.0, RRR=30.0))
        self.assertNotEqual(SNAP.calculation_fingerprint(view), SNAP.calculation_fingerprint(changed))   # another input: another fingerprint

    def test_live_differences(self):
        view, pl, _s = build()
        snap = view['snapshot']
        self.assertEqual(SNAP.live_differences(snap, pl, snap['contributions']['budget_biweekly']), [])
        live = copy.deepcopy(pl)
        live['holdings'][0]['current_price'] = (live['holdings'][0].get('current_price') or 1) + 5
        live['holdings'][0]['market_value'] = (live['holdings'][0].get('market_value') or 1) + 500
        diffs = SNAP.live_differences(snap, live, snap['contributions']['budget_biweekly'] + 10)
        self.assertTrue(any('prices or market values' in d for d in diffs) and any('budget' in d for d in diffs), diffs)
        live['holdings'] = live['holdings'][1:]
        self.assertTrue(any('no longer held' in d for d in SNAP.live_differences(snap, live)))


class ExportsMatchTheDisplayedCalculation(unittest.TestCase):
    """The numbers in every export equal the numbers of the displayed calculation, whatever changed afterwards."""

    def setUp(self):
        self.view, self.pl, self.settings = build()

    def test_numbers_in_csv_zip_json_and_markdown_equal_the_displayed_values(self):
        for method, label in (('evidence_based', 'Evidence-based'), ('uniform', 'Uniform assumptions')):
            for scenario in ('Conservative', 'Moderate', 'Optimistic'):
                expected = displayed_value(self.view, method, scenario)
                text = P.comparison_csv(self.view, provenance())
                self.assertAlmostEqual(csv_value(text, label, scenario), expected, places=4)
        zipped = P.lab_csv_files(self.view, provenance())
        self.assertAlmostEqual(csv_value(zipped['strategy_comparison.csv'], 'Evidence-based', 'Moderate', 'B', 20, 'annual_dividend_income'),
                               displayed_value(self.view, 'evidence_based', 'Moderate', 'B', 20, 'annual_dividend_income'), places=4)
        section = json.loads(json.dumps(P.export_section(self.view, provenance()), default=str))
        self.assertEqual(section['report']['lab']['methods']['evidence_based']['scenarios']['Moderate']['strategies']['A']['10']['ending_portfolio_value'],
                         displayed_value(self.view, 'evidence_based', 'Moderate'))
        md = P.lab_markdown(self.view, provenance=provenance())
        self.assertIn(P.money(displayed_value(self.view, 'evidence_based', 'Moderate')), md)
        baseline = self.view['stress']['A']['baseline'][10]                                              # the stress-test baseline carried in the JSON equals the main comparison
        self.assertAlmostEqual(section['report']['stress']['A']['baseline']['10']['ending_portfolio_value'], displayed_value(self.view, 'evidence_based', 'Moderate'), places=4)
        self.assertAlmostEqual(baseline['ending_portfolio_value'], displayed_value(self.view, 'evidence_based', 'Moderate'), places=4)

    def test_market_price_and_evidence_changes_after_the_calculation_do_not_change_the_export(self):
        before = (P.comparison_csv(self.view, provenance()), P.lab_markdown(self.view, provenance=provenance()), json.dumps(P.export_section(self.view, provenance()), default=str, sort_keys=True))
        live = copy.deepcopy(self.pl)
        for h in live['holdings']:
            h['current_price'] = (h.get('current_price') or 1) * 1.4
            h['market_value'] = (h.get('market_value') or 1) * 1.4
        changed_evidence = {t: dict(r, price_cagr=-.2, retrieved_at='2030-01-01T00:00:00Z') for t, r in EVIDENCE.items()}
        fresh, _p, _s = build(pl=live, evidence=changed_evidence)                                      # what a rebuild at export time would have produced
        self.assertNotEqual(displayed_value(fresh, 'evidence_based', 'Moderate'), displayed_value(self.view, 'evidence_based', 'Moderate'))
        self.assertNotEqual(SNAP.calculation_fingerprint(fresh), SNAP.calculation_fingerprint(self.view))
        after = (P.comparison_csv(self.view, provenance()), P.lab_markdown(self.view, provenance=provenance()), json.dumps(P.export_section(self.view, provenance()), default=str, sort_keys=True))
        self.assertEqual(before, after)                                                                # the export of the displayed view is byte-identical
        diffs = SNAP.live_differences(self.view['snapshot'], live)
        md = P.lab_markdown(self.view, provenance=provenance(differences=diffs))
        self.assertIn('differ from the Strategy Lab calculation snapshot', md)
        self.assertIn('prices or market values changed', md)

    def test_alternative_allocation_and_espp_changes_by_another_session_do_not_change_the_export(self):
        before = P.lab_markdown(self.view, provenance=provenance())
        other, _p, _s = build(user_amounts=dict(AAA=90.0, RRR=10.0), espp_options=dict(lab_settings.ESPP_DEFAULTS, retain_pct=35))       # saved by another session
        self.assertNotEqual(SNAP.calculation_fingerprint(other), SNAP.calculation_fingerprint(self.view))
        self.assertNotEqual(displayed_value(other, 'evidence_based', 'Moderate', 'C'), displayed_value(self.view, 'evidence_based', 'Moderate', 'C'))
        self.assertEqual(P.lab_markdown(self.view, provenance=provenance()), before)
        self.assertEqual(self.view['snapshot']['settings']['user_amounts'], dict(AAA=50.0, RRR=50.0))
        self.assertNotEqual((self.view['snapshot']['settings']['espp_options'] or {}).get('retain_pct'), 35)

    def test_each_export_names_the_calculation_time_fingerprint_and_source(self):
        fp = SNAP.calculation_fingerprint(self.view)
        stamp = self.view['selection']['calculated_at']
        prov = provenance(differences=[])
        md = P.lab_markdown(self.view, provenance=prov)
        self.assertIn(fp, md); self.assertIn(stamp.replace('T', ' ').rstrip('Z'), md); self.assertIn('same holdings and prices', md)
        rows = list(csv.DictReader(io.StringIO(P.comparison_csv(self.view, prov))))
        self.assertTrue(rows and {r['calculation_fingerprint'] for r in rows} == {fp} and {r['calculated_at_utc'] for r in rows} == {stamp})
        files = P.lab_csv_files(self.view, prov)
        self.assertIn('calculation_snapshot.csv', files)
        facts = dict(list(csv.reader(io.StringIO(files['calculation_snapshot.csv'])))[1:])
        self.assertEqual((facts['calculation_fingerprint'], facts['calculated_at_utc'], facts['method'], facts['scenario']), (fp, stamp, 'evidence_based', 'Moderate'))
        self.assertEqual(facts['live_portfolio_differs_from_snapshot'], 'no')
        section = P.export_section(self.view, prov)
        self.assertEqual(section['calculation_snapshot']['calculation_fingerprint'], fp)
        self.assertEqual(section['report']['snapshot']['schema'], SNAP.SCHEMA)
        self.assertEqual(next(csv.reader(io.StringIO(P.comparison_csv(self.view))))[:3], ['assumption_set', 'scenario', 'strategy'])        # the header still starts as before

    def test_a_merged_view_after_switching_methodology_exports_its_own_selection(self):
        sections = R.build_selection_sections(self.pl, comparison_rows=ROWS, settings=dict(self.settings, method='uniform'), evidence=EVIDENCE, fund_weights=WEIGHTS,
                                              selection=SEL.normalize('uniform', 'Conservative', 'reinvest'))
        view = R.merge_selection(self.view, sections)
        md = P.lab_markdown(view, provenance=provenance())
        self.assertRegex(md, r'Active selection\.\*\* Methodology: \*\*Uniform assumptions\*\*\. Scenario: \*\*Conservative\*\*')
        self.assertIn(SNAP.calculation_fingerprint(view), md)
        self.assertNotIn(SNAP.calculation_fingerprint(self.view), md)
        self.assertAlmostEqual(csv_value(P.comparison_csv(view, provenance()), 'Uniform assumptions', 'Conservative'), displayed_value(view, 'uniform', 'Conservative'), places=4)
        self.assertAlmostEqual(view['stress']['A']['baseline'][10]['ending_portfolio_value'], displayed_value(view, 'uniform', 'Conservative'), places=4)     # stress baseline = displayed comparison


class ExportState(unittest.TestCase):
    def test_states(self):
        state = SNAP.ExportState()
        self.assertEqual((state.status, state.view), ('none', None))
        sel = SEL.normalize('uniform', 'Moderate', 'reinvest')
        state.ready({'x': 1}, sel); self.assertEqual((state.status, state.view), (SNAP.STATUS_READY, {'x': 1}))
        state.pending(sel); self.assertEqual((state.status, state.view), (SNAP.STATUS_PENDING, None))      # an older result is never exportable while a newer one is pending
        state.failed(sel, 'RuntimeError'); self.assertEqual((state.status, state.view, state.detail), (SNAP.STATUS_FAILED, None, 'RuntimeError'))
        state.unavailable(sel, 'read-only'); self.assertEqual(state.status, SNAP.STATUS_UNAVAILABLE)
        state.reset(); self.assertEqual(state.status, 'none')


class ExportFilesAreWellFormed(unittest.TestCase):
    def test_zip_content_and_unavailable_variants(self):
        view, _p, _s = build()
        files = P.lab_csv_files(view, provenance())
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            for name, text in files.items():
                archive.writestr(name, text)
        with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
            names = archive.namelist()
        for required in ('strategy_comparison.csv', 'calculation_snapshot.csv', 'stress_scenarios.csv', 'distribution_sensitivity.csv', 'espp_scenarios.csv'):
            self.assertIn(required, names)
        self.assertEqual(P.export_section(dict(status='Unavailable', reason='x'), None)['status'], 'Unavailable')


if __name__ == '__main__':
    unittest.main()
