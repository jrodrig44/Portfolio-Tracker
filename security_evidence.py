"""Security-level evidence for projections (v2.3.6): classification, verified-history summaries and a local evidence store.

Rules the rest of the release relies on:

* Evidence is only ever *observed history* with its source, period and retrieval time.  A missing field stays missing
  (``None`` plus a reason); nothing here invents a growth rate.
* Observed history is not an expectation.  ``credibility_weight`` limits how much of a security's own history may move an
  assumption (never more than ``MAX_HISTORY_WEIGHT`` of the way from the scenario value).
* Price history uses the UNADJUSTED close and distributions are read separately, so a dividend is never both inside the
  price series and added again.  Adjusted-close "total return" is reported for context only and is never used as price growth.
* Retrieval is manual (the Analysis page button) through the application's existing Yahoo adapter; the pure functions below
  take their inputs as arguments and are fully offline-testable.
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / 'data' / 'security_projection_evidence.json'
MIN_PRICE_YEARS = 3.0
MIN_DIVIDEND_YEARS = 3
CUT_THRESHOLD = 0.05           # a year-over-year drop of more than 5 % in complete-year distributions is a reduction
MAX_HISTORY_WEIGHT = 0.5       # history never moves an assumption more than half way from the scenario value
FRESH_DAYS = 45
FUND_TYPES = ('ETF', 'Bond Fund', 'CEF', 'Mutual Fund', 'MUTUALFUND')

_COVERED_CALL = re.compile(r'covered[- ]call|buy[- ]write|option[- ]premium|equity[- ]linked|options? (?:overlay|strategy|income)|writes? (?:call|option)', re.I)
_FLOATING = re.compile(r'floating[- ]rate|floater|variable[- ]rate|\bfrn\b', re.I)


def classify_security(row, descriptive_text='', employer_ticker=None):
    """Application classification of what kind of income security this is.  Deterministic keyword/asset-type rules.

    Returns dict(kind, basis).  The kind only selects which *evaluation method* applies; it never creates a growth number."""
    ticker = str(row.get('ticker', '')).strip().upper()
    asset = str(row.get('asset_type') or '')
    text = ' '.join(str(x) for x in (descriptive_text, row.get('company_name') or '', row.get('fund_category') or ''))
    if asset == 'REIT':
        return dict(kind='reit', basis='asset type REIT')
    if asset == 'Bond Fund':
        if _FLOATING.search(text):
            return dict(kind='floating_rate_bond_fund', basis='bond fund described as floating-rate')
        return dict(kind='bond_fund', basis='asset type Bond Fund')
    if asset in FUND_TYPES:
        if _COVERED_CALL.search(text):
            return dict(kind='covered_call_fund', basis='fund description mentions an option-writing strategy')
        return dict(kind='equity_fund', basis='asset type %s' % asset)
    if employer_ticker and ticker == str(employer_ticker).upper():
        return dict(kind='employer_stock', basis='saved employer ticker')
    if asset == 'Stock':
        return dict(kind='stock', basis='asset type Stock')
    return dict(kind='unclassified', basis='asset type %s' % (asset or 'missing'))


# ----------------------------------------------------------------------------------------------------------------------
# History summaries (pure)
# ----------------------------------------------------------------------------------------------------------------------
def _parse(day):
    return datetime.fromisoformat(str(day)[:10])


def summarize_history(closes, dividends, adjusted_closes=None):
    """Summarize observed price and distribution history.

    ``closes``/``adjusted_closes``: list of (iso date, number); ``dividends``: list of (iso date, per-share amount)."""
    result = dict(price_cagr=None, price_cagr_reason=None, years_of_prices=None, first_date=None, last_date=None,
                  total_return_cagr=None, dividend_cagr=None, dividend_cagr_reason=None, complete_dividend_years=0, annual_distributions={},
                  distribution_reductions=0, last_reduction_year=None, reductions_detail=[], distribution_cv=None, payment_years=0)
    prices = sorted((_parse(d), float(v)) for d, v in closes if v is not None and not (isinstance(v, float) and math.isnan(v)) and float(v) > 0)
    if len(prices) >= 2:
        first, last = prices[0], prices[-1]
        years = (last[0] - first[0]).days / 365.25
        result.update(first_date=first[0].date().isoformat(), last_date=last[0].date().isoformat(), years_of_prices=years)
        if years >= MIN_PRICE_YEARS:
            result['price_cagr'] = (last[1] / first[1]) ** (1 / years) - 1
        else:
            result['price_cagr_reason'] = 'Less than %.0f years of price history (%.1f).' % (MIN_PRICE_YEARS, years)
        if adjusted_closes:
            adj = sorted((_parse(d), float(v)) for d, v in adjusted_closes if v is not None and float(v) > 0)
            if len(adj) >= 2 and years >= MIN_PRICE_YEARS:
                result['total_return_cagr'] = (adj[-1][1] / adj[0][1]) ** (1 / years) - 1       # context only, never used as price growth
    else:
        result['price_cagr_reason'] = 'No usable price history.'
    by_year, counts = {}, {}
    for day, amount in dividends:
        if amount is None or float(amount) <= 0:
            continue
        year = _parse(day).year
        by_year[year] = by_year.get(year, 0.0) + float(amount)
        counts[year] = counts.get(year, 0) + 1
    if prices:
        first_year, last_year = prices[0][0].year, prices[-1][0].year
        raw = {y: v for y, v in sorted(by_year.items()) if first_year < y < last_year}
    else:
        raw = {}
    # Payment-timing normalisation: a regular payer whose ex-date straddles a year boundary shows 11 or 13 payments in a calendar year, which
    # would read as a spurious cut or increase.  A complete year that differs from the typical payment count by exactly ONE is restated as
    # (average payment x typical count).  A larger difference (a genuine suspension or cut) is never smoothed.
    typical = sorted(counts[y] for y in raw)[len(raw) // 2] if raw else 0
    complete, normalised = {}, []
    for y, v in raw.items():
        if typical and abs(counts[y] - typical) == 1 and typical >= 4:
            complete[y] = v / counts[y] * typical
            normalised.append(y)
        else:
            complete[y] = v
    result['annual_distributions_raw'] = {str(y): v for y, v in raw.items()}
    result['timing_normalized_years'] = normalised
    result['typical_payments_per_year'] = typical
    result['annual_distributions'] = {str(y): v for y, v in complete.items()}
    result['complete_dividend_years'] = len(complete)
    result['payment_years'] = len([y for y in by_year])
    years_sorted = sorted(complete)
    if len(years_sorted) >= MIN_DIVIDEND_YEARS and complete[years_sorted[0]] > 0 and years_sorted[-1] - years_sorted[0] == len(years_sorted) - 1:
        span = years_sorted[-1] - years_sorted[0]
        endpoint = (complete[years_sorted[-1]] / complete[years_sorted[0]]) ** (1 / span) - 1
        result['dividend_cagr_endpoint'] = endpoint
        values = [complete[y] for y in years_sorted]
        if all(v > 0 for v in values):
            # log-linear trend over every complete year: one unusual first or last year cannot dominate the estimate
            n = len(values); xs = list(range(n)); ys = [math.log(v) for v in values]
            mx, my = sum(xs) / n, sum(ys) / n
            slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
            result['dividend_cagr'] = math.exp(slope) - 1
            result['dividend_growth_method'] = 'log-linear trend of calendar-year distributions (timing-normalised)'
        else:
            result['dividend_cagr'] = None
            result['dividend_cagr_reason'] = 'A complete year without distributions: no growth rate can be estimated (see suspensions).'
    else:
        result['dividend_cagr_reason'] = ('Fewer than %d consecutive complete calendar years of distributions.' % MIN_DIVIDEND_YEARS)
    for previous, current in zip(years_sorted, years_sorted[1:]):
        if current == previous + 1 and complete[current] < complete[previous] * (1 - CUT_THRESHOLD):
            result['distribution_reductions'] += 1
            result['last_reduction_year'] = current
            result['reductions_detail'].append(dict(year=current, change=complete[current] / complete[previous] - 1))
    if len(years_sorted) >= 2:
        values = [complete[y] for y in years_sorted]
        mean = sum(values) / len(values)
        if mean > 0:
            result['distribution_cv'] = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) / mean
    extended = _extended_history(prices, dividends, adjusted_closes)
    extended.pop('reductions_detail', None)
    result.update(extended)
    return result


WINDOWS = (1, 3, 5, 10)
SUSPENSION_GAP_FACTOR = 2.2          # a gap longer than 2.2 x the typical payment interval is reported as a suspension
SPECIAL_FACTOR = 1.8                 # a payment above 1.8 x the median payment is flagged as possibly special/irregular


def _window_start(last, years):
    return datetime.fromordinal(last.toordinal() - int(round(years * 365.25)))


def _yield_history(prices, pays):
    """Observed trailing-12-month distribution yield (distributions of the previous 365 days / that day's unadjusted close), sampled about monthly.
    An OBSERVATION used only to flag projected yields that leave the range the security has actually shown; never a forecast or a cap."""
    import bisect
    if not pays or not prices:
        return None
    pay_days = [d.toordinal() for d, _ in pays]
    cumulative, total = [], 0.0
    for _, amount in pays:
        total += amount
        cumulative.append(total)

    def trailing(day):
        hi = bisect.bisect_right(pay_days, day.toordinal())
        lo = bisect.bisect_right(pay_days, day.toordinal() - 365)
        return (cumulative[hi - 1] if hi else 0.0) - (cumulative[lo - 1] if lo else 0.0)
    start = prices[0][0].toordinal() + 365
    samples, last_taken = [], None
    for day, price in prices:
        if day.toordinal() < start or (last_taken is not None and day.toordinal() - last_taken < 30):
            continue
        samples.append(trailing(day) / price)
        last_taken = day.toordinal()
    if not samples:
        return None
    ordered = sorted(samples)
    return dict(minimum=ordered[0], median=ordered[len(ordered) // 2], maximum=ordered[-1], latest=samples[-1], samples=len(samples),
                basis='trailing 365-day distributions / unadjusted close, sampled about monthly after the first full year')


def _extended_history(prices, dividends, adjusted_closes):
    """Multi-period observations (1/3/5/10 years), derived total return, payment gaps/suspensions and special-payment flags.

    Everything here is an OBSERVATION of the retrieved history.  Windows shorter than the full history are only computed when the
    retrieved prices actually cover them; a window is never extrapolated or backfilled."""
    out = dict(windows={}, suspensions=[], special_payments=[], reductions_detail=[], total_return_cagr_derived=None, yield_history=None)
    if len(prices) < 2:
        return out
    last_date, last_price = prices[-1]
    pays = sorted((_parse(d), float(v)) for d, v in dividends if v is not None and float(v) > 0)
    out['yield_history'] = _yield_history(prices, pays)

    def reinvested_growth(start_idx):
        units, base = 1.0, prices[start_idx][1]
        closes = prices[start_idx:]
        dates = [d for d, _ in closes]
        import bisect
        for day, amount in pays:
            if day <= closes[0][0] or day > last_date:
                continue
            i = min(bisect.bisect_left(dates, day), len(closes) - 1)
            units *= 1 + amount / closes[i][1]
        return units * last_price / base

    adj = sorted((_parse(d), float(v)) for d, v in (adjusted_closes or []) if v is not None and float(v) > 0)
    for w in WINDOWS:
        start = _window_start(last_date, w)
        idx = next((i for i, (d, _) in enumerate(prices) if d >= start), None)
        entry = dict(years=w, covered=False)
        if idx is not None and (prices[idx][0] - start).days <= 45:
            first_date, first_price = prices[idx]
            span = (last_date - first_date).days / 365.25
            entry.update(covered=True, start=first_date.date().isoformat(), span_years=span)
            if span >= 0.5:
                entry['price_cagr'] = (last_price / first_price) ** (1 / span) - 1
                entry['total_return_cagr'] = reinvested_growth(idx) ** (1 / span) - 1
                trailing = sum(a for d, a in pays if first_date < d <= last_date)
                entry['distributions_per_share'] = trailing
                if adj:
                    j = next((k for k, (d, _) in enumerate(adj) if d >= first_date), None)
                    if j is not None:
                        entry['adjusted_close_total_return_cagr'] = (adj[-1][1] / adj[j][1]) ** (1 / span) - 1
                years = sorted({d.year for d, _ in pays if first_date.year < d.year < last_date.year})
                totals = {y: sum(a for d, a in pays if d.year == y) for y in years}
                entry['complete_years_in_window'] = len(years)
                if len(years) >= 2 and years[-1] - years[0] == len(years) - 1 and totals[years[0]] > 0:
                    entry['distribution_cagr'] = (totals[years[-1]] / totals[years[0]]) ** (1 / (years[-1] - years[0])) - 1
        out['windows'][str(w)] = entry
    if (prices[-1][0] - prices[0][0]).days / 365.25 >= 1:
        out['total_return_cagr_derived'] = reinvested_growth(0) ** (365.25 / (prices[-1][0] - prices[0][0]).days) - 1
    if len(pays) >= 3:
        gaps = [(b[0] - a[0]).days for a, b in zip(pays, pays[1:])]
        typical = sorted(gaps)[len(gaps) // 2]
        for index, ((a, b), gap) in enumerate(zip(zip(pays, pays[1:]), gaps)):
            # compare with the LOCAL payment rhythm (a fund that moved from monthly to quarterly payments has not suspended anything)
            neighbours = sorted(gaps[max(0, index - 3):index] + gaps[index + 1:index + 4]) or [typical]
            local = neighbours[len(neighbours) // 2]
            if local and gap > SUSPENSION_GAP_FACTOR * local:
                out['suspensions'].append(dict(after=a[0].date().isoformat(), resumed=b[0].date().isoformat(), gap_days=gap, typical_interval_days=local))
        recent = sorted(gaps[-4:])
        if recent and (last_date - pays[-1][0]).days > SUSPENSION_GAP_FACTOR * recent[len(recent) // 2]:
            out['suspensions'].append(dict(after=pays[-1][0].date().isoformat(), resumed=None, gap_days=(last_date - pays[-1][0]).days, typical_interval_days=recent[len(recent) // 2]))
        # A payment is flagged as possibly special/irregular only when it is well above the preceding regular level AND the next payment returns
        # to that level (a sustained increase, such as a dividend raise or a rate-driven floating payout, is not a special payment).
        for i in range(4, len(pays) - 1):
            recent = sorted(v for _, v in pays[max(0, i - 8):i])
            base = recent[len(recent) // 2]
            if base and pays[i][1] > SPECIAL_FACTOR * base and pays[i + 1][1] <= 1.2 * base:
                out['special_payments'].append(dict(date=pays[i][0].date().isoformat(), amount=pays[i][1], regular_level=base))
    return out


def evidence_record(ticker, summary, *, retrieved_at=None, source='Yahoo Finance price and distribution history', period='10y'):
    return dict(ticker=ticker, source=source, period_requested=period, retrieved_at=retrieved_at or datetime.now(timezone.utc).isoformat(),
                method='unadjusted close CAGR; calendar-year distribution CAGR over complete years', **summary)


def freshness(record, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        stamp = datetime.fromisoformat(str(record.get('retrieved_at')).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return 'unknown'
    age = (now - stamp).days
    return 'current' if 0 <= age <= FRESH_DAYS else 'stale'


def credibility_weight(years, history_years_for_full_weight=20.0):
    """How much of the way history may pull an assumption from the scenario value: years/20, capped at 50 %."""
    if years is None or years <= 0:
        return 0.0
    return min(MAX_HISTORY_WEIGHT, years / history_years_for_full_weight)


# ----------------------------------------------------------------------------------------------------------------------
# Local store (atomic JSON, outside the SQLite financial records)
# ----------------------------------------------------------------------------------------------------------------------
def default_path():
    """``PORTFOLIO_SECURITY_EVIDENCE_PATH`` (tests and relocated installs) or ``data/security_projection_evidence.json``."""
    return Path(os.environ.get('PORTFOLIO_SECURITY_EVIDENCE_PATH') or DEFAULT_PATH)


def load_store(path=None):
    """Read the evidence store.  A missing, unreadable, corrupt or malformed file yields an EMPTY store (never an exception, never partial
    garbage): records that are not objects are dropped individually so one bad record cannot hide the others."""
    path = Path(path or default_path())
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(version=1, records={})
    if not isinstance(data, dict) or not isinstance(data.get('records'), dict):
        return dict(version=1, records={})
    data['records'] = {str(k): v for k, v in data['records'].items() if isinstance(v, dict)}
    return data


def save_store(store, path=None):
    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix='.evidence-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(store, out, indent=1, sort_keys=True)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        finally:
            raise


MIN_REFRESH_INTERVAL_HOURS = 1.0


def _split_note(ratio):
    """Yahoo's unadjusted-for-dividends Close and its Dividends column are both restated for splits, so per-share prices and distributions stay
    consistent (no double counting).  A non-integer ratio usually records a spin-off or similar corporate action rather than a true split."""
    inverse = 1 / ratio if ratio and ratio < 1 else ratio
    if ratio and abs(inverse - round(inverse)) > 0.01:
        return 'Non-standard ratio (corporate action such as a spin-off): prices before this date are restated by the provider; review before relying on long-period price growth.'
    return 'Split/reverse split: prices and per-share distributions before this date are restated consistently by the provider.'


def refresh_evidence(tickers, loader, *, path=None, now=None, force=False, min_interval_hours=MIN_REFRESH_INTERVAL_HOURS):
    """Manual refresh.  ``loader(ticker)`` -> (closes, dividends, adjusted_closes[, splits]); failures are recorded per ticker and never raise.

    * A ticker whose evidence was retrieved less than ``min_interval_hours`` ago is NOT requested again (``force=True`` overrides), so repeated
      clicks cannot generate repeated provider calls.
    * Existing evidence for a ticker is kept when its refresh fails (with the failure noted, original retrieval time unchanged), never
      replaced by an empty record."""
    store = load_store(path)
    now = now or datetime.now(timezone.utc)
    outcome = {}
    for ticker in tickers:
        existing = store['records'].get(ticker)
        if existing and not force:
            try:
                age = (now - datetime.fromisoformat(str(existing.get('retrieved_at')).replace('Z', '+00:00'))).total_seconds() / 3600
            except (TypeError, ValueError):
                age = None
            if age is not None and 0 <= age < min_interval_hours and not existing.get('last_refresh_failure'):
                outcome[ticker] = 'skipped: retrieved %.0f minutes ago' % (age * 60)
                continue
        try:
            loaded = loader(ticker)
            closes, dividends, adjusted = loaded[0], loaded[1], loaded[2]
            splits = list(loaded[3]) if len(loaded) > 3 and loaded[3] else []
            summary = summarize_history(closes, dividends, adjusted)
            record = evidence_record(ticker, summary, retrieved_at=now.isoformat())
            record['splits'] = [dict(date=str(d)[:10], ratio=float(r), note=_split_note(float(r))) for d, r in splits]
            store['records'][ticker] = record
            outcome[ticker] = 'refreshed'
        except Exception as error:                                   # noqa: BLE001 - provider failures are reported, not fatal
            outcome[ticker] = 'failed: %s' % type(error).__name__
            if ticker in store['records']:
                store['records'][ticker]['last_refresh_failure'] = outcome[ticker]
    save_store(store, path)
    return outcome


def yahoo_history_loader(ticker):
    """Default loader: the application's existing Yahoo adapter, 10 years, unadjusted so distributions stay separate."""
    from nicegui_app.services.yahoo import ticker_price_history
    frame = ticker_price_history(ticker, '10y')
    closes = [(str(i)[:10], v) for i, v in frame['Close'].items()] if 'Close' in frame else []
    adjusted = [(str(i)[:10], v) for i, v in frame['Adj Close'].items()] if 'Adj Close' in frame else None
    dividends = [(str(i)[:10], v) for i, v in frame['Dividends'].items() if v and v > 0] if 'Dividends' in frame else []
    splits = [(str(i)[:10], v) for i, v in frame['Stock Splits'].items() if v and v > 0] if 'Stock Splits' in frame else []
    return closes, dividends, adjusted, splits
