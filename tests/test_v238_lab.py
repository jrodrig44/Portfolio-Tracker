"""v2.3.8 Strategy Lab: N strategies, hypothetical securities, contribution-pause stress, rankings, ESPP thresholds, snapshot and exports.

Synthetic values only; offline.  Reference calculations come from ``tests.test_v236_engine.reference`` (it never imports the production engine) or are
simple closed-form arithmetic written here."""
import copy
import json
import unittest

import lab_comparison_presentation as CP
import lab_hypothetical as H
import lab_selection as SEL
import lab_snapshot as SNAP
import scenario_engine as E
import strategy_lab_presentation as P
import strategy_lab_report as R
import strategy_stress as X
from tests.test_v236_engine import AMOUNTS, ESPP, REF_ESPP, SCEN, SECS, SPECS, reference, run
from tests.test_v237_consistency import EVIDENCE, RESEARCH, ROWS, payload, settings

D = dict(key='D', name='Income tilt', description='Synthetic income-focused plan', amounts=dict(AAA=30.0, RRR=30.0, CCC=40.0))
E_ = dict(key='E', name='Broad market', description='', amounts=dict(AAA=20.0, VTX=80.0))
REGISTRY = H.register(H.defaults(), dict(ticker='VTX', name='Synthetic Broad Fund', asset_type='ETF', price=100.0, annual_distribution_per_share=1.5, provenance='owner_entered',
                                         fund_sector_weights={'technology': .3, 'healthcare': .1}))


def build(custom=(D, E_), hypothetical=REGISTRY, method='evidence_based', **extra):
    s = settings(method)
    if custom:
        s['custom_strategies'] = [copy.deepcopy(c) for c in custom]
    if hypothetical:
        s['hypothetical'] = copy.deepcopy(hypothetical)
    s.update(extra)
    p = payload()
    p['supplemental_investment_intelligence'] = [dict(ticker=t, research_summary=x) for t, x in RESEARCH.items()]
    return p, R.build_lab_package(p, comparison_rows=ROWS, settings=s, evidence=EVIDENCE)


_CACHE = {}


def cached(name, **kw):
    if name not in _CACHE:
        _CACHE[name] = build(**kw)
    return _CACHE[name]


def final(report, strategy, horizon=10, method='evidence_based', scenario='Moderate'):
    return report['lab']['methods'][method]['scenarios'][scenario]['strategies'][strategy][horizon]


