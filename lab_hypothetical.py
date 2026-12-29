"""Hypothetical securities for the Strategy Lab (v2.3.8): securities the owner does NOT hold, registered so a strategy can include them.

A hypothetical security is isolated from the portfolio by construction:

* it lives only in ``data/hypothetical_securities.json`` (``PORTFOLIO_LAB_HYPOTHETICAL_PATH`` overrides it), never in the SQLite financial records;
* the projection starts it with zero units, zero invested cost and no transactions; it only ever receives the contributions a strategy assigns to it;
* it is never added to Holdings, valuation, Health, income, saved AI assessments or exports of the live portfolio, and every Lab view labels it hypothetical.

Evidence rules (the same as for held securities): a missing price or distribution is reported as missing and the strategies that need it are withheld;
nothing is estimated, defaulted or borrowed from a similar security.  Retrieval is an explicit, manual action (``retrieve``) through injected loaders, so typing
a ticker never contacts a provider; its history is stored in the existing security-evidence store and its profile here, both cached with their retrieval
time and source.  The loaders are the application's existing Yahoo adapter; no SEC, AI or paid source is involved.

Valuation date: ``retrieve(..., cutoff=)`` truncates the history to a common cutoff date so a hypothetical security is aligned with the stored evidence of the
current holdings; the price used for the starting yield is the last close on or before that date and the trailing-twelve-month distributions end on it.  The
registry records both dates, and ``alignment`` states when they differ from the holdings' evidence dates.
"""
from __future__ import annotations

import copy
import json
import math
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import lab_strategies as S
import security_evidence as V

DEFAULT_PATH = Path(__file__).resolve().parent / 'data' / 'hypothetical_securities.json'
VERSION = 1
ASSET_TYPES = ('ETF', 'Stock', 'REIT', 'Bond Fund', 'Mutual Fund', 'CEF')
TOTAL_RETURN_WINDOWS = (1, 3, 5, 10)
MAX_NAME = 120


class HypotheticalError(ValueError):
    """A registry operation was refused (invalid or unsupported input)."""


def default_path():
    return Path(os.environ.get('PORTFOLIO_LAB_HYPOTHETICAL_PATH') or DEFAULT_PATH)


def defaults():
    return dict(version=VERSION, securities={})


def _number(value, low=None, high=None):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float('inf'), float('-inf')):
        return None
    if (low is not None and number < low) or (high is not None and number > high):
        return None
    return number


def required_missing(record):
    """The evidence a projection cannot do without; an empty list means the security is usable.  Optional gaps are reported by ``limitations``."""
    missing = []
    if _number(record.get('price'), 0) in (None, 0):
        missing.append('a current price (last close on or before the valuation date)')
    if _number(record.get('annual_distribution_per_share'), 0) is None:
        missing.append('the trailing-twelve-month distribution per share (0 is valid for a non-payer; absence is not)')
    if record.get('asset_type') not in ASSET_TYPES:
        missing.append('an asset classification (%s)' % ', '.join(ASSET_TYPES))
    return missing


def limitations(record):
    """Optional evidence that is absent; the calculations that use it say so instead of assuming a value."""
    out = []
    if not record.get('history_stored'):
        out.append('No stored price/distribution history: the evidence-based method falls back to the scenario value for this security (labelled).')
    if record.get('asset_type') in ('ETF', 'Mutual Fund', 'Bond Fund', 'CEF') and not record.get('fund_sector_weights'):
        out.append('No fund sector weights: its exposure is reported as unresolved fund exposure, never assigned to a sector.')
    if record.get('expense_ratio') is None:
        out.append('Expense ratio unavailable from the provider.')
    return out


def derive(record):
    """Fill the derived fields (yield, status, missing, limitations) from the stored evidence; never invents a value."""
    out = copy.deepcopy(record)
    price, dps = _number(out.get('price'), 0), _number(out.get('annual_distribution_per_share'), 0)
    out['yield'] = (dps / price) if price and dps is not None else None
    out['missing'] = required_missing(out)
    out['status'] = 'usable' if not out['missing'] and out['yield'] is not None else 'incomplete'
    out['limitations'] = limitations(out)
    return out


EXPENSE_RATIO_UNIT = 'fraction'      # the ONE stored unit: 0.0003 means 0.03% of assets per year (converted from the provider's percent exactly once, at retrieval)


def expense_ratio_percent(fraction):
    """Presentation helper: the stored expense-ratio FRACTION (0.0003) as percentage points (0.03), converted exactly once; None stays None.  Every display (UI,
    Markdown, CSV, acceptance report) must go through this function or ``expense_ratio_text``; never format the stored fraction as a percentage directly (that printed
    0.0003 as '3.00%' in the rc1 acceptance narrative).  It is descriptive only: the projection engine never reads it because fund costs are already reflected in the
    historical prices and total returns the projections are built from, so subtracting it again would double count."""
    return None if fraction is None else float(fraction) * 100.0


