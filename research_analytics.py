"""Local research comparisons, denominator-specific coverage and look-through.

These functions return observations only; they never update application values.
"""
from collections import defaultdict
from decimal import Decimal
from research_evidence import current_evidence, decimal_value, compare, utc_now
from financial_research import _validate_weight_sets


def compare_yahoo(external,yahoo=None,now=None,*,as_of=None):
    """Require typed Yahoo identity/period/conventions before metric comparison.

    A raw Yahoo field or captured application estimate is insufficient. The
    existing 5A.2 comparison engine owns tolerances and compatible measurements.
    """
    now=now or utc_now()
    base=dict(correction_candidate=False,applied=False,comparison_policy_version='5A.2')
    if external is None:return {**base,'status':'Missing from external source'}
    ext=current_evidence(external,now)
    from research_temporal import known_as_of
    if as_of and not known_as_of(ext,as_of,now):return {**base,'status':'Incomplete evidence'}
    if ext.status=='Stale':return {**base,'status':'Stale'}
    if ext.status!='Verified':return {**base,'status':'Incomplete evidence'}
    if yahoo is None:return {**base,'status':'Missing from Yahoo'}
    if yahoo.source_type!='financial_data' or yahoo.source_organization!='Yahoo Finance' or yahoo.source_tier!=2:
        return {**base,'status':'Unsupported'}
    other=current_evidence(yahoo,now)
    if as_of and not known_as_of(other,as_of,now):return {**base,'status':'Incomplete evidence'}
    if other.status=='Stale':return {**base,'status':'Stale'}
    if other.status!='Verified':return {**base,'status':'Incomplete evidence'}
    result=compare(ext,other,now)
    result['status']={'Consistent':'Confirmed','Incomparable':'Different measurement convention'}.get(result['status'],result['status'])
    return {**result,**base,'future_review_eligible':result['status']=='Conflicting'}


def coverage_report(holdings,evidence,now=None,*,as_of=None):
    """Use caller-captured active holdings locally; never send values to sources.

    Coverage for any metric is separate from full profile coverage. Unknown
    values produce unknown value coverage, never a zero-filled denominator.
    """
    from research_policy import PROFILES
    now=now or utc_now();facts=[current_evidence(f,now) for f in evidence]
    if as_of:
        from research_temporal import known_as_of
        facts=[f for f in facts if known_as_of(f,as_of,now)]
    rows=[]
    for h in holdings:
        ticker=h['ticker'];profile=set(PROFILES[h['security_type']]);own=[f for f in facts if f.ticker==ticker]
        by_status={s:sorted({f.metric for f in own if f.status==s}) for s in ('Verified','Stale','Unsupported','Conflicting')}
        supported=set(by_status['Verified'])
        rows.append(dict(ticker=ticker,requested=sorted(profile),available=sorted(supported),missing=sorted(profile-supported),
            expired=by_status['Stale'],unsupported=by_status['Unsupported'],conflicting=by_status['Conflicting'],
            any_verified=bool(supported),complete=bool(profile) and profile<=supported,
            distribution_records=sum(f.status=='Verified' and f.metric=='distribution_per_share' for f in own)))
    covered={r['ticker'] for r in rows if r['any_verified']};funds={'equity_etf','option_income_etf','bond_fund'}
    def weighted(field,eligible):
        selected=[h for h in holdings if eligible(h)]
        if not selected or any(h.get(field) is None for h in selected):return None
        values=[decimal_value(h[field]) for h in selected]
        if any(v<0 for v in values):raise ValueError('Negative coverage denominator')
        total=sum(values,Decimal(0))
        return str(100*sum((v for h,v in zip(selected,values) if h['ticker'] in covered),Decimal(0))/total) if total else None
    income_covered={r['ticker'] for r in rows if r['distribution_records']}
    # Income coverage requires distribution evidence, not just any fund metric.
    all_covered=covered;covered=income_covered
    income=weighted('estimated_income',lambda h:h.get('income_applicable',False))
    covered=all_covered
    def resolved(metric):
        eligible=[h for h in holdings if h['security_type'] in funds]
        if not eligible or any(h.get('value') is None for h in eligible):return None
        denominator=sum((decimal_value(h['value']) for h in eligible),Decimal(0))
        if denominator<=0:return None
        numerator=Decimal(0)
        for h in eligible:
            own=_validate_weight_sets([f for f in facts if f.ticker==h['ticker'] and f.metric==metric and f.status=='Verified'])
            own=[f for f in own if f.status=='Verified']
            if len({(f.source_url,f.effective_date,f.instrument_id,f.share_class) for f in own})!=1:continue
            weight=sum((decimal_value(f.value) for f in own),Decimal(0))
            numerator+=decimal_value(h['value'])*weight
        return str(100*numerator/denominator)
    return dict(holdings=rows,eligible_securities=len(rows),
        securities_any_metric_percent=str(Decimal(100)*len(covered)/len(rows)) if rows else None,
        portfolio_value_any_metric_percent=weighted('value',lambda h:True),
        applicable_estimated_income_distribution_percent=income,
        eligible_fund_value_any_metric_percent=weighted('value',lambda h:h['security_type'] in funds),
        eligible_underlying_fund_exposure_resolved_percent=resolved('holding_weight'),
        eligible_fund_sector_exposure_resolved_percent=resolved('sector_weight'),
        eligible_fund_geographic_exposure_resolved_percent=resolved('geographic_weight'),
        limitation='Any verified metric is not complete research. Unresolved underlying exposure is reported separately.')


