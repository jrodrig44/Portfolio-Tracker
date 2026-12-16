# v2.3.0 Phase 1 architecture and review notes

Status: **under development**. Phase 1 establishes the shared foundation. [Phase 2](AI_PHASE2_COMPLETION.md) now implements read-only AI presentation in the five approved Analysis sections. Insights and Health AI presentation remain later phases. Deterministic baseline calculations and the three excluded Analysis sections remain unchanged.

[Phase 2A](AI_PHASE2A_COMPLETION.md) corrects sector routing/completeness and separates independent current math from source coverage and saved-AI freshness. Category validation now compares expected and actual category unions. Legacy indexed sector IDs remain readable; the explicit finding section governs routing. Optional research/overlap limitations cannot invalidate otherwise supported arithmetic, and a missing AI report no longer prevents local verification.

## Phase 1A corrections

The [Phase 1A report](AI_PHASE1A_COMPLETION.md) supersedes the original HD and compaction limitations below. Historical availability alone is not a reason to disable arithmetic. Validation captures current reconciliation quantities and external basis separately; verifies Merrill against Holdings and combined shares against Merrill plus Equate; then independently values current beneficial shares. Historical sold shares, transfers and DRIPs are never added to current balances. Inconsistent/missing reconciliation limits combined value/income and projections; independent custody checks and known basis still run. Complete combined basis/gain remain UNVERIFIABLE when external basis is missing, while known-basis gain uses market value attributable only to known-basis shares. No accounting records or historical ESPP methodology change.

Holding detail and its fractional weights remain custody-based. Aggregate allocation, concentration and projection inputs use beneficial value. Category sums independently group captured source quantities using existing classification policy. Existing currency, percentage, quantity and score tolerances remain unchanged. The Health engine's `total_return_potential` is retained, with `total_return` accepted as a legacy identifier.

Dividend precedence is first finite explicit annual, then effective annual, then estimated annual distribution, preserving zero and clamping negative rates to zero. NiceGUI uses a quote-yield estimate only when these inputs are absent. The independent validator consumes the resolved per-share evidence and uses Decimal multiplication, rather than calling production financial formulas. Legacy Streamlit preparation has its own older estimation policy; this phase corrects the primary NiceGUI/shared preparation path without rewriting fallback accounting.

Fingerprint inputs now also include supplied external research context and safe transaction evidence. Fund weights and HD custody/basis are captured in validation context. Cached price-derived research fields (yield, market cap, PE and historical price returns) remain in the full fingerprint but are excluded from the material fingerprint; rates, ratings and analyst targets remain material. Prices alone remain MARKET_MOVEMENT; structural/research/configuration changes are OUTDATED; missing legacy fingerprints are UNKNOWN. Timestamp and dictionary order normalization remain in effect. The rendered warning is retained and its visibility updated after a saved success using a newly prepared snapshot. Results remain associated with their original captured fingerprints if data changed during execution. Failed runs preserve the visible and persisted report. No freshness path requests replacement analysis.

`compact_validation_report` preserves every FAIL and WARNING with values, differences and explanations, excludes PASS details, and groups unavailable evidence only by identical section, metric and reason. Group counts and tickers preserve coverage. No finding is dropped by a fixed item cap, so omitted_detail_count is zero; an oversized complete request is refused before transmission. The full report is persisted independently in existing metadata/history. The retained transport has no usable request-scoped credit report, so credits remain unavailable.

Diagnostics measure the assembled provider prompt after system/user instructions, compact portfolio context, JSON response template and validation evidence. They include before/after context and validation character counts, template size, final character count, estimated input/output tokens (ceil(chars/4)), selected model and elapsed orchestration time through provider completion, before persistence. Estimates are not billing units. Logs contain sizes/counts and stage names, never complete financial prompts. Synthetic browser diagnostics and freshness survive server restart.

## Architecture review

The existing NiceGUI AI tab used `services/ai_context.py` to build the shared comprehensive export and `portfolio_ai.compact_ai_context` to select a bounded context. `portfolio_ai.run_ai_analysis` called the single `OneMinAIClient` in `onemin_ai_client.py`. Model selection comes from `ONEMIN_AI_MODEL` (default `gpt-5.6-sol`) and the existing selector. Provider success requires a SUCCESS aiRecord, valid detail and nonempty text. Typed authentication, insufficient-credit, rate-limit, model, connection and timeout failures already exist. The request has no application retry loop.

`AIAnalysisSnapshotService` previously stored one successful Markdown report. Per-page busy flags did not prevent another browser session from submitting. Holdings/history refresh invalidates lazy tabs; the market worker and its existing lock coordinate Yahoo refresh and daily snapshots independently. Streamlit remains a manual shared-client compatibility path.

