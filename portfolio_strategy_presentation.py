"""Readable tables for the strategy sidecar (v2.3.5): Markdown for the assessment/export and chart data for the UI.

Display only - every number was calculated by ``portfolio_strategy``; nothing here recalculates or estimates.
"""
from __future__ import annotations

import html
import re

from portfolio_strategy import PERIODS

SCENARIO_ORDER = ('Conservative', 'Moderate', 'Optimistic')


def _rounded(value, digits):
    """The value rounded to the displayed precision, with a rounded negative zero (-0.0, -0.00004 shown to 1 place) turned into a plain 0."""
    rounded = round(float(value), digits)
    return 0.0 if rounded == 0 else rounded


def money(value):
    if value is None:
        return 'Unavailable'
    value = _rounded(value, 2)
    return f'{"-" if value < 0 else ""}${abs(value):,.2f}'


def signed_money(value):
    if value is None:
        return 'Unavailable'
    value = _rounded(value, 2)
    return f'{"+" if value > 0 else "-" if value < 0 else ""}${abs(value):,.2f}'


def pct(value, digits=2):
    return 'Unavailable' if value is None else f'{_rounded(value, digits):,.{digits}f}%'


def signed_pct(value, digits=2):
    if value is None:
        return 'Unavailable'
    value = _rounded(value, digits)
    return f'{"+" if value > 0 else ""}{value:,.{digits}f}%'


def _cell(value):
    text = html.escape(str(value if value is not None else 'Unavailable'), quote=False)
    return re.sub(r'\s+', ' ', text.replace('|', '&#124;')).strip()


def md_table(headers, rows):
    if not rows:
        return 'Unavailable.'
    return '\n'.join(['| ' + ' | '.join(_cell(h) for h in headers) + ' |', '| ' + ' | '.join('---' for _ in headers) + ' |',
                      *['| ' + ' | '.join(_cell(c) for c in row) + ' |' for row in rows]])


DESIGNATION_LABELS = dict(INCREASE='Increase', DECREASE='Decrease', MAINTAIN='Maintain', PAUSE='Pause')
COMPARISON_HEADERS = ('Ticker', 'Current biweekly', 'Recommended biweekly', 'Current allocation', 'Recommended allocation', 'Dollar change',
                      'Percentage-point change', 'Annual before', 'Annual after', 'Designation', 'Supporting rationale')


def comparison_table_rows(comparison):
    return [[r['ticker'], money(r['current_biweekly']), money(r['recommended_biweekly']), pct(r['current_allocation_pct']),
             pct(r['recommended_allocation_pct']), signed_money(r['dollar_change']), signed_pct(r['percentage_point_change']),
             money(r['current_annual']), money(r['recommended_annual']), DESIGNATION_LABELS.get(r['designation'], r['designation']), r['rationale']]
            for r in comparison.get('rows', [])]


def reconciliation_lines(comparison):
    rec = comparison.get('reconciliation') or {}
    if not rec:
        return []
    verdict = 'Verified' if comparison.get('status') == 'Verified' else 'Not verified'
    lines = [f"Reconciliation to the saved regular contribution budget ({verdict}): budget {money(rec.get('saved_regular_budget'))} biweekly "
             f"({money(rec.get('annual_budget'))} per year over {PERIODS} pay periods); current allocation totals {money(rec.get('current_total'))}; "
             f"recommended allocation totals {money(rec.get('recommended_total'))} (difference {signed_money(rec.get('recommended_difference_from_budget'))}). "
             f"The separate ESPP stream ({money(rec.get('espp_stream_biweekly'))} biweekly) is excluded and unchanged."]
    lines.extend(comparison.get('notes', []))
    return lines


