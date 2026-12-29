"""Strategy Lab (v2.3.6): projection methods, strategies, stress tests, ESPP policies and gap explanation.

v2.3.8: ``strategy_set`` builds any number of strategies (A, B, C and the named D..Z) and ``run_lab`` accepts hypothetical securities (zero-value inputs with an
evidence-derived starting yield).  A strategy that cannot be calculated is withheld with its reason, never altered.

Orchestrates ``scenario_engine`` over a captured, resolved portfolio.  Pure and offline; it reads rows, never writes Holdings, and
never applies a recommendation.  Everything it returns is labelled hypothetical.

Projection methods
    uniform         every security receives the scenario's price growth and distribution growth (the v2.3.5 method, kept for comparison)
    evidence_based  per-security values pulled from the scenario value by VERIFIED history, never further than 50 % of the way, and
                    never from history that is missing; fields without evidence keep the scenario value and are labelled so
    user            the owner's own per-security assumptions; fields not specified keep the scenario value and are labelled so
"""
from __future__ import annotations

import contextlib
import contextvars
import copy
import functools
import json
import pickle
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import scenario_engine as E
import security_evidence as V
from financial_calculation_common import number

PERIODS = E.PERIODS
HORIZONS = E.HORIZONS
METHODS = ('uniform', 'evidence_based', 'user', 'equal_total_return')
METHOD_LABELS = {'uniform': 'Uniform assumptions (v2.3.5 comparison)', 'evidence_based': 'Evidence-based, security-specific',
                 'user': 'User-configured, security-specific', 'equal_total_return': 'Equal-total-return diagnostic (not a projection)'}
SCENARIOS = {'Conservative': dict(capital_appreciation=.02, dividend_growth=.01, inflation=.025, reinvest_dividends=True, dividend_cash_policy='retain', contribution_growth=0.0),
             'Moderate': dict(capital_appreciation=.04, dividend_growth=.03, inflation=.025, reinvest_dividends=True, dividend_cash_policy='retain', contribution_growth=0.0),
             'Optimistic': dict(capital_appreciation=.06, dividend_growth=.05, inflation=.025, reinvest_dividends=True, dividend_cash_policy='retain', contribution_growth=0.0)}
UNIFORM_LIMITATION = ('Uniform assumptions give every security the same price and distribution growth, so a higher starting yield is a '
                      'structural advantage in this method. It is retained for comparison, not as a forecast.')
FUTURE_FUND_WEIGHTS_NOTE = ('Future fund sector weights are assumed equal to the current provider-reported weights. This is an assumption, '
                            'not a forecast, and sector exposure is not the same as individual-security overlap (which remains unavailable).')
CENT = Decimal('.01')


# ----------------------------------------------------------------------------------------------------------------------
# Inputs
# ----------------------------------------------------------------------------------------------------------------------
def holding_inputs(holdings, profile=None, research_text=None, evidence=None):
    """Active holdings as the engine needs them, with the application classification of each security."""
    employer = str((profile or {}).get('employer_stock_ticker') or '').strip().upper() or None
    out, missing = {}, []
    for row in holdings or []:
        ticker = str(row.get('ticker', '')).strip().upper()
        shares = number(row.get('shares'))
        if not ticker or shares is None or shares <= 0:
            continue
        value, income = number(row.get('market_value')), number(row.get('annual_income'))
        price = number(row.get('current_price'))
        if value is None and price is not None:
            value = shares * price
        if income is None:
            dps = number(row.get('effective_annual_div_per_share'))
            if dps is None:
                dps = number(row.get('annual_div_per_share'))
            income = shares * dps if dps is not None else None
        if value is None:
            missing.append(ticker + ':market_value')
        if income is None:
            missing.append(ticker + ':annual_income')
        cost = number(row.get('cost_basis'))
        if cost is None:
            cost = number(row.get('amount_invested')) if not row.get('cost_basis_unresolved') else None
        kind = V.classify_security(row, (research_text or {}).get(ticker, ''), employer)
        out[ticker] = dict(ticker=ticker, value=value, income=income, cost=cost, asset_type=str(row.get('asset_type') or 'Unclassified'),
                           sector=str(row.get('sector') or 'Unclassified'), employer=bool(ticker == employer or row.get('employer_stock')),
                           kind=kind['kind'], kind_basis=kind['basis'])
    return out, missing


def _entry(value, method, **extra):
    return dict(value=value, method=method, **extra)


