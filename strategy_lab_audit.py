"""Calculation-audit views for the Strategy Lab (v2.3.6): holding-by-holding reconciliation, historical-weighting audit and the
distribution-sustainability sensitivity.

Everything here re-uses the scenario engine and the same assumption resolver as the comparison; nothing is capped, replaced or tuned.  The
sensitivity variants are SENSITIVITY SCENARIOS, not predictions, and never replace the primary model.  No provider, Yahoo or AI call is made.
v2.3.8: works for any number of strategies and includes hypothetical securities (``extra_inputs``).
"""
from __future__ import annotations

import copy

import strategy_lab as L
import scenario_engine as E

RECONCILIATION_YEARS = (1, 5, 10, 15, 20)
SENSITIVITY_YEARS = (5, 10, 20)


def prepare(payload, method, scenario_name, *, evidence=None, policy=None, research=None, user=None, scenario_values=None, extra_inputs=None):
    """(inputs, assumptions, employer-spec, espp, scenario) exactly as the comparison resolves them for one method and scenario.

    ``scenario_values`` carries the scenario with the selected distribution treatment applied (v2.3.7); the growth values are the named scenario's."""
    profile = payload.get('investor_profile') or {}
    inputs, missing = L.holding_inputs(payload.get('holdings'), profile, research)
    if missing or not inputs:
        return None
    if extra_inputs:                                   # hypothetical securities funded by a compared strategy: zero-value inputs, never actual holdings
        inputs = dict(inputs, **{t: i for t, i in extra_inputs.items() if t not in inputs})
    scenario = scenario_values or L.SCENARIOS[scenario_name]
    espp, employer, _reason = L.employer_setup(payload, inputs)
    assumptions = L.resolve_assumptions(inputs, scenario, method, evidence=evidence, user=user, policy=policy)
    emp = None
    if employer:
        reference = sum(i['income'] or 0 for i in inputs.values()) / sum(i['value'] for i in inputs.values())
        emp_assumption = L.resolve_assumptions({employer['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')}, scenario, method, evidence=evidence, user=user,
                                               employer_yield=employer['yield'], policy=policy, reference_yield=reference)[employer['ticker']]
        emp = dict(employer, assumption=emp_assumption)
    return dict(inputs=inputs, assumptions=assumptions, employer=emp, espp=espp, scenario=scenario)


# ----------------------------------------------------------------------------------------------------------------------
# Holding-by-holding reconciliation
# ----------------------------------------------------------------------------------------------------------------------
def projection_bridge_row(strategy, horizon, s):
    """One strategy/horizon: every dollar from the starting value to total wealth, from the engine's own ledger totals.  Employee contributions = regular deposits + ESPP payroll
    (the discount benefit is NOT a contribution: it is the employer's purchase discount, shown on its own line and never added to contributions).  Payroll deducted but not yet
    converted to shares is cash (pending), part of total wealth and of employee contributions, and in no security's row.  Each check is the difference between two figures that the
    engine tracks separately, so a defect would show as a non-zero error rather than being hidden by construction."""
    cash = s['dividend_cash_balance'] + s['espp_sale_cash_retained']
    paid_in = s['regular_contributions'] + s['espp_employee_contributions']
    return dict(
        strategy=strategy, years=horizon, starting_value=s['starting_portfolio_value'], regular_contributions=s['regular_contributions'], espp_employee_payroll=s['espp_employee_contributions'],
        total_employee_contributions=s['total_employee_contributions'], espp_discount_benefit=s['estimated_espp_discount_benefit'], capital_appreciation=s['estimated_capital_growth'],
        distributions_generated=s['dividends_generated'], distributions_reinvested=s['dividends_reinvested'], distributions_retained_as_cash=s['dividends_retained_cash'],
        distributions_withdrawn=s['dividends_withdrawn'], espp_purchases_at_employee_cost=s['espp_employee_contributions'] - s['pending_espp_payroll'],
        espp_purchases_at_market_value=s['espp_employee_contributions'] - s['pending_espp_payroll'] + s['estimated_espp_discount_benefit'],
        espp_sales_gross=s['espp_sale_proceeds_gross'], espp_sale_costs_and_taxes=s['espp_sale_costs_and_taxes'], espp_sales_reinvested=s['espp_sale_proceeds_reinvested'],
        espp_sale_cash_retained=s['espp_sale_cash_retained'], pending_espp_payroll_cash=s['pending_espp_payroll'], retained_cash=cash, invested_value=s['invested_value'],
        total_wealth=s['ending_portfolio_value'],
        employee_contributions_check=s['total_employee_contributions'] - paid_in,
        wealth_bridge_error=s['ending_portfolio_value'] - (s['starting_portfolio_value'] + paid_in + s['estimated_espp_discount_benefit'] + s['estimated_capital_growth']
                                                         + s['dividends_generated'] - s['dividends_withdrawn'] - s['espp_sale_costs_and_taxes']),
        composition_error=s['ending_portfolio_value'] - (s['invested_value'] + cash + s['pending_espp_payroll']),
        distribution_error=s['dividends_generated'] - (s['dividends_reinvested'] + s['dividends_retained_cash'] + s['dividends_withdrawn']))


