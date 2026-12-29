"""v2.3.8 release-candidate safeguards (synthetic, offline): evidence integrity (owner attestation is not independent verification, history alone is not sustainability, FFO-family
metrics stay distinct, missing coverage stays unavailable) and tie-aware stress-ranking counts."""
import copy
import csv
import io
import json
import unittest

import dividend_sustainability as DS
import lab_comparison_presentation as CP
import scenario_engine as E
import strategy_stress as X
import sustainability_evidence as SE
from tests.test_v238_sustainability import SHA, entry, verify


class OwnerAttestationIsNotIndependentVerification(unittest.TestCase):
    def setUp(self):
        self.store = SE.empty_store()
        self.e = SE.add_entry(self.store, entry(), kind='reit')

    def cls(self):
        return [r for r in SE.effective_metrics('REITX', 'reit', self.store) if r['key'] == 'ffo_per_share'][0]['evidence_class']

    def test_the_owner_cannot_verify_their_own_entry_under_any_name(self):
        for name in ('owner', 'Owner', ' the owner ', 'me', 'myself', 'self', 'I', 'user', 'Portfolio Owner'):
            with self.assertRaises(ValueError, msg=name) as ctx:
                verify(self.store, self.e['id'], reviewer=name)
            self.assertIn('someone other than the owner', str(ctx.exception))
        self.assertEqual(self.cls(), 'owner_entered')

    def test_the_person_who_attested_cannot_then_verify(self):
        SE.attest_entry(self.store, self.e['id'], 'Pat Smith', 'compared with the annual report', '2026-02-01')
        with self.assertRaises(ValueError):
            verify(self.store, self.e['id'], reviewer='pat smith')
        verify(self.store, self.e['id'], reviewer='Dana Reviewer')
        self.assertEqual(self.cls(), 'second_party_review')
        self.assertEqual(self.e['verification']['previously_attested_by'], 'Pat Smith')

    def test_attestation_never_reaches_a_recorded_second_party_review(self):
        SE.attest_entry(self.store, self.e['id'], 'the owner', 'compared', '2026-02-01')
        self.assertEqual(self.cls(), 'owner_attested')
        self.assertEqual(self.e['verification_status'], 'owner_attested')
        self.assertFalse(self.e['verification']['second_party'])
        self.assertFalse(self.e['verification']['authenticated'])
        self.assertIn('not reviewed by a second party', SE.CLASS_LABELS['owner_attested'])

    def test_a_reference_another_person_cannot_follow_is_refused(self):
        for ref in ('doc-1', 'my notes', 'http://example.invalid/a.pdf', 'https://localhost/a.pdf', 'https://127.0.0.1/a.pdf', 'https://example.invalid/', 'https://example/a.pdf', 'ftp://example.invalid/a.pdf'):
            self.e['source_ref'] = ref
            with self.assertRaises(ValueError, msg=ref) as ctx:
                verify(self.store, self.e['id'])
            self.assertIn('traceable source reference', str(ctx.exception))
        for ref in ('0001234567-26-000123', 'Form 10-K, accession 0001234567-26-000123, page 41', 'https://example.invalid/reitx/ar2025.pdf'):
            self.e['source_ref'] = ref
            self.assertTrue(SE.traceable_reference(ref), ref)

    def test_every_review_element_is_required_and_checked(self):
        for over in (dict(method='looked fine'), dict(method=''), dict(document_sha256=''), dict(document_sha256='abc'), dict(document_sha256='g' * 64), dict(reviewer='  '), dict(reviewer='Al'),
                     dict(verified_on='2999-01-01'), dict(verified_on='2025-12-31'), dict(verified_on='yesterday')):
            with self.assertRaises(ValueError, msg=str(over)):
                verify(self.store, self.e['id'], **over)
        self.assertEqual(self.e['verification_status'], 'owner_entered')

    def test_only_issuer_or_provider_provenance_can_be_reviewed(self):
        calc = SE.add_entry(self.store, entry(metric='affo_per_share', provenance='owner_calculation'), kind='reit')
        with self.assertRaises(ValueError):
            verify(self.store, calc['id'])

    def test_a_hand_edited_store_cannot_create_a_recorded_second_party_review(self):
        for edit in (dict(verification_status='verified', verification=None),
                     dict(verification_status='verified', verification=dict(verifier='x', method='filing check', verified_on='2026-02-01')),                           # the 2.3.8-dev record shape
                     dict(verification_status='verified', verification=dict(second_party=True, reviewer='Dana', method='compared_to_issuer_filing', document_sha256='nope')),
                     dict(verification_status='verified', verification=dict(second_party=True, reviewer='', method='compared_to_issuer_filing', document_sha256=SHA)),
                     dict(verification_status='verified', verification=dict(second_party=True, reviewer='Dana', method='by eye', document_sha256=SHA))):
            e = copy.deepcopy(self.e)
            e.update(edit)
            self.assertEqual(SE.entry_class(e), 'owner_attested', str(edit))
        e = copy.deepcopy(self.e)
        e.update(verification_status='verified', source_ref='notes', verification=dict(second_party=True, reviewer='Dana', method='compared_to_issuer_filing', document_sha256=SHA))
        self.assertEqual(SE.entry_class(e), 'owner_attested')                                              # the reference is no longer traceable

    def test_an_edited_figure_restarts_at_owner_entered(self):
        verify(self.store, self.e['id'])
        new = SE.add_entry(self.store, entry(value=4.4), kind='reit', replace_reason='restated')
        self.assertEqual(new['verification_status'], 'owner_entered')
        self.assertIsNone(new['verification'])

    def test_derived_coverage_names_how_its_input_was_confirmed(self):
        dps = {'FY2025': 3.2}
        status = lambda: [r for r in SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period=dps) if r['key'] == 'distribution_coverage_ffo'][0]['input_status']
        self.assertEqual(status(), 'unverified inputs')
        SE.attest_entry(self.store, self.e['id'], 'the owner', 'compared', '2026-02-01')
        self.assertEqual(status(), 'owner-attested inputs')
        verify(self.store, self.e['id'])
        self.assertEqual(status(), 'second-party-reviewed inputs (review not authenticated)')

    def test_exports_state_the_class_and_who_stands_behind_it(self):
        SE.attest_entry(self.store, self.e['id'], 'the owner', 'compared', '2026-02-01')
        report = dict(snapshot=dict(manual_evidence=self.store['entries']))
        files = CP.diagnostics_csv_files(report)
        rows = list(csv.DictReader(io.StringIO(files['manual_issuer_evidence.csv'])))
        self.assertEqual(rows[0]['evidence_class'], 'owner_attested')
        self.assertIn('not reviewed by a second party', rows[0]['verification_record'])
        self.assertIn('Owner-attested', CP.manual_evidence_markdown(report))
        verify(self.store, self.e['id'])
        rows = list(csv.DictReader(io.StringIO(CP.diagnostics_csv_files(dict(snapshot=dict(manual_evidence=self.store['entries'])))['manual_issuer_evidence.csv'])))
        self.assertEqual(rows[0]['evidence_class'], 'second_party_review')
        self.assertIn(SHA, rows[0]['verification_record'])


