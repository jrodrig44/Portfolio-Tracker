"""Stress tests, ESPP policy comparisons and the uniform-gap explanation (v2.3.6).

v2.3.8: contribution pauses name the stream they pause (regular, ESPP or both; the 2.3.6/2.3.7 "both" did not pause the ESPP payroll), ``compare_stress`` ranks all
strategies per question, and the ESPP comparison reports when employer-concentration thresholds are reached.

All scenarios are hypothetical and unweighted: no probability is attached to any of them and none is a forecast.
Support is stated per security: a stress that needs evidence the application does not have (for example the duration of a
fixed-rate bond fund) is reported as unsupported for that security instead of being guessed.
"""
from __future__ import annotations

import copy

import scenario_engine as E
import strategy_lab as L

DEFAULT_STRESS = {
    'dividend_cuts': dict(percents=(.25, .5, 1.0), start_year=1.0, duration_years=None, recovery_years=0.0),
    'top3_income_cut': dict(pct=.5, start_year=1.0, duration_years=None, recovery_years=0.0),
    'reit_cut': dict(pct=.25, start_year=1.0, duration_years=None, recovery_years=0.0),
    'covered_call_cut': dict(pct=.25, start_year=1.0, duration_years=None, recovery_years=0.0),
    'rates_down': dict(delta_pct_points=1.0, start_year=1.0, duration_years=None, recovery_years=0.0),
    'rates_up': dict(delta_pct_points=1.0, start_year=1.0, duration_years=None, recovery_years=0.0),
    'equity_decline': dict(pct=.30, start_year=1.0, recovery_years=3.0),
    'equity_decline_permanent': dict(pct=.30, start_year=1.0, recovery_years=0.0),
    'employer_decline': dict(pct=.40, start_year=1.0, recovery_years=3.0),
    'contribution_pause': dict(start_year=1.0, months=6),
    'contribution_pause_long': dict(start_year=1.0, months=12),
    'contribution_pauses': dict(start_year=1.0, months=(3, 6, 12)),     # v2.3.8: regular-only, ESPP-only and both-stream pauses of 3, 6 and 12 months
    'zero_dividend_growth': dict(start_year=0.0, duration_years=5.0),
}
EQUITY_KINDS = ('stock', 'equity_fund', 'covered_call_fund', 'reit', 'employer_stock', 'unclassified')
NO_PROBABILITY = 'Hypothetical stress scenario. No probability is assigned and it is not a forecast.'


def _cfg(config, key):
    merged = dict(DEFAULT_STRESS[key])
    merged.update((config or {}).get(key, {}))
    return merged


def _tickers(inputs, kinds):
    return [t for t, i in inputs.items() if i['kind'] in kinds]


def _event(kind, tickers, cfg, pct=None, duration='cfg'):
    return dict(type=kind, tickers=list(tickers) if tickers is not None else None, pct=cfg['pct'] if pct is None else pct, start_year=cfg['start_year'],
                duration_years=cfg.get('duration_years') if duration == 'cfg' else duration, recovery_years=cfg.get('recovery_years', 0.0))


def average_yield(inputs):
    value = sum(i['value'] for i in inputs.values())
    return sum(i['income'] for i in inputs.values()) / value if value else 0.0


def parity_assumptions(inputs, scenario, reference_yield, employer_yield=None, mode='effective'):
    return L.equal_total_return_assumptions(inputs, scenario, employer_yield, reference_yield=reference_yield, mode=mode)


def _legacy_parity_assumptions(inputs, scenario, reference_yield, employer_yield=None, mode='effective'):
    """Diagnostic lens: every security gets the same total return with price and distributions growing together so each yield stays constant.
    A higher yield then buys no extra total return.

    ``mode='effective'`` (default): the common target is the EFFECTIVE annual total return ``(1 + price growth + reference yield) - 1`` AFTER the
    engine's 26-per-year reinvestment of distributions, so every security compounds at exactly the same per-period rate.  Verified: two
    strategies with the same total deposits then end with the same portfolio value (only income and its composition differ).
    ``mode='arithmetic'`` (the v2.3.6 first diagnostic): price growth + yield with the yield added arithmetically.  Reinvesting distributions 26
    times a year compounds an extra ~yield^2/2 a year, larger for high yields, so this variant leaves a small residual value difference."""
    out = {}
    target_period = (1 + scenario['capital_appreciation'] + reference_yield) ** (1 / 26)
    for ticker, item in inputs.items():
        y = item['income'] / item['value'] if item['value'] else employer_yield
        if y is None:
            growth = scenario['capital_appreciation']
        elif mode == 'effective':
            growth = (target_period / (1 + y / 26)) ** 26 - 1
        else:
            growth = scenario['capital_appreciation'] + (reference_yield - y)
        out[ticker] = dict(ticker=ticker, kind=item['kind'], price_growth=growth, dividend_growth=growth, events=[],
                           basis=dict(price_growth=dict(value=growth, method='diagnostic equal total return'), dividend_growth=dict(value=growth, method='diagnostic equal total return')), notes=[], warnings=[])
    return out


