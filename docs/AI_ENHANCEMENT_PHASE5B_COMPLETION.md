# AI Enhancement Phase 5B — controlled live acceptance

**BLOCKED — CORRECTIONS REQUIRED.** The single authorized live request completed, but its model-generated assessment failed strict validation. No new assessment was published or persisted. Phase 5C has not begun. Version remains **2.3.0 under development**.

## Authorization and environment

The normal global **Run AI Analysis** toolbar workflow was exercised in the existing isolated application at `http://127.0.0.1:8773/`, using **1min.AI / gpt-4o-mini**. Exactly **one** provider request was submitted, with **zero retries**, alternative models, paid research requests or SEC requests. The private guard consumes an exclusive, flushed durable admission record before transport; the record survives restarts and prevents another submission. The authorized in-flight request was allowed to complete. Live execution is blocked again, and the isolated application remains running for owner review.

Preflight verified clean development commit `f40a955a6d9d29017352226d5d6896583149f2d7`, 114 matching isolated Python source files, process identity, loopback port, isolated database/cache/log locations, credential presence without disclosure, the configured model, existing timeouts, the 120,000-character limit, privacy filtering, duplicate admission, transactional publication and isolated SQLite backups. Subsequent development changes are the offline-tested diagnostics/export corrections below; no commit or push was made. Production was not modified, restarted or deployed.

SEC connectivity remains **pending configuration**. Its implementation remains available for future activation. SEC retrieval and disabled research features stayed blocked throughout this task.

## Financial and privacy preflight

- All eleven active holdings retained automatic dividend resolution and NULL manual overrides. Approved Investor Profile settings, separate regular/ESPP contribution streams and regular-only Snowball funding were verified from authoritative isolated settings. ESPP frequency remains the configured six-month schedule.
- Independent actual-portfolio reconciliation: **497 PASS, zero FAIL, one unavailable**.
- Captured application financial validation immediately before transport: **333 PASS, zero WARNING, zero FAIL, sixteen UNVERIFIABLE, three NOT_APPLICABLE**. Existing source freshness and dividend safeguards remain in force; no formulas, tolerances or source eligibility policies were changed.
- Final intercepted dry run: **74,882 characters**. The actual UI request, after current source-context preparation, was **76,806 characters**, leaving **43,194 characters** of capacity. Both included all holdings, all fifteen requirements and the profile; optional-context omissions are recorded privately. No required section was removed to improve acceptance.
- Both local outbound privacy checks passed for credentials, private identifiers, email, SSNs, local paths and raw statements. Provider memory and web search remained disabled. Private prompts/responses were not placed in tracked files or ordinary logs. Unnecessary provider-echoed prompt/account information was discarded from the private reproduction envelope.

## Single-request measurements

| Measurement | Observed |
|---|---:|
| Submitted requests / retries | 1 / 0 |
| HTTP status | 200 |
| Total application workflow | 74.391 seconds |
| Provider HTTP duration | 72.073 seconds |
| Provider client duration | 72.840 seconds |
| Financial preparation | 1.250 seconds |
| Financial validation | 0.031 seconds |
| Context stage interval | 0.264 seconds |
| Request characters | 76,806 |
| Estimated input tokens | 19,202 |
| Provider-reported input / output / total tokens | 22,479 / 3,659 / 26,138 |
| Analysis response characters / UTF-8 bytes | 16,686 / 16,686 |
| Estimated output tokens | 4,172 |
| Original provider-envelope bytes | 103,581 |
| Provider-reported request credits | 16,702 |

Credits are the request-scoped provider report, not an estimate or an account-balance difference. No extra balance request was made. Credits met the preferred engineering range; duration exceeded the preferred sixty seconds. Performance alone did not cause rejection. Exact live parsing and UI-publication durations were unavailable in the original instrumentation; persistence duration is not applicable because the assessment was rejected. Offline replay timings are not presented as live measurements.

## Response rejection and quality findings

The provider reported finish reason `stop` and no truncation reason. The analysis nevertheless lacked one outer closing JSON delimiter. Parsing failed at line 411, column 2, offset 16,686. A normal provider finish reason does not establish complete, valid application JSON.

Offline forensic inspection added that delimiter **only in memory**, solely to diagnose further defects. This object was never accepted, persisted, displayed as an assessment or used to fabricate an AI Analysis Markdown export. The original response continues to fail unchanged validation.

