"""Evidence identities for Analysis interpretation, never model-created sources.

Only captured application/Yahoo/cache inputs mint evidence IDs. URLs in model
text cannot authenticate evidence. Retrieval timestamps describe cache receipt,
not issuer publication. Missing timestamps prevent quantitative look-through.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from portfolio_derived import finite_float

ANALYSIS_METRICS={'portfolio_value','cost_basis','unrealized_gain','annual_income','monthly_income','weighted_yield_pct','largest_holding',
    'asset_type','economic_exposure','overlap','diversification','sector','lookthrough','income_quality','dividend_sustainability',
    'distribution_variability','annual_return','milestones','assumptions','evidence_limitations'}


def canonical_research_sector(label: str) -> str:
    """Unify Yahoo snake-case sectors and existing direct display labels."""
    names=('Technology','Financial Services','Healthcare','Real Estate','Basic Materials','Industrials',
           'Consumer Cyclical','Consumer Defensive','Communication Services','Energy','Utilities')
    key=''.join(c for c in str(label).lower() if c.isalnum())
    return next((name for name in names if ''.join(c for c in name.lower() if c.isalnum())==key),str(label))


def current_source_timestamp(timestamp, max_age=21600):
    """Accept timezone-aware cached receipt timestamps within the source TTL."""
    try:
        stamp=datetime.fromisoformat(timestamp.replace('Z','+00:00'))
        return stamp.tzinfo is not None and -60<=(datetime.now(timezone.utc)-stamp).total_seconds()<=max_age
    except (AttributeError,TypeError,ValueError): return False


@dataclass(frozen=True)
class AnalysisEvidence:
    """Source-owned evidence; quantitative eligibility is never supplied by AI."""
    evidence_id: str
    ticker: str | None
    source: str
    source_timestamp: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    quantitative: bool = False


def evidence_registry(payload: dict) -> dict[str, AnalysisEvidence]:
    """Allowlist existing captured evidence without fetching or reading records."""
    result={}
    def add(identity,ticker,source,data,timestamp=None,quantitative=False):
        result[identity]=AnalysisEvidence(identity,ticker,source,timestamp,data,quantitative)
    add('portfolio:inputs',None,'Captured Portfolio Tracker inputs',{})
    assumptions=payload.get('export_assumptions',{})
    add('baseline:projection',None,'User baseline assumptions',dict(
        expected_return_pct=assumptions.get('projection_return_pct'),
        biweekly_contribution=assumptions.get('projection_biweekly'),
        return_unit='percentage_points',return_kind='total_return'),quantitative=True)
    external=payload.get('external_context',{})
    for row in external.get('yahoo_metadata',[]):
        ticker=row.get('ticker')
        if not ticker: continue
        data={k:row[k] for k in ('dividend_rate','trailing_annual_dividend_rate','payout_ratio','ex_dividend_date') if row.get(k) is not None}
        meta=external.get('analysis_provenance',{}).get(ticker,{})
        add(f'yahoo:{ticker}',ticker,'Cached Yahoo Finance',data,meta.get('retrieved_at',row.get('retrieved_at')))
    for index,row in enumerate(external.get('supplemental_investment_intelligence',[])):
        ticker=row.get('ticker')
        if not ticker: continue
        # Supplemental Research is prior AI interpretation, not authenticated
        # financial assumptions. Its text is already in the compact context.
        if row.get('source_type')=='persisted_supplemental_research':
            add(f'research:{ticker}:{index}',ticker,'Cached Supplemental Research (interpretation)',{},row.get('last_success_at'))
        else:
            row={**row,**external.get('analysis_provenance',{}).get(ticker,{})}
            data={k:row[k] for k in ('sector','dividend_rate','payout_ratio','fund_category','quote_type') if row.get(k) is not None}
            category=str(row.get('fund_category') or '').lower()
            bond_fund=row.get('quote_type') in ('ETF','MUTUALFUND') and any(word in category for word in ('bond','treasury','fixed income','municipal'))
            if bond_fund: data['economic_exposure']='Bonds'
            add(f'intelligence:{ticker}',ticker,'Cached Yahoo intelligence',data,row.get('retrieved_at'),bond_fund and current_source_timestamp(row.get('retrieved_at')))
    weights=payload.get('validation_context',{}).get('fund_weights',{})
    provenance=external.get('fund_weight_metadata',{})
    for ticker,values in weights.items():
        meta=provenance.get(ticker,{})
        add(f'fund:{ticker}',ticker,'Cached Yahoo fund sector weights',
            dict(sector_weights=values,weight_unit=meta.get('weight_unit','fraction')),
            meta.get('retrieved_at'),meta.get('source')=='Yahoo Finance')
    # Original issuer evidence is revalidated independently. The registry time
    # below explicitly denotes today's validation, NOT a new source retrieval.
    # Original retrieval/effective/review dates remain in the evidence data.
    from research_evidence import Evidence,utc_now
    from research_temporal import available_facts
    from financial_research import _validate_weight_sets
    official=[]
    for raw in external.get('verified_fund_evidence',[]):
        try:official.append(Evidence(**raw))
        except (ValueError,TypeError):continue
    now=utc_now()
    official=_validate_weight_sets(available_facts(official,now=now))
    for ticker,values in weights.items():
        rows=[f for f in official if f.ticker==ticker and f.metric=='sector_weight' and f.status=='Verified' and f.source_tier==1 and f.source_type=='issuer']
        if not rows or len({(f.source_url,f.effective_date,f.instrument_id,f.share_class) for f in rows})!=1 or len({f.subject_id for f in rows})!=len(rows):continue
        disclosed={f.subject_id:float(f.value) for f in rows}
        if disclosed!=values:continue
        add(f'fund:{ticker}',ticker,'Official issuer sector weights; current financial revalidation',
            dict(sector_weights=disclosed,weight_unit='fraction',original_retrieved_at=min(f.retrieved_at for f in rows),
                effective_date=rows[0].effective_date,review_at=min(f.review_at for f in rows),evidence_ids=[f.evidence_id for f in rows]),datetime.now(timezone.utc).isoformat(),True)
    return result


def normalize_sector_weights(weights: dict, unit: str, timestamp: str | None, now: datetime | None = None) -> dict[str,float]:
    """Validate units, freshness and totals; retain missing weight as unresolved.

    Yahoo cache TTL is one hour. Timestamps up to 60 seconds ahead tolerate
    clock skew. A total above 100.01% is rejected; only rounding excess within
    .01 percentage point is scaled back and disclosed by the presenter.
    """
    if unit not in ('fraction','percent') or not isinstance(timestamp,str) or not isinstance(weights,dict) or not weights:
        raise ValueError('Missing weights, explicit units or source retrieval timestamp')
    try:
        stamp=datetime.fromisoformat(timestamp.replace('Z','+00:00'))
        if stamp.tzinfo is None: raise ValueError('Timezone required')
        age=((now or datetime.now(timezone.utc))-stamp).total_seconds()
    except (ValueError,TypeError): raise ValueError('Invalid source retrieval timestamp') from None
    if not -60<=age<=3600: raise ValueError('Fund weights are expired or future-dated')
    normalized={}
    for label,value in weights.items():
        number=finite_float(value)
        if not isinstance(label,str) or not label.strip() or isinstance(value,bool) or number is None or number<0:
            raise ValueError('Invalid sector weight')
        amount=Decimal(str(number))/(100 if unit=='percent' else 1)
        if amount>1: raise ValueError('Invalid sector weight unit/range')
        label=canonical_research_sector(label)
        normalized[label]=normalized.get(label,Decimal(0))+amount
    total=sum(normalized.values(),Decimal(0))
    if total>Decimal('1.0001'): raise ValueError('Sector weights exceed 100.01%')
    return {k:float(v/total if total>1 else v) for k,v in normalized.items()}


def validate_analysis_finding(row: dict, tickers: set, evidence: dict[str,AnalysisEvidence]) -> dict:
    """Validate Phase 2 fields and references before persisting any new success."""
    from portfolio_ai_response import safe_text
    sections={'summary','allocation_economic_exposure','direct_sector','income_quality','projections_milestones'}
    allowed={'finding_id','section','metric','ticker','observation','severity','evidence_ids','limitations',
             'proposed_classification','proposed_return_pct','confidence','recommendation'}
    if not isinstance(row,dict) or set(row)-allowed or not {'finding_id','section','observation'}<=set(row):
        raise ValueError('Invalid Analysis finding fields')
    if row['section'] not in sections or row.get('ticker') is not None and row['ticker'] not in tickers:
        raise ValueError('Unsupported Analysis section or security')
    for key in ('finding_id','section','metric','ticker','observation','limitations','proposed_classification','recommendation'):
        if key in row and row[key] is not None and not isinstance(row[key],str): raise ValueError('Invalid Analysis text')
    if not row['finding_id'].strip() or not row['observation'].strip(): raise ValueError('Missing Analysis identity/observation')
    if row.get('severity','info') not in ('info','warning','critical'): raise ValueError('Invalid severity')
    if row.get('metric') is not None and row['metric'] not in ANALYSIS_METRICS: raise ValueError('Unknown Analysis metric')
    if 'confidence' in row:
        confidence=finite_float(row['confidence'])
        if type(row['confidence']) not in (int,float) or confidence is None or not 0<=confidence<=1: raise ValueError('Invalid confidence')
    refs=row.get('evidence_ids',[])
    if not isinstance(refs,list) or len(refs)>12 or any(not isinstance(ref,str) or ref not in evidence for ref in refs):
        raise ValueError('Unknown evidence reference; generated URLs are not sources')
    if any(evidence[ref].ticker not in (None,row.get('ticker')) for ref in refs) and row.get('ticker'):
        raise ValueError('Evidence security mismatch')
    if 'proposed_classification' in row:
        metric=row.get('metric')
        if row['section']!='allocation_economic_exposure' or metric not in ('asset_type','economic_exposure') or not row.get('ticker'):
            raise ValueError('Unsupported classification proposal')
        if not any(evidence[ref].quantitative and evidence[ref].data.get(metric)==row['proposed_classification'] for ref in refs):
            raise ValueError('Classification lacks matching source-owned evidence')
    if 'proposed_return_pct' in row:
        rate=finite_float(row['proposed_return_pct'])
        if type(row['proposed_return_pct']) not in (int,float) or rate is None or not -100<rate<=100 or row['section']!='projections_milestones':
            raise ValueError('Invalid return assumption in percentage points')
        if not any(evidence[ref].quantitative and evidence[ref].data.get('return_kind')=='total_return' and
                   evidence[ref].data.get('return_unit')=='percentage_points' and evidence[ref].data.get('expected_return_pct')==rate for ref in refs):
            raise ValueError('Return assumption lacks matching total-return evidence')
    return {key:safe_text(value) if isinstance(value,str) else value for key,value in row.items()}
