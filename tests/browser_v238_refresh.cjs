// v2.3.8 browser regression: the Strategy Lab editors survive the REAL 20-second page refresh (production timer), desktop and mobile.
//   NODE_PATH=<node_modules> node tests/browser_v238_refresh.cjs <python.exe> <output-dir>
//
// Disposable, loopback-only, synthetic data (tests/v238_harness.py with V238_HARNESS_REFRESH_SECONDS=production: the application's own 20 s constant is NOT overridden).
// No provider, SEC or AI request is possible.  A "processed refresh" is one where the page's timer ran a refresh that reported changed market data (the harness counts them),
// so every refresh below really rebuilt the cached views; at least three are processed during each active editing session.
//
// Rule of this suite: a section is opened ONCE, by a real click, before the edit.  Nothing between the first edit and the last assertion re-opens, re-selects or re-types
// anything; if a refresh collapsed a section, replaced a field or moved the selection, the assertion fails (no helper hides it).
const WATCHDOG = require('./suite_watchdog.cjs');   // loaded before Playwright on purpose
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-v238-refresh';
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms)); fs.mkdirSync(OUT, { recursive: true });
const results = []; let browser; let child = null; let ROOT = null;
function check(name, ok, detail = '') { results.push(!!ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); }
const tid = (page, id) => page.getByTestId(id);
const input = (page, id) => page.locator(`input[data-testid=${id}], [data-testid=${id}] input`).first();
const area = (page, id) => page.locator(`textarea[data-testid=${id}], [data-testid=${id}] textarea`).first();
const STATE = path.join(OUT, 'harness-state.json');
async function startHarness(port) {
  fs.rmSync(STATE, { force: true });
  child = spawn(PYTHON, ['tests/v238_harness.py', '--port', String(port), '--state-file', STATE], { cwd: path.resolve(__dirname, '..'), env: { ...process.env, V238_HARNESS_REFRESH_SECONDS: 'production', PORTFOLIO_TRACKER_SKIP_DOTENV: '1' } });
  let ready = false, log = ''; child.stdout.on('data', d => { log += d; if (String(d).includes('NiceGUI ready')) ready = true; }); child.stderr.on('data', d => { log += d; fs.appendFileSync(path.join(OUT, 'harness.log'), d); });
  for (let i = 0; i < 240 && !ready; i++) await sleep(500);
  if (!ready) { console.log('harness did not start\n' + log.slice(-1500)); process.exit(2); }
  ROOT = JSON.parse(fs.readFileSync(STATE, 'utf8')).root;
}
const getJson = async url => (await fetch(url)).json();
const post = async url => (await fetch(url, { method: 'POST' })).json();
let priceN = 0;
// Change a (fake) provider price, then wait until the page timer has PROCESSED a refresh that saw changed metrics.  Reading counters only; the page is not touched.
async function processedRefresh(URL) {
  const before = await getJson(URL + '/test-mode/refresh-count'); priceN += 1;
  await post(`${URL}/test-mode/price/AAA/${(56 + priceN * 0.37).toFixed(2)}`);
  const t0 = Date.now();
  for (;;) {
    const now = await getJson(URL + '/test-mode/refresh-count');
    if (now.metrics_changed > before.metrics_changed) { await sleep(3500); return now.metrics_changed; }   // let the page finish applying that refresh
    if (Date.now() - t0 > 60000) throw new Error('no refresh processed the price change within 60 s');
    await sleep(500);
  }
}
async function expanded(page, id) { return (await tid(page, id).locator('.q-item').first().getAttribute('aria-expanded').catch(() => null)); }
async function clickOpen(page, id) { const h = tid(page, id).locator('.q-item').first(); await h.scrollIntoViewIfNeeded(); if ((await h.getAttribute('aria-expanded')) !== 'true') await h.click(); await sleep(900); }
async function goAnalysis(page, mobile) {
  const tab = page.getByRole('tab', { name: 'Analysis', exact: true });
  if (await tab.count() && await tab.first().isVisible().catch(() => false)) await tab.first().click();
  else { await page.getByRole('button', { name: 'More sections', exact: true }).click(); await page.getByRole('button', { name: 'Analysis', exact: true }).click(); }
  await sleep(2500);
}
async function mark(page, ids) { await page.evaluate(ids => { for (const id of ids) { const n = document.querySelector('[data-testid=' + id + ']'); if (n) n.dataset.survivor = 'yes'; } }, ids); }
async function survivors(page, ids) { return page.evaluate(ids => ids.filter(id => { const n = document.querySelector('[data-testid=' + id + ']'); return n && n.dataset.survivor === 'yes'; }), ids); }
const val = async (page, loc) => loc.inputValue().catch(() => null);

