"""Readable views of the Strategy Lab report (v2.3.6): Markdown for the page and exports, ECharts options for the UI.

Display only: every number was calculated by ``strategy_lab`` / ``strategy_stress``; nothing here recalculates or estimates.
Keys may be integers (fresh) or strings (after a JSON round trip), so every lookup goes through ``hz``.
v2.3.8: strategies are discovered from the report (``strategy_keys``), named from it (``strategy_name``) and can be limited for display (``subset_view``);
the new sections live in ``lab_comparison_presentation``.
"""
from __future__ import annotations

import json
import re

import lab_selection as SEL
import lab_snapshot as SNAP
from portfolio_strategy_presentation import md_table, money, pct, signed_money, signed_pct

SCENARIO_ORDER = ('Conservative', 'Moderate', 'Optimistic')
METHOD_LABELS = {'uniform': 'Uniform assumptions', 'evidence_based': 'Evidence-based', 'user': 'User-configured', 'equal_total_return': 'Equal-total-return diagnostic (not a projection)'}
STRATEGY_NAMES = {'A': 'Current contributions', 'B': 'AI-recommended', 'C': 'User-defined alternative'}
STRATEGY_STYLES = {'A': dict(type='solid', symbol='circle'), 'B': dict(type='dashed', symbol='rect'), 'C': dict(type='dotted', symbol='triangle'),
                   'D': dict(type='solid', symbol='diamond'), 'E': dict(type='dashed', symbol='pin'), 'F': dict(type='dotted', symbol='arrow')}
LINE_TYPES = ('solid', 'dashed', 'dotted')
SYMBOLS = ('circle', 'rect', 'triangle', 'diamond', 'pin', 'arrow', 'roundRect')


def strategy_keys(report):
    """Strategy keys of the calculated report in display order (A, B, C, then the named strategies D..Z)."""
    found = ((((report or {}).get('lab') or {}).get('strategies')) or {})
    return [k for k in sorted(found)]


def strategy_style(key):
    """Line type and marker for a strategy; every strategy gets a distinct pairing so charts do not rely on colour alone."""
    if key in STRATEGY_STYLES:
        return STRATEGY_STYLES[key]
    index = max(ord(str(key)[:1] or 'A') - ord('A'), 0)
    return dict(type=LINE_TYPES[index % 3], symbol=SYMBOLS[index % len(SYMBOLS)])
LEGEND = (('Verified financial information', 'Prices, holdings, dividends and settings the application records or retrieved from a provider.'),
          ('Historical evidence', 'Observed past price or distribution history; never treated as an expectation.'),
          ('Application calculation', 'Arithmetic performed locally by the application.'),
          ('User-defined assumption', 'A value you entered; labelled with your name for it.'),
          ('AI interpretation', 'Model output from an earlier request; never evidence.'),
          ('Hypothetical projection', 'A what-if under stated assumptions; not a forecast.'),
          ('Unavailable information', 'Not supplied or not verifiable; shown as unavailable, never as zero.'))
METRICS = {
    'ending_portfolio_value': ('Ending portfolio value', money), 'inflation_adjusted_value': ('Inflation-adjusted value', money),
    'annual_dividend_income': ('Annual dividend income', money), 'monthly_dividend_income': ('Monthly dividend income', money),
    'real_annual_dividend_income': ('Annual income, purchasing-power terms', money), 'real_monthly_dividend_income': ('Monthly income, purchasing-power terms', money),
    'total_employee_contributions': ('Total employee contributions', money), 'estimated_capital_growth': ('Capital appreciation', money),
    'dividends_generated': ('Distributions generated', money), 'dividends_reinvested': ('Reinvested distributions', money),
    'dividends_retained_cash': ('Retained cash distributions', money), 'dividends_withdrawn': ('Withdrawn distributions', money),
    'total_investment_return_excluding_deposits': ('Total investment return excluding deposits', money), 'estimated_espp_discount_benefit': ('ESPP discount benefit', money),
    'portfolio_yield_pct': ('Portfolio yield', pct), 'yield_on_cost_pct': ('Yield on cost', pct),
    'dividend_growth_excluding_new_contributions_pct': ('Dividend growth excluding new contributions', signed_pct),
    'top_holding_pct': ('Largest holding (share of market value)', pct), 'top3_value_pct': ('Top-three holdings (share of market value)', pct),
    'top_income_holding_pct': ('Largest income source (share of annual income)', pct), 'top_sector_pct': ('Largest sector (share of market value)', pct),
    'top3_income_pct': ('Top-three income sources (share of annual income)', pct),
    'employer_exposure_pct': ('Employer-stock exposure', pct), 'sector_unresolved_pct': ('Unresolved fund exposure', pct),
    'real_estate_direct_pct': ('Direct real-estate holdings', pct), 'real_estate_underlying_pct': ('Real estate inside funds (look-through)', pct)}
PATH_METRICS = {'ending_portfolio_value': 'ending_portfolio_value', 'inflation_adjusted_value': 'inflation_adjusted_value', 'annual_dividend_income': 'annual_dividend_income'}


def hz(mapping, key):
    if not isinstance(mapping, dict):
        return None
    return mapping.get(key) if key in mapping else mapping.get(str(key)) if str(key) in mapping else mapping.get(int(key)) if str(key).isdigit() and int(key) in mapping else None


def hkeys(mapping):
    return sorted(int(k) for k in (mapping or {}))


def available_methods(report):
    methods = ((report or {}).get('lab') or {}).get('methods') or {}
    return [m for m in ('uniform', 'evidence_based', 'user', 'equal_total_return') if (methods.get(m) or {}).get('status') == 'Calculated']


def scenarios_for(report, method):
    block = ((((report or {}).get('lab') or {}).get('methods') or {}).get(method) or {}).get('scenarios') or {}
    return [n for n in SCENARIO_ORDER if n in block] + [n for n in block if n not in SCENARIO_ORDER]


def runs(report, method, scenario):
    return (((((report or {}).get('lab') or {}).get('methods') or {}).get(method) or {}).get('scenarios') or {}).get(scenario) or {}


def strategy_labels(report):
    return {k: v['label'] for k, v in (((report or {}).get('lab') or {}).get('strategies') or {}).items()}


def _fmt(metric, value):
    return METRICS[metric][1](value) if value is not None else 'Unavailable'


# ----------------------------------------------------------------------------------------------------------------------
# Methodology
# ----------------------------------------------------------------------------------------------------------------------
def methodology_markdown(report=None):
    lab = (report or {}).get('lab') or {}
    evidence = ((lab.get('methods') or {}).get('evidence_based') or {})
    coverage = evidence.get('evidence_coverage') or {}
    lines = ['### How these projections work', '',
             'Every figure here is a **hypothetical projection**, not a forecast. Each security is tracked separately: its value changes with **price growth**, '
             'and it pays a **distribution per share** that changes with **distribution growth**. Distributions are paid in addition to price change, so total return = price change + distributions and nothing is counted twice. '
             'Deposits (26 biweekly) and distributions are applied at the end of each pay period; ESPP payroll accumulates and buys employer stock at the discount on each purchase date.', '',
             '**Three methods**',
             '- **Uniform assumptions** (the v2.3.5 method, kept for comparison): every security receives the scenario\'s price and distribution growth. A higher starting yield is therefore a built-in advantage.',
             '- **Evidence-based**: a security\'s own retrieved price and distribution history may move its assumptions by a weight of years/20 (at most 50%) of the way from the scenario value, and never when history is missing (the scenario value is kept and labelled "uniform fallback"). '
             'The 50% ceiling and the years/20 weight are **application modelling assumptions** (a credibility-weighting heuristic), not a documented financial standard; the sensitivity table shows 0-100% weightings. '
             'A distribution reduction in the last three complete years sets the history-implied growth to 0% before weighting (an application assumption, not a prediction of permanent zero growth). '
             'Distribution growth from history is not used for bond, floating-rate and covered-call funds, whose payouts follow rates or option premiums. Historical performance is not treated as expected performance.',
             '- **User-configured**: your own per-security price growth, distribution growth or total return. A total return is converted to price growth by subtracting the starting yield so distributions are not counted twice.',
             '- **Equal-total-return diagnostic** (not a projection method): every security earns the same effective total return, isolating how much of a difference between strategies is only the yield advantage of uniform growth.', '']
    if lab:
        if coverage:
            lines.append('**Evidence coverage:** %d of %d securities have verified history.' % (coverage.get('securities_with_security_specific_assumptions', 0), coverage.get('securities', 0)))
        if evidence.get('note'):
            lines.append(evidence['note'])
        lines.append('')
    lines += ['**What is not modelled:** taxes, fees, transaction costs (unless you enter them in the ESPP options), ESPP sale eligibility and trading windows, future fund sector weights (assumed equal to the current provider weights), individual-security overlap between funds (unavailable), and the probability of any scenario.', '',
              '**Reading the labels**', md_table(('Label', 'Meaning'), LEGEND)]
    return '\n'.join(lines)


def assumptions_markdown(report, method, scenario):
    block = runs(report, method, scenario)
    ledger = block.get('assumptions') or {}
    if not ledger:
        return 'Unavailable.'
    rows = []
    for ticker, a in sorted(ledger.items()):
        p, d = a['basis']['price_growth'], a['basis']['dividend_growth']
        def describe(entry, value):
            text = '%s (%s)' % (signed_pct(value * 100), entry['method'])
            if entry.get('observed') is not None:
                if entry.get('weight') is None:      # observation only: the history is shown but NOT used for this assumption
                    text += '; historical observation %s (shown, not used), %s' % (signed_pct(entry['observed'] * 100), entry.get('freshness') or 'freshness unknown')
                else:
                    text += '; observed %s over %.1f years, weight %.0f%%, %s' % (signed_pct(entry['observed'] * 100), entry.get('period_years') or 0, entry['weight'] * 100, entry.get('freshness') or 'freshness unknown')
            if entry.get('note'):
                text += '; ' + entry['note']
            return text
        events = '; '.join('%s %s%%' % (e['type'].replace('_', ' '), round(e.get('pct', 0) * 100)) for e in a.get('events', [])) or 'none'
        rows.append([ticker, a['kind'].replace('_', ' '), describe(p, a['price_growth']), describe(d, a['dividend_growth']), events])
    table = md_table(('Security', 'Application classification', 'Price growth', 'Distribution growth', 'Events'), rows)
    warned = [(t, w) for t, a in sorted(ledger.items()) for w in (a.get('warnings') or [])]
    if not warned:
        return table
    return '\n'.join([table, '', '**Warnings for this assumption set (%d)**' % len(warned), *['- **%s:** %s' % (t, w) for t, w in warned]])