def holding_reconciliation(payload, strategies, prepared, *, fund_weights=None, years=RECONCILIATION_YEARS):
    """Per security, per strategy, at each year: price, distribution per share, shares, deposits, reinvested distributions, value, income, yield and shares of
    portfolio value and income.  Prices and shares are scaled from the captured holding (price index x captured price; units / starting units x captured shares).
    A security with no captured shares (a closed employer position) is shown in dollars only."""
    holdings = {str(r.get('ticker', '')).upper(): r for r in payload.get('holdings') or []}
    rows, bridge = [], []
    for key, item in strategies.items():
        result, _trace = L.project(prepared['inputs'], prepared['assumptions'], item['amounts'], prepared['scenario'], years, espp=prepared['espp'], employer=prepared['employer'],
                                   fund_weights=fund_weights)
        for horizon in years:
            snap = result[horizon]
            bridge.append(projection_bridge_row(key, horizon, snap))
            for ticker, d in snap['holdings_detail'].items():
                row = holdings.get(ticker) or {}
                shares0, price0, income0 = row.get('shares'), row.get('current_price'), row.get('annual_income')
                has_position = bool(shares0) and price0 and d['start_value'] > 0
                scale = d['units'] / d['units_start'] if d['units_start'] else None
                dps0 = (income0 or 0.0) / shares0 if has_position else None
                rows.append(dict(
                    strategy=key, years=horizon, ticker=ticker, hypothetical=bool((prepared['inputs'].get(ticker) or {}).get('hypothetical')),
                    start_price=price0 if has_position else None, end_price=price0 * d['price_index'] if has_position else None,
                    start_dividend_per_share=dps0, end_dividend_per_share=(dps0 * d['distribution_index'] / (d['start_yield_pct'] / 100.0)) if has_position and d['start_yield_pct'] else None,
                    start_shares=shares0 if has_position else None, end_shares=shares0 * scale if has_position and scale is not None else None,
                    regular_contributions=d['deposited'], espp_employee_payroll=d['espp_payroll'], employee_contributions=d['deposited'] + d['espp_payroll'],
                    espp_discount_benefit=d['espp_discount_benefit'], sale_proceeds_reinvested_in=d['sale_proceeds_reinvested_in'], espp_sold_gross=d['espp_sold_gross'],
                    capital_appreciation=d['capital_appreciation'], start_market_value=d['start_value'],
                    ledger_error=d['value'] - (d['start_value'] + d['deposited'] + d['espp_payroll'] + d['espp_discount_benefit'] + d['sale_proceeds_reinvested_in'] + d['reinvested']
                                               - d['espp_sold_gross'] + d['capital_appreciation']),
                    reinvested_distributions=d['reinvested'], end_value=d['value'], end_annual_income=d['income'],
                    start_yield_pct=d['start_yield_pct'] if has_position or d['start_yield_pct'] else None, end_yield_pct=d['end_yield_pct'],
                    yield_multiple=d['yield_ratio'], income_share_pct=d['income_share_pct'], value_share_pct=d['value_share_pct']))
    return dict(years=list(years), rows=rows, bridge=bridge, assumption_set=prepared.get('label'),
                note=('Prices and distributions are driven only by the modelled growth rates; yield at any date = distribution per share / price. A yield that rises over time means distributions '
                      'are assumed to grow faster (or fall more slowly) than the price. Reinvested distributions buy more units at that date\'s price, so a rising yield compounds.'))


