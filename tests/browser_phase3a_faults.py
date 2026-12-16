"""Inspect actual Insights discrepancy rendering using isolated output faults."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect


def run(url, output):
    """Verify failure visibility and partial coverage without any AI request."""
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port in (None,8501):
        raise ValueError('Synthetic loopback server required')
    output.mkdir(parents=True,exist_ok=True)
    events=[];errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda e:errors.append(str(e)))
        def scenario(mode):
            assert page.request.post(url+'/test-mode/sector-scenario/'+mode).ok
            page.goto(url)
            page.get_by_text('Loaded 3 holding records',exact=False).wait_for(timeout=30000)
            page.get_by_role('tab',name='Insights',exact=True).click()
        def text(value): return page.get_by_text(value,exact=False).filter(visible=True).last
        try:
            scenario('correct')
            expect(text('Math: Verified')).to_be_visible(timeout=15000)
            expect(text('Fund look-through coverage: 80.00% (Partial)')).to_be_visible()
            expect(text('Eligible fund value with information: 100.00%')).to_be_visible()
            expect(text('Portfolio value with fund information: 50.00%')).to_be_visible()
            expect(text('Unresolved fund exposure: $200.00')).to_be_visible()
            events.append('Verified independent math with 80% underlying / 100% fund-information / 50% portfolio-information coverage and $200 residual')
            scenario('wrong')
            expect(text('Math: Calculation discrepancy')).to_be_visible(timeout=15000)
            expect(text('Calculation discrepancy — Technology:')).to_be_visible()
            page.screenshot(path=str(output/'wrong-sector.png'),full_page=True)
            events.append('Incorrect sector dollars and percentages visible in Insights without AI')
            scenario('missing')
            expect(text('Calculation discrepancy — Energy: Missing versus independent 500.0.')).to_be_visible(timeout=15000)
            expect(text('Unaccounted exposure: $500.00')).to_be_visible()
            events.append('Missing category remained a visible financial failure despite incomplete fund coverage')
            scenario('correct')
            expect(text('Math: Verified')).to_be_visible(timeout=15000)
            page.get_by_role('tab',name='Holdings',exact=True).click()
            cell=page.locator('.ag-center-cols-container [row-index="0"] [col-id="shares"]')
            cell.dblclick()
            editor=page.locator('.ag-cell-inline-editing input')
            editor.fill('6');editor.press('Enter')
            page.get_by_role('button',name='Save Holdings',exact=False).click()
            expect(page.get_by_text('Holdings saved:',exact=False).filter(visible=True).last).to_be_visible(timeout=20000)
            page.get_by_role('tab',name='Insights',exact=True).click()
            expect(text('Portfolio value with fund information: 47.62%')).to_be_visible(timeout=20000)
            expect(text('Math: Verified')).to_be_visible()
            events.append('Actual Holdings grid edit and Save recalculated Insights coverage using the new $2100 portfolio denominator without AI')
            page.get_by_role('tab',name='Health',exact=True).click()
            expect(page.get_by_text('Portfolio Health',exact=True)).to_be_visible(timeout=15000)
            page.get_by_role('tab',name='Holdings',exact=True).click()
            cell=page.locator('.ag-center-cols-container [row-index="0"] [col-id="shares"]')
            cell.dblclick();editor=page.locator('.ag-cell-inline-editing input');editor.fill('5');editor.press('Enter')
            page.get_by_role('button',name='Save Holdings',exact=False).click()
            expect(page.get_by_text('Holdings saved:',exact=False).filter(visible=True).last).to_be_visible(timeout=20000)
            assert page.request.get(url+'/test-mode/ai-status.json').json()['count']==0
            assert not errors,errors
        finally:
            (output/'faults.json').write_text(json.dumps(dict(events=events,page_errors=errors),indent=2),encoding='utf-8')
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.url.rstrip('/'),args.output)
