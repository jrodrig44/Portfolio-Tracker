"""Automatic/manual intent regressions; all provider observations are synthetic."""
from contextlib import closing
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from portfolio_dividends import dividend_mode, resolve_dividend, DividendYieldMap
from portfolio_derived import reliable_per_share_dividend
from portfolio_holdings_write import HoldingsWriteService, normalize_holding_input, HoldingValidationError
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.portfolio_data import load_holdings
from nicegui_app.main import new_holding_grid_row


def payload(**updates):
    row = dict(ticker='TEST', shares=10, amount_invested=100, current_price=20,
               annual_div_per_share=None, dividend_mode='automatic',
               espp_purchase_frequency_months=6, asset_type='Stock')
    row.update(updates)
    return row


def quote(**info):
    from portfolio_dividends import utc_today
    return dict(info=info, retrieved_at=utc_today().isoformat())


class AutomaticDividendTests(unittest.TestCase):
    def test_new_ui_default(self):
        self.assertEqual(new_holding_grid_row()['dividend_mode'], 'automatic')
        self.assertIsNone(new_holding_grid_row()['annual_div_per_share'])

    def test_new_writer_default(self):
        self.assertEqual(normalize_holding_input(dict(ticker='T', espp_purchase_frequency_months=6))['dividend_mode'], 'automatic')

    def test_null_none_nan_blank(self):
        for value in (None, float('nan'), ''):
            with self.subTest(value=value):
                self.assertEqual(dividend_mode(dict(annual_div_per_share=value)), 'automatic')
                self.assertIsNone(normalize_holding_input(payload(annual_div_per_share=value))['annual_div_per_share'])

    def test_manual_positive(self):
        self.assertEqual(resolve_dividend(payload(dividend_mode='manual', annual_div_per_share=3), quote(dividendRate=9))['resolved_annual_div_per_share'], 3)

    def test_manual_zero(self):
        r = resolve_dividend(payload(dividend_mode='manual', annual_div_per_share=0), quote(dividendRate=9))
        self.assertEqual(r['resolved_annual_div_per_share'], 0)
        self.assertEqual(r['dividend_status'], 'confirmed_zero')

    def test_manual_missing_rejected(self):
        with self.assertRaises(HoldingValidationError):
            normalize_holding_input(payload(dividend_mode='manual'))

    def test_legacy_zero_protected(self):
        self.assertEqual(dividend_mode(dict(annual_div_per_share=0)), 'manual')

    def test_auto_ignores_stored_cache(self):
        self.assertIsNone(reliable_per_share_dividend(payload(annual_div_per_share=0, effective_annual_div_per_share=99)))

    def test_stock_forward_precedes_trailing(self):
        r = resolve_dividend(payload(), quote(dividendRate=4, trailingAnnualDividendRate=1))
        self.assertEqual(r['resolved_annual_div_per_share'], 4)
        self.assertEqual(r['dividend_basis'], 'forward')

    def test_fund_trailing_precedes_forward(self):
        r = resolve_dividend(payload(asset_type='ETF'), quote(dividendRate=4, trailingAnnualDividendRate=3))
        self.assertEqual(r['resolved_annual_div_per_share'], 3)
        self.assertEqual(r['dividend_basis'], 'trailing')

    def test_monthly_annual_rate_not_multiplied(self):
        self.assertEqual(resolve_dividend(payload(), quote(dividendRate=1.2))['resolved_annual_div_per_share'], 1.2)

    def test_quarterly_annual_rate_not_multiplied(self):
        self.assertEqual(resolve_dividend(payload(), quote(dividendRate=8))['resolved_annual_div_per_share'], 8)

    def test_variable_fund_history_and_special_exclusion(self):
        today = date.today()
        e = quote(dividendRate=99, quoteType='ETF')
        e.update(history_start=(today-timedelta(days=500)).isoformat(), history=[dict(date=(today-timedelta(days=i*28)).isoformat(), amount=i/10) for i in range(1,13)])
        e['history'].append(dict(date=today.isoformat(), amount=50, kind='special'))
        self.assertAlmostEqual(resolve_dividend(payload(), e)['resolved_annual_div_per_share'], 7.8)

    def test_incomplete_history_uses_labeled_provider_rate(self):
        e = quote(quoteType='ETF', trailingAnnualDividendRate=2)
        e.update(history_start=date.today().isoformat(), history=[])
        self.assertEqual(resolve_dividend(payload(), e)['dividend_method'], 'Provider annual rate: trailingAnnualDividendRate')

    def test_suspension_guard(self):
        r = resolve_dividend(payload(), quote(dividendRate=9), events=dict(calculation_guard='0'))
        self.assertEqual(r['resolved_annual_div_per_share'], 0)
        self.assertEqual(r['dividend_status'], 'guarded')

    def test_verified_reduction(self):
        self.assertEqual(resolve_dividend(payload(), quote(dividendRate=9), events=dict(recurring_annual='2'))['resolved_annual_div_per_share'], 2)

    def test_missing_not_zero(self):
        r = resolve_dividend(payload(), quote(dividendRate=0, trailingAnnualDividendYield=0))
        self.assertIsNone(r['resolved_annual_div_per_share'])
        self.assertEqual(r['dividend_status'], 'missing')

    def test_no_circular_yield(self):
        self.assertIsNone(resolve_dividend(payload(dividend_yield_pct=8))['resolved_annual_div_per_share'])

    def test_labeled_raw_yield_fallback(self):
        self.assertEqual(resolve_dividend(payload(), quote(trailingAnnualDividendYield=.02))['resolved_annual_div_per_share'], .4)
        self.assertEqual(resolve_dividend(payload(), quote(dividendYield=.7))['resolved_annual_div_per_share'], .14)

    def test_stale_provider_withheld(self):
        e = quote(dividendRate=4); e['retrieved_at'] = (date.today()-timedelta(days=5)).isoformat()
        self.assertEqual(resolve_dividend(payload(), e)['dividend_status'], 'stale')

    def test_consistent_income_yield_and_share_recalculation(self):
        q = DividendYieldMap({'TEST': .7}, evidence={'TEST':quote(dividendRate=4)})
        for shares in (10,20):
            frame = metrics_frame([payload(shares=shares)], yield_map=q)
            self.assertEqual(frame.iloc[0]['annual_income'], shares*4)
            self.assertEqual(frame.iloc[0]['dividend_yield_pct'], 20)
            self.assertEqual(frame.iloc[0]['yield_on_cost_pct'], shares*4)
            self.assertEqual(frame.iloc[0]['quoted_dividend_yield_pct'], .7)
            replay = metrics_frame(frame.to_dict(orient='records'))
            self.assertEqual(replay.iloc[0]['annual_income'], shares*4)

    def test_missing_metrics_retains_availability(self):
        r = metrics_frame([payload()]).iloc[0]
        self.assertEqual(r['dividend_status'], 'missing')
        self.assertTrue(r['effective_annual_div_per_share'] is None or __import__('pandas').isna(r['effective_annual_div_per_share']))


class DividendPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name)/'portfolio.db'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE holdings(ticker TEXT, shares REAL, amount_invested REAL, annual_div_per_share REAL DEFAULT 0, espp_purchase_frequency_months REAL, espp_acquired_shares REAL, sector TEXT, asset_type TEXT)')
            c.execute("INSERT INTO holdings VALUES('OLD',1,10,0,6,0,'Tech','Stock')")
        self.service = HoldingsWriteService(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_read_does_not_migrate(self):
        load_holdings(self.db)
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertNotIn('dividend_mode', [r[1] for r in c.execute('PRAGMA table_info(holdings)')])

    def test_add_and_restart_automatic(self):
        row=self.service.add(payload())
        saved=HoldingsWriteService(self.db).get(row['_holding_id'])
        self.assertEqual(saved['dividend_mode'], 'automatic')
        self.assertIsNone(saved['annual_div_per_share'])

    def test_manual_zero_restart(self):
        row=self.service.add(payload(dividend_mode='manual',annual_div_per_share=0))
        self.assertEqual(dividend_mode(HoldingsWriteService(self.db).get(row['_holding_id'])), 'manual')

    def test_legacy_zero_edit_preserves_intent(self):
        self.service.edit(1, dict(shares=2))
        row=self.service.get(1)
        self.assertEqual(row['dividend_mode'], 'manual')
        self.assertEqual(row['annual_div_per_share'], 0)

    def test_shares_only(self):
        self.check_edit(dict(shares=20))

    def test_basis_only(self):
        self.check_edit(dict(amount_invested=200))

    def test_shares_and_basis(self):
        self.check_edit(dict(shares=20,amount_invested=200))

    def check_edit(self, changes):
        row=self.service.add(payload())
        self.service.edit(row['_holding_id'], changes)
        saved=self.service.get(row['_holding_id'])
        self.assertEqual(saved['dividend_mode'], 'automatic')
        self.assertIsNone(saved['annual_div_per_share'])

    def test_restore_auto(self):
        row=self.service.add(payload(dividend_mode='manual',annual_div_per_share=4))
        self.service.edit(row['_holding_id'],dict(dividend_mode='automatic'))
        saved=self.service.get(row['_holding_id'])
        self.assertEqual(saved['dividend_mode'],'automatic')
        self.assertIsNone(saved['annual_div_per_share'])

    def test_migration_idempotent_preserves_unrelated(self):
        self.service.add(payload())
        with closing(sqlite3.connect(self.db)) as c, c: first=c.execute('PRAGMA table_info(holdings)').fetchall()
        self.service.add(payload(ticker='NEXT'))
        with closing(sqlite3.connect(self.db)) as c, c: self.assertEqual(first,c.execute('PRAGMA table_info(holdings)').fetchall())
        self.assertEqual(self.service.get(1)['annual_div_per_share'], 0)

class DividendDownstreamTests(unittest.TestCase):
    def snapshots(self):
        from nicegui_app.services.integrated_ai import prepare_snapshot
        result=[]
        for rate in (0, 4):
            rows=[payload(sector='Technology')]
            if rate==0:
                rows=[payload(sector='Technology', dividend_mode='manual', annual_div_per_share=0)]
            frame=metrics_frame(rows, yield_map=DividendYieldMap({'TEST':.7},evidence={'TEST':quote(dividendRate=rate)}))
            result.append(prepare_snapshot(rows, frame, 'Review', 'test', '', apply_research=False, hd_historical_context={}))
        return result

    def test_ai_inputs_and_report_totals(self):
        before, after=self.snapshots()
        self.assertEqual(before.payload['totals']['annual_income'],0)
        self.assertEqual(after.payload['totals']['annual_income'],40)
        self.assertEqual(after.inputs[0]['dividend_mode'],'automatic')
        self.assertEqual(reliable_per_share_dividend(after.inputs[0]),4)
        self.assertEqual(after.inputs[0]['dividend_source'],'Yahoo Finance')

    def test_financial_validation_dividends(self):
        from portfolio_validation import validate_financials
        after=self.snapshots()[1]
        report=validate_financials(after.inputs,after.payload)
        failures=[f for f in report['findings'] if f['status']=='FAIL']
        self.assertEqual(failures,[])

    def test_projection_stress_and_milestone_inputs(self):
        from portfolio_financial_calculations import build_financial_calculations
        profile=dict(regular_biweekly_contribution=20, espp_biweekly_contribution=0,
                     investment_horizon_years=20, employer_stock_ticker='HD', espp_discount_pct=15)
        rows=[payload(sector='Technology')]
        frame=metrics_frame(rows,yield_map=DividendYieldMap(evidence={'TEST':quote(dividendRate=4)}))
        p=build_financial_calculations(rows,frame,profile,as_of=date.today().isoformat())
        for stress in p['stress_testing'].values():
            self.assertEqual(stress['original_annual_income'],40)
        for milestones in p['dividend_income_milestones'].values():
            for milestone in milestones:
                self.assertEqual(milestone['current_annual_income'],40)
        for scenario in p['long_term_projections']['scenarios'].values():
            self.assertTrue(all(h['annual_dividend_income']>0 for h in scenario['horizons']))

    def test_confirmed_zero_remains_covered_calculation_input(self):
        from portfolio_financial_calculations import calculation_rows
        row=payload(dividend_source='Verified dividend events',dividend_status='guarded',effective_annual_div_per_share=0)
        frame=metrics_frame([row])
        self.assertEqual(calculation_rows([payload()],frame)[0]['annual_income'],0)

class DividendCompatibilityTests(unittest.TestCase):
    def test_streamlit_csv_missing_and_explicit_zero_intent(self):
        import pandas as pd
        from app import _normalize_columns
        for raw in (None, float('nan'), ''):
            frame=_normalize_columns(pd.DataFrame([dict(ticker='AA', shares=1, amount_invested=10, annual_div_per_share=raw)]))
            self.assertEqual(frame.iloc[0]['dividend_mode'],'automatic')
            self.assertTrue(pd.isna(frame.iloc[0]['annual_div_per_share']))
        frame=_normalize_columns(pd.DataFrame([dict(ticker='AA', annual_div_per_share=0, dividend_mode='manual')]))
        self.assertEqual(frame.iloc[0]['dividend_mode'],'manual')
        self.assertEqual(frame.iloc[0]['annual_div_per_share'],0)

    def test_automatic_csv_ignores_stored_provider_numbers(self):
        import pandas as pd
        from app import _normalize_columns
        frame=_normalize_columns(pd.DataFrame([dict(ticker='AA',annual_div_per_share=9,dividend_mode='automatic')]))
        self.assertTrue(pd.isna(frame.iloc[0]['annual_div_per_share']))

    def test_manual_source_displayed(self):
        row=metrics_frame([payload(dividend_mode='manual',annual_div_per_share=0)]).iloc[0]
        self.assertEqual(row['dividend_source'],'Manual override')
        self.assertEqual(row['dividend_status'],'confirmed_zero')

    def test_automatic_verified_quarterly_declaration(self):
        from tests.test_phase5b2_calculations import AdjustmentTests
        fixture=AdjustmentTests();fixture.setUp()
        try:
            fixture.rows[0].update(dividend_mode='automatic',annual_div_per_share=0)
            view=fixture.view()
            self.assertAlmostEqual(view.effective.payload['totals']['annual_income'],440)
        finally:fixture.doCleanups()

    def test_automatic_verified_monthly_declaration(self):
        from tests.test_phase5b2_calculations import AdjustmentTests
        fixture=AdjustmentTests();fixture.setUp()
        try:
            fixture.rows[0].update(dividend_mode='automatic',annual_div_per_share=0)
            facts=[fixture.fact('dividend_per_share','0.10'),fixture.fact('dividend_frequency','monthly',unit='category',measurement='point_in_time')]
            view=fixture.view(facts=facts)
            self.assertAlmostEqual(view.effective.payload['totals']['annual_income'],120)
        finally:fixture.doCleanups()

    def test_automatic_verified_suspension(self):
        from tests.test_phase5b3_events import EventTests
        fixture=EventTests();fixture.setUp()
        try:
            fixture.rows[0].update(dividend_mode='automatic',annual_div_per_share=0)
            view=fixture.view(facts=fixture.facts+[fixture.status()])
            self.assertEqual(view.effective.payload['totals']['annual_income'],0)
            self.assertEqual(view.frame.iloc[0]['effective_annual_div_per_share'],0)
        finally:fixture.doCleanups()
    def test_streamlit_manual_zero_does_not_use_yahoo(self):
        import pandas as pd
        from unittest.mock import patch
        from app import _compute_metrics
        with patch('nicegui_app.services.yahoo.current_market_data') as yahoo:
            frame=_compute_metrics(pd.DataFrame([payload(dividend_mode='manual',annual_div_per_share=0)]),{'TEST':20},{'TEST':4})
        yahoo.assert_not_called()
        self.assertEqual(frame.iloc[0]['annual_income'],0)
        self.assertEqual(frame.iloc[0]['dividend_yield_pct'],0)
        self.assertEqual(frame.iloc[0]['dividend_source'],'Manual override')
    def test_streamlit_empty_portfolio(self):
        import pandas as pd
        from app import _compute_metrics
        self.assertTrue(_compute_metrics(pd.DataFrame(),{},{}).empty)
    def test_streamlit_rejects_missing_manual_before_database_access(self):
        import pandas as pd
        from unittest.mock import patch
        from app import _save_holdings
        with patch('app.sqlite3.connect') as connection:
            with self.assertRaisesRegex(ValueError,'Manual dividend'):
                _save_holdings(pd.DataFrame([payload(dividend_mode='manual',annual_div_per_share=None)]))
        connection.assert_not_called()

    def test_manual_missing_cannot_use_cached_rate(self):
        self.assertIsNone(reliable_per_share_dividend(payload(dividend_mode='manual',annual_div_per_share=None,effective_annual_div_per_share=9)))
