"""Opt-in Playwright smoke test against tests/manual_closed_positions.py only.

Run in an isolated environment with Playwright (not a production requirement).
All browser requests are restricted to the supplied loopback TEST MODE URL.
Sales/reversals use UI controls; read-only JSON/download checks verify exports.
"""
import argparse
import csv
import io
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect


def run(url, output):
    parsed=urlparse(url)
    if parsed.hostname!='127.0.0.1' or parsed.port in (None,8501):
        raise ValueError('A separate loopback test-mode URL is required')
    output.mkdir(parents=True,exist_ok=True)
    events=[]; errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(viewport={'width':1500,'height':1100},accept_downloads=True)
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url+'/') or route.request.url==url else route.abort())
        page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
        def record(step):
            events.append(step);print(step,flush=True)
            (output/'steps.json').write_text(json.dumps(events,indent=2))
        def visible_text(label):
            return page.get_by_text(re.compile('^'+re.escape(label)+'$',re.I)).filter(visible=True)
        def card(label,value):
            expect(visible_text(label).locator('xpath=parent::*[contains(@class,"q-card")]').get_by_text(value,exact=True)).to_be_visible(timeout=15000)
        def tab(name):
            page.get_by_role('tab',name=name,exact=True).click()
        def drawer(name):
            page.get_by_role('button',name='More sections',exact=True).click()
            page.get_by_role('button',name=name,exact=True).click()
        def holdings(value,cost,income,count,largest,weight):
            tab('Holdings')
            card('Portfolio value',value);card('Cost basis',cost);card('Estimated annual income',income)
            card('Holdings',str(count));card('Largest holding',largest);card('Largest weight',weight)
        def dialog():
            result=page.get_by_role('dialog');expect(result).to_be_visible();return result
        def fill_sale(ticker,shares):
            d=dialog();expect(d.get_by_label('Stock / Ticker')).to_have_value(ticker)
            d.get_by_label('Shares sold',exact=True).fill(str(shares))
            d.get_by_label('Sale price per share',exact=True).fill('58.50' if ticker=='JEPI' else '30')
            proceeds='1462.5' if shares==25 else '5850' if ticker=='JEPI' else '3000'
            expect(d.get_by_label('Cash proceeds received',exact=True)).to_have_value(re.compile('^'+re.escape(proceeds)+r'(?:\.0+)?$'))
            return d
        def confirm(d):
            d.get_by_role('checkbox',name='I confirm this sale.').click()
            expect(d.get_by_role('checkbox',name='I confirm this sale.')).to_be_checked()
            d.get_by_role('button',name=re.compile('Confirm Sale$',re.I)).click()
            expect(d).not_to_be_visible(timeout=15000)
        def reverse(ticker):
            drawer('Transactions')
            page.get_by_role('button',name=re.compile('Reverse '+ticker+' sale$',re.I)).click()
            d=dialog();d.get_by_role('button',name=re.compile('^undoReverse$|^Reverse$',re.I)).click()
            expect(d).not_to_be_visible(timeout=15000)
        def download(button,name):
            with page.expect_download() as received:
                page.get_by_role('button',name=re.compile(re.escape(button)+'$',re.I)).click()
            target=output/name;received.value.save_as(target);return target
        try:
            page.goto(url)
            expect(page.get_by_text('Portfolio Tracker v2.2.0 - TEST MODE',exact=True)).to_be_visible()
            page.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
            current=visible_text('Portfolio value').locator('xpath=parent::*[contains(@class,"q-card")]').inner_text()
            if '$7,387.50' in current or '$3,000.00' in current:
                reverse('JEPI')  # Resume a prior interrupted synthetic smoke attempt.
            elif '$0.00' in current:
                reverse('SCHD');reverse('JEPI')
            holdings('$8,850.00','$7,700.00','$500.00',2,'JEPI','66.10%')
            card('Unrealized gain/loss','$1,150.00');card('Weighted yield','5.65%')
            record('Initial landing/Holdings totals: 2; 8850 value; 7700 basis; 1150 unrealized; 500 income; 5.65% yield')
            page.get_by_role('button',name=re.compile('Sell JEPI$',re.I)).click()
            d=fill_sale('JEPI',25)
            expect(d.get_by_text('Shares: 100 -> 75',exact=False)).to_be_visible()
            expect(d.get_by_text('Annual income: $400.00 -> $300.00',exact=False)).to_be_visible()
            confirm(d)
            holdings('$7,387.50','$6,400.00','$400.00',2,'JEPI','59.39%')
            card('Unrealized gain/loss','$987.50');card('Weighted yield','5.41%')
            # Live read-only table, not the editable persisted row quantities.
            live=page.locator('table').filter(has_text='Current Price')
            expect(live.get_by_role('row').filter(has_text='JEPI')).to_contain_text('$4,387.50')
            expect(live.get_by_role('row').filter(has_text='JEPI')).to_contain_text('$300.00')
            record('Holdings partial sale and automatic recalculation passed without Refresh Data/browser reload')
            tab('Analysis');card('Valuation','$7,387.50');card('Annual income','$400.00')
            page.get_by_text('Income allocation and quality',exact=True).click()
            expect(page.get_by_text('Income quality',exact=True)).to_be_visible()
            page.get_by_text('Projections and milestones',exact=True).click()
            card('Current Annual Income','$400.00')
            record('Analysis allocation, dividend income and Snowball updated')
            tab('Insights');expect(page.get_by_text('Portfolio Insights',exact=True)).to_be_visible()
            (output/'insights.txt').write_text(page.locator('body').inner_text())
            tab('Health');expect(page.get_by_text('Portfolio Health',exact=True)).to_be_visible()
            card('Largest holding weight','59.39%')
            (output/'health.txt').write_text(page.locator('body').inner_text())
            drawer('History');expect(page.get_by_text('History',exact=True).filter(visible=True).last).to_be_visible()
            expect(page.get_by_text('$7,387.50',exact=True).filter(visible=True).first).to_be_visible()
            record('Insights, Health and current live History rendered after sale')
            tab('Holdings')
            csvfile=download('Holdings CSV','partial-holdings.csv')
            rows=list(csv.DictReader(io.StringIO(csvfile.read_text(encoding='utf-8-sig'))))
            assert next(row for row in rows if row['ticker']=='JEPI')['shares']=='75.0'
            payload=json.loads(download('Structured data','partial-report.json').read_text())
            assert payload['totals']['portfolio_value']==7387.5 and payload['totals']['annual_income']==400
            assert payload['transaction_summary']['transaction_count']==1
            markdown=download('Portfolio report','partial-report.md').read_text()
            assert '$7,387.50' in markdown and '$400.00' in markdown
            ai=context.request.get(url+'/test-mode/context.json').json()
            assert ai['portfolio_snapshot']['portfolio_value']==7387.5
            assert ai['portfolio_snapshot']['annual_income']==400
            drawer('AI Analysis')
            expect(page.get_by_text('Portfolio holdings have changed since this analysis was generated.',exact=False)).to_be_visible()
            record('CSV/JSON/Markdown downloads and read-only real AI context passed; prior analysis marked stale; no AI generated')
            drawer('Transactions');card('Completed sales','1');card('Lifetime net realized gains','$162.50')
            reverse('JEPI')
            holdings('$8,850.00','$7,700.00','$500.00',2,'JEPI','66.10%')
            record('Partial sale exactly once and safe reversal restored original totals')
            drawer('Transactions');page.get_by_role('button',name=re.compile('Record Sale$',re.I)).click()
            d=dialog();expect(d.get_by_label('Stock / Ticker')).to_have_value('')
            selector=d.get_by_label('Stock / Ticker');selector.fill('JEPI')
            page.get_by_role('option').filter(has_text='JEPI').click()
            fill_sale('JEPI',25)
            d.get_by_label('Cash proceeds received',exact=True).fill('1400')
            expect(d.get_by_text('Manual override active;',exact=False)).to_be_visible()
            d.get_by_role('button',name=re.compile('Reset to Calculated Amount$',re.I)).click()
            expect(d.get_by_label('Cash proceeds received',exact=True)).to_have_value('1462.5')
            d.get_by_role('checkbox',name='I confirm this sale.').click()
            expect(d.get_by_role('checkbox',name='I confirm this sale.')).to_be_checked()
            selector.fill('SCHD');page.get_by_role('option').filter(has_text='SCHD').click()
            expect(d.get_by_label('Shares sold',exact=True)).to_have_value(re.compile(r'^0(?:\.0+)?$'))
            expect(d.get_by_label('Sale price per share',exact=True)).to_have_value(re.compile(r'^0(?:\.0+)?$'))
            expect(d.get_by_label('Cash proceeds received',exact=True)).to_have_value(re.compile(r'^0(?:\.0+)?$'))
            expect(d.get_by_role('checkbox',name='I confirm this sale.')).not_to_be_checked()
            selector.fill('JEPI');page.get_by_role('option').filter(has_text='JEPI').click()
            confirm(fill_sale('JEPI',25))
            holdings('$7,387.50','$6,400.00','$400.00',2,'JEPI','59.39%')
            record('Transactions selector/search, manual override/reset and selection-clearing passed; shared partial sale matched')
            reverse('JEPI');holdings('$8,850.00','$7,700.00','$500.00',2,'JEPI','66.10%')
            page.get_by_role('button',name=re.compile('Sell JEPI$',re.I)).click();confirm(fill_sale('JEPI',100))
            holdings('$3,000.00','$2,500.00','$100.00',1,'SCHD','100.00%')
            expect(page.get_by_role('button',name=re.compile('Sell JEPI$',re.I))).not_to_be_visible()
            page.get_by_role('button',name=re.compile('Sell SCHD$',re.I)).click();confirm(fill_sale('SCHD',100))
            holdings('$0.00','$0.00','$0.00',0,'N/A','0.00%')
            expect(page.get_by_role('button',name=re.compile('Save Holdings$',re.I))).to_be_visible()
            drawer('Transactions');card('Completed sales','2');card('Lifetime net realized gains','$1,150.00');card('Total recorded sale proceeds','$8,850.00')
            tab('Analysis');card('Valuation','$0.00')
            tab('Health');expect(page.get_by_text('Portfolio Health',exact=True)).to_be_visible()
            tab('Insights');expect(page.get_by_text('Portfolio Insights',exact=True)).to_be_visible()
            record('Both full sales, empty current views, manual editor and historical transactions passed')
            reverse('SCHD');reverse('JEPI')
            holdings('$8,850.00','$7,700.00','$500.00',2,'JEPI','66.10%')
            record('Both full reversals restored original portfolio')
            page.screenshot(path=str(output/'restored.png'),full_page=True)
            assert not errors,errors
            record('No browser page errors; final state ready for server restart persistence check')
        except BaseException:
            (output/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
            page.screenshot(path=str(output/'failure.png'),full_page=True)
            raise
        finally:
            browser.close()
    return events


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('url');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.url.rstrip('/'),args.output)
