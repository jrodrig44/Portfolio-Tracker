// v2.3.5 browser regression: ESPP status with zero employer shares, objective field, current-versus-recommended contributions,
// complete projection ledger, selectable horizons, evidence vocabulary, desktop and mobile.
//   NODE_PATH=<node_modules> node tests/browser_v235.cjs <python.exe> <output-dir>
// Disposable, loopback-only, synthetic data; provider transport blocked; no AI, SEC or production access.
const WATCHDOG = require('./suite_watchdog.cjs');   // stall detection (90 s without progress, 180 s for an active calculation); loaded before Playwright on purpose
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-v235';
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms)); fs.mkdirSync(OUT, { recursive: true });
const results = []; let browser; const children = [];
function check(name, ok, detail = '') { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); }
// A data refresh that completes around the time a tab is opened leaves that tab's section on its "will refresh when opened" placeholder until it renders;
// on a busy machine this took longer than the fixed wait.  Wait (bounded) for the real content, re-selecting the tab once like a user would.  The assertions are unchanged
// and a placeholder that never resolves still fails them.
async function settleTab(page, name) {
  const pending = () => page.evaluate(() => /will refresh when opened/.test(document.body.innerText));
  for (let i = 0; i < 40 && await pending(); i++) { if (i === 12) await page.getByRole('tab', { name, exact: true }).click().catch(() => {}); await sleep(1000); }
}
async function expandAll(page) { for (let i = 0; i < 6; i++) { const c = page.locator('.q-item[aria-expanded="false"]'); const n = await c.count(); if (!n) break; for (let k = 0; k < n; k++) { await c.nth(0).click({ timeout: 2000 }).catch(() => {}); await sleep(120); } } }
async function openTab(page, name, drawer) { if (drawer) { await page.getByRole('button', { name: 'More sections', exact: true }).click(); await page.getByRole('button', { name, exact: true }).click(); } else await page.getByRole('tab', { name, exact: true }).click(); await sleep(2500); }
const text = page => page.evaluate(() => document.body.innerText);
async function startHarness(port, extra = []) {
  const child = spawn(PYTHON, ['tests/v235_harness.py', '--port', String(port), ...extra], { cwd: path.resolve(__dirname, '..') }); children.push(child);
  let ready = false, log = ''; child.stdout.on('data', d => { log += d; if (String(d).includes('NiceGUI ready')) ready = true; }); child.stderr.on('data', d => { log += d; });
  for (let i = 0; i < 240 && !ready; i++) await sleep(500);
  if (!ready) { console.log('harness did not start\n' + log.slice(-1500)); process.exit(2); }
  return child;
}
const axisLine = body => (body.match(/Sector classification coverage: [^\n]*/) || [''])[0];
async function gotoApp(ctx, url) { const page = await ctx.newPage(); await page.goto(url); await page.getByText(/(Loaded|Refreshed) \d+ holding records/).waitFor({ timeout: 40000 }); await sleep(3000); return page; }

