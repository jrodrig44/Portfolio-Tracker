"""Phase 5B.4D.1: private, process-local controlled-acceptance plan and same-snapshot continuation across restarts.

Nothing here is active unless ``ONEMIN_AI_AUTHORIZED_SEGMENTS`` is set; the normal single-button workflow authorizes
every segment. A continuation re-uses a *stored immutable snapshot* only while the existing freshness policy says the
portfolio has not materially changed; it never bypasses that policy and never refreshes data."""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

FUTURE_SKEW_SECONDS = 300
SNAPSHOT_TTL_SECONDS = 24 * 3600


class AcceptancePlanError(ValueError):
    pass


def valid_timestamp(value, now: float) -> bool:
    """Finite, positive, numeric (not bool) and not from the future (small clock skew tolerated)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)): return False
    return math.isfinite(value) and value > 0 and value <= now + FUTURE_SKEW_SECONDS


@dataclass(frozen=True)
class AcceptancePlan:
    authorized: tuple | None        # None = normal workflow (all segments)
    continue_snapshot_id: str | None

    @property
    def active(self) -> bool: return self.authorized is not None


def controlled_plan(environ=None, authorized=None) -> AcceptancePlan:
    env = os.environ if environ is None else environ
    raw = authorized if authorized is not None else str(env.get('ONEMIN_AI_AUTHORIZED_SEGMENTS', '') or '').strip().upper()
    cont = str(env.get('ONEMIN_AI_CONTINUE_SNAPSHOT', '') or '').strip() or None
    if isinstance(raw, (tuple, list, set, frozenset)): raw = ','.join(sorted(raw))
    if not raw or raw == 'ALL':
        if cont: raise AcceptancePlanError('ONEMIN_AI_CONTINUE_SNAPSHOT requires explicit ONEMIN_AI_AUTHORIZED_SEGMENTS.')
        return AcceptancePlan(None, None)
    keys = tuple(sorted({part.strip() for part in raw.split(',') if part.strip()}))
    if not keys or any(k not in ('A', 'B', 'C') for k in keys): raise AcceptancePlanError('ONEMIN_AI_AUTHORIZED_SEGMENTS must list A, B and/or C.')
    return AcceptancePlan(keys, cont)


def _digest(record: dict) -> str:
    body = {k: record[k] for k in ('snapshot', 'created_at')}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class SnapshotStore:
    def __init__(self, directory: Path | None = None, clock: Callable[[], float] = time.time, ttl: int = SNAPSHOT_TTL_SECONDS):
        from portfolio_ai_segments import runtime_dir
        self.directory = Path(directory) if directory else runtime_dir() / 'acceptance'
        self.clock = clock; self.ttl = ttl

    def _path(self, snapshot_id): return self.directory / (hashlib.sha256(str(snapshot_id).encode()).hexdigest()[:24] + '.snapshot.json')

    def save(self, snapshot):
        self.directory.mkdir(parents=True, exist_ok=True)
        body = dict(snapshot_id=snapshot.snapshot_id, generated_at=snapshot.generated_at, fingerprint=snapshot.fingerprint, material_fingerprint=snapshot.material_fingerprint,
                    payload_json=snapshot.payload_json, configuration_json=snapshot.configuration_json, inputs_json=snapshot.inputs_json)
        record = dict(snapshot=body, created_at=self.clock()); record['digest'] = _digest(record)
        path = self._path(snapshot.snapshot_id); temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(record), encoding='utf-8'); os.replace(temp, path)

    def created_at(self, snapshot_id) -> float:
        """Integrity-checked creation time (epoch seconds) of a stored snapshot; the TTL is reported by the caller, never enforced here."""
        try: record = json.loads(self._path(snapshot_id).read_text(encoding='utf-8'))
        except FileNotFoundError: raise AcceptancePlanError('No stored snapshot exists for that identifier.') from None
        except (ValueError, OSError): raise AcceptancePlanError('The stored snapshot is unreadable or corrupt.') from None
        if not isinstance(record, dict) or set(record) != {'snapshot', 'created_at', 'digest'} or record['digest'] != _digest(record): raise AcceptancePlanError('The stored snapshot failed its integrity check.')
        if isinstance(record['created_at'], bool) or not isinstance(record['created_at'], (int, float)) or not math.isfinite(record['created_at']): raise AcceptancePlanError('The stored snapshot has an invalid timestamp.')
        return float(record['created_at'])

    def expires_at(self, snapshot_id) -> float: return self.created_at(snapshot_id) + self.ttl

    def load(self, snapshot_id):
        from portfolio_snapshot import FinancialSnapshot
        try: record = json.loads(self._path(snapshot_id).read_text(encoding='utf-8'))
        except FileNotFoundError: raise AcceptancePlanError('No stored snapshot exists for that identifier; a complete new execution is required.') from None
        except (ValueError, OSError): raise AcceptancePlanError('The stored snapshot is unreadable or corrupt; a complete new execution is required.') from None
        if not isinstance(record, dict) or set(record) != {'snapshot', 'created_at', 'digest'}: raise AcceptancePlanError('The stored snapshot is malformed; a complete new execution is required.')
        if not isinstance(record['snapshot'], dict) or record['digest'] != _digest(record): raise AcceptancePlanError('The stored snapshot failed its integrity check; a complete new execution is required.')
        now = self.clock()
        if not valid_timestamp(record['created_at'], now): raise AcceptancePlanError('The stored snapshot has an invalid timestamp.')
        if now - record['created_at'] > self.ttl: raise AcceptancePlanError('The stored snapshot expired; a complete new execution is required.')
        try: snapshot = FinancialSnapshot(**record['snapshot'])
        except TypeError: raise AcceptancePlanError('The stored snapshot is malformed.') from None
        if snapshot.snapshot_id != snapshot_id: raise AcceptancePlanError('The stored snapshot does not match the requested identifier.')
        return snapshot


def continuation_state(stored, current) -> str:
    """The existing freshness decision for continuing a stored immutable snapshot against the current portfolio (no requests, no changes)."""
    from portfolio_snapshot import freshness, verified_comparison, SnapshotReconstructionError, COMPARISON_VERSION
    # The stored snapshot is immutable and keeps its original fingerprints for checkpoint binding. Its normalized comparison is
    # rebuilt in memory, and only after the original fingerprints are reproduced from its stored data (otherwise: fail closed).
    try: full, material = verified_comparison(stored)
    except SnapshotReconstructionError as exc: raise AcceptancePlanError('The stored snapshot cannot be reliably compared with the current portfolio (%s); a complete new execution is required.' % exc) from None
    return freshness(dict(material_fingerprint=stored.material_fingerprint, fingerprint=stored.fingerprint, comparison_version=__import__('portfolio_snapshot').snapshot_comparison_version(stored),
                          comparison_material_fingerprint=material, comparison_fingerprint=full), current)


def apply_snapshot_policy(current, plan: AcceptancePlan, store: SnapshotStore | None = None):
    """Controlled runs persist their snapshot; a continuation returns the stored snapshot only if the portfolio has not materially changed."""
    store = store or SnapshotStore()
    if not plan.active: return current
    if not plan.continue_snapshot_id:
        store.save(current); return current
    stored = store.load(plan.continue_snapshot_id)
    state = continuation_state(stored, current)
    if state not in ('current', 'market_movement'):
        raise AcceptancePlanError('The portfolio is outdated relative to the stored snapshot (%s); continuation refused and a complete new execution is required.' % state)
    return stored
