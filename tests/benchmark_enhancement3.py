"""Synthetic Phase 3 capacity and parsing benchmarks; no external calls/credits."""
import copy
import json
import math
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import response_template,validate_response,render_report
from portfolio_snapshot import capture_snapshot
from portfolio_validation import validate_financials
from portfolio_enhanced_ai import build_bundle,SYSTEM_PROMPT,SECTIONS
from portfolio_ai_enrichment import build_enrichment
from portfolio_financial_calculations import build_financial_calculations
from tests.enhancement3_fixtures import fixture,complete_response,PROFILE


def main():
    results=[]
    def blocked(*args,**kwargs): raise AssertionError('Live HTTP forbidden')
    with patch.object(httpx,'post',blocked),patch.object(httpx,'get',blocked):
        for name,count,history,missing,funds,research,long_horizon in (
            ('eleven_holdings',11,3,False,False,0,False),('forty_holdings',40,3,False,False,0,False),
            ('hundred_holdings',100,3,False,False,0,False),('extensive_history',11,5000,False,False,0,False),
            ('extensive_research',40,3,False,False,80,False),('missing_information',11,3,True,False,0,False),
            ('incomplete_lookthrough',11,3,False,True,0,False),('extensive_phase2',11,3,False,False,0,True)):
            start=time.perf_counter()
            rows,metrics,snapshot=fixture(count,missing=missing,history=history,funds=funds)
            payload=snapshot.payload
            if research:
                payload['supplemental_investment_intelligence']=[dict(ticker=rows[i%count]['ticker'],source_type='persisted_supplemental_research',enrolled=True,
                    last_success_at='2026-12-01T00:00:00+00:00',research_summary='Fictional cached interpretation, not verified evidence. '*50) for i in range(research)]
            if long_horizon:
                payload['investor_profile']['investment_horizon_years']=100
                payload['financial_calculations']=build_financial_calculations(rows,metrics,payload['investor_profile'],as_of=payload['snapshot_timestamp'],external=payload['external_context'],export_assumptions=payload['export_assumptions'])
            if research or long_horizon:
                payload['ai_context_enrichment']=build_enrichment(payload)
                snapshot=capture_snapshot(rows,payload,{'model':'gpt-4o-mini'})
            preparation=time.perf_counter()-start
            bundle=build_bundle(snapshot.payload,snapshot.snapshot_id,source_inputs=snapshot.inputs)
            response=complete_response(snapshot,bundle)
            content=json.dumps(response,separators=(',',':'))
            measured={}
            validated=validate_response(content,snapshot.snapshot_id,{r['ticker'] for r in rows},enhanced_bundle=bundle,require_enhanced=True,metrics=measured)
            calls=[]
            def factory(**kwargs):
                def chat(**kwargs):
                    calls.append(kwargs)
                    return SimpleNamespace(content=content,model='gpt-4o-mini')
                return SimpleNamespace(chat_with_ai=chat)
            validation=validate_financials(snapshot.inputs,snapshot.payload)
            state=run_ai_analysis(snapshot.payload,'Comprehensive Portfolio Review','gpt-4o-mini','',snapshot=snapshot,validation=validation,client_factory=factory,enhanced=True)
            phase3_attempts=len(calls)
            def legacy_factory(**kwargs):
                return SimpleNamespace(chat_with_ai=lambda **kwargs:SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)),model='gpt-4o-mini'))
            baseline=run_ai_analysis(snapshot.payload,'Comprehensive Portfolio Review','gpt-4o-mini','',snapshot=snapshot,validation=validation,client_factory=legacy_factory)
            diag=state.context_diagnostics
            results.append(dict(scenario=name,holdings=count,preparation_seconds=round(preparation,6),original_context_chars=diag.get('before_chars'),
                optimized_context_chars=diag.get('after_chars'),system_prompt_chars=len(SYSTEM_PROMPT),complete_assembled_prompt_chars=diag.get('request_chars'),
                paired_phase2_prompt_chars=baseline.context_diagnostics.get('request_chars'),estimated_input_tokens=diag.get('estimated_request_tokens'),
                estimated_output_chars=diag.get('estimated_output_chars'),simulated_response_bytes=len(content.encode()),estimated_simulated_output_tokens=math.ceil(len(content)/4),
                parsing_seconds=round(measured['response_parsing_seconds'],6),validation_seconds=round(measured['response_validation_seconds'],6),
                holding_coverage=validated['enhanced_assessment']['coverage']['holding_count'],sections_included=list(SECTIONS),
                sections_unavailable=[key for key,row in response['enhanced_assessment']['sections'].items() if row['status'] in ('UNAVAILABLE','NOT_APPLICABLE')],
                context_omissions=diag.get('excluded_sections',[])+diag.get('enhanced_omissions',[]),
                remaining_request_chars=120000-diag.get('request_chars',0),mock_provider_attempts=phase3_attempts,paid_requests=0,
                locally_rejected=bool(state.error_message),error=state.error_message))
        rows,metrics,snapshot=fixture(100)
        payload=snapshot.payload
        for row in payload['holdings']: row['company_name']='Fictional long company name '+('x'*600)
        payload['ai_context_enrichment']=build_enrichment(payload)
        snapshot=capture_snapshot(rows,payload,{'model':'gpt-4o-mini'})
        refused=[]
        def refuse_factory(**kwargs): refused.append(kwargs);raise AssertionError('Oversized prompt must not reach provider')
        state=run_ai_analysis(payload,'Comprehensive Portfolio Review','gpt-4o-mini','',snapshot=snapshot,validation=validate_financials(snapshot.inputs,payload),client_factory=refuse_factory,enhanced=True)
        overflow=dict(scenario='critical_context_overflow',holdings=100,complete_assembled_prompt_chars=state.context_diagnostics.get('request_chars'),
                      provider_attempts=len(refused),rejected=bool(state.error_message))
        assert overflow['rejected'] and not refused
        _,_,example_snapshot=fixture(3)
        example_bundle=build_bundle(example_snapshot.payload,example_snapshot.snapshot_id,source_inputs=example_snapshot.inputs)
        example=complete_response(example_snapshot,example_bundle)
        clean=validate_response(json.dumps(example),example_snapshot.snapshot_id,{r['ticker'] for r in example_bundle['inventory']},enhanced_bundle=example_bundle,require_enhanced=True)
        Path('docs/AI_ENHANCEMENT_PHASE3_EXAMPLE.json').write_text(json.dumps(dict(note='Entirely fictional inputs and mocked response; not a live assessment.',
            fictional_input_summary=dict(snapshot_id=example_snapshot.snapshot_id,profile=PROFILE,portfolio_value=3000,annual_income=120,holdings=example_bundle['inventory']),response=example),indent=2),encoding='utf-8')
        Path('docs/AI_ENHANCEMENT_PHASE3_EXAMPLE.md').write_text(render_report(clean,validate_financials(example_snapshot.inputs,example_snapshot.payload)),encoding='utf-8')
    artifact=dict(note='Fictional portfolios and mocked providers only. Tokens are character estimates, not provider credits or verified model output capacity.',
                  phase2_reference_prompt_chars={'eleven_holdings':46228,'forty_holdings':70367,'hundred_holdings':110399},results=results,overflow=overflow)
    Path('docs/AI_ENHANCEMENT_PHASE3_BENCHMARK.json').write_text(json.dumps(artifact,indent=2),encoding='utf-8')
    print(json.dumps(artifact,indent=2))


if __name__=='__main__':main()
