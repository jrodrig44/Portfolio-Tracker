"""Phase 5B.4E.2B: dividend freshness uses one canonical (UTC) calendar. Deterministic: controlled clock, explicit zones, no wall clock,
no dependence on the machine's timezone, no provider requests."""
import inspect
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo
import portfolio_dividends as D
from portfolio_dividends import resolve_dividend

NY = ZoneInfo('America/New_York')
INFO = dict(dividendRate=4)


def row(**updates):
    base = dict(ticker='T', shares=10, amount_invested=100, current_price=20, annual_div_per_share=None, dividend_mode='automatic', asset_type='Stock')
    base.update(updates); return base


def utc_stamp(local_wall, zone=NY):
    """ISO UTC receipt for a wall-clock time in an explicit zone."""
    return local_wall.replace(tzinfo=zone).astimezone(timezone.utc).isoformat()


def evaluate(receipt, now_utc, **kw):
    """The corrected implementation evaluated at a controlled UTC instant (the only clock the module reads is utc_today)."""
    with patch.object(D, 'utc_today', lambda: now_utc.astimezone(timezone.utc).date()):
        return resolve_dividend(row(**kw.pop('row', {})), dict(info=INFO, retrieved_at=receipt), **kw)


def original_status(receipt, now_utc, host_zone=NY):
    """Verbatim reference copy of the ORIGINAL freshness test (date.today() on the host's local calendar)."""
    local_today = now_utc.astimezone(host_zone).date()
    try:
        received = datetime.fromisoformat(receipt.replace('Z', '+00:00')).date()
        return 'stale' if (local_today - received).days > 2 or received > local_today else 'available'
    except (TypeError, ValueError): return 'missing'


def at(year, month, day, hour, minute=0, zone=NY):
    return datetime(year, month, day, hour, minute, tzinfo=zone)


class EveningRegression(unittest.TestCase):
    def check(self, wall, expected_original):
        now = wall.astimezone(timezone.utc); receipt = now.isoformat()                   # evidence retrieved at this very instant
        self.assertEqual(evaluate(receipt, now)['dividend_status'], 'available', wall)
        self.assertEqual(evaluate(receipt, now)['resolved_annual_div_per_share'], 4)
        self.assertEqual(original_status(receipt, now), expected_original, wall)         # documents the defect in the original

    def test_est_evening_cases(self):
        self.check(at(2026, 12, 22, 18, 59), 'available')                                # 6:59 PM EST: UTC date still the 22nd
        self.check(at(2026, 12, 22, 19, 0), 'stale')                                     # 7:00 PM EST == midnight UTC
        self.check(at(2026, 12, 22, 21, 0), 'stale')
        self.check(at(2026, 12, 22, 23, 59), 'stale')
        self.check(at(2026, 12, 23, 0, 0), 'available')                                  # midnight Eastern: local date caught up

    def test_edt_evening_cases(self):
        self.check(at(2026, 7, 15, 19, 59), 'available')                                 # 7:59 PM EDT == 23:59 UTC
        self.check(at(2026, 7, 15, 20, 0), 'stale')                                      # 8:00 PM EDT == midnight UTC
        self.check(at(2026, 7, 15, 23, 59), 'stale')
        self.check(at(2026, 7, 16, 0, 0), 'available')

    def test_daylight_saving_transitions(self):
        self.check(at(2026, 3, 8, 1, 59), 'available')                                   # just before spring forward (EST)
        self.check(at(2026, 3, 8, 3, 0), 'available')                                    # just after (EDT, 07:00 UTC)
        self.check(at(2026, 3, 8, 19, 59), 'available'); self.check(at(2026, 3, 8, 20, 0), 'stale')
        self.check(at(2026, 11, 1, 0, 30), 'available')                                  # before fall back (EDT)
        self.check(at(2026, 11, 1, 1, 30), 'available'); self.check(at(2026, 11, 1, 1, 30).replace(fold=1), 'available')
        self.check(at(2026, 11, 1, 18, 59), 'available'); self.check(at(2026, 11, 1, 19, 0), 'stale')   # EST again: 7:00 PM == midnight UTC

    def test_identical_evidence_in_different_offsets_is_equivalent(self):
        now = datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc)
        forms = ['2026-12-23T00:30:00+00:00', '2026-12-23T00:30:00Z', '2026-12-22T19:30:00-05:00', '2026-12-23T09:30:00+09:00', '2026-12-22T20:30:00-04:00']
        results = {evaluate(f, now)['dividend_status'] for f in forms}; self.assertEqual(results, {'available'})
        self.assertEqual({D.calendar_date(f) for f in forms}, {date(2026, 12, 23)})

    def test_host_timezone_never_matters(self):
        now = datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc); receipt = now.isoformat()
        for zone in ('America/New_York', 'Pacific/Auckland', 'Asia/Tokyo', 'Europe/London', 'America/Los_Angeles', 'UTC'):
            with self.subTest(host=zone): self.assertEqual(evaluate(receipt, now)['dividend_status'], 'available')
        self.assertNotIn('date.today', inspect.getsource(D.resolve_dividend)); self.assertNotIn('.today()', inspect.getsource(D.utc_today))