class EvidenceClassesAndMissingEvidence(unittest.TestCase):
    def test_all_seven_requested_classes_exist_and_are_distinct(self):
        for needed in ('second_party_review', 'provider_reported', 'historical_observation', 'derived', 'scenario_assumption', 'owner_entered', 'unavailable'):
            self.assertIn(needed, SE.EVIDENCE_CLASSES)
        self.assertEqual(len(set(SE.CLASS_LABELS.values())), len(SE.CLASS_LABELS))

    def test_ffo_family_metrics_are_separate_and_never_substituted(self):
        store = SE.empty_store()
        SE.add_entry(store, entry(metric='ffo_per_share', value=4.0), kind='reit')
        rows = {r['key']: r for r in SE.effective_metrics('REITX', 'reit', store, distribution_per_share_by_period={'FY2025': 3.2})}
        self.assertEqual(rows['ffo_per_share']['evidence_class'], 'owner_entered')
        for other in ('core_ffo_per_share', 'modified_ffo_per_share', 'affo_per_share', 'distribution_coverage_affo'):
            self.assertEqual((rows[other]['evidence_class'], rows[other]['value']), ('unavailable', None), other)
        self.assertEqual(rows['distribution_coverage_ffo']['evidence_class'], 'derived')
        self.assertIn('never substituted', rows['distribution_coverage_affo']['reason'])
        # entering Core FFO does not supply FFO or AFFO coverage either
        SE.add_entry(store, entry(metric='core_ffo_per_share', value=5.0), kind='reit')
        rows = {r['key']: r for r in SE.effective_metrics('REITX', 'reit', store, distribution_per_share_by_period={'FY2025': 3.2})}
        self.assertEqual(rows['distribution_coverage_affo']['value'], None)
        self.assertAlmostEqual(rows['distribution_coverage_ffo']['value'], 4.0 / 3.2)

    def test_missing_coverage_and_composition_stay_unavailable(self):
        for kind in ('reit', 'stock', 'covered_call_fund', 'equity_fund', 'bond_fund'):
            rows = SE.effective_metrics('NONE', kind, SE.empty_store(), None, None)
            manual = [r for r in rows if r['evidence_class'] != 'historical_observation']
            self.assertTrue(manual)
            self.assertTrue(all(r['evidence_class'] == 'unavailable' and r['value'] is None and r['reason'] for r in manual), kind)

    def test_history_alone_never_establishes_sustainability(self):
        inputs = {'REITX': dict(kind='reit', value=1000.0, income=60.0, kind_basis='REIT'), 'AAA': dict(kind='stock', value=2000.0, income=40.0, kind_basis='Stock')}
        perfect = dict(source='Provider', complete_dividend_years=25, dividend_cagr=0.05, distribution_reductions=0, distribution_cv=0.02, payment_years=25, price_cagr=0.06,
                       total_return_cagr_derived=.09, total_return_cagr=.09, years_of_prices=25)
        review = DS.review(inputs, {'REITX': dict(perfect), 'AAA': dict(perfect)})
        for row in review['rows']:
            self.assertFalse(row['sustainability_verified'], row['ticker'])
            self.assertTrue(row['summary'].endswith('sustainability is not verified)') or row['summary'] in ('Insufficient evidence', 'Adverse evidence found'), row['summary'])
            self.assertGreaterEqual(row['unavailable_count'], 1)
        # a manually entered, even independently verified, coverage figure is shown but does not change the history-based summary
        store = SE.empty_store()
        e = SE.add_entry(store, entry(), kind='reit')
        verify(store, e['id'])
        with_manual = DS.review(inputs, {'REITX': dict(perfect), 'AAA': dict(perfect)}, manual=SE.manual_for_review(store, inputs))
        self.assertEqual([(r['summary'], r['sustainability_verified']) for r in with_manual['rows']], [(r['summary'], r['sustainability_verified']) for r in review['rows']])