def comparison_markdown(strategy):
    comparison = (strategy or {}).get('comparison') or {}
    if comparison.get('status') not in ('Verified', 'Rejected'):
        return 'Current versus recommended contributions: ' + (comparison.get('reason') or 'unavailable') if comparison else 'Current versus recommended contributions: unavailable in this captured assessment.'
    parts = ['### Current versus recommended regular contributions',
             'Current amounts come from saved application settings; recommended amounts are the AI proposal after independent validation. Nothing is applied automatically.',
             md_table(COMPARISON_HEADERS, comparison_table_rows(comparison)) if comparison.get('status') == 'Verified' else comparison.get('reason', ''),
             *reconciliation_lines(comparison)]
    return '\n\n'.join(p for p in parts if p)


INCOME_HEADERS = ('Ticker', 'Contribution (one pay period)', 'Annualized income from one contribution', 'Contributions per year',
                  'Annual contribution total', 'Annualized income added after one year', 'Estimated dividends received during that year', 'Monthly income equivalent')


def income_rows(income):
    rows = []
    for r in [*(income or {}).get('rows', []), *([(income or {}).get('total')] if (income or {}).get('total') else [])]:
        rows.append([r['ticker'], money(r['single_contribution_amount']), money(r['income_per_single_contribution']), str(PERIODS),
                     money(r['annual_contribution_total']), money(r['annualized_income_added_after_one_year']),
                     money(r['estimated_dividends_received_during_year']), money(r['monthly_income_equivalent_after_one_year'])])
    return rows


def income_markdown(strategy):
    income = (strategy or {}).get('income')
    if not income or not income.get('rows'):
        return ''
    return '\n\n'.join(['### Contribution income, stated separately',
        'These are different quantities. "Annualized income from one contribution" is what a single pay-period purchase would earn over a full year. '
        f'"Annualized income added after one year" is what all {PERIODS} purchases earn per year once made. "Estimated dividends received during that year" is lower because each purchase earns only for the rest of the year. '
        'Assumes end-of-period purchases at the captured price and dividend, with no growth, fees or taxes.',
        md_table(INCOME_HEADERS, income_rows(income))])


def projection_summary_rows(scenario_block, horizons=None):
    rows = []
    for h, entry in (scenario_block.get('horizons') or {}).items():
        if horizons and int(h) not in horizons:
            continue
        c, r, d = entry['current'], entry['recommended'], entry['difference']
        rows.append([f'{int(h)} years', money(c['ending_portfolio_value']), money(r['ending_portfolio_value']), signed_money(d['ending_portfolio_value']),
                     money(c['annual_dividend_income']), money(r['annual_dividend_income']), signed_money(d['annual_dividend_income']),
                     pct(c['portfolio_yield_pct']), pct(r['portfolio_yield_pct']), ' '.join(entry['interpretation'])])
    return rows


PROJECTION_HEADERS = ('Horizon', 'Current: ending value', 'Recommended: ending value', 'Difference', 'Current: annual income',
                      'Recommended: annual income', 'Difference', 'Current: yield', 'Recommended: yield', 'Reading')


def exposure_rows(scenario_block, horizon):
    entry = (scenario_block.get('horizons') or {}).get(horizon) or (scenario_block.get('horizons') or {}).get(str(horizon))
    if not entry:
        return []
    c, r, d = entry['current'], entry['recommended'], entry['difference']
    def pair(label, key, fmt=pct):
        return [label, fmt(c.get(key)), fmt(r.get(key)), signed_pct(d.get(key)) if fmt is pct else (f'{d.get(key):+,.0f}' if d.get(key) is not None else 'Unavailable')]
    rows = [pair('Annual dividend income growth since today (includes new contributions)', 'dividend_growth_pct'), pair('Portfolio yield', 'portfolio_yield_pct'),
            [f"Largest sector ({c.get('top_sector') or 'n/a'} / {r.get('top_sector') or 'n/a'})", pct(c.get('top_sector_pct')), pct(r.get('top_sector_pct')), signed_pct(d.get('top_sector_pct'))],
            [f"Largest holding ({c.get('top_holding') or 'n/a'} / {r.get('top_holding') or 'n/a'})", pct(c.get('top_holding_pct')), pct(r.get('top_holding_pct')), signed_pct(d.get('top_holding_pct'))],
            pair('Holding concentration (HHI, lower is more diversified)', 'holding_concentration_hhi', lambda v: 'Unavailable' if v is None else f'{v:,.0f}'),
            pair('Employer exposure', 'employer_exposure_pct'), pair('Largest income source', 'top_income_holding_pct'), pair('Top three income sources', 'top3_income_pct')]
    for name in sorted(set(c.get('asset_allocation_pct', {})) | set(r.get('asset_allocation_pct', {}))):
        rows.append([f'Asset allocation: {name}', pct(c.get('asset_allocation_pct', {}).get(name, 0.0)), pct(r.get('asset_allocation_pct', {}).get(name, 0.0)),
                     signed_pct(d['asset_allocation_difference_pct'].get(name))])
    return rows


