"""Local deterministic recurring-program state machine and payment ledger.

The 5B.2 defect selected a declaration in isolation. Here every authenticated
event participates before an amount can be selected. Payment dates never order
program decisions, and a payment never transitions a suspended program to active.
"""
from dataclasses import replace
from datetime import date,datetime
from decimal import Decimal
from research_evidence import current_evidence,decimal_value,utc_now

FACTORS={'monthly':12,'quarterly':4,'semiannual':2,'annual':1}
AMOUNTS={'dividend_per_share','distribution_per_share'}


def identity(f):
    """Status scope includes exact instrument, class and currency, never ticker alone."""
    return f.ticker,f.instrument_id,f.share_class,f.currency


def decision_date(f):
    """Financial decision time; neither retrieval nor scheduled cash settlement."""
    return max(f.announcement_date,f.publication_date,f.declaration_date)


def event_key(f):
    return f.event_id or f.subject_id or f.evidence_id


def known_event(f,as_of):
    """Announced future actions stay visible without taking effect early."""
    if not f.effective_date or any(v>as_of for v in (f.publication_date,f.announcement_date,f.declaration_date) if v):return False
    if not f.publication_date and datetime.fromisoformat(f.retrieved_at).date().isoformat()>as_of:return False
    return True


def payment_ledger(facts,as_of):
    """Match explicit corrections/cancellations; never infer receipt from a date.

    Same identity/distribution and explicit target IDs are mandatory. A single
    canceled declaration cannot suspend the whole program. Corrections replace
    their target once and preserve the original evidence in the captured bundle.
    """
    amounts=[f for f in facts if f.metric in AMOUNTS and f.effective_date<=as_of]
    actions=[f for f in facts if f.effective_date<=as_of and (f.event_type in ('cancellation','withdrawal','correction') or (f.metric=='distribution_status' and f.value in ('canceled','withdrawn')))]
    removed=set();conflicts=[]
    for action in actions:
        targets=[f for f in amounts if event_key(f)==action.supersedes_event_id and identity(f)==identity(action) and
            (action.distribution_kind=='not_applicable' or action.distribution_kind==f.distribution_kind) and
            (not action.payment_date or action.payment_date==f.payment_date) and decision_date(action)>=decision_date(f)]
        if not targets:conflicts.append(action.evidence_id);continue
        if action.event_type!='correction' and any(f.measurement in ('paid','historical') for f in targets):
            conflicts.append(action.evidence_id);continue # Receipt and cancellation disagree; do not erase confirmed history.
        # Contradictory revisions on the same target/date cannot pick an arbitrary amount.
        peers=[a for a in actions if a.supersedes_event_id==action.supersedes_event_id and identity(a)==identity(action) and decision_date(a)==decision_date(action)]
        if len({(a.event_type,a.value) for a in peers})>1:conflicts.extend(a.evidence_id for a in peers);continue
        removed.update(f.evidence_id for f in targets)
        removed.update(a.evidence_id for a in actions if a.supersedes_event_id==action.supersedes_event_id and identity(a)==identity(action) and decision_date(a)<decision_date(action))
    selected=[f for f in amounts if f.evidence_id not in removed and f.event_type not in ('cancellation','withdrawal')]
    # Repeated source records cannot duplicate the same payment; contradictory
    # component amounts are withheld, rather than summed or last-write-wins.
    groups={}
    for f in selected:
        key=(*identity(f),event_key(f),f.measurement,f.payment_date,f.distribution_kind)
        groups.setdefault(key,[]).append(f)
    unique=[]
    for group in groups.values():
        if len({(f.value,f.adjustment) for f in group})>1:conflicts.extend(f.evidence_id for f in group)
        else:unique.append(min(group,key=lambda f:f.evidence_id))
    def record(f):
        return dict(event_id=event_key(f),evidence_id=f.evidence_id,amount_per_share=f.value,payment_date=f.payment_date,
            distribution_kind=f.distribution_kind,event_type=f.event_type,measurement=f.measurement,source_organization=f.source_organization)
    pending=[record(f) for f in unique if f.measurement=='declared' and f.payment_date and f.payment_date>as_of]
    received=[record(f) for f in unique if f.measurement in ('paid','historical') and f.payment_date and f.payment_date<=as_of]
    outstanding=[record(f) for f in unique if f.measurement=='declared' and f.payment_date and f.payment_date<=as_of]
    return unique,dict(pending_payments=sorted(pending,key=lambda r:(r['payment_date'],r['event_id'])),
        historical_paid=sorted(received,key=lambda r:(r['payment_date'],r['event_id'])),
        payment_receipt_unconfirmed=sorted(outstanding,key=lambda r:(r['payment_date'],r['event_id'])),
        canceled_evidence_ids=sorted(removed),payment_conflicts=sorted(set(conflicts)))