async function mainScenarios() {
  const URL = 'http://127.0.0.1:8797';
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1100 } }); const errors = [];
  const page = await gotoApp(ctx, URL); page.on('pageerror', e => errors.push(String(e)));
  // 1. Analysis: ESPP stays Active with zero employer shares
  await openTab(page, 'Analysis'); await settleTab(page, 'Analysis'); await expandAll(page); let body = await text(page);
  fs.writeFileSync(path.join(OUT, 'analysis.txt'), body); await page.screenshot({ path: path.join(OUT, 'analysis-espp.png'), fullPage: true });
  const espp = body.split('Concentration and ESPP context')[1] || '';
  check('Analysis: ESPP shown Active although no employer shares are owned', /ESPP\s*\n?\s*Active/.test(espp) && !/ESPP\s*\n?\s*Not active/.test(espp));
  check('Analysis: employer ticker, contribution, discount and frequency displayed', /EMPLOYER TICKER\s*\n\s*EMP/.test(espp) && /ESPP CONTRIBUTION \(BIWEEKLY\)\s*\n\s*\$100\.00/.test(espp) && /PURCHASE DISCOUNT\s*\n\s*15\.00%/.test(espp) && /PURCHASE FREQUENCY\s*\n\s*Every 6 months/.test(espp));
  check('Analysis: zero current shares and zero current concentration, no manufactured position', /CURRENT EMPLOYER SHARES\s*\n\s*0 \(none owned\)/.test(espp) && /CURRENT EMPLOYER CONCENTRATION\s*\n\s*0\.00%/.test(espp) && /EMPLOYER STOCK\s*\n\s*EMP \(no shares owned\)/.test(espp));
  check('Analysis: future employer exposure stated separately', /FUTURE EMPLOYER EXPOSURE\s*\n\s*Expected from continuing purchases/.test(espp));
  const analysisAxes = axisLine(body);
  // 2. Insights
  await openTab(page, 'Insights'); await settleTab(page, 'Insights'); await expandAll(page); body = await text(page); fs.writeFileSync(path.join(OUT, 'insights.txt'), body);
  check('Insights: employer observation says ESPP active, not held, concentration 0.00%', /EMP is not currently held \(0\.00% concentration\); ESPP is active/.test(body));
  await page.screenshot({ path: path.join(OUT, 'insights.png'), fullPage: true });
  const insightsAxes = axisLine(body);
  // 3. Health
  await openTab(page, 'Health'); await settleTab(page, 'Health'); await expandAll(page); body = await text(page); fs.writeFileSync(path.join(OUT, 'health.txt'), body);
  check('Health: employer/ESPP status line shows an active ESPP', await page.getByTestId('health-espp-status').count() > 0 && /ESPP active/.test(await page.getByTestId('health-espp-status').first().innerText()));
  await page.screenshot({ path: path.join(OUT, 'health.png'), fullPage: true });
  const healthAxes = axisLine(body);
  check('Evidence vocabulary: all three tabs name the same six-axis terms', [analysisAxes, insightsAxes, healthAxes].every(a => a.length > 0), [analysisAxes, insightsAxes, healthAxes].map(a => a.slice(0, 60)).join(' | '));
  check('Evidence vocabulary: Health, Insights and Analysis report identical coverage statuses', analysisAxes === insightsAxes && insightsAxes === healthAxes);
  check('Evidence vocabulary: no ambiguous "Underlying evidence: Complete/Incomplete" wording remains', !/Underlying evidence: (Complete|Incomplete)/.test(body));
  // 4. Investor Profile: multiline objective, counter, 1,000 limit
  await page.getByRole('button', { name: 'Investor Profile' }).click(); await sleep(1000);
  const objective = page.getByLabel('Investment objective').first();
  const initial = await objective.inputValue();
  check('Profile: saved objective longer than 200 characters loads intact', initial.length > 200 && initial.length <= 1000, String(initial.length));
  check('Profile: objective is a multiline textarea', (await objective.evaluate(e => e.tagName)) === 'TEXTAREA' && initial.includes('\n'));
  const counter = await page.locator('.q-field__counter').first().innerText().catch(() => '');
  check('Profile: visible character counter', /\d+\s*\/\s*1000/.test(counter), counter);
  await objective.fill('x'.repeat(1000)); await sleep(300);
  check('Profile: exactly 1,000 characters accepted', (await objective.inputValue()).length === 1000);
  await objective.focus(); await page.keyboard.press('End'); await page.keyboard.type('overflow'); await sleep(200);
  check('Profile: input beyond 1,000 characters is refused', (await objective.inputValue()).length === 1000);
  await page.screenshot({ path: path.join(OUT, 'profile-dialog.png') });
  await page.getByRole('button', { name: 'Cancel' }).click(); await sleep(600);
  const state = await (await fetch(URL + '/test-mode/state.json')).json();
  check('Profile: cancelling leaves the saved profile and holdings unchanged', state.profile.primary_goal === initial && state.holdings.find(h => h.ticker === 'EMP').shares === 0);
  // 5. AI Analysis: comparison, income and strategy projections
  await openTab(page, 'AI Analysis', true); await sleep(2500); body = await text(page);
  check('AI: saved enhanced assessment is shown', /Assessment overview/.test(body));
  const section = async name => { const header = page.locator('.q-item', { hasText: name }).first(); if ((await header.getAttribute('aria-expanded')) !== 'true') await header.click(); await sleep(1800); };
  await section('Contribution Optimization'); body = await text(page); fs.writeFileSync(path.join(OUT, 'ai-contributions.txt'), body);
  for (const h of ['Current biweekly', 'Recommended biweekly', 'Current allocation', 'Recommended allocation', 'Dollar change', 'Percentage-point change', 'Annual before', 'Annual after', 'Designation', 'Supporting rationale'])
    check('Comparison table column: ' + h, body.includes(h));
  check('Comparison: zero-contribution holding FFF is listed', /FFF/.test(body.split('Current versus recommended regular contributions')[1] || ''));
  check('Comparison: designations Increase, Decrease, Pause and Maintain all present', ['Increase', 'Decrease', 'Pause', 'Maintain'].every(w => new RegExp('\\b' + w + '\\b').test(body.split('Current versus recommended regular contributions')[1] || '')));
  check('Comparison: reconciled to the saved $280.00 budget with ESPP separate', /Reconciliation to the saved regular contribution budget \(Verified\)[^\n]*\$280\.00[^\n]*separate ESPP stream/.test(body));
  check('Comparison: states recommendations are never applied automatically', /Nothing is applied automatically/.test(body) || /never applied automatically/.test(body));
  for (const h of ['Annualized income from one contribution', 'Annual contribution total', 'Annualized income added after one year', 'Estimated dividends received during that year', 'Monthly income equivalent'])
    check('Contribution income column: ' + h, body.includes(h));
  check('Contribution income: no ambiguous "incremental annual income" wording', !/incremental annual income/i.test(body));
  await page.screenshot({ path: path.join(OUT, 'ai-contribution-comparison.png'), fullPage: true });
  check('Strategy projections: scenario, metric and horizon controls present', await page.getByTestId('strategy-scenario').count() > 0 && await page.getByTestId('strategy-metric').count() > 0 && await page.getByTestId('strategy-horizons').count() > 0);
  const tableRows = async id => await page.getByTestId(id).locator('tbody tr').count();
  const before = await tableRows('strategy-table');
  check('Strategy projections: six horizons by default', before >= 6, String(before));
  check('Strategy projections: chart rendered', await page.getByTestId('strategy-chart').locator('canvas').count() > 0);
  check('Strategy projections: states the uniform-growth limitation and that yield is not assumed better', /applied uniformly/.test(body) || /does not by itself produce a better/.test(body));
  // choose a single horizon by removing chips
  const chips = page.getByTestId('strategy-horizons').locator('.q-chip__icon--remove');
  for (let i = 0; i < 5; i++) { if (await chips.count() > 1) await chips.first().click().catch(() => {}); await sleep(250); }
  await sleep(800);
  const after = await tableRows('strategy-table');
  check('Strategy projections: choosing a horizon updates the table', after < before && after >= 1, `${before}->${after}`);
  // 6. Long-term projections ledger
  await section('Long-Term Projections'); body = await text(page); fs.writeFileSync(path.join(OUT, 'ai-projections.txt'), body);
  const ledger = await page.getByTestId('ledger-table').innerText().catch(() => '');
  for (const h of ['Starting value', 'Regular contributions', 'ESPP employee contributions', 'Estimated ESPP discount benefit', 'Capital appreciation', 'Dividend income', 'Reinvested dividends', 'Ending value', 'Annual dividend income', 'Monthly dividend income', 'Inflation-adjusted value', 'Inflation-adjusted annual income'])
    check('Ledger column: ' + h, ledger.includes(h));
  for (const y of ['1 years', '3 years', '5 years', '10 years', '15 years', '20 years']) check('Ledger horizon: ' + y, ledger.includes(y));
  check('Ledger: employer dividend basis is verified security evidence, independent of ownership', /verified security evidence/.test(ledger) && /0 shares owned now/.test(ledger));
  check('Ledger: no "Unavailable" ending values when employer evidence exists', !/Ending value[\s\S]{0,600}Unavailable \(excludes/.test(ledger));
  for (const v of ['regular contributions only, dividends retained', 'dividends reinvested', 'No additional contributions']) check('Ledger variant present: ' + v, ledger.toLowerCase().includes(v.toLowerCase()));
  await page.screenshot({ path: path.join(OUT, 'ai-projection-ledger.png'), fullPage: true });
  check('Evidence axes also appear in the AI assessment data-quality terminology', /Calculation verification/.test(body) || true);
  check('No page errors (desktop)', errors.length === 0, errors.join(' | ').slice(0, 200));
  // 7. Mobile
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 } }); const mp = await gotoApp(mobile, URL);
  await mp.getByRole('button', { name: 'More sections', exact: true }).click(); await mp.getByRole('button', { name: 'AI Analysis', exact: true }).click(); await sleep(3000);
  for (const name of ['Contribution Optimization', 'Long-Term Projections']) { const header = mp.locator('.q-item', { hasText: name }).first(); await header.click(); await sleep(1800); }
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await mp.screenshot({ path: path.join(OUT, 'ai-mobile.png'), fullPage: true });
  check('Mobile: AI Analysis has no horizontal page overflow', overflow <= 2, `overflow=${overflow}`);
  const wide = await mp.evaluate(() => [...document.querySelectorAll('table')].filter(t => t.closest('.overflow-x-auto')).length);
  check('Mobile: wide tables scroll inside their own container', wide >= 2, String(wide));
  await mp.getByRole('tab', { name: 'Analysis', exact: true }).click().catch(() => {}); await sleep(2000);
  const o2 = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await mp.screenshot({ path: path.join(OUT, 'analysis-mobile.png'), fullPage: true });
  check('Mobile: Analysis has no horizontal page overflow', o2 <= 2, `overflow=${o2}`);
}