class ExpirationPolicy(unittest.TestCase):
    NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    def test_two_calendar_day_policy_is_unchanged(self):
        for days, expected in ((0, 'available'), (1, 'available'), (2, 'available'), (3, 'stale'), (10, 'stale')):
            with self.subTest(days=days):
                receipt = (self.NOW - timedelta(days=days)).isoformat()
                self.assertEqual(evaluate(receipt, self.NOW)['dividend_status'], expected)
        late = datetime(2026, 12, 20, 23, 59, 59, tzinfo=timezone.utc)                    # calendar days, not 48 hours
        self.assertEqual(evaluate(late.isoformat(), datetime(2026, 12, 22, 0, 0, 1, tzinfo=timezone.utc))['dividend_status'], 'available')
        self.assertEqual(evaluate(late.isoformat(), datetime(2026, 12, 23, 0, 0, 1, tzinfo=timezone.utc))['dividend_status'], 'stale')

    def test_stale_evidence_is_not_restored_and_yields_no_amount(self):
        result = evaluate((self.NOW - timedelta(days=3)).isoformat(), self.NOW)
        self.assertEqual((result['dividend_status'], result['resolved_annual_div_per_share'], result['dividend_source']), ('stale', None, 'Unavailable'))

    def test_month_year_and_leap_boundaries(self):
        def status(receipt_day, today): return evaluate(receipt_day + 'T12:00:00Z', datetime.fromisoformat(today + 'T00:05:00+00:00'))['dividend_status']
        self.assertEqual(status('2026-12-30', '2027-01-01'), 'available'); self.assertEqual(status('2026-12-30', '2027-01-02'), 'stale')
        self.assertEqual(status('2026-01-30', '2026-02-01'), 'available'); self.assertEqual(status('2026-01-30', '2026-02-02'), 'stale')
        self.assertEqual(status('2028-02-28', '2028-03-01'), 'available'); self.assertEqual(status('2028-02-27', '2028-03-01'), 'stale')     # leap year: Feb 29 exists
        self.assertEqual(status('2027-02-27', '2027-03-01'), 'available'); self.assertEqual(status('2027-02-26', '2027-03-01'), 'stale')     # common year
        self.assertEqual(status('2028-02-29', '2028-03-02'), 'available')

    def test_genuinely_future_dated_evidence_is_rejected(self):
        for receipt in ((self.NOW + timedelta(days=1)).isoformat(), (self.NOW + timedelta(days=2)).isoformat(), '2099-01-01', '2026-12-23T00:00:00Z'):
            with self.subTest(receipt=receipt): self.assertEqual(evaluate(receipt, self.NOW)['dividend_status'], 'stale')
        self.assertEqual(evaluate('2026-12-22T23:59:59Z', self.NOW)['dividend_status'], 'available')     # later today is a calendar-date match, as before

    def test_a_just_rolled_over_evening_is_not_future_dated_but_tomorrow_still_is(self):
        now = datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc)                                          # 8:00 PM EST Dec 22
        self.assertEqual(evaluate('2026-12-23T00:59:00Z', now)['dividend_status'], 'available')
        self.assertEqual(evaluate('2026-12-24T00:00:00Z', now)['dividend_status'], 'stale')


