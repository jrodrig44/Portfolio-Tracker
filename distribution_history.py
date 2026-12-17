"""Research-only payment normalization and conservative historical arithmetic.

No portfolio calculator imports this module. Observed sums are never advertised
as complete income unless an independently reviewed schedule covers the window.
"""
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from decimal import Decimal, localcontext
from collections import defaultdict
from research_evidence import current_evidence, decimal_value, utc_now, annualize_declaration

CLASSIFICATIONS={'ordinary':'ordinary_dividend','special':'special_dividend',
    'capital_gain':'capital_gain_distribution','return_of_capital':'return_of_capital_distribution',
    'reit_distribution':'reit_distribution','variable_distribution':'fund_distribution',
    'unspecified':'unknown'}
NONRECURRING={'special_dividend','one_time_distribution','capital_gain_distribution','return_of_capital_distribution','unknown'}


@dataclass(frozen=True)
class Payment:
    security_id: str
    ticker: str
    share_class: str
    amount: str
    currency: str
    classification: str
    declaration_date: str
    ex_dividend_date: str
    record_date: str
    payment_date: str
    adjustment: str
    split_factor: str
    source_organization: str
    source_url: str
    effective_date: str
    retrieved_at: str
    evidence_id: str
    verification_status: str
    event_id: str
    original_value: str
    measurement: str = 'historical'


def normalize_payments(evidence,now=None):
    """Revalidate before use and retain event components, not date-only keys.

    Exact cross-source corroborations are counted once. Differing amounts for
    the same event remain conflicts. Distinct issuer event IDs can represent two
    legitimate payments on the same date; ambiguous cross-source IDs are withheld.
    """
    now=now or utc_now();payments=[];seen={};conflicts=[]
    for fact in evidence:
        fact=current_evidence(fact,now)
        if fact.status!='Verified' or fact.metric not in ('dividend_per_share','distribution_per_share','return_of_capital') or not fact.payment_date:continue
        if fact.distribution_kind not in CLASSIFICATIONS:continue
        if not fact.subject_id:continue # No authenticated component/event identity.
        p=Payment(fact.instrument_id,fact.ticker,fact.share_class,fact.value,fact.currency,
            ('bond_fund_distribution' if fact.security_type=='bond_fund' else 'etf_distribution' if fact.security_type in ('equity_etf','option_income_etf') else CLASSIFICATIONS[fact.distribution_kind]) if fact.distribution_kind=='variable_distribution' else CLASSIFICATIONS[fact.distribution_kind],fact.declaration_date,fact.ex_dividend_date,
            fact.record_date,fact.payment_date,fact.adjustment,fact.split_factor,
            fact.source_organization,fact.source_url,fact.effective_date,fact.retrieved_at,
            fact.evidence_id,fact.status,fact.subject_id,fact.original_value,fact.measurement)
        if fact.event_type=='one_time':
            from dataclasses import replace
            p=replace(p,classification='one_time_distribution')
        key=(p.security_id,p.share_class,p.currency,p.payment_date,p.classification,p.event_id,p.adjustment)
        if key in seen:
            old=seen[key]
            if decimal_value(old.amount)!=decimal_value(p.amount):conflicts.append([old.evidence_id,p.evidence_id])
            continue
        seen[key]=p;payments.append(p)
    # Different sources with unlinked same-day components cannot be safely added.
    slots=defaultdict(list)
    for p in payments:slots[(p.security_id,p.share_class,p.currency,p.payment_date,p.classification)].append(p)
    for group in slots.values():
        if len({p.source_url for p in group})>1 and len({p.event_id for p in group})>1:
            conflicts.append([p.evidence_id for p in group])
    rejected={x for pair in conflicts for x in pair}
    return dict(payments=[p for p in payments if p.evidence_id not in rejected],conflicts=conflicts,
        limitation='Unknown tax treatment is retained; missing history never establishes suspension.')


def _anniversary(day,years=1):
    try:return day.replace(year=day.year-years)
    except ValueError:return day.replace(year=day.year-years,day=28)


