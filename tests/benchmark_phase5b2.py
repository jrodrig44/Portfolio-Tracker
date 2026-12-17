"""Synthetic source/snapshot/preparation benchmarks with zero paid requests."""
import json,time,copy
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
from datetime import timedelta
from decimal import Decimal
import tests.test_phase5b2_calculations as fixtures
from tests.phase5a_fixtures import NOW,row
from research_evidence import ResearchRequest,verify_row
from financial_source_resolution import source_bindings
from nicegui_app.services.calculations import metrics_frame
from research_calculations import build_adjusted
from financial_research import current_bundle
from portfolio_validation import validate_financials
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import response_template


def request_measure(snapshot,research,inject_failures=False):
    calls=[];outputs=[]
    def factory(**kwargs):
        def chat_with_ai(model,prompt):
            calls.append(prompt);content=json.dumps(response_template(snapshot.snapshot_id));outputs.append(content)
            return SimpleNamespace(content=content,model=model)
        return SimpleNamespace(chat_with_ai=chat_with_ai)
    if inject_failures:
        payload=snapshot.payload
        for key,value in list(payload['totals'].items()):
            if isinstance(value,(int,float)) and not isinstance(value,bool):payload['totals'][key]=value+12345
        snapshot=replace(snapshot,payload_json=json.dumps(payload))
    report=validate_financials(snapshot.inputs,snapshot.payload)
    state=run_ai_analysis(snapshot.payload,'Review','mock','',snapshot=snapshot,validation=report,research=research,client_factory=factory)
    compact_failures=len([f for f in report['findings'] if f['status']=='FAIL'])
    return dict(ai_input_characters=state.context_diagnostics.get('request_chars'),estimated_input_tokens=state.context_diagnostics.get('estimated_request_tokens'),
        estimated_output_tokens=(len(outputs[0])+3)//4 if outputs else None,mocked_ai_request_count=len(calls),paid_ai_request_count=0,
        financial_failures_retained=compact_failures,preparation_refused=bool(state.error_message),error=state.error_message or None)


def scenario(name,count=11,bonds=0):
    fixture=fixtures.AdjustmentTests('test_A_income_yield_value');fixture.setUp()
    try:
        refs={'HD':'Stock','NVDA':'Stock','JEPI':'ETF','SCHD':'ETF','SDIV':'ETF','IEFA':'ETF','O':'REIT','GOOD':'REIT','APLE':'REIT','AGG':'Bond Fund','TFLO':'Bond Fund'}
        tickers=list(refs)+['SYN'+str(i) for i in range(max(0,count-11))]
        rows=[dict(ticker=t,shares=100 if t=='HD' else 1,current_price=50 if t=='HD' else 100,amount_invested=4000 if t=='HD' else 90,annual_div_per_share=None if t=='HD' else 1,effective_annual_div_per_share=4 if t=='HD' else 1,asset_type=refs.get(t,'Stock'),sector='Technology' if t=='HD' else '') for t in tickers]
        old=fixture.spec;spec=replace(old,instruments={'HD':old.instruments['AA'],'AGG':dict(instrument_id='ISIN:TEST-AGG',share_class='Common',currency='USD')})
        fs=[replace(f,ticker='HD',verification_method=f.verification_method.replace(old.fingerprint(),spec.fingerprint())) for f in fixture.facts]
        yahoo=[replace(fixture.yahoo,ticker='HD')]
        if name=='missing_research':fs=[]
        if name=='conflicting_research':fs.append(replace(fs[0],value='1.2',source_url='https://other.example/HD.json',evidence_id='conflict'))
        if name=='partially_expired':fs[0]=replace(fs[0],review_at=(NOW-timedelta(hours=1)).isoformat(),retrieved_at=(NOW-timedelta(days=1)).isoformat())
        if name=='multiple_adjustments':
            fs.append(verify_row(row(ticker='HD',metric='sector',value='Technology',unit='category',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable'),ResearchRequest('HD','stock','ISIN:TEST-AA','Common'),spec,spec.url_for(ResearchRequest('HD','stock')),'fixture',NOW))
            rows[0]['sector']=''
        if bonds:
            req=ResearchRequest('AGG','bond_fund','ISIN:TEST-AGG','Common')
            fs.extend(verify_row(row(ticker='AGG',metric='holding_weight',value=str(Decimal('.9')/bonds),unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='ISIN:SYNTHETIC'+str(i)),req,spec,spec.url_for(req),'fixture',NOW) for i in range(bonds))
        if name=='failure_heavy':fs=[replace(f,status='Unsupported') for f in fs]
        bundle=dict(facts=[f.to_dict() for f in fs],coverage=[],comparisons=[],outcome='Research partially completed',application_managed_retrieval=True,simulated=True,external_requests=0,cache_hits=len(fs))
        start=time.perf_counter();current_bundle(bundle,NOW);research_time=time.perf_counter()-start
        start=time.perf_counter();view=build_adjusted(rows,metrics_frame(rows),bundle,source_bindings([spec]),now=NOW,yahoo_facts=yahoo,portfolio_db_path=fixture.path,hd_historical_context={},external_context={});calculation=time.perf_counter()-start
        start=time.perf_counter();validate_financials(view.effective.inputs,view.effective.payload);validation_time=time.perf_counter()-start
        original=request_measure(view.original,bundle,name=='failure_heavy');effective=request_measure(view.effective,bundle,name=='failure_heavy')
        return dict(scenario=name,holdings=len(rows),evidence_records=len(fs),research_processing_seconds=round(research_time,6),calculation_and_source_validation_seconds=round(calculation,6),independent_validation_seconds=round(validation_time,6),total_assessment_preparation_seconds=round(research_time+calculation+validation_time,6),peak_memory_bytes=None,public_retrieval_count=0,
            applied_adjustments=sum(d['applied'] for d in view.state['audit']['decisions']),original=original,effective=effective,
            limitation='All evidence is preloaded synthetic cache. Public retrieval/cache timing remains covered by the Phase 5B.1 benchmark and workflow tests; no public HTTP or paid AI was executed.')
    finally:fixture.doCleanups()


if __name__=='__main__':
    cases=[scenario('eleven_security_reference'),scenario('larger_portfolio',110),scenario('fully_cached'),scenario('partially_expired'),scenario('missing_research'),scenario('conflicting_research'),scenario('large_bond_holdings',bonds=13458),scenario('multiple_adjustments'),scenario('failure_heavy')]
    output=dict(policy_version='5B.2',baseline_commit='de797615fbe9c863eba94d8082e1540f62469ac1',phase5b1_benchmark='AI_PHASE5B1_BENCHMARK.json',comparison='Original versus effective financial snapshots through the same current request builder. Prior phase timings are linked separately, not claimed as identical hardware runs.',scenarios=cases,paid_ai_requests=0)
    Path('docs/AI_PHASE5B2_BENCHMARK.json').write_text(json.dumps(output,indent=2)+'\n',encoding='utf-8')
