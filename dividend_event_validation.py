"""Independent chronological constraints for actual published dividend choices.

This module never calls the production event state machine or payment ledger.
It reconstructs barriers, linked revisions, annualization and ledger invariants
from original source facts, including events omitted from a forged source audit.
"""
from datetime import datetime
from dataclasses import replace
from decimal import Decimal
from research_evidence import Evidence,current_evidence,decimal_value


def validate_dividend_choices(original,effective,audit,research,bindings,now,as_of,check):
    """Fail publication if a selected amount violates independently found events."""
    from financial_source_resolution import official_binding_matches
    day=as_of.isoformat();groups={}
    for raw in research.get('facts',[]):
        try:f=Evidence(**raw)
        except (TypeError,ValueError):continue
        if not official_binding_matches(f,bindings or {}):continue
        if not f.effective_date or any(v>day for v in (f.publication_date,f.declaration_date,f.announcement_date) if v):continue
        if not f.publication_date and datetime.fromisoformat(f.retrieved_at).date()>as_of:continue
        current=current_evidence(f,now)
        valid=current.status=='Verified'
        if current.status=='Stale' and (f.status=='Verified' or f.status=='Stale' and f.event_verified_at==f.retrieved_at) and f.metric=='distribution_status' and f.value=='suspended':
            valid=current_evidence(replace(f,status='Verified'),datetime.fromisoformat(f.retrieved_at)).status=='Verified'
        if valid:groups.setdefault(f.ticker,[]).append(f)
    inputs={r['ticker']:r for r in original.inputs};outputs={r['ticker']:r for r in effective.inputs}
    for d in audit['decisions']:
        if d['field']!='effective_annual_div_per_share':continue
        ticker=d['ticker'];facts=groups.get(ticker,[]);summary=d.get('dividend_event',{})
        if not facts:continue
        by_id={f.evidence_id:f for f in facts}
        same=lambda a,b:(a.instrument_id,a.share_class,a.currency)==(b.instrument_id,b.share_class,b.currency)
        date_of=lambda f:max(f.publication_date,f.declaration_date,f.announcement_date)
        programs=[f for f in facts if f.metric=='distribution_status' and f.event_scope!='payment' and f.effective_date<=day and f.value in ('active','reinstated','resumed','suspended','unknown')]
        latest=max((f.effective_date for f in programs),default='')
        recent=[f for f in programs if f.effective_date==latest]
        conflict=len({('active' if f.value in ('active','reinstated','resumed') else f.value) for f in recent})>1
        declarations=[f for f in facts if f.metric in ('dividend_per_share','distribution_per_share') and f.measurement=='declared' and f.security_type in ('stock','reit') and f.distribution_kind in ('ordinary','reit_distribution') and f.declaration_date and f.effective_date<=day and f.event_type not in ('special','one_time','withdrawal','cancellation') and current_evidence(f,now).status=='Verified']
        actions=[f for f in facts if f.effective_date<=day and (f.event_type in ('cancellation','withdrawal','correction') or (f.metric=='distribution_status' and f.value in ('canceled','withdrawn')))]
        removed=set()
        for a in actions:
            targets=[f for f in facts if (f.event_id or f.subject_id or f.evidence_id)==a.supersedes_event_id and same(a,f) and (a.distribution_kind=='not_applicable' or a.distribution_kind==f.distribution_kind) and (not a.payment_date or a.payment_date==f.payment_date) and date_of(a)>=date_of(f)]
            if a.event_type!='correction' and any(f.measurement in ('paid','historical') for f in targets):continue
            removed.update(f.evidence_id for f in targets)
            removed.update(p.evidence_id for p in actions if p.supersedes_event_id==a.supersedes_event_id and same(p,a) and date_of(p)<date_of(a))
        declarations=[f for f in declarations if f.evidence_id not in removed]
        barriers=[s for s in recent if s.value=='suspended']
        new_after=[f for f in declarations if barriers and all(same(f,s) and f.effective_date>s.effective_date and date_of(f)>date_of(s) for s in barriers)]
        manual=inputs[ticker].get('annual_div_per_share') if inputs[ticker].get('dividend_mode') != 'automatic' else None
        if barriers and not new_after and not conflict:
            check(ticker+':suspension_precedence',manual is not None or Decimal(str(outputs[ticker].get('effective_annual_div_per_share')))==0)
            check(ticker+':suspension_status',summary.get('status') in ('Suspended','Stale / unresolved') or summary.get('status')=='Conflicting evidence' and summary.get('calculation_guard')=='0')
            check(ticker+':suspension_evidence',bool(set(s.evidence_id for s in barriers)&set(summary.get('selected_evidence_ids',[]))))
        if conflict:
            # A conflict cannot create a new amount, but it also cannot undo an
            # independently confirmed earlier suspension without valid resumption.
            earlier=[s for s in programs if s.effective_date<latest]
            certain=[]
            for day_key in {s.effective_date for s in earlier}:
                part=[s for s in earlier if s.effective_date==day_key]
                if len({('active' if s.value in ('active','reinstated','resumed') else s.value) for s in part})==1:certain.extend(part)
            previous=max((s.effective_date for s in certain if s.value=='suspended'),default='')
            later=[f for f in declarations if f.effective_date>previous]
            newest=max((f.effective_date for f in later),default='');later=[f for f in later if f.effective_date==newest]
            confirmed=bool(later) and len({(f.value,f.adjustment) for f in later})==1 and all({g.value for g in facts if g.metric=='dividend_frequency' and same(g,f) and (g.effective_date,g.distribution_kind,g.adjustment)==(f.effective_date,f.distribution_kind,f.adjustment)} in ({'monthly'},{'quarterly'},{'semiannual'},{'annual'}) for f in later)
            guarded=bool(previous) and not confirmed
            check(ticker+':status_conflict_not_applied',not d['applied'] or guarded and Decimal(str(d['effective_value']))==0 and summary.get('calculation_guard')=='0')
        for payment in summary.get('pending_payments',[]):
            records=[by_id[payment['evidence_id']]] if payment['evidence_id'] in by_id else []
            check(ticker+':pending_not_canceled',bool(records) and records[0].evidence_id not in removed and records[0].measurement=='declared' and records[0].payment_date>day)
        for payment in summary.get('historical_paid',[]):
            records=[by_id[payment['evidence_id']]] if payment['evidence_id'] in by_id else []
            check(ticker+':received_not_inferred',bool(records) and records[0].measurement in ('paid','historical') and records[0].payment_date<=day and records[0].evidence_id not in removed)
        if not d['applied'] or summary.get('event_type') in ('suspension','unresolved_after_suspension'):continue
        selected=[f for f in declarations if f.evidence_id in d['evidence_ids']]
        check(ticker+':selected_not_withdrawn',bool(selected))
        for chosen in selected:
            newer=[f for f in declarations if same(f,chosen) and f.effective_date>chosen.effective_date]
            check(ticker+':no_obsolete_declaration',not newer)
            same_day=[f for f in declarations if same(f,chosen) and f.effective_date==chosen.effective_date]
            check(ticker+':declaration_conflict',len({(f.value,f.adjustment,f.distribution_kind) for f in same_day})==1)
            suspensions=[s for s in programs if s.value=='suspended' and same(s,chosen)]
            check(ticker+':no_later_suspension',all(chosen.effective_date>s.effective_date and date_of(chosen)>date_of(s) for s in suspensions))
            if suspensions:
                active=[s for s in recent if s.value in ('active','reinstated','resumed')]
                check(ticker+':reinstatement_amount',all(chosen.effective_date>=s.effective_date for s in active))
            canceled_dates={f.effective_date for f in facts if f.evidence_id in removed and same(f,chosen)}
            active_dates={f.effective_date for f in declarations if same(f,chosen)}
            newer_freq=[f for f in facts if f.metric=='dividend_frequency' and same(f,chosen) and chosen.effective_date<f.effective_date<=day and not (f.event_type!='frequency_change' and f.effective_date in canceled_dates-active_dates)]
            check(ticker+':no_obsolete_frequency',not newer_freq)
        # The published per-holding summary is also a calculated output, not prose.
        money=summary.get('income_change')
        if money:
            left=next((r for r in original.payload['holdings'] if r['ticker']==ticker),{})
            right=next((r for r in effective.payload['holdings'] if r['ticker']==ticker),{})
            if left.get('annual_income',0) is None or right.get('annual_income',0) is None:
                check(ticker+':income_summary',money['difference'] is None)
            else:
                check(ticker+':income_summary',money['difference'] is not None and abs(Decimal(str(money['difference']))-(Decimal(str(right.get('annual_income',0)))-Decimal(str(left.get('annual_income',0)))))<Decimal('.000001'))
            check(ticker+':income_summary_values',money['original']==left.get('annual_income',0) and money['effective']==right.get('annual_income',0))
        percent=d.get('comparable_change_percent')
        if percent is not None and d['original_value']:
            prior=Decimal(str(d['original_value']))
            if selected and selected[0].split_factor:prior/=decimal_value(selected[0].split_factor)
            expected=(Decimal(str(d['research_value']))/prior-1)*100
            check(ticker+':comparable_percent',abs(Decimal(percent)-expected)<Decimal('.000001'))
