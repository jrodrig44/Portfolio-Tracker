"""Typed, source-bound public facts and conservative comparison arithmetic.

No model-generated factual prose is accepted. Financial values use Decimal;
units/periods/share class/conventions must match before a discrepancy exists.
"""
from dataclasses import dataclass,asdict,replace
from datetime import date,datetime,timezone
from decimal import Decimal,InvalidOperation,localcontext
import hashlib
import json
import re
from research_validation import POLICIES,VALIDATION_VERSION,COMPARISON_POLICY_VERSION,validate_domain
from research_policy import METRICS,MEASUREMENTS,DISTRIBUTIONS,ADJUSTMENTS,CATEGORIES,review_interval


def utc_now():
    """Use aware UTC throughout source review and immutable run associations."""
    return datetime.now(timezone.utc)


def decimal_value(value):
    """Reject bool/nonfinite/ambiguous formatted financial quantities."""
    if isinstance(value,bool): raise ValueError('Boolean financial value')
    if len(str(value))>128: raise ValueError('Financial value length exceeded')
    if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?',str(value)): raise ValueError('Malformed financial value')
    try: result=Decimal(str(value))
    except (ValueError,InvalidOperation): raise ValueError('Invalid financial value') from None
    if not result.is_finite(): raise ValueError('Nonfinite financial value')
    if abs(result.as_tuple().exponent)>128 or len(result.as_tuple().digits)>100 or (result and result.adjusted()>30): raise ValueError('Financial value exponent unsupported')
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
    security_type: str = ''
    validation_version: str = ''
    declaration_date: str = ''
    ex_dividend_date: str = ''
    payment_date: str = ''
    exposure_structure: str = 'long_only'
    publication_date_basis: str = ''
    record_date: str = ''
    split_factor: str = ''
    event_type: str = ''
    event_scope: str = ''
    event_id: str = ''
    supersedes_event_id: str = ''
    announcement_date: str = ''
    event_verified_at: str = ''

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
    if not source.approves(url) or not fingerprint: fail('Missing approved source provenance','Unsupported')
    if source.tier==1 and source.source_type not in ('issuer','sec'): fail('Invalid original source authority','Unsupported')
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
        if expected=='fraction' and unit in ('percent','percentage_points'):
            with localcontext() as context:
                context.prec=140;numeric=numeric.scaleb(-2)
        elif expected=='percentage_points' and unit=='fraction':
            with localcontext() as context:
                context.prec=140;numeric=numeric.scaleb(2)
        elif expected=='percentage_points' and unit=='percent': pass
        elif unit!=expected: raise ValueError('Incompatible units')
        validate_domain(metric,numeric)

        normalized=str(numeric)
    currency=str(row.get('currency',''))
    if expected in ('currency','currency_per_share') and (currency!=request.currency or not re.fullmatch('[A-Z]{3}',currency)):
        fail('Missing or different currency','Unsupported')
    measurement=row.get('measurement','');kind=row.get('distribution_kind','');adjustment=row.get('adjustment','')
    policy=POLICIES[metric]
    if measurement and measurement not in policy.measurements: fail('Incompatible metric measurement','Unsupported')
    if request.security_type not in policy.securities: fail('Unsupported metric security type','Unsupported')
    if kind not in policy.distributions or adjustment not in policy.adjustments: fail('Incompatible distribution or adjustment convention','Partially verified')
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
        if key=='publication_date' and not raw and ((source.adapter=='ishares_holdings_csv' and metric in ('holding_weight','sector_weight','geographic_weight') and row.get('publication_date_basis')=='issuer_holdings_as_of') or (source.adapter in ('issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html','jpm_factsheet_pdf') and row.get('publication_date_basis')=='issuer_financial_disclosure')):
            dates[key]='';continue # Retain unknown publication; authenticate the disclosed holdings date.
        try:
            parsed=date.fromisoformat(raw)
            from research_event_schema import permits_future_effective
            if parsed>now.date() and not (key in ('effective_date','period_start','period_end') and permits_future_effective(row)): raise ValueError()
            dates[key]=raw
        except ValueError:
            dates[key]='';fail('Missing/invalid '+key,'Partially verified')
    if dates['period_start'] and dates['period_end'] and dates['period_start']>dates['period_end']:
        fail('Reversed financial period','Unsupported')
    events={}
    for key in ('declaration_date','ex_dividend_date','record_date','payment_date'):
        raw=row.get(key,'')
        if raw:
            try: events[key]=date.fromisoformat(raw)
            except (ValueError,TypeError): fail('Invalid '+key,'Unsupported')
    if events.get('declaration_date',now.date())>now.date(): fail('Future declaration','Unsupported')
    if row.get('split_factor') and decimal_value(row['split_factor'])<=0:fail('Invalid split factor','Unsupported')
    if events.get('record_date') and events.get('payment_date') and events['record_date']>events['payment_date']: fail('Record date after payment','Unsupported')
    if any(a in events and b in events and events[a]>events[b] for a,b in (('declaration_date','ex_dividend_date'),('ex_dividend_date','payment_date'),('declaration_date','payment_date'))): fail('Contradictory distribution dates','Unsupported')
    if measurement in ('historical','paid') and any(d>now.date() for d in events.values()): fail('Future event is not historical income','Unsupported')
    if metric in ('price_return','total_return','volatility','dividend_growth') and dates['period_start'] and dates['period_end'] and dates['period_start']>=dates['period_end']: fail('Historical measurement requires a nonempty interval','Unsupported')
    if expected=='fraction' and row.get('exposure_structure','long_only')!='long_only': fail('Unsupported leveraged/short/derivative exposure','Unsupported')
    if expected=='currency' and dates['period_end'] and dates['publication_date'] and dates['period_end']>dates['publication_date']: fail('Statement published before reporting period ended','Unsupported')
    if metric=='holding_weight' and not row.get('subject_id'): fail('No security-level holding identifier','Unsupported')
    if metric=='holding_weight' and not re.fullmatch(r'[A-Z0-9][A-Z0-9:._/\-]{0,63}',str(row.get('subject_id',''))): fail('Invalid disclosed security identifier','Unsupported')
    if metric=='sector_weight' and row.get('subject_id') not in CATEGORIES['sector']: fail('Unsupported sector subject','Unsupported')
    if metric=='geographic_weight' and not re.fullmatch('[A-Z]{2}|Global',str(row.get('subject_id',''))): fail('Unsupported geographic subject','Unsupported')
    if metric in ('holding_weight','sector_weight','geographic_weight') and measurement!='point_in_time': fail('Weight is not point-in-time','Unsupported')
    if source.tier==3 and status=='Verified': status='Partially verified';reasons.append('Tier 3 is context only')
    review=now+review_interval(metric,overrides)
    historical_payment=(source.adapter in ('issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html','jpm_factsheet_pdf') and metric=='distribution_per_share' and bool(events.get('payment_date')))
    if not historical_payment and dates.get('effective_date') and (now.date()-date.fromisoformat(dates['effective_date'])).days>METRICS[metric].effective_days:
        if status in ('Verified','Partially verified'): status='Stale';reasons.append('Financial effective date is old despite recent retrieval')
    # IDs include source identity and period/value, preserving revisions rather
    # than overwriting an older report's source association.
    from research_event_schema import validate_event_fields
    try:validate_event_fields(row)
    except ValueError as exc:fail(str(exc),'Unsupported')
    if row.get('announcement_date') and row['announcement_date']>now.date().isoformat():fail('Future announcement','Unsupported')
    policy_id=source.fingerprint()
    identity_hash=hashlib.sha256(json.dumps([url,request.ticker,row,fingerprint,policy_id,now.isoformat()],sort_keys=True,default=str).encode()).hexdigest()
    return Evidence('ext:'+identity_hash[:24],request.ticker,identity,share,metric,normalized,original,expected,str(row.get('original_unit',unit)),currency,
        dates['period_start'],dates['period_end'],str(measurement),str(kind),str(adjustment),source.organization,source.source_type,url,source.tier,
        dates['publication_date'],dates['effective_date'],now.isoformat(),review.isoformat(),
        source.adapter+':'+source.source_id+':'+policy_id+'; exact identity, units and financial-period checks',
        status,fingerprint,f'{metric}={original} {unit}; period={dates["period_start"]}/{dates["period_end"]}',
        str(row.get('subject_id','')),row.get('dataset_complete') is True,'; '.join(reasons),request.security_type,VALIDATION_VERSION,*(str(row.get(k,'') or '') for k in ('declaration_date','ex_dividend_date','payment_date')),str(row.get('exposure_structure','long_only')),str(row.get('publication_date_basis','')),str(row.get('record_date','')),str(row.get('split_factor','')),*(str(row.get(k,'') or '') for k in ('event_type','event_scope','event_id','supersedes_event_id','announcement_date')),now.isoformat() if metric=='distribution_status' and status=='Verified' else '')


