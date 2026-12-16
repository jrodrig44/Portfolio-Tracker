"""Controlled financial relationships; the model selects, local code explains.

A generic evidence ID cannot prove a dividend cut or ownership. Only candidates
whose required arithmetic and coverage are independently established exist here.
All percentages use beneficial securities value or estimated annual income.
No Health score, investment recommendation or future outcome is calculated.
"""
from dataclasses import dataclass
from math import isfinite

A='allocation_diversification'
Y='yield_income'
F='fund_lookthrough'


@dataclass(frozen=True)
class InterpretationRule:
    """Section, exact required metrics and permitted severity for one relation."""
    section: str
    metrics: tuple[str,...]
    severity: str = 'observation'


CATALOG={
    'largest_holding_concentration':InterpretationRule(A,('largest_holding_weight_pct',)),
    'top_holdings_concentration':InterpretationRule(A,('top3_value_pct',)),
    'asset_allocation_concentration':InterpretationRule(A,('category_weight_pct',)),
    'economic_exposure_concentration':InterpretationRule(A,('category_weight_pct',)),
    'direct_sector_concentration':InterpretationRule(A,('category_weight_pct',)),
    'diversification_observation':InterpretationRule(A,('category_count',)),
    'allocation_economic_difference':InterpretationRule(A,('asset_weight_pct','economic_weight_pct')),
    'unclassified_exposure':InterpretationRule(A,('unclassified_weight_pct',),'limitation'),
    'income_concentration':InterpretationRule(Y,('largest_income_weight_pct',)),
    'top_income_contributors':InterpretationRule(Y,('top3_income_pct',)),
    'income_more_concentrated':InterpretationRule(Y,('top3_income_pct','top3_value_pct')),
    'income_vs_value':InterpretationRule(Y,('income_weight_pct','market_weight_pct')),
    'weighted_yield':InterpretationRule(Y,('weighted_yield_pct',)),
    'high_yield_exposure':InterpretationRule(Y,('yield_pct','market_weight_pct')),
    'dividend_paying_dependence':InterpretationRule(Y,('paying_count','holding_count')),
    'zero_income_holdings':InterpretationRule(Y,('zero_income_count',)),
    'yield_dispersion':InterpretationRule(Y,('highest_yield_pct','lowest_positive_yield_pct')),
    'fund_information':InterpretationRule(F,('fund_count_pct','eligible_value_with_information_pct','portfolio_value_with_information_pct')),
    'fund_weight_coverage':InterpretationRule(F,('resolved_weight_pct','unresolved_value')),
    'direct_vs_combined':InterpretationRule(F,('direct_weight_pct','combined_weight_pct')),
}

LIMITATIONS={
    'missing_dividend_history':'Dividend history is not supplied; increases, cuts, frequency and sustainability cannot be established from current estimated income.',
    'incomplete_fund_coverage':'Fund sector information is incomplete. Actual economic exposure may differ from the direct holdings classification.',
    'unresolved_sector_exposure':'Some sector exposure remains unresolved; classified exposure does not describe the whole portfolio.',
    'missing_security_level_holdings':'Security-level fund holdings are unavailable. Sector weights cannot establish company ownership or security overlap.',
    'stale_fund_metadata':'Cached fund metadata is stale and cannot establish current underlying exposure.',
    'missing_dividend_inputs':'Some current dividend inputs are missing; unavailable distributions are not confirmed zero income.',
    'insufficient_historical_evidence':'Historical distribution evidence is insufficient to establish changes in dividend income.',
}


def finite(value):
    """Never treat bool, missing or nonfinite evidence as a financial number."""
    return type(value) in (int,float) and isfinite(value)