def scenario(label, **values):
    """A scenario of the comparison: ``values`` maps strategy key -> percentage wealth change (None = not calculated)."""
    strategies = {k: (dict(status='Calculated', ending_value=1000.0 + (v or 0) * 10, annual_income=50.0, value_change_pct=v, income_change_pct=v) if v is not None else dict(status='Not calculated', support='unsupported'))
                  for k, v in values.items()}
    entry_ = dict(key=label, label=label, group='G', strategies=strategies, rankings={})
    calc = {k: v for k, v in strategies.items() if v.get('status') == 'Calculated'}
    for name, _label, field, tolerance in X.RANK_QUESTIONS:
        entry_['rankings'][name] = X._ranked_groups({k: v.get(field) for k, v in calc.items()}, tolerance)
    return entry_


class TieAwareFirstPlaceCounts(unittest.TestCase):
    def setUp(self):
        self.scenarios = [scenario('s1', A=-1.0, B=-2.0, C=-3.0),            # A outright
                          scenario('s2', A=-1.0, B=-1.02, C=-3.0),           # A and B tie within the 0.05 point tolerance
                          scenario('s3', A=-2.0, B=-2.0, C=-2.0),            # three-way tie
                          scenario('s4', A=-5.0, B=-1.0, C=None),            # C unsupported: B outright
                          scenario('s5', A=None, B=None, C=None)]            # nothing calculated: excluded
        self.tally = X.tally_first_places(self.scenarios, ['A', 'B', 'C'])['smallest_wealth_reduction']

    def test_outright_shared_total_evaluated_and_excluded_are_kept_apart(self):
        t = self.tally
        self.assertEqual(t['outright'], dict(A=1, B=1, C=0))
        self.assertEqual(t['shared'], dict(A=2, B=2, C=1))
        self.assertEqual(t['total'], dict(A=3, B=3, C=1))
        self.assertEqual((t['scenarios'], t['evaluated'], t['excluded'], t['scenarios_with_tie_for_first']), (5, 4, 1, 2))

    def test_total_exceeds_scenarios_by_exactly_the_extra_tied_strategies(self):
        t = self.tally
        self.assertEqual(t['total_first_place_appearances'], 7)
        self.assertTrue(t['exceeds_scenarios_because_of_ties'])
        extra = sum(len(e['rankings']['smallest_wealth_reduction'][0]['strategies']) - 1 for e in self.scenarios if e['rankings']['smallest_wealth_reduction'])
        self.assertEqual(t['total_first_place_appearances'], t['evaluated'] + extra)

    def test_without_ties_the_total_equals_the_scenarios_evaluated(self):
        t = X.tally_first_places([scenario('a', A=-1.0, B=-2.0), scenario('b', A=-3.0, B=-2.0)], ['A', 'B'])['smallest_wealth_reduction']
        self.assertEqual((t['total_first_place_appearances'], t['scenarios_with_tie_for_first'], t['exceeds_scenarios_because_of_ties']), (2, 0, False))
        self.assertEqual(t['shared'], dict(A=0, B=0))

    def test_compare_stress_keeps_the_legacy_counts_and_adds_the_detail(self):
        stress = {k: dict(stresses=[dict(key='x%d' % i, label='x%d' % i, group='G', status='Calculated', support='supported',
                                         impact={10: dict(ending_value=1000.0 + v * 10, annual_income=50.0, value_change_pct=v, income_change_pct=v)}, recovery={}, value_recovery={}, income_recovery={})
                                    for i, v in enumerate(vals)]) for k, vals in dict(A=[-1.0, -1.0, -3.0], B=[-2.0, -1.02, -3.0]).items()}
        result = X.compare_stress(stress, 10)
        detail = result['first_place_detail']['smallest_wealth_reduction']
        self.assertEqual(detail['total'], result['first_place_counts']['smallest_wealth_reduction'])
        self.assertEqual((detail['evaluated'], detail['scenarios_with_tie_for_first']), (3, 2))
        self.assertIn('can exceed the number of scenarios', result['note'])
        self.assertEqual(result['results_not_calculated'], 0)


