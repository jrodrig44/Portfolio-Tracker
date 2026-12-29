"""v2.3.8 named strategies, hypothetical securities and the lab workspace (synthetic values only; no network, no production files)."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

import lab_hypothetical as H
import lab_settings
import lab_strategies as S
import lab_workspace as W

ELIGIBLE = {'AAA', 'RRR', 'CCC'}


class Allocation(unittest.TestCase):
    def test_valid_allocation_reports_dollars_percent_and_annual_amounts(self):
        r = S.check_allocation({'AAA': 40, 'RRR': 35.5, 'CCC': 0}, 100, ELIGIBLE)
        self.assertTrue(r['ok'])
        self.assertEqual(r['amounts'], {'AAA': 40.0, 'RRR': 35.5})
        self.assertAlmostEqual(r['unallocated'], 24.5)
        row = [x for x in r['rows'] if x['ticker'] == 'RRR'][0]
        self.assertAlmostEqual(row['percent_of_budget'], 35.5)
        self.assertAlmostEqual(row['annual'], 35.5 * 26)
        self.assertAlmostEqual(r['annual_total'], 75.5 * 26)

    def test_zero_lines_are_kept_visible_but_are_not_contributions(self):
        r = S.check_allocation({'AAA': 0, 'RRR': 100}, 100, ELIGIBLE)
        self.assertTrue(r['ok'])
        self.assertEqual(sorted(x['ticker'] for x in r['rows']), ['AAA', 'RRR'])
        self.assertNotIn('AAA', r['amounts'])

    def test_exact_cents_never_drift(self):
        r = S.check_allocation({'AAA': 33.33, 'RRR': 33.33, 'CCC': 33.34}, 100, ELIGIBLE)
        self.assertTrue(r['ok'], r['errors'])
        self.assertEqual(r['total'], 100.0)
        self.assertFalse(S.check_allocation({'AAA': 33.33, 'RRR': 33.33, 'CCC': 33.35}, 100, ELIGIBLE)['ok'])

    def test_rejections(self):
        self.assertIn('more than once', ' '.join(S.check_allocation([('AAA', 10), ('aaa', 5)], 100, ELIGIBLE)['errors']))
        self.assertIn('negative', ' '.join(S.check_allocation({'AAA': -1}, 100, ELIGIBLE)['errors']))
        self.assertIn('exceeds', ' '.join(S.check_allocation({'AAA': 60, 'RRR': 60}, 100, ELIGIBLE)['errors']))
        self.assertIn('not a number', ' '.join(S.check_allocation({'AAA': 'abc'}, 100, ELIGIBLE)['errors']))
        self.assertIn('not a valid ticker', ' '.join(S.check_allocation({'A B!': 5}, 100, ELIGIBLE)['errors']))
        self.assertIn('not an active holding', ' '.join(S.check_allocation({'ZZZ': 5}, 100, ELIGIBLE)['errors']))
        self.assertIn('budget', ' '.join(S.check_allocation({'AAA': 5}, None, ELIGIBLE)['errors']))
        self.assertEqual(S.check_allocation({'AAA': 60, 'RRR': 60}, 100, ELIGIBLE)['amounts'], {})

    def test_a_hypothetical_ticker_is_accepted_only_when_registered(self):
        self.assertFalse(S.check_allocation({'VTX': 10}, 100, ELIGIBLE)['ok'])
        r = S.check_allocation({'VTX': 10, 'AAA': 5}, 100, ELIGIBLE, hypothetical=['VTX'])
        self.assertTrue(r['ok'])
        self.assertEqual(r['hypothetical_used'], ['VTX'])

    def test_unavailable_zero_line_is_ignored_as_in_v237(self):
        self.assertTrue(S.check_allocation({'ZZZ': 0, 'AAA': 10}, 100, ELIGIBLE)['ok'])


class Store(unittest.TestCase):
    def test_create_edit_duplicate_delete(self):
        store = S.defaults()
        store, key = S.create(store, 'Income focus', 'More income', {'AAA': 50})
        self.assertEqual(key, 'D')
        store, key2 = S.create(store, 'Growth', '', {'RRR': 10})
        self.assertEqual(key2, 'E')
        store = S.update(store, 'D', name='Income focus 2', amounts={'AAA': 40, 'RRR': 10})
        self.assertEqual(S.get(store, 'D')['amounts'], {'AAA': 40.0, 'RRR': 10.0})
        store, copy_key = S.duplicate(store, 'D')
        self.assertEqual(S.get(store, copy_key)['amounts'], S.get(store, 'D')['amounts'])
        self.assertNotEqual(S.get(store, copy_key)['name'], S.get(store, 'D')['name'])
        with self.assertRaises(S.StrategyError):
            S.delete(store, 'D')                                          # no confirmation
        after = S.delete(store, 'D', confirm=True)
        self.assertEqual([s['key'] for s in after['strategies']], ['E', 'F'])
        self.assertEqual(S.next_key(after), 'D')

    def test_a_and_b_are_read_only_and_c_only_has_metadata(self):
        store = S.defaults()
        for key in ('A', 'B'):
            with self.assertRaises(S.StrategyError):
                S.update(store, key, name='x')
            with self.assertRaises(S.StrategyError):
                S.delete(store, key, confirm=True)
        renamed = S.update(store, 'C', name='My plan', description='Mine')
        self.assertEqual(renamed['meta']['C']['name'], 'My plan')
        with self.assertRaises(S.StrategyError):
            S.delete(renamed, 'C', confirm=True)
        store2, key = S.duplicate(store, 'A', source_amounts={'AAA': 20})
        self.assertEqual(S.get(store2, key)['amounts'], {'AAA': 20.0})

    def test_validation_rejects_duplicates_bad_names_and_keys(self):
        for bad in (dict(strategies=[dict(key='D', name='x', amounts={}), dict(key='E', name='X', amounts={})]),
                    dict(strategies=[dict(key='A', name='x', amounts={})]), dict(strategies=[dict(key='D', name='', amounts={})]),
                    dict(strategies=[dict(key='D', name='ok', amounts={'AAA': -1})]), dict(options=dict(unknown=1)), dict(options=dict(espp_thresholds=[0])),
                    dict(options=dict(espp_thresholds=list(range(1, 12))))):
            with self.assertRaises(S.StrategyError, msg=bad):
                S.validate(bad)

    def test_persistence_is_atomic_and_round_trips_and_a_damaged_file_is_the_empty_store(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'strategies.json'
            store, _ = S.create(S.defaults(), 'Plan', 'd', {'AAA': 12.34})
            S.save(store, path)
            self.assertEqual(S.load(path), S.validate(store))
            self.assertEqual([p.name for p in Path(folder).iterdir()], ['strategies.json'])
            path.write_text('{ not json', encoding='utf-8')
            self.assertEqual(S.load(path), S.defaults())
            self.assertEqual(S.load(Path(folder) / 'missing.json'), S.defaults())

    def test_labels(self):
        store, _ = S.create(S.defaults(), 'Plan', '', {})
        self.assertEqual(S.label_for('D', store), 'Plan')
        self.assertTrue(S.label_for('A', store))


class Compatibility(unittest.TestCase):
    """A v2.3.7 lab settings file keeps working, the new files are separate, and a v2.3.7 rewrite cannot delete them."""

    def test_v237_settings_file_loads_unchanged_and_new_files_are_optional(self):
        with tempfile.TemporaryDirectory() as folder:
            legacy = Path(folder) / 'strategy_lab_settings.json'
            legacy.write_text(json.dumps(dict(user_amounts=dict(AAA=50.0), method='evidence_based', scenario='Optimistic', distribution_treatment='retain',
                                              espp_options=dict(retain_pct=40.0, hold_months=3, cost_pct=0.0, tax_pct=0.0))), encoding='utf-8')
            settings = W.load_settings(legacy, Path(folder) / 'none.json', Path(folder) / 'none2.json', Path(folder) / 'none3.json')
            self.assertEqual(settings['method'], 'evidence_based')
            self.assertEqual(settings['user_amounts'], {'AAA': 50.0})
            for extra in W.EXTRA_KEYS:
                self.assertNotIn(extra, settings)
            self.assertEqual(W.without_extras(settings), lab_settings.validate(json.loads(legacy.read_text())))

    def test_extra_files_do_not_change_the_legacy_settings_file(self):
        with tempfile.TemporaryDirectory() as folder:
            legacy, strategies, hypothetical = (Path(folder) / n for n in ('s.json', 'c.json', 'h.json'))
            lab_settings.save(dict(lab_settings.defaults(), method='evidence_based'), legacy)
            before = legacy.read_bytes()
            store, _ = S.create(S.defaults(), 'Plan', '', {'AAA': 10})
            S.save(store, strategies)
            H.save(H.register(H.defaults(), dict(ticker='VTX', name='Test fund', asset_type='ETF', price=100, annual_distribution_per_share=1.5)), hypothetical)
            settings = W.load_settings(legacy, strategies, hypothetical, Path(folder) / 'e.json')
            self.assertEqual(legacy.read_bytes(), before)
            self.assertEqual(settings['custom_strategies'][0]['key'], 'D')
            self.assertIn('VTX', settings['hypothetical']['securities'])

    def test_v237_rewrite_of_the_legacy_file_leaves_the_new_files_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            legacy, strategies = Path(folder) / 's.json', Path(folder) / 'c.json'
            S.save(S.create(S.defaults(), 'Plan', '', {'AAA': 10})[0], strategies)
            snapshot = strategies.read_bytes()
            lab_settings.save(dict(lab_settings.defaults(), scenario='Conservative'), legacy)      # what v2.3.7 does on every selection change
            self.assertEqual(strategies.read_bytes(), snapshot)

    def test_legacy_validator_still_refuses_new_keys_so_none_were_added_to_it(self):
        with self.assertRaises(ValueError):
            lab_settings.validate(dict(espp_options=dict(retain_pct=10, hold_months=0, cost_pct=0, tax_pct=0, espp_thresholds=[5])))


def fake_history(years=10, price=100.0, growth=.07, dividend_per_year=2.0, last='2026-12-24'):
    from datetime import date, timedelta
    end = date.fromisoformat(last)
    closes, adjusted, dividends = [], [], []
    days = years * 365
    for i in range(0, days + 1, 7):
        day = end - timedelta(days=days - i)
        p = price * (1 + growth) ** (i / 365.0)
        closes.append((day.isoformat(), p))
        adjusted.append((day.isoformat(), p * 1.2))
    for y in range(end.year - years, end.year + 1):
        for month in (3, 6, 9, 12):
            d = date(y, month, 20)
            if d <= end:
                dividends.append((d.isoformat(), dividend_per_year / 4))
    return closes, dividends, adjusted, []


class Hypothetical(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.registry = str(Path(self.folder.name) / 'h.json')
        self.evidence = str(Path(self.folder.name) / 'e.json')
        self.calls = []

    def tearDown(self):
        self.folder.cleanup()

    def loader(self, ticker):
        self.calls.append(ticker)
        return fake_history()

    def profile(self, ticker):
        self.calls.append('profile:' + ticker)
        return dict(name='Synthetic Total Market', asset_type='ETF', category='Large Blend', expense_ratio=.0003, fund_sector_weights={'technology': .3, 'healthcare': .1},
                    source_urls=['https://example.invalid/%s' % ticker])

    def test_nothing_is_requested_until_retrieve_is_called(self):
        H.load(self.registry)
        H.validate_record(dict(ticker='vtx'))
        H.derive(dict(ticker='VTX'))
        self.assertEqual(self.calls, [])

    def test_retrieve_aligns_to_the_common_cutoff_and_records_evidence(self):
        out = H.retrieve('vtx', history_loader=self.loader, profile_loader=self.profile, cutoff='2026-06-30', registry_path=self.registry, evidence_path=self.evidence, asset_type='ETF')
        self.assertEqual(out['status'], 'retrieved', out['issues'])
        self.assertEqual(self.calls, ['VTX', 'profile:VTX'])                 # exactly one history and one profile request
        record = out['record']
        self.assertEqual(record['status'], 'usable')
        self.assertLessEqual(record['price_date'], '2026-06-30')
        self.assertEqual(record['valuation_cutoff'], '2026-06-30')
        self.assertIn('truncated', record['alignment'])
        self.assertAlmostEqual(record['annual_distribution_per_share'], 2.0, places=6)
        self.assertEqual(record['expense_ratio'], .0003)
        self.assertEqual(len(out['requests']), 2)
        import security_evidence as V
        stored = V.load_store(self.evidence)['records']['VTX']
        self.assertEqual(stored['valuation_cutoff'], '2026-06-30')
        self.assertLessEqual(stored['last_date'], '2026-06-30')

    def test_total_return_windows_never_pretend_a_short_history_is_longer(self):
        closes, divs, adjusted, splits = fake_history(years=4)
        out = H.retrieve('SHRT', history_loader=lambda t: (closes, divs, adjusted, splits), cutoff='2026-12-24', registry_path=self.registry, evidence_path=self.evidence, asset_type='ETF')
        windows = out['record']['total_returns']
        self.assertTrue(windows['1']['available'] and windows['3']['available'])
        self.assertFalse(windows['5']['available'])
        self.assertFalse(windows['10']['available'])

    def test_failed_retrieval_stores_nothing_and_keeps_an_existing_record(self):
        def boom(ticker):
            raise RuntimeError('network down')
        out = H.retrieve('VTX', history_loader=boom, registry_path=self.registry, evidence_path=self.evidence)
        self.assertEqual(out['status'], 'failed')
        self.assertEqual(H.load(self.registry)['securities'], {})
        H.retrieve('VTX', history_loader=self.loader, profile_loader=self.profile, registry_path=self.registry, evidence_path=self.evidence, asset_type='ETF')
        before = H.load(self.registry)['securities']['VTX']
        out = H.retrieve('VTX', history_loader=boom, registry_path=self.registry, evidence_path=self.evidence)
        self.assertEqual(out['status'], 'failed')
        self.assertEqual(H.load(self.registry)['securities']['VTX'], before)

    def test_missing_evidence_is_named_and_the_security_is_not_usable(self):
        registry = H.register(H.defaults(), dict(ticker='NEWF', name='Entered fund', asset_type='ETF', price=50))
        item = registry['securities']['NEWF']
        self.assertEqual(item['status'], 'incomplete')
        self.assertTrue(any('distribution' in m.lower() for m in item['missing']))
        self.assertEqual(H.usable_tickers(registry), [])
        self.assertIsNone(H.inputs_for(registry, ['NEWF'])['NEWF']['yield'])        # no yield is invented; the Lab withholds any strategy that funds it

    def test_invalid_input_is_rejected_not_repaired(self):
        for bad in (dict(ticker='bad ticker!'), dict(ticker='ABC', price=-1), dict(ticker='ABC', expense_ratio=5), dict(ticker='ABC', asset_type='Spaceship'),
                    dict(ticker='ABC', fund_sector_weights={'technology': 2})):
            with self.assertRaises(H.HypotheticalError, msg=bad):
                H.validate_record(bad)

    def test_inputs_are_zero_value_zero_cost_and_a_holding_always_wins(self):
        registry = H.register(H.defaults(), dict(ticker='VTX', name='Fund', asset_type='ETF', price=100, annual_distribution_per_share=2))
        out = H.inputs_for(registry, ['VTX', 'AAA'], held={'AAA'})
        self.assertEqual(set(out), {'VTX'})
        item = out['VTX']
        self.assertEqual((item['value'], item['income'], item['cost']), (0.0, 0.0, 0.0))
        self.assertTrue(item['hypothetical'])
        self.assertAlmostEqual(item['yield'], .02)

    def test_removal_needs_confirmation(self):
        registry = H.register(H.defaults(), dict(ticker='VTX', name='Fund', asset_type='ETF', price=100, annual_distribution_per_share=2))
        with self.assertRaises(H.HypotheticalError):
            H.remove(registry, 'VTX')
        self.assertEqual(H.remove(registry, 'VTX', confirm=True)['securities'], {})

    def test_common_cutoff_is_the_latest_stored_holdings_date(self):
        self.assertEqual(H.common_cutoff({'A': {'last_date': '2026-12-24'}, 'B': {'last_date': '2026-12-20'}}), '2026-12-24')
        self.assertIsNone(H.common_cutoff({}))


if __name__ == '__main__':
    unittest.main()
