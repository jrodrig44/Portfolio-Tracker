"""v2.3.6 verification: historical-evidence normalisation, windows, corporate actions, refresh throttling and safe persistence (synthetic data only)."""
import json
import os
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

import dividend_sustainability as DS
import security_evidence as V


def daily_prices(start, end, price0, annual_growth):
    days, out = (end - start).days, []
    for i in range(days + 1):
        day = start + timedelta(days=i)
        if day.weekday() < 5:
            out.append((day.date().isoformat(), price0 * (1 + annual_growth) ** (i / 365.25)))
    return out


def monthly(year_from, year_to, amount, day=15, skip=()):
    return [('%d-%02d-%02d' % (y, m, day), amount) for y in range(year_from, year_to + 1) for m in range(1, 13) if (y, m) not in skip]


class Windows(unittest.TestCase):
    def setUp(self):
        self.start, self.end = datetime(2014, 1, 2), datetime(2024, 12, 31)
        self.closes = daily_prices(self.start, self.end, 100.0, .05)

    def test_windows_cover_only_what_was_retrieved(self):
        short = [c for c in self.closes if c[0] >= '2022-01-01']          # 3 years of prices
        s = V.summarize_history(short, [])
        self.assertTrue(s['windows']['1']['covered']); self.assertTrue(s['windows']['3']['covered'])
        self.assertFalse(s['windows']['5']['covered']); self.assertFalse(s['windows']['10']['covered'])
        self.assertNotIn('price_cagr', s['windows']['10'])                  # nothing is extrapolated or backfilled
        full = V.summarize_history(self.closes, [])
        for w in ('1', '3', '5', '10'):
            self.assertTrue(full['windows'][w]['covered'])
            self.assertAlmostEqual(full['windows'][w]['price_cagr'], .05, places=2)

    def test_total_return_counts_a_distribution_once(self):
        divs = monthly(2014, 2024, 1.0)                                         # $12 a year on ~$100-170: about 7-9%
        s = V.summarize_history(self.closes, divs)
        price, total = s['windows']['10']['price_cagr'], s['windows']['10']['total_return_cagr']
        self.assertAlmostEqual(price, .05, places=2)                            # price growth is NOT inflated by the distributions
        self.assertGreater(total, price + .04)                                  # total return adds them (reinvested on the payment date)
        self.assertLess(total, price + .12)
        flat = daily_prices(self.start, self.end, 100.0, 0.0)
        s0 = V.summarize_history(flat, monthly(2014, 2024, 0.5))
        self.assertAlmostEqual(s0['windows']['10']['price_cagr'], 0.0, places=3)
        self.assertAlmostEqual(s0['total_return_cagr_derived'], (1 + 0.005) ** 12 - 1, delta=.004)    # 6% a year distributed monthly, reinvested
        self.assertIsNone(s0['total_return_cagr'])                              # no adjusted series supplied: the derived value never relies on adjusted close


class Distributions(unittest.TestCase):
    def setUp(self):
        self.closes = daily_prices(datetime(2014, 1, 2), datetime(2024, 12, 31), 100.0, .02)

    def test_payment_timing_across_a_year_boundary_is_not_a_cut(self):
        divs = monthly(2015, 2023, 1.0)
        divs = [d for d in divs if d[0] != '2018-12-15'] + [('2019-01-02', 1.0)]    # one payment slips from December 2018 into January 2019: 11 and 13 payments
        s = V.summarize_history(self.closes, divs)
        self.assertEqual(s['distribution_reductions'], 0)
        self.assertEqual(s['timing_normalized_years'], [2018, 2019])
        self.assertAlmostEqual(s['annual_distributions']['2018'], 12.0); self.assertAlmostEqual(s['annual_distributions']['2019'], 12.0)
        self.assertEqual(s['annual_distributions_raw']['2018'], 11.0)           # the raw total is kept for audit

    def test_a_genuine_suspension_and_cut_are_never_smoothed(self):
        skip = {(2020, m) for m in range(3, 13)} | {(2021, m) for m in range(1, 4)}
        s = V.summarize_history(self.closes, monthly(2015, 2024, 1.0, skip=skip))
        self.assertGreaterEqual(s['distribution_reductions'], 1)
        self.assertEqual(len(s['suspensions']), 1)
        self.assertGreater(s['suspensions'][0]['gap_days'], 300)
        self.assertEqual(s['suspensions'][0]['resumed'], '2021-04-15')

    def test_change_of_payment_frequency_is_not_a_suspension(self):
        divs = monthly(2015, 2019, 1.0) + [('%d-%02d-15' % (y, m), 3.0) for y in range(2020, 2025) for m in (3, 6, 9, 12)]
        self.assertEqual(V.summarize_history(self.closes, divs)['suspensions'], [])

    def test_a_dividend_raise_is_not_a_special_payment_but_a_one_off_is(self):
        raise_ = monthly(2015, 2018, 1.0) + monthly(2019, 2023, 1.5)
        self.assertEqual(V.summarize_history(self.closes, raise_)['special_payments'], [])
        one_off = [d for d in monthly(2015, 2023, 1.0) if d[0] != '2019-06-15'] + [('2019-06-15', 4.0)]
        flagged = V.summarize_history(self.closes, one_off)['special_payments']
        self.assertEqual([f['date'] for f in flagged], ['2019-06-15'])

    def test_growth_uses_the_trend_not_two_end_years(self):
        amounts = {2015: 10, 2016: 10, 2017: 10, 2018: 10, 2019: 10, 2020: 10, 2021: 10, 2022: 10, 2023: 20}      # one unusual final year
        divs = [('%d-%02d-15' % (y, m), a / 4) for y, a in amounts.items() for m in (3, 6, 9, 12)]
        s = V.summarize_history(self.closes, divs)
        self.assertGreater(s['dividend_cagr_endpoint'], s['dividend_cagr'] * 1.3)    # endpoint CAGR would be dominated by the last year
        self.assertGreater(s['dividend_cagr'], 0)

    def test_a_year_without_distributions_gives_no_growth_estimate(self):
        divs = [d for d in monthly(2015, 2024, 1.0) if not d[0].startswith('2019')]
        s = V.summarize_history(self.closes, divs)
        self.assertIsNone(s['dividend_cagr']); self.assertIn('consecutive complete', s['dividend_cagr_reason'])


