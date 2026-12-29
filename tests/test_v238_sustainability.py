"""v2.3.8: manual issuer evidence ledger and its additive use in the dividend sustainability review (synthetic data only, temporary files)."""
import copy
import json
import math
import os
import tempfile
import unittest
from pathlib import Path

import dividend_sustainability as DS
import sustainability_evidence as SE


def entry(**over):
    base = dict(security='reitx', metric='ffo_per_share', value=4.0, unit='usd_per_share', reporting_period='FY2025', source='Issuer annual report',
                source_ref='https://example.invalid/reitx/ar2025.pdf', entered_on='2026-01-15', provenance='issuer_document')
    base.update(over)
    return base


SHA = 'ab' * 32
REVIEW = dict(reviewer='Dana Reviewer', method='compared_to_issuer_filing', verified_on='2026-02-01', document_sha256=SHA)


def verify(store, entry_id, **over):
    """An independent review with every required element (tests override one element at a time)."""
    args = dict(REVIEW, **over)
    return SE.verify_entry(store, entry_id, args['reviewer'], args['method'], args['verified_on'], args['document_sha256'])


class Validation(unittest.TestCase):
    def test_valid_entry_normalises_ticker(self):
        clean = SE.validate_entry(entry(), 'reit')
        self.assertEqual(clean['security'], 'REITX')
        self.assertEqual(clean['unit'], 'usd_per_share')

    def test_each_required_field(self):
        for field in SE.REQUIRED_FIELDS:
            bad = entry()
            bad.pop(field)
            with self.assertRaises(ValueError, msg=field) as ctx:
                SE.validate_entry(bad, 'reit')
            self.assertIn(field, str(ctx.exception))
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(source_ref='  '), 'reit')

    def test_all_problems_listed(self):
        with self.assertRaises(ValueError) as ctx:
            SE.validate_entry(entry(security='bad ticker!', metric='nope', entered_on='yesterday', provenance='rumour'), 'reit')
        message = str(ctx.exception)
        for fragment in ('ticker', 'catalogue', 'ISO date', 'Provenance'):
            self.assertIn(fragment, message)

    def test_units_and_ranges(self):
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(unit='percent'), 'reit')
        for value in (float('nan'), float('inf'), 'abc', True):
            with self.assertRaises(ValueError):
                SE.validate_entry(entry(value=value), 'reit')
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(metric='occupancy_pct', unit='percent', value=100.5), 'reit')
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(metric='occupancy_pct', unit='percent', value=-1), 'reit')
        SE.validate_entry(entry(metric='occupancy_pct', unit='percent', value=96.2), 'reit')
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(metric='interest_coverage', unit='ratio', value=-2), 'stock')
        SE.validate_entry(entry(metric='net_debt_to_ebitda', unit='ratio', value=-0.5), 'stock')  # net cash is allowed
        self.assertIs(SE.validate_entry(entry(metric='floating_rate_flag', unit='bool', value='yes'), 'bond_fund')['value'], True)
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(metric='credit_quality_note', unit='text', value='  '), 'bond_fund')

    def test_metric_must_match_kind_and_not_be_derived(self):
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(metric='ffo_per_share'), 'equity_fund')
        with self.assertRaises(ValueError) as ctx:
            SE.validate_entry(entry(metric='distribution_coverage_ffo', unit='ratio', value=1.2), 'reit')
        self.assertIn('derived', str(ctx.exception))
        SE.validate_entry(entry(metric='return_of_capital_pct', unit='percent', value=10), 'equity_fund')  # kind-independent metric

    def test_credentials_refused(self):
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(source_ref='https://example.invalid/x?api_key=abc'), 'reit')
        with self.assertRaises(ValueError):
            SE.validate_entry(entry(source_ref='https://user:pw@example.invalid/x'), 'reit')

    def test_unknown_fields_are_not_stored(self):
        self.assertNotIn('password', SE.validate_entry(entry(password='x'), 'reit'))


