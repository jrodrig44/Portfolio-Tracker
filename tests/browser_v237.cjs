// v2.3.7 browser regression: ONE selection (projection method, scenario, distribution treatment) drives every Strategy Lab section.
//   NODE_PATH=<node_modules> node tests/browser_v237.cjs <python.exe> <output-dir>
// Switching the method or scenario must update the stress tests, strategy-gap drivers, ESPP comparison, distribution sensitivity, holding reconciliation and
// interpretation WITHOUT navigation or a reload, never show a result under a selection it was not calculated for, make no Yahoo/SEC/AI request, and survive a
// reload and an application restart.  Also: largest sector with its name, readable distribution-sensitivity labels, labels above each section, 320-1440 px.
// Disposable, loopback-only, synthetic data; the provider transport is blocked (the evidence refresh uses the harness's fake provider only).
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-v237';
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
  child = spawn(PYTHON, ['tests/v237_harness.py', '--port', String(port), '--state-file', STATE, ...(ROOT ? ['--root', ROOT] : [])], { cwd: path.resolve(__dirname, '..') });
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
    catch (e) { lastError = e; await page.keyboard.press('Escape').catch(() => {}); await sleep(4000); }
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
// Verify one selection end to end: every dependent section names it and the stress baseline equals the main comparison.
async function verifySelection(page, label, methodLabel, scenario, extra = {}) {
  const sel = await settled(page, methodLabel, scenario);
  check(label + ': dependent sections calculated for the selection (no stale result, no reload)', !!sel, sel ? '' : 'timed out');
  if (!sel) return;
  const active = await tid(page, 'lab-active-selection').innerText();
  check(label + ': active methodology and scenario labelled above the comparison', active.includes(methodLabel) && active.includes('Scenario: ' + scenario), active.slice(0, 160));
  await open(page, 'lab-stress');
  const stressText = await tid(page, 'lab-stress-table').innerText();
  const main = await mainFigures(page, 10); const base = await stressBaseline(page, 10);
  check(label + ': stress table states the same method and scenario', stressText.includes(methodLabel) && stressText.includes(scenario), stressText.slice(0, 200));
  check(label + ': stress baseline equals the main comparison (value and income, strategy A, 10 years)', base.value === main.value && base.income === main.income, `main ${main.value}/${main.income} stress ${base.value}/${base.income}`);
  check(label + ': stress table confirms the baseline match', /matches the main strategy comparison/.test(stressText));
  for (const [id, name] of [['lab-stress-selection', 'stress'], ['lab-gap-selection', 'gap'], ['lab-espp-selection', 'ESPP'], ['lab-distribution-selection', 'distribution sensitivity'], ['lab-reconciliation-selection', 'reconciliation']]) {
    if (!(await tid(page, id).count())) { check(label + ': ' + name + ' section present', id === 'lab-gap-selection' ? true : false); continue; }
    const t = await tid(page, id).innerText().catch(() => '');
    check(label + ': ' + name + ' section labelled with the selection', t.includes(methodLabel) && t.includes('Scenario: ' + scenario), t.slice(0, 120));
  }
  if (extra.espp) { await open(page, 'lab-espp'); const lens = await tid(page, 'lab-espp-lens').innerText(); check(label + ': ESPP lens follows the selected method', lens.includes(methodLabel) || lens.includes(extra.espp), lens.slice(0, 120)); }
  return { main, base };
}

