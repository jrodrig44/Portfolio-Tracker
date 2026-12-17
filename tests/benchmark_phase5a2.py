"""Offline Phase 5A.2 full-request and historical revalidation benchmarks."""
import copy,json,subprocess,sys,time,types
from datetime import timedelta
from tests.benchmark_phase5a import benchmark
from tests.test_phase5a2_research import HistoricalComparisonTests
from tests.phase5a_fixtures import NOW
from financial_research import current_bundle,compact_research
from unittest.mock import patch


def run():
    """Compare the reviewed historical gate with today's gate on identical facts."""
    baseline=types.ModuleType('phase5a2_reviewed_financial_research');sys.modules[baseline.__name__]=baseline
    body=subprocess.run(['git','show','91fedcf4af6f724f579f27d26b8c5857ef95d76a:financial_research.py'],check=True,capture_output=True,text=True).stdout
    exec(compile(body,'<reviewed Phase 5A.1 financial_research>','exec'),baseline.__dict__)
    cases=[]
    for name in ('old_consistent','old_conflicting','invalid_historical','expired'):
        original=HistoricalComparisonTests.bundle(None,right='4.20' if name=='old_conflicting' else '4.205')
        if name=='old_conflicting':
            original['comparisons'][0]['status']='Conflicting'
            for f in original['facts']: f['status']='Conflicting'
        if name=='invalid_historical': original['facts'][1]['value']='-4.20'
        now=NOW+timedelta(days=2) if name=='expired' else NOW
        measurements=[]
        for label,function in (('5A.1',baseline.current_bundle),('5A.2',current_bundle)):
            started=time.perf_counter()
            for _ in range(100): view=function(original,now)
            elapsed=time.perf_counter()-started
            with patch('financial_research.utc_now',return_value=now): payload=baseline.compact_research(view,now) if label=='5A.1' else compact_research(view,now)
            chars=len(json.dumps(payload))
            measurements.append(dict(policy=label,revalidations=100,validation_seconds=round(elapsed,6),public_retrievals=0,paid_ai_requests=0,
                valid_evidence_count=sum(f['status'] in ('Verified','Conflicting') for f in view['facts']),
                rejected_evidence_count=sum(f['status'] not in ('Verified','Conflicting') for f in view['facts']),
                recomputed_comparisons=view.get('recomputed_comparison_count',0),outcome=view['outcome'],
                comparison_statuses=[c['status'] for c in view['comparisons']],historical_candidate_survived=any(c.get('correction_candidate') for c in view['comparisons']),
                compact_ai_chars=chars,estimated_compact_tokens=(chars+3)//4,cache_hit_rate=None))
        cases.append(dict(scenario=name,measurements=measurements))
    return dict(baseline='91fedcf4af6f724f579f27d26b8c5857ef95d76a',historical_revalidation=cases,full_request_scenarios=benchmark())


if __name__=='__main__':print(json.dumps(run(),indent=2))
