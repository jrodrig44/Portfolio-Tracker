"""Replay Phase 2A defects on isolated production payloads, before/after fixes."""
import json
import subprocess
import sys
import tempfile
import types
from pathlib import Path
from nicegui_app.services.calculations import metrics_frame
from nicegui_app.services.integrated_ai import prepare_snapshot
from portfolio_snapshot import capture_snapshot
from portfolio_ai_response import response_template


def synthetic_portfolio(rows=None, **options):
    """Capture synthetic current calculations; never read a production database."""
    rows=rows if rows is not None else [dict(ticker=t,shares=1,current_price=100,amount_invested=90,
        annual_div_per_share=1,asset_type='Stock',sector=s) for t,s in [('AA','Technology'),('BB','Energy')]]
    metrics=metrics_frame(rows)
    with tempfile.TemporaryDirectory() as folder:
        snapshot=prepare_snapshot(rows,metrics,'Comprehensive Portfolio Review','mock','',
            portfolio_db_path=Path(folder)/'synthetic.db',external_context=options.pop('external_context',{}),
            hd_historical_context=options.pop('hd_historical_context',{}),**options)
    return snapshot,metrics


def load_baseline(path, name):
    """Load reviewed baseline code locally for deterministic offline comparison."""
    source=subprocess.run(['git','show',f'4abaf69:{path}'],capture_output=True,check=True).stdout.decode('utf-8')
    module=types.ModuleType(name);sys.modules[name]=module
    exec(compile(source,f'<Phase 2 baseline {path}>','exec'),module.__dict__)
    return module


def reproduce(baseline=False):
    """Report routing, missing-category detection and direct mathematical status."""
    import portfolio_validation as validator
    from nicegui_app.services import analysis_intelligence as presenter
    if baseline:
        validator=load_baseline('portfolio_validation.py','phase2a_old_validator')
        presenter=load_baseline('nicegui_app/services/analysis_intelligence.py','phase2a_old_presenter')
        presenter.validate_financials=validator.validate_financials
    snapshot,metrics=synthetic_portfolio();results=[]
    for case in ('incorrect_values','missing_energy','correct'):
        payload=snapshot.payload
        if case=='incorrect_values':
            for row in payload['exposure']['direct_sector_exposure']:
                row['market_value']=150 if row['sector']=='Technology' else 50
                row['portfolio_weight_pct']=row['market_value']/2
        if case=='missing_energy':
            payload['exposure']['direct_sector_exposure']=[r for r in payload['exposure']['direct_sector_exposure'] if r['sector']!='Energy']
        captured=capture_snapshot(snapshot.inputs,payload,json.loads(snapshot.configuration_json))
        saved=dict(fingerprint=captured.fingerprint,material_fingerprint=captured.material_fingerprint,
            structured_result=response_template(captured.snapshot_id))
        report=validator.validate_financials(captured.inputs,payload)
        model=presenter.build_analysis_intelligence(captured,saved,metrics,{})
        results.append(dict(case=case,portfolio_value=payload['totals']['portfolio_value'],
            failures=[dict(section=f['section'],metric=f['metric'],expected=f['independently_calculated_value']) for f in report['findings'] if f['status']=='FAIL'],
            direct_status=model.sections['direct_sector'].status,allocation_status=model.sections['allocation_economic_exposure'].status))
    return results


if __name__=='__main__':
    print(json.dumps(reproduce('--baseline' in sys.argv),indent=2))
