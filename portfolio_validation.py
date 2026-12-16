"""Read-only independent Decimal arithmetic; no providers or production formulas.

Currency tolerance is one cent, percentage tolerance .01 percentage point,
quantity tolerance 1e-8. Missing evidence never becomes a legitimate zero.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


def number(value):
    """Parse finite numeric evidence, preserving missing values."""
    try:
        result=Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation,ValueError,TypeError): return None


@dataclass(frozen=True)
class Tolerances:
    """Configurable metric-specific rounding limits."""
    currency: Decimal=Decimal('.01')
    percentage: Decimal=Decimal('.01')
    shares: Decimal=Decimal('.00000001')
    score: Decimal=Decimal('.06')


def validate_financials(inputs, payload, tolerances=Tolerances()):
    """Compare independent source arithmetic with detached application outputs.

    HD external beneficial exposure cannot use custody-only basis. Incomplete
    historical transactions do not establish remaining share quantities.
    """
    findings=[]
    def check(section,metric,actual,expected,ticker=None,tolerance=None,explanation='Independent source arithmetic.'):
        """Record evidence, difference and metric-specific tolerance without correction."""
        tol=tolerance if tolerance is not None else tolerances.currency
        a,e=number(actual),number(expected)
        delta=abs(a-e) if a is not None and e is not None else None
        status='UNVERIFIABLE' if delta is None else 'PASS' if delta<=tol else 'FAIL'
        findings.append(dict(validation_id=f'{section}.{ticker or "portfolio"}.{metric}',section=section,
            metric=metric,ticker=ticker,application_value=float(a) if a is not None else actual,
            independently_calculated_value=float(e) if e is not None else expected,
            absolute_difference=float(delta) if delta is not None else None,
            percentage_difference=float(delta/abs(e)*100) if delta is not None and e else None,
            tolerance=float(tol),status=status,explanation=explanation,data_source='Captured holdings / resolved Yahoo inputs',
            recommendation='Review evidence; no automatic correction.' if status=='FAIL' else None))
    active=[r for r in inputs if number(r.get('shares')) is not None and number(r['shares'])>0]
    outputs={r.get('ticker'):r for r in payload.get('holdings',[])}
    tickers=[r.get('ticker') for r in active]
    check('holdings','duplicate_tickers',len(tickers)-len(set(tickers)),0)
    for source in active:
        for field in ('asset_type','sector'):
            if not source.get(field):
                check('classification',field,None,None,source.get('ticker'),explanation='Classification unavailable; coverage limitation, not arithmetic failure.')
    rows=[]
    divide=lambda a,b: a/b if a is not None and b else None
    for row in active:
        ticker=row.get('ticker'); app=outputs.get(ticker,{})
        q,b,p=(number(row.get(k)) for k in ('shares','amount_invested','current_price'))
        dividend_values=[number(row.get(k)) for k in ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share')]
        d=next((value for value in dividend_values if value is not None and value>0),
               next((value for value in dividend_values if value is not None),None))
        v=q*p if p is not None else None; income=q*d if d is not None else None
        gain=v-b if v is not None and b is not None else None
        expected=dict(shares=q,market_value=v,cost_basis=b,average_cost=divide(b,q),unrealized_gain=gain,
            unrealized_gain_pct=divide(gain,b)*100 if b and gain is not None else None,
            annual_income=income,monthly_income=divide(income,Decimal(12)),
            dividend_yield_pct=divide(income,v)*100 if v and income is not None else None,
            yield_on_cost_pct=divide(income,b)*100 if b and income is not None else None)
        for metric,value in expected.items():
            actual=app.get(metric)
            if metric=='average_cost': actual=app.get('average_cost',app.get('avg_cost'))
            if metric=='dividend_yield_pct' and number(actual)==0 and income and income>0:
                # A missing Yahoo quote is distinct from a computed zero yield.
                actual=None
            check('holdings',metric,actual,value,ticker,tolerances.shares if metric=='shares' else tolerances.percentage if metric.endswith('pct') else None)
        rows.append((ticker,v,b,income,gain))
    def total(index):
        return sum((r[index] for r in rows),Decimal(0)) if all(r[index] is not None for r in rows) else None
    v,b,income,gain=(total(i) for i in (1,2,3,4))
    external=bool(payload.get('hd_historical_context',{}).get('available')) and any(r[0]=='HD' for r in rows)
    totals=payload.get('totals',{})
    expected=dict(portfolio_value=v,securities_market_value=v,cost_basis=b,unrealized_gain=gain,
        annual_income=income,monthly_income=divide(income,Decimal(12)),
        weighted_yield_pct=income/v*100 if v and income is not None else None,holdings_count=len(active))
    for metric,value in expected.items():
        check('totals',metric,totals.get(metric),None if external and metric!='holdings_count' else value,
            tolerance=tolerances.percentage if metric.endswith('pct') else None,
            explanation='HD combined exposure requires independent reconciliation evidence.' if external else 'Securities only; legacy cash excluded.')
    top=max((r for r in rows if r[1] is not None and r[1]>0),key=lambda r:r[1],default=None)
    if not all(r[1] is not None and r[1]>0 for r in rows): top=None
    top_name=top[0] if top else 'N/A'
    check('totals','largest_holding_match',1 if totals.get('largest_holding')==top_name else 0,None if external else 1,
          explanation=f'Independent largest holding: {top_name}.')
    check('totals','largest_holding_weight_pct',totals.get('largest_holding_weight_pct'),top[1]/v*100 if top and v and not external else None,tolerance=tolerances.percentage)
    for ticker,market,_,annual,_ in rows:
        check('allocation','portfolio_weight_pct',(number(outputs.get(ticker,{}).get('portfolio_weight_pct'))*100 if payload.get('holding_weight_unit')=='fraction' and number(outputs.get(ticker,{}).get('portfolio_weight_pct')) is not None else outputs.get(ticker,{}).get('portfolio_weight_pct')),market/v*100 if market is not None and v and not external else None,ticker,tolerances.percentage)
        if 'income_allocation_pct' in outputs.get(ticker,{}):
            check('income','income_allocation_pct',(number(outputs[ticker]['income_allocation_pct'])*100 if payload.get('holding_weight_unit')=='fraction' and number(outputs[ticker]['income_allocation_pct']) is not None else outputs[ticker]['income_allocation_pct']),annual/income*100 if annual is not None and income else None,ticker,tolerances.percentage)
    for namespace,allocation in payload.get('allocation',{}).items():
        amounts=[number(r.get('market_value')) for r in allocation]
        check('allocation',namespace,sum(amounts) if all(a is not None for a in amounts) else None,None if external else v,
              tolerance=tolerances.currency*max(1,len(amounts)),explanation='Separate disjoint namespace; aggregate display rounding allowed.')
        for index,row in enumerate(allocation):
            amount=number(row.get('market_value')); key='portfolio_weight_pct' if 'portfolio_weight_pct' in row else 'allocation_pct'
            check('allocation',f'{namespace}.{index}.{key}',row.get(key),amount/v*100 if amount is not None and v and not external else None,tolerance=tolerances.percentage)
    health=payload.get('health_score',{}); scores=health.get('subscores',{})
    weights={'diversification':15,'concentration':20,'income_stability':15,'dividend_growth_potential':10,'total_return_potential':10,'risk':20,'data_quality':10}
    for name in weights:
        s=number(scores.get(name))
        check('health',name,s,min(Decimal(100),max(Decimal(0),s)) if s is not None else None,tolerance=tolerances.score)
    weighted=sum(number(scores[k])*w/100 for k,w in weights.items()) if all(number(scores.get(k)) is not None for k in weights) else None
    check('health','overall_score',health.get('overall_score'),weighted,tolerance=tolerances.score)
    assumptions=payload.get('export_assumptions',{}); contribution=number(assumptions.get('projection_biweekly')); rate=number(assumptions.get('projection_return_pct'))
    if rate is not None: rate=(rate/100 if rate>1 else rate)/26
    for years in (10,20):
        expected=None
        if v is not None and contribution is not None and rate is not None and not external:
            expected=v
            for _ in range(years*26): expected=expected*(1+rate)+contribution
        check('projections',f'projected_{years}y_value',payload.get('projections',{}).get(f'projected_{years}y_value'),expected)
    # Independent recurrence preserves the existing linear Snowball methodology,
    # excluding all HD income and ESPP/special contributions.
    snowball=payload.get('snowball',{})
    regular=number(assumptions.get('projection_biweekly'))
    snow_rows=[r for r in rows if r[0]!='HD']
    snow_income=sum((r[3] for r in snow_rows),Decimal(0)) if all(r[3] is not None for r in snow_rows) else None
    snow_value=sum((r[1] for r in snow_rows),Decimal(0)) if all(r[1] is not None for r in snow_rows) else None
    annual=regular*26 if regular is not None else None
    growth=annual*snow_income/snow_value if annual is not None and snow_income is not None and snow_value else None
    check('snowball','annual_contribution',snowball.get('annual_contribution'),annual)
    check('snowball','current_annual_income',snowball.get('current_annual_income'),snow_income)
    check('snowball','annual_income_growth',snowball.get('annual_income_growth'),growth)
    for index,multiple in enumerate((Decimal('.25'),Decimal('.5'),Decimal(1),Decimal(2))):
        milestone=(snowball.get('milestones',[])+[{}]*4)[index]
        target=annual*multiple if annual is not None else None
        years=max(Decimal(0),(target-snow_income)/growth) if target is not None and snow_income is not None and growth else None
        check('snowball',f'{index}.target',milestone.get('target_annual_income'),target)
        check('snowball',f'{index}.years',milestone.get('years_to_reach'),years,tolerance=tolerances.percentage)
    # Ranking and alert checks use recorded components but independent ordering.
    if all(number(scores.get(k)) is not None for k in weights):
        for name,reverse in [('strongest',True),('weakest',False)]:
            expected_names=[key.replace('_',' ').title() for key in sorted(scores,key=lambda key:number(scores[key]),reverse=reverse)[:3]]
            check('health',name+'_ranking',int(health.get(name)==expected_names),1)
    if not external and top and v:
        concentration=top[1]/v*100>40
        check('health','concentration_alert',int(any('Concentration alert:' in str(a) for a in health.get('alerts',[]))),int(concentration))
    # Validate exposure namespaces separately. Direct sectors are a subset;
    # unresolved fund amounts account for missing coverage rather than an error.
    exposure=payload.get('exposure',{})
    direct=exposure.get('direct_sector_exposure',[])
    for index,row in enumerate(direct):
        amount=number(row.get('market_value'))
        check('sector',f'{index}.weight',row.get('portfolio_weight_pct'),amount/v*100 if amount is not None and v and not external else None,tolerance=tolerances.percentage)
    resolved=exposure.get('look_through_exposure',[])
    unresolved=exposure.get('unresolved_fund_exposure',[])
    fund_values=[r[1] for r in rows if outputs.get(r[0],{}).get('asset_type') in ('ETF','Bond Fund','CEF')]
    fund_total=sum(fund_values,Decimal(0)) if all(x is not None for x in fund_values) else None
    amounts=[number(r.get('market_value')) for r in resolved+unresolved]
    check('exposure','resolved_plus_unresolved',sum(amounts) if all(x is not None for x in amounts) else None,
          None if external else fund_total,tolerance=tolerances.currency*max(1,len(amounts)),
          explanation='Resolved and explicitly unresolved fund exposure must reconcile once.')
    for namespace,records,key in [('direct',direct,'sector'),('lookthrough',resolved,'sector')]:
        labels=[r.get(key) for r in records]
        check('exposure',namespace+'_duplicate_labels',len(labels)-len(set(labels)),0)
    # Transaction evidence contains no notes, account numbers or database IDs.
    evidence=payload.get('transaction_evidence',[])
    realized=Decimal(0);complete=True;signatures=set()
    for index,transaction in enumerate(evidence):
        if transaction.get('transaction_status')!='ACTIVE' or transaction.get('transaction_type')!='SELL': continue
        t=transaction; ticker=t.get('ticker'); get=lambda k:number(t.get(k))
        quantity,price,net,basis_sold=get('shares'),get('price_per_share'),get('net_proceeds'),get('cost_basis_sold')
        gross=quantity*price if quantity is not None and price is not None else None
        check('transactions',f'{index}.gross_proceeds',t.get('gross_proceeds'),gross,ticker)
        result=net-basis_sold if net is not None and basis_sold is not None else None
        check('transactions',f'{index}.realized_gain_loss',t.get('realized_gain_loss'),result,ticker)
        if result is None: complete=False
        else: realized+=result
        before,after=get('shares_before'),get('shares_after')
        check('transactions',f'{index}.remaining_shares',after,before-quantity if before is not None and quantity is not None else None,ticker,tolerances.shares)
        basis_before,basis_after=get('cost_basis_before'),get('cost_basis_after')
        check('transactions',f'{index}.remaining_basis',basis_after,basis_before-basis_sold if basis_before is not None and basis_sold is not None else None,ticker)
        if t.get('cost_basis_method')=='AVERAGE_COST_ESTIMATE':
            check('transactions',f'{index}.average_cost_basis_sold',basis_sold,basis_before/before*quantity if basis_before is not None and before and quantity is not None else None,ticker)
        fees,adjustment=get('explicit_fees'),get('proceeds_adjustment')
        check('transactions',f'{index}.proceeds_accounting',net,gross-fees+adjustment if all(x is not None for x in (gross,fees,adjustment)) else None,ticker)
        signature=tuple(str(t.get(k)) for k in ('ticker','transaction_date','shares','price_per_share','net_proceeds'))
        if signature in signatures:
            check('transactions',f'{index}.possible_duplicate',1,0,ticker,explanation='Identical economic event; review evidence before treating as duplicate.')
            findings[-1]['status']='WARNING'
        signatures.add(signature)
    if evidence:
        check('transactions','lifetime_realized',payload.get('transaction_summary',{}).get('lifetime_realized'),realized if complete else None)
    for section,reason in [('transactions','Complete purchase history not captured; remaining quantities and historical reversals cannot be reconciled.'),('exposure','Unresolved and overlapping look-through need source evidence; missing coverage is not a calculation failure.')]:
        check(section,'source_evidence',None,None,explanation=reason)
    for f in findings:
        for k,value in f.items():
            if isinstance(value,Decimal): f[k]=float(value)
    return {'findings':findings,'summary':{s:sum(f['status']==s for f in findings) for s in ('PASS','WARNING','FAIL','UNVERIFIABLE','NOT_APPLICABLE')}}
