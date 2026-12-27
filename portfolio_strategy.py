"""Deterministic contribution-strategy comparison (v2.3.5).

Pure functions over captured, resolved rows.  Nothing here calls a provider, changes Holdings, or applies an
AI recommendation: the recommended allocation is only ever an *input* to a read-only comparison.

Three separate things live here:

1. ``contribution_comparison``  - the validated current-versus-recommended per-ticker table and its reconciliation
   to the saved regular contribution budget (the ESPP stream is a separate, untouched stream).
2. ``contribution_income``      - one purchase, a year of purchases and dividends actually received are different
   quantities and are never mixed.
3. ``compare_strategies``       - side-by-side hypothetical projections for the current and recommended strategies
   with identical horizons and identical, labelled scenario assumptions.  Not predictions.
"""
from __future__ import annotations

import math
import sector_taxonomy as _sector_taxonomy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from financial_calculation_common import number

PERIODS = 26
CENT = Decimal('.01')
HORIZONS = (1, 3, 5, 10, 15, 20)
UNIFORM_NOTE = ('Scenario growth and dividend-growth rates are applied uniformly to every holding. No security-specific growth '
                'evidence exists in the application, so differences between strategies reflect only the contribution mix '
                '(prices, yields and weights), not a view that any security will grow faster.')
YIELD_NOTE = 'A higher current yield does not by itself produce a better long-term result; value and income are reported separately.'