def candidates(report, snapshot=None):
    """Build only supported relationships, with no model arithmetic or thresholds.

    Complete valuations are required for portfolio denominators. Income relations
    additionally require complete distribution inputs. Sector comparisons require
    complete direct and fund coverage. The sole high-yield cutoff (>10%) reuses
    income_quality_engine's existing cutoff, without changing its scores.
    """
    result={section:{} for section in (A,Y,F)}
    limits={section:set() for section in (A,Y,F)}
    coverage=report.get('coverage',{})
    rows=report.get('insights_basis',[])
    def passed(section,metric):
        return any(f['section']==section and f['metric']==metric and f['status']=='PASS' for f in report['findings'])
    def add(kind,subject,**facts):
        if all(finite(v) if isinstance(v,(float,int)) else isinstance(v,str) for v in facts.values()):
            result[CATALOG[kind].section].setdefault(kind,{})[subject]=facts
    value=sum(r['market_value'] for r in rows) if rows and all(finite(r['market_value']) and r['market_value']>=0 for r in rows) else None
    income=sum(r['annual_income'] for r in rows) if rows and all(finite(r['annual_income']) and r['annual_income']>=0 for r in rows) else None
    valuation=bool(value and passed('totals','portfolio_value'))
    distributions=bool(income and passed('insights_'+Y,'annual_income'))
    ranked=sorted(rows,key=lambda r:r['market_value'] or 0,reverse=True)
    if valuation:
        top=ranked[0]
        top3=sum(r['market_value'] for r in ranked[:3])/value*100
        if passed('insights_'+A,'largest_holding_weight_pct') and passed('insights_'+A,'largest_holding_by_value_match'):
            add('largest_holding_concentration',top['ticker'],largest_holding_weight_pct=top['market_value']/value*100)
        add('top_holdings_concentration','portfolio',top3_value_pct=top3)
        categories={}
        for namespace,kind,scope in [('insights_asset_type','asset_allocation_concentration','insights'),
                                      ('economic_exposure','economic_exposure_concentration','economic_exposure'),
                                      ('sector','direct_sector_concentration','direct')]:
            if scope=='direct' and coverage.get('direct',{}).get('status')!='Complete': continue
            checks=[f for f in report['findings'] if f.get('scope')==scope and f['metric'].startswith(namespace+'.') and f['metric'].endswith('source_market_value')]
            # A missing/duplicate category cannot become a verified comparison.
            invalid=any(f['status'] in ('FAIL','UNVERIFIABLE') and f['metric'].startswith(namespace+'.') for f in report['findings'])
            group={f.get('category'):f['independently_calculated_value'] for f in checks if f['status']=='PASS' and finite(f['independently_calculated_value'])}
            if invalid or not group: continue
            categories[namespace]=group
            label=max(group,key=group.get)
            if group[label]>0: add(kind,label,category_weight_pct=group[label]/value*100)
        assets=categories.get('insights_asset_type',{})
        economics=categories.get('economic_exposure',{})
        if len(assets)>1 and 'Other/Unassigned' not in assets:
            add('diversification_observation','portfolio',category_count=len(assets))
        if assets and economics:
            asset=max(assets,key=assets.get); economic=max(economics,key=economics.get)
            if asset!=economic:
                add('allocation_economic_difference',asset,asset=asset,economic=economic,
                    asset_weight_pct=assets[asset]/value*100,economic_weight_pct=economics[economic]/value*100)
        unknown=sum(v for k,v in assets.items() if k=='Other/Unassigned')
        if unknown>0: add('unclassified_exposure','portfolio',unclassified_weight_pct=unknown/value*100)
    if valuation and distributions:
        earners=sorted(rows,key=lambda r:r['annual_income'],reverse=True)
        top=earners[0]; top3_income=sum(r['annual_income'] for r in earners[:3])/income*100
        if passed('insights_'+Y,'largest_income_weight_pct') and passed('insights_'+Y,'largest_income_contributor_match'):
            add('income_concentration',top['ticker'],largest_income_weight_pct=top['annual_income']/income*100)
        add('top_income_contributors','portfolio',top3_income_pct=top3_income)
        if top3_income>top3+0.01:
            add('income_more_concentrated','portfolio',top3_income_pct=top3_income,top3_value_pct=top3)
        add('dividend_paying_dependence','portfolio',paying_count=sum(r['annual_income']>0 for r in rows),holding_count=len(rows))
        zero=sum(r['annual_income']==0 for r in rows)
        if zero: add('zero_income_holdings','portfolio',zero_income_count=zero)
        for row in rows:
            market=row['market_value']/value*100; annual=row['annual_income']/income*100
            if annual>market+0.01:
                add('income_vs_value',row['ticker'],income_weight_pct=annual,market_weight_pct=market)
            y=row['annual_income']/row['market_value']*100 if row['market_value'] else None
            if y is not None and y>10:
                add('high_yield_exposure',row['ticker'],yield_pct=y,market_weight_pct=market)
        if passed('insights_'+Y,'weighted_yield_pct'): add('weighted_yield','portfolio',weighted_yield_pct=income/value*100)
        yields=[r['annual_income']/r['market_value']*100 for r in rows if r['market_value'] and r['annual_income']>0]
        if len(yields)>1 and passed('insights_'+Y,'yield_spread_pct'):
            add('yield_dispersion','portfolio',highest_yield_pct=max(yields),lowest_positive_yield_pct=min(yields))
    if valuation and income is not None:
        # Confirmed zero totals are evidence too. They permit zero-income/yield
        # observations, while concentration ratios still need positive income.
        zero=sum(r['annual_income']==0 for r in rows)
        if zero: add('zero_income_holdings','portfolio',zero_income_count=zero)
        if passed('insights_'+Y,'weighted_yield_pct'): add('weighted_yield','portfolio',weighted_yield_pct=income/value*100)
    if any(r.get('annual_income') is None for r in rows): limits[Y].add('missing_dividend_inputs')
    # Current snapshot capture supplies no distribution-history evidence. No
    # keyword in model text can manufacture such evidence or alter this flag.
    limits[Y].update(('missing_dividend_history','insufficient_historical_evidence'))
    fund=coverage.get('fund',{}); direct=coverage.get('direct',{}); combined=coverage.get('combined',{})
    if fund.get('status') not in ('Complete','Not applicable'):
        limits[F].add('incomplete_fund_coverage');limits[A].add('incomplete_fund_coverage')
    if direct.get('status') not in ('Complete','Not applicable') or fund.get('status') not in ('Complete','Not applicable'):
        limits[F].add('unresolved_sector_exposure');limits[A].add('unresolved_sector_exposure')
    if coverage.get('overlap',{}).get('status')=='Unavailable': limits[F].add('missing_security_level_holdings')
    if snapshot is not None:
        from portfolio_insights_validation import fund_information_coverage
        from portfolio_analysis_evidence import current_source_timestamp
        info=fund_information_coverage(snapshot.inputs,snapshot.payload)
        covered=info['covered_fund_value']
        portfolio_pct=covered/value*100 if valuation and covered is not None else None
        if all(finite(v) for v in (info['fund_count_pct'],info['eligible_value_with_information_pct'],portfolio_pct)):
            add('fund_information','portfolio',fund_count_pct=info['fund_count_pct'],eligible_value_with_information_pct=info['eligible_value_with_information_pct'],portfolio_value_with_information_pct=portfolio_pct)
        metadata=snapshot.payload.get('external_context',{}).get('fund_weight_metadata',{})
        if any(r.get('retrieved_at') and not current_source_timestamp(r['retrieved_at'],3600) for r in metadata.values() if isinstance(r,dict)):
            limits[F].add('stale_fund_metadata')
    if finite(fund.get('percentage')) and passed('insights_'+F,'fund_lookthrough_completeness_pct'):
        add('fund_weight_coverage','portfolio',resolved_weight_pct=fund['percentage'],unresolved_value=fund['unresolved_market_value'])
    if valuation and direct.get('status') in ('Complete','Not applicable') and fund.get('status') in ('Complete','Not applicable'):
        sectors={}
        for f in report['findings']:
            if f['status']=='PASS' and f.get('scope') in ('direct','underlying') and f['metric'].endswith('source_market_value') and finite(f['independently_calculated_value']):
                sectors.setdefault(f.get('category'),[0,0])[f['scope']=='underlying']+=f['independently_calculated_value']
        for label,(direct_value,indirect_value) in sectors.items():
            if indirect_value>0:
                add('direct_vs_combined',label,direct_weight_pct=direct_value/value*100,combined_weight_pct=(direct_value+indirect_value)/value*100)
    return result,limits


