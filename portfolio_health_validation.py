"""Independent Health reconstruction from captured beneficial source arithmetic.

No scoring engine is imported. Decimal amounts come from the existing independent
custody/Equate reconciliation. Classification policy is shared; score arithmetic,
thresholds, penalties, alert predicates and ranking validation are separate.
"""
from decimal import Decimal
from portfolio_validation import number
from health_policy import ALERT_THRESHOLDS

ORDER=('diversification','concentration','income_stability','dividend_growth_potential',
       'total_return_potential','risk','data_quality')
WEIGHTS=dict(zip(ORDER,(15,20,15,10,10,20,10)))
BASE_NOTES=("Income values are annualized estimates.","Dividend yields sourced from Yahoo Finance.",
    "ESPP concentration evaluated separately.","Look-through sector exposure incomplete for some funds.")
INCOME_NOTES=("Income values are annualized estimates.","High-yield ETFs may have unstable distributions.",
    "Option-income ETFs generate variable monthly payouts.","REIT distributions may fluctuate based on property income.",
    "Dividend trends sourced from Yahoo Finance historical data.")


def independent_rank(scores):
    """Reconstruct canonical ties without calling the production rank function."""
    valid=[k for k in ORDER if number(scores.get(k)) is not None and 0<=number(scores[k])<=100]
    values={k:round(float(scores[k]),2) for k in valid}
    if len(set(values.values()))<2: return [],[]
    strong=sorted(valid,key=lambda k:(-values[k],ORDER.index(k)))[:3]
    low=sorted(valid,key=lambda k:(values[k],ORDER.index(k)))
    weak=low[:3]
    for i,k in enumerate(weak):
        if k in strong:
            substitute=next((other for other in low if values[other]==values[k] and other not in strong and other not in weak),None)
            if substitute: weak[i]=substitute
    return strong,sorted(weak,key=lambda k:(values[k],ORDER.index(k)))


