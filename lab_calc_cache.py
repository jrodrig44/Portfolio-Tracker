"""Reuse of a completed Strategy Lab calculation when none of its inputs changed (v2.3.8 rc2).

Why: the Analysis view is rebuilt after a refresh whenever the refreshed *metrics* differ, and the metrics table carries per-call provider retrieval stamps, so an
otherwise idle page rebuilt every 20 seconds and recalculated the whole Lab (about 8 s for three strategies, 14 s for five on real data) from identical inputs.

What is reused: the finished report object of the LAST calculation of this browser session, only when the key of EVERY input of ``build_lab_package`` is identical:
the captured payload (holdings, prices, profile, employer data), the comparison rows, the complete lab settings (strategies, assumptions, amounts, ESPP options,
stress configuration, evidence policy, hypothetical securities, manual sustainability evidence), the stored security-evidence records (including their retrieval stamps)
and the fund weights, plus the current UTC calendar day (evidence freshness labels are computed against today's date, so a new day always recalculates).

What is never done: nothing is shared between sessions; nothing is reused when any input differs by even one value (a changed price recalculates); no provider request is
made or avoided here; the reused report keeps its ORIGINAL calculated-at time, input fingerprint and snapshot (it is the same immutable snapshot, not a refreshed copy), so
the displayed freshness disclosures stay truthful.  A failed calculation is never cached.  Reuse is an optimisation of work, never of correctness: any doubt misses.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone

_TOTALS = {'hits': 0, 'misses': 0}
_TOTALS_LOCK = threading.Lock()


def totals() -> dict:
    """Process-wide counters (diagnostics and tests only)."""
    with _TOTALS_LOCK:
        return dict(_TOTALS)


def reset_totals() -> None:
    with _TOTALS_LOCK:
        _TOTALS.update(hits=0, misses=0)


# Fields of the captured payload that are REGENERATED on every call and carry no calculation input: when a calculation/snapshot was made and when a provider answer was stamped.  (The same idea as
# ``portfolio_snapshot.REGENERATED_INPUT_FIELDS``.)  Every one of them changes on every 20-second refresh even when no price, share count or setting changed, which is what made an idle page
# recalculate.  The Strategy Lab reads none of them: a test perturbs each and compares the complete report.  Evidence-store retrieval stamps are NOT in this set: refreshed evidence recalculates.
VOLATILE_PAYLOAD_KEYS = frozenset({'calculated_at', 'snapshot_timestamp', 'dividend_retrieved_at', 'employer_dividend_retrieved_at'})

def _is_employer_stamp(trail, key):
    """payload['employer_security']['retrieved_at'] and payload['financial_calculations']['employer']['security']['retrieved_at'] only."""
    return key == 'retrieved_at' and (trail[-1:] == ('employer_security',) or trail[-2:] == ('employer', 'security'))


def strip_volatile(value, trail=()):
    """A copy of the captured payload without its regenerated timestamps (see VOLATILE_PAYLOAD_KEYS); every value that can change a calculation is kept."""
    if isinstance(value, dict):
        return {k: strip_volatile(v, trail + (k,)) for k, v in value.items() if k not in VOLATILE_PAYLOAD_KEYS and not _is_employer_stamp(trail, k)}
    if isinstance(value, list):
        return [strip_volatile(v, trail) for v in value]
    return value


def inputs_key(payload, comparison_rows, settings, evidence, fund_weights, *, today=None) -> str:
    """SHA-256 over the canonical JSON of every input of ``build_lab_package`` and the UTC day.  Key order never matters (sorted); values always do."""
    day = today or datetime.now(timezone.utc).strftime('%Y-%m-%d')
    blob = json.dumps(dict(payload=strip_volatile(payload), rows=comparison_rows, settings=settings, evidence=evidence, weights=fund_weights, day=day), sort_keys=True, default=str, allow_nan=True, separators=(',', ':'))
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()


class CalculationCache:
    """The last completed calculation of one browser session."""

    def __init__(self):
        self._lock = threading.Lock()
        self._key = None
        self._report = None
        self.hits = 0
        self.misses = 0

    def peek(self, key):
        """The cached report for ``key`` or None.  Counts a hit; a miss is counted when the calculation actually runs (``store``)."""
        with self._lock:
            if self._report is not None and key == self._key:
                self.hits += 1
                with _TOTALS_LOCK:
                    _TOTALS['hits'] += 1
                return self._report
        return None

    def store(self, key, report):
        with self._lock:
            self.misses += 1
            self._key, self._report = key, report
        with _TOTALS_LOCK:
            _TOTALS['misses'] += 1

    def clear(self):
        with self._lock:
            self._key = self._report = None
