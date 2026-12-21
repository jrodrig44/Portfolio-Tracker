# AI enhancement Phase 1A completion

Version: **2.3.0 — under development**. Scope: investor profile configuration and privacy filtering only. This is a reviewable working-tree change; it has not been committed, pushed, deployed, or applied to a running instance.

## Findings and resolutions

1. **Missing persistent profile.** Phase 1 deliberately forwarded supplied profile facts but NiceGUI supplied an empty dictionary. Streamlit separately constructed personal profile literals. Added one shared SQLite settings service and an accessible NiceGUI Investor Profile dialog. Streamlit and the common export/snapshot builders now read that service. New fields have no personal defaults.
2. **Partial path redaction.** The previous expressions stopped at whitespace, exposing the rest of paths containing spaces. Added full-filename and quoted-directory recognition before the existing fallback filters. Windows, UNC, Linux and file URI examples, multiple paths, and JSON-escaped Windows paths are covered. Quoted credentials and labeled private document identifiers also receive explicit filtering.

The Phase 1 implementation, audit and completion report were reviewed before these changes. Existing all-holding retention, priority-based context reduction, evidence validation, manual execution and duplicate admission remain in place.

## Storage and schema

The settings live in the **same portfolio SQLite database selected by the application**, normally `data/portfolio.db`. No separate private configuration file is introduced. Reads use SQLite read-only mode and never create or migrate a database. The first explicit Save adds:

```sql
CREATE TABLE investor_profile_settings (
    id INTEGER PRIMARY KEY CHECK (id=1),
    schema_version INTEGER NOT NULL,
    profile_json TEXT NOT NULL
);
```

Schema version is `1`. `profile_json` contains only these settings:

| Field | Validation / meaning |
| --- | --- |
| `primary_goal` | Optional objective; at most 200 characters, one line |
| `risk_tolerance` | Conservative, Moderate or Aggressive |
| `investment_horizon_years` | Whole years, 1–100 |
| `regular_biweekly_contribution` | Finite amount, 0–1,000,000; global regular projection/Snowball budget |
| `espp_biweekly_contribution` | Finite amount, 0–1,000,000; separate ESPP payroll input |
| `espp_discount_pct` | Finite percentage, 0–100 |
| `employer_stock_ticker` | Validated uppercase ticker, at most 15 characters |

Blank values are JSON `null`, explicitly unavailable. Clearing an entire saved profile takes precedence over stale caller-supplied values. Invalid values are rejected before opening a writer, with messages that do not echo the input. Boolean, NaN, infinity, negative amounts and fractional horizons are rejected.

The existing holdings schema is inspected before updating ESPP columns. Where present, Save synchronizes the selected employer's `espp_biweekly_contribution` / `espp_contribution_biweekly` and `espp_discount_pct` / decimal `espp_discount` fields in the same transaction as the profile. Later edits through Holdings are read back as the authoritative ESPP values. Legacy databases without these columns still work without destructive migrations.

## Configuration instructions

After reviewing and deploying this change separately, open the **Investor Profile** person icon in the NiceGUI header. Enter the configuration from the private deployment request and choose **Save**. This report and the source intentionally do not repeat those personal amounts. Choose **Cancel**, dismiss the dialog, or close it to discard edits. The width-limited, vertically scrolling form and wrapping action row support desktop and mobile layouts; controls are labeled and the header button has an accessible name.

No private deployment settings were entered into production or the isolated instance as part of this implementation. An unconfigured profile stays unavailable until saved. Restarting the application reads the same database row.

The saved regular budget feeds existing projection and Snowball inputs. Per-holding regular allocations remain editable in Holdings and are not silently redistributed to force their sum to equal the global budget. These are different existing concepts, now labeled explicitly in the dialog. ESPP remains separate from regular and special contributions. Explicit zero ESPP values are respected instead of being replaced by the legacy payroll fallback. Changing the configured employer changes the future payroll recipient without moving or rewriting historical HD custody/basis records.

Streamlit reads the same objective/risk/horizon instead of constructing profile literals. Its saved contribution assumption controls reflect the shared settings and direct editing of configured values is owned by the NiceGUI dialog. Unconfigured legacy calculation defaults remain for backward compatibility; they are not presented as configured investor-profile facts.

