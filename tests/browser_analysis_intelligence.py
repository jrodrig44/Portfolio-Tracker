"""Real NiceGUI Phase 2 integration on the isolated mocked-provider test server.

Only loopback TEST MODE is allowed. Sale/reversal workflows change synthetic
SQLite fixtures; remote traffic is blocked. No real provider credits are used.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,expect


def run(url, output, restart=False):
    """Verify inline refresh, exclusion boundaries, recovery and responsive UI."""
    parsed=urlparse(url)
    if parsed.hostname!='127.0.0.1' or parsed.port in (None,8501): raise ValueError('Synthetic loopback server required')
    output.mkdir(parents=True,exist_ok=True)
    events=[];errors=[];console=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:console.append(m.text) if m.type=='error' else None)
        def record(text):events.append(text);print(text,flush=True)
        def count():return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def tab(name):page.get_by_role('tab',name=name,exact=True).click()
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def text(value):return page.get_by_text(value,exact=True).filter(visible=True).last
        def card(label,value):
            expect(text(label).locator('xpath=parent::*[contains(@class,"q-card")]').get_by_text(value,exact=True)).to_be_visible(timeout=15000)
        def expansion(name):return text(name).locator('xpath=ancestor::*[contains(@class,"q-expansion-item")][1]')
        def analyze():
            button=page.get_by_role('button',name='Run AI Analysis',exact=False)
            button.click();expect(button).to_be_disabled(timeout=10000)
            expect(button).to_be_enabled(timeout=30000)
        try:
            page.goto(url);page.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            initial=count();tab('Analysis');card('Valuation','$8,850.00')
            if restart:
                expect(page.get_by_text('Synthetic allocation review:',exact=False).filter(visible=True).last).to_be_visible(timeout=15000)
                expect(page.get_by_text('Assessment: OUTDATED',exact=False).filter(visible=True).last).to_be_visible()
                assert count()==0
                record('Restart restored inline saved findings and OUTDATED status with zero provider requests')
                return
            card('Cost basis','$7,700.00');card('Annual income','$500.00')
            card('Unrealized gain/loss (known basis)','$1,150.00');card('Weighted yield','5.65%')
            approved=['Allocation and economic exposure','Direct sector exposure','Income allocation and quality','Projections and milestones']
            excluded=['Concentration and ESPP context','Contribution allocation','Yahoo intelligence and supplemental historical context']
            for name in approved+excluded:expect(text(name)).to_be_visible()
            for name in excluded:text(name).click()
            yahoo=page.get_by_role('button',name='Load Yahoo intelligence',exact=True)
            expect(yahoo).to_be_visible();excluded_id=yahoo.get_attribute('id')
            for name in excluded:assert 'Synthetic' not in expansion(name).inner_text()
            assert count()==initial
            record('All baseline sections rendered; excluded controls intact; no automatic request')
            observer=browser.new_page(viewport={'width':1440,'height':1000})
            observer.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
            observer.on('pageerror',lambda e:errors.append(str(e)))
            observer.goto(url);observer.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            observer.get_by_role('tab',name='Analysis',exact=True).click()
            expect(observer.get_by_text('Portfolio Analysis',exact=True)).to_be_visible(timeout=15000)
            observer_status=observer.get_by_text('Assessment:',exact=False).filter(visible=True).first
            expect(observer_status).to_be_visible(timeout=15000)
            previous_assessment=observer_status.inner_text()
            analyze();assert count()==initial+1
            # The active Analysis page updates without navigation or another run.
            expect(page.get_by_text('Synthetic allocation review:',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
            expect(page.get_by_text('Verified',exact=True).filter(visible=True).first).to_be_visible()
            expect(observer.get_by_text('Synthetic allocation review:',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
            expect(observer_status).not_to_have_text(previous_assessment,timeout=30000)
            assert count()==initial+1
            observer.close()
            record('Second browser session received the saved revision through read-only refresh without a provider request')
            card('Valuation','$8,850.00');card('Annual income','$500.00')
            assert yahoo.get_attribute('id')==excluded_id
            for name in excluded:assert 'Synthetic' not in expansion(name).inner_text()
            for name,prefix in [('Direct sector exposure','Synthetic sector review:'),('Income allocation and quality','Synthetic income review:'),('Projections and milestones','Synthetic projection review:')]:
                text(name).click();expect(page.get_by_text(prefix,exact=False).filter(visible=True).last).to_be_visible()
            expect(page.get_by_text('Unsupported AI estimate $99,999',exact=False).filter(visible=True).last).to_be_visible()
            # Exercise the shared existing table pagination component through
            # the detailed verification table, which has more than five rows.
            page.get_by_text('Evidence and independent verification',exact=True).filter(visible=True).first.click()
            verification_table=page.locator('.q-table__container').filter(has_text='largest_holding_match').filter(visible=True).last
            # Row text moves off-page after pagination; retain the observed
            # table identity rather than filtering again by a vanished row.
            table_id=verification_table.get_attribute('id')
            verification_table=page.locator(f'[id="{table_id}"]')
            verification_table.locator('.q-table__bottom .q-select').click()
            page.get_by_role('option',name='5',exact=True).click()
            next_page=verification_table.get_by_role('button',name='Next page',exact=True)
            expect(next_page).to_be_enabled();next_page.click()
            expect(verification_table.locator('.q-table__bottom')).to_contain_text(re.compile(r'6[-–]10'))
            page.get_by_text('Evidence and independent verification',exact=True).filter(visible=True).first.click()
            record('Shared table page-size selection and next-page controls passed')
            assert page.get_by_role('button',name='Run AI Analysis',exact=False).count()==1
            page.screenshot(path=str(output/'desktop-inline.png'),full_page=True)
            record('One global request immediately updated all five approved sections; financial values and excluded DOM preserved')
            tab('Holdings');page.get_by_role('button',name=re.compile('Sell JEPI$',re.I)).click()
            d=page.get_by_role('dialog');d.get_by_label('Shares sold',exact=True).fill('25')
            d.get_by_label('Sale price per share',exact=True).fill('58.50')
            d.get_by_role('checkbox',name='I confirm this sale.').click()
            d.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click();expect(d).not_to_be_visible(timeout=15000)
            assert count()==initial+1
            tab('Analysis');card('Valuation','$7,387.50');card('Cost basis','$6,400.00');card('Annual income','$400.00')
            card('Unrealized gain/loss (known basis)','$987.50');card('Weighted yield','5.41%')
            expect(page.get_by_text('Assessment: OUTDATED',exact=False).filter(visible=True).last).to_be_visible(timeout=15000)
            analyze();assert count()==initial+2
            expect(page.get_by_text('Assessment: CURRENT',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
            expect(page.get_by_text('Assessment: OUTDATED',exact=False).filter(visible=True)).to_have_count(0)
            record('Sale recalculated 7387.50 / 6400 / 987.50 / 400; no automatic AI; manual success cleared outdated state inline')
            assert page.request.post(url+'/test-mode/ai-invalid-next').ok
            analyze();assert count()==initial+3
            expect(page.get_by_text('Synthetic allocation review:',exact=False).filter(visible=True).last).to_be_visible()
            card('Valuation','$7,387.50')
            record('Invalid structured response preserved last successful inline assessment and baseline values')
            drawer('Transactions');page.get_by_role('button',name=re.compile('Reverse JEPI sale$',re.I)).click()
            d=page.get_by_role('dialog');d.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
            expect(d).not_to_be_visible(timeout=15000);tab('Analysis');card('Valuation','$8,850.00')
            expect(page.get_by_text('Assessment: OUTDATED',exact=False).filter(visible=True).last).to_be_visible()
            for mode in ('Light','Dark'):
                page.get_by_role('button',name='System status and settings',exact=True).click()
                page.get_by_role('button',name=mode,exact=True).click();tab('Analysis')
                expect(page.get_by_text('Synthetic allocation review:',exact=False).filter(visible=True).last).to_be_visible()
                page.screenshot(path=str(output/(mode.lower()+'.png')),full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            expect(page.get_by_role('button',name='Run AI Analysis',exact=False)).to_be_visible()
            assert page.get_by_role('button',name='Run AI Analysis',exact=False).bounding_box()['height']>=44
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            for name in approved[1:]:text(name).click()
            expect(page.get_by_text('Synthetic income review:',exact=False).filter(visible=True).last).to_be_visible()
            page.screenshot(path=str(output/'mobile-inline.png'),full_page=True)
            assert count()==initial+3
            record('Reversal restored baseline; light/dark desktop and 390px mobile, expanding tables and toolbar passed')
            assert not errors,errors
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
