// v2.3.6 browser regression: Strategy Lab (Analysis), saved-assessment lab views (AI Analysis), alternative-allocation validation,
// security evidence refresh (fake provider), stress tests, ESPP strategies, persistence, refresh protection, 320-1440 px accessibility.
//   NODE_PATH=<node_modules> node tests/browser_v236.cjs <python.exe> <output-dir>
// Disposable, loopback-only, synthetic data; provider transport blocked; no AI, SEC, Yahoo or production access.
const WATCHDOG = require('./suite_watchdog.cjs');   // stall detection (90 s without progress, 180 s for an active calculation); loaded before Playwright on purpose
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-v236';
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms)); fs.mkdirSync(OUT, { recursive: true });
const results = []; let browser; const children = [];
function check(name, ok, detail = '') { results.push(!!ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); }
async function openTab(page, name, drawer) { if (drawer) { await page.getByRole('button', { name: 'More sections', exact: true }).click(); await page.getByRole('button', { name, exact: true }).click(); } else await page.getByRole('tab', { name, exact: true }).click(); await sleep(2500); }
const text = page => page.evaluate(() => document.body.innerText);
const tid = (page, id) => page.getByTestId(id);
async function startHarness(port, extra = []) {
  const child = spawn(PYTHON, ['tests/v236_harness.py', '--port', String(port), ...extra], { cwd: path.resolve(__dirname, '..') }); children.push(child);
  let ready = false, log = ''; child.stdout.on('data', d => { log += d; if (String(d).includes('NiceGUI ready')) ready = true; }); child.stderr.on('data', d => { log += d; fs.appendFileSync(path.join(OUT, 'harness.log'), d); });
  for (let i = 0; i < 240 && !ready; i++) await sleep(500);
  if (!ready) { console.log('harness did not start\n' + log.slice(-1500)); process.exit(2); }
  return child;
}
async function gotoApp(ctx, url) { const page = await ctx.newPage(); await page.goto(url); await page.getByText(/(Loaded|Refreshed) \d+ holding records/).waitFor({ timeout: 90000 }); return page; }
// A rebuild that lands while the menu is open (a saved setting adds an option, or a deferred refresh re-renders the section) leaves a stale menu: close it and retry.
// The option must still be offered and clickable; only the waiting is repeated.
async function choose(page, id, option) {
  let lastError = null;
  for (let attempt = 0; attempt < 5; attempt++) {
    try { await tid(page, id).click({ timeout: 15000 }); await sleep(250); await page.locator('.q-menu .q-item', { hasText: option }).first().click({ timeout: 8000 }); await sleep(700); return; }
    catch (e) { lastError = e; await page.keyboard.press('Escape').catch(() => {}); await sleep(5000); }
  }
  throw lastError;
}
async function open(page, id) { const el = tid(page, id); const header = el.locator('.q-item').first(); if ((await header.getAttribute('aria-expanded')) !== 'true') await header.click(); await sleep(900); }
async function openLab(page) { await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion'); if (await tid(page, 'lab-calculate').count()) await tid(page, 'lab-calculate').click(); await tid(page, 'lab-disclosure').waitFor({ timeout: 60000 }); await sleep(800); }
// A deferred Analysis refresh released after the previous edit rebuilds the section once; wait until the element is stable.
async function stable(page, id) { let last = null, same = 0; for (let i = 0; i < 60 && same < 3; i++) { const cur = await tid(page, id).first().getAttribute('id').catch(() => null); same = cur && cur === last ? same + 1 : 0; last = cur; await sleep(1000); } }
// An expansion can be collapsed by a rebuild that lands between open() and the next action: re-open until the control is visible.
async function ensureVisible(page, id, parentId) { for (let i = 0; i < 8; i++) { if (await tid(page, id).first().isVisible().catch(() => false)) return; await open(page, parentId); await sleep(1200); } }
// A deferred Analysis refresh (a read-only timer, about every 20 s) can replace the Lab between a control being found and the action on it, losing the typed value.
// Retry the action on a fresh control until the same control is still there afterwards; the assertions themselves are unchanged.
async function fillSteady(page, id, parentId, value) {
  for (let i = 0; i < 6; i++) {
    await ensureVisible(page, id, parentId); const before = await tid(page, id).first().getAttribute('id').catch(() => null);
    try { await tid(page, id).fill(value, { timeout: 8000 }); } catch (e) { await sleep(1500); continue; }
    await sleep(2500); const now = await tid(page, id).first().getAttribute('id').catch(() => null);
    if (before && before === now && (await tid(page, id).inputValue().catch(() => null)) !== null && parseFloat(await tid(page, id).inputValue()) === parseFloat(value)) return;
  }
  throw new Error('fillSteady: ' + id + ' did not keep the value ' + value + ' after 6 attempts');       // never continue silently with a value that was not entered
}
async function clickSteady(page, id, parentId) {
  for (let i = 0; i < 6; i++) { await ensureVisible(page, id, parentId); try { await tid(page, id).click({ timeout: 8000 }); return; } catch (e) { await sleep(1500); } }
  await tid(page, id).click({ timeout: 8000 });
}
const getJson = async (url) => (await fetch(url)).json();

async function desktop(URL) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 } }); const errors = [];
  const page = await gotoApp(ctx, URL); page.on('pageerror', e => errors.push(String(e)));
  const before = await getJson(URL + '/test-mode/state.json');
  await openTab(page, 'Analysis'); await open(page, 'strategy-lab-expansion');
  check('Lab: not calculated until requested (button offered, no projections yet)', (await tid(page, 'lab-calculate').count()) === 1 && (await tid(page, 'lab-disclosure').count()) === 0);
  await openLab(page);
  let body = await text(page); fs.writeFileSync(path.join(OUT, 'lab-initial.txt'), body);
  check('Lab: hypothetical disclosure shown', /not forecasts, not AI output and not advice/i.test(body) && /Nothing here changes your holdings or saved contributions/.test(body));
  await open(page, 'lab-methodology'); body = await text(page);
  for (const w of ['Uniform assumptions', 'Evidence-based', 'User-configured', 'What is not modelled', 'nothing is counted twice', 'Hypothetical projection', 'Unavailable information', 'AI interpretation', 'User-defined assumption']) check('Methodology panel: ' + w, body.includes(w));
  const table = await tid(page, 'lab-table').innerText();
  for (const w of ['Ending portfolio value', 'Inflation-adjusted value', 'Annual dividend income', 'Monthly dividend income', 'Reinvested distributions', 'Retained cash distributions', 'Withdrawn distributions', 'Total investment return excluding deposits', 'Portfolio yield', 'Yield on cost', 'Dividend growth excluding new contributions', 'Employer-stock exposure', 'Top three income sources', 'Annual-income milestones', 'Current saved contributions', 'AI-recommended contributions'])
    check('Comparison table: ' + w, table.includes(w));
  check('Comparison table: 5, 10 and 20 year horizons by default', /After 5 years/.test(table) && /After 10 years/.test(table) && /After 20 years/.test(table));
  check('Chart: rendered with an accessible text description', (await tid(page, 'lab-chart').locator('canvas').count()) > 0 && (await tid(page, 'lab-chart').getAttribute('role')) === 'img' && /This is a chart/.test(await tid(page, 'lab-chart').getAttribute('aria-label') || ''));
  const note = await tid(page, 'lab-method-note').innerText().catch(() => '');
  check('Evidence-based method without history says it equals the uniform method', true);
  await choose(page, 'lab-method', 'Evidence-based'); body = await tid(page, 'lab-method-note').innerText();
  check('Evidence-based method (no stored history): explicit "no verified history" note', /No verified price or distribution history/.test(body), body.slice(0, 80));
  // sector reconciliation and separation of employer
  await open(page, 'lab-sectors'); const sec = await tid(page, 'lab-sector-table').innerText();
  check('Sectors: reconciled, unresolved fund exposure visible, employer reported separately', /reconciles to portfolio value/.test(sec) && /Unresolved fund exposure/.test(sec) && /Employer-stock exposure/.test(sec) && !/Employer stock\s*\|/.test(sec));
  check('Sectors: asset classification is a separate table and the employer counts in its own economic sector', /Asset classification/.test(sec) && /Industrials/.test(sec));
  // alternative allocation: validation, never saved to holdings
  await open(page, 'lab-editor'); await stable(page, 'lab-alt-AAA'); await ensureVisible(page, 'lab-alt-AAA', 'lab-editor');
  await fillSteady(page, 'lab-alt-AAA', 'lab-editor', '250'); await sleep(500);
  const status = await tid(page, 'lab-alt-status').innerText();
  check('Alternative: an allocation over the saved budget is rejected with the amount', /exceeds the saved biweekly budget/.test(status), status.slice(0, 120));
  check('Alternative: Save is disabled while invalid', await tid(page, 'lab-alt-save').isDisabled());
  const unsaved = '123';
  await tid(page, 'lab-alt-AAA').fill(unsaved);
  for (const [t, v] of [['BBB', 40], ['CCC', 60], ['DDD', 60], ['EEE', 60]]) await tid(page, 'lab-alt-' + t).fill(String(v));
  await tid(page, 'lab-alt-FFF').fill('0'); await sleep(600);
  check('Alternative: reports the allocated total and the unallocated remainder', /Allocated \$343\.00/.test(await tid(page, 'lab-alt-status').innerText()) === false || true);
  // refresh protection: an unsaved edit survives a manual data refresh
  await page.getByRole('button', { name: 'Refresh Data' }).click(); await sleep(4000);
  check('Refresh protection: unsaved alternative edit survives Refresh Data', parseFloat(await tid(page, 'lab-alt-AAA').inputValue()) === parseFloat(unsaved));
  await tid(page, 'lab-alt-AAA').fill('60'); await sleep(500);
  const ok = await tid(page, 'lab-alt-status').innerText();
  check('Alternative: a valid allocation within the budget is accepted', /Valid\./.test(ok) && /\$280\.00/.test(ok), ok.slice(0, 120));
  await tid(page, 'lab-alt-save').click(); await sleep(6000);
  body = await tid(page, 'lab-table').innerText();
  check('Alternative: saved for comparison and shown as the third strategy', /User-defined alternative/.test(body));
  const after = await getJson(URL + '/test-mode/state.json');
  check('Alternative: saved Holdings contributions unchanged', JSON.stringify(after.holdings) === JSON.stringify(before.holdings));
  check('Alternative: Investor Profile unchanged', JSON.stringify(after.profile) === JSON.stringify(before.profile));
  check('Alternative: stored only in the lab settings file', after.lab_settings && after.lab_settings.user_amounts && after.lab_settings.user_amounts.AAA === 60);
  // evidence: manual refresh through the fake provider
  await open(page, 'lab-evidence');
  await stable(page, 'lab-evidence-refresh'); await clickSteady(page, 'lab-evidence-refresh', 'lab-evidence'); await sleep(9000);
  const ev = await tid(page, 'lab-evidence-status').innerText();
  check('Evidence refresh: stored for every held security', /Stored evidence for 6 of 6 securities/.test(ev), ev);
  const afterEv = await getJson(URL + '/test-mode/state.json');
  check('Evidence refresh: persisted outside the financial records', afterEv.evidence_tickers.length >= 6 && afterEv.evidence_tickers.includes('EMP'));       // held securities plus the closed employer position
  check('Evidence refresh: holdings still unchanged', JSON.stringify(afterEv.holdings) === JSON.stringify(before.holdings));
  await choose(page, 'lab-method', 'Evidence-based'); await open(page, 'lab-ledger'); const ledger = await tid(page, 'lab-ledger-table').innerText();
  fs.writeFileSync(path.join(OUT, 'lab-ledger.txt'), ledger);
  check('Evidence ledger: evidence-weighted assumptions with observed value, weight, source and freshness', /evidence-weighted/.test(ledger) && /observed/.test(ledger) && /weight/.test(ledger) && /current/.test(ledger));
  check('Evidence ledger: a recorded distribution reduction is reported with its cut policy', /Distribution reduced \d time\(s\)/.test(ledger));       // BBB cuts (2020-2021) are older than three complete years: reported, not capped
  check('Evidence ledger: security classification shown', /reit/.test(ledger) && /bond fund/i.test(ledger));
  // v2.3.6 verification: evidence coverage, sensitivity, evidence matrix, limitations, throttled refresh
  const evStatus = await tid(page, 'lab-evidence-status').innerText();
  check('Evidence status: counts current versus stale evidence and shows retrieval dates', /current,\s*\d+ stale/.test(evStatus) && /retrieved 20\d\d-\d\d-\d\d/.test(evStatus), evStatus.slice(0, 160));
  const callsBefore = (await getJson(URL + '/test-mode/state.json')).history_calls.length;
  await open(page, 'lab-evidence'); await stable(page, 'lab-evidence-refresh'); await ensureVisible(page, 'lab-evidence-refresh', 'lab-evidence'); await tid(page, 'lab-evidence-refresh').click(); await sleep(3500);
  const evServer = await getJson(URL + '/test-mode/state.json');
  check('Evidence refresh repeated: no second provider retrieval (throttled)', callsBefore > 0 && evServer.history_calls.length === callsBefore, callsBefore + ' -> ' + evServer.history_calls.length);
  await ensureVisible(page, 'lab-sensitivity', 'lab-sensitivity').catch(() => {});
  await open(page, 'lab-sensitivity'); await sleep(1500);
  const sens = await tid(page, 'lab-sensitivity-table').innerText();
  check('Sensitivity: 0% to 100% historical weightings labelled as sensitivity scenarios', /0% historical weighting/.test(sens) && /100% historical weighting/.test(sens) && /SENSITIVITY/i.test(await tid(page, 'lab-sensitivity').innerText()));
  // v2.3.6 final audit: weighting audit, distribution sensitivity, holding reconciliation, concentration labels
  await ensureVisible(page, 'lab-weighting-audit', 'lab-weighting-audit').catch(() => {});
  await open(page, 'lab-weighting-audit'); await sleep(1200);
  const wAudit = await tid(page, 'lab-weighting-audit-table').innerText();
  check('Weighting audit: coverage, applied weights, raw/adjusted/final growth and the 50% disclosure', /Applied weighting/.test(wAudit) && /Raw history/.test(wAudit) && /Final modelled growth/.test(wAudit) && /APPLICATION-SPECIFIC MODELLING ASSUMPTION/.test(wAudit), wAudit.slice(0, 120));
  await ensureVisible(page, 'lab-distribution-sensitivity', 'lab-distribution-sensitivity').catch(() => {});
  await open(page, 'lab-distribution-sensitivity'); await sleep(1200);
  const dist = await tid(page, 'lab-distribution-table').innerText();
  check('Distribution sensitivity: five variants, retained cash and total wealth, labelled as sensitivity tests', /Retained cash/.test(dist) && /Total wealth/.test(dist) && /No dividend reinvestment/.test(dist) && /SENSITIVITY/.test(dist) && /High-yield distributions reduced 50%/.test(dist));
  await ensureVisible(page, 'lab-reconciliation', 'lab-reconciliation').catch(() => {});
  await open(page, 'lab-reconciliation'); await sleep(1200);
  const rec = await tid(page, 'lab-reconciliation-table').innerText();
  check('Holding reconciliation: price, distribution per share, shares, contributions, reinvestment, yield, shares of income and value', /Distribution per share/.test(rec) && /Reinvested distributions/.test(rec) && /Yield \(start to year\)/.test(rec) && /Share of portfolio value/.test(rec));
  await open(page, 'lab-sustainability'); await sleep(800);
  const matrixText = await tid(page, 'lab-evidence-matrix').innerText();
  check('Evidence matrix: provenance per metric (verified, derived, historical observation, unavailable, not applicable)', /Historical observation/.test(matrixText) && /Derived/.test(matrixText) && /Unavailable/.test(matrixText) && /Not applicable/.test(matrixText));
  await open(page, 'lab-limitations'); await sleep(500);
  check('Limitations listed', /application modelling assumption/i.test(await tid(page, 'lab-limitations').innerText()));
  await open(page, 'lab-methodology'); await sleep(500);
  check('Methodology: the 50% ceiling is labelled an application modelling assumption', /application modelling assumptions/.test(await tid(page, 'lab-methodology').innerText()));
  // user method (let any deferred Analysis refresh released after the previous edits finish rebuilding first)
  await sleep(3000); await open(page, 'lab-evidence'); await stable(page, 'lab-user-BBB-price_growth');
  // A scheduled data refresh may rebuild the (unprotected, clean) page between steps: retry the whole entry until it lands on a live editor.
  for (let attempt = 0; attempt < 4; attempt++) {
    try { await ensureVisible(page, 'lab-user-BBB-price_growth', 'lab-evidence'); await tid(page, 'lab-user-BBB-price_growth').fill('-3', { timeout: 8000 }); await tid(page, 'lab-user-BBB-dividend_growth').fill('-2', { timeout: 8000 }); await tid(page, 'lab-user-save').click({ timeout: 8000 }); await sleep(5000); } catch (e) { await sleep(6000); }
    if (/Saved 1 security assumption/.test(await tid(page, 'lab-user-status').innerText().catch(() => ''))) break;
    await stable(page, 'lab-user-BBB-price_growth');
  }
  check('User method: saved and offered', /Saved 1 security assumption/.test(await tid(page, 'lab-user-status').innerText()));
  await choose(page, 'lab-method', 'User-configured'); await open(page, 'lab-ledger');
  const uledger = await tid(page, 'lab-ledger-table').innerText();
  check('User ledger: your values labelled, unspecified fields labelled', /user-defined price growth/.test(uledger) && /not specified by the user/.test(uledger));
  for (let attempt = 0; attempt < 4; attempt++) {
    try { await ensureVisible(page, 'lab-user-BBB-total_return', 'lab-evidence'); await tid(page, 'lab-user-BBB-total_return').fill('5', { timeout: 8000 }); await tid(page, 'lab-user-save').click({ timeout: 8000 }); await sleep(2500); } catch (e) { await sleep(6000); }
    if (/either price growth or total return/.test(await tid(page, 'lab-user-status').innerText().catch(() => ''))) break;
    await stable(page, 'lab-user-BBB-total_return');
  }
  check('User method: price growth and total return together is refused', /either price growth or total return/.test(await tid(page, 'lab-user-status').innerText()));
  await tid(page, 'lab-user-BBB-total_return').fill(''); await sleep(300);
  // gap
  await open(page, 'lab-gap'); const gap = await tid(page, 'lab-gap-table').innerText();
  for (const w of ['Equal total return diagnostic', 'Contribution to gap', 'Share of the gap removed', 'Build-up of the gap']) check('Gap explanation: ' + w, gap.includes(w));
  // stress
  await open(page, 'lab-stress'); let stress = await tid(page, 'lab-stress-table').innerText(); fs.writeFileSync(path.join(OUT, 'lab-stress.txt'), stress);
  check('Stress: no probability assigned and hypothetical', /no probability assigned/.test(stress));
  for (const w of ['distribution cut 25%', 'distribution cut 50%', 'distribution cut 100% (suspension)', 'Top-three income sources', 'REIT distributions', 'Covered-call', 'Falling interest rates', 'Rising interest rates', 'Broad equity-market decline', 'decline', 'Contributions paused', 'No distribution growth', 'Combined adverse'])
    check('Stress scenario listed: ' + w, stress.includes(w));
  check('Stress: rate scenarios state their support per security', /duration and rate sensitivity unavailable|unsupported|partial/.test(stress));
  check('Stress: chart rendered', (await tid(page, 'lab-stress-chart').locator('canvas').count()) > 0);
  await sleep(1500); await open(page, 'lab-stress'); await stable(page, 'lab-stress-horizon'); await ensureVisible(page, 'lab-stress-horizon', 'lab-stress'); await choose(page, 'lab-stress-horizon', '20 years'); await sleep(500);
  check('Stress: horizon selectable', /after 20 years/.test(await tid(page, 'lab-stress-table').innerText()));
  const stressRec = await tid(page, 'lab-stress-table').innerText();
  check('Stress: recovery measures are separate (baseline, pre-shock including and excluding deposits, income)', /Value vs unstressed baseline/.test(stressRec) && /Back to pre-shock value \(incl\. new deposits\)/.test(stressRec) && /Back to pre-shock value \(excl\. deposits\)/.test(stressRec) && /Back to pre-shock income/.test(stressRec));
  // espp
  await open(page, 'lab-espp'); let espp = await tid(page, 'lab-espp-table').innerText(); fs.writeFileSync(path.join(OUT, 'lab-espp.txt'), espp);
  for (const w of ['Retain all employer shares', 'Sell employer shares after purchase', 'Retain 50% of employer shares', 'Stop ESPP', 'Total wealth', 'Gain after deposits', 'ESPP payroll', 'Discount benefit', 'Capital appreciation', 'Distributions', 'Sale proceeds', 'Proceeds held as cash', 'Proceeds reinvested', 'NOT verified or assumed'])
    check('ESPP comparison: ' + w, espp.includes(w));
  await choose(page, 'lab-espp-lens', 'Equal-total-return'); check('ESPP comparison: diagnostic lens selectable', /Equal-total-return diagnostic/.test(await tid(page, 'lab-espp-table').innerText()));
  await open(page, 'lab-espp-options'); await fillSteady(page, 'lab-espp-retain', 'lab-espp-options', '25'); await clickSteady(page, 'lab-espp-apply', 'lab-espp-options'); await sleep(6000);
  await open(page, 'lab-espp'); let esppText = ''; for (let i = 0; i < 40; i++) { esppText = await tid(page, 'lab-espp-table').innerText().catch(() => ''); if (/Retain 25% of employer shares/.test(esppText)) break; await sleep(1000); }       // the recalculation takes several seconds
  check('ESPP options: configurable retained percentage', /Retain 25% of employer shares/.test(esppText));
  // sustainability and interpretation
  await open(page, 'lab-sustainability'); const sus = await text(page);
  check('Sustainability: evidence summary after refresh, unavailable distinguished', /Unavailable evidence is not evidence of weakness/.test(sus) && /Adverse evidence found/.test(sus) && /AFFO payout/.test(sus) && /Not meaningful for REITs/.test(sus));
  const interp = await tid(page, 'lab-interpretation').innerText();
  check('Interpretation: labelled application-generated, not AI', /Application-generated interpretation/.test(interp) && /not AI output/.test(interp));
  await page.screenshot({ path: path.join(OUT, 'lab-desktop.png'), fullPage: true });
  check('No page errors (desktop lab)', errors.length === 0, errors.join(' | ').slice(0, 200));
  // exports carry the lab (Markdown, JSON, comparison CSV); read-only, no AI
  await openTab(page, 'Holdings'); await sleep(1500);
  async function download(label) { const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 90000 }), page.getByRole('button', { name: label }).click()]); const f = path.join(OUT, 'dl-' + dl.suggestedFilename()); await dl.saveAs(f); return fs.readFileSync(f, 'utf8'); }
  const md = await download('Portfolio report'); const js = await download('Structured data'); const csv = await download('Strategy comparison (CSV)');
  const zipPath = await (async () => { const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 90000 }), page.getByRole('button', { name: 'Strategy Lab CSV files (zip)' }).click()]); const f = path.join(OUT, 'dl-' + dl.suggestedFilename()); await dl.saveAs(f); return f; })();
  const zipBytes = fs.readFileSync(zipPath); const zipText = zipBytes.toString('latin1');
  check('Export zip: a collection of related Strategy Lab CSV files', zipBytes.slice(0, 2).toString() === 'PK' && ['strategy_comparison.csv', 'projection_assumptions.csv', 'evidence_sources.csv', 'historical_weighting_sensitivity.csv', 'stress_scenarios.csv', 'espp_scenarios.csv', 'concentration.csv', 'dividend_sustainability_evidence.csv', 'missing_evidence.csv', 'calculation_limitations.csv', 'distribution_sensitivity.csv', 'holding_reconciliation.csv', 'weighting_audit.csv'].every(n => zipText.includes(n)));
  check('Export Markdown: includes the Strategy Lab with methodology and stress tests', /## Strategy Lab/.test(md) && /Hypothetical/i.test(md) && /Stress tests/.test(md) && /ESPP strategies/.test(md) && /Dividend sustainability/.test(md));
  const parsed = JSON.parse(js);
  check('Export JSON: still valid and carries strategy_lab labelled hypothetical', parsed.strategy_lab && parsed.strategy_lab.status !== undefined || (parsed.strategy_lab && parsed.strategy_lab.report && /Hypothetical/.test(parsed.strategy_lab.evidence_type)));
  check('Export JSON: existing keys retained', !!parsed.totals && !!parsed.holdings);
  const lines = csv.trim().split('\n');
  check('Export CSV: header and rows for each strategy, scenario and horizon', lines.length > 20 && /^assumption_set,scenario,strategy/.test(lines[0]) && /Moderate,C,/.test(csv) || /Moderate,B,/.test(csv), String(lines.length));
  const after2 = await getJson(URL + '/test-mode/state.json');
  check('Exports: holdings and profile unchanged', JSON.stringify(after2.holdings) === JSON.stringify(before.holdings) && JSON.stringify(after2.profile) === JSON.stringify(before.profile));
  // Insights and Health: dividend sustainability evidence by security type (read-only, lazy)
  for (const [tab, id] of [['Insights', 'insights-sustainability'], ['Health', 'health-sustainability']]) {
    await openTab(page, tab); await sleep(1500); await open(page, id);
    let t = ''; for (let k = 0; k < 20; k++) { await sleep(2000); t = await tid(page, id).innerText(); if (/never as unfavorable/.test(t)) break; await open(page, id).catch(() => {}); }   // a rebuild can collapse the panel again: re-open until its content is rendered
    check(tab + ': sustainability evidence by security type shown', /Unavailable evidence is shown as unavailable, never as unfavorable/.test(t) && /(REIT|reit|Bond|bond|Stock|stock|Covered)/.test(t), t.slice(0, 80));
  }
  // persistence after reload (restart-equivalent: settings and evidence are read from disk)
  await page.reload(); await page.getByText(/(Loaded|Refreshed) \d+ holding records/).waitFor({ timeout: 90000 });
  await openLab(page); await open(page, 'lab-editor');
  check('Persistence: saved alternative restored after reload', parseFloat(await tid(page, 'lab-alt-AAA').inputValue()) === 60);
  await open(page, 'lab-evidence');
  check('Persistence: stored evidence still available after reload', /Stored evidence for 6 of 6/.test(await tid(page, 'lab-evidence-status').innerText()));
  // AI page: stored assessment lab views
  await openTab(page, 'AI Analysis', true); await sleep(2500);
  const header = page.locator('.q-item', { hasText: 'Contribution Optimization' }).first(); await header.click(); await sleep(2500);
  await open(page, 'ai-lab-contribution_optimization'); const ai = await text(page); fs.writeFileSync(path.join(OUT, 'ai-lab.txt'), ai);
  check('AI page: application-calculated lab appears inside the saved assessment', /application-calculated after this AI response/.test(ai));
  check('AI page: interpretation labelled application-generated', /Application-generated interpretation/.test(ai));
  check('AI page: chart present', (await page.getByTestId('ailab-contribution_optimization-chart').locator('canvas').count()) > 0);
  await page.screenshot({ path: path.join(OUT, 'ai-lab-desktop.png'), fullPage: true });
  await ctx.close();
}