def warnings_summary(report, method, scenario):
    """One visible line counting the assumption warnings and unavailable-evidence fallbacks of a method and scenario (the detail is in the ledger)."""
    ledger = runs(report, method, scenario).get('assumptions') or {}
    warned = sorted({t for t, a in ledger.items() if a.get('warnings')})
    fallback = sorted({t for t, a in ledger.items() if any((b or {}).get('uniform_fallback') for b in (a.get('basis') or {}).values())}) if method == 'evidence_based' else []
    parts = []
    if warned:
        parts.append('%d security assumption warning(s): %s' % (len(warned), ', '.join(warned)))
    if fallback:
        parts.append('evidence unavailable for some assumptions (scenario value used): %s' % ', '.join(fallback))
    return ('Warnings: ' + '; '.join(parts) + '. See the assumption ledger.') if parts else ''


# ----------------------------------------------------------------------------------------------------------------------
# Selection labels and readable names (v2.3.7)
# ----------------------------------------------------------------------------------------------------------------------
def selection_of(report):
    """The selection (method, scenario, distribution treatment) the selection-dependent sections of ``report`` were calculated for."""
    return (report or {}).get('selection') or {}


def selection_line(report, section=None):
    """One plain line naming the active methodology and scenario; placed above every major calculation section."""
    sel = selection_of(report)
    if not sel:
        return ''
    text = 'Methodology: **%s**. Scenario: **%s**. Distributions: **%s**.' % (METHOD_LABELS.get(sel.get('method'), sel.get('method')), sel.get('scenario'),
                                                                    SEL.TREATMENT_LABELS.get(sel.get('treatment') or 'reinvest', '').lower())
    if sel.get('method') == 'equal_total_return':
        text += ' **Diagnostic comparison, not a projection.**'
    if sel.get('evidence_policy_default') is False:
        policy = sel.get('evidence_policy') or {}
        text += ' **Non-default evidence policy (saved lab setting): historical weight %s, distribution-cut rule %s.**' % (
            'fixed at %.0f%%' % (policy['history_weight'] * 100) if policy.get('history_weight') is not None else 'default rule', policy.get('cut_policy'))
    if sel.get('fallback_reason'):
        text += ' **%s**' % sel['fallback_reason']
    if section:
        text += ' (%s)' % section
    return text


def snapshot_line(view):
    """The calculation the page shows (and its exports carry): when it was calculated and its fingerprint."""
    d = SNAP.describe(view)
    return 'Calculation snapshot: calculated %s UTC; calculation fingerprint `%s` (it identifies this selection on these inputs; the input fingerprint is in the exports). Exports of this selection use the inputs captured with this calculation.' % ((d['calculated_at'] or 'unknown').replace('T', ' ').rstrip('Z'), d['calculation_fingerprint'])


def strategy_name(key, report=None):
    """Readable name of a strategy key for tables and rankings: the calculated report's own short name first, then the built-in A/B/C names."""
    found = (((((report or {}).get('lab') or {}).get('strategies')) or {}).get(key) or {})
    return found.get('short') or STRATEGY_NAMES.get(key, key)


def ranking_text(ranking, report=None):
    """'ACB' (or ['A','C','B']) as 'Current contributions > User-defined alternative > AI-recommended'."""
    keys = list(ranking or '')
    return ' > '.join(strategy_name(k, report) for k in keys) if keys else ''


def top_sector_text(row, digits=2):
    """'Real Estate 35.81%' - the sector name always accompanies its percentage; flags a ranking that unknown exposure could change."""
    if not row or row.get('top_sector_pct') is None:
        return 'Unavailable'
    text = '%s %s' % (row.get('top_sector') or 'Unnamed sector', pct(row['top_sector_pct'], digits))
    if row.get('top_sector_ranking_uncertain'):
        text += ' (ranking not certain: %s of exposure has no known sector)' % pct(row.get('sector_unknown_pct') or 0.0, 1)
    return text


# ----------------------------------------------------------------------------------------------------------------------
# Strategy comparison
# ----------------------------------------------------------------------------------------------------------------------
TABLE_METRICS = ('ending_portfolio_value', 'inflation_adjusted_value', 'annual_dividend_income', 'monthly_dividend_income', 'real_monthly_dividend_income',
                 'total_employee_contributions', 'estimated_espp_discount_benefit', 'estimated_capital_growth', 'dividends_generated', 'dividends_reinvested',
                 'dividends_retained_cash', 'dividends_withdrawn', 'total_investment_return_excluding_deposits', 'portfolio_yield_pct', 'yield_on_cost_pct',
                 'dividend_growth_excluding_new_contributions_pct', 'top_holding_pct', 'top3_value_pct', 'top_income_holding_pct', 'top3_income_pct', 'top_sector_pct', 'employer_exposure_pct', 'sector_unresolved_pct', 'real_estate_direct_pct', 'real_estate_underlying_pct')


def comparison_markdown(report, method, scenario, horizons=None, detail=True):
    block = runs(report, method, scenario)
    strategies = block.get('strategies') or {}
    if not strategies:
        return 'Unavailable.'
    labels = strategy_labels(report)
    keys = [k for k in strategy_keys(report) if k in strategies]
    chosen = [h for h in hkeys(strategies[keys[0]]) if not horizons or h in horizons]
    scenario_values = block.get('scenario') or {}
    parts = ['Assumption set: **%s**, scenario **%s** (price growth %s, distribution growth %s, inflation %s, distributions %s). Identical for every strategy. Hypothetical.' % (
        METHOD_LABELS.get(method, method), scenario, pct((scenario_values.get('capital_appreciation') or 0) * 100), pct((scenario_values.get('dividend_growth') or 0) * 100),
        pct((scenario_values.get('inflation') or 0) * 100), 'reinvested' if scenario_values.get('reinvest_dividends', True) else 'not reinvested')]
    if method == 'evidence_based':
        cov = ((((report or {}).get('lab') or {}).get('methods') or {}).get('evidence_based') or {}).get('evidence_coverage') or {}
        if not cov.get('securities_with_security_specific_assumptions'):
            parts.append('**Uniform fallback: no stored history, so this evidence-based view is identical to the uniform projection.**')
        elif cov.get('securities_with_security_specific_assumptions') < cov.get('securities', 0):
            parts.append('**Partly uniform fallback:** securities without stored history keep the uniform scenario values (see the assumption ledger).')
    metrics = TABLE_METRICS if detail else TABLE_METRICS[:5]
    for h in chosen:
        rows = []
        for metric in metrics:
            values = [(hz(strategies[k], h) or {}).get(metric) for k in keys]
            if metric == 'top_sector_pct':       # v2.3.7: the sector name always accompanies its percentage
                rows.append([METRICS[metric][0]] + [top_sector_text(hz(strategies[k], h)) for k in keys])
                continue
            if all(v is None for v in values) and metric not in ('dividends_withdrawn',):
                rows.append([METRICS[metric][0]] + ['Unavailable'] * len(keys))
                continue
            rows.append([METRICS[metric][0]] + [_fmt(metric, v) for v in values])
        top = [', '.join('%s %.0f%%' % (s['ticker'], s['share_pct']) for s in (hz(strategies[k], h) or {}).get('top_income_sources', [])) or 'Unavailable' for k in keys]
        rows.append(['Top three income sources (each as share of annual income)'] + top)
        topv = [', '.join('%s %.0f%%' % (s['ticker'], s['share_pct']) for s in (hz(strategies[k], h) or {}).get('top3_value_holdings', [])) or 'Unavailable' for k in keys]
        rows.append(['Top three holdings (each as share of market value)'] + topv)
        miles = []
        for k in keys:
            m = (hz(strategies[k], h) or {}).get('income_milestones_years') or {}
            miles.append('; '.join('$%s/yr: %s' % ('{:,}'.format(int(t)), 'reached' if v == 0 else '%.1f yr' % v if v else 'not reached') for t, v in sorted(m.items(), key=lambda kv: int(kv[0]))) or 'Unavailable')
        rows.append(['Annual-income milestones (years from today)'] + miles)
        parts += ['', '#### After %d years' % h, md_table(['Metric'] + [labels[k] for k in keys], rows)]
    return '\n'.join(parts)


def sector_markdown(report, method, scenario, horizon):
    block = runs(report, method, scenario)
    strategies = block.get('strategies') or {}
    keys = [k for k in strategy_keys(report) if k in strategies]
    if not keys or not hz(strategies[keys[0]], horizon):
        return 'Unavailable.'
    labels = strategy_labels(report)
    sectors = sorted({s for k in keys for s in (hz(strategies[k], horizon) or {}).get('sector_exposure_pct', {})})
    rows = [[s] + [pct((hz(strategies[k], horizon)['sector_exposure_pct'] or {}).get(s, 0.0)) for k in keys] for s in sectors]
    assets = sorted({s for k in keys for s in (hz(strategies[k], horizon) or {}).get('asset_allocation_pct', {})})
    arows = [[s] + [pct((hz(strategies[k], horizon)['asset_allocation_pct'] or {}).get(s, 0.0)) for k in keys] for s in assets]
    reconciled = all(abs((hz(strategies[k], horizon) or {}).get('sector_reconciliation_error') or 0) < 1e-4 for k in keys)
    seen, issues = set(), []
    for k in keys:
        for i in (hz(strategies[k], horizon) or {}).get('sector_data_issues') or []:
            if (i['ticker'], i['status']) not in seen:
                seen.add((i['ticker'], i['status']))
                issues.append(i)
    return '\n'.join(['Economic sector exposure (direct holdings plus fund look-through; employer stock counts in its own economic sector and is reported separately below). Unresolved fund exposure and cash stay visible. %s' % (
        'Every column reconciles to portfolio value.' if reconciled else 'Reconciliation difference present: see diagnostics.'),
        md_table(['Sector'] + [labels[k] for k in keys], rows), '',
        'Largest sector (combined direct and fund look-through): ' + '; '.join('%s %s' % (labels[k], top_sector_text(hz(strategies[k], horizon))) for k in keys),
        'Real estate: ' + '; '.join('%s direct %s, inside funds %s, combined %s' % (labels[k], pct((hz(strategies[k], horizon) or {}).get('real_estate_direct_pct')), pct((hz(strategies[k], horizon) or {}).get('real_estate_underlying_pct')),
                                  pct(((hz(strategies[k], horizon) or {}).get('real_estate_direct_pct') or 0) + ((hz(strategies[k], horizon) or {}).get('real_estate_underlying_pct') or 0))) for k in keys),
        '', 'Asset classification (separate from sector):', md_table(['Asset class'] + [labels[k] for k in keys], arows),
        *(['', '**Sector data notes:** ' + '; '.join('%s: %s (%s)' % (i['ticker'], 'provider weights unusable, whole fund kept as unresolved exposure' if i['status'] == 'invalid' else 'provider rounding scaled to 100%', i['reason']) for i in issues)] if issues else []),
        '', 'Employer-stock exposure: ' + '; '.join('%s %s' % (labels[k], pct((hz(strategies[k], horizon) or {}).get('employer_exposure_pct'))) for k in keys),
        'Sector exposure is not individual-security overlap, which remains unavailable. Future fund sector weights are assumed equal to the current provider weights.'])