def expense_ratio_text(fraction, places=2):
    percent = expense_ratio_percent(fraction)
    return 'Unavailable' if percent is None else '%.*f%%' % (places, percent)


def validate_record(record):
    """Clean one registry record or raise HypotheticalError.  Every number is range-checked; text is trimmed; nothing is repaired silently."""
    ticker = S.normalize_ticker(record.get('ticker'))
    if ticker is None:
        raise HypotheticalError('%r is not a valid ticker symbol.' % (record.get('ticker'),))
    clean = dict(ticker=ticker, name=' '.join(str(record.get('name') or '').split())[:MAX_NAME])
    asset = record.get('asset_type')
    if asset not in (None, '') and asset not in ASSET_TYPES:
        raise HypotheticalError('%s: unsupported asset classification %r.' % (ticker, asset))
    clean['asset_type'] = asset or None
    for key, low, high in (('price', 0, 1e7), ('annual_distribution_per_share', 0, 1e6), ('expense_ratio', 0, 0.2)):
        value = record.get(key)
        if value in (None, ''):
            clean[key] = None
            continue
        number = _number(value, low, high)
        if number is None:
            raise HypotheticalError('%s: %s must be a number between %s and %s.' % (ticker, key, low, high))
        clean[key] = number
    weights = record.get('fund_sector_weights')
    if weights:
        clean['fund_sector_weights'] = {str(k): _number(v, 0, 1) for k, v in dict(weights).items()}
        if any(v is None for v in clean['fund_sector_weights'].values()) or sum(clean['fund_sector_weights'].values()) > 1.05:
            raise HypotheticalError('%s: fund sector weights must be fractions between 0 and 1 summing to at most 1.' % ticker)
    else:
        clean['fund_sector_weights'] = None
    for key in ('sector', 'category', 'description', 'price_date', 'valuation_cutoff', 'source', 'retrieved_at', 'expense_source', 'provenance', 'entered_note'):
        if record.get(key) not in (None, ''):
            clean[key] = str(record[key])[:600]
    for key in ('source_urls', 'total_returns', 'ttm_payments', 'history_stored', 'alignment', 'retrieval', 'history_summary'):
        if key in record and record[key] is not None:
            clean[key] = copy.deepcopy(record[key])
    clean['provenance'] = clean.get('provenance') or 'provider'
    return clean


def load(path=None):
    """Tolerant read: a missing or damaged file is an empty registry (the Lab then behaves exactly as v2.3.7)."""
    try:
        data = json.loads(Path(path or default_path()).read_text(encoding='utf-8'))
        securities = {}
        for key, record in dict(data.get('securities') or {}).items():
            try:
                clean = validate_record(dict(record, ticker=record.get('ticker') or key))
                securities[clean['ticker']] = derive(clean)
            except HypotheticalError:
                continue                                          # one invalid record never hides the others
        return dict(version=VERSION, securities=securities)
    except (OSError, ValueError, TypeError, AttributeError):
        return defaults()


def save(registry, path=None):
    path = Path(path or default_path())
    securities = {t: validate_record(r) for t, r in dict((registry or {}).get('securities') or {}).items()}
    clean = dict(version=VERSION, securities={t: {k: v for k, v in r.items() if k not in ('yield', 'status', 'missing', 'limitations')} for t, r in securities.items()})
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix='.lab-hypothetical-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(clean, out, indent=1, sort_keys=True)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        finally:
            raise
    return dict(version=VERSION, securities={t: derive(r) for t, r in securities.items()})


def register(registry, record):
    """Add or replace one security (manual entry or a retrieved profile).  Returns a new registry; the caller saves it."""
    clean = derive(validate_record(record))
    out = copy.deepcopy(registry or defaults())
    out['securities'][clean['ticker']] = clean
    return out


def remove(registry, ticker, *, confirm=False):
    if not confirm:
        raise HypotheticalError('Removing a hypothetical security needs explicit confirmation.')
    out = copy.deepcopy(registry or defaults())
    out['securities'].pop(S.normalize_ticker(ticker) or '', None)
    return out


def usable_tickers(registry):
    return sorted(t for t, r in (registry or {}).get('securities', {}).items() if r.get('status') == 'usable')


def used_by(strategies, registry):
    """Hypothetical tickers that at least one compared strategy actually funds (amount > 0), in sorted order."""
    known = set((registry or {}).get('securities', {}))
    return sorted({t for s in (strategies or {}).values() for t, a in (s.get('amounts') or {}).items() if a and t in known})