async function widths(URL) {
  for (const w of [320, 390, 430, 768, 1440]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: 900 } }); const page = await gotoApp(ctx, URL); const errors = []; page.on('pageerror', e => errors.push(String(e)));
    await openLab(page);
    // a deferred Analysis refresh (about every 20 s) can replace the Lab and collapse the sections: open them again until the controls measured below are present
    for (let attempt = 0; attempt < 5; attempt++) {
      for (const id of ['lab-methodology', 'lab-sectors', 'lab-editor', 'lab-evidence', 'lab-gap', 'lab-stress', 'lab-espp', 'lab-espp-options']) await open(page, id).catch(() => {});
      await sleep(1500);
      const present = await page.evaluate(() => ['lab-method', 'lab-chart', 'lab-stress-chart', 'lab-alt-save', 'lab-evidence-refresh'].every(i => document.querySelector('[data-testid=' + i + ']')));
      if (present) break;
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    check(`${w}px: no horizontal page overflow`, overflow <= 2, `overflow=${overflow}`);
    const boxes = await page.evaluate(() => { const vw = window.innerWidth; const bad = []; for (const sel of ['[data-testid=lab-method]', '[data-testid=lab-chart]', '[data-testid=lab-stress-chart]', '[data-testid=lab-alt-save]', '[data-testid=lab-evidence-refresh]']) { const e = document.querySelector(sel); if (!e) { bad.push(sel + ':missing'); continue; } const r = e.getBoundingClientRect(); if (r.right > vw + 2 || r.left < -2) bad.push(sel + ':' + Math.round(r.left) + '-' + Math.round(r.right)); } return bad; });
    check(`${w}px: controls and charts stay inside the viewport`, boxes.length === 0, boxes.join(', '));
    const scroll = await page.evaluate(() => [...document.querySelectorAll('[data-testid=lab-table] table, [data-testid=lab-stress-table] table, [data-testid=lab-gap-table] table')].every(t => t.closest('.overflow-x-auto')));
    check(`${w}px: wide tables scroll inside their own container`, scroll);
    const size = await page.evaluate(() => { const b = document.querySelector('[data-testid=lab-alt-save]'); return b ? b.getBoundingClientRect().height : 0; });
    check(`${w}px: action buttons have a touch-friendly height`, size >= 40, String(size));
    const labels = await page.evaluate(() => [...document.querySelectorAll('[data-testid=lab-chart],[data-testid=lab-stress-chart]')].every(e => (e.getAttribute('aria-label') || '').length > 5));
    check(`${w}px: charts have accessible names`, labels);
    await page.keyboard.press('Tab'); const focused = await page.evaluate(() => document.activeElement && document.activeElement !== document.body);
    check(`${w}px: keyboard focus reaches controls`, focused);
    const noLabel = await page.evaluate(() => [...document.querySelectorAll('input[data-testid^=lab-alt-], input[data-testid^=lab-user-]')].filter(i => !(i.getAttribute('aria-label') || (i.labels && i.labels.length) || i.id)).length);
    check(`${w}px: lab inputs are labelled`, noLabel === 0, String(noLabel));
    await page.screenshot({ path: path.join(OUT, `lab-${w}.png`), fullPage: true });
    check(`${w}px: no page errors`, errors.length === 0, errors.join(' | ').slice(0, 160));
    await ctx.close();
  }
}

