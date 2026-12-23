"""Phase 5C: Yahoo fund sector refresh outcomes, bounded rechecks and honest freshness (no network)."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pandas as pd
from nicegui_app.services import yahoo
from nicegui_app.services.exports import YahooExportEnrichmentState

NOW = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)


def frame(*tickers):
    return pd.DataFrame([dict(ticker=t, asset_type='ETF', sector='', annual_income=10.0, shares=1.0, current_price=10.0, market_value=10.0, amount_invested=10.0,
                              annual_div_per_share=1.0) for t in tickers])


class FakeProxy:
    funds_data = None
    info = {}
    def history(self, **kw): return pd.DataFrame()


class Base(unittest.TestCase):
    def setUp(self):
        yahoo.clear_market_data_cache(); self.addCleanup(yahoo.clear_market_data_cache)
        self.state = YahooExportEnrichmentState()


class Classification(Base):
    def retained(self, metrics, ages):
        weights = {t: {'Technology': 1.0} for t in ages}
        meta = {t: dict(source='Yahoo Finance', retrieved_at=(NOW - timedelta(minutes=m)).isoformat(), weight_unit='fraction') for t, m in ages.items()}
        self.state.retain(metrics, dict(fund_weights=weights, fund_weight_metadata=meta))

    def test_four_distinct_states_plus_current(self):
        metrics = frame('CUR', 'OLD', 'NEW', 'AGG', 'FAIL'); self.retained(metrics, {'CUR': 10, 'OLD': 120})
        yahoo.record_sector_outcome('AGG', 'unavailable'); yahoo.record_sector_outcome('FAIL', 'failed', 'ConnectionError')
        self.assertEqual(self.state.sector_source_report(metrics, NOW), dict(CUR='current', OLD='expired', NEW='missing', AGG='unavailable', FAIL='failed'))

    def test_warning_is_concise_and_never_calls_expired_evidence_current(self):
        metrics = frame('CUR', 'OLD', 'AGG', 'TFLO'); self.retained(metrics, {'CUR': 10, 'OLD': 120})
        for t in ('AGG', 'TFLO'): yahoo.record_sector_outcome(t, 'unavailable')
        text = self.state.sector_warning(metrics, NOW)
        self.assertIn('expired and not used as current: OLD', text); self.assertIn('Yahoo supplies no sector data for AGG, TFLO (unresolved)', text)
        self.assertNotIn('CUR', text.replace('current', ''))

    def test_only_confirmed_unavailable_funds_means_no_warning_and_no_request(self):
        metrics = frame('AGG', 'TFLO'); self.state.retain(metrics, dict(fund_weights={}, fund_weight_metadata={}))
        for t in ('AGG', 'TFLO'): yahoo.record_sector_outcome(t, 'unavailable')
        self.assertIsNone(self.state.sector_warning(metrics, NOW)); self.assertFalse(self.state.sector_sources_stale(metrics, NOW))

    def test_expired_or_missing_evidence_requests_renewal_but_a_failure_backs_off(self):
        metrics = frame('OLD'); self.retained(metrics, {'OLD': 120})
        self.assertTrue(self.state.sector_sources_stale(metrics, NOW))
        yahoo.record_sector_outcome('OLD', 'failed')
        self.assertFalse(self.state.sector_sources_stale(metrics, datetime.now(timezone.utc)))
        self.assertTrue(self.state.sector_sources_stale(metrics, datetime.now(timezone.utc) + timedelta(minutes=6)))


class RecheckPolicy(Base):
    def test_windows(self):
        yahoo.record_sector_outcome('AGG', 'unavailable'); yahoo.record_sector_outcome('X', 'failed')
        now = datetime.now(timezone.utc)
        self.assertFalse(yahoo.sector_lookup_allowed('AGG', now + timedelta(hours=23))); self.assertTrue(yahoo.sector_lookup_allowed('AGG', now + timedelta(hours=25)))
        self.assertFalse(yahoo.sector_lookup_allowed('X', now + timedelta(minutes=4))); self.assertTrue(yahoo.sector_lookup_allowed('X', now + timedelta(minutes=6)))
        self.assertTrue(yahoo.sector_lookup_allowed('NEVER'))


class PackageBehaviour(Base):
    def test_unavailable_is_recorded_not_repeated_and_failure_keeps_original_receipt(self):
        calls = {'AGG': 0, 'SCHD': 0}; mode = {'SCHD': 'ok'}
        def loader(ticker, proxy, asset_type):
            calls[ticker] += 1
            if ticker == 'AGG': return {}
            if mode['SCHD'] == 'fail': raise ConnectionError('offline')
            return {'Technology': 1.0}
        with patch.object(yahoo.yf, 'Ticker', lambda t: FakeProxy()), patch.object(yahoo, '_load_fund_sector_weights', loader):
            first = yahoo.yahoo_intelligence_package(frame('AGG', 'SCHD'))
            self.assertEqual(first['sector_source_outcomes']['AGG']['status'], 'unavailable'); self.assertIn('SCHD', first['fund_weights']); self.assertNotIn('AGG', first['fund_weights'])
            receipt = first['fund_weight_metadata']['SCHD']['retrieved_at']
            # Make the SCHD cache stale so it must be requested again, then fail that request.
            yahoo._cache[('SCHD', 'fund_sector_weights')] = (yahoo._cache[('SCHD', 'fund_sector_weights')][0] - 7200, {'Technology': 1.0}); mode['SCHD'] = 'fail'
            second = yahoo.yahoo_intelligence_package(frame('AGG', 'SCHD'))
        self.assertEqual(calls['AGG'], 1)                                           # confirmed unavailable: not requested again inside the window
        self.assertEqual(second['sector_source_outcomes']['SCHD']['status'], 'failed')
        self.assertEqual(second['fund_weight_metadata']['SCHD']['retrieved_at'], receipt)   # original receipt, never relabelled as fresh


if __name__ == '__main__':
    unittest.main()
