"""Strategy Lab v2.3.8 presentation: named strategies, hypothetical securities, cross-strategy stress rankings and per-strategy ESPP.

These renderers read the calculated report only (never live inputs), so they are safe to use from a snapshot or an export.  Everything is labelled
hypothetical; counts of first places are never probabilities and are always split into outright, shared and total (a tie counts for every tied strategy, so a total can exceed the number of
scenarios); a hypothetical security is always marked and never described as a holding; manual issuer evidence is shown with its class (owner-entered, owner-attested or second-party review recorded; never independently authenticated).
"""
from __future__ import annotations

import lab_hypothetical as LH
import strategy_lab_presentation as P
import strategy_stress as X
from portfolio_strategy_presentation import md_table, money, pct, signed_money, signed_pct

BIWEEKLY_PERIODS = 26
RANK_LABELS = {'ending_wealth': 'Highest ending wealth', 'ending_income': 'Highest ending dividend income',
               'smallest_wealth_reduction': 'Smallest percentage wealth reduction', 'smallest_income_reduction': 'Smallest percentage income reduction'}


def _names(report):
    return {k: P.strategy_name(k, report) for k in P.strategy_keys(report)}


def _ranking(groups, report):
    """A ranking as 'X > Y'. The engine returns best-first groups of strategies; members of a group that tie within the tolerance are joined with ' = '."""
    if isinstance(groups, str):
        return P.ranking_text(groups, report)
    return ' > '.join(' = '.join(P.strategy_name(k, report) for k in g.get('strategies') or []) for g in groups or [])


def hypothetical_items(report):
    """Registered hypothetical securities captured with the calculation (ticker added), with the strategies that use each."""
    block = ((report or {}).get('snapshot') or {}).get('hypothetical_securities') or {}
    strategies = ((report or {}).get('lab') or {}).get('strategies') or {}
    out = []
    for ticker, view in sorted(block.items()):
        item = dict(view)
        item['ticker'] = ticker
        item['used_by'] = [k for k in P.strategy_keys(report) if ticker in (strategies[k].get('hypothetical') or [])]
        out.append(item)
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Strategy definitions and hypothetical securities
# ----------------------------------------------------------------------------------------------------------------------
def strategy_rows(report):
    """Structured allocation rows: strategy, security, biweekly dollars, percent of the regular budget, annual dollars, hypothetical flag."""
    strategies = ((report or {}).get('lab') or {}).get('strategies') or {}
    budget = float((report or {}).get('budget_biweekly') or 0)
    out = []
    for key in P.strategy_keys(report):
        info = strategies[key]
        hypo = set(info.get('hypothetical') or [])
        for ticker, amount in sorted((info.get('amounts') or {}).items()):
            amount = float(amount)
            out.append(dict(strategy=key, name=info.get('short') or key, security=ticker, biweekly=amount, percent_of_budget=(amount / budget * 100.0) if budget else None,
                            annual=amount * BIWEEKLY_PERIODS, hypothetical=ticker in hypo))
    return out


def strategy_definitions_markdown(report):
    strategies = ((report or {}).get('lab') or {}).get('strategies') or {}
    if not strategies:
        return 'Unavailable.'
    budget = float((report or {}).get('budget_biweekly') or 0)
    parts = ['Every strategy below receives the same regular biweekly budget of **%s** (%s a year). Strategies are hypothetical contribution plans: they are never applied to Holdings, '
             'transactions or the Investor Profile. ESPP is evaluated separately.' % (money(budget), money(budget * BIWEEKLY_PERIODS))]
    for key in P.strategy_keys(report):
        info = strategies[key]
        rows = [[r['security'] + (' (hypothetical)' if r['hypothetical'] else ''), money(r['biweekly']), pct(r['percent_of_budget'], 1), money(r['annual'])]
                for r in strategy_rows(report) if r['strategy'] == key]
        total = float(info.get('total_biweekly') or 0)
        parts += ['', '#### %s - %s' % (key, info.get('label') or key), 'Source: %s.%s' % (info.get('source') or 'unspecified', (' ' + info['description']) if info.get('description') else ''),
                  md_table(('Security', 'Per paycheck', 'Share of budget', 'Per year'), rows + [['**Total**', money(total), pct(total / budget * 100.0 if budget else None, 1), money(total * BIWEEKLY_PERIODS)]])]
    return '\n'.join(parts)