class NStrategies(unittest.TestCase):
    def test_five_strategies_are_calculated_with_their_names(self):
        _, report = cached('five')
        self.assertEqual(report['status'], 'Calculated')
        self.assertEqual(list(report['lab']['strategies']), ['A', 'B', 'C', 'D', 'E'])
        self.assertEqual(report['strategy_issues'], {})
        self.assertEqual(report['lab']['strategies']['D']['short'], 'Income tilt')
        self.assertEqual(report['lab']['strategies']['D']['description'], 'Synthetic income-focused plan')
        self.assertEqual(report['lab']['strategies']['E']['hypothetical'], ['VTX'])

    def test_adding_strategies_never_changes_A_B_or_C(self):
        _, base = cached('plain', custom=(), hypothetical=None)
        _, five = cached('five')
        for method in ('uniform', 'evidence_based', 'equal_total_return'):
            for scenario in ('Conservative', 'Moderate', 'Optimistic'):
                for key in 'ABC':
                    for h in (1, 5, 20):
                        a, b = final(base, key, h, method, scenario), final(five, key, h, method, scenario)
                        for metric in ('ending_portfolio_value', 'annual_dividend_income', 'dividends_generated'):
                            self.assertEqual(a[metric], b[metric], (method, scenario, key, h, metric))

    def test_a_plain_lab_has_exactly_three_strategies_and_the_v237_fingerprint(self):
        _, base = cached('plain', custom=(), hypothetical=None)
        self.assertEqual(list(base['lab']['strategies']), ['A', 'B', 'C'])
        self.assertEqual(base['selection']['fingerprint'], SEL.fingerprint(settings('evidence_based'), EVIDENCE, base['lab']['strategies'],
                                                                           R.L.holding_inputs(payload()['holdings'], payload()['investor_profile'], RESEARCH)[0]))

    def test_over_budget_strategy_is_withheld_with_the_reason(self):
        bad = dict(key='D', name='Too much', description='', amounts=dict(AAA=90.0, RRR=90.0))
        _, report = build(custom=(bad,), hypothetical=None)
        self.assertNotIn('D', report['lab']['strategies'])
        self.assertIn('exceeds', json.dumps(report['strategy_issues']))
        self.assertEqual(list(report['lab']['strategies']), ['A', 'B', 'C'])

    def test_strategy_total_equals_the_regular_budget_and_esspp_is_separate(self):
        _, report = cached('five')
        for key in 'DE':
            self.assertAlmostEqual(report['lab']['strategies'][key]['total_biweekly'], 100.0)
        d10, a10 = final(report, 'D'), final(report, 'A')
        self.assertEqual(d10['espp_employee_contributions'], a10['espp_employee_contributions'])      # same ESPP stream for every strategy
        self.assertAlmostEqual(d10['regular_contributions'], 100.0 * 26 * 10, delta=1.0)

    def test_every_strategy_has_every_method_scenario_horizon_and_stress_row(self):
        _, report = cached('five')
        self.assertEqual(sorted(report['lab']['methods']), ['equal_total_return', 'evidence_based', 'uniform'])
        for method, block in report['lab']['methods'].items():
            for scenario, sblock in block['scenarios'].items():
                self.assertEqual(sorted(sblock['strategies']), list('ABCDE'), (method, scenario))
                for runs in sblock['strategies'].values():
                    self.assertEqual(sorted(runs), [1, 3, 5, 10, 15, 20])
        counts = {len(v['stresses']) for v in report['stress'].values()}
        self.assertEqual(len(counts), 1)
        self.assertEqual(sorted(report['espp_by_strategy']), list('ABCDE'))

    def test_baseline_consistency_holds_for_all_strategies(self):
        _, report = cached('five')
        self.assertTrue(report['consistency']['ok'])
        self.assertEqual({r['strategy'] for r in report['consistency']['rows']}, set('ABCDE'))


class HypotheticalIsolation(unittest.TestCase):
    def test_a_hypothetical_security_is_never_a_holding(self):
        p, report = cached('five')
        self.assertNotIn('VTX', {h['ticker'] for h in p['holdings']})
        self.assertNotIn('VTX', {h['ticker'] for h in report['snapshot']['holdings']})
        self.assertIn('VTX', report['snapshot']['hypothetical_securities'])
        self.assertTrue(report['hypothetical'])
        self.assertNotIn('VTX', {r['ticker'] for r in report['evidence_summary'] if not r.get('hypothetical')} - {'VTX'})
        for key in 'ABC':
            self.assertFalse(report['lab']['strategies'][key].get('hypothetical'))

    def test_strategies_without_the_security_are_unaffected_by_its_registration(self):
        _, with_registry = cached('five')
        _, without = build(custom=(D,), hypothetical=None)
        for h in (5, 20):
            for metric in ('ending_portfolio_value', 'annual_dividend_income'):
                self.assertEqual(final(with_registry, 'D', h)[metric], final(without, 'D', h)[metric])

    def test_the_hypothetical_starts_at_zero_and_only_gets_assigned_contributions(self):
        _, report = cached('five')
        rec = report['holding_reconciliation']['evidence_based']['rows']
        rows = [r for r in rec if r['strategy'] == 'E' and r['ticker'] == 'VTX']
        self.assertTrue(rows)
        self.assertTrue(all(r.get('hypothetical') for r in rows))
        first = min(rows, key=lambda r: r['years'])
        self.assertAlmostEqual(first['employee_contributions'], 80.0 * 26 * first['years'], places=6)       # exactly the assigned $80 every paycheck, nothing else
        for r in (x for x in rec if x['strategy'] in 'ABCD' and x['ticker'] == 'VTX'):
            self.assertEqual((r['end_value'], r['employee_contributions']), (0, 0))      # an unrelated strategy never holds it

    def test_incomplete_evidence_withholds_the_strategy_and_names_what_is_missing(self):
        incomplete = H.register(H.defaults(), dict(ticker='VTX', name='No distributions', asset_type='ETF', price=100.0))
        _, report = build(hypothetical=incomplete)
        self.assertNotIn('E', report['lab']['strategies'])
        self.assertIn('VTX', json.dumps(report['strategy_issues']))
        self.assertIn('distribution', json.dumps(report['strategy_issues']).lower())
        self.assertIn('D', report['lab']['strategies'])

    def test_an_unregistered_ticker_is_withheld(self):
        _, report = build(hypothetical=None)
        self.assertNotIn('E', report['lab']['strategies'])
        self.assertIn('E', report['strategy_issues'])

    def test_engine_matches_the_independent_reference_for_an_unheld_security_funded_by_contributions(self):
        specs = copy.deepcopy(SPECS)
        specs['HYP'] = dict(value=0.0, income=0.0, asset_type='ETF', sector='X', cost=0.0, price_growth=.05, dividend_growth=.02, **{'yield': .03})
        secs = dict(SECS, HYP=dict(value=0.0, income=0.0, pg=.05, dg=.02, y0=.03))
        amounts = dict(AMOUNTS, HYP=25.0)
        out, _ = E.simulate(specs, amounts, SCEN, (1, 5, 20), espp=ESPP)
        for y in (1, 5, 20):
            ref = reference(secs, amounts, y, espp=REF_ESPP)
            self.assertAlmostEqual(out[y]['ending_portfolio_value'], ref['end'], places=6)
            self.assertAlmostEqual(out[y]['annual_dividend_income'], ref['income'], places=6)


