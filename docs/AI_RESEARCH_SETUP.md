# Public financial research setup — Phase 5B.1

## Phase 5B.3 update

For isolated event tests run `python -m unittest tests.test_phase5b3_events tests.test_phase5b3_workflow`. Run `python -m tests.benchmark_phase5b3` for synthetic timings. `python -m tests.manual_closed_positions --dividend-events --port 8772` creates a marked temporary fixture; `tests/browser_phase5b3.py http://127.0.0.1:8772 --output validation/phase5b3-browser` exercises it. Restart with the printed `--root` and use browser `--restart` only after the initial scenario sequence. Stop with `python -m tests.manual_closed_positions --stop --root PRINTED_ROOT`. All providers/sources are mocked. Never point these commands at production databases or enable production flags.

## Phase 5B.2 update

Keep production `PORTFOLIO_PUBLIC_RESEARCH_ENABLED=false` and `PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED=false`. Run `python -m unittest tests.test_phase5b2_history tests.test_phase5b2_calculations tests.test_phase5b2_workflow` for simulated validation and `python -m tests.benchmark_phase5b2` for the benchmark. `python -m tests.manual_closed_positions --research-adjustments --port 8772` creates a marked temporary UI with mocked providers; its printed root supports restart and `--stop --root`. Never point these commands at production databases. `tests/browser_phase5b2.py --restart` assumes its initial scenario sequence has completed. No paid AI or SEC setup is required. See [source precedence](AI_FINANCIAL_SOURCE_PRECEDENCE.md).

## Current isolated diagnostics

Keep `PORTFOLIO_PUBLIC_RESEARCH_ENABLED` disabled. No SEC setup is needed or requested. Do not point these commands at a portfolio database. They use only reviewed public source mappings and temporary evidence sidecars, without paid AI calls.

`RESEARCH_SOURCES.example.json` preserves the three previous iShares entries and adds new adapters **disabled**. `RESEARCH_SOURCES_PHASE5B1.example.json` enables the twelve reviewed sources solely for an explicit diagnostic command; it does not activate the application. Neither example is the user's private runtime file. Do not replace private runtime settings automatically.

With the project Python environment active:

```powershell
python research_diagnostic.py --config docs/RESEARCH_SOURCES_PHASE5B1.example.json
python research_diagnostic.py --config docs/RESEARCH_SOURCES_PHASE5B1.example.json --live-metrics
python -m tests.live_phase5b1 --live
python -m tests.benchmark_phase5b1
python tests/run_isolated_regression.py
```

The first command is offline. The next two deliberately retrieve only public identifiers; the reference trial uses synthetic admission holdings and never accesses private portfolio data. Regression/benchmark runs use mocked HTTP/providers. The Windows lifecycle regression needs process-inspection permissions; the default sandbox may deny `Get-CimInstance`. Do not weaken that test to conceal a permission failure.

Source policies set ten-second intervals for Home Depot, Apple Hospitality and JPMorgan; other sources retain a one-second minimum. Exact official redirects are not followed unless reviewed. The Realty Income issuer page explicitly delegates its dividend tool to `otp.tools.investis.com`; only the reviewed client path is approved. Its source timeout is fifteen seconds and transient failures remain visible. Never work around SCHD's HTTP 403 or SDIV's HTTP 429. New holdings require reviewed issuer identity/path mappings, not portfolio-specific conditionals or model-generated URLs. The format adapters support other reviewed securities using the same layouts.

No new environment variables, schema migration, dependency or provider/model change is required. Earlier SEC configuration details below are retained for a future explicit activation; SEC remains skipped by instruction now.

Version 2.3.0 remains under development. Production research stays disabled. These diagnostics are manual, read-only, public-only and independent of the paid AI provider. SEC live testing is deferred by request; its adapter remains implemented.

## Files and configuration

Run PowerShell from `C:\Users\mediaserver\OneDrive\Documents\Portfolio Tracker`.

- Reviewed template: `docs/RESEARCH_SOURCES.example.json`.
- Private runtime source file: `data/research_sources.local.json` (excluded from Git). This phase prepared it only if absent; existing files were not overwritten.
- Private SEC identification, if later supplied: the existing `.env` file or process environment, never the JSON source file or a tracked document.
- `.env` is loaded with `override=False`; existing process environment wins. No startup script/task settings or existing `.env` contents were replaced.

The template has real official iShares download URLs, exact approved domain, issuer authority, adapter, instruments/CUSIPs/ETF class, fund names, permitted metrics/security types, access-policy reference, per-source `enabled` flags and cache intervals. The entries are configuration for narrow parsers, not a claim of full research readiness. SEC remains `sec_enabled: false` in the template; its existing implementation is available when a future private configuration sets it true.

If a private file has not already been prepared, copy without overwriting:

```powershell
if (-not (Test-Path -LiteralPath 'data/research_sources.local.json')) {
    Copy-Item -LiteralPath 'docs/RESEARCH_SOURCES.example.json' -Destination 'data/research_sources.local.json'
}
git check-ignore data/research_sources.local.json .env
```