def hypothetical_markdown(report):
    items = hypothetical_items(report)
    if not items:
        return 'No hypothetical securities are registered for this calculation.'
    names = _names(report)
    rows = []
    for r in items:
        rows.append([r['ticker'], r.get('name') or 'Unavailable', r.get('asset_type') or 'Unavailable', money(r.get('price')) if r.get('price') is not None else 'Unavailable',
                     r.get('price_date') or 'Unavailable', money(r.get('annual_distribution_per_share')) if r.get('annual_distribution_per_share') is not None else 'Unavailable',
                     LH.expense_ratio_text(r.get('expense_ratio')), r.get('source') or 'Unavailable',
                     (r.get('retrieved_at') or 'Unavailable').replace('T', ' ')[:19], ', '.join(names[k] for k in r['used_by']) or 'not used',
                     '; '.join(r.get('missing') or []) or 'none'])
    return '\n'.join(['Hypothetical securities are NOT holdings: zero shares, zero cost, no transactions, and no effect on valuation, income, Health or saved AI assessments. They only receive the '
                      'contributions assigned to them inside a strategy. A calculation that would need missing evidence is withheld, not estimated.',
                      md_table(('Ticker', 'Name', 'Type', 'Price', 'Price date', 'Trailing distribution per share', 'Expense ratio', 'Source', 'Retrieved (UTC)', 'Used by', 'Missing evidence'), rows)])


# ----------------------------------------------------------------------------------------------------------------------
# Stress comparison
# ----------------------------------------------------------------------------------------------------------------------
def stress_comparison_for(report, horizon):
    block = (report or {}).get('stress_comparison') or {}
    return block.get(str(horizon)) or block.get(horizon)


def stress_comparison_horizons(report):
    return sorted(int(h) for h in ((report or {}).get('stress_comparison') or {}))


def stress_comparison_markdown(report, horizon=10, groups=None, banner=True):
    comp = stress_comparison_for(report, horizon)
    if not comp:
        return 'Unavailable.'
    keys = P.strategy_keys(report)
    names = _names(report)
    rows = []
    for s in comp['scenarios']:
        if groups and s['group'] not in groups:
            continue
        cells = []
        for k in keys:
            r = (s['strategies'] or {}).get(k) or {}
            cells.append('%s / %s' % (money(r['ending_value']), money(r['annual_income'])) if r.get('status') == 'Calculated' else 'Not calculated')
        rk = s.get('rankings') or {}
        rows.append([s['label'] + (' (%d biweekly pay periods skipped)' % s['pay_periods_skipped'] if s.get('pay_periods_skipped') else '')] + cells + [_ranking(rk.get(q), report) for q in RANK_LABELS])
    shown = [s for s in comp['scenarios'] if not groups or s['group'] in groups]               # the counts describe the scenarios on display, so a group filter changes them consistently
    detail = X.tally_first_places(shown, keys)
    count_rows = [[RANK_LABELS[q]] + ['%d + %d = %d' % (detail[q]['outright'].get(k, 0), detail[q]['shared'].get(k, 0), detail[q]['total'].get(k, 0)) for k in keys]
                  + ['%d of %d' % (detail[q]['evaluated'], detail[q]['scenarios']), str(detail[q]['scenarios_with_tie_for_first']), str(detail[q]['total_first_place_appearances'])] for q in RANK_LABELS]
    exceeding = [RANK_LABELS[q] for q in RANK_LABELS if detail[q]['exceeds_scenarios_because_of_ties']]
    tie_note = ('Why a total can exceed the number of scenarios: when two or more strategies tie for first within the rounding tolerance, each of them is counted, so one scenario can add several first places. '
                'Total first-place appearances = outright first places + shared first places, and it exceeds the scenarios evaluated by exactly the extra strategies in each tie.'
                + (' This happens here for: %s.' % '; '.join(exceeding) if exceeding else ' No question has a tied first place in the scenarios shown.')
                + ' A scenario in which no strategy has a calculated value for a question is excluded from that question and never ranked (it is the gap between the scenarios listed and "Scenarios evaluated"); an unsupported or not-calculated strategy result is shown as "Not calculated" and is not ranked.')
    severe = comp.get('most_severe') or {}
    severe_rows = [[names[k], (severe.get(k) or {}).get('value', {}).get('label', ''), signed_pct((severe.get(k) or {}).get('value', {}).get('pct'), 1),
                    (severe.get(k) or {}).get('income', {}).get('label', ''), signed_pct((severe.get(k) or {}).get('income', {}).get('pct'), 1)] for k in keys if k in severe]
    return '\n'.join(([P.selection_line(report), ''] if banner else []) + [
        'After %d years. Cells show ending value / annual income under each hypothetical stress. Rankings run from best to worst; strategies that tie within a rounding tolerance are '
        'shown joined with "=". Each question is ranked separately: the strategy with the highest ending wealth is not necessarily the one that loses least.' % horizon,
        md_table(('Stress scenario',) + tuple(names[k] for k in keys) + tuple(RANK_LABELS.values()), rows),
        '', '**First places by question** (how often each strategy ranked first in this fixed list of scenarios). Each strategy cell reads outright + shared = total: an outright first place is a scenario '
        'one strategy led alone; a shared first place is a tie for the lead. These are counts, not probabilities.',
        md_table(('Question',) + tuple(names[k] for k in keys) + ('Scenarios evaluated', 'Scenarios with a tie for first', 'Total first-place appearances'), count_rows),
        '', tie_note,
        '', '**Most severe stress for each strategy**', md_table(('Strategy', 'Largest value reduction', 'Change', 'Largest income reduction', 'Change'), severe_rows),
        '', comp.get('note') or 'Counts describe only this fixed list of hypothetical scenarios; they are not probabilities.'])


