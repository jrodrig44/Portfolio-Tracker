"""Offline Phase 4 versus Phase 5A complete-request benchmark; no live credits."""
import json
import math
import subprocess
import sys
import tempfile
import time
import types
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from tests.reproduce_phase2a import synthetic_portfolio
from tests.phase5a_fixtures import NOW,source,profile_rows,FakeRetriever
from financial_research import ResearchCollector,plan_requests
from research_store import ResearchStore
from research_policy import PROFILES

BASELINE='2b59b99'


def baseline(path,name):
    """Load the actual reviewed Git baseline without changing the checkout."""
    body=subprocess.run(['git','show',BASELINE+':'+path],capture_output=True,check=True).stdout.decode('utf-8')
    module=types.ModuleType(name);sys.modules[name]=module
    exec(compile(body,'<Phase 4 '+path+'>','exec'),module.__dict__)
    return module


def sample_response(response,snapshot,prompt):
    """Select the same supported Phase 1–4 response choices for both versions."""
    from portfolio_insights_interpretations import CATALOG
    from portfolio_health_evidence import CATALOG as HEALTH
    result=response.response_template(snapshot.snapshot_id)
    manifest=json.JSONDecoder().raw_decode(prompt.split('Captured evidence manifest: ')[1])[0]
    for section in ('allocation_diversification','yield_income','fund_lookthrough'):
        choices=manifest['verified:insights:'+section]['data'].get('supported',{})
        for kind,subjects in list(choices.items())[:1]:
            rule=CATALOG[kind]
            result['insights_findings'].append(dict(finding_id=kind,section=section,interpretation_type=kind,
                evidence_ids=['verified:insights:'+section],metrics=list(rule.metrics),subject=next(iter(subjects)),severity=rule.severity,limitations=[]))
    for kind,subjects in manifest['verified:health']['data']['supported'].items():
        rule=HEALTH[kind]
        for subject in subjects:
            result['health_findings'].append(dict(finding_id=kind+subject,section=rule.section,interpretation_type=kind,
                evidence_ids=['verified:health'],metrics=list(rule.metrics),subject=subject,severity=rule.severity,limitations=list(rule.limitations)))
    return json.dumps(result)


def measure(ai,response,snapshot,payload,validation,research=None):
    """Capture exact provider prompt/output bytes with one in-memory provider."""
    prompts=[];outputs=[]
    def factory(**kwargs):
        def chat_with_ai(model,prompt):
            prompts.append(prompt);content=sample_response(response,snapshot,prompt);outputs.append(content)
            return SimpleNamespace(content=content,model=model)
        return SimpleNamespace(chat_with_ai=chat_with_ai)
    options={'research':research} if research is not None else {}
    state=ai.run_ai_analysis(payload,'Comprehensive Portfolio Review','mock','Synthetic offline comparison',
        snapshot=snapshot,validation=validation,client_factory=factory,**options)
    if state.error_message: raise AssertionError((state.error_message,state.error_detail,state.context_diagnostics.get('request_chars'),len(prompts)))
    from portfolio_validation import compact_validation_report
    compact=compact_validation_report(validation)
    failures=sum(f['status']=='FAIL' for f in validation['findings'])
    assert len(compact['critical_discrepancies'])==failures
    return dict(input_chars=len(prompts[0]),estimated_input_tokens=math.ceil(len(prompts[0])/4),
        estimated_response_tokens=math.ceil(len(outputs[0])/4),simulated_paid_assessment_requests=len(prompts),
        paid_research_requests=0,live_paid_requests=0,financial_failures=failures,retained_failures=len(compact['critical_discrepancies']))