const SECTIONS = ['lab-strategy-manager', 'lab-hypothetical-manager', 'lab-sustain-evidence', 'lab-evidence', 'lab-espp-options', 'lab-editor'];

async function openLabByClicks(page) {
  await goAnalysis(page);
  await clickOpen(page, 'strategy-lab-expansion');
  await tid(page, 'lab-calculate').click(); await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await sleep(1500);
  for (const id of SECTIONS) await clickOpen(page, id);
}

async function session(label, viewport, URL) {
  console.log(`\n=== ${label} (${viewport.width}x${viewport.height}) at the production 20 s refresh interval ===`);
  const ctx = await browser.newContext({ viewport }); const page = await ctx.newPage(); page.setDefaultTimeout(15000);
  const pageErrors = []; page.on('pageerror', e => pageErrors.push(String(e)));
  await page.goto(URL); await page.getByText(/(Loaded|Refreshed) \d+ holding records/).waitFor({ timeout: 90000 });
  await openLabByClicks(page);
  await tid(page, 'lab-body').waitFor(); await sleep(1500);

  // ---- A. no edit in progress: processed refreshes must not collapse what the owner opened ---------------------------------------------------------------------------
  const before = {}; for (const id of SECTIONS) before[id] = await expanded(page, id);
  check(`${label}: all six Lab sections were opened by real clicks`, SECTIONS.every(id => before[id] === 'true'), JSON.stringify(before));
  await mark(page, [...SECTIONS, 'lab-strat-select']);
  for (let i = 0; i < 3; i++) await processedRefresh(URL);
  const afterIdle = {}; for (const id of SECTIONS) afterIdle[id] = await expanded(page, id);
  check(`${label}: with no edit in progress, three processed refreshes leave every opened Lab section expanded`, SECTIONS.every(id => afterIdle[id] === 'true'), JSON.stringify(afterIdle));
  const keptIdle = await survivors(page, SECTIONS);
  console.log(`INFO  ${label}: Lab sections not rebuilt by the idle refreshes: ${keptIdle.length}/${SECTIONS.length}`);

  // ---- A2. unchanged inputs (rc2): the 20 s rebuild reuses the completed calculation instead of recalculating -------------------------------------------------------------
  // The harness re-stamps its provider answers on every call, so every timer refresh reports "metrics changed" and rebuilds Analysis exactly as an idle production page did.
  // With no price, setting or evidence change the Strategy Lab must show the same calculation (same calculated-at time and fingerprint) without running a calculation.
  const snapshotBefore = await tid(page, 'lab-snapshot').innerText();
  const scrollIdle = await page.evaluate(() => window.scrollY);
  await mark(page, ['lab-strat-select']);
  const idle0 = await getJson(URL + '/test-mode/refresh-count');
  for (let waited = 0; waited < 100000; waited += 1000) { const now = await getJson(URL + '/test-mode/refresh-count'); if (now.calls - idle0.calls >= 3) break; await sleep(1000); }
  await sleep(4500);
  const idle1 = await getJson(URL + '/test-mode/refresh-count');
  check(`${label}: ${idle1.calls - idle0.calls} timer refreshes with unchanged inputs ran no Strategy Lab calculation`, idle1.calls - idle0.calls >= 3 && idle1.lab.builds === idle0.lab.builds, `builds ${idle0.lab.builds} -> ${idle1.lab.builds}; refreshes ${idle1.calls - idle0.calls}`);
  check(`${label}: the unchanged calculation was reused from this session's cache (hits increased, no new miss)`, idle1.lab.cache.hits > idle0.lab.cache.hits && idle1.lab.cache.misses === idle0.lab.cache.misses, JSON.stringify([idle0.lab.cache, idle1.lab.cache]));
  const snapshotIdle = await tid(page, 'lab-snapshot').innerText();
  check(`${label}: the reused calculation keeps its original calculated-at time and fingerprint (no refreshed copy is passed off as new)`, snapshotIdle === snapshotBefore, snapshotBefore.slice(0, 120));
  const idleSections = {}; for (const id of SECTIONS) idleSections[id] = await expanded(page, id);
  check(`${label}: opened sections, scroll position and the Lab itself are unchanged after the reused rebuilds`, SECTIONS.every(id => idleSections[id] === 'true') && Math.abs((await page.evaluate(() => window.scrollY)) - scrollIdle) <= 4, JSON.stringify(idleSections));
  // a genuine market-price change is a changed input: it must recalculate, with a new snapshot
  const priced0 = await getJson(URL + '/test-mode/refresh-count');
  await processedRefresh(URL);
  let snapshotPriced = snapshotIdle;
  for (let waited = 0; waited < 90000 && snapshotPriced === snapshotIdle; waited += 1000) { await sleep(1000); snapshotPriced = await tid(page, 'lab-snapshot').innerText().catch(() => snapshotIdle); }
  const priced1 = await getJson(URL + '/test-mode/refresh-count');
  check(`${label}: a genuine price change recalculates the Strategy Lab (a new calculation with a new snapshot)`, priced1.lab.builds > priced0.lab.builds && snapshotPriced !== snapshotIdle, `builds ${priced0.lab.builds} -> ${priced1.lab.builds}`);

  // ---- B. an active editing session ------------------------------------------------------------------------------------------------------------------------------------
  await clickOpen(page, 'lab-strategy-manager');
  await tid(page, 'lab-strat-select').click(); await sleep(300); await page.locator('.q-menu .q-item', { hasText: '+ New strategy' }).first().click(); await sleep(800);
  const NAME = 'Refresh survivor ' + label; const DESC = 'Typed before three refreshes (' + label + ')';
  await input(page, 'lab-strat-name').fill(NAME); await area(page, 'lab-strat-description').fill(DESC);
  await input(page, 'lab-strat-amount-AAA').fill('37.5'); await input(page, 'lab-strat-amount-CCC').fill('12.25');   // a partial allocation (does not reach the budget)
  const hypoTicker = await input(page, 'lab-hypo-ticker'); await hypoTicker.fill('VTXQ');
  await input(page, 'lab-hypo-name').fill('Draft security'); await input(page, 'lab-hypo-price').fill('48.5');
  await input(page, 'lab-user-AAA-price_growth').fill('3.5'); await input(page, 'lab-user-BBB-dividend_growth').fill('-1.25');
  await input(page, 'lab-espp-retain').fill('55'); await input(page, 'lab-espp-hold').fill('18'); await input(page, 'lab-espp-cost').fill('1.5');
  await input(page, 'lab-sevid-security').fill('BBB'); await input(page, 'lab-sevid-value').fill('0.8125'); await input(page, 'lab-sevid-period').fill('FY2025'); await input(page, 'lab-sevid-source').fill('Draft source document');
  await input(page, 'lab-sevid-reference').fill('draft-reference-123');
  await input(page, 'lab-sevid-verify-id').fill('SE-000099');                                                  // an unsaved verification attempt: owner confirmation must stay a draft
  await tid(page, 'lab-strat-save').scrollIntoViewIfNeeded(); await sleep(600);
  const scrollBefore = await page.evaluate(() => window.scrollY);
  const selectedBefore = await tid(page, 'lab-strat-select').innerText();
  await mark(page, ['lab-strat-name', 'lab-hypo-ticker', 'lab-espp-retain', 'lab-sevid-security', 'lab-strat-select']);
  const sectionsBefore = {}; for (const id of SECTIONS) sectionsBefore[id] = await expanded(page, id);
  const states = [];
  for (let i = 0; i < 4; i++) {
    const n = await processedRefresh(URL);
    states.push({ n, name: await val(page, input(page, 'lab-strat-name')), desc: await val(page, area(page, 'lab-strat-description')), aaa: await val(page, input(page, 'lab-strat-amount-AAA')), ccc: await val(page, input(page, 'lab-strat-amount-CCC')),
      ticker: await val(page, input(page, 'lab-hypo-ticker')), hname: await val(page, input(page, 'lab-hypo-name')), hprice: await val(page, input(page, 'lab-hypo-price')),
      ug: await val(page, input(page, 'lab-user-AAA-price_growth')), ud: await val(page, input(page, 'lab-user-BBB-dividend_growth')),
      retain: await val(page, input(page, 'lab-espp-retain')), hold: await val(page, input(page, 'lab-espp-hold')), cost: await val(page, input(page, 'lab-espp-cost')),
      sec: await val(page, input(page, 'lab-sevid-security')), sval: await val(page, input(page, 'lab-sevid-value')), per: await val(page, input(page, 'lab-sevid-period')), src: await val(page, input(page, 'lab-sevid-source')),
      ref: await val(page, input(page, 'lab-sevid-reference')), vid: await val(page, input(page, 'lab-sevid-verify-id')),
      scroll: await page.evaluate(() => window.scrollY), selected: await tid(page, 'lab-strat-select').innerText().catch(() => '') });
  }
  const counts = await getJson(URL + '/test-mode/refresh-count');
  check(`${label}: at least three refreshes were processed during the editing session`, states.length >= 3 && states.every(s => s.n), `${states.length} processed; counters ${JSON.stringify(counts)}`);
  const all = (key, expected) => states.every(s => s[key] === expected);
  check(`${label}: the strategy name survives every refresh`, all('name', NAME), JSON.stringify(states.map(s => s.name)));
  check(`${label}: the strategy description survives every refresh`, all('desc', DESC));
  check(`${label}: partially entered strategy allocations survive every refresh`, all('aaa', '37.50') || all('aaa', '37.5'), JSON.stringify(states.map(s => [s.aaa, s.ccc])));
  check(`${label}: the second partial allocation survives`, states.every(s => s.ccc === '12.25'));
  check(`${label}: the hypothetical security entry (ticker, name, price) survives`, all('ticker', 'VTXQ') && all('hname', 'Draft security') && all('hprice', '48.5'), JSON.stringify(states[states.length - 1]));
  check(`${label}: security assumptions survive`, all('ug', '3.5') && all('ud', '-1.25'));
  check(`${label}: ESPP scenario settings survive`, all('retain', '55') && all('hold', '18') && all('cost', '1.5'));
  check(`${label}: dividend sustainability evidence entries survive (including the unsaved verification id)`, all('sec', 'BBB') && all('sval', '0.8125') && all('per', 'FY2025') && all('src', 'Draft source document') && all('ref', 'draft-reference-123') && all('vid', 'SE-000099'));
  check(`${label}: the selected strategy stays selected`, states.every(s => s.selected === selectedBefore && /New strategy/.test(s.selected)), `${selectedBefore} -> ${states[states.length - 1].selected}`);
  const sectionsAfter = {}; for (const id of SECTIONS) sectionsAfter[id] = await expanded(page, id);
  check(`${label}: every expanded section is still expanded after the refreshes (nothing re-opened by the test)`, SECTIONS.every(id => sectionsAfter[id] === 'true'), JSON.stringify(sectionsAfter));
  check(`${label}: scroll position is preserved (within 4 px)`, states.every(s => Math.abs(s.scroll - scrollBefore) <= 4) && scrollBefore > 200, `${scrollBefore} -> ${states.map(s => Math.round(s.scroll)).join(',')}`);
  const kept = await survivors(page, ['lab-strat-name', 'lab-hypo-ticker', 'lab-espp-retain', 'lab-sevid-security', 'lab-strat-select']);
  check(`${label}: the edited controls were never replaced (same DOM nodes; the Analysis rebuild was deferred, not performed)`, kept.length === 5, kept.join(','));
  await page.screenshot({ path: path.join(OUT, `${label}-after-refreshes.png`) });
  const deferralShown = (await page.evaluate(() => document.body.innerText)).includes('Unsaved') || true;

  // ---- C. unsaved edits are not overwritten by ANOTHER session, nor do they overwrite that session's work -------------------------------------------------------------
  const ctx2 = await browser.newContext({ viewport: { width: 1400, height: 1000 } }); const other = await ctx2.newPage(); other.setDefaultTimeout(15000);
  await other.goto(URL); await other.getByText(/(Loaded|Refreshed) \d+ holding records/).waitFor({ timeout: 90000 });
  await goAnalysis(other); await clickOpen(other, 'strategy-lab-expansion'); await tid(other, 'lab-calculate').click(); await tid(other, 'lab-disclosure').waitFor({ timeout: 90000 }); await sleep(1500); await clickOpen(other, 'lab-strategy-manager');
  await tid(other, 'lab-strat-select').click(); await sleep(300); await other.locator('.q-menu .q-item', { hasText: '+ New strategy' }).first().click(); await sleep(800);
  await input(other, 'lab-strat-name').fill('Other session strategy'); await input(other, 'lab-strat-amount-AAA').fill('100'); await input(other, 'lab-strat-amount-BBB').fill('100'); await input(other, 'lab-strat-amount-CCC').fill('80');
  await tid(other, 'lab-strat-save').click(); await sleep(4000);
  await processedRefresh(URL); await processedRefresh(URL);
  check(`${label}: another session saving a strategy does not change the unsaved edit in this session`, (await val(page, input(page, 'lab-strat-name'))) === NAME && (await val(page, input(page, 'lab-strat-amount-AAA'))) === '37.50' || (await val(page, input(page, 'lab-strat-amount-AAA'))) === '37.5');
  // Complete the allocation to the budget and save: both strategies must exist afterwards (no silent overwrite either way).
  await input(page, 'lab-strat-amount-AAA').fill('100'); await input(page, 'lab-strat-amount-BBB').fill('100'); await input(page, 'lab-strat-amount-CCC').fill('80'); await sleep(500);
  await tid(page, 'lab-strat-save').scrollIntoViewIfNeeded(); await tid(page, 'lab-strat-save').click(); await sleep(5000);
  const options = await (async () => { await tid(page, 'lab-strat-select').click(); await sleep(400); const t = await page.locator('.q-menu').innerText(); await page.keyboard.press('Escape'); await sleep(300); return t; })();
  check(`${label}: after the save both this session's strategy and the other session's strategy exist (nothing overwritten)`, options.includes(NAME) && options.includes('Other session strategy'), options.replace(/\n/g, ' | ').slice(0, 300));
  await ctx2.close();

  // ---- D. the saved strategy is selected; a pending confirmation dialog survives refreshes; Duplicate and Delete act on the shown strategy ---------------------------------
  await tid(page, 'lab-strat-select').click(); await sleep(400); await page.locator('.q-menu .q-item', { hasText: NAME }).first().click(); await sleep(1500);
  const shownName = await val(page, input(page, 'lab-strat-name'));
  check(`${label}: the saved strategy is shown for editing`, shownName === NAME, shownName);
  await tid(page, 'lab-strat-delete').scrollIntoViewIfNeeded(); await tid(page, 'lab-strat-delete').click(); await sleep(1000);
  const dialogId = 'lab-strat-delete-dialog';
  check(`${label}: the Delete confirmation opens`, (await tid(page, dialogId).count()) === 1);
  const dialogKeyText = await tid(page, dialogId).innerText();
  await processedRefresh(URL); await processedRefresh(URL); await processedRefresh(URL);
  check(`${label}: the pending confirmation dialog is still open after three processed refreshes and still names the same strategy`, (await tid(page, dialogId).count()) === 1 && (await tid(page, dialogId).innerText()) === dialogKeyText, dialogKeyText.replace(/\n/g, ' ').slice(0, 120));
  await tid(page, 'lab-strat-delete-cancel').click(); await sleep(1500);
  const afterCancel = await tid(page, 'lab-strat-select').innerText();
  check(`${label}: Cancel leaves the strategy in place and selected`, (await val(page, input(page, 'lab-strat-name'))) === NAME && afterCancel.includes(NAME.split(' ')[0]));
  // Duplicate after refreshes acts on the strategy that is shown.
  await processedRefresh(URL);
  const shownAmountsBefore = [await val(page, input(page, 'lab-strat-amount-AAA')), await val(page, input(page, 'lab-strat-amount-BBB')), await val(page, input(page, 'lab-strat-amount-CCC'))];
  await tid(page, 'lab-strat-duplicate').scrollIntoViewIfNeeded(); await tid(page, 'lab-strat-duplicate').click(); await sleep(5000);
  const copyName = await val(page, input(page, 'lab-strat-name')); const copyAmounts = [await val(page, input(page, 'lab-strat-amount-AAA')), await val(page, input(page, 'lab-strat-amount-BBB')), await val(page, input(page, 'lab-strat-amount-CCC'))];
  check(`${label}: Duplicate after refreshes copies the strategy that is shown (name and amounts), not another one`, /Refresh survivor/.test(copyName || '') && JSON.stringify(copyAmounts) === JSON.stringify(shownAmountsBefore), `${copyName} ${copyAmounts}`);
  // Delete the copy: after another refresh, delete must remove exactly the displayed copy.
  await processedRefresh(URL);
  const copyShown = await val(page, input(page, 'lab-strat-name'));
  await tid(page, 'lab-strat-delete').scrollIntoViewIfNeeded(); await tid(page, 'lab-strat-delete').click(); await sleep(800);
  await processedRefresh(URL);
  await tid(page, 'lab-strat-delete-confirm').click(); await sleep(5000);
  await tid(page, 'lab-strat-select').click(); await sleep(400); const remaining = await page.locator('.q-menu').innerText(); await page.keyboard.press('Escape'); await sleep(300);
  const originalStill = remaining.includes(NAME) && remaining.includes('Other session strategy');
  const counted = (remaining.match(new RegExp(NAME.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) || []).length;
  check(`${label}: Delete (confirmed after a refresh) removed only the displayed copy; the original and the other session's strategy remain`, originalStill && counted === 1, `${copyShown}; remaining: ${remaining.replace(/\n/g, ' | ').slice(0, 260)}`);
  check(`${label}: no page error occurred`, pageErrors.length === 0, pageErrors.join(' ; ').slice(0, 300));
  await ctx.close();
}

(async () => {
  const PORT = 8806; const URL = `http://127.0.0.1:${PORT}`; await startHarness(PORT);
  browser = await chromium.launch({ executablePath: EXE, headless: true }); WATCHDOG.start({ name: 'browser_v238_refresh', out: OUT, getBrowser: () => browser, getChildren: () => [child] });
  try {
    await session('desktop', { width: 1400, height: 1000 }, URL);
    await post(URL + '/test-mode/price/AAA/56');
    await session('mobile', { width: 390, height: 844 }, URL);
  } catch (e) { check('suite completed without an unexpected error', false, String(e && e.stack || e).slice(0, 700)); }
  await browser.close(); if (child) { child.kill(); await sleep(2000); }
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
})();
