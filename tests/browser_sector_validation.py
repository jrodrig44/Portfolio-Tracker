"""Phase 2A real NiceGUI checks on an explicitly isolated sector test fixture."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,expect


def run(url, output, restart=False):
    """Verify local math, coverage, scoped output faults and manual-only AI."""
    parsed=urlparse(url)
    if parsed.hostname!='127.0.0.1' or parsed.port in (None,8501):raise ValueError('Synthetic loopback server required')
    output.mkdir(parents=True,exist_ok=True);events=[];errors=[];console=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:console.append(m.text) if m.type=='error' else None)
        def record(value):events.append(value);print(value,flush=True)
        def count():return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def text(value):return page.get_by_text(value,exact=True).filter(visible=True).last
        def tab(name):page.get_by_role('tab',name=name,exact=True).click()
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def section(name):return text(name).locator('xpath=ancestor::*[contains(@class,"q-expansion-item")][1]')
        def analysis():
            tab('Analysis');expect(text('Portfolio Analysis')).to_be_visible(timeout=30000)
            text('Direct sector exposure').click()
            expect(section('Direct sector exposure').get_by_text('Direct sector coverage: 100.00% (Complete)',exact=True)).to_be_visible(timeout=15000)
        def scenario(value):
            assert page.request.post(url+'/test-mode/sector-scenario/'+value).ok
            page.reload();page.get_by_text('Loaded 3 holding records',exact=False).wait_for(timeout=30000)
            analysis()
        def analyze():
            b=page.get_by_role('button',name='Run AI Analysis',exact=False)
            b.click();expect(b).to_be_disabled(timeout=10000);expect(b).to_be_enabled(timeout=30000)
        def check_value(value):
            expect(text('Valuation').locator('xpath=parent::*[contains(@class,"q-card")]').get_by_text(value,exact=True)).to_be_visible(timeout=15000)
        try:
            page.goto(url);page.get_by_text('Loaded 3 holding records',exact=False).wait_for(timeout=30000);analysis()
            direct=section('Direct sector exposure');initial=count()
            expect(direct.get_by_text('Calculation verification: Verified',exact=True)).to_be_visible()
            expect(direct.get_by_text('Fund look-through coverage: 80.00% (Partial)',exact=True)).to_be_visible()
            expect(direct.get_by_text('Unresolved fund exposure: $200.00',exact=True)).to_be_visible()
            expect(direct.get_by_text('Underlying security overlap: Insufficient evidence',exact=True)).to_be_visible()
            check_value('$2,000.00')
            if restart:
                expect(direct.get_by_text('AI assessment: Outdated',exact=True)).to_be_visible()
                expect(direct.get_by_text('Synthetic sector validation: 0 confirmed',exact=False)).to_be_visible()
                assert count()==0
                record('Restart restored saved assessment, OUTDATED AI and current Verified arithmetic / 100% direct / 80% fund coverage; zero requests')
                return
            expect(direct.get_by_text('AI assessment: Not yet analyzed',exact=True)).to_be_visible()
            assert initial==0
            record('Before AI: local direct math Verified, direct coverage 100%, fund coverage 80%, residual $200, overlap unavailable')
            scenario('wrong');direct=section('Direct sector exposure')
            expect(direct.get_by_text('Calculation verification: Calculation discrepancy',exact=True)).to_be_visible()
            assert 'Calculation discrepancy' not in section('Allocation and economic exposure').inner_text()
            for name in ('Concentration and ESPP context','Contribution allocation','Yahoo intelligence and supplemental historical context'):expect(text(name)).to_be_visible()
            text('Yahoo intelligence and supplemental historical context').click()
            yahoo_id=page.get_by_role('button',name='Load Yahoo intelligence',exact=True).get_attribute('id')
            analyze();assert count()==1
            expect(direct.get_by_text('Synthetic sector validation: 4 confirmed',exact=False)).to_be_visible(timeout=30000)
            assert page.get_by_role('button',name='Load Yahoo intelligence',exact=True).get_attribute('id')==yahoo_id
            check_value('$2,000.00')
            record('Wrong sector split detected only in Direct Sector; one manual mock received four correctly routed amount/percentage failures; excluded control identity preserved')
            scenario('missing');direct=section('Direct sector exposure')
            expect(direct.get_by_text('Calculation verification: Calculation discrepancy',exact=True)).to_be_visible()
            expect(direct.get_by_text('Calculation discrepancy — Energy: Missing versus independent 500.0.',exact=True)).to_be_visible()
            expect(direct.get_by_text('Unaccounted exposure: $500.00',exact=True)).to_be_visible()
            assert count()==1
            page.screenshot(path=str(output/'missing-sector.png'),full_page=True)
            record('Missing Energy record identified with $500 unaccounted value; reload/fault change made no provider request')
            scenario('correct');direct=section('Direct sector exposure');analyze();assert count()==2
            expect(direct.get_by_text('Synthetic sector validation: 0 confirmed',exact=False)).to_be_visible()
            tab('Holdings');page.get_by_role('button',name=re.compile('Sell AA$',re.I)).click()
            dialog=page.get_by_role('dialog');dialog.get_by_label('Shares sold',exact=True).fill('1')
            dialog.get_by_label('Sale price per share',exact=True).fill('100')
            dialog.get_by_role('checkbox',name='I confirm this sale.').click()
            dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click();expect(dialog).not_to_be_visible(timeout=15000)
            analysis();check_value('$1,900.00');direct=section('Direct sector exposure')
            expect(direct.get_by_text('Calculation verification: Verified',exact=True)).to_be_visible()
            expect(direct.get_by_text('AI assessment: Outdated',exact=True)).to_be_visible()
            expect(direct.get_by_text('Fund look-through coverage: 80.00% (Partial)',exact=True)).to_be_visible()
            assert count()==2
            record('Real synthetic sale recalculated current exposure; local math stayed Verified and AI became Outdated without a request')
            drawer('Transactions');page.get_by_role('button',name=re.compile('Reverse AA sale$',re.I)).click()
            dialog=page.get_by_role('dialog');dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000);analysis();check_value('$2,000.00')
            direct=section('Direct sector exposure')
            expect(direct.get_by_text('Combined classified exposure: 90.00% (Partial)',exact=True)).to_be_visible()
            page.screenshot(path=str(output/'desktop-coverage.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            expect(direct.get_by_text('Calculation verification: Verified',exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            expect(page.get_by_role('button',name='Run AI Analysis',exact=False)).to_be_visible()
            assert page.get_by_role('button',name='Run AI Analysis',exact=False).count()==1
            page.screenshot(path=str(output/'mobile-coverage.png'),full_page=True)
            assert count()==2 and not errors,errors
            record('Reversal restored $2000 / 100% direct / 80% fund / 90% combined; desktop and 390px mobile passed, one global AI button')
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
            page.screenshot(path=str(output/'failure.png'),full_page=True)
            raise
        finally:
            (output/('restart.json' if restart else 'results.json')).write_text(json.dumps(dict(events=events,page_errors=errors,console_errors=console),indent=2),encoding='utf-8')
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--output',type=Path,required=True);parser.add_argument('--restart',action='store_true')
    args=parser.parse_args();run(args.url.rstrip('/'),args.output,args.restart)