def inputs_for(registry, tickers, held=()):
    """Projection inputs for hypothetical securities: ZERO value, ZERO income, ZERO cost (the position does not exist), plus the evidence-derived yield.

    A ticker that is actually held is never overridden (the holding wins and the registry record is ignored for it)."""
    out = {}
    for ticker in tickers:
        record = (registry or {}).get('securities', {}).get(ticker)
        if not record or ticker in held:
            continue
        kind = V.classify_security(dict(ticker=ticker, asset_type=record.get('asset_type'), company_name=record.get('name'), fund_category=record.get('category')),
                                   record.get('description') or '')
        out[ticker] = dict(ticker=ticker, value=0.0, income=0.0, cost=0.0, asset_type=record.get('asset_type') or 'Unclassified', sector=record.get('sector') or 'Unclassified',
                           employer=False, kind=kind['kind'], kind_basis=kind['basis'], hypothetical=True, **{'yield': record.get('yield')}, name=record.get('name'))
    return out


def fund_weights_for(registry, tickers):
    return {t: dict(registry['securities'][t]['fund_sector_weights']) for t in tickers
            if t in (registry or {}).get('securities', {}) and registry['securities'][t].get('fund_sector_weights')}


# ----------------------------------------------------------------------------------------------------------------------
# Explicit retrieval (never automatic)
# ----------------------------------------------------------------------------------------------------------------------
def _day(text):
    return datetime.fromisoformat(str(text)[:10]).date()


def trailing_distribution(dividends, cutoff):
    """(sum, count) of distributions paid in the 365 days ending on ``cutoff`` (inclusive).  Calendar-year totals would mix partial years."""
    start = cutoff - timedelta(days=365)
    paid = [float(a) for d, a in dividends if a and float(a) > 0 and start < _day(d) <= cutoff]
    return sum(paid), len(paid)


def total_return_windows(adjusted, cutoff, windows=TOTAL_RETURN_WINDOWS):
    """Annualised total return from the adjusted close (distributions included) over each window ending at the cutoff; a window longer than the stored history
    is reported unavailable, never shortened silently."""
    rows = sorted((_day(d), float(v)) for d, v in adjusted or [] if v is not None and float(v) > 0 and _day(d) <= cutoff)
    out = {}
    if not rows:
        return {str(w): dict(available=False, reason='no adjusted-close history') for w in windows}
    end_day, end_value = rows[-1]
    for w in windows:
        target = end_day - timedelta(days=round(365.25 * w))
        start = next(((d, v) for d, v in reversed(rows) if d <= target), None)
        if start is None or (target - start[0]).days > 10:
            out[str(w)] = dict(available=False, reason='history starts %s, after the %d-year window start %s' % (rows[0][0].isoformat(), w, target.isoformat()))
            continue
        years = (end_day - start[0]).days / 365.25
        out[str(w)] = dict(available=True, annualised=(end_value / start[1]) ** (1 / years) - 1, start_date=start[0].isoformat(), end_date=end_day.isoformat())
    return out