DIVIDEND_TREND_KINDS = ('stock', 'employer_stock', 'reit', 'equity_fund', 'unclassified')
HIGH_YIELD_WARNING_PCT = 10.0
HIGH_PRICE_GROWTH_WARNING = 0.10
HIGH_TOTAL_RETURN_WARNING = 0.15
HIGH_DIVIDEND_GROWTH_WARNING = 0.10
RECENT_CUT_YEARS = 3
CUT_POLICIES = ('cap_zero_recent', 'cap_zero_any', 'none')
DEFAULT_POLICY = dict(history_weight=None, cut_policy='cap_zero_recent')


def normalize_policy(policy):
    """Evidence policy: ``history_weight`` None = the documented default rule (years/20, at most 50%); a number 0..1 fixes the weight for a
    SENSITIVITY run.  ``cut_policy`` (an application assumption, not a documented market rule): 'cap_zero_recent' (default) caps distribution
    growth at 0% when a reduction of more than 5% occurred within the last RECENT_CUT_YEARS (3) complete years of the retrieved history; 'cap_zero_any' caps it
    for a reduction anywhere in the history; 'none' never caps (sensitivity)."""
    out = dict(DEFAULT_POLICY, **(policy or {}))
    if out['history_weight'] is not None and not 0.0 <= float(out['history_weight']) <= 1.0:
        raise E.ScenarioError('history_weight must be between 0 and 1.')
    if out['cut_policy'] not in CUT_POLICIES:
        raise E.ScenarioError('Unknown cut policy: %r' % (out['cut_policy'],))
    return out


def _starting_yield(item, fallback=None):
    """Starting distribution yield of an input.  A held security uses its own income / value; a position that does not exist yet (the zero-share employer or a
    hypothetical security) uses its evidence-derived ``yield``; otherwise ``fallback``.  Nothing is ever defaulted to a typical number."""
    if item.get('value') and item.get('income') is not None:
        return item['income'] / item['value']
    if item.get('yield') is not None:
        return item['yield']
    return fallback


def equal_total_return_assumptions(inputs, scenario, employer_yield=None, reference_yield=None, mode='effective'):
    """DIAGNOSTIC, not a projection method: every security earns the same total return, with price and distributions growing together.

    ``mode='effective'``: the common target is the EFFECTIVE annual total return (scenario price growth + the portfolio's average starting yield) after
    the engine reinvests distributions 26 times a year, so identical dollars end identical whatever the yields.  ``mode='arithmetic'`` adds the yield
    arithmetically (leaves a small residual because high yields compound slightly faster when reinvested)."""
    value = sum(i['value'] for i in inputs.values())
    reference = reference_yield if reference_yield is not None else (sum(i['income'] or 0 for i in inputs.values()) / value if value else 0.0)
    target = (1 + scenario['capital_appreciation'] + reference) ** (1 / 26)
    out = {}
    for ticker, item in inputs.items():
        y = _starting_yield(item, employer_yield)
        if y is None:
            growth = scenario['capital_appreciation']
        elif mode == 'effective':
            growth = (target / (1 + y / 26)) ** 26 - 1
        else:
            growth = scenario['capital_appreciation'] + (reference - y)
        out[ticker] = dict(ticker=ticker, kind=item['kind'], price_growth=growth, dividend_growth=growth, events=[],
                           basis=dict(price_growth=_entry(growth, 'diagnostic equal total return', uniform_fallback=False), dividend_growth=_entry(growth, 'diagnostic equal total return')),
                           notes=[], warnings=[])
    return out


