"""Security-specific scenario engine (v2.3.6).

v2.3.8: a contribution pause names its stream (``both``, ``regular`` or ``espp``), the trace records the employer share of wealth per step, and the per-step event
lookups are prepared once per simulation (identical results, less work).

A deterministic, offline, per-security projection ledger.  Everything is hypothetical: nothing here forecasts, calls a
provider, changes Holdings or applies a recommendation.

Model (26 end-of-period steps a year, the same timing as the v2.3.5 ledgers):

* Every security is a *price index* ``p`` (1.0 today) and a *dividend per unit* ``d`` (the current yield today).  A holding worth
  ``V`` today owns ``V`` units, so value = units * p and income = units * d.
* ``price_growth``    is annual PRICE appreciation only.
* ``dividend_growth`` is annual growth of the distribution PER UNIT.  Distributions are paid in addition to price change, so
  total return = price change + distributions and nothing is counted twice.  A security-level ``total_return`` input is
  converted to price growth (total return minus the starting yield) before it is used - see ``price_growth_from_total_return``.
* Events (distribution cuts/suspensions, price shocks, contribution pauses, zero-dividend-growth windows) are explicit, timed and
  can recover linearly; nothing is assigned a probability.
* Each period: (1) prices and distributions update, (2) capital gain on units held, (3) distributions on units held at the start of
  the period are reinvested / retained as cash / withdrawn, (4) scheduled ESPP sales, (5) deposits (regular, then ESPP payroll and
  purchase).  Units bought this period earn nothing until the next one.
* Exact reconciliation:  ending = start + regular + ESPP payroll + discount benefit + capital gain + distributions
  - withdrawn distributions - sale costs and taxes.  Reinvestment and sales only move money between lots and cash.
"""
from __future__ import annotations

import math

import sector_taxonomy as T

PERIODS = 26
HORIZONS = (1, 3, 5, 10, 15, 20)
FUND_TYPES = ('ETF', 'Bond Fund', 'CEF', 'Mutual Fund', 'MUTUALFUND')
INCOME_TARGETS = (12000.0, 24000.0, 36000.0, 60000.0)


PAUSE_STREAMS = ('both', 'regular', 'espp')


class ScenarioError(ValueError):
    """Invalid scenario input (never silently repaired)."""


def price_growth_from_total_return(total_return, starting_yield):
    """Total return = price change + distributions, so price growth = total return - the starting distribution yield.

    Using a total-return number as price growth while also paying distributions would count them twice."""
    return float(total_return) - float(starting_yield)


# ----------------------------------------------------------------------------------------------------------------------
# Events
# ----------------------------------------------------------------------------------------------------------------------
def window_multiplier(step, pct, start_step, duration_steps, recovery_steps):
    """Multiplier (1 - pct at full effect).  ``duration_steps=None`` is permanent unless ``recovery_steps`` brings it back.

    Full effect from ``start_step`` for ``duration_steps`` (0 = an instantaneous shock); afterwards a straight-line recovery over
    ``recovery_steps`` back to 1.0; with no recovery a finite duration simply ends and a missing duration never ends."""
    if step < start_step:
        return 1.0
    full = 1.0 - pct
    if duration_steps is None and not recovery_steps:
        return full
    begin_recovery = start_step + (duration_steps or 0)
    if step < begin_recovery:
        return full
    if recovery_steps:
        progress = min(1.0, (step - begin_recovery) / float(recovery_steps))
        return full + (1.0 - full) * progress
    return 1.0