# ----------------------------------------------------------------------------------------------------------------------
# Historical-weighting audit
# ----------------------------------------------------------------------------------------------------------------------
def weighting_audit(payload, strategies, evidence, *, policy=None, research=None, fund_weights=None, scenario='Moderate', horizon=20, scenario_values=None, extra_inputs=None):
    """Per security: coverage, applied weighting, raw / adjusted history and the modelled growth; plus how much each security's weighting accounts for the
    difference between the default weighting and a fixed 50% weighting."""
    default = prepare(payload, 'evidence_based', scenario, evidence=evidence, policy=dict(policy or {}, history_weight=None), research=research, scenario_values=scenario_values, extra_inputs=extra_inputs)
    if not default:
        return None
    fixed_policy = dict(policy or {}, history_weight=0.5)
    fixed = prepare(payload, 'evidence_based', scenario, evidence=evidence, policy=fixed_policy, research=research, scenario_values=scenario_values, extra_inputs=extra_inputs)
    base = default['scenario']
    rows = []
    pairs = [(t, default['assumptions'][t], fixed['assumptions'][t]) for t in sorted(default['assumptions'])]
    if default['employer'] and default['employer']['ticker'] not in default['assumptions']:
        pairs.append((default['employer']['ticker'], default['employer']['assumption'], fixed['employer']['assumption']))
    for ticker, a, f in pairs:
        record = (evidence or {}).get(ticker) or {}
        bp, bd = a['basis']['price_growth'], a['basis']['dividend_growth']
        rows.append(dict(
            ticker=ticker, kind=a['kind'], first_date=record.get('first_date'), last_date=record.get('last_date'), years_of_prices=record.get('years_of_prices'),
            complete_dividend_years=record.get('complete_dividend_years'),
            price_weight=bp.get('weight'), distribution_weight=bd.get('weight'),
            raw_price_growth=bp.get('observed'), raw_distribution_growth=bd.get('observed'),
            adjusted_price_growth=bp.get('adjusted_observed'), adjusted_distribution_growth=bd.get('adjusted_observed'),
            scenario_price_growth=base['capital_appreciation'], scenario_distribution_growth=base['dividend_growth'],
            final_price_growth=a['price_growth'], final_distribution_growth=a['dividend_growth'],
            price_basis=bp.get('method'), distribution_basis=bd.get('method'),
            distribution_uses_uniform_fallback=bool(bd.get('uniform_fallback')), price_uses_uniform_fallback=bool(bp.get('uniform_fallback')),
            fixed50_price_growth=f['price_growth'], fixed50_distribution_growth=f['dividend_growth'],
            policy_note=bd.get('note'), warnings=list(a.get('warnings') or [])))

    def run(assumptions, amounts, employer):
        result, _ = L.project(default['inputs'], assumptions, amounts, default['scenario'], (horizon,), espp=default['espp'], employer=employer, fund_weights=fund_weights)
        snap = result[horizon]
        return snap['ending_portfolio_value'], snap['annual_dividend_income']
    reconciliation = {}
    for key, item in strategies.items():
        base_value, base_income = run(default['assumptions'], item['amounts'], default['employer'])
        fixed_value, fixed_income = run(fixed['assumptions'], item['amounts'], fixed['employer'])
        parts = []
        for ticker in sorted(default['assumptions']):
            swapped = copy.deepcopy(default['assumptions'])
            swapped[ticker] = fixed['assumptions'][ticker]
            value, income = run(swapped, item['amounts'], default['employer'])
            if abs(value - base_value) > 0.005 or abs(income - base_income) > 0.005:
                parts.append(dict(ticker=ticker, value_change=value - base_value, income_change=income - base_income))
        if default['employer'] and default['employer']['ticker'] not in default['assumptions']:
            value, income = run(default['assumptions'], item['amounts'], fixed['employer'])         # the ESPP employer sleeve (no shares held) is weighted too
            if abs(value - base_value) > 0.005 or abs(income - base_income) > 0.005:
                parts.append(dict(ticker=default['employer']['ticker'] + ' (ESPP purchases)', value_change=value - base_value, income_change=income - base_income))
        explained_value, explained_income = sum(p['value_change'] for p in parts), sum(p['income_change'] for p in parts)
        reconciliation[key] = dict(default_value=base_value, fixed50_value=fixed_value, default_income=base_income, fixed50_income=fixed_income,
                                   value_difference=fixed_value - base_value, income_difference=fixed_income - base_income, by_security=sorted(parts, key=lambda p: -abs(p['value_change'])),
                                   explained_value=explained_value, explained_income=explained_income,
                                   interaction_value=(fixed_value - base_value) - explained_value, interaction_income=(fixed_income - base_income) - explained_income)
    return dict(scenario=scenario, horizon=horizon, rows=rows, reconciliation=reconciliation,
                disclosure=('The maximum historical weighting of 50% (and the years/20 credibility rule that reaches it after ten years) is an APPLICATION-SPECIFIC MODELLING ASSUMPTION, shrinkage-inspired '
                            'but not a documented financial standard. Fixed-50% results are a sensitivity case, not a better estimate.'))