def render_interpretation(kind, subject, facts):
    """Render factual clauses and their implications exclusively from local facts."""
    p=lambda key:f"{facts[key]:.2f}%"
    if kind=='largest_holding_concentration': return f"{subject} represents {p('largest_holding_weight_pct')} of portfolio value. Its price changes therefore affect the portfolio in proportion to this exposure."
    if kind=='top_holdings_concentration': return f"The three largest holdings represent {p('top3_value_pct')} of portfolio value. Their combined price movements influence this share of the portfolio."
    if kind in ('asset_allocation_concentration','economic_exposure_concentration','direct_sector_concentration'): return f"{subject} accounts for {p('category_weight_pct')} of portfolio value on the {kind.split('_concentration')[0].replace('_',' ')} basis. This measures category exposure, not security-level diversification."
    if kind=='diversification_observation': return f"Allocation spans {facts['category_count']} asset categories. This breadth describes classification diversity; it does not establish security-level diversification."
    if kind=='allocation_economic_difference': return f"{facts['asset']} represents {p('asset_weight_pct')} by asset classification, while {facts['economic']} represents {p('economic_weight_pct')} by economic exposure. A fund wrapper and its economic exposure describe different dimensions."
    if kind=='unclassified_exposure': return f"Unclassified assets represent {p('unclassified_weight_pct')} of portfolio value. Category-based diversification observations therefore have incomplete scope."
    if kind=='income_concentration': return f"{subject} supplies {p('largest_income_weight_pct')} of estimated annual income. This shows income dependence on this holding; a distribution change would affect the estimate proportionately."
    if kind=='top_income_contributors': return f"The three largest income contributors supply {p('top3_income_pct')} of estimated annual income. Distribution changes within this group affect that share of the estimate."
    if kind=='income_more_concentrated': return f"The top three income contributors supply {p('top3_income_pct')} of estimated annual income, versus {p('top3_value_pct')} of value in the three largest holdings. Income is more concentrated than market value on this comparison."
    if kind=='income_vs_value': return f"{subject} represents {p('market_weight_pct')} of portfolio value but {p('income_weight_pct')} of estimated annual income. A distribution reduction could therefore affect income disproportionately; no reduction is predicted."
    if kind=='weighted_yield': return f"Estimated annual income divided by current beneficial securities value gives a weighted yield of {p('weighted_yield_pct')}. This is a current estimate, not a promised return."
    if kind=='high_yield_exposure': return f"{subject} has an estimated yield of {p('yield_pct')} and represents {p('market_weight_pct')} of portfolio value. It exceeds the existing income-quality cutoff of 10%; yield alone does not establish sustainability."
    if kind=='dividend_paying_dependence': return f"{facts['paying_count']} of {facts['holding_count']} holdings supply positive estimated annual income. Current income depends on these dividend-paying positions."
    if kind=='zero_income_holdings': return f"{facts['zero_income_count']} holdings have confirmed zero current estimated income. This does not establish their historical or future distributions."
    if kind=='yield_dispersion': return f"Positive estimated yields range from {p('lowest_positive_yield_pct')} to {p('highest_yield_pct')}. Different yields imply different current income contributions per dollar invested, not equivalent risk."
    if kind=='fund_information': return f"Current sector information covers {p('fund_count_pct')} of eligible funds by count, {p('eligible_value_with_information_pct')} of eligible fund value and {p('portfolio_value_with_information_pct')} of portfolio value. Information availability does not imply fully resolved underlying exposure."
    if kind=='fund_weight_coverage': return f"Verified sector weights resolve {p('resolved_weight_pct')} of eligible fund value; ${facts['unresolved_value']:,.2f} remains unresolved. Missing weights are not redistributed."
    if kind=='direct_vs_combined': return f"{subject} represents {p('direct_weight_pct')} through direct holdings and {p('combined_weight_pct')} including verified fund sector weights. This reveals indirect sector exposure, not company ownership or security overlap."
    raise ValueError('Unsupported interpretation')