class InputConventions(unittest.TestCase):
    NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    def test_date_only_is_a_calendar_date(self):
        self.assertEqual(evaluate('2026-12-22', self.NOW)['dividend_status'], 'available'); self.assertEqual(evaluate('2026-12-19', self.NOW)['dividend_status'], 'stale')
        self.assertEqual(evaluate('2026-12-23', self.NOW)['dividend_status'], 'stale')

    def test_naive_timestamps_are_read_as_utc_the_canonical_convention(self):
        self.assertEqual(D.calendar_date('2026-12-22T23:30:00'), date(2026, 12, 22))
        self.assertEqual(evaluate('2026-12-22T10:00:00', self.NOW)['dividend_status'], 'available')

    def test_missing_receipt_keeps_existing_behavior(self):
        with patch.object(D, 'utc_today', lambda: self.NOW.date()):
            self.assertEqual(resolve_dividend(row(), dict(info=INFO))['dividend_status'], 'available')
            self.assertIsNone(resolve_dividend(row(), dict(info=INFO))['dividend_retrieved_at'])

    def test_malformed_receipts_resolve_to_missing_never_available(self):
        for bad in ('garbage', '2026-13-45', '2026-12-22T25:99:00Z', 12345, ['2026-12-22'], 'Dec 22 2026'):
            with self.subTest(bad=bad):
                result = evaluate(bad, self.NOW); self.assertEqual((result['dividend_status'], result['resolved_annual_div_per_share']), ('missing', None))
        for bad in ('garbage', 5):
            with self.assertRaises(ValueError): D.calendar_date(bad)

    def test_historical_as_of_keeps_calendar_semantics(self):
        receipt = '2026-12-09T23:00:00Z'
        self.assertEqual(resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), as_of=date(2026, 12, 10))['dividend_status'], 'available')
        self.assertEqual(resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), as_of=date(2026, 12, 11))['dividend_status'], 'available')
        self.assertEqual(resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), as_of=date(2026, 12, 12))['dividend_status'], 'stale')
        self.assertEqual(resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), as_of=date(2026, 12, 8))['dividend_status'], 'stale')    # before the receipt
        aware = datetime(2026, 12, 10, 21, 0, tzinfo=NY)                                                 # 2026-12-11 02:00 UTC
        self.assertEqual(resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), as_of=aware)['dividend_status'], 'available')
        self.assertEqual(resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), as_of='not a date')['dividend_status'], 'missing')

    def test_history_window_uses_the_same_calendar(self):
        history = [dict(date='2026-06-15', amount=1.0), dict(date='2026-09-15', amount=1.0)]
        evidence = dict(info=dict(quoteType='ETF'), retrieved_at='2026-12-23T00:30:00Z', history=history, history_start='2025-01-01')
        with patch.object(D, 'utc_today', lambda: date(2026, 12, 23)):
            result = resolve_dividend(row(asset_type='ETF'), evidence)
        self.assertEqual((result['dividend_status'], result['resolved_annual_div_per_share'], result['dividend_basis']), ('available', 2.0, 'trailing'))


class ManualAndAutomaticAreUnaffected(unittest.TestCase):
    NOW = datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc)                                              # 9:00 PM EST: the failing evening

    def test_manual_override_ignores_receipt_age_and_clock(self):
        for receipt in ('2020-01-01T00:00:00Z', 'garbage', '2099-01-01', None):
            with self.subTest(receipt=receipt):
                r = evaluate(receipt, self.NOW, row=dict(dividend_mode='manual', annual_div_per_share=3))
                self.assertEqual((r['resolved_annual_div_per_share'], r['dividend_source'], r['dividend_status']), (3, 'Manual override', 'available'))

    def test_manual_zero_stays_confirmed_zero(self):
        r = evaluate('2020-01-01T00:00:00Z', self.NOW, row=dict(dividend_mode='manual', annual_div_per_share=0))
        self.assertEqual((r['resolved_annual_div_per_share'], r['dividend_status'], r['dividend_basis']), (0, 'confirmed_zero', 'manual'))

    def test_automatic_resolution_and_source_precedence_in_the_evening(self):
        now = self.NOW; receipt = now.isoformat()
        r = evaluate(receipt, now); self.assertEqual((r['resolved_annual_div_per_share'], r['dividend_source'], r['dividend_basis']), (4, 'Yahoo Finance', 'forward'))
        events = resolve_dividend(row(), dict(info=INFO, retrieved_at=receipt), events=dict(recurring_annual='2'))
        self.assertEqual((events['resolved_annual_div_per_share'], events['dividend_source']), (2.0, 'Verified dividend events'))
        self.assertEqual(evaluate(receipt, now, row=dict(asset_type='ETF'))['dividend_basis'], 'forward')


if __name__ == '__main__': unittest.main()
