"""Validate a proposed regular-budget allocation; never recommend or trade."""
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
from financial_calculation_common import number, metadata, timestamp, concentration

CENT = Decimal('.01')


def money(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = Decimal(str(value))
        return value if value.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def validate_allocation(rows, profile, proposed, *, mode='dollars', allow_employer=False, as_of=None, snapshot=None):
    as_of = timestamp(as_of)
    budget = money(profile.get('regular_biweekly_contribution'))
    errors, missing, allocations, seen = [], [], [], set()
    if budget is None: missing.append('investor_profile.regular_biweekly_contribution')
    elif budget < 0 or budget > 1000000:
        errors.append('invalid_budget'); budget = None
    else: budget = budget.quantize(CENT, rounding=ROUND_HALF_UP)
    if mode not in ('dollars','percent'): errors.append('invalid_allocation_mode')
    by_ticker = {}
    for row in rows:
        ticker = str(row.get('ticker','')).strip().upper()
        if ticker in by_ticker: errors.append('ambiguous_source_security')
        by_ticker[ticker] = row
    for entry in proposed:
        ticker = str(entry.get('ticker','')).strip().upper()
        value = money(entry.get('amount' if mode=='dollars' else 'percent'))
        if ticker in seen: errors.append('duplicate_ticker')
        seen.add(ticker)
        if ticker not in by_ticker: errors.append('unknown_security')
        if not allow_employer and (ticker==profile.get('employer_stock_ticker') or by_ticker.get(ticker,{}).get('espp_enabled') is True):
            errors.append('unintended_espp_inclusion')
        if value is None or value < 0 or value > 1000000:
            errors.append('invalid_allocation_number'); value = None
        allocations.append(dict(ticker=ticker, raw=value))
    if mode=='percent' and not errors and budget is not None:
        total = sum((a['raw'] for a in allocations), Decimal(0))
        if total != 100 and not (budget==0 and total==0): errors.append('percent_total_must_equal_100')
        else:
            exact = [budget*a['raw']/100 for a in allocations]
            cents = [x.quantize(CENT, rounding=ROUND_FLOOR) for x in exact]
            remainder = int((budget-sum(cents))/CENT)
            order = sorted(range(len(cents)), key=lambda i: (-(exact[i]-cents[i]), allocations[i]['ticker']))
            for i in order[:remainder]: cents[i] += CENT
            for allocation, amount in zip(allocations,cents): allocation['amount'] = amount
    elif mode=='dollars':
        for allocation in allocations:
            if allocation['raw'] is not None:
                allocation['amount'] = allocation['raw'].quantize(CENT, rounding=ROUND_HALF_UP)
    allocated = sum((a.get('amount',Decimal(0)) for a in allocations), Decimal(0))
    unallocated = budget-allocated if budget is not None else None
    if unallocated is not None and unallocated != 0: errors.append('allocations_do_not_reconcile')
    details = []
    for allocation in allocations:
        row = by_ticker.get(allocation['ticker'], {})
        price = number(row.get('current_price'))
        dividend = number(row.get('annual_div_per_share'))
        if dividend is None and number(row.get('shares')) and number(row.get('annual_income')) is not None:
            dividend = number(row['annual_income'])/number(row['shares'])
        amount = allocation.get('amount')
        if price is None or price <= 0: missing.append(allocation['ticker']+':verified_price')
        if dividend is None or dividend < 0: missing.append(allocation['ticker']+':verified_dividend')
        incremental = float(amount)/price*dividend if amount is not None and price and price>0 and dividend is not None and dividend>=0 else None
        details.append(dict(ticker=allocation['ticker'], amount=float(amount) if amount is not None else None,
                            incremental_annual_income=incremental))
    current_values = [number(r.get('market_value')) for r in rows]
    current_income = [number(r.get('annual_income')) for r in rows]
    if any(v is None for v in current_values): missing.append('portfolio.market_value')
    if any(v is None for v in current_income): missing.append('portfolio.annual_income')
    valid = not errors and budget is not None
    additions = {d['ticker']:d['amount'] for d in details if d['amount'] is not None}
    increments = {d['ticker']:d['incremental_annual_income'] for d in details}
    after_values = [v+additions.get(str(r.get('ticker','')).upper(),0) if v is not None else None for r,v in zip(rows,current_values)]
    after_income = [v+increments.get(str(r.get('ticker','')).upper(),0) if v is not None and increments.get(str(r.get('ticker','')).upper(),0) is not None else None for r,v in zip(rows,current_income)]
    status = 'Invalid input' if errors else 'Insufficient data' if budget is None else 'Partially calculated' if missing else 'Calculated'
    return dict(metadata=metadata('regular_budget_cent_allocation', rows, as_of=as_of, snapshot=snapshot,
                status=status, missing=sorted(set(missing)), assumptions={'mode':mode,'budget':float(budget) if budget is not None else None,'allow_employer':allow_employer},
                limitations=['One proposed biweekly purchase, fractional shares, current verified dividend run rate; no execution, fees, taxes or future dividend guarantee.'],
                coverage=100*sum(d['incremental_annual_income'] is not None for d in details)/len(details) if details else 100),
                allocation_valid=valid, verified=valid and not missing,
                verification_scope='Budget and supplied-input arithmetic only; independent source authenticity/freshness is not asserted', errors=sorted(set(errors)),
                allocated=float(allocated), remaining_unallocated=float(unallocated) if unallocated is not None else None,
                incremental_annual_income=sum(d['incremental_annual_income'] for d in details) if valid and not missing else None,
                revised_portfolio_allocation=concentration(rows,after_values) if valid else None,
                revised_income_concentration=concentration(rows,after_income) if valid else None, allocations=details)