def benchmark():
    """Measure initial, complete cache and partially expired evidence per size.

    Initial public retrieval respects the production 24-request ceiling. Cache
    warming uses only unbilled fixture processing to represent a mature cache;
    those warmup requests are reported separately from the measured execution.
    """
    import portfolio_ai as ai
    import portfolio_ai_response as response
    from portfolio_validation import validate_financials
    old_ai=baseline('portfolio_ai.py','phase5a_old_ai')
    old_response=baseline('portfolio_ai_response.py','phase5a_old_response')
    results=[]
    for name,count,corrupt in [('normal',11,False),('larger',110,False),('failure_heavy',110,True)]:
        tickers=['HD','JEPI','SCHD','O','SDIV','GOOD','IEFA','AGG','APLE','TFLO','NVDA']
        rows=[dict(ticker=tickers[i] if i<11 else 'SYN'+str(i),shares=20,current_price=100,amount_invested=1800,
            annual_div_per_share=4,dividend_yield_pct=4,asset_type='ETF' if i%2 else 'Stock',sector='') for i in range(count)]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=20,equate_shares=5,combined_beneficial_shares=25)))
        snapshot,_=synthetic_portfolio(rows,hd_historical_context=hd);payload=snapshot.payload
        if corrupt:
            payload['totals']['portfolio_value']+=2000
            for record in payload['holdings']: record['annual_income']+=10
            payload['health_score']['overall_score']+=10
            payload['insights_validation']['totals']['annual_income']+=100
        validation=validate_financials(snapshot.inputs,payload)
        sys.modules['portfolio_ai_response']=old_response
        try: before=measure(old_ai,old_response,snapshot,payload,validation)
        finally: sys.modules['portfolio_ai_response']=response
        requests=plan_requests(snapshot)
        spec=source('benchmark','benchmark.example',metrics=tuple(sorted(set().union(*map(set,PROFILES.values())))),tickers=tuple(r.ticker for r in requests))
        records={'https://benchmark.example/'+r.ticker+'.json':{'records':profile_rows(r.ticker,r.security_type)} for r in requests}
        with tempfile.TemporaryDirectory() as folder:
            class BudgetFake(FakeRetriever):
                """Simulate the real per-execution request ceiling without HTTP."""
                def fetch(self,spec,url):
                    if self.requests>=24: raise TimeoutError('Simulated production request cap')
                    return super().fetch(spec,url)
            collector=ResearchCollector(ResearchStore(Path(folder)/'evidence.sqlite'),[spec],enabled=True,
                retriever=BudgetFake(records),now_factory=lambda:NOW)
            measurements=[]
            bundle=collector.collect(snapshot)
            for stage in ('initial','cached','partially_expired'):
                warmup=0
                if stage=='cached':
                    warmer=ResearchCollector(collector.store,[spec],enabled=True,retriever=FakeRetriever(records),now_factory=lambda:NOW)
                    warmup=warmer.collect(snapshot)['external_requests']
                    bundle=collector.collect(snapshot)
                if stage=='partially_expired':
                    collector.now_factory=lambda:NOW+timedelta(days=2)
                    bundle=collector.collect(snapshot)
                # Keep downstream current-eligibility checks on the same
                # simulated clock as collection, including expired scenarios.
                from unittest.mock import patch
                with patch('research_evidence.utc_now',collector.now_factory), patch('financial_research.utc_now',collector.now_factory):
                    measured=measure(ai,response,snapshot,payload,validation,bundle)
                from financial_research import current_bundle
                revalidation_started=time.perf_counter();view=current_bundle(bundle,collector.now_factory())
                revalidation_seconds=time.perf_counter()-revalidation_started
                measurements.append(dict(stage=stage,**measured,
                    current_revalidation_seconds=round(revalidation_seconds,6),recomputed_comparison_count=view.get('recomputed_comparison_count',0),
                    valid_evidence_count=sum(f['status'] in ('Verified','Conflicting') for f in view['facts']),
                    rejected_evidence_count=sum(f['status'] not in ('Verified','Conflicting') for f in view['facts']),
                    cache_hit_rate=round(bundle['cache_hits']/max(1,bundle['cache_hits']+bundle['external_requests']),4),external_retrievals=bundle['external_requests'],
                    simulated_cache_warmup_retrievals=warmup,cache_hits=bundle['cache_hits'],outcome=bundle['outcome'],
                    public_processing_seconds=bundle['elapsed_seconds'],estimated_research_credit_cost=None,
                    input_change_pct=round((measured['input_chars']/before['input_chars']-1)*100,2)))
        results.append(dict(scenario=name,holdings=count,baseline_commit=BASELINE,phase4=before,phase5a=measurements))
    return results


if __name__=='__main__': print(json.dumps(benchmark(),indent=2))
