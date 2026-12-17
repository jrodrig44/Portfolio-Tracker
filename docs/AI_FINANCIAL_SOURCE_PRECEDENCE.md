# Financial source precedence — Phase 5B.2

## Phase 5B.3 update

Phase 5B.3 refines dividend selection: [event precedence](AI_DIVIDEND_EVENT_POLICY.md) is evaluated before any forward amount. Applicable verified suspension/explicit zero and confirmed post-suspension resumption have direct program authority; ordinary undated Yahoo disagreements remain review only. Expired authenticated suspensions retain an explicit unresolved barrier instead of the earlier generic positive-source fallback. Manual overrides remain authoritative. All other protections below continue.

Version 2.3.0 remains under development. Both public research and calculation adjustments default to disabled. This policy governs an optional calculation overlay; personal records and raw Yahoo fields remain the original inputs.

| Priority / decision | Eligibility and behavior |
|---|---|
| D: explicit personal override | Authoritative, including zero. Never replaced. Shares, cost basis, prices, transactions, ESPP and contribution settings cannot be research targets. |
| Existing financial source | Retained unless a missing field or demonstrated superseding compatible declaration satisfies the following rules. Undated Yahoo estimates remain authoritative for replacement decisions. |
| A: missing supplement | Verified, current, reviewed original issuer evidence can fill missing regular stock/REIT forward income, sector, asset classification or fund sector weights. Existing nonmissing classifications/weights remain unchanged. |
| B: newer compatible declaration | Requires matching instrument, share class, currency, split/adjustment and regular-distribution convention, explicit frequency, dated typed Yahoo forward estimate, and later official declaration/publication. Numeric disagreement alone is insufficient. |
| C: review only | Conflicts, unknown timing/conventions, variable fund payments, special distributions, incompatible identity/currency, unofficial sources and unsupported targets cannot change calculations. |

All admitted evidence must pass current financial verification, freshness/review expiry, human-reviewed source-policy fingerprint, metric and security scope, and assessment-date eligibility. Source rank alone is insufficient. Stale, expired, rejected, unsupported, future and ambiguous records are withheld. Tier-two evidence remains supplemental. Source decisions include original/researched/effective values, selected source, financial dates, review timestamps, evidence IDs and reason.

Regular declared DPS multiplied by an explicitly matched annual frequency can supply forward annual DPS. Latest variable monthly/quarterly ETF payments are never multiplied into annual income. SEC yield, trailing yield, return of capital, special payments, tax components and ordinary dividends are distinct. Annual income and yield use existing portfolio formulas and current eligible beneficial shares/market value. No new Health formulas are introduced.

Fund sector weights fill missing maps only. A single dated disclosure, unique subjects and total weight at most one are required. Uncovered value stays unresolved; no renormalization. Security overlap uses reviewed identifiers and current personal position value times dated underlying weights. Geographic exposure is a separate disclosed-weight summary with residuals; neither summary invents assets or changes total portfolio value.

Expense ratio, duration, maturity, researched yields, distribution history/growth and available earnings/FFO/AFFO remain supplemental unless an existing approved calculation explicitly consumes an eligible supported field. No new valuation or scoring dependency is created for these metrics. Metrics without a reviewed adapter or complete compatible evidence remain unavailable. Partial historical distributions never become certified annual histories or growth rates.

Historical availability is checked before comparisons, coverage, distribution arithmetic and exposure. Effective, declaration and publication dates must not exceed the cutoff. Unknown publication timing is accepted historically only when retrieval was already on/before the cutoff; current-only disclosures cannot backfill an earlier assessment. Historical ownership must come from the captured assessment inputs; this is not a brokerage history reconstruction service.

Every local refresh rechecks current inputs and cached evidence without HTTP or AI. Sales reduce income/exposure; closed positions contribute zero. Explicit overrides win immediately. Expiry or policy changes remove the affected supplement and restore the current original financial source. A changed Yahoo value is compared anew: without compatible dated metadata it is retained and any disagreement becomes review only. Historical captures remain immutable. Disabling `PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED` returns calculations to original-source behavior without deleting history.

Current Yahoo enrichment does not supply the typed dates and convention metadata needed to prove replacement eligibility. Production Yahoo estimates therefore are not automatically replaced merely because an issuer amount differs. Replacement is exercised with typed simulated evidence; safe missing-field supplements are implemented. This is a deliberate readiness boundary.

Publication uses independent arithmetic/source validation, an optimistic input revision check and a SQLite transaction. Newly introduced validation failures reject the candidate; existing baseline failures remain visible. AI failure can publish validated finance while preserving the preceding complete AI result. Invalid/corrupt optional publications fall back to original calculations. Rejected attempts retain diagnostics and cannot become the active publication.
