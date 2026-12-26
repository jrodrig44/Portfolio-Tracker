"""Shared presentation adapter for the accepted enhanced (contract 2.0) assessment.

The Analysis, Insights and Health tabs historically read the legacy response fields (``portfolio_analysis``, ``portfolio_insights``,
``portfolio_health`` and their ``*_findings``). An accepted enhanced assessment leaves those empty and stores everything under
``structured_result['enhanced_assessment']``. This module consumes that accepted content directly, maps each enhanced section into the
existing application sections it describes, and never produces or alters financial values: only text and references that are actually
present in the accepted assessment are returned, and nothing here is persisted.
"""
import math
import re

SECTION_TITLES = {
    'executive_summary': 'Executive summary', 'portfolio_health': 'Portfolio health', 'individual_holdings': 'Individual holdings',
    'asset_specific_analysis': 'Asset-specific analysis', 'dividend_sustainability': 'Dividend sustainability',
    'diversification_exposure': 'Diversification and exposure', 'employer_espp': 'Employer stock and ESPP',
    'historical_performance': 'Historical performance', 'stress_testing': 'Stress testing',
    'long_term_projections': 'Long-term projections', 'snowball_milestones': 'Snowball milestones',
    'contribution_optimization': 'Contribution recommendations', 'investment_opportunities': 'Investment opportunities',
    'prioritized_action_plan': 'Prioritized action plan', 'data_quality_limitations': 'Data quality and limitations',
}
# target tab -> its existing section -> accepted enhanced sections that describe it (order is display order).
# Insights deliberately never receives contribution, employer/ESPP or investment-opportunity content (existing scope exclusions).
MAPPING = {
    'analysis': {
        'summary': ('executive_summary',),
        'allocation_economic_exposure': ('diversification_exposure', 'employer_espp', 'contribution_optimization'),
        'direct_sector': (),
        'income_quality': ('dividend_sustainability',),
        'projections_milestones': ('long_term_projections', 'snowball_milestones', 'stress_testing', 'historical_performance'),
    },
    'insights': {
        'allocation_diversification': ('diversification_exposure',),
        'yield_income': ('dividend_sustainability',),
        'fund_lookthrough': ('asset_specific_analysis', 'data_quality_limitations'),
    },
    'health': {
        'overall': ('portfolio_health',),
        'diversification': ('diversification_exposure',),
        'concentration': ('employer_espp',),
        'income_stability': ('dividend_sustainability',),
        'dividend_growth_potential': (),
        'total_return_potential': ('long_term_projections', 'historical_performance'),
        'risk': ('stress_testing',),
        'data_quality': ('data_quality_limitations',),
        'improvement_observations': ('prioritized_action_plan',),
    },
}
FRESHNESS_LABELS = {'current': 'Current', 'market_movement': 'Prices have moved since capture', 'outdated': 'Portfolio changed since capture',
                    'unknown': 'Age unknown', 'historical': 'Historical assessment'}
_MONEY = ('value', 'income', 'contribution', 'amount', 'basis', 'gain', 'balance', 'allocated', 'benefit', 'price', 'cost', 'impact', 'loss', 'cash', 'distribution')


def assessment_status_text(ai_status, state, analyzed_at):
    """'AI assessment: Not yet analyzed' when no successful assessment exists; the capture time only when one does."""
    if str(ai_status) == 'Not yet analyzed':
        return 'AI assessment: Not yet analyzed'
    from portfolio_ai_presentation import eastern_timestamp
    stamp = eastern_timestamp(analyzed_at, '') if analyzed_at else ''
    return f"AI assessment: {freshness_label(state)}" + (f" · Captured {stamp}" if stamp else '')


def freshness_label(state):
    """Readable replacement for the internal freshness identifiers."""
    return FRESHNESS_LABELS.get(str(state), str(state).replace('_', ' ').capitalize())


def enhanced_of(structured):
    """The accepted enhanced assessment, or None for legacy/reviewed records that do not carry one."""
    found = (structured or {}).get('enhanced_assessment') if isinstance(structured, dict) else None
    return found if isinstance(found, dict) and isinstance(found.get('sections'), dict) else None


def currency(value):
    """-$169.46, never $-169.46; underlying precision is untouched."""
    number = float(value)
    return ('-' if round(number, 2) < 0 else '') + '${:,.2f}'.format(abs(number))


def display_value(field, value):
    """Field-aware display of one captured numeric reference (display only)."""
    if value is None: return 'Unavailable'
    if isinstance(value, bool): return 'Yes' if value else 'No'
    if not isinstance(value, (int, float)) or not math.isfinite(value): return str(value)
    key = str(field).lower()
    if 'pct' in key or 'percent' in key or 'yield' in key or 'coverage' in key: return '{:,.2f}%'.format(value)
    if key in ('shares',) or key.endswith('_shares'): return ('{:,.4f}'.format(value)).rstrip('0').rstrip('.')
    if 'years' in key or 'months' in key: return ('{:,.2f}'.format(value)).rstrip('0').rstrip('.')
    if any(part in key for part in _MONEY): return currency(value)
    return '{:,.0f}'.format(value) if float(value).is_integer() else '{:,.2f}'.format(value)


