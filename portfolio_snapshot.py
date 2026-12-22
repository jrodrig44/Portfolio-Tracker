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
    'regular_biweekly_contribution','espp_biweekly_contribution','special_contribution',
    'dividend_mode','dividend_source','dividend_method','dividend_status','dividend_basis','dividend_retrieved_at')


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
                if key not in {'generated_at','fetched_at','updated_at','retrieved_at','snapshot_timestamp','last_attempt_at','evaluated_at'}}
    if isinstance(value,list): return [fingerprint_data(item) for item in value]
    if type(value) in (int,float): return format(Decimal(str(value)).normalize(),'f')
    return value


def material_research_context(value):
    """Exclude price-derived cached fields while preserving rates and research.

    Yahoo yield, market cap, PE and historical price returns can move with the
    quote alone. Ratings, analyst targets, dividend rates and fund weights stay
    material. This filter applies only to research context, never transactions.
    """
    market_fields={'current_price','market_price','market_cap','trailing_pe',
                   'dividend_yield_pct','start_price','end_price','return_pct'}
    if isinstance(value,dict):
        return {k:material_research_context(v) for k,v in value.items() if k not in market_fields}
    if isinstance(value,list): return [material_research_context(v) for v in value]
    return value


def capture_snapshot(holdings, payload, configuration):
    """Capture already-resolved data; do not call Yahoo or mutate portfolio data."""
    inputs = [{k:r.get(k) for k in INPUT_FIELDS if k in r} for r in holdings]
    inputs.sort(key=lambda r:str(r.get('ticker','')))
    # Fingerprint all financial/context inputs but omit regenerated timestamps.
    stable = {'inputs':inputs,'configuration':configuration,
              'assumptions':payload.get('export_assumptions',{}),
              'investor_profile':payload.get('investor_profile',{}),
              'financial_calculation_configuration':payload.get('financial_calculations',{}).get('configuration',{}),
              'research':payload.get('supplemental_investment_intelligence',[]),
              'validation_context':payload.get('validation_context',{}),
              # Eligibility changes are material; an evaluation clock alone is not.
              'fund_exposure_eligibility':payload.get('fund_exposure_eligibility',{}),
              'external_context':payload.get('external_context',{}),
              'transaction_evidence':payload.get('transaction_evidence',[]),
              'transactions':payload.get('transaction_summary',{})}
    fingerprint = hashlib.sha256(canonical(fingerprint_data(stable)).encode()).hexdigest()
    material = json.loads(canonical(stable))
    for row in material['inputs']: row.pop('current_price',None)
    # A quote-yield field can change with price alone. Full fingerprint retains
    # it; the existing material/market-movement distinction remains intact.
    for row in material.get('validation_context',{}).get('health_inputs',{}).values():
        row.pop('dividend_yield_pct',None)
    for key in ('research','external_context'):
        material[key]=material_research_context(material[key])
    material_fingerprint = hashlib.sha256(canonical(fingerprint_data(material)).encode()).hexdigest()
    return FinancialSnapshot(uuid.uuid4().hex, datetime.now(timezone.utc).isoformat(),
        fingerprint, material_fingerprint, canonical(payload), canonical(configuration), canonical(inputs))


def freshness(saved, current):
    """Separate structural changes from ordinary price movement, without requests."""
    if not saved or not saved.get('material_fingerprint') or not saved.get('fingerprint'): return 'unknown'
    if saved.get('material_fingerprint') != current.material_fingerprint: return 'outdated'
    if saved.get('fingerprint') != current.fingerprint: return 'market_movement'
    return 'current'


def stored_holding_revision(path):
    """Read only existing financial input columns; no identities/documents or writes."""
    from pathlib import Path
    import sqlite3
    from contextlib import closing
    if path is None or not Path(path).is_file(): return None
    with closing(sqlite3.connect('file:'+Path(path).resolve().as_posix()+'?mode=ro',uri=True)) as connection:
        columns={r[1] for r in connection.execute('PRAGMA table_info(holdings)')}
        fields=[key for key in INPUT_FIELDS if key in columns]
        if not fields: return None
        rows=connection.execute('SELECT '+','.join(fields)+' FROM holdings ORDER BY rowid').fetchall()
    return hashlib.sha256(canonical(rows).encode()).hexdigest()