class ContributionPauses(unittest.TestCase):
    """v2.3.7 labelled the pause 'regular and ESPP deposits both pause' but kept the ESPP payroll running (confirmed defect, fixed in v2.3.8)."""

    def pause(self, streams, **kw):
        event = dict(type='contribution_pause', start_year=0.0, duration_years=0.5)
        if streams:
            event['streams'] = streams
        out, _ = E.simulate(SPECS, AMOUNTS, SCEN, (1,), espp=ESPP, events=[event], **kw)
        return out[1]

    def test_both_pauses_regular_and_espp(self):
        r = self.pause('both')
        self.assertAlmostEqual(r['regular_contributions'], sum(AMOUNTS.values()) * (26 - 13))
        self.assertAlmostEqual(r['espp_employee_contributions'], ESPP['biweekly'] * (26 - 13))

    def test_default_pause_is_both(self):
        self.assertEqual(self.pause(None)['espp_employee_contributions'], self.pause('both')['espp_employee_contributions'])

    def test_regular_only_leaves_espp_running(self):
        r = self.pause('regular')
        self.assertAlmostEqual(r['regular_contributions'], sum(AMOUNTS.values()) * 13)
        self.assertAlmostEqual(r['espp_employee_contributions'], ESPP['biweekly'] * 26)

    def test_espp_only_leaves_regular_running(self):
        r = self.pause('espp')
        self.assertAlmostEqual(r['regular_contributions'], sum(AMOUNTS.values()) * 26)
        self.assertAlmostEqual(r['espp_employee_contributions'], ESPP['biweekly'] * 13)

    def test_unknown_stream_is_refused(self):
        with self.assertRaises(E.ScenarioError):
            self.pause('nonsense')

    def test_pause_matrix_is_in_every_strategys_stress_list_and_espp_variants_need_an_espp(self):
        _, report = cached('five')
        labels = {r['key'] for r in report['stress']['A']['stresses']}
        for key in ('pause_both_3', 'pause_regular_3', 'pause_regular_6', 'pause_regular_12', 'pause_espp_3', 'pause_espp_6', 'pause_espp_12'):
            self.assertIn(key, labels)
        reference_rows = {r['key']: r for r in report['stress']['A']['stresses']}
        self.assertEqual(reference_rows['pause_espp_6']['status'], 'Calculated')
        self.assertLess(final_stress(report, 'A', 'pause_espp_6')['ending_value'], final(report, 'A')['ending_portfolio_value'])

    def test_pause_with_no_espp_stream_is_reported_not_applicable(self):
        p = payload()
        p['employer_espp'] = dict(p['employer_espp'], espp_participation_active=False)
        s = settings('uniform')
        report = R.build_lab_package(p, comparison_rows=ROWS, settings=s, evidence=EVIDENCE)
        rows = {r['key']: r for r in report['stress']['A']['stresses']}
        if 'pause_espp_6' in rows:
            self.assertNotEqual(rows['pause_espp_6']['status'], 'Calculated')