def look_through(evidence,fund_values,direct=(),now=None,*,as_of=None):
    """Exact identifiers, same disclosure date/currency; values remain local.

    Multiple disclosures for a fund are not summed. Unsupported instruments and
    cash remain residual; a missing/ambiguous dataset never becomes zero risk.
    """
    now=now or utc_now();facts=_validate_weight_sets([current_evidence(f,now) for f in evidence])
    if as_of:
        from research_temporal import known_as_of
        facts=[f for f in facts if known_as_of(f,as_of,now)]
    groups=defaultdict(list)
    for f in facts:
        if f.metric=='holding_weight' and f.status=='Verified':groups[f.ticker].append(f)
    exposure=defaultdict(Decimal);datasets=[];provenance=defaultdict(list)
    for ticker,position in fund_values.items():
        value=decimal_value(position['value'])
        if value<0:raise ValueError('Negative fund value')
        rows=groups.get(ticker,[])
        disclosures={(f.source_url,f.effective_date,f.instrument_id,f.share_class) for f in rows}
        if len(disclosures)!=1 or not rows or any(f.effective_date!=position['as_of'] or f.currency!=position['currency'] for f in rows):
            datasets.append(dict(ticker=ticker,status='Incomplete evidence',unresolved_value=str(value)));continue
        total=sum((decimal_value(f.value) for f in rows),Decimal(0))
        datasets.append(dict(ticker=ticker,status='Verified partial' if not all(f.dataset_complete for f in rows) else 'Verified complete',resolved_fraction=str(total),unresolved_value=str(value*(1-total))))
        for f in rows:
            key=(f.subject_id,f.effective_date,f.currency)
            exposure[key]+=value*decimal_value(f.value);provenance[key].append(f.evidence_id)
    direct_values=defaultdict(Decimal)
    for row in direct:
        # Direct positions require authenticated ID binding supplied by the
        # ownership/identity layer; ticker text alone is never accepted.
        if not row.get('identity_verified') or not row.get('security_id','').startswith(('ISIN:','CUSIP:')):continue
        value=decimal_value(row['value'])
        if value<0:raise ValueError('Negative direct value')
        direct_values[(row['security_id'],row['as_of'],row['currency'])]+=value
    return dict(datasets=datasets,exposures=[dict(security_id=k[0],as_of=k[1],currency=k[2],
        indirect_value=str(exposure[k]),direct_value=str(direct_values[k]),combined_value=str(exposure[k]+direct_values[k]),evidence_ids=provenance[k]) for k in sorted(set(exposure)|set(direct_values))],
        applied=False,limitation='Matching identifiers and dates only; unresolved exposure is preserved. Direct ownership and fund exposure remain distinct.')


def geographic_exposure(evidence,positions,portfolio_value,now=None):
    """Fund-only geographic namespace; partial sums never change valuation."""
    from portfolio_analysis import canonical_asset_type,FUND_ASSET_TYPES
    from research_temporal import available_facts
    now=now or utc_now();facts=available_facts(evidence,now=now);amounts=defaultdict(Decimal);datasets=[]
    for ticker,position in positions.items():
        if canonical_asset_type(position.get('asset_type')) not in FUND_ASSET_TYPES:continue
        value=decimal_value(position['market_value']);rows=[f for f in facts if f.ticker==ticker and f.metric=='geographic_weight' and f.currency=='USD']
        if rows:
            latest=max(f.effective_date for f in rows);rows=[f for f in rows if f.effective_date==latest]
            if len({f.source_url for f in rows})!=1 or len({f.subject_id for f in rows})!=len(rows):rows=[]
        total=sum((decimal_value(f.value) for f in rows),Decimal(0))
        if total>1:rows=[];total=Decimal(0)
        for f in rows:amounts[f.subject_id]+=value*decimal_value(f.value)
        datasets.append(dict(ticker=ticker,resolved_value=str(value*total),unresolved_value=str(value*(1-total)),disclosure_date=rows[0].effective_date if rows else None,evidence_ids=[f.evidence_id for f in rows]))
    return dict(funds=datasets,records=[dict(country=country,market_value=str(value),portfolio_percent=str(value/decimal_value(portfolio_value)*100) if portfolio_value else '0') for country,value in sorted(amounts.items())],
        valuation_at=now.isoformat(),limitation='Current fund values multiplied by dated disclosed weights. Direct geography and unresolved fund exposure are not redistributed.')
