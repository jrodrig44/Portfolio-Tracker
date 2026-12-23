# AI structured-output contract: validator-to-schema audit (2.3.0, under development)

Written for engineers maintaining the AI assessment workflow. No provider request, credential or external retrieval was involved.

## Why
A live Segment A response cited `holding:AGN_PLACEHOLDER`. The schema typed every evidence identifier as a free string, so strict structured output could
not prevent it; only local validation did (correctly, and publication was blocked). A prompt-only list was insufficient. The generated schemas now enumerate
the identifiers, and the prompt no longer repeats them.

## What the schemas enforce now (`portfolio_enhanced_schema.response_json_schema`, shared by the three segment schemas and the single-request schema)
Eligibility is derived from `portfolio_enhanced_ai` predicates (`evidence_universe`, `allowed_*`, `_family_allowed`, `reference_candidates`, `allocation_context`), never hand-written.

| Position | Restriction (validator predicate) | Schema form |
|---|---|---|
| Section `evidence_ids` (all 15 sections, executive summary included) | every id must be a supplied reference (`_ids`); qualitative ids of any family stay citable | `EvidenceId` = `anyOf` of shared enumerations (`GlobalEvidence`, one `TickerEvidence` per security); no unrestricted string |
| Section / action `numerical_references` | exact (id, field) pairs, section family relevance (`reference_candidates`) | exact pair variants (unchanged); global id enumerations are shared with `GlobalEvidence` |
| Section `status` | `_status_allowed` against captured availability | per-section enum |
| Holding `ticker` / `evidence_ids` | inventory ticker; evidence about no security or about this one | one variant per security: ticker const + `anyOf[GlobalEvidence, that security's ids]` |
| Holding `confidence` / `action` | not above the evidence ceiling; HIGH only with current fundamental evidence; missing price limits actions | per-security enums |
| Allocation entry `ticker` / `evidence_ids` | eligible regular-stream tickers only (employer/ESPP excluded); own-security evidence | one entry variant per eligible ticker |
| Allocation `status` / `mode` | status follows the saved budget (UNKNOWN: UNAVAILABLE, ZERO: NOT_APPLICABLE, POSITIVE: PROPOSED); percent mode is the instructed mode | enums; `dollars` is still accepted by the local validator but not offered |
| Action `group` / `priority` / `evidence_ids` | enumerations; CRITICAL needs a material record | enums (CRITICAL omitted when the registry has no material record); shared evidence |
| Research candidate | ticker needs ticker-specific existing evidence; ids must be that ticker's | one variant per eligible ticker with its own id enum; none eligible: unsatisfiable (empty array only) |
| `methodologies`, `completion`, `segment`, `snapshot_id`, closed objects, all fields required | fixed values/shape | enums, `additionalProperties:false`, full `required` |

An empty registry makes generation fail loudly; there is no fallback to an unrestricted string.

## Restrictions that remain local (the provider subset has no counts, patterns, bounds or cross-field rules)
Unique ids and 0..20 evidence ids per list; non-empty evidence for ANALYZED/PARTIAL; minimum numerical references; own `holding:<ticker>` present in a holding/entry list;
every numerical-reference id also listed in `evidence_ids`; holdings exactly once and the full inventory; allocation percents non-negative, summing to 100, no duplicate
ticker, empty entries for UNAVAILABLE/NOT_APPLICABLE, independent budget reconciliation; action id pattern/uniqueness, every review group used, `first_action_id` names an
action; exact ordered `methodologies`; narrative length, digits, placeholder and safety rules; limitation requirements; CRITICAL/HIGH justification beyond availability.
Local validation is unchanged and remains authoritative; a schema-valid response is never treated as financially correct.

## Consequences
* Request sizes (real captured portfolio, 11 holdings, blocked transport): A 44.5k, B 44.2k, C 89.6k actual and 90.0k planned worst case (provider limit 100k).
  The numerical-option listing, candidate index and identifier list were removed from prompts because the schema enforces them.
* Schemas grow with the registry and linearly with holdings (ticker-specific variants); the single-request schema is about 37k characters and is not used by the segmented workflow.
  Oversized requests are still rejected locally before any transmission.
* Provider compatibility: only the existing conservative keyword subset is used (`enum`, `anyOf`, `$ref`, closed objects). It has not been exercised against the live provider
  after this change; `anyOf` of `$ref` enumerations was already used for numerical references.
