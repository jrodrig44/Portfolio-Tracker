"""Central deterministic source authority; no AI, network, DB or raw-cache writes.

Approved issuer evidence can fill gaps or supersede compatible dated estimates.
Confirmed dividend-program transitions additionally block obsolete recurring
income; unknown conventions and all explicit user overrides stay protected.
"""
import copy
import json
import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from research_evidence import Evidence,current_evidence,decimal_value,utc_now
from research_temporal import available_facts
from portfolio_derived import finite_float,reliable_per_share_dividend

POLICY='5B.3'
MISSING={'','unknown','unclassified','none','nan','other'}


def adjustments_enabled():
    """A second disabled-by-default switch never activates public retrieval."""
    return os.environ.get('PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED','').lower()=='true'


def input_revision(holdings,metrics,*,material=False):
    """Local optimistic token; public research never receives these inputs.

    ``material=True`` is the publication/continuation guard: ordinary market movement (``current_price``) and regenerated timestamps never count as a
    portfolio change, consistent with the snapshot freshness model that separates ``market_movement`` from ``outdated`` (Phase 5B.5: a background
    quote refresh between two paid segments blocked the third request). Shares, cost, dividends, classification and contributions still count."""
    import hashlib
    from portfolio_export import _sanitize
    from portfolio_snapshot import INPUT_FIELDS,REGENERATED_INPUT_FIELDS,canonical
    fields=[k for k in INPUT_FIELDS if not (material and (k=='current_price' or k in REGENERATED_INPUT_FIELDS))]
    rows=[{k:r.get(k) for k in fields} for r in holdings]
    resolved=[{k:r.get(k) for k in fields} for r in metrics.to_dict(orient='records')]
    return hashlib.sha256(canonical(_sanitize([sorted(rows,key=lambda r:r['ticker']),sorted(resolved,key=lambda r:r['ticker'])])).encode()).hexdigest()


def source_bindings(sources):
    """Capture only human-reviewed source mappings, never AI-supplied identity."""
    return {s.source_id:dict(organization=s.organization,url=s.url_template,policy=s.fingerprint(),
        instruments=s.instruments,security_types=list(s.security_types),metrics=list(s.metrics)) for s in sources}


def official_binding_matches(fact,bindings):
    """Authenticate an original fact against reviewed instrument and parser scope."""
    if fact.source_type!='issuer' or fact.source_tier!=1:return False
    for binding in bindings.values():
        identity=binding.get('instruments',{}).get(fact.ticker,{})
        if binding['policy'] in fact.verification_method and binding['organization']==fact.source_organization and fact.security_type in binding['security_types'] and fact.metric in binding.get('metrics',[]) and (identity.get('instrument_id'),identity.get('share_class'),identity.get('currency'))==(fact.instrument_id,fact.share_class,fact.currency):return True
    return False


@dataclass(frozen=True)
class SourceResolution:
    """Serialized descendants make the effective input/audit view immutable."""
    rows_json: str
    audit_json: str
    weights_json: str
    @property
    def rows(self):return json.loads(self.rows_json)
    @property
    def audit(self):return json.loads(self.audit_json)
    @property
    def weights(self):return json.loads(self.weights_json)