def normalize_event(event):
    """Validate one event dict; times are given in years (the engine converts to steps)."""
    kind = event.get('type')
    if kind not in ('dividend_cut', 'price_shock', 'contribution_pause', 'zero_dividend_growth'):
        raise ScenarioError('Unsupported event type: %r' % (kind,))
    out = dict(event)
    out['start_step'] = int(round(float(event.get('start_year', 0)) * PERIODS))
    duration = event.get('duration_years')
    out['duration_steps'] = None if duration is None else int(round(float(duration) * PERIODS))
    out['recovery_steps'] = int(round(float(event.get('recovery_years', 0) or 0) * PERIODS))
    if out['start_step'] < 0 or (out['duration_steps'] is not None and out['duration_steps'] < 0) or out['recovery_steps'] < 0:
        raise ScenarioError('Event timing must not be negative.')
    if kind in ('dividend_cut', 'price_shock'):
        pct = float(event.get('pct', 0))
        if not -1 <= pct <= 1:
            raise ScenarioError('Event percentage must be a fraction between -1 and 1 (negative means an increase).')
        out['pct'] = pct
    if kind in ('contribution_pause', 'zero_dividend_growth') and out['duration_steps'] is None:
        raise ScenarioError('%s needs a duration.' % kind)
    if kind == 'contribution_pause':
        # v2.3.8: a pause can stop the regular stream, the ESPP payroll stream, or both (the v2.3.7 default).  Investment contributions only.
        streams = event.get('streams', 'both')
        if streams not in PAUSE_STREAMS:
            raise ScenarioError('Unknown contribution stream: %r' % (streams,))
        out['streams'] = streams
    return out


def _applies(event, ticker):
    targets = event.get('tickers')
    return targets is None or ticker in targets


# ----------------------------------------------------------------------------------------------------------------------
# Sector exposure
# ----------------------------------------------------------------------------------------------------------------------
def _is_real_estate(name):
    return T.is_real_estate(name)


def real_estate_split(values, specs, fund_weights):
    """Direct real-estate holdings (by their own sector) and the real-estate share of fund look-through, in dollars.  Each dollar once."""
    direct = under = 0.0
    for ticker, value in values.items():
        spec = specs.get(ticker) or {}
        weights = (fund_weights or {}).get(ticker) if spec.get('asset_type') in FUND_TYPES else None
        if weights:
            fractions = T.assess_fund_weights_cached(weights)['fractions']       # same assessment as ``fund_fractions`` (memoized, read-only)
            under += value * fractions.get('Real Estate', 0.0)
        elif spec.get('asset_type') not in FUND_TYPES and _is_real_estate(spec.get('sector') or ''):
            direct += value
    return direct, under


def sector_exposure(values, specs, fund_weights, cash=0.0, issues=None):
    """Direct sector value plus provider fund look-through; each dollar once; unresolved and cash stay visible.

    Employer stock is classified in its own economic sector (employer ownership is reported separately)."""
    totals, unresolved = {}, 0.0
    for ticker, value in values.items():
        spec = specs.get(ticker) or {}
        weights = (fund_weights or {}).get(ticker) if spec.get('asset_type') in FUND_TYPES else None
        if weights:
            assessed = T.assess_fund_weights_cached(weights)             # 'realestate' (provider) and 'Real Estate' (direct) are one sector; invalid weights are never repaired
            fractions, resolved = assessed['fractions'], assessed['resolved']
            if assessed['status'] != 'ok' and issues is not None:
                issues.append(dict(ticker=ticker, status=assessed['status'], reason=assessed['reason']))
            for sector, fraction in fractions.items():
                totals[sector] = totals.get(sector, 0.0) + value * fraction
            if resolved < 1:
                unresolved += value * max(0.0, 1 - resolved)
        elif spec.get('asset_type') in FUND_TYPES:
            unresolved += value
        else:
            sector = T.canonical_sector(spec.get('sector')) if T.canonical_sector(spec.get('sector')).lower() not in ('', 'unclassified', 'unknown') else T.UNCLASSIFIED_DIRECT
            totals[sector] = totals.get(sector, 0.0) + value
    if unresolved:
        totals[T.UNRESOLVED_FUND] = unresolved
    if cash:
        totals[T.CASH] = cash
    return totals


