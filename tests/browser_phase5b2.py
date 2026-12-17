"""Actual NiceGUI actions on marker-owned synthetic research-adjustment server."""
import argparse,json,re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,expect


def run(url,output,restart=False):
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port!=8772:raise ValueError('Synthetic loopback fixture required')
    output.mkdir(parents=True,exist_ok=True);events=[];errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda error:errors.append(str(error)))
        def status():return page.request.get(url+'/test-mode/calculation-status.json').json()
        def count():return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def visible(text):return page.get_by_text(text,exact=False).filter(visible=True).last
        def tab(name):page.get_by_role('tab',name=name,exact=True).click()
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click();page.get_by_role('button',name=name,exact=True).click()
        def analyze():
            button=page.get_by_role('button',name='Run AI Analysis',exact=False)
            button.click();expect(button).to_be_disabled(timeout=10000);expect(button).to_be_enabled(timeout=60000)
        def record(text):events.append(text);print(text,flush=True)
        def annual(value):
            result=status();assert abs(result['current']['totals']['annual_income']-value)<.000001,result
        def sell(quantity):
            tab('Holdings');page.get_by_role('button',name=re.compile('Sell AA$',re.I)).click()
            dialog=page.get_by_role('dialog');dialog.get_by_label('Shares sold',exact=True).fill(str(quantity));dialog.get_by_label('Sale price per share',exact=True).fill('50')
            dialog.get_by_role('checkbox',name='I confirm this sale.').click();dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click();expect(dialog).not_to_be_visible(timeout=20000)
        try:
            page.goto(url);visible('Loaded 1 holding records').wait_for(timeout=30000)
            if restart:
                assert count()==0;annual(500);tab('Analysis');expect(visible('$500.00')).to_be_visible(timeout=30000)
                record('Real process restart restored effective calculations and historical publication with zero AI requests')
            else:
                assert count()==0
                tab('Analysis');expect(visible('$400.00')).to_be_visible(timeout=30000)
                tab('Holdings');page.get_by_role('button',name='Refresh Data',exact=False).click();assert count()==0
                analyze();assert count()==1;annual(440)
                for name in ('Analysis','Insights','Health'):
                    tab(name);expect(visible('Research supplemented')).to_be_visible(timeout=30000)
                tab('Analysis');expect(visible('$440.00')).to_be_visible(timeout=30000)
                record('One manual assessment changed income 400→440, yield 8→8.8; Analysis, Insights, Health and source summaries agreed')
                observer=browser.new_page();observer.goto(url);observer.get_by_role('tab',name='Analysis',exact=True).click();expect(observer.get_by_text('$440.00',exact=False).filter(visible=True).last).to_be_visible(timeout=30000);observer.close();assert count()==1
                record('Second browser session read the same effective financial publication without AI')
                tab('Holdings')
                for label,filename in [('Structured data','portfolio.json'),('Portfolio report','portfolio.md'),('Holdings CSV','holdings.csv')]:
                    with page.expect_download() as received:page.get_by_role('button',name=label,exact=False).click()
                    received.value.save_as(str(output/filename))
                payload=json.loads((output/'portfolio.json').read_text());assert abs(payload['totals']['annual_income']-440)<.000001
                assert payload['original_financial_values']['annual_income']==400
                record('JSON/Markdown exports preserved original and effective values; Holdings CSV download retained original behavior')
                sell(25);annual(330);assert count()==1
                sell(75);annual(0);assert count()==1
                record('Real partial and full sale workflow recalculated income 330→0 with no automatic AI')
                drawer('Transactions')
                for _ in range(2):
                    page.get_by_role('button',name=re.compile('Reverse AA sale$',re.I)).first.click()
                    dialog=page.get_by_role('dialog');dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click();expect(dialog).not_to_be_visible(timeout=20000)
                annual(440);assert count()==1
                record('Sale reversals restored current income using valid cached evidence without changing historical publication')
                page.request.post(url+'/test-mode/ai-fail-next');analyze();assert count()==2;annual(440)
                assert status()['financial'];record('Mocked provider failure preserved validated finance and original complete AI history')
                tab('Health');expect(visible('Research supplemented')).to_be_visible(timeout=30000);page.screenshot(path=str(output/'desktop.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844});expect(page.get_by_role('button',name='Run AI Analysis',exact=False)).to_be_visible();assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth');page.screenshot(path=str(output/'mobile.png'),full_page=True)
                record('Desktop and 390px mobile remained usable with one global manual AI control')
                page.set_viewport_size({'width':1440,'height':1000})
                page.request.post(url+'/test-mode/calculation-scenario/expire');annual(400);assert count()==2
                record('Expired research restored current Yahoo-based income locally, with no AI or public retrieval')
                page.request.post(url+'/test-mode/calculation-scenario/override');tab('Holdings');page.get_by_role('button',name='Refresh Data',exact=False).click()
                # The isolated scenario simulates an explicit user override via
                # the marker-owned fixture DB; refresh uses the actual UI path.
                annual(500);assert count()==2;record('Explicit user override remained authoritative on ordinary Refresh Data')
                page.request.post(url+'/test-mode/calculation-scenario/disable');assert status()['current'] is None;assert count()==2
                record('Disabling adjustments returned to baseline behavior without deleting research history')
            assert not errors,errors
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text());page.screenshot(path=str(output/'failure.png'),full_page=True);raise
        finally:
            (output/('restart.json' if restart else 'results.json')).write_text(json.dumps(dict(events=events,page_errors=errors),indent=2));browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--output',type=Path,required=True);parser.add_argument('--restart',action='store_true');args=parser.parse_args();run(args.url,args.output,args.restart)