def stress_comparison_options(report, horizon=10, question='smallest_wealth_reduction', groups=None):
    """Grouped bar chart: one bar per strategy for each stress scenario (percentage change in wealth or income)."""
    comp = stress_comparison_for(report, horizon)
    if not comp:
        return None
    key = 'value_change_pct' if question in ('ending_wealth', 'smallest_wealth_reduction') else 'income_change_pct'
    scenarios = [s for s in comp['scenarios'] if not groups or s['group'] in groups]
    if not scenarios:
        return None
    keys = P.strategy_keys(report)
    names = _names(report)
    scenarios = sorted(scenarios, key=lambda s: min(((s['strategies'].get(k) or {}).get(key) or 0) for k in keys))[:14]
    series = [dict(type='bar', name=names[k], data=[round(((s['strategies'].get(k) or {}).get(key) or 0), 2) for s in scenarios]) for k in keys]
    return dict(tooltip={'trigger': 'axis', 'axisPointer': {'type': 'shadow'}}, legend={'type': 'scroll', 'top': 0}, grid={'left': 12, 'right': 24, 'top': 48, 'bottom': 24, 'containLabel': True},
                xAxis={'type': 'value', 'name': ('Value' if key == 'value_change_pct' else 'Annual income') + ' change after %d yr (%%)' % horizon},
                yAxis={'type': 'category', 'inverse': True, 'data': [s['label'][:48] for s in scenarios], 'axisLabel': {'width': 150, 'overflow': 'truncate'}}, series=series, aria={'enabled': True})


# ----------------------------------------------------------------------------------------------------------------------
# ESPP per strategy
# ----------------------------------------------------------------------------------------------------------------------
def espp_strategy_keys(report):
    return [k for k in P.strategy_keys(report) if k in ((report or {}).get('espp_by_strategy') or {})]


def espp_strategy_block(report, strategy, lens=None):
    espp = ((report or {}).get('espp_by_strategy') or {}).get(strategy) or ((report or {}).get('espp') if strategy == 'A' else None) or {}
    lens = lens if lens in espp else espp.get('selected_lens') or 'uniform'
    block = espp.get(lens)
    return (block if isinstance(block, dict) else None), lens, espp