def lab_chart_options(report, method, scenario, metric, horizons=None):
    """ECharts options (static, no callbacks).  Path metrics are drawn year by year, every other metric by horizon."""
    block = runs(report, method, scenario)
    strategies = block.get('strategies') or {}
    if not strategies or metric not in METRICS:
        return None
    labels = strategy_labels(report)
    keys = [k for k in strategy_keys(report) if k in strategies]
    series, xs = [], []
    if metric in PATH_METRICS:
        longest = max(hkeys(strategies[keys[0]]))
        for k in keys:
            path = (hz(strategies[k], longest) or {}).get('path') or []
            xs = [p['years'] for p in path]
            series.append(dict(name=labels[k], type='line', data=[round(p[PATH_METRICS[metric]], 2) for p in path], symbol=strategy_style(k)['symbol'], symbolSize=7,
                               lineStyle={'type': strategy_style(k)['type'], 'width': 2}))
        axis = [f'{x} yr' for x in xs]
    else:
        xs = [h for h in hkeys(strategies[keys[0]]) if not horizons or h in horizons]
        for k in keys:
            series.append(dict(name=labels[k], type='line', data=[None if (hz(strategies[k], h) or {}).get(metric) is None else round(hz(strategies[k], h)[metric], 2) for h in xs],
                               symbol=strategy_style(k)['symbol'], symbolSize=8, lineStyle={'type': strategy_style(k)['type'], 'width': 2}))
        axis = [f'{x} yr' for x in xs]
    if not xs:
        return None
    return dict(tooltip={'trigger': 'axis'}, legend={'data': [s['name'] for s in series], 'top': 0, 'type': 'scroll'},
                grid={'left': 12, 'right': 16, 'top': 44, 'bottom': 28, 'containLabel': True}, xAxis={'type': 'category', 'data': axis, 'name': 'Years'},
                yAxis={'type': 'value', 'name': METRICS[metric][0]}, series=series, aria={'enabled': True})


def gap_markdown(report, horizon, banner=True):
    gap = hz((report or {}).get('gap'), horizon)
    if not gap:
        return 'Unavailable (needs a saved AI recommendation to compare against).'
    sel = selection_of(report)
    parts = ([selection_line(report), ''] if banner else []) + ['The table removes one driver at a time from the **%s** comparison of "%s" against "%s" at %d years (%s scenario). Drivers interact, so shares are not additive.' % (
        METHOD_LABELS.get(gap.get('method') or sel.get('method') or 'uniform', 'uniform assumptions').lower(), gap['label_a'], gap['label_b'], horizon, sel.get('scenario') or 'Moderate'),
             md_table(('Counterfactual', 'Value A', 'Value B', 'Value gap', 'Share of the gap removed', 'Income gap'),
                      [[r['name'], money(r['value_a']), money(r['value_b']), money(r['value_gap']),
                        'baseline' if r['kind'] == 'baseline' else signed_pct(r['share_of_baseline_gap_removed_pct'], 0) if r['share_of_baseline_gap_removed_pct'] is not None else 'n/a', money(r['income_gap'])] for r in gap['rows']]),
             '', 'Build-up of the gap (each step adds one assumption):',
             md_table(('Step', 'Cumulative value gap', 'Added by this step'), [[w['step'], money(w['cumulative_value_gap']), signed_money(w['added_by_step'])] for w in gap['waterfall']]),
             '', 'Where the gap comes from, by security (exact: extra dollars to each security times its modelled value per $1 biweekly; the column sums to the gap):',
             md_table(('Security', 'Type', 'Starting yield', 'Strategy A $/biweekly', 'Strategy B $/biweekly', 'Value of $1 biweekly', 'Contribution to gap'),
                      [[r['ticker'], (r['kind'] or '').replace('_', ' '), pct(r['starting_yield_pct']), money(r['amount_a']), money(r['amount_b']), money(r['value_per_biweekly_dollar']), signed_money(r['value_gap_contribution'])]
                       for r in sorted(gap['ticker_attribution'], key=lambda r: -abs(r['value_gap_contribution']))]), gap['note']]
    return '\n'.join(parts)


# ----------------------------------------------------------------------------------------------------------------------
# Stress tests
# ----------------------------------------------------------------------------------------------------------------------
def recovery_text(rec):
    """One recovery measure as plain words.  'Recovered' always means back AND staying there; a brief touch is described, not counted."""
    if not rec:
        return 'n/a'
    status = rec.get('status') or ''
    if status.startswith('Favorable'):
        return 'Favorable: ended %s above the unstressed baseline' % pct(rec.get('ended_above_baseline_pct'), 1)
    if status == 'Recovered':
        return 'Recovered after %.1f yr%s' % (rec['recovered_after_years'], ' (fell below after %.1f yr)' % rec['fell_below_after_years'] if rec.get('fell_below_after_years') else '')
    if status == 'Not recovered within the modelled horizon':
        text = 'Not recovered'
        if rec.get('temporary_touch_years') is not None:
            text += ' (touched at %.1f yr, below again from %.1f yr)' % (rec['temporary_touch_years'], rec['below_again_after_years'] or rec['temporary_touch_years'])
        return text
    return status


RECOVERY_DEFINITIONS = ('Recovery measures (kept separate): **Unstressed baseline** compares the stressed path with the same strategy without the stress and counts as recovered only if it gets back AND stays at or above the baseline; '
                        'a brief crossing is shown as "touched", not recovered. **Pre-shock value including deposits** is the portfolio\'s own value just before the stress, in nominal dollars, so continuing employee deposits help it back. '
                        '**Pre-shock value excluding deposits** subtracts the deposits made since, so it measures investment recovery only. **Pre-shock income** is the portfolio\'s own annual income just before the stress; '
                        'new contributions and reinvested distributions help it back even when income stays well below the unstressed baseline.')


def stress_markdown(report, strategy='A', horizon=10, groups=None, banner=True):
    block = ((report or {}).get('stress') or {}).get(strategy)
    if not block:
        return 'Unavailable.'
    scenario = (report.get('stress_scenario') or {})
    label = strategy_labels(report).get(strategy, strategy)
    base = hz(block['baseline'], horizon)
    rows = []
    for r in block['stresses']:
        if groups and r['group'] not in groups:
            continue
        if r['status'] != 'Calculated':
            rows.append([r['label'], '', 'Not calculated', '', '', '', '', '', r['support']])
            continue
        i = hz(r['impact'], horizon)
        recovery = recovery_text(r['value_recovery'])
        im = r.get('immediate') or {}
        immediate = '%s value / %s income' % (signed_pct(im.get('value_change_pct_first_period'), 1), signed_pct(im.get('income_change_pct_first_period'), 1)) if im else 'n/a'
        rows.append([r['label'], immediate, money(i['ending_value']), signed_pct(i['value_change_pct'], 1), money(i['annual_income']), signed_pct(i['income_change_pct'], 1),
                     '%s (was %s)' % (pct(i['portfolio_yield_pct']), pct(i['baseline_portfolio_yield_pct'])), recovery, r['support']])
    recovery_rows = [[r['label'], recovery_text(r['value_recovery']), recovery_text(r['income_recovery']), recovery_text((r.get('recovery') or {}).get('pre_shock_value_including_deposits')),
                      recovery_text((r.get('recovery') or {}).get('pre_shock_value_excluding_deposits')), recovery_text((r.get('recovery') or {}).get('pre_shock_income'))]
                     for r in block['stresses'] if r['status'] == 'Calculated' and (not groups or r['group'] in groups)]
    explained = [r for r in block['stresses'] if r.get('explanation') and (not groups or r['group'] in groups)]
    check = (report.get('consistency') or {})
    mismatch = [r for r in check.get('rows') or [] if r.get('strategy') == strategy and r.get('status') != 'match']
    return '\n'.join(([selection_line(report), ''] if banner else []) + [
        'Strategy: **%s**. Assumption set: %s, %s scenario, %s. Unstressed baseline after %d years: value %s, annual income %s. This baseline %s. Every case below is a hypothetical stress with **no probability assigned**; none is a forecast.' % (
        label, METHOD_LABELS.get(scenario.get('method'), scenario.get('method')), scenario.get('name'), SEL.TREATMENT_LABELS.get(scenario.get('treatment') or 'reinvest', '').lower(), horizon,
        money(base['ending_portfolio_value']), money(base['annual_dividend_income']),
        'matches the main strategy comparison for the same strategy, method, scenario, horizon and distribution treatment' if check.get('ok') and not mismatch else
        'could not be matched to the main comparison (%s)' % ('; '.join('%s years: %s' % (r['horizon'], r['status']) for r in mismatch) or 'not checked')),
        md_table(('Scenario', 'Immediate effect (first period of the stress)', 'Value at horizon', 'Value change', 'Annual income', 'Income change', 'Portfolio yield', 'Value vs unstressed baseline', 'Support'), rows),
        '', '**Recovery detail** (%s)' % ('definitions below'),
        md_table(('Scenario', 'Value vs unstressed baseline', 'Dividend income vs unstressed baseline', 'Back to pre-shock value (incl. new deposits)', 'Back to pre-shock value (excl. deposits)', 'Back to pre-shock income'), recovery_rows),
        RECOVERY_DEFINITIONS, '',
        'Timing: each stress starts at the year shown in its configuration (default year 1); distribution cuts without a stated end are PERMANENT (no recovery), price declines recover over the stated years, and price declines and distribution cuts are modelled independently unless a scenario says it links them.',
        *['', *{('Note: ' + r['explanation']) for r in explained}]])


