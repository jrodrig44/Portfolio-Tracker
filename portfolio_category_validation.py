"""Independent category completeness and exposure coverage over captured inputs.

This is validation, not an allocation engine. Values come from the validator's
independently valued current beneficial positions (including reconciled HD).
Categories use existing classification/alias policy; each namespace reconciles
its complete expected/actual union. Coverage never substitutes for arithmetic.
"""
from collections import defaultdict
from decimal import Decimal
from portfolio_analysis import canonical_asset_type, ECONOMIC_EXPOSURE, FUND_ASSET_TYPES
from portfolio_analysis_evidence import canonical_research_sector, evidence_registry, normalize_sector_weights
from portfolio_validation import number

SECTORS={'Technology','Financial Services','Healthcare','Real Estate','Basic Materials','Industrials',
         'Consumer Cyclical','Consumer Defensive','Communication Services','Energy','Utilities'}
UNRESOLVED={'','nan','none','n/a','unknown','unclassified','other','unresolved direct sector','unresolved fund exposure'}


def sector_label(value):
    """Normalize documented aliases, preserving unsupported labels for review."""
    text=str(value or '').strip()
    return 'Unresolved Direct Sector' if text.casefold() in UNRESOLVED else canonical_research_sector(text)


def _sum(values):
    """Unknown amounts stay unknown instead of becoming zero through summation."""
    values=list(values)
    return sum(values,Decimal(0)) if all(v is not None for v in values) else None


def reconcile_categories(check, expected, actual, *, section, namespace, label_key, denominator,
                         income_total, tolerances, scope, unknown_classification=False):
    """Compare the entire category union; do not hide duplicates by aggregation.

    Existing indexed amount IDs survive routing changes. New missing/presence
    IDs use canonical category labels. A missing record with a supported amount
    is a FAIL with actual Missing and its unaccounted amount, not UNVERIFIABLE.
    One finding may have several presentation destinations without being counted
    twice in the report or compact provider payload.
    """
    actual=actual if isinstance(actual,list) else []
    mapped=defaultdict(list)
    for index,row in enumerate(actual):
        raw=row.get(label_key,row.get('Sector') if label_key=='sector' else None)
        # The unchanged empty-portfolio engine publishes a zero Cash display
        # placeholder. It is deliberately excluded from securities exposure,
        # not an unsupported investment or a missing financial source.
        if not expected and namespace in ('asset_type','income_asset_type') and str(raw).casefold()=='cash' and number(row.get('market_value'))==0 and number(row.get('annualized_income'))==0:
            continue
        label=sector_label(raw) if scope in ('direct','underlying') else str(raw or '').strip()
        mapped[label].append((index,row))
    related=['direct_sector','income_quality'] if scope=='direct' else ['income_quality']
    # The callback returns its finding so metadata can be attached without
    # copying it into multiple report sections or mutating authoritative data.
    def record(metric,a,e,category,*,is_income=False,missing=False,percentage=False,explanation=None):
        f=check('income' if is_income else section,metric,a,e,
            tolerance=tolerances.percentage if percentage else tolerances.currency,
            explanation=explanation or f'{category}: independently valued source category.')
        f.update(category=category,scope=scope,kind='calculation')
        if is_income: f['related_sections']=related
        if scope=='direct' and metric.endswith('source_market_value'):
            # Preserve Phase 2 IDs while correcting their actual section.
            f['validation_id']='allocation.portfolio.'+metric
        if missing and e is not None:
            f.update(status='FAIL',application_value=None,absolute_difference=float(abs(e)),unaccounted_market_value=float(abs(e)) if not is_income else None)
        return f
    labels=list(mapped)+sorted(set(expected)-set(mapped))
    if not labels:
        f=check(section,f'{namespace}.applicability',0,0,explanation=f'No eligible {namespace} positions or calculated categories.')
        f.update(status='NOT_APPLICABLE',kind='calculation',scope=scope)
    for label in labels:
        supplied=mapped.get(label,[]); source=expected.get(label)
        token=str(supplied[0][0]) if supplied else label.casefold().replace(' ','_')
        key=f'{namespace}.{token}'
        if len(supplied)>1:
            f=record(key+'.duplicate_categories',len(supplied)-1,Decimal(0),label,
                explanation=f'{label}: duplicate category records (including equivalent aliases); original rows are not discarded.')
            f['record_indexes']=[i for i,_ in supplied]
        if source is None:
            f=record(key+'.unexpected_category',len(supplied),None if unknown_classification else Decimal(0),label,
                explanation=f'{label}: no supporting eligible source category'+('; source classifications are incomplete.' if unknown_classification else '.'))
            if unknown_classification: f['status']='UNVERIFIABLE'
            expected_value=expected_income=None if unknown_classification else Decimal(0)
        else:
            expected_value,expected_income=source
        actual_value=_sum(number(r.get('market_value',r.get('Market_Value'))) for _,r in supplied) if supplied else None
        if scope!='income':
            record(key+'.source_market_value',actual_value,expected_value,label,missing=not supplied and source is not None,
                explanation=f'{label}: '+(f'missing expected category; unaccounted exposure {expected_value}.' if not supplied else 'sum of independently valued current source positions.'))
        if supplied:
            for index,row in supplied:
                percent_key=next((k for k in ('portfolio_weight_pct','allocation_pct','Portfolio_Weight') if k in row),None)
                if percent_key and scope!='income':
                    record(f'{namespace}.{index}.{percent_key}',row.get(percent_key),expected_value/denominator*100 if expected_value is not None and denominator else None,label,percentage=True)
        # Annual income is independently scoped. Missing dividends do not
        # invalidate category market values or direct calculation accuracy.
        if scope in ('direct','asset_type','economic_exposure','income'):
            annual=_sum(number(r.get('annualized_income')) for _,r in supplied) if supplied else None
            record(key+'.source_annual_income',annual,expected_income,label,is_income=True,missing=not supplied and source is not None)
            for index,row in supplied:
                if 'income_allocation_pct' in row:
                    record(f'{namespace}.{index}.income_allocation_pct',row['income_allocation_pct'],
                        expected_income/income_total*100 if expected_income is not None and income_total else Decimal(0) if expected_income==0 and income_total==0 else None,
                        label,is_income=True,percentage=True)
    return mapped


