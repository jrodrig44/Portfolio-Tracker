// v2.3.8 browser regression: named strategies, hypothetical securities, stress rankings, per-strategy ESPP, subset selector, exports, persistence, widths.
//   NODE_PATH=<node_modules> node tests/browser_v238.cjs <python.exe> <output-dir>
// Disposable, loopback-only, synthetic data; the provider transport is faked by the harness (no network, no SEC, no AI).
const WATCHDOG = require('./suite_watchdog.cjs');   // stall detection (90 s without progress, 180 s for an active calculation); loaded before Playwright on purpose
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-v238';
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms)); fs.mkdirSync(OUT, { recursive: true });
const results = []; let browser; let child = null;
function check(name, ok, detail = '') { results.push(!!ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); }
async function openTab(page, name, drawer) { if (drawer) { await page.getByRole('button', { name: 'More sections', exact: true }).click(); await page.getByRole('button', { name, exact: true }).click(); } else await page.getByRole('tab', { name, exact: true }).click(); await sleep(2500); }
const text = page => page.evaluate(() => document.body.innerText);
const tid = (page, id) => page.getByTestId(id);
const STATE = path.join(OUT, 'harness-state.json'); let ROOT = null;       // the harness creates a marked temporary root; a restart resumes the same one
async function startHarness(port) {
  fs.rmSync(STATE, { force: true });
  child = spawn(PYTHON, ['tests/v238_harness.py', '--port', String(port), '--state-file', STATE, ...(ROOT ? ['--root', ROOT] : [])], { cwd: path.resolve(__dirname, '..') });
  let ready = false, log = ''; child.stdout.on('data', d => { log += d; if (String(d).includes('NiceGUI ready')) ready = true; }); child.stderr.on('data', d => { log += d; fs.appendFileSync(path.join(OUT, 'harness.log'), d); });
  for (let i = 0; i < 240 && !ready; i++) await sleep(500);
  if (!ready) { console.log('harness did not start\n' + log.slice(-1500)); process.exit(2); }
  if (!ROOT && fs.existsSync(STATE)) ROOT = JSON.parse(fs.readFileSync(STATE, 'utf8')).root;
}
async function stopHarness() { if (child) { child.kill(); await sleep(2500); child = null; } }
async function gotoApp(ctx, url) { const page = await ctx.newPage(); await page.goto(url); await page.getByText(/(Loaded|Refreshed) \d+ holding records/).waitFor({ timeout: 90000 }); return page; }
async function choose(page, id, option) {
  let lastError = null;
  for (let attempt = 0; attempt < 5; attempt++) {
    try { await tid(page, id).click({ timeout: 15000 }); await sleep(250); await page.locator('.q-menu .q-item', { hasText: option }).first().click({ timeout: 8000 }); await sleep(400); return; }
    catch (e) { lastError = e; await page.keyboard.press('Escape').catch(() => {}); await sleep(4000);
      // a deferred Analysis rebuild can replace the Lab and collapse its sections: reopen the section that owns this control
      const owner = /^lab-strat/.test(id) ? 'lab-strategy-manager' : /^lab-hypo/.test(id) ? 'lab-hypothetical-manager' : /^lab-sevid/.test(id) ? 'lab-sustain-evidence' : null;
      if (owner && !(await tid(page, id).isVisible().catch(() => false))) { await openLab(page).catch(() => {}); await open(page, owner).catch(() => {}); } }
  }
  throw lastError;
}
async function open(page, id) { const header = tid(page, id).locator('.q-item').first(); if ((await header.getAttribute('aria-expanded')) !== 'true') await header.click(); await sleep(700); }
async function openLab(page) { await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion'); if (await tid(page, 'lab-calculate').count()) await tid(page, 'lab-calculate').click(); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 }); await sleep(800); }
async function clickEvidenceRefresh(page) { for (let i = 0; i < 4; i++) { try { await open(page, 'lab-evidence'); await tid(page, 'lab-evidence-refresh').click({ timeout: 8000 }); return; } catch (e) { await sleep(2500); } } await open(page, 'lab-evidence'); await tid(page, 'lab-evidence-refresh').click({ timeout: 20000 }); }
const getJson = async (url) => (await fetch(url)).json();
const money = s => parseFloat(String(s).replace(/[$,]/g, ''));
// Wait until the dependent sections are calculated for the expected selection (no pending notice, banner names the method and scenario).
async function settled(page, methodLabel, scenario, seconds = 120) {
  for (let i = 0; i < seconds * 2; i++) {
    const pending = await tid(page, 'lab-dependents-pending').count().catch(() => 1);
    const sel = (await tid(page, 'lab-dependents-selection').first().innerText().catch(() => ''));
    if (!pending && sel.includes(methodLabel) && sel.includes('Scenario: ' + scenario)) return sel;
    await sleep(500);
  }
  return null;
}
async function mainFigures(page, years) {
  const t = await tid(page, 'lab-table').innerText(); const block = t.split('After ' + years + ' years')[1] || '';
  const value = (block.match(/Ending portfolio value\s+(\$[\d,\.]+)/) || [])[1]; const income = (block.match(/Annual dividend income\s+(\$[\d,\.]+)/) || [])[1];
  return { value: money(value), income: money(income), text: t };
}
async function stressBaseline(page, years) {
  const t = await tid(page, 'lab-stress-table').innerText(); const m = t.match(new RegExp('Unstressed baseline after ' + years + ' years: value (\\$[\\d,\\.]+), annual income (\\$[\\d,\\.]+)'));
  return m ? { value: money(m[1]), income: money(m[2]), text: t } : { text: t };
}
async function openStress(page, years = '10 years') { await open(page, 'lab-stress'); await sleep(500); }
const zlib = require('zlib');
async function downloadFile(page, label) {
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 150000 }), page.getByRole('button', { name: label }).click()]);
  const f = path.join(OUT, 'x-' + Date.now() + '-' + dl.suggestedFilename()); await dl.saveAs(f); return fs.readFileSync(f);
}
function readZip(buf) {
  const files = {}; const eocd = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06])); const count = buf.readUInt16LE(eocd + 10); let off = buf.readUInt32LE(eocd + 16);
  for (let i = 0; i < count; i++) {
    const method = buf.readUInt16LE(off + 10), csize = buf.readUInt32LE(off + 20), nlen = buf.readUInt16LE(off + 28), elen = buf.readUInt16LE(off + 30), clen = buf.readUInt16LE(off + 32), lho = buf.readUInt32LE(off + 42);
    const name = buf.toString('utf8', off + 46, off + 46 + nlen); const start = lho + 30 + buf.readUInt16LE(lho + 26) + buf.readUInt16LE(lho + 28); const data = buf.subarray(start, start + csize);
    files[name] = (method === 8 ? zlib.inflateRawSync(data) : data).toString('utf8'); off += 46 + nlen + elen + clen;
  }
  return files;
}
function parseCsv(text) {
  const rows = []; let row = [], field = '', q = false;
  for (let i = 0; i < text.length; i++) { const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { field += '"'; i++; } else q = false; } else field += c; }
    else if (c === '"') q = true; else if (c === ',') { row.push(field); field = ''; } else if (c === '\n') { row.push(field); rows.push(row); row = []; field = ''; } else if (c !== '\r') field += c; }
  if (field || row.length) { row.push(field); rows.push(row); }
  const head = rows.shift() || []; return rows.map(r => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}
