# Roadmap

Status of this document: **planning only.** Nothing below is implemented in the current production release, **v2.3.8** (accepted for production use on the Windows 11 server after a read-only browser acceptance run; see `CHANGELOG.md` and `docs/DEVELOPMENT_HISTORY_NOTES.md`). Items are candidates for **v2.3.9**, in priority order. No version number, schedule or scope below is a commitment, and no item has been started.

## What v2.3.8 delivers today (for contrast)

Named strategies A to Z, hypothetical securities, dividend-sustainability evidence classifications, comparative stress testing with contribution-pause scenarios, per-strategy ESPP comparison with employer-concentration thresholds and explicit employer-stock accounting fields, projection reconciliation, immutable calculation snapshots with input and calculation fingerprints, consistent exports, per-session reuse of an unchanged calculation, refresh preservation, and the browser-suite stall watchdog. Detail: `docs/V238_STRATEGY_LAB_AND_RESEARCH.md`.

## Known limitations of v2.3.8 that the roadmap addresses

* The ESPP employer-concentration threshold table in the UI and Markdown report shows first-crossing years and peak exposure for the full modelled path whatever horizon is selected, while the per-horizon CSV rows stop at their own horizon. Both are internally correct (the UI equals the 20-year CSV row; each shorter CSV row equals the 20-year crossing cut off at its horizon), but the table does not say which it is. No figure is wrong.
* A first Strategy Lab calculation after the server starts took about 35 to 40 seconds on the production server (about 9 seconds when warm), and an idle return to the Analysis page spends about 3 seconds preparing inputs before reusing the calculation.
* At 320 to 430 px the ESPP strategy tables are very tall because long treatment labels wrap in a narrow first column. They remain scrollable and nothing overflows.
* The browser cannot show how many timer refreshes were processed, whether an unchanged input reused the calculation, or which build is running; the production acceptance could therefore not prove three processed refreshes outside market hours.
* Opening some pages refreshes timestamps in derived, non-financial tables (supplemental-research and statement-scan preview rows, the latest live snapshot value). No financial record changes; this is recorded so that file hashes are not expected to stay identical to a backup while the application runs.

## P1: ESPP threshold horizon consistency

* Make the UI and Markdown employer-concentration threshold tables respect the selected horizon: a crossing later than the horizon reads "not reached within N years", as the CSV does.
* Keep the full-path peak exposure, but label it explicitly with its time horizon (for example "peak over the full 20-year path") so it cannot be read as a statement about the selected horizon.
* Keep one source for the threshold text so that UI, CSV, JSON and Markdown cannot disagree (`strategy_stress.threshold_outcome` already serves the CSV; the presentation functions should pass the horizon to it).
* Regression tests at 5, 10 and 20 years: the displayed table equals the CSV row for each horizon, a crossing beyond the horizon is never shown as reached, and peak labelling is explicit.

## P2: Strategy Lab performance

* Profile the cold calculation on the Windows 11 production server (about 35 to 40 seconds observed) and separate input preparation from the full recalculation.
* Investigate the duplicate input preparation (the AI-snapshot preparation and the Lab's own preparation both run on each Analysis rebuild) and the remaining preparation delay of about 3.3 seconds on return to Analysis.
* Evaluate safe optimizations. Constraints: no weakening of snapshot integrity, no change to any financial result (bit-identical packages), and no loosening of the per-session cache isolation or its inputs-and-selection key.

## P3: Mobile presentation

* Improve ESPP table readability at 320 to 430 px: shorter or wrapped-by-design treatment labels, less first-column wrapping, or a compact per-treatment layout.
* Preserve accessibility (labels, headers, focus order) and horizontal table navigation to the last column.

## P4: Operational diagnostics

* Add lightweight refresh diagnostics that distinguish timer ticks, processed refreshes, unchanged inputs, cache reuse and genuine recalculations (counters or a short event log).
* Expose no sensitive financial information: counts, timestamps and fingerprint prefixes only.
* Consider showing the running build identifier (commit and tag) beside the application version in an appropriate diagnostic view, so a deployment can be confirmed from the browser.

## P5: Market-hours acceptance

* During market hours, observe at least three genuine market refreshes.
* Confirm unchanged financial inputs preserve the completed snapshot and its timestamp.
* Confirm an actual price change triggers an appropriate recalculation (and only one).
* Confirm expanded sections, scroll position and unsaved user activity survive refreshes.
* Read-only except for the natural market data; no financial change is simulated in production.

## P6: Previously deferred improvements

* Backward-compatible AI evidence disclosures (snapshot-fingerprint versioning so a new limitation sentence does not mark saved assessments as built from different inputs).
* Additional independently sourced dividend-sustainability evidence (the application cannot authenticate reviewers or read documents today).
* Security-level fund overlap evidence.
* Review of the existing 100-holding limit on the AI request.

## Out of scope for this roadmap

Changes to projection formulas, financial calculations, ESPP methodology, evidence policies, database schemas, saved contributions or the Investor Profile are not planned here; any such change would need its own proposal and review.