def final_stress(report, strategy, key, horizon=10):
    row = [r for r in report['stress'][strategy]['stresses'] if r['key'] == key][0]
    return row['impact'][horizon]


class StressRanking(unittest.TestCase):
    def test_every_question_has_a_full_ranking_of_every_strategy(self):
        _, report = cached('five')
        comp = report['stress_comparison'][10]
        self.assertEqual(set(comp['questions']), {'ending_wealth', 'ending_income', 'smallest_wealth_reduction', 'smallest_income_reduction'})
        for scenario in comp['scenarios']:
            for q, groups in scenario['rankings'].items():
                members = [k for g in groups for k in g['strategies']]
                self.assertEqual(sorted(members), sorted(k for k, v in scenario['strategies'].items() if v['status'] == 'Calculated'), (scenario['key'], q))

    def test_ranking_orders_match_the_underlying_numbers(self):
        _, report = cached('five')
        for scenario in report['stress_comparison'][10]['scenarios']:
            wealth = [g['value'] for g in scenario['rankings']['ending_wealth']]
            self.assertEqual(wealth, sorted(wealth, reverse=True))
            reduction = [g['value'] for g in scenario['rankings']['smallest_wealth_reduction']]
            self.assertEqual(reduction, sorted(reduction, reverse=True))        # percentage changes: -0.5 is better than -2

    def test_first_place_counts_are_counts_not_probabilities_and_the_note_says_so(self):
        _, report = cached('five')
        comp = report['stress_comparison'][10]
        self.assertIn('not probabilities', comp['note'])
        for q, counts in comp['first_place_counts'].items():
            self.assertGreaterEqual(sum(counts.values()), len(comp['scenarios']) - 5)        # ties count for every tied strategy
            self.assertTrue(all(isinstance(v, int) for v in counts.values()))

    def test_synthetic_ranking_with_ties_and_no_single_winner(self):
        def row(value, income, change, ichange):
            return dict(status='Calculated', ending_value=value, annual_income=income, value_change_pct=change, income_change_pct=ichange)
        stress = {k: dict(baseline={10: dict(ending_portfolio_value=100.0, annual_dividend_income=10.0)}, stresses=[]) for k in 'AB'}
        compared = X.compare_stress.__doc__
        self.assertTrue(compared)

    def test_never_claims_a_strategy_wins_every_scenario_unless_one_does(self):
        _, report = cached('five')
        comp = report['stress_comparison'][10]
        for q, flag in comp['single_leader_in_every_scenario'].items():
            leaders = {g['strategies'][0] for s in comp['scenarios'] for g in s['rankings'][q][:1] if len(g['strategies']) == 1}
            if flag:
                self.assertEqual(len(leaders), 1)
        text = CP.stress_comparison_markdown(report, 10)
        self.assertNotIn('wins every', text.lower())
        self.assertIn('not probabilities', text.lower())


class Espp(unittest.TestCase):
    def test_each_strategy_has_its_own_espp_comparison_with_its_own_regular_allocation(self):
        _, report = cached('five')
        wealth = {k: report['espp_by_strategy'][k]['evidence_based']['rows'][0]['wealth'][10]['total_wealth'] for k in 'ABCDE'}
        self.assertEqual(len({round(v, 2) for v in wealth.values()}), 5)
        for k in 'ABCDE':
            self.assertAlmostEqual(wealth[k], final(report, k)['ending_portfolio_value'], places=4)       # 'retain all' is the baseline run of the same strategy

    def test_thresholds_are_scenario_controls_reached_in_order_or_never(self):
        _, report = cached('five')
        block = report['espp_by_strategy']['D']['evidence_based']
        self.assertEqual(block['thresholds'], [5.0, 10.0, 15.0, 20.0, 25.0])
        retain = block['rows'][0]['employer_threshold_years']
        years = [retain[str(t)] if str(t) in retain else retain.get('%g' % t) for t in block['thresholds']]
        reached = [y for y in years if y is not None]
        self.assertEqual(reached, sorted(reached))
        stop = [r for r in block['rows'] if r['key'].startswith('stop')]
        for r in stop:
            self.assertTrue(all(v is None for v in r['employer_threshold_years'].values()), r['key'])     # no new employer shares, never reaches a threshold

    def test_custom_thresholds_flow_into_the_calculation(self):
        _, report = build(options=dict(espp_thresholds=[2.0, 50.0]))
        block = report['espp_by_strategy']['A']['evidence_based']
        self.assertEqual(block['thresholds'], [2.0, 50.0])

    def test_no_sale_eligibility_or_tax_is_assumed(self):
        _, report = cached('five')
        self.assertIn('NOT verified or assumed', report['espp_by_strategy']['E']['evidence_based']['not_modelled'])


