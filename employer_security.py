"""Employer security evidence, independent of current share ownership (v2.3.5).

Closing an employer position removes its row from every *active* frame, which used to remove the only source of the
employer dividend yield and blocked all forward ESPP projections (``employer_purchase_dividend_yield``).  The resolved
price and dividend of the employer security are properties of the security, not of the holding, so they are read here
from the complete (pre-filter) metrics frame - the same frame that the existing Yahoo retrieval and cache already
populate for every saved ticker, including a zero-share one.  No new network path is added.
"""
from __future__ import annotations

from financial_calculation_common import number
from portfolio_derived import reliable_per_share_dividend


def material_evidence(evidence):
    """Price-free, timestamp-free view of employer dividend evidence for the freshness fingerprint (v2.3.5, comparison version 3).

    Quote movement (price, yield) is ordinary market movement; the identity, annual dividend, source, method and eligibility are
    material. Retrieval timestamps are deliberately absent so regenerated receipts never change the result.
    """
    evidence = evidence if isinstance(evidence, dict) else {}
    return dict(ticker=evidence.get('ticker'), eligibility=evidence.get('status') or 'unavailable',
                annual_dividend_per_share=evidence.get('annual_dividend_per_share'), source=evidence.get('source'),
                method=evidence.get('method'), dividend_status=evidence.get('dividend_status'))


def employer_security_evidence(metrics, ticker):
    """Verified price/dividend evidence for ``ticker`` or an explicit unavailable record (never a zero or invented yield)."""
    ticker = str(ticker or '').strip().upper()
    base = dict(ticker=ticker or None, status='unavailable', price=None, annual_dividend_per_share=None, dividend_yield=None,
                source=None, method=None, retrieved_at=None, reason=None, sector=None)
    if not ticker:
        return dict(base, reason='No employer security is configured.')
    try:
        records = metrics.to_dict(orient='records') if hasattr(metrics, 'to_dict') else list(metrics or [])
    except Exception:  # defensive: evidence is optional context
        records = []
    row = next((r for r in records if str(r.get('ticker', '')).strip().upper() == ticker), None)
    if row is None:
        return dict(base, reason=f'{ticker} has no saved security record to resolve market evidence from.')
    sector = row.get('sector') or row.get('Sector')
    sector = str(sector) if sector not in (None, '') and str(sector).strip().lower() not in ('unclassified', 'unknown', 'none', 'nan') else None
    base = dict(base, sector=sector)                         # the employer counts in its own economic sector (v2.3.6); None stays unavailable
    price = number(row.get('current_price'))
    dividend = reliable_per_share_dividend(row)
    if price is None or price <= 0:
        return dict(base, reason=f'No current {ticker} quote is available.')
    if dividend is None or dividend < 0:
        return dict(base, price=price, reason=f'No resolved annual dividend for {ticker} is available (resolution status: {row.get("dividend_status") or "unknown"}).')
    source = row.get('dividend_source')
    if not source or str(source).lower() in ('unavailable', 'none') :
        # A stored or defaulted number without provenance is not evidence.
        manual = str(row.get('dividend_mode') or '').lower() == 'manual'
        if not manual:
            return dict(base, price=price, reason=f'The {ticker} dividend has no recorded source.')
        source = 'Manual override'
    return dict(base, status='verified', dividend_status=row.get('dividend_status'), price=price, annual_dividend_per_share=float(dividend), dividend_yield=float(dividend) / price,
                source=str(source), method=str(row.get('dividend_method') or '') or None,
                retrieved_at=row.get('dividend_retrieved_at') or None, reason=None)