def current_evidence(evidence,now=None):
    """Revalidate saved financial claims and expiration on a detached view.

    Original Phase 5A consumers trusted persisted Verified status; current
    eligibility must survive today's domains, conventions and authority too.
    """
    now=now or utc_now()
    # Saved statuses are historical claims, not current eligibility. Recheck all
    # financial semantics without rewriting the immutable stored record.
    try:
        policy=POLICIES[evidence.metric]
        if evidence.unit!=METRICS[evidence.metric].unit: raise ValueError('Invalid canonical unit')
        if evidence.unit=='fraction' and evidence.exposure_structure!='long_only': raise ValueError('Unsupported exposure structure')
        if evidence.unit=='category':
            if evidence.value not in CATEGORIES[evidence.metric]: raise ValueError('Invalid category')
        else: validate_domain(evidence.metric,decimal_value(evidence.value))
        if evidence.split_factor and decimal_value(evidence.split_factor)<=0:raise ValueError('Invalid split factor')
        if evidence.measurement not in policy.measurements: raise ValueError('Incompatible metric measurement')
        if not evidence.security_type or evidence.security_type not in policy.securities: raise ValueError('Missing/unsupported security type in historical evidence')
        if evidence.distribution_kind not in policy.distributions or evidence.adjustment not in policy.adjustments: raise ValueError('Invalid financial convention')
        if not evidence.instrument_id or not evidence.share_class: raise ValueError('Missing security identity')
        if evidence.source_tier==1 and evidence.source_type not in ('issuer','sec'): raise ValueError('Invalid original source authority')
        if evidence.source_tier==2 and evidence.source_type not in ('exchange','financial_data'): raise ValueError('Invalid secondary source authority')
        if (evidence.source_tier not in (1,2) and not (evidence.source_tier==3 and evidence.status=='Partially verified' and evidence.source_type=='publication')) or not evidence.content_fingerprint or not evidence.verification_method or not evidence.source_url.startswith('https://') or not evidence.source_organization: raise ValueError('Insufficient source provenance')
        if evidence.unit in ('currency','currency_per_share') and not re.fullmatch('[A-Z]{3}',evidence.currency): raise ValueError('Missing currency')
        disclosure_only=(evidence.metric in ('holding_weight','sector_weight','geographic_weight') and evidence.publication_date_basis=='issuer_holdings_as_of' and evidence.verification_method.startswith('ishares_holdings_csv:') and evidence.source_organization=='BlackRock / iShares' and evidence.source_url.startswith('https://www.ishares.com/us/products/'))
        issuer_disclosure=(evidence.publication_date_basis=='issuer_financial_disclosure' and evidence.verification_method.startswith(('issuer_dividends_html:','ishares_product_html:','issuer_declaration_html:','issuer_cash_release_html:','jpm_factsheet_pdf:')) and evidence.source_type=='issuer' and evidence.source_tier==1)
        disclosure_only=disclosure_only or issuer_disclosure
        dates=[date.fromisoformat(getattr(evidence,k)) if getattr(evidence,k) else None for k in ('period_start','period_end','publication_date','effective_date')]
        if any(dates[i] is None for i in (0,1,3)) or (dates[2] is None and not disclosure_only): raise ValueError('Missing financial date')
        if evidence.metric in ('price_return','total_return','volatility','dividend_growth') and dates[0]>=dates[1]: raise ValueError('Historical measurement requires a nonempty interval')
        if evidence.unit=='currency' and dates[1]>dates[2]: raise ValueError('Statement published before reporting period ended')
        from research_event_schema import validate_event_fields,permits_future_effective
        validate_event_fields(evidence)
        if evidence.announcement_date and date.fromisoformat(evidence.announcement_date)>now.date():raise ValueError('Future announcement')
        if any(d>now.date() for i,d in enumerate(dates) if d is not None and not (i in (0,1,3) and permits_future_effective(evidence))) or dates[0]>dates[1]: raise ValueError('Invalid financial dates')
        events=[date.fromisoformat(getattr(evidence,k)) if getattr(evidence,k) else None for k in ('declaration_date','ex_dividend_date','payment_date')]
        if events[0] and events[0]>now.date(): raise ValueError('Future declaration')
        if evidence.record_date:
            record=date.fromisoformat(evidence.record_date)
            if events[2] and record>events[2]: raise ValueError('Record date after payment')
        present=[d for d in events if d]
        if present!=sorted(present) or (evidence.measurement in ('historical','paid') and any(d>now.date() for d in present)): raise ValueError('Contradictory distribution dates')
        if evidence.metric=='holding_weight' and not re.fullmatch(r'[A-Z0-9][A-Z0-9:._/\-]{0,63}',evidence.subject_id): raise ValueError('Missing/invalid underlying identifier')
        if evidence.metric=='sector_weight' and evidence.subject_id not in CATEGORIES['sector']:raise ValueError('Invalid historical sector subject')
        if evidence.metric=='geographic_weight' and not re.fullmatch('[A-Z]{2}|Global',evidence.subject_id):raise ValueError('Invalid historical geographic subject')
        retrieved=datetime.fromisoformat(evidence.retrieved_at);review=datetime.fromisoformat(evidence.review_at)
        if retrieved>now or review<=retrieved or (review-retrieved).days>90: raise ValueError('Invalid retrieval/review interval')
        historical_payment=issuer_disclosure and evidence.metric=='distribution_per_share' and bool(evidence.payment_date)
        if review<=now or (not historical_payment and (now.date()-dates[3]).days>METRICS[evidence.metric].effective_days):
            # Preserve occurrence verification through subsequent stale cache/run
            # views. This is capture-time provenance, never a renewed review date.
            stamp=evidence.event_verified_at or (evidence.retrieved_at if evidence.status=='Verified' and evidence.metric=='distribution_status' else '')
            return replace(evidence,status='Stale',reason='Research review or financial effective interval expired',event_verified_at=stamp)
    except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation) as exc:
        return replace(evidence,status='Unsupported',reason='Current policy '+VALIDATION_VERSION+': '+str(exc))
    return evidence


