"""Replay complete Phase 2/2A prompts offline; preserve all confirmed failures."""
import json
import math
from types import SimpleNamespace
from tests.reproduce_phase2a import load_baseline,synthetic_portfolio
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import response_template
from portfolio_validation import validate_financials,compact_validation_report


def benchmark():
    """Measure actual assembled prompts with synthetic inputs and one fake call."""
    legacy=load_baseline('portfolio_validation.py','phase2a_benchmark_old_validation')
    results=[]
    for name,count,corrupt in [('eleven',11,False),('failures',11,True),('large',110,True)]:
        tickers=['HD','JEPI','SCHD','O','SDIV','GOOD','IEFA','AGG','APLE','TFLO','NVDA']
        rows=[dict(ticker=tickers[i] if i<11 else f'SYN{i}',shares=20,current_price=100,amount_invested=1800,
                   annual_div_per_share=4,asset_type='ETF' if i%2 else 'Stock',sector='') for i in range(count)]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=20,equate_shares=5,combined_beneficial_shares=25)))
        snapshot,_=synthetic_portfolio(rows,hd_historical_context=hd)
        payload=snapshot.payload
        if corrupt:
            payload['totals']['portfolio_value']+=2000
            for row in payload['holdings']:row['annual_income']+=10
        report=validate_financials(snapshot.inputs,payload);old_report=legacy.validate_financials(snapshot.inputs,payload)
        captured=[]
        def factory(**kwargs):
            def chat_with_ai(model,prompt):
                captured.append(prompt)
                return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)),model=model)
            return SimpleNamespace(chat_with_ai=chat_with_ai)
        state=run_ai_analysis(payload,'Comprehensive Portfolio Review','mock','Synthetic review',snapshot=snapshot,validation=report,client_factory=factory)
        if state.error_message:raise AssertionError(state.error_message)
        prompt=captured[0]
        start=prompt.index('\nLocal validation findings:\n')+len('\nLocal validation findings:\n')
        end=prompt.index('\nAnalysis contract:',start)
        old_compact=legacy.compact_validation_report(old_report)
        old_prompt=prompt[:start]+json.dumps(old_compact,allow_nan=False,separators=(',',':'))+prompt[end:]
        compact=compact_validation_report(report);before=len(old_prompt);after=len(prompt)
        results.append(dict(scenario=name,holdings=count,phase2_chars=before,phase2a_chars=after,
            phase2_estimated_tokens=math.ceil(before/4),phase2a_estimated_tokens=math.ceil(after/4),
            change_chars=after-before,change_pct=round((after-before)/before*100,2),
            phase2_transmitted_failures=len(old_compact['critical_discrepancies']),phase2a_transmitted_failures=len(compact['critical_discrepancies']),
            phase2_grouped_limitations=len(old_compact['grouped_evidence_limitations']),phase2a_grouped_limitations=len(compact['grouped_evidence_limitations']),
            provider_requests=len(captured),live_provider_requests=0))
    return results


if __name__=='__main__':print(json.dumps(benchmark(),indent=2))