def threshold_cell(row, threshold, horizon=None):
    """One employer-concentration cell, from the shared strategy_stress.threshold_outcome (so the Markdown, the CSV, the JSON and the UI cannot disagree):
    'year 4.5' for a first crossing, 'not reached' (or 'not reached within N years') when the projected path never gets there, 'unavailable' when no exposure path exists."""
    import strategy_stress as X
    status, year = X.threshold_outcome(row, threshold, horizon)
    if status == 'reached':
        return 'year %s' % ('%.2f' % year).rstrip('0').rstrip('.')
    if status == 'not_reached':
        return 'not reached' if horizon is None else 'not reached within %s years' % horizon
    return 'unavailable'


def espp_threshold_markdown(report, strategy, lens=None):
    block, lens, _ = espp_strategy_block(report, strategy, lens)
    if not block or not block.get('thresholds'):
        return ''
    thresholds = block['thresholds']
    rows = []
    for r in block['rows']:
        peak = r.get('employer_peak_exposure_pct')
        rows.append([r['label']] + [threshold_cell(r, x) for x in thresholds]
                    + [('unavailable' if peak is None else '%.2f%% (never owned)' % peak if r.get('employer_peak_exposure_year') is None else '%.2f%% (year %s)' % (peak, ('%.2f' % r['employer_peak_exposure_year']).rstrip('0').rstrip('.')))])
    return md_table(('ESPP strategy',) + tuple('Employer stock reaches %s%%' % ('%g' % x) for x in thresholds) + ('Peak employer exposure',), rows)


def espp_by_strategy_markdown(report, lens=None, horizon=10, banner=True):
    keys = espp_strategy_keys(report)
    if not keys:
        return 'No active ESPP stream to compare.'
    names = _names(report)
    parts = ([P.selection_line(report), ''] if banner else []) + [
        'Employer exposure counts only employer shares OWNED at the end date, at the end price, as a share of total wealth. Payroll deducted but not yet used to buy shares is cash, not owned stock, and is reported apart (pending payroll cash; the economic exposure column adds it back). '
        'Under a sell policy the lot bought in the final pay period is still owned until its scheduled sale in the next period, so a sell-all row can show a small residual exposure equal to that one purchase; it is not a retained position. Employer-stock fields: owned = all shares owned; retained = owned and not scheduled for sale; lot awaiting disposition = whole ESPP lots not yet through a scheduled sale (0 when the policy keeps everything); scheduled for sale = the part of those lots the policy will sell (0 for retain-all; the lot value times the share not retained for a partial policy); sold and its proceeds (kept as cash or reinvested) are separate columns. '
        'Each strategy is evaluated independently with the same ESPP assumptions ($ amount, discount and cadence are inputs, never advice). Thresholds are scenario controls that show when '
        'employer-stock concentration is reached; they are not trading rules, and no sale eligibility or tax is assumed.']
    for k in keys:
        block, used, _ = espp_strategy_block(report, k, lens)
        if not block:
            continue
        parts += ['', '#### %s (%s)' % (names[k], P.METHOD_LABELS.get(used, used)), P.espp_markdown(report, used, horizon, banner=False, strategy=k)]
        thresholds = espp_threshold_markdown(report, k, lens)
        if thresholds:
            parts += ['', '**When employer-stock concentration reaches each threshold (scenario control, not a trading rule)**', thresholds]
    comparison = espp_comparison_rows(report, lens, horizon)
    if comparison:
        parts += ['', '**Same ESPP policy across strategies** (%d years)' % horizon,
                  md_table(('ESPP strategy',) + tuple('%s (wealth / income)' % names[k] for k in keys), comparison)]
    return '\n'.join(parts)


def espp_comparison_rows(report, lens=None, horizon=10):
    keys = espp_strategy_keys(report)
    table = {}
    order = []
    for k in keys:
        block, _, _ = espp_strategy_block(report, k, lens)
        for r in (block or {}).get('rows') or []:
            if r['key'] not in table:
                table[r['key']] = [r['label']] + [''] * len(keys)
                order.append(r['key'])
            h = P.hz(r['horizons'], horizon)
            w = P.hz(r.get('wealth') or {}, horizon) or {}
            table[r['key']][1 + keys.index(k)] = '%s / %s' % (money(w.get('total_wealth', h['ending_portfolio_value'])), money(h['annual_dividend_income']))
    return [table[x] for x in order]


