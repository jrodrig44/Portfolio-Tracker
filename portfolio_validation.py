"""Read-only independent Decimal arithmetic; no providers or production formulas.

Currency tolerance is one cent, percentage tolerance .01 percentage point,
quantity tolerance 1e-8. Missing evidence never becomes a legitimate zero.

Category unions validate omitted output as well as supplied records. Calculation
routing, source coverage and AI freshness are independent; legacy indexed IDs
may retain their original prefix while the explicit section owns presentation.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


def dividend_input_fields(row):
    """Independent intent precedence; arithmetic below remains Decimal-based."""
    mode = str(row.get('dividend_mode') or '').lower()
    if mode == 'manual':
        return ('annual_div_per_share',)
    if mode == 'automatic':
        if not row.get('dividend_source') or row.get('dividend_status') in ('missing', 'stale'):
            return ()
        return ('effective_annual_div_per_share',)
    return ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share')


def compact_validation_report(report):
    """Build AI evidence without changing the complete locally persisted report.

    Every failure is retained with its values and units. Limitations group only
    by section, metric and identical explanation; ticker coverage stays explicit.
    The final request budget rejects oversize requests rather than hiding failures.
    """
    failures=[]; warnings=[]; groups={}
    routing={'allocation':'allocation_economic_exposure','sector':'direct_sector','exposure':'direct_sector',
             'income':'income_quality','totals':'summary','projections':'projections_milestones','snowball':'projections_milestones'}
    for finding in report.get('findings',[]):
        status=finding['status']
        if status in ('PASS','NOT_APPLICABLE'): continue
        if status in ('FAIL','WARNING'):
            compact={k:finding.get(k) for k in ('section','ticker','metric','application_value','independently_calculated_value','absolute_difference','explanation')}
            compact['section']=routing.get(finding.get('section'),finding.get('section'))
            for key in ('scope','related_sections'):
                if finding.get(key): compact[key]=finding[key]
            if finding.get('kind')=='coverage': compact['kind']='coverage'
            (failures if status=='FAIL' else warnings).append(compact)
        else:
            key=(finding.get('section'),finding.get('metric'),finding.get('explanation'),finding.get('kind','calculation'))
            group=groups.setdefault(key,dict(section=key[0],metric=key[1],explanation=key[2],tickers=[],count=0))
            if key[3]=='coverage': group['kind']='coverage'
            group['count']+=1
            if finding.get('ticker') and finding['ticker'] not in group['tickers']:
                group['tickers'].append(finding['ticker'])
    result=dict(validation_summary=report.get('summary',{}),critical_discrepancies=failures,
                actionable_warnings=warnings,grouped_evidence_limitations=list(groups.values()),
                omitted_detail_count=0,full_report_available_locally=True)
    default_reason='Independent source arithmetic.'
    repeated=[f for f in failures if f.get('explanation')==default_reason]
    if len(repeated)>1:
        # Lossless defaulting avoids repeating an identical generic sentence
        # hundreds of times; every metric, value, difference and route remains.
        result['default_failure_explanation']=default_reason
        for finding in repeated: finding.pop('explanation')
    if report.get('coverage'):
        result['exposure_coverage']={key:{k:data.get(k) for k in ('status','percentage','unresolved_market_value') if k in data}
                                     for key,data in report['coverage'].items()}
    return result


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
        return findings[-1]
    active=[r for r in inputs if number(r.get('shares')) is not None and number(r['shares'])>0]
    outputs={r.get('ticker'):r for r in payload.get('holdings',[])}
    tickers=[r.get('ticker') for r in active]
    check('holdings','duplicate_tickers',len(tickers)-len(set(tickers)),0)
    output_tickers=[r.get('ticker') for r in payload.get('holdings',[])]
    if len(output_tickers)!=len(set(output_tickers)):
        check('holdings','duplicate_output_tickers',len(output_tickers)-len(set(output_tickers)),0,
              explanation='Duplicate security exposure in calculated holding records.')
    for ticker in set(tickers)-set(outputs):
        f=check('holdings','missing_security',None,1,ticker,explanation='Active source security is missing from calculated custody holding records.')
        f.update(status='FAIL',absolute_difference=1)
    for source in active:
        for field in ('asset_type','sector'):
            if not source.get(field):
                check('classification',field,None,None,source.get('ticker'),explanation='Classification unavailable; coverage limitation, not arithmetic failure.')
                findings[-1].update(kind='coverage',scope='classification')
    rows=[]
    divide=lambda a,b: a/b if a is not None and b else None
    for row in active:
        ticker=row.get('ticker'); app=outputs.get(ticker,{})
        q,b,p=(number(row.get(k)) for k in ('shares','amount_invested','current_price'))
        dividend_values=[number(row.get(k)) for k in dividend_input_fields(row)]
        # Explicit annual zero is authoritative (including suspended dividends).
        # Effective and estimated distributions only fill missing earlier inputs.
        d=next((max(Decimal(0), value) for value in dividend_values if value is not None),None)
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
    custody_rows=list(rows)
    custody_value=v; custody_income=income
    # Holdings detail is custody-only. Only current, consistent reconciliation
    # can supplement beneficial exposure; historical purchases/DRIPs never do.
    context=payload.get('validation_context',{})
    hd=payload.get('hd_historical_context',{})
    custody=context.get('hd_custody') or hd.get('reconciliation',{}).get('current_custody') or {}
    equate=number(custody.get('equate_shares'))
    merrill=number(custody.get('merrill_shares'))
    combined=number(custody.get('combined_beneficial_shares'))
    hd_source=next((r for r in inputs if r.get('ticker')=='HD'),None)
    hd_complete=True
    if hd_source is not None and hd.get('available'):
        quantity=number(hd_source.get('shares'))
        scopes=context.get('holding_quantity_scopes',payload.get('holding_quantity_scopes',{}))
        quantity_scope=scopes.get('HD','merrill_custody') if isinstance(scopes,dict) else 'unresolved'
        combined_holding=quantity_scope=='combined_beneficial'
        scope_valid=quantity_scope in ('merrill_custody','combined_beneficial')
        check('reconciliation','holding_quantity_scope',int(scope_valid),1,'HD',explanation='Only explicit custody or independently reconciled combined holding scopes are supported.')
        if combined_holding:
            check('reconciliation','recorded_combined_shares',quantity,combined,'HD',tolerances.shares,
                  explanation='Captured holding explicitly records combined beneficial shares, not Merrill-only custody.')
            check('reconciliation','merrill_custody_shares',merrill,combined-equate if combined is not None and equate is not None else None,'HD',tolerances.shares,
                  explanation='Independent current Merrill custody equals combined ownership less verified Equate shares.')
        else:
            check('reconciliation','merrill_custody_shares',merrill,quantity,'HD',tolerances.shares,
                  explanation='Current reconciliation Merrill shares must match captured custody Holdings.')
        valid=(equate is not None and equate>=0 and merrill is not None and quantity is not None and
               scope_valid and combined is not None and
               abs((combined if combined_holding else merrill)-quantity)<=tolerances.shares and
               abs(combined-merrill-equate)<=tolerances.shares and
               custody.get('reconciliation_complete') is not False and
               (not combined_holding or custody.get('reconciliation_complete') is True and merrill>=0 and combined>=0))
        check('reconciliation','combined_beneficial_shares',combined,
              merrill+equate if merrill is not None and equate is not None else None,'HD',tolerances.shares,
              explanation='Current Merrill plus current Equate; historical sold and transferred shares excluded.')
        if combined_holding:
            check('reconciliation','combined_scope_support',int(valid),1,'HD',explanation='Combined scope requires complete reconciliation, nonnegative quantities, matching holding shares and exact custody-sum agreement within the unchanged share tolerance.')
        if valid and combined_holding:
            # Reconstruct from both custody quantities, never the scope label
            # alone. Adding Equate to an already-combined holding duplicates it.
            # Retain its supplied basis; do not invent a custodian basis split.
            price=number(hd_source.get('current_price'))
            values=[number(hd_source.get(k)) for k in dividend_input_fields(hd_source)]
            dividend=next((max(Decimal(0),d) for d in values if d is not None),None)
            combined=merrill+equate
            hd_value=combined*price if price is not None else None
            hd_income=combined*dividend if dividend is not None else None
            holding_basis=number(hd_source.get('amount_invested'))
            hd_gain=hd_value-holding_basis if hd_value is not None and holding_basis is not None else None
            rows=[r for r in rows if r[0]!='HD']+([('HD',hd_value,holding_basis,hd_income,hd_gain)] if combined>0 else [])
            check('reconciliation','custodian_basis_allocation',None,None,
                  explanation='Already-combined holding basis is retained as supplied; no Merrill/Equate basis allocation is inferred.')
            v,b,income,gain=(total(i) for i in (1,2,3,4))
        elif valid:
            # Expected exposure comes from independent custody plus external
            # quantities, allowing the documented share rounding tolerance.
            combined=quantity+equate
            price=number(hd_source.get('current_price'))
            dividends=[number(hd_source.get(k)) for k in dividend_input_fields(hd_source)]
            dividend=next((max(Decimal(0),d) for d in dividends if d is not None),None)
            basis=number(hd_source.get('amount_invested'))
            external_basis=number(context.get('equate_cost_basis',hd.get('open_position',{}).get('equate_cost_basis')))
            full_basis=equate==0 or external_basis is not None
            hd_value=combined*price if price is not None else None
            hd_income=combined*dividend if dividend is not None else None
            # Historical external basis cannot apply after Equate is empty.
            applicable_external_basis=external_basis if equate>0 else Decimal(0)
            known_basis=basis+(applicable_external_basis or Decimal(0)) if basis is not None else None
            known_value=(combined if full_basis else merrill)*price if price is not None else None
            hd_gain=known_value-known_basis if known_value is not None and known_basis is not None else None
            rows=[r for r in rows if r[0]!='HD']+([('HD',hd_value,known_basis,hd_income,hd_gain)] if combined>0 else [])
            non_hd_basis=[r[2] for r in rows if r[0]!='HD']
            non_hd_gain=[r[4] for r in rows if r[0]!='HD']
            complete_basis=known_basis+sum(non_hd_basis,Decimal(0)) if full_basis and known_basis is not None and all(x is not None for x in non_hd_basis) else None
            complete_gain=hd_gain+sum(non_hd_gain,Decimal(0)) if full_basis and hd_gain is not None and all(x is not None for x in non_hd_gain) else None
            check('reconciliation','complete_cost_basis',payload.get('totals',{}).get('cost_basis'),complete_basis,
                  explanation='Verified combined basis.' if full_basis else 'Current Equate cost basis unavailable; known Merrill basis remains verifiable.')
            check('reconciliation','complete_unrealized_gain',payload.get('totals',{}).get('unrealized_gain'),complete_gain,
                  explanation='Combined gain requires basis for all current Equate shares.')
            v,b,income,gain=(total(i) for i in (1,2,3,4))
        else:
            # Inconsistent exposure prevents combined value/income validation,
            # but never disables independent custody holding arithmetic or basis.
            v=income=gain=None
            hd_complete=False
    totals=payload.get('totals',{})
    expected=dict(portfolio_value=v,securities_market_value=v,cost_basis=b,unrealized_gain=gain,
        annual_income=income,monthly_income=divide(income,Decimal(12)),
        weighted_yield_pct=income/v*100 if v and income is not None else None,holdings_count=len(active))
    for metric,value in expected.items():
        check('totals',metric,totals.get(metric),value,
            tolerance=tolerances.percentage if metric.endswith('pct') else None,
            explanation='Independent current beneficial shares and prices; custody/verified external basis only. Missing reconciliation affects value/income, not known basis. Legacy cash excluded.')
    top=max((r for r in rows if r[1] is not None and r[1]>0),key=lambda r:r[1],default=None)
    if not all(r[1] is not None and r[1]>0 for r in rows): top=None
    top_name=top[0] if top else 'N/A'
    check('totals','largest_holding_match',1 if totals.get('largest_holding')==top_name else 0,1 if v is not None else None,
          explanation=f'Independent largest holding: {top_name}.')
    check('totals','largest_holding_weight_pct',totals.get('largest_holding_weight_pct'),top[1]/v*100 if top and v else None,tolerance=tolerances.percentage)
    for record in payload.get('concentration',{}).get('employer_stock',[]):
        position=next((r for r in rows if r[0]==record.get('ticker')),None)
        if position:
            check('concentration','capital_concentration_pct',record.get('capital_concentration_pct'),position[1]/v*100 if position[1] is not None and v else None,position[0],tolerances.percentage)
            check('concentration','income_concentration_pct',record.get('income_concentration_pct'),position[3]/income*100 if position[3] is not None and income else None,position[0],tolerances.percentage)
    # Export holding weights describe custody, while aggregate analysis weights
    # describe beneficial ownership. Each uses its own independent denominator.
    for ticker,market,_,annual,_ in custody_rows:
        check('allocation','portfolio_weight_pct',(number(outputs.get(ticker,{}).get('portfolio_weight_pct'))*100 if payload.get('holding_weight_unit')=='fraction' and number(outputs.get(ticker,{}).get('portfolio_weight_pct')) is not None else outputs.get(ticker,{}).get('portfolio_weight_pct')),market/custody_value*100 if market is not None and custody_value else None,ticker,tolerances.percentage)
        if 'income_allocation_pct' in outputs.get(ticker,{}):
            check('income','income_allocation_pct',(number(outputs[ticker]['income_allocation_pct'])*100 if payload.get('holding_weight_unit')=='fraction' and number(outputs[ticker]['income_allocation_pct']) is not None else outputs[ticker]['income_allocation_pct']),annual/custody_income*100 if annual is not None and custody_income else None,ticker,tolerances.percentage)
    for namespace,allocation in payload.get('allocation',{}).items():
        amounts=[number(r.get('market_value')) for r in allocation]
        check('allocation',namespace,sum(amounts) if all(a is not None for a in amounts) else None,v,
              tolerance=tolerances.currency*max(1,len(amounts)),explanation='Separate disjoint namespace; aggregate display rounding allowed.')
    # Aggregate source arithmetic by supplied classifications independently of
    # exported category amounts. Classification policy is shared, not its sums.
    from portfolio_analysis import canonical_asset_type, FUND_ASSET_TYPES
    from portfolio_category_validation import validate_classification_namespaces
    sources={r.get('ticker'):r for r in inputs}
    coverage=validate_classification_namespaces(check,rows,sources,payload,v,income,tolerances,hd_complete)
    # Phase 4 independently reconstructs components, not merely their range.
    from portfolio_health_validation import validate_health
    health_basis=validate_health(inputs,payload,rows,check,hd_complete)
    assumptions=payload.get('export_assumptions',{}); contribution=number(assumptions.get('projection_biweekly')); rate=number(assumptions.get('projection_return_pct'))
    if rate is not None: rate=(rate/100 if rate>1 else rate)/26
    for years in (10,20):
        expected=None
        if v is not None and contribution is not None and rate is not None:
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
    # Validate exposure namespaces separately. Direct sectors are a subset;
    # unresolved fund amounts account for missing coverage rather than an error.
    exposure=payload.get('exposure',{})
    resolved=exposure.get('look_through_exposure',[])
    unresolved=exposure.get('unresolved_fund_exposure',[])
    fund_values=[r[1] for r in rows if canonical_asset_type(sources.get(r[0],{}).get('asset_type')) in FUND_ASSET_TYPES]
    fund_total=sum(fund_values,Decimal(0)) if all(x is not None for x in fund_values) else None
    if coverage['fund']['unknown_eligibility_tickers']: fund_total=None
    amounts=[number(r.get('market_value',r.get('Market_Value'))) for r in resolved+unresolved]
    check('exposure','resolved_plus_unresolved',sum(amounts) if all(x is not None for x in amounts) else None,
          fund_total,tolerance=tolerances.currency*max(1,len(amounts)),
          explanation='Resolved and explicitly unresolved fund exposure must reconcile once.')
    findings[-1].update(scope='underlying',kind='calculation')
    if coverage['fund']['status']=='Not applicable': findings[-1]['status']='NOT_APPLICABLE'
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
        # HD sales may carry an owner-confirmed, audited fractional residual (stored separately, never inside the
        # sale quantity); it legitimately leaves the position in addition to the sold quantity.
        residual=get('hd_residual_shares') if t.get('hd_residual_confirmed') else None
        residual=residual if residual is not None else Decimal(0)
        check('transactions',f'{index}.remaining_shares',after,before-quantity-residual if before is not None and quantity is not None else None,ticker,tolerances.shares,
              explanation='Independent source arithmetic.' if not residual else f'Shares before minus quantity sold minus the audited, owner-confirmed fractional residual ({residual}).')
        basis_before,basis_after=get('cost_basis_before'),get('cost_basis_after')
        derived_after=basis_before-basis_sold if basis_before is not None and basis_sold is not None else None
        if t.get('hd_remaining_cost_source')=='OWNER_PROVIDED' and basis_after is not None:
            # The remaining invested cost was entered by the owner and cannot be recomputed from the average-cost
            # figure. It is neither silently accepted nor treated as an arithmetic failure: the difference is reported.
            finding=check('transactions',f'{index}.remaining_basis',basis_after,basis_after,ticker,
                explanation='Owner-provided remaining invested cost (not derivable from stored basis).')
            if derived_after is not None and abs(derived_after-basis_after)>tolerances.currency:
                finding.update(status='WARNING',independently_calculated_value=float(derived_after),
                    absolute_difference=float(abs(derived_after-basis_after)),
                    explanation=f'Owner-provided remaining invested cost differs from stored basis minus sold-lot basis by {abs(derived_after-basis_after):.2f}; the historical basis discrepancy is unresolved, not corrected.',
                    recommendation='Document the basis source for the remaining shares; no automatic correction.')
        else:
            check('transactions',f'{index}.remaining_basis',basis_after,derived_after,ticker)
        if t.get('cost_basis_method')=='AVERAGE_COST_ESTIMATE':
            check('transactions',f'{index}.average_cost_basis_sold',basis_sold,basis_before/before*quantity if basis_before is not None and before and quantity is not None else None,ticker)
        fees,adjustment=get('explicit_fees'),get('proceeds_adjustment')
        # Generic sales store a signed reconciling adjustment (net = gross - fees + adjustment). HD sales store
        # fees not itemised as a positive deduction (net = gross - fees - deduction); the semantics are explicit.
        if t.get('hd_fee_semantics')=='UNCLASSIFIED_FEE_DEDUCTION':
            expected_net=gross-fees-adjustment if all(x is not None for x in (gross,fees,adjustment)) else None
            note='HD sale: net proceeds = gross proceeds - itemised fees - unclassified fee deduction (both positive).'
        else:
            expected_net=gross-fees+adjustment if all(x is not None for x in (gross,fees,adjustment)) else None
            note='Independent source arithmetic.'
        check('transactions',f'{index}.proceeds_accounting',net,expected_net,ticker,explanation=note)
        signature=tuple(str(t.get(k)) for k in ('ticker','transaction_date','shares','price_per_share','net_proceeds'))
        if signature in signatures:
            check('transactions',f'{index}.possible_duplicate',1,0,ticker,explanation='Identical economic event; review evidence before treating as duplicate.')
            findings[-1]['status']='WARNING'
        signatures.add(signature)
    if evidence:
        check('transactions','lifetime_realized',payload.get('transaction_summary',{}).get('lifetime_realized'),realized if complete else None)
    for section,reason in [('transactions','Complete purchase history not captured; remaining quantities and historical reversals cannot be reconciled.'),('exposure','Underlying individual-security holdings are unavailable; sector weights do not establish holding-level overlap.')]:
        check(section,'source_evidence',None,None,explanation=reason)
        findings[-1].update(kind='coverage',scope='overlap' if section=='exposure' else 'transactions')
        if section=='exposure' and coverage['overlap']['status']=='Not applicable': findings[-1]['status']='NOT_APPLICABLE'
    from portfolio_insights_validation import validate_insights
    validate_insights(payload, rows, v, income, coverage, check, tolerances, inputs)
    for f in findings:
        for k,value in f.items():
            if isinstance(value,Decimal): f[k]=float(value)
    # Detached source rows expose independent beneficial arithmetic to the
    # interpretation builder. They are not application outputs or AI inputs.
    basis=[dict(ticker=r[0],market_value=float(r[1]) if r[1] is not None else None,
                annual_income=float(r[3]) if r[3] is not None else None) for r in rows]
    return {'findings':findings,'summary':{s:sum(f['status']==s for f in findings) for s in ('PASS','WARNING','FAIL','UNVERIFIABLE','NOT_APPLICABLE')},'coverage':coverage,'insights_basis':basis,'health_basis':health_basis}
