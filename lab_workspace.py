"""The Strategy Lab's complete input set from its three local files (v2.3.8).

``strategy_lab_settings.json`` (v2.3.6/7, unchanged) keeps the method, scenario, user assumptions, ESPP options and Strategy C.  ``strategy_lab_strategies.json``
keeps the named strategies D..Z, Strategy C's name and the employer-concentration thresholds.  ``hypothetical_securities.json`` keeps the registered hypothetical
securities.  The extra files are separate so that rolling back to v2.3.7 (which rewrites only the first) can never delete them, and so a missing file simply
means "no custom strategies", i.e. v2.3.7 behaviour.  Reading is tolerant and pure; nothing here writes.

``load_settings`` returns the ordinary settings dict plus three optional keys that ``strategy_lab_report`` understands: ``custom_strategies``, ``strategy_meta``,
``hypothetical`` ``options`` and ``sustainability_evidence`` (the manual issuer-evidence ledger).  Callers that SAVE settings must keep using ``lab_settings`` (the extra keys are not part of that file).
"""
from __future__ import annotations

import lab_hypothetical as H
import lab_settings
import lab_strategies as S
import sustainability_evidence as SE

EXTRA_KEYS = ('custom_strategies', 'strategy_meta', 'hypothetical', 'options', 'sustainability_evidence')


def load_settings(settings_path=None, strategies_path=None, hypothetical_path=None, evidence_path=None):
    settings = dict(lab_settings.load(settings_path))
    store = S.load(strategies_path)
    registry = H.load(hypothetical_path)
    if store['strategies']:
        settings['custom_strategies'] = store['strategies']
    if store['meta']:
        settings['strategy_meta'] = store['meta']
    if store['options']:
        settings['options'] = store['options']
    if registry['securities']:
        settings['hypothetical'] = registry
    ledger = SE.load(evidence_path)
    if ledger.get('entries'):
        settings['sustainability_evidence'] = ledger
    return settings


def without_extras(settings):
    """The settings as ``lab_settings`` stores them (for the fingerprint of the saved file and for saving)."""
    return {k: v for k, v in (settings or {}).items() if k not in EXTRA_KEYS}
