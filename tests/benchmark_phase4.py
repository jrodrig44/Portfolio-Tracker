"""Offline complete-prompt replay against the actual Phase 3A Git baseline."""
import json
import math
import subprocess
import sys
import types
from types import SimpleNamespace
from tests.reproduce_phase2a import synthetic_portfolio

BASELINE='e0ee722'


def load_baseline(path,name):
    """Read reviewed Git objects without checkout, writes or provider calls."""
    source=subprocess.run(['git','show',f'{BASELINE}:{path}'],capture_output=True,check=True).stdout.decode('utf-8')
    module=types.ModuleType(name);sys.modules[name]=module
    exec(compile(source,f'<Phase 3A {path}>','exec'),module.__dict__)
    return module


def benchmark():
    """Measure actual assembled prompts and synthetic structured responses.

    Both versions receive identical captured source/output packages. Legacy
    verification is replayed as it existed, including its former tie behavior.
    Every failure is counted and must remain in compact evidence.
    """
    import portfolio_ai as current_ai
    import portfolio_ai_response as current_response
    import portfolio_insights_evidence as current_evidence
    import portfolio_validation as current_validation
    old_ai=load_baseline('portfolio_ai.py','phase4_old_ai')
    old_response=load_baseline('portfolio_ai_response.py','phase4_old_response')
    old_validation=load_baseline('portfolio_validation.py','phase4_old_validation')
    old_evidence=load_baseline('portfolio_insights_evidence.py','phase4_old_evidence')
    results=[]
    for name,count,corrupt in [('normal',11,False),('larger',110,False),('failure_heavy',110,True)]:
        tickers=['HD','JEPI','SCHD','O','SDIV','GOOD','IEFA','AGG','APLE','TFLO','NVDA']
        rows=[dict(ticker=tickers[i] if i<11 else f'SYN{i}',shares=20,current_price=100,amount_invested=1800,
            annual_div_per_share=4,dividend_yield_pct=4,asset_type='ETF' if i%2 else 'Stock',sector='') for i in range(count)]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=20,equate_shares=5,combined_beneficial_shares=25)))
        snapshot,_=synthetic_portfolio(rows,hd_historical_context=hd)
        payload=snapshot.payload
        if corrupt:
            payload['totals']['portfolio_value']+=2000
            for row in payload['holdings']: row['annual_income']+=10
            payload['health_score']['overall_score']+=10
            payload['insights_validation']['totals']['annual_income']+=100
        measured={}
        for version,ai,response,validator,evidence in [('phase3a',old_ai,old_response,old_validation,old_evidence),('phase4',current_ai,current_response,current_validation,current_evidence)]:
            report=validator.validate_financials(snapshot.inputs,payload);prompts=[];outputs=[]
            def factory(**kwargs):
                def chat_with_ai(model,prompt):
                    prompts.append(prompt)
                    result=response.response_template(snapshot.snapshot_id)
                    manifest=json.JSONDecoder().raw_decode(prompt.split('Captured evidence manifest: ')[1])[0]
                    from portfolio_insights_interpretations import CATALOG
                    for section in ('allocation_diversification','yield_income','fund_lookthrough'):
                        data=manifest.get('verified:insights:'+section,{}).get('data',{})
                        for kind,subjects in list(data.get('supported',{}).items())[:1]:
                            rule=CATALOG[kind]
                            result['insights_findings'].append(dict(finding_id=kind,section=section,interpretation_type=kind,
                                evidence_ids=['verified:insights:'+section],metrics=list(rule.metrics),subject=next(iter(subjects)),severity=rule.severity,limitations=[]))
                    if version=='phase4':
                        from portfolio_health_evidence import CATALOG as HEALTH
                        for kind,subjects in manifest['verified:health']['data']['supported'].items():
                            rule=HEALTH[kind]
                            for subject in subjects:
                                result['health_findings'].append(dict(finding_id=kind+subject,section=rule.section,
                                    interpretation_type=kind,evidence_ids=['verified:health'],metrics=list(rule.metrics),
                                    subject=subject,severity=rule.severity,limitations=list(rule.limitations)))
                    content=json.dumps(result);outputs.append(content)
                    return SimpleNamespace(content=content,model=model)
                return SimpleNamespace(chat_with_ai=chat_with_ai)
            sys.modules['portfolio_ai_response']=response
            sys.modules['portfolio_insights_evidence']=evidence
            try:
                state=ai.run_ai_analysis(payload,'Comprehensive Portfolio Review','mock','Synthetic offline comparison',
                    snapshot=snapshot,validation=report,client_factory=factory)
            finally:
                sys.modules['portfolio_ai_response']=current_response
                sys.modules['portfolio_insights_evidence']=current_evidence
            if state.error_message: raise AssertionError(state.error_message)
            compact=validator.compact_validation_report(report)
            failures=sum(f['status']=='FAIL' for f in report['findings'])
            assert failures==len(compact['critical_discrepancies'])
            measured[version]=dict(input_chars=len(prompts[0]),estimated_input_tokens=math.ceil(len(prompts[0])/4),
                estimated_response_tokens=math.ceil(len(outputs[0])/4),failures=failures,
                retained_failures=len(compact['critical_discrepancies']),manual_requests=len(prompts),live_requests=0)
        results.append(dict(scenario=name,holdings=count,baseline_commit=BASELINE,**measured,
            input_change_pct=round((measured['phase4']['input_chars']/measured['phase3a']['input_chars']-1)*100,2)))
    return results


if __name__=='__main__': print(json.dumps(benchmark(),indent=2))