def stress_chart_options(report, strategy='A', horizon=10, metric='value', groups=None):
    block = ((report or {}).get('stress') or {}).get(strategy)
    if not block:
        return None
    rows = [r for r in block['stresses'] if r['status'] == 'Calculated' and (not groups or r['group'] in groups)]
    if not rows:
        return None
    key = 'value_change_pct' if metric == 'value' else 'income_change_pct'
    rows = sorted(rows, key=lambda r: hz(r['impact'], horizon)[key] or 0)[:18]
    return dict(tooltip={'trigger': 'axis', 'axisPointer': {'type': 'shadow'}}, grid={'left': 12, 'right': 24, 'top': 16, 'bottom': 24, 'containLabel': True},
                xAxis={'type': 'value', 'name': ('Value' if metric == 'value' else 'Annual income') + ' change after %d yr (%%)' % horizon},
                yAxis={'type': 'category', 'inverse': True, 'data': [r['label'][:48] for r in rows], 'axisLabel': {'width': 150, 'overflow': 'truncate'}},
                series=[dict(type='bar', data=[round(hz(r['impact'], horizon)[key] or 0, 2) for r in rows], name='Change vs unstressed baseline')], aria={'enabled': True})


# ----------------------------------------------------------------------------------------------------------------------
# ESPP, sustainability, interpretation
# ----------------------------------------------------------------------------------------------------------------------
def espp_lens_options(report):
    """{lens key: label} for the ESPP comparison: the selected projection method first, then the equal-total-return diagnostic (labelled as one)."""
    espp = (report or {}).get('espp') or {}
    selected = espp.get('selected_lens') or 'uniform'
    out = {selected: METHOD_LABELS.get(selected, selected) + (' (selected projection method)' if selected != 'equal_total_return' else '')}
    if 'equal_total_return' in espp and selected != 'equal_total_return':
        out['equal_total_return'] = METHOD_LABELS['equal_total_return']
    return out


def espp_markdown(report, lens=None, horizon=10, banner=True, strategy='A'):
    """The ESPP comparison of one strategy (v2.3.8: any strategy; the default keeps the v2.3.7 output for strategy A)."""
    espp = ((report or {}).get('espp_by_strategy') or {}).get(strategy) or ((report or {}).get('espp') if strategy == 'A' else None)
    lens = lens if lens in (espp or {}) else (espp or {}).get('selected_lens') or 'uniform'
    block = (espp or {}).get(lens)
    if not isinstance(block, dict) or not block:
        return 'No active ESPP stream to compare.'
    rows = []
    for r in block['rows']:
        h = hz(r['horizons'], horizon)
        d = hz(r['difference_vs_retain_all'], horizon)
        w = hz(r.get('wealth') or {}, horizon) or {}
        rows.append([r['label'], money(w.get('total_wealth', h['ending_portfolio_value'])), signed_money(d.get('total_wealth', d['ending_value'])), money(w.get('employee_deposits')), money(w.get('net_gain_after_deposits')),
                     r.get('funding', ''), money(h['annual_dividend_income']), signed_money(d['annual_income']),
                     money(h['espp_employee_contributions']), money(h['estimated_espp_discount_benefit']), money(h['estimated_capital_growth']), money(h['dividends_generated']),
                     money(h['espp_sale_proceeds_gross']), money(h['espp_sale_cash_retained']), money(h['espp_sale_proceeds_reinvested']), pct(h['employer_exposure_pct'])])
    return '\n'.join(([selection_line(report), ''] if banner else []) + ['Lens: **%s**. Strategy: %s. After %d years. Hypothetical.%s' % (
        METHOD_LABELS.get(lens, lens), 'current saved contributions' if strategy == 'A' else strategy_labels(report).get(strategy, strategy), horizon, ' Diagnostic comparison with a different methodology than the selected one; it is not a projection.' if lens == 'equal_total_return' and (espp or {}).get('selected_lens') != 'equal_total_return' else ''),
                      md_table(('ESPP strategy', 'Total wealth (investments plus cash)', 'vs retain all', 'Employee deposits (all)', 'Gain after deposits', 'Funding', 'Annual income', 'vs retain all', 'ESPP payroll', 'Discount benefit', 'Capital appreciation',
                                'Distributions', 'Sale proceeds', 'Proceeds held as cash', 'Proceeds reinvested', 'Employer exposure'), rows),
                      '', espp['lens_note'], block['not_modelled'], block.get('reading_note', '')])


def sustainability_markdown(report):
    review = (report or {}).get('sustainability')
    if not review:
        return 'Unavailable.'
    labels = {'unfavorable': 'Unfavorable', 'caution': 'Caution', 'favorable': 'Favorable', 'informational': 'Informational', 'not_applicable': 'Not applicable', 'unavailable': 'Unavailable'}
    rows = []
    for r in review['rows']:
        counts = {}
        for i in r['indicators']:
            counts[i['status']] = counts.get(i['status'], 0) + 1
        rows.append([r['ticker'], r['kind'].replace('_', ' '), pct(r['yield_pct']), pct(r['income_share_pct'], 1), r['summary'],
                     ', '.join('%d %s' % (counts[s], labels[s].lower()) for s in labels if counts.get(s))])
    detail = []
    for r in review['rows']:
        detail += ['', '**%s** (%s): %s' % (r['ticker'], r['kind'].replace('_', ' '), r['method']),
                   md_table(('Indicator', 'Status', 'Value', 'Detail'), [[i['name'], labels[i['status']], '' if i['value'] is None else '%.3g' % i['value'], i['detail'] or ''] for i in r['indicators']])]
    p = review['portfolio']
    limitation = (report or {}).get('evidence_limitation') or {}
    head, _, rest = (limitation.get('text') or '').partition(':')
    return '\n'.join((['**' + head + ':**' + rest, ''] if limitation.get('text') else []) + ['Each security type is evaluated by its own method. **Unavailable evidence is not evidence of weakness**; a summary is only "supportive" when the supplied coverage indicators say so, and none of that evidence is authenticated by the application.',
                      md_table(('Security', 'Type', 'Yield', 'Share of income', 'Evidence summary', 'Indicator counts'), rows),
                      '', 'Top three income sources: %s = %s of income%s.' % (', '.join(p['top3_tickers']), pct(p['top3_income_pct'], 0), ' (flagged: at or above %.0f%%)' % p['threshold_pct'] if p['flagged'] else ''),
                      *review['notes'], *detail])


def interpretation_markdown(report):
    statements = (report or {}).get('interpretation') or []
    if not statements:
        return ''
    return '\n'.join(['#### Application-generated interpretation', selection_line(report), '', '*Written by the application from the calculations above, after the AI response. It is not AI output, a forecast or advice.*', '', *['- ' + s for s in statements]])


# ----------------------------------------------------------------------------------------------------------------------
# AI narrative consistency
# ----------------------------------------------------------------------------------------------------------------------
_UNAVAILABLE_PROJECTION = re.compile(
    r'(?:no|not|without|lack(?:s|ed)?|unavailable|cannot)[^.\n]{0,120}allocation[- ]specific[^.\n]{0,160}'
    r'|allocation[- ]specific[^.\n]{0,160}(?:unavailable|not (?:supplied|available|calculated|provided)|is not|are not)[^.\n]{0,80}', re.I)


def contradictory_statements(texts, strategy):
    """Sentences in the (unmodified) AI text that say allocation-specific projections are unavailable while the application calculated them."""
    calculated = ((strategy or {}).get('projection') or {}).get('status') == 'Calculated' or ((strategy or {}).get('lab') or {}).get('status') == 'Calculated'
    if not calculated:
        return []
    found = []
    for text in texts:
        for match in _UNAVAILABLE_PROJECTION.finditer(text or ''):
            sentence = re.sub(r'\s+', ' ', match.group(0)).strip(' -*|')
            if sentence and sentence not in found:
                found.append(sentence[:240])
    return found


def consistency_notice(statements):
    if not statements:
        return ''
    return ('> **Application note (added by the application; the AI text above is unchanged).** The AI response says allocation-specific projections were not available to it. '
            'That was true when it answered: the recommended allocation only exists once the response is complete. The application then calculated the projections locally: see the '
            '**Current versus recommended strategy** tables and the **Strategy Lab** results, which are application calculations, not AI output.')


def _p(v, digits=1):
    return 'n/a' if v is None else '%.*f%%' % (digits, v * 100)


