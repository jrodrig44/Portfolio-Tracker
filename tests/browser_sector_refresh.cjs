// v2.3.4 browser regression: automatic fund-sector refresh, presentation, AI preflight, interaction protection.
//   NODE_PATH=<node_modules> node tests/browser_sector_refresh.cjs <python.exe> <output-dir>
// Disposable, loopback-only, synthetic data and a fake Yahoo; no provider/AI/SEC access.
const WATCHDOG = require('./suite_watchdog.cjs');   // stall detection (90 s without progress, 180 s for an active calculation); loaded before Playwright on purpose
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-sector';
const PORT = 8796; const URL = `http://127.0.0.1:${PORT}`;
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms)); fs.mkdirSync(OUT, { recursive: true });
const results = []; let child, browser;
function check(name, ok, detail = '') { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); }
const getJson = async p => (await fetch(URL + p)).json(); const reqs = async () => (await getJson('/test-mode/sector-requests')).requests; const post = async p => (await fetch(URL + p, { method: 'POST' })).json();
const total = r => Object.values(r).reduce((a, b) => a + b, 0);
async function expandAll(page) { for (let i = 0; i < 6; i++) { const c = page.locator('.q-item[aria-expanded="false"]'); const n = await c.count(); if (!n) break; for (let k = 0; k < n; k++) { await c.nth(0).click({ timeout: 2000 }).catch(() => {}); await sleep(120); } } }
async function openTab(page, name, drawer) { if (drawer) { await page.getByRole('button', { name: 'More sections', exact: true }).click(); await page.getByRole('button', { name, exact: true }).click(); } else await page.getByRole('tab', { name, exact: true }).click(); await sleep(2500); }
async function text(page) { return page.evaluate(() => document.body.innerText); }