def compare(left,right,now=None):
    """Unlike measurements are incomparable, never financial discrepancies."""
    now=now or utc_now();left=current_evidence(left,now);right=current_evidence(right,now)
    fields=('ticker','instrument_id','share_class','metric','unit','currency','period_start','period_end',
            'measurement','distribution_kind','adjustment','effective_date','subject_id')
    result=dict(left=left.evidence_id,right=right.evidence_id,status='Incomparable',correction_candidate=False,
                comparison_policy_version=COMPARISON_POLICY_VERSION,evaluated_at=now.isoformat(),
                reason='Identity, date, period, currency, units and conventions must match.',potential_portfolio_impact='Not applied or estimated in Phase 5A')
    if left.status!='Verified' or right.status!='Verified' or any(getattr(left,k)!=getattr(right,k) for k in fields): return result
    if left.unit=='category': different=left.value!=right.value;delta=None
    else:
        with localcontext() as context:
            context.prec=160;delta=decimal_value(left.value)-decimal_value(right.value)
        tolerance=Decimal(POLICIES[left.metric].tolerance)
        different=delta.copy_abs()>tolerance
    result.update(status='Conflicting' if different else 'Consistent',difference=str(delta) if delta is not None else None,
        ticker=left.ticker,metric=left.metric,left_value=left.value,right_value=right.value,unit=left.unit,
        currency=left.currency,tolerance=POLICIES[left.metric].tolerance,period=[left.period_start,left.period_end],effective_date=left.effective_date,
        source_freshness='Both within financial-effective and cache review policy',measurement_compatible=True,
        significance='Review compatible reported values' if different else 'Within established rounding tolerance',
        source_tiers=[left.source_tier,right.source_tier],verification_confidence='exact comparable verified measurements',
        reason='Comparable verified source evidence; no automatic correction.',
        correction_candidate=False,disagreement_type='source_to_source',
        eligibility_reason='No captured application value with matching financial conventions; review only',
        supporting_evidence_ids=[left.evidence_id,right.evidence_id])
    return result