def evidence_summary_markdown(report):
    rows = (report or {}).get('evidence_summary') or []
    if not rows:
        return 'Unavailable.'
    table = []
    for r in rows:
        if not r.get('stored'):
            table.append([r['ticker'], 'No stored history', '', '', '', '', '', '', '; '.join(r['missing'])])
            continue
        w = r.get('windows') or {}
        def cell(years, key):
            e = w.get(str(years)) or {}
            return _p(e.get(key)) if e.get('covered') else 'not covered'
        table.append([r['ticker'], '%s to %s (%.1f yr, %s)' % (r['first_date'], r['last_date'], r['years_of_prices'] or 0, r['freshness']),
                      ' / '.join(cell(y, 'price_cagr') for y in (1, 3, 5, 10)), ' / '.join(cell(y, 'total_return_cagr') for y in (1, 3, 5, 10)),
                      '%s (%s complete yr)' % (_p(r.get('dividend_cagr')), r.get('complete_dividend_years')),
                      '%d cut(s)%s; %d payment gap(s)' % (r.get('distribution_reductions') or 0, ' ' + ', '.join('%s %s' % (d['year'], _p(d['change'])) for d in (r.get('reductions_detail') or [])) if r.get('reductions_detail') else '', len(r.get('suspensions') or [])),
                      'CV %.2f' % r['distribution_cv'] if r.get('distribution_cv') is not None else 'n/a',
                      '%s; retrieved %s' % (r['source'], str(r['retrieved_at'])[:10]),
                      '; '.join(r['missing'] + [('split/corporate action %s x%g' % (s['date'], s['ratio'])) for s in (r.get('splits') or [])]) or 'none'])
    return '\n'.join([md_table(('Security', 'Price history retrieved', 'Price growth 1/3/5/10 yr (a year)', 'Total return 1/3/5/10 yr (price + reinvested distributions)', 'Distribution growth (trend)',
                                 'Distribution reductions (>5%) and payment gaps', 'Distribution volatility', 'Source and retrieval date', 'Missing evidence / corporate actions'), table),
                      'Windows shorter than the retrieved history are computed only when the retrieved prices cover them; nothing is extrapolated or backfilled. Price growth uses the unadjusted close; total return adds distributions separately (never from adjusted close), so a distribution is counted once.'])


def sensitivity_markdown(report, scenario='Moderate', horizon=20):
    block = (report or {}).get('weight_sensitivity')
    if not block:
        return 'Not calculated: no stored security history.'
    rows = []
    for v in block['variants']:
        res = (v['results'].get(scenario) or {})
        skeys = strategy_keys(report)
        vals = {k: hz(res.get(k) or {}, horizon) for k in skeys if k in res}
        if not vals:
            continue
        by_value = ''.join(sorted(vals, key=lambda k: -vals[k]['ending_value']))
        by_income = ''.join(sorted(vals, key=lambda k: -vals[k]['annual_income']))
        rows.append([v['label']] + ['%s / %s' % (money(vals[k]['ending_value']), money(vals[k]['annual_income'])) if k in vals else '' for k in strategy_keys(report)] + [ranking_text(by_value, report), ranking_text(by_income, report)])
    return '\n'.join(['**Diagnostic comparison - evidence-based method, whatever projection method is selected.** %s' % block['label'],
        '%s scenario, after %d years. Cells show ending value / annual income. These are SENSITIVITY scenarios: they show how much the historical weighting changes the result and do not assume history will continue.' % (scenario, horizon),
        md_table(('Variant',) + tuple(strategy_name(k, report) for k in strategy_keys(report)) + ('Ranking by value (highest first)', 'Ranking by income (highest first)'), rows)])


def _variant_name(variant, block):
    """Descriptive scenario name of a distribution-sensitivity variant (generated from the variant's own parameters; older reports are reconstructed from the key)."""
    if variant.get('name'):
        return variant['name']
    key = str(variant.get('key') or '')
    if key == 'A':
        return 'Baseline'
    if key == 'B':
        return 'Constant yield sensitivity'
    if key == 'E':
        return 'No dividend reinvestment'
    match = re.search(r'(\d+)%', variant.get('label') or '')
    cut = match.group(1) if match else None
    if key.startswith('D-'):
        return '%s distribution reduced %s%%' % (key[2:], cut) if cut else '%s distribution reduced' % key[2:]
    return 'High-yield distributions reduced %s%%' % cut if cut else variant.get('label') or key


def distribution_sensitivity_rows(report, horizon=20):
    """Structured rows (scenario name, strategy name, metrics) for the table and the CSV; the variant key and strategy id are kept alongside for compatibility."""
    block = (report or {}).get('distribution_sensitivity') or {}
    out = []
    for v in block.get('variants') or []:
        for k in strategy_keys(report):
            r = (v['results'].get(k) or {}).get(horizon) or (v['results'].get(k) or {}).get(str(horizon))
            if r:
                out.append(dict(variant_key=v['key'], scenario=_variant_name(v, block), strategy_key=k, strategy=strategy_name(k, report), metrics=r))
    return out


def distribution_sensitivity_markdown(report, horizon=20, banner=True):
    block = (report or {}).get('distribution_sensitivity')
    if not block:
        return 'Not calculated: no stored security history.'
    method = block.get('method') or 'evidence_based'
    rows, ranks = [], []
    for item in distribution_sensitivity_rows(report, horizon):
        r = item['metrics']
        rows.append([item['scenario'], item['strategy'], money(r['invested_value']), money(r['retained_cash']), money(r['total_wealth']), money(r['annual_income']), money(r['monthly_income']),
                     pct(r['yield_on_invested_pct']), '%s %s' % (r['top_income_source'] or '', pct(r['top_income_source_pct'], 0)), pct(r['top3_income_pct'], 0), pct(r['top3_value_pct'], 0)])
    for v in block['variants']:
        rk = (v.get('ranking') or {}).get(horizon) or (v.get('ranking') or {}).get(str(horizon)) or {}
        ranks.append([_variant_name(v, block), ranking_text(rk.get('wealth', ''), report), ranking_text(rk.get('income', ''), report), v.get('note', '')])
    return '\n'.join(([selection_line(report), ''] if banner else []) + [
        '**%s.** %s scenario, after %d years, **%s** assumptions (the selected projection method). Same assumptions applied to every strategy. These are SENSITIVITY tests: the primary model is unchanged and no variant is a prediction.' % (
            block['label'], block['scenario'], horizon, METHOD_LABELS.get(method, method)),
        md_table(('Scenario', 'Investment strategy', 'Ending investment value', 'Retained cash', 'Total wealth (incl. cash)', 'Annual dividend income', 'Monthly dividend income', 'Portfolio yield (income / invested value)',
                  'Largest income source (share of income)', 'Top-three income sources (share of income)', 'Top-three holdings (share of market value)'), rows),
        '', '**Strategy ranking (highest first) and what each scenario does**', md_table(('Scenario', 'By total wealth', 'By annual income', 'What changes'), ranks),
        'A reduction applied to several holdings together is NOT the same as a reduction applied to one of them: name the scenario a conclusion comes from (the single-security rows isolate each holding). Holdings treated as high-yield (starting yield at or above the application threshold): %s. Securities whose modelled yield rises in the existing assumptions: %s.' % (
            ', '.join(block.get('high_yield_holdings') or []) or 'none', ', '.join(block.get('rising_yield_holdings') or []) or 'none')])


BRIDGE_COLUMNS = ('strategy', 'years', 'starting_value', 'regular_contributions', 'espp_employee_payroll', 'total_employee_contributions', 'espp_discount_benefit', 'capital_appreciation',
                  'distributions_generated', 'distributions_reinvested', 'distributions_retained_as_cash', 'distributions_withdrawn', 'espp_purchases_at_employee_cost',
                  'espp_purchases_at_market_value', 'espp_sales_gross', 'espp_sale_costs_and_taxes', 'espp_sales_reinvested', 'espp_sale_cash_retained', 'pending_espp_payroll_cash',
                  'retained_cash', 'invested_value', 'total_wealth', 'employee_contributions_check', 'wealth_bridge_error', 'composition_error', 'distribution_error')
BRIDGE_NOTE = ('Projection bridge: starting value + regular contributions + ESPP employee payroll + purchase discount benefit + capital appreciation + distributions generated - distributions withdrawn - '
               'ESPP sale costs and taxes = total wealth. Total wealth = invested value + retained cash (distribution cash and ESPP sale cash) + pending payroll cash. Total employee contributions = regular '
               'contributions + ESPP payroll; the discount benefit is the employer purchase discount and is never counted as a contribution. Pending payroll is deducted pay not yet converted to employer shares: '
               'it is cash, not owned stock. Every check column is a difference between independently tracked figures and should be zero to the cent.')


def projection_bridge_markdown(report, method='evidence_based', strategy='A', years=None):
    block = ((report or {}).get('holding_reconciliation') or {}).get(method) or {}
    rows = [r for r in block.get('bridge') or [] if r['strategy'] == strategy and (not years or r['years'] in years)]
    if not rows:
        return ''
    lines = [('Starting value', 'starting_value'), ('Regular contributions', 'regular_contributions'), ('ESPP employee payroll', 'espp_employee_payroll'),
             ('Total employee contributions', 'total_employee_contributions'), ('ESPP purchase discount benefit (employer, not a contribution)', 'espp_discount_benefit'),
             ('Capital appreciation', 'capital_appreciation'), ('Distributions generated', 'distributions_generated'), ('Distributions reinvested', 'distributions_reinvested'),
             ('Distributions retained as cash', 'distributions_retained_as_cash'), ('Distributions withdrawn', 'distributions_withdrawn'),
             ('ESPP purchases at employee cost', 'espp_purchases_at_employee_cost'), ('ESPP purchases at market value', 'espp_purchases_at_market_value'),
             ('ESPP sales (gross)', 'espp_sales_gross'), ('ESPP sale costs and taxes', 'espp_sale_costs_and_taxes'), ('ESPP sale proceeds reinvested', 'espp_sales_reinvested'),
             ('ESPP sale cash retained', 'espp_sale_cash_retained'), ('Pending payroll cash (not owned stock)', 'pending_espp_payroll_cash'), ('Retained cash', 'retained_cash'),
             ('Ending invested value', 'invested_value'), ('Total wealth', 'total_wealth'), ('Check: wealth bridge', 'wealth_bridge_error'),
             ('Check: invested + cash + pending = wealth', 'composition_error'), ('Check: contributions', 'employee_contributions_check')]
    table = md_table(('Line',) + tuple('%s years' % r['years'] for r in rows),
                     [[label] + [(('%.2f' % r[key]) if key.endswith('error') or key.endswith('check') else money(r[key])) for r in rows] for label, key in lines])
    return '\n'.join(['**Projection bridge, strategy %s** (%s)' % (strategy_labels(report).get(strategy, strategy), METHOD_LABELS.get(method, method)), table, BRIDGE_NOTE])