def validate_relationship(kind, facts):
    """Recheck direction, units and bounds even for previously saved candidates."""
    rule=CATALOG[kind]
    if not isinstance(facts,dict) or any(not finite(facts.get(metric)) for metric in rule.metrics): return False
    if any(facts[m]<0 for m in rule.metrics): return False
    for metric in rule.metrics:
        if metric.endswith('_pct') and metric not in ('yield_pct','weighted_yield_pct','highest_yield_pct','lowest_positive_yield_pct') and facts[metric]>100.000001: return False
    if kind=='income_vs_value': return facts['income_weight_pct']>facts['market_weight_pct']+0.01
    if kind=='income_more_concentrated': return facts['top3_income_pct']>facts['top3_value_pct']+0.01
    if kind=='direct_vs_combined': return facts['combined_weight_pct']>facts['direct_weight_pct']
    if kind=='yield_dispersion': return facts['highest_yield_pct']>=facts['lowest_positive_yield_pct']>0
    if kind=='high_yield_exposure': return facts['yield_pct']>10
    if kind=='diversification_observation': return type(facts['category_count']) is int and facts['category_count']>1
    if kind=='dividend_paying_dependence': return 0<facts['paying_count']<=facts['holding_count'] and all(type(facts[m]) is int for m in rule.metrics)
    if kind=='zero_income_holdings': return type(facts['zero_income_count']) is int and facts['zero_income_count']>0
    return True
