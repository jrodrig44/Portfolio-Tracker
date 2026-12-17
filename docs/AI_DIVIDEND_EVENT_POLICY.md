# Dividend event precedence — Phase 5B.3

Version 2.3.0 remains under development. Production research and financial adjustments remain disabled. This policy refines the optional Phase 5B.2 calculation overlay; original financial inputs and historical captures remain immutable. AI cannot establish an event, value, date, identity or status.

## Evidence and chronology

Events use the existing `Evidence` records, with optional controlled `event_type`, `event_scope`, `event_id`, `supersedes_event_id` and `announcement_date` fields. Old evidence remains readable. Reviewed source identity/policy, instrument, class, currency, financial conventions, verification and current review eligibility are required. An existing original-issuer `distribution_status=suspended` means the recurring program; a payment cancellation requires an explicit payment scope and target. Unsupported or ambiguous scope cannot manufacture zero.

Declaration, announcement/publication and effective dates govern financial decisions. Retrieval authenticates when the record was captured and when review expires; it never determines financial precedence. Ex/record/payment dates describe the cash entitlement and settlement, not program reinstatement. Financial assessments exclude later-published or later-announced facts. Already published future-effective actions are listed separately and cannot take effect early. Unknown publication timing is historical-use eligible only when the record was already retrieved by the cutoff.

Source tier alone never resolves contradictory facts. The approved original issuer binding is necessary, and contradictory same-effective-date program states or declaration values remain review only. Reversed source ordering produces identical choices. Exact duplicates do not duplicate payments. Corrections require explicit linkage, not a later retrieval timestamp. Identity/share-class changes without reviewed new bindings remain unsupported; ticker resemblance cannot transfer an event.

## Decision reference

| Event / condition | Current recurring calculation | Separate historical/payment treatment |
|---|---|---|
| Regular stock/REIT declaration | Explicit matching cadence and share basis permit annualization, subject to existing original-source replacement rules. | Declared payments are pending or receipt-unconfirmed, never assumed received. |
| Increase / reduction | Newest compatible regular declaration wins after status events. Comparable annual amounts determine percentage change. | Previously paid amounts are preserved. |
| Effective verified suspension | Zero recurring income; old declarations, frequencies and older Yahoo amounts cannot restore it. | Already declared payable amounts remain separate. |
| Future suspension/change | Current program remains in effect until the effective date; future action shown separately. | No look-ahead cancellation of payments or income. |
| Reinstatement / resumption | Requires a current compatible amount, or an unambiguous new recurring declaration after suspension. Never restore the pre-suspension amount automatically. | Later settlement of an old payment is not reinstatement. |
| Reinstatement with unknown amount | Amount stays unknown. After a confirmed suspension, an explicit zero calculation safeguard prevents resurrection of the old estimate; it is not a newly verified zero-dividend claim. | Pending and historical amounts remain independent. |
| Single payment cancellation / withdrawal | Does not suspend the whole program. Remove the linked declaration; use other eligible confirmed recurring information or retain the original value as review only. | Remove the identified unpaid payment. A contradiction with confirmed receipt is a conflict, not deletion of received history. |
| Corrected declaration | Replace the explicitly linked target once; incompatible or unmatched revisions are withheld. | Original evidence bytes remain in the captured bundle. |
| Frequency change | New payment and frequency must share an effective period and conventions. A standalone later cadence invalidates old annualization. | Cadence tied solely to a canceled payment is not a new program-frequency action. |
| Explicit regular zero | A verified compatible zero declaration can establish zero even if an older estimate was positive. | Missing data cannot establish zero. |
| Special / one-time / capital gain / return of capital | Never annualize into ordinary recurring income. | Keep separately classified pending/paid records. |
| Variable ETF/bond distributions | Preserve existing variable-income safeguards; no corporate cut classification or latest-payment annualization. | Partial histories remain observed, not certified complete. |
| Conflicting / insufficient evidence | No unsupported adjustment; original input remains review only unless a previously confirmed suspension requires an explicit unresolved safeguard. | Conflicts retain references and explanations. |

For 100 shares at $50, a quarterly reduction from $1 to $0.75 yields $300 annual income and 6% forward yield; an increase to $1.10 yields $440 and 8.8%. A later effective suspension yields zero recurring income while market value remains $5,000. Reinstatement with a newly verified $0.60 quarterly declaration yields $240 and 4.8%. Monthly $0.10 and quarterly $0.30 both annualize to $1.20. A $5 special payment does not raise an ordinary $1 quarterly program above $4 annual recurring DPS.

## Share basis, overrides and expiry

A reviewed split factor denotes new shares per old share. For comparison only, divide the original annual per-share amount by that factor; a two-for-one $1 to $0.50 quarterly transition is not a 50% cut. A reverse split uses the same convention. Without compatible bases/reliable split evidence, withhold unsupported percentage conclusions and replacements. This phase does not build a corporate-actions engine or modify brokerage shares, cost basis, ESPP or transactions.

Explicit user annual dividend overrides, including zero, remain authoritative. The UI/report identifies the issuer discrepancy and selected calculation source; it cannot overwrite personal inputs. The forward estimate can therefore differ from the verified issuer status by deliberate user choice.

Expired verification is different from a historical event ceasing to exist. The locally generated `event_verified_at` records capture-time occurrence support and survives repeated stale cache/run views without extending the review date. It is never sourced from AI or promoted into current Verified status. An originally Verified suspension is checked against its capture-time semantics and current reviewed binding. If review has expired, the last confirmed suspension remains an explicitly **Stale / unresolved** barrier with zero recurring calculation, not current Verified evidence or an assertion of reinstatement. A newer eligible recurring declaration can resume the program. Unknown reinstated amounts are labeled unresolved. No HTTP or AI runs to cure expiry. An unmatched payment action or later status conflict likewise cannot reinstate an uncontested earlier suspension; retain an explicit conflicting-status zero safeguard until a compatible later amount establishes resumption. If the source policy/identity itself cannot be authenticated, evidence is unsupported and original-source fallback applies; it does not prove any program transition. Disabling adjustments returns to original-source calculations without deleting the event audit.

## Outputs and validation

`resolve_dividend_events` selects status and amount locally; `payment_ledger` handles linked revisions and receipt semantics. Annual, monthly, yield, allocations, projections and Health use existing calculation engines and current beneficial ownership. Pending payments are not added to recurring income; declared payment dates do not prove actual receipt. Historical payment amounts are public per-share observations, not reconstructed brokerage cash received. Missing history never implies suspension.

The independent event validator never calls the production resolver or ledger. It reconstructs applicable barriers, declaration chronology, linked withdrawals/corrections, matching cadence, pending/received semantics and income-summary arithmetic from original facts, including facts omitted from a forged audit. Existing Decimal validators reconstruct financial outputs and all seven Health components. Incorrect obsolete declarations are rejected before provider execution/publication. Financial writes remain transactional and revision-guarded; rejected candidates preserve prior valid state. Current views after edits, sales, reversals and restarts reapply policy to current ownership, never captured shares.

Health formulas remain unchanged. The established Data Quality formula penalizes zero yield as missing dividend data, even for an independently verified suspension or explicit zero. Source/status details and the independent coverage warning distinguish this methodological limitation from missing evidence. Suspension does not authorize a new scoring formula.

Full event/payment records stay local. AI receives compact per-security status, financial differences, counts and evidence references; confirmed conflicts and financial validation failures are retained. Saved reports regenerate the captured event selection, with current source eligibility labeled separately. Analysis concentration/ESPP, contribution allocation and Yahoo supplemental history remain on their previous excluded pathways.