# ----------------------------------------------------------------------------------------------------------------------
# Distribution-sustainability sensitivity
# ----------------------------------------------------------------------------------------------------------------------
HIGH_YIELD_START = L.HIGH_YIELD_WARNING_PCT / 100.0


STRATEGY_NAMES = {'A': 'Current contributions', 'B': 'AI-recommended', 'C': 'User-defined alternative'}


def distribution_sensitivity(payload, strategies, evidence, *, policy=None, research=None, fund_weights=None, scenario='Moderate', years=SENSITIVITY_YEARS,
                             cut_percentages=(0.25, 0.50), method='evidence_based', user=None, scenario_values=None, prepared=None):
    """The SELECTED method's projection (evidence-based by default) under distribution-sustainability variants, applied identically to every strategy.  Sensitivity tests only.

    A  existing evidence-based assumptions;  B  distribution growth set equal to price growth for every security whose modelled yield would otherwise rise;
    C/D  a permanent 25% / 50% distribution reduction (from year 1) for every holding whose starting yield is at or above the high-yield threshold;
    E  distributions are NOT reinvested but kept as cash, which is included in total wealth (cash earns nothing in the model)."""
    prepared = prepared or prepare(payload, method, scenario, evidence=evidence, policy=policy, research=research, user=user, scenario_values=scenario_values)
    if not prepared:
        return None
    inputs, assumptions = prepared['inputs'], prepared['assumptions']
    method_label = {'uniform': 'uniform', 'evidence_based': 'evidence-based', 'user': 'user-configured', 'equal_total_return': 'equal-total-return diagnostic'}.get(method, method)
    high_yield = sorted(t for t, i in inputs.items() if i['value'] and i['income'] is not None and i['income'] / i['value'] >= HIGH_YIELD_START)
    rising = sorted(t for t, a in assumptions.items() if a['dividend_growth'] > a['price_growth'] + 1e-12 and (inputs.get(t) or {}).get('income'))
    variants = [dict(key='A', name='Baseline', label='A. Existing %s assumptions' % method_label, note='Unchanged primary model.', apply=lambda a: a, events=[], scenario_over={})]

    def match_growth(a):
        out = copy.deepcopy(a)
        for t in rising:
            out[t]['dividend_growth'] = out[t]['price_growth']
        return out
    variants.append(dict(key='B', name='Constant yield sensitivity', label='B. Distribution growth set equal to price growth where the modelled yield otherwise rises',
                         note='Applied to: %s. Their modelled yield stays at today\'s level.' % (', '.join(rising) or 'none (no modelled yield rises)'), apply=match_growth, events=[], scenario_over={}))
    for key, pct in zip('CD', cut_percentages):
        variants.append(dict(key=key, name='High-yield distributions reduced %d%%' % round(pct * 100), label='%s. Permanent %d%% distribution reduction for high-yield holdings (%s)' % (key, round(pct * 100), ', '.join(high_yield) or 'none at or above %.0f%% yield' % (HIGH_YIELD_START * 100)),
                             note='Starts after year 1 and never recovers; the price path is unchanged (price and distribution effects are independent).', apply=lambda a: a,
                             events=([dict(type='dividend_cut', tickers=high_yield, pct=pct, start_year=1.0, duration_years=None, recovery_years=0.0)] if high_yield else []), scenario_over={}))
    if len(high_yield) > 1:
        for ticker in high_yield:                      # one security at a time: a conclusion about "either" holding needs each run on its own
            variants.append(dict(key='D-' + ticker, name='%s distribution reduced %d%%' % (ticker, round(cut_percentages[-1] * 100)), label='D. Permanent %d%% distribution reduction for %s only (other high-yield holdings unchanged)' % (round(cut_percentages[-1] * 100), ticker),
                                 note='Isolates %s: the other high-yield holdings keep their existing assumptions.' % ticker, apply=lambda a: a,
                                 events=[dict(type='dividend_cut', tickers=[ticker], pct=cut_percentages[-1], start_year=1.0, duration_years=None, recovery_years=0.0)], scenario_over={}))
    variants.append(dict(key='E', name='No dividend reinvestment', label='E. No dividend reinvestment; distributions retained as cash and included in total wealth', note='Cash earns nothing in the model; income is paid only on the shares held.',
                         apply=lambda a: a, events=[], scenario_over=dict(reinvest_dividends=False, dividend_cash_policy='retain')))
    out = []
    for variant in variants:
        results = {}
        for key, item in strategies.items():
            result, _trace = L.project(inputs, variant['apply'](assumptions), item['amounts'], dict(prepared['scenario'], **variant['scenario_over']), years, espp=prepared['espp'],
                                       employer=prepared['employer'], events=variant['events'], fund_weights=fund_weights)
            results[key] = {h: dict(
                invested_value=s['invested_value'], retained_cash=s['ending_portfolio_value'] - s['invested_value'], total_wealth=s['ending_portfolio_value'],
                annual_income=s['annual_dividend_income'], monthly_income=s['monthly_dividend_income'],
                yield_on_invested_pct=s['annual_dividend_income'] / s['invested_value'] * 100 if s['invested_value'] else None, yield_on_total_wealth_pct=s['portfolio_yield_pct'],
                top_income_source=(s['top_income_sources'] or [{}])[0].get('ticker'), top_income_source_pct=s['top_income_holding_pct'], top3_income_pct=s['top3_income_pct'],
                top3_income_sources=s['top_income_sources'], top_holding=s['top_holding'], top_holding_pct=s['top_holding_pct'], top3_value_pct=s['top3_value_pct'],
                top3_value_holdings=s['top3_value_holdings']) for h, s in result.items()}
        ranking = {h: dict(wealth=''.join(sorted(results, key=lambda k: -results[k][h]['total_wealth'])), income=''.join(sorted(results, key=lambda k: -results[k][h]['annual_income'])))
                   for h in years}
        out.append(dict(key=variant['key'], name=variant['name'], label=variant['label'], note=variant['note'], results=results, ranking=ranking, sensitivity=True,
                        strategy_names={k: (strategies[k].get('short') or STRATEGY_NAMES.get(k, k)) for k in results}))
    return dict(label='Distribution-sustainability sensitivity (sensitivity scenarios, not predictions)', scenario=scenario, method=method, horizons=list(years), high_yield_holdings=high_yield,
                rising_yield_holdings=rising, variants=out)
