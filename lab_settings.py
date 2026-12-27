"""Strategy Lab settings (v2.3.6): the owner's alternative contribution allocation, per-security assumptions and scenario choices.

Stored in ``data/strategy_lab_settings.json`` (``PORTFOLIO_LAB_SETTINGS_PATH`` overrides it), never in the SQLite financial records:
saving here cannot change Holdings, saved contribution instructions or the Investor Profile.  Reads are tolerant, writes are atomic
and every value is validated before it is stored.

``evidence_policy`` (v2.3.7: persisted and validated) is an ADVANCED, file-only setting: ``history_weight`` (null = the default years/20 rule, at most 50%, or a fixed 0..1 weight) and
``cut_policy`` (cap_zero_recent | cap_zero_any | none).  There is no editor for it; it changes evidence-based and sensitivity results, is part of the recalculation fingerprint,
and is stated on every evidence-based view and export whenever it differs from the default.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / 'data' / 'strategy_lab_settings.json'
VERSION = 1
ALLOWED_ASSUMPTION_FIELDS = ('price_growth', 'dividend_growth', 'total_return', 'duration_years')
CUT_POLICIES = ('cap_zero_recent', 'cap_zero_any', 'none')
ESPP_DEFAULTS = dict(retain_pct=50.0, hold_months=0, cost_pct=0.0, tax_pct=0.0)


def default_path():
    return Path(os.environ.get('PORTFOLIO_LAB_SETTINGS_PATH') or DEFAULT_PATH)


def defaults():
    return dict(version=VERSION, user_amounts=None, user_assumptions={}, stress_config={}, espp_options=dict(ESPP_DEFAULTS), method='uniform', scenario='Moderate', distribution_treatment='reinvest', evidence_policy={})


def _number(value, low, high, name):
    if isinstance(value, bool) or value in (None, ''):
        raise ValueError('%s must be a number.' % name)
    number = float(value)
    if number != number or not low <= number <= high:
        raise ValueError('%s must be between %s and %s.' % (name, low, high))
    return number


def validate(settings):
    """Return a cleaned copy or raise ValueError naming the first invalid field.  Nothing is repaired silently."""
    clean = defaults()
    if settings.get('user_amounts') is not None:
        clean['user_amounts'] = {str(t).strip().upper(): _number(v, 0, 1_000_000, 'Contribution for %s' % t) for t, v in dict(settings['user_amounts']).items()}
    for ticker, fields in dict(settings.get('user_assumptions') or {}).items():
        row = {}
        for key, value in dict(fields).items():
            if key not in ALLOWED_ASSUMPTION_FIELDS:
                raise ValueError('Unknown assumption field %r for %s.' % (key, ticker))
            if value in (None, ''):
                continue
            row[key] = _number(value, 0, 100, '%s duration' % ticker) if key == 'duration_years' else _number(value, -.99, 1.0, '%s %s' % (ticker, key))
        if 'price_growth' in row and 'total_return' in row:
            raise ValueError('%s: enter either price growth or total return, not both.' % ticker)
        if row:
            clean['user_assumptions'][str(ticker).strip().upper()] = row
    clean['stress_config'] = dict(settings.get('stress_config') or {})
    policy = settings.get('evidence_policy')
    if policy:
        if not isinstance(policy, dict):
            raise ValueError('The evidence policy must be a mapping.')
        for key, value in policy.items():
            if key == 'history_weight':
                if value is not None:
                    clean['evidence_policy']['history_weight'] = _number(value, 0, 1, 'Historical weight')
            elif key == 'cut_policy':
                if value not in CUT_POLICIES:
                    raise ValueError('Unknown cut policy.')
                clean['evidence_policy']['cut_policy'] = value
            else:
                raise ValueError('Unknown evidence policy field %r.' % key)
    for key, value in dict(settings.get('espp_options') or {}).items():
        if key not in ESPP_DEFAULTS:
            raise ValueError('Unknown ESPP option %r.' % key)
        high = 100.0 if key in ('retain_pct', 'cost_pct', 'tax_pct') else 120
        clean['espp_options'][key] = _number(value, 0, high, key)
    if settings.get('method', 'uniform') not in ('uniform', 'evidence_based', 'user', 'equal_total_return'):
        raise ValueError('Unknown projection method.')
    clean['method'] = settings.get('method', 'uniform')
    if settings.get('scenario', 'Moderate') not in ('Conservative', 'Moderate', 'Optimistic'):
        raise ValueError('Unknown scenario.')
    clean['scenario'] = settings.get('scenario', 'Moderate')
    if settings.get('distribution_treatment', 'reinvest') not in ('reinvest', 'retain'):
        raise ValueError('Unknown distribution treatment.')
    clean['distribution_treatment'] = settings.get('distribution_treatment', 'reinvest')
    return clean


def load(path=None):
    path = Path(path or default_path())
    try:
        return validate(json.loads(path.read_text(encoding='utf-8')))
    except (OSError, ValueError, TypeError, AttributeError):
        return defaults()


def save(settings, path=None):
    path = Path(path or default_path())
    clean = validate(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix='.lab-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(clean, out, indent=1, sort_keys=True)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        finally:
            raise
    return clean


def reset(path=None):
    path = Path(path or default_path())
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    return defaults()