def retrieve(ticker, *, history_loader, profile_loader=None, cutoff=None, now=None, registry_path=None, evidence_path=None, asset_type=None):
    """EXPLICIT retrieval for one hypothetical security: one history call and (optionally) one profile call through the injected loaders.

    ``history_loader(ticker)`` -> (closes, dividends, adjusted_closes[, splits]) exactly like ``security_evidence.yahoo_history_loader``;
    ``profile_loader(ticker)`` -> dict(name, asset_type, sector, category, description, expense_ratio, expense_source, fund_sector_weights, source_urls).
    The history is stored in the evidence store (cached, with its retrieval time) and the profile in the registry.  A failed loader is reported and leaves any
    existing record untouched.  Returns dict(status, requests, record, issues)."""
    ticker = S.normalize_ticker(ticker)
    if ticker is None:
        raise HypotheticalError('Not a valid ticker symbol.')
    now = now or datetime.now(timezone.utc)
    requests, issues = [], []
    try:
        loaded = history_loader(ticker)
        requests.append(dict(kind='history', ticker=ticker, at=now.isoformat(), ok=True))
    except Exception as error:                                          # noqa: BLE001 - reported, never fatal, never stores a partial record
        return dict(status='failed', requests=[dict(kind='history', ticker=ticker, at=now.isoformat(), ok=False, error=type(error).__name__)], record=None,
                    issues=['History retrieval failed (%s); nothing was stored.' % type(error).__name__])
    closes, dividends, adjusted = loaded[0], loaded[1], loaded[2]
    splits = list(loaded[3]) if len(loaded) > 3 and loaded[3] else []
    dated = sorted(_day(d) for d, v in closes if v is not None and float(v) > 0)
    if not dated:
        return dict(status='failed', requests=requests, record=None, issues=['The provider returned no price history for %s; nothing was stored.' % ticker])
    last_available = dated[-1]
    cutoff_day = min(_day(cutoff), last_available) if cutoff else last_available
    closes_c = [(d, v) for d, v in closes if _day(d) <= cutoff_day]
    divs_c = [(d, v) for d, v in dividends if _day(d) <= cutoff_day]
    adj_c = [(d, v) for d, v in (adjusted or []) if _day(d) <= cutoff_day]
    price_day, price = max(((_day(d), float(v)) for d, v in closes_c if v is not None and float(v) > 0), key=lambda x: x[0])
    ttm, payments = trailing_distribution(divs_c, price_day)
    profile = {}
    if profile_loader is not None:
        try:
            profile = dict(profile_loader(ticker) or {})
            requests.append(dict(kind='profile', ticker=ticker, at=now.isoformat(), ok=True))
        except Exception as error:                                       # noqa: BLE001
            requests.append(dict(kind='profile', ticker=ticker, at=now.isoformat(), ok=False, error=type(error).__name__))
            issues.append('Profile retrieval failed (%s): name, classification, expense ratio and fund sector weights are unavailable.' % type(error).__name__)
    summary = V.summarize_history(closes_c, divs_c, adj_c)
    record_evidence = V.evidence_record(ticker, summary, retrieved_at=now.isoformat())
    record_evidence['splits'] = [dict(date=str(d)[:10], ratio=float(r), note=V._split_note(float(r))) for d, r in splits if _day(d) <= cutoff_day]
    record_evidence['valuation_cutoff'] = cutoff_day.isoformat()
    store = V.load_store(evidence_path)
    store['records'][ticker] = record_evidence
    V.save_store(store, evidence_path)
    alignment = None
    if cutoff and last_available > cutoff_day:
        alignment = 'History truncated at the common cutoff %s (the provider had data to %s) so this security is valued on the same date as the stored holdings evidence.' % (cutoff_day, last_available)
    elif cutoff and last_available < cutoff_day:
        alignment = 'The provider history ends %s, before the requested cutoff %s.' % (last_available, cutoff_day)
    record = dict(ticker=ticker, name=profile.get('name'), asset_type=asset_type or profile.get('asset_type'), sector=profile.get('sector'), category=profile.get('category'),
                  description=profile.get('description'), price=price, price_date=price_day.isoformat(), valuation_cutoff=cutoff_day.isoformat(), annual_distribution_per_share=ttm,
                  ttm_payments=payments, expense_ratio=profile.get('expense_ratio'), expense_ratio_unit=(EXPENSE_RATIO_UNIT if profile.get('expense_ratio') is not None else None), expense_source=profile.get('expense_source'),
                  fund_sector_weights=profile.get('fund_sector_weights'), source='Yahoo Finance (existing application adapter)', retrieved_at=now.isoformat(),
                  source_urls=list(profile.get('source_urls') or []), provenance='provider', history_stored=True, alignment=alignment,
                  total_returns=total_return_windows(adj_c, cutoff_day), retrieval=dict(requests=requests),
                  history_summary=dict(first_date=summary.get('first_date'), last_date=summary.get('last_date'), years_of_prices=summary.get('years_of_prices'),
                                       complete_dividend_years=summary.get('complete_dividend_years'), distribution_reductions=summary.get('distribution_reductions')))
    registry = load(registry_path)
    try:
        registry = register(registry, record)
    except HypotheticalError as error:
        return dict(status='failed', requests=requests, record=None, issues=issues + ['Profile rejected: %s' % error])
    saved = save(registry, registry_path)
    final = saved['securities'][ticker]
    if final['status'] != 'usable':
        issues.append('Incomplete: missing %s. Strategies that fund %s are withheld until this evidence exists.' % ('; '.join(final['missing']), ticker))
    return dict(status='retrieved' if final['status'] == 'usable' else 'incomplete', requests=requests, record=final, issues=issues + final['limitations'])


def common_cutoff(evidence_records):
    """The latest history date shared by the stored holdings evidence (the common valuation date a hypothetical security is aligned to); None without evidence."""
    dates = sorted({str((r or {}).get('last_date') or ((r or {}).get('history_summary') or {}).get('last_date') or '')[:10] for r in (evidence_records or {}).values()} - {''})
    return dates[-1] if dates else None


def yahoo_profile_loader(ticker):
    """Profile loader for ``retrieve``: the application's Yahoo adapter (called only from an explicit retrieval)."""
    from nicegui_app.services.yahoo import ticker_profile
    return ticker_profile(ticker)