def reference_rows(section):
    """Readable evidence values for one accepted section."""
    return [dict(evidence_id=r.get('evidence_id'), field=r.get('field'), value=display_value(r.get('field', ''), r.get('value')),
                 status=r.get('status'), kind=r.get('kind')) for r in section.get('numerical_references', []) if isinstance(r, dict)]


def contribution_summary(structured, metadata=None):
    """Captured regular allocation plus the separate ESPP stream, from the accepted allocation record and the captured Investor Profile."""
    rows, budget = contribution_rows(structured)
    if not rows: return [], []
    profile = (metadata or {}).get('investor_profile') or {}
    configuration = (((metadata or {}).get('assessment_display') or {}).get('financial_calculations') or {}).get('configuration') or {}
    notes = []
    if budget is not None: notes.append('Regular contributions: %s biweekly, %s annually (26 periods); employer stock is excluded from this allocation.' % (currency(budget), currency(budget * 26)))
    espp = profile.get('espp_biweekly_contribution')
    if espp is not None:
        text = 'ESPP is separate: %s biweekly, %s annually' % (currency(espp), currency(espp * 26))
        if profile.get('espp_discount_pct') is not None: text += ', %s discount' % display_value('discount_pct', profile['espp_discount_pct'])
        if configuration.get('espp_purchase_frequency'): text += ', purchased every %s' % str(configuration['espp_purchase_frequency']).replace('_months', ' months').replace('_', ' ')
        notes.append(text + '.')
    return rows, notes


def enhanced_observations(structured, target, section_name, state='current', metadata=None):
    """Observation dictionaries (the shape every renderer already consumes) for one existing section; empty when nothing is supported."""
    result = enhanced_of(structured)
    if result is None: return []
    out = []
    for name in MAPPING[target].get(section_name, ()):
        section = result['sections'].get(name)
        if not isinstance(section, dict) or section.get('status') in (None, 'UNAVAILABLE', 'NOT_APPLICABLE') or not str(section.get('summary', '')).strip(): continue
        limitations = ' '.join(str(item) for item in section.get('limitations', []) if str(item).strip())
        out.append(dict(observation=section['summary'], title=SECTION_TITLES.get(name, name), enhanced_section=name, status=section.get('status'),
                        evidence_ids=list(section.get('evidence_ids', [])), limitations=limitations, references=reference_rows(section),
                        captured_ai=True, state=state))
        if name == 'contribution_optimization':
            rows, notes = contribution_summary(structured, metadata)
            if rows: out[-1].update(table_rows=rows, table_title='Captured regular contribution allocation', notes=notes)
    return out


def contribution_rows(structured):
    """Captured contribution allocation (percent mode) for display; amounts and percentages come from the accepted allocation record."""
    result = enhanced_of(structured)
    primary = ((result or {}).get('allocations') or {}).get('primary') or {}
    meta = (primary.get('validation') or {}).get('metadata') or {}
    budget = (meta.get('assumptions') or {}).get('budget')
    rows = [dict(ticker=e.get('ticker'), allocation=display_value('allocation_pct', e.get('allocation_pct')), amount=currency(e['amount']) if e.get('amount') is not None else 'Unavailable',
                 incremental_annual_income=currency(e['incremental_annual_income']) if e.get('incremental_annual_income') is not None else 'Unavailable')
            for e in primary.get('entries', [])]
    return rows, budget


_REFERENCE_LINE = re.compile(r'^(- [^\n/]+ / )(\S+)(: )(-?\d+(?:\.\d+)?)( \([^)\n]*\))$')
_ALLOCATION_LINE = re.compile(r'^(- [A-Z0-9.\-]+): amount=(-?[\d.]+), budget allocation=(-?[\d.]+)%; incremental annual income=(-?[\d.]+)$')


def display_markdown(markdown):
    """Display/download view of a stored assessment's Markdown: readable currency, percentages and allocation lines.

    The stored text is never rewritten; this returns a new string. Lines it does not recognise pass through unchanged."""
    def money(number): return currency(float(number)).replace('$', '\\$')
    def reference(match):
        field = match.group(2)
        shown = display_value(field, float(match.group(4))).replace('$', '\\$')
        return match.group(1) + field + match.group(3) + shown + match.group(5)
    out = []
    for line in str(markdown).split('\n'):
        found = _ALLOCATION_LINE.match(line)
        if found:
            line = '%s: %s per contribution, %s of the regular budget; annualized income from one contribution %s' % (
                found.group(1), money(found.group(2)), display_value('allocation_pct', float(found.group(3))), money(found.group(4)))
        else:
            line = _REFERENCE_LINE.sub(reference, line)
        line = re.sub(r'\\\$-(\d)', r'-\\$\1', line)
        line = re.sub(r'(?<![\\\w])\$-(\d)', r'-$\1', line)
        out.append(line)
    return '\n'.join(out)
