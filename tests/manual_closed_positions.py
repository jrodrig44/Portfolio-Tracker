"""Run the real NiceGUI UI with disposable, credential-free synthetic data.

No production dependencies or startup paths are changed. A marked directory
under the OS temp root owns all SQLite files. --root resumes that session;
--reset replaces only that validated synthetic directory. Ctrl+C shuts down
normally. Market data is fixed, external AI/Yahoo calls and workers are blocked.
"""
from __future__ import annotations
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import sys
import tempfile
import webbrowser
import uuid

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
MARKER = '.phase1g-synthetic'
MARKER_VALUE = 'Synthetic Phase 1G test data only'
SCHEMA = '''ticker TEXT, shares REAL DEFAULT 0, amount_invested REAL DEFAULT 0,
annual_div_per_share REAL DEFAULT 0, regular_biweekly_contribution REAL DEFAULT 0,
espp_biweekly_contribution REAL DEFAULT 0, espp_contribution_biweekly REAL DEFAULT 0,
special_contribution REAL DEFAULT 0, employer_stock INTEGER DEFAULT 0,
espp_enabled INTEGER DEFAULT 0, is_espp INTEGER DEFAULT 0, espp_discount REAL DEFAULT 0,
espp_discount_pct REAL DEFAULT 0, espp_purchase_frequency_months REAL DEFAULT 6,
espp_purchase_frequency TEXT DEFAULT '', espp_acquired_shares REAL DEFAULT 0,
sector TEXT, asset_type TEXT, current_price REAL'''


def session_root(requested: Path | None, reset: bool = False) -> Path:
    """Validate ownership before reset/resume; never accept production folders."""
    temp_root=Path(tempfile.gettempdir()).resolve()
    if requested is None:
        root=Path(tempfile.mkdtemp(prefix='pt-phase1h-smoke-')).resolve()
        (root/MARKER).write_text(MARKER_VALUE,encoding='utf-8')
    else:
        root=requested.resolve()
        if temp_root not in root.parents or not root.name.startswith(('pt-phase1h-smoke-','pt-phase1g-smoke-')) or (root/MARKER).read_text(encoding='utf-8') != MARKER_VALUE:
            raise ValueError('Test root must be a marked synthetic session under the OS temporary directory')
    if reset:
        # The absolute path and marker were checked above. All contents are
        # synthetic; no user-selected arbitrary directory can be removed.
        shutil.rmtree(root)
        root.mkdir()
        (root/MARKER).write_text(MARKER_VALUE,encoding='utf-8')
    return root


def available_port(requested: int = 0) -> int:
    """Select a loopback-only nonproduction port without displacing a server."""
    if requested == 8501:
        raise ValueError('Production port 8501 is not allowed in test mode')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',requested))
        return probe.getsockname()[1]


def seed(portfolio: Path, history: Path) -> None:
    """Create JEPI/SCHD once; deliberate restarts retain transactions/history."""
    from stash_history import ensure_history_schema
    with closing(sqlite3.connect(portfolio)) as connection:
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='holdings'").fetchone():
            connection.execute(f'CREATE TABLE holdings ({SCHEMA})')
            connection.executemany('INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,asset_type,sector) VALUES (?,?,?,?,?,?,?)',
                                   [('JEPI',100,5200,58.5,4,'ETF','Unclassified'),('SCHD',100,2500,30,1,'ETF','Unclassified')])
            connection.commit()
    ensure_history_schema(history)