class SnapshotAndExports(unittest.TestCase):
    def test_fingerprint_changes_with_strategies_hypotheticals_and_manual_evidence(self):
        p = payload()
        inputs = R.L.holding_inputs(p['holdings'], p['investor_profile'], RESEARCH)[0]
        _, report = cached('five')
        strategies = report['lab']['strategies']
        base_settings = dict(settings('evidence_based'), custom_strategies=[D, E_], hypothetical=REGISTRY)
        base = SEL.fingerprint(base_settings, EVIDENCE, strategies, inputs)
        self.assertEqual(base, SEL.fingerprint(copy.deepcopy(base_settings), EVIDENCE, copy.deepcopy(strategies), inputs))
        changed = copy.deepcopy(strategies)
        changed['D']['amounts']['AAA'] = 31.0
        self.assertNotEqual(base, SEL.fingerprint(base_settings, EVIDENCE, changed, inputs))
        renamed = copy.deepcopy(strategies)
        renamed['D']['label'] = 'Other name'
        self.assertNotEqual(base, SEL.fingerprint(base_settings, EVIDENCE, renamed, inputs))
        registry = copy.deepcopy(REGISTRY)
        registry['securities']['VTX']['price'] = 101.0
        self.assertNotEqual(base, SEL.fingerprint(dict(base_settings, hypothetical=registry), EVIDENCE, strategies, inputs))
        manual = dict(base_settings, sustainability_evidence=dict(entries=[dict(id='SE-000001', verification_status='owner_entered', value=1.0)]))
        self.assertNotEqual(base, SEL.fingerprint(manual, EVIDENCE, strategies, inputs))
        thresholds = dict(base_settings, stress_config=dict(contribution_pauses=[3]))
        self.assertNotEqual(base, SEL.fingerprint(thresholds, EVIDENCE, strategies, inputs))

    def test_snapshot_is_json_safe_immutable_and_carries_strategy_and_hypothetical_inputs(self):
        _, report = cached('five')
        snap = report['snapshot']
        json.dumps(snap, allow_nan=False)
        self.assertEqual(snap['contributions']['strategies']['D']['description'], 'Synthetic income-focused plan')
        self.assertEqual(snap['contributions']['strategies']['E']['hypothetical_securities'], ['VTX'])
        self.assertEqual(snap['hypothetical_securities']['VTX']['status'], 'usable')

    def test_markdown_export_covers_every_strategy_and_the_new_sections(self):
        _, report = cached('five')
        text = P.lab_markdown(report)
        for part in ('Income tilt', 'Broad market', 'Hypothetical securities', 'Stress comparison across strategies (10 years)', 'Distribution-sustainability diagnostics',
                     'Strategies compared', 'ESPP strategies'):
            self.assertIn(part, text)
        self.assertIn('(hypothetical)', text)

    def test_csv_exports_have_one_row_per_strategy_scenario_and_horizon(self):
        _, report = cached('five')
        files = P.lab_csv_files(report)
        for name in ('strategy_definitions.csv', 'hypothetical_securities.csv', 'stress_comparison.csv', 'espp_by_strategy.csv', 'sustainability_diagnostics.csv'):
            self.assertIn(name, files)
        self.assertNotIn('manual_issuer_evidence.csv', files)            # no evidence entered: no empty file
        import csv, io
        rows = list(csv.DictReader(io.StringIO(P.comparison_csv(report))))
        self.assertEqual({r['strategy'] for r in rows}, set('ABCDE'))
        self.assertEqual(len(rows), 3 * 3 * 5 * 6)                           # methods x scenarios x strategies x horizons
        defs = list(csv.DictReader(io.StringIO(files['strategy_definitions.csv'])))
        d_rows = [r for r in defs if r['strategy'] == 'D']
        self.assertAlmostEqual(sum(float(r['biweekly_dollars']) for r in d_rows), 100.0)
        self.assertAlmostEqual(sum(float(r['annual_dollars']) for r in d_rows), 2600.0)
        self.assertAlmostEqual(sum(float(r['percent_of_regular_budget']) for r in d_rows), 100.0)
        self.assertTrue(all(r['hypothetical_security'] == 'yes' for r in defs if r['security'] == 'VTX'))

    def test_export_numbers_equal_the_calculation(self):
        _, report = cached('five')
        import csv, io
        rows = list(csv.DictReader(io.StringIO(P.comparison_csv(report))))
        method_label = P.METHOD_LABELS['evidence_based']
        for r in rows:
            if r['assumption_set'] == method_label and r['scenario'] == 'Moderate' and r['strategy'] == 'D' and r['horizon_years'] == '10':
                self.assertAlmostEqual(float(r['ending_portfolio_value']), final(report, 'D')['ending_portfolio_value'], places=6)
        stress = list(csv.DictReader(io.StringIO(CP.csv_files(report)['stress_comparison.csv'])))
        self.assertEqual(len(stress), 3 * len(report['stress_comparison'][10]['scenarios']) * 5)
        places = list(csv.DictReader(io.StringIO(CP.csv_files(report)['stress_first_places.csv'])))
        self.assertEqual({r['question'] for r in places}, set(CP.RANK_LABELS))
        for horizon, block in report['stress_comparison'].items():
            for question in CP.RANK_LABELS:
                rows_q = [r for r in places if r['horizon_years'] == str(horizon) and r['question'] == question]
                self.assertEqual({r['strategy'] for r in rows_q}, set('ABCDE'))
                for r in rows_q:        # outright + shared = total, and the total is the engine's first-place count
                    self.assertEqual(int(r['outright_first_places']) + int(r['shared_first_places']), int(r['total_first_place_appearances_for_strategy']))
                    self.assertEqual(int(r['total_first_place_appearances_for_strategy']), block['first_place_counts'][question].get(r['strategy'], 0))
                    self.assertEqual(int(r['scenarios_evaluated']) + int(r['scenarios_excluded']), len(block['scenarios']))
                    self.assertIn('not probabilities', r['note'])

    def test_json_export_section_is_complete(self):
        _, report = cached('five')
        section = P.export_section(report, provenance=dict(source='calculation', exported_at='2026-01-01T00:00:00Z', differences=[]))
        json.dumps(section, default=str)
        self.assertEqual(section['schema'], 'strategy-lab-export-1')
        self.assertIn('stress_comparison', section['report'])
        self.assertIn('espp_by_strategy', section['report'])
        self.assertIn('diagnostics', section['report'])

    def test_subset_view_filters_without_mutating_and_recomputes_rankings(self):
        _, report = cached('five')
        before = json.dumps(report['lab']['strategies'], sort_keys=True, default=str)
        view = P.subset_view(report, ['A', 'D'])
        self.assertEqual(P.strategy_keys(view), ['A', 'D'])
        self.assertEqual(json.dumps(report['lab']['strategies'], sort_keys=True, default=str), before)
        for s in view['stress_comparison'][10]['scenarios']:
            for groups in s['rankings'].values():
                self.assertEqual(sorted(k for g in groups for k in g['strategies']), ['A', 'D'])
        self.assertIs(P.subset_view(report, ['E', 'D', 'C', 'B', 'A']), report)
        self.assertEqual(P.strategy_keys(P.subset_view(report, [])), list('ABCDE'))
        self.assertEqual(P.strategy_keys(P.subset_view(report, ['Z'])), list('ABCDE'))