# ----------------------------------------------------------------------------------------------------------------------
# Simulation
# ----------------------------------------------------------------------------------------------------------------------
def simulate(specs, amounts, scenario, horizons=HORIZONS, *, espp=None, espp_policy=None, events=(), fund_weights=None,
             start_cash=0.0):
    """Project one strategy.

    ``specs``    ticker -> dict(value, income, asset_type, sector, cost (or None), employer (bool), price_growth, dividend_growth,
                 events (security-level, same format as ``events``), yield (only for a position that is not held yet))
    ``amounts``  ticker -> regular biweekly dollars.
    ``scenario`` dict(inflation, reinvest_dividends, dividend_cash_policy, contribution_growth)
    ``espp``     None or dict(ticker, biweekly, discount_pct, months).
    ``espp_policy`` dict(retain_pct=100, sell_hold_months=0, proceeds='cash'|'reinvest', transaction_cost_pct=0.0,
                 tax_pct_on_gain=0.0, stop_after_years=None)
    """
    horizons = tuple(sorted(set(int(h) for h in horizons)))
    reinvest = bool(scenario.get('reinvest_dividends', True))
    cash_policy = scenario.get('dividend_cash_policy', 'retain')
    contribution_growth = float(scenario.get('contribution_growth', 0.0) or 0.0)
    inflation = float(scenario.get('inflation', 0.0))
    policy = dict(retain_pct=100.0, sell_hold_months=0, proceeds='cash', transaction_cost_pct=0.0, tax_pct_on_gain=0.0, stop_after_years=None)
    policy.update(espp_policy or {})
    if not 0 <= policy['retain_pct'] <= 100:
        raise ScenarioError('Retained employer share percentage must be between 0 and 100.')
    event_list = [normalize_event(e) for e in events]
    employer = espp['ticker'] if espp else next((t for t, s in specs.items() if s.get('employer')), None)
    if espp and espp['ticker'] not in specs:
        raise ScenarioError('The employer security needs an assumption record even when no shares are held.')

    state = {}
    for ticker, spec in specs.items():
        value, income = float(spec['value']), float(spec['income'])
        yield_ = income / value if value > 0 else spec.get('yield')
        state[ticker] = dict(trend_p=1.0, trend_d=1.0, p=1.0, d=(yield_ or 0.0), d0=(yield_ or 0.0), yield_=yield_, units=[], deposited=0.0, reinvested=0.0,
                             # v2.3.8 rc2 per-security ledger (bookkeeping only; no calculation reads these): ESPP payroll converted to shares, the discount benefit received as shares,
                             # sale proceeds reinvested INTO this security, gross sales OUT of it, and the price gain on the units held through each step
                             espp_payroll=0.0, espp_benefit=0.0, sale_in=0.0, sale_out=0.0, gain=0.0,
                             cg=(1 + float(spec['price_growth'])) ** (1.0 / PERIODS), dg=(1 + float(spec['dividend_growth'])) ** (1.0 / PERIODS),
                             own=[normalize_event(e) for e in spec.get('events', ())])
        if value > 0:
            state[ticker]['units'].append(dict(kind='base', units=value, cost=spec.get('cost')))
    start_value = sum(float(s['value']) for s in specs.values()) + start_cash
    start_income = sum(float(s['income']) for s in specs.values())
    known_cost = all(s.get('cost') is not None for s in specs.values() if float(s['value']) > 0)
    start_cost = sum(float(s['cost']) for s in specs.values() if float(s['value']) > 0 and s.get('cost') is not None) if known_cost else None
    base_income_start = start_income

    cash_dividends = cash_sales = payroll = 0.0
    totals = dict(regular=0.0, espp=0.0, benefit=0.0, gain=0.0, generated=0.0, reinvested=0.0, retained=0.0, withdrawn=0.0,
                  sale_gross=0.0, sale_costs=0.0, sale_reinvested=0.0, reinvest_cost=0.0)
    months = (espp or {}).get('months') or 6
    stop_step = None
    if espp and policy['stop_after_years'] is not None:
        stop_step = int(round(float(policy['stop_after_years']) * PERIODS))
    espp_stopped = stop_step == 0
    purchases_done = 0
    amounts = {t: a for t, a in (amounts or {}).items() if a and a > 0}
    weights_total = sum(amounts.values())
    horizon_steps = {h * PERIODS: h for h in horizons}
    out, path, income_path, value_steps, deposit_steps, employer_steps = {}, [], [], [], [], []
    p_prev = {t: 1.0 for t in specs}
    sell_hold_steps = int(round(policy['sell_hold_months'] * PERIODS / 12.0))
    units_now = {t: _units_total(st['units']) for t, st in state.items()}       # units held at the end of the previous step (= the start of this one)
    # v2.3.8 performance: the events that can affect each security are selected ONCE (same order as before, so every product is evaluated in the same sequence and the
    # results are bit-identical); a run without events (every unstressed baseline) then does no per-step event work at all.
    zero_windows, price_events, cut_events = {}, {}, {}
    for ticker, st in state.items():
        applicable = [e for e in event_list + st['own'] if _applies(e, ticker)]
        zero_windows[ticker] = [e for e in event_list if e['type'] == 'zero_dividend_growth' and _applies(e, ticker)]
        price_events[ticker] = [e for e in applicable if e['type'] == 'price_shock']
        cut_events[ticker] = [e for e in applicable if e['type'] == 'dividend_cut']
    for step in range(1, max(horizons) * PERIODS + 1):
        years = step / PERIODS
        for ticker, st in state.items():
            windows = zero_windows[ticker]
            in_zero_window = bool(windows) and any(e['start_step'] < step <= e['start_step'] + e['duration_steps'] for e in windows)
            st['trend_p'] *= st['cg']
            st['trend_d'] *= 1.0 if in_zero_window else st['dg']
            shock = cut = 1.0
            for e in price_events[ticker]:
                shock *= window_multiplier(step, e['pct'], e['start_step'], e['duration_steps'] if e['duration_steps'] is not None else None, e['recovery_steps'])
            for e in cut_events[ticker]:
                cut *= window_multiplier(step, e['pct'], e['start_step'], e['duration_steps'], e['recovery_steps'])
            st['p'] = st['trend_p'] * shock
            st['d'] = st['d0'] * st['trend_d'] * cut
        gain = 0.0
        for ticker, st in state.items():
            held = units_now[ticker]
            st['gain'] += held * (st['p'] - p_prev[ticker])
            gain += held * (st['p'] - p_prev[ticker])
            p_prev[ticker] = st['p']
        totals['gain'] += gain
        for ticker, st in state.items():
            for lot in st['units']:
                dividend = lot['units'] * st['d'] / PERIODS
                if not dividend:
                    continue
                totals['generated'] += dividend
                if reinvest:
                    lot['units'] += dividend / st['p']
                    st['reinvested'] += dividend
                    totals['reinvested'] += dividend
                    totals['reinvest_cost'] += dividend
                    if lot.get('cost') is not None:
                        lot['cost'] += dividend
                elif cash_policy == 'retain':
                    cash_dividends += dividend
                    totals['retained'] += dividend
                else:
                    totals['withdrawn'] += dividend
        # scheduled ESPP sales (after distributions)
        if espp and policy['retain_pct'] < 100:
            st = state[employer]
            for lot in st['units']:
                if lot['kind'] == 'espp' and not lot.get('sold') and step >= lot['buy_step'] + sell_hold_steps:
                    fraction = 1 - policy['retain_pct'] / 100.0
                    sold_units = lot['units'] * fraction
                    gross = sold_units * st['p']
                    basis_part = lot['purchase_market_value'] * fraction
                    costs = gross * policy['transaction_cost_pct'] / 100.0 + max(0.0, gross - basis_part) * policy['tax_pct_on_gain'] / 100.0
                    lot['units'] -= sold_units
                    lot['purchase_market_value'] -= basis_part
                    lot['cost'] = (lot['cost'] or 0.0) * (1 - fraction)
                    lot['sold'] = True
                    st['sale_out'] += gross
                    totals['sale_gross'] += gross
                    totals['sale_costs'] += costs
                    net = gross - costs
                    if policy['proceeds'] == 'reinvest' and weights_total:
                        for target, amount in amounts.items():
                            tstate = state[target]
                            slice_ = net * amount / weights_total
                            _add_units(tstate, 'new', slice_ / tstate['p'], slice_)
                            tstate['sale_in'] += slice_
                        totals['sale_reinvested'] += net
                    else:
                        cash_sales += net
        # deposits
        # A pause window covers (start, start + duration]; each stream (regular allocation, ESPP payroll) is paused independently.
        active = [e['streams'] for e in event_list if e['type'] == 'contribution_pause' and e['start_step'] < step <= e['start_step'] + e['duration_steps']]
        regular_paused = any(s in ('both', 'regular') for s in active)
        espp_paused = any(s in ('both', 'espp') for s in active)
        growth = (1 + contribution_growth) ** ((step - 1) // PERIODS)
        if not regular_paused:
            for ticker, amount in amounts.items():
                payment = amount * growth
                totals['regular'] += payment
                state[ticker]['deposited'] += payment
                _add_units(state[ticker], 'new', payment / state[ticker]['p'], payment)
        if espp and not espp_stopped and not espp_paused:
            payment = float(espp['biweekly']) * growth
            payroll += payment
            totals['espp'] += payment
            due = int(step * 12 / (PERIODS * months))
            if due > purchases_done:
                if payroll:
                    purchase = payroll / (1 - float(espp['discount_pct']) / 100.0)
                    totals['benefit'] += purchase - payroll
                    st = state[employer]
                    st['espp_payroll'] += payroll
                    st['espp_benefit'] += purchase - payroll
                    units = purchase / st['p']
                    st['units'].append(dict(kind='espp', units=units, cost=payroll, buy_step=step, purchase_market_value=purchase))
                    payroll = 0.0
                purchases_done = due
                if stop_step is not None and step >= stop_step:
                    espp_stopped = True
        units_now, values, incomes = {}, {}, {}                       # one pass instead of three comprehensions (same products, same order, bit-identical)
        for t, st in state.items():
            held = _units_total(st['units'])
            units_now[t] = held
            values[t] = held * st['p']
            incomes[t] = held * st['d']
        ending_now = sum(values.values()) + cash_dividends + cash_sales + payroll + start_cash
        income_now = sum(incomes.values())
        income_path.append(income_now)
        # share of total wealth held in the employer security at the end of this step (for the employer-concentration threshold diagnostics)
        employer_steps.append(values.get(employer, 0.0) / ending_now * 100 if employer and ending_now > 0 else 0.0)
        value_steps.append(ending_now)
        deposit_steps.append(totals['regular'] + totals['espp'])
        if step % PERIODS == 0:
            path.append(dict(years=step // PERIODS, ending_portfolio_value=ending_now, annual_dividend_income=income_now,
                             inflation_adjusted_value=ending_now / (1 + inflation) ** (step // PERIODS)))
        if not all(math.isfinite(x) for x in (ending_now, income_now)):
            raise ScenarioError('Scenario numeric overflow.')
        if step in horizon_steps:
            out[horizon_steps[step]] = _snapshot(horizon_steps[step], step, state, specs, values, incomes, ending_now, income_now, start_value,
                                                 start_income, start_cost, base_income_start, totals, cash_dividends, cash_sales, payroll, start_cash,
                                                 inflation, employer, fund_weights, income_path, path, retain_pct=policy['retain_pct'])
    for years, snapshot in out.items():
        snapshot['path'] = [p for p in path if p['years'] <= years]
    return out, dict(income_path=income_path, value_steps=value_steps, deposit_steps=deposit_steps, employer_exposure_steps=employer_steps, start_value=start_value, start_income=start_income,
                     value_path=[p['ending_portfolio_value'] for p in path])


def _units_total(lots):
    """Units across lots, identical to ``sum(l['units'] for l in lots)`` (Python's compensated float sum; one or two terms are exact) without the generator overhead."""
    count = len(lots)
    if count == 1:
        return lots[0]['units']
    if count == 2:
        return lots[0]['units'] + lots[1]['units']
    return sum([lot['units'] for lot in lots])


def _add_units(st, kind, units, cost):
    for lot in st['units']:
        if lot['kind'] == kind:
            lot['units'] += units
            if lot.get('cost') is not None:
                lot['cost'] += cost
            return
    st['units'].append(dict(kind=kind, units=units, cost=cost))


def holding_detail(state, specs, values, incomes, ending, income):
    """Per-security audit block.  Prices and distributions are INDEXES (1.0 = today's price / today's per-share distribution scaled to price 1.0), so the
    yield at any date is dividend_index / price_index.  Dollar figures are nominal."""
    out = {}
    for ticker, st in state.items():
        units = sum(l['units'] for l in st['units'])
        start_value = float(specs[ticker]['value'])
        start_yield = st['d0']
        out[ticker] = dict(
            price_index=st['p'], distribution_index=st['d'], units=units, units_start=start_value, value=values[ticker], income=incomes[ticker],
            start_value=start_value, start_income=float(specs[ticker]['income']), start_yield_pct=start_yield * 100,
            end_yield_pct=(st['d'] / st['p'] * 100) if st['p'] else None, yield_ratio=(st['d'] / st['p'] / start_yield) if start_yield and st['p'] else None,
            deposited=st['deposited'], reinvested=st['reinvested'], espp_payroll=st['espp_payroll'], espp_discount_benefit=st['espp_benefit'],
            sale_proceeds_reinvested_in=st['sale_in'], espp_sold_gross=st['sale_out'], capital_appreciation=st['gain'],
            value_share_pct=values[ticker] / ending * 100 if ending > 0 else None, income_share_pct=incomes[ticker] / income * 100 if income > 0 else None)
    return out


def _snapshot(years, step, state, specs, values, incomes, ending, income, start_value, start_income, start_cost, base_income_start, totals,
              cash_dividends, cash_sales, payroll, start_cash, inflation, employer, fund_weights, income_path, path, retain_pct=100.0):
    invested = sum(values.values())
    cash = cash_dividends + cash_sales + payroll + start_cash
    base_income = sum(sum(l['units'] for l in st['units'] if l['kind'] == 'base') * st['d'] for st in state.values())
    lot_costs = [l.get('cost') for st in state.values() for l in st['units']]
    cost = sum(lot_costs) if start_cost is not None and all(c is not None for c in lot_costs) else None
    weights = {t: v / ending * 100 for t, v in values.items() if ending > 0}
    income_share = {t: v / income * 100 for t, v in incomes.items() if income > 0}
    ranked = sorted(income_share.items(), key=lambda kv: -kv[1])
    sector_issues = []
    sectors = sector_exposure(values, specs, fund_weights, cash, sector_issues)
    sector_pct = {k: v / ending * 100 for k, v in sectors.items()} if ending > 0 else {}
    re_direct, re_under = real_estate_split(values, specs, fund_weights)
    ranked_sector = T.top_sector(sector_pct)
    asset = {}
    for ticker, value in values.items():
        key = (specs.get(ticker) or {}).get('asset_type') or 'Unclassified'
        asset[key] = asset.get(key, 0.0) + value
    if cash:
        asset['Cash and pending payroll'] = cash
    top_holding = max(weights.items(), key=lambda kv: kv[1]) if weights else (None, None)
    ranked_values = sorted(weights.items(), key=lambda kv: -kv[1])
    milestones = {}
    for target in INCOME_TARGETS:
        hit = next((i + 1 for i, v in enumerate(income_path) if v >= target), None)
        milestones[str(int(target))] = None if hit is None else (0.0 if start_income >= target else hit / PERIODS)
    # Employer-stock accounting fields (rc2; every one at the END price; none changes a calculation):
    #   employer_owned_value                      all employer shares owned (starting position, ESPP lots, reinvested distributions)
    #   employer_lot_value_awaiting_disposition   ESPP lots bought but not yet through their scheduled sale, whole lot value; 0 unless the policy sells (retain_pct < 100)
    #   employer_value_scheduled_for_sale         the part of those lots the policy WILL sell = lot value x (1 - retain_pct/100); 0 for a retain-all policy
    #   employer_value_retained                   owned value NOT scheduled for sale (owned - scheduled): the long-term retained position
    #   employer_pending_purchase_cash            payroll deducted but not yet converted to shares: cash, not owned stock, excluded from employer_exposure_pct
    # Shares already sold and their proceeds are the existing espp_sale_proceeds_gross / espp_sale_cash_retained / espp_sale_proceeds_reinvested fields.  A lot counts as awaiting disposition
    # only while a sale is actually scheduled: the rc2 field "unsold ESPP value" counted every lot whose sold flag was unset, which under retain-all is every lot (that flag is only set
    # when a scheduled sale runs), so it reported the whole position as awaiting a sale that does not exist.
    employer_owned = values.get(employer, 0.0) if employer else 0.0
    selling = retain_pct < 100
    employer_awaiting = (sum(l['units'] for l in state[employer]['units'] if l['kind'] == 'espp' and not l.get('sold')) * state[employer]['p']) if selling and employer in state else 0.0
    employer_scheduled = employer_awaiting * (1 - retain_pct / 100.0)
    reconciliation = ending - (start_value + totals['regular'] + totals['espp'] + totals['benefit'] + totals['gain'] + totals['generated']
                               - totals['withdrawn'] - totals['sale_costs'])
    return dict(
        years=years, starting_portfolio_value=start_value, ending_portfolio_value=ending, inflation_adjusted_value=ending / (1 + inflation) ** years,
        regular_contributions=totals['regular'], espp_employee_contributions=totals['espp'], estimated_espp_discount_benefit=totals['benefit'],
        total_employee_contributions=totals['regular'] + totals['espp'],
        estimated_capital_growth=totals['gain'], dividends_generated=totals['generated'], dividends_reinvested=totals['reinvested'],
        dividends_retained_cash=totals['retained'], dividends_withdrawn=totals['withdrawn'],
        total_investment_return_excluding_deposits=totals['gain'] + totals['generated'],
        total_return_including_discount_benefit=totals['gain'] + totals['generated'] + totals['benefit'],
        espp_sale_proceeds_gross=totals['sale_gross'], espp_sale_costs_and_taxes=totals['sale_costs'], espp_sale_proceeds_reinvested=totals['sale_reinvested'],
        espp_sale_cash_retained=cash_sales, pending_espp_payroll=payroll, dividend_cash_balance=cash_dividends, invested_value=invested,
        annual_dividend_income=income, monthly_dividend_income=income / 12.0, real_annual_dividend_income=income / (1 + inflation) ** years,
        real_monthly_dividend_income=income / 12.0 / (1 + inflation) ** years,
        portfolio_yield_pct=income / ending * 100 if ending > 0 else None,
        yield_on_cost_pct=income / cost * 100 if cost else None, cost_basis_total=cost,
        dividend_growth_excluding_new_contributions_pct=(base_income / base_income_start - 1) * 100 if base_income_start else None,
        income_from_starting_holdings=base_income,
        cumulative_contributions=totals['regular'] + totals['espp'],
        asset_allocation_pct={k: v / ending * 100 for k, v in asset.items()} if ending > 0 else {},
        real_estate_direct_pct=re_direct / ending * 100 if ending > 0 else None, real_estate_underlying_pct=re_under / ending * 100 if ending > 0 else None,
        sector_data_issues=sector_issues, sector_exposure_pct=sector_pct, sector_unresolved_pct=sector_pct.get('Unresolved fund exposure', 0.0),
        top_sector=ranked_sector['name'], top_sector_pct=ranked_sector['pct'], top_sector_runner_up=ranked_sector['runner_up'],
        top_sector_runner_up_pct=ranked_sector['runner_up_pct'], sector_unknown_pct=ranked_sector['unknown_pct'], top_sector_ranking_uncertain=ranked_sector['ranking_uncertain'],
        top_holding=top_holding[0], top_holding_pct=top_holding[1],
        top3_value_pct=sum(w for _, w in ranked_values[:3]) if ranked_values else None, top3_value_holdings=[dict(ticker=t, share_pct=w) for t, w in ranked_values[:3]],
        holding_concentration_hhi=sum(w * w for w in weights.values()) if weights else None,
        employer_exposure_pct=values.get(employer, 0.0) / ending * 100 if employer and ending > 0 else None,
        employer_owned_value=employer_owned if employer else None, employer_lot_value_awaiting_disposition=employer_awaiting if employer else None,
        employer_value_scheduled_for_sale=employer_scheduled if employer else None, employer_value_retained=(employer_owned - employer_scheduled) if employer else None,
        employer_pending_purchase_cash=payroll if employer else None,
        employer_economic_exposure_pct=(employer_owned + payroll) / ending * 100 if employer and ending > 0 else None,
        income_by_ticker=incomes, income_share_pct=income_share,
        holdings_detail=holding_detail(state, specs, values, incomes, ending, income),
        top_income_sources=[dict(ticker=t, share_pct=s) for t, s in ranked[:3]],
        top_income_holding_pct=ranked[0][1] if ranked else None, top3_income_pct=sum(s for _, s in ranked[:3]) if ranked else None,
        income_milestones_years=milestones, weights_pct=weights,
        reconciliation_error=reconciliation, sector_reconciliation_error=sum(sectors.values()) - ending)
