"""Explicit dividend intent and deterministic, provenance-bearing resolution.

Provider observations are estimates, never persisted as user overrides. Legacy
non-null overrides (including zero) remain manual until explicitly changed.
"""
from datetime import date, datetime, timedelta, timezone
from portfolio_derived import finite_float

# Canonical calendar for dividend freshness: UTC. Every machine-generated retrieval receipt is a timezone-aware UTC instant
# (nicegui_app/services/yahoo.py stores datetime.now(timezone.utc).isoformat()), so the receipt's calendar date and the
# evaluation date are both taken in UTC. The operating-system timezone is never consulted: a host in US Eastern time must not
# see a fresh receipt as "future-dated" between 7:00 PM and midnight. The two-calendar-day policy itself is unchanged.
STALE_AFTER_DAYS = 2


def utc_today():
    """Today's date in the canonical (UTC) calendar. Tests replace this single function to control the clock."""
    return datetime.now(timezone.utc).date()


def calendar_date(value):
    """Calendar date of a date, datetime or ISO string in the canonical calendar; raises ValueError if it is not one.

    Aware timestamps (a 'Z' suffix or any explicit offset) are converted to UTC first. A date-only value is already a calendar
    date. A naive timestamp has no source producing it for dividend receipts, so it is read as UTC (the canonical convention)."""
    if isinstance(value, datetime):
        return (value.astimezone(timezone.utc) if value.tzinfo is not None else value).date()
    if isinstance(value, date): return value
    if not isinstance(value, str): raise ValueError('Not a date or timestamp')
    text = value.strip()
    try: return date.fromisoformat(text) if len(text) == 10 else calendar_date(datetime.fromisoformat(text.replace('Z', '+00:00')))
    except TypeError: raise ValueError('Not a date or timestamp') from None


def dividend_mode(row):
    mode = str(row.get('dividend_mode') or '').strip().lower()
    if mode in ('automatic', 'manual'):
        return mode
    return 'manual' if finite_float(row.get('annual_div_per_share')) is not None else 'automatic'


def manual_dividend(row):
    return finite_float(row.get('annual_div_per_share')) if dividend_mode(row) == 'manual' else None


class DividendYieldMap(dict):
    """Keep the existing two-map market-data API, with separate raw evidence."""
    def __init__(self, *args, evidence=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.dividend_evidence = evidence or {}


def resolve_dividend(row, evidence=None, *, events=None, as_of=None):
    """Select annual per-share income without annualizing an unbound payment.

    Events must be the authenticated output of resolve_dividend_events, not raw
    provider status strings. Its conservative calculation guard wins over Yahoo.
    Yahoo history dates are ex dates, not proof of cash receipt.
    """
    evidence = evidence or {}
    result = dict(dividend_mode=dividend_mode(row), dividend_source='Unavailable',
                  dividend_method='No supported annual dividend information',
                  dividend_status='missing', dividend_basis='unavailable',
                  dividend_retrieved_at=evidence.get('retrieved_at'),
                  resolved_annual_div_per_share=None)

    def selected(value, source, method, basis, status='available'):
        result.update(resolved_annual_div_per_share=value, dividend_source=source,
                      dividend_method=method, dividend_basis=basis, dividend_status=status)
        return result

    if result['dividend_mode'] == 'manual':
        value = manual_dividend(row)
        return selected(value, 'Manual override', 'Intentional annual per-share override',
                        'manual', 'confirmed_zero' if value == 0 else 'available' if value is not None else 'missing')
    if events:
        value = finite_float(events.get('recurring_annual'))
        guard = finite_float(events.get('calculation_guard'))
        if value is not None or guard is not None:
            return selected(value if value is not None else guard, 'Verified dividend events',
                            'Authenticated recurring program resolution and suspension safeguards',
                            'forward', 'guarded' if value is None else 'available')
    try: now = calendar_date(as_of) if as_of is not None else utc_today()
    except ValueError: return result
    receipt = evidence.get('retrieved_at')
    if receipt:
        try:
            received = calendar_date(receipt)
            if (now - received).days > STALE_AFTER_DAYS or received > now:
                result['dividend_status'] = 'stale'
                return result
        except (TypeError, ValueError):
            return result
    info = evidence.get('info') or {}
    fund = str(info.get('quoteType', '')).upper() in ('ETF', 'MUTUALFUND') or str(row.get('asset_type', '')).lower() in ('etf', 'bond fund', 'cef')
    forward = finite_float(info.get('dividendRate'))
    trailing = finite_float(info.get('trailingAnnualDividendRate'))
    history = evidence.get('history') or []
    # Require a complete observation window, and exclude explicitly identified
    # special/capital-gain payments. Unclassified Yahoo cash distributions remain
    # a labeled trailing total; their recurring/tax components are not invented.
    start = evidence.get('history_start')
    if fund and start and date.fromisoformat(start) <= now - timedelta(days=365):
        payments = []
        for payment in history:
            day = date.fromisoformat(payment['date'])
            amount = finite_float(payment.get('amount'))
            if now - timedelta(days=365) < day <= now and amount is not None and amount > 0 and payment.get('kind') not in ('special', 'capital_gain'):
                payments.append(amount)
        if payments:
            return selected(sum(payments), 'Yahoo Finance distribution history',
                            'Trailing 365-day ex-date cash distributions; variable amounts, unclassified components may include specials/return of capital', 'trailing')
    candidates = ((trailing, 'trailingAnnualDividendRate', 'trailing'), (forward, 'dividendRate', 'forward')) if fund else ((forward, 'dividendRate', 'forward'), (trailing, 'trailingAnnualDividendRate', 'trailing'))
    for value, field, basis in candidates:
        if value is not None and value > 0:
            return selected(value, 'Yahoo Finance', 'Provider annual rate: ' + field, basis)
    # Only raw provider yield may support this fallback. A derived row yield is
    # deliberately never consulted, avoiding stale/circular income estimates.
    raw = finite_float(info.get('trailingAnnualDividendYield'))
    field = 'trailingAnnualDividendYield'
    if raw is not None:
        percent = raw * 100  # Yahoo trailing field is a fraction.
    else:
        percent = finite_float(info.get('dividendYield'))  # Yahoo current field is percent.
        field = 'dividendYield'
    price = finite_float(row.get('current_price'))
    if percent is not None and 0 < percent <= 50 and price is not None and price > 0:
        return selected(price * percent / 100, 'Yahoo Finance yield fallback',
                        'Current price multiplied by raw provider ' + field, 'trailing' if field.startswith('trailing') else 'forward')
    # Zero in a quote alone is not proof of a suspended/nonpaying program.
    return result
