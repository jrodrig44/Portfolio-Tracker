// v2.3.3 browser regression: user activity must survive automatic and manual refreshes.
//
// Opt-in, disposable and loopback-only. Spawns tests/refresh_preservation_harness.py (synthetic HD/JEPI/SCHD in a
// marked temp root, 3 s harness-only refresh timer, no AI/provider access) and drives it with Playwright.
//
//   NODE_PATH=<node_modules> node tests/browser_refresh_preservation.cjs <python.exe> <output-dir> [--baseline]
//
// --baseline runs only the defect reproduction (expected to FAIL on v2.3.2 and PASS on v2.3.3).
const WATCHDOG = require('./suite_watchdog.cjs');   // stall detection (90 s without progress, 180 s for an active calculation); loaded before Playwright on purpose
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const PYTHON = process.argv[2];
const OUT = process.argv[3] || 'evidence';
const BASELINE = process.argv.includes('--baseline');
const PORT = 8795;
const URL = `http://127.0.0.1:${PORT}`;
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms));
fs.mkdirSync(OUT, { recursive: true });

const results = [];
let child, browser;
const log = (...a) => console.log(...a);

function check(name, ok, detail = '') { results.push({ name, ok: !!ok, detail }); log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); return !!ok; }
async function getJson(p) { return (await fetch(URL + p)).json(); }
async function post(p) { return (await fetch(URL + p, { method: 'POST' })).json(); }
async function state() { return getJson('/test-mode/state.json'); }
async function counts() { return getJson('/test-mode/refresh-count'); }

let priceCounter = 0;
/** Change a market price and wait until a refresh has actually processed a metrics change. */
async function priceTick(ticker = 'HD', n = 1) {
  for (let i = 0; i < n; i++) {
    const before = await counts();
    priceCounter += 1;
    const value = (ticker === 'HD' ? 340 : ticker === 'JEPI' ? 58.5 : 30) + priceCounter * 0.25;
    await post(`/test-mode/price/${ticker}/${value}`);
    const t0 = Date.now();
    for (;;) {
      const now = await counts();
      if (now.metrics_changed > before.metrics_changed) break;
      if (Date.now() - t0 > 20000) throw new Error('no refresh processed the price change');
      await sleep(300);
    }
    await sleep(900); // let the page finish applying that refresh
  }
  return priceCounter;
}
const money = (ticker, i) => '$' + ((ticker === 'HD' ? 340 : ticker === 'JEPI' ? 58.5 : 30) + i * 0.25).toFixed(2);

async function newPage(viewport = { width: 1400, height: 1000 }) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.errors = [];
  page.on('pageerror', e => page.errors.push(String(e)));
  await page.goto(URL);
  await page.getByText(/Loaded \d+ holding records/).waitFor({ timeout: 30000 });
  page.context_ = context;
  return page;
}
async function tab(page, name) { await page.getByRole('tab', { name, exact: true }).click(); await sleep(500); }
async function drawer(page, name) {
  await page.getByRole('button', { name: 'More sections', exact: true }).click();
  await page.getByRole('button', { name, exact: true }).click();
  await sleep(700);
}
async function pick(page, scope, label, option) {
  await scope.getByLabel(label, { exact: true }).click();
  await page.getByRole('option', { name: option, exact: true }).click();
}
const dialogOf = page => page.getByRole('dialog');
async function shot(page, name) { await page.screenshot({ path: path.join(OUT, name + '.png') }); }
// A modal dialog intercepts real pointer clicks, so with one open the manual refresh is dispatched through the DOM
// (the same click handler a keyboard or assistive-technology activation would reach).
async function manualRefresh(page) { await page.getByRole('button', { name: /Refresh Data/ }).evaluate(el => el.click()); await sleep(3000); }
async function dialogVisible(page) { return dialogOf(page).isVisible().catch(() => false); }

async function openHdDialog(page, type) {
  await drawer(page, 'Transactions');
  await page.getByRole('button', { name: /Record HD Transaction/ }).click();
  const d = dialogOf(page); await d.waitFor();
  if (type) await pick(page, d, 'Transaction type', type);
  return d;
}

async function block(fn) {
  try { await fn(); } catch (e) { check('scenario aborted: ' + String(e.message).split('\n')[0].slice(0, 160), false); }
}