def resolve_sources(holdings,metrics, research,bindings,*,fund_weights=None,yahoo_facts=(),enabled=False,now=None,as_of=None,active_tickers=()):
    """Return reversible effective inputs; ownership/price/basis are never targets.

    Yahoo replacements require typed, source-authenticated forward metadata.
    Raw application estimates lack that metadata and are review-only. Regular
    REIT declarations require explicit matching frequency just as stocks do.
    Complete trailing totals remain separate from forward-income inputs.
    """
    now=now or utc_now();as_of=as_of or now.date();rows=copy.deepcopy(holdings)
    original={r['ticker']:r for r in metrics.to_dict(orient='records')}
    weights=copy.deepcopy(fund_weights or {});audit=[]
    from financial_research import current_bundle
    bundle=current_bundle(research,now,as_of=as_of)
    facts=[]
    for raw in bundle.get('facts',[]):
        try:f=Evidence(**raw)
        except (ValueError,TypeError):continue
        if f.status!='Verified' or f.source_type!='issuer' or f.source_tier!=1:continue
        # A ticker alone is not ownership proof. Bind source to its reviewed
        # instrument/share-class/currency and parser policy captured on admission.
        if not official_binding_matches(f,bindings):continue
        facts.append(f)
    yahoo=available_facts(yahoo_facts,as_of,now)
    for row in rows:
        ticker=row['ticker'];base=original.get(ticker,{})
        if (finite_float(row.get('shares')) or 0)<=0 and ticker not in active_tickers:continue
        own=[f for f in facts if f.ticker==ticker]
        def decision(field,old,new,support,reason,apply=False,original_source='Yahoo Finance / existing calculation',original_date=''):
            actual=bool(enabled and apply)
            audit.append(dict(ticker=ticker,field=field,original_value=old,research_value=new,
                effective_value=new if actual else old,original_source=original_source,
                effective_source='Verified official issuer' if actual else original_source,
                category='D' if original_source=='User override' else 'A' if actual and old is None else 'B' if actual else 'C',applied=actual,
                reason=reason if enabled else 'Research adjustments disabled',
                source_urls=sorted({f.source_url for f in support}),source_organizations=sorted({f.source_organization for f in support}),
                evidence_ids=[f.evidence_id for f in support],research_effective_date=max((f.effective_date for f in support),default=''),
                original_effective_date=original_date,effective_date=max((f.effective_date for f in support),default='') if actual else original_date,
                source_freshness='Within current verification/review policy' if support else 'Insufficient evidence',review_expires_at=min((f.review_at for f in support),default=''),
                verification_status='Verified' if support else 'Insufficient evidence',assessment_at=now.isoformat(),
                difference=str(Decimal(str(new))-Decimal(str(old))) if isinstance(new,(int,float)) and isinstance(old,(int,float)) else None,
                policy_version=POLICY))
            if actual:row[field]=new
        # Program events must be resolved before selecting an amount. The 5B.2
        # declaration-only path ignored newer suspensions and payment withdrawals.
        from dividend_event_resolution import resolve_dividend_events
        event_facts=[]
        for raw in research.get('facts',[]):
            try:f=Evidence(**raw)
            except (ValueError,TypeError):continue
            if f.ticker==ticker and f.metric in ('dividend_per_share','distribution_per_share','distribution_status','dividend_frequency') and official_binding_matches(f,bindings):event_facts.append(f)
        events=resolve_dividend_events(event_facts,now=now,as_of=as_of)
        if event_facts:
            old=finite_float(base.get('effective_annual_div_per_share'))
            if reliable_per_share_dividend(row) is None and not (finite_float(base.get('dividend_yield_pct')) or 0)>0 and old==0:old=None
            selected_value=events['recurring_annual'] if events['recurring_annual'] is not None else events['calculation_guard']
            annual=float(selected_value) if selected_value is not None else None
            refs=set(events['selected_evidence_ids']);support=sorted((f for f in event_facts if f.evidence_id in refs),key=lambda f:f.evidence_id)
            declaration=events['latest_declaration']
            f=Evidence(**declaration) if declaration else None
            compatible=[y for y in yahoo if f and y.ticker==ticker and y.source_organization=='Yahoo Finance' and y.source_type=='financial_data' and y.source_tier==2 and y.metric=='annual_dividend_per_share' and y.measurement=='forward_annualized' and y.distribution_kind==f.distribution_kind and y.adjustment==f.adjustment and (y.instrument_id,y.share_class,y.currency)==(f.instrument_id,f.share_class,f.currency) and y.period_start==y.period_end and old is not None and decimal_value(y.value)==Decimal(str(old))]
            newer=bool(f and compatible and f.publication_date and all(f.declaration_date>y.effective_date and f.publication_date>y.effective_date for y in compatible))
            # A confirmed current program suspension has direct authority over
            # old estimates even when Yahoo supplies no compatible typed date.
            authoritative=events['status'] in ('Suspended','Stale / unresolved','Reinstated') or events['calculation_guard'] is not None or bool(f and annual==0)
            from portfolio_dividends import manual_dividend
            manual=manual_dividend(row)
            if manual is not None:
                decision('effective_annual_div_per_share',manual,annual,support,'Explicit user override protected; issuer discrepancy requires review' if annual is not None and manual!=annual else 'Explicit user override protected',original_source='User override')
            else:
                apply=annual is not None and (old is None or newer or authoritative)
                reason=events['explanation'] if authoritative or annual is None else 'Missing forward income supplemented' if old is None else 'Newer compatible official declaration' if newer else 'Current or undated Yahoo estimate retained; no demonstrated superseding event'
                decision('effective_annual_div_per_share',old,annual,support,reason,apply,original_date=max((y.effective_date for y in compatible),default=''))
            record=audit[-1];record['dividend_event']=events
            record['verification_status']=events['verification_status']
            record['effective_date']=events['status_effective_date'] if record['applied'] else record['original_effective_date']
            if events['status']=='Stale / unresolved':
                record['source_freshness']='Expired verification; last confirmed suspension barrier, current status unresolved'
                if record['applied']:record['effective_source']='Last confirmed suspension safeguard (current status unresolved)'
            if events['calculation_guard'] is not None and record['applied']:record['effective_source']='Unresolved recurring income safeguard; amount unknown'
            # Percent change requires a comparable current-share basis. A reviewed
            # split factor denotes new shares per old share; it never edits holdings.
            comparison_old=Decimal(str(old)) if old is not None else None
            if f and f.split_factor and comparison_old is not None:comparison_old/=decimal_value(f.split_factor)
            record['comparable_change_percent']=str((Decimal(str(annual))/comparison_old-1)*100) if annual is not None and comparison_old and (compatible or authoritative) else None
            if compatible and annual is not None and events['status'] in ('Active','Increased','Reduced') and comparison_old is not None:
                events['status']='Increased' if Decimal(str(annual))>comparison_old else 'Reduced' if Decimal(str(annual))<comparison_old else 'Active'
        for metric,field in (('sector','sector'),('asset_class','asset_type')):
            claims=[f for f in own if f.metric==metric]
            if not claims:continue
            latest=max(f.effective_date for f in claims);claims=[f for f in claims if f.effective_date==latest]
            values={f.value for f in claims};old=row.get(field)
            value=next(iter(values)) if len(values)==1 else None
            if field=='asset_type':value={'stock':'Stock','reit':'REIT','equity_etf':'ETF','option_income_etf':'ETF','bond_fund':'Bond Fund'}.get(value)
            decision(field,old,value,claims,'Verified missing classification' if str(old or '').lower() in MISSING else 'Existing classification retained',len(values)==1 and value is not None and str(old or '').lower() in MISSING)
        sectors=[f for f in own if f.metric=='sector_weight']
        if sectors and not weights.get(ticker):
            latest=max(f.effective_date for f in sectors);selected=[f for f in sectors if f.effective_date==latest]
            if len({f.source_url for f in selected})==1 and len({f.subject_id for f in selected})==len(selected) and sum((decimal_value(f.value) for f in selected),Decimal(0))<=1:
                if enabled:weights[ticker]={f.subject_id:float(f.value) for f in selected}
                decision('fund_sector_weights',None,{f.subject_id:f.value for f in selected},selected,'Missing fund weights supplemented; residual remains unresolved',False)
                audit[-1].update(applied=enabled,category='A' if enabled else 'C',
                    effective_value={f.subject_id:f.value for f in selected} if enabled else None,
                    effective_source='Verified official issuer' if enabled else 'Existing calculation',
                    effective_date=latest if enabled else '')
    return SourceResolution(json.dumps(rows,allow_nan=False,default=str),json.dumps(audit,allow_nan=False),json.dumps(weights,allow_nan=False))