def projection_markdown(strategy, horizons=None):
    projection = (strategy or {}).get('projection')
    if not projection:
        return ''
    if projection.get('status') != 'Calculated':
        return '### Current versus recommended projections\n\nWithheld: ' + ', '.join(projection.get('missing_inputs', [])) + '. ' + ' '.join(projection.get('notes', []))
    parts = ['### Current versus recommended strategy projections',
             'Deterministic hypotheticals with identical horizons and identical scenario assumptions for both strategies. Not forecasts or guarantees.',
             *projection.get('notes', [])]
    last = max(projection['horizons'])
    for name in sorted(projection['scenarios'], key=lambda n: SCENARIO_ORDER.index(n) if n in SCENARIO_ORDER else 9):
        block = projection['scenarios'][name]
        if block.get('status') != 'Calculated':
            parts.append(f'**{name}**: {block.get("status")}')
            continue
        a = block['assumptions']
        parts.append(f"**{name}** (capital appreciation {pct(a['capital_appreciation'] * 100)}, dividend growth {pct(a['dividend_growth'] * 100)}, inflation {pct(a['inflation'] * 100)}, "
                     f"dividends {'reinvested' if a.get('reinvest_dividends', True) else 'retained as cash'})")
        parts.append(md_table(PROJECTION_HEADERS, projection_summary_rows(block, horizons)))
        parts.append(f'Exposure and concentration at {last} years:')
        parts.append(md_table(('Measure', 'Current strategy', 'Recommended strategy', 'Difference'), exposure_rows(block, last)))
    return '\n\n'.join(parts)


def strategy_markdown(strategy):
    if not strategy or strategy.get('status') == 'Unavailable':
        return ''
    return '\n\n'.join(p for p in (comparison_markdown(strategy), income_markdown(strategy), projection_markdown(strategy)) if p)


def chart_series(strategy, scenario, metric='ending_portfolio_value'):
    """x = horizons, two series (current, recommended) for one scenario and metric; None when withheld."""
    block = (((strategy or {}).get('projection') or {}).get('scenarios') or {}).get(scenario)
    if not block or block.get('status') != 'Calculated':
        return None
    xs = sorted(int(h) for h in block['horizons'])
    def get(side):
        return [round((block['horizons'].get(x) or block['horizons'].get(str(x)))[side][metric], 2) for x in xs]
    return dict(horizons=xs, current=get('current'), recommended=get('recommended'))


# ----------------------------------------------------------------------------------------------------------------------
# Complete long-term projection ledger (all horizons, every scenario) from the local calculation package
# ----------------------------------------------------------------------------------------------------------------------
FLOW_HEADERS = ('Horizon', 'Starting value', 'Regular contributions', 'ESPP employee contributions', 'Estimated ESPP discount benefit',
                'Capital appreciation', 'Dividend income', 'Reinvested dividends')
OUTCOME_HEADERS = ('Horizon', 'Ending value', 'Annual dividend income', 'Monthly dividend income', 'Inflation-adjusted value',
                   'Inflation-adjusted annual income', 'Status')