def resolve_assumptions(inputs, scenario, method, *, evidence=None, user=None, employer_yield=None, policy=None, reference_yield=None):
    """Per-security assumption ledger for one method and scenario: value, basis, source, period, freshness.  Never invents."""
    if method not in METHODS:
        raise E.ScenarioError('Unknown projection method: %r' % (method,))
    policy = normalize_policy(policy)
    if method == 'equal_total_return':
        return equal_total_return_assumptions(inputs, scenario, employer_yield, reference_yield=reference_yield)
    out = {}
    for ticker, item in inputs.items():
        cap, div = float(scenario['capital_appreciation']), float(scenario['dividend_growth'])
        row = dict(ticker=ticker, kind=item['kind'], price_growth=cap, dividend_growth=div, events=[],
                   basis=dict(price_growth=_entry(cap, 'scenario value'), dividend_growth=_entry(div, 'scenario value')), notes=[], warnings=[])
        yield_ = _starting_yield(item, employer_yield)
        if method == 'evidence_based':
            record = (evidence or {}).get(ticker) or {}
            state = V.freshness(record) if record else None
            if record:
                fixed = policy['history_weight']
                weight_p = V.credibility_weight(record.get('years_of_prices')) if fixed is None else float(fixed)
                if record.get('price_cagr') is not None:
                    value = cap + weight_p * (record['price_cagr'] - cap)
                    row['price_growth'] = value
                    row['basis']['price_growth'] = _entry(value, 'evidence-weighted', observed=record['price_cagr'], adjusted_observed=record['price_cagr'], weight=weight_p, period_years=record.get('years_of_prices'),
                                                          source=record.get('source'), retrieved_at=record.get('retrieved_at'), freshness=state,
                                                          note='Unadjusted price history only; history is not treated as an expectation.')
                else:
                    row['basis']['price_growth'] = _entry(cap, 'scenario value; no verified price history', uniform_fallback=True, reason=record.get('price_cagr_reason'))
                years = record.get('complete_dividend_years') or 0
                if record.get('dividend_cagr') is not None and item['kind'] not in DIVIDEND_TREND_KINDS:
                    row['basis']['dividend_growth'] = _entry(div, 'scenario value; history not used for this security type', uniform_fallback=True,
                                                             observed=record['dividend_cagr'], source=record.get('source'), retrieved_at=record.get('retrieved_at'), freshness=state,
                                                             reason='Distributions of this fund type follow interest rates or option premiums by design, so their historical trend is shown as an observation and is not extrapolated.')
                elif record.get('dividend_cagr') is not None:
                    weight_d = V.credibility_weight(years) if fixed is None else float(fixed)
                    observed_used = record['dividend_cagr']
                    note = None
                    cut_years = [d['year'] for d in (record.get('reductions_detail') or [])] or ([record['last_reduction_year']] if record.get('last_reduction_year') else [])
                    latest_complete = max((int(y) for y in (record.get('annual_distributions') or {})), default=None)
                    recent = bool(cut_years) and latest_complete is not None and max(cut_years) >= latest_complete - (RECENT_CUT_YEARS - 1)
                    applies = bool(cut_years) and (policy['cut_policy'] == 'cap_zero_any' or (policy['cut_policy'] == 'cap_zero_recent' and recent))
                    if applies and observed_used > 0:
                        note = ('Distribution reduced %d time(s) (latest %s): the history-implied growth is set to 0%% (observed %.2f%%) before weighting. This is an application '
                                'assumption (%s), not a documented market rule and not a forecast that growth stays at zero; it carries the same weight as the rest of the history.'
                                % (record['distribution_reductions'], record.get('last_reduction_year'), observed_used * 100, policy['cut_policy']))
                        observed_used = 0.0
                    elif cut_years:
                        note = ('Distribution reduced %d time(s) (latest %s); %s' % (record['distribution_reductions'], record.get('last_reduction_year'),
                                'not within the last %d complete years, so observed growth is used as recorded.' % RECENT_CUT_YEARS if policy['cut_policy'] == 'cap_zero_recent' and not recent
                                else 'sensitivity setting: cuts do not alter the observed growth.' if policy['cut_policy'] == 'none' else 'observed growth is already at or below 0%.'))
                    value = div + weight_d * (observed_used - div)
                    row['dividend_growth'] = value
                    row['basis']['dividend_growth'] = _entry(value, 'evidence-weighted', observed=record['dividend_cagr'], adjusted_observed=observed_used, weight=weight_d, period_years=years,
                                                             source=record.get('source'), retrieved_at=record.get('retrieved_at'), freshness=state, note=note,
                                                             reductions=record.get('distribution_reductions'))
                else:
                    row['basis']['dividend_growth'] = _entry(div, 'scenario value; no verified distribution history', uniform_fallback=True, reason=record.get('dividend_cagr_reason'))
                if record.get('distribution_cv') is not None:
                    row['income_variability'] = record['distribution_cv']
            else:
                row['basis']['price_growth'] = _entry(cap, 'scenario value; no verified history for this security', uniform_fallback=True)
                row['basis']['dividend_growth'] = _entry(div, 'scenario value; no verified history for this security', uniform_fallback=True)
        elif method == 'user':
            spec = (user or {}).get(ticker) or {}
            if spec.get('price_growth') is not None and spec.get('total_return') is not None:
                raise E.ScenarioError('%s: enter either price growth or total return, not both (that would count distributions twice).' % ticker)
            if spec.get('price_growth') is not None:
                row['price_growth'] = float(spec['price_growth'])
                row['basis']['price_growth'] = _entry(row['price_growth'], 'user-defined price growth')
            elif spec.get('total_return') is not None:
                if yield_ is None:
                    raise E.ScenarioError('%s: a total return cannot be converted without a starting distribution yield.' % ticker)
                row['price_growth'] = E.price_growth_from_total_return(float(spec['total_return']), yield_)
                row['basis']['price_growth'] = _entry(row['price_growth'], 'user-defined total return converted to price growth',
                                                      total_return=float(spec['total_return']), starting_yield=yield_,
                                                      note='Price growth = total return minus the starting yield, so distributions are not counted twice.')
            else:
                row['basis']['price_growth'] = _entry(cap, 'scenario value; not specified by the user')
            if spec.get('dividend_growth') is not None:
                row['dividend_growth'] = float(spec['dividend_growth'])
                row['basis']['dividend_growth'] = _entry(row['dividend_growth'], 'user-defined distribution growth')
            else:
                row['basis']['dividend_growth'] = _entry(div, 'scenario value; not specified by the user')
            row['events'] = [dict(e) for e in spec.get('events', ())]
        for field in ('price_growth', 'dividend_growth'):
            if not -0.99 < row[field] < 1.0:
                raise E.ScenarioError('%s: %s must be between -99%% and 100%%.' % (ticker, field))
        if yield_ is not None and yield_ * 100 >= HIGH_YIELD_WARNING_PCT:
            row['warnings'].append('Starting yield %.1f%% is unusually high. Compounding a distribution this size for decades (with reinvestment) can create returns that '
                                   'markets rarely sustain; distribution cuts are common at such yields. Treat long-horizon results as illustrative and review the stress tests.' % (yield_ * 100))
        if row['price_growth'] > HIGH_PRICE_GROWTH_WARNING:
            row['warnings'].append('Assumed price growth of %.1f%% a year held for the whole horizon is far above long-run market experience.' % (row['price_growth'] * 100))
        if yield_ is not None and row['price_growth'] + yield_ > HIGH_TOTAL_RETURN_WARNING:
            row['warnings'].append('Implied total return (price growth plus starting yield) of %.1f%% a year is very high for a 20-year horizon.' % ((row['price_growth'] + yield_) * 100))
        if row['dividend_growth'] > HIGH_DIVIDEND_GROWTH_WARNING:
            row['warnings'].append('Assumed distribution growth of %.1f%% a year is high; few issuers sustain it for decades.' % (row['dividend_growth'] * 100))
        _yield_path_warning(row, yield_, ((evidence or {}).get(ticker) or {}).get('yield_history'))
        _total_return_gap_warning(row, yield_, (evidence or {}).get(ticker) or {})
        out[ticker] = row
    return out


