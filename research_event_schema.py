"""Explicit issuer event semantics shared by ingestion and read-time validation.

These are controlled adapter fields, never extracted from model commentary.
Unlinked payment actions and unspecified program scope cannot authorize changes.
"""
from datetime import date
import re

EVENT_TYPES={'','declaration','increase','reduction','suspension','cancellation','reinstatement','resumption','frequency_change','explicit_zero','special','one_time','correction','withdrawal'}


def validate_event_fields(record):
    """Keep older evidence readable while requiring explicit linked new actions."""
    get=record.get if isinstance(record,dict) else lambda k,default='':getattr(record,k,default)
    kind=get('event_type','');scope=get('event_scope','')
    if kind not in EVENT_TYPES or scope not in ('','recurring_program','payment'):raise ValueError('Unsupported financial event type/scope')
    for key in ('event_id','supersedes_event_id'):
        value=get(key,'')
        if value and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9:._/\-]{0,127}',value):raise ValueError('Invalid event reference')
    if get('announcement_date',''):date.fromisoformat(get('announcement_date'))
    if kind in ('cancellation','withdrawal','correction') or get('value') in ('canceled','withdrawn'):
        if scope!='payment' or not get('supersedes_event_id',''):raise ValueError('Payment action requires an explicit declaration reference')
    if kind=='suspension' and scope not in ('','recurring_program'):raise ValueError('Suspension must apply to recurring program')
    if kind in ('special','one_time') and get('distribution_kind')!='special':raise ValueError('Nonrecurring event requires a matching special distribution convention')


def permits_future_effective(record):
    """Future announced program changes are known facts, not current status."""
    get=record.get if isinstance(record,dict) else lambda k,default='':getattr(record,k,default)
    return get('metric')=='distribution_status' or get('event_scope','')=='recurring_program'