def install_isolation(root: Path) -> None:
    """Fail closed on any accidental production SQLite or external provider use."""
    import dotenv
    dotenv.load_dotenv=lambda *args,**kwargs: False
    import project_environment
    project_environment.initialize_project_environment=lambda *args,**kwargs: project_environment.EnvironmentInitialization(False,False)
    os.environ.pop('ONEMIN_AI_API_KEY',None)
    os.environ['PORTFOLIO_PUBLIC_RESEARCH_ENABLED']='false'
    os.environ['NICEGUI_STORAGE_PATH']=str(root/'ui-storage')
    os.environ['NICEGUI_SHUTDOWN_REQUEST_FILE']=str(root/'stop.request')
    os.environ['NICEGUI_SHUTDOWN_WAIT_FILE']=str(root/'stop.waiting')
    os.environ['NICEGUI_SHUTDOWN_STATUS_FILE']=str(root/'stop.status.json')
    connect=sqlite3.connect
    def isolated_connect(database, *args, **kwargs):
        value=str(database)
        if value != ':memory:':
            path=Path(value.removeprefix('file:').split('?',1)[0]).resolve()
            if root not in path.parents:
                raise RuntimeError(f'TEST MODE blocked SQLite outside synthetic root: {path}')
        return connect(database,*args,**kwargs)
    sqlite3.connect=isolated_connect
    import yfinance
    def blocked(*args,**kwargs):
        raise RuntimeError('External provider requests are disabled in TEST MODE')
    yfinance.Ticker=blocked
    yfinance.download=blocked
    import nicegui_app.research_worker_lifecycle as research_worker
    import nicegui_app.market_refresh_worker as market_worker
    research_worker.start_research_worker=lambda:None
    market_worker.start_market_refresh_worker=lambda:None