def stress_definitions(inputs, config=None, user=None, employer=None):
    """The named stress scenarios for this portfolio, each with its events and an explicit support statement."""
    defs = []
    cuts = _cfg(config, 'dividend_cuts')
    # A hypothetical security funded by a compared strategy has no income today (it is not owned) but WILL pay distributions in that strategy, so it gets
    # its own distribution-cut scenarios; for strategies that do not fund it those rows have no effect, exactly like a held security with a tiny position.
    payers = [t for t, i in inputs.items() if (i['income'] or 0) > 0 or i.get('hypothetical')]
    for ticker in payers:
        for pct in cuts['percents']:
            defs.append(dict(key='cut_%s_%d' % (ticker, round(pct * 100)), group='Individual distribution cut', label='%s distribution cut %d%%%s' % (ticker, round(pct * 100), ' (suspension)' if pct >= 1 else ''),
                             events=[_event('dividend_cut', [ticker], cuts, pct)], support='supported'))
    top = _cfg(config, 'top3_income_cut')
    ranked = sorted(payers, key=lambda t: -(inputs[t]['income'] or 0))[:3]
    defs.append(dict(key='top3_cut', group='Concentrated income', label='Top-three income sources all cut %d%% (%s)' % (round(top['pct'] * 100), ', '.join(ranked)),
                     events=[_event('dividend_cut', ranked, top)], support='supported' if len(ranked) == 3 else 'partial: fewer than three income sources'))
    for key, kinds, label in (('reit_cut', ('reit',), 'REIT distributions'), ('covered_call_cut', ('covered_call_fund',), 'Covered-call fund distributions')):
        cfg = _cfg(config, key)
        members = _tickers(inputs, kinds)
        defs.append(dict(key=key, group='Security type', label='%s cut %d%%' % (label, round(cfg['pct'] * 100)), events=[_event('dividend_cut', members, cfg)] if members else [],
                         support='supported' if members else 'not applicable: no such holdings (or none identified from available descriptions)'))
    for key, sign, label in (('rates_down', 1, 'Falling interest rates'), ('rates_up', -1, 'Rising interest rates')):
        cfg = _cfg(config, key)
        delta = cfg['delta_pct_points'] / 100.0
        events, supported, unsupported = [], [], []
        for ticker, item in inputs.items():
            if item['kind'] != 'floating_rate_bond_fund' and item['kind'] != 'bond_fund':
                continue
            y = item['income'] / item['value'] if item['value'] else None
            if item['kind'] == 'floating_rate_bond_fund' and y:
                events.append(dict(type='dividend_cut', tickers=[ticker], pct=max(-1.0, min(1.0, sign * delta / y)), start_year=cfg['start_year'],
                                   duration_years=cfg.get('duration_years'), recovery_years=cfg.get('recovery_years', 0.0)))
                supported.append(ticker + ' (floating-rate income follows rates)')
                continue
            duration = ((user or {}).get(ticker) or {}).get('duration_years')
            if duration is not None:
                events.append(dict(type='price_shock', tickers=[ticker], pct=max(-1.0, min(1.0, -sign * float(duration) * delta)), start_year=cfg['start_year'],
                                   duration_years=cfg.get('duration_years'), recovery_years=cfg.get('recovery_years', 0.0)))
                supported.append(ticker + ' (price effect from your duration input)')
            else:
                unsupported.append(ticker + ' (duration and rate sensitivity unavailable)')
        defs.append(dict(key=key, group='Interest rates', label='%s: %+.2f percentage points' % (label, -sign * cfg['delta_pct_points']), events=events,
                         support='supported for %s' % ', '.join(supported) if supported and not unsupported else
                                 'partial: %s; unsupported: %s' % (', '.join(supported) or 'none', ', '.join(unsupported)) if supported else
                                 'unsupported: %s' % (', '.join(unsupported) or 'no bond funds held')))
    eq = _cfg(config, 'equity_decline')
    members = _tickers(inputs, EQUITY_KINDS) + ([employer['ticker']] if employer and employer['ticker'] not in inputs else [])
    defs.append(dict(key='equity_decline', group='Market', label='Broad equity-market decline %d%%, recovery over %.1f years' % (round(eq['pct'] * 100), eq['recovery_years']),
                     events=[dict(type='price_shock', tickers=members, pct=eq['pct'], start_year=eq['start_year'], duration_years=0.0, recovery_years=eq['recovery_years'])],
                     support='supported; bond funds are not shocked (their rate sensitivity is unavailable)',
                     explanation='If prices fully recover to the earlier trend, contributions and reinvested distributions made during the decline bought more units at lower prices, so a long-horizon value can end above the unstressed path. That follows from the assumed full recovery, not from a prediction; the no-recovery variant shows the opposite assumption.'))
    perm = _cfg(config, 'equity_decline_permanent')
    defs.append(dict(key='equity_decline_permanent', group='Market', label='Fundamental equity decline %d%%: prices and distributions both fall %d%% permanently' % (round(perm['pct'] * 100), round(perm['pct'] * 100)),
                     events=[dict(type='price_shock', tickers=members, pct=perm['pct'], start_year=perm['start_year'], duration_years=None, recovery_years=0.0),
                             dict(type='dividend_cut', tickers=members, pct=perm['pct'], start_year=perm['start_year'], duration_years=None, recovery_years=0.0)],
                     support='supported; the growth trends resume from the lower levels with no recovery',
                     explanation='A price decline that is not recovered usually reflects lower earnings, so distributions per unit are reduced by the same percentage. A price-only permanent drop would be a valuation shock that makes every later purchase cheaper, which is not modelled as a stress.'))
    emp = _cfg(config, 'employer_decline')
    if employer:
        defs.append(dict(key='employer_decline', group='Employer', label='%s decline %d%%, recovery over %.1f years' % (employer['ticker'], round(emp['pct'] * 100), emp['recovery_years']),
                         events=[dict(type='price_shock', tickers=[employer['ticker']], pct=emp['pct'], start_year=emp['start_year'], duration_years=0.0, recovery_years=emp['recovery_years'])],
                         support='supported', explanation='Same recovery caveat as the broad decline: a full recovery makes ESPP purchases during the decline cheaper.'))
    else:
        defs.append(dict(key='employer_decline', group='Employer', label='Employer-stock decline', events=[], support='not applicable: no employer security'))
    pause = _cfg(config, 'contribution_pause')
    defs.append(dict(key='contribution_pause', group='Contributions', label='Contributions paused for %d months from year %.1f' % (pause['months'], pause['start_year']),
                     events=[dict(type='contribution_pause', start_year=pause['start_year'], duration_years=pause['months'] / 12.0)], support='supported (regular and ESPP deposits both pause)'))
    longer = _cfg(config, 'contribution_pause_long')
    defs.append(dict(key='contribution_pause_long', group='Contributions', label='Contributions paused for %d months from year %.1f' % (longer['months'], longer['start_year']),
                     events=[dict(type='contribution_pause', start_year=longer['start_year'], duration_years=longer['months'] / 12.0)], support='supported (regular and ESPP deposits both pause)'))
    # v2.3.8 contribution-pause matrix.  The 6- and 12-month "both streams" rows above keep their keys and labels; these add the 3-month both-stream row and the
    # regular-only and ESPP-only variants so the effect of each investment contribution stream can be seen on its own.  Investment contributions only.
    matrix = _cfg(config, 'contribution_pauses')
    for months in matrix['months']:
        if months != 6 and months != 12:
            defs.append(dict(key='pause_both_%d' % months, group='Contributions', label='Contributions paused for %d months from year %.1f' % (months, matrix['start_year']),
                             events=[dict(type='contribution_pause', streams='both', start_year=matrix['start_year'], duration_years=months / 12.0)],
                             support='supported (regular and ESPP deposits both pause)'))
    for months in matrix['months']:
        defs.append(dict(key='pause_regular_%d' % months, group='Contributions', label='Regular contributions paused for %d months from year %.1f' % (months, matrix['start_year']),
                         events=[dict(type='contribution_pause', streams='regular', start_year=matrix['start_year'], duration_years=months / 12.0)],
                         support='supported (the regular allocation pauses; ESPP payroll continues)'))
    for months in matrix['months']:
        defs.append(dict(key='pause_espp_%d' % months, group='Contributions', label='ESPP contributions paused for %d months from year %.1f' % (months, matrix['start_year']),
                         events=[dict(type='contribution_pause', streams='espp', start_year=matrix['start_year'], duration_years=months / 12.0)], requires_espp=True,
                         support='supported (ESPP payroll pauses; regular contributions continue)'))
    zero = _cfg(config, 'zero_dividend_growth')
    defs.append(dict(key='zero_growth', group='Distribution growth', label='No distribution growth for %.0f years' % zero['duration_years'],
                     events=[dict(type='zero_dividend_growth', start_year=zero['start_year'], duration_years=zero['duration_years'])], support='supported'))
    combined = [e for d in defs if d['key'] in ('equity_decline', 'reit_cut', 'covered_call_cut', 'contribution_pause', 'zero_growth') for e in d['events']]
    defs.append(dict(key='combined', group='Combined', label='Combined adverse: equity decline + REIT and covered-call cuts + contribution pause + zero distribution growth',
                     events=combined, support='supported; components that do not apply to this portfolio are omitted'))
    for d in defs:
        d['disclosure'] = NO_PROBABILITY
        skipped = pause_pay_periods(d['events'])
        if skipped:
            d['pay_periods_skipped'] = skipped['periods']
            d['support'] = '%s; %s%s' % (d['support'], 'contribution-pause component: ' if d['key'] == 'combined' else '', skipped['note'])
    return defs


