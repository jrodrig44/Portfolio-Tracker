# Phase 5B.4E.5 — Evidence-reference architecture and reviewed derivatives

Version remains **2.3.0 under development**. Nothing committed or pushed. Zero paid requests, zero authorization armings, zero external retrievals.

## Delivered
* `portfolio_ai_review.py`: canonical numerical evidence map and audit; proposal, approval, verification, validation and provenance for reviewed derivatives; an append-only `ReviewStore` (any directory; never pointed at production records by default).
* Presentation: `portfolio_ai_presentation.build_view()` / `export_markdown()` and `nicegui_app/ai_assessment_ui.py` show a reviewed-derivative banner (status, identity, original hashes and rejection, each correction, approval state, freshness) whenever persisted metadata carries `reviewed_derivative`.
* Policy: `docs/AI_VALIDATION_POLICY.md` documents the canonical representation, the derivative workflow and the checkpoint-binding effect of the exact-pair schemas.
* Tests: `tests/test_ai_reviewed_derivative.py` (27 tests): canonical evidence and invalid pair, strict-schema exclusion, proposals and rejected mappings, immutable originals, digest-bound approval, store replay and tamper detection, provenance in view/export/persistence.

## Not done by design
No response, checkpoint, ledger, outcome, expiration or production database was modified; no derivative is approved or published. Approval and publication require a later owner decision.
