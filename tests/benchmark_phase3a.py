"""Replay complete Phase 3 and Phase 3A prompts offline against identical inputs."""
import json
import math
import subprocess
import sys
import types
from types import SimpleNamespace
from tests.reproduce_phase2a import synthetic_portfolio


def baseline(path, name):
    """Read the reviewed local Git baseline without checking out or changing files."""
    source=subprocess.run(['git','show',f'dd27196:{path}'],capture_output=True,check=True).stdout.decode('utf-8')
    module=types.ModuleType(name);sys.modules[name]=module
    exec(compile(source,f'<Phase 3 {path}>','exec'),module.__dict__)
    return module


def benchmark():
    """Capture actual assembled prompts; all provider responses are local fakes."""
    import portfolio_ai as current_ai
    import portfolio_ai_response as current_response
    import portfolio_validation as current_validation
    old_ai=baseline('portfolio_ai.py','phase3_old_ai')
    old_response=baseline('portfolio_ai_response.py','phase3_old_response')
    old_validation=baseline('portfolio_validation.py','phase3a_old_validation')
    old_evidence=baseline('portfolio_insights_evidence.py','phase3a_old_evidence')
    import portfolio_insights_evidence as current_evidence
    results=[]
    for name,count,corrupt in [('clean',11,False),('failure_heavy',11,True),('large',110,True)]:
        tickers=['HD','JEPI','SCHD','O','SDIV','GOOD','IEFA','AGG','APLE','TFLO','NVDA']
        rows=[dict(ticker=tickers[i] if i<11 else f'SYN{i}',shares=20,current_price=100,amount_invested=1800,
                   annual_div_per_share=4,asset_type='ETF' if i%2 else 'Stock',sector='') for i in range(count)]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=20,equate_shares=5,combined_beneficial_shares=25)))
        snapshot,_=synthetic_portfolio(rows,hd_historical_context=hd)
        payload=snapshot.payload
        if corrupt:
            payload['totals']['portfolio_value']+=2000
            for row in payload['holdings']: row['annual_income']+=10
            payload['insights_validation']['totals']['annual_income']+=100
        measured={}
        for version,ai,response,validator in [('phase3',old_ai,old_response,old_validation),('phase3a',current_ai,current_response,current_validation)]:
            local=dict(payload)
            # Both versions receive the same captured application outputs.
            report=validator.validate_financials(snapshot.inputs,local)
            captured=[];outputs=[]
            def factory(**kwargs):
                def chat_with_ai(model,prompt):
                    captured.append(prompt)
                    result=response.response_template(snapshot.snapshot_id)
                    manifest=json.JSONDecoder().raw_decode(prompt.split('Captured evidence manifest: ')[1])[0]
                    # Estimate actual structured output, selecting one supported
                    # finding per section rather than measuring an empty shell.
                    for section in ('allocation_diversification','yield_income','fund_lookthrough'):
                        data=manifest.get('verified:insights:'+section,{}).get('data',{})
                        if version=='phase3':
                            metrics=data.get('metrics',{})
                            if metrics:
                                metric=next(iter(metrics))
                                result['insights_findings'].append(dict(finding_id=section,section=section,
                                    observation='Captured financial fact.',evidence_id='verified:insights:'+section,metric=metric,value=metrics[metric]))
                        elif data.get('supported'):
                            from portfolio_insights_interpretations import CATALOG
                            kind=next(iter(data['supported']));subject=next(iter(data['supported'][kind]));rule=CATALOG[kind]
                            result['insights_findings'].append(dict(finding_id=section,section=section,
                                interpretation_type=kind,evidence_ids=['verified:insights:'+section],metrics=list(rule.metrics),
                                subject=subject,severity=rule.severity,limitations=[]))
                    content=json.dumps(result)
                    outputs.append(content)
                    return SimpleNamespace(content=content,model=model)
                return SimpleNamespace(chat_with_ai=chat_with_ai)
            sys.modules['portfolio_ai_response']=response
            sys.modules['portfolio_insights_evidence']=old_evidence if version=='phase3' else current_evidence
            try:
                state=ai.run_ai_analysis(local,'Comprehensive Portfolio Review','mock','Synthetic review',snapshot=snapshot,validation=report,client_factory=factory)
            finally:
                sys.modules['portfolio_ai_response']=current_response
                sys.modules['portfolio_insights_evidence']=current_evidence
            if state.error_message: raise AssertionError(state.error_message)
            compact=validator.compact_validation_report(report)
            measured[version]=dict(chars=len(captured[0]),estimated_tokens=math.ceil(len(captured[0])/4),
                failures=sum(f['status']=='FAIL' for f in report['findings']),retained_failures=len(compact['critical_discrepancies']),
                retained_warnings=len(compact['actionable_warnings']),grouped_limitations=len(compact['grouped_evidence_limitations']),requests=len(captured),response_chars=len(outputs[0]),estimated_response_tokens=math.ceil(len(outputs[0])/4))
        before=measured['phase3']['chars'];after=measured['phase3a']['chars']
        results.append(dict(scenario=name,holdings=count,**measured,change_chars=after-before,
                            change_pct=round((after-before)/before*100,2),live_provider_requests=0))
    return results


if __name__=='__main__': print(json.dumps(benchmark(),indent=2))