def resolve_dividend_events(facts,*,now=None,as_of=None):
    """Resolve one bound security's program without knowing personal ownership.

    The caller authenticates reviewed source bindings. Expired originally verified
    suspension occurrences remain a conservative unresolved-status barrier; they
    are never relabeled current Verified or silently treated as reinstatement.
    """
    now=now or utc_now();day=(as_of or now.date()).isoformat();current=[];stale=[]
    for original in facts:
        if original.source_type!='issuer' or original.source_tier!=1:continue
        if not known_event(original,day):continue
        f=current_evidence(original,now)
        if f.status=='Verified':current.append(f)
        elif f.status=='Stale' and (original.status=='Verified' or original.status=='Stale' and original.event_verified_at==original.retrieved_at) and original.metric=='distribution_status' and original.value=='suspended':
            at_capture=current_evidence(replace(original,status='Verified'),datetime.fromisoformat(original.retrieved_at))
            if at_capture.status=='Verified':stale.append(f)
    current.sort(key=lambda f:(f.effective_date,decision_date(f),f.evidence_id))
    amounts,ledger=payment_ledger(current,day)
    canceled_dates={(identity(f),f.effective_date) for f in current if f.evidence_id in ledger['canceled_evidence_ids']}
    live_dates={(identity(f),f.effective_date) for f in amounts if f.measurement=='declared'}
    # Cadence tied only to a withdrawn payment cannot masquerade as a newer
    # standalone program-frequency change. Explicit frequency actions survive.
    current=[f for f in current if not (f.metric=='dividend_frequency' and f.event_type!='frequency_change' and (identity(f),f.effective_date) in canceled_dates-live_dates)]
    result=dict(status='Insufficient evidence',recurring_annual=None,calculation_guard=None,selected_evidence_ids=[],latest_declaration=None,
        status_effective_date='',event_type='',verification_status='Insufficient evidence',explanation='No eligible recurring declaration',
        future_events=[],limitations=[],**ledger)
    # Keep the last verified declaration visible even when it is inactive after
    # suspension. This audit field cannot authorize current recurring income.
    observed_declarations=[f for f in amounts if f.measurement=='declared' and f.effective_date<=day and f.declaration_date]
    latest_observed=max((f.effective_date for f in observed_declarations),default='')
    observed_declarations=[f for f in observed_declarations if f.effective_date==latest_observed]
    unique_observed={(f.value,f.distribution_kind,f.adjustment) for f in observed_declarations}
    result['latest_verified_declaration']=min(observed_declarations,key=lambda f:f.evidence_id).to_dict() if len(unique_observed)==1 else None
    future=[f for f in current if f.effective_date>day]
    result['future_events']=[dict(event=f.event_type or f.value,effective_date=f.effective_date,announcement_date=decision_date(f),evidence_id=f.evidence_id) for f in future]
    programs=[f for f in current+stale if f.metric=='distribution_status' and f.value in ('suspended','active','reinstated','resumed','unknown') and f.effective_date<=day and f.event_scope!='payment']
    def conflict(reason,refs):
        """Unresolved new information cannot itself reinstate a confirmed suspension.

        Preserve a prior uncontested suspension only if no later recurring
        declaration established resumption. The conflicting facts remain visible;
        the guard is not a newly verified financial status or amount.
        """
        result.update(status='Conflicting evidence',verification_status='Conflicting',selected_evidence_ids=sorted(set(refs)),explanation=reason)
        certain=[]
        for day_key in {s.effective_date for s in programs}:
            group=[s for s in programs if s.effective_date==day_key]
            if len({('active' if s.value in ('active','reinstated','resumed') else s.value) for s in group})==1:certain.extend(group)
        last_certain=max((s.effective_date for s in certain if s.value=='suspended'),default='')
        suspended=[s for s in certain if s.effective_date==last_certain and s.value=='suspended']
        resumed_amounts=[f for f in amounts if f.measurement=='declared' and f.security_type in ('stock','reit') and f.distribution_kind in ('ordinary','reit_distribution') and f.event_type not in ('special','one_time') and suspended and f.effective_date>last_certain and decision_date(f)>max(decision_date(s) for s in suspended)]
        newest=max((f.effective_date for f in resumed_amounts),default='')
        resumed_amounts=[f for f in resumed_amounts if f.effective_date==newest]
        resumed=bool(resumed_amounts) and len({(f.value,f.adjustment) for f in resumed_amounts})==1 and all({g.value for g in current if g.metric=='dividend_frequency' and identity(g)==identity(f) and (g.effective_date,g.distribution_kind,g.adjustment)==(f.effective_date,f.distribution_kind,f.adjustment)} in ({'monthly'},{'quarterly'},{'semiannual'},{'annual'}) for f in resumed_amounts)
        if suspended and not resumed:
            result.update(calculation_guard='0',event_type='unresolved_after_suspension',status_effective_date=last_certain,
                selected_evidence_ids=sorted(set(refs)|{s.evidence_id for s in suspended}),explanation=reason+'; last confirmed suspension barrier retained, current status unresolved')
        return result
    if len({identity(f) for f in current+stale})>1:
        result.update(status='Conflicting evidence',selected_evidence_ids=sorted(f.evidence_id for f in current+stale),explanation='Incompatible instrument/share class/currency events');return result
    last=max((f.effective_date for f in programs),default='')
    states=[f for f in programs if f.effective_date==last]
    if len({('active' if f.value in ('active','reinstated','resumed') else f.value) for f in states})>1:
        return conflict('Same-effective-date program statuses conflict',[f.evidence_id for f in states])
    state=min(states,key=lambda f:f.evidence_id) if states else None
    declarations=[f for f in amounts if f.measurement=='declared' and f.distribution_kind in ('ordinary','reit_distribution') and f.security_type in ('stock','reit') and f.declaration_date and f.effective_date<=day and f.event_type not in ('special','one_time')]
    # A new unambiguous recurring declaration may resume a program, but an old
    # payment settling after suspension cannot: only the decision chronology counts.
    if state and state.value=='suspended':declarations=[f for f in declarations if f.effective_date>state.effective_date and decision_date(f)>decision_date(state)]
    elif state and state.value in ('active','reinstated','resumed'):
        prior_suspensions=[f for f in programs if f.value=='suspended' and f.effective_date<state.effective_date]
        if prior_suspensions:declarations=[f for f in declarations if f.effective_date>=state.effective_date and decision_date(f)>=decision_date(state)]
    elif state and state.value=='unknown':declarations=[]
    if ledger['payment_conflicts']:
        return conflict('Unmatched or contradictory payment correction/cancellation',ledger['payment_conflicts'])
    if not declarations:
        if state and state.value=='suspended':
            stale_state=state.status=='Stale'
            result.update(status='Stale / unresolved' if stale_state else 'Suspended',recurring_annual='0',selected_evidence_ids=sorted(f.evidence_id for f in states),
                status_effective_date=state.effective_date,event_type='suspension',verification_status='Stale' if stale_state else 'Verified',
                explanation='Last confirmed suspension retained as a conservative barrier; current status requires review' if stale_state else 'Effective verified suspension supersedes older recurring declarations')
        elif state:
            result.update(status='Unknown' if state.value=='unknown' else 'Reinstated — amount unknown',selected_evidence_ids=[state.evidence_id],status_effective_date=state.effective_date,
                explanation='Program status does not establish a current amount; pre-suspension amount is not restored')
            prior=[s for s in programs if s.value=='suspended' and s.effective_date<state.effective_date]
            if prior:
                # Unknown recurring income is not estimated at the old positive
                # amount. Zero is an explicitly labeled calculation placeholder,
                # not a newly verified zero-dividend claim or reinstated amount.
                result.update(calculation_guard='0',event_type='unresolved_after_suspension',selected_evidence_ids=sorted({s.evidence_id for s in prior+states}))
        if future:result['limitations'].append('Announced future change is not yet effective')
        return result
    latest=max(f.effective_date for f in declarations)
    chosen=[f for f in declarations if f.effective_date==latest]
    if len({(f.value,f.adjustment,f.distribution_kind) for f in chosen})!=1:
        return conflict('Latest declarations conflict',[f.evidence_id for f in chosen])
    f=chosen[0];frequencies=[g for g in current if g.metric=='dividend_frequency' and identity(g)==identity(f) and (g.effective_date,g.adjustment,g.distribution_kind)==(f.effective_date,f.adjustment,f.distribution_kind) and g.effective_date<=day]
    # A subsequent frequency change without a matching amount invalidates older
    # annualization; never combine a new amount with obsolete cadence evidence.
    newer_frequency=any(g.metric=='dividend_frequency' and g.effective_date<=day and g.effective_date>f.effective_date for g in current)
    values={g.value for g in frequencies};factor=FACTORS.get(next(iter(values))) if len(values)==1 else None
    if not factor or newer_frequency:
        result.update(status='Insufficient evidence',selected_evidence_ids=sorted(f.evidence_id for f in chosen+frequencies),explanation='Amount and current frequency do not share an effective period');return result
    if f.adjustment not in ('unadjusted','split_adjusted'):return result
    annual=decimal_value(f.value)*factor
    status='Reinstated' if any(s.value=='suspended' and s.effective_date<f.effective_date for s in programs) else 'Active'
    if f.event_type in ('increase','reduction'):status='Increased' if f.event_type=='increase' else 'Reduced'
    result.update(status=status,recurring_annual=str(annual),selected_evidence_ids=sorted({g.evidence_id for g in chosen+frequencies+states}),
        latest_declaration=f.to_dict(),status_effective_date=f.effective_date,event_type=f.event_type or ('explicit_zero' if annual==0 else 'declaration'),
        verification_status='Verified',explanation='Latest compatible recurring declaration after all applicable financial events')
    return result
