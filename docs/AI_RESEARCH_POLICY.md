# Phase 5A research capability and source policy

Version 2.3.0 remains under development. Checked 2026-12-16. This is an evidence foundation, not authorization to activate research or apply corrections.

## Confirmed provider documentation

The existing 1min.AI native `/api/chat-with-ai` endpoint documents `UNIFY_CHAT_WITH_AI`, API-KEY authentication, and `settings.webSearchSettings` (`webSearch`, default false; `numOfSite`, default 3; `maxWord`, default 1000). Its example returns text in `aiRecordDetail.resultObject`. Example search/link fields do not establish authenticated citations, publication dates, arbitrary browsing, model-specific live access, context limits or research prices. No paid capability probe was performed. [Official native API](https://docs.1min.ai/docs/api/chat-with-ai-api).

The separate OpenAI-compatible endpoint lists `gpt-5.6-sol`, client-executed tools and model-dependent JSON output. It does not insert web search or execute a tool loop. Documented limits include 100,000 request characters, 200 messages, a two-minute generation deadline, default 4,096 output tokens and a 32,768 cap (16,384 for 4o). Its 60 RPM limit has a different scope from the generic API limit. This implementation keeps the existing native endpoint and model. [Compatible API](https://docs.1min.ai/docs/api/openai-compatible).

Generic API documentation states a default 180 RPM limit. Credit balance APIs do not establish a per-research price; token estimates must not be presented as credit costs. Automatic retries remain disabled. [Rate limits](https://docs.1min.ai/docs/api/specifications/rate-limits), [credits](https://docs.1min.ai/docs/api/specifications/credits-limits).

## Implemented retrieval boundary

Only the existing global manual assessment can collect this evidence. Native search stays disabled. Public HTTPS retrieval precedes one consolidated assessment; failed sources do not cause paid retries. No retrieval occurs on import, navigation, startup, edits, sales, refresh, expiration or read-only polling. Existing Supplemental Research scheduling remains separate.

Authority remains: user/brokerage records for ownership, basis, transactions and ESPP; Yahoo for the primary existing market feed; original external sources for supplemental public facts; Python for arithmetic and reconciliation; AI for interpretation. Tier 1 is original issuer/SEC material, tier 2 reviewed exchanges/data services, tier 3 reviewed publications. Tier 3 alone is only partially verified. Social/forum sources are rejected. Approval is never inferred from a plausible hostname or an AI citation.

SEC ticker-directory/companyfacts adapters support public CIK mapping and selected US-GAAP USD/USD-per-share facts. SEC requires an approved organizational contact user agent and permits no more than ten requests/second; this client is slower at one second per host. No personal contact is invented. [SEC APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [developer resources](https://www.sec.gov/about/developer-resources), [access policy](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data), [ticker directory](https://www.sec.gov/file/company-tickers).

Issuer/exchange/data/publication JSON and CSV require explicit reviewed `SourceSpec` entries: organization, authority tier, exact HTTPS URL template, approved security types/metrics, instruments/share classes, adapter and field mappings, permitted redirects and `access_policy_reviewed: true`. `metadata_map` reads parent JSON metadata; `literal_fields` supplies reviewed format conventions only, never values/identity/dates; `value_maps` normalizes categorical labels only. Rows still require matching public identity and financial dates. Percent strings require explicit percent units. HTML, PDF, authenticated/paywalled content and universal browsing are unsupported.

## Verification and financial semantics

Evidence retains original value/unit, canonical Decimal value, currency, identity/share class, metric, period, measurement, distribution type, adjustment, subject identifier, organization, authority, exact URL, publication/effective/retrieval/review dates, content hash, extraction and parser-policy fingerprint. Missing conventions remain partial; mismatches are unsupported. Fresh download time never makes an old financial period current.

Yields use percentage points, weights fractions, money explicit currency, duration/maturity years. SEC yield, distribution yield and dividend yield are distinct; price/total returns are distinct. Declared ordinary dividends, historical distributions, forward estimates, specials and return of capital remain distinct. Annualization requires a separate matching verified frequency fact and is an estimate; funds/REIT variable distributions are not annualized this way. REIT FFO/ AFFO payout ratios are separate from conventional earnings payout. Tax-inclusive and tax-exclusive revenues are distinct.

Comparisons require matching verified identity, class, currency, unit, period, measurement, adjustment, distribution kind, effective date and subject. Tolerances are 0.01 currency/percentage points and 0.0001 fractions. Disagreement creates a review-only correction candidate; absent Yahoo conventions mean Incomparable, never an automatic correction. Holdings need exact underlying identifiers and dated weights. Partial datasets cannot prove no overlap.

Default review intervals: distributions/yields one day; holdings, allocations, statements, growth, returns, duration and most analytics seven days; classifications/strategy/expense ratios thirty days. SEC yield is seven days. Effective-age ceilings vary independently by metric in `research_policy.METRICS`. Explicit review overrides are positive and at most 90 days. Expiration requests nothing automatically. Partial successful documents are cached; failed refresh retains original dates and stale status.

The dedicated SQLite sidecar appends facts, structured document provenance, attempts and snapshot-bound run references. It does not save whole downloaded documents or overwrite prior evidence. A policy change invalidates cached support. Saved reports remain bound to original evidence rather than today's source facts.

## Security, privacy and activation

Only validated ticker/CIK and public instrument/class/currency identifiers leave the application retrieval boundary. No ownership quantities, costs, accounts, transaction history or credentials are sent to financial sources. Existing assessment privacy rules remain in force.

Anonymous HTTPS/443 only; explicit approved paths/redirects; public DNS address checks and pinned TLS connections; no local/private/multicast/transition addresses, cookies, ambient proxies or credentials. Bounds: 24 HTTP requests/run, 45-second retrieval budget, five-second socket timeout, three redirects, eight MB/document, identity encoding and one-second per-host spacing. Downloaded prose never becomes instructions or override authority.

Default configuration is disabled. Review `docs/RESEARCH_SOURCES.example.json`, create an ignored local source file, supply approved instrument mappings and an organizational user agent, then explicitly configure `PORTFOLIO_PUBLIC_RESEARCH_ENABLED`, `PORTFOLIO_RESEARCH_SOURCE_FILE` and `PORTFOLIO_RESEARCH_USER_AGENT`. No real source has been enabled by this change. Before activation, review ownership/access terms, live response formats, identity/class mappings, dates/conventions, production latency and coverage using a deliberate public-only trial. Any provider-native search trial additionally needs explicit paid-credit authorization and a documented pricing/citation assessment. Phase 5B must define controlled interpretation and correction review; Phase 5C is outside scope.