- **Fourteen of fifteen** required sections were present; **Data Quality and Limitations** was missing. This is incomplete model output, not unavailable financial evidence.
- All eleven active tickers appeared once, but coverage alone did not establish usable analysis. Commentary lacked sufficient asset-specific, evidence-bound reasoning and included unsupported financial assertions and an unbound numerical narrative.
- The proposed primary contribution allocation contained no entries. Independent offline component validation rejected its unreconciled budget; no redistribution or repair occurred.
- Historical-performance, dividend-sustainability, employer/ESPP, stress, projection and milestone interpretations were insufficiently supported or incomplete. The private owner report contains the per-section and per-holding review, authoritative captured financial snapshot, rejected allocation diagnostics and action-plan review.

The application correctly stopped at JSON parsing before successful structured validation, allocation publication or assessment persistence. Offline component diagnostics are not claimed as a successful execution of those later live stages. No successful assessment existed in this isolated database before the run; its empty assessment/history state was preserved. No authoritative calculations were altered to match model claims.

## Confirmed application defects corrected offline

1. **Lost execution measurements on rejected responses.** The client now allowlists finite, nonnegative request-scoped credits and token usage, excluding account balances, identity data and arbitrary metadata. The workflow retains those measurements, response sizes and safe JSON error offsets even when response validation fails. Timeout duration is retained without retry. Successful usage survives persistence and Markdown export; the UI no longer unconditionally says credits are unavailable. Failure duration/model/persistence status are recorded accurately. No private response document is included in JSON error diagnostics.
2. **Raw Health methodology dictionary in comprehensive Markdown.** The existing readable detail renderer now formats nested Health basis settings. String-based legacy explanations remain compatible; scores, thresholds and weights are unchanged. Structured JSON retains its normal structured data.

Ten synthetic regression tests reproduce missing closing delimiters, missing required sections, unknown/invalid/zero usage, privacy exclusions, no-retry failure behavior, timeout measurements, successful persistence/export, manual orchestration and readable Health methodology export. No actual portfolio values or private response fixture was added to tests.

## Browser, export and restart acceptance

Read-only browser checks cover Analysis, Insights, Health, AI Analysis and Holdings at **1920, 1366, 430, 390 and 375 pixels**: **26 checks**, zero page errors, zero console errors and zero document overflow. Actual comprehensive JSON/Markdown and holdings CSV were downloaded through the UI. Final checks exclude credentials, local paths, email and Python dictionary representations in Markdown. The rejected AI Markdown download correctly reports that no analysis is available.

Successful actual-live fifteen-section display, jump/expand controls, holding filtering/sorting/details, AI charts, projection selectors, milestones, assessment history and AI Markdown export remain **blocked for actual acceptance** because no response passed validation. Synthetic coverage is not substituted for a successful live result.

Controlled isolated restarts loaded the corrections and verified the exhausted-request guard before transport. Ordinary reload, navigation and exports left the submitted count at one. Logical SQLite comparisons preserve holdings, profile, cash, transactions, assessment state and imported statement/ESPP records. Only the ordinary live-market snapshot table advanced. Private backups, original failed output, screenshots, actual financial exports, source-overlay hashes, execution diagnostics and owner findings remain excluded from Git.

## Verification

- Full regression: **1,736 tests passed in 365.513 seconds**, including the first nine new diagnostics tests. The earlier unchanged baseline also passed all 1,727 tests.
- After the final Health-basis formatter correction and its additional regression test: **40 targeted diagnostics/export tests passed in 6.207 seconds**, including all **ten new tests**. This follow-up covered the final formatter change; it is not presented as a separate full 1,737-test discovery run.
- Final actual browser/export checks: **26 checks**, zero page/console errors or overflow, unchanged one-request count, rejected AI export prevented, and comprehensive Markdown free of Python dictionary representations.
- Syntax and whitespace checks passed. Private artifacts remain ignored. No financial or response-validation safeguard was weakened to accept the model output.

## Remaining acceptance work

The model must return complete JSON, every required section, a reconciled regular-budget allocation, valid numerical references, supportable asset-specific claims and honest limitations. These defects are still open. Any further live execution requires additional owner authorization; none was attempted. Readiness is **BLOCKED — CORRECTIONS REQUIRED**.