# ----------------------------------------------------------------------------------------------------------------------
# CSV
# ----------------------------------------------------------------------------------------------------------------------
def csv_files(report):
    """name -> CSV text for the v2.3.8 areas; raw numbers, hypothetical."""
    import csv, io

    def make(header, rows):
        out = io.StringIO()
        w = csv.writer(out, lineterminator='\n')
        w.writerow(header)
        for r in rows:
            w.writerow(['' if v is None else v for v in r])
        return out.getvalue()
    files = {}
    files['strategy_definitions.csv'] = make(['strategy', 'strategy_name', 'security', 'biweekly_dollars', 'percent_of_regular_budget', 'annual_dollars', 'hypothetical_security'],
                                            [[r['strategy'], r['name'], r['security'], r['biweekly'], r['percent_of_budget'], r['annual'], 'yes' if r['hypothetical'] else 'no'] for r in strategy_rows(report)])
    items = hypothetical_items(report)
    if items:
        files['hypothetical_securities.csv'] = make(['ticker', 'name', 'asset_type', 'price', 'price_date', 'trailing_distribution_per_share', 'expense_ratio_fraction', 'expense_ratio_percent', 'source', 'retrieved_at', 'used_by_strategies', 'missing_evidence'],
                                               [[r.get('ticker'), r.get('name'), r.get('asset_type'), r.get('price'), r.get('price_date'), r.get('annual_distribution_per_share'), r.get('expense_ratio'), LH.expense_ratio_percent(r.get('expense_ratio')),
                                                 r.get('source'), r.get('retrieved_at'), ' '.join(r['used_by']), '; '.join(r.get('missing') or [])] for r in items])
    keys = P.strategy_keys(report)
    rows = []
    for h in stress_comparison_horizons(report):
        comp = stress_comparison_for(report, h)
        for s in comp['scenarios']:
            rk = s.get('rankings') or {}
            for k in keys:
                r = (s['strategies'] or {}).get(k) or {}
                rows.append([h, s['key'], s['label'], s['group'], s.get('pay_periods_skipped'), k, P.strategy_name(k, report), r.get('status'), r.get('ending_value'), r.get('annual_income'), r.get('value_change_pct'), r.get('income_change_pct'),
                             r.get('recovery_to_baseline_value'), r.get('recovery_to_baseline_income'), r.get('recovery_to_pre_shock_value_including_contributions'),
                             r.get('recovery_to_pre_shock_value_excluding_contributions'), r.get('recovery_to_pre_shock_income')]
                            + [_ranking(rk.get(q), report) for q in RANK_LABELS])
    place_rows = []
    for h in stress_comparison_horizons(report):
        comp = stress_comparison_for(report, h)
        detail = X.tally_first_places(comp['scenarios'], keys)
        for q in RANK_LABELS:
            d = detail[q]
            for k in keys:
                place_rows.append([h, 'all scenario groups', q, k, P.strategy_name(k, report), d['outright'].get(k, 0), d['shared'].get(k, 0), d['total'].get(k, 0), d['evaluated'], d['excluded'], d['scenarios'],
                             d['scenarios_with_tie_for_first'], d['total_first_place_appearances'], 'yes' if d['exceeds_scenarios_because_of_ties'] else 'no',
                             'Counts, not probabilities. A tie for first counts for every tied strategy, so the total can exceed the scenarios evaluated.'])
    files['stress_first_places.csv'] = make(['horizon_years', 'scope', 'question', 'strategy', 'strategy_name', 'outright_first_places', 'shared_first_places', 'total_first_place_appearances_for_strategy',
                                             'scenarios_evaluated', 'scenarios_excluded', 'scenarios_in_list', 'scenarios_with_tie_for_first', 'total_first_place_appearances_all_strategies',
                                             'total_exceeds_scenarios_because_of_ties', 'note'], place_rows)
    files['stress_comparison.csv'] = make(['horizon_years', 'scenario_key', 'scenario', 'group', 'biweekly_pay_periods_skipped', 'strategy', 'strategy_name', 'status', 'ending_value', 'annual_income', 'value_change_pct', 'income_change_pct',
                                           'recovery_to_baseline_value', 'recovery_to_baseline_income', 'recovery_to_pre_shock_value_including_contributions',
                                           'recovery_to_pre_shock_value_excluding_contributions', 'recovery_to_pre_shock_income'] + ['rank_' + q for q in RANK_LABELS], rows)
    rows = []
    for k in espp_strategy_keys(report):
        espp = (report['espp_by_strategy'] or {})[k]
        for lens in [x for x in espp if isinstance(espp[x], dict) and 'rows' in espp[x]]:
            block = espp[lens]
            for r in block['rows']:
                for h in P.hkeys(r['horizons']):
                    x = P.hz(r['horizons'], h)
                    w = P.hz(r.get('wealth') or {}, h) or {}
                    peak = r.get('employer_peak_exposure_pct')
                    rows.append([k, P.strategy_name(k, report), P.METHOD_LABELS.get(lens, lens), r['key'], r['label'], h, w.get('total_wealth', x['ending_portfolio_value']), x['annual_dividend_income'],
                                 w.get('cash_held'), x['employer_exposure_pct'], x.get('employer_owned_value'), x.get('employer_value_retained'), x.get('employer_lot_value_awaiting_disposition'), x.get('employer_value_scheduled_for_sale'),
                                 x.get('espp_sale_proceeds_gross'), x.get('espp_sale_cash_retained'), x.get('espp_sale_proceeds_reinvested'), x.get('pending_espp_payroll'), x.get('employer_economic_exposure_pct'),
                                 '; '.join('%s%%: %s' % ('%g' % t, threshold_cell(r, t, h)) for t in block.get('thresholds') or []),
                                 peak, r.get('employer_peak_exposure_year')])
    files['espp_by_strategy.csv'] = make(['strategy', 'strategy_name', 'assumption_set', 'espp_strategy_key', 'espp_strategy', 'horizon_years', 'total_wealth', 'annual_income', 'cash_held',
                                          'employer_exposure_pct', 'employer_owned_value', 'employer_value_retained_not_scheduled_for_sale', 'employer_lot_value_awaiting_disposition', 'employer_value_scheduled_for_sale', 'employer_shares_sold_gross_proceeds', 'sale_proceeds_retained_as_cash', 'sale_proceeds_reinvested', 'pending_payroll_cash_not_owned_stock', 'employer_economic_exposure_pct_incl_pending_payroll', 'employer_threshold_years', 'peak_employer_exposure_pct_all_horizons', 'peak_employer_exposure_year'], rows)
    return files


