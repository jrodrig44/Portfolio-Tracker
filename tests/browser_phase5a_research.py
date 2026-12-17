"""Actual Chromium tests of Phase 5A using marked temporary mock-only servers."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,expect


def run(url,output,restart=False):
    """Source scenarios cannot change authoritative prices, holdings or scores."""
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port in (None,8501): raise ValueError('Synthetic loopback server required')
    output.mkdir(parents=True,exist_ok=True);events=[];errors=[];console=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:console.append(m.text) if m.type=='error' else None)
        def record(text): events.append(text);print(text,flush=True)
        def visible(text): return page.get_by_text(text,exact=False).filter(visible=True).last
        def tab(name): page.get_by_role('tab',name=name,exact=True).click()
        def count(): return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def research(): return page.request.get(url+'/test-mode/research-status.json').json()
        def button(): return page.get_by_role('button',name='Run AI Analysis',exact=False)
        def analyze():
            button().click();expect(button()).to_be_disabled(timeout=10000);expect(button()).to_be_enabled(timeout=30000)
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click();page.get_by_role('button',name=name,exact=True).click()
        def health_score():
            tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=20000)
            card=page.get_by_text('Overall health score',exact=True).locator('xpath=ancestor::*[contains(@class,"q-card")][1]')
            return re.search(r'\d+(?:\.\d+)?/100',card.inner_text()).group(0)
        try:
            page.goto(url);visible('Loaded 2 holding records').wait_for(timeout=30000)
            initial=count();assert button().count()==1
            assert button().evaluate('(e)=>e.previousElementSibling.textContent').endswith('Refresh Data')
            if restart:
                expect(visible('Public-source research: Conflicting information detected')).to_be_visible(timeout=20000)
                health_score();assert initial==0 and research()['public_requests']==0
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                record('Fresh process restored research conflict/source history without public or provider requests; mobile remained usable')
                return
            assert initial==0 and research()['public_requests']==0
            before=health_score()
            page.get_by_role('button',name='Refresh Data',exact=False).click()
            assert count()==0
            observer=browser.new_page(viewport={'width':1440,'height':1000})
            observer.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
            observer.goto(url);observer.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            button().click();expect(button()).to_be_disabled(timeout=10000)
            # The existing process-wide admission spans public retrieval too.
            observer.get_by_role('button',name='Run AI Analysis',exact=False).click()
            expect(button()).to_be_enabled(timeout=30000)
            expect(visible('Public-source research: Research completed')).to_be_visible(timeout=20000)
            assert count()==1 and research()['research']['external_requests']==2
            expect(observer.get_by_text('Public-source research: Research completed',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
            observer.close()
            record('Startup/navigation/Refresh Data made no research or AI calls; one global run completed simulated public research; concurrent duplicate was refused; second session refreshed read-only')
            assert health_score()==before
            analyze();assert count()==2
            expect(visible('Verified cached evidence used')).to_be_visible(timeout=15000)
            assert research()['research']['external_requests']==0
            record('Second deliberate run reused verified cached public evidence with one provider request and zero public retrievals')
            for scenario in ('partial','failed','conflict'):
                assert page.request.post(url+'/test-mode/research-scenario/'+scenario).ok
                analyze();assert health_score()==before
                if scenario=='partial': expect(visible('Research partially completed')).to_be_visible()
                if scenario=='failed': expect(visible('sources unavailable')).to_be_visible()
                if scenario=='conflict': expect(visible('Conflicting information detected')).to_be_visible()
            assert count()==5
            record('Partial refresh, unavailable sources and verified source conflicts were visible; current Health score and financial calculations remained unchanged')
            page.request.post(url+'/test-mode/ai-fail-next');analyze();assert count()==6
            expect(visible('Conflicting information detected')).to_be_visible()
            record('Provider failure preserved the prior successful assessment and research evidence')
            tab('Holdings')
            for label,name in [('Structured data','portfolio.json'),('Portfolio report','portfolio.md')]:
                with page.expect_download() as received: page.get_by_role('button',name=label,exact=False).click()
                received.value.save_as(str(output/name))
            payload=json.loads((output/'portfolio.json').read_text(encoding='utf-8'))
            assert payload['totals']['portfolio_value']==8850
            drawer('AI Analysis')
            with page.expect_download() as received: page.get_by_role('button',name='Download Markdown',exact=False).click()
            received.value.save_as(str(output/'ai-research.md'))
            assert '## Public-source research' in (output/'ai-research.md').read_text(encoding='utf-8')
            record('Existing JSON/Markdown portfolio exports and research-associated AI Markdown remained functional')
            tab('Health');page.screenshot(path=str(output/'desktop.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            expect(button()).to_be_visible();assert button().bounding_box()['height']>=44
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            page.screenshot(path=str(output/'mobile.png'),full_page=True)
            record('Desktop and 390px mobile retained one 44px global AI control and no horizontal overflow')
            page.set_viewport_size({'width':1440,'height':1000});tab('Holdings')
            page.get_by_role('button',name=re.compile('Sell JEPI$',re.I)).click()
            dialog=page.get_by_role('dialog');dialog.get_by_label('Shares sold',exact=True).fill('25')
            dialog.get_by_label('Sale price per share',exact=True).fill('58.50')
            dialog.get_by_role('checkbox',name='I confirm this sale.').click()
            dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000)
            health_score();assert count()==6
            drawer('Transactions');page.get_by_role('button',name=re.compile('Reverse JEPI sale$',re.I)).click()
            dialog=page.get_by_role('dialog');dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000)
            assert health_score()==before and count()==6
            record('Sale/reversal still recalculated financial data and restored the original score without automatic research or AI')
            assert not errors,errors
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
            page.screenshot(path=str(output/'failure.png'),full_page=True);raise
        finally:
            (output/('restart.json' if restart else 'results.json')).write_text(json.dumps(dict(events=events,page_errors=errors,console_errors=console),indent=2),encoding='utf-8')
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--output',type=Path,required=True);parser.add_argument('--restart',action='store_true')
    args=parser.parse_args();run(args.url.rstrip('/'),args.output,args.restart)
