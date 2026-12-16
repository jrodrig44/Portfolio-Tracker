"""Phase 1G: persisted history survives active-position filtering and reopening."""
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from beneficial_exposure import beneficial_metrics_frame
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.portfolio_data import load_holdings, portfolio_summary
from portfolio_analysis import build_analysis
from portfolio_derived import is_active_holding
from portfolio_export import build_export_package, build_export_payload
from portfolio_health import build_portfolio_health
from portfolio_holdings_write import HoldingsWriteService, HoldingValidationError
from portfolio_insights import build_portfolio_insights
from portfolio_research import research_contexts
from portfolio_transactions import TransactionService, TransactionReversalError
from shared_data_preparation import persist_live_snapshot_if_ready
from tests.test_nicegui_phase2b_holdings import COLUMNS


class ClosedPositionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.temp.name) / 'portfolio.db'
        with sqlite3.connect(self.db) as c:
            c.execute(f'CREATE TABLE holdings ({COLUMNS}, current_price REAL, market_value REAL, annualized_income REAL)')
            c.executemany('INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,market_value,annualized_income) VALUES (?,?,?,?,?,?,?)', [('JEPI',100,5200,58.5,4,5850,400),('SCHD',100,2500,30,1,3000,100)])
        self.sales = TransactionService(self.db)
        self.writer = HoldingsWriteService(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def sell(self, id=1, shares=100):
        price = 58.5 if id == 1 else 30
        return self.sales.sell(id, sale_date='2026-12-15', shares_sold=str(shares), sale_price=str(price), net_proceeds=str(price*shares), destination='securities', confirmed=True)

    def rows(self):
        return load_holdings(self.db)

    def metrics(self):
        return metrics_frame(self.rows())

    def check(self, count, value, cost, income, largest):
        summary = portfolio_summary(self.rows())
        self.assertEqual(summary['holding_count'], count)
        for key, expected in [('portfolio_value',value),('cost_basis',cost),('unrealized_gain',value-cost),('annual_income',income)]:
            self.assertAlmostEqual(summary[key], expected)
        self.assertEqual(summary['largest_holding'], largest)
        analysis = build_analysis(self.metrics())
        self.assertEqual(analysis['totals']['total_portfolio_value'],value)
        self.assertEqual(analysis['totals']['total_estimated_annual_income'],income)
        self.assertEqual(analysis['totals']['largest_holding'],largest)
        return summary

    def test_original_portfolio(self):
        self.assertAlmostEqual(self.check(2,8850,7700,500,'JEPI')['largest_weight_pct'],66.101694915)

    def test_one_closed_one_active(self):
        sale=self.sell()
        self.assertEqual(float(sale['realized_gain_loss']),650)
        self.assertEqual(self.check(1,3000,2500,100,'SCHD')['largest_weight_pct'],100)

    def test_all_closed(self):
        self.sell();self.sell(2)
        self.assertEqual(self.check(0,0,0,0,'N/A')['largest_weight_pct'],0)
        self.assertEqual(len(self.rows()),2)

    def test_empty_database(self):
        with sqlite3.connect(self.db) as c:c.execute('DELETE FROM holdings')
        self.check(0,0,0,0,'N/A')

    def test_positive_fraction(self):
        self.assertTrue(is_active_holding({'shares':0.00000001}))
        self.assertEqual(portfolio_summary([{'ticker':'T','shares':0.01,'market_value':1}])['holding_count'],1)

    def test_invalid_quantities(self):
        from portfolio_derived import active_holdings_frame
        self.assertTrue(active_holdings_frame(pd.DataFrame([{'ticker':'MISSING'}])).empty)
        for value in [None,'',float('nan'),float('inf'),'bad',-1,0]:
            with self.subTest(value=value):self.assertFalse(is_active_holding({'shares':value}))

    def test_missing_prices_do_not_close_position_or_rank(self):
        with sqlite3.connect(self.db) as c:c.execute('UPDATE holdings SET current_price=NULL')
        s=portfolio_summary(self.rows())
        self.assertEqual(s['holding_count'],2);self.assertEqual(s['largest_holding'],'N/A')
        self.assertEqual(build_analysis(self.metrics())['totals']['largest_holding'],'N/A')

    def test_partly_missing_prices_do_not_rank(self):
        with sqlite3.connect(self.db) as c:c.execute("UPDATE holdings SET current_price=NULL WHERE ticker='JEPI'")
        self.assertEqual(portfolio_summary(self.rows())['largest_holding'],'N/A')

    def test_restart_preserves_closed_state(self):
        self.sell();self.sell(2)
        self.sales=TransactionService(self.db)
        self.check(0,0,0,0,'N/A')

    def test_full_sale_reversal_sequence(self):
        a=self.sell();b=self.sell(2)
        self.sales.reverse(b['transaction_id'],confirmed=True)
        self.check(1,3000,2500,100,'SCHD')
        self.sales.reverse(a['transaction_id'],confirmed=True)
        self.check(2,8850,7700,500,'JEPI')
        payload=build_export_payload(self.rows(),self.metrics(),portfolio_db_path=self.db,hd_historical_context={})
        self.assertEqual(payload['transaction_summary']['lifetime_realized'],0)

    def test_reversal_uses_current_price_and_dividend(self):
        sale=self.sell()
        with sqlite3.connect(self.db) as c:c.execute("UPDATE holdings SET current_price=60, annual_div_per_share=5 WHERE ticker='JEPI'")
        self.sales.reverse(sale['transaction_id'],confirmed=True)
        self.check(2,9000,7700,600,'JEPI')

    def reopen(self):
        rows=self.rows()
        rows[0].update(shares=10,amount_invested=550)
        self.writer.save_grid(rows,expected_rows=self.rows())

    def test_manual_reopening_preserves_identity_and_history(self):
        sale=self.sell();identity=self.rows()[0]['holding_identity'];self.reopen()
        row=self.rows()[0]
        self.assertEqual(row['holding_identity'],identity)
        self.assertEqual((row['shares'],row['cost_basis'],row['average_cost']),(10,550,55))
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM holdings').fetchone()[0],2)
        payload=build_export_payload(self.rows(),self.metrics(),portfolio_db_path=self.db,hd_historical_context={})
        self.assertEqual(payload['transaction_summary']['lifetime_realized'],650)

    def test_reopening_blocks_unsafe_reversal(self):
        sale=self.sell();self.reopen()
        with self.assertRaises(TransactionReversalError):self.sales.reverse(sale['transaction_id'],confirmed=True)

    def test_active_only_save_preserves_closed_record(self):
        self.sell();rows=[r for r in self.rows() if is_active_holding(r)]
        self.writer.save_grid(rows,expected_rows=rows)
        self.assertEqual(len(self.rows()),2)

    def test_duplicate_reopened_grid_rejected_atomically(self):
        self.sell();rows=self.rows();duplicate=dict(rows[0]);duplicate.pop('_holding_id');duplicate.update(shares=10,amount_invested=550)
        with self.assertRaises(HoldingValidationError):self.writer.save_grid(rows+[duplicate],expected_rows=rows)
        self.assertEqual(len(self.rows()),2)

    def test_partial_sale_stale_columns(self):
        sale=self.sell(shares=25)
        self.check(2,7387.5,6400,400,'JEPI')
        row=self.rows()[0]
        self.assertEqual((row['shares'],row['market_value'],row['annual_income'],row['unrealized_gain']),(75,4387.5,300,487.5))
        self.assertEqual(float(sale['realized_gain_loss']),162.5)

    def test_analysis_excludes_closed_rows(self):
        self.sell();package=build_analysis(self.metrics())
        self.assertEqual([r['ticker'] for r in package['income_quality']],['SCHD'])
        self.assertEqual(package['snowball']['current_annual_income'],100)

    def test_health_matches_only_active(self):
        self.sell();metrics=self.metrics()
        self.assertEqual(build_portfolio_health(metrics),build_portfolio_health(metrics[metrics.ticker.eq('SCHD')]))

    def test_research_excludes_closed(self):
        self.sell();self.assertEqual(list(research_contexts(self.rows())),['SCHD'])

    def test_csv_and_json_preserve_sales_but_exclude_closed(self):
        self.sell();package=build_export_package(self.rows(),self.metrics(),portfolio_db_path=self.db,hd_historical_context={})
        self.assertEqual(pd.read_csv(io.StringIO(package['holdings.csv'])).ticker.tolist(),['SCHD'])
        payload=json.loads(package['portfolio_export.json'])
        self.assertEqual(payload['totals']['holdings_count'],1)
        self.assertEqual(payload['transaction_summary']['lifetime_realized'],650)

    def test_empty_models_and_exports(self):
        self.sell();self.sell(2)
        self.assertEqual(build_portfolio_health(self.metrics())['health_score'],0)
        self.assertEqual(build_portfolio_insights(self.metrics())['observations'],[])
        package=build_export_package(self.rows(),self.metrics(),portfolio_db_path=self.db,hd_historical_context={})
        self.assertEqual(json.loads(package['portfolio_export.json'])['holdings'],[])

    def test_zero_live_snapshot(self):
        self.sell();self.sell(2);writes=[]
        result=persist_live_snapshot_if_ready(self.metrics(),Path(self.temp.name)/'history.db',snapshot_writer=lambda *a,**kw:writes.append((a,kw)))
        self.assertEqual(result,'Updated');self.assertTrue(writes)
        self.assertIn(0.0,writes[0][0])

    def test_hd_reconciles_before_filter(self):
        frame=metrics_frame([{'ticker':'HD','shares':0,'amount_invested':0,'current_price':100}])
        context={'available':True,'reconciliation':{'current_custody':{'merrill_shares':'0','equate_shares':'2','combined_beneficial_shares':'2','reconciliation_complete':True}}}
        result=beneficial_metrics_frame(frame,context)
        self.assertEqual(result.iloc[0]['shares'],2)
        self.assertEqual(result.iloc[0]['market_value'],200)


    def test_add_closed_ticker_reuses_identity(self):
        self.sell()
        before=self.rows()[0]
        reopened=self.writer.add({'ticker':'JEPI','shares':10,'amount_invested':550,'espp_purchase_frequency_months':6})
        self.assertEqual(reopened['_holding_id'],before['_holding_id'])
        self.assertEqual(reopened['holding_identity'],before['holding_identity'])
        self.assertEqual(len(self.rows()),2)

    def test_ai_context_contains_only_active_securities(self):
        from nicegui_app.services.ai_context import build_ai_context
        self.sell()
        context=build_ai_context(self.rows(),self.metrics(),'Comprehensive Portfolio Review','',history=[],external_context={},portfolio_db_path=self.db,hd_historical_context={})
        self.assertEqual(context['portfolio_snapshot']['holdings_count'],1)
        self.assertNotIn('JEPI',json.dumps(context['calculated_metrics']))
        self.assertIn('SCHD',json.dumps(context))

    def test_committed_sale_recalculates_during_price_outage(self):
        from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
        history=Path(self.temp.name)/'history.db'
        history.touch()
        coordinator=ReadOnlyRefreshCoordinator(self.db,history,history_loader=lambda p:[],market_loader=lambda t:({'JEPI':58.5,'SCHD':30},{}),snapshot_persister=lambda *a,**kw:'Unchanged')
        coordinator.refresh(True)
        self.sell()
        coordinator.market_loader=lambda t:({}, {})
        result=coordinator.refresh(True)
        self.assertEqual(portfolio_summary(result.metrics.to_dict(orient='records'))['holding_count'],1)
        self.assertEqual(portfolio_summary(result.metrics.to_dict(orient='records'))['portfolio_value'],3000)


    def test_background_research_excludes_closed(self):
        from supplemental_research_worker import _load_holdings_contexts
        self.sell()
        with sqlite3.connect(self.db) as c:
            c.execute('ALTER TABLE holdings ADD COLUMN dividend_yield_pct REAL DEFAULT 0')
        self.assertEqual(list(_load_holdings_contexts(self.db)),['SCHD'])

    def test_zero_snapshot_preserves_prior_history(self):
        from stash_history import ensure_history_schema
        history=Path(self.temp.name)/'history.db'
        ensure_history_schema(history)
        with sqlite3.connect(history) as c:
            c.execute("INSERT INTO live_portfolio_snapshots(snapshot_date,portfolio_value,source_type) VALUES ('2020-01-01',8850,'live')")
        self.sell();self.sell(2)
        self.assertEqual(persist_live_snapshot_if_ready(self.metrics(),history),'Updated')
        with sqlite3.connect(history) as c:
            values=c.execute('SELECT portfolio_value FROM live_portfolio_snapshots ORDER BY snapshot_date').fetchall()
        self.assertEqual(values,[(8850.0,),(0.0,)])


    def test_realized_gains_and_proceeds_across_full_reversals(self):
        from portfolio_valuation import transaction_totals
        a=self.sell(); b=self.sell(2)
        self.assertEqual(transaction_totals(self.db)['lifetime_realized'],1150)
        with sqlite3.connect(self.db) as c:
            proceeds=sum(float(row[0]) for row in c.execute("SELECT net_proceeds FROM transactions WHERE transaction_type='SELL'"))
        self.assertEqual(proceeds,8850)
        self.sales.reverse(b['transaction_id'],confirmed=True)
        self.assertEqual(transaction_totals(self.db)['lifetime_realized'],650)
        self.sales.reverse(a['transaction_id'],confirmed=True)
        self.assertEqual(transaction_totals(self.db)['lifetime_realized'],0)


    def test_empty_analysis_preserves_projection_renderer_contract(self):
        """An all-sold portfolio still supplies the renderer's projection note."""
        self.sell();self.sell(2)
        snapshot=build_analysis(self.metrics())['snapshot']
        self.assertEqual(snapshot['projected_10y_value'],0)
        self.assertEqual(snapshot['projected_20y_value'],0)
        self.assertIn('regular $280 biweekly contribution',snapshot['projection_contribution_note'])