VARIANT_LABELS = dict(no_additional_contributions='No additional contributions, dividends retained',
                      no_additional_contributions_reinvested='No additional contributions, dividends reinvested',
                      regular_only='Regular contributions only, dividends retained',
                      regular_only_reinvested='Regular contributions only, dividends reinvested',
                      regular_and_espp='Regular contributions plus ESPP, dividends retained',
                      combined_without_reinvestment='Regular contributions plus ESPP, no reinvestment',
                      combined_reinvested='Regular contributions plus ESPP, dividends reinvested',
                      regular_and_espp_reinvested='Regular contributions plus ESPP, dividends reinvested')
VARIANT_ORDER = ('no_additional_contributions', 'no_additional_contributions_reinvested', 'regular_only', 'regular_only_reinvested',
                 'regular_and_espp', 'regular_and_espp_reinvested')
VARIANT_HEADERS = ('Calculation', 'Ending value', 'Annual dividend income', 'Regular contributions', 'ESPP employee contributions',
                   'ESPP discount benefit', 'Dividends reinvested')


def _u(value, fmt=money):
    return 'Unavailable' if value is None else fmt(value)


def ledger_rows(block, horizons=None):
    flows, outcomes = [], []
    for row in (block or {}).get('horizons', []):
        if horizons and int(row['years']) not in horizons:
            continue
        label = f"{int(row['years'])} years"
        flows.append([label, _u(row.get('starting_portfolio_value')), _u(row.get('total_regular_contributions')), _u(row.get('total_espp_employee_contributions')),
                      _u(row.get('estimated_espp_discount_benefit')), _u(row.get('estimated_investment_appreciation')),
                      _u(row.get('total_dividends_generated')), _u(row.get('total_dividends_reinvested'))])
        ending = row.get('ending_portfolio_value')
        outcomes.append([label, _u(ending) if ending is not None else (_u(row.get('known_value_excluding_unavailable_dividends')) + ' (excludes unavailable dividends)'
                         if row.get('known_value_excluding_unavailable_dividends') is not None else 'Unavailable'),
                         _u(row.get('annual_dividend_income')), _u(row.get('monthly_dividend_income')), _u(row.get('inflation_adjusted_portfolio_value')),
                         _u(row.get('inflation_adjusted_annual_income')), ((row.get('metadata') or {}).get('status') or 'Unavailable')])
    return flows, outcomes


def variant_rows(block, horizon):
    rows = []
    sources = {**(block or {}).get('comparisons', {}), **(block or {}).get('reinvestment_variants', {})}
    for key in VARIANT_ORDER:
        data = sources.get(key)
        if not data:
            continue
        point = next((h for h in data.get('horizons', []) if int(h['years']) == int(horizon)), None)
        if not point:
            continue
        rows.append([VARIANT_LABELS[key], _u(point.get('ending_portfolio_value')), _u(point.get('annual_dividend_income')),
                     _u(point.get('total_regular_contributions')), _u(point.get('total_espp_employee_contributions')),
                     _u(point.get('estimated_espp_discount_benefit')), _u(point.get('total_dividends_reinvested'))])
    return rows


def employer_basis_note(package):
    configuration = (package or {}).get('configuration') or {}
    security = ((package or {}).get('employer') or {}).get('security') or {}
    status = ((package or {}).get('employer') or {}).get('espp') or {}
    if not status.get('employer_identified'):
        return None
    ticker = status.get('employer_ticker')
    if security.get('status') == 'verified':
        return (f"Employer ({ticker}) dividend basis: verified security evidence from {security.get('source')} "
                f"({money(security.get('annual_dividend_per_share'))} per share on a {money(security.get('price'))} price, {pct(security['dividend_yield'] * 100)} yield), "
                f"used independently of current share ownership ({status.get('current_employer_shares', 0):g} shares owned now).")
    if configuration.get('employer_yield_assumption') is not None:
        return f"Employer ({ticker}) dividend basis: explicitly labelled scenario assumption of {pct(configuration['employer_yield_assumption'] * 100)}; not verified evidence."
    return (f"Employer ({ticker}) dividend yield is unavailable ({security.get('reason') or 'no verified evidence'}); dividend-dependent ESPP results are marked "
            'Unavailable and no yield was assumed. Values that do not depend on it remain shown.')