def pause_pay_periods(events):
    """The number of biweekly pay periods a contribution-pause scenario actually skips, and the sentence that says so (None when the scenario has no pause).

    The engine pauses whole pay periods: a pause of M months covers round_half_even(M x 26 / 12) of the 26 biweekly pay periods per year, computed by the engine's own
    ``normalize_event`` so the disclosure cannot drift from the calculation.  6 months = exactly 13 periods and 12 months = 26; 3 months = 6.5 periods, which the engine
    rounds (half to even) to 6, so the three-month scenario skips six pay periods (about 2.8 months of pay), not seven.  The methodology is unchanged since v2.3.7."""
    for event in events:
        if event.get('type') != 'contribution_pause':
            continue
        normalized = E.normalize_event(event)
        periods = normalized['duration_steps']
        months = float(event.get('duration_years') or 0.0) * 12.0
        exact = months * E.PERIODS / 12.0
        basis = ('%g months = exactly %d biweekly pay periods' % (months, periods)) if abs(exact - periods) < 1e-9 else \
                ('%g months = %.1f biweekly pay periods, rounded half to even to %d' % (months, exact, periods))
        return dict(periods=periods, note='%d biweekly pay periods skipped in each paused stream (%s; 26 pay periods per year)' % (periods, basis))
    return None


def _recovery(base, stressed, tolerance=1e-9):
    """Recovery of a stressed path TO THE UNSTRESSED BASELINE.

    ``Recovered`` is reported only when the stressed path is back at the baseline and STAYS there for the rest of the horizon.  A path that touches
    the baseline for a short time and falls below it again (for example because a permanent distribution cut keeps compounding) is reported as
    ``Not recovered`` with the temporary touch described, so a brief crossing is never presented as a recovery."""
    shortfall = [s < b * (1 - tolerance) for b, s in zip(base, stressed)]
    if not any(shortfall):
        gain = [(s / b - 1) * 100 if b else 0.0 for b, s in zip(base, stressed)]
        best = max(gain) if gain else 0.0
        if any(s > b * (1 + tolerance) for b, s in zip(base, stressed)):
            # v2.3.7: a stressed path that never fell below the baseline but ended ABOVE it is a favorable outcome, not "No impact".
            return dict(status='Favorable: above the unstressed baseline', ended_above_baseline_pct=gain[-1], largest_gain_pct=best)
        return dict(status='No impact')
    first = shortfall.index(True)
    last = len(shortfall) - 1 - shortfall[::-1].index(True)
    out = dict(impact_begins_years=(first + 1) / E.PERIODS)
    if last < len(shortfall) - 1:
        out.update(status='Recovered', recovered_after_years=(last + 2) / E.PERIODS, years_below_baseline=(last + 1 - first) / E.PERIODS)
        return out
    out['status'] = 'Not recovered within the modelled horizon'
    touch = next((i for i in range(first + 1, len(shortfall)) if not shortfall[i]), None)
    if touch is not None:
        again = next((i for i in range(touch, len(shortfall)) if shortfall[i]), None)
        out.update(temporary_touch_years=(touch + 1) / E.PERIODS, below_again_after_years=(again + 1) / E.PERIODS if again is not None else None,
                   note='The stressed path touched the unstressed baseline at year %.1f but was below it again from year %.1f, so this is not a recovery.'
                        % ((touch + 1) / E.PERIODS, (again + 1) / E.PERIODS if again is not None else (touch + 1) / E.PERIODS))
    return out


def _return_to(level, series, first, adjust=None, tolerance=1e-9):
    """Years after the stress begins until ``series`` (optionally net of ``adjust``) is back at ``level`` after having fallen below it."""
    fell = None
    for i in range(first, len(series)):
        value = series[i] - (adjust[i] - adjust[first - 1] if adjust is not None and first > 0 else (adjust[i] if adjust is not None else 0.0))
        if fell is None and value < level * (1 - tolerance):
            fell = i
        elif fell is not None and value >= level * (1 - tolerance):
            return dict(status='Recovered', fell_below_after_years=(fell - first + 1) / E.PERIODS, recovered_after_years=(i - first + 1) / E.PERIODS)
    if fell is None:
        return dict(status='Never fell below the pre-shock level')
    return dict(status='Not recovered within the modelled horizon', fell_below_after_years=(fell - first + 1) / E.PERIODS)


def _stress_begin_index(events):
    """Step index at which the stress becomes material: the earliest start of a shock, cut or pause.  Gradual components (zero distribution growth)
    are ignored when something else is present, so a slow-building effect does not move the pre-shock reference to the start of the horizon."""
    sharp = [e for e in events if e.get('type') != 'zero_dividend_growth'] or list(events)
    starts = [float(e.get('start_year') or 0.0) for e in sharp]
    return max(0, int(round(min(starts) * E.PERIODS)) - 1) if starts else None


def first_divergence(base_trace, trace, tolerance=0.005):
    """Index of the first step at which the stressed path differs from the unstressed baseline (value or income) by more than 0.5%, so the pre-shock
    reference is the level just before the stress becomes material (a slow-building component such as zero distribution growth does not move it to the start)."""
    for i, (bv, sv, bi, si) in enumerate(zip(base_trace['value_steps'], trace['value_steps'], base_trace['income_path'], trace['income_path'])):
        if abs(sv - bv) > tolerance * max(1.0, abs(bv)) or abs(si - bi) > tolerance * max(1.0, abs(bi)):
            return i
    return None


