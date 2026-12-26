"""One vocabulary for evidence status across Analysis, Insights, Health, the AI assessment and exports (v2.3.5).

Root cause of the Health "Incomplete" versus Insights "Complete" disagreement: each tab labelled its *own routed subset* of
validation findings as "Underlying evidence".  Health routes the portfolio-wide coverage findings, an Insights section routes
only the findings for the figures it shows, so the same fund look-through gap read Incomplete in one place and Complete in the
other.  There was never a single shared fact behind the word.

The six questions below are different facts, each with a single source, and every surface now shows them by these names.
"""
CALCULATION = 'Calculation verification'
SECTOR = 'Sector classification coverage'
FUND = 'Underlying fund coverage'
OVERLAP = 'Security-level overlap evidence'
RESEARCH = 'Financial research availability'
FRESHNESS = 'AI assessment freshness'

DEFINITIONS = (
    (CALCULATION, 'Independent Python arithmetic agrees with the application figures. It says nothing about whether the inputs are complete.'),
    (SECTOR, 'Share of direct (non-fund) holdings by value that has a sector classification.'),
    (FUND, 'Share of fund value whose underlying sector weights were resolved from current provider data (provider-reported, not verified holdings).'),
    (OVERLAP, 'Whether individual underlying securities are known. Sector weights alone never prove zero overlap between funds.'),
    (RESEARCH, 'Whether cached or supplemental financial research (fundamentals, dividend events) exists for the holdings.'),
    (FRESHNESS, 'Whether a saved AI assessment still matches the current portfolio (current, market movement, outdated). Unrelated to arithmetic.'),
)


def _coverage_text(data):
    data = data or {}
    status = data.get('status') or 'Unavailable'
    percentage = data.get('percentage')
    return f'{status} ({percentage:.2f}%)' if percentage is not None and status not in ('Not applicable',) else status


def overlap_text(coverage):
    status = ((coverage or {}).get('overlap') or {}).get('status')
    return 'Not applicable' if status == 'Not applicable' else 'Insufficient evidence (underlying securities unavailable)'


def axes(coverage, *, calculation_status=None, research_status=None, freshness_text=None):
    """Ordered (name, value) pairs; values come only from the shared coverage report."""
    coverage = coverage or {}
    rows = []
    if calculation_status is not None:
        rows.append((CALCULATION, calculation_status))
    rows.append((SECTOR, _coverage_text(coverage.get('direct'))))
    rows.append((FUND, _coverage_text(coverage.get('fund'))))
    rows.append((OVERLAP, overlap_text(coverage)))
    if research_status is not None:
        rows.append((RESEARCH, research_status))
    if freshness_text is not None:
        rows.append((FRESHNESS, freshness_text))
    return rows


def status_line(coverage, *, calculation_status=None, research_status=None, freshness_text=None):
    return ' · '.join(f'{name}: {value}' for name, value in axes(coverage, calculation_status=calculation_status,
                                                                 research_status=research_status, freshness_text=freshness_text))


def glossary_markdown():
    return '\n'.join(f'- **{name}**: {text}' for name, text in DEFINITIONS)


def research_availability(payload):
    """Financial research availability from the captured payload: cached/supplemental research rows versus active holdings."""
    payload = payload if isinstance(payload, dict) else {}
    external = payload.get('external_context') if isinstance(payload.get('external_context'), dict) else {}
    rows = payload.get('supplemental_investment_intelligence') or external.get('supplemental_investment_intelligence') or []
    covered = {str(r.get('ticker', '')).upper() for r in rows if isinstance(r, dict) and r.get('ticker')}
    held = {str(r.get('ticker', '')).upper() for r in payload.get('holdings') or [] if isinstance(r, dict) and r.get('ticker')}
    if not held:
        return 'Not applicable'
    if not covered & held:
        return 'Unavailable (no cached research for current holdings)'
    return f'Available for {len(covered & held)} of {len(held)} holdings'