class Catalogue(unittest.TestCase):
    def test_reit_ffo_definitions_are_distinct(self):
        reit = {m['key']: m for m in SE.metrics_for('reit')}
        families = {reit[k]['family'] for k in ('ffo_per_share', 'core_ffo_per_share', 'modified_ffo_per_share', 'affo_per_share')}
        self.assertEqual(len(families), 4)
        self.assertEqual(reit['distribution_coverage_ffo']['inputs'], ('ffo_per_share',))
        self.assertEqual(reit['distribution_coverage_affo']['inputs'], ('affo_per_share',))

    def test_kind_specific_metrics(self):
        keys = lambda kind: {m['key'] for m in SE.metrics_for(kind)}
        self.assertIn('eps', keys('stock'))
        self.assertNotIn('eps', keys('reit'))
        self.assertEqual(keys('stock'), keys('employer_stock'))
        self.assertIn('option_income_characteristics', keys('covered_call_fund'))
        self.assertIn('effective_duration_years', keys('floating_rate_bond_fund'))
        self.assertIn('return_of_capital_pct', keys('reit'))
        self.assertEqual(keys('unclassified'), {'return_of_capital_pct'})


class Ledger(unittest.TestCase):
    def setUp(self):
        self.store = SE.empty_store()

    def test_add_assigns_id_and_owner_entered_even_if_status_supplied(self):
        e = SE.add_entry(self.store, entry(verification_status='verified'), kind='reit')
        self.assertEqual(e['verification_status'], 'owner_entered')
        self.assertTrue(e['id'].startswith('SE-'))

    def test_conflict_requires_reason(self):
        SE.add_entry(self.store, entry(), kind='reit')
        with self.assertRaises(SE.ConflictError):
            SE.add_entry(self.store, entry(value=5.0), kind='reit')
        self.assertEqual(len(self.store['entries']), 1)
        # a different period or metric is not a conflict
        SE.add_entry(self.store, entry(reporting_period='FY2024'), kind='reit')
        SE.add_entry(self.store, entry(metric='affo_per_share'), kind='reit')

    def test_verified_entry_never_overwritten_silently(self):
        first = SE.add_entry(self.store, entry(), kind='reit')
        verify(self.store, first['id'])
        with self.assertRaises(SE.ConflictError):
            SE.add_entry(self.store, entry(value=4.4), kind='reit')
        new = SE.add_entry(self.store, entry(value=4.4), kind='reit', replace_reason='restated in 10-K/A')
        self.assertEqual(new['verification_status'], 'owner_entered')   # verification starts again
        old = [e for e in self.store['entries'] if e['id'] == first['id']][0]
        self.assertEqual((old['verification_status'], old['superseded_by'], old['value']), ('superseded', new['id'], 4.0))
        self.assertEqual(old['previous_status'], 'verified')
        self.assertEqual([e['id'] for e in SE.current_entries(self.store, 'REITX')], [new['id']])

    def test_verify_rules(self):
        e = SE.add_entry(self.store, entry(), kind='reit')
        e['source_ref'] = ''   # a record damaged outside the API
        with self.assertRaises(ValueError) as ctx:
            verify(self.store, e['id'])
        self.assertIn('traceable source reference', str(ctx.exception))
        e['source_ref'] = 'https://example.invalid/reitx/ar2025.pdf'
        for over in (dict(reviewer=''), dict(method=''), dict(verified_on='soon'), dict(document_sha256=''), dict(document_sha256='zz' * 32)):
            with self.assertRaises(ValueError):
                verify(self.store, e['id'], **over)
        verify(self.store, e['id'])
        self.assertEqual(e['verification'], dict(kind='second_party_review', second_party=True, authenticated=False, reviewer='Dana Reviewer', method='compared_to_issuer_filing', verified_on='2026-02-01',
                                                 document_sha256=SHA, previously_attested_by=None))
        with self.assertRaises(ValueError):
            verify(self.store, e['id'], verified_on='2026-02-02')
        with self.assertRaises(KeyError):
            verify(self.store, 'SE-999999')

    def test_reject_excludes_from_current_and_frees_slot(self):
        e = SE.add_entry(self.store, entry(), kind='reit')
        with self.assertRaises(ValueError):
            SE.reject_entry(self.store, e['id'], ' ')
        SE.reject_entry(self.store, e['id'], 'wrong share class')
        self.assertEqual(SE.current_entries(self.store), [])
        SE.add_entry(self.store, entry(value=3.9), kind='reit')   # no conflict with a rejected entry
        self.assertEqual(len(self.store['entries']), 2)

    def test_import_always_owner_entered_and_reports_rejections(self):
        rows = [entry(verification_status='verified', verification=dict(verifier='x')), entry(metric='bogus'), entry(reporting_period='FY2024', value='nan'),
                entry(reporting_period='FY2023'), entry(reporting_period='FY2023'), 'not a row']
        accepted, rejected = SE.import_entries(self.store, rows, kind_lookup={'REITX': 'reit'})
        self.assertEqual(len(accepted), 2)
        self.assertTrue(all(a['verification_status'] == 'owner_entered' and a['verification'] is None for a in accepted))
        self.assertEqual([r['index'] for r in rejected], [1, 2, 4, 5])
        self.assertIn('already exists', rejected[2]['reasons'])

    def test_csv_import(self):
        text = 'security,metric,value,unit,reporting_period,source,source_ref,entered_on,provenance,verification_status\r\nAAA,eps,2.5,usd_per_share,FY2025,Issuer,doc-9,2026-01-02,issuer_document,verified\r\n'
        accepted, rejected = SE.import_entries(self.store, SE.rows_from_csv(text), kind_lookup={'AAA': 'stock'})
        self.assertEqual((len(accepted), len(rejected)), (1, 0))
        self.assertEqual(accepted[0]['verification_status'], 'owner_entered')


