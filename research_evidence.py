"""Typed, source-bound public facts and conservative comparison arithmetic.

No model-generated factual prose is accepted. Financial values use Decimal;
units/periods/share class/conventions must match before a discrepancy exists.
"""
from dataclasses import dataclass,asdict,replace
from datetime import date,datetime,timezone
from decimal import Decimal,InvalidOperation
import hashlib
import json
import re
from research_policy import METRICS,MEASUREMENTS,DISTRIBUTIONS,ADJUSTMENTS,CATEGORIES,review_interval


def utc_now():
    """Use aware UTC throughout source review and immutable run associations."""
    return datetime.now(timezone.utc)


def decimal_value(value):
    """Reject bool/nonfinite/ambiguous formatted financial quantities."""
    if isinstance(value,bool): raise ValueError('Boolean financial value')
    if len(str(value))>128: raise ValueError('Financial value length exceeded')
    try: result=Decimal(str(value))
    except (ValueError,InvalidOperation): raise ValueError('Invalid financial value') from None
    if not result.is_finite(): raise ValueError('Nonfinite financial value')
    if result and abs(result.adjusted())>30: raise ValueError('Financial value exponent unsupported')
    return result


@dataclass(frozen=True)
class ResearchRequest:
    """Public security identity only; no ownership, basis or transaction fields."""
    ticker: str
    security_type: str
    instrument_id: str = ''
    share_class: str = ''
    currency: str = 'USD'

    def __post_init__(self):
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,19}',self.ticker): raise ValueError('Invalid public ticker')


@dataclass(frozen=True)
class Evidence:
    """Immutable reported fact; statuses describe support, never score quality."""
    evidence_id: str
    ticker: str
    instrument_id: str
    share_class: str
    metric: str
    value: str
    original_value: str
    unit: str
    original_unit: str
    currency: str
    period_start: str
    period_end: str
    measurement: str
    distribution_kind: str
    adjustment: str
    source_organization: str
    source_type: str
    source_url: str
    source_tier: int
    publication_date: str
    effective_date: str
    retrieved_at: str
    review_at: str
    verification_method: str
    status: str
    content_fingerprint: str
    extract: str = ''
    subject_id: str = ''
    dataset_complete: bool = False
    reason: str = ''

    def to_dict(self):
        """Persist primitive values; preserve original reported value and units."""
        return asdict(self)


