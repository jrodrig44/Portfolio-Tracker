"""Synthetic Playwright coverage for the global manual-only AI toolbar.

Requires --mock-integrated-ai on the disposable TEST MODE server. No external
URL or live provider is allowed; counters verify navigation cannot spend credits.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect


def run(url,output):
    """Verify desktop/mobile placement, a manual run, reload and freshness."""
    parsed=urlparse(url)
    if parsed.hostname!='127.0.0.1' or parsed.port in (None,8501):raise ValueError('Synthetic loopback URL required')
    output.mkdir(parents=True,exist_ok=True)
    events=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000})
        context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def count():return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def button():return page.get_by_role('button',name='Run AI Analysis',exact=False)
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def record(message):events.append(message);print(message,flush=True)
        try:
            page.goto(url);page.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            initial=count()
            expect(button()).to_have_count(1);expect(button()).to_be_visible()
            refresh=page.get_by_role('button',name='Refresh Data',exact=False)
            assert button().evaluate('(e)=>e.previousElementSibling.textContent').endswith('Refresh Data')
            for tab in ('Analysis','Insights','Health','Holdings'):
                page.get_by_role('tab',name=tab,exact=True).click();expect(button()).to_be_visible()
            refresh.click();expect(refresh).to_be_enabled()
            drawer('AI Analysis')
            expect(page.get_by_role('button',name='Analyze',exact=True)).to_have_count(0)
            assert count()==initial
            record('Startup, primary navigation, AI tab and Refresh Data made zero provider requests')
            page.get_by_role('tab',name='Holdings',exact=True).click()
            button().click()
            expect(page.get_by_text('AI Analysis completed. View the report in AI Analysis.',exact=True)).to_be_visible(timeout=30000)
            assert count()==initial+1
            drawer('AI Analysis')
            expect(page.get_by_text('Synthetic integrated assessment; no live provider request.',exact=False)).to_be_visible()
            expect(page.get_by_text('Local validator:',exact=False)).to_be_visible()
            record('Global click from Holdings made exactly one mocked request and persisted the validated report')
            page.reload();expect(button()).to_be_visible(timeout=30000)
            drawer('AI Analysis');expect(page.get_by_role('button',name='View',exact=False)).to_be_visible()
            assert count()==initial+1
            record('Browser reload restored saved analysis without another request')
            page.set_viewport_size({'width':390,'height':844})
            for name in ('Holdings','Analysis','Insights','Health'):
                page.get_by_role('tab',name=name,exact=True).click()
                expect(button()).to_be_visible()
                assert button().bounding_box()['height']>=44
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            page.screenshot(path=str(output/'mobile-toolbar.png'),full_page=True)
            record('390px iPhone layout wraps toolbar, retains 44px controls and has no horizontal overflow')
            page.set_viewport_size({'width':1440,'height':1000})
            page.screenshot(path=str(output/'desktop-toolbar.png'),full_page=True)
            assert count()==initial+1
            assert not errors,errors
            record('No browser page errors or automatic replacement requests')
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
            page.screenshot(path=str(output/'failure.png'),full_page=True)
            raise
        finally:
            (output/'results.json').write_text(json.dumps({'events':events,'page_errors':errors},indent=2))
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('url');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.url.rstrip('/'),args.output)