## AI context, reports and freshness

The common export builder includes the saved profile in Comprehensive Portfolio Report JSON and a dedicated Investor Profile Markdown section. The allowlisted Phase 1 supplement sends all configured fields, with unavailable fields identified explicitly. Snapshot fingerprints include the profile, and successful assessment metadata retains the captured profile alongside its existing configuration and fingerprints.

Saving a profile invalidates affected local views and marks a previous assessment potentially outdated. The existing read-only refresh propagates edits between browser sessions. The saved successful assessment is preserved; **Save, Cancel, refresh, exports and settings reads make no AI requests**. A subsequent manual Run AI Analysis reads the latest saved values. A settings change during an in-flight assessment prevents its late completion from replacing the previous successful saved report.

The Snowball formula, its linear income-growth methodology, existing HD exclusion and regular-only contribution treatment remain unchanged. Existing financial/Health formulas, provider/model, request limits, Yahoo integration, market workers, research enrollment/flags, ESPP reconciliation, launchers and application version are unchanged.

## Privacy behavior and synthetic examples

Filtering acts on detached outbound context and the **complete final assembled provider prompt**, including appended contracts/evidence. The final outbound guard already existed in Phase 1 and now uses the strengthened filter. It does not sanitize or rewrite source documents, original financial snapshots, saved local financial records or comprehensive report contents. Local exports intentionally contain the configured profile; review them before sharing.

Each complete path below becomes exactly `[private detail removed]`:

| Synthetic input | Sanitized output |
| --- | --- |
| `C:\Users\Example\OneDrive\Documents\Portfolio Tracker\portfolio.db` | `[private detail removed]` |
| `C:\Program Files\Portfolio Tracker\settings.json` | `[private detail removed]` |
| `\\NAS\Private Documents\Investment Statements\statement.pdf` | `[private detail removed]` |
| `/home/example/Private Documents/Portfolio Tracker/report.json` | `[private detail removed]` |
| `file:///C:/Users/Example/My Documents/Portfolio Tracker/report.pdf` | `[private detail removed]` |

Surrounding information is preserved:

```text
Before: HD 3.5% 2026-12-01 $1,234; source C:\Program Files\Portfolio Tracker\settings.json; retain income growth.
After:  HD 3.5% 2026-12-01 $1,234; source [private detail removed]; retain income growth.

Before: contact person@example.com; account number 123456789; HD 15%
After:  contact [private detail removed]; [private detail removed]; HD 15%

Before: password="SECRET WITH SPACES"; document_id: PRIVATE_DOC_123; MSFT
After:  [private detail removed]; [private detail removed]; MSFT
```

Protection includes emails, labeled brokerage accounts, formatted SSNs, API keys, Bearer tokens, authentication credentials (including quoted values and basic-auth URLs), and labeled private document/statement/transaction identifiers. Tests cover embedded commentary/custom questions and late-added prompt content. Tickers, dates, financial values, percentages and surrounding prose are retained. Validation errors do not echo private input, and orchestration continues logging error types rather than payloads.

## Validation

Final complete isolated suite: **1,452 tests passed** (all 1,428 baseline tests plus 24 Phase 1A tests). See the ignored local `.phase1a-release-regression.log` for the run transcript. The runner redirects default SQLite connections to disposable fixtures, removes provider credentials, disables production research/adjustments for the test process and blocks live HTTP/provider transports. These process-local test settings do not change production flags or files.

New regression coverage exercises creation, persistence/re-instantiation, edits, clearing, cancel, invalid inputs, legacy schemas, two-way ESPP synchronization, zero ESPP, employer changes, existing Snowball output equality, latest manual prompt/metadata, JSON/Markdown, freshness, no automatic requests, late completion protection, actual dialog handlers/responsive classes, Streamlit enrichment, all supplied path formats, multiple/escaped paths, credentials, legitimate financial text, immutable local inputs and final outbound prompt filtering.

The initial full run completed 1,445 tests and exposed two obsolete hardcoded-profile assertions, the old two-header-icon assertion and a default-number formatting difference. The profile/header assertions now reflect the requested behavior; the default formatting was preserved. Financial assertions were not weakened.