class Persistence(unittest.TestCase):
    def test_roundtrip_and_no_temp_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'sub' / 'se.json'
            store = SE.empty_store()
            SE.add_entry(store, entry(), kind='reit')
            SE.save(store, path)
            self.assertEqual(os.listdir(path.parent), ['se.json'])
            loaded = SE.load(path)
            self.assertEqual(loaded['entries'][0]['value'], 4.0)
            self.assertEqual(SE.add_entry(loaded, entry(reporting_period='FY2024'), kind='reit')['id'], 'SE-000002')

    def test_failed_write_keeps_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'se.json'
            SE.save(SE.empty_store(), path)
            before = path.read_text()
            with self.assertRaises(TypeError):
                SE.save(dict(entries=[object()]), path)
            self.assertEqual(path.read_text(), before)
            self.assertEqual(sorted(os.listdir(d)), ['se.json'])

    def test_tolerant_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'se.json'
            self.assertEqual(SE.load(path)['entries'], [])
            for text in ('{not json', '[]', json.dumps(dict(entries='x')), ''):
                path.write_text(text)
                self.assertEqual(SE.load(path)['entries'], [])
            path.write_text(json.dumps(dict(entries=['junk', dict(id='SE-000007', security='AAA', metric='eps')], next_id='bad')))
            loaded = SE.load(path)
            self.assertEqual(len(loaded['entries']), 1)
            self.assertEqual(loaded['next_id'], 8)

    def test_env_override(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.get('PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH')
            os.environ['PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH'] = str(Path(d) / 'x.json')
            try:
                self.assertEqual(SE.default_path(), Path(d) / 'x.json')
            finally:
                if old is None:
                    del os.environ['PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH']
                else:
                    os.environ['PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH'] = old


class EffectiveMetrics(unittest.TestCase):
    def setUp(self):
        self.store = SE.empty_store()

    def row(self, rows, key):
        return next(r for r in rows if r['key'] == key)

    def test_unavailable_reasons(self):
        rows = SE.effective_metrics('REITX', 'reit', self.store)
        r = self.row(rows, 'ffo_per_share')
        self.assertEqual((r['evidence_class'], r['value']), ('unavailable', None))
        self.assertIn('No manual', r['reason'])
        self.assertIn('never substituted', self.row(rows, 'distribution_coverage_ffo')['reason'])
        self.assertIn('stored distribution history', self.row(rows, 'distribution_reductions_history')['reason'])

    def test_owner_entered_never_a_recorded_second_party_review(self):
        e = SE.add_entry(self.store, entry(), kind='reit')
        r = self.row(SE.effective_metrics('REITX', 'reit', self.store), 'ffo_per_share')
        self.assertEqual((r['evidence_class'], r['value'], r['period']), ('owner_entered', 4.0, 'FY2025'))
        SE.attest_entry(self.store, e['id'], 'the owner', 'compared with the annual report', '2026-02-01')       # the owner confirming their own entry
        r = self.row(SE.effective_metrics('REITX', 'reit', self.store), 'ffo_per_share')
        self.assertEqual((r['evidence_class'], r['verification_status']), ('owner_attested', 'owner_attested'))
        self.assertEqual(r['display_label'], 'Owner-attested (not reviewed by a second party)')
        verify(self.store, e['id'])
        r = self.row(SE.effective_metrics('REITX', 'reit', self.store), 'ffo_per_share')
        self.assertEqual((r['evidence_class'], r['verification_status']), ('second_party_review', 'verified'))
        self.assertEqual(r['display_label'], 'Second-party review recorded (reviewer and document not authenticated by the application)')

    def test_verified_provider_entry_is_not_issuer_class(self):
        e = SE.add_entry(self.store, entry(provenance='provider'), kind='reit')
        verify(self.store, e['id'])
        self.assertEqual(self.row(SE.effective_metrics('REITX', 'reit', self.store), 'ffo_per_share')['evidence_class'], 'provider_reported')

    def test_coverage_same_period_only_and_unverified_inputs(self):
        SE.add_entry(self.store, entry(value=4.0, reporting_period='FY2025'), kind='reit')
        rows = SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2025': 3.2})
        r = self.row(rows, 'distribution_coverage_ffo')
        self.assertAlmostEqual(r['value'], 1.25)
        self.assertEqual((r['evidence_class'], r['input_status']), ('derived', 'unverified inputs'))
        self.assertEqual(r['inputs'][0]['metric'], 'ffo_per_share')
        self.assertIn('FFO per share / distribution per share', r['formula'])
        self.assertIn('Derived (unverified inputs)', r['display_label'])
        # period mismatch: no derived value
        rows = SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2024': 3.2})
        r = self.row(rows, 'distribution_coverage_ffo')
        self.assertIsNone(r['value'])
        self.assertIn('periods are never mixed', r['reason'])
        # period matching ignores case and spacing
        rows = SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'fy2025 ': 3.2})
        self.assertIsNotNone(self.row(rows, 'distribution_coverage_ffo')['value'])

    def test_ffo_and_affo_are_never_mixed(self):
        SE.add_entry(self.store, entry(metric='ffo_per_share', value=4.0), kind='reit')
        SE.add_entry(self.store, entry(metric='core_ffo_per_share', value=4.5), kind='reit')
        SE.add_entry(self.store, entry(metric='modified_ffo_per_share', value=4.6), kind='reit')
        rows = SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2025': 2.0})
        self.assertAlmostEqual(self.row(rows, 'distribution_coverage_ffo')['value'], 2.0)
        affo = self.row(rows, 'distribution_coverage_affo')
        self.assertIsNone(affo['value'])
        self.assertIn('AFFO per share', affo['reason'])
        SE.add_entry(self.store, entry(metric='affo_per_share', value=3.0), kind='reit')
        rows = SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2025': 2.0})
        self.assertAlmostEqual(self.row(rows, 'distribution_coverage_affo')['value'], 1.5)
        self.assertAlmostEqual(self.row(rows, 'distribution_coverage_ffo')['value'], 2.0)

    def test_verified_inputs_status_and_decimal_arithmetic(self):
        e = SE.add_entry(self.store, entry(metric='affo_per_share', value=0.3), kind='reit')
        r = self.row(SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2025': 0.1}), 'distribution_coverage_affo')
        self.assertEqual(r['input_status'], 'unverified inputs')
        SE.attest_entry(self.store, e['id'], 'the owner', 'compared', '2026-02-01')
        r = self.row(SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2025': 0.1}), 'distribution_coverage_affo')
        self.assertEqual(r['input_status'], 'owner-attested inputs')
        verify(self.store, e['id'])
        r = self.row(SE.effective_metrics('REITX', 'reit', self.store, distribution_per_share_by_period={'FY2025': 0.1}), 'distribution_coverage_affo')
        self.assertEqual((r['value'], r['input_status'], r['evidence_class']), (3.0, 'second-party-reviewed inputs (review not authenticated)', 'derived'))

    def test_stock_payout_requires_positive_earnings(self):
        SE.add_entry(self.store, entry(security='AAA', metric='eps', value=-1.0, unit='usd_per_share'), kind='stock')
        r = self.row(SE.effective_metrics('AAA', 'stock', self.store, distribution_per_share_by_period={'FY2025': 1.0}), 'earnings_payout_ratio')
        self.assertIsNone(r['value'])
        self.assertIn('not positive', r['reason'])
        SE.add_entry(self.store, entry(security='AAA', metric='eps', value=2.0, unit='usd_per_share', reporting_period='FY2024'), kind='stock')
        r = self.row(SE.effective_metrics('AAA', 'stock', self.store, distribution_per_share_by_period={'FY2024': 1.0}), 'earnings_payout_ratio')
        self.assertAlmostEqual(r['value'], 0.5)

    def test_observed_rows_from_record(self):
        record = dict(source='Provider history', complete_dividend_years=6, distribution_reductions=2, last_reduction_year=2022, distribution_cv=0.4)
        rows = SE.effective_metrics('FUNDX', 'covered_call_fund', self.store, record)
        r = self.row(rows, 'distribution_variability')
        self.assertEqual((r['evidence_class'], r['value']), ('historical_observation', 0.4))
        rows = SE.effective_metrics('REITX', 'reit', self.store, record)
        self.assertIn('2 reduction(s)', self.row(rows, 'distribution_reductions_history')['value'])

    def test_manual_for_review_only_for_securities_with_entries(self):
        inputs = {'REITX': dict(kind='reit'), 'AAA': dict(kind='stock')}
        self.assertEqual(SE.manual_for_review(self.store, inputs), {})
        SE.add_entry(self.store, entry(), kind='reit')
        self.assertEqual(list(SE.manual_for_review(self.store, inputs)), ['REITX'])


class ReviewIntegration(unittest.TestCase):
    def setUp(self):
        self.inputs = {'REITX': dict(kind='reit', value=1000.0, income=60.0, kind_basis='asset type REIT'),
                       'AAA': dict(kind='stock', value=2000.0, income=40.0, kind_basis='asset type Stock')}
        self.evidence = {'AAA': dict(source='Provider', complete_dividend_years=6, dividend_cagr=0.04, distribution_reductions=0, distribution_cv=0.1, payment_years=6,
                                     price_cagr=0.05, total_return_cagr_derived=.08, total_return_cagr=.08, years_of_prices=6)}
        self.store = SE.empty_store()

    def test_unchanged_without_manual(self):
        base_review = DS.review(copy.deepcopy(self.inputs), copy.deepcopy(self.evidence))
        base_matrix = DS.evidence_matrix(copy.deepcopy(self.inputs), copy.deepcopy(self.evidence))
        for manual in (None, {}):
            self.assertEqual(DS.review(copy.deepcopy(self.inputs), copy.deepcopy(self.evidence), manual=manual), base_review)
            self.assertEqual(DS.evidence_matrix(copy.deepcopy(self.inputs), copy.deepcopy(self.evidence), manual=manual), base_matrix)
        self.assertTrue(all('type_metrics' not in r for r in base_review['rows']))
        self.assertTrue(all('type_metrics' not in r for r in base_matrix['rows']))
        # an empty ledger yields an empty manual mapping, hence identical output
        self.assertEqual(DS.review(self.inputs, self.evidence, manual=SE.manual_for_review(self.store, self.inputs)), base_review)

    def test_extended_with_manual_without_changing_existing_fields(self):
        SE.add_entry(self.store, entry(), kind='reit')
        manual = SE.manual_for_review(self.store, self.inputs, self.evidence, {'REITX': {'FY2025': 3.0}})
        base = DS.review(self.inputs, self.evidence)
        extended = DS.review(self.inputs, self.evidence, manual=manual)
        for a, b in zip(base['rows'], extended['rows']):
            self.assertEqual({k: v for k, v in b.items() if k != 'type_metrics'}, a)
        reit = next(r for r in extended['rows'] if r['ticker'] == 'REITX')
        keys = {m['key'] for m in reit['type_metrics']}
        self.assertIn('distribution_coverage_ffo', keys)
        self.assertAlmostEqual(next(m for m in reit['type_metrics'] if m['key'] == 'distribution_coverage_ffo')['value'], 4.0 / 3.0)
        self.assertNotIn('type_metrics', next(r for r in extended['rows'] if r['ticker'] == 'AAA'))
        self.assertEqual(extended['portfolio'], base['portfolio'])
        self.assertEqual(extended['notes'], base['notes'])
        matrix = DS.evidence_matrix(self.inputs, self.evidence, manual=manual)
        self.assertIn('type_metrics', next(r for r in matrix['rows'] if r['ticker'] == 'REITX'))
        self.assertEqual([r['cells'] for r in matrix['rows']], [r['cells'] for r in DS.evidence_matrix(self.inputs, self.evidence)['rows']])
        # the existing REIT coverage cell still says Unavailable: manual entries do not silently become "Verified"
        self.assertEqual(next(r for r in matrix['rows'] if r['ticker'] == 'REITX')['cells']['REIT FFO/AFFO coverage']['provenance'], 'Unavailable')


if __name__ == '__main__':
    unittest.main()
