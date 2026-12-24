"""Fund sector eligibility, independent of exposure arithmetic and data fetching.

A retained value is not a new observation. Yahoo's one-hour receipt lifetime
and existing 60-second clock-skew allowance are shared by presentation and
independent validation. Original receipts remain available for owner audit.
"""
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation

TTL_SECONDS=3600
FUTURE_SKEW_SECONDS=60
SECTORS=('Technology','Financial Services','Healthcare','Real Estate','Basic Materials','Industrials','Consumer Cyclical','Consumer Defensive','Communication Services','Energy','Utilities')


def utc_now():
    """The single wall-clock read for fund eligibility; tests substitute it, production never does."""
    return datetime.now(timezone.utc)


def utc_timestamp(value):
    """Require an unambiguous offset; never guess a legacy naive timezone."""
    parsed=value if isinstance(value,datetime) else datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None or parsed.utcoffset() is None: raise ValueError('Timezone required')
    return parsed.astimezone(timezone.utc)


def assessment_time(payload):
    """Use the captured comparison instant, not the wall clock during replay."""
    value=payload.get('fund_exposure_eligibility',{}).get('evaluated_at')
    return utc_timestamp(value) if value else utc_now()


def canonical_sector(label):
    """Share classification aliases without sharing calculated money totals."""
    key=''.join(c for c in str(label).lower() if c.isalnum())
    return next((n for n in SECTORS if ''.join(c for c in n.lower() if c.isalnum())==key),str(label))


def normalize_weights(weights,unit,timestamp,now=None):
    """Validate raw provider inputs; unresolved weight is never redistributed."""
    if unit not in ('fraction','percent') or not isinstance(weights,dict) or not weights or not timestamp:
        raise ValueError('Missing weights, explicit units or source retrieval timestamp')
    try:
        stamp=utc_timestamp(timestamp);instant=utc_timestamp(now) if now is not None else utc_now()
    except (ValueError,TypeError,AttributeError): raise ValueError('Invalid source retrieval timestamp') from None
    age=(instant-stamp).total_seconds()
    if age < -FUTURE_SKEW_SECONDS or age>=TTL_SECONDS: raise ValueError('Fund weights are expired or future-dated')
    result={}
    for label,value in weights.items():
        try:
            if isinstance(value,bool): raise ValueError()
            amount=Decimal(str(value))/(100 if unit=='percent' else 1)
            if not amount.is_finite() or not 0<=amount<=1: raise ValueError()
        except (ValueError,TypeError,InvalidOperation): raise ValueError('Invalid sector weight') from None
        if not isinstance(label,str) or not label.strip(): raise ValueError('Invalid sector weight')
        name=canonical_sector(label)
        if name not in SECTORS: raise ValueError('Unsupported equity sector classification')
        # Preserve the established alias-accounting convention, with the same
        # total ceiling. The scoped receipt discloses combined aliases.
        result[name]=result.get(name,Decimal(0))+amount
    total=sum(result.values(),Decimal(0))
    if total>Decimal('1.0001'): raise ValueError('Sector weights exceed 100.01%')
    return {k:float(v/total if total>1 else v) for k,v in result.items()}


class ScopedFundWeights(dict):
    """Raw weights plus preserved provenance; eligibility is evaluated on use."""
    def __init__(self,weights,metadata,now=None):
        super().__init__(weights or {});self.metadata=metadata or {};self.evaluated_at=now;self.outcomes={}

    def eligible(self,now=None):
        """Return detached current weights and status; never change receipt age."""
        instant=now or self.evaluated_at or utc_now();valid={};status={}
        for ticker,weights in self.items():
            meta=self.metadata.get(ticker,{})
            try:
                if meta.get('source')!='Yahoo Finance': raise ValueError('Unsupported provider provenance')
                valid[ticker]=normalize_weights(weights,meta.get('weight_unit'),meta.get('retrieved_at'),instant)
                reason='Current provider-reported allocation; not independently verified issuer holdings'
                eligibility='current'
            except ValueError as exc:
                reason=str(exc);eligibility='ineligible'
            status[ticker]=dict(eligibility=eligibility,reason=reason,provider=meta.get('source'),retrieved_at=meta.get('retrieved_at'),
                                independently_verified=False,weight_unit=meta.get('weight_unit'),ttl_seconds=TTL_SECONDS,
                                combined_aliases=len(weights)-len({canonical_sector(k) for k in weights}) if isinstance(weights,dict) else 0)
        return valid,status