def recovery_detail(base_trace, trace, first=None):
    """The four recovery measures, kept apart.  ``first`` is the step index at which the stress begins.

    1. value against the UNSTRESSED BASELINE (sustained);  2. dividend income against the unstressed baseline (sustained);
    3. value against the portfolio's OWN pre-shock value, INCLUDING the employee deposits made since (a nominal comparison that new money helps);
    4. the same EXCLUDING those deposits (investment recovery only);  and income against its own pre-shock level."""
    values, incomes, deposits = trace['value_steps'], trace['income_path'], trace.get('deposit_steps')
    if first is None:
        first = first_divergence(base_trace, trace)
    if first is None:
        return dict(baseline_value=dict(status='No impact'), baseline_income=dict(status='No impact'), pre_shock_value_including_deposits=dict(status='No impact'),
                    pre_shock_value_excluding_deposits=dict(status='No impact'), pre_shock_income=dict(status='No impact'))
    pre_value = values[first - 1] if first > 0 else trace.get('start_value', values[0])
    pre_income = incomes[first - 1] if first > 0 else trace.get('start_income', incomes[0])
    detail = dict(baseline_value=_recovery(base_trace['value_steps'], values), baseline_income=_recovery(base_trace['income_path'], incomes),
                  pre_shock_value_including_deposits=_return_to(pre_value, values, first),
                  pre_shock_income=_return_to(pre_income, incomes, first),
                  pre_shock_value=pre_value, pre_shock_income_level=pre_income)
    if deposits is not None:
        detail['pre_shock_value_excluding_deposits'] = _return_to(pre_value, values, first, adjust=deposits)
    return detail


def run_stress(inputs, assumptions, amounts, scenario, horizons, definitions, *, espp=None, employer=None, espp_policy=None, fund_weights=None):
    """Baseline versus each stressed run for one strategy under one assumption set."""
    base, base_trace = L.project(inputs, assumptions, amounts, scenario, horizons, espp=espp, employer=employer, espp_policy=espp_policy, fund_weights=fund_weights)
    rows = []
    for definition in definitions:
        if definition.get('requires_espp') and espp is None:
            rows.append(dict(key=definition['key'], group=definition['group'], label=definition['label'], support='not applicable: no active ESPP stream', status='Not calculated',
                             disclosure=definition['disclosure']))
            continue
        if not definition['events']:
            rows.append(dict(key=definition['key'], group=definition['group'], label=definition['label'], support=definition['support'], pay_periods_skipped=definition.get('pay_periods_skipped'), status='Not calculated',
                             disclosure=definition['disclosure']))
            continue
        stressed, trace = L.project(inputs, assumptions, amounts, scenario, horizons, espp=espp, employer=employer, espp_policy=espp_policy, events=definition['events'],
                                    fund_weights=fund_weights)
        impact = {}
        for h in horizons:
            b, s = base[h], stressed[h]
            impact[h] = dict(
                ending_value=s['ending_portfolio_value'], value_change=s['ending_portfolio_value'] - b['ending_portfolio_value'],
                value_change_pct=(s['ending_portfolio_value'] / b['ending_portfolio_value'] - 1) * 100 if b['ending_portfolio_value'] else None,
                annual_income=s['annual_dividend_income'], income_change=s['annual_dividend_income'] - b['annual_dividend_income'],
                income_change_pct=(s['annual_dividend_income'] / b['annual_dividend_income'] - 1) * 100 if b['annual_dividend_income'] else None,
                monthly_income=s['monthly_dividend_income'], portfolio_yield_pct=s['portfolio_yield_pct'], baseline_portfolio_yield_pct=b['portfolio_yield_pct'],
                top3_income_pct=s['top3_income_pct'], baseline_top3_income_pct=b['top3_income_pct'],
                income_milestones_years=s['income_milestones_years'], baseline_income_milestones_years=b['income_milestones_years'])
        value_gap = [(sv / bv - 1) * 100 if bv else 0.0 for bv, sv in zip(base_trace['value_steps'], trace['value_steps'])]
        income_gap = [(si / bi - 1) * 100 if bi else 0.0 for bi, si in zip(base_trace['income_path'], trace['income_path'])]
        starts = [e.get('start_year') or 0.0 for e in definition['events']]
        first = min(int(round(min(starts) * E.PERIODS)), len(value_gap) - 1) if starts else 0
        window = slice(first, first + E.PERIODS)                                  # the first year in which the stress is active
        immediate = dict(first_year_start_step=first, value_change_pct_first_period=value_gap[first], income_change_pct_first_period=income_gap[min(first, len(income_gap) - 1)],
                         worst_value_change_pct=min(value_gap), worst_income_change_pct=min(income_gap),
                         value_change_pct_after_first_active_year=(value_gap[window][-1] if value_gap[window] else None),
                         income_change_pct_after_first_active_year=(income_gap[window][-1] if income_gap[window] else None))
        rows.append(dict(key=definition['key'], group=definition['group'], label=definition['label'], support=definition['support'], pay_periods_skipped=definition.get('pay_periods_skipped'), status='Calculated', explanation=definition.get('explanation'),
                         immediate=immediate, impact=impact, recovery=recovery_detail(base_trace, trace, _stress_begin_index(definition['events'])),
                         value_recovery=_recovery(base_trace['value_steps'], trace['value_steps']), income_recovery=_recovery(base_trace['income_path'], trace['income_path']),
                         events=definition['events'], disclosure=definition['disclosure']))
    return dict(baseline={h: L.compact(s) for h, s in base.items()}, stresses=rows)


# ----------------------------------------------------------------------------------------------------------------------
# ESPP strategy comparison
# ----------------------------------------------------------------------------------------------------------------------
ESPP_NOT_MODELLED = ('Sale eligibility, holding-period rules, trading windows, taxes and transaction costs are NOT verified or assumed; '
                     'the optional percentages below are explicit scenario inputs (default 0). Historical sale proceeds are never treated as '
                     'investable cash.')


