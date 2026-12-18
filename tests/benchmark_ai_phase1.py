"""Offline synthetic context benchmarks; no credentials, DB defaults or network."""
import copy
import json
import time
from datetime import timedelta
from types import SimpleNamespace
from portfolio_ai import run_ai_analysis
from portfolio_snapshot import capture_snapshot
from portfolio_ai_response import response_template
from portfolio_validation import validate_financials
from tests.test_ai_phase1_enrichment import Phase1ContextTests, NOW


def main():
    fixture=Phase1ContextTests();fixture.setUp()
    results=[]
    try:
        for name,count,history,research in [('eleven_holdings',11,3,0),('forty_holdings',40,3,0),('large_history',11,2000,0),('research_heavy',40,3,40),('critical_oversize',600,3,0)]:
            payload=fixture.payload()
            payload['holdings']=[dict(payload['holdings'][1],ticker='SYN'+str(i),company_name=('A'*600 if count==600 else 'Synthetic issuer '+str(i))) for i in range(count)]
            payload['historical']['records']=[dict(history_date=(NOW-timedelta(days=history-i)).date().isoformat(),portfolio_value=1000+i) for i in range(history)]
            payload['supplemental_investment_intelligence']=[dict(ticker='SYN'+str(i),source_type='persisted_supplemental_research',enrolled=True,last_success_at=(NOW-timedelta(days=1)).isoformat(),research_summary='Synthetic cached commentary. '*50) for i in range(research)]
            snapshot=capture_snapshot(payload['holdings'],payload,{'model':'mock'})
            calls=[]
            def factory(**kw):
                def chat(**request):
                    calls.append(request)
                    return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)),model='mock')
                return SimpleNamespace(chat_with_ai=chat)
            started=time.perf_counter()
            state=run_ai_analysis(payload,'Comprehensive Portfolio Review','mock','',snapshot=snapshot,validation=validate_financials(snapshot.inputs,payload),client_factory=factory)
            results.append(dict(scenario=name,holdings=count,provider_attempts=len(calls),paid_requests=0,
                local_mock_seconds=round(time.perf_counter()-started,3),rejected=bool(state.error_message),
                diagnostics=copy.deepcopy(state.context_diagnostics)))
    finally:fixture.doCleanups()
    print(json.dumps(dict(note='Synthetic mocked runs only. Tokens are character estimates, not credits. Timing excludes real provider/network latency.',results=results),indent=2))


if __name__=='__main__':main()