async function desktop(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const errors = [];
  const page = await gotoApp(ctx, URL); page.on('pageerror', e => errors.push(String(e)));
  const before = await getJson(URL + '/test-mode/state.json');
  await openLab(page);
  await page.evaluate(() => { window.__v237_marker = 'kept'; });                       // a navigation or reload would drop this
  let v = await verifySelection(page, 'Initial (Uniform, Moderate)', 'Uniform assumptions', 'Moderate');
  const uniformStress = v && v.base.value;
  // evidence for the evidence-based method (the harness's fake provider; a manual action)
  await clickEvidenceRefresh(page); await sleep(9000);
  await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 });
  const callsAfterEvidence = (await getJson(URL + '/test-mode/state.json')).history_calls.length;
  check('Evidence stored through the manual refresh only', callsAfterEvidence >= 6, String(callsAfterEvidence));
  await page.evaluate(() => { window.__v237_marker = 'kept'; });
  // --- Uniform -> Evidence-based
  await choose(page, 'lab-method', 'Evidence-based');
  let sawPending = false, staleShown = false;
  for (let i = 0; i < 12; i++) {                                                         // the old stress table must disappear at once; a pending notice stands in
    const pending = await tid(page, 'lab-dependents-pending').count(); const stress = await tid(page, 'lab-stress-table').count();
    if (pending) sawPending = true; if (stress && !pending) { const t = await tid(page, 'lab-stress-table').innerText(); if (!t.includes('Evidence-based')) staleShown = true; }
    if (!pending && stress) break; await sleep(250);
  }
  check('Uniform -> Evidence-based: a recalculation notice replaces the old results (no stale stress table under the new method)', sawPending && !staleShown, `pending=${sawPending} stale=${staleShown}`);
  v = await verifySelection(page, 'Uniform -> Evidence-based', 'Evidence-based', 'Moderate', { espp: 'Evidence-based' });
  check('Uniform -> Evidence-based: stress baseline changed with the method', v && v.base.value !== uniformStress, `${uniformStress} -> ${v && v.base.value}`);
  check('Switching the method needed no reload or navigation', (await page.evaluate(() => window.__v237_marker)) === 'kept');
  const evidenceBaseline = v && v.base.value;
  const state1 = await getJson(URL + '/test-mode/state.json');
  check('Method switch made no Yahoo request', state1.history_calls.length === callsAfterEvidence, `${callsAfterEvidence} -> ${state1.history_calls.length}`);
  check('Selection saved in the lab settings only', state1.lab_settings && state1.lab_settings.method === 'evidence_based' && state1.lab_settings.scenario === 'Moderate');
  check('Holdings and profile unchanged by selection changes', JSON.stringify(state1.holdings) === JSON.stringify(before.holdings) && JSON.stringify(state1.profile) === JSON.stringify(before.profile));
  // sections in detail under evidence-based
  await open(page, 'lab-espp'); let espp = await tid(page, 'lab-espp-table').innerText();
  check('ESPP comparison under the selected method, diagnostic lens separately labelled', /Lens: \*?\*?Evidence-based/.test(espp.replace(/\*/g, '')) || /Evidence-based/.test(espp));
  await choose(page, 'lab-espp-lens', 'Equal-total-return'); espp = await tid(page, 'lab-espp-table').innerText();
  check('ESPP diagnostic lens identifies itself as a different methodology', /Diagnostic comparison with a different methodology/.test(espp));
  await open(page, 'lab-distribution-sensitivity'); const dist = await tid(page, 'lab-distribution-table').innerText(); fs.writeFileSync(path.join(OUT, 'distribution.txt'), dist);
  check('Distribution sensitivity: separate Scenario and Investment strategy columns', /Scenario\s+Investment strategy/.test(dist));
  for (const w of ['Baseline', 'Constant yield sensitivity', 'High-yield distributions reduced 25%', 'High-yield distributions reduced 50%', 'No dividend reinvestment', 'Current contributions', 'AI-recommended'])
    check('Distribution sensitivity names: ' + w, dist.includes(w));
  check('Distribution sensitivity: no cryptic "A (A)" labels or ACB-style rankings', !/\b[A-E](-[A-Z]+)? \([ABC]\)/.test(dist) && !/\t[ABC]{3}\t/.test(dist) && !/Legend: A =/.test(dist));
  check('Distribution sensitivity names the selected method', /Evidence-based/.test(dist));
  await open(page, 'lab-gap'); const gap = await tid(page, 'lab-gap-table').innerText();
  check('Gap drivers calculated under the selected method', /evidence-based/.test(gap) && /Moderate scenario/.test(gap));
  await open(page, 'lab-reconciliation'); const rec = await tid(page, 'lab-reconciliation-table').innerText();
  check('Holding reconciliation under the selected method', /Evidence-based/.test(rec));
  const interp = await tid(page, 'lab-interpretation-text').innerText().catch(() => '');
  check('Interpretation generated for the selected method and scenario', /Under Evidence-based, Moderate scenario/.test(interp), interp.slice(0, 160));
  // sector name beside its percentage
  await open(page, 'lab-sectors'); const sec = await tid(page, 'lab-sector-table').innerText(); const compare = (await mainFigures(page, 10)).text;
  check('Largest sector shows its name next to its percentage (comparison table)', /Largest sector[^\n]*\t[A-Z][A-Za-z ]+ \d+\.\d+%/.test(compare), (compare.match(/Largest sector[^\n]*/) || [''])[0]);
  check('Largest sector: combined direct and fund exposure stated in the sector table', /Largest sector \(combined direct and fund look-through\)/.test(sec) && /inside funds/.test(sec));
  check('No negative-zero percentages on the page', !/(?<![\d.])-0\.0+%/.test(await text(page)));
  // --- scenario changes
  for (const scenario of ['Optimistic', 'Conservative', 'Moderate']) {
    await choose(page, 'lab-scenario', scenario); v = await verifySelection(page, 'Evidence-based, ' + scenario, 'Evidence-based', scenario);
  }
  check('Back to Moderate reproduces the earlier evidence-based stress baseline exactly', v && v.base.value === evidenceBaseline, `${evidenceBaseline} vs ${v && v.base.value}`);
  // --- Evidence-based -> Uniform
  await choose(page, 'lab-method', 'Uniform assumptions'); v = await verifySelection(page, 'Evidence-based -> Uniform', 'Uniform assumptions', 'Moderate');
  check('Evidence-based -> Uniform: baseline returns to the uniform value', v && v.base.value === uniformStress, `${uniformStress} vs ${v && v.base.value}`);
  check('Method switches still needed no reload', (await page.evaluate(() => window.__v237_marker)) === 'kept');
  // --- user-defined
  await open(page, 'lab-evidence'); await tid(page, 'lab-user-BBB-price_growth').fill('-3'); await tid(page, 'lab-user-BBB-dividend_growth').fill('-2'); await tid(page, 'lab-user-save').click({ timeout: 10000 }); await sleep(7000);
  await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 });
  await choose(page, 'lab-method', 'User-configured'); v = await verifySelection(page, 'Evidence-based/Uniform -> User-defined', 'User-configured', 'Moderate');
  await choose(page, 'lab-method', 'Evidence-based'); v = await verifySelection(page, 'User-defined -> Evidence-based', 'Evidence-based', 'Moderate');
  // --- alternative allocation change rebuilds under the same selection
  await open(page, 'lab-editor'); await tid(page, 'lab-alt-AAA').fill('55'); await tid(page, 'lab-alt-BBB').fill('45'); await sleep(500);
  const altStatus = await tid(page, 'lab-alt-status').innerText();
  if (/Valid/.test(altStatus)) { await tid(page, 'lab-alt-save').click(); await sleep(8000); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 }); }
  v = await verifySelection(page, 'After an alternative-allocation change', 'Evidence-based', 'Moderate');
  await open(page, 'lab-distribution-sensitivity'); check('Distribution sensitivity names the user-defined alternative once it is saved', /User-defined alternative/.test(await tid(page, 'lab-distribution-table').innerText()));
  // --- ESPP setting change
  await open(page, 'lab-espp-options'); await tid(page, 'lab-espp-retain').fill('30'); await tid(page, 'lab-espp-apply').click(); await sleep(8000); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 });
  v = await verifySelection(page, 'After an ESPP setting change', 'Evidence-based', 'Moderate');
  await open(page, 'lab-espp'); await choose(page, 'lab-espp-lens', 'Evidence-based'); check('ESPP table reflects the changed retained percentage', /Retain 30% of employer shares/.test(await tid(page, 'lab-espp-table').innerText()));
  // --- evidence refresh after the initial calculation keeps the selection (throttled: no second provider retrieval)
  await clickEvidenceRefresh(page); await sleep(8000); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 });
  v = await verifySelection(page, 'After an evidence refresh', 'Evidence-based', 'Moderate');
  const callsNow = (await getJson(URL + '/test-mode/state.json')).history_calls.length; check('Repeated evidence refresh stays throttled (no extra retrieval)', callsNow === callsAfterEvidence, `${callsAfterEvidence} -> ${callsNow}`);
  // --- distribution treatment: the main comparison itself changes
  await choose(page, 'lab-treatment', 'retained as cash');
  await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 }); await sleep(8000);
  v = await verifySelection(page, 'Distributions retained as cash', 'Evidence-based', 'Moderate');
  const retained = await tid(page, 'lab-table').innerText();
  check('Retained-cash treatment applied to the main comparison', /distributions not reinvested/.test(retained) && /Retained cash distributions\s+\$[1-9]/.test(retained));
  check('Retained-cash treatment stated by the stress tests', /retained as cash/.test(await tid(page, 'lab-stress-table').innerText()));
  await choose(page, 'lab-treatment', 'Distributions reinvested'); await sleep(8000); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 });
  v = await verifySelection(page, 'Distributions reinvested again', 'Evidence-based', 'Moderate');
  await page.screenshot({ path: path.join(OUT, 'lab-desktop-evidence-based.png'), fullPage: true });
  // --- exports follow the selection
  await openTab(page, 'Holdings'); await sleep(1500);
  async function download(label) {
    try { const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 120000 }), page.getByRole('button', { name: label }).click()]); const f = path.join(OUT, 'dl-' + dl.suggestedFilename()); await dl.saveAs(f); return f; }
    catch (e) { const note = await page.locator('.q-notification').allInnerTexts().catch(() => []); console.log('download failed for ' + label + ': ' + note.join(' | ').slice(0, 300)); throw e; }
  }
  const md = fs.readFileSync(await download('Portfolio report'), 'utf8'); const js = fs.readFileSync(await download('Structured data'), 'utf8'); const csv = fs.readFileSync(await download('Strategy comparison (CSV)'), 'utf8');
  const zip = fs.readFileSync(await download('Strategy Lab CSV files (zip)')).toString('latin1');
  check('Markdown export carries the active selection and labels each dependent section', /Active selection\.\*\*\s+Methodology: \*\*Evidence-based\*\*\. Scenario: \*\*Moderate\*\*/.test(md) && /### Stress tests[\s\S]{0,400}Methodology: \*\*Evidence-based\*\*/.test(md));
  const parsed = JSON.parse(js);
  check('JSON export carries the selection and its dependent sections', parsed.strategy_lab && parsed.strategy_lab.report && parsed.strategy_lab.report.selection.method === 'evidence_based' && parsed.strategy_lab.report.consistency.ok === true);
  check('CSV export keeps its header and rows', csv.split('\n')[0].startsWith('assumption_set,scenario,strategy') && csv.split('\n').length > 20);
  check('Zip export contains the stress, distribution and ESPP files', zip.includes('stress_scenarios.csv') && zip.includes('distribution_sensitivity.csv') && zip.includes('espp_scenarios.csv'));
  const after = await getJson(URL + '/test-mode/state.json');
  check('Exports and selections left holdings and the profile unchanged', JSON.stringify(after.holdings) === JSON.stringify(before.holdings) && JSON.stringify(after.profile) === JSON.stringify(before.profile));
  check('No page errors (desktop)', errors.length === 0, errors.join(' | ').slice(0, 200));
  await ctx.close();
}

