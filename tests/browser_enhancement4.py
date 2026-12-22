"""Exercise real presentation component at eight viewports on synthetic port only."""
import json
from pathlib import Path
import time
from playwright.sync_api import sync_playwright,expect

URL='http://127.0.0.1:8784'
OUT=Path('docs/phase4-validation')

def main():
    OUT.mkdir(parents=True,exist_ok=True);results=[];errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(URL) else route.abort())
        page.on('pageerror',lambda error:errors.append(str(error)))
        started=time.perf_counter();page.goto(URL)
        expect(page.get_by_text('Assessment overview',exact=True)).to_be_visible(timeout=30000)
        results.append({'case':'initial_component_load','seconds':round(time.perf_counter()-started,6)})
        assert page.request.get(URL+'/fixture-status').json()['requests']==0
        expect(page.get_by_text('First consideration',exact=False).first).to_be_visible()
        for width in (1920,1440,1366,1024,768,430,390,375):
            page.set_viewport_size({'width':width,'height':900})
            page.wait_for_timeout(150)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),width
            expect(page.get_by_role('button',name='Expand All',exact=True)).to_be_visible()
            if width in (1920,375): page.screenshot(path=str(OUT/f'viewport-{width}.png'),full_page=True)
            results.append({'viewport':width,'page_horizontal_overflow':False,'controls_visible':True})
        page.set_viewport_size({'width':1440,'height':1000})
        page.get_by_text('Individual Holdings ·',exact=False).first.click()
        expect(page.get_by_label('Filter ticker',exact=True)).to_be_visible()
        page.get_by_label('Filter ticker',exact=True).fill('EMP')
        expect(page.get_by_role('cell',name='EMP',exact=True)).to_be_visible()
        page.get_by_role('button',name='Ordinary refresh',exact=True).click()
        expect(page.get_by_label('Filter ticker',exact=True)).to_have_value('EMP')
        results.append({'case':'holding_filter_and_expansion_survive_refresh','passed':True})
        page.get_by_role('button',name='Collapse All',exact=True).click()
        expect(page.get_by_label('Filter ticker',exact=True)).not_to_be_visible()
        page.get_by_role('button',name='Expand All',exact=True).click()
        expect(page.get_by_label('Projection scenario',exact=True)).to_be_visible()
        page.get_by_label('Projection metric',exact=True).click()
        page.get_by_role('option',name='Annual Dividend Income',exact=True).click()
        page.get_by_label('Projection scenario',exact=True).click()
        page.get_by_role('option',name='Optimistic',exact=True).click()
        expect(page.locator('.nicegui-echart').first).to_be_visible()
        for width in (1920,1440,1366,1024,768,430,390,375):
            page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(150)
            try: page.wait_for_function('document.documentElement.scrollWidth <= window.innerWidth',timeout=5000)
            except Exception:
                page.screenshot(path=str(OUT/'overflow-diagnostic.png'))
                print(json.dumps(page.locator('body *').evaluate_all('(els)=>els.map(e=>({tag:e.tagName,cls:e.className,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right})).filter(e=>e.right>innerWidth+1).slice(0,30)'),indent=2),flush=True)
                raise
            chart_widths=page.locator('.nicegui-echart').evaluate_all('(els)=>els.map(e=>e.getBoundingClientRect().width)')
            assert all(0<w<=width for w in chart_widths),(width,chart_widths)
            results.append({'viewport':width,'expanded_sections_horizontal_overflow':False,'responsive_charts':True})
        page.get_by_role('button',name='Toggle test theme',exact=True).click()
        page.wait_for_timeout(500)
        header_color=page.get_by_text('Individual Holdings ·',exact=False).first.evaluate('''(el)=>{const canvas=document.createElement('canvas');canvas.width=canvas.height=1;const c=canvas.getContext('2d');c.fillStyle=getComputedStyle(el).color;c.fillRect(0,0,1,1);return [...c.getImageData(0,0,1,1).data].slice(0,3)}''')
        assert min(header_color)>=180,header_color
        page.get_by_label('Filter ticker',exact=True).scroll_into_view_if_needed()
        page.screenshot(path=str(OUT/'mobile-dark-details.png'))
        page.get_by_role('button',name='Toggle test theme',exact=True).click()
        page.set_viewport_size({'width':1440,'height':1000})
        page.get_by_role('button',name='Collapse All',exact=True).click()
        # Native Quasar selection uses a visible listbox, not hidden DOM writes.
        def select(label,value):
            page.get_by_label(label,exact=True).click()
            page.get_by_role('option',name=value,exact=True).click()
        select('Jump to section','Individual Holdings')
        expect(page.get_by_label('Filter ticker',exact=True)).to_be_visible()
        results.append({'case':'navigation_expansion_projection_switch_and_theme','passed':True})
        select('Synthetic assessment','100')
        expect(page.get_by_text('Holding coverage: 100/100',exact=False)).to_be_visible()
        if not page.get_by_label('Filter ticker',exact=True).is_visible():
            page.get_by_text('Individual Holdings ·',exact=False).first.click()
        page.get_by_label('Filter ticker',exact=True).fill('SYN99')
        expect(page.get_by_role('cell',name='SYN99',exact=True)).to_be_visible()
        before=time.perf_counter()
        with page.expect_download() as received: page.get_by_role('button',name='Download Markdown',exact=True).click()
        download=received.value;download.save_as(str(OUT/'synthetic-100-holdings.md'))
        content=(OUT/'synthetic-100-holdings.md').read_text(encoding='utf-8')
        assert '### SYN99' in content and content.count('\n## Executive Summary\n')==1
        results.append({'case':'hundred_holding_download','bytes':len(content.encode()),'seconds':round(time.perf_counter()-before,6)})
        page.get_by_role('button',name='Simulate failed request',exact=True).click()
        expect(page.get_by_text('Failed. Previous successful assessment remains displayed.',exact=True)).to_be_visible()
        expect(page.get_by_role('cell',name='SYN99',exact=True)).to_be_visible()
        select('Synthetic assessment','missing')
        expect(page.get_by_text('Data quality:',exact=False).first).to_be_visible()
        select('Synthetic assessment','legacy')
        expect(page.get_by_text('Historical assessment — enhanced sections unavailable',exact=True)).to_be_visible()
        assert page.request.get(URL+'/fixture-status').json()['requests']==0
        assert not errors,errors
        server_log=Path('.enhancement4-ui-host.log').read_text(encoding='utf-8',errors='replace')
        assert 'Traceback' not in server_log,server_log[-4000:]
        browser.close()
    (OUT/'browser-results.json').write_text(json.dumps({'results':results,'page_errors':errors,'live_provider_calls':0,
        'scope':'Actual reusable component in an isolated synthetic host; production and port 8773 excluded.'},indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))

if __name__=='__main__': main()