def holding_reconciliation_markdown(report, method='evidence_based', strategy='A', tickers=None, years=None, banner=True):
    block = ((report or {}).get('holding_reconciliation') or {}).get(method)
    if not block:
        return 'Unavailable.'
    rows = []
    for r in block['rows']:
        if r['strategy'] != strategy or (tickers and r['ticker'] not in tickers) or (years and r['years'] not in years):
            continue
        has = r['start_price'] is not None
        rows.append([r['ticker'], r['years'], ('$%.2f' % r['end_price']) if has else 'n/a', ('$%.3f' % r['end_dividend_per_share']) if has and r['end_dividend_per_share'] is not None else 'n/a',
                     ('%.2f' % r['end_shares']) if has else 'n/a', money(r['regular_contributions']), money(r['espp_employee_payroll']), money(r['reinvested_distributions']), money(r['end_value']), money(r['end_annual_income']),
                     '%s to %s' % (pct(r['start_yield_pct']), pct(r['end_yield_pct'])) if r['end_yield_pct'] is not None else 'n/a', pct(r['income_share_pct'], 1), pct(r['value_share_pct'], 1)])
    start = {r['ticker']: r for r in block['rows'] if r['strategy'] == strategy and r['years'] == block['years'][0] and r['start_price'] is not None}
    starts = ['%s: price $%.2f, distribution/share $%.3f, shares %.3f' % (t, r['start_price'], r['start_dividend_per_share'], r['start_shares']) for t, r in sorted(start.items()) if not tickers or t in tickers]
    bridge = projection_bridge_markdown(report, method, strategy, years)
    return '\n'.join(([selection_line(report), ''] if banner else []) + (([bridge, ''] if bridge else [])) + ['Strategy **%s**, assumption set: %s. Starting values: %s.' % (strategy_labels(report).get(strategy, strategy), METHOD_LABELS.get(method, method), '; '.join(starts)),
                      md_table(('Security', 'Year', 'Price', 'Distribution per share', 'Shares', 'Regular contributions (cumulative)', 'ESPP payroll converted to shares (cumulative)', 'Reinvested distributions (cumulative)', 'Market value',
                                'Annual income', 'Yield (start to year)', 'Share of portfolio income', 'Share of portfolio value'), rows), block['note'] + ' The Regular and ESPP columns are shown separately because a security row holds only the money invested in it: regular contributions are deposited into each holding by the strategy, ESPP payroll is converted to employer shares (the employer row), and payroll deducted but not yet converted is cash that belongs to no security (see the projection bridge). The purchase discount is the employer benefit, not an employee contribution, and is in the projection bridge only.'])


def weighting_audit_markdown(report):
    block = (report or {}).get('weighting_audit')
    if not block:
        return 'Not calculated: no stored security history.'
    f = lambda v: 'n/a' if v is None else '%.2f%%' % (v * 100)
    rows = []
    for r in block['rows']:
        covered = '%s to %s (%.1f yr prices, %s yr distributions)' % (r['first_date'], r['last_date'], r['years_of_prices'] or 0, r['complete_dividend_years']) if r.get('first_date') else 'no stored history'
        rows.append([r['ticker'], covered, '%s / %s' % (('%.0f%%' % (r['price_weight'] * 100)) if r['price_weight'] is not None else 'not used', ('%.0f%%' % (r['distribution_weight'] * 100)) if r['distribution_weight'] is not None else 'not used'),
                     '%s / %s' % (f(r['raw_price_growth']), f(r['raw_distribution_growth'])), '%s / %s' % (f(r['adjusted_price_growth']), f(r['adjusted_distribution_growth'])),
                     '%s / %s' % (f(r['scenario_price_growth']), f(r['scenario_distribution_growth'])), '%s / %s' % (f(r['final_price_growth']), f(r['final_distribution_growth'])),
                     '%s / %s' % (f(r['fixed50_price_growth']), f(r['fixed50_distribution_growth']))])
    recon = []
    labels = strategy_labels(report)
    for k, r in block['reconciliation'].items():
        top = ', '.join('%s %s' % (p['ticker'], money(p['value_change'])) for p in r['by_security'][:4])
        recon.append([labels.get(k, k), '%s / %s' % (money(r['default_value']), money(r['default_income'])), '%s / %s' % (money(r['fixed50_value']), money(r['fixed50_income'])),
                      '%s / %s' % (money(r['value_difference']), money(r['income_difference'])), top or 'none', money(r['interaction_value'])])
    return '\n'.join([
        '**Diagnostic comparison - evidence-based method, whatever projection method is selected.**', '',
        '**Applied historical weighting and growth by security** (%s scenario). Price / distribution. Raw = the observation from stored history; adjusted = after the cut policy (before weighting); '
        'final = scenario value + weight x (adjusted - scenario value). "Fixed 50%%" is the sensitivity case with 50%% for every security.' % block['scenario'],
        md_table(('Security', 'Historical coverage', 'Applied weighting (price / distribution)', 'Raw history (price / distribution)', 'Adjusted history', 'Scenario growth', 'Final modelled growth', 'Final growth at fixed 50%'), rows),
        '', '**Reconciliation: default weighting versus fixed 50%%, after %d years** (value / annual income). Securities are projected independently, so the per-security effects add up exactly (remaining interaction shown).' % block['horizon'],
        md_table(('Strategy', 'Default weighting', 'Fixed 50%', 'Difference', 'Largest per-security value effects of switching to 50%', 'Unexplained interaction'), recon),
        '', block['disclosure']])


def matrix_markdown(report):
    matrix = (report or {}).get('evidence_matrix')
    if not matrix:
        return 'Unavailable.'
    metrics = matrix['metrics']
    rows = [[r['ticker'], r['kind'].replace('_', ' ')] + [('%s' % r['cells'][m]['provenance']) for m in metrics] for r in matrix['rows']]
    return '\n'.join([md_table(['Security', 'Type'] + metrics, rows), '', 'Provenance: ' + '; '.join(matrix['provenance']) + '.', *matrix['notes']])


def limitations_markdown(report):
    return '\n'.join('- ' + x for x in ((report or {}).get('limitations') or ()))