def verify_row(row,request,source,url,fingerprint,now=None,overrides=None):
    """Authenticate metric/security/time/units using an approved local adapter.

    A reachable URL alone supplies no evidence. Unmatched metadata is retained as
    an explicit unsupported/partial record, never an authorized correction.
    """
    now=now or utc_now();metric=row.get('metric')
    if metric not in METRICS: raise ValueError('Unsupported metric')
    if metric not in source.metrics or request.security_type not in source.security_types: raise ValueError('Metric/security type is outside the reviewed source scope')
    value=row.get('value');original=str(row.get('original_value',value));unit=str(row.get('unit',''))
    status='Verified';reasons=[]
    def fail(reason,kind='Unverified'):
        nonlocal status
        priority={'Verified':0,'Partially verified':1,'Unverified':2,'Unsupported':3}
        if priority[kind]>priority[status]: status=kind
        reasons.append(reason)
    if row.get('ticker')!=request.ticker: fail('Source ticker mismatch','Unsupported')
    identity=str(row.get('instrument_id',''));share=str(row.get('share_class',''))
    if not identity or not share: fail('Missing instrument/share-class identity','Partially verified')
    if request.instrument_id and identity and identity!=request.instrument_id: fail('Instrument mismatch','Unsupported')
    if request.share_class and share and share!=request.share_class: fail('Share-class mismatch','Unsupported')
    expected=METRICS[metric].unit
    if expected=='category':
        if value not in CATEGORIES.get(metric,set()): raise ValueError('Unsupported categorical source claim')
        normalized=str(value)
    else:
        numeric=decimal_value(value)
        if expected=='fraction' and unit in ('percent','percentage_points'): numeric/=100
        elif expected=='percentage_points' and unit=='fraction': numeric*=100
        elif expected=='percentage_points' and unit=='percent': pass
        elif unit!=expected: raise ValueError('Incompatible units')
        if expected=='fraction' and not 0<=numeric<=1: raise ValueError('Invalid weight range')
        if metric in ('sec_yield','dividend_yield','distribution_yield','payout_ratio','expense_ratio','duration','maturity') and numeric<0: raise ValueError('Negative nonnegative metric')
        normalized=str(numeric)
    currency=str(row.get('currency',''))
    if expected in ('currency','currency_per_share') and (currency!=request.currency or not re.fullmatch('[A-Z]{3}',currency)):
        fail('Missing or different currency','Unsupported')
    measurement=row.get('measurement','');kind=row.get('distribution_kind','');adjustment=row.get('adjustment','')
    if measurement not in MEASUREMENTS or kind not in DISTRIBUTIONS or adjustment not in ADJUSTMENTS:
        fail('Missing measurement/distribution/adjustment convention','Partially verified')
    if metric=='dividend_growth' and measurement!='historical_growth': fail('Growth is not a verified historical measurement','Unsupported')
    if metric in ('price_return','total_return','volatility') and measurement!='historical': fail('Unsupported forward-looking performance/risk measurement','Unsupported')
    if metric in ('issuer_revenue','issuer_revenue_excluding_assessed_tax','issuer_net_income','operating_cash_flow','ffo','affo') and measurement not in ('historical','annual','quarterly'):
        fail('Financial statement period convention unavailable','Unsupported')
    if metric=='payout_ratio' and request.security_type=='reit': fail('Conventional earnings payout is not REIT distribution coverage','Unsupported')
    dates={}
    for key in ('period_start','period_end','effective_date','publication_date'):
        raw=str(row.get(key,'') or '')
        try:
            parsed=date.fromisoformat(raw)
            if parsed>now.date(): raise ValueError()
            dates[key]=raw
        except ValueError:
            dates[key]='';fail('Missing/invalid '+key,'Partially verified')
    if dates['period_start'] and dates['period_end'] and dates['period_start']>dates['period_end']:
        fail('Reversed financial period','Unsupported')
    if metric=='holding_weight' and not row.get('subject_id'): fail('No security-level holding identifier','Unsupported')
    if metric=='holding_weight' and not re.fullmatch(r'[A-Z0-9][A-Z0-9:._/\-]{0,63}',str(row.get('subject_id',''))): fail('Invalid disclosed security identifier','Unsupported')
    if metric=='sector_weight' and row.get('subject_id') not in CATEGORIES['sector']: fail('Unsupported sector subject','Unsupported')
    if metric=='geographic_weight' and not re.fullmatch('[A-Z]{2}|Global',str(row.get('subject_id',''))): fail('Unsupported geographic subject','Unsupported')
    if metric in ('holding_weight','sector_weight','geographic_weight') and measurement!='point_in_time': fail('Weight is not point-in-time','Unsupported')
    if source.tier==3 and status=='Verified': status='Partially verified';reasons.append('Tier 3 is context only')
    review=now+review_interval(metric,overrides)
    if dates.get('effective_date') and (now.date()-date.fromisoformat(dates['effective_date'])).days>METRICS[metric].effective_days:
        if status in ('Verified','Partially verified'): status='Stale';reasons.append('Financial effective date is old despite recent retrieval')
    # IDs include source identity and period/value, preserving revisions rather
    # than overwriting an older report's source association.
    policy_id=source.fingerprint()
    identity_hash=hashlib.sha256(json.dumps([url,request.ticker,row,fingerprint,policy_id,now.isoformat()],sort_keys=True,default=str).encode()).hexdigest()
    return Evidence('ext:'+identity_hash[:24],request.ticker,identity,share,metric,normalized,original,expected,str(row.get('original_unit',unit)),currency,
        dates['period_start'],dates['period_end'],str(measurement),str(kind),str(adjustment),source.organization,source.source_type,url,source.tier,
        dates['publication_date'],dates['effective_date'],now.isoformat(),review.isoformat(),
        source.adapter+':'+source.source_id+':'+policy_id+'; exact identity, units and financial-period checks',
        status,fingerprint,f'{metric}={original} {unit}; period={dates["period_start"]}/{dates["period_end"]}',
        str(row.get('subject_id','')),row.get('dataset_complete') is True,'; '.join(reasons))