def validate_health(inputs, payload, rows, check, hd_complete=True):
    """Audit all displayed Health outputs against source-derived expectations.

    The current export path passes empty seasonality/type maps. Optional raw
    trend/volatility inputs are captured separately so absence cannot be mistaken
    for measured dividend history. Missing financial evidence is UNVERIFIABLE.
    """
    from portfolio_analysis import canonical_asset_type, FUND_ASSET_TYPES
    raw=payload.get('health_score',{})
    health=raw if isinstance(raw,dict) else {}
    scores=health.get('subscores',{})
    scores=scores if isinstance(scores,dict) else {}
    if 'total_return' in scores and 'total_return_potential' not in scores:
        scores={**scores,'total_return_potential':scores['total_return']};scores.pop('total_return')
    def record(metric,actual,expected,tol=Decimal('.000001'),reason='Independent Health formula from captured inputs.'):
        return check('health',metric,actual,expected,tolerance=tol,explanation=reason)
    # Dict keys cannot duplicate in Python; canonical aliases can. Detect those
    # explicitly, and detect absent/unexpected components before arithmetic.
    record('component_membership',int(set(scores)==set(ORDER)),1)
    aliases=health.get('subscores',{})
    record('duplicate_components',int(isinstance(aliases,dict) and 'total_return' in aliases and 'total_return_potential' in aliases),0)
    source={r.get('ticker'):r for r in inputs}
    quantities_known=all(number(r.get('shares')) is not None and number(r['shares'])>=0 for r in inputs)
    identities=[r[0] for r in rows]
    unique=len(identities)==len(set(identities))
    record('input_eligibility',int(unique) if quantities_known else None,1,
           reason='Active eligibility requires finite nonnegative quantities and unique current security identities; closed zero-share positions are excluded.')
    optional=payload.get('validation_context',{}).get('health_inputs',{})
    positions=[]
    for ticker,value,_,annual,_ in rows:
        original=source.get(ticker,{})
        extra=optional.get(ticker,{})
        p=number(original.get('current_price'))
        dividend=next((number(original.get(k)) for k in ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share') if number(original.get(k)) is not None),None)
        y=max(Decimal(0),dividend)/p*100 if dividend is not None and p and p>0 else None
        # Health consumes a supplied quote-yield field, which may differ from
        # independently estimated income/value. Preserve that established input.
        scoring_yield=number(extra.get('dividend_yield_pct')) if 'dividend_yield_pct' in extra else number(original.get('dividend_yield_pct'))
        positions.append(dict(ticker=ticker,value=value,income=annual,yield_pct=scoring_yield,estimated_yield_pct=y,
            asset=str(original.get('asset_type') or '').strip().upper(),
            sector=str(original.get('sector') or '').strip().upper(),extra=optional.get(ticker,{})))
    count=len(positions)
    complete=hd_complete and quantities_known and unique and all(r['value'] is not None for r in positions)
    total=sum((r['value'] for r in positions),Decimal(0)) if complete else None
    def weight(predicate):
        return float(sum((r['value'] for r in positions if predicate(r)),Decimal(0))/total) if total and complete else 0.0 if complete else None
    largest=max(positions,key=lambda r:r['value'],default=None) if complete else None
    largest_weight=float(largest['value']/total) if largest and total else 0.0 if complete else None
    # These are the engine's established ticker assumptions, not newly inferred
    # security characteristics. JEPQ intentionally occurs only in income quality.
    reit=weight(lambda r:r['asset']=='REIT')
    option=weight(lambda r:r['ticker'] in {'JEPI','QYLD','RYLD','XYLD'})
    quality_option=weight(lambda r:r['ticker'] in {'JEPI','JEPQ','QYLD','RYLD','XYLD'})
    growth=weight(lambda r:r['ticker'] in {'SCHD','HD','NVDA'})
    low=weight(lambda r:r['ticker'] in {'SDIV','GOOD'})
    tech=weight(lambda r:r['sector'] in {'TECHNOLOGY','INFORMATION TECHNOLOGY'})
    broad=weight(lambda r:r['ticker'] in {'VTI','VOO','SPY','IVV','SCHD'})
    high=weight(lambda r:r['ticker'] in {'SDIV','JEPI','QYLD','RYLD','XYLD'})
    bonds=weight(lambda r:r['asset']=='BOND FUND')
    clamp=lambda x:max(0.,min(100.,x))
    sustainability=[];payout=[]
    for r in positions:
        extra=r['extra'];y=float(r['yield_pct'] or 0)
        if 'dividend_trend_negative' in extra: negative=bool(extra['dividend_trend_negative'])
        elif 'dividend_trend_pct' in extra: negative=(number(extra['dividend_trend_pct']) or 0)<0
        else: negative=any(token in str(extra.get('dividend_trend','')).lower() for token in ('down','declin','negative','cut'))
        volatility=(number(extra.get('volatility')) or 0)>5
        sustainability.append(clamp(100-30*(y>10)-15*(y>7)-20*negative-15*volatility))
        # Type precedence matches the documented classification assumptions.
        option_type=r['ticker'] in {'JEPI','JEPQ','QYLD','RYLD','XYLD'}
        reit_type=not option_type and 'REIT' in r['asset']
        payout.append(clamp(100-40*option_type-20*reit_type-20*negative-30*(y>10)))
    # Exports currently use no monthly history: variance=0 is a formula default,
    # never evidence that actual distributions are historically stable.
    variance=0.0
    distribution=clamp(100-variance*100-(quality_option or 0)*50-(reit or 0)*30)
    quality=round(distribution*.4+(sum(sustainability)/count if count else 0)*.4+(sum(payout)/count if count else 0)*.2,1)
    distribution=round(distribution,1)
    fund_total=Decimal(0);unresolved=Decimal(0)
    for r in positions:
        if canonical_asset_type(r['asset']) not in FUND_ASSET_TYPES: continue
        if r['value'] is None: continue
        if r['value']<=0: continue
        fund_total+=r['value']
        raw_weights=payload.get('validation_context',{}).get('fund_weights',{}).get(r['ticker'],{})
        if payload.get('fund_exposure_eligibility') and 'fund_weight_metadata' in payload.get('external_context',{}):
            from fund_exposure_policy import normalize_weights,assessment_time
            meta=payload['external_context']['fund_weight_metadata'].get(r['ticker'],{})
            try: raw_weights=normalize_weights(raw_weights,meta.get('weight_unit'),meta.get('retrieved_at'),assessment_time(payload)) if meta.get('source')=='Yahoo Finance' else {}
            except ValueError: raw_weights={}
        # Audit existing production normalization, independently of authenticated
        # research coverage: >1 means percent; positive sums >1 scale to unity.
        fractions=[w/100 if w>1 else w for v in raw_weights.values() if (w:=number(v)) is not None and w>0] if isinstance(raw_weights,dict) else []
        unresolved+=r['value']*(1-min(Decimal(1),sum(fractions,Decimal(0))))
    unresolved_ratio=float(unresolved/fund_total) if fund_total else 0.0
    missing_sector=sum(not r['sector'] for r in positions)/count if count else 0
    missing_dividends=sum(r['yield_pct'] is None or r['yield_pct']<=0 for r in positions)/count if count else 0
    expected=dict(diversification=round(min(100,count/15*100),2),
        concentration=round(clamp(100-largest_weight*120),2) if complete else None,
        income_stability=round(clamp(clamp(100-(reit or 0)*40-(option or 0)*50-variance*100)*.5+distribution*.3+quality*.2),2) if complete and all(r['yield_pct'] is not None for r in positions) else None,
        dividend_growth_potential=round(clamp(50+(growth or 0)*40-(low or 0)*30),2) if complete else None,
        total_return_potential=round(clamp(50+(tech or 0)*40+(broad or 0)*20-(high or 0)*30),2) if complete else None,
        risk=round(clamp(100-largest_weight*100-(reit or 0)*30+(bonds or 0)*20),2) if complete else None,
        data_quality=round(clamp(100-missing_sector*50-missing_dividends*30-unresolved_ratio*20),2) if complete else None)
    if not count and quantities_known: expected=dict.fromkeys(ORDER,0.0)
    if not quantities_known or not unique: expected=dict.fromkeys(ORDER,None)
    for key in ORDER:
        if key not in scores:
            f=record(key,None,expected[key]);f['status']='FAIL';f['explanation']='Required component is missing.'
        else: record(key,scores[key],expected[key])
        numeric=number(scores.get(key))
        record(key+'_range',int(numeric is not None and 0<=numeric<=100),1)
    overall=round(sum(expected[k]*WEIGHTS[k]/100 for k in ORDER),1) if all(expected[k] is not None for k in ORDER) else None
    record('overall_score',health.get('overall_score'),overall)
    if 'health_score' in health: record('health_score',health['health_score'],overall)
    methodology=health.get('health_score_methodology',{})
    actual_weights=methodology.get('weights') if isinstance(methodology,dict) else None
    actual_thresholds=methodology.get('alert_thresholds',{}) if isinstance(methodology,dict) else {}
    for key,value in ALERT_THRESHOLDS.items():
        record('threshold_'+key,actual_thresholds.get(key) if isinstance(actual_thresholds,dict) else None,value)
    if isinstance(actual_weights,dict):
        actual_weights=dict(actual_weights)
        if 'total_return' in actual_weights and 'total_return_potential' not in actual_weights: actual_weights['total_return_potential']=actual_weights.pop('total_return')
        record('weight_membership',int(set(actual_weights)==set(WEIGHTS)),1)
        for k,w in WEIGHTS.items(): record('weight_'+k,actual_weights.get(k),w)
        values=[number(v) for v in actual_weights.values()]
        record('weight_total',sum(values) if all(v is not None for v in values) else None,100)
    else: record('weights',None,100,reason='Scoring weights unavailable in captured methodology; cannot authenticate metadata.')
    # Accept equivalent tied orders as financially valid, while production uses
    # canonical deterministic order. Membership, uniqueness, cutoff and overlap
    # remain enforced; arbitrary high/low substitutions are never equivalent.
    strong,weak=independent_rank(expected)
    def ranking(name,keys):
        target=health.get(name,health.get(name+'_areas',[]))
        labels=[r.get('area') if isinstance(r,dict) else r for r in target] if isinstance(target,list) else []
        aliases={k.replace('_',' ').title():k for k in ORDER};aliases['Total Return']='total_return_potential'
        actual=[aliases.get(label) for label in labels if isinstance(label,str)]
        valid=len(actual)==len(keys) and len(set(actual))==len(actual) and None not in actual
        if valid and all(expected[k] is not None for k in ORDER):
            actual_values=[expected[k] for k in actual]
            valid=(sorted(actual_values)==sorted(expected[k] for k in keys)
                   and actual_values==sorted(actual_values,reverse=name=='strongest'))
        if any(expected[k] is None for k in ORDER): record(name+'_ranking',None,None)
        else: record(name+'_ranking',int(valid),1)
        area_rows=health.get(name+'_areas',[])
        for index,r in enumerate(area_rows if isinstance(area_rows,list) else []):
            if isinstance(r,dict):
                label=r.get('area')
                expected_score=expected.get(aliases.get(label)) if isinstance(label,str) else None
                record(name+f'_{index}_score',r.get('score'),round(expected_score,1) if expected_score is not None else None)
        return actual
    actual_strong=ranking('strongest',strong);actual_weak=ranking('weakest',weak)
    for name,expected_keys in [('strongest',strong),('weakest',weak)]:
        displayed=health.get(name+'_areas',[])
        displayed_keys=[str(r.get('area','')).lower().replace(' ','_') for r in displayed if isinstance(r,dict)] if isinstance(displayed,list) else []
        if all(expected[k] is not None for k in ORDER):
            valid=len(displayed_keys)==len(expected_keys) and len(set(displayed_keys))==len(displayed_keys) and all(k in ORDER for k in displayed_keys)
            if valid:
                actual_values=[expected[k] for k in displayed_keys]
                valid=(sorted(actual_values)==sorted(expected[k] for k in expected_keys)
                       and actual_values==sorted(actual_values,reverse=name=='strongest'))
            record(name+'_display_membership',int(valid),1)
    if all(expected[k] is not None for k in ORDER):
        # A common component is only unavoidable when no equivalent substitute
        # outside strongest exists (canonical selection enforces this as well).
        avoidable=any(k in actual_strong and any(other not in actual_strong and other not in actual_weak and expected[other]==expected[k] for other in ORDER) for k in actual_weak if k in ORDER)
        record('ranking_overlap',int(avoidable),0)
    allowed_largest=[r['ticker'] for r in positions if largest and r['value']==largest['value']]
    record('largest_holding',int(health.get('largest_holding') in (allowed_largest or ['N/A'])) if complete else None,1)
    record('largest_holding_weight',health.get('largest_holding_weight',health.get('largest_holding_weight_pct')),round(largest_weight*100,2) if complete else None,Decimal('.005'))
    all_income=quantities_known and unique and all(r['income'] is not None for r in positions)
    annual_total=sum((r['income'] for r in positions),Decimal(0)) if all_income else None
    top_income=max((r['income'] for r in positions),default=Decimal(0)) if all_income else None
    income_leaders=[r['ticker'] for r in positions if r['income']==top_income] if annual_total else ['N/A']
    record('largest_income_contributor',int(health.get('largest_income_contributor') in income_leaders) if all_income else None,1)
    record('largest_income_weight',health.get('largest_income_weight'),round(float(top_income/annual_total*100),2) if annual_total else 0 if all_income else None,Decimal('.005'))
    for key,value in [('pct_unresolved_sector',missing_sector),('pct_missing_dividends',missing_dividends),('pct_unresolved_lookthrough',unresolved_ratio)]:
        quality_data=health.get('data_quality',{})
        record(key,quality_data.get(key) if isinstance(quality_data,dict) else None,value if complete else None)
    if count and expected['income_stability'] is not None:
        iq=health.get('income_quality',{})
        iq=iq if isinstance(iq,dict) else {}
        for key,value in [('distribution_stability_score',distribution),('income_quality_score',quality),
                          ('yield_sustainability_score',round(sum(sustainability)/count,1)),('payout_risk_score',round(sum(payout)/count,1)),('monthly_weight_variance',variance)]:
            record('income_quality_'+key,iq.get(key),value)
    expected_alerts=[]
    if count and complete:
        if largest_weight*100>ALERT_THRESHOLDS['concentration_pct']:
            expected_alerts.append(f"Concentration alert: {largest['ticker']} is {largest_weight*100:.1f}% of portfolio.")
        # Export HD treatment is explicit policy, not an AI ticker assumption.
        employer=any(str(r['extra'].get('employer_stock','')).strip().lower() in {'1','true','yes','y'} or (number(source.get(r['ticker'],{}).get('espp_biweekly_contribution')) or 0)>0 for r in positions)
        if employer: expected_alerts.append('Employer stock concentration should be evaluated separately due to ESPP participation.')
        if any(r['yield_pct'] is not None and r['yield_pct']>ALERT_THRESHOLDS['high_yield_pct'] for r in positions): expected_alerts.append('High-yield alert: one or more holdings exceed 10% yield.')
        if unresolved_ratio>ALERT_THRESHOLDS['unresolved_fund_ratio']: expected_alerts.append('Unresolved sector exposure alert.')
        if variance>.10: expected_alerts.append('Distribution stability alert: monthly dividend variance is elevated.')
        if quality_option>0: expected_alerts.append('Option-income ETF alert: income may be unstable.')
        if reit>0: expected_alerts.append('REIT distribution alert: REITs may reduce stability.')
    alerts=health.get('alerts',[])
    alerts=alerts if isinstance(alerts,list) else []
    record('duplicate_alerts',len(alerts)-len(set(str(a) for a in alerts)),0)
    for alert in sorted(set(str(a) for a in alerts)|set(expected_alerts)):
        record('alert_'+str(len([a for a in expected_alerts if a<alert]))+'_'+alert,int(alert in alerts),int(alert in expected_alerts) if complete and all(r['yield_pct'] is not None for r in positions) else None)
    record('concentration_alert',int(any(str(a).startswith('Concentration alert:') for a in alerts)),int(bool(count and largest_weight is not None and largest_weight*100>ALERT_THRESHOLDS['concentration_pct'])) if complete else None)
    notes=list(dict.fromkeys(BASE_NOTES+(INCOME_NOTES if count else ())))
    record('notes',int(health.get('notes')==notes),1)
    record('disclaimer',int(health.get('disclaimer')=='Tracker-generated and not an objective investment rating.'),1)
    # These existing explanatory fields are formula descriptions, not source
    # research. Audit their exact established meaning alongside the numbers.
    explanations={
        'data_quality_explanation':'Data quality accounts for unresolved sectors, missing dividend inputs, and unresolved fund look-through.',
        'income_stability_explanation':'Income stability penalizes REIT and option-income concentration and uses the production income-quality engine.',
        'risk_explanation':'Risk penalizes concentration and REIT-heavy exposure while recognizing bond allocation risk reduction.',
    }
    for key,text in explanations.items():
        record(key,int(health.get(key)==text),1,reason='Existing tracker methodology explanation must match the audited formula; this wording does not authenticate measured risk or historical payouts.')
    # Formula defaults can be checked even when their underlying research is
    # incomplete. These coverage records never lower mathematical status.
    for metric,affected in [('missing_sector',[r['ticker'] for r in positions if not r['sector']]),
                            ('missing_dividend_inputs',[r['ticker'] for r in positions if r['yield_pct'] is None]),
                            ('zero_yield_penalty',[r['ticker'] for r in positions if r['yield_pct']==0])]:
        f=record(metric,None,None,reason=f"{metric.replace('_',' ')}: {', '.join(affected) or 'none'}. Zero yield is penalized as missing by the established formula; it does not establish missing dividend evidence.")
        f.update(kind='coverage',scope='health',status='UNVERIFIABLE' if affected else 'NOT_APPLICABLE')
    return dict(scores=expected,overall=overall,weights=WEIGHTS,thresholds=dict(ALERT_THRESHOLDS),strongest=strong,weakest=weak,
        alerts=expected_alerts,notes=notes,positions=[{**r,'value':float(r['value']) if r['value'] is not None else None,
        'income':float(r['income']) if r['income'] is not None else None,'yield_pct':float(r['yield_pct']) if r['yield_pct'] is not None else None,
        'estimated_yield_pct':float(r['estimated_yield_pct']) if r['estimated_yield_pct'] is not None else None} for r in positions],
        drivers=dict(holdings=count,largest_holding=largest['ticker'] if largest else 'N/A',largest_weight_pct=round(largest_weight*100,2) if largest_weight is not None else None,
        reit_pct=round(reit*100,2) if reit is not None else None,option_pct=round((option or 0)*100,2),growth_pct=round((growth or 0)*100,2),low_growth_pct=round((low or 0)*100,2),tech_pct=round((tech or 0)*100,2),broad_pct=round((broad or 0)*100,2),high_yield_pct=round((high or 0)*100,2),bond_pct=round((bonds or 0)*100,2),
        unresolved_sector_pct=round(missing_sector*100,2),missing_yield_pct=round(missing_dividends*100,2),unresolved_fund_pct=round(unresolved_ratio*100,2),distribution_score=distribution,quality_score=quality,monthly_variance=variance))