def ledger_markdown(package, horizons=None, variant_horizons=(1, 10, 20)):
    """Every supported horizon for every scenario, in two readable tables per scenario plus the calculation variants."""
    long_term = (package or {}).get('long_term_projections') or {}
    scenarios = long_term.get('scenarios') or {}
    if not scenarios:
        return ''
    parts = []
    note = employer_basis_note(package)
    if note:
        parts.append(note)
    for name in sorted(scenarios, key=lambda n: SCENARIO_ORDER.index(n) if n in SCENARIO_ORDER else 9):
        block = scenarios[name]
        flows, outcomes = ledger_rows(block, horizons)
        if not flows:
            continue
        parts.append(f'**{name}**: funding and growth')
        parts.append(md_table(FLOW_HEADERS, flows))
        parts.append(f'**{name}**: outcomes')
        parts.append(md_table(OUTCOME_HEADERS, outcomes))
        for h in variant_horizons:
            rows = variant_rows(block, h)
            if rows:
                parts.append(f'**{name}**: calculation variants at {h} years')
                parts.append(md_table(VARIANT_HEADERS, rows))
    return '\n\n'.join(parts)


# ----------------------------------------------------------------------------------------------------------------------
# UI helpers (no NiceGUI import here so they are unit-testable)
# ----------------------------------------------------------------------------------------------------------------------
METRIC_LABELS = {
    'ending_portfolio_value': 'Ending portfolio value', 'annual_dividend_income': 'Annual dividend income',
    'monthly_dividend_income': 'Monthly dividend income', 'portfolio_yield_pct': 'Portfolio yield (%)',
    'cumulative_contributions': 'Cumulative contributions', 'estimated_capital_growth': 'Estimated capital growth',
    'dividends_generated': 'Dividend income received', 'inflation_adjusted_value': 'Inflation-adjusted value',
    'employer_exposure_pct': 'Employer exposure (%)', 'top_holding_pct': 'Largest holding (%)',
    'top_sector_pct': 'Largest sector (%)', 'top_income_holding_pct': 'Largest income source (%)'}
CURRENCY_METRICS = {'ending_portfolio_value', 'annual_dividend_income', 'monthly_dividend_income', 'cumulative_contributions',
                    'estimated_capital_growth', 'dividends_generated', 'inflation_adjusted_value'}


def comparison_chart_options(strategy, scenario, metric, horizons=None):
    """ECharts options (static, no callbacks) for current versus recommended on one metric; None when withheld."""
    block = (((strategy or {}).get('projection') or {}).get('scenarios') or {}).get(scenario)
    if not block or block.get('status') != 'Calculated' or metric not in METRIC_LABELS:
        return None
    xs = sorted(int(h) for h in block['horizons'] if not horizons or int(h) in horizons)
    if not xs:
        return None
    def series(side):
        values = []
        for x in xs:
            entry = block['horizons'].get(x) or block['horizons'].get(str(x))
            value = entry[side].get(metric)
            values.append(None if value is None else round(value, 2))
        return values
    return dict(tooltip={'show': False}, legend={'data': ['Current strategy', 'Recommended strategy'], 'top': 0},
                grid={'left': 12, 'right': 12, 'top': 40, 'bottom': 24, 'containLabel': True},
                xAxis={'type': 'category', 'data': [f'{x} yr' for x in xs], 'name': 'Horizon'},
                yAxis={'type': 'value', 'name': METRIC_LABELS[metric]},
                series=[{'name': 'Current strategy', 'type': 'line', 'data': series('current'), 'symbolSize': 8},
                        {'name': 'Recommended strategy', 'type': 'line', 'data': series('recommended'), 'symbolSize': 8, 'lineStyle': {'type': 'dashed'}}])