def main() -> None:
    """Run credential-free fixtures with consistent simulated research time."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,help='Resume the printed synthetic root')
    parser.add_argument('--reset',action='store_true',help='Reset only the marked synthetic session')
    parser.add_argument('--mock-integrated-ai',action='store_true',help='Use a deterministic fake provider for integrated AI browser tests')
    parser.add_argument('--sector-validation',action='store_true',help='Use isolated AA/BB/FUND sector validation fixtures and output fault controls')
    parser.add_argument('--insights-corrections',action='store_true',help='Use structured Phase 3A interpretations and fabricated rejection fixtures')
    parser.add_argument('--health-integration',action='store_true',help='Use controlled Phase 4 Health interpretations and isolated calculation faults')
    parser.add_argument('--research-foundation',action='store_true',help='Use isolated Phase 5A simulated public-source collection')
    parser.add_argument('--research-adjustments',action='store_true',help='Use isolated Phase 5B.2 financial source/AI fixtures')
    parser.add_argument('--dividend-events',action='store_true',help='Use isolated Phase 5B.3 dividend-event scenarios')
    parser.add_argument('--stop',action='store_true',help='Request graceful shutdown of the marked --root session')
    parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--open-browser',action='store_true')
    parser.add_argument('--state-file',type=Path,help='Write URL/root for the Windows test launcher')
    args=parser.parse_args()
    if args.dividend_events:args.research_adjustments=True
    if args.research_adjustments:args.mock_integrated_ai=True
    if args.stop:
        if args.root is None or args.reset:
            parser.error('--stop requires --root and cannot be combined with --reset')
        root=session_root(args.root)
        (root/'stop.request').touch()
        print('Requested graceful shutdown of synthetic TEST MODE session only',flush=True)
        return
    root=session_root(args.root,args.reset)
    port=available_port(args.port)
    install_isolation(root)
    portfolio=root/'portfolio.db'; history=root/'history.db'
    seed(portfolio,history)
    if args.research_adjustments:
        os.environ['PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED']='true'
        if not (root/'calculation-fixture.json').exists():
            with closing(sqlite3.connect(portfolio)) as connection:
                connection.execute('ALTER TABLE holdings ADD COLUMN effective_annual_div_per_share REAL')
                connection.execute('DELETE FROM holdings')
                connection.execute("INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,effective_annual_div_per_share,asset_type,sector) VALUES ('AA',100,4000,50,NULL,4,'Stock','')")
                connection.commit()
            (root/'calculation-fixture.json').write_text('{}')
    if args.sector_validation and not (root/'sector-fixture.json').exists():
        # This root was marker/ownership-checked above. Replace only this
        # disposable fixture, never production holdings or brokerage records.
        with closing(sqlite3.connect(portfolio)) as connection:
            connection.execute('DELETE FROM holdings')
            connection.executemany('INSERT INTO holdings(ticker,shares,amount_invested,current_price,annual_div_per_share,asset_type,sector) VALUES (?,?,?,?,?,?,?)',
                [('AA',5,450,100,1,'Stock','Technology'),('BB',5,450,100,1,'Stock','Energy'),('FUND',10,900,100,4,'ETF','Unclassified')])
            connection.commit()
        (root/'sector-fixture.json').write_text('{}',encoding='utf-8')
    from nicegui_app.services.refresh import ReadOnlyRefreshCoordinator
    from nicegui_app.services.exports import export_package
    from portfolio_statement_history import StatementHistoryService
    from hd_espp_history import HDESPPHistoryService
    from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
    import nicegui_app.main as application
    from nicegui import ui,app
    from nicegui_app.process_lifecycle import start_shutdown_request_watcher
    (root/'stop.request').unlink(missing_ok=True)
    start_shutdown_request_watcher(app.shutdown)
    application.APPLICATION_NAME='Portfolio Tracker v2.3.0 - TEST MODE'
    application.PORT=port
    fixture_prices={'AA':50} if args.research_adjustments else {'AA':100,'BB':100,'FUND':100} if args.sector_validation else {'JEPI':58.5,'SCHD':30}
    application.ReadOnlyRefreshCoordinator=lambda **kw:ReadOnlyRefreshCoordinator(portfolio,history,market_loader=lambda tickers:(fixture_prices,{}))
    application.StatementHistoryService=lambda **kw:StatementHistoryService(source_dir=root/'statements',db_path=history)
    application.HDESPPHistoryService=lambda **kw:HDESPPHistoryService(source_dir=root/'hd-statements',db_path=history)
    application.load_hd_historical_integration_context=lambda *a,**kw:{'available':False}
    application.yahoo_intelligence_package=lambda *a,**kw:{'fund_weights':{},'investment_intelligence':[],'historical_context':[],'seasonality':{},'dividend_metadata':[]}
    def local_export(holdings,metrics,**kwargs):
        kwargs.update(portfolio_db_path=portfolio,hd_historical_context={})
        return export_package(holdings,metrics,**kwargs)
    application.export_package=local_export
    def no_ai(*args,**kwargs):
        raise RuntimeError('AI generation is disabled in TEST MODE; no credits can be consumed')
    application.run_ai_analysis=no_ai
    application.execute_manual_analysis=no_ai
    sector_scenario={'case':'correct'}
    if args.sector_validation:
        from datetime import datetime,timezone
        from portfolio_snapshot import capture_snapshot
        from nicegui_app.services import integrated_ai
        import copy
        receipt=datetime.now(timezone.utc).isoformat()
        class SyntheticSectorEnrichment(application.YahooExportEnrichmentState):
            """Supply synthetic cached fund evidence, with no Yahoo transport."""
            def export_inputs(self,metrics,supplemental_research=None):
                return {'FUND':{'Technology':.6,'Energy':.2}},dict(fund_weight_metadata={'FUND':dict(source='Yahoo Finance',weight_unit='fraction',retrieved_at=receipt)})
        application.YahooExportEnrichmentState=SyntheticSectorEnrichment
        def corrupt_direct(records,total):
            """Inject faults into calculated outputs, leaving source holdings intact."""
            records=copy.deepcopy(records)
            if sector_scenario['case']=='missing':return [r for r in records if r['sector']!='Energy']
            if sector_scenario['case']=='wrong':
                for row in records:
                    row['market_value']+=50 if row['sector']=='Technology' else -50
                    row['portfolio_weight_pct']=row['market_value']/total*100
            return records
        original_prepare=integrated_ai.prepare_snapshot
        def sector_prepare(*args,**kwargs):
            """Use the real immutable snapshot with deliberately corrupted output."""
            snapshot=original_prepare(*args,**kwargs);payload=snapshot.payload
            payload['exposure']['direct_sector_exposure']=corrupt_direct(payload['exposure']['direct_sector_exposure'],payload['totals']['portfolio_value'])
            return capture_snapshot(snapshot.inputs,payload,json.loads(snapshot.configuration_json))
        integrated_ai.prepare_snapshot=sector_prepare
        application.prepare_snapshot=sector_prepare
        original_analysis=application.analysis_package
        def sector_analysis(*args,**kwargs):
            """Mirror the same output fault in the actual existing sector table."""
            package=original_analysis(*args,**kwargs)
            package['direct_sector']=corrupt_direct(package['direct_sector'],package['totals']['total_portfolio_value'])
            return package
        application.analysis_package=sector_analysis
        @app.post('/test-mode/sector-scenario/{scenario}')
        def set_sector_scenario(scenario:str):
            """Test-only bounded output faults; no financial record is modified."""
            if scenario not in ('correct','wrong','missing'):raise ValueError('Unknown synthetic sector case')
            sector_scenario['case']=scenario
            return sector_scenario
    ai_requests={'count':0,'fail_next':False,'invalid_next':False}
    research_collector=None
    calculation_yahoo=[]
    if args.research_adjustments:
        from dataclasses import replace
        from datetime import timedelta
        from tests.phase5a_fixtures import source,row,FakeRetriever
        from research_evidence import ResearchRequest,verify_row,utc_now
        from research_store import ResearchStore
        from financial_research import ResearchCollector
        real_now=utc_now
        clock_file=root/'calculation-clock.json';clock=json.loads(clock_file.read_text()) if clock_file.exists() else {'days':0}
        def calculation_now():return real_now()+timedelta(days=clock['days'])
        import research_evidence,financial_research,research_temporal,financial_source_resolution,research_calculations
        for module in (research_evidence,financial_research,research_temporal,financial_source_resolution,research_calculations):module.utc_now=calculation_now
        today=real_now().date();declared=(today-timedelta(days=1)).isoformat();prior=(today-timedelta(days=2)).isoformat()
        spec=source('browser-calculations','issuer.example',metrics=('dividend_per_share','dividend_frequency','sector','distribution_status'),tickers=('AA',))
        common=dict(period_start=declared,period_end=declared,effective_date=declared,publication_date=declared,declaration_date=declared,payment_date=(today+timedelta(days=30)).isoformat())
        records=[row('AA','dividend_per_share','1.10',measurement='declared',**common),row('AA','dividend_frequency','quarterly',unit='category',measurement='point_in_time',**common),row('AA','sector','Technology',unit='category',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',**common)]
        transport=FakeRetriever({'https://issuer.example/AA.json':{'records':records}})
        research_collector=ResearchCollector(ResearchStore(root/'financial_research.sqlite'),[spec],retriever=transport,enabled=True,now_factory=calculation_now)
        event_file=root/'dividend-event-scenario.json'
        def install_event_scenario(scenario):
            """Reviewed synthetic records only; replace the fixture evidence store,
            never accounting records or real runtime research configuration."""
            nonlocal research_collector
            old=(today-timedelta(days=6)).isoformat();new=(today-timedelta(days=1)).isoformat()
            base=dict(period_start=old,period_end=old,effective_date=old,publication_date=old,declaration_date=old,payment_date=(today+timedelta(days=10)).isoformat(),event_id='old-payment',subject_id='old-payment')
            def amount(value,day,**extra):
                fields={**base,'period_start':day,'period_end':day,'effective_date':day,'publication_date':day,'declaration_date':day,**extra}
                return [row('AA','dividend_per_share',value,measurement='declared',**fields),row('AA','dividend_frequency','quarterly',unit='category',measurement='point_in_time',**{k:v for k,v in fields.items() if k not in ('event_type','supersedes_event_id','event_scope')})]
            def state(value,day):
                return row('AA','distribution_status',value,unit='category',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',period_start=day,period_end=day,effective_date=day,publication_date=day,declaration_date=day,event_scope='recurring_program')
            chosen=amount('1.10',old)
            if scenario in ('suspension','pending','paid'):chosen.append(state('suspended',(today-timedelta(days=3)).isoformat()))
            if scenario=='paid':
                receipt=(today-timedelta(days=2)).isoformat()
                chosen.append(row('AA','dividend_per_share','1.10',measurement='paid',**{**base,'payment_date':receipt,'event_id':'received','subject_id':'received'}))
            elif scenario=='reduction':chosen=amount('.75',new,event_type='reduction',event_id='new')
            elif scenario=='increase':chosen=amount('1.10',new,event_type='increase',event_id='new')
            elif scenario=='reinstatement':chosen=[state('suspended',old),state('reinstated',(today-timedelta(days=2)).isoformat())]+amount('.60',new,event_id='resumed')
            elif scenario=='special':chosen=amount('1',new)+[row('AA','dividend_per_share','5',measurement='declared',distribution_kind='special',**{**base,'event_id':'special','subject_id':'special'})]
            elif scenario not in ('suspension','pending','paid'):raise ValueError('Unknown dividend event fixture')
            transport.records['https://issuer.example/AA.json']={'records':chosen}
            # A new reviewed synthetic policy forces revalidation of changed
            # fixtures while retaining the standard sidecar path used by saved
            # report eligibility. No extra ledger/schema is introduced.
            scoped=replace(spec,source_id='browser-events-'+uuid.uuid4().hex)
            research_collector=ResearchCollector(ResearchStore(root/'financial_research.sqlite'),[scoped],retriever=transport,enabled=True,now_factory=calculation_now)
            event_file.write_text(json.dumps({'scenario':scenario}))
        if args.dividend_events:install_event_scenario(json.loads(event_file.read_text())['scenario'] if event_file.exists() else 'suspension')
        yahoo_spec=replace(spec,organization='Yahoo Finance',tier=2,source_type='financial_data',metrics=('annual_dividend_per_share',))
        q=ResearchRequest('AA','stock','ISIN:TEST-AA','Common')
        calculation_yahoo=[verify_row(row('AA','annual_dividend_per_share','4',period_start=prior,period_end=prior,effective_date=prior,publication_date=prior),q,yahoo_spec,yahoo_spec.url_for(q),'synthetic-yahoo',real_now())]
        @app.get('/test-mode/calculation-status.json')
        def calculation_status():
            from nicegui_app.services.portfolio_data import load_holdings
            from nicegui_app.services.calculations import metrics_frame
            from research_calculations import current_adjusted
            rows=load_holdings(portfolio);frame=metrics_frame(rows)
            view=current_adjusted(rows,frame,portfolio,hd_historical_context={},external_context={})
            saved=AIAnalysisSnapshotService(portfolio).load_financial()
            return dict(financial=saved['audit'] if saved else None,current=view.effective.payload if view else None,public_requests=transport.requests,ai_requests=ai_requests['count'])
        @app.post('/test-mode/calculation-scenario/{scenario}')
        def calculation_scenario(scenario:str):
            if scenario=='expire':clock['days']+=2;clock_file.write_text(json.dumps(clock))
            elif scenario=='disable':os.environ['PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED']='false'
            elif scenario=='enable':os.environ['PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED']='true'
            elif scenario=='override':
                with closing(sqlite3.connect(portfolio)) as connection:
                    connection.execute("UPDATE holdings SET annual_div_per_share=5 WHERE ticker='AA'");connection.commit()
            elif scenario=='clear-override':
                with closing(sqlite3.connect(portfolio)) as connection:
                    connection.execute("UPDATE holdings SET annual_div_per_share=NULL WHERE ticker='AA'");connection.commit()
            elif scenario.startswith('event-') and args.dividend_events:install_event_scenario(scenario.removeprefix('event-'))
            else:raise ValueError('Unknown calculation scenario')
            return dict(scenario=scenario)
    if args.research_foundation:
        # Explicit fixture injection only: no real public network/provider is
        # enabled and source/portfolio databases remain inside the marked root.
        from dataclasses import replace
        from datetime import timedelta
        from tests.phase5a_fixtures import source,profile_rows,FakeRetriever
        from research_policy import PROFILES
        from research_evidence import utc_now
        from research_store import ResearchStore
        from financial_research import ResearchCollector
        clock_file=root/'research-fixture-clock.json'
        clock=json.loads(clock_file.read_text()) if clock_file.exists() else {'days':0}
        # All financial consumers must observe the same simulated clock;
        # advancing only retrieval would create impossible future timestamps.
        import financial_research, research_evidence
        financial_research.utc_now=lambda:utc_now()+timedelta(days=clock['days'])
        research_evidence.utc_now=financial_research.utc_now
        source_case={'case':'success'}
        spec=source('browser-research','issuer.example',metrics=tuple(sorted(set().union(*map(set,PROFILES.values())))),tickers=('JEPI','SCHD'))
        documents={'https://issuer.example/'+t+'.json':{'records':profile_rows(t,k)} for t,k in [('JEPI','option_income_etf'),('SCHD','equity_etf')]}
        transport=FakeRetriever(documents)
        research_collector=ResearchCollector(ResearchStore(root/'financial_research.sqlite'),[spec],retriever=transport,enabled=True,
            now_factory=lambda:utc_now()+timedelta(days=clock['days']))
        original_fetch=transport.fetch
        def fixture_fetch(spec,url):
            """Delay mocked public work enough to observe existing progress UI."""
            import time
            time.sleep(.2)
            if source_case['case']=='failed' or (source_case['case']=='partial' and 'SCHD' in url):
                transport.requests+=1
                raise TimeoutError('Simulated public-source failure')
            return original_fetch(spec,url)
        transport.fetch=fixture_fetch
        @app.post('/test-mode/research-scenario/{scenario}')
        def research_scenario(scenario:str):
            """Bounded public fixture changes cannot edit financial records."""
            if scenario not in ('success','partial','failed','conflict','disabled','missing'): raise ValueError('Unknown simulated research case')
            source_case['case']=scenario
            # Isolated UI diagnostics exercise disabled/missing setup without
            # changing .env or introducing another production action.
            research_collector.enabled=scenario!='disabled'
            if scenario=='missing': research_collector.sources=()
            elif scenario!='conflict': research_collector.sources=(spec,)
            if scenario in ('partial','failed'):
                clock['days']+=2;clock_file.write_text(json.dumps(clock))
            if scenario=='conflict':
                other=replace(spec,source_id='other-issuer',organization='Synthetic second source',url_template='https://other.example/{ticker}.json')
                research_collector.sources=(spec,other)
                import copy
                for ticker in ('JEPI','SCHD'):
                    records=copy.deepcopy(documents['https://issuer.example/'+ticker+'.json'])
                    for row in records['records']:
                        if row['metric']=='expense_ratio': row['value']='.25'
                    transport.records['https://other.example/'+ticker+'.json']=records
            return {'case':scenario}
        @app.get('/test-mode/research-status.json')
        def research_status():
            """Expose synthetic counters and safe saved evidence summary only."""
            saved=AIAnalysisSnapshotService(portfolio).load()
            return {'public_requests':transport.requests,'research':(saved.metadata or {}).get('research') if saved else None,'current_research':(saved.metadata or {}).get('current_research') if saved else None}
    if args.health_integration:
        # Test-only output fault injection: source records and financial DBs are
        # never changed by this switch. Both UI and AI capture use this boundary.
        import nicegui_app.services.integrated_ai as integrated
        original_export=integrated.build_export_payload
        health_scenario={'case':'correct'}
        def health_export(*a,**kw):
            """Corrupt one calculated output on explicitly marked fixtures only."""
            result=original_export(*a,**kw)
            if health_scenario['case']=='wrong': result['health_score']['overall_score']+=5
            return result
        integrated.build_export_payload=health_export
        @app.post('/test-mode/health-scenario/{scenario}')
        def set_health_scenario(scenario:str):
            """Bounded output faults for actual-browser discrepancy assertions."""
            if scenario not in ('correct','wrong'): raise ValueError('Unknown Health test case')
            health_scenario['case']=scenario
            return health_scenario
    if args.mock_integrated_ai:
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        from portfolio_ai_response import response_template
        from types import SimpleNamespace
        import time
        def fake_factory(**kwargs):
            """Return deterministic JSON without HTTP, credentials or billable calls."""
            def chat_with_ai(model,prompt):
                ai_requests['count']+=1
                time.sleep(.75)
                if ai_requests['fail_next']:
                    ai_requests['fail_next']=False
                    raise RuntimeError('Synthetic failed provider response; no live request')
                if ai_requests['invalid_next']:
                    ai_requests['invalid_next']=False
                    return SimpleNamespace(content='{}',model=model,response_diagnostic={})
                suffix=prompt.split('Return ONLY JSON matching this template.')[1]
                response=json.JSONDecoder().raw_decode(suffix[suffix.index('{'):])[0]
                response['comprehensive_assessment']='Synthetic integrated assessment; no live provider request.'
                # Populate each approved section in the same consolidated mock
                # response. An unsupported dollar claim stays commentary only.
                for section,text in dict(summary='Synthetic summary review: current Python values remain authoritative.',
                    allocation_economic_exposure='Synthetic allocation review: fund overlap needs underlying evidence.',
                    direct_sector='Synthetic sector review: JEPI and SCHD underlying weights are unavailable.',
                    income_quality='Synthetic income review: option distributions vary; payout coverage is incomplete.',
                    projections_milestones='Synthetic projection review: baseline contributions and total return remain unchanged.').items():
                    response['portfolio_analysis'][section]=text
                response['portfolio_insights'].update(
                    allocation_diversification='Synthetic Insights allocation: classifications retain unresolved exposure.',
                    yield_income='Synthetic Insights income: missing distribution history limits interpretation.',
                    fund_lookthrough='Synthetic Insights fund coverage: security-level holdings evidence is unavailable.')
                if args.insights_corrections or args.health_integration:
                    # Read exactly the captured, compact evidence sent to the
                    # fake provider. No test-only financial facts are invented.
                    from portfolio_insights_interpretations import CATALOG
                    manifest=json.JSONDecoder().raw_decode(prompt.split('Captured evidence manifest: ')[1])[0]
                    response['portfolio_insights']={s:[] for s in response['portfolio_insights']}
                    response['insights_findings']=[]
                    for section,kinds in dict(allocation_diversification=['largest_holding_concentration'],
                                              yield_income=['income_vs_value','income_concentration'],
                                              fund_lookthrough=['fund_weight_coverage','fund_information']).items():
                        data=manifest['verified:insights:'+section]['data']
                        response['portfolio_insights'][section]=data['limitations']
                        for kind in kinds:
                            for subject in data['supported'].get(kind,{}):
                                rule=CATALOG[kind]
                                response['insights_findings'].append(dict(finding_id=kind+subject,section=section,
                                    interpretation_type=kind,evidence_ids=['verified:insights:'+section],metrics=list(rule.metrics),
                                    subject=subject,severity=rule.severity,limitations=[]))
                                break
                    # Deliberately mix an unsupported type and prose with valid
                    # findings. Both are fabricated regression fixtures.
                    response['insights_findings'].append(dict(finding_id='fabricated-cut',section='yield_income',
                        interpretation_type='dividend_cut',evidence_ids=['verified:insights:yield_income'],
                        metrics=['annual_income'],severity='observation',limitations=[]))
                    response['portfolio_insights']['yield_income']='Data is incomplete. JEPI has cut its dividend.'
                if args.health_integration:
                    # The same one fake request selects source-backed choices
                    # for all three tabs. The empty Insights list deliberately
                    # reproduces the Phase 3A completeness correction.
                    response['portfolio_insights']={s:[] for s in response['portfolio_insights']}
                    response['insights_findings']=[r for r in response['insights_findings'] if r['finding_id']!='fabricated-cut']
                    from portfolio_health_evidence import CATALOG as HEALTH_CATALOG
                    data=manifest['verified:health']['data']
                    response['health_findings']=[]
                    for kind,subjects in data['supported'].items():
                        rule=HEALTH_CATALOG[kind]
                        for subject in subjects:
                            response['health_findings'].append(dict(finding_id=kind+subject,section=rule.section,
                                interpretation_type=kind,evidence_ids=['verified:health'],metrics=list(rule.metrics),
                                subject=subject,severity=rule.severity,limitations=list(rule.limitations)))
                    response['health_findings'].append(dict(finding_id='fabricated-health',section='alerts',
                        interpretation_type='dividend_cut_prediction',subject='JEPI',evidence_ids=['verified:health'],
                        metrics=['score'],severity='observation',limitations=[]))
                if 'analysis_findings' in response:
                    response['analysis_findings']=[dict(finding_id='synthetic-summary',section='summary',metric='portfolio_value',
                        observation='Unsupported AI estimate $99,999 is not an authoritative portfolio value.',severity='warning',
                        evidence_ids=['portfolio:inputs'],limitations='Synthetic unsupported dollar claim; do not use for calculation.')]
                if args.sector_validation:
                    suffix=prompt.split('Local validation findings:\n')[1]
                    validation=json.JSONDecoder().raw_decode(suffix)[0]
                    failures=[f for f in validation['critical_discrepancies'] if f.get('section')=='direct_sector']
                    response['portfolio_analysis']['direct_sector']=f'Synthetic sector validation: {len(failures)} confirmed sector discrepancies, independently reported under Direct Sector Exposure.'
                return SimpleNamespace(content=json.dumps(response),model=model,response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat_with_ai)
        args_namespace_research_adjustments=args.research_adjustments
        def fake_analysis(*args,**kwargs):
            kwargs['client_factory']=fake_factory
            kwargs['hd_historical_context']={}
            if research_collector is not None: kwargs['research_collector']=research_collector
            if args_namespace_research_adjustments:
                kwargs['adjustments']=True;kwargs['yahoo_facts']=calculation_yahoo
            return execute_manual_analysis(*args,**kwargs)
        application.execute_manual_analysis=fake_analysis

        @app.post('/test-mode/ai-fail-next')
        def fail_next_ai():
            """Arm one mock failure for browser report-preservation coverage."""
            ai_requests['fail_next']=True
            return {'armed':True}

        @app.post('/test-mode/ai-invalid-next')
        def invalid_next_ai():
            """Arm malformed structured JSON for Phase 2 recovery coverage."""
            ai_requests['invalid_next']=True
            return {'armed':True}

        if args.insights_corrections:
            @app.post('/test-mode/legacy-insights')
            def legacy_insights():
                """Store a marked synthetic legacy bypass; never touch real data."""
                import uuid
                service=AIAnalysisSnapshotService(portfolio)
                prior=service.load()
                metadata=prior.metadata
                metadata['snapshot_id']=uuid.uuid4().hex
                result=metadata['structured_result']
                result['snapshot_id']=metadata['snapshot_id'];result['schema_version']='1.2'
                result['insights_findings']=[]
                result['portfolio_insights']['yield_income']='Data is incomplete. JEPI has cut its dividend.'
                service.save('Review','mock-legacy',prior.result_markdown+'\n## Insights: Yield Income\n'+result['portfolio_insights']['yield_income'],metadata=metadata)
                return {'saved':True}

    @app.get('/test-mode/ai-status.json')
    def ai_status():
        """Expose only a synthetic request counter for manual-trigger assertions."""
        return ai_requests
    snapshots=AIAnalysisSnapshotService(portfolio)
    if snapshots.load() is None and not args.sector_validation:
        snapshots.save(analysis_type='Comprehensive Portfolio Review',model='synthetic-fixture',result_markdown='Synthetic saved analysis before the test sale. No provider request was made.')

    @app.get('/test-mode/context.json')
    def context():
        """Read-only inspection of the real AI context builder; never call AI."""
        from nicegui_app.services.ai_context import build_ai_context
        from nicegui_app.services.portfolio_data import load_holdings,load_history
        from nicegui_app.services.calculations import metrics_frame
        rows=load_holdings(portfolio)
        return build_ai_context(rows,metrics_frame(rows),'Comprehensive Portfolio Review','',history=load_history(history),external_context={},portfolio_db_path=portfolio,hd_historical_context={})

    url=f'http://127.0.0.1:{port}'
    state={'test_mode':True,'url':url,'root':str(root),'portfolio':str(portfolio),'history':str(history)}
    if args.state_file:
        state_file=args.state_file.resolve()
        if Path(tempfile.gettempdir()).resolve() not in state_file.parents:
            raise ValueError('Test launcher state must be under the OS temporary directory')
        state_file.write_text(json.dumps(state),encoding='utf-8')
    print(json.dumps(state),flush=True)
    print(f'TEST MODE: {url}\nSynthetic root: {root}\nRestart with --root "{root}"; reset with --root "{root}" --reset. Ctrl+C to stop.',flush=True)
    if args.open_browser:
        app.on_startup(lambda:webbrowser.open(url))
    ui.run(host='127.0.0.1',port=port,reload=False,show=False,storage_secret='isolated-phase1h',title='Portfolio Tracker - TEST MODE')


if __name__ in {'__main__','__mp_main__'}:
    main()
