"""Independent hypothetical shocks; inputs/records are never changed."""
from financial_calculation_common import number, metadata, verified, concentration, timestamp

MARKET_SHOCKS = {'market_correction': -.10, 'bear_market': -.20, 'severe_decline': -.35}
CASH_TYPES = {'cash', 'cash equivalent', 'cash equivalents'}
FIXED_TYPES = {'bond', 'bond fund', 'fixed income', 'treasury', 'fixed-income'}


def stress_tests(rows, profile=None, *, as_of=None, snapshot=None, lookthrough=()):
    as_of = timestamp(as_of)
    profile = profile or {}
    employer = profile.get('employer_stock_ticker')
    result = {}
    for name, shock in {**MARKET_SHOCKS, 'employer_decline': -.30, 'dividend_reduction': -.15,
                        'rates_increase': .02, 'rates_decrease': -.02}.items():
        rate = name.startswith('rates_')
        missing, invalid, details, warnings = [], [], [], []
        eligible_count = modeled = 0
        for row in rows:
            ticker = row.get('ticker', '')
            value, income, cost = (number(row.get(k)) for k in ('market_value', 'annual_income', 'cost_basis'))
            if any(v is not None and v < 0 for v in (value, income, cost)) or any(row.get(k) not in (None,'') and number(row.get(k)) is None for k in ('market_value','annual_income','cost_basis')):
                invalid.append(ticker)
            cash = str(row.get('asset_type', '')).lower() in CASH_TYPES
            eligible = not cash and row.get('stress_excluded') is not True
            affected = eligible and (name != 'employer_decline' or ticker == employer)
            if value is None: missing.append(ticker+':market_value')
            if income is None: missing.append(ticker+':annual_income')
            after, after_income, sensitivity = value, income, None
            if eligible: eligible_count += 1
            if rate and eligible:
                duration = row.get('duration')
                suitable = str(row.get('asset_type', '')).lower() in FIXED_TYPES
                sensitivity = number(duration.get('value')) if isinstance(duration, dict) else None
                if suitable and verified(duration, as_of) and duration.get('measure')=='modified_duration' and sensitivity is not None and 0 <= sensitivity <= 50:
                    fraction = -sensitivity*shock
                    if fraction < -1:
                        missing.append(ticker+':duration_linearization_out_of_range'); after = None
                    else:
                        after = value*(1+fraction) if value is not None else None
                        modeled += value is not None
                else:
                    after = None
                    missing.append(ticker+(':verified_modified_duration' if suitable else ':unsupported_rate_sensitivity'))
            elif affected:
                if name == 'dividend_reduction':
                    after_income = income*(1+shock) if income is not None else None
                else:
                    after = value*(1+shock) if value is not None else None
                modeled += value is not None
            if name == 'employer_decline' and not employer:
                missing.append('investor_profile.employer_stock_ticker')
            details.append(dict(ticker=ticker, eligible=eligible, affected=affected if not rate else eligible and after is not None,
                                original_value=value, projected_value=after,
                                value_change=after-value if after is not None and value is not None else None,
                                original_annual_income=income, projected_annual_income=after_income,
                                annual_income_change=after_income-income if after_income is not None and income is not None else None,
                                duration=sensitivity if rate and after is not None else None))
        # Separately valued verified ETF slices; never add the slice itself to
        # portfolio value or apply the employer shock to the entire fund.
        indirect, indirect_missing = [], []
        if name == 'employer_decline' and employer:
            funds = {}
            for r in rows:
                if str(r.get('asset_type','')).lower() in ('etf','cef','bond fund') and r.get('stress_excluded') is not True:
                    funds.setdefault(r.get('ticker'), []).append(r)
            for ticker, fund_rows in funds.items():
                if ticker==employer: continue
                candidates = [x for x in lookthrough if x.get('fund_ticker') == ticker and x.get('employer_ticker') == employer]
                valid = [x for x in candidates if verified(x, as_of) and x.get('identity_verified') is True
                         and str(x.get('security_id', '')).startswith(('ISIN:', 'CUSIP:'))
                         and number(x.get('weight')) is not None and 0 <= number(x['weight']) <= 1]
                if len(valid) != 1:
                    indirect_missing.append(ticker); continue
                fund_values = [number(r.get('market_value')) for r in fund_rows]
                if any(v is None for v in fund_values): indirect_missing.append(ticker); continue
                value = sum(fund_values)
                slice_value = value*number(valid[0]['weight'])
                loss = slice_value*shock
                indirect.append(dict(fund_ticker=ticker, employer_exposure=slice_value, value_change=loss,
                                     source=valid[0]['source'], as_of=valid[0]['as_of']))
                for target in (d for d in details if d['ticker']==ticker):
                    part_loss = target['original_value']*number(valid[0]['weight'])*shock
                    target['projected_value'] += part_loss
                    target['value_change'] += part_loss
            if indirect_missing:
                missing.extend(ticker+':verified_employer_fund_weight' for ticker in indirect_missing)
                warnings.append('Unverified fund employer exposure is excluded; this is not complete economic employer exposure.')
        original_values = [d['original_value'] for d in details]
        after_values = [d['projected_value'] for d in details]
        complete_values = all(v is not None and v >= 0 for v in original_values)
        original = sum(original_values) if complete_values else None
        projected = sum(after_values) if complete_values and all(v is not None for v in after_values) else None
        if name == 'employer_decline' and not employer: projected = None
        incomes = [d['original_annual_income'] for d in details]
        new_incomes = [d['projected_annual_income'] for d in details]
        original_income = sum(incomes) if all(v is not None for v in incomes) else None
        projected_income = sum(new_incomes) if all(v is not None for v in new_incomes) else None
        covered_value = sum(d['original_value'] for d in details if d['eligible'] and d['projected_value'] is not None and d['original_value'] is not None)
        eligible_value = sum(d['original_value'] or 0 for d in details if d['eligible'])
        coverage = covered_value/eligible_value*100 if eligible_value and complete_values else (100 if not eligible_count else None)
        status = 'Invalid input' if invalid else 'Not applicable' if not rows or not eligible_count else 'Partially calculated' if missing and modeled else 'Insufficient data' if missing else 'Calculated'
        if name=='employer_decline' and employer and not any(d['ticker']==employer and d['affected'] for d in details) and not indirect and not indirect_missing:
            status = 'Not applicable'
        if rate and not modeled and eligible_count: status = 'Insufficient data'
        if invalid: projected = projected_income = None
        delta = projected-original if projected is not None and original is not None else None
        cost_values = [number(r.get('cost_basis')) for r in rows]
        cost = sum(cost_values) if all(v is not None and v >= 0 for v in cost_values) else None
        limitations = ['Independent hypothetical scenario, not a forecast.',
                       'Uniform invested-position price shock; not historical asset-class sensitivity. Dividends unchanged.' if name in MARKET_SHOCKS
                       else 'Modified-duration first-order price approximation; excludes convexity, spread and unsupported asset sensitivities. Unmodeled holdings have no projected portfolio value.' if rate
                       else 'Price and income shocks are independent; no tax or behavioral assumptions.'] + warnings
        result[name] = dict(metadata=metadata('uniform_market_value_shock' if name in MARKET_SHOCKS else 'modified_duration' if rate else name,
                                rows, as_of=as_of, snapshot=snapshot, assumptions={'shock':shock, 'employer_ticker':employer},
                                missing=sorted(set(missing)), limitations=limitations, status=status, coverage=coverage),
            original_portfolio_value=original, projected_portfolio_value=projected,
            value_change=delta, value_change_pct=delta/original*100 if delta is not None and original else None,
            original_annual_income=original_income, projected_annual_income=projected_income,
            annual_income_lost=original_income-projected_income if original_income is not None and projected_income is not None else None,
            monthly_income_impact=(projected_income-original_income)/12 if original_income is not None and projected_income is not None else None,
            revised_yield_pct=projected_income/projected*100 if projected_income is not None and projected else None,
            revised_yield_on_cost_pct=projected_income/cost*100 if projected_income is not None and cost else None,
            recovery_required_pct=max(0, (original/projected-1)*100) if original is not None and projected and projected > 0 else None,
            concentration_before=concentration(rows, original_values) if not invalid else None, concentration_after=concentration(rows, after_values) if projected is not None else None,
            direct_employer_loss=sum(d['value_change'] or 0 for d in details if d['ticker']==employer) if employer else None,
            employer_allocation_before_pct=sum(v for r,v in zip(rows,original_values) if r.get('ticker')==employer)/original*100 if employer and original and complete_values else None,
            employer_allocation_after_pct=sum(d['projected_value'] or 0 for d in details if d['ticker']==employer)/projected*100 if employer and projected else None,
            indirect_employer_exposure=indirect, unresolved_indirect_funds=indirect_missing,
            exposure_scope='Direct plus verified disclosed slices; unresolved fund employer exposure is not estimated' if name=='employer_decline' else 'Independent scenario',
            modeled_value_change=sum(d['value_change'] or 0 for d in details), holdings=details)
    return result
