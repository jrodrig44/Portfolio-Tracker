"""Run the Playwright browser suites one after another with local stall protection and strict result verification (v2.3.8).

    python tests/run_browser_suites.py --python <app python.exe> --node <node.exe> --playwright-modules <node_modules> --out <dir> [--suites v238 v237 ...] [--keep-going]
    python tests/run_browser_suites.py --verify-only <dir> [--suites ...]        # re-verify the logs of an earlier run; starts nothing

Each suite is started in its own process and loads ``tests/suite_watchdog.cjs`` (a stall is a suite with no progress for 90 s; 180 s only while a calculation is demonstrably
active; diagnostics are captured and only that suite's own processes are terminated).  This runner adds an outer guard that needs no browser: if a suite's output file has not
grown for ``--silent-seconds`` (default 300) or the suite exceeds ``--suite-limit`` (default 50 minutes), the suite's own process tree is ended by process id.  It checks every
30 seconds, writes everything to files under ``--out`` and prints ONE line per suite.  It never starts the application against real data (every suite uses a disposable harness),
never touches processes it did not start, and never retries a suite.

A suite counts as PASSED only when ALL of these hold (``verify_suite_log``):
  1. its process exited with status 0 (not a stall, not killed),
  2. its log ends with the completion marker ``<passed>/<total> passed`` that the suite prints only after its last assertion,
  3. ``passed == total`` in that marker, and the number of ``PASS`` lines plus ``FAIL`` lines in the log equals ``total`` (no assertion went missing or was hidden),
  4. there is no ``FAIL`` line and no ``STALL`` line.
Anything else is FAIL, STALL or INCOMPLETE.  Every requested suite is recorded as ``not run`` in ``<out>/chain-summary.json`` BEFORE the first one starts, and the summary is
rewritten after each suite, so a runner that is interrupted or killed leaves a file that names the suites without a verified result.  The final line is ``CHAIN COMPLETE`` only
when every requested suite passed verification; otherwise ``CHAIN FAILED``, ``CHAIN INCOMPLETE`` or ``CHAIN INTERRUPTED`` names the suites.  Exit status: 0 verified complete
chain, 1 failures, 3 a stall, 4 incomplete chain (a suite not run or not verified, or the runner interrupted).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

SUITES = {
    "v238": "browser_v238",
    "v238_refresh": "browser_v238_refresh",
    "v237": "browser_v237",
    "v236": "browser_v236",
    "v235": "browser_v235",
    "refresh_preservation": "browser_refresh_preservation",
    "sector_refresh": "browser_sector_refresh",
}
CHECK_SECONDS = 30
MARKER = re.compile(r"^(\d+)/(\d+) passed\s*$", re.M)


def end_tree(pid: int) -> None:
    """End one process tree by process id (a suite this runner started); nothing else is touched."""
    subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True, check=False)


def verify_suite_log(text: str, exit_code: int | None) -> dict:
    """Verify one suite from its log and exit status: ``status`` is PASS, FAIL, STALL or INCOMPLETE, with the counts and the reason it did not pass."""
    passed = len(re.findall(r"^PASS\b", text, re.M))
    failed = len(re.findall(r"^FAIL\b", text, re.M))
    stall = next((line for line in text.splitlines() if line.startswith("STALL")), "")
    markers = MARKER.findall(text)
    result = dict(passed_lines=passed, failed_lines=failed, marker=None, exit_code=exit_code)
    if stall:
        return dict(result, status="STALL", reason=stall[:300])
    if exit_code is None:
        return dict(result, status="INCOMPLETE", reason="the suite did not run or its process did not finish")
    if not markers:
        return dict(result, status="INCOMPLETE", reason="no completion marker ('<n>/<n> passed') in the log: the suite did not reach its last assertion (exit status %s)" % exit_code)
    done, total = (int(x) for x in markers[-1])
    result["marker"] = "%d/%d" % (done, total)
    if failed or done != total or exit_code != 0:
        return dict(result, status="FAIL", reason="%d failed assertion(s); marker %d/%d; exit status %s" % (failed, done, total, exit_code))
    if total == 0:
        return dict(result, status="INCOMPLETE", reason="the suite ran no assertions")
    if passed + failed != total or passed != done:
        return dict(result, status="INCOMPLETE", reason="assertion lines (%d PASS, %d FAIL) do not match the marker %d/%d: results are missing or were not logged" % (passed, failed, done, total))
    return dict(result, status="PASS", reason="")


def write_summary(out: Path, order: list[str], results: dict[str, dict], state: str) -> None:
    body = dict(state=state, updated=time.strftime("%Y-%m-%d %H:%M:%S"), suites={name: results.get(name, dict(status="not run", reason="not started")) for name in order})
    (out / "chain-summary.json").write_text(json.dumps(body, indent=2), encoding="utf-8")


def run_suite(name: str, args: argparse.Namespace, out: Path, owned: list) -> tuple[int | None, str]:
    log = out / f"{name}.log"
    evidence = out / name
    env = dict(os.environ, PORTFOLIO_TRACKER_SKIP_DOTENV="1", NODE_PATH=args.playwright_modules)
    root = Path(__file__).resolve().parent.parent
    with log.open("wb") as handle:
        process = subprocess.Popen([args.node, f"tests/{SUITES[name]}.cjs", args.python, str(evidence)], cwd=root, env=env, stdout=handle, stderr=subprocess.STDOUT)
    owned.append(process)
    started = time.time()
    last_size, last_growth = 0, time.time()
    while process.poll() is None:
        time.sleep(CHECK_SECONDS)
        size = log.stat().st_size if log.exists() else 0
        if size != last_size:
            last_size, last_growth = size, time.time()
        if time.time() - last_growth > args.silent_seconds:
            end_tree(process.pid)
            return None, f"no output for {args.silent_seconds} s (outer guard); the suite's process tree was ended"
        if time.time() - started > args.suite_limit:
            end_tree(process.pid)
            return None, f"suite exceeded {args.suite_limit} s; the suite's process tree was ended"
    return process.returncode, ""


def final_line(order: list[str], results: dict[str, dict], interrupted: bool = False) -> tuple[str, int]:
    bad = [n for n in order if results.get(n, {}).get("status") != "PASS"]
    if not bad:
        return f"CHAIN COMPLETE: {len(order)} of {len(order)} suites verified (exit status, completion marker and every assertion line).", 0
    failed = [n for n in bad if results.get(n, {}).get("status") in ("FAIL", "STALL")]
    missing = [n for n in bad if n not in failed]
    prefix = "CHAIN INTERRUPTED" if interrupted else ("CHAIN FAILED" if failed else "CHAIN INCOMPLETE")
    parts = []
    if failed:
        parts.append("failed or stalled: " + ", ".join(failed))
    if missing:
        parts.append("not verified (not run, missing or incomplete result): " + ", ".join(missing))
    code = 3 if any(results.get(n, {}).get("status") == "STALL" for n in failed) else (1 if failed else 4)
    return f"{prefix}: {len(order) - len(bad)} of {len(order)} suites verified; " + "; ".join(parts) + ". This is NOT a complete validation chain.", code


def verify_only(args: argparse.Namespace) -> int:
    out = Path(args.verify_only)
    order = args.suites or list(SUITES)
    results = {}
    for name in order:
        log = out / f"{name}.log"
        if not log.exists():
            results[name] = dict(status="INCOMPLETE", reason="no log file", passed_lines=0, failed_lines=0, marker=None)
        else:
            text = log.read_text(encoding="utf-8", errors="replace")
            marker = MARKER.findall(text)
            exit_code = None if not marker else (0 if marker[-1][0] == marker[-1][1] else 1)       # the exit status of an old run was not kept: the completion marker stands in for it
            results[name] = verify_suite_log(text, exit_code)
        r = results[name]
        print(f"{r['status']}  {name}: {r['passed_lines']} PASS lines, {r['failed_lines']} FAIL lines, marker {r['marker']} {r.get('reason', '')}".rstrip(), flush=True)
    line, code = final_line(order, results)
    print(line, flush=True)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python")
    parser.add_argument("--node")
    parser.add_argument("--playwright-modules")
    parser.add_argument("--out")
    parser.add_argument("--verify-only", help="verify the logs in this directory instead of running suites")
    parser.add_argument("--suites", nargs="*", default=None)
    parser.add_argument("--keep-going", action="store_true", help="continue after a failed suite (never after a stall)")
    parser.add_argument("--silent-seconds", type=int, default=300)
    parser.add_argument("--suite-limit", type=int, default=50 * 60)
    args = parser.parse_args()
    if args.verify_only:
        return verify_only(args)
    for needed in ("python", "node", "playwright_modules", "out"):
        if not getattr(args, needed):
            parser.error(f"--{needed.replace('_', '-')} is required")
    order = args.suites or list(SUITES)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}
    owned: list = []
    write_summary(out, order, results, "running")                                     # every suite is "not run" until it has a verified result

    def interrupted(_signum, _frame):
        for process in owned:                                                          # only the suite processes this runner started
            if process.poll() is None:
                end_tree(process.pid)
        line, _ = final_line(order, results, interrupted=True)
        write_summary(out, order, results, "interrupted")
        print(line, flush=True)
        os._exit(4)
    for sig in (signal.SIGINT, signal.SIGTERM) + ((signal.SIGBREAK,) if hasattr(signal, "SIGBREAK") else ()):
        signal.signal(sig, interrupted)

    for name in order:
        began = time.time()
        code, note = run_suite(name, args, out, owned)
        log = out / f"{name}.log"
        result = verify_suite_log(log.read_text(encoding="utf-8", errors="replace") if log.exists() else "", code)
        if note:
            result = dict(result, status="STALL", reason=note)
        results[name] = result
        write_summary(out, order, results, "running")
        status = result["status"]
        print(f"{status}  {name}: {result['passed_lines']} passed, {result['failed_lines']} failed, marker {result['marker']} in {int(time.time() - began)} s (log {log})"
              + (f". {result['reason']}" if result["reason"] else "") + (f" Diagnostics: {out / name / 'stall-diagnostics'}" if status == "STALL" else ""), flush=True)
        if status == "STALL" or (status != "PASS" and not args.keep_going):
            break
    line, code = final_line(order, results)
    write_summary(out, order, results, "complete" if code == 0 else "incomplete")
    print(line, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