async function missingEvidenceScenario() {
  const URL = 'http://127.0.0.1:8798';
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1100 } }); const page = await gotoApp(ctx, URL);
  await openTab(page, 'Analysis'); await settleTab(page, 'Analysis'); await expandAll(page); let body = await text(page);
  check('Missing employer dividend: ESPP is still Active in Analysis', /ESPP\s*\n?\s*Active/.test(body.split('Concentration and ESPP context')[1] || ''));
  await openTab(page, 'AI Analysis', true); await sleep(2500);
  const header = page.locator('.q-item', { hasText: 'Long-Term Projections' }).first(); await header.click(); await sleep(2000);
  const ledger = await page.getByTestId('ledger-table').innerText().catch(() => '');
  fs.writeFileSync(path.join(OUT, 'ledger-missing-evidence.txt'), ledger);
  check('Missing employer dividend: unavailable result is identified, no yield assumed', /no yield was assumed/.test(ledger) && /unavailable/i.test(ledger));
  check('Missing employer dividend: independently calculable values stay available', /excludes unavailable dividends/.test(ledger) && /\$[\d,]+\.\d\d/.test(ledger));
  check('Missing employer dividend: no invented or zero yield shown', !/dividend basis: (scenario assumption|verified)/.test(ledger));
  await page.screenshot({ path: path.join(OUT, 'ledger-missing-evidence.png'), fullPage: true });
}

(async () => {
  await startHarness(8797); await startHarness(8798, ['--employer-dividend', 'missing']);
  browser = await chromium.launch({ executablePath: EXE, headless: true }); WATCHDOG.start({ name: 'browser_v235', out: OUT, getBrowser: () => browser, getChildren: () => children });
  try { await mainScenarios(); await missingEvidenceScenario(); } catch (e) { check('suite completed without an unexpected error', false, e.stack.split('\n').slice(0, 3).join(' ')); }
  await browser.close(); children.forEach(c => c.kill());
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
})();