def strategy_scenarios(strategy):
    block = ((strategy or {}).get('projection') or {})
    if block.get('status') != 'Calculated':
        return []
    return [n for n in SCENARIO_ORDER if n in block['scenarios']] + [n for n in block['scenarios'] if n not in SCENARIO_ORDER]


def selected_projection_markdown(strategy, scenario, horizons):
    """One scenario, chosen horizons: the readable summary and the exposure/concentration table at the longest chosen horizon."""
    block = (((strategy or {}).get('projection') or {}).get('scenarios') or {}).get(scenario)
    if not block or block.get('status') != 'Calculated':
        return 'Unavailable.'
    chosen = sorted(int(h) for h in block['horizons'] if not horizons or int(h) in horizons)
    if not chosen:
        return 'Select at least one horizon.'
    a = block['assumptions']
    parts = [f"Assumptions ({scenario}): capital appreciation {pct(a['capital_appreciation'] * 100)}, dividend growth {pct(a['dividend_growth'] * 100)}, inflation {pct(a['inflation'] * 100)}, "
             f"dividends {'reinvested' if a.get('reinvest_dividends', True) else 'retained as cash'}; identical for both strategies.",
             md_table(PROJECTION_HEADERS, projection_summary_rows(block, set(chosen))),
             f'Cumulative contributions, growth and income at {chosen[-1]} years:']
    entry = block['horizons'].get(chosen[-1]) or block['horizons'].get(str(chosen[-1]))
    c, r = entry['current'], entry['recommended']
    parts.append(md_table(('Component', 'Current strategy', 'Recommended strategy', 'Difference'), [
        ['Regular contributions', money(c['regular_contributions']), money(r['regular_contributions']), signed_money(r['regular_contributions'] - c['regular_contributions'])],
        ['ESPP employee contributions', money(c['espp_employee_contributions']), money(r['espp_employee_contributions']), signed_money(r['espp_employee_contributions'] - c['espp_employee_contributions'])],
        ['Estimated ESPP discount benefit', money(c['estimated_espp_discount_benefit']), money(r['estimated_espp_discount_benefit']), signed_money(r['estimated_espp_discount_benefit'] - c['estimated_espp_discount_benefit'])],
        ['Estimated capital growth', money(c['estimated_capital_growth']), money(r['estimated_capital_growth']), signed_money(r['estimated_capital_growth'] - c['estimated_capital_growth'])],
        ['Dividend income received', money(c['dividends_generated']), money(r['dividends_generated']), signed_money(r['dividends_generated'] - c['dividends_generated'])],
        ['Annual dividend income at horizon', money(c['annual_dividend_income']), money(r['annual_dividend_income']), signed_money(r['annual_dividend_income'] - c['annual_dividend_income'])]]))
    parts.append(f'Exposure and concentration at {chosen[-1]} years:')
    parts.append(md_table(('Measure', 'Current strategy', 'Recommended strategy', 'Difference'), exposure_rows(block, chosen[-1])))
    return '\n\n'.join(parts)


def ledger_selection_markdown(package, scenario, horizons, variant_horizon):
    """Interactive counterpart of ledger_markdown for one scenario."""
    block = (((package or {}).get('long_term_projections') or {}).get('scenarios') or {}).get(scenario)
    if not block:
        return 'Unavailable.'
    flows, outcomes = ledger_rows(block, set(horizons) if horizons else None)
    parts = []
    note = employer_basis_note(package)
    if note:
        parts.append(note)
    parts += ['Funding and growth', md_table(FLOW_HEADERS, flows), 'Outcomes', md_table(OUTCOME_HEADERS, outcomes)]
    variants = variant_rows(block, variant_horizon)
    if variants:
        parts += [f'Calculation variants at {variant_horizon} years', md_table(VARIANT_HEADERS, variants)]
    return '\n\n'.join(parts)
