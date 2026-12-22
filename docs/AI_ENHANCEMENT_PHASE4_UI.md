# AI enhancement Phase 4 interface and exports

Phase 4A adds shared readable financial identifiers, correctly scaled scenario rates, currency signs/grouping, time periods and a side-by-side assumption table. Complete exports organize repeated verification in appendices with explicit cross-references. Underlying values and evidence IDs remain unchanged; see the [correction report](AI_ENHANCEMENT_PHASE4A_COMPLETION.md).

Version 2.3.0 remains under development. The existing global **Run AI Analysis** button beside Refresh Data is still the only integrated analysis trigger. Navigation, expansion, filtering, charts, refresh checks, history selection and downloads do not request AI. Existing Analysis, Insights and Health tab integrations are preserved.

## Assessment presentation

The AI tab displays the selected assessment's timestamps, provider/model, captured financial summary, holding/section coverage, validation summary, data-quality status, duration when recorded, actual credits when reliably available and existing freshness status. Missing credits remain unavailable; token estimates are never credits. Values belong to the captured assessment, not current live portfolio values.

The executive summary opens first. Provider-supplied strengths, concerns, opportunities, next steps and first-priority action are displayed without inventing separate alignment/outlook content when the provider combined these into its summary. All fifteen Phase 3 analytical sections remain reachable through a jump selector and expandable sections. Expand All/Collapse All apply to analytical sections. Expansion/filter/projection choices persist across ordinary UI refreshes in page-local state. New assessments render in the same area; there is no duplicate full-report panel beneath them.

Details are constructed on first expansion. Closing/reopening reuses constructed children; a new selected assessment replaces those children and releases their elements. Technical diagnostics and existing tab verification remain collapsed separately. Jump scrolling uses only application-created element IDs, never model-supplied JavaScript. Exact scroll position across a complete assessment replacement is not guaranteed.

## Holdings and financial interpretation

The holding summary includes every captured active ticker with name, classification, weight, value, income, yield, AI action, confidence and data availability. Filters cover ticker, class, action, confidence and availability. Numeric sorting uses numeric values, not currency strings. Native table sorting and pagination remain available. Suggested actions have both textual labels and distinct badges; color is supplementary. A holding selector reveals the full notes, performance facts, strengths/weaknesses, evidence and limitations.

Health always shows captured official application scores and preserves original verification semantics. Mathematical verification, financial evidence coverage, tracker scores, AI interpretation and freshness remain separate. Missing coverage is not a failed calculation or zero exposure. Employer sections retain separate regular contributions, payroll/ESPP flows and recorded-position versus beneficial ownership context. Captured enrichment supplies available ESPP economics, dividend seasonality, history and indirect exposure; older captures explicitly identify absent detail.

Dividend contribution and stress charts use supplied numerical rows only. All stress cases remain independent hypothetical scenarios. Stress details show captured methodology, inputs, holding impacts, status and limitations. Projection scenario/metric controls change local charts only, including available nominal, inflation-adjusted, income, contribution, appreciation, DRIP and ESPP measures. Comparison tables retain available contribution strategies; full captured comparisons and assumptions remain in exports. Charts do not edit assumptions, execute calculations or save financial settings.

Linear Snowball and compounded milestones remain separate. Captured target/progress/date/status/value detail is shown when available. Unreachable dates remain unavailable. Primary and alternative contribution proposals retain their Phase 3 validation state. Rejected entries stay withheld; partial coverage never inherits a verified label. The monthly equivalent of independently calculated incremental annual income is a presentation conversion (annual divided by twelve), not a new investment model. Revised portfolio/income concentration comes from the unchanged Phase 2 validator. No purchase or holding modification control is introduced.

## Freshness, execution and history

The UI reuses existing current/outdated/market-movement/unknown freshness contracts and existing configuration-change notices. Historical selection is explicitly labeled; it does not claim a freshly evaluated status. A failed new request leaves the previous successful assessment visible, with its timestamp. Categorized user messages distinguish timeout, authentication, explicitly reported insufficient credits, network, invalid/truncated response, stale snapshot, financial-validation and persistence failures. Raw provider errors are not shown.

Existing worker stages update the global progress line with elapsed seconds. No completion percentages or stages are fabricated. Duplicate locks span the existing capture/validation/provider/publication transaction. Snapshot loading, detached view preparation, history selection and exports use existing background workers in NiceGUI. Service persistence still rejects stale holding/profile revisions. No automatic retry is added.

Saved history selection reads the existing history table without migration or rewriting records. Phase 3 source revalidation still runs before enhanced presentation. Older assessments without the enhanced contract use a sanitized historical Markdown fallback; missing snapshot figures are not replaced with current values. The retained Streamlit fallback uses the same safe section renderer and snapshot exporter.

## Exports and safety

AI downloads are UTF-8 Markdown named `Portfolio_Tracker_AI_Analysis_YYYY-MM-DD_HH-MM-SS.md`, using the selected assessment timestamp. Downloads contain metadata, saved profile, financial snapshot, all fifteen analytical sections, every holding, stress/projection/milestone data, assumptions, contribution outcomes, action plan, evidence, original tab verification and captured calculation methodologies. Single wide rows become metric/value tables; larger tables split into bounded column groups. Pipes/newlines are escaped and financial formatting is shared. Nothing is silently truncated.

New successful assessments retain an allowlisted local display sidecar containing already-calculated financial details and sanitized enrichment. It is attached **after prompt construction** and never added to future AI context. Older saved assessments export only available captured data and explicitly disclose absent full detail. No network request occurs during export. Comprehensive Portfolio Report JSON/Markdown and Holdings CSV retain their existing contracts; financial reports do not recursively embed AI results.

All response content remains untrusted. Phase 3 parsing, snapshot association, numerical/source checks and read-time revalidation remain unchanged. Presentation disables HTML and active links, redacts paths/private identifiers, escapes table cells and uses static application-owned chart/component templates. Labels are text nodes, not executable HTML. Charts contain no model-provided callbacks, links or HTML tooltips. Saved historical bytes remain unchanged.

## Diagnostics and responsive validation

Existing daily per-process logs and retention remain unchanged. Additional events record start/completion/failure/export outcomes, execution IDs, model/version, numerical sizes, timing and coverage. A strict diagnostic allowlist excludes prompts, raw responses, financial payloads, holdings and credentials. Numeric estimated-token fields are permitted without unredacting credential tokens. Actual credits stay unavailable when not reliably reported. Preparation, financial validation, provider, response and persistence timings are measured where supported; persistence completion timing is logged after the save rather than retroactively rewriting the saved assessment.

The component reuses existing NiceGUI cards, tables, expansions, typography, theme classes and ECharts. Tables have their own scrolling containers; financial summaries wrap; controls are touch-sized. [Browser results](phase4-validation/browser-results.json) cover widths 1920, 1440, 1366, 1024, 768, 430, 390 and 375, including expanded sections and chart bounds. [Desktop](phase4-validation/viewport-1920.png), [mobile](phase4-validation/viewport-375.png) and [dark detail](phase4-validation/mobile-dark-details.png) screenshots use fictional data.

The browser host runs the actual reusable component on isolated port 8784 with blocked external traffic. It is not a full production-server or Windows-launcher acceptance test. Production and port 8773 are excluded. Browser elapsed times and server-side preparation timings are different measurements; see the [completion report](AI_ENHANCEMENT_PHASE4_COMPLETION.md).
