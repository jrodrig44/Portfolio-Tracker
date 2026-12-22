# Phase 5A.1 dividend lifecycle audit

Version remains 2.3.0 under development. This document contains no owner holdings, quantities, account values, credentials, paths to private statements, or private validation artifacts.

## Confirmed root cause

A legacy numeric default was interpreted as user intent. Streamlit's `compute_metrics` used `annual_div_per_share <= 0` to request yield-based automatic estimation. Its schema, CSV normalization, numeric coercion, and NiceGUI new-row defaults supplied zero even when the owner had never entered an override. NiceGUI's shared derivation treats every finite stored annual value, including zero, as authoritative and only estimates when missing. Ordinary grid saves could therefore preserve an untouched default as a manual zero.

Git blame attributes the finite-zero precedence in `portfolio_derived.py` to `a1ba03c` (the shared holding/transaction financial derivation). The later `0b9f08d` calculation path preserves explicit zero to protect suspended dividends. These are individually reasonable rules but conflict with the legacy default. Phase 5A surfaced the mismatch; neither owner intent nor intentional zero can be inferred from a numeric zero alone. Clearing all legacy zeros would destroy valid overrides.

## Lifecycle and correction

| Boundary | Previous behavior / risk | Phase 5A.1 behavior |
|---|---|---|
| Database initialization | Annual/effective numeric columns defaulted to zero | Fresh Streamlit tables default to automatic intent and nullable annual override |
| Legacy schema | No intent column | Add nullable `dividend_mode` transactionally on an explicit holding write; existing rows untouched; repeated writes idempotent |
| Read-only load | Annual NULL preserved, but effective legacy defaults could supply zero | Preserve legacy values and mode; automatic ignores unproven stored effective values; reads never migrate |
| NiceGUI new row | Annual zero | Automatic mode and NULL manual amount |
| NiceGUI editor/save | All numeric annual fields editable; blank rejected | Mode selector; manual field editable only in manual; read-only resolved rate, source, availability, method |
| Ordinary holding/contribution edits | Shared numeric normalization could encode default intent | Preserve mode and intentional manual zero; automatic persists no provider amount in manual field; contribution writes own no dividend fields |
| CSV/Streamlit normalization | Missing/None/NaN/blank annual became zero | Missing annual becomes automatic; explicit legacy finite values remain manual; explicit automatic ignores cached/manual numbers |
| Streamlit preview/calculation | Nonpositive manual became yield estimate | Shared resolver for automatic; manual zero preserved; mode selector explains automatic ignores manual amount; resolved preview read-only |
| Yahoo quote adapter | Trailing yield preferred; independent quoted yield survived manual zero | Keep quoted yield separately; carry cached raw rates, receipt time and fund distribution observations to resolution |
| Stocks | Price times quote yield fallback | Forward annual provider rate preferred, trailing annual rate next; raw provider yield only labeled final fallback |
| Variable funds | Annual provider fields / yield inference | Complete-window trailing 365-day ex-date distribution total; annual provider field fallback; no latest-payment multiplication |
| Special distributions | Yahoo total may not classify components | Explicitly classified specials/capital gains excluded; unclassified Yahoo distributions explicitly disclosed as potentially including specials/return of capital |
| Verified events | Independent authenticated event state machine | Existing binding/currentness/cancellation/suspension precedence retained; automatic mode no longer masquerades as manual; guarded zeros survive downstream calculations |
| Financial derivation | Income and displayed quote yield could conflict | Explicit modes derive income, yield and cost yield from the same selected annual rate; missing rate/availability remain distinct from confirmed zero |
| Analysis/Health | Positive quote could support Health despite zero income | Explicit mode uses selected income yield consistently; scoring weights unchanged; mathematical verification is not source reliability certification |
| Validation/AI snapshot | Effective values copied without intent/provenance | Allowlist mode, source, basis, receipt time, status and method alongside selected annual rate; no raw provider object in AI inputs |
| Exports/projections | Shared financial outputs could inherit zero override | Recalculate from resolved rows; include selected resolution metadata in comprehensive exports; keep missing and suspension guard distinct |

Automatic resolution never writes a Yahoo amount into `annual_div_per_share`. Existing persisted aggregate annual income and effective/estimated caches are not authoritative for an automatic holding. New financial results are recomputed from shares and the selected per-share rate. Missing data can contribute no supported income to an aggregate; availability and financial calculation coverage must be consulted rather than reading an empty aggregate as confirmed zero.

## Methodology boundaries

Yahoo trailing yield is a fraction; the current `dividendYield` field is a percentage. The old quoted-yield display is retained separately for comparison. No derived row yield feeds automatic estimation. Source receipts older than the short current-data policy are withheld, and provider zero alone does not prove suspension or nonpayment.

The existing authenticated event resolver controls verified recurring declarations and frequency annualization, suspensions, reinstatements, expired suspension barriers, cancellations, and special payments. Phase 5A.1 neither enables disabled research features nor invents verification from Yahoo strings. Manual overrides remain protected. Yahoo annual stock fields do not independently prove declaration frequency; fund history supports observed timing, not a guaranteed future payment schedule or cash receipt.

Health historically did not penalize override conflicts, and its income-stability heuristic is not proportional to annual dollars. Positive quoted yields previously satisfied its dividend-data input. After correction, supported positive resolved yields can yield identical component scores. Existing nonpositive-yield data-quality handling does not distinguish every nonpayer from missing data; that scoring limitation is disclosed without changing weights or weakening independent evidence checks.

## Isolated repair and future production procedure

The private correction requires the exact isolated application path, authoritative active inventory, expected zero originals, and unchanged identifiers/shares/basis. It performs SQLite online backup and integrity checks before a guarded transaction, updates only mode and annual override for the explicitly authorized owner records, and is idempotent. Private original records and a restorable database backup are retained. No global zero-clearing migration exists.

For a future **separately authorized** production deployment: stop only the authorized production writer; confirm the exact database and current active inventory with the owner; online-backup it and verify integrity; record identifiers, all original fields, history/profile signatures and custody reconciliation; deploy reviewed code; apply intent changes only to owner-confirmed unintended overrides using original-value predicates inside one transaction; verify unchanged shares/basis/history/profile and integrity; restart and validate prices, income, exports and blocked-transport AI context. If any predicate differs, roll back and investigate. Reversal must restore the recorded dividend fields by stable identity in a transaction, or restore the full backup only while writers are stopped and only if doing so would not discard later authorized transactions. Do not run the isolated script against production.
