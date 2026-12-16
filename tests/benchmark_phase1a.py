"""Offline synthetic request comparison; run as a module, never calls providers."""
import json
import math
import tempfile
import subprocess
import types
import sys
from pathlib import Path
from portfolio_ai import build_ai_request
from portfolio_ai_response import response_template
from portfolio_validation import validate_financials, compact_validation_report
from nicegui_app.services.integrated_ai import prepare_snapshot
from nicegui_app.services.calculations import metrics_frame


def benchmark():
    """Measure the identical complete prompt envelope before/after compaction."""
    # Execute the reviewed baseline validator on the same synthetic inputs.
    # This is local repository code, with no providers or database operations.
    legacy_source=subprocess.run(['git','show','c0bcfca:portfolio_validation.py'],check=True,capture_output=True,text=True).stdout
    legacy=types.ModuleType('phase1_baseline_validation')
    sys.modules[legacy.__name__]=legacy
    exec(compile(legacy_source,'<Phase 1 baseline validator>','exec'),legacy.__dict__)
    results=[]
    for label,count,corrupt in [('eleven',11,False),('failures',11,True),('large',110,True)]:
        tickers=['HD','JEPI','SCHD','O','SDIV','GOOD','IEFA','AGG','APLE','TFLO','NVDA']
        rows=[dict(ticker=tickers[i] if i<11 else f'SYN{i}',shares=20,current_price=100,
                   amount_invested=1800,annual_div_per_share=4,asset_type='ETF' if i%2 else 'Stock',sector='') for i in range(count)]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=20,equate_shares=5,combined_beneficial_shares=25)))
        with tempfile.TemporaryDirectory() as folder:
            s=prepare_snapshot(rows,metrics_frame(rows),'Comprehensive Portfolio Review','mock','Synthetic review',
                portfolio_db_path=Path(folder)/'synthetic.db',hd_historical_context=hd,external_context={})
        payload=s.payload
        if corrupt:
            payload['totals']['portfolio_value']+=2000
            for r in payload['holdings']: r['annual_income']+=10
        report=validate_financials(s.inputs,payload)
        old_report=legacy.validate_financials(s.inputs,payload)
        findings=[f for f in old_report['findings'] if f['status']!='PASS']
        before=json.dumps(dict(summary=old_report['summary'],findings=findings[:150],omitted_findings=max(0,len(findings)-150)))
        after=json.dumps(compact_validation_report(report),separators=(',',':'))
        prompt=build_ai_request(payload,'Comprehensive Portfolio Review','Synthetic review')[0]['model_prompt']
        envelope='\nReturn ONLY JSON matching this template. No executable content or generated sources. No live research was performed. Preserve deterministic failures.\n'+json.dumps(response_template(s.snapshot_id))+'\nLocal validation findings:\n'
        old=len(prompt+envelope+before);new=len(prompt+envelope+after)
        results.append(dict(scenario=label,holdings=count,failures=report['summary']['FAIL'],validation_before=len(before),validation_after=len(after),request_before=old,request_after=new,estimated_tokens_before=math.ceil(old/4),estimated_tokens_after=math.ceil(new/4),reduction_pct=round((old-new)/old*100,2)))
    return results


if __name__=='__main__':
    print(json.dumps(benchmark(),indent=2))