def current_evidence(evidence,now=None):
    """Expiration changes only a detached view, never the original saved fact."""
    now=now or utc_now()
    if datetime.fromisoformat(evidence.review_at)<=now and evidence.status in ('Verified','Partially verified'):
        return replace(evidence,status='Stale',reason='Research review interval expired')
    return evidence


def compare(left,right):
    """Unlike measurements are incomparable, never financial discrepancies."""
    fields=('ticker','instrument_id','share_class','metric','unit','currency','period_start','period_end',
            'measurement','distribution_kind','adjustment','effective_date','subject_id')
    result=dict(left=left.evidence_id,right=right.evidence_id,status='Incomparable',correction_candidate=False,
                reason='Identity, date, period, currency, units and conventions must match.',potential_portfolio_impact='Not applied or estimated in Phase 5A')
    if left.status!='Verified' or right.status!='Verified' or any(getattr(left,k)!=getattr(right,k) for k in fields): return result
    if left.unit=='category': different=left.value!=right.value;delta=None
    else:
        delta=decimal_value(left.value)-decimal_value(right.value)
        tolerance=Decimal('.0001') if left.unit=='fraction' else Decimal('.01')
        different=abs(delta)>tolerance
    result.update(status='Conflicting' if different else 'Consistent',difference=str(delta) if delta is not None else None,
        ticker=left.ticker,metric=left.metric,left_value=left.value,right_value=right.value,unit=left.unit,
        currency=left.currency,period=[left.period_start,left.period_end],effective_date=left.effective_date,
        source_freshness='Both within financial-effective and cache review policy',measurement_compatible=True,
        significance='Review compatible reported values' if different else 'Within established rounding tolerance',
        source_tiers=[left.source_tier,right.source_tier],verification_confidence='exact comparable verified measurements',
        reason='Comparable verified source evidence; no automatic correction.',
        correction_candidate=different and min(left.source_tier,right.source_tier)<=2)
    return result


def annualize_declaration(evidence,frequency,security_type):
    """Explicit regular stock declarations only; variable fund payments are not forecasts."""
    # A frequency word supplied by a model/caller is not source evidence. Require
    # its own verified identity/as-of-bound record before computing an estimate.
    if not isinstance(frequency,Evidence) or frequency.status!='Verified' or frequency.metric!='dividend_frequency' or any(
        getattr(frequency,k)!=getattr(evidence,k) for k in ('ticker','instrument_id','share_class','effective_date')):
        raise ValueError('Verified matching distribution frequency required')
    factor={'monthly':12,'quarterly':4,'semiannual':2,'annual':1}.get(frequency.value)
    if evidence.status!='Verified' or evidence.metric!='dividend_per_share' or evidence.measurement!='declared' or evidence.distribution_kind!='ordinary' or security_type!='stock' or not factor:
        raise ValueError('Unsupported annualization convention')
    return dict(metric='annual_dividend_per_share',value=str(decimal_value(evidence.value)*factor),unit=evidence.unit,
        measurement='forward_annualized',source_evidence_id=evidence.evidence_id,frequency=frequency.value,frequency_evidence_id=frequency.evidence_id,
        limitation='Local annualized estimate from an explicit regular declaration; not guaranteed future income.')


def verified_overlap(facts):
    """Report proven shared security IDs; partial lists never prove zero overlap."""
    groups={};complete={}
    for fact in facts:
        if fact.status!='Verified' or fact.metric!='holding_weight' or not fact.subject_id: continue
        groups.setdefault((fact.effective_date,fact.subject_id),{})[fact.ticker]=fact.value
        complete[fact.ticker]=complete.get(fact.ticker,True) and fact.dataset_complete
    return dict(shared=[dict(effective_date=k[0],security_id=k[1],fund_weights=v) for k,v in sorted(groups.items()) if len(v)>1],
        complete_by_fund=complete,limitation='Only matching disclosed security identifiers at the same effective date establish overlap; absence from partial lists proves nothing.')