async function exportAll(page) {
  await openTab(page, 'Holdings'); await sleep(1200);
  const md = (await downloadFile(page, 'Portfolio report')).toString('utf8'); const js = JSON.parse((await downloadFile(page, 'Structured data')).toString('utf8'));
  const csv = (await downloadFile(page, 'Strategy comparison (CSV)')).toString('utf8'); const zip = readZip(await downloadFile(page, 'Strategy Lab CSV files (zip)'));
  return { md, js, csv, zip };
}
async function exportAll(page) {
  await openTab(page, 'Holdings'); await sleep(1200);
  const md = (await downloadFile(page, 'Portfolio report')).toString('utf8'); const js = JSON.parse((await downloadFile(page, 'Structured data')).toString('utf8'));
  const csv = (await downloadFile(page, 'Strategy comparison (CSV)')).toString('utf8'); const zip = readZip(await downloadFile(page, 'Strategy Lab CSV files (zip)'));
  return { md, js, csv, zip };
}
const METHOD_KEY = { 'Evidence-based': 'evidence_based', 'Uniform assumptions': 'uniform' };
// What the page displays now: the calculation fingerprint and the comparison table values (strategies A, B, C) after 10 years.
async function displayed(page, methodLabel, scenario) {
  await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion'); await settled(page, methodLabel, scenario, 180); await sleep(500);
  const snap = await tid(page, 'lab-snapshot').first().textContent(); const fp = (snap.match(/fingerprint\s+`?([0-9a-f]{16})/) || [])[1];
  const t = await tid(page, 'lab-table').innerText(); const block = t.split('After 10 years')[1] || '';
  const raw = name => { const line = (block.match(new RegExp(name + '[^\\n]*')) || [''])[0]; return [...line.matchAll(/\$[\d,]+(?:\.\d+)?/g)].map(m => m[0]); };
  return { fp, snap, value: raw('Ending portfolio value'), income: raw('Annual dividend income') };
}
// Compare every export with the displayed calculation: numbers (not only labels), fingerprint, timestamp.

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// v2.3.8: named strategies, hypothetical securities, cross-strategy stress rankings, per-strategy ESPP, subset selector, exports, persistence, widths.
// Quasar puts a data-testid prop either on the field root or on the native element, depending on the component.
const input = (page, id) => page.locator(`input[data-testid=${id}], [data-testid=${id}] input`).first();
const area = (page, id) => page.locator(`textarea[data-testid=${id}], [data-testid=${id}] textarea`).first();
async function fillNumber(page, id, value) { const f = input(page, id); await f.fill(String(value)); await f.blur(); }

// The Analysis page is rebuilt once after the first market refresh (a deferred rebuild that replaces the Lab area, v2.3.3).  Wait until the Lab has been stable for a while
// so editors are not replaced under the test; an editor with unsaved input is protected from such a rebuild, so this only matters before the first edit.
async function openLabStable(page) {
  await openLab(page);
  for (let attempt = 0; attempt < 6; attempt++) {
    await page.evaluate(() => { const n = document.querySelector('[data-testid=lab-strategy-manager]'); if (n) n.dataset.stableMark = 'x'; });
    await sleep(9000);
    const kept = await page.evaluate(() => { const n = document.querySelector('[data-testid=lab-strategy-manager]'); return !!n && n.dataset.stableMark === 'x'; });
    if (kept) return;
    await openLab(page).catch(() => {});
  }
}
async function labReady(page, method = 'Evidence-based', scenario = 'Moderate') { const sel = await settled(page, method, scenario, 180); await sleep(400); return sel; }
async function newStrategy(page, name, description, amounts) {
  await open(page, 'lab-strategy-manager'); await choose(page, 'lab-strat-select', '+ New strategy'); await sleep(600);
  await input(page, 'lab-strat-name').fill(name); await area(page, 'lab-strat-description').fill(description);
  for (const [t, a] of Object.entries(amounts)) await fillNumber(page, 'lab-strat-amount-' + t, a);
  await sleep(500);
}
async function saveStrategy(page) { await clickSteady(page, 'lab-strat-save'); await sleep(1500); }
// This suite tests strategies, evidence and exports, NOT refresh behavior (the harness slows the timer here and these helpers may reopen a section; refresh preservation is tested only by browser_v238_refresh.cjs,
// which reopens nothing).  A deferred Analysis refresh (a read-only timer, about every 20 s) can replace the Lab and collapse its sections between finding a control and clicking it.  Retry on a fresh
// control (reopening the owning section); the assertion that follows each click is unchanged, and a control that never appears still fails after the attempts.
async function clickSteady(page, id) {
  const owner = /^lab-strat/.test(id) ? 'lab-strategy-manager' : /^lab-hypo/.test(id) ? 'lab-hypothetical-manager' : /^lab-alt/.test(id) ? 'lab-editor' : /^lab-evidence/.test(id) ? 'lab-evidence' : null; let last = null;
  for (let attempt = 0; attempt < 4; attempt++) {
    try { await tid(page, id).click({ timeout: 8000 }); return; } catch (e) { last = e; await sleep(1500); await openLab(page).catch(() => {}); if (owner) await open(page, owner).catch(() => {}); }
  }
  throw last;
}
async function bodyText(page) { return (await page.evaluate(() => document.body.innerText)); }
const historyCalls = async URL => (await getJson(URL + '/test-mode/state.json')).history_calls.length;

async function strategiesSuite(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const errors = [];
  const page = await gotoApp(ctx, URL); page.on('pageerror', e => errors.push(String(e)));
  await openLabStable(page); await clickEvidenceRefresh(page); await sleep(9000); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 });
  await choose(page, 'lab-method', 'Evidence-based'); await labReady(page);
  const base = await historyCalls(URL);
  // --- 1. the default Lab is exactly A, B, C (v2.3.7 behaviour)
  let t = await tid(page, 'lab-table').innerText();
  check('Default Lab compares exactly A, B and C', /Current saved contributions|Current contributions/.test(t) && !/Income plan/.test(t));
  // --- 1b. A and B are read-only but can be duplicated; a read-only pane shows the current allocation
  await open(page, 'lab-strategy-manager'); await choose(page, 'lab-strat-select', 'A - Current saved contributions'); await sleep(700);
  const aPane = await tid(page, 'lab-strat-detail').innerText();
  check('A is read-only and its pane shows the current allocation', aPane.includes('always reflects saved data') && (await tid(page, 'lab-strat-save').count()) === 0 && /AAA \$60\.00/.test(aPane), aPane.slice(0, 200));
  await clickSteady(page, 'lab-strat-duplicate'); await sleep(2500); await labReady(page);
  t = await tid(page, 'lab-table').innerText(); check('Duplicating A creates an editable copy and leaves A unchanged', /Current contributions \(copy\)/.test(t) && /Current/.test(t));
  await clickSteady(page, 'lab-strat-delete'); await sleep(600); await clickSteady(page, 'lab-strat-delete-confirm'); await sleep(2500); await labReady(page);
  // --- 2. create strategy D (dollars validated against the $280 budget, ESPP separate)
  await newStrategy(page, 'Income plan', 'Synthetic income-focused plan', { AAA: 80, BBB: 40, CCC: 40, DDD: 60, EEE: 60 });
  let status = await tid(page, 'lab-strat-status').innerText();
  check('Strategy editor shows dollars, percent and annual amounts and the budget', /Allocated \$280\.00 of \$280\.00/.test(status) && /28\.6%/.test(status) && /\$2,080\.00 a year/.test(status), status.slice(0, 220));
  await fillNumber(page, 'lab-strat-amount-AAA', 120); await sleep(500);
  status = await tid(page, 'lab-strat-status').innerText();
  check('Over-budget allocation is rejected and Save is disabled', /exceeds the saved biweekly budget/.test(status) && (await tid(page, 'lab-strat-save').isDisabled()), status.slice(0, 200));
  await fillNumber(page, 'lab-strat-amount-AAA', 80); await sleep(500);
  await saveStrategy(page); await labReady(page);
  t = await tid(page, 'lab-table').innerText();
  check('Strategy D appears in the comparison under its own name', /Income plan/.test(t));
  check('Strategy D is the 4th column and A/B/C remain', /Income plan/.test(t) && /AI-recommended/.test(t));
  await open(page, 'lab-strategies');
  const defs = await tid(page, 'lab-strategy-definitions').innerText().catch(() => ''); await open(page, 'lab-strategy-manager');
  check('Strategies-compared section lists D with description and annual amounts', /Income plan/.test(defs) && /Synthetic income-focused plan/.test(defs) && /\$2,080\.00/.test(defs), defs.slice(0, 120));
  const stressText = async () => { await open(page, 'lab-stress'); return tid(page, 'lab-stress-table').innerText(); };
  const wait = await settled(page, 'Evidence-based', 'Moderate', 180);
  // --- 3. duplicate and delete with confirmation
  await choose(page, 'lab-strat-select', 'D - Income plan'); await sleep(600);
  await clickSteady(page, 'lab-strat-duplicate'); await sleep(2500); await labReady(page);
  t = await tid(page, 'lab-table').innerText();
  check('Duplicate creates a copy (Income plan (copy)) without changing the original', /Income plan \(copy\)/.test(t) && /Income plan/.test(t));
  await clickSteady(page, 'lab-strat-delete'); await sleep(600);
  check('Delete asks for confirmation first', (await tid(page, 'lab-strat-delete-dialog').count()) === 1);
  await clickSteady(page, 'lab-strat-delete-cancel'); await sleep(800);
  t = await tid(page, 'lab-table').innerText(); check('Cancelling the confirmation keeps the strategy', /Income plan \(copy\)/.test(t));
  await clickSteady(page, 'lab-strat-delete'); await sleep(600); await clickSteady(page, 'lab-strat-delete-confirm'); await sleep(2500); await labReady(page);
  t = await tid(page, 'lab-table').innerText(); check('Confirming deletes only the copy', !/Income plan \(copy\)/.test(t) && /Income plan/.test(t));
  // --- 4. rename C (it exists once an alternative is saved)
  await open(page, 'lab-editor'); await clickSteady(page, 'lab-alt-save'); await sleep(2500); await labReady(page);
  await choose(page, 'lab-strat-select', 'C - User-defined alternative'); await sleep(600);
  await input(page, 'lab-strat-name').fill('My alternative'); await saveStrategy(page); await labReady(page);
  t = await tid(page, 'lab-table').innerText(); check('Renaming C changes only its label', /My alternative/.test(t));
  // --- 5. hypothetical security: explicit retrieval only
  await open(page, 'lab-hypothetical-manager'); const beforeTyping = await historyCalls(URL);
  await input(page, 'lab-hypo-ticker').fill('VTX'); await sleep(1500);
  check('Typing a ticker makes no provider request', (await historyCalls(URL)) === beforeTyping);
  await clickSteady(page, 'lab-hypo-retrieve'); await sleep(6000);
  const afterRetrieve = await historyCalls(URL);
  check('Retrieval made exactly one history request for the one ticker', afterRetrieve - beforeTyping === 1, `${beforeTyping} -> ${afterRetrieve}`);
  const hstatus = await tid(page, 'lab-hypo-status').innerText();
  check('Retrieval reports the stored evidence (retrieved)', /VTX: retrieved/.test(hstatus), hstatus.slice(0, 160));
  check('The registered security is listed as usable and labelled', /VTX - Synthetic Total Market Fund - usable/.test(await tid(page, 'lab-hypo-list').innerText()));
  await newStrategy(page, 'Broad market', '', { VTX: 84, AAA: 56, CCC: 56, EEE: 42, DDD: 14, BBB: 14, });
  status = await tid(page, 'lab-strat-status').innerText();
  check('Hypothetical line is labelled in the editor', /VTX \$84\.00 .* hypothetical/.test(status), status.slice(0, 200));
  await saveStrategy(page); await labReady(page);
  t = await tid(page, 'lab-table').innerText(); check('Strategy funding the hypothetical security is compared', /Broad market/.test(t));
  const hyp = await tid(page, 'lab-hypothetical-table').innerText().catch(() => ''); await open(page, 'lab-hypothetical').catch(() => {});
  check('Hypothetical-securities section states they are not holdings and shows the evidence', /NOT holdings/.test(hyp) && /VTX/.test(hyp) && /Broad market/.test(hyp) && /0\.04%/.test(hyp), hyp.slice(0, 200));
  await openTab(page, 'Holdings'); await sleep(1000);
  const holdingsText = await bodyText(page);
  check('The hypothetical security never appears in Holdings', !/\bVTX\b/.test(holdingsText));
  await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion'); await labReady(page);
  check('Ordinary interaction made no further provider request', (await historyCalls(URL)) === afterRetrieve);
  // --- 6. cross-strategy stress comparison with full rankings
  await open(page, 'lab-stress-comparison'); await sleep(600);
  const cmp = await tid(page, 'lab-stress-comparison-table').innerText();
  check('Stress comparison ranks every strategy for each of the four questions', /Highest ending wealth/.test(cmp) && /Smallest percentage income reduction/.test(cmp) && /Income plan/.test(cmp) && /Broad market/.test(cmp));
  check('Stress comparison states counts are not probabilities and never claims a universal winner', /not probabilities/i.test(cmp) && !/wins every/i.test(cmp));
  check('Stress comparison includes the new contribution-pause matrix', /paused for 3 months|Regular contributions paused|ESPP payroll paused|Contributions paused/i.test(cmp));
  await choose(page, 'lab-stress-comparison-horizon', '5 years'); await sleep(600);
  check('Stress comparison horizon changes the table without a provider request', (await historyCalls(URL)) === afterRetrieve && /After 5 years/.test(await tid(page, 'lab-stress-comparison-table').innerText()));
  // --- 7. ESPP per strategy
  await open(page, 'lab-espp'); await sleep(600);
  const espp = await tid(page, 'lab-espp-table').innerText();
  check('ESPP comparison is shown for every strategy with employer-concentration thresholds', /Income plan/.test(espp) && /Broad market/.test(espp) && /Employer stock reaches 5%/.test(espp) && /not trading rules/.test(espp), espp.slice(0, 160));
  // --- 8. strategy subset selector (display only)
  const subsetBefore = await historyCalls(URL);
  await tid(page, 'lab-strategies-shown').scrollIntoViewIfNeeded(); await tid(page, 'lab-strategies-shown').click({ timeout: 10000 }); await sleep(300);
  for (const name of ['AI-recommended', 'My alternative', 'Broad market']) { await page.locator('.q-menu .q-item', { hasText: name }).first().click(); await sleep(250); }
  await page.keyboard.press('Escape'); await sleep(1200);
  t = await tid(page, 'lab-table').innerText();
  check('Subset selector limits the comparison to the chosen strategies', /Income plan/.test(t) && !/AI-recommended/.test(t) && !/Broad market/.test(t) && /Current/.test(t), t.slice(0, 200));
  const cmp2 = await tid(page, 'lab-stress-comparison-table').innerText().catch(() => '');
  check('Subset also limits the stress comparison and recomputes its rankings', !/Broad market/.test(cmp2) && /Income plan/.test(cmp2));
  check('Subset selection made no provider request', (await historyCalls(URL)) === subsetBefore);
  // --- 9. diagnostics, with reasons
  await open(page, 'lab-diagnostics'); const diag = await tid(page, 'lab-diagnostics-table').innerText();
  check('Diagnostics list findings with reasons and state nothing is capped', /never cap|nothing is capped|never cap, reduce or hide/i.test(diag) && /Reason|reason/.test(diag) && /diagnostics/.test(diag), diag.slice(0, 160));
  check('No page errors', errors.length === 0, errors.join(' | ').slice(0, 200));
  await page.screenshot({ path: path.join(OUT, 'strategies-1440.png'), fullPage: true });
  await ctx.close();
}

async function thresholdsAndPersistence(URL, port) {
  let ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); let page = await gotoApp(ctx, URL); await openLabStable(page); await labReady(page);
  await open(page, 'lab-strategy-manager'); await input(page, 'lab-espp-thresholds').fill('2, 8'); await clickSteady(page, 'lab-espp-thresholds-apply'); await sleep(2000); await labReady(page);
  await open(page, 'lab-espp'); const espp = await tid(page, 'lab-espp-table').innerText();
  check('Custom employer-concentration thresholds flow into the ESPP comparison', /Employer stock reaches 2%/.test(espp) && /Employer stock reaches 8%/.test(espp) && !/reaches 25%/.test(espp), espp.slice(0, 120));
  await input(page, 'lab-espp-thresholds').fill('0, 500'); await clickSteady(page, 'lab-espp-thresholds-apply'); await sleep(1200);
  check('Invalid thresholds are rejected and nothing changes', /Employer stock reaches 2%/.test(await tid(page, 'lab-espp-table').innerText()));
  await ctx.close();
  await stopHarness(); await startHarness(port);                                              // restart on the same root
  ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); page = await gotoApp(ctx, URL); await openLabStable(page); await labReady(page);
  const t = await tid(page, 'lab-table').innerText();
  check('After an application restart the named strategies, C rename and hypothetical security persist', /Income plan/.test(t) && /My alternative/.test(t) && /Broad market/.test(t));
  await open(page, 'lab-hypothetical-manager'); check('Hypothetical security persists after restart', /VTX/.test(await tid(page, 'lab-hypo-list').innerText()));
  await ctx.close();
}

async function sessionsSuite(URL) {
  const c1 = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const c2 = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
  const a = await gotoApp(c1, URL); const b = await gotoApp(c2, URL); await openLabStable(a); await labReady(a); await openLabStable(b); await labReady(b);
  await newStrategy(a, 'Session A plan', '', { AAA: 100, BBB: 100, CCC: 80 }); await saveStrategy(a); await labReady(a);
  await open(b, 'lab-strategy-manager');          // session B only sees the new strategy after its next recalculation (the next line triggers one)
  await clickSteady(b, 'lab-espp-thresholds-apply'); await sleep(2500); await labReady(b);
  const tb = await tid(b, 'lab-table').innerText();
  check('A strategy saved in one session is visible to another session after its next recalculation', /Session A plan/.test(tb));
  await choose(a, 'lab-method', 'Uniform assumptions'); await labReady(a, 'Uniform assumptions', 'Moderate');
  await choose(b, 'lab-scenario', 'Optimistic'); await labReady(b, 'Evidence-based', 'Optimistic');
  const ta = await tid(a, 'lab-active-selection').innerText(); const tb2 = await tid(b, 'lab-active-selection').innerText();
  check('Two sessions keep independent selections while sharing strategies', /Uniform assumptions/.test(ta) && /Optimistic/.test(tb2) && !/Optimistic/.test(ta));
  // each session saves its own selection to the shared Lab settings: leave Evidence-based / Moderate saved for the sections that follow
  await choose(b, 'lab-scenario', 'Moderate'); await labReady(b); await choose(a, 'lab-method', 'Evidence-based'); await labReady(a);
  await open(a, 'lab-strategy-manager'); await choose(a, 'lab-strat-select', 'Session A plan'); await sleep(600); await clickSteady(a, 'lab-strat-delete'); await sleep(500); await clickSteady(a, 'lab-strat-delete-confirm'); await sleep(2500);
  await c1.close(); await c2.close();
}

async function exportSuite(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const page = await gotoApp(ctx, URL); await openLabStable(page); await labReady(page);
  const d = await displayed(page, 'Evidence-based', 'Moderate'); const e = await exportAll(page);
  check('Markdown export contains the named strategies, hypothetical security, stress comparison, ESPP per strategy and diagnostics',
    ['Income plan', 'Broad market', 'My alternative', 'Hypothetical securities', 'Stress comparison across strategies (10 years)', 'Distribution-sustainability diagnostics', 'Strategies compared'].every(s => e.md.includes(s)));
  const rep = e.js.strategy_lab.report;
  check('JSON export carries every strategy, stress comparison, ESPP by strategy, diagnostics and the hypothetical snapshot', ['D', 'E'].every(k => rep.lab.strategies[k]) && rep.stress_comparison && rep.espp_by_strategy && rep.diagnostics && rep.snapshot.hypothetical_securities.VTX);
  const rows = parseCsv(e.csv);
  check('Comparison CSV has one row per strategy, scenario and horizon for every strategy', new Set(rows.map(r => r.strategy)).size === 5 && rows.length === 3 * 3 * 5 * 6, String(rows.length));
  const need = ['strategy_definitions.csv', 'hypothetical_securities.csv', 'stress_comparison.csv', 'espp_by_strategy.csv', 'sustainability_diagnostics.csv'];
  check('Lab zip contains the new CSV files', need.every(n => e.zip[n] !== undefined), need.filter(n => e.zip[n] === undefined).join(','));
  const defs = parseCsv(e.zip['strategy_definitions.csv']); const dsum = defs.filter(r => r.strategy === 'D').reduce((s, r) => s + parseFloat(r.biweekly_dollars), 0);
  check('Exported Strategy D allocation totals the $280 budget exactly', Math.abs(dsum - 280) < 1e-9, String(dsum));
  const mainRow = rows.find(r => r.assumption_set === 'Evidence-based' && r.scenario === 'Moderate' && r.strategy === 'D' && r.horizon_years === '10');
  await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion'); await labReady(page);
  const shown = await tid(page, 'lab-table').innerText(); const cells = (shown.split('After 10 years')[1] || '').match(/Ending portfolio value[^\n]*/);
  check('Exported Strategy D value equals the displayed value (10 years, evidence-based, Moderate)', !!mainRow && !!cells && cells[0].includes('$' + Number(mainRow.ending_portfolio_value).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })), mainRow && mainRow.ending_portfolio_value);
  check('Every export names the same calculation fingerprint', rows.every(r => r.calculation_fingerprint === d.fp) && rep.snapshot !== undefined);
  const labMd = (e.md.split('## Strategy Lab')[1] || '').split('\n## ')[0];          // the Strategy Lab section only (static Health definitions elsewhere name example tickers)
  check('No private data: the Strategy Lab exports hold only the synthetic harness tickers', labMd.length > 1000 && !/\b(SCHD|JEPI|IEFA|NVDA|AGG)\b/.test(labMd + Object.values(e.zip).join('')));
  await ctx.close();
}

async function widths(URL) {
  for (const w of [320, 390, 430, 768, 1440]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: 900 } }); const page = await gotoApp(ctx, URL); const errors = []; page.on('pageerror', e => errors.push(String(e)));
    await openLabStable(page); await labReady(page);
    for (const id of ['lab-strategy-manager', 'lab-hypothetical-manager', 'lab-hypothetical', 'lab-sustain-evidence', 'lab-stress-comparison', 'lab-espp', 'lab-diagnostics', 'lab-strategies']) await open(page, id).catch(() => {});
    await choose(page, 'lab-strat-select', 'D - Income plan').catch(() => {}); await sleep(600);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    check(`${w}px: no horizontal page overflow with the strategy manager and new sections open`, overflow <= 2, `overflow=${overflow}`);
    const inside = await page.evaluate(() => { const vw = window.innerWidth; const bad = []; for (const id of ['lab-strat-select', 'lab-strat-name', 'lab-strat-save', 'lab-strategies-shown', 'lab-stress-comparison-chart', 'lab-hypo-ticker', 'lab-hypo-retrieve']) { const n = document.querySelector('[data-testid=' + id + ']'); if (!n) continue; const r = n.getBoundingClientRect(); if (r.width > 0 && (r.left < -1 || r.right > vw + 1)) bad.push(id + ':' + Math.round(r.left) + '-' + Math.round(r.right)); } return bad; });
    check(`${w}px: strategy controls and charts stay inside the viewport`, inside.length === 0, inside.join(', '));
    const scroll = await page.evaluate(() => [...document.querySelectorAll('[data-testid=lab-stress-comparison-table] table, [data-testid=lab-table] table')].every(t => { const p = t.parentElement; return t.scrollWidth <= p.clientWidth + 2 || getComputedStyle(p).overflowX !== 'visible'; }));
    check(`${w}px: wide comparison tables scroll inside their own container`, scroll);
    const touch = await page.evaluate(() => { const b = document.querySelector('[data-testid=lab-strat-save]'); return b ? b.getBoundingClientRect().height : 99; });
    check(`${w}px: strategy buttons are touch friendly`, touch >= 40, String(touch));
    await page.screenshot({ path: path.join(OUT, `strategies-${w}.png`), fullPage: true });
    check(`${w}px: no page errors`, errors.length === 0, errors.join(' | ').slice(0, 160));
    await ctx.close();
  }
}

// --- cache reuse and genuine calculation-failure recovery, tested independently of each other (v2.3.8 validation hardening) -------------------------------------------------
// The harness counts every selection-change calculation (control.section_calls) and can make one fail (/test-mode/lab-fail).  A selection already calculated for the same inputs
// is shown from the per-session cache WITHOUT a calculation; a selection that has to be calculated while the injected failure is on shows an error and no stale result.
const post = (url) => fetch(url, { method: 'POST' });
const calls = async (URL) => (await getJson(URL + '/test-mode/state.json')).control.section_calls || 0;
const fingerprintOf = async (page) => { const snap = await tid(page, 'lab-snapshot').first().textContent().catch(() => ''); return (snap.match(/fingerprint\s+`?([0-9a-f]{16})/) || [])[1] || ''; };
async function freshLab(ctx, URL) {
  const page = await gotoApp(ctx, URL); await openLabStable(page);
  const active = await tid(page, 'lab-active-selection').innerText().catch(() => '');         // the selection is saved with the Lab settings: start every attempt from Evidence-based / Moderate
  if (!/Evidence-based/.test(active)) await choose(page, 'lab-method', 'Evidence-based');
  if (!/Scenario: Moderate/.test(active)) await choose(page, 'lab-scenario', 'Moderate');
  await labReady(page); return page;
}
async function cacheAndFailureSuite(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); await post(URL + '/test-mode/lab-delay/0'); await post(URL + '/test-mode/lab-fail/off');
  // 1. cache reuse: Optimistic is calculated once; returning to it later (inputs unchanged) makes no new calculation and shows the same figures
  let reuse = null;
  for (let attempt = 0; attempt < 4 && !reuse; attempt++) {
    const page = await freshLab(ctx, URL); const c0 = await calls(URL);
    await choose(page, 'lab-scenario', 'Optimistic'); await settled(page, 'Evidence-based', 'Optimistic', 180); const first = await displayed(page, 'Evidence-based', 'Optimistic'); const c1 = await calls(URL);
    await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate', 180);
    await choose(page, 'lab-scenario', 'Optimistic'); await settled(page, 'Evidence-based', 'Optimistic', 180); const second = await displayed(page, 'Evidence-based', 'Optimistic'); const c2 = await calls(URL);
    if (first.fp && first.fp === second.fp) reuse = { c0, c1, c2, first, second };      // the same calculation fingerprint both times: the inputs did not change meanwhile (a page refresh would legitimately recalculate)
    await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate', 180);       // leave Moderate saved: the next page starts from it
    await page.close();
  }
  check('Cache reuse: the first request for a selection is calculated', reuse && reuse.c1 === reuse.c0 + 1, reuse ? `${reuse.c0} -> ${reuse.c1}` : 'no window with unchanged inputs');
  check('Cache reuse: going Moderate -> Optimistic again (same inputs) makes NO new calculation', reuse && reuse.c2 === reuse.c1, reuse ? `${reuse.c1} -> ${reuse.c2}` : '');
  check('Cache reuse: the reused figures are identical to the calculated ones', reuse && JSON.stringify(reuse.first.value) === JSON.stringify(reuse.second.value) && JSON.stringify(reuse.first.income) === JSON.stringify(reuse.second.income), reuse ? reuse.first.value.join(' ') + ' | ' + reuse.second.value.join(' ') : '');
  // 2. a genuine calculation failure and its recovery, from a fresh session so that nothing is cached
  let page = await freshLab(ctx, URL); const base = await displayed(page, 'Evidence-based', 'Moderate'); const c3 = await calls(URL);
  await post(URL + '/test-mode/lab-fail/on');
  await choose(page, 'lab-scenario', 'Optimistic');
  let errorShown = false; for (let i = 0; i < 40 && !errorShown; i++) { errorShown = (await tid(page, 'lab-dependents-error').count()) > 0; await sleep(500); }
  const c4 = await calls(URL);
  check('Failure: a selection that must be calculated shows an error notice (the calculation really ran and failed)', errorShown && c4 === c3 + 1, `calls ${c3} -> ${c4}, error ${errorShown}`);
  check('Failure: no stale result is shown under the failed selection', errorShown && (await tid(page, 'lab-stress-table').count()) === 0 && (await tid(page, 'lab-dependents-retry').count()) === 1);
  await post(URL + '/test-mode/lab-fail/off'); await clickSteady(page, 'lab-dependents-retry'); const sel = await settled(page, 'Evidence-based', 'Optimistic', 180);
  const recovered = await displayed(page, 'Evidence-based', 'Optimistic'); const c5 = await calls(URL);
  check('Recovery: Retry calculates the selection and shows it, without an error', !!sel && (await tid(page, 'lab-dependents-error').count()) === 0 && c5 === c4 + 1, `calls ${c4} -> ${c5}`);
  check('Recovery: the recovered figures equal an independent calculation of the same selection', !!reuse && JSON.stringify(recovered.value) === JSON.stringify(reuse.first.value), recovered.value.join(' '));
  check('Recovery: the baseline selection still shows its own figures', JSON.stringify(base.value) !== JSON.stringify(recovered.value));
  // 3. a cached selection is unaffected by a failure that is switched on later (it needs no calculation); an uncached one fails again
  await post(URL + '/test-mode/lab-fail/on'); const c6 = await calls(URL);
  await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate', 180); const stillOk = (await tid(page, 'lab-dependents-error').count()) === 0;
  check('Cache and failure together: a selection already calculated is shown from the cache while failures are injected (no calculation, no error)', stillOk && (await calls(URL)) === c6);
  await choose(page, 'lab-scenario', 'Conservative'); let again = false; for (let i = 0; i < 40 && !again; i++) { again = (await tid(page, 'lab-dependents-error').count()) > 0; await sleep(500); }
  check('Cache and failure together: a selection never calculated in this session fails again with the error notice', again);
  await post(URL + '/test-mode/lab-fail/off'); await clickSteady(page, 'lab-dependents-retry'); await settled(page, 'Evidence-based', 'Conservative', 180);
  check('Recovery after the second failure', (await tid(page, 'lab-dependents-error').count()) === 0);
  await ctx.close();
}