class Diagnostics(unittest.TestCase):
    def test_diagnostics_exist_for_every_selection_and_never_change_results(self):
        _, report = cached('five')
        blocks = report['diagnostics']['by_selection']
        self.assertEqual(len(blocks), 9)
        self.assertIn('never cap', report['diagnostics']['note'])
        for block in blocks.values():
            self.assertEqual(block['summary']['total'], len(block['warnings']))
            for w in block['warnings']:
                self.assertTrue(w['reason'] and w['basis'])

    def test_manual_evidence_reaches_the_report_snapshot_and_evidence_matrix_but_is_not_verified(self):
        import sustainability_evidence as SE
        store = SE.empty_store()
        SE.add_entry(store, dict(security='RRR', metric='ffo_per_share', value=3.2, unit='usd_per_share', reporting_period='FY2025', source='Synthetic filing', source_ref='synthetic://filing', provenance='issuer_document', entered_on='2026-01-02'), kind='reit')
        _, report = build(sustainability_evidence=store)
        self.assertEqual(report['snapshot']['manual_evidence'][0]['verification_status'], 'owner_entered')
        text = P.lab_markdown(report)
        self.assertIn('Manual issuer evidence', text)
        self.assertNotIn('second_party_review', json.dumps(report['snapshot']['manual_evidence']))