def summarize_history(evidence,*,as_of=None,now=None,schedule=None,split_reviewed=False):
    """Payment-date windows (start exclusive, end inclusive), Decimal precision.

    schedule is an independently verified complete set of expected payment dates,
    plus coverage_start/end. Without it only observed sums are produced. Split
    review is required even when a dataset happens to use unadjusted values.
    """
    now=now or utc_now();as_of=as_of or now.date()
    if as_of>now.date():raise ValueError('Future income aggregation is unsupported')
    evidence=list(evidence);original_events=list(evidence)
    from research_temporal import available_facts
    # Apply before every derived consumer: declarations, frequency, suspension,
    # growth, received income and annualization must share one knowledge cutoff.
    evidence=available_facts(evidence,as_of,now)
    from dividend_event_resolution import payment_ledger,resolve_dividend_events
    # Explicit linked cancellations/corrections affect the payment ledger, not
    # the entire recurring program. Mere settlement dates never prove receipt.
    retained,_=payment_ledger(evidence,as_of.isoformat())
    retained_ids={f.evidence_id for f in retained}
    evidence=[f for f in evidence if f.metric not in ('dividend_per_share','distribution_per_share') or f.evidence_id in retained_ids]
    normalized=normalize_payments(evidence,now);payments=normalized['payments']
    statuses=[current_evidence(f,now) for f in evidence if f.metric=='distribution_status']
    groups=defaultdict(list)
    for p in payments:groups[(p.ticker,p.security_id,p.share_class,p.currency,p.adjustment)].append(p)
    summaries=[]
    with localcontext() as ctx:
        ctx.prec=50
        for identity,rows in groups.items():
            paid=sorted((p for p in rows if p.measurement in ('historical','paid') and date.fromisoformat(p.payment_date)<=as_of),key=lambda p:(p.payment_date,p.event_id))
            def window(start,end):
                selected=[p for p in paid if start<date.fromisoformat(p.payment_date)<=end]
                expected=set((schedule or {}).get('payment_dates',[]))
                disclosed={p.payment_date for p in selected if p.classification not in NONRECURRING}
                wanted={d for d in expected if start<date.fromisoformat(d)<=end}
                complete=bool(schedule and schedule.get('security_id')==identity[1] and schedule.get('currency')==identity[3] and schedule.get('evidence_ids') and split_reviewed and
                    date.fromisoformat(schedule['coverage_start'])<=start+timedelta(days=1) and
                    date.fromisoformat(schedule['coverage_end'])>=end and wanted and disclosed==wanted and not normalized['conflicts'])
                compatible=all(p.adjustment=='split_adjusted' or p.split_factor for p in selected)
                def amount(p):
                    value=decimal_value(p.amount)
                    return value if p.adjustment=='split_adjusted' else value/decimal_value(p.split_factor) if p.split_factor else value
                total=sum((amount(p) for p in selected),Decimal(0))
                totals={kind:str(sum((amount(p) for p in selected if p.classification==kind),Decimal(0))) for kind in {p.classification for p in selected}}
                return dict(start_exclusive=start.isoformat(),end_inclusive=end.isoformat(),observed_total=str(total),
                    complete_total=str(total) if complete and compatible else None,complete=complete and compatible,
                    regular_total=str(sum((amount(p) for p in selected if p.classification not in NONRECURRING),Decimal(0))) if complete and compatible else None,
                    payment_count=len(selected),classification_totals=totals)
            ttm=window(_anniversary(as_of),as_of);previous=window(_anniversary(as_of,2),_anniversary(as_of))
            annual={str(y):window(date(y-1,12,31),date(y,12,31)) for y in sorted({date.fromisoformat(p.payment_date).year for p in paid}) if y<as_of.year}
            growth={}
            last=as_of.year-1
            for years in (1,3,5):
                series=[annual.get(str(y),{}) for y in range(last-years,last+1)]
                if not all(x.get('complete') for x in series):growth[str(years)]=None;continue
                a=decimal_value(series[0]['regular_total']);b=decimal_value(series[-1]['regular_total'])
                growth[str(years)]=str(((b/a)**(Decimal(1)/years)-1)*100) if a>0 and b>0 else None
            ordinary=[decimal_value(p.amount) for p in paid if p.classification not in NONRECURRING]
            change=None
            if split_reviewed and len(ordinary)>1 and len({p.adjustment for p in paid})==1 and all(p.adjustment=='split_adjusted' for p in paid):
                change='increase' if ordinary[-1]>ordinary[-2] else 'reduction' if ordinary[-1]<ordinary[-2] else 'unchanged'
            dates=sorted({date.fromisoformat(p.payment_date) for p in paid if p.classification not in NONRECURRING})
            gaps=[(b-a).days for a,b in zip(dates,dates[1:])]
            median=sorted(gaps)[len(gaps)//2] if gaps else None
            cadence='monthly' if median and 25<=median<=35 else 'quarterly' if median and 75<=median<=105 else 'annual' if median and 350<=median<=380 else 'irregular' if gaps else 'unknown'
            increases=0
            for year in range(last,min((int(y) for y in annual),default=last),-1):
                a=annual.get(str(year-1),{}).get('regular_total');b=annual.get(str(year),{}).get('regular_total')
                if a is None or b is None or decimal_value(b)<=decimal_value(a):break
                increases+=1
            matching_status=[f for f in statuses if f.status=='Verified' and (f.ticker,f.instrument_id,f.share_class,f.currency)==identity[:4] and date.fromisoformat(f.effective_date)<=as_of]
            latest_status=max(matching_status,key=lambda f:f.effective_date) if matching_status else None
            annualized=None
            declarations=[current_evidence(f,now) for f in evidence if f.metric=='dividend_per_share' and (f.ticker,f.instrument_id,f.share_class,f.currency)==identity[:4]]
            frequencies=[current_evidence(f,now) for f in evidence if f.metric=='dividend_frequency' and (f.ticker,f.instrument_id,f.share_class,f.currency)==identity[:4]]
            eligible=[f for f in declarations if f.status=='Verified' and f.measurement=='declared']
            if eligible:
                latest=max(eligible,key=lambda f:f.declaration_date)
                for frequency in frequencies:
                    try:annualized=annualize_declaration(latest,frequency,latest.security_type,now);break
                    except ValueError:continue
            event_view=resolve_dividend_events([f for f in original_events if (f.ticker,f.instrument_id,f.share_class,f.currency)==identity[:4]],now=now,as_of=as_of)
            annualized=dict(metric='annual_dividend_per_share',value=event_view['recurring_annual'],measurement='forward_annualized',evidence_ids=event_view['selected_evidence_ids'],limitation=event_view['explanation']) if event_view['recurring_annual'] is not None else None
            summaries.append(dict(ticker=identity[0],security_id=identity[1],share_class=identity[2],currency=identity[3],dividend_event=event_view,
                adjustment=identity[4],date_basis='payment_date',latest_paid=asdict(paid[-1]) if paid else None,
                latest_declared=asdict(max((p for p in rows if p.declaration_date),key=lambda p:p.declaration_date)) if any(p.declaration_date for p in rows) else None,
                trailing_twelve_month=ttm,previous_twelve_month=previous,annual=annual,growth_percent=growth,
                observed_frequency=cadence,latest_regular_change=change,suspension='verified_suspension' if latest_status and latest_status.value=='suspended' else 'not_established',
                suspension_evidence_id=latest_status.evidence_id if latest_status and latest_status.value=='suspended' else None,
                forward_annualized_estimate=annualized,
                consecutive_complete_annual_increases=increases if any(x.get('complete') for x in annual.values()) else None,
                observed_min=str(min(ordinary)) if ordinary else None,observed_max=str(max(ordinary)) if ordinary else None,
                evidence_count=len(rows),limitation='Observed cadence is not a complete payment schedule; growth excludes incomplete periods. Future income is not guaranteed.'))
    return dict(policy_version='5B.2',summaries=summaries,conflicts=normalized['conflicts'])
