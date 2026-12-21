"""Reproducible synthetic Phase 2 timing/context benchmarks, mocked transport only."""
import copy
import json
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from nicegui_app.services.calculations import metrics_frame
from portfolio_export import build_export_payload
from portfolio_financial_calculations import build_financial_calculations
from portfolio_ai import build_ai_request, run_ai_analysis
from portfolio_ai_response import response_template
from portfolio_snapshot import capture_snapshot
from portfolio_validation import validate_financials
from tests.enhancement2_fixtures import NOW


def main():
    results=[]
    def blocked(*args,**kwargs): raise AssertionError('Live HTTP forbidden')
    with tempfile.TemporaryDirectory() as folder, patch.object(httpx,'get',blocked), patch.object(httpx,'post',blocked):
        db=Path(folder)/'unused.db'
        for name,count,history_count,missing,funds in (
            ('eleven_holdings',11,3,False,False),('forty_holdings',40,3,False,False),
            ('hundred_holdings',100,3,False,False),('large_history',11,5000,False,False),
            ('missing_information',11,3,True,False),('incomplete_lookthrough',11,3,False,True)):
            profile=dict(primary_goal='Synthetic benchmark',risk_tolerance='Moderate',investment_horizon_years=17,
                         regular_biweekly_contribution=120,espp_biweekly_contribution=50,espp_discount_pct=10,employer_stock_ticker='HD')
            rows=[dict(ticker='HD' if i==0 else 'SYN'+str(i),shares=10,amount_invested=800,current_price=None if missing and i%3==0 else 100,
                       annual_div_per_share=None if missing and i%3==0 else 4,sector='Technology',asset_type='ETF' if funds and i else 'Stock') for i in range(count)]
            metrics=metrics_frame(rows)
            history=[dict(history_date=(datetime(2026,1,1)-timedelta(days=history_count-i)).date().isoformat(),portfolio_value=1000+i) for i in range(history_count)]
            external={'investor_profile':profile}
            start=time.perf_counter()
            payload=build_export_payload(rows,metrics,history=history,external_context=external,hd_historical_context={},portfolio_db_path=db,generated_at=NOW)
            report_seconds=time.perf_counter()-start
            start=time.perf_counter()
            package=build_financial_calculations(rows,metrics,profile,as_of=NOW,external=external,export_assumptions=payload['export_assumptions'])
            seconds=time.perf_counter()-start
            request,diagnostics=build_ai_request(payload,'Comprehensive Portfolio Review','')
            baseline=copy.deepcopy(payload);baseline.pop('financial_calculations')
            phase1_request,phase1_diagnostics=build_ai_request(baseline,'Comprehensive Portfolio Review','')
            snapshot=capture_snapshot(rows,payload,{'model':'mock'})
            calls=[]
            def factory(**kwargs):
                def chat(**kwargs):
                    calls.append(kwargs)
                    return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)),model='mock')
                return SimpleNamespace(chat_with_ai=chat)
            state=run_ai_analysis(payload,'Comprehensive Portfolio Review','mock','',snapshot=snapshot,
                                  validation=validate_financials(snapshot.inputs,payload),client_factory=factory)
            phase2_attempts = len(calls)
            original_snapshot = snapshot
            snapshot = capture_snapshot(rows,baseline,{'model':'mock'})
            baseline_state = run_ai_analysis(baseline,'Comprehensive Portfolio Review','mock','',snapshot=snapshot,
                validation=validate_financials(snapshot.inputs,baseline),client_factory=factory)
            snapshot = original_snapshot
            results.append(dict(scenario=name,holdings=count,history_rows=history_count,
                calculation_seconds=round(seconds,6),complete_report_seconds=round(report_seconds,6),
                optimized_context_chars=diagnostics['after_chars'],phase1_same_fixture_context_chars=phase1_diagnostics['after_chars'],
                text_prompt_chars=len(request['model_prompt']),phase1_same_fixture_text_prompt_chars=len(phase1_request['model_prompt']),
                complete_assembled_prompt_chars=state.context_diagnostics.get('request_chars'),
                phase1_same_fixture_complete_prompt_chars=baseline_state.context_diagnostics.get('request_chars'),
                holdings_retained=len(request['context']['calculated_metrics']),
                phase2_summary_included='deterministic_financials' in request['context']['context_enrichment']['sections'],
                omissions=request['context']['context_enrichment']['metadata'].get('omitted',[]),
                mock_provider_attempts=phase2_attempts,phase1_mock_attempts=len(calls)-phase2_attempts,paid_requests=0,locally_rejected=bool(state.error_message)))
    artifact=dict(note='Synthetic data and mocked transport only; no live credits. Character estimates are not provider credits.',
                  phase1_historical_complete_prompt_chars={'eleven_holdings':58230,'forty_holdings':93492,'large_history_2000':58476},results=results)
    Path('docs/AI_ENHANCEMENT_PHASE2_BENCHMARK.json').write_text(json.dumps(artifact,indent=2),encoding='utf-8')
    print(json.dumps(artifact,indent=2))


if __name__=='__main__':main()

