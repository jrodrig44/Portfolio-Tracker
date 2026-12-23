# Phase 5B.4E.6 — Approved reviewed-derivative publication

Version remains **2.3.0 under development**. Nothing committed or pushed. Zero provider requests, no authorization armed, no regeneration of A, B or C, no production change.

## Delivered
* `portfolio_ai_publication.py`: `eligibility()` (approval, effective expiration = earliest of the stored snapshot and the original checkpoints, genuine material change via the existing continuation freshness), `load_original_segments()` (read-only, digest/snapshot/fingerprint verified), a `ReplayClient` that can never reach a network, `PublishingService` (provenance, honest execution records, exactly-once guard) and `publish_reviewed_derivative()`, which runs the ordinary `execute_manual_analysis` orchestration with the stored snapshot, re-validating every segment, the cross-segment checks and the complete validator before atomic persistence.
* Why A and B are replayed rather than reused: the validation-architecture correction changed the schema and instruction hashes their checkpoints were bound to, so binding-based reuse is correctly refused. Their payloads are verified and re-validated in full instead; this is recorded in the persisted provenance.
* AI Analysis tab: gated "Publish approved reviewed assessment" panel (only when the application is started with `PORTFOLIO_REVIEWED_DERIVATIVE_STORE`/`_ID`/`_SOURCE_RUNTIME`), concise notice, expandable provenance panel; `current`/`historical` standing follows freshness and the original expiration.
* Presentation: America/New_York times with EST/EDT (UTC kept for storage, comparisons and audit values in exports), no duration wording when unavailable, display-only rounding of serialized Decimals, formatted milestone progress, escaped evidence identifiers.
* Additive hooks in `execute_manual_analysis` (`snapshot_policy`, `run_options`) and `SnapshotStore.created_at/expires_at`, `continuation_state()`; defaults leave every existing behaviour unchanged.

## Policy
Approval of a correction never approves a future one. Expiration is never extended: an expired or materially changed derivative stays available for historical inspection only. A published reviewed assessment is never represented as an untouched or independently validated live generation. Its "current" standing, like any saved assessment, also depends on the one-hour Yahoo fund-sector receipt lifetime in the freshness fingerprint.