TOTAL_RETURN_GAP_WARNING = 0.05     # warn when the modelled total return exceeds the observed one by more than five percentage points


def _total_return_gap_warning(row, starting_yield, record):
    """Compare the modelled annual total return (price growth + today's yield) with the total return the stored history actually produced (distributions reinvested).
    A large positive gap means the projection assumes the security will do much better than it has; it is shown, never corrected."""
    observed = record.get('total_return_cagr_derived') if record else None
    if observed is None or starting_yield is None:
        return
    modelled = row['price_growth'] + starting_yield
    row['modelled_total_return'] = dict(modelled=modelled, observed=observed, gap=modelled - observed)
    if modelled - observed > TOTAL_RETURN_GAP_WARNING:
        median = (record.get('yield_history') or {}).get('median')
        text = ('Modelled annual total return (price growth %.1f%% plus today\'s yield %.1f%% = %.1f%%) is %.1f points above the %.1f%% a year this security actually returned over its stored '
                'history (distributions reinvested).' % (row['price_growth'] * 100, starting_yield * 100, modelled * 100, (modelled - observed) * 100, observed * 100))
        if median and starting_yield > 1.2 * median:
            text += ' Today\'s yield is well above the %.1f%% median trailing yield of that history, and the projection keeps paying it.' % (median * 100)
        row['warnings'].append(text)


YIELD_PATH_YEARS = (5, 10, 20)
YIELD_RISE_WARNING = 1.25      # warn when the modelled yield rises to more than 125% of today's


