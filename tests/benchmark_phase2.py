"""Offline Phase 1A versus Phase 2 full-prompt replay on synthetic portfolios."""
import json
import math
import subprocess
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace
from portfolio_ai import build_ai_request,run_ai_analysis
from portfolio_ai_response import response_template
from portfolio_validation import validate_financials,compact_validation_report
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.integrated_ai import prepare_snapshot


def benchmark():
    """Capture real assembled Phase 2 prompts through an in-memory fake only."""
    legacy=types.ModuleType('phase1a_response_baseline');sys.modules[legacy.__name__]=legacy
    source=subprocess.run(['git','show','0b9f08d:portfolio_ai_response.py'],capture_output=True,text=True,check=True).stdout
    exec(compile(source,'<Phase 1A response schema>','exec'),legacy.__dict__)
    results=[]
    for label,count,corrupt in [('eleven',11,False),('failures',11,True),('large',110,True)]:
        tickers=['HD','JEPI','SCHD','O','SDIV','GOOD','IEFA','AGG','APLE','TFLO','NVDA']
        rows=[dict(ticker=tickers[i] if i<11 else f'SYN{i}',shares=20,current_price=100,amount_invested=1800,
                   annual_div_per_share=4,asset_type='ETF' if i%2 else 'Stock',sector='') for i in range(count)]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=20,equate_shares=5,combined_beneficial_shares=25)))
        with tempfile.TemporaryDirectory() as folder:
            snapshot=prepare_snapshot(rows,metrics_frame(rows),'Comprehensive Portfolio Review','mock','Synthetic review',
                portfolio_db_path=Path(folder)/'synthetic.db',hd_historical_context=hd,external_context={})
        payload=snapshot.payload
        if corrupt:
            payload['totals']['portfolio_value']+=2000
            for row in payload['holdings']:row['annual_income']+=10
        validation=validate_financials(snapshot.inputs,payload)
        base=build_ai_request(payload,'Comprehensive Portfolio Review','Synthetic review')[0]['model_prompt']
        previous=base+'\nReturn ONLY JSON matching this template. No executable content or generated sources. No live research was performed. Preserve deterministic failures.\n'+json.dumps(legacy.response_template(snapshot.snapshot_id))+'\nLocal validation findings:\n'+json.dumps(compact_validation_report(validation),allow_nan=False,separators=(',',':'))
        prompts=[]
        def factory(**kwargs):
            def chat_with_ai(model,prompt):
                prompts.append(prompt)
                return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)),model=model)
            return SimpleNamespace(chat_with_ai=chat_with_ai)
        state=run_ai_analysis(payload,'Comprehensive Portfolio Review','mock','Synthetic review',snapshot=snapshot,validation=validation,client_factory=factory)
        if state.error_message:raise AssertionError(state.error_message)
        current=prompts[0];before=len(previous);after=len(current)
        results.append(dict(scenario=label,holdings=count,failures=validation['summary']['FAIL'],phase1a_request_chars=before,
            phase2_request_chars=after,additional_chars=after-before,additional_pct=round((after-before)/before*100,2),
            phase1a_estimated_input_tokens=math.ceil(before/4),phase2_estimated_input_tokens=math.ceil(after/4),
            additional_estimated_tokens=math.ceil(after/4)-math.ceil(before/4),
            contract_chars=state.context_diagnostics['analysis_contract_chars'],evidence_chars=state.context_diagnostics['analysis_evidence_chars'],
            provider_requests=len(prompts),live_provider_requests=0))
    return results


if __name__=='__main__':
    print(json.dumps(benchmark(),indent=2))
