// Local stall watchdog for the Playwright browser suites (v2.3.8).  No network, no AI: it runs inside the suite's own node process.
//
//   const watchdog = require('./suite_watchdog.cjs').start({ name, out: OUT, getBrowser: () => browser, getChildren: () => [child], isActive: optional async () => bool });
//
// Every WATCH_INTERVAL_MS (30 s) it looks for measurable progress: a new line of suite output, growth of the harness log, a change in the visible page text, or (for a long
// calculation) CPU time used by the disposable application process.  A suite with no progress for STALL_MS (90 s) is stalled, except that up to ACTIVE_STALL_MS (180 s) is
// allowed while a calculation is demonstrably active (the Lab shows its "calculating" notice, or the application process is busy).  Beyond that:
//   1. diagnostics are written to <out>/stall-diagnostics/ (last passed and failed assertion, the operation in progress, the last 200 output lines, browser console and page
//      errors, the tail of the application log, page text, a screenshot of every open page and the process list of THIS suite),
//   2. only this suite's own browser and its own disposable application processes are terminated (by process id; never by image name),
//   3. the suite exits with status 3 and prints a STALL line, so a driver script stops instead of waiting.
// Nothing here retries a step, extends a timeout or changes an assertion; it only ends a suite that has stopped moving and says why.
'use strict';
const fs = require('fs'); const path = require('path'); const { execFileSync } = require('child_process');
// The current operation: Playwright's own API log (DEBUG=pw:api) names every call and wait ("waiting for getByTestId(...)").  It is enabled here, before Playwright is loaded,
// and only the last lines are kept in memory (swallowed, not printed); require this module BEFORE 'playwright'.
if (!/pw:api/.test(process.env.DEBUG || '')) process.env.DEBUG = ((process.env.DEBUG || '') + ',pw:api').replace(/^,/, '');
let ownCalls = 0; const apiTail = []; const realWrite = process.stderr.write.bind(process.stderr);
process.stderr.write = (chunk, ...rest) => {
  const text = String(chunk);
  if (/pw:api/.test(text)) { for (const l of text.split('\n')) if (l.trim() && !ownCalls) { apiTail.push(l.replace(/\x1b\[[0-9;]*m/g, '').slice(0, 260)); if (apiTail.length > 60) apiTail.shift(); } return true; }
  return realWrite(chunk, ...rest);
};
const WATCH_INTERVAL_MS = +(process.env.SUITE_WATCH_INTERVAL_MS || 30000);
const STALL_MS = +(process.env.SUITE_STALL_MS || 90000);
const ACTIVE_STALL_MS = +(process.env.SUITE_ACTIVE_STALL_MS || 180000);
const MAX_LINES = 200;

function start(opts) {
  const { name, out, getBrowser = () => null, getChildren = () => [], isActive = null, logFiles = [] } = opts;
  const state = { lastProgress: Date.now(), lines: [], lastPass: '', lastFail: '', lastOperation: '', console: [], pageErrors: [], fingerprint: '', cpu: new Map(), logSizes: new Map(), stopped: false, timer: null, passes: 0, fails: 0 };
  const diag = path.join(out, 'stall-diagnostics'); const harnessLog = path.join(out, 'harness.log');

  // progress by suite output: wrap console.log once
  const original = console.log.bind(console);
  console.log = (...args) => {
    const line = args.map(String).join(' ');
    state.lines.push(line); if (state.lines.length > MAX_LINES) state.lines.shift();
    if (/^PASS\b/.test(line)) { state.lastPass = line.slice(0, 300); state.passes++; }
    else if (/^FAIL\b/.test(line)) { state.lastFail = line.slice(0, 300); state.fails++; }
    state.lastProgress = Date.now(); original(...args);
  };
  // browser console and page errors: attach to every context created from now on
  const attach = (browser) => {
    if (!browser || browser.__watchdog) return; browser.__watchdog = true;
    const make = browser.newContext.bind(browser);
    browser.newContext = async (...a) => {
      const ctx = await make(...a);
      ctx.on('console', m => { state.console.push(`[${m.type()}] ${m.text().slice(0, 300)}`); if (state.console.length > MAX_LINES) state.console.shift(); });
      ctx.on('weberror', e => { state.pageErrors.push(String(e.error()).slice(0, 400)); });
      ctx.on('page', p => p.on('pageerror', e => { state.pageErrors.push(String(e).slice(0, 400)); }));
      return ctx;
    };
  };
  const note = (operation) => { state.lastOperation = operation; state.lastProgress = Date.now(); };

  const cpuSeconds = (pid) => { try { return parseFloat(execFileSync('powershell', ['-NoProfile', '-Command', `(Get-Process -Id ${pid} -ErrorAction Stop).CPU`], { timeout: 8000 }).toString().trim()) || 0; } catch (e) { return null; } };
  const descendants = () => {
    try {
      const rows = JSON.parse(execFileSync('powershell', ['-NoProfile', '-Command', 'Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,@{n="C";e={if($_.CommandLine){$_.CommandLine.Substring(0,[Math]::Min(160,$_.CommandLine.Length))}}} | ConvertTo-Json -Compress'], { timeout: 15000, maxBuffer: 1 << 25 }).toString());
      const byParent = new Map(); for (const r of rows) { if (!byParent.has(r.ParentProcessId)) byParent.set(r.ParentProcessId, []); byParent.get(r.ParentProcessId).push(r); }
      const seen = []; const walk = (pid) => { for (const r of byParent.get(pid) || []) { seen.push(r); walk(r.ProcessId); } };
      for (const c of getChildren()) if (c && c.pid) { const self = rows.find(r => r.ProcessId === c.pid); if (self) seen.push(self); walk(c.pid); }
      walk(process.pid);                                  // the browser and everything else this suite started are its own descendants
      const uniq = new Map(); for (const r of seen) uniq.set(r.ProcessId, r); return [...uniq.values()];
    } catch (e) { return []; }
  };

  async function pagesOf() { const b = getBrowser(); try { return b ? b.contexts().flatMap(c => c.pages()) : []; } catch (e) { return []; } }
  async function pageText() {
    ownCalls++; try { return await pageTextInner(); } finally { setTimeout(() => { ownCalls--; }, 300); }
  }
  async function pageTextInner() {
    let text = ''; for (const p of await pagesOf()) { try { text += await p.evaluate(() => document.body.innerText.slice(0, 4000), null).catch(() => ''); } catch (e) { /* closed */ } }
    return text;
  }
  async function calculationActive() {
    ownCalls++; try { return await calculationActiveInner(); } finally { setTimeout(() => { ownCalls--; }, 300); }
  }
  async function calculationActiveInner() {
    for (const p of await pagesOf()) {
      try { if (await p.evaluate(() => !!document.querySelector('[data-testid=lab-dependents-pending],[data-testid=lab-calculating]') || /Calculating|Recalculating/.test(document.body.innerText.slice(0, 6000)))) return 'the page shows a calculation in progress'; } catch (e) { /* ignore */ }
    }
    for (const c of getChildren()) {
      if (!c || !c.pid) continue; const now = cpuSeconds(c.pid); const before = state.cpu.get(c.pid); if (now !== null) state.cpu.set(c.pid, now);
      if (now !== null && before !== undefined && now - before > 3) return `application process ${c.pid} used ${(now - before).toFixed(1)} s of CPU in the last interval`;
    }
    if (isActive) { try { const r = await isActive(); if (r) return String(r); } catch (e) { /* ignore */ } }
    return '';
  }

  async function capture(reason) {
    ownCalls += 1000;                                   // the diagnostics' own page calls must not replace the recorded operation
    fs.mkdirSync(diag, { recursive: true });
    const stamp = new Date().toISOString();
    const lines = [];
    lines.push(`suite: ${name}`, `time: ${stamp}`, `reason: ${reason}`, `assertions so far: ${state.passes} passed, ${state.fails} failed`, `last passed: ${state.lastPass || '(none)'}`, `last failed: ${state.lastFail || '(none)'}`, `current operation (last Playwright call): ${apiTail.slice(-1)[0] || state.lastOperation || '(none recorded)'}`, `seconds since progress: ${((Date.now() - state.lastProgress) / 1000).toFixed(0)}`);
    fs.writeFileSync(path.join(diag, 'summary.txt'), lines.join('\n') + '\n');
    fs.writeFileSync(path.join(diag, 'playwright-calls.txt'), apiTail.join('\n') + '\n');
    fs.writeFileSync(path.join(diag, 'last-output.txt'), state.lines.join('\n') + '\n');
    fs.writeFileSync(path.join(diag, 'browser-console.txt'), state.console.join('\n') + '\n\nPAGE ERRORS\n' + state.pageErrors.join('\n') + '\n');
    try { const log = fs.readFileSync(harnessLog, 'utf8'); fs.writeFileSync(path.join(diag, 'application-log-tail.txt'), log.split('\n').slice(-120).join('\n')); } catch (e) { /* no log yet */ }
    for (const extra of logFiles) { try { fs.writeFileSync(path.join(diag, 'extra-' + path.basename(extra)), fs.readFileSync(extra, 'utf8').split('\n').slice(-120).join('\n')); } catch (e) { /* ignore */ } }
    fs.writeFileSync(path.join(diag, 'processes.txt'), descendants().map(r => `${r.ProcessId} (parent ${r.ParentProcessId}) ${r.Name} ${r.C || ''}`).join('\n') + '\n');
    let i = 0; for (const p of await pagesOf()) { i++; try { await p.screenshot({ path: path.join(diag, `page-${i}.png`), timeout: 8000 }); } catch (e) { /* ignore */ } try { fs.writeFileSync(path.join(diag, `page-${i}-text.txt`), (await p.evaluate(() => document.body.innerText.slice(0, 20000))) + '\n\nURL ' + p.url()); } catch (e) { /* ignore */ } }
  }

  function killOwn() {
    // only this suite's own disposable application processes and its browser; by process id
    for (const r of descendants()) { try { execFileSync('taskkill', ['/PID', String(r.ProcessId), '/F', '/T'], { timeout: 15000, stdio: 'ignore' }); } catch (e) { /* already gone */ } }
    for (const c of getChildren()) { try { if (c && c.pid) execFileSync('taskkill', ['/PID', String(c.pid), '/F', '/T'], { timeout: 15000, stdio: 'ignore' }); } catch (e) { /* already gone */ } }
  }

  async function tick() {
    if (state.stopped) return;
    // other measurable progress: harness log growth, a change in the visible text
    try { const size = fs.statSync(harnessLog).size; if (size !== state.logSizes.get('h')) { state.logSizes.set('h', size); state.lastProgress = Math.max(state.lastProgress, Date.now()); } } catch (e) { /* no log */ }
    const text = await pageText(); const fp = String(text.length) + ':' + text.slice(0, 200) + text.slice(-200);
    if (fp !== state.fingerprint && state.fingerprint !== '') { /* the page changed: counts only when the suite is waiting inside a calculation */ if (/Calculating|Recalculating|pending/i.test(text)) state.lastProgress = Date.now(); }
    state.fingerprint = fp;
    const lastCall = apiTail.slice(-1)[0] || ''; const callKey = lastCall.replace(/\s*\+?\d+ms\s*$/, '').replace(/^\S+\s+pw:api\s+/, '');
    if (callKey !== state.lastCall) { state.lastCall = callKey; state.lastCallAt = Date.now(); }
    const idle = Date.now() - state.lastProgress;
    if (idle < STALL_MS) return;
    const active = await calculationActive();
    if (active && idle < ACTIVE_STALL_MS) { original(`WATCHDOG ${name}: ${(idle / 1000).toFixed(0)} s without a new assertion, calculation active (${active}); allowed up to ${ACTIVE_STALL_MS / 1000} s`); return; }
    state.stopped = true;
    const reason = active ? `no progress for ${(idle / 1000).toFixed(0)} s although a calculation looked active (${active}); the ${ACTIVE_STALL_MS / 1000} s limit for an active calculation was exceeded` : `no progress for ${(idle / 1000).toFixed(0)} s and no calculation is active`;
    original(`STALL  ${name}: ${reason}. Last passed: ${state.lastPass || '(none)'}. Operation: ${apiTail.slice(-1)[0] || state.lastOperation || '(unknown)'}. Capturing diagnostics in ${diag}`);
    try { await capture(reason); } catch (e) { original('WATCHDOG diagnostics error: ' + e.message); }
    killOwn(); original(`STALL  ${name}: own browser and application processes terminated`); process.exit(3);
  }
  attach(getBrowser());
  state.timer = setInterval(() => { tick().catch(e => original('WATCHDOG error: ' + e.message)); }, WATCH_INTERVAL_MS);
  state.timer.unref();
  return { note, attach, stop: () => { state.stopped = true; clearInterval(state.timer); }, state, capture, killOwn };
}
module.exports = { start, WATCH_INTERVAL_MS, STALL_MS, ACTIVE_STALL_MS };