def annualize_declaration(evidence,frequency,security_type,now=None):
    """Explicit regular stock declarations only; variable fund payments are not forecasts."""
    now=now or utc_now();evidence=current_evidence(evidence,now)
    if isinstance(frequency,Evidence): frequency=current_evidence(frequency,now)
    # A frequency word supplied by a model/caller is not source evidence. Require
    # its own verified identity/as-of-bound record before computing an estimate.
    if not isinstance(frequency,Evidence) or frequency.status!='Verified' or frequency.metric!='dividend_frequency' or any(
        getattr(frequency,k)!=getattr(evidence,k) for k in ('ticker','instrument_id','share_class','currency','effective_date')):
        raise ValueError('Verified matching distribution frequency required')
    factor={'monthly':12,'quarterly':4,'semiannual':2,'annual':1}.get(frequency.value)
    if evidence.status!='Verified' or evidence.metric!='dividend_per_share' or evidence.measurement!='declared' or evidence.distribution_kind!='ordinary' or security_type!='stock' or not factor:
        raise ValueError('Unsupported annualization convention')
    with localcontext() as context:
        context.prec=160;annual=decimal_value(evidence.value)*factor
    return dict(metric='annual_dividend_per_share',value=str(annual),unit=evidence.unit,
        measurement='forward_annualized',source_evidence_id=evidence.evidence_id,frequency=frequency.value,frequency_evidence_id=frequency.evidence_id,
        limitation='Local annualized estimate from an explicit regular declaration; not guaranteed future income.')


