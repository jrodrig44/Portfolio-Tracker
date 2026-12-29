"""Named, user-defined hypothetical contribution strategies for the Strategy Lab (v2.3.8).

Strategies A (current saved contributions) and B (latest saved AI recommendation) are read-only and always derived from saved data.  Strategy C is
the v2.3.6/v2.3.7 "user-defined alternative": its allocation stays where it always was (``user_amounts`` in ``strategy_lab_settings.json``) so an
existing settings file works unchanged.  Strategies D, E and beyond are stored HERE, in ``data/strategy_lab_strategies.json``
(``PORTFOLIO_LAB_STRATEGIES_PATH`` overrides it).

Why a separate file: v2.3.7's ``lab_settings.save`` rewrites ``strategy_lab_settings.json`` from its own known keys.  Keeping the new data in its own file
means a rollback to v2.3.7 followed by an ordinary settings save can never delete a named strategy, and v2.3.7 simply ignores this file.  Migration is
therefore purely additive: nothing is converted, nothing needs re-entry, and deleting the new file returns the Lab to its v2.3.7 behaviour.

Nothing here touches Holdings, saved contribution instructions or the Investor Profile; a strategy is only ever a hypothetical allocation of the saved
regular contribution budget.  ESPP stays a separate stream and is never part of an allocation.  Keys are single letters (D..Z) so rankings can keep
their compact "ACB" form.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / 'data' / 'strategy_lab_strategies.json'
VERSION = 1
READ_ONLY_KEYS = ('A', 'B')
USER_KEY = 'C'                                   # the pre-existing user-defined alternative (stored in lab_settings ``user_amounts``)
CUSTOM_KEYS = tuple('DEFGHIJKLMNOPQRSTUVWXYZ')
MAX_NAME, MAX_DESCRIPTION = 60, 500
CENT = Decimal('.01')
PERIODS_PER_YEAR = 26
TICKER_RE = re.compile(r'^[A-Z0-9][A-Z0-9.\-]{0,9}$')
DEFAULT_NAMES = {'A': 'Current saved contributions', 'B': 'AI-recommended contributions', 'C': 'User-defined alternative'}
SHORT_NAMES = {'A': 'Current contributions', 'B': 'AI-recommended', 'C': 'User-defined alternative'}


class StrategyError(ValueError):
    """A strategy operation was refused (invalid input, unknown key, read-only strategy, missing confirmation)."""


def default_path():
    return Path(os.environ.get('PORTFOLIO_LAB_STRATEGIES_PATH') or DEFAULT_PATH)


ESPP_THRESHOLD_DEFAULT = (5.0, 10.0, 15.0, 20.0, 25.0)


def defaults():
    return dict(version=VERSION, meta={}, strategies=[], options={})


def normalize_ticker(raw):
    """Upper-case ticker or None when it is not a plausible exchange symbol (no retrieval is ever triggered by typing one)."""
    text = str(raw or '').strip().upper()
    return text if TICKER_RE.match(text) else None


def _cents(value):
    """Exact monetary value to the cent (Decimal, half-up) or None.  Floats are read through ``str`` so 0.1 is 0.10, not 0.1000000000000000055."""
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not number.is_finite():
        return None
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def clean_text(value, limit, field):
    text = ' '.join(str(value or '').split())
    if len(text) > limit:
        raise StrategyError('%s must be at most %d characters.' % (field, limit))
    return text


def check_allocation(entries, budget, eligible, hypothetical=()):
    """Validate one hypothetical regular allocation against the saved regular budget.  Nothing is written anywhere.

    ``entries`` is a mapping or a list of (ticker, amount) pairs (a list lets a form report the same ticker typed twice).  ``eligible`` are the actual
    holdings that may receive regular contributions; ``hypothetical`` are securities the user does not own but has registered with usable evidence.
    Zero amounts are allowed (a paused or unused line) and are kept visible as rows but are not contributions.
    Returns dict(ok, errors, amounts, total, budget, unallocated, rows, hypothetical_used); on any error ``amounts`` is empty."""
    pairs = list(entries.items()) if isinstance(entries, dict) else list(entries or [])
    errors, seen, clean, rows = [], {}, {}, []
    budget_c = _cents(budget)
    if budget_c is None or budget_c <= 0:
        errors.append('No saved regular contribution budget is available to validate against.')
    allowed, hypo = set(eligible or ()), set(hypothetical or ())
    total = Decimal('0')
    for raw_ticker, raw in pairs:
        label = str(raw_ticker).strip().upper() or '(blank)'
        ticker = normalize_ticker(raw_ticker)
        if ticker is None:
            errors.append('%s: not a valid ticker symbol.' % label)
            continue
        if ticker in seen:
            errors.append('%s appears more than once; combine the amounts into one line.' % ticker)
            continue
        seen[ticker] = True
        value = _cents(raw) if raw not in (None, '') else Decimal('0.00')
        if value is None:
            errors.append('%s: the amount is not a number.' % ticker)
            continue
        if value < 0:
            errors.append('%s: amounts cannot be negative.' % ticker)
            continue
        if ticker not in allowed and ticker not in hypo:
            if value == 0:
                continue                                       # an unused line for a security that is not available is simply ignored (v2.3.7 behaviour)
            errors.append('%s: not an active holding eligible for the regular contribution stream.' % ticker if not hypo else
                          '%s: not an active holding eligible for the regular contribution stream and not a registered hypothetical security.' % ticker)
            continue
        rows.append(dict(ticker=ticker, biweekly=float(value), hypothetical=ticker in hypo and ticker not in allowed))
        if value > 0:
            clean[ticker] = float(value)
            total += value
    if budget_c is not None and budget_c > 0 and total > budget_c:
        errors.append('The allocation (%s) exceeds the saved biweekly budget (%s) by %s.' % (total, budget_c, total - budget_c))
    ok = not errors
    for row in rows:
        row['percent_of_budget'] = float(Decimal(str(row['biweekly'])) / budget_c * 100) if budget_c else None
        row['annual'] = float(Decimal(str(row['biweekly'])) * PERIODS_PER_YEAR)
    return dict(ok=ok, errors=errors, amounts=clean if ok else {}, total=float(total), budget=float(budget_c) if budget_c is not None else None,
                unallocated=float(budget_c - total) if budget_c is not None and total <= budget_c else 0.0, rows=rows if ok else rows,
                hypothetical_used=sorted(r['ticker'] for r in rows if r['hypothetical'] and r['biweekly'] > 0), annual_total=float(total * PERIODS_PER_YEAR))


# ----------------------------------------------------------------------------------------------------------------------
# Storage
# ----------------------------------------------------------------------------------------------------------------------
def _clean_amounts(raw, label):
    out = {}
    for ticker, amount in dict(raw or {}).items():
        t = normalize_ticker(ticker)
        value = _cents(amount) if amount not in (None, '') else Decimal('0.00')
        if t is None or value is None or value < 0:
            raise StrategyError('%s: invalid allocation line %r.' % (label, ticker))
        if t in out:
            raise StrategyError('%s: %s appears more than once.' % (label, t))
        out[t] = float(value)
    return out


def validate(data):
    """Return a cleaned copy of a strategy store or raise StrategyError naming the first invalid item.  Nothing is repaired silently."""
    data = data or {}
    clean = defaults()
    for key, item in dict(data.get('meta') or {}).items():
        if key != USER_KEY:
            raise StrategyError('Only the user-defined alternative (C) has editable metadata; %s is read-only.' % key)
        clean['meta'][key] = dict(name=clean_text(item.get('name') or DEFAULT_NAMES[USER_KEY], MAX_NAME, 'Name'), description=clean_text(item.get('description'), MAX_DESCRIPTION, 'Description'))
    options = dict(data.get('options') or {})
    unknown = set(options) - {'espp_thresholds'}
    if unknown:
        raise StrategyError('Unknown Strategy Lab option(s): %s.' % ', '.join(sorted(unknown)))
    if options.get('espp_thresholds') is not None:
        values = []
        for raw in options['espp_thresholds']:
            try:
                number = float(raw)
            except (TypeError, ValueError):
                raise StrategyError('Employer concentration thresholds must be numbers.')
            if not 0 < number <= 100 or number != number:
                raise StrategyError('Employer concentration thresholds must be between 0 and 100 percent.')
            values.append(number)
        if not 1 <= len(set(values)) <= 8:
            raise StrategyError('Use between 1 and 8 distinct employer concentration thresholds.')
        clean['options']['espp_thresholds'] = sorted(set(values))
    seen_keys, seen_names = set(), set()
    for item in data.get('strategies') or []:
        key = str(item.get('key', '')).strip().upper()
        if key not in CUSTOM_KEYS:
            raise StrategyError('Strategy key %r is not available (custom strategies use D..Z).' % key)
        if key in seen_keys:
            raise StrategyError('Strategy %s is defined twice.' % key)
        name = clean_text(item.get('name'), MAX_NAME, 'Name')
        if not name:
            raise StrategyError('Strategy %s needs a name.' % key)
        if name.casefold() in seen_names:
            raise StrategyError('Two strategies are named %r; names must be unique.' % name)
        seen_keys.add(key)
        seen_names.add(name.casefold())
        clean['strategies'].append(dict(key=key, name=name, description=clean_text(item.get('description'), MAX_DESCRIPTION, 'Description'),
                                        amounts=_clean_amounts(item.get('amounts'), 'Strategy %s' % key)))
    clean['strategies'].sort(key=lambda s: s['key'])
    return clean


def load(path=None):
    """Tolerant read: a missing or damaged file is the empty store (the Lab then behaves exactly as v2.3.7)."""
    try:
        return validate(json.loads(Path(path or default_path()).read_text(encoding='utf-8')))
    except (OSError, ValueError, TypeError, AttributeError):
        return defaults()


def save(data, path=None):
    path = Path(path or default_path())
    clean = validate(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix='.lab-strategies-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(clean, out, indent=1, sort_keys=True)
        os.replace(temp, path)                                           # atomic: a reader never sees a half-written file
    except BaseException:
        try:
            os.unlink(temp)
        finally:
            raise
    return clean


# ----------------------------------------------------------------------------------------------------------------------
# Operations (pure: each returns a NEW store; the caller saves it)
# ----------------------------------------------------------------------------------------------------------------------
def next_key(store):
    used = {s['key'] for s in store['strategies']}
    for key in CUSTOM_KEYS:
        if key not in used:
            return key
    raise StrategyError('All %d custom strategy slots are in use; delete one first.' % len(CUSTOM_KEYS))


def create(store, name, description='', amounts=None):
    store = copy.deepcopy(store)
    key = next_key(store)
    store['strategies'].append(dict(key=key, name=name, description=description, amounts=dict(amounts or {})))
    return validate(store), key


def get(store, key):
    for item in store['strategies']:
        if item['key'] == key:
            return item
    raise StrategyError('Strategy %s does not exist.' % key)


def update(store, key, *, name=None, description=None, amounts=None):
    if key in READ_ONLY_KEYS:
        raise StrategyError('Strategy %s is read-only: it always reflects saved data.' % key)
    store = copy.deepcopy(store)
    if key == USER_KEY:
        meta = store['meta'].setdefault(USER_KEY, dict(name=DEFAULT_NAMES[USER_KEY], description=''))
        if name is not None:
            meta['name'] = name
        if description is not None:
            meta['description'] = description
        return validate(store)
    item = get(store, key)
    if name is not None:
        item['name'] = name
    if description is not None:
        item['description'] = description
    if amounts is not None:
        item['amounts'] = dict(amounts)
    return validate(store)


def duplicate(store, key, *, source_amounts=None, source_name=None, new_name=None):
    """Copy any strategy's allocation into a new custom strategy.  A and B (and C, which lives in the settings file) pass their amounts in ``source_amounts``."""
    amounts = dict(source_amounts) if source_amounts is not None else dict(get(store, key)['amounts'])
    base = source_name or (get(store, key)['name'] if key in {s['key'] for s in store['strategies']} else DEFAULT_NAMES.get(key, key))
    names = {s['name'].casefold() for s in store['strategies']} | {(store['meta'].get(USER_KEY) or {}).get('name', DEFAULT_NAMES[USER_KEY]).casefold()}
    name = new_name or '%s (copy)' % base
    counter = 2
    while name.casefold() in names:
        name = '%s (copy %d)' % (base, counter)
        counter += 1
    return create(store, name, '', amounts)


def delete(store, key, *, confirm=False):
    """Remove a saved custom strategy.  Refused without explicit confirmation (the UI asks first) and for the read-only/legacy strategies."""
    if key in READ_ONLY_KEYS or key == USER_KEY:
        raise StrategyError('Strategy %s cannot be deleted.' % key)
    if not confirm:
        raise StrategyError('Deleting a saved strategy needs explicit confirmation.')
    get(store, key)
    store = copy.deepcopy(store)
    store['strategies'] = [s for s in store['strategies'] if s['key'] != key]
    return validate(store)


def label_for(key, store=None):
    meta = ((store or {}).get('meta') or {}).get(key) or {}
    if key in DEFAULT_NAMES and key != USER_KEY:
        return DEFAULT_NAMES[key]
    if key == USER_KEY:
        return meta.get('name') or DEFAULT_NAMES[USER_KEY]
    return get(store or defaults(), key)['name']