def espp_policies(retain_pct=50.0, hold_months=0, cost_pct=0.0, tax_pct=0.0, reinvest_target=True):
    """The ESPP strategies.  Sales happen only after the explicit hold period; nothing about eligibility, tax or costs is assumed (defaults 0).

    ``stop_redirect`` / ``stop_cash`` compare stopping ESPP while the SAME employee dollars are either invested in the regular portfolio or kept
    as cash (no interest assumed), so reduced funding is distinguishable from a difference in investment performance."""
    common = dict(sell_hold_months=hold_months, transaction_cost_pct=cost_pct, tax_pct_on_gain=tax_pct)
    hold = ' [scenario input: sale %s]' % ('permitted immediately after purchase - eligibility is NOT verified' if not hold_months else 'only after %g months held' % hold_months)
    out = [dict(key='retain_all', label='Retain all employer shares', espp=True, policy=dict(retain_pct=100.0)),
           dict(key='sell_all_cash', label='Sell employer shares after purchase (proceeds held as cash)' + hold, espp=True, policy=dict(retain_pct=0.0, proceeds='cash', **common)),
           dict(key='retain_pct_cash', label='Retain %g%% of employer shares, sell the rest (proceeds held as cash)' % retain_pct + hold, espp=True,
                policy=dict(retain_pct=float(retain_pct), proceeds='cash', **common)),
           dict(key='stop_espp', label='Stop ESPP; the payroll contribution is not invested or saved (reduced funding)', espp=False, policy={}, funding='reduced'),
           dict(key='stop_redirect', label='Stop ESPP; redirect the same payroll amount into the regular portfolio (pro rata to the strategy allocation)', espp=False, policy={}, redirect=True),
           dict(key='stop_cash', label='Stop ESPP; keep the same payroll amount as cash (no interest assumed)', espp=False, policy={}, cash=True)]
    if reinvest_target:
        out.insert(2, dict(key='sell_all_reinvest', label='Sell employer shares after purchase, reinvest net proceeds in the strategy allocation (explicit scenario)' + hold,
                           espp=True, policy=dict(retain_pct=0.0, proceeds='reinvest', **common)))
        out.insert(4, dict(key='retain_pct_reinvest', label='Retain %g%% of employer shares, sell the rest and reinvest the net proceeds in the strategy allocation' % retain_pct + hold, espp=True,
                           policy=dict(retain_pct=float(retain_pct), proceeds='reinvest', **common)))
    return out


def _wealth(snapshot, extra_cash=0.0, extra_deposits=0.0):
    """Total wealth (investments plus retained cash, as the engine reports it) and its parts, so funding and performance are separate."""
    deposits = (snapshot.get('total_employee_contributions') or 0.0) + extra_deposits
    wealth = snapshot['ending_portfolio_value'] + extra_cash
    start = snapshot.get('starting_portfolio_value') or 0.0
    discount = snapshot.get('estimated_espp_discount_benefit') or 0.0
    return dict(total_wealth=wealth, starting_value=start, employee_deposits=deposits, discount_benefit=discount,
                net_gain_after_deposits=wealth - start - deposits,
                investment_gain_excluding_discount=wealth - start - deposits - discount,
                cash_held=(snapshot.get('dividend_cash_balance') or 0.0) + (snapshot.get('espp_sale_cash_retained') or 0.0) + extra_cash)


DEFAULT_THRESHOLDS = (5.0, 10.0, 15.0, 20.0, 25.0)        # employer-concentration diagnostic thresholds (percent of total wealth); scenario controls, never trading rules


def threshold_key(value):
    """The ONE canonical dictionary key for an employer-concentration threshold: ``'%g' % float(value)`` ('5', '12.5').  ``str(5.0)`` is '5.0', so a lookup that
    formats the threshold any other way silently misses every entry (the v2.3.8-rc1 defect that reported every threshold as "not reached")."""
    return '%g' % float(value)


def threshold_years(trace, thresholds):
    """First year (end of the first pay period) at which the employer security's share of total wealth reaches each threshold, or None when it does not within
    the longest horizon.  A first crossing is never forgotten: exposure that later declines still reports the year it was first reached.  A diagnostic reading
    of a projected path: it triggers nothing and recommends no sale.  Keys are :func:`threshold_key`; a missing path is "unavailable", see :func:`threshold_summary`."""
    path = trace.get('employer_exposure_steps') or []
    out = {}
    for t in thresholds:
        step = next((i + 1 for i, share in enumerate(path) if share >= t), None)
        out[threshold_key(t)] = None if step is None else step / E.PERIODS
    return out


def threshold_summary(trace, thresholds):
    """Everything the exports and the UI need about the employer-exposure path, computed once from the period-by-period ledger:
    ``peak_pct`` / ``peak_year`` (the highest exposure on the path), ``available`` (False when the projection produced no exposure path, which is NOT the same as
    "never reached") and ``years`` (:func:`threshold_years`)."""
    path = trace.get('employer_exposure_steps') or []
    peak = max(path) if path else None
    return dict(available=bool(path), peak_pct=peak, peak_year=(path.index(peak) + 1) / E.PERIODS if path and peak > 0 else None, years=threshold_years(trace, thresholds))      # no peak year when no employer stock was ever owned


def threshold_outcome(row, threshold, horizon=None):
    """(status, year) for one threshold of one ESPP row, tolerant of float, int and string keys.  status is ``reached`` (year given; with a horizon, only when
    the first crossing is within it), ``not_reached`` (the path never gets there, within the horizon when one is given) or ``unavailable`` (no exposure path)."""
    if not row.get('employer_exposure_available', True):
        return 'unavailable', None
    years = {threshold_key(k): v for k, v in (row.get('employer_threshold_years') or {}).items()}
    key = threshold_key(threshold)
    if key not in years:
        return 'unavailable', None
    year = years[key]
    if year is None or (horizon is not None and year > horizon + 1e-9):
        return 'not_reached', None
    return 'reached', year