// ---------------------------------------------------------------------------------------------------------------------------------------------------------------
// v2.3.7-rc: recalculation and cache safety.  The recalculation is slowed (and sometimes failed) by the harness so interactions overlap it deterministically.
const post = async (url) => (await fetch(url, { method: 'POST' })).json();
async function stillSame(page, label, methodLabel, scenario, wait = 16) {
  await sleep(wait * 1000);                                        // every older, slower calculation has now finished
  const sel = await tid(page, 'lab-dependents-selection').first().innerText().catch(() => '');
  const pending = await tid(page, 'lab-dependents-pending').count();
  const main = await mainFigures(page, 10); await open(page, 'lab-stress'); const base = await stressBaseline(page, 10);
  check(label + ': after every older calculation finished the newest selection is still shown', !pending && sel.includes(methodLabel) && sel.includes('Scenario: ' + scenario), sel.slice(0, 140));
  check(label + ': stress baseline still equals the main comparison (no stale or out-of-order result)', base.value === main.value && base.income === main.income, `${main.value} vs ${base.value}`);
}
async function races(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const errors = [];
  const page = await gotoApp(ctx, URL); page.on('pageerror', e => errors.push(String(e)));
  await openLab(page); await settled(page, 'Evidence-based', 'Moderate');
  const calls0 = (await getJson(URL + '/test-mode/state.json')).history_calls.length;
  await post(URL + '/test-mode/lab-delay/6');
  // 1+2: rapid method and scenario switching
  await choose(page, 'lab-method', 'Uniform assumptions'); await sleep(700); await choose(page, 'lab-method', 'Evidence-based'); await sleep(700);
  await choose(page, 'lab-scenario', 'Optimistic'); await sleep(700); await choose(page, 'lab-scenario', 'Conservative'); await sleep(700); await choose(page, 'lab-method', 'Uniform assumptions');
  await settled(page, 'Uniform assumptions', 'Conservative'); await stillSame(page, 'Rapid method and scenario switching', 'Uniform assumptions', 'Conservative');
  const saved = await getJson(URL + '/test-mode/state.json'); check('Rapid switching: the saved selection is the newest one', saved.lab_settings.method === 'uniform' && saved.lab_settings.scenario === 'Conservative');
  // 3: distribution treatment changed during a calculation
  await choose(page, 'lab-method', 'Evidence-based'); await sleep(1000); await choose(page, 'lab-treatment', 'retained as cash');
  await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await sleep(3000);
  await settled(page, 'Evidence-based', 'Conservative', 180); await stillSame(page, 'Treatment changed during a calculation', 'Evidence-based', 'Conservative', 16);
  check('Treatment changed during a calculation: retained-cash applied everywhere', /retained as cash/.test(await tid(page, 'lab-stress-table').innerText()) && /distributions not reinvested/.test(await tid(page, 'lab-table').innerText()));
  await choose(page, 'lab-treatment', 'Distributions reinvested'); await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await sleep(3000); await settled(page, 'Evidence-based', 'Conservative', 180);
  // 4: alternative allocation saved during a calculation
  await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate');
  await choose(page, 'lab-method', 'Uniform assumptions'); await sleep(1500);
  await open(page, 'lab-editor'); await tid(page, 'lab-alt-AAA').fill('50'); await tid(page, 'lab-alt-BBB').fill('50'); await sleep(500);
  if (/Valid/.test(await tid(page, 'lab-alt-status').innerText())) { await tid(page, 'lab-alt-save').click(); }
  await sleep(4000); await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await settled(page, 'Uniform assumptions', 'Moderate', 180);
  await stillSame(page, 'Allocation saved during a calculation', 'Uniform assumptions', 'Moderate', 16);
  // 5: ESPP option changed during a calculation
  await choose(page, 'lab-method', 'Evidence-based'); await sleep(1500);
  await open(page, 'lab-espp-options'); await tid(page, 'lab-espp-retain').fill('35'); await tid(page, 'lab-espp-apply').click(); await sleep(4000);
  await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await settled(page, 'Evidence-based', 'Moderate', 180); await stillSame(page, 'ESPP option changed during a calculation', 'Evidence-based', 'Moderate', 16);
  await open(page, 'lab-espp'); check('ESPP option changed during a calculation: the final table uses the new option', /Retain 35% of employer shares/.test(await tid(page, 'lab-espp-table').innerText()));
  // 6: evidence refresh during a calculation (throttled: no provider request)
  await choose(page, 'lab-method', 'Uniform assumptions'); await sleep(1500);
  await clickEvidenceRefresh(page); await sleep(5000);
  await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await settled(page, 'Uniform assumptions', 'Moderate', 180); await stillSame(page, 'Evidence refresh during a calculation', 'Uniform assumptions', 'Moderate', 16);
  // 7: background market refresh during a calculation (the existing refresh protection)
  await choose(page, 'lab-method', 'Evidence-based'); await sleep(1500); await page.getByRole('button', { name: 'Refresh Data' }).click(); await sleep(6000);
  await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await settled(page, 'Evidence-based', 'Moderate', 180); await stillSame(page, 'Market refresh during a calculation', 'Evidence-based', 'Moderate', 16);
  // 8: navigating to other tabs during a calculation
  await choose(page, 'lab-method', 'Uniform assumptions'); await sleep(1500); await openTab(page, 'Holdings'); await openTab(page, 'Insights'); await openTab(page, 'Analysis');
  await open(page, 'strategy-lab-expansion'); await tid(page, 'lab-disclosure').waitFor({ timeout: 90000 }); await settled(page, 'Uniform assumptions', 'Moderate', 180); await stillSame(page, 'Tab navigation during a calculation', 'Uniform assumptions', 'Moderate', 16);
  // 9: export while a recalculation is pending reflects the newest selection
  await choose(page, 'lab-scenario', 'Optimistic'); await sleep(1000);
  const pendingNow = await tid(page, 'lab-dependents-pending').count(); await openTab(page, 'Holdings'); await sleep(800);
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 150000 }), page.getByRole('button', { name: 'Portfolio report' }).click()]); const f = path.join(OUT, 'race-export.md'); await dl.saveAs(f); const md = fs.readFileSync(f, 'utf8');
  check('Export while recalculation is pending carries the newest selection (Optimistic)', pendingNow > 0 && /Active selection\.\*\*\s+Methodology: \*\*Uniform assumptions\*\*\. Scenario: \*\*Optimistic\*\*/.test(md), 'pending at click: ' + pendingNow);
  await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion'); await settled(page, 'Uniform assumptions', 'Optimistic', 180); await choose(page, 'lab-method', 'Evidence-based'); await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate', 180);
  // 11: calculation failure and recovery
  await post(URL + '/test-mode/lab-delay/0'); await post(URL + '/test-mode/lab-fail/on');
  await choose(page, 'lab-scenario', 'Optimistic');
  let errorShown = false; for (let i = 0; i < 80 && !errorShown; i++) { errorShown = (await tid(page, 'lab-dependents-error').count()) > 0; await sleep(500); }
  check('Calculation failure: an error notice replaces the results (no stale results shown)', errorShown && (await tid(page, 'lab-stress-table').count()) === 0);
  await post(URL + '/test-mode/lab-fail/off'); await tid(page, 'lab-dependents-retry').click(); await settled(page, 'Evidence-based', 'Optimistic', 180);
  await stillSame(page, 'Recovery after a failure (Retry)', 'Evidence-based', 'Optimistic', 3);
  await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate', 180);
  // provider requests and records
  const end = await getJson(URL + '/test-mode/state.json');
  check('No Yahoo request during any selection change or race', end.history_calls.length === calls0, `${calls0} -> ${end.history_calls.length}`);
  check('No page errors (races)', errors.length === 0, errors.join(' | ').slice(0, 200));
  await post(URL + '/test-mode/lab-delay/0');
  await ctx.close();
}
async function sessions(URL) {
  // 10: two browser sessions with different selections; each export follows its own session
  const a = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const b = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
  const pa = await gotoApp(a, URL); const pb = await gotoApp(b, URL);
  await openLab(pa); await settled(pa, 'Evidence-based', 'Moderate'); await openLab(pb); await settled(pb, 'Evidence-based', 'Moderate');
  await choose(pa, 'lab-scenario', 'Optimistic'); await settled(pa, 'Evidence-based', 'Optimistic', 180);
  await choose(pb, 'lab-method', 'Uniform assumptions'); await choose(pb, 'lab-scenario', 'Conservative'); await settled(pb, 'Uniform assumptions', 'Conservative', 180);
  const selA = await tid(pa, 'lab-dependents-selection').first().textContent(); const selB = await tid(pb, 'lab-dependents-selection').first().textContent();
  check('Two sessions: each keeps its own displayed selection', selA.includes('Evidence-based') && selA.includes('Optimistic') && selB.includes('Uniform assumptions') && selB.includes('Conservative'), 'A: ' + selA.slice(0, 110) + ' | B: ' + selB.slice(0, 110));
  const mainA = await mainFigures(pa, 10); await open(pa, 'lab-stress'); const baseA = await stressBaseline(pa, 10);
  check('Two sessions: session A is still internally consistent after session B changed the saved selection', mainA.value === baseA.value);
  await openTab(pa, 'Holdings'); await sleep(800);
  const [dla] = await Promise.all([pa.waitForEvent('download', { timeout: 150000 }), pa.getByRole('button', { name: 'Portfolio report' }).click()]); const fa = path.join(OUT, 'session-a.md'); await dla.saveAs(fa);
  check('Two sessions: session A exports ITS selection (Evidence-based, Optimistic) although B saved another', /Methodology: \*\*Evidence-based\*\*\. Scenario: \*\*Optimistic\*\*/.test(fs.readFileSync(fa, 'utf8').split('Active selection.**')[1] || ''));
  await a.close(); await b.close();
}