class CorporateActions(unittest.TestCase):
    def test_split_notes(self):
        self.assertIn('Split', V._split_note(4.0)); self.assertIn('Split', V._split_note(1 / 3))
        self.assertIn('Non-standard', V._split_note(1.032))

    def test_refresh_records_splits_from_the_loader(self):
        closes = daily_prices(datetime(2016, 1, 4), datetime(2024, 12, 31), 50.0, .03)
        loader = lambda t: (closes, monthly(2017, 2023, .2), None, [('2021-07-20', 4.0), ('2022-12-20', 1 / 3)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'e.json'
            V.refresh_evidence(['AAA'], loader, path=path)
            splits = V.load_store(path)['records']['AAA']['splits']
        self.assertEqual([s['date'] for s in splits], ['2021-07-20', '2022-12-20'])
        self.assertTrue(all(s['note'] for s in splits))


class RefreshAndPersistence(unittest.TestCase):
    def loader(self, calls):
        closes = daily_prices(datetime(2016, 1, 4), datetime(2024, 12, 31), 50.0, .03)
        def load(ticker):
            calls.append(ticker)
            return closes, monthly(2017, 2023, .2), None
        return load

    def test_repeated_refreshes_do_not_call_the_provider_again(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'e.json'
            now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
            self.assertEqual(V.refresh_evidence(['AAA', 'BBB'], self.loader(calls), path=path, now=now), {'AAA': 'refreshed', 'BBB': 'refreshed'})
            again = V.refresh_evidence(['AAA', 'BBB'], self.loader(calls), path=path, now=now + timedelta(minutes=20))
            self.assertTrue(all(v.startswith('skipped') for v in again.values()))
            self.assertEqual(calls, ['AAA', 'BBB'])                                   # no second request
            later = V.refresh_evidence(['AAA'], self.loader(calls), path=path, now=now + timedelta(hours=2))
            self.assertEqual(later, {'AAA': 'refreshed'})
            forced = V.refresh_evidence(['BBB'], self.loader(calls), path=path, now=now + timedelta(hours=2, minutes=1), force=True)
            self.assertEqual(forced, {'BBB': 'refreshed'})

    def test_a_failed_retrieval_keeps_the_original_evidence_and_timestamp_and_flags_stale_evidence(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'e.json'
            first = datetime(2026, 1, 5, tzinfo=timezone.utc)
            V.refresh_evidence(['AAA'], self.loader(calls), path=path, now=first)
            original = V.load_store(path)['records']['AAA']
            def boom(t): raise ConnectionError('offline')
            out = V.refresh_evidence(['AAA'], boom, path=path, now=first + timedelta(days=100))
            self.assertTrue(out['AAA'].startswith('failed'))
            kept = V.load_store(path)['records']['AAA']
            self.assertEqual(kept['retrieved_at'], original['retrieved_at'])           # the receipt keeps its ORIGINAL time
            self.assertEqual(kept['price_cagr'], original['price_cagr'])
            self.assertEqual(kept['last_refresh_failure'], out['AAA'])
            self.assertEqual(V.freshness(kept, first + timedelta(days=100)), 'stale')

    def test_corrupt_or_incomplete_files_fail_safely(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'e.json'
            for text in ('', '{', '[]', 'null', '{"records": 5}', '{"records": []}'):
                path.write_text(text, encoding='utf-8')
                self.assertEqual(V.load_store(path)['records'], {})
            path.write_text(json.dumps({'records': {'GOOD': {'ticker': 'GOOD', 'price_cagr': .05}, 'BAD': 'oops', 'WORSE': [1]}}), encoding='utf-8')
            self.assertEqual(sorted(V.load_store(path)['records']), ['GOOD'])
            # a partial record (fields missing) must not crash the assumption resolver or the sustainability review
            import strategy_lab as L
            inputs = {'GOOD': dict(value=1000.0, income=50.0, kind='stock', asset_type='Stock', sector='X', cost=900.0, employer=False)}
            scenario = L.SCENARIOS['Moderate']
            a = L.resolve_assumptions(inputs, scenario, 'evidence_based', evidence=V.load_store(path)['records'])['GOOD']
            self.assertEqual(a['dividend_growth'], scenario['dividend_growth'])        # missing field keeps the scenario value
            self.assertTrue(a['basis']['dividend_growth']['uniform_fallback'])
            DS.review(inputs, V.load_store(path)['records']); DS.evidence_matrix(inputs, V.load_store(path)['records'])

    def test_writes_are_atomic_and_leave_no_temporary_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'e.json'
            V.save_store(dict(version=1, records={'A': {'ticker': 'A'}}), path)
            original = path.read_text(encoding='utf-8')
            class Unserialisable: pass
            with self.assertRaises(TypeError):
                V.save_store(dict(version=1, records={'A': Unserialisable()}), path)
            self.assertEqual(path.read_text(encoding='utf-8'), original)               # the earlier file is intact after a failed write
            self.assertEqual([p.name for p in Path(folder).iterdir()], ['e.json'])

    def test_both_new_json_files_are_git_ignored_and_default_to_data(self):
        root = Path(__file__).resolve().parents[1]
        ignored = (root / '.gitignore').read_text(encoding='utf-8')
        self.assertIn('/data/strategy_lab_settings.json', ignored); self.assertIn('/data/security_projection_evidence.json', ignored)
        self.assertEqual(V.DEFAULT_PATH, root / 'data' / 'security_projection_evidence.json')
        with unittest.mock.patch.dict(os.environ, {'PORTFOLIO_SECURITY_EVIDENCE_PATH': 'X:/elsewhere.json'}):
            self.assertEqual(V.default_path(), Path('X:/elsewhere.json'))


class Matrix(unittest.TestCase):
    def test_unavailable_coverage_is_not_a_verified_conclusion(self):
        inputs = {'STK': dict(value=1000.0, income=40.0, kind='stock', asset_type='Stock', sector='X', cost=900.0, employer=False),
                  'RE': dict(value=1000.0, income=60.0, kind='reit', asset_type='REIT', sector='Real Estate', cost=900.0, employer=False),
                  'BND': dict(value=1000.0, income=40.0, kind='bond_fund', asset_type='Bond Fund', sector='Bond', cost=900.0, employer=False)}
        closes = daily_prices(datetime(2014, 1, 2), datetime(2024, 12, 31), 100.0, .03)
        record = V.evidence_record('X', V.summarize_history(closes, monthly(2015, 2023, 1.0), None), retrieved_at=datetime.now(timezone.utc).isoformat())
        evidence = {t: dict(record, ticker=t) for t in inputs}
        m = {r['ticker']: r['cells'] for r in DS.evidence_matrix(inputs, evidence)['rows']}
        self.assertEqual(m['STK']['Earnings coverage']['provenance'], 'Unavailable'); self.assertEqual(m['STK']['REIT FFO/AFFO coverage']['provenance'], 'Not applicable')
        self.assertEqual(m['RE']['Earnings coverage']['provenance'], 'Not applicable'); self.assertEqual(m['RE']['REIT FFO/AFFO coverage']['provenance'], 'Unavailable')
        self.assertEqual(m['BND']['Bond duration / rate sensitivity']['provenance'], 'Unavailable')
        self.assertEqual(m['STK']['Distribution history']['provenance'], 'Historical observation'); self.assertEqual(m['STK']['Dividend growth']['provenance'], 'Derived')
        with_duration = DS.evidence_matrix(inputs, evidence, user={'BND': dict(duration_years=6.0)})
        self.assertEqual({r['ticker']: r['cells'] for r in with_duration['rows']}['BND']['Bond duration / rate sensitivity']['provenance'], 'Scenario assumption')
        supplied = DS.evidence_matrix(inputs, evidence, coverage={'STK': dict(payout_ratio=.5, fcf_payout=.6)})
        self.assertEqual({r['ticker']: r['cells'] for r in supplied['rows']}['STK']['Earnings coverage']['provenance'], 'Verified')
        review = {r['ticker']: r for r in DS.review(inputs, evidence)['rows']}
        for t in ('STK', 'RE', 'BND'):
            self.assertFalse(review[t]['sustainability_verified'])
        self.assertIn('not verified', review['STK']['summary'])
        with_cov = {r['ticker']: r for r in DS.review({'STK': inputs['STK']}, {'STK': evidence['STK']}, coverage={'STK': dict(payout_ratio=.4, fcf_payout=.5, debt_service_pressure=.2)})['rows']}
        self.assertNotIn('not verified', with_cov['STK']['summary'])


if __name__ == '__main__':
    unittest.main()