def _yield_path_warning(row, starting_yield, history):
    """The modelled yield at any date is starting yield x ((1+distribution growth)/(1+price growth))^years.  When distributions are assumed to hold up better
    than the price, that ratio exceeds 1 and the yield rises every year.  That is arithmetically valid, but economically it is the pattern that usually
    precedes a distribution cut, so it is shown as a visible warning.  Nothing is capped or altered; the warning is informational."""
    if not starting_yield or starting_yield <= 0:
        return
    ratio = (1 + row['dividend_growth']) / (1 + row['price_growth'])
    path = {str(y): starting_yield * ratio ** y for y in YIELD_PATH_YEARS}
    maximum = (history or {}).get('maximum')
    exceeds = None
    if maximum and ratio > 1:
        import math
        exceeds = max(0.0, math.log(maximum / starting_yield) / math.log(ratio)) if maximum > starting_yield else 0.0
    row['projected_yield'] = dict(start=starting_yield, years=path, ratio_per_year=ratio, historical_maximum=maximum,
                                  historical_median=(history or {}).get('median'), years_until_history_maximum_exceeded=exceeds)
    if ratio > 1 and path['20'] > starting_yield * YIELD_RISE_WARNING:
        text = ('Modelled yield rises from %.1f%% to %.1f%% after 10 years and %.1f%% after 20 years, because distributions are assumed to grow %.2f%% a year while the price '
                'changes %.2f%% a year. This is arithmetically valid but economically questionable: a yield that keeps rising while the price falls is the pattern that usually '
                'precedes a distribution cut, and reinvestment at that yield compounds the effect. '
                % (starting_yield * 100, path['10'] * 100, path['20'] * 100, row['dividend_growth'] * 100, row['price_growth'] * 100))
        if maximum:
            text += ('The highest trailing yield in the retrieved history was %.1f%%%s.'
                     % (maximum * 100, '; the modelled yield passes it after about %.1f years' % exceeds if exceeds and exceeds > 0 and path['20'] > maximum
                        else '; the modelled yield already exceeds it' if exceeds == 0 and path['20'] > maximum else ''))
        else:
            text += 'No yield history is stored for this security, so the modelled yield cannot be compared with its past range.'
        basis = row.get('basis') or {}
        if (basis.get('dividend_growth') or {}).get('uniform_fallback') and not (basis.get('price_growth') or {}).get('uniform_fallback'):
            text += (' Here the distribution growth is a uniform fallback (history is not used for this security type) while the price growth comes from history, so the two '
                     'assumptions do not share a basis and the rising yield is partly an artefact of mixing them.')
        row['warnings'].append(text)


def build_specs(inputs, assumptions, employer_spec=None):
    """Engine specs from inputs and assumptions.  A zero-share employer gets a spec from its labelled yield, never from invented data."""
    specs = {}
    for ticker, item in inputs.items():
        a = assumptions[ticker]
        specs[ticker] = dict(value=item['value'], income=item['income'], asset_type=item['asset_type'], sector=item['sector'], cost=item['cost'],
                             employer=item['employer'], price_growth=a['price_growth'], dividend_growth=a['dividend_growth'], events=a['events'], kind=item['kind'])
        if not item['value'] and item.get('yield') is not None:        # hypothetical position: starts empty, only its evidence-derived yield is known
            specs[ticker]['yield'] = item['yield']
    if employer_spec and employer_spec['ticker'] not in specs:
        a = employer_spec['assumption']
        specs[employer_spec['ticker']] = dict(value=0.0, income=0.0, asset_type='Stock', sector=employer_spec.get('sector') or 'Unclassified', cost=0.0, employer=True,
                                              price_growth=a['price_growth'], dividend_growth=a['dividend_growth'], events=a['events'], kind='employer_stock',
                                              **{'yield': employer_spec['yield']})
    return specs


def employer_setup(payload, inputs):
    """ESPP stream and employer sleeve from the captured payload, or (None, reason).  Missing evidence is never replaced by zero."""
    from portfolio_strategy import espp_inputs
    info = espp_inputs(payload)
    if info is None:
        return None, None, 'No active ESPP stream.'
    if info.get('yield') is None:
        return None, None, 'Employer dividend yield unavailable; ESPP purchases omitted from every strategy.'
    sector = (payload.get('employer_security') or {}).get('sector')
    for row in payload.get('holdings') or []:
        if str(row.get('ticker', '')).strip().upper() == info['ticker'] and row.get('sector') not in (None, '', 'Unclassified'):
            sector = row.get('sector')
    return dict(ticker=info['ticker'], biweekly=info['biweekly'], discount_pct=info['discount_pct'], months=info['months']), \
        dict(ticker=info['ticker'], yield_=info['yield'], basis=info.get('basis'), sector=sector, **{'yield': info['yield']}), None


# ----------------------------------------------------------------------------------------------------------------------
# Strategies and budget validation
# ----------------------------------------------------------------------------------------------------------------------
def _cents(value):
    try:
        return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return None


def validate_alternative(amounts, budget, eligible):
    """Validate a user-defined regular allocation against the saved budget; nothing is written anywhere.

    Returns dict(ok, errors, amounts, total, budget, unallocated)."""
    errors, clean = [], {}
    budget_c = _cents(budget)
    if budget_c is None or budget_c <= 0:
        errors.append('No saved regular contribution budget is available to validate against.')
    total = Decimal('0')
    for raw_ticker, raw in (amounts or {}).items():
        ticker = str(raw_ticker).strip().upper()
        value = _cents(raw) if raw not in (None, '') else Decimal('0')
        if value is None or not value.is_finite():
            errors.append('%s: the amount is not a number.' % ticker)
            continue
        if value < 0:
            errors.append('%s: amounts cannot be negative.' % ticker)
            continue
        if value == 0:
            continue
        if ticker not in eligible:
            errors.append('%s: not an active holding eligible for the regular contribution stream.' % ticker)
            continue
        clean[ticker] = float(value)
        total += value
    if budget_c is not None and total > budget_c:
        errors.append('The allocation (%s) exceeds the saved biweekly budget (%s) by %s.' % (total, budget_c, total - budget_c))
    unallocated = float(budget_c - total) if budget_c is not None and total <= budget_c else 0.0
    return dict(ok=not errors, errors=errors, amounts=clean if not errors else {}, total=float(total), budget=float(budget_c) if budget_c is not None else None,
                unallocated=unallocated)