Final checks: `git diff --check` passes; syntax parsing passes for all **229 Python files**. The focused Phase 1A set passes all **24 tests**.

## Files

Created:

- `investor_profile.py`
- `tests/test_ai_phase1a_profile_privacy.py`
- `docs/AI_ENHANCEMENT_PHASE1A_COMPLETION.md`

Modified:

- `nicegui_app/main.py` — profile dialog, invalidation, cross-session reads and selected export database
- `nicegui_app/services/integrated_ai.py` — in-flight settings publication guard
- `portfolio_export.py` — shared profile/contribution inputs and Markdown section
- `portfolio_analysis.py` — configured ESPP inputs, explicit zero handling and dynamic assumption text
- `portfolio_ai_enrichment.py` — profile allowlist, unavailable fields and privacy patterns
- `portfolio_ai.py` — captured profile metadata
- `portfolio_snapshot.py` — profile freshness fingerprints
- `research_calculations.py` — existing UI engines consume shared configured inputs
- `app.py` — Streamlit shared profile and contribution assumptions
- `tests/test_export_content.py`, `tests/test_nicegui_phase1f_exports.py`, `tests/test_nicegui_navigation_drawer.py` — updated profile/header contracts
- `README.md`, `CHANGELOG.md`, `docs/AI_ENHANCEMENT_PHASE1_COMPLETION.md` — configuration and follow-up documentation

## Limitations and operational confirmations

- Regex/schema filtering is defensive, not a guarantee that all possible private natural-language descriptions or unlabeled identifiers can be recognized. Filename paths and explicitly quoted directories have clear boundaries; ambiguous unquoted directory-only prose remains a limitation.
- Desktop/mobile responsiveness is checked through the actual dialog handler and responsive/scrolling classes. No browser rendering or user acceptance check was performed against a running instance.
- HD historical reconciliation and Snowball's established HD exclusion remain specialized; changing the employer ticker does not generalize those historical financial models.
- Profile changes do not allocate regular contributions across holdings. The explicit global budget and allocation distinction is preserved.
- The profile is stored locally in SQLite, not encrypted by this feature. Existing database access/privacy controls apply.
- **No live AI credits were consumed.** All new provider execution tests use mocks; no balance, credential-validity or paid-provider probe was performed.
- **Production and the isolated application on port 8773 were not restarted, modified or deployed to.** No runtime profile/database was configured by this work. Changes remain in the development working tree.
- **No private configuration, database, WAL, SHM, statement, environment or credential file is included in the proposed Git changes.** The existing database and private-runtime ignore rules cover the profile's storage.
- No commit or push was made. Enhancement Phase 2 was not started. Version remains 2.3.0 under development.

## Phase 1A review correction: sentence punctuation

The independent review's reproduction was confirmed against the unchanged `redact_text()` before this correction:

```text
Input:  Read C:\Private Documents\Statement.pdf. HD is 40%.
Before: Read [private detail removed] Documents\Statement.pdf. HD is 40%.
After:  Read [private detail removed]. HD is 40%.
```

Root cause: the full-filename lookahead did not accept sentence punctuation after the extension. It therefore fell through to the whitespace-bounded fallback, leaving the remainder of a path containing spaces exposed. The focused correction accepts periods, commas, parentheses, question marks, exclamation marks and quotation marks without consuming them. A period followed by a letter/digit remains part of a filename, so multi-part extensions such as `.tar.gz` are completely redacted.

Seven new regression tests cover the exact report, Windows/UNC/Linux/file URI paths across punctuation boundaries, paired quotes/parentheses, multiple paths in one sentence, multi-part filenames, preservation of financial values/tickers/ordinary prose, JSON-escaped paths and the final outbound prompt. The outbound test injects paths after normal context sanitation and captures one mocked provider call; original snapshot data remains unchanged. Before the code change, the new set reproduced 64 failing assertions/subtests. Afterward, all 56 focused Phase 1/1A/privacy tests pass.

Complete isolated regression result: **1,459 tests passed** (the existing 1,452 plus seven new privacy tests). Final `git diff --check`: **passed**. No live API requests or AI credits, production/port 8773 operations, version change, Phase 2 work, commit or push are part of this correction.
