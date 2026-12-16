"""Actual NiceGUI sale → outdated → manual success → warning removal checks.

Only use with the marked synthetic --mock-integrated-ai server. External
requests are blocked; no live credentials or financial records are involved.
"""
import argparse
import json
import re
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def run(url, output, restart_check=False):
    """Assert visible warning transitions in one browser page, without refresh."""
    if not url.startswith('http://127.0.0.1:') or ':8501' in url:
        raise ValueError('Isolated synthetic loopback server required')
    output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def analyze():
            page.get_by_role('button',name='Run AI Analysis',exact=False).click()
            expect(page.get_by_role('button',name='Run AI Analysis',exact=False)).to_be_enabled(timeout=30000)
        page.goto(url)
        page.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
        if restart_check:
            drawer('AI Analysis')
            expect(page.get_by_text('Analysis freshness: OUTDATED',exact=True).last).to_be_visible()
            expect(page.get_by_text('Synthetic integrated assessment; no live provider request.',exact=False).last).to_be_visible()
            expect(page.get_by_text('Complete AI request:',exact=False).last).to_be_visible()
            assert page.request.get(url+'/test-mode/ai-status.json').json()['count']==0
            assert not errors,errors
            print('Restart restored report, OUTDATED status and request diagnostics; zero provider requests')
            browser.close()
            return
        drawer('AI Analysis');analyze()
        warning=page.get_by_text('Portfolio information has changed since the last AI analysis.',exact=False).last
        expect(warning).not_to_be_visible()
        page.get_by_role('tab',name='Holdings',exact=True).click()
        page.get_by_role('button',name=re.compile('Sell JEPI$',re.I)).click()
        dialog=page.get_by_role('dialog')
        dialog.get_by_label('Shares sold',exact=True).fill('25')
        dialog.get_by_label('Sale price per share',exact=True).fill('58.50')
        dialog.get_by_role('checkbox',name='I confirm this sale.').click()
        dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click()
        expect(dialog).not_to_be_visible(timeout=15000)
        drawer('AI Analysis');expect(warning).to_be_visible()
        analyze();expect(warning).not_to_be_visible()
        expect(page.get_by_text('Complete AI request:',exact=False).last).to_be_visible()
        # Reversal is another structural change and restores the original fixture.
        drawer('Transactions')
        page.get_by_role('button',name=re.compile('Reverse JEPI sale$',re.I)).click()
        dialog=page.get_by_role('dialog')
        dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
        expect(dialog).not_to_be_visible(timeout=15000)
        drawer('AI Analysis');expect(warning).to_be_visible()
        assert page.request.post(url+'/test-mode/ai-fail-next').ok
        analyze();expect(warning).to_be_visible()
        expect(page.get_by_text('Synthetic integrated assessment; no live provider request.',exact=False).last).to_be_visible()
        page.screenshot(path=str(output/'stale-after-failure.png'),full_page=True)
        assert not errors,errors
        result={'sale_outdated':True,'success_removed_warning_immediately':True,
                'reversal_outdated':True,'failed_request_preserved_report_and_warning':True,
                'diagnostics_visible':True,'page_errors':errors,
                'mock_requests':page.request.get(url+'/test-mode/ai-status.json').json()['count']}
        (output/'results.json').write_text(json.dumps(result,indent=2))
        print(json.dumps(result))
        browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--restart-check',action='store_true')
    args=parser.parse_args();run(args.url,args.output,args.restart_check)