class TieExplanationInUiAndExports(unittest.TestCase):
    def report(self):
        scenarios = [scenario('s1', A=-1.0, B=-2.0), scenario('s2', A=-1.0, B=-1.02), scenario('s3', A=-2.0, B=-2.0)]
        for e in scenarios:
            e['group'] = 'Concentrated income' if e['key'] == 's1' else 'Market'
        comp = dict(horizon=10, questions={}, scenarios=scenarios, first_place_counts={}, leaders={}, single_leader_in_every_scenario={}, most_severe={}, note='Counts are not probabilities.')
        stress = {'A': dict(stresses=[dict(group='Concentrated income'), dict(group='Market')]), 'B': dict(stresses=[])}
        return dict(stress_comparison={10: comp}, stress=stress, snapshot=dict(strategies={}), lab=dict(strategies={'A': dict(label='A', short='A'), 'B': dict(label='B', short='B')}))

    def test_markdown_explains_ties_and_never_calls_counts_probabilities(self):
        import strategy_lab_presentation as P
        original = P.strategy_keys
        P.strategy_keys = lambda report: ['A', 'B']
        try:
            text = CP.stress_comparison_markdown(self.report(), 10, banner=False)
        finally:
            P.strategy_keys = original
        self.assertIn('outright + shared = total', text)
        self.assertIn('Why a total can exceed the number of scenarios', text)
        self.assertIn('Total first-place appearances', text)
        self.assertIn('Scenarios evaluated', text)
        self.assertIn('not probabilities', text)
        self.assertNotIn('probability of', text.lower())
        self.assertIn('| Smallest percentage wealth reduction | 1 + 2 = 3 | 0 + 2 = 2 | 3 of 3 | 2 | 5 |', text)      # A: 1 outright + 2 shared; B: 2 shared; 3 scenarios, 2 ties, 5 appearances

    def test_group_filter_changes_the_counts_with_the_scenarios_shown(self):
        import strategy_lab_presentation as P
        original = P.strategy_keys
        P.strategy_keys = lambda report: ['A', 'B']
        try:
            only_market = CP.stress_comparison_markdown(self.report(), 10, {'Market'}, banner=False)
        finally:
            P.strategy_keys = original
        self.assertIn('2 of 2', only_market)


