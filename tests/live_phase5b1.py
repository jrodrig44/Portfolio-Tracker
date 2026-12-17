"""Explicit public reference trial; temporary sidecar only, no private config/AI."""
import argparse
import json
import tempfile
import time
from types import SimpleNamespace
from pathlib import Path
from datetime import timedelta
from financial_research import ResearchCollector,compact_research,current_bundle
from research_sources import read_source_configuration
from research_store import ResearchStore
from research_retrieval import PublicRetriever
from research_evidence import utc_now


def run():
    specs,sec,_=read_source_configuration('docs/RESEARCH_SOURCES_PHASE5B1.example.json')
    if sec:raise ValueError('SEC is prohibited in this diagnostic')
    references={'HD':'Stock','NVDA':'Stock','JEPI':'ETF','SCHD':'ETF','SDIV':'ETF','IEFA':'ETF','O':'REIT','GOOD':'REIT','APLE':'REIT','AGG':'Bond Fund','TFLO':'Bond Fund'}
    # Synthetic ownership merely admits public symbols into the existing dynamic
    # planner. It is never transmitted or represented as the user's portfolio.
    snapshot=SimpleNamespace(inputs=[dict(ticker=t,asset_type=k,shares=1) for t,k in references.items()],payload={},snapshot_id='public-reference-only')
    now=utc_now();stages=[]
    with tempfile.TemporaryDirectory(prefix='pt-5b1-live-') as tmp:
        path=Path(tmp)/'research.sqlite';retriever=PublicRetriever('Portfolio Tracker public research/2.3.0',timeout=15,deadline_seconds=120)
        collector=ResearchCollector(ResearchStore(path),specs,retriever=retriever,enabled=True,now_factory=lambda:now)
        initial=collector.collect(snapshot,stages.append)
        # A new collector/store instance simulates a separate process session's
        # persisted reads. Browser tests separately exercise a real UI restart.
        collector=ResearchCollector(ResearchStore(path),specs,retriever=retriever,enabled=True,now_factory=lambda:now)
        cached=collector.collect(snapshot);restored=ResearchStore(path).load_run(initial['run_id'])
        compact=compact_research(cached,now);expired=current_bundle(restored,now+timedelta(days=8))
        facts=initial['facts'];tickers=sorted({f['ticker'] for f in facts if f['status']=='Verified'})
        histories=initial['distribution_history']['summaries']
        return dict(evaluated_at=now.isoformat(),synthetic_ownership=True,production_database_access=False,
            reference_symbols=list(references),verified_live_symbols=tickers,verified_live_security_count=len(tickers),
            evidence_records=len(facts),verified_records=sum(f['status']=='Verified' for f in facts),
            initial_http_requests=initial['external_requests'],initial_seconds=initial['elapsed_seconds'],
            cached_http_requests=cached['external_requests'],cache_hits=cached['cache_hits'],cached_seconds=cached['elapsed_seconds'],
            failures=initial['failures'],coverage=initial['coverage'],overlap=initial['overlap'],
            distribution_summaries=[{k:r[k] for k in ('ticker','evidence_count','observed_frequency','trailing_twelve_month','growth_percent','forward_annualized_estimate')} for r in histories],
            restored_same_fact_ids=[f['evidence_id'] for f in restored['facts']]==[f['evidence_id'] for f in facts],
            expired_verified_records=expired['verified_evidence_count'],compact_ai_input_characters=len(json.dumps(compact)),
            estimated_compact_input_tokens=(len(json.dumps(compact))+3)//4,paid_ai_requests=0,sec_edgar_requests=0,
            limitation='Actual source evidence; ownership/value denominators are synthetic and omitted. No calculated portfolio values changed. Incomplete datasets do not establish absence of overlap.')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true',required=True);args=parser.parse_args()
    Path('docs/AI_PHASE5B1_REFERENCE_RUN.json').write_text(json.dumps(run(),indent=2)+'\n',encoding='utf-8')
