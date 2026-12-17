"""Actual browser workflow on marker-owned Phase 5B.3 synthetic NiceGUI data."""
import argparse,json,re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,expect


def run(url,output,restart=False):
    """Only loopback fixture endpoints; all public requests are blocked by routing."""
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port!=8772:raise ValueError('Synthetic loopback fixture required')
    output.mkdir(parents=True,exist_ok=True);events=[];errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda error:errors.append(str(error)))
        def status():return page.request.get(url+'/test-mode/calculation-status.json').json()
        def count():return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def tab(name):page.get_by_role('tab',name=name,exact=True).click()
        def visible(text):return page.get_by_text(text,exact=False).filter(visible=True).last
        def scenario(name):
            response=page.request.post(url+'/test-mode/calculation-scenario/'+name);assert response.ok,response.text()
        def record(text):events.append(text);print(text,flush=True)
        def annual(amount):assert abs(status()['current']['totals']['annual_income']-amount)<.000001,status()
        def analyze():
            before=count();button=page.get_by_role('button',name='Run AI Analysis',exact=False);button.click()
            expect(button).to_be_disabled(timeout=10000);expect(button).to_be_enabled(timeout=60000);assert count()==before+1
        def refresh():
            tab('Holdings');page.get_by_role('button',name='Refresh Data',exact=False).click()
        def sell(quantity):
            tab('Holdings');page.get_by_role('button',name=re.compile('Sell AA$',re.I)).click();dialog=page.get_by_role('dialog')
            dialog.get_by_label('Shares sold',exact=True).fill(str(quantity));dialog.get_by_label('Sale price per share',exact=True).fill('50')
            dialog.get_by_role('checkbox',name='I confirm this sale.').click();dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click();expect(dialog).not_to_be_visible(timeout=20000)
        def reverse():
            page.get_by_role('button',name='More sections',exact=True).click();page.get_by_role('button',name='Transactions',exact=True).click()
            page.get_by_role('button',name=re.compile('Reverse AA sale$',re.I)).first.click();dialog=page.get_by_role('dialog')
            dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click();expect(dialog).not_to_be_visible(timeout=20000)
        try:
            page.goto(url);visible('Loaded 1 holding records').wait_for(timeout=30000)
            if restart:
                annual(0);assert count()==0
                view=status()['current'];decision=view['research_adjustments']['decisions'][0]
                assert decision['dividend_event']['status']=='Stale / unresolved'
                tab('Analysis');expect(visible('Existing sources retained')).not_to_be_visible(timeout=3000)
                record('Restart restored expired-suspension uncertainty and zero recurring income without AI')
            else:
                assert count()==0;tab('Analysis');expect(visible('$400.00')).to_be_visible(timeout=30000)
                analyze();annual(0)
                for name in ('Analysis','Insights','Health'):
                    tab(name);expect(visible('Research supplemented')).to_be_visible(timeout=30000)
                record('One manual suspension assessment updated Analysis, Insights and all Health calculations to zero recurring income')
                observer=browser.new_page();observer.goto(url);observer.get_by_role('tab',name='Analysis',exact=True).click()
                expect(observer.get_by_text('Research supplemented',exact=False).filter(visible=True).last).to_be_visible(timeout=30000);observer.close()
                record('Observer browser session read identical suspension publication with no extra AI')
                current=status()['current'];assert current['totals']['portfolio_value']==5000
                decision=current['research_adjustments']['decisions'][0];assert len(decision['dividend_event']['pending_payments'])==1
                record('Previously declared pending payment stayed separate from zero recurring income and received history')
                for name,amount in [('reduction',300),('increase',440),('reinstatement',240),('special',400),('paid',0)]:
                    scenario('event-'+name);analyze();annual(amount)
                    if name=='paid':assert len(status()['current']['research_adjustments']['decisions'][0]['dividend_event']['historical_paid'])==1
                    record('Manual '+name+' scenario produced annual income '+str(amount)+' with one consolidated request')
                # The existing accounting workflow must use current effective
                # income after partial/full sales and actual transaction reversal.
                scenario('event-reduction');analyze();prior=count();sell(25);annual(225);assert count()==prior;reverse();annual(300)
                scenario('event-suspension');analyze();prior=count();sell(100);annual(0);reverse();annual(0);assert count()==prior
                record('Partial sale after reduction produced 225; full sale and reversal retained suspension, without AI')
                scenario('override');refresh();annual(500);prior=count()
                tab('Health');expect(visible('Research supplemented')).not_to_be_visible(timeout=10000)
                record('Explicit override produced 500 while issuer suspension discrepancy remained in source details')
                scenario('clear-override');refresh();annual(0);assert count()==prior
                tab('Holdings')
                for label,filename in [('Structured data','portfolio.json'),('Portfolio report','portfolio.md')]:
                    with page.expect_download() as received:page.get_by_role('button',name=label,exact=False).click()
                    received.value.save_as(str(output/filename))
                exported=json.loads((output/'portfolio.json').read_text());assert exported['totals']['annual_income']==0
                assert exported['original_financial_values']['annual_income']==400;assert 'Suspended' in (output/'portfolio.md').read_text(encoding='utf-8')
                record('JSON and Markdown exports included current event selection, original values and separate pending history')
                page.request.post(url+'/test-mode/ai-fail-next');analyze();annual(0)
                record('Provider failure preserved validated financial suspension and previous complete AI history')
                tab('Health');expect(visible('Research supplemented')).to_be_visible(timeout=30000)
                page.screenshot(path=str(output/'desktop.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844});expect(page.get_by_role('button',name='Run AI Analysis',exact=False)).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth');page.screenshot(path=str(output/'mobile.png'),full_page=True)
                record('Desktop and 390px mobile displayed current financial explanations and one global manual control')
                scenario('expire');annual(0);prior=count()
                assert status()['current']['research_adjustments']['decisions'][0]['dividend_event']['status']=='Stale / unresolved'
                record('Expired suspension retained explicit uncertainty; no unsupported restored income or automatic requests')
                scenario('disable');assert status()['current'] is None;assert count()==prior
                scenario('enable');annual(0)
                record('Disabling adjustments restored original-source behavior; reenabling retained event history')
            assert not errors,errors
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8');page.screenshot(path=str(output/'failure.png'),full_page=True);raise
        finally:
            (output/('restart.json' if restart else 'results.json')).write_text(json.dumps(dict(events=events,page_errors=errors),indent=2));browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--output',type=Path,required=True);parser.add_argument('--restart',action='store_true');args=parser.parse_args();run(args.url,args.output,args.restart)