class ContributionPausesAreCountedFromFirstPrinciples(unittest.TestCase):
    """Expected deposits are computed here from the definition (a pause covers pay periods start+1 .. start+duration; each stream pays every period; contributions grow once a year),
    not with the engine's own helpers, for 3, 6 and 12 months and each stream (the v2.3.7 'both' pause left the ESPP payroll running)."""
    PER = 26

    def expected(self, amount, years, growth, paused):
        return sum(amount * (1 + growth) ** ((s - 1) // self.PER) for s in range(1, years * self.PER + 1) if s not in paused)

    def test_regular_espp_and_both_pauses_for_3_6_and_12_months(self):
        specs = {'AAA': dict(value=10000.0, income=400.0, asset_type='ETF', sector='Unclassified', cost=9000.0, employer=False, price_growth=0.04, dividend_growth=0.02, events=[]),
                 'EMP': dict(value=0.0, income=0.0, asset_type='Stock', sector='Industrials', cost=0.0, employer=True, price_growth=0.05, dividend_growth=0.03, events=[], **{'yield': 0.02})}
        scenario_ = dict(inflation=0.02, reinvest_dividends=True, dividend_cash_policy='retain', contribution_growth=0.03)
        espp = dict(ticker='EMP', biweekly=100.0, discount_pct=15.0, months=6)
        base, _ = E.simulate(specs, dict(AAA=250.0), scenario_, (5, 10), espp=espp, events=[])
        for streams in ('regular', 'espp', 'both'):
            for months, periods in ((3, 6), (6, 13), (12, 26)):         # 3 months = 6.5 pay periods, rounded half-to-even to 6 whole periods; 6 and 12 months are exact
                paused = set(range(self.PER + 1, self.PER + periods + 1))
                events = [dict(type='contribution_pause', start_year=1.0, duration_years=months / 12.0, streams=streams)]
                result, _ = E.simulate(specs, dict(AAA=250.0), scenario_, (5, 10), espp=espp, events=events)
                for horizon in (5, 10):
                    label = '%s %d months, %d years' % (streams, months, horizon)
                    self.assertAlmostEqual(result[horizon]['regular_contributions'], self.expected(250.0, horizon, 0.03, paused if streams in ('regular', 'both') else set()), places=6, msg=label)
                    self.assertAlmostEqual(result[horizon]['espp_employee_contributions'], self.expected(100.0, horizon, 0.03, paused if streams in ('espp', 'both') else set()), places=6, msg=label)
                    if streams == 'regular':
                        self.assertEqual(result[horizon]['espp_employee_contributions'], base[horizon]['espp_employee_contributions'], label)
                    if streams == 'espp':
                        self.assertEqual(result[horizon]['regular_contributions'], base[horizon]['regular_contributions'], label)

    def test_stress_definitions_map_every_row_to_its_stream_and_length(self):
        inputs = {'AAA': dict(kind='equity_fund', value=1000.0, income=40.0, income_known=True)}
        definitions = {d['key']: d for d in X.stress_definitions(inputs, None, employer=dict(ticker='EMP'))}
        want = {'pause_both_3': ('both', .25), 'contribution_pause': ('both', .5), 'contribution_pause_long': ('both', 1.0), 'pause_regular_3': ('regular', .25),
                'pause_regular_6': ('regular', .5), 'pause_regular_12': ('regular', 1.0), 'pause_espp_3': ('espp', .25), 'pause_espp_6': ('espp', .5), 'pause_espp_12': ('espp', 1.0)}
        for key, (stream, years) in want.items():
            event = definitions[key]['events'][0]
            self.assertEqual((event.get('streams', 'both'), event['duration_years'], event['start_year']), (stream, years, 1.0), key)


if __name__ == '__main__':
    unittest.main()
