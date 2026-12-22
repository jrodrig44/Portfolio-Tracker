"""Regenerate fictional presentation examples; compare committed pre-polish sizes."""
import json
from pathlib import Path
import subprocess
import time
from unittest.mock import patch
from tests.test_enhancement4_presentation import assessment
from portfolio_ai_presentation import build_view,export_markdown,TITLES


def main():
    results=[]
    files={11:'docs/AI_ENHANCEMENT_PHASE4_EXAMPLE.md',100:'docs/phase4-validation/synthetic-100-holdings.md'}
    with patch('httpx.get',side_effect=AssertionError('No HTTP')),patch('httpx.post',side_effect=AssertionError('No HTTP')):
        for count,path in files.items():
            before=len(subprocess.check_output(['git','show','HEAD:'+path]))
            result,calls=assessment(count);view=build_view(result.integrated_result,result.result_markdown)
            started=time.perf_counter();output=export_markdown(view);elapsed=time.perf_counter()-started
            for title in TITLES.values(): assert output.count('\n## '+title+'\n')==1
            assert len(view['holdings'])==count and 'holding:SYN'+str(count-1).zfill(2) in output
            assert '{&#x27;' not in output and "{'" not in output
            assert 'C:\\Users\\' not in output and 'C:/Users/' not in output
            Path(path).write_text(output,encoding='utf-8')
            if count==11: Path('docs/AI_ENHANCEMENT_PHASE4A_EXAMPLE.md').write_text(output,encoding='utf-8')
            results.append(dict(holdings=count,before_bytes=before,after_bytes=len(output.encode()),
                reduction_pct=round((before-len(output.encode()))/before*100,2),export_seconds=round(elapsed,6),
                sections=15,holding_coverage=count,mocked_provider_calls=len(calls),live_provider_calls=0))
    Path('docs/AI_ENHANCEMENT_PHASE4A_BENCHMARK.json').write_text(json.dumps(dict(note='Fictional offline fixtures; before sizes are committed Phase 4 exports. No live requests.',results=results),indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))

if __name__=='__main__':main()