| Setting | Issuer CSV diagnostics | Application manual research | SEC only |
|---|---|---|---|
| `PORTFOLIO_PUBLIC_RESEARCH_ENABLED` | Not required; explicit diagnostics ignore production activation | Must be `true` for deliberate future activation; remains `false` now | Same manual application gate |
| `PORTFOLIO_RESEARCH_SOURCE_FILE` | Optional with explicit `--config`; otherwise required | Required to identify reviewed runtime JSON | JSON may select `sec_enabled: true` |
| `PORTFOLIO_RESEARCH_USER_AGENT` | Optional; issuer requests always use a fixed public app agent | Optional for iShares; never sent to issuers as private contact | Required real app identification plus reachable contact |
| Per-source `enabled` | Selects sources allowed in diagnostics | Selects enabled reviewed sources | SEC uses the separate `sec_enabled` flag |
| `review_days` | Optional bounded positive override, at most 90 days | Same validation and cache semantics | Same policy; directory cache defaults to 30 days |

Current audit: application public research disabled; existing `.env` did not identify a research source file or SEC contact. The ignored runtime JSON now exists. Use `--config` to validate it independently. No missing SEC identification blocks an issuer test. No paid key is needed for this diagnostic.

## Exact Windows diagnostic commands

Use the project's working Python environment. On this workstation the old `.venv` launcher points to a missing Windows Store interpreter; the existing managed CPython plus installed site-packages works:

```powershell
$ResearchPython = Join-Path $PWD '.uv-python-ai\cpython-3.12.13-windows-x86_64-none\python.exe'
$env:PYTHONPATH = Join-Path $PWD '.venv\Lib\site-packages'

# Offline configuration validation and approved/disabled source listing:
& $ResearchPython -m research_diagnostic --config data/research_sources.local.json

# One explicit public connectivity check (HTTP success is not metric validation):
& $ResearchPython -m research_diagnostic --config data/research_sources.local.json --source ishares-tflo --live-connectivity

# Explicit public financial metric extraction and temporary cache validation:
& $ResearchPython -m research_diagnostic --config data/research_sources.local.json --source ishares-tflo --live-metrics
& $ResearchPython -m research_diagnostic --config data/research_sources.local.json --source ishares-iefa --live-metrics
& $ResearchPython -m research_diagnostic --config data/research_sources.local.json --source ishares-agg --live-metrics

# All enabled issuer sources; sanitized result artifact, no source bodies/headers:
& $ResearchPython -m research_diagnostic --config data/research_sources.local.json --live-metrics --output validation/phase5a2-live-local.json
```

`python -m tests.check_phase5a1_readiness` remains a compatibility entry point with the same arguments. It is now offline by default and import-safe. A working standard project Python can replace `$ResearchPython`; no new application dependency is required.

The diagnostic distinguishes Configured, Disabled, Missing/Invalid configuration, Connectivity blocked, Retrieval successful, Parsing failed, Evidence validation failed and Successfully verified live financial evidence. Simulated transports are explicitly labelled simulated. A requested failed source returns a nonzero exit code while retaining per-source results; the diagnostic does not retry. It uses temporary evidence SQLite only, never the production portfolio database. No UI buttons, startup hooks, scheduled actions or paid AI calls are added.

## SEC identification for future use

Official [access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) asks for a declared user agent identifying the requester with a contact. Its company-name example is not a documented incorporation requirement. A truthful personal application identity plus valid personal contact is appropriate; an employer identity must not be invented. Access can still be limited by the SEC. This phase did not test SEC connectivity, as requested.

When ready for a future SEC review, the exact private entry is:

```dotenv
PORTFOLIO_RESEARCH_USER_AGENT="Personal Portfolio Tracker YOUR_VALID_CONTACT_EMAIL"
```

Replace `YOUR_VALID_CONTACT_EMAIL` with an actual reachable address; placeholders/example-domain addresses fail validation. Put it only in the existing ignored `.env` or process environment. Do not paste the actual value into Git, diagnostic output, issue reports or source JSON. SEC requests receive this identification; issuer requests never receive it. Enabling SEC in private JSON alone does not activate production research, which still requires the separate manual application flag. Leave all production activation flags unchanged during this phase.

Official endpoints remain the [ticker directory](https://www.sec.gov/files/company_tickers.json) and `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, with ten-digit CIK. [SEC APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) describe entity-wide standard taxonomy facts; they do not establish common-share dividend attribution or FFO/AFFO. [Fair access](https://www.sec.gov/about/developer-resources) permits no more than ten requests/second overall. This client is slower, with one-second per-host spacing, bounds and no retries. Future SEC live testing still requires explicit execution; it is skipped by this phase's diagnostic.

## Source limitations and privacy

TFLO/AGG currently support identified long-only security weights from official CSV; IEFA supports Python sums of disclosed equity weights by sector/country. IEFA's CSV omits ISINs, so ticker-only holdings/overlap are unsupported. All datasets are partial. As-of disclosure dates are retained; an absent publication date is explicitly unknown, not invented. This date basis is accepted only for the reviewed iShares allocation adapter. Cash, derivatives, missing identifiers and unmapped labels remain unresolved.

The official CSV includes [personal-use and attribution terms](https://www.ishares.com/us/products/260652/ishares-treasury-floating-rate-bond-etf/latest-holdings.csv). Use is personal/noncommercial; no bulk source file is checked into this repository or republished in reports. Source links/fingerprints remain provenance. Review access terms before broader reuse/distribution; fixture tests contain synthetic values. [Robots policy](https://www.ishares.com/robots.txt) was reviewed for the exact download paths. There is no bypass of a login, CAPTCHA, denied response or rate limit.

Before any later activation, review [holding coverage](AI_RESEARCH_COVERAGE.md) and [the completion report](AI_PHASE5A2_COMPLETION.md). Live source evidence still cannot automatically modify portfolio values, Health or Yahoo data. Phase 5B correction/interpretation design remains separate.
