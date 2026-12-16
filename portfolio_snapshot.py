"""Immutable, privacy-filtered snapshots for manually requested assessments."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import uuid
from decimal import Decimal
from application_metadata import APPLICATION_VERSION

INPUT_FIELDS = ('ticker','shares','amount_invested','current_price','annual_div_per_share',
    'effective_annual_div_per_share','estimated_annual_distribution_per_share','asset_type','sector',
    'regular_biweekly_contribution','espp_biweekly_contribution','special_contribution')


def canonical(value):
    """Serialize deterministically; reject nonfinite values at the boundary."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, default=str)


@dataclass(frozen=True)
class FinancialSnapshot:
    """JSON storage prevents shared mutable descendants during market updates."""
    snapshot_id: str
    generated_at: str
    fingerprint: str
    material_fingerprint: str
    payload_json: str
    configuration_json: str
    inputs_json: str

    @property
    def payload(self):
        """Return a detached application-output copy."""
        return json.loads(self.payload_json)

    @property
    def inputs(self):
        """Return a detached, allowlisted source-input copy."""
        return json.loads(self.inputs_json)


def fingerprint_data(value):
    """Normalize equivalent numbers and omit regeneration-only cache timestamps."""
    if isinstance(value,dict):
        return {key:fingerprint_data(item) for key,item in value.items()
                if key not in {'generated_at','fetched_at','updated_at','snapshot_timestamp','last_attempt_at'}}
    if isinstance(value,list): return [fingerprint_data(item) for item in value]
    if type(value) in (int,float): return format(Decimal(str(value)).normalize(),'f')
    return value


def capture_snapshot(holdings, payload, configuration):
    """Capture already-resolved data; do not call Yahoo or mutate portfolio data."""
    inputs = [{k:r.get(k) for k in INPUT_FIELDS if k in r} for r in holdings]
    inputs.sort(key=lambda r:str(r.get('ticker','')))
    # Fingerprint all financial/context inputs but omit regenerated timestamps.
    stable = {'inputs':inputs,'configuration':configuration,
              'assumptions':payload.get('export_assumptions',{}),
              'research':payload.get('supplemental_investment_intelligence',[]),
              'validation_context':payload.get('validation_context',{}),
              'transactions':payload.get('transaction_summary',{})}
    fingerprint = hashlib.sha256(canonical(fingerprint_data(stable)).encode()).hexdigest()
    material = json.loads(canonical(stable))
    for row in material['inputs']: row.pop('current_price',None)
    material_fingerprint = hashlib.sha256(canonical(fingerprint_data(material)).encode()).hexdigest()
    return FinancialSnapshot(uuid.uuid4().hex, datetime.now(timezone.utc).isoformat(),
        fingerprint, material_fingerprint, canonical(payload), canonical(configuration), canonical(inputs))


def freshness(saved, current):
    """Separate structural changes from ordinary price movement, without requests."""
    if not saved: return 'unknown'
    if saved.get('material_fingerprint') != current.material_fingerprint: return 'outdated'
    if saved.get('fingerprint') != current.fingerprint: return 'market_movement'
    return 'current'
