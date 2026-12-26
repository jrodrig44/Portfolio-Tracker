"""Pure adapter from resolved financial rows to Phase 2 local analytics."""
from financial_calculation_common import number, metadata, input_reference, timestamp
from portfolio_derived import reliable_per_share_dividend
from portfolio_stress import stress_tests
from dataclasses import asdict
from portfolio_projection import projections, SCENARIOS


def calculation_rows(holdings, economic_metrics, evidence=None):
    raw = {str(r.get('ticker','')).upper():r for r in holdings}
    durations = (evidence or {}).get('durations', {})
    rows = []
    for row in economic_metrics.to_dict(orient='records'):
        ticker = str(row.get('ticker','')).upper()
        original = raw.get(ticker,{})
        shares, price = number(row.get('shares')), number(row.get('current_price'))
        if price == 0 and number(original.get('current_price')) is None: price = None
        dividend = reliable_per_share_dividend(row)
        if dividend == 0 and reliable_per_share_dividend(original) is None and not row.get('dividend_source'): dividend = None
        value = shares*price if shares is not None and price is not None else None
        income = shares*dividend if shares is not None and dividend is not None else None
        cost = number(row.get('cost_basis'))
        if number(original.get('amount_invested')) is None: cost = None
        if ticker=='HD' and economic_metrics.attrs.get('unrealized_gain_basis_scope')=='custody_only_known_basis' and shares != number(original.get('shares')):
            cost = None
        duration = durations.get(ticker)
        rows.append(dict(ticker=ticker, shares=shares, current_price=price, annual_div_per_share=dividend,
            market_value=value, annual_income=income, cost_basis=cost, asset_type=str(row.get('asset_type') or ''),
            espp_enabled=bool(row.get('espp_enabled',False)), stress_excluded=original.get('stress_excluded') is True,
            duration={k:duration.get(k) for k in ('value','measure','source','status','as_of','valid_until')} if isinstance(duration,dict) else None))
    return rows


def build_financial_calculations(holdings, economic_metrics, profile, *, as_of, external=None, export_assumptions=None,
                                 employer_security=None, employer_status=None):
    external, existing = external or {}, export_assumptions or {}
    evidence = external.get('calculation_evidence') or {}
    rows = calculation_rows(holdings, economic_metrics, evidence)
    reference = input_reference(rows, profile)
    frequency = existing.get('espp_purchase_frequency', '6_months')
    employer = next((r for r in holdings if str(r.get('ticker','')).upper()==profile.get('employer_stock_ticker')), {})
    months = number(employer.get('espp_purchase_frequency_months'))
    if months is None and isinstance(employer_status, dict):
        # A closed employer position is absent from the active holdings; the saved cadence still applies.
        months = number(employer_status.get('purchase_frequency_months'))
    if months in (3,6,12): frequency = f'{int(months)}_months'
    supplied = external.get('projection_assumptions')
    scenarios = {name:asdict(value) for name,value in SCENARIOS.items()}
    if isinstance(supplied,dict):
        for name, overrides in supplied.items():
            scenarios[name] = {**scenarios.get(name,{}), **overrides} if isinstance(overrides,dict) else overrides
    elif supplied is not None:
        scenarios = {'Invalid configuration':None}
    projected = projections(rows, profile, scenarios=scenarios, purchase_frequency=frequency, as_of=as_of, snapshot=reference,
                            employer_security=employer_security, employer_yield_assumption=external.get('employer_yield_assumption'))
    stress = stress_tests(rows, profile, as_of=as_of, snapshot=reference, lookthrough=evidence.get('employer_lookthrough') or [])
    missing = [str(r['ticker'])+':'+key for r in rows for key in ('market_value','annual_income') if r[key] is None]
    for key in ('regular_biweekly_contribution','espp_biweekly_contribution','investment_horizon_years','employer_stock_ticker'):
        if profile.get(key) is None: missing.append('investor_profile.'+key)
    coverage = sum(r['market_value'] is not None and r['annual_income'] is not None for r in rows)/len(rows)*100 if rows else 100
    child_statuses = [r['metadata']['status'] for r in stress.values()]+[r['metadata']['status'] for r in projected['scenarios'].values()]
    for result in list(stress.values())+list(projected['scenarios'].values()):
        missing.extend(result['metadata']['missing_inputs'])
    missing = sorted(set(missing))
    status = 'Invalid input' if 'Invalid input' in child_statuses else 'Partially calculated' if missing or any(s in ('Partially calculated','Insufficient data') for s in child_statuses) else 'Calculated'
    return dict(schema_version='deterministic-financials-1',
        metadata=metadata('Independent local hypothetical calculations; legacy finance unchanged', rows, as_of=as_of, snapshot=reference,
            missing=missing, coverage=coverage, status=status,
            limitations=['Hypothetical scenarios are independent, not predictions or recommendations.',
                         'Calculation coverage and mathematical validation are distinct; consult each result metadata.']),
        # ``configuration`` is part of the freshness fingerprint, so it only gains a key when an explicit scenario assumption is
        # supplied; saved assessments therefore stay comparable across the upgrade and quote movement stays market movement.
        configuration=dict(espp_purchase_frequency=frequency, projection_assumptions=projected['assumptions'],
                           **({'employer_yield_assumption': external['employer_yield_assumption']} if external.get('employer_yield_assumption') is not None else {})),
        employer=dict(security=employer_security, espp=employer_status),
        stress_testing=stress, long_term_projections=projected,
        contribution_comparisons={name:value.get('incremental_impacts',[]) for name,value in projected['scenarios'].items()},
        espp_projections={name:[{k:r[k] for k in ('years','total_espp_employee_contributions','estimated_espp_discount_benefit','espp_pending_payroll_cash','metadata')}
                              for r in value.get('horizons',[])] for name,value in projected['scenarios'].items()},
        dividend_income_milestones=projected['milestones'])


