"""Offline before/after financial validation benchmark and defect reproduction."""
import importlib.util,json,subprocess,sys,time,types
from pathlib import Path
from decimal import Decimal
from tests.phase5a_fixtures import NOW,row,source
import research_evidence as corrected
from research_policy import METRICS

BASELINE='d9061267d98c2c8b4def54e097b133918cf5f967'
old=types.ModuleType('phase5a_original_evidence');sys.modules[old.__name__]=old
body=subprocess.run(['git','show',BASELINE+':research_evidence.py'],capture_output=True,check=True,text=True).stdout
exec(compile(body,'<reviewed Phase 5A evidence>','exec'),old.__dict__)
spec=source(metrics=tuple(METRICS));request=corrected.ResearchRequest('AA','stock','ISIN:TEST-AA','Common')
inputs=[dict(value='-4.20'),dict(metric='volatility',value='-10',unit='percentage_points',measurement='historical'),dict(measurement='historical_growth')]
def verify(module,changes):
    """Capture explicit rejection as well as retained unsupported evidence."""
    try: return module.verify_row(row(**changes),request,spec,'https://issuer.example/AA.json','fixture',NOW)
    except ValueError: return None
reproductions=[]
for changes in inputs:
    a=verify(old,changes);b=verify(old,{**changes,'value':'-5' if changes.get('value','').startswith('-') else '5'})
    c=verify(corrected,changes)
    reproductions.append(dict(input=changes,original_status=a.status,original_candidate=old.compare(a,b)['correction_candidate'],corrected_status=c.status if c else 'Rejected'))
measurements=[]
for module in (old,corrected):
    start=time.perf_counter();accepted=0;rejected=0
    for _ in range(500):
        for changes in ({},*inputs):
            fact=verify(module,changes)
            if fact and fact.status=='Verified': accepted+=1
            else: rejected+=1
    measurements.append(dict(policy='5A' if module is old else '5A.1',records=2000,seconds=round(time.perf_counter()-start,6),accepted=accepted,rejected=rejected,external_requests=0,paid_requests=0))
# Invalid/conflicting payloads exercise the complete unchanged single-request
# contract, not just a small JSON evidence excerpt.
import tempfile
from unittest.mock import patch
from dataclasses import replace
from tests.reproduce_phase2a import synthetic_portfolio
from tests.phase5a_fixtures import FakeRetriever
from tests.benchmark_phase5a import measure
from research_store import ResearchStore
from financial_research import ResearchCollector
from portfolio_validation import validate_financials
import portfolio_ai,portfolio_ai_response
scenarios=[]
for name in ('invalid_evidence','conflicting_evidence'):
    snapshot,_=synthetic_portfolio();validation=validate_financials(snapshot.inputs,snapshot.payload)
    first=source();specs=[first]
    records={'https://issuer.example/'+ticker+'.json':{'records':[row(ticker=ticker,value='-4.20' if name=='invalid_evidence' and ticker=='AA' else '4.20')]} for ticker in ('AA','BB')}
    if name=='conflicting_evidence':
        specs.append(replace(first,source_id='second',url_template='https://other.example/{ticker}.json'))
        records.update({'https://other.example/'+ticker+'.json':{'records':[row(ticker=ticker,value='4.21')]} for ticker in ('AA','BB')})
    with tempfile.TemporaryDirectory() as folder:
        collector=ResearchCollector(ResearchStore(Path(folder)/'evidence.sqlite'),specs,enabled=True,retriever=FakeRetriever(records),now_factory=lambda:NOW)
        bundle=collector.collect(snapshot)
        with patch('research_evidence.utc_now',lambda:NOW),patch('financial_research.utc_now',lambda:NOW):
            measured=measure(portfolio_ai,portfolio_ai_response,snapshot,snapshot.payload,validation,bundle)
        scenarios.append(dict(scenario=name,**measured,validation_seconds=bundle['elapsed_seconds'],external_retrievals=bundle['external_requests'],
                              valid_evidence_retained=sum(f['status'] in ('Verified','Conflicting') for f in bundle['facts']),invalid_evidence_rejected=sum(Decimal(r['value'])<0 for doc in records.values() for r in doc['records']),source_failure_events=len(bundle['failures']),correction_candidates=len(bundle['correction_candidates'])))
print(json.dumps(dict(baseline=BASELINE,reproductions=reproductions,validation_benchmark=measurements,additional_scenarios=scenarios),indent=2))