def _dec(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return parsed if parsed.is_finite() else None


def _cents(value):
    value = _dec(value)
    return value.quantize(CENT, rounding=ROUND_HALF_UP) if value is not None else None


def _flt(value):
    return float(value) if value is not None else None


# ----------------------------------------------------------------------------------------------------------------------
# 1. Current contributions and the comparison table
# ----------------------------------------------------------------------------------------------------------------------
def is_excluded_from_regular_stream(row, employer_ticker):
    """Employer stock and ESPP-enabled securities are bought through the separate ESPP stream."""
    ticker = str(row.get('ticker', '')).strip().upper()
    if employer_ticker and ticker == employer_ticker:
        return 'employer stock; purchased through the separate ESPP contribution stream'
    flag = row.get('espp_enabled')
    if flag is True or str(flag).strip().lower() in ('1', 'true', 'yes'):
        return 'ESPP-enabled security; purchased through the separate ESPP contribution stream'
    return None


def current_contributions(holdings, profile, excluded=None):
    """Per-ticker CURRENT regular biweekly contribution from application settings (the Holdings records).

    Every active holding is listed, including zero-contribution ones, so omission can never be read as "unknown".
    """
    employer = str((profile or {}).get('employer_stock_ticker') or '').strip().upper() or None
    rows = []
    for row in holdings or []:
        ticker = str(row.get('ticker', '')).strip().upper()
        if not ticker:
            continue
        shares = number(row.get('shares'))
        if shares is None or shares <= 0:
            continue
        reason = (excluded or {}).get(ticker) or is_excluded_from_regular_stream(row, employer)
        amount = _cents(row.get('regular_biweekly_contribution') or 0)
        rows.append(dict(ticker=ticker, current_biweekly=_flt(amount) if amount is not None else None,
                         eligible=reason is None, excluded_reason=reason))
    return rows


def contribution_comparison(holdings, profile, proposal, current=None):
    """Validated per-ticker comparison of the current and AI-recommended regular contribution allocations.

    ``proposal`` is a *validated* allocation proposal (status VALIDATED or PARTIAL) whose entries carry the resolved
    dollar ``amount`` and the model's own reason.  The result never modifies anything.
    """
    current = current if current is not None else current_contributions(holdings, profile)
    budget = _cents((profile or {}).get('regular_biweekly_contribution'))
    espp = _cents((profile or {}).get('espp_biweekly_contribution'))
    result = dict(status='Unavailable', reason=None, rows=[], reconciliation={}, notes=[])
    if not isinstance(proposal, dict) or proposal.get('status') not in ('VALIDATED', 'PARTIAL'):
        result['reason'] = 'No independently validated recommended allocation is available; no comparison is shown.'
        return result
    if budget is None:
        result['reason'] = 'The saved regular contribution budget is not configured.'
        return result
    entries = {str(e.get('ticker', '')).strip().upper(): e for e in proposal.get('entries', [])}
    by_current = {r['ticker']: r for r in current}
    tickers = sorted(set(by_current) | set(entries))
    current_total = sum((_cents(by_current[t]['current_biweekly']) or Decimal(0) for t in by_current if by_current[t]['eligible']), Decimal(0))
    rec_total = Decimal(0)
    for ticker in tickers:
        base = by_current.get(ticker, dict(ticker=ticker, current_biweekly=0.0, eligible=True, excluded_reason=None))
        cur = _cents(base['current_biweekly']) or Decimal(0)
        entry = entries.get(ticker)
        rec = _cents(entry.get('amount')) if entry else Decimal(0)
        if rec is None:
            rec = Decimal(0)
        rec_total += rec
        change = rec - cur
        cur_pct = cur / current_total * 100 if current_total > 0 else Decimal(0)
        rec_pct = rec / budget * 100 if budget > 0 else Decimal(0)
        if not base['eligible']:
            designation = 'MAINTAIN'
        elif change > 0:
            designation = 'INCREASE'
        elif change < 0:
            designation = 'PAUSE' if rec == 0 else 'DECREASE'
        else:
            designation = 'MAINTAIN'
        if entry and str(entry.get('reason', '')).strip():
            rationale = str(entry['reason']).strip()
        elif designation == 'MAINTAIN' and cur == 0 and rec == 0:
            rationale = 'No current contribution and none recommended.'
        elif not entry:
            rationale = 'The recommendation allocates nothing to this holding; no model rationale was supplied for it.'
        else:
            rationale = 'No model rationale was supplied.'
        result['rows'].append(dict(ticker=ticker, current_biweekly=_flt(cur), recommended_biweekly=_flt(rec),
            current_allocation_pct=_flt(cur_pct), recommended_allocation_pct=_flt(rec_pct),
            dollar_change=_flt(change), percentage_point_change=_flt(rec_pct - cur_pct),
            current_annual=_flt(cur * PERIODS), recommended_annual=_flt(rec * PERIODS), designation=designation,
            rationale=rationale, in_regular_stream=base['eligible'],
            expected_benefit=(entry or {}).get('expected_benefit'), risks=(entry or {}).get('risks')))
    result['rows'].sort(key=lambda r: (-r['recommended_biweekly'], r['ticker']))
    recommended_ok = rec_total == budget
    current_ok = current_total == budget
    result['reconciliation'] = dict(
        saved_regular_budget=_flt(budget), current_total=_flt(current_total), recommended_total=_flt(rec_total),
        current_difference_from_budget=_flt(current_total - budget), recommended_difference_from_budget=_flt(rec_total - budget),
        current_reconciles=current_ok, recommended_reconciles=recommended_ok,
        annual_budget=_flt(budget * PERIODS), current_annual_total=_flt(current_total * PERIODS), recommended_annual_total=_flt(rec_total * PERIODS),
        espp_stream_biweekly=_flt(espp), espp_stream_unchanged=True,
        method='Independent cent-exact Decimal sums of the per-ticker amounts against the saved Investor Profile budget.')
    if not recommended_ok:
        result['status'] = 'Rejected'
        result['reason'] = 'Recommended contributions do not reconcile to the saved regular budget; the comparison is withheld.'
        return result
    result['status'] = 'Verified'
    if not current_ok:
        result['notes'].append('Current per-holding contributions (%s) differ from the saved regular budget (%s); current percentages use the current total.'
                               % (_flt(current_total), _flt(budget)))
    result['notes'].append('The ESPP contribution stream is separate and is not changed by this comparison.')
    result['notes'].append('Recommendations are never applied automatically; Holdings contribution settings are unchanged.')
    return result


# ----------------------------------------------------------------------------------------------------------------------
# 2. Contribution income: one purchase vs a year of purchases vs dividends actually received
# ----------------------------------------------------------------------------------------------------------------------
def contribution_income(amount, single_contribution_annualized_income, periods=PERIODS):
    """Separate the quantities the previous report merged into one "incremental annual income" figure.

    ``single_contribution_annualized_income`` is the annual income one purchase of ``amount`` would generate at the
    captured price and dividend.  Purchases are assumed at the end of each of the ``periods`` pay periods and the
    price/dividend are held constant (documented simplification, not a forecast).
    """
    amount, single = number(amount), number(single_contribution_annualized_income)
    if amount is None or single is None:
        return None
    # A contribution made at the end of period k earns for (periods-k)/periods of the year.
    received_fraction = sum((periods - k) / periods for k in range(1, periods + 1))
    annualized_after_year = single * periods
    return dict(
        single_contribution_amount=amount,
        income_per_single_contribution=single,
        contributions_per_year=periods,
        annual_contribution_total=amount * periods,
        annualized_income_added_after_one_year=annualized_after_year,
        estimated_dividends_received_during_year=single * received_fraction,
        monthly_income_equivalent_after_one_year=annualized_after_year / 12.0,
        assumptions='End-of-period purchases at the captured price and annual dividend; no growth, fees or taxes. '
                    'Dividends received during the year are lower than the annualized income added by year end because each '
                    'purchase earns for only the rest of the year.')


def income_breakdown_rows(entries, periods=PERIODS):
    """Rows for an allocation's validated entries (amount and single-purchase annualized income)."""
    rows = []
    for entry in entries or []:
        breakdown = contribution_income(entry.get('amount'), entry.get('incremental_annual_income'), periods)
        if breakdown:
            rows.append(dict(ticker=entry.get('ticker'), **breakdown))
    total = None
    if rows:
        total = {k: sum(r[k] for r in rows) for k in ('single_contribution_amount', 'income_per_single_contribution', 'annual_contribution_total',
                                                      'annualized_income_added_after_one_year', 'estimated_dividends_received_during_year',
                                                      'monthly_income_equivalent_after_one_year')}
        total['ticker'] = 'Total'
    return rows, total


# ----------------------------------------------------------------------------------------------------------------------
# 3. Side-by-side strategy projections
# ----------------------------------------------------------------------------------------------------------------------
def _holding_inputs(holdings):
    inputs, missing = {}, []
    for row in holdings or []:
        ticker = str(row.get('ticker', '')).strip().upper()
        shares = number(row.get('shares'))
        if not ticker or shares is None or shares <= 0:
            continue
        value = number(row.get('market_value'))
        income = number(row.get('annual_income'))
        price = number(row.get('current_price'))
        dps = number(row.get('effective_annual_div_per_share'))
        if dps is None:
            dps = number(row.get('annual_div_per_share'))
        if dps is None and income is not None and shares:
            dps = income / shares
        if value is None and price is not None:
            value = shares * price
        if income is None and dps is not None:
            income = shares * dps
        if value is None:
            missing.append(ticker + ':market_value')
        if income is None:
            missing.append(ticker + ':annual_income')
        inputs[ticker] = dict(ticker=ticker, value=value, income=income, price=price, dps=dps,
                              asset_type=str(row.get('asset_type') or 'Unclassified'), sector=str(row.get('sector') or 'Unclassified'),
                              employer=bool(row.get('employer_stock')))
    return inputs, missing


def sector_weights(values, info, fund_weights=None):
    """Direct sector value plus validated fund look-through, each dollar counted once; the rest is labelled unresolved."""
    totals = {}
    for ticker, value in values.items():
        meta = info.get(ticker) or {}
        weights = (fund_weights or {}).get(ticker) if meta.get('asset_type') in FUND_TYPES else None
        if weights:
            fractions, resolved = _sector_taxonomy.fund_fractions(weights)      # an invalid weight set resolves nothing (stays unresolved); v2.3.7: 'realestate' (provider) and 'Real Estate' (direct) are one sector
            for sector, fraction in fractions.items():
                totals[sector] = totals.get(sector, 0.0) + value * fraction
            if resolved < 1:
                totals['Unresolved fund exposure'] = totals.get('Unresolved fund exposure', 0.0) + value * max(0.0, 1 - resolved)
        elif meta.get('asset_type') in FUND_TYPES:
            totals['Unresolved fund exposure'] = totals.get('Unresolved fund exposure', 0.0) + value
        else:
            sector = _sector_taxonomy.canonical_sector(meta.get('sector'))
            sector = sector if sector.lower() not in ('', 'unclassified', 'unknown') else _sector_taxonomy.UNCLASSIFIED_DIRECT
            totals[sector] = totals.get(sector, 0.0) + value
    return totals


FUND_TYPES = ('ETF', 'Bond Fund', 'CEF', 'Mutual Fund', 'MUTUALFUND')


def _project(inputs, amounts, assumption, horizons, espp, fund_weights):
    """One strategy.  Same 26-period mechanics as the Long-Term Projections ledger, with per-holding purchase yields."""
    cf = (1 + assumption['capital_appreciation']) ** (1 / PERIODS)
    df = (1 + assumption['dividend_growth']) ** (1 / PERIODS)
    reinvest = bool(assumption.get('reinvest_dividends', True))
    values = {t: i['value'] for t, i in inputs.items()}
    incomes = {t: i['income'] for t, i in inputs.items()}
    yields = {}
    for ticker, item in inputs.items():
        if item['value'] and item['value'] > 0:
            yields[ticker] = item['income'] / item['value']
        elif item['price'] and item['price'] > 0 and item['dps'] is not None:
            yields[ticker] = item['dps'] / item['price']
    employer = espp.get('ticker') if espp else None
    start_income = sum(incomes.values())
    start_value = sum(values.values())
    cash = payroll = appreciation = generated = reinvested = regular_total = espp_total = benefit = 0.0
    period_purchase = 0
    employer_yield = espp.get('yield') if espp else None
    if employer and employer not in values:
        values[employer] = 0.0
        incomes[employer] = 0.0
    if employer and employer_yield is not None:
        yields[employer] = employer_yield
    out = {}
    targets = {h * PERIODS: h for h in horizons}
    for step in range(1, max(horizons) * PERIODS + 1):
        appreciation += sum(values.values()) * (cf - 1)
        values = {t: v * cf for t, v in values.items()}
        incomes = {t: v * df for t, v in incomes.items()}
        for ticker in list(values):
            dividend = incomes[ticker] / PERIODS
            generated += dividend
            if reinvest:
                values[ticker] += dividend
                reinvested += dividend
                if dividend and ticker in yields:
                    incomes[ticker] += dividend * yields[ticker] * ((df / cf) ** step)
            else:
                cash += dividend
        for ticker, amount in amounts.items():
            if amount <= 0:
                continue
            regular_total += amount
            values[ticker] += amount
            incomes[ticker] += amount * yields[ticker] * ((df / cf) ** step)
        if espp:
            payroll += espp['biweekly']
            espp_total += espp['biweekly']
            due = int(step * 12 / (PERIODS * espp['months']))
            if due > period_purchase:
                if payroll:
                    purchase = payroll / (1 - espp['discount_pct'] / 100.0)
                    benefit += purchase - payroll
                    values[employer] += purchase
                    incomes[employer] += purchase * yields[employer] * ((df / cf) ** step)
                    payroll = 0.0
                period_purchase = due
        if step in targets:
            out[targets[step]] = _snapshot(targets[step], values, incomes, inputs, cash, payroll, start_value, start_income, regular_total,
                                           espp_total, benefit, appreciation, generated, reinvested, employer, fund_weights, assumption,
                                           employer_sector=(espp or {}).get('sector'))
    return out


def _snapshot(years, values, incomes, inputs, cash, payroll, start_value, start_income, regular_total, espp_total, benefit, appreciation,
              generated, reinvested, employer, fund_weights, assumption, employer_sector=None):
    ending = sum(values.values()) + cash + payroll
    income = sum(incomes.values())
    weights = {t: v / ending * 100 for t, v in values.items() if ending > 0}
    income_share = {t: v / income * 100 for t, v in incomes.items() if income > 0}
    asset = {}
    for ticker, value in values.items():
        key = (inputs.get(ticker) or {}).get('asset_type') or ('Employer stock' if ticker == employer else 'Unclassified')
        asset[key] = asset.get(key, 0.0) + value
    if cash or payroll:
        asset['Cash and pending payroll'] = cash + payroll
    # v2.3.7: employer stock is counted in its own economic sector (employer concentration is reported separately), never in an 'Employer stock' pseudo-sector.
    sector = sector_weights(values, {**inputs, **({employer: dict(asset_type='Stock', sector=employer_sector)} if employer and employer not in inputs else {})}, fund_weights)
    if cash or payroll:
        sector[_sector_taxonomy.CASH] = cash + payroll
    sector_pct = {k: v / ending * 100 for k, v in sector.items()} if ending > 0 else {}
    ranked_sector = _sector_taxonomy.top_sector(sector_pct)
    top_holding = max(weights.items(), key=lambda kv: kv[1]) if weights else (None, None)
    top_income = sorted(income_share.values(), reverse=True)
    return dict(
        years=years, ending_portfolio_value=ending, starting_portfolio_value=start_value,
        regular_contributions=regular_total, espp_employee_contributions=espp_total, estimated_espp_discount_benefit=benefit,
        estimated_capital_growth=appreciation, dividends_generated=generated, dividends_reinvested=reinvested,
        annual_dividend_income=income, monthly_dividend_income=income / 12.0,
        portfolio_yield_pct=income / ending * 100 if ending > 0 else None,
        dividend_growth_pct=(income / start_income - 1) * 100 if start_income else None,
        cumulative_contributions=regular_total + espp_total,
        inflation_adjusted_value=ending / (1 + assumption['inflation']) ** years,
        asset_allocation_pct={k: v / ending * 100 for k, v in asset.items()} if ending > 0 else {},
        top_sector=ranked_sector['name'], top_sector_pct=ranked_sector['pct'], sector_exposure_pct=sector_pct, sector_unknown_pct=ranked_sector['unknown_pct'],
        top_sector_ranking_uncertain=ranked_sector['ranking_uncertain'],
        top_holding=top_holding[0], top_holding_pct=top_holding[1],
        holding_concentration_hhi=sum(w * w for w in weights.values()) if weights else None,
        employer_exposure_pct=values.get(employer, 0.0) / ending * 100 if employer and ending > 0 else None,
        top_income_holding_pct=top_income[0] if top_income else None, top3_income_pct=sum(top_income[:3]) if top_income else None,
        reconciliation_error=ending - (start_value + regular_total + espp_total + benefit + appreciation + generated))


DIFFERENCE_FIELDS = ('ending_portfolio_value', 'annual_dividend_income', 'monthly_dividend_income', 'portfolio_yield_pct', 'dividend_growth_pct',
                     'cumulative_contributions', 'estimated_capital_growth', 'dividends_generated', 'top_sector_pct', 'top_holding_pct',
                     'holding_concentration_hhi', 'employer_exposure_pct', 'top_income_holding_pct', 'top3_income_pct', 'inflation_adjusted_value')


def _difference(recommended, current):
    out = {}
    for field in DIFFERENCE_FIELDS:
        a, b = recommended.get(field), current.get(field)
        out[field] = a - b if a is not None and b is not None else None
    for group, key in (('asset_allocation_pct', 'asset_allocation_difference_pct'), ('sector_exposure_pct', 'sector_exposure_difference_pct')):
        keys = set(recommended.get(group, {})) | set(current.get(group, {}))
        out[key] = {k: recommended.get(group, {}).get(k, 0.0) - current.get(group, {}).get(k, 0.0) for k in sorted(keys)}
    return out


def tradeoff_notes(difference):
    value, income = difference.get('ending_portfolio_value'), difference.get('annual_dividend_income')
    if value is None or income is None:
        return ['Value or income could not be compared.']
    eps_value, eps_income = 0.005, 0.005
    notes = []
    if value > eps_value and income < -eps_income:
        notes.append('Higher projected ending value with LOWER annual dividend income (immediate-income trade-off).')
    elif value < -eps_value and income > eps_income:
        notes.append('Lower projected ending value with HIGHER annual dividend income.')
    elif value > eps_value and income > eps_income:
        notes.append('Higher projected ending value and higher annual dividend income.')
    elif value < -eps_value and income < -eps_income:
        notes.append('Lower projected ending value and lower annual dividend income.')
    else:
        notes.append('Projected value and income are materially the same.')
    return notes


def compare_strategies(holdings, profile, current_amounts, recommended_amounts, scenarios, *, horizons=HORIZONS, espp=None, fund_weights=None):
    """Deterministic side-by-side projections.  ``*_amounts`` map ticker -> biweekly regular contribution.

    ``espp`` is ``None`` (omitted from BOTH strategies, disclosed) or dict(ticker, biweekly, discount_pct, months, yield, basis); the
    ESPP stream is identical in both strategies because it is separate and unchanged.
    """
    inputs, missing = _holding_inputs(holdings)
    result = dict(status='Calculated', missing_inputs=[], scenarios={}, horizons=list(horizons), notes=[UNIFORM_NOTE, YIELD_NOTE,
        'Hypothetical scenarios, not forecasts or guarantees; no fees, taxes or security-specific growth.'])
    amounts = {'current': {}, 'recommended': {}}
    for label, source in (('current', current_amounts), ('recommended', recommended_amounts)):
        for ticker, amount in (source or {}).items():
            amount = number(amount)
            ticker = str(ticker).strip().upper()
            if amount is None or amount < 0:
                missing.append(ticker + ':contribution_amount')
                continue
            if amount == 0:
                continue
            amounts[label][ticker] = amount
    for label in amounts:
        for ticker in amounts[label]:
            item = inputs.get(ticker)
            if item is None:
                # A contribution to a ticker with no active holding needs its own captured price and dividend.
                missing.append(ticker + ':captured_holding')
                continue
            if not item['price'] or item['price'] <= 0:
                missing.append(ticker + ':current_price')
            if item['dps'] is None:
                missing.append(ticker + ':annual_dividend_per_share')
    if missing or not inputs:
        result.update(status='Insufficient data', missing_inputs=sorted(set(missing)) or ['active_holdings'])
        result['notes'].append('Unsupported comparison withheld: required captured inputs are missing; nothing was substituted.')
        return result
    result['espp_included'] = bool(espp and espp.get('yield') is not None)
    if espp and espp.get('yield') is None:
        result['notes'].append('ESPP purchases are omitted from BOTH strategies because the employer dividend yield is unavailable.')
    if espp and espp.get('yield') is not None:
        result['notes'].append('The identical separate ESPP stream is included in both strategies (employer yield basis: %s).' % espp.get('basis'))
    active_espp = espp if espp and espp.get('yield') is not None else None
    for name, raw in scenarios.items():
        assumption = dict(raw)
        for field in ('capital_appreciation', 'dividend_growth', 'inflation'):
            if number(assumption.get(field)) is None:
                result['scenarios'][name] = dict(status='Invalid input', horizons={})
                break
        else:
            cur = _project(inputs, amounts['current'], assumption, horizons, active_espp, fund_weights)
            rec = _project(inputs, amounts['recommended'], assumption, horizons, active_espp, fund_weights)
            rows = {}
            for h in horizons:
                diff = _difference(rec[h], cur[h])
                rows[h] = dict(current=cur[h], recommended=rec[h], difference=diff, interpretation=tradeoff_notes(diff))
            result['scenarios'][name] = dict(status='Calculated', assumptions=assumption, horizons=rows)
    return result


def build_strategy_package(payload, enhanced_result, scenarios, *, espp_info=None, bundle=None):
    """Assemble the local strategy sidecar for one validated assessment (no provider output is trusted here)."""
    profile = payload.get('investor_profile') or {}
    holdings = payload.get('holdings') or []
    excluded = None
    if bundle is not None:
        from portfolio_enhanced_ai import allocation_context
        excluded = {t: why for t, why in allocation_context(bundle)['excluded']}
    current = current_contributions(holdings, profile, excluded)
    primary = ((enhanced_result or {}).get('allocations') or {}).get('primary') or {}
    comparison = contribution_comparison(holdings, profile, primary, current)
    package = dict(current_contributions=current, comparison=comparison, income=None, projection=None)
    entries = primary.get('entries') or []
    if comparison['status'] == 'Verified':
        rows, total = income_breakdown_rows(entries)
        package['income'] = dict(rows=rows, total=total)
        validation = primary.get('validation') or {}
        weights = (payload.get('validation_context') or {}).get('fund_weights') or {}
        current_amounts = {r['ticker']: r['current_biweekly'] for r in comparison['rows'] if r['in_regular_stream']}
        recommended_amounts = {r['ticker']: r['recommended_biweekly'] for r in comparison['rows'] if r['in_regular_stream']}
        package['projection'] = compare_strategies(holdings, profile, current_amounts, recommended_amounts, scenarios,
                                                   espp=espp_info, fund_weights=weights)
    return package


def espp_inputs(payload):
    """ESPP stream description for the comparison (identical in both strategies), or None when not participating."""
    from portfolio_projection import employer_yield_basis
    status = payload.get('employer_espp') or {}
    if not status.get('espp_participation_active'):
        return None
    biweekly, discount, months = (number(status.get(k)) for k in ('espp_contribution_biweekly', 'espp_discount_pct', 'purchase_frequency_months'))
    if not biweekly or biweekly <= 0 or discount is None or not 0 <= discount < 100 or months not in (3, 6, 12):
        return None
    ticker = status.get('employer_ticker')
    held = None
    for row in payload.get('holdings') or []:
        if str(row.get('ticker', '')).strip().upper() == ticker and (number(row.get('shares')) or 0) > 0:
            value, income = number(row.get('market_value')), number(row.get('annual_income'))
            held = income / value if value and income is not None else None
    assumption = (((payload.get('financial_calculations') or {}).get('configuration')) or {}).get('employer_yield_assumption')
    value, basis = employer_yield_basis(held, payload.get('employer_security'), assumption)
    sector = (payload.get('employer_security') or {}).get('sector')
    for row in payload.get('holdings') or []:
        if str(row.get('ticker', '')).strip().upper() == str(ticker or '').strip().upper() and row.get('sector') not in (None, '', 'Unclassified'):
            sector = row.get('sector')
    return dict(ticker=ticker, biweekly=biweekly, discount_pct=discount, months=int(months), basis=basis, sector=sector, **{'yield': value})


def strategy_sidecar(payload, enhanced_result, bundle=None):
    """Local, deterministic sidecar stored with a captured assessment.  Failures never affect the saved assessment."""
    assumptions = (((payload.get('financial_calculations') or {}).get('long_term_projections')) or {}).get('assumptions') or {}
    package = build_strategy_package(payload, enhanced_result, assumptions, espp_info=espp_inputs(payload), bundle=bundle)
    package['schema_version'] = 'strategy-2'
    try:
        # v2.3.6: the validated strategy calculations are computed locally AFTER the response (the allocation only exists once the final
        # segment is accepted); a failure here never affects the saved assessment.
        from strategy_lab_report import build_lab_package
        from security_evidence import load_store
        from lab_settings import load as load_lab_settings
        rows = (package.get('comparison') or {}).get('rows') if (package.get('comparison') or {}).get('status') == 'Verified' else None
        weights = (payload.get('validation_context') or {}).get('fund_weights') or {}
        package['lab'] = build_lab_package(payload, comparison_rows=rows, settings=load_lab_settings(), evidence=load_store().get('records'), fund_weights=weights)
        package['lab']['calculated_after_ai_response'] = True
    except Exception as error:                                                       # noqa: BLE001 - presentation aid only
        package['lab'] = dict(status='Unavailable', reason='Strategy Lab could not be calculated (%s).' % type(error).__name__)
    return package
