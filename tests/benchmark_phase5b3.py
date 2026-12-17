"""Local synthetic event benchmark; no live retrieval, credentials or paid AI."""
import json,time
from pathlib import Path
from dataclasses import replace
from datetime import timedelta
from tests import test_phase5b3_events as fixtures
from tests.phase5a_fixtures import NOW
from tests.benchmark_phase5b2 import request_measure
from dividend_event_resolution import resolve_dividend_events
from financial_source_resolution import source_bindings
from nicegui_app.services.calculations import metrics_frame
from research_calculations import build_adjusted
from research_calculation_validation import validate_resolution


def scenario(name,count=11,history_size=0):
    """Record overlapping validation timings explicitly; no network latency claim."""
    fixture=fixtures.EventTests('test_A_newer_suspension_blocks_older_declaration');fixture.setUp()
    try:
        refs={'HD':'Stock','NVDA':'Stock','JEPI':'ETF','SCHD':'ETF','SDIV':'ETF','IEFA':'ETF','O':'REIT','GOOD':'REIT','APLE':'REIT','AGG':'Bond Fund','TFLO':'Bond Fund'}
        tickers=list(refs)+['SYN'+str(i) for i in range(max(0,count-11))]
        rows=[dict(ticker=t,shares=100 if t=='HD' else 1,current_price=50 if t=='HD' else 100,amount_invested=4000 if t=='HD' else 90,annual_div_per_share=None,effective_annual_div_per_share=4 if t=='HD' else 1,asset_type=refs.get(t,'Stock'),sector='Technology') for t in tickers]
        old=fixture.spec;spec=replace(old,instruments={t:dict(instrument_id='ISIN:TEST-'+t,share_class='Common',currency='USD') for t in tickers})
        fs=fixture.facts+[fixture.status()]
        if name=='large_dividend_history':fs+= [fixture.fact('dividend_per_share','.001',measurement='paid',payment_date='2026-12-12',event_id='paid-'+str(i),subject_id='paid-'+str(i)) for i in range(history_size)]
        if name=='conflicting_events':fs.append(fixture.status('active'))
        if name=='multiple_suspensions_reinstatements':fs=fixture.declaration()+[fixture.status(day='2026-12-11'),fixture.status('reinstated','2026-12-13')]+fixture.declaration('.60','2026-12-14')
        fs=[replace(f,ticker='HD',instrument_id='ISIN:TEST-HD',verification_method=f.verification_method.replace(old.fingerprint(),spec.fingerprint())) for f in fs]
        if name=='multiple_suspensions_reinstatements':
            fs+=[replace(f,ticker='NVDA',instrument_id='ISIN:TEST-NVDA',evidence_id='nvda-'+f.evidence_id) for f in fs]
        now=NOW+timedelta(days=2) if name=='expired_evidence' else NOW
        yahoo=[replace(fixture.yahoo,ticker='HD',instrument_id='ISIN:TEST-HD')]
        research=dict(facts=[f.to_dict() for f in fs],coverage=[],comparisons=[],outcome='Research partially completed',application_managed_retrieval=True,simulated=True,external_requests=0,cache_hits=len(fs))
        start=time.perf_counter();resolve_dividend_events([f for f in fs if f.ticker=='HD'],now=now);event_time=time.perf_counter()-start
        start=time.perf_counter();view=build_adjusted(rows,metrics_frame(rows),research,source_bindings([spec]),now=now,yahoo_facts=yahoo,portfolio_db_path=fixture.path,hd_historical_context={},external_context={});total=time.perf_counter()-start
        start=time.perf_counter();report=validate_resolution(view.original,view.effective,view.state['audit'],research,yahoo,now,source_bindings([spec]),as_of=now.date());independent=time.perf_counter()-start
        original=request_measure(view.original,research,name=='financial_failures');effective=request_measure(view.effective,research,name=='financial_failures')
        return dict(scenario=name,holdings=len(rows),evidence_records=len(fs),financial_event_resolution_seconds=round(event_time,6),independent_event_validation_seconds=round(independent,6),overall_calculation_seconds=round(total,6),
            timing_note='Overall calculation includes source and financial validation; separately measured independent revalidation is not added again.',
            original=original,effective=effective,external_retrieval_count=0,paid_ai_request_count=0,
            event_conflicts_retained=sum(d.get('dividend_event',{}).get('status')=='Conflicting evidence' for d in view.state['audit']['decisions']),independent_validation=report['summary'],peak_memory_bytes=None)
    finally:fixture.doCleanups()


if __name__=='__main__':
    cases=[scenario('eleven_security_reference'),scenario('large_dividend_history',history_size=5000),scenario('conflicting_events'),scenario('multiple_suspensions_reinstatements'),scenario('fully_cached'),scenario('expired_evidence'),scenario('larger_reference_portfolio',110),scenario('financial_failures')]
    output=dict(policy_version='5B.3',baseline_commit='1538c9058ed43ddf83fc464350c1b681b297a7b7',phase5b2_benchmark='AI_PHASE5B2_BENCHMARK.json',comparison='Same current builder original/effective comparison; archived Phase 5B.2 timings are a reference, not an identical-run control.',scenarios=cases,paid_ai_requests=0,limitation='All evidence is simulated/preloaded; no live source or provider latency. Tokens are estimates. Peak memory unavailable.')
    Path('docs/AI_PHASE5B3_BENCHMARK.json').write_text(json.dumps(output,indent=2)+'\n',encoding='utf-8')