def verified_overlap(facts,now=None):
    """Report proven shared security IDs; partial lists never prove zero overlap."""
    now=now or utc_now()
    from financial_research import _validate_weight_sets
    facts=_validate_weight_sets([current_evidence(f,now) for f in facts])
    groups={};complete={};seen=set();duplicates=set()
    for fact in facts:
        if fact.status=='Verified' and fact.metric=='holding_weight':
            key=(fact.ticker,fact.effective_date,fact.subject_id)
            if key in seen: duplicates.add(key)
            seen.add(key)
    for fact in facts:
        if fact.status!='Verified' or fact.metric!='holding_weight' or not fact.subject_id: continue
        if (fact.ticker,fact.effective_date,fact.subject_id) in duplicates:
            complete[fact.ticker]=False;continue
        groups.setdefault((fact.effective_date,fact.period_start,fact.period_end,fact.subject_id),{})[fact.ticker]=fact.value
        complete[fact.ticker]=complete.get(fact.ticker,True) and fact.dataset_complete
    datasets={}
    for fact in facts:
        if fact.status!='Verified' or fact.metric!='holding_weight': continue
        key=(fact.ticker,fact.instrument_id,fact.share_class,fact.effective_date,fact.source_url)
        entry=datasets.setdefault(key,dict(ticker=fact.ticker,instrument_id=fact.instrument_id,share_class=fact.share_class,effective_date=fact.effective_date,source_url=fact.source_url,total=Decimal(0),complete=True))
        entry['total']+=decimal_value(fact.value)
        entry['complete'] &= fact.dataset_complete and (fact.ticker,fact.effective_date,fact.subject_id) not in duplicates
    for entry in datasets.values():
        entry['unresolved_residual']=str(max(Decimal(0),1-entry['total']));entry['total']=str(entry['total'])
    return dict(datasets=list(datasets.values()),shared=[dict(effective_date=k[0],security_id=k[3],fund_weights=v) for k,v in sorted(groups.items()) if len(v)>1],
        complete_by_fund=complete,unresolved_duplicate_records=len(duplicates),limitation='Only matching disclosed security identifiers at the same effective date establish overlap; absence from partial lists proves nothing.')