# ----------------------------------------------------------------------------------------------------------------------
# Distribution-sustainability diagnostics and manual issuer evidence
# ----------------------------------------------------------------------------------------------------------------------
SEVERITY_LABELS = {'warning': 'Warning', 'caution': 'Caution', 'info': 'Note'}


def diagnostics_for(report, method=None, scenario=None):
    sel = P.selection_of(report)
    key = '%s|%s' % (method or sel.get('method') or 'uniform', scenario or sel.get('scenario') or 'Moderate')
    return (((report or {}).get('diagnostics') or {}).get('by_selection') or {}).get(key)


def diagnostics_markdown(report, method=None, scenario=None):
    block = diagnostics_for(report, method, scenario)
    if not block:
        return 'Diagnostics are unavailable for this selection.'
    names = _names(report)
    rows = [[SEVERITY_LABELS.get(w['severity'], w['severity']), w['title'], names.get(w.get('strategy'), w.get('strategy') or 'All'), ('%d years' % w['horizon']) if w.get('horizon') else '', w['reason'], w['basis']]
            for w in block['warnings']]
    counts = block['summary']['by_severity']
    parts = ['%s, %s scenario. %d diagnostics (%d warning, %d caution, %d note). %s' % (P.METHOD_LABELS.get(block['method'], block['method']), block['scenario'], block['summary']['total'],
                                                                                    counts.get('warning', 0), counts.get('caution', 0), counts.get('info', 0), (report.get('diagnostics') or {}).get('note', ''))]
    parts.append(md_table(('Level', 'Finding', 'Strategy', 'Horizon', 'Reason', 'Compared with'), rows) if rows else 'No diagnostic thresholds were exceeded.')
    if block.get('skipped'):
        parts.append('Checks skipped for lack of evidence (not findings): ' + '; '.join('%s - %s (%s)' % (s.get('code'), s.get('security') or 'all', s.get('reason')) for s in block['skipped']))
    effects = block.get('assumption_effects') or {}
    if effects:
        parts += ['', '**How the assumptions affect each security**'] + ['- **%s**: %s' % (t, text) for t, text in effects.items()]
    return '\n'.join(parts)


