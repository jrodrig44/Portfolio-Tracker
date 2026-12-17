"""Point-in-time public availability, separate from current cache eligibility."""
from datetime import date,datetime
from research_evidence import current_evidence,utc_now


def known_as_of(fact,as_of,now=None):
    """Never turn a later retrieval/effective date into earlier knowledge.

    For historical assessments an explicit publication date, or an actual
    earlier captured retrieval, is required. A future payment can be known via
    an already published declaration; income consumers still gate payment dates.
    Current unknown-publication issuer disclosures retain their current-only use.
    """
    now=now or utc_now()
    if isinstance(as_of,str):as_of=date.fromisoformat(as_of)
    if as_of>now.date():return False
    try:
        if any(date.fromisoformat(v)>as_of for v in (fact.effective_date,fact.declaration_date,fact.publication_date) if v):return False
        if as_of<now.date() and not fact.publication_date and datetime.fromisoformat(fact.retrieved_at).date()>as_of:return False
        if fact.metric in ('issuer_revenue','issuer_net_income','operating_cash_flow','ffo','affo','holding_weight','sector_weight','geographic_weight') and date.fromisoformat(fact.period_end)>as_of:return False
        return True
    except (TypeError,ValueError):return False


def available_facts(facts,as_of=None,now=None):
    """Detached eligible view; originals and historical audit bytes are immutable."""
    now=now or utc_now();as_of=as_of or now.date()
    return [f for f in (current_evidence(f,now) for f in facts) if f.status=='Verified' and known_as_of(f,as_of,now)]