def compact_calculations(package):
    """Numerical summaries only; full holdings and ledgers stay in local reports."""
    if not isinstance(package,dict) or package.get('schema_version')!='deterministic-financials-1': return {}
    summary = dict(methodology='Separate hypothetical capital/dividend ledger; existing Snowball remains linear.',
        metadata={**package['metadata'], 'missing_inputs':package['metadata']['missing_inputs'][:12], 'missing_input_count':len(package['metadata']['missing_inputs'])}, assumptions=package['configuration'],
        stress_testing={name:{k:row.get(k) for k in ('original_portfolio_value','projected_portfolio_value','value_change','value_change_pct',
                'projected_annual_income','monthly_income_impact','recovery_required_pct','employer_allocation_after_pct')} |
                {'status':row['metadata']['status'],'coverage_pct':row['metadata']['coverage_pct'], 'missing_inputs':row['metadata']['missing_inputs'][:12],
                 'missing_input_count':len(row['metadata']['missing_inputs'])} for name,row in package['stress_testing'].items()},
        long_term_projections={name:dict(status=value['metadata']['status'], missing_inputs=value['metadata']['missing_inputs'][:12], missing_input_count=len(value['metadata']['missing_inputs']),
            columns=['years','ending_portfolio_value','annual_dividend_income','inflation_adjusted_portfolio_value','total_regular_contributions','total_espp_employee_contributions','estimated_espp_discount_benefit'],
            values=[[r[k] for k in ('years','ending_portfolio_value','annual_dividend_income','inflation_adjusted_portfolio_value','total_regular_contributions','total_espp_employee_contributions','estimated_espp_discount_benefit')] for r in value.get('horizons',[])])
            for name,value in package['long_term_projections']['scenarios'].items()},
        contribution_comparisons={name:[{k:v for k,v in r.items() if k!='metadata'} for r in rows] for name,rows in package['contribution_comparisons'].items()},
        dividend_income_milestones={name:[{k:r[k] for k in ('target_annual_income','estimated_years','estimated_date','outcome')} for r in rows]
                                   for name,rows in package['dividend_income_milestones'].items()},
        local_details='Per-holding stress effects, full reconciliation, cash/dividend ledgers and complete missing-input inventories retained in local comprehensive report.')
    def rounded(value):
        if isinstance(value,float): return round(value,6)
        if isinstance(value,dict): return {k:rounded(v) for k,v in value.items()}
        if isinstance(value,list): return [rounded(v) for v in value]
        return value
    return rounded(summary)