def manual_evidence_rows(report):
    return [e for e in ((report or {}).get('snapshot') or {}).get('manual_evidence') or []]


def _evidence_class(entry):
    import sustainability_evidence as SE
    return SE.entry_class(entry)


def _evidence_who(entry):
    """Who stands behind the confirmation step: the owner's attestation, or the named second-party reviewer, with the reviewed document's SHA-256.  Neither is authenticated by the application."""
    record = entry.get('verification') or {}
    if record.get('second_party') is True:
        return 'Second-party review recorded: reviewer %s (%s, %s); document SHA-256 %s; reviewer and document not authenticated by the application' % (record.get('reviewer'), str(record.get('method') or '').replace('_', ' '), record.get('verified_on'), record.get('document_sha256'))
    if record.get('attested_by'):
        return 'Owner attestation by %s (%s, %s); not reviewed by a second party' % (record.get('attested_by'), record.get('method'), record.get('attested_on'))
    return ''


def manual_evidence_markdown(report):
    import sustainability_evidence as SE
    rows = manual_evidence_rows(report)
    if not rows:
        return 'No manual issuer evidence has been entered.'
    return md_table(('Security', 'Metric', 'Value', 'Unit', 'Period', 'Source', 'Reference', 'Entered', 'Evidence class', 'Provenance', 'Verification record'),
                    [[e.get('security'), e.get('metric'), e.get('value'), e.get('unit'), e.get('reporting_period'), e.get('source'), e.get('source_ref') or e.get('url') or '', e.get('entered_on') or '',
                      SE.CLASS_LABELS.get(_evidence_class(e), _evidence_class(e)), e.get('provenance'), _evidence_who(e) or 'None recorded'] for e in rows])


def diagnostics_csv_files(report):
    import csv, io
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['assumption_set', 'scenario', 'code', 'severity', 'security', 'strategy', 'horizon_years', 'finding', 'reason', 'compared_with'])
    for block in (((report or {}).get('diagnostics') or {}).get('by_selection') or {}).values():
        for x in block['warnings']:
            w.writerow([P.METHOD_LABELS.get(block['method'], block['method']), block['scenario'], x['code'], x['severity'], x.get('security') or '', x.get('strategy') or '', x.get('horizon') or '', x['title'], x['reason'], x['basis']])
    has_findings = any(block['warnings'] for block in (((report or {}).get('diagnostics') or {}).get('by_selection') or {}).values())
    files = {'sustainability_diagnostics.csv': out.getvalue()} if has_findings else {}
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['security', 'metric', 'value', 'unit', 'period', 'source', 'reference', 'entered_on', 'verification_status', 'evidence_class', 'provenance', 'verification_record'])
    for e in manual_evidence_rows(report):
        w.writerow([e.get('security'), e.get('metric'), e.get('value'), e.get('unit'), e.get('reporting_period'), e.get('source'), e.get('source_ref') or e.get('url') or '', e.get('entered_on') or '', e.get('verification_status'), _evidence_class(e), e.get('provenance'), _evidence_who(e)])
    if manual_evidence_rows(report):
        files['manual_issuer_evidence.csv'] = out.getvalue()      # only when evidence was entered (an empty file would carry no information)
    return files