def run_espp_comparison(inputs, assumptions, amounts, scenario, horizons, *, espp, employer, fund_weights=None, thresholds=DEFAULT_THRESHOLDS, **policy_options):
    rows = []
    reference = None
    total_regular = sum(amounts.values())
    for item in espp_policies(**policy_options):
        stream = espp if item['espp'] else None
        use_amounts, extra_cash_per_year = amounts, 0.0
        if item.get('redirect') and total_regular > 0:
            use_amounts = {t: v * (total_regular + espp['biweekly']) / total_regular for t, v in amounts.items()}     # same dollars, regular portfolio
        if item.get('cash'):
            extra_cash_per_year = espp['biweekly'] * E.PERIODS
        result, trace = L.project(inputs, assumptions, use_amounts, scenario, horizons, espp=stream, employer=employer, espp_policy=item['policy'], fund_weights=fund_weights)
        summary = threshold_summary(trace, thresholds)
        compact = {h: L.compact(s) for h, s in result.items()}
        wealth = {h: _wealth(compact[h], extra_cash=extra_cash_per_year * h, extra_deposits=extra_cash_per_year * h) for h in horizons}
        if item['key'] == 'retain_all':
            reference = compact, wealth
        rows.append(dict(key=item['key'], label=item['label'], policy=item['policy'], participates=item['espp'], horizons=compact, wealth=wealth,
                         funding=('reduced employee funding' if item.get('funding') == 'reduced' else 'same employee dollars'),
                         employer_threshold_years=summary['years'], employer_exposure_available=summary['available'],
                         employer_peak_exposure_pct=summary['peak_pct'], employer_peak_exposure_year=summary['peak_year']))
    for row in rows:
        row['difference_vs_retain_all'] = {h: dict(ending_value=row['horizons'][h]['ending_portfolio_value'] - reference[0][h]['ending_portfolio_value'],
                                                    total_wealth=row['wealth'][h]['total_wealth'] - reference[1][h]['total_wealth'],
                                                    employee_deposits=row['wealth'][h]['employee_deposits'] - reference[1][h]['employee_deposits'],
                                                    net_gain_after_deposits=row['wealth'][h]['net_gain_after_deposits'] - reference[1][h]['net_gain_after_deposits'],
                                                    annual_income=row['horizons'][h]['annual_dividend_income'] - reference[0][h]['annual_dividend_income'],
                                                    employer_exposure_pct=(row['horizons'][h]['employer_exposure_pct'] or 0) - (reference[0][h]['employer_exposure_pct'] or 0))
                                           for h in horizons}
    return dict(rows=rows, not_modelled=ESPP_NOT_MODELLED, hypothetical=True, thresholds=[float(t) for t in thresholds],
                reading_note='Total wealth includes retained cash. Employee deposits show whether a row funds less (stop ESPP) or the same (every other row); the discount benefit is shown apart from deposits, market appreciation and distributions.')


# ----------------------------------------------------------------------------------------------------------------------
# Explaining a uniform-growth gap between two strategies
# ----------------------------------------------------------------------------------------------------------------------
def explain_gap(inputs, scenario, amounts_a, amounts_b, horizon, *, espp=None, employer=None, fund_weights=None, label_a='A', label_b='B',
                method='uniform', evidence=None, user=None, policy=None, method_label=None):
    """Counterfactual runs that remove one driver at a time.  Drivers interact, so the shares are not additive and are reported as
    "how much of the as-is gap disappears"; none of this is a forecast."""
    reference_yield = average_yield(inputs)
    method_label = method_label or {'uniform': 'uniform assumptions'}.get(method, method)

    def default_fn(inputs_, scenario_, employer_yield=None):
        return L.resolve_assumptions(inputs_, scenario_, method, evidence=evidence, user=user, policy=policy, employer_yield=employer_yield, reference_yield=reference_yield)

    def gap(inputs_, scenario_, assumptions_fn=None, espp_=espp, employer_=employer):
        fn = assumptions_fn or default_fn
        outcome = {}
        for key, amt in (('a', amounts_a), ('b', amounts_b)):
            assumptions = fn(inputs_, scenario_)
            emp = None
            if employer_ and espp_ and employer_['ticker'] not in inputs_:
                stub = {employer_['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')}
                emp = dict(employer_, assumption=fn(stub, scenario_, employer_yield=employer_['yield'])[employer_['ticker']])
            result, _ = L.project(inputs_, assumptions, amt, scenario_, (horizon,), espp=espp_, employer=emp, fund_weights=fund_weights)
            outcome[key] = result[horizon]
        return outcome

    def row(name, description, outcome, kind):
        return dict(name=name, description=description, kind=kind, value_a=outcome['a']['ending_portfolio_value'], value_b=outcome['b']['ending_portfolio_value'],
                    value_gap=outcome['a']['ending_portfolio_value'] - outcome['b']['ending_portfolio_value'],
                    income_a=outcome['a']['annual_dividend_income'], income_b=outcome['b']['annual_dividend_income'],
                    income_gap=outcome['a']['annual_dividend_income'] - outcome['b']['annual_dividend_income'])

    base_scenario = dict(scenario)
    rows = [row('As calculated (%s)' % method_label, 'The comparison under the selected assumption set.', gap(inputs, base_scenario), 'baseline')]
    rows.append(row('No distribution growth', 'Distribution growth set to 0%; isolates the dividend-growth assumption.', gap(inputs, dict(base_scenario, dividend_growth=0.0)), 'assumption'))
    rows.append(row('No price appreciation', 'Price growth set to 0%; isolates the capital-appreciation assumption.', gap(inputs, dict(base_scenario, capital_appreciation=0.0)), 'assumption'))
    rows.append(row('Distributions not reinvested (retained as cash)', 'Reinvestment removed.', gap(inputs, dict(base_scenario, reinvest_dividends=False, dividend_cash_policy='retain')), 'assumption'))
    rows.append(row('No growth and no reinvestment', 'Only the starting distributions and the deposits remain: the pure income-stream difference.',
                    gap(inputs, dict(base_scenario, dividend_growth=0.0, capital_appreciation=0.0, reinvest_dividends=False, dividend_cash_policy='retain')), 'assumption'))
    average_yield_ = average_yield(inputs)
    flat = copy.deepcopy(inputs)
    for item in flat.values():
        item['income'] = item['value'] * average_yield_
    flat_employer = dict(employer, **{'yield': average_yield_}, yield_=average_yield_) if employer else None
    rows.append(row('Every security starts at the same yield (%.2f%%)' % (average_yield_ * 100), 'Removes starting-yield differences between the securities (and the asset-allocation tilt they create).',
                    gap(flat, base_scenario, employer_=flat_employer), 'structure'))
    if espp:
        rows.append(row('Without the ESPP stream', 'Removes the identical employer stream from both strategies.', gap(inputs, base_scenario, espp_=None, employer_=None), 'structure'))

    parity = lambda i, sc, employer_yield=None: parity_assumptions(i, sc, average_yield_, employer_yield)
    rows.append(row('Equal total return diagnostic', 'Diagnostic only: every security gets the same total return (scenario price growth + portfolio yield), with price and distribution growing together so '
                    'yields stay constant. A higher yield no longer buys extra total return, so this shows how much of the gap is the uniform-growth yield advantage. Not a forecast.',
                    gap(inputs, base_scenario, assumptions_fn=lambda i, s, employer_yield=None: parity(i, s, employer_yield)), 'diagnostic'))
    sustain = {'type': 'dividend_cut', 'tickers': [t for t, i in inputs.items() if i['kind'] in ('reit', 'covered_call_fund')], 'pct': .25, 'start_year': 1.0, 'duration_years': None, 'recovery_years': 0.0}

    def with_events(inputs_, scenario_, employer_yield=None):
        assumptions = default_fn(inputs_, scenario_, employer_yield)
        for ticker in sustain['tickers']:
            if ticker in assumptions:
                assumptions[ticker]['events'] = [sustain]
        return assumptions
    if sustain['tickers']:
        rows.append(row('REIT and covered-call distributions cut 25% from year 1 (sensitivity)', 'Distribution-sustainability sensitivity, not a prediction.',
                        gap(inputs, base_scenario, assumptions_fn=lambda i, s, employer_yield=None: with_events(i, s, employer_yield)), 'sustainability'))
    steps = [('Starting distributions and deposits only (no growth, no reinvestment)', dict(dividend_growth=0.0, capital_appreciation=0.0, reinvest_dividends=False, dividend_cash_policy='retain')),
             ('+ reinvesting distributions', dict(dividend_growth=0.0, capital_appreciation=0.0, reinvest_dividends=True)),
             ('+ price appreciation', dict(dividend_growth=0.0, capital_appreciation=base_scenario['capital_appreciation'], reinvest_dividends=True)),
             ('+ distribution growth (= as calculated)', dict(dividend_growth=base_scenario['dividend_growth'], capital_appreciation=base_scenario['capital_appreciation'], reinvest_dividends=True))]
    waterfall, previous = [], 0.0
    for name, change in steps:
        outcome = gap(inputs, dict(base_scenario, **change))
        value_gap = outcome['a']['ending_portfolio_value'] - outcome['b']['ending_portfolio_value']
        waterfall.append(dict(step=name, cumulative_value_gap=value_gap, added_by_step=value_gap - previous))
        previous = value_gap
    attribution = []
    plain = default_fn(inputs, base_scenario)
    emp = None
    if employer and espp and employer['ticker'] not in inputs:
        stub = {employer['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')}
        emp = dict(employer, assumption=default_fn(stub, base_scenario, employer['yield'])[employer['ticker']])
    zero, _ = L.project(inputs, plain, {}, base_scenario, (horizon,), espp=espp, employer=emp, fund_weights=fund_weights)
    for ticker in sorted(set(amounts_a) | set(amounts_b)):
        one, _ = L.project(inputs, plain, {ticker: 1.0}, base_scenario, (horizon,), espp=espp, employer=emp, fund_weights=fund_weights)
        value_factor = one[horizon]['ending_portfolio_value'] - zero[horizon]['ending_portfolio_value']
        income_factor = one[horizon]['annual_dividend_income'] - zero[horizon]['annual_dividend_income']
        diff = amounts_a.get(ticker, 0.0) - amounts_b.get(ticker, 0.0)
        yield_ = inputs[ticker]['income'] / inputs[ticker]['value'] if ticker in inputs and inputs[ticker]['value'] else None
        attribution.append(dict(ticker=ticker, kind=(inputs.get(ticker) or {}).get('kind'), starting_yield_pct=yield_ * 100 if yield_ is not None else None, amount_a=amounts_a.get(ticker, 0.0),
                                amount_b=amounts_b.get(ticker, 0.0), difference=diff, value_per_biweekly_dollar=value_factor, income_per_biweekly_dollar=income_factor,
                                value_gap_contribution=diff * value_factor, income_gap_contribution=diff * income_factor))
    base_gap = rows[0]['value_gap']
    for r in rows:
        r['value_gap_change'] = r['value_gap'] - base_gap
        r['share_of_baseline_gap_removed_pct'] = (1 - r['value_gap'] / base_gap) * 100 if base_gap else None
    return dict(horizon=horizon, method=method, method_label=method_label, label_a=label_a, label_b=label_b, rows=rows, waterfall=waterfall, ticker_attribution=attribution, average_starting_yield_pct=average_yield_ * 100,
                note='Drivers interact, so shares are not additive. "Share removed" is the part of the as-calculated gap that disappears when the driver is removed.')