def strategy_set(payload, comparison_rows=None, user_amounts=None, *, custom=None, meta=None, hypothetical=None):
    """Every strategy the Lab can compare, with the reason any requested strategy had to be withheld (v2.3.8).

    A (current saved contributions) and B (latest saved AI recommendation) are read-only views of saved data.  C is the user-defined alternative kept in the
    settings file (``user_amounts``); ``custom`` is a list of named strategies D..Z from ``lab_strategies``.  A hypothetical allocation may fund a registered
    hypothetical security (``hypothetical`` is the ``lab_hypothetical`` registry) only when its evidence is usable; otherwise the strategy is withheld
    with the missing evidence named.  Nothing is written anywhere and nothing is applied to Holdings.

    Returns (strategies, issues, budget, check_c).  ``strategies`` is an ordered dict key -> dict(label, short, description, amounts, source, custom,
    hypothetical); ``issues`` maps a withheld strategy key to dict(label, errors)."""
    import lab_strategies as S
    import lab_hypothetical as H
    from portfolio_strategy import current_contributions
    profile = payload.get('investor_profile') or {}
    holdings = payload.get('holdings') or []
    current_rows = current_contributions(holdings, profile)
    eligible = {r['ticker'] for r in current_rows if r['eligible']}
    current = {r['ticker']: r['current_biweekly'] for r in current_rows if r['eligible'] and r['current_biweekly']}
    meta_c = (meta or {}).get('C') or {}
    registry = (hypothetical or {}).get('securities') or {}
    held = {str(r.get('ticker', '')).strip().upper() for r in holdings}
    usable = {t for t, r in registry.items() if r.get('status') == 'usable' and t not in held}
    blocked = {t: r for t, r in registry.items() if r.get('status') != 'usable' and t not in held}
    strategies = {'A': dict(label='Current saved contributions', short='Current contributions', description='', amounts=current, source='saved Holdings settings', custom=False, hypothetical=[])}
    if comparison_rows:
        recommended = {r['ticker']: r['recommended_biweekly'] for r in comparison_rows if r.get('in_regular_stream') and r.get('recommended_biweekly')}
        strategies['B'] = dict(label='AI-recommended contributions', short='AI-recommended', description='', amounts=recommended, source='saved AI assessment (not applied)', custom=False, hypothetical=[])
    budget = number(profile.get('regular_biweekly_contribution'))
    issues, check_c = {}, None

    def checked(key, label, short, description, amounts, source, is_custom):
        wanted_blocked = sorted(t for t, a in (amounts or {}).items() if t in blocked and a not in (None, '', 0, 0.0, '0'))
        check = S.check_allocation(amounts, budget, eligible, usable | set(blocked))
        errors = list(check['errors'])
        for t in wanted_blocked:
            errors.append('%s: evidence is incomplete (missing %s), so this strategy is withheld rather than estimated.' % (t, '; '.join(blocked[t].get('missing') or ['evidence'])))
        if errors:
            issues[key] = dict(label=label, errors=errors)
        else:
            strategies[key] = dict(label=label, short=short, description=description, amounts=check['amounts'], source=source, custom=is_custom,
                                   hypothetical=check['hypothetical_used'])
        return check

    if user_amounts is not None:
        name = meta_c.get('name') or S.DEFAULT_NAMES['C']
        check_c = checked('C', name, name if meta_c.get('name') else S.SHORT_NAMES['C'], meta_c.get('description') or '', user_amounts, 'your alternative (not saved to Holdings)', False)
    for item in custom or []:
        checked(item['key'], item['name'], item['name'], item.get('description') or '', item.get('amounts') or {},
                'hypothetical strategy "%s" (not saved to Holdings)' % item['name'], True)
    ordered = {k: strategies[k] for k in sorted(strategies)}
    return ordered, issues, budget, check_c


