"""Economic sector names (v2.3.7): one canonical spelling for every source, so equivalent classifications add up.

Direct holdings carry a user/provider label ("Real Estate"), Yahoo fund look-through uses lower-case identifiers ("realestate",
"financial_services") and other providers use GICS names ("Financials", "Health Care").  Before 2.3.7 those were different dictionary
keys, so a sector held directly and inside funds was never combined and the "largest sector" could ignore the fund exposure.

Only names are normalised here.  Dollars are never moved between sectors, unknown labels are kept as written (never merged into a
guess), and "Unclassified direct sector", "Unresolved fund exposure" and cash are not economic sectors.
"""
from __future__ import annotations

import functools

UNCLASSIFIED_DIRECT = 'Unclassified direct sector'
UNRESOLVED_FUND = 'Unresolved fund exposure'
CASH = 'Cash and pending payroll'
NOT_A_SECTOR = (UNCLASSIFIED_DIRECT, UNRESOLVED_FUND, CASH)
CANONICAL = ('Technology', 'Financial Services', 'Healthcare', 'Real Estate', 'Basic Materials', 'Industrials', 'Consumer Cyclical', 'Consumer Defensive',
             'Communication Services', 'Energy', 'Utilities')
_ALIASES = {
    'financials': 'Financial Services', 'financial': 'Financial Services', 'finance': 'Financial Services',
    'informationtechnology': 'Technology', 'infotech': 'Technology', 'tech': 'Technology',
    'healthcare': 'Healthcare', 'health': 'Healthcare',
    'materials': 'Basic Materials', 'basicmaterial': 'Basic Materials',
    'consumerdiscretionary': 'Consumer Cyclical', 'consumerstaples': 'Consumer Defensive',
    'communication': 'Communication Services', 'communications': 'Communication Services', 'telecommunications': 'Communication Services',
    'telecommunicationservices': 'Communication Services', 'telecom': 'Communication Services',
    'reit': 'Real Estate', 'reits': 'Real Estate', 'realestateinvestmenttrust': 'Real Estate', 'realestateinvestmenttrusts': 'Real Estate',
    'utility': 'Utilities', 'industrial': 'Industrials',
}
_KEYS = {''.join(c for c in name.lower() if c.isalnum()): name for name in CANONICAL}


def _key(label):
    return ''.join(c for c in str(label).lower() if c.isalnum())


@functools.lru_cache(maxsize=4096)
def _canonical_text(text):
    key = _key(text)
    return _KEYS.get(key) or _ALIASES.get(key) or text


def canonical_sector(label):
    """The canonical name of an economic sector, or the label unchanged (stripped) when it is not a recognised equivalent.  (v2.3.8 performance: the text lookup is memoized.)"""
    text = str(label).strip() if label is not None else ''
    return _canonical_text(text)


def is_economic_sector(name):
    return bool(name) and name not in NOT_A_SECTOR


def is_real_estate(label):
    return canonical_sector(label) == 'Real Estate'


def top_sector(sector_pct):
    """The largest economic sector of a combined exposure table (percent of portfolio value) and whether unknown exposure could change the ranking.

    Returns dict(name, pct, runner_up, runner_up_pct, unknown_pct, ranking_uncertain).  ``unknown_pct`` is every dollar whose sector is not known
    (unresolved fund exposure plus unclassified direct holdings, never treated as zero); the ranking is uncertain when that unknown share is at least
    the lead of the first sector over the second, because it could belong to either."""
    named = sorted(((k, v) for k, v in (sector_pct or {}).items() if is_economic_sector(k) and v is not None), key=lambda kv: (-kv[1], kv[0]))
    unknown = sum((sector_pct or {}).get(k, 0.0) or 0.0 for k in (UNRESOLVED_FUND, UNCLASSIFIED_DIRECT))
    if not named:
        return dict(name=None, pct=None, runner_up=None, runner_up_pct=None, unknown_pct=unknown, ranking_uncertain=bool(unknown))
    second = named[1] if len(named) > 1 else (None, 0.0)
    return dict(name=named[0][0], pct=named[0][1], runner_up=second[0], runner_up_pct=second[1], unknown_pct=unknown,
                ranking_uncertain=bool(unknown) and unknown >= named[0][1] - second[1])


ROUNDING_TOLERANCE = 0.001      # provider weights are rounded to four decimals per sector: a total up to 100.1% is rounding, anything above is not


def assess_fund_weights(weights):
    """Validate one fund's provider sector weights (v2.3.7 safeguards).  Returns dict(status, fractions, resolved, total, reason).

    ``ok``              a valid total of at most 100%; equivalent names are summed into canonical sectors; a shortfall stays visible as unresolved.
    ``rounding_scaled`` a total above 100% by no more than ROUNDING_TOLERANCE (provider rounding): scaled back to exactly 100% and disclosed.
    ``invalid``         missing weights, a negative, non-finite, boolean or non-numeric weight, or a total materially above 100%.  Nothing is repaired: the
                        fund's whole value is unresolved exposure, so an invalid provider answer can never create or move exposure silently."""
    if not isinstance(weights, dict) or not weights:
        return dict(status='invalid', fractions={}, resolved=0.0, total=None, reason='no sector weights')
    merged = {}
    for sector, fraction in weights.items():
        if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or fraction != fraction or fraction in (float('inf'), float('-inf')):
            return dict(status='invalid', fractions={}, resolved=0.0, total=None, reason='non-numeric or non-finite weight for %s' % sector)
        if fraction < 0:
            return dict(status='invalid', fractions={}, resolved=0.0, total=None, reason='negative weight for %s' % sector)
        if fraction > 0:
            name = canonical_sector(sector)
            merged[name] = merged.get(name, 0.0) + float(fraction)
    total = sum(merged.values())
    if total > 1.0 + ROUNDING_TOLERANCE:
        return dict(status='invalid', fractions={}, resolved=0.0, total=total, reason='weights total %.2f%%, materially above 100%%' % (total * 100))
    if total > 1.0:
        return dict(status='rounding_scaled', fractions={k: v / total for k, v in merged.items()}, resolved=1.0, total=total, reason='weights total %.4f%% (provider rounding), scaled to 100%%' % (total * 100))
    return dict(status='ok', fractions=merged, resolved=total, total=total, reason=None)


def fund_fractions(weights):
    """(canonical sector -> fraction, resolved fraction) for one fund; an invalid weight set resolves nothing (see ``assess_fund_weights``)."""
    result = assess_fund_weights(weights)
    return result['fractions'], result['resolved']


@functools.lru_cache(maxsize=1024)
def _assess_cached(items):
    return assess_fund_weights(dict(items))


def assess_fund_weights_cached(weights):
    """``assess_fund_weights`` memoized by the weight set (v2.3.8 performance: a projection assesses the same few funds thousands of times).  The returned dict is shared;
    callers must treat it as read-only.  Anything that cannot be hashed is assessed directly."""
    try:
        return _assess_cached(tuple(sorted(weights.items(), key=lambda kv: str(kv[0]))))
    except (TypeError, AttributeError):
        return assess_fund_weights(weights)
