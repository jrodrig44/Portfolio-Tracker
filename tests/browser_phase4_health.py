"""Real Chromium desktop/mobile checks against marked synthetic NiceGUI only."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect


def run(url,output,restart=False):
    """Exercise the manual trigger and read-only refresh, never live providers."""
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port in (None,8501):
        raise ValueError('Separate loopback test server required')
    output.mkdir(parents=True,exist_ok=True)
    events=[];errors=[];console=[]
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True)
        context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page=context.new_page()
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:console.append(m.text) if m.type=='error' else None)
        def record(text): events.append(text);print(text,flush=True)
        def visible(text): return page.get_by_text(text,exact=False).filter(visible=True).last
        def tab(name): page.get_by_role('tab',name=name,exact=True).click()
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def expand(name):
            # Restrict to expansion headers; ranked table cells can have the
            # same component name and are not disclosure controls.
            label=page.locator('.q-item__label').filter(has_text=re.compile('^'+re.escape(name)+'$')).filter(visible=True).last
            parent=label.locator('xpath=ancestor::*[contains(@class,"q-expansion-item")][1]')
            if 'q-expansion-item--expanded' not in (parent.get_attribute('class') or ''): label.click()
        def button(): return page.get_by_role('button',name='Run AI Analysis',exact=False)
        def count(): return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        def analyze():
            button().click();expect(button()).to_be_disabled(timeout=10000);expect(button()).to_be_enabled(timeout=30000)
        def sale(ticker,shares):
            tab('Holdings');page.get_by_role('button',name=re.compile('Sell '+ticker+'$',re.I)).click()
            dialog=page.get_by_role('dialog')
            dialog.get_by_label('Shares sold',exact=True).fill(str(shares))
            dialog.get_by_label('Sale price per share',exact=True).fill('58.50' if ticker=='JEPI' else '30')
            dialog.get_by_role('checkbox',name='I confirm this sale.').click()
            dialog.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000)
        def reverse(ticker):
            drawer('Transactions');page.get_by_role('button',name=re.compile('Reverse '+ticker+' sale$',re.I)).click()
            dialog=page.get_by_role('dialog');dialog.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
            expect(dialog).not_to_be_visible(timeout=15000)
        try:
            page.goto(url);visible('Loaded 2 holding records').wait_for(timeout=30000)
            tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=20000)
            assert button().count()==1 and button().evaluate('(e)=>e.previousElementSibling.textContent').endswith('Refresh Data')
            initial=count()
            if restart:
                expect(visible('Overall Health is')).to_be_visible(timeout=20000)
                expect(visible('Assessment: OUTDATED')).to_be_visible()
                expect(visible('Fund look-through coverage:')).to_be_visible()
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                assert count()==0
                record('Fresh server process restored Health interpretations and outdated association with current verified math and zero provider calls')
                return
            assert initial==0
            page.get_by_role('button',name='Refresh Data',exact=False).click()
            expect(button()).to_be_enabled(timeout=30000);assert count()==0
            observer=browser.new_page(viewport={'width':1440,'height':1000})
            observer.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
            observer.goto(url);observer.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            observer.get_by_role('tab',name='Health',exact=True).click()
            tab('Health');analyze();assert count()==1
            expect(visible('Overall Health is')).to_be_visible(timeout=20000)
            expect(observer.get_by_text('Overall Health is',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
            observer.close()
            record('One global manual request updated Health in two independent browser sessions; startup/navigation/Refresh Data made zero automatic calls')
            expand('Component explanations and score drivers')
            components=['Diversification','Concentration','Income Stability','Dividend Growth Potential','Total Return Potential','Risk','Data Quality']
            for name in components:
                expand(name);expect(visible(name+' is')).to_be_visible(timeout=15000)
            expect(visible('Higher means fewer modeled risk penalties')).to_be_visible()
            expand('Relative ranking explanations');expect(visible('among the selected strongest areas')).to_be_visible()
            expect(visible('among the selected weakest areas')).to_be_visible()
            expand('Alert evidence and source disclosures');expect(visible('Unsupported Health finding withheld')).to_be_visible()
            assert 'dividend_cut_prediction' not in page.locator('body').inner_text()
            expand('Improvement observations and evidence limitations');expect(visible('No hypothetical score gain')).to_be_visible()
            page.screenshot(path=str(output/'desktop.png'),full_page=True)
            record('Overall, seven component drivers, rankings, alert rejection, improvement observations and source/data limits rendered')
            tab('Analysis');expect(visible('Synthetic allocation review:')).to_be_visible(timeout=15000)
            tab('Insights');expect(visible('price changes therefore affect')).to_be_visible(timeout=15000)
            assert 'Empty optional Insights content; no interpretation supplied.' not in page.locator('body').inner_text()
            record('Same response retained Analysis and Insights; accepted interpretation with empty limitations had no false completeness warning')
            tab('Holdings')
            for label,name in [('Structured data','portfolio.json'),('Portfolio report','portfolio.md')]:
                with page.expect_download() as received: page.get_by_role('button',name=label,exact=False).click()
                received.value.save_as(str(output/name))
            exported=json.loads((output/'portfolio.json').read_text(encoding='utf-8'))
            assert exported['health_score']['strongest_areas']
            drawer('AI Analysis')
            with page.expect_download() as received: page.get_by_role('button',name='Download Markdown',exact=False).click()
            received.value.save_as(str(output/'ai-health.md'))
            text=(output/'ai-health.md').read_text(encoding='utf-8')
            assert '## Health: Overall' in text and 'dividend_cut_prediction' not in text
            record('Existing portfolio JSON/Markdown and evidence-validated AI Markdown exports succeeded')
            sale('JEPI',25);tab('Health')
            expect(visible('Assessment: OUTDATED')).to_be_visible(timeout=20000)
            expect(visible('Math: Verified')).to_be_visible()
            page.request.post(url+'/test-mode/ai-fail-next');analyze();assert count()==2
            expect(visible('Overall Health is')).to_be_visible();expect(visible('Assessment: OUTDATED')).to_be_visible()
            reverse('JEPI');tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=15000)
            record('Partial sale/reversal recalculated Health and invalidated AI; failed manual request preserved original successful Health')
            # Inject a calculated-output error without changing any source row.
            page.request.post(url+'/test-mode/health-scenario/wrong')
            page.reload();visible('Loaded 2 holding records').wait_for(timeout=30000);tab('Health')
            expect(visible('overall_score:')).to_be_visible(timeout=15000)
            expect(visible('Math: Calculation discrepancy')).to_be_visible()
            page.request.post(url+'/test-mode/health-scenario/correct')
            page.reload();visible('Loaded 2 holding records').wait_for(timeout=30000);tab('Health')
            expect(visible('Math: Verified')).to_be_visible(timeout=15000)
            record('Incorrect overall calculation detected in actual UI and cleared after restoring only synthetic output')
            sale('JEPI',100);tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=15000)
            sale('SCHD',100);tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=15000)
            expect(visible('No distinct relative strongest or weakest areas')).to_be_visible()
            assert count()==2
            reverse('SCHD');reverse('JEPI');tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=15000)
            record('Full sales produced correct single/empty Health states; reversals reopened both positions without automatic AI')
            # A real persisted editor save exercises centralized invalidation.
            tab('Holdings')
            cell=page.locator('.ag-center-cols-container [row-index="0"] [col-id="shares"]')
            cell.dblclick();editor=page.locator('.ag-cell-inline-editing input')
            editor.fill('99');editor.press('Enter')
            page.get_by_role('button',name=re.compile('Save Holdings$',re.I)).click()
            expect(visible('Holdings saved')).to_be_visible(timeout=15000)
            tab('Health');expect(visible('Math: Verified')).to_be_visible(timeout=20000)
            expect(visible('Assessment: OUTDATED')).to_be_visible()
            record('Actual Holdings grid edit/Save triggered current Health recalculation and outdated AI')
            for mode in ('Light','Dark'):
                page.get_by_role('button',name='System status and settings',exact=True).click()
                page.get_by_role('button',name=mode,exact=True).click();tab('Health')
                expect(visible('Overall Health is')).to_be_visible(timeout=15000)
            page.set_viewport_size({'width':390,'height':844})
            assert button().bounding_box()['height']>=44
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            expect(visible('Overall Health is')).to_be_visible()
            expand('Component explanations and score drivers');expand('Risk')
            expect(visible('Higher means fewer modeled risk penalties')).to_be_visible()
            page.screenshot(path=str(output/'mobile.png'),full_page=True)
            assert count()==2 and not errors,errors
            record('Desktop/mobile, light/dark, expandable Risk details and 44px global button passed with no page errors or horizontal overflow')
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
