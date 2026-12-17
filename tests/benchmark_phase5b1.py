"""Isolated research pipeline benchmarks: fake public HTTP, no AI requests."""
import json
import tempfile
import time
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
from collections import Counter
from tests.phase5a_fixtures import NOW,source,row,FakeRetriever
from tests.reproduce_phase2a import synthetic_portfolio
from financial_research import ResearchCollector,compact_research
from research_store import ResearchStore


def run_case(name,count=11,bonds=0,fail=False,conflict=False):
    refs=['HD','NVDA','JEPI','SCHD','SDIV','IEFA','O','GOOD','APLE','AGG','TFLO']
    tickers=[refs[i] if i<11 else 'SYN'+str(i) for i in range(count)]
    snapshot,_=synthetic_portfolio([dict(ticker=t,shares=1,current_price=100,amount_invested=100,annual_div_per_share=1,asset_type='ETF',sector='') for t in tickers],hd_historical_context={})
    specs=[];records={}
    for index,t in enumerate(tickers):
        holding=index%2==0 or bonds
        metric='holding_weight' if holding else 'distribution_per_share'
        s=source('bench'+str(index),'bench'+str(index)+'.example',metrics=(metric,),tickers=(t,));specs.append(s)
        if holding:
            size=bonds or 2
            fs=[row(ticker=t,metric=metric,value=str(1/size),unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='ISIN:SYNTHETIC'+str(j),dataset_complete=False) for j in range(size)]
        else:
            fs=[row(ticker=t,metric=metric,value=str((m%3+1)/10),measurement='historical',payment_date=f'2026-{m:02}-15',subject_id='payment:'+str(m),period_start=f'2026-{m:02}-15',period_end=f'2026-{m:02}-15',effective_date=f'2026-{m:02}-15',publication_date=f'2026-{m:02}-15',distribution_kind='variable_distribution') for m in range(1,12)]
        records['https://bench'+str(index)+'.example/'+t+'.json']={'records':fs}
    if conflict:
        t=tickers[1];s=source('conflict','conflict.example',metrics=('distribution_per_share',),tickers=(t,));specs.append(s)
        fs=json.loads(json.dumps(records['https://bench1.example/'+t+'.json']['records']))
        for f in fs:f['value']='9'
        records['https://conflict.example/'+t+'.json']={'records':fs}
    class Transport(FakeRetriever):
        def fetch(self,spec,url):
            if fail:self.requests+=1;raise TimeoutError('synthetic timeout')
            return super().fetch(spec,url)
    measurements=[]
    with tempfile.TemporaryDirectory(prefix='pt-5b1-bench-') as tmp:
        retriever=Transport(records);collector=ResearchCollector(ResearchStore(Path(tmp)/'public.sqlite'),specs,retriever=retriever,enabled=True,now_factory=lambda:NOW)
        for stage in ('initial','fully_cached','partially_expired'):
            if stage=='partially_expired':collector.now_factory=lambda:NOW+timedelta(days=2)
            timings=Counter()
            import financial_research as module
            parse=module.parse_rows;verify=module.verify_row
            def measured_parse(*args,**kwargs):
                start=time.perf_counter()
                try:return parse(*args,**kwargs)
                finally:timings['parsing_seconds']+=time.perf_counter()-start
            def measured_verify(*args,**kwargs):
                start=time.perf_counter()
                try:return verify(*args,**kwargs)
                finally:timings['ingestion_validation_seconds']+=time.perf_counter()-start
            start=time.perf_counter()
            with patch.object(module,'parse_rows',measured_parse),patch.object(module,'verify_row',measured_verify):bundle=collector.collect(snapshot)
            total=time.perf_counter()-start
            start=time.perf_counter();compact=compact_research(bundle,collector.now_factory());validation=time.perf_counter()-start
            chars=len(json.dumps(compact));hits=bundle['cache_hits'];requests=bundle['external_requests']
            try:
                import psutil
                rss=psutil.Process().memory_info().peak_wset
            except (ImportError,AttributeError):rss=None
            measurements.append(dict(stage=stage,total_execution_seconds=round(total,6),**{k:round(v,6) for k,v in timings.items()},
                current_validation_and_compaction_seconds=round(validation,6),retrieval_seconds=None,
                retrieval_timing_note='In-memory simulated HTTP; see live diagnostic for measured public retrieval timings',
                peak_process_working_set_bytes=rss,evidence_record_count=len(bundle['facts']),public_http_requests=0,
                simulated_public_requests=requests,cache_hits=hits,cache_hit_rate=hits/(hits+requests) if hits+requests else None,
                compact_ai_input_characters=chars,estimated_compact_input_tokens=(chars+3)//4,estimated_output_tokens=None,
                paid_ai_request_count=0,conflict_count=bundle['conflict_count'],outcome=bundle['outcome']))
    return dict(scenario=name,reference_securities=count,synthetic=True,measurements=measurements)


def benchmark():
    return dict(policy='5B.1',limitations='Synthetic public HTTP is unbilled and unthrottled. Compact evidence size is not the full assessment prompt. No model response generated, so output-token estimate is unknown.',
        scenarios=[run_case('eleven_security_reference'),run_case('larger_portfolio',110),run_case('large_bond_dataset',1,bonds=13458),run_case('failure_heavy',fail=True),run_case('incomplete_fund_coverage'),run_case('conflicting_distributions',conflict=True)])


if __name__=='__main__':
    Path('docs/AI_PHASE5B1_BENCHMARK.json').write_text(json.dumps(benchmark(),indent=2)+'\n',encoding='utf-8')
