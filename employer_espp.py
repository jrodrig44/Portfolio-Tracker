"""Employer-stock concepts, kept separate (v2.3.5).

Five different questions were previously answered by one flag (``espp_concentration_flag``), which is true only
while employer shares are currently owned.  They are independent facts:

* employer identification        - which security is the employer's (saved profile or holding flag)
* ESPP participation             - an active payroll purchase stream (contribution > 0 or an enabled plan)
* current employer-stock owned   - shares/value held today (may be zero)
* current employer concentration - held value as a share of the active portfolio (zero when nothing is held)
* future employer exposure       - exposure the active stream will rebuild at later purchases

An active ESPP with zero current shares stays *active*.  No position, value or income is manufactured for it.
"""
from __future__ import annotations

import math

PERIODS = 26
FREQUENCY_MONTHS = {'3_months': 3, '6_months': 6, '12_months': 12, 'approximately_every_6_months': 6,
                    'every_3_months': 3, 'quarterly': 3, 'semiannual': 6, 'semiannually': 6, 'annual': 12, 'annually': 12}
FREQUENCY_LABELS = {3: 'Every 3 months', 6: 'Every 6 months', 12: 'Every 12 months'}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _truthy(value):
    return str(value).strip().lower() in ('1', 'true', 'yes', 'y') if not isinstance(value, bool) else value


def purchase_frequency_months(row):
    """Configured purchase cadence in months, or None when it is not configured."""
    months = _num(row.get('espp_purchase_frequency_months'))
    if months in (3.0, 6.0, 12.0):
        return int(months)
    text = str(row.get('espp_purchase_frequency') or '').strip().lower().replace(' ', '_')
    return FREQUENCY_MONTHS.get(text)


def _percent(value):
    value = _num(value)
    if value is None:
        return None
    return value * 100.0 if 0 < value <= 1 else value


def espp_status(rows, profile=None):
    """Return the separated employer/ESPP facts.

    ``rows`` are metric records including a zero-share employer row when one exists (callers pass active
    rows plus the carried employer stream row).  ``profile`` is the saved Investor Profile; its employer
    ticker, ESPP contribution and discount are authoritative when saved.
    """
    profile = profile or {}
    rows = [dict(r) for r in rows or [] if isinstance(r, dict)]
    ticker = str(profile.get('employer_stock_ticker') or '').strip().upper() or None
    row = None
    if ticker:
        row = next((r for r in rows if str(r.get('ticker', '')).strip().upper() == ticker), None)
    else:
        row = next((r for r in rows if _truthy(r.get('employer_stock')) or _truthy(r.get('espp_enabled'))
                    or str(r.get('ticker', '')).strip().upper() == 'HD'), None)
        if row is not None:
            ticker = str(row.get('ticker', '')).strip().upper() or None
    row = row or {}
    contribution = _num(profile.get('espp_biweekly_contribution')) if profile.get('espp_biweekly_contribution') is not None else None
    if contribution is None:
        contribution = _num(row.get('espp_biweekly_contribution'))
    discount = _percent(profile.get('espp_discount_pct')) if profile.get('espp_discount_pct') is not None else None
    if discount is None:
        discount = _percent(row.get('espp_discount_pct'))
    months = purchase_frequency_months(row)
    enabled = _truthy(row.get('espp_enabled')) if row else False
    active = bool(ticker) and ((contribution or 0) > 0 or enabled)
    shares = _num(row.get('shares')) or 0.0
    held = [r for r in rows if (_num(r.get('shares')) or 0) > 0]
    portfolio_value = sum(_num(r.get('market_value')) or 0.0 for r in held)
    value = _num(row.get('market_value')) or 0.0 if shares > 0 else 0.0
    income = _num(row.get('annual_income')) or 0.0 if shares > 0 else 0.0
    portfolio_income = sum(_num(r.get('annual_income')) or 0.0 for r in held)
    holds = shares > 0
    concentration = value / portfolio_value * 100.0 if holds and portfolio_value > 0 else 0.0
    if not ticker:
        text = 'No employer stock identified.'
    elif active and holds:
        text = f'ESPP active; {ticker} is currently held ({concentration:.2f}% of portfolio value) and purchases continue.'
    elif active:
        text = f'ESPP active; no {ticker} shares are currently owned (0.00% current concentration). Future purchases will rebuild employer exposure.'
    elif holds:
        text = f'{ticker} is held ({concentration:.2f}% of portfolio value); no active ESPP contribution is configured.'
    else:
        text = f'{ticker} is identified as employer stock; no ESPP contribution is configured and no shares are owned.'
    return dict(
        employer_ticker=ticker,
        employer_identified=bool(ticker),
        espp_participation_active=active,
        espp_status='Active' if active else 'Not active',
        espp_contribution_biweekly=contribution if active or contribution is not None else None,
        espp_contribution_annual=contribution * PERIODS if contribution is not None else None,
        espp_discount_pct=discount,
        purchase_frequency_months=months,
        purchase_frequency_label=FREQUENCY_LABELS.get(months, 'Not configured') if months else 'Not configured',
        current_employer_shares=shares,
        current_employer_value=value,
        current_employer_income=income,
        holds_employer_stock=holds,
        current_employer_concentration_pct=concentration,
        current_employer_income_concentration_pct=income / portfolio_income * 100.0 if holds and portfolio_income > 0 else 0.0,
        future_employer_exposure=active,
        summary=text)


def espp_status_from_analysis(metrics, profile=None):
    """Convenience: active holdings plus any carried employer stream row, as used by contribution_context."""
    from portfolio_derived import active_holdings_frame
    attrs = dict(getattr(metrics, 'attrs', {}) or {})
    records = list(active_holdings_frame(metrics).to_dict(orient='records')) if len(metrics) else []
    records += [dict(r) for r in attrs.get('employer_stream_rows') or []]
    profile = profile if profile is not None else attrs.get('investor_contribution_profile')
    return espp_status(records, profile)