def lab_csv_files(report, provenance=None):
    """A collection of related CSV files (name -> text) covering every Strategy Lab area.  Raw numbers; hypothetical, not forecasts."""
    import csv, io

    sel = selection_of(report)
    sel_header = ['selected_assumption_set', 'selected_scenario', 'selected_distribution_treatment', 'selected_evidence_policy']
    policy = sel.get('evidence_policy') or {}
    sel_values = [METHOD_LABELS.get(sel.get('method'), sel.get('method')), sel.get('scenario'), SEL.TREATMENT_LABELS.get(sel.get('treatment') or 'reinvest'),
                  'default' if sel.get('evidence_policy_default', True) else 'history_weight=%s; cut_policy=%s' % (policy.get('history_weight'), policy.get('cut_policy'))]

    def make(header, rows, select=False):
        out = io.StringIO(); w = csv.writer(out, lineterminator='\n'); w.writerow((sel_header if select else []) + list(header))
        for r in rows:
            w.writerow((sel_values if select else []) + ['' if v is None else v for v in r])
        return out.getvalue()
    files = {'strategy_comparison.csv': comparison_csv(report, provenance)}
    import lab_comparison_presentation as CP
    files.update(CP.csv_files(report))
    files.update(CP.diagnostics_csv_files(report))
    prov = provenance or {}
    files['calculation_snapshot.csv'] = make(['item', 'value'], SNAP.snapshot_rows(report, source=prov.get('source', 'calculation'), exported_at=prov.get('exported_at'), differences=prov.get('differences')))
    lab = (report or {}).get('lab') or {}
    rows = []
    for method in available_methods(report):
        for scenario in scenarios_for(report, method):
            for t, a in ((runs(report, method, scenario).get('assumptions')) or {}).items():
                for field in ('price_growth', 'dividend_growth'):
                    b = (a.get('basis') or {}).get(field) or {}
                    rows.append([METHOD_LABELS.get(method, method), scenario, t, a.get('kind'), field, a.get(field), b.get('method'), b.get('observed'), b.get('weight'), b.get('period_years'),
                                 b.get('source'), b.get('retrieved_at'), b.get('freshness'), 'yes' if b.get('uniform_fallback') else 'no', b.get('note') or b.get('reason'), ' | '.join(a.get('warnings') or [])])
    files['projection_assumptions.csv'] = make(['assumption_set', 'scenario', 'security', 'classification', 'field', 'assumed_annual_rate', 'basis', 'observed_history_rate', 'historical_weight',
                                                'history_years', 'source', 'retrieved_at', 'freshness', 'uniform_fallback', 'note', 'warnings'], rows)
    rows = []
    for r in (report or {}).get('evidence_summary') or []:
        if not r.get('stored'):
            rows.append([r['ticker'], 'no'] + [None] * 12 + ['; '.join(r.get('missing') or [])] + [None] * 8); continue
        w = r.get('windows') or {}
        def g(y, k):
            e = w.get(str(y)) or {}
            return e.get(k) if e.get('covered') else None
        rows.append([r['ticker'], 'yes', r.get('source'), r.get('retrieved_at'), r.get('freshness'), r.get('first_date'), r.get('last_date'), r.get('years_of_prices'), r.get('price_cagr'),
                     r.get('total_return_cagr_derived'), r.get('dividend_cagr'), r.get('distribution_reductions'), len(r.get('suspensions') or []), r.get('distribution_cv'), '; '.join(r.get('missing') or [])]
                    + [g(y, k) for y in (1, 3, 5, 10) for k in ('price_cagr', 'total_return_cagr')])
    files['evidence_sources.csv'] = make(['security', 'history_stored', 'source', 'retrieved_at', 'freshness', 'first_price_date', 'last_price_date', 'years_of_prices', 'price_growth_full_period',
                                          'total_return_full_period', 'distribution_growth_trend', 'distribution_reductions', 'payment_gaps', 'distribution_cv', 'missing_evidence']
                                         + ['%s_%dy' % (k, y) for y in (1, 3, 5, 10) for k in ('price_growth', 'total_return')], rows)
    rows = []
    for v in ((report or {}).get('weight_sensitivity') or {}).get('variants') or []:
        for scenario, res in v['results'].items():
            for k, by_h in res.items():
                for h in hkeys(by_h):
                    rows.append([v['label'], 'sensitivity scenario', scenario, k, h, hz(by_h, h)['ending_value'], hz(by_h, h)['annual_income']])
    files['historical_weighting_sensitivity.csv'] = make(['variant', 'kind', 'scenario', 'strategy', 'horizon_years', 'ending_portfolio_value', 'annual_dividend_income'], rows)
    rows = []
    dist_block = (report or {}).get('distribution_sensitivity') or {}
    for v in dist_block.get('variants') or []:
        for k, by_h in v['results'].items():
            for h in hkeys(by_h):
                x = hz(by_h, h)
                rk = (v.get('ranking') or {}).get(str(h), (v.get('ranking') or {}).get(h, {}))
                rows.append([_variant_name(v, dist_block), strategy_name(k, report), v['key'], v['label'], 'sensitivity scenario', k, h, x['invested_value'], x['retained_cash'], x['total_wealth'], x['annual_income'], x['monthly_income'],
                             x['yield_on_invested_pct'], x['yield_on_total_wealth_pct'], x['top_income_source'], x['top_income_source_pct'], x['top3_income_pct'], x['top_holding'], x['top_holding_pct'],
                             x['top3_value_pct'], rk.get('wealth'), rk.get('income'), ranking_text(rk.get('wealth', ''), report), ranking_text(rk.get('income', ''), report)])
    files['distribution_sensitivity.csv'] = make(['scenario', 'investment_strategy', 'variant', 'description', 'kind', 'strategy', 'horizon_years', 'ending_investment_value', 'retained_cash', 'total_wealth', 'annual_dividend_income',
                                                  'monthly_dividend_income', 'yield_on_invested_value_pct', 'yield_on_total_wealth_pct', 'largest_income_source', 'largest_income_source_share_of_income_pct',
                                                  'top3_income_share_of_income_pct', 'largest_holding', 'largest_holding_share_of_market_value_pct', 'top3_holdings_share_of_market_value_pct',
                                                  'strategy_ranking_by_wealth', 'strategy_ranking_by_income', 'ranking_by_wealth_readable', 'ranking_by_income_readable'], rows, select=True)
    rows = []
    for method, block in ((report or {}).get('holding_reconciliation') or {}).items():
        for r in block['rows']:
            rows.append([METHOD_LABELS.get(method, method), r['strategy'], r['years'], r['ticker'], r['start_price'], r['end_price'], r['start_dividend_per_share'], r['end_dividend_per_share'],
                         r['start_shares'], r['end_shares'], r['regular_contributions'], r['espp_employee_payroll'], r['employee_contributions'], r['espp_discount_benefit'], r['reinvested_distributions'],
                         r['sale_proceeds_reinvested_in'], r['espp_sold_gross'], r['capital_appreciation'], r['start_market_value'], r['end_value'], r['end_annual_income'], r['start_yield_pct'], r['end_yield_pct'],
                         r['income_share_pct'], r['value_share_pct'], r['ledger_error']])
    files['holding_reconciliation.csv'] = make(['assumption_set', 'strategy', 'horizon_years', 'security', 'start_price', 'end_price', 'start_distribution_per_share', 'end_distribution_per_share', 'start_shares',
                                                'end_shares', 'regular_contributions_cumulative', 'espp_employee_payroll_cumulative', 'employee_contributions_cumulative_regular_plus_espp', 'espp_discount_benefit_cumulative',
                                                'reinvested_distributions_cumulative', 'sale_proceeds_reinvested_in_cumulative', 'espp_sold_gross_cumulative', 'capital_appreciation_cumulative', 'start_market_value', 'end_market_value',
                                                'end_annual_income', 'start_yield_pct', 'end_yield_pct', 'share_of_portfolio_income_pct', 'share_of_portfolio_value_pct', 'ledger_error'], rows, select=True)
    rows = []
    for method, block in ((report or {}).get('holding_reconciliation') or {}).items():
        for r in block.get('bridge') or []:
            rows.append([METHOD_LABELS.get(method, method)] + [r[c] for c in BRIDGE_COLUMNS])
    files['projection_bridge.csv'] = make(['assumption_set'] + list(BRIDGE_COLUMNS), rows, select=True)
    rows = [[r['ticker'], r['first_date'], r['last_date'], r['years_of_prices'], r['complete_dividend_years'], r['price_weight'], r['distribution_weight'], r['raw_price_growth'],
             r['raw_distribution_growth'], r['adjusted_price_growth'], r['adjusted_distribution_growth'], r['scenario_price_growth'], r['scenario_distribution_growth'], r['final_price_growth'],
             r['final_distribution_growth'], r['fixed50_price_growth'], r['fixed50_distribution_growth'], 'yes' if r['price_uses_uniform_fallback'] else 'no',
             'yes' if r['distribution_uses_uniform_fallback'] else 'no', r.get('policy_note')] for r in ((report or {}).get('weighting_audit') or {}).get('rows') or []]
    files['weighting_audit.csv'] = make(['security', 'history_first_date', 'history_last_date', 'years_of_prices', 'complete_distribution_years', 'price_weight', 'distribution_weight', 'raw_price_growth',
                                         'raw_distribution_growth', 'adjusted_price_growth', 'adjusted_distribution_growth', 'scenario_price_growth', 'scenario_distribution_growth',
                                         'final_price_growth', 'final_distribution_growth', 'fixed50_price_growth', 'fixed50_distribution_growth', 'price_uniform_fallback',
                                         'distribution_uniform_fallback', 'policy_note'], rows, select=True)
    rows = []
    for k, block in ((report or {}).get('stress') or {}).items():
        for r in block['stresses']:
            if r['status'] != 'Calculated':
                rows.append([k, r['key'], r['label'], r['support'], r.get('pay_periods_skipped'), 'not calculated'] + [None] * 16); continue
            im = r.get('immediate') or {}
            for h in hkeys(r['impact']):
                i = hz(r['impact'], h)
                rows.append([k, r['key'], r['label'], r['support'], r.get('pay_periods_skipped'), 'calculated', h, i['ending_value'], i['value_change_pct'], i['annual_income'], i['income_change_pct'], i['monthly_income'],
                             im.get('value_change_pct_first_period'), im.get('income_change_pct_first_period'), r['value_recovery'].get('status'), r['value_recovery'].get('recovered_after_years'),
                             recovery_text(r['income_recovery']), recovery_text((r.get('recovery') or {}).get('pre_shock_value_including_deposits')),
                             recovery_text((r.get('recovery') or {}).get('pre_shock_value_excluding_deposits')), recovery_text((r.get('recovery') or {}).get('pre_shock_income')),
                             r['value_recovery'].get('temporary_touch_years'), 'No probability assigned'])
    files['stress_scenarios.csv'] = make(['strategy', 'stress_key', 'stress', 'support', 'biweekly_pay_periods_skipped', 'status', 'horizon_years', 'ending_value', 'value_change_pct', 'annual_income', 'income_change_pct',
                                          'monthly_income', 'immediate_value_change_pct', 'immediate_income_change_pct', 'value_vs_unstressed_baseline', 'value_recovered_after_years',
                                          'income_vs_unstressed_baseline', 'pre_shock_value_including_deposits', 'pre_shock_value_excluding_deposits', 'pre_shock_income',
                                          'value_temporarily_at_baseline_years', 'disclosure'], rows, select=True)
    rows = []
    for lens in [l for l in ((report or {}).get('espp') or {}) if isinstance(((report or {}).get('espp') or {}).get(l), dict) and 'rows' in ((report or {}).get('espp') or {}).get(l)]:
        for r in (((report or {}).get('espp') or {}).get(lens) or {}).get('rows') or []:
            for h in hkeys(r['horizons']):
                x, w = hz(r['horizons'], h), (hz(r.get('wealth') or {}, h) or {})
                rows.append([METHOD_LABELS.get(lens, lens) + (' (diagnostic)' if lens == 'equal_total_return' and ((report or {}).get('espp') or {}).get('selected_lens') != 'equal_total_return' else ''), r['key'], r['label'], r.get('funding'), h, w.get('total_wealth'), w.get('employee_deposits'), w.get('discount_benefit'), w.get('net_gain_after_deposits'),
                             w.get('cash_held'), x['annual_dividend_income'], x['estimated_capital_growth'], x['dividends_generated'], x['espp_sale_proceeds_gross'], x['employer_exposure_pct']])
    files['espp_scenarios.csv'] = make(['lens', 'strategy_key', 'strategy', 'funding', 'horizon_years', 'total_wealth_including_cash', 'employee_deposits', 'discount_benefit', 'gain_after_deposits',
                                        'cash_held', 'annual_dividend_income', 'capital_appreciation', 'distributions_generated', 'sale_proceeds_gross', 'employer_exposure_pct'], rows, select=True)
    rows = []
    for method in available_methods(report):
        for scenario in scenarios_for(report, method):
            for k, by_h in (runs(report, method, scenario).get('strategies') or {}).items():
                for h in hkeys(by_h):
                    x = hz(by_h, h)
                    rows.append([METHOD_LABELS.get(method, method), scenario, k, h, x.get('top_holding'), x.get('top_holding_pct'), x.get('top3_income_pct'), x.get('employer_exposure_pct'),
                                 x.get('real_estate_direct_pct'), x.get('real_estate_underlying_pct'), x.get('top_sector'), x.get('top_sector_pct'), x.get('sector_unknown_pct'), x.get('top_sector_ranking_uncertain'), x.get('sector_unresolved_pct'),
                                 '; '.join('%s %.1f%%' % (s['ticker'], s['share_pct']) for s in (x.get('top_income_sources') or [])), x.get('holding_concentration_hhi')])
    files['concentration.csv'] = make(['assumption_set', 'scenario', 'strategy', 'horizon_years', 'largest_holding', 'largest_holding_pct', 'top3_income_pct', 'employer_exposure_pct',
                                       'direct_real_estate_pct', 'real_estate_in_funds_pct', 'largest_sector', 'largest_sector_pct', 'unknown_sector_exposure_pct', 'largest_sector_ranking_uncertain', 'unresolved_fund_exposure_pct', 'top_income_sources', 'holding_concentration_hhi'], rows)
    matrix = (report or {}).get('evidence_matrix') or {}
    rows = [[r['ticker'], r['kind'], m, c['provenance'], 'not authenticated by the application' if c['provenance'] in ('Supplied', 'Derived', 'Historical observation', 'Scenario assumption') else 'not applicable', c.get('value'), c.get('detail')]
            for r in matrix.get('rows', []) for m, c in r['cells'].items()]
    files['dividend_sustainability_evidence.csv'] = make(['security', 'type', 'metric', 'provenance', 'authentication', 'value', 'detail'], rows)
    limitation = (report or {}).get('evidence_limitation') or {}
    files['evidence_limitation.csv'] = make(['item', 'value'], [['statement', limitation.get('text')], ['metric_cells_by_provenance', json.dumps(limitation.get('metric_cells') or {}, sort_keys=True)],
                                                                  ['manual_entries_by_class', json.dumps(limitation.get('manual_entries') or {}, sort_keys=True)], ['second_party_review_recorded', limitation.get('second_party_review_recorded')],
                                                                  ['independently_authenticated', limitation.get('independently_authenticated')]])
    rows = []
    for r in (report or {}).get('evidence_summary') or []:
        for item in r.get('missing') or []:
            rows.append([r['ticker'], item])
    for t, a in ((runs(report, 'evidence_based', 'Moderate').get('assumptions')) or {}).items():
        for field in ('price_growth', 'dividend_growth'):
            b = (a.get('basis') or {}).get(field) or {}
            if b.get('uniform_fallback'):
                rows.append([t, '%s uses the uniform scenario value (%s)' % (field, b.get('reason') or b.get('method'))])
    files['missing_evidence.csv'] = make(['security', 'missing_evidence_or_fallback'], rows)
    files['calculation_limitations.csv'] = make(['limitation'], [[x] for x in tuple((report or {}).get('limitations') or ()) + tuple(lab.get('notes') or ())])
    return files


