# Phase 5B.6 — Enhanced AI integration, presentation corrections and production readiness

Version 2.3.0 (under development). Zero paid AI requests were made; the successful Phase 5B.5 attempt-three assessment was used unchanged.

## Root causes
| Symptom | Root cause | Correction |
| --- | --- | --- |
| Health: "No accepted AI observations"; Insights: "Empty optional Insights content" | The Analysis, Insights and Health presenters read only the legacy fields (`portfolio_analysis`, `portfolio_insights`, `portfolio_health`, `*_findings`). An accepted enhanced (contract 2.0) assessment leaves those empty and stores its content under `structured_result.enhanced_assessment`. `clean_insights` also minted the "Empty optional" error for any assessment without legacy Insights text. | New shared adapter `portfolio_enhanced_presentation.py` maps accepted enhanced sections into the existing tab sections (see `MAPPING`); legacy fields are optional. The "Empty optional" error is no longer minted when an enhanced assessment exists. Insights scope exclusions are unchanged (no contribution, employer/ESPP or opportunity sections). |
| Insights summary 0.00% / $6,108.04 vs detail 83.83% / $987.62 | The Analysis and Insights summary packages (`research_calculations.approved_package`) were built without the cached Yahoo fund sector weights; the detail sections, Health, validation, exports and AI context used them. Same data, two inputs. | Both summary calls now pass the same eligibility-scoped weights (`yahoo_export_state.export_inputs`). Coverage definitions (direct / fund look-through / combined) remain separately labelled. AGG and TFLO stay unavailable. |
| `$-169.46`, `4.294877148043682`, `9176.470588235306` | `render_enhanced` (the stored Markdown) formatted negatives as `\$-x` and printed numerical references and allocation entries raw; `format_currency` put the sign after `$`. | Display-only formatting in `portfolio_enhanced_presentation` (`currency`, `display_value`, `display_markdown`), applied when the Markdown is generated and when stored Markdown is read; the stored text, database values and JSON contracts are untouched. |
| `MARKET_MOVEMENT`, `dividend_growth_potential` | Identifiers rendered verbatim. | `freshness_label` and identifier-to-label conversion in the shared table formatter. Repeated status lines were merged into one. |

## Production readiness review
* Manual AI is the only generation trigger: `execute_manual_analysis` is called from exactly one NiceGUI handler (the toolbar button). Background market refresh never requests AI and never invalidates fund evidence (its signature excludes prices).
* The normal workflow does not import or depend on any private acceptance script or guard (`git grep` finds no reference); the guard exists only in the git-ignored private runtime.
* Failure handling: the previous accepted assessment is retained on any failed, stale or blocked run (tested in `test_ai_market_refresh_integration`). History survives restart (verified: two rows after the restart).
* **Sector-weight freshness (finding and correction).** Yahoo fund sector weights are fetched only by an explicit action (Yahoo intelligence button or export) and a receipt is eligible for one hour. The background market worker deliberately does not renew them, so after an hour fund look-through falls to "expired" until the owner reloads them, and a manual AI run would silently use none. Correction: a manual Run AI Analysis now renews missing or expired sector receipts first (Yahoo only, never AI; a failure keeps the existing evidence). Background renewal was not added, to keep "no surprise network work".
* Freshness and expiry are unchanged: ordinary price movement is `market movement`, a material change is `outdated`, expired sector receipts change coverage but never rewrite a saved assessment.
* No credentials or private data are tracked: only `.env.example` is tracked; databases, `.env`, runtime and private reports are git-ignored.

## Production configuration (environment, never committed)
`ONEMIN_AI_API_KEY` (secret), `ONEMIN_AI_MODEL=gpt-6.2-sol`, `ONEMIN_AI_TRANSPORT=openai_compatible`, `ONEMIN_AI_STRUCTURED_OUTPUT=json_schema_strict`, `ONEMIN_AI_EXECUTION_STRATEGY=segmented_sequential`, `ONEMIN_AI_REASONING_EFFORT=low`, `ONEMIN_AI_MAX_COMPLETION_TOKENS=8500`, `ONEMIN_AI_TIMEOUT_SECONDS=150`; optional `PORTFOLIO_AI_RUNTIME_DIR`. Leave the controlled-segment and continuation variables unset.

## Deployment and rollback
1. Stop the running server gracefully; run System → Prepare Shared Data; copy `data/portfolio.db` and `data/stash_statement_history.sqlite` (verified online backups).
2. Merge the reviewed commit, install `requirements.txt` + `requirements-lock.txt`, run `dependency_validation.py` and the full test suite.
3. Start NiceGUI; confirm the AI page shows the saved assessment and history; make no AI request until the owner chooses to.
4. Rollback: stop gracefully, restore the two database copies if schema or data changed, check out the previous commit (or use the Streamlit launcher described in the README as the maintenance fallback).

## Remaining production blockers
* Sector weights still depend on an explicit load; a recurring owner-approved renewal policy is a product decision.
* One generation took 135 s and used 3 paid requests; provider credit reporting is unavailable.
* Narratives still carry non-blocking presentation warnings (over-length sentences).
* Owner review of the full assessment text, and a decision on committing this phase, remain open.