def strategy_inputs(payload, comparison_rows=None, user_amounts=None, **named):
    """Current / AI-recommended / user strategies as ticker -> biweekly dollars (the saved values are only ever read).

    The v2.3.7 return shape (strategies, check of C, budget) is kept; named strategies and hypothetical securities are optional keyword arguments
    (see ``strategy_set``) and withheld strategies are reported by ``strategy_set`` itself."""
    strategies, _issues, budget, check = strategy_set(payload, comparison_rows, user_amounts, **named)
    if check is not None and not check['ok']:
        return strategies, dict(check, ok=False), budget
    if check is not None:
        check = dict(check, ok=True)
    return strategies, check, budget


# ----------------------------------------------------------------------------------------------------------------------
# Running
# ----------------------------------------------------------------------------------------------------------------------
def compact(snapshot, *, keep_path=False):
    """Storage-sized view of one snapshot (drops the per-ticker dictionaries)."""
    drop = {'income_by_ticker', 'weights_pct', 'income_share_pct', 'holdings_detail'}
    out = {k: v for k, v in snapshot.items() if k not in drop and (keep_path or k != 'path')}
    return out


_MEMO = contextvars.ContextVar('strategy_lab_simulation_memo', default=None)


@contextlib.contextmanager
def simulation_memo():
    """Within one calculation (one ``build_lab_package`` or ``build_selection_sections`` call, one browser session, one thread of work) an identical projection is
    simulated once (v2.3.8 performance).  The memo key is the COMPLETE input of the projection (every argument, in order), so a hit can only return what a fresh run would
    return; the stored result is private to the memo (pickled bytes) and every caller receives its own copy, so no caller can alter another's numbers.  The memo is discarded when the
    calculation ends: nothing is shared between calculations, sessions or evidence versions, and nothing is ever kept across a refresh."""
    if _MEMO.get() is not None:                      # a calculation that contains another one (the package contains its selection sections) shares one memo
        yield _MEMO.get()
        return
    token = _MEMO.set({'results': {}, 'hits': 0, 'misses': 0})
    try:
        yield _MEMO.get()
    finally:
        _MEMO.reset(token)


def memoized_calculation(function):
    """Run ``function`` inside ``simulation_memo()`` (see there)."""
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with simulation_memo():
            return function(*args, **kwargs)
    return wrapper


def _memo_key(*parts):
    try:
        return json.dumps(parts, default=repr, allow_nan=True)             # insertion order is part of the key: float sums are order-sensitive, so a different order is a different run
    except (TypeError, ValueError):
        return None


def project(inputs, assumptions, amounts, scenario, horizons, *, espp=None, employer=None, espp_policy=None, events=(), fund_weights=None, start_cash=0.0):
    memo = _MEMO.get()
    key = _memo_key(inputs, assumptions, amounts, scenario, horizons, espp, employer, espp_policy, events, fund_weights, start_cash) if memo is not None else None
    if key is not None and key in memo['results']:
        memo['hits'] += 1
        return pickle.loads(memo['results'][key])
    specs = build_specs(inputs, assumptions, employer)
    result, trace = E.simulate(specs, amounts, scenario, horizons, espp=espp, espp_policy=espp_policy, events=events, fund_weights=fund_weights, start_cash=start_cash)
    if key is not None:
        memo['misses'] += 1
        memo['results'][key] = pickle.dumps((result, trace), protocol=pickle.HIGHEST_PROTOCOL)      # a private, immutable copy (bytes): each hit unpickles its own object
    return result, trace


def combined_inputs(payload, strategies, *, research_text=None, hypothetical=None):
    """(inputs, missing, hypothetical_inputs): the actual holdings plus a zero-value input for every hypothetical security that at least one compared strategy funds.

    The hypothetical inputs exist only inside the projection: ``holding_inputs`` (and everything that reports the ACTUAL portfolio) never sees them."""
    import lab_hypothetical as H
    inputs, missing = holding_inputs(payload.get('holdings'), payload.get('investor_profile') or {}, research_text)
    hypo = H.inputs_for(hypothetical, H.used_by(strategies, hypothetical), held=inputs) if hypothetical else {}
    return dict(inputs, **hypo), missing, hypo