def _coverage(positions, classified, *, unknown_eligibility=()):
    """Value-weighted coverage includes unresolved positions in its denominator."""
    positions=list(positions);classified=list(classified)
    missing=[ticker for ticker,value in positions if value is None]
    total=_sum(v for _,v in positions);resolved=_sum(v for _,v in classified)
    if not positions and not unknown_eligibility: status='Not applicable';pct=None
    elif missing or unknown_eligibility: status='Unavailable';pct=None
    elif not total: status='Unavailable';pct=None
    else:
        pct=float(resolved/total*100)
        status='Complete' if resolved==total else 'Unavailable' if resolved==0 else 'Partial'
    return dict(status=status,percentage=pct,eligible_market_value=float(total) if total is not None and not unknown_eligibility else None,
        resolved_market_value=float(resolved) if resolved is not None else None,
        unresolved_market_value=float(total-resolved) if total is not None and resolved is not None and not unknown_eligibility else None,
        missing_valuation_tickers=missing,unknown_eligibility_tickers=list(unknown_eligibility))


def validate_classification_namespaces(check, rows, sources, payload, value, income, tolerances, hd_complete=True):
    """Reconcile disjoint categories and report independently scoped coverage."""
    groups={name:{} for name in ('asset_type','economic_exposure','sector')}
    direct=[];classified=[];funds=[];fund_resolved=[];unknown=[]
    expected_fund={};expected_unresolved={};expected_fund_sources=defaultdict(set);registry=evidence_registry(payload);unreliable=[]
    def add(namespace,label,market,annual):
        parts=groups[namespace].setdefault(label,[]);parts.append((market,annual))
    for ticker,market,_,annual,_ in rows:
        source=sources.get(ticker,{})
        raw=source.get('asset_type');asset=canonical_asset_type(raw)
        if ticker=='HD' and not hd_complete: market=None
        if not raw:
            unknown.append(ticker)
        add('asset_type',asset,market if raw else None,annual if raw else None)
        add('economic_exposure',ECONOMIC_EXPOSURE[asset],market if raw else None,annual if raw else None)
        if not raw: continue
        if asset not in FUND_ASSET_TYPES:
            label=sector_label(source.get('sector'));direct.append((ticker,market))
            add('sector',label,market,annual)
            if label in SECTORS: classified.append((ticker,market))
            else:
                f=check('classification','direct_sector_evidence',None,None,ticker,explanation='Direct sector classification unresolved or unsupported; its market value remains in the coverage denominator.')
                f.update(kind='coverage',scope='direct',related_sections=['direct_sector'])
            continue
        funds.append((ticker,market));record=registry.get(f'fund:{ticker}')
        try:
            if not record or not record.quantitative: raise ValueError('No reliable fund sector weights')
            weights=normalize_sector_weights(record.data.get('sector_weights'),record.data.get('weight_unit'),record.source_timestamp, __import__('fund_exposure_policy').assessment_time(payload))
        except ValueError as exc:
            weights={}
            unreliable.append(ticker)
            f=check('exposure','fund_source_evidence',None,None,ticker,explanation=str(exc))
            f.update(kind='coverage',scope='underlying',related_sections=['direct_sector'])
            if record and record.data.get('sector_weights'): f['status']='WARNING'
        resolved=Decimal(0) if market is not None else None
        for label,weight in weights.items():
            amount=market*Decimal(str(weight)) if market is not None else None
            expected_fund.setdefault(label,[]).append(amount)
            if weight>0: expected_fund_sources[label].add(ticker)
            resolved=resolved+amount if resolved is not None and amount is not None else None
        # This numerator measures resolved underlying value, not the complete
        # value of funds having any metadata. Phase 3 displays both separately.
        fund_resolved.append((ticker,resolved))
        expected_unresolved[ticker]=market-resolved if market is not None and resolved is not None else None
    expected={namespace:{label:(_sum(x[0] for x in parts),_sum(x[1] for x in parts)) for label,parts in categories.items()} for namespace,categories in groups.items()}
    specifications=[('asset_type',payload.get('allocation',{}).get('asset_type',[]),'asset_type','allocation','asset_type'),
        ('economic_exposure',payload.get('allocation',{}).get('economic_exposure',[]),'economic_exposure_category','allocation','economic_exposure'),
        ('sector',payload.get('exposure',{}).get('direct_sector_exposure',[]),'sector','sector','direct'),
        ('income_asset_type',payload.get('income',{}).get('by_asset_type',[]),'asset_type','income','income')]
    for namespace,actual,label,section,scope in specifications:
        reconcile_categories(check,expected['asset_type' if scope=='income' else namespace],actual,section=section,namespace=namespace,label_key=label,
            denominator=value,income_total=income,tolerances=tolerances,scope=scope,unknown_classification=bool(unknown))
    exposure=payload.get('exposure',{})
    resolved_records=exposure.get('look_through_exposure',[])
    unverified_records=set()
    if unreliable and resolved_records:
        # Existing baseline exports can contain allocations from cached weights
        # without provenance. Absence of independent proof is not proof of zero.
        for index,record in enumerate(resolved_records):
            raw=record.get('source_holdings',record.get('Source_Holdings',record.get('ticker')))
            contributors={t.strip().upper() for t in str(raw or '').split(',') if t.strip()}
            uncertain=set(unreliable)&contributors if contributors else set(unreliable)
            if not uncertain: continue
            label=sector_label(record.get('sector',record.get('Sector')))
            expected_fund[label]=[None]
            unverified_records.add(index)
            for ticker in uncertain: expected_unresolved[ticker]=None
    reconcile_categories(check,{label:(_sum(parts),None) for label,parts in expected_fund.items()},resolved_records,
        section='exposure',namespace='lookthrough',label_key='sector',denominator=value,income_total=None,tolerances=tolerances,scope='underlying')
    for index,record in enumerate(resolved_records):
        label=sector_label(record.get('sector',record.get('Sector')))
        raw=record.get('source_holdings',record.get('Source_Holdings',record.get('ticker')))
        tickers=[t.strip().upper() for t in str(raw or '').split(',') if t.strip()]
        expected_sources=expected_fund_sources.get(label,set())
        f=check('exposure',f'lookthrough.{index}.source_funds',int(set(tickers)==expected_sources),None if index in unverified_records else 1,
            explanation=f'{label}: expected contributing funds {sorted(expected_sources)}, supplied {tickers}.')
        f.update(kind='calculation',scope='underlying')
        if len(tickers)!=len(set(tickers)):
            f=check('exposure',f'lookthrough.{index}.duplicate_fund_sources',len(tickers)-len(set(tickers)),0,
                explanation='Repeated fund identity in the same underlying sector allocation.')
            f.update(kind='calculation',scope='underlying')
    actual_unresolved=defaultdict(list)
    for row in exposure.get('unresolved_fund_exposure',[]):
        actual_unresolved[row.get('ticker',row.get('Holdings'))].append(number(row.get('market_value',row.get('Market_Value'))))
    for ticker in sorted(set(actual_unresolved)|set(expected_unresolved)):
        expected_amount=expected_unresolved.get(ticker,Decimal(0));amounts=actual_unresolved.get(ticker,[])
        # A zero residual need not have a display row. Missing nonzero residual
        # is a financial discrepancy, not evidence of complete coverage.
        f=check('exposure','unresolved_market_value',_sum(amounts) if amounts else Decimal(0),expected_amount,ticker,
            explanation='Eligible fund value less independently resolved underlying value; no redistribution of missing weights.')
        f.update(kind='calculation',scope='underlying')
        if len(amounts)>1:
            f=check('exposure','duplicate_fund_exposure',len(amounts)-1,0,ticker,explanation='Duplicate unresolved fund exposure records.')
            f.update(kind='calculation',scope='underlying')
    direct_coverage=_coverage(direct,classified,unknown_eligibility=unknown)
    fund_coverage=_coverage(funds,fund_resolved,unknown_eligibility=unknown)
    combined=_coverage(direct+funds,classified+fund_resolved,unknown_eligibility=unknown)
    return dict(direct=direct_coverage,fund=fund_coverage,combined=combined,
        overlap=dict(status='Unavailable' if funds or unknown else 'Not applicable',explanation='Underlying individual-security holdings are unavailable; sector weights do not prove zero overlap.'))
