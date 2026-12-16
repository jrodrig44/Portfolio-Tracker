"""Phase 3A actual UI checks: structured explanations, legacy filtering and safe exports."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect


def run(url, output, restart=False):
    """Exercise shared manual execution, persistence, invalidation and mobile UI."""
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port in (None,8501):
        raise ValueError('Synthetic loopback test server required')
    output.mkdir(parents=True,exist_ok=True)
    events=[]; errors=[]; console=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:console.append(m.text) if m.type=='error' else None)
        def record(value): events.append(value);print(value,flush=True)
        def count(): return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def insights(): page.get_by_role('tab',name='Insights',exact=True).click()
        def visible(value): return page.get_by_text(value,exact=False).filter(visible=True).last
        def button(): return page.get_by_role('button',name='Run AI Analysis',exact=False)
        def analyze():
            button().click();expect(button()).to_be_disabled(timeout=10000)
            expect(button()).to_be_enabled(timeout=30000)
        def open_sections():
            for name in ('Yield and income observations','Fund look-through and completeness'):
                label=page.get_by_text(name,exact=True).filter(visible=True).last
                expansion=label.locator('xpath=ancestor::*[contains(@class,"q-expansion-item")][1]')
                if 'q-expansion-item--expanded' not in (expansion.get_attribute('class') or ''): label.click()
        try:
            page.goto(url);visible('Loaded 2 holding records').wait_for(timeout=30000)
            initial=count();insights();open_sections()
            expect(visible('Math: Verified')).to_be_visible(timeout=15000)
            assert button().count()==1
            assert button().evaluate('(e)=>e.previousElementSibling.textContent').endswith('Refresh Data')
            if restart:
                expect(visible('price changes therefore affect')).to_be_visible(timeout=15000)
                expect(visible('Assessment: OUTDATED')).to_be_visible()
                assert count()==0
                record('Restart restored saved Insights, outdated association and current verification without requests')
                return
            assert count()==initial
            page.get_by_role('button',name='Refresh Data',exact=False).click()
            expect(button()).to_be_enabled(timeout=30000)
            assert count()==initial
            record('Startup, Insights navigation and Refresh Data made zero provider requests; single button adjacent')
            observer=browser.new_page(viewport={'width':1440,'height':1000})
            observer.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
            observer.goto(url);observer.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            observer.get_by_role('tab',name='Insights',exact=True).click()
            insights();expect(visible('Portfolio Insights')).to_be_visible(timeout=15000)
            analyze();assert count()==initial+1
            for prefix in ('price changes therefore affect','A distribution reduction could therefore affect income disproportionately','Information availability does not imply'):
                expect(visible(prefix)).to_be_visible(timeout=30000)
            expect(observer.get_by_text('price changes therefore affect',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
            observer.close()
            page.get_by_role('tab',name='Analysis',exact=True).click()
            expect(visible('Synthetic allocation review:')).to_be_visible(timeout=15000)
            assert count()==initial+1
            insights();open_sections()
            expect(visible('Underlying security overlap: Insufficient evidence')).to_be_visible()
            record('One fake provider request updated Analysis and all three Insights sections; second session refreshed read-only')
            assert 'JEPI has cut its dividend' not in page.locator('body').inner_text()
            expect(visible('Unsupported Insights finding withheld')).to_be_visible()
            record('Useful evidence-backed explanations survived a fabricated dividend-cut type and fabricated uncertainty prose')
            assert page.request.post(url+'/test-mode/legacy-insights').ok
            page.reload();visible('Loaded 2 holding records').wait_for(timeout=30000)
            insights();open_sections()
            assert 'JEPI has cut its dividend' not in page.locator('body').inner_text()
            drawer('AI Analysis')
            with page.expect_download() as download:
                page.get_by_role('button',name='Download Markdown',exact=False).click()
            exported=download.value
            exported.save_as(str(output/'safe-ai-analysis.md'))
            assert 'JEPI has cut its dividend' not in (output/'safe-ai-analysis.md').read_text(encoding='utf-8')
            assert count()==initial+1
            page.get_by_role('tab',name='Holdings',exact=True).click()
            with page.expect_download() as download:
                page.get_by_role('button',name='Structured data',exact=False).click()
            download.value.save_as(str(output/'portfolio.json'))
            json.loads((output/'portfolio.json').read_text(encoding='utf-8'))
            with page.expect_download() as download:
                page.get_by_role('button',name='Portfolio report',exact=False).click()
            download.value.save_as(str(output/'portfolio.md'))
            record('Legacy fabricated narrative withheld in UI and AI Markdown download; current JSON and Markdown portfolio exports succeeded without AI')
            insights();open_sections();analyze();assert count()==initial+2
            initial+=1  # Explicit restoration run is separate from the first single-request assertion.
            expect(visible('price changes therefore affect')).to_be_visible(timeout=30000)
            page.screenshot(path=str(output/'desktop.png'),full_page=True)
            page.get_by_role('tab',name='Holdings',exact=True).click()
            page.get_by_role('button',name=re.compile('Sell JEPI$')).click()
            dialog=page.get_by_role('dialog')
            dialog.get_by_label('Shares sold',exact=True).fill('25')
            dialog.get_by_label('Sale price per share',exact=True).fill('58.50')
            dialog.get_by_role('checkbox',name='I confirm this sale.').click()
            dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000)
            insights();open_sections()
            expect(visible('Assessment: OUTDATED')).to_be_visible(timeout=15000)
            expect(visible('Math: Verified')).to_be_visible()
            assert count()==initial+1
            record('Partial sale invalidated saved Insights while current mathematics stayed Verified; no automatic request')
            page.request.post(url+'/test-mode/ai-fail-next')
            analyze();assert count()==initial+2
            expect(visible('price changes therefore affect')).to_be_visible()
            expect(visible('Assessment: OUTDATED')).to_be_visible()
            record('Failed manual attempt preserved the previous successful Insights')
            drawer('Transactions')
            page.get_by_role('button',name=re.compile('Reverse JEPI sale$',re.I)).click()
            dialog=page.get_by_role('dialog')
            dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000)
            insights();open_sections()
            expect(visible('Assessment: OUTDATED')).to_be_visible(timeout=15000)
            for mode in ('Light','Dark'):
                page.get_by_role('button',name='System status and settings',exact=True).click()
                page.get_by_role('button',name=mode,exact=True).click()
                insights();open_sections()
                expect(visible('A distribution reduction could therefore affect income disproportionately')).to_be_visible()
            page.set_viewport_size({'width':390,'height':844})
            expect(button()).to_be_visible()
            assert button().bounding_box()['height']>=44
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            expect(visible('Information availability does not imply')).to_be_visible()
            page.screenshot(path=str(output/'mobile.png'),full_page=True)
            assert count()==initial+2
            assert not errors,errors
            record('Reversal, light/dark themes and mobile passed; no horizontal page overflow or extra requests')
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
            page.screenshot(path=str(output/'failure.png'),full_page=True)
            raise
        finally:
            (output/('restart.json' if restart else 'results.json')).write_text(json.dumps(dict(events=events,page_errors=errors,console_errors=console),indent=2),encoding='utf-8')
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('url');parser.add_argument('--output',type=Path,required=True);parser.add_argument('--restart',action='store_true')
    args=parser.parse_args();run(args.url.rstrip('/'),args.output,args.restart)