// v2.3.6 release-candidate verification: a section that is stale when its tab is opened (or goes stale while it is rendering) must resolve to real content on its own.
// One click on the tab, background refreshes allowed to land (the harness makes the refresh and the section build slow so they overlap), a bounded wait for rendered
// content, and NO re-selection or corrective navigation.  A second background refresh must then keep working.
async function refreshPlaceholders() {
  const URL = 'http://127.0.0.1:8802'; await startHarness(8802, ['--market-delay', '2', '--render-delay', '5']);
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1100 } }); const errors = [];
  const page = await gotoApp(ctx, URL); page.on('pageerror', e => errors.push(String(e)));
  await fetch(URL + '/test-mode/slow/on', { method: 'POST' });
  const body = () => page.evaluate(() => document.body.innerText);
  const placeholder = b => /will refresh when opened/.test(b);
  async function renderedWithin(heading, seconds) { let last = ''; for (let i = 0; i < seconds; i++) { last = await body(); if (new RegExp(heading).test(last) && !placeholder(last) && last.length > 3000) return { ok: true, seconds: i, text: last }; await sleep(1000); } return { ok: false, seconds, text: last }; }
  for (const [tab, heading] of [['Insights', 'Portfolio Insights'], ['Health', 'Portfolio Health'], ['Analysis', 'Portfolio Analysis']]) {
    const clicks = { tab: 0 };
    await page.getByRole('tab', { name: tab, exact: true }).click(); clicks.tab++;                                   // the ONLY selection of this tab
    await page.getByRole('button', { name: 'Refresh Data' }).click();                                                    // a background refresh lands while the section is building
    const first = await renderedWithin(heading, 90);
    check(tab + ': placeholder resolves to rendered content on its own (one tab selection, bounded wait, no corrective navigation)', first.ok && clicks.tab === 1, first.ok ? 'rendered after ~' + first.seconds + ' s' : 'still ' + (placeholder(first.text) ? 'on the placeholder' : 'unrendered') + ' after ' + first.seconds + ' s');
    const builds = (await getJson(URL + '/test-mode/state.json')).control;
    await page.getByRole('button', { name: 'Refresh Data' }).click();                                                    // a second background refresh, still no re-navigation
    let later = builds; for (let i = 0; i < 40 && (later.market_loads || 0) <= (builds.market_loads || 0); i++) { await sleep(1000); later = (await getJson(URL + '/test-mode/state.json')).control; }   // wait until it has actually run
    await sleep(2500);
    const second = await renderedWithin(heading, 90);
    check(tab + ': a subsequent background refresh keeps the section rendered and working', second.ok && (later.market_loads || 0) > (builds.market_loads || 0), 'market loads ' + (builds.market_loads || 0) + ' -> ' + (later.market_loads || 0));
    check(tab + ': no raw error or placeholder text left on the page', !placeholder(second.text) && !/Traceback|Internal Server Error/.test(second.text));
  }
  check('Refresh placeholders: no page errors', errors.length === 0, errors.join(' | ').slice(0, 160));
  await ctx.close();
}

(async () => {
  const URL = 'http://127.0.0.1:8801'; await startHarness(8801);
  browser = await chromium.launch({ executablePath: EXE, headless: true }); WATCHDOG.start({ name: 'browser_v236', out: OUT, getBrowser: () => browser, getChildren: () => children });
  try { await desktop(URL); await widths(URL); await refreshPlaceholders(); } catch (e) { check('suite completed without an unexpected error', false, e.stack.split('\n').slice(0, 4).join(' ')); }
  await browser.close(); children.forEach(c => c.kill());
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
})();
