// Self-test of tests/suite_watchdog.cjs (disposable, loopback-free, no application): proves that a stalled suite is detected, diagnosed and ended, that only its own processes
// are terminated, and that an active calculation is allowed longer than a stalled step.
//   NODE_PATH=<node_modules> node tests/watchdog_selftest.cjs <python.exe> [output-dir]
'use strict';
const WATCHDOG = require('./suite_watchdog.cjs');
const { chromium } = require('playwright');
const { spawn, spawnSync, execFileSync } = require('child_process');
const fs = require('fs'); const path = require('path');
const PYTHON = process.argv[2]; const OUT = process.argv[3] || 'evidence-watchdog'; const MODE = process.env.WATCHDOG_SELFTEST_MODE || '';
const EXE = process.env.USERPROFILE + '/AppData/Local/ms-playwright/chromium-1260/chrome-win64/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const alive = pid => { try { process.kill(pid, 0); return true; } catch (e) { return false; } };

async function stalledSuite() {                       // runs in a child node process with short limits
  const child = spawn(PYTHON, ['-c', 'import time; time.sleep(600)']); fs.writeFileSync(path.join(OUT, 'own-child.pid'), String(child.pid));
  const browser = await chromium.launch({ executablePath: EXE, headless: true }); await sleep(500); const kids = JSON.parse(execFileSync('powershell', ['-NoProfile', '-Command', `Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq ${process.pid} -and $_.Name -match 'chrome' } | Select-Object -First 1 ProcessId | ConvertTo-Json -Compress`]).toString()); fs.writeFileSync(path.join(OUT, 'own-browser.pid'), String(kids.ProcessId));
  WATCHDOG.start({ name: 'selftest-' + MODE, out: OUT, getBrowser: () => browser, getChildren: () => [child] });
  const page = await (await browser.newContext()).newPage();
  await page.setContent(MODE === 'active' ? '<body><div data-testid="lab-dependents-pending">Calculating</div></body>' : '<body>idle page</body>');
  await page.evaluate(() => console.log('console message before the stall'));
  console.log('PASS  the last successful assertion before the stall');
  await page.getByTestId('never-appears').click({ timeout: 600000 });       // a wait that never ends
}

async function driver() {
  fs.rmSync(OUT, { recursive: true, force: true }); fs.mkdirSync(OUT, { recursive: true });
  const bystander = spawn(PYTHON, ['-c', 'import time; time.sleep(600)']);          // an unrelated process that must survive
  const results = []; const check = (name, ok, detail = '') => { results.push(!!ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); };
  try {
    for (const mode of ['stalled', 'active']) {
      const dir = path.join(OUT, mode); fs.mkdirSync(dir, { recursive: true });
      const t0 = Date.now();
      const run = spawnSync(process.execPath, [__filename, PYTHON, dir], { env: { ...process.env, WATCHDOG_SELFTEST_MODE: mode, SUITE_WATCH_INTERVAL_MS: '1000', SUITE_STALL_MS: '5000', SUITE_ACTIVE_STALL_MS: '11000' }, encoding: 'utf8', timeout: 90000 });
      const seconds = (Date.now() - t0) / 1000; const out = (run.stdout || '') + (run.stderr || '');
      const diag = path.join(dir, 'stall-diagnostics'); const read = f => { try { return fs.readFileSync(path.join(diag, f), 'utf8'); } catch (e) { return ''; } };
      check(`${mode}: the suite is ended with the stall status (3)`, run.status === 3, `status ${run.status}`);
      check(`${mode}: a STALL line names the suite, the last assertion and the operation`, /STALL\s+selftest-.*Last passed: PASS  the last successful assertion before the stall.*Operation: .*never-appears/s.test(out), out.split('\n').find(l => /STALL/.test(l)) || '');
      check(`${mode}: summary records the last assertion and the current Playwright call`, /last passed: PASS  the last successful assertion/.test(read('summary.txt')) && /never-appears/.test(read('summary.txt')), read('summary.txt').split('\n').slice(0, 6).join(' | '));
      check(`${mode}: the browser console and the Playwright call log were captured`, /console message before the stall/.test(read('browser-console.txt')) && /never-appears/.test(read('playwright-calls.txt')));
      check(`${mode}: a screenshot and the page text were captured`, fs.existsSync(path.join(diag, 'page-1.png')) && fs.statSync(path.join(diag, 'page-1.png')).size > 500 && read('page-1-text.txt').length > 0);
      check(`${mode}: the process list of the suite was captured`, read('processes.txt').length > 0);
      const childPid = +fs.readFileSync(path.join(dir, 'own-child.pid'), 'utf8'); const browserPid = +fs.readFileSync(path.join(dir, 'own-browser.pid'), 'utf8');
      await sleep(1500);
      check(`${mode}: its own application process and browser were terminated`, !alive(childPid) && !alive(browserPid), `child ${alive(childPid)} browser ${alive(browserPid)}`);
      check(`${mode}: an unrelated process was NOT terminated`, alive(bystander.pid));
      if (mode === 'stalled') check('stalled: ended at the 90 s limit scaled to the test (5 s), not the 180 s limit', seconds < 30, seconds.toFixed(1) + ' s in total');
      else check('active calculation: allowed beyond the stall limit (5 s) and ended at the active limit (11 s)', /calculation active/.test(out) && seconds > 12, seconds.toFixed(1) + ' s in total');
    }
  } finally { try { execFileSync('taskkill', ['/PID', String(bystander.pid), '/F', '/T'], { stdio: 'ignore' }); } catch (e) { /* gone */ } }
  console.log(`\n${results.filter(Boolean).length}/${results.length} passed`); process.exit(results.every(Boolean) ? 0 : 1);
}

if (MODE) { fs.mkdirSync(OUT, { recursive: true }); stalledSuite().catch(e => { console.log('selftest suite error ' + e.message); process.exit(2); }); } else driver();