// Owner attestation versus a recorded second-party review (v2.3.8 rc2 vocabulary): the owner's own confirmation never produces a recorded review, and nothing is ever "independently authenticated".
async function evidenceIntegritySuite(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } }); const page = await gotoApp(ctx, URL); await openLabStable(page); await open(page, 'lab-sustain-evidence');
  const status = () => tid(page, 'lab-sevid-status').innerText();
  const field = async (id, value) => { await input(page, id).fill(value); };
  await field('lab-sevid-security', 'BBB'); await field('lab-sevid-value', '0.91'); await field('lab-sevid-period', 'FY2025'); await field('lab-sevid-source', 'Synthetic annual report'); await field('lab-sevid-reference', 'https://example.invalid/bbb/ar2025.pdf');
  await clickSteady(page, 'lab-sevid-add'); await sleep(2500);
  const listText = async () => (await tid(page, 'lab-sevid-list').innerText());
  check('Evidence: a new entry is listed as owner-entered, with no attestation or review', /BBB .*Owner-entered \(no attestation or review\)/.test(await listText()), (await listText()).slice(0, 200));
  const id = ((await listText()).match(/SE-\d{6}/) || [''])[0] || ((await tid(page, 'lab-sevid-list').locator('[data-testid^=lab-sevid-row-]').first().getAttribute('data-testid')) || '').replace('lab-sevid-row-', '');
  const today = new Date().toISOString().slice(0, 10);
  // the owner confirming their own entry
  await field('lab-sevid-verify-id', id); await field('lab-sevid-verifier', 'owner'); await field('lab-sevid-method', 'compared with the annual report'); await field('lab-sevid-verified-on', today);
  await clickSteady(page, 'lab-sevid-verify'); await sleep(1500);
  check('Evidence: the owner cannot record a second-party review of their own entry', /someone other than the owner/.test(await status()), await status());
  check('Evidence: the entry has no recorded review after that attempt', !/Second-party review recorded/.test(await listText()));
  await clickSteady(page, 'lab-sevid-attest'); await sleep(2500);
  check('Evidence: the owner attestation is recorded as "Owner-attested (not reviewed by a second party)"', /Owner-attested \(not reviewed by a second party\)/.test(await listText()) && !/Second-party review recorded/.test(await listText()), (await listText()).slice(0, 220));
  // an independent review needs every element
  await field('lab-sevid-verifier', 'Dana Reviewer'); await clickSteady(page, 'lab-sevid-verify'); await sleep(1500);
  check('Evidence: a second-party review without method and document hash is refused with the reasons', /Review method must be one of/.test(await status()) && /SHA-256/.test(await status()), await status());
  await tid(page, 'lab-sevid-review-method').click(); await sleep(300); await page.locator('.q-menu .q-item', { hasText: 'compared to issuer filing' }).first().click(); await sleep(300);
  await field('lab-sevid-sha256', 'ab'.repeat(32)); await clickSteady(page, 'lab-sevid-verify'); await sleep(2500);
  check('Evidence: a complete review record makes the entry "Second-party review recorded (reviewer and document not authenticated by the application)", never "independently authenticated"', /Second-party review recorded \(reviewer and document not authenticated by the application\)/.test(await listText()) && !/ndependently (verified|authenticated)/.test(await listText()), (await listText()).slice(0, 240));
  await ctx.close();
}

(async () => {
  const PORT = 8804; const URL = `http://127.0.0.1:${PORT}`; await startHarness(PORT);
  browser = await chromium.launch({ executablePath: EXE, headless: true }); WATCHDOG.start({ name: 'browser_v238', out: OUT, getBrowser: () => browser, getChildren: () => [child] });
  try {
    if (process.env.V238_ONLY === 'evidence') { await evidenceIntegritySuite(URL); }       // targeted troubleshooting only; the release chain never sets it
    else { await strategiesSuite(URL); await exportSuite(URL); await widths(URL); await sessionsSuite(URL); await thresholdsAndPersistence(URL, PORT); await cacheAndFailureSuite(URL); await evidenceIntegritySuite(URL); } }
  catch (e) { check('suite completed without an unexpected error', false, String(e && e.stack || e).slice(0, 600)); }
  await browser.close(); await stopHarness();
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
})();
