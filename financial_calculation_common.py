"""Local calculation contracts; no persistence, providers, or inferred zeroes."""
import hashlib
import json
import math
from datetime import datetime, timezone


def number(value):
    if value is None or isinstance(value, bool) or isinstance(value,str) and not value.strip():
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def timestamp(value=None):
    return str(value or datetime.now(timezone.utc).isoformat())


def input_reference(rows, profile=None):
    def finite(value):
        if isinstance(value,float) and not math.isfinite(value): return None
        if isinstance(value,dict): return {k:finite(v) for k,v in value.items()}
        if isinstance(value,list): return [finite(v) for v in value]
        return value
    data = json.dumps(finite([rows, profile or {}]), sort_keys=True, default=str, allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def metadata(method, rows, *, as_of, snapshot=None, assumptions=None, missing=(), limitations=(), status='Calculated', coverage=100):
    return dict(methodology=method, assumptions=assumptions or {},
                input_source='Resolved local portfolio snapshot and explicitly supplied verified cached evidence',
                calculated_at=as_of, applicable_snapshot=snapshot or input_reference(rows),
                data_availability='Complete' if not missing else 'Incomplete',
                data_freshness='Snapshot-bound; quote freshness is not independently established',
                coverage_pct=coverage, missing_inputs=list(missing), limitations=list(limitations), status=status)


def verified(record, as_of):
    """Dated cache contract only; prose or a numeric duration is not evidence."""
    if not isinstance(record, dict) or record.get('status') != 'Verified' or not record.get('source'):
        return False
    try:
        day = str(as_of)[:10]
        start, end = str(record['as_of'])[:10], str(record['valid_until'])[:10]
        for value in (day, start, end):
            datetime.fromisoformat(value)
        return start <= day <= end
    except (KeyError, TypeError, ValueError):
        return False


def concentration(rows, values):
    if any(v is None for v in values):
        return None
    totals = {}
    for row, value in zip(rows, values):
        ticker = row.get('ticker', '')
        totals[ticker] = totals.get(ticker, 0) + value
    total = sum(values)
    return {ticker: value/total*100 if total else None for ticker, value in sorted(totals.items())}