`portfolio_analysis`, `portfolio_insights` and `portfolio_health` share prepared metrics. `portfolio_export` already assembles totals, allocation, projections, health, insights and cached research; no parallel financial calculation engine is introduced. `portfolio_derived` handles quantity-sensitive income and gains, `portfolio_valuation` supplies transaction summaries, and `portfolio_transactions` uses Decimal, average-cost sale estimates, preserved reversals and verified SQLite migration backups. These deterministic paths remain authoritative. Existing transaction, HD, Snowball, analysis and export tests independently assert representative financial results. The new validator extends independent checking rather than calling production formulas twice.

`shared_data_preparation` coordinates existing databases and snapshots. `portfolio_research` wraps the separately configured Supplemental Research service; its enrollment/scheduling and market-worker behavior are unchanged. Logging reuses `logging_setup.log_event` and existing rotation and privacy controls. Version remains centrally managed in `application_metadata.py`.

## Provider verification

Reviewed official documentation on December 16, 2026:

- [Chat with AI API](https://docs.1min.ai/docs/api/chat-with-ai-api): the current endpoint and nested webSearchSettings are documented. Web search defaults to false. The documented response is a list of text strings. No enforced JSON-schema mode, specialized financial retrieval tool, verified-citation contract, or model-specific context/output cap is established for this endpoint.
- [OpenAI-compatible API](https://docs.1min.ai/docs/api/openai-compatible): structured output and tools are documented for a separate endpoint. Phase 1 does not switch endpoints, models or providers.
- [Credit limits](https://docs.1min.ai/docs/api/specifications/credits-limits) and [rate limits](https://docs.1min.ai/docs/api/specifications/rate-limits): published limits are provider guidance, not measured request usage.

The configured model's live research/tool/schema capabilities and numerical context/output limits were **not verified through a paid request**. Optional endpoint-level search support does not prove selected-model retrieval occurred. Phase 1 leaves search disabled. Reports analyze supplied holdings, cached Yahoo information and applicable cached Supplemental Research. No report is labelled verified external research. Source lists must remain empty until a later retrieval/validation implementation exists. Generated source claims are rejected.

Credit usage is unknown when the provider supplies no request-scoped usage; cumulative account usedCredit is not charged to a particular run. Input/output token counts are estimates. No additional paid service, scheduled request, request fan-out, polling or automatic retry was added. Existing connect/read timeouts remain 15/180 seconds unless configured otherwise. A conservative local 120,000-character request budget and 200,000-byte response budget protect local processing; these are not claims about provider limits.

## Manual workflow and ownership

The main toolbar is `[ Refresh Data ] [ Run AI Analysis ]`, with wrapping, accessible minimum button height and a loading state. The AI tab retains settings, saved report viewing, clear and Markdown download controls. The redundant local trigger is removed. Refresh Data updates ordinary portfolio data; it never requests integrated AI.

Only the global click calls `execute_manual_analysis`. Startup/restart, reconnect, tab navigation, holdings/sales/reversals, imports, settings, refresh timers, Yahoo updates, exports and stale results do not call it. The existing independent Supplemental Research workflow retains its prior schedule. One process-wide nonblocking admission lock spans capture through persistence; the shared provider function also refuses simultaneous requests across browser/fallback callers. Deployment remains one NiceGUI server process. Multiple independent server processes are not coordinated by this lock.

The existing lifecycle critical-operation guard admits manual work and shields its worker until it finishes, including shutdown and persistence. No new requests are admitted after shutdown begins. Timeout/failure leaves the last saved success intact. Another manual click is required after an ambiguous outcome; the application cannot determine whether an upstream timeout was billed.

Yahoo owns market prices, dividends and metadata; Portfolio Tracker owns holdings, basis, transactions and settings; deterministic Python owns calculations and scoring; the local validator records arithmetic discrepancies; AI supplies commentary only. No AI output executes code, SQL or transactions, changes scoring formulas or overwrites financial inputs.

## Snapshot and freshness

`portfolio_snapshot.FinancialSnapshot` is frozen and stores canonical JSON, returning detached copies. The click copies holdings, resolved metrics and history before awaiting the worker. Context preparation reads existing local data, never fetches Yahoo or submits AI. Holding inputs and outputs are allowlisted: account identifiers, holding IDs, notes, credentials and paths are omitted. Complete statements and raw transaction history are not transmitted. Local safe transaction evidence supports validation; only bounded findings and summaries reach the provider.

SHA-256 fingerprints include sorted source inputs, selected analysis configuration, projection assumptions, cached research, fund weights, HD custody quantities and transaction summaries. Snapshot identifiers and regenerated wall-clock timestamps are excluded. A second material fingerprint excludes current prices. Normal price movement is distinguished from underlying portfolio change; no arbitrary price-change threshold is claimed. Restart uses the saved analysis configuration to compare the latest saved result. Legacy results without fingerprints have unknown freshness. Missing optional cached research can conservatively mark a prior result outdated.

Outdated reports are retained and show: “Portfolio information has changed since the last AI analysis. Run AI Analysis to update the assessment.” There is no automatic replacement request. Running results remain associated with the original snapshot and never write snapshot values back to holdings.

## Financial validator

`portfolio_validation.py` uses independent Decimal arithmetic and identities. It verifies captured shares versus output quantities, value = shares × price, average cost = remaining invested / shares, gain = value − known basis, return = gain / basis × 100, annual income = shares × applicable annual dividend, monthly income = annual / 12, yield = income / value × 100, weights and income allocation. Portfolio sums, active counts and largest holding are checked independently. Legacy cash and closed positions are excluded. Existing holding weight/income fields use fractions; the validator explicitly converts their documented units to percentage points.

Separate allocation namespaces reconcile independently; sector exposure is a subset and does not have to sum to 100%. Resolved plus explicitly unresolved fund exposure is checked without labelling missing coverage an arithmetic error. Duplicate labels are detected. Projection verification uses period-by-period accumulation rather than the production closed-form formula. Snowball checks retain linear income growth, 26 annual contributions, milestone targets and HD/ESPP exclusions. Health foundation checks ranges, seven existing weighted components, rankings and the concentration-alert condition.

Captured active-sale evidence supports gross proceeds, net proceeds/fees/adjustment, basis sold, remaining shares/basis, realized gain and active realized totals. Reversed sales are excluded, and identical economic events generate a duplicate warning. Manual purchases and incomplete history still prevent full historical share reconciliation. Unknown HD external basis is UNVERIFIABLE; custody-only basis is never subtracted from combined beneficial value. Detailed Health explanations, all alert-rule verification, source-level fund classification reconciliation and independently reconstructed HD external exposure remain future work.

Statuses: PASS = within documented precision; WARNING = review indicator; FAIL = supported arithmetic discrepancy; UNVERIFIABLE = insufficient independent evidence; NOT_APPLICABLE = reserved for checks with no applicable metric. Default tolerances are $0.01 currency, .01 percentage point, 1e-8 shares and .06 score for the rounded overall health score. Disjoint aggregate display amounts allow one cent per rounded row. Zero denominators are not divided; missing inputs remain unverifiable. A missing Yahoo yield quote is not treated as a computed zero yield.

## Response boundary and storage

`portfolio_ai_response.py` defines schema 1.0 with comprehensive/calculation reviews and the approved future Analysis, Insights and Health section slots. It rejects invalid JSON, missing top-level fields, wrong snapshot/schema, unsupported sections/tickers, nonfinite numbers, invalid scores/percentages/confidence, excessive size, executable content and unauthenticated sources. HTML is escaped; generated active links are removed. Deterministic failures are persisted and rendered alongside AI commentary regardless of the provider's opinion.

Successful integrated records add nullable `metadata_json` to the existing singleton table and append `ai_analysis_history`. Migration is additive, idempotent and transactional after an online SQLite backup with integrity_check. The pre-migration legacy report is archived. The latest report and history insert commit together. Legacy table reads do not migrate; failures never replace the last success. Clearing the saved singleton leaves audit history. Backup files and runtime databases remain local and excluded from Git.

Metadata stores identifiers, financial/material fingerprints, version/schema, timestamps, provider/model, configuration, structured result, full local findings, research capability disclosure, completion status, context diagnostics, estimated tokens, request duration and unknown credit usage. Neither API credentials nor raw provider responses are stored or logged. Structured events contain stage names, correlation snapshot identifiers, counts, sizes and error types rather than prompts, holdings or credentials.

## Testing and troubleshooting

Use the existing validated CPython plus dependency environment:

```powershell
$env:PYTHONPATH='C:/ptvenv/Lib/site-packages'
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe -m unittest tests.test_integrated_ai_foundation
& .uv-python-ai/cpython-3.12.13-windows-x86_64-none/python.exe tests/run_isolated_regression.py
```

The isolated runner redirects default production SQLite paths to disposable JEPI/SCHD fixtures and blocks live HTTP calls; all explicit temporary test databases retain their normal paths. Windows startup tests need normal CIM permission outside the tool sandbox. Do not use production data to exercise migrations.

For browser testing, `tests/manual_closed_positions.py --mock-integrated-ai` enables an explicit synthetic-only fake provider; the default TEST MODE still refuses AI generation. `/test-mode/ai-status.json` exposes only its request count. Use the existing isolated Playwright environment; no new production dependency is required.

Missing credentials: configure the existing local environment. Invalid JSON: keep the prior report and retry only by deliberate click. Timeout/credits/authentication: inspect the concise error and provider account before another paid attempt. Stale report: review retained findings and use the global button when ready. Unknown freshness: legacy reports have no fingerprint. No automatic financial correction is performed.

## Phase 2 recommendation (historical)

The approved Analysis presentation described here is now implemented; see the [Phase 2 report](AI_PHASE2_COMPLETION.md) for schema 1.1, source/evidence gates, exact scope, current tests and remaining research limitations. The original Phase 1/1A reports retain their historical verification results.

Build read-only presenters for the approved Analysis subsections over the saved structured result and shared freshness state. Keep deterministic values authoritative and render evidence/limitations explicitly. Do not add tab triggers. Review retrieval pricing, selected-model support and source verification before enabling search. Insights and full Health integration remain separate later phases.