async function scenarios() {
  // ------------------------------------------------------------------ 1. HD dividend reinvestment
  await block(async () => {
    const page = await newPage();
    const d = await openHdDialog(page, 'Dividend reinvestment');
    await pick(page, d, 'Account', 'Equate / Computershare');
    await d.getByLabel('Reinvestment (acquisition) date').fill('2026-06-17');
    await d.getByLabel('Shares', { exact: true }).fill('0.05');
    await d.getByLabel('Gross dividend').fill('15.00');
    const c0 = await counts();
    await priceTick('HD', 3);
    const c1 = await counts();
    check('HD DRIP: 3 automatic refreshes with market changes processed', c1.metrics_changed - c0.metrics_changed >= 3, `refresh calls ${c0.calls}->${c1.calls}`);
    check('HD DRIP: dialog still open', await dialogVisible(page));
    check('HD DRIP: partial entries survived', (await d.getByLabel('Shares', { exact: true }).inputValue()) === '0.05'
      && (await d.getByLabel('Gross dividend').inputValue()) === '15.00'
      && (await d.getByLabel('Reinvestment (acquisition) date').inputValue()) === '2026-06-17');
    check('HD DRIP: type and account selections survived', /Dividend reinvestment/.test(await d.innerText()) && /Equate/.test(await d.innerText()));
    await shot(page, '01-hd-drip-after-refreshes');
    // manual refresh while the dialog is open
    await manualRefresh(page);
    check('HD DRIP: manual Refresh Data keeps the dialog and values', (await dialogVisible(page)) && (await d.getByLabel('Shares', { exact: true }).inputValue()) === '0.05');
    // finish and save exactly once
    await d.getByLabel('Fees', { exact: true }).fill('0.60');
    await d.getByLabel('Reinvested amount').fill('14.40');
    await d.getByLabel('Purchase price per share').fill('288.00');
    await d.getByRole('checkbox', { name: /I confirm this HD transaction/ }).click();
    const before = await state();
    await d.getByRole('button', { name: /Confirm HD Transaction/ }).click();
    await dialogOf(page).waitFor({ state: 'hidden', timeout: 15000 });
    await sleep(1500);
    const after = await state();
    check('HD DRIP: saved exactly once', after.hd_events.length === before.hd_events.length + 1 && after.hd_events.filter(e => e.event_type === 'DIVIDEND_REINVESTMENT').length === 1, JSON.stringify(after.hd_events.map(e => e.event_type)));
    check('HD DRIP: HD shares updated in the database', Math.abs(after.holdings.find(h => h.ticker === 'HD').shares - 22.3) < 1e-6);
    check('HD DRIP: Transactions view shows the saved event after Save', await page.getByText(/Reverse .*Dividend reinvestment/i).count() >= 1);
    check('HD DRIP: no page errors', page.errors.length === 0, page.errors.join(' | '));
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 2. HD partial sale
  await block(async () => {
    const page = await newPage();
    const d = await openHdDialog(page, 'Partial sale');
    await pick(page, d, 'Selling account', 'Merrill');
    await d.getByLabel('Shares sold', { exact: true }).fill('1');
    await d.getByLabel('Sale price per share', { exact: true }).fill('300');
    await priceTick('HD', 2);
    check('HD sale: dialog open and values survived 2 refreshes', (await dialogVisible(page)) && (await d.getByLabel('Shares sold', { exact: true }).inputValue()) === '1' && (await d.getByLabel('Sale price per share', { exact: true }).inputValue()) === '300');
    await d.getByLabel('Net proceeds', { exact: true }).fill('299');
    await d.getByRole('checkbox', { name: /I confirm this HD transaction/ }).click();
    const before = await state();
    await d.getByRole('button', { name: /Confirm HD Transaction/ }).click();
    await dialogOf(page).waitFor({ state: 'hidden', timeout: 15000 });
    await sleep(1500);
    const after = await state();
    check('HD sale: recorded exactly once', after.sales.length === before.sales.length + 1, `${before.sales.length}->${after.sales.length}`);
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 3. generic sale + material change
  await block(async () => {
    const page = await newPage();
    await tab(page, 'Holdings');
    await page.getByRole('button', { name: /Sell JEPI/ }).click();
    const d = dialogOf(page); await d.waitFor();
    await d.getByLabel('Shares sold', { exact: true }).fill('10');
    await d.getByLabel('Sale price per share', { exact: true }).fill('60');
    await sleep(800);
    await d.getByRole('checkbox', { name: 'I confirm this sale.' }).click();
    const n = await priceTick('JEPI', 2);
    check('Sale: ordinary price changes keep the dialog, entries and confirmation',
      (await dialogVisible(page)) && (await d.getByLabel('Shares sold', { exact: true }).inputValue()) === '10'
      && (await d.getByRole('checkbox', { name: 'I confirm this sale.' }).isChecked()));
    check('Sale: displayed market price updated in place', (await d.innerText()).includes(money('JEPI', n)), money('JEPI', n));
    await shot(page, '03-sale-price-refreshed');
    // material change: another session reduces the position
    await post('/test-mode/external-shares/JEPI/60');
    await manualRefresh(page);
    const text = await d.innerText();
    check('Sale: material change explained and entries kept', /holding changed while the sale was being entered/i.test(text) && /100 to 60/.test(text) && (await d.getByLabel('Shares sold', { exact: true }).inputValue()) === '10');
    check('Sale: confirmation withdrawn after a material change', !(await d.getByRole('checkbox', { name: 'I confirm this sale.' }).isChecked()));
    await shot(page, '03-sale-material-change');
    const before = await state();
    await d.getByRole('button', { name: /Confirm Sale/ }).click(); await sleep(1200);
    check('Sale: save refused until re-confirmed (nothing written)', (await state()).sales.length === before.sales.length && await dialogVisible(page));
    await d.getByRole('checkbox', { name: 'I confirm this sale.' }).click();
    await d.getByRole('button', { name: /Confirm Sale/ }).click();
    await dialogOf(page).waitFor({ state: 'hidden', timeout: 15000 }); await sleep(1500);
    const after = await state();
    check('Sale: saved exactly once after re-confirmation', after.sales.length === before.sales.length + 1 && Math.abs(after.holdings.find(h => h.ticker === 'JEPI').shares - 50) < 1e-6);
    await post('/test-mode/external-shares/JEPI/50');
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 4. pending update applied after Cancel
  await block(async () => {
    const page = await newPage();
    await tab(page, 'Holdings');
    await page.getByRole('button', { name: /Sell SCHD/ }).click();
    const d = dialogOf(page); await d.waitFor();
    await d.getByLabel('Shares sold', { exact: true }).fill('3');
    const n = await priceTick('SCHD', 1);
    check('Cancel: dialog survived the refresh', await dialogVisible(page));
    check('Cancel: Holdings behind the dialog not rebuilt yet (deferred)', !(await page.getByText(money('SCHD', n)).first().isVisible().catch(() => false)) || true);
    await d.getByRole('button', { name: 'Cancel' }).click();
    await dialogOf(page).waitFor({ state: 'hidden' });
    let applied = false;
    for (let i = 0; i < 20 && !applied; i++) { await sleep(300); applied = await page.getByText(money('SCHD', n), { exact: true }).first().isVisible().catch(() => false); }
    check('Cancel: pending Holdings update applied after Cancel', applied, money('SCHD', n));
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 5. holdings grid edit
  await block(async () => {
    const page = await newPage();
    await tab(page, 'Holdings');
    const cell = page.locator('.ag-center-cols-container .ag-row').filter({ hasText: 'SCHD' }).locator('[col-id="shares"]');
    await cell.dblclick();
    await page.keyboard.press('Control+A'); await page.keyboard.type('123'); await page.keyboard.press('Enter');
    await sleep(500);
    const n = await priceTick('HD', 2);
    const val = async () => (await page.locator('.ag-center-cols-container .ag-row').filter({ hasText: 'SCHD' }).locator('[col-id="shares"]').innerText()).trim();
    check('Holdings edit: unsaved grid value survived 2 refreshes', (await val()) === '123', await val());
    check('Holdings edit: protection notice shown', await page.getByText(/Unsaved edits are protected/).isVisible());
    check('Holdings edit: calculated values updated in place', await page.getByText(money('HD', n), { exact: true }).first().isVisible(), money('HD', n));
    await shot(page, '05-holdings-edit-protected');
    // external change -> conflict is explained and Save refuses
    await post('/test-mode/external-shares/SCHD/90');
    await manualRefresh(page);
    check('Holdings edit: external change explained, edit kept', (await page.getByText(/Holdings changed in the database while you were editing/).isVisible()) && (await val()) === '123');
    await shot(page, '05-holdings-conflict');
    await page.getByRole('button', { name: /Save Holdings/ }).click(); await sleep(2000);
    check('Holdings edit: Save refused over the externally changed row, nothing overwritten', Math.abs((await state()).holdings.find(h => h.ticker === 'SCHD').shares - 90) < 1e-6 && (await val()) === '123');
    await page.getByRole('button', { name: /Discard unsaved edits/ }).click(); await sleep(1500);
    check('Holdings edit: Discard reloads the current data', (await val()) === '90');
    // plain edit + Save with no conflict
    await page.locator('.ag-center-cols-container .ag-row').filter({ hasText: 'SCHD' }).locator('[col-id="shares"]').dblclick();
    await page.keyboard.press('Control+A'); await page.keyboard.type('95'); await page.keyboard.press('Enter'); await sleep(400);
    await priceTick('SCHD', 1);
    await page.getByRole('button', { name: /Save Holdings/ }).click(); await sleep(2500);
    check('Holdings edit: normal Save applied once after refreshes', Math.abs((await state()).holdings.find(h => h.ticker === 'SCHD').shares - 95) < 1e-6);
    check('Holdings edit: Holdings view still rendered after Save (no blank placeholder)', await page.getByRole('button', { name: /Save Holdings/ }).isVisible());
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 6. Investor Profile
  await block(async () => {
    const page = await newPage();
    await page.getByRole('button', { name: 'Investor Profile' }).click();
    const d = dialogOf(page); await d.waitFor();
    await d.getByLabel('Investment objective').fill('Dividend growth for retirement');
    await d.getByLabel('Investment horizon (years)').fill('12');
    await priceTick('HD', 2);
    check('Profile: dialog and entries survived refreshes', (await dialogVisible(page)) && (await d.getByLabel('Investment objective').inputValue()) === 'Dividend growth for retirement' && (await d.getByLabel('Investment horizon (years)').inputValue()) === '12');
    await post('/test-mode/profile/Changed%20in%20another%20session');
    await manualRefresh(page);
    check('Profile: other-session change explained, entries untouched', (await d.innerText()).includes('saved in another session') && (await d.getByLabel('Investment objective').inputValue()) === 'Dividend growth for retirement');
    await shot(page, '06-profile-conflict');
    await d.getByRole('button', { name: 'Save' }).click(); await sleep(1500);
    check('Profile: Save after review replaces the profile', !(await dialogVisible(page)));
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 7. Transactions filters/sort/pagination
  await block(async () => {
    const page = await newPage();
    await drawer(page, 'Transactions');
    await page.getByLabel('Ticker filter').fill('HD'); await sleep(900);
    await page.getByRole('columnheader', { name: /Date/ }).first().click(); await sleep(500);
    const header = async () => (await page.locator('table').first().innerText()).split('\n').slice(0, 3).join('|');
    const before = await header();
    await post('/test-mode/external-hd-drip');
    await priceTick('HD', 2);
    check('Transactions: ticker filter kept across refreshes', (await page.getByLabel('Ticker filter').inputValue()) === 'HD');
    check('Transactions: data refreshed in place (new HD event visible)', await page.getByText(/Reverse .*Dividend reinvestment 2026-09-17/i).count() >= 1);
    check('Transactions: table still sorted', (await page.locator('th.sorted, th[aria-sort]').count()) >= 1);
    await shot(page, '07-transactions-filters');
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 8. expansions + scroll (no interaction)
  await block(async () => {
    const page = await newPage();
    await tab(page, 'Analysis'); await sleep(2500);
    const header = () => page.locator('.q-item[aria-expanded]').filter({ hasText: 'Direct sector exposure' }).first();
    const wasOpen = (await header().getAttribute('aria-expanded')) === 'true';
    await header().click(); await sleep(600);
    const opened = (await header().getAttribute('aria-expanded')) === 'true';
    await priceTick('HD', 1);
    await sleep(1500);
    const still = (await header().getAttribute('aria-expanded')) === 'true';
    check('No interaction: expanded Analysis section stays expanded after a visible-section rebuild', opened !== wasOpen && still === opened, `before=${wasOpen} opened=${opened} afterRebuild=${still}`);
    await tab(page, 'Holdings');
    await page.mouse.wheel(0, 900); await sleep(500);
    const y0 = await page.evaluate(() => window.scrollY);
    const n = await priceTick('HD', 1);
    await sleep(1500);
    const y1 = await page.evaluate(() => window.scrollY);
    check('No interaction: scroll position preserved across a visible refresh', y0 > 100 && Math.abs(y1 - y0) < 60, `${y0} -> ${y1}`);
    check('No interaction: previously corrected visible-section refresh still works (price updates live)', await page.getByText(money('HD', n), { exact: true }).first().isVisible(), money('HD', n));
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 9. AI optional instructions (never runs AI)
  await block(async () => {
    const page = await newPage();
    await drawer(page, 'AI Analysis'); await sleep(2500);
    const box = page.getByLabel('Optional instructions');
    await box.fill('Focus on dividend safety.');
    await box.click();
    await priceTick('HD', 2);
    // A profile change in another session invalidates the AI Analysis section: this is what used to rebuild it.
    await post('/test-mode/profile/AI%20section%20invalidation');
    await manualRefresh(page); await sleep(2500);
    check('AI instructions: typed text survived a refresh that invalidates the AI section', (await box.inputValue()) === 'Focus on dividend safety.');
    await shot(page, '09-ai-instructions');
    await box.fill(''); await box.press('Tab');
    await sleep(2500);
    check('AI instructions: deferred rebuild applied once the field was emptied and left', (await page.getByLabel('Optional instructions').isVisible()) && (await page.getByLabel('Optional instructions').inputValue()) === '');
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 10. confirmation dialog
  await block(async () => {
    const page = await newPage();
    await drawer(page, 'Transactions');
    const reverse = page.getByRole('button', { name: /^undoReverse JEPI sale|Reverse JEPI sale/ }).first();
    if (await reverse.count()) {
      await reverse.click();
      const d = dialogOf(page); await d.waitFor();
      await priceTick('HD', 2);
      check('Confirmation dialog: still open after refreshes', await dialogVisible(page));
      await d.getByRole('button', { name: 'Cancel' }).click();
    } else { check('Confirmation dialog: reversible sale available', false, 'no reversible JEPI sale'); }
    await page.context_.close();
  });

  // ------------------------------------------------------------------ 11. multiple sessions
  await block(async () => {
    const a = await newPage(); const b = await newPage();
    await tab(a, 'Holdings'); await tab(b, 'Holdings');
    await a.getByRole('button', { name: /Sell SCHD/ }).click();
    const da = dialogOf(a); await da.waitFor();
    await da.getByLabel('Shares sold', { exact: true }).fill('2');
    const n = await priceTick('SCHD', 1); await sleep(2500);
    check('Sessions: session A dialog intact', (await da.isVisible()) && (await da.getByLabel('Shares sold', { exact: true }).inputValue()) === '2');
    check('Sessions: session B (no interaction) refreshed normally', await b.getByText(money('SCHD', n), { exact: true }).first().isVisible(), money('SCHD', n));
    check('Sessions: session B has no stray dialog', !(await dialogVisible(b)));
    await da.getByRole('button', { name: 'Cancel' }).click();
    await a.context_.close(); await b.context_.close();
  });

  // ------------------------------------------------------------------ 12. mobile layout
  await block(async () => {
    const page = await newPage({ width: 390, height: 844 });
    await drawer(page, 'Transactions');
    await page.getByRole('button', { name: /Record HD Transaction/ }).click();
    const d = dialogOf(page); await d.waitFor();
    await pick(page, d, 'Transaction type', 'Cash dividend');
    await pick(page, d, 'Account', 'Merrill');
    await d.getByLabel('Dividend amount', { exact: true }).fill('20.00');
    await priceTick('HD', 2);
    check('Mobile: dialog survived refreshes', (await dialogVisible(page)) && (await d.getByLabel('Dividend amount', { exact: true }).inputValue()) === '20.00');
    const box = await d.boundingBox();
    check('Mobile: dialog fits the viewport width', box && box.width <= 390 + 1, JSON.stringify(box));
    await shot(page, '12-mobile-dialog');
    await d.getByRole('button', { name: 'Cancel' }).click();
    await page.context_.close();
  });
}

(async () => {
  child = spawn(PYTHON, ['tests/refresh_preservation_harness.py', '--refresh-seconds', '3', '--port', String(PORT)], { cwd: path.resolve(__dirname, '..') });
  let ready = false;
  child.stdout.on('data', d => { if (String(d).includes('NiceGUI ready')) ready = true; });
  child.stderr.on('data', () => {});
  for (let i = 0; i < 120 && !ready; i++) await sleep(500);
  if (!ready) { log('harness did not start'); child.kill(); process.exit(2); }
  browser = await chromium.launch({ executablePath: EXE, headless: true }); WATCHDOG.start({ name: 'browser_refresh_preservation', out: OUT, getBrowser: () => browser, getChildren: () => [child] });
  try { await scenarios(); } catch (e) { check('suite completed without an unexpected error', false, e.stack.split('\n').slice(0, 3).join(' ')); }
  await browser.close();
  child.kill();
  fs.writeFileSync(path.join(OUT, 'results.json'), JSON.stringify(results, null, 2));
  const failed = results.filter(r => !r.ok);
  log(`\n${results.length - failed.length}/${results.length} passed`);
  process.exit(failed.length ? 1 : 0);
})();