def espp_comparison_lenses(inputs, scenario, amounts, horizons, *, espp, employer, fund_weights=None, evidence=None, method='uniform', user=None, policy=None, **options):
    """The ESPP comparison under the SELECTED projection method (v2.3.7) and, as an explicitly labelled diagnostic, under the equal-total-return lens.

    Before 2.3.7 the first lens was always the uniform method whatever the owner had selected.  Selling employer stock and redeploying the proceeds into a
    higher-yield allocation looks better under uniform growth only because uniform growth pays extra total return for yield; the diagnostic lens removes
    that advantage so the two can be read together."""
    out = {}
    stub = {employer['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')} if employer and employer['ticker'] not in inputs else {}
    reference = average_yield(inputs)
    lenses = [method] + ([] if method == 'equal_total_return' else ['equal_total_return'])
    for lens in lenses:
        assumptions = L.resolve_assumptions(inputs, scenario, lens, evidence=evidence, user=user, policy=policy, reference_yield=reference)
        emp_assumption = L.resolve_assumptions(stub, scenario, lens, evidence=evidence, user=user, policy=policy, employer_yield=employer['yield'], reference_yield=reference) if stub else {}
        emp = dict(employer, assumption=emp_assumption[employer['ticker']]) if stub else employer
        out[lens] = run_espp_comparison(inputs, assumptions, amounts, scenario, horizons, espp=espp, employer=emp, fund_weights=fund_weights, **options)
    out['selected_lens'] = method
    out['lens_note'] = ('Under uniform assumptions a higher yield earns extra total return, which favors selling employer stock and redeploying into higher-yield '
                        'holdings. The equal-total-return lens removes that advantage; compare both before drawing a conclusion. The first lens follows the selected projection method; '
                        'the equal-total-return lens is a diagnostic comparison, not a projection.' if method == 'uniform' else
                        'The first lens follows the selected projection method. The equal-total-return lens is an explicitly labelled diagnostic (every security earns the same total return), '
                        'not a projection; it removes any advantage a higher yield or a higher assumed growth gives to a reallocation.')
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Comparative reading of the stress tests across strategies (v2.3.8)
# ----------------------------------------------------------------------------------------------------------------------
RANK_TOLERANCE_USD = 0.005            # two ending values (or incomes) within half a cent are one rank
RANK_TOLERANCE_PCT = 0.05             # two percentage changes within 0.05 percentage points are one rank (the precision the tables display)
RANK_QUESTIONS = (('ending_wealth', 'Highest ending wealth', 'ending_value', RANK_TOLERANCE_USD),
                  ('ending_income', 'Highest ending dividend income', 'annual_income', RANK_TOLERANCE_USD),
                  ('smallest_wealth_reduction', 'Smallest percentage wealth reduction', 'value_change_pct', RANK_TOLERANCE_PCT),
                  ('smallest_income_reduction', 'Smallest percentage income reduction', 'income_change_pct', RANK_TOLERANCE_PCT))


