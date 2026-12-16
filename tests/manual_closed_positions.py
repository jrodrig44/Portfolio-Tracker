"""Disposable Phase 1G NiceGUI smoke server; all writes stay under a temp root.

Run with project Python and dependencies. Fixed market data removes network and
price drift; application UI, transaction services and persistence remain real.
"""
import sys
import argparse
import tempfile
import sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stash_history import ensure_history_schema
from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
import nicegui_app.research_worker_lifecycle as research_worker
import nicegui_app.market_refresh_worker as market_worker
research_worker.start_research_worker=lambda:None
market_worker.start_market_refresh_worker=lambda:None
from tests.test_nicegui_phase2b_holdings import COLUMNS
import nicegui_app.main as main
from nicegui import ui
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root',type=Path,help='Reuse a previously printed synthetic root for restart testing')
args=parser.parse_args()
root=args.root if args.root else Path(tempfile.mkdtemp(prefix='pt-phase1g-smoke-'))
marker=root/'.phase1g-synthetic'
if args.root and not marker.is_file():
 raise SystemExit('Refusing to use a root without the synthetic smoke marker')
marker.write_text('Synthetic Phase 1G test data only')
portfolio=root/'portfolio.db'; history=root/'history.db'
with sqlite3.connect(portfolio) as c:
 if not portfolio.stat().st_size:
  c.execute(f'CREATE TABLE holdings ({COLUMNS}, current_price REAL)')
  c.executemany('INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,asset_type,sector) VALUES (?,?,?,?,?,?,?)',[('JEPI',100,5200,58.5,4,'ETF','Unclassified'),('SCHD',100,2500,30,1,'ETF','Unclassified')])
ensure_history_schema(history)
main.ReadOnlyRefreshCoordinator=lambda **kw:ReadOnlyRefreshCoordinator(portfolio,history,market_loader=lambda tickers:({'JEPI':58.5,'SCHD':30},{}))
main.load_hd_historical_integration_context=lambda *a,**kw:{'available':False}
main.yahoo_intelligence_package=lambda *a,**kw:{'fund_weights':{},'investment_intelligence':[],'historical_context':[],'seasonality':{},'dividend_metadata':[]}
print(f'ISOLATED DATABASE: {portfolio}',flush=True)
ui.run(host='127.0.0.1',port=8519,reload=False,show=False,storage_secret='isolated-phase1g',title='Phase 1G Synthetic Portfolio')