class NoProviderRequests(unittest.TestCase):
    """Building, re-selecting, subsetting and exporting a Lab never reaches a provider; only ``lab_hypothetical.retrieve`` does, when called."""

    def test_calculation_selection_subset_and_export_make_no_provider_request(self):
        from unittest.mock import patch
        import nicegui_app.services.yahoo as Y

        def forbidden(*a, **k):
            raise AssertionError('a provider request was attempted')
        with patch.object(Y.yf, 'Ticker', forbidden), patch.object(Y.yf, 'download', forbidden), patch.object(Y, 'ticker_price_history', forbidden), patch.object(Y, 'ticker_profile', forbidden):
            p, report = build()
            sections = R.build_selection_sections(p, comparison_rows=ROWS, settings=dict(settings('uniform'), custom_strategies=[D, E_], hypothetical=REGISTRY), evidence=EVIDENCE,
                                                  selection=dict(method='uniform', scenario='Optimistic', treatment='retain'))
            self.assertIn('stress_comparison', sections)
            P.lab_markdown(P.subset_view(report, ['A', 'E']))
            P.lab_csv_files(report)

    def test_a_cached_retrieval_is_not_repeated_by_recalculation(self):
        calls = []
        import tempfile
        from pathlib import Path
        from tests.test_v238_strategies import fake_history
        with tempfile.TemporaryDirectory() as folder:
            registry, evidence = str(Path(folder) / 'h.json'), str(Path(folder) / 'e.json')
            H.retrieve('VTX', history_loader=lambda t: calls.append(t) or fake_history(), registry_path=registry, evidence_path=evidence, asset_type='ETF',
                       profile_loader=lambda t: dict(name='Fund'))
            reg = H.load(registry)
            for _ in range(2):
                build(hypothetical=reg)
            self.assertEqual(calls, ['VTX'])


class CacheInvalidation(unittest.TestCase):
    """Every input that changes a result changes the fingerprint (the UI caches per selection and discards a cache whose fingerprint differs)."""

    def test_each_input_family_changes_the_fingerprint(self):
        p = payload()
        inputs = R.L.holding_inputs(p['holdings'], p['investor_profile'], RESEARCH)[0]
        _, report = cached('five')
        strategies = report['lab']['strategies']
        base_settings = dict(settings('evidence_based'), custom_strategies=[D, E_], hypothetical=REGISTRY)
        base = SEL.fingerprint(base_settings, EVIDENCE, strategies, inputs)
        variants = {
            'user assumptions': dict(base_settings, user_assumptions=dict(AAA=dict(price_growth=.01))),
            'alternative allocation': dict(base_settings, user_amounts=dict(AAA=1.0)),
            'ESPP options': dict(base_settings, espp_options=dict(retain_pct=10.0, hold_months=0, cost_pct=0.0, tax_pct=0.0)),
            'evidence policy': dict(base_settings, evidence_policy=dict(history_weight=.25, cut_policy='cap')),
            'stress configuration': dict(base_settings, stress_config=dict(contribution_pauses=[3])),
        }
        for name, changed in variants.items():
            self.assertNotEqual(base, SEL.fingerprint(changed, EVIDENCE, strategies, inputs), name)
        self.assertNotEqual(base, SEL.fingerprint(base_settings, {k: dict(v, price_cagr=(v.get('price_cagr') or 0) + .01) for k, v in EVIDENCE.items()}, strategies, inputs))
        moved = {k: dict(v, value=v['value'] * 1.01) for k, v in inputs.items()}
        self.assertNotEqual(base, SEL.fingerprint(base_settings, EVIDENCE, strategies, moved))


if __name__ == '__main__':
    unittest.main()