def run_lab(payload, *, strategies, methods=('uniform', 'evidence_based'), scenarios=None, horizons=HORIZONS, evidence=None, user_assumptions=None,
            fund_weights=None, research_text=None, espp_policy=None, employer_spec_override=None, policy=None, hypothetical=None):
    """Every strategy under every method and scenario with identical conditions.  Returns a JSON-serialisable package."""
    scenarios = scenarios or SCENARIOS
    profile = payload.get('investor_profile') or {}
    inputs, missing, hypo = combined_inputs(payload, strategies, research_text=research_text, hypothetical=hypothetical)
    package = dict(schema_version='lab-1', status='Calculated', evidence_policy=normalize_policy(policy), missing_inputs=sorted(set(missing)), horizons=list(horizons), methods={}, strategies={},
                   notes=[FUTURE_FUND_WEIGHTS_NOTE, UNIFORM_LIMITATION, 'Hypothetical scenarios, not forecasts or guarantees; no fees, taxes or transaction costs are modelled.'],
                   classification={t: dict(kind=i['kind'], basis=i['kind_basis']) for t, i in inputs.items()})
    if missing or not inputs:
        package.update(status='Insufficient data')
        package['notes'].append('Required captured values are missing; nothing was substituted.')
        return package
    espp, employer, espp_reason = employer_setup(payload, inputs)
    package['espp'] = dict(included=espp is not None, reason=espp_reason, basis=(employer or {}).get('basis'), yield_=(employer or {}).get('yield'))
    package['hypothetical_securities'] = {t: dict(name=i.get('name'), asset_type=i['asset_type'], kind=i['kind'], starting_yield=i.get('yield'), starting_value=0.0, starting_cost=0.0,
                                                  note='Hypothetical: zero actual ownership, no cost and no transactions; it only receives the contributions a strategy assigns to it.') for t, i in hypo.items()}
    for key, item in strategies.items():
        package['strategies'][key] = dict(label=item['label'], short=item.get('short') or item['label'], description=item.get('description') or '', custom=bool(item.get('custom')),
                                          hypothetical=list(item.get('hypothetical') or []), amounts=item['amounts'], source=item['source'], total_biweekly=sum(item['amounts'].values()))
    for method in methods:
        if method == 'user' and not user_assumptions:
            package['methods'][method] = dict(status='Not configured', note='No user-defined security assumptions have been saved.', scenarios={})
            continue
        package['methods'][method] = dict(label=METHOD_LABELS[method], scenarios={}, status='Calculated')
        covered = set()
        for name, scenario in scenarios.items():
            try:
                assumptions = resolve_assumptions(inputs, scenario, method, evidence=evidence, user=user_assumptions, policy=policy)
                reference = sum(i['income'] or 0 for i in inputs.values()) / sum(i['value'] for i in inputs.values())
                emp = None
                if employer:
                    emp_assumption = resolve_assumptions({employer['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')}, scenario, method,
                                                         evidence=evidence, user=user_assumptions, employer_yield=employer['yield'], policy=policy, reference_yield=reference)[employer['ticker']]
                    emp = dict(employer, assumption=emp_assumption)
                    assumptions_all = dict(assumptions, **{employer['ticker']: emp_assumption}) if employer['ticker'] not in assumptions else assumptions
                else:
                    assumptions_all = assumptions
                runs = {}
                for key, item in strategies.items():
                    result, _trace = project(inputs, assumptions, item['amounts'], scenario, horizons, espp=espp, employer=emp,
                                             espp_policy=espp_policy, fund_weights=fund_weights)
                    runs[key] = {h: compact(snap, keep_path=(h == max(horizons))) for h, snap in result.items()}
                package['methods'][method]['scenarios'][name] = dict(assumptions=_ledger(assumptions_all), strategies=runs, scenario=scenario)
                covered |= {t for t, a in assumptions.items() if any(b['method'].startswith(('evidence', 'user')) for b in a['basis'].values())}
            except E.ScenarioError as error:
                package['methods'][method]['scenarios'][name] = dict(status='Invalid input', error=str(error))
        package['methods'][method]['evidence_coverage'] = dict(securities=len(inputs), securities_with_security_specific_assumptions=len(covered), tickers=sorted(covered))
        if method == 'equal_total_return':
            package['methods'][method]['note'] = ('Diagnostic, not a projection: every security is given the same total return (scenario price growth plus the portfolio average starting yield), so identical '
                                                  'dollars end with identical value and only income and its composition differ. Use it to see how much of a difference between strategies is only the yield advantage built into uniform growth.')
        if method == 'evidence_based':
            n = len(covered)
            if not n:
                package['methods'][method]['note'] = ('No verified price or distribution history is stored for any held security, so every assumption '
                                                      'equals the scenario value and this method matches the uniform method. Refresh security evidence to populate it.')
            elif n < len(inputs):
                package['methods'][method]['note'] = ('%d of %d securities have verified history; the others keep the scenario value (shown per security).' % (n, len(inputs)))
    return package


def _ledger(assumptions):
    return {t: dict(kind=a['kind'], price_growth=a['price_growth'], dividend_growth=a['dividend_growth'], events=a['events'], basis=a['basis'],
                    income_variability=a.get('income_variability'), warnings=a.get('warnings', []), projected_yield=a.get('projected_yield'), modelled_total_return=a.get('modelled_total_return')) for t, a in assumptions.items()}
