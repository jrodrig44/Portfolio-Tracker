"""Repeatable synthetic loading, section preparation and complete export timings."""
import json
from pathlib import Path
import time
from unittest.mock import patch
from tests.test_enhancement4_presentation import assessment
from portfolio_ai_presentation import build_view,section_markdown,export_markdown,SECTIONS


def main():
    results=[]
    with patch('httpx.get',side_effect=AssertionError('No network')),patch('httpx.post',side_effect=AssertionError('No network')):
        for name,count,missing in [('eleven',11,False),('forty',40,False),('hundred',100,False),('incomplete',11,True)]:
            result,calls=assessment(count,missing)
            started=time.perf_counter();view=build_view(result.integrated_result,result.result_markdown);load=time.perf_counter()-started
            started=time.perf_counter();sections=[section_markdown(view,key) for key in SECTIONS];render=time.perf_counter()-started
            started=time.perf_counter();export=export_markdown(view);duration=time.perf_counter()-started
            results.append(dict(scenario=name,holdings=len(view['holdings']),sections=len(sections),load_seconds=round(load,6),
                all_section_preparation_seconds=round(render,6),export_seconds=round(duration,6),export_bytes=len(export.encode('utf-8')),
                snapshot_stress_scenarios=len(view['stress']),snapshot_projection_rows=len(view['projections']),
                mocked_provider_calls=len(calls),live_provider_calls=0))
            if count==11 and not missing: Path('docs/AI_ENHANCEMENT_PHASE4_EXAMPLE.md').write_text(export,encoding='utf-8')
        started=time.perf_counter();legacy=build_view({},'Fictional earlier saved assessment.');load=time.perf_counter()-started
        started=time.perf_counter();export=export_markdown(legacy);duration=time.perf_counter()-started
        results.append(dict(scenario='legacy',holdings='unavailable',sections='legacy fallback',load_seconds=round(load,6),export_seconds=round(duration,6),export_bytes=len(export.encode()),live_provider_calls=0))
    Path('docs/AI_ENHANCEMENT_PHASE4_BENCHMARK.json').write_text(json.dumps(dict(note='Offline synthetic data only. Section preparation is server-side text preparation, not browser paint. Normal fixtures include all stress scenarios, full projections and all sections.',results=results),indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))

if __name__=='__main__': main()