def _ranked_groups(values, tolerance):
    """Strategies ordered best (largest) first as groups of ties; a value that is None is left out rather than ranked last."""
    items = sorted(((k, v) for k, v in values.items() if v is not None), key=lambda kv: -kv[1])
    groups = []
    for key, value in items:
        if groups and groups[-1]['value'] - value <= tolerance:
            groups[-1]['strategies'].append(key)
        else:
            groups.append(dict(value=value, strategies=[key]))
    return groups


def tally_first_places(scenarios, strategy_keys=None):
    """Tie-aware first-place tally per question, computed from the displayed scenarios' rankings (v2.3.8).

    A first place is *outright* when one strategy alone leads a scenario and *shared* when two or more tie for the lead within the stated rounding tolerance.  Every tied strategy
    receives a first place, so the total number of first-place appearances can exceed the number of scenarios by exactly ``sum(tied strategies - 1)`` over the tied scenarios;
    the numbers are descriptive counts over a fixed list of scenarios, never probabilities.  A scenario in which no strategy has a calculated value for the question is
    ``excluded`` (reported, never ranked)."""
    questions = {}
    for name, *_ in RANK_QUESTIONS:
        outright, shared = {}, {}
        evaluated = excluded = tied = 0
        for entry in scenarios:
            groups = ((entry.get('rankings') or {}).get(name)) or []
            if not groups:
                excluded += 1
                continue
            evaluated += 1
            leaders = groups[0]['strategies']
            if len(leaders) == 1:
                outright[leaders[0]] = outright.get(leaders[0], 0) + 1
            else:
                tied += 1
                for key in leaders:
                    shared[key] = shared.get(key, 0) + 1
        keys = set(outright) | set(shared) | set(strategy_keys or ())
        total = {k: outright.get(k, 0) + shared.get(k, 0) for k in sorted(keys)}
        questions[name] = dict(scenarios=len(scenarios), evaluated=evaluated, excluded=excluded, scenarios_with_tie_for_first=tied, outright={k: outright.get(k, 0) for k in sorted(keys)},
                               shared={k: shared.get(k, 0) for k in sorted(keys)}, total=total, total_first_place_appearances=sum(total.values()),
                               exceeds_scenarios_because_of_ties=sum(total.values()) > evaluated)
    return questions


def compare_stress(stress, horizon):
    """Rank the strategies for EVERY stress scenario on four separate questions, and report the three recovery measures per strategy.

    The questions are kept apart on purpose: the strategy that ends with the most money is usually not the one that lost the least in percentage terms, and a
    strategy is never described as winning "every" scenario unless the complete ranking shows it.  Ranking counts are descriptive of this set of scenarios; they
    are NOT probabilities and carry no likelihood.  ``stress`` maps strategy key -> ``run_stress`` result."""
    rows = {}
    for key, block in (stress or {}).items():
        for row in block.get('stresses') or []:
            entry = rows.setdefault(row['key'], dict(key=row['key'], label=row['label'], group=row['group'], pay_periods_skipped=row.get('pay_periods_skipped'), strategies={}))
            if row.get('status') != 'Calculated':
                entry['strategies'][key] = dict(status=row.get('status'), support=row.get('support'))
                continue
            impact = row['impact'].get(horizon) or row['impact'].get(str(horizon)) or {}
            recovery = row.get('recovery') or {}
            entry['strategies'][key] = dict(
                status='Calculated', support=row.get('support'), ending_value=impact.get('ending_value'), annual_income=impact.get('annual_income'),
                value_change_pct=impact.get('value_change_pct'), income_change_pct=impact.get('income_change_pct'),
                recovery_to_baseline_value=(row.get('value_recovery') or {}).get('status'), recovery_to_baseline_income=(row.get('income_recovery') or {}).get('status'),
                recovery_to_pre_shock_value_including_contributions=(recovery.get('pre_shock_value_including_deposits') or {}).get('status'),
                recovery_to_pre_shock_value_excluding_contributions=(recovery.get('pre_shock_value_excluding_deposits') or {}).get('status'),
                recovery_to_pre_shock_income=(recovery.get('pre_shock_income') or {}).get('status'))
    first_place = {name: {} for name, *_ in RANK_QUESTIONS}
    for entry in rows.values():
        calc = {k: v for k, v in entry['strategies'].items() if v.get('status') == 'Calculated'}
        entry['rankings'] = {}
        for name, _label, field, tolerance in RANK_QUESTIONS:
            groups = _ranked_groups({k: v.get(field) for k, v in calc.items()}, tolerance)
            entry['rankings'][name] = groups
            if groups:
                for k in groups[0]['strategies']:
                    first_place[name][k] = first_place[name].get(k, 0) + 1
    ordered = list(rows.values())
    severe = {}
    for key in (stress or {}):
        worst_v = min(((e['strategies'][key]['value_change_pct'], e) for e in ordered if (e['strategies'].get(key) or {}).get('status') == 'Calculated' and e['strategies'][key].get('value_change_pct') is not None),
                      key=lambda x: x[0], default=None)
        worst_i = min(((e['strategies'][key]['income_change_pct'], e) for e in ordered if (e['strategies'].get(key) or {}).get('status') == 'Calculated' and e['strategies'][key].get('income_change_pct') is not None),
                      key=lambda x: x[0], default=None)
        severe[key] = dict(value=dict(label=worst_v[1]['label'], pct=worst_v[0]) if worst_v else None, income=dict(label=worst_i[1]['label'], pct=worst_i[0]) if worst_i else None)
    leaders = {name: sorted(counts, key=lambda k: (-counts[k], k)) for name, counts in first_place.items()}
    results = [v for e in ordered for v in e['strategies'].values()]
    detail = tally_first_places(ordered, list(stress or {}))
    single = {name: (len(counts) == 1 and sum(1 for e in ordered if e['rankings'].get(name)) == next(iter(counts.values()), 0)) for name, counts in first_place.items()}
    return dict(horizon=horizon, questions={name: label for name, label, *_ in RANK_QUESTIONS}, scenarios=ordered, first_place_counts=first_place, first_place_detail=detail,
                results_not_calculated=sum(1 for v in results if v.get('status') != 'Calculated'), results_with_partial_support=sum(1 for v in results if str(v.get('support') or '').startswith('partial')), leaders=leaders,
                single_leader_in_every_scenario=single, most_severe=severe,
                note='Counts of first places describe only this fixed list of hypothetical scenarios. They are not probabilities, not a forecast and not a ranking of likelihood. A tie for first place counts for every tied strategy, so the total can exceed the number of scenarios.')