def lab_markdown(report, *, horizons=(5, 10, 20), provenance=None):
    """Everything for the Markdown export: methodology, every method and scenario, stress tests, ESPP, gap, sectors, sustainability, interpretation.

    Sections that depend on the selection (stress tests, ESPP, strategy-gap drivers, distribution sensitivity, reconciliation, interpretation) are calculated for the
    active selection stated at the top and above each section; the comparison tables for every method and scenario are labelled individually."""
    if not report or report.get('status') != 'Calculated':
        return ''
    sel = selection_of(report)
    parts = ['## Strategy Lab (hypothetical, application-calculated)', '', '**Active selection.** ' + selection_line(report), '']
    if provenance is not None:
        parts += [SNAP.provenance_markdown(report, **provenance), '']
    parts += [methodology_markdown(report)]
    import lab_comparison_presentation as CP
    parts += ['', '### Strategies compared', CP.strategy_definitions_markdown(report)]
    if CP.hypothetical_items(report):
        parts += ['', '### Hypothetical securities', CP.hypothetical_markdown(report)]
    for method in available_methods(report):
        for scenario in scenarios_for(report, method):
            parts += ['', '### %s - %s' % (METHOD_LABELS[method], scenario), comparison_markdown(report, method, scenario, set(horizons), detail=(scenario == sel.get('scenario', 'Moderate')))]
            if method == sel.get('method', 'uniform') and scenario == sel.get('scenario', 'Moderate'):
                parts += ['', '#### Sector exposure (%s, %s)' % (METHOD_LABELS[method], scenario), sector_markdown(report, method, scenario, max(horizons))]
    chosen = sel.get('method') or 'uniform'
    if chosen != 'uniform':
        parts += ['', '### Assumption ledger - %s - %s' % (METHOD_LABELS[chosen], sel.get('scenario')), assumptions_markdown(report, chosen, sel.get('scenario') or 'Moderate')]
    for h in sorted(report.get('gap') or {}, key=int):
        parts += ['', '### What drives the difference between strategies (%s years)' % h, gap_markdown(report, int(h))]
    if report.get('stress'):
        for strategy in sorted(report['stress']):
            parts += ['', '### Stress tests - %s' % strategy_labels(report).get(strategy, strategy), stress_markdown(report, strategy, 10)]
    for h in CP.stress_comparison_horizons(report):
        parts += ['', '### Stress comparison across strategies (%d years)' % h, CP.stress_comparison_markdown(report, h, banner=False)]
    if report.get('espp'):
        for lens in espp_lens_options(report):
            parts += ['', '### ESPP strategies - %s lens' % METHOD_LABELS.get(lens, lens), CP.espp_by_strategy_markdown(report, lens, 10, banner=False)]
    parts += ['', '### Stored historical evidence (sources, periods, missing evidence)', evidence_summary_markdown(report)]
    parts += ['', '### Historical-weighting sensitivity (diagnostic, evidence-based method)', sensitivity_markdown(report, sel.get('scenario') or 'Moderate')]
    parts += ['', '### Historical weighting audit (diagnostic, evidence-based method; coverage, weights, raw and final growth)', weighting_audit_markdown(report)]
    parts += ['', '### Distribution-sustainability sensitivity (sensitivity scenarios, not predictions)', distribution_sensitivity_markdown(report, 20)]
    for method in (report.get('holding_reconciliation') or {}):
        for strategy in strategy_keys(report):
            parts += ['', '### Holding-by-holding reconciliation - %s - %s' % (METHOD_LABELS.get(method, method), strategy_labels(report).get(strategy, strategy)),
                      holding_reconciliation_markdown(report, method, strategy)]
    parts += ['', '### Distribution-sustainability diagnostics (selected assumption set)', CP.diagnostics_markdown(report), '', '### Manual issuer evidence (owner-entered or verified; never silently overwritten)', CP.manual_evidence_markdown(report)]
    parts += ['', '### Dividend sustainability evidence', sustainability_markdown(report), '', '### Evidence matrix by metric', matrix_markdown(report),
              '', '### Calculation limitations', limitations_markdown(report), '', interpretation_markdown(report)]
    return '\n'.join(p for p in parts if p is not None)


# ----------------------------------------------------------------------------------------------------------------------
# Portfolio exports (v2.3.6): the Markdown report, structured JSON and a comparison CSV carry the same Strategy Lab content.
# ----------------------------------------------------------------------------------------------------------------------
def comparison_csv(report, provenance=None):
    """One row per assumption set, scenario, strategy and horizon: every comparison metric (raw numbers, hypothetical)."""
    import csv, io
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    metric_keys = list(TABLE_METRICS)
    d = SNAP.describe(report, **{k: v for k, v in (provenance or {}).items() if k in ('source', 'exported_at')})
    stamp = [d['calculation_fingerprint'], d['calculated_at'], d['source']]
    writer.writerow(['assumption_set', 'scenario', 'strategy', 'strategy_label', 'horizon_years'] + metric_keys + ['evidence_type', 'calculation_fingerprint', 'calculated_at_utc', 'calculation_source'])
    labels = strategy_labels(report)
    for method in available_methods(report):
        for scenario in scenarios_for(report, method):
            strategies = runs(report, method, scenario).get('strategies') or {}
            for key in strategy_keys(report):
                if key not in strategies:
                    continue
                for h in hkeys(strategies[key]):
                    row = hz(strategies[key], h) or {}
                    writer.writerow([METHOD_LABELS.get(method, method), scenario, key, labels.get(key, key), h] + ['' if row.get(m) is None else row.get(m) for m in metric_keys]
                                    + ['Hypothetical projection (application-calculated, not AI, not a forecast)'] + stamp)
    return out.getvalue()


def export_section(report, provenance=None):
    """Compact JSON block for portfolio_export.json: the calculated lab plus its methodology and labels (hypothetical)."""
    if not report or report.get('status') != 'Calculated':
        return dict(status=(report or {}).get('status', 'Unavailable'), reason=(report or {}).get('reason') or 'Strategy Lab could not be calculated from the saved data.')
    out = dict(schema='strategy-lab-export-1', evidence_type='Hypothetical projection (application-calculated, not AI, not a forecast)', report=report)
    if provenance is not None:
        out['calculation_snapshot'] = dict(SNAP.describe(report, source=provenance.get('source', 'calculation'), exported_at=provenance.get('exported_at')), live_portfolio_differences=provenance.get('differences'))
    return out


def subset_view(report, keys):
    """A display-only view of ``report`` limited to the strategies in ``keys`` (always at least one; unknown keys ignored).

    Used by the interactive selector (v2.3.8) so tables, charts, rankings and stress comparisons show only the chosen strategies.  The report itself is never modified and
    exports always use the full report.  Rankings of the stress comparison are recalculated for the subset, never filtered from the full ranking."""
    all_keys = strategy_keys(report)
    chosen = [k for k in all_keys if k in set(keys or ())] or all_keys
    if chosen == all_keys:
        return report
    import copy
    import strategy_stress as X
    view = dict(report)
    lab = dict(report['lab'])
    lab['strategies'] = {k: v for k, v in lab['strategies'].items() if k in chosen}
    methods = {}
    for m, mblock in (lab.get('methods') or {}).items():
        scenarios = {}
        for name, sblock in (mblock.get('scenarios') or {}).items():
            scenarios[name] = dict(sblock, strategies={k: v for k, v in (sblock.get('strategies') or {}).items() if k in chosen})
        methods[m] = dict(mblock, scenarios=scenarios)
    lab['methods'] = methods
    view['lab'] = lab
    for name in ('stress', 'espp_by_strategy'):
        if report.get(name):
            view[name] = {k: v for k, v in report[name].items() if k in chosen}
    if report.get('stress'):
        view['stress_comparison'] = {h: X.compare_stress(view['stress'], int(h)) for h in (report.get('stress_comparison') or {})}
    for name in ('holding_reconciliation',):
        if report.get(name):
            view[name] = {m: dict(block, rows=[r for r in block['rows'] if r['strategy'] in chosen]) for m, block in report[name].items()}
    for name in ('distribution_sensitivity', 'weight_sensitivity'):
        block = report.get(name)
        if block:
            view[name] = dict(block, variants=[dict(v, results={k: r for k, r in v['results'].items() if k in chosen} if name == 'distribution_sensitivity' else {s: {k: r for k, r in res.items() if k in chosen} for s, res in v['results'].items()})
                                               for v in block['variants']])
    return view