async function persistence(URL, port) {
  // browser reload
  let ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); let page = await gotoApp(ctx, URL);
  await openLab(page);
  let sel = await settled(page, 'Evidence-based', 'Moderate');
  check('Browser reload: the saved selection is restored and every section matches it', !!sel);
  check('Browser reload: method selector shows the saved method', /Evidence-based/.test(await tid(page, 'lab-method').innerText()));
  await verifySelection(page, 'After reload', 'Evidence-based', 'Moderate');
  await choose(page, 'lab-scenario', 'Optimistic'); await settled(page, 'Evidence-based', 'Optimistic');
  await ctx.close();
  // application restart (same disposable root)
  await stopHarness(); await startHarness(port);
  ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); page = await gotoApp(ctx, URL); await openLab(page);
  sel = await settled(page, 'Evidence-based', 'Optimistic');
  check('Application restart: the selection (Evidence-based, Optimistic) survives and all sections are consistent', !!sel);
  const v = await verifySelection(page, 'After restart', 'Evidence-based', 'Optimistic');
  await choose(page, 'lab-scenario', 'Moderate'); await settled(page, 'Evidence-based', 'Moderate');
  await ctx.close();
}

async function widths(URL) {
  for (const w of [320, 390, 430, 768, 1440]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: 900 } }); const page = await gotoApp(ctx, URL); const errors = []; page.on('pageerror', e => errors.push(String(e)));
    await openLab(page); await settled(page, 'Evidence-based', 'Moderate');
    for (const id of ['lab-sectors', 'lab-ledger', 'lab-gap', 'lab-stress', 'lab-espp', 'lab-distribution-sensitivity', 'lab-reconciliation']) await open(page, id);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    check(`${w}px: no horizontal page overflow`, overflow <= 2, `overflow=${overflow}`);
    const boxes = await page.evaluate(() => { const vw = window.innerWidth; const bad = []; for (const id of ['lab-method', 'lab-scenario', 'lab-treatment', 'lab-chart', 'lab-stress-chart', 'lab-active-selection']) { const e = document.querySelector(`[data-testid=${id}]`); if (!e) { bad.push(id + ' missing'); continue; } const r = e.getBoundingClientRect(); if (r.right > vw + 2 || r.left < -2) bad.push(`${id} ${Math.round(r.left)}..${Math.round(r.right)}`); } return bad; });
    check(`${w}px: selectors, banner and charts stay inside the viewport`, boxes.length === 0, boxes.join(', '));
    const scroll = await page.evaluate(() => [...document.querySelectorAll('[data-testid=lab-table] table, [data-testid=lab-stress-table] table, [data-testid=lab-distribution-table] table, [data-testid=lab-reconciliation-table] table')].every(t => t.closest('.overflow-x-auto')));
    check(`${w}px: wide tables scroll inside their own container`, scroll);
    const banner = await tid(page, 'lab-active-selection').innerText();
    check(`${w}px: methodology and scenario label visible`, /Methodology: Evidence-based/.test(banner) && /Scenario: Moderate/.test(banner));
    const sectionsLabelled = await page.evaluate(() => ['lab-sector-selection', 'lab-ledger-selection', 'lab-stress-selection', 'lab-espp-selection', 'lab-distribution-selection', 'lab-reconciliation-selection'].every(id => { const e = document.querySelector(`[data-testid=${id}]`); return e && /Methodology:/.test(e.innerText) && /Scenario:/.test(e.innerText); }));
    check(`${w}px: every major section has its own methodology and scenario label`, sectionsLabelled);
    const touch = await page.evaluate(() => { const n = document.querySelector('[data-testid=lab-method]'); const e = n && (n.closest('.q-field__control') || n); return e ? e.getBoundingClientRect().height : 0; });
    check(`${w}px: selectors have a touch-friendly height`, touch >= 40, String(touch));
    await page.screenshot({ path: path.join(OUT, `lab-${w}.png`), fullPage: true });
    check(`${w}px: no page errors`, errors.length === 0, errors.join(' | ').slice(0, 160));
    await ctx.close();
  }
}

(async () => {
  const PORT = 8803; const URL = `http://127.0.0.1:${PORT}`; await startHarness(PORT);
  browser = await chromium.launch({ executablePath: EXE, headless: true });
  try { await desktop(URL); await races(URL); await persistence(URL, PORT); await widths(URL); await sessions(URL); } catch (e) { check('suite completed without an unexpected error', false, e.stack.split('\n').slice(0, 4).join(' ')); }
  await browser.close(); await stopHarness();
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
})();