async function scenarios() {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } }); const page = await ctx.newPage();
  const errors = []; page.on('pageerror', e => errors.push(String(e)));
  await page.goto(URL); await page.getByText(/Loaded \d+ holding records/).waitFor({ timeout: 30000 }); await sleep(4000);
  // 1. start-up retrieval without any manual action
  let req = await reqs();
  check('Startup: fund sectors retrieved automatically', total(req) >= 1, JSON.stringify(req));
  check('Startup: each fund requested exactly once', Object.values(req).every(n => n === 1), JSON.stringify(req));
  await openTab(page, 'Analysis'); await expandAll(page);
  let body = await text(page); fs.writeFileSync(path.join(OUT, 'analysis.txt'), body); await page.screenshot({ path: path.join(OUT, 'analysis.png'), fullPage: true });
  check('Analysis: combined sector exposure table present', /Combined sector exposure/i.test(body) && /Fund look-through/i.test(body));
  check('Analysis: no currency-formatted coverage percentage', !/Coverage[^\n]*\$/.test(body));
  check('Analysis: no $0.00 unresolved noise rows', !/Unresolved[^\n]*\$0\.00\s*$/m.test(body));
  // 2. idle: worker must not re-request fresh data
  await sleep(8000); req = await reqs();
  check('Worker: no duplicate requests while evidence is fresh', Object.values(req).every(n => n === 1), JSON.stringify(req));
  // 3. expiry -> worker renews each fund once
  await post('/test-mode/age-sectors'); await sleep(8000); req = await reqs();
  check('Expiry: worker renewed expired data once per fund', Object.values(req).every(n => n === 2), JSON.stringify(req));
  // 4. failure keeps old data, labelled expired, bounded retries
  await post('/test-mode/yahoo-mode/fail'); await post('/test-mode/age-sectors'); await post('/test-mode/clear-sector-outcomes'); await sleep(9000);
  const failed = await reqs();
  check('Failure: one attempt per fund, no retry storm', Object.values(failed).every((n, i) => n <= Object.values(req)[i] + 1), JSON.stringify(failed));
  await openTab(page, 'Insights'); await expandAll(page); body = await text(page);
  fs.writeFileSync(path.join(OUT, 'insights-expired.txt'), body);
  check('Failure: expired evidence is labelled, not shown as current', /Expired/i.test(body));
  await post('/test-mode/yahoo-mode/ok');
  // 5. interaction protection: open profile dialog, type, let a sector renewal happen
  await page.getByRole('button', { name: 'Investor Profile' }).click(); await sleep(800);
  const field = page.getByLabel(/Investment objective|Primary goal/i).first();
  await field.fill('keep this entry'); const beforeReq = total(await reqs());
  await post('/test-mode/age-sectors'); await post('/test-mode/clear-sector-outcomes'); await sleep(8000);
  const afterReq = total(await reqs());
  check('Interaction: a sector renewal happened during the open dialog', afterReq > beforeReq, `${beforeReq}->${afterReq}`);
  check('Interaction: dialog still open with the typed entry', (await field.inputValue().catch(() => '')) === 'keep this entry');
  await page.keyboard.press('Escape'); await sleep(500);
  // 6. AI status + preflight (never reaches the provider)
  await openTab(page, 'AI Analysis', true); body = await text(page); await page.screenshot({ path: path.join(OUT, 'ai.png'), fullPage: true });
  check('AI: "Not yet analyzed" shown without a timestamp', /AI assessment: Not yet analyzed/.test(body) && !/Not yet analyzed[^\n]*Captured/.test(body));
  check('AI: incomplete-profile warning with direct link', await page.getByTestId('profile-incomplete').count() > 0 && /Complete Investor Profile/i.test(body));
  await page.getByRole('button', { name: 'Run AI Analysis' }).click(); await sleep(6000);
  const pre = page.getByTestId('ai-preflight');
  check('AI: preflight explains unavailable outputs before spending credits', await pre.count() > 0 && /unavailable/i.test(await pre.innerText().catch(() => '')));
  await page.screenshot({ path: path.join(OUT, 'ai-preflight.png') });
  await page.getByRole('button', { name: 'Cancel' }).click(); await sleep(800);
  check('AI: cancelling the preflight starts nothing', await pre.count() === 0 || !(await pre.isVisible().catch(() => false)));
  // 7. Health
  await openTab(page, 'Health'); await expandAll(page); body = await text(page);
  fs.writeFileSync(path.join(OUT, 'health.txt'), body); await page.screenshot({ path: path.join(OUT, 'health.png'), fullPage: true });
  const repeats = (body.match(/Component Membership\tPASS/g) || []).length;
  check('Health: full verification table is not repeated per section', repeats <= 1, `repeats=${repeats}`);
  check('Health: no calculation discrepancy on a consistent portfolio', !/Calculation discrepancy/.test(body));
  check('Health: no percent-as-currency in data completeness', !/(Unresolved|Missing)[^\n]*\$\d/.test(body.split('Data completeness')[1] || ''));
  check('No page errors', errors.length === 0, errors.join(' | ').slice(0, 200));
  // 8. mobile
  const m = await browser.newContext({ viewport: { width: 390, height: 844 } }); const mp = await m.newPage();
  await mp.goto(URL); await mp.getByText(/Loaded \d+ holding records/).waitFor({ timeout: 30000 }); await sleep(2500);
  await mp.getByRole('tab', { name: 'Analysis', exact: true }).click(); await sleep(2500); await expandAll(mp);
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await mp.screenshot({ path: path.join(OUT, 'analysis-mobile.png'), fullPage: true });
  check('Mobile: Analysis has no horizontal page overflow', overflow <= 2, `overflow=${overflow}`);
}

(async () => {
  child = spawn(PYTHON, ['tests/refresh_preservation_harness.py', '--refresh-seconds', '3', '--port', String(PORT), '--worker'], { cwd: path.resolve(__dirname, '..') });
  let ready = false; child.stdout.on('data', d => { if (String(d).includes('NiceGUI ready')) ready = true; }); child.stderr.on('data', () => {});
  for (let i = 0; i < 120 && !ready; i++) await sleep(500);
  if (!ready) { console.log('harness did not start'); child.kill(); process.exit(2); }
  browser = await chromium.launch({ executablePath: EXE, headless: true }); WATCHDOG.start({ name: 'browser_sector_refresh', out: OUT, getBrowser: () => browser, getChildren: () => [child] });
  try { await scenarios(); } catch (e) { check('suite completed without an unexpected error', false, e.stack.split('\n').slice(0, 3).join(' ')); }
  await browser.close(); child.kill();
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
})();
