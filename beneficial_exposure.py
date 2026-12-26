"""Shared custody-versus-beneficial portfolio exposure calculations."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
from portfolio_derived import active_holdings_frame, reliable_per_share_dividend


def _decimal(value: Any) -> Decimal | None:
    try:
        return None if value in (None, "") else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def hd_holding_quantity_scope(metrics: pd.DataFrame, hd_context: dict[str, Any] | None) -> str:
    """Identify an already-combined holding only from complete custody proof.

    Some existing holdings record the combined quantity, rather than Merrill
    custody alone. Do not subtract/add shares or reinterpret basis in those rows.
    Equality to a verified Merrill+Equate sum establishes the scope; arbitrary
    mismatches, missing checkpoints and incomplete reconciliation do not.
    The independent validator reconstructs these conditions separately.
    """
    if metrics.empty or 'ticker' not in metrics:return 'merrill_custody'
    rows=metrics[metrics['ticker'].astype(str).str.upper().eq('HD')]
    custody=((hd_context or {}).get('reconciliation') or {}).get('current_custody') or {}
    if len(rows)!=1 or not (hd_context or {}).get('available') or custody.get('reconciliation_complete') is not True:return 'merrill_custody'
    values=[_decimal(rows.iloc[0].get('shares'))]+[_decimal(custody.get(k)) for k in ('merrill_shares','equate_shares','combined_beneficial_shares')]
    if any(v is None or not v.is_finite() or v<0 for v in values):return 'merrill_custody'
    quantity,merrill,equate,combined=values;epsilon=Decimal('0.00000001')
    if abs(combined-merrill-equate)<=epsilon and abs(quantity-combined)<=epsilon and abs(quantity-merrill)>epsilon:return 'combined_beneficial'
    return 'merrill_custody'


def beneficial_hd_exposure(metrics: pd.DataFrame, hd_context: dict[str, Any] | None) -> dict[str, Any]:
    """Value external HD without changing the custody-oriented holdings data."""
    frame = metrics if isinstance(metrics, pd.DataFrame) else pd.DataFrame()
    tickers = frame["ticker"] if "ticker" in frame else pd.Series("", index=frame.index, dtype=str)
    hd_rows = frame[tickers.astype(str).str.upper().eq("HD")] if not frame.empty else frame
    custody_shares = _decimal(hd_rows.iloc[0].get("shares")) if not hd_rows.empty else Decimal("0")
    price = _decimal(hd_rows.iloc[0].get("current_price")) if not hd_rows.empty else None
    custody_value = _decimal(hd_rows.iloc[0].get("market_value")) if not hd_rows.empty else Decimal("0")
    custody = ((hd_context or {}).get("reconciliation") or {}).get("current_custody") or {}
    equate = _decimal(custody.get("equate_shares")) or Decimal("0")
    merrill = _decimal(custody.get("merrill_shares"))
    combined = _decimal(custody.get("combined_beneficial_shares"))
    reconciled = bool((hd_context or {}).get("available")) and custody.get("reconciliation_complete", True) and combined is not None
    # Holdings is custody-oriented. External Equate shares supplement portfolio
    # risk/value, while Merrill custody already present in Holdings is not added again.
    external_shares = equate if reconciled and (merrill is None or custody_shares == merrill) else Decimal("0")
    external_value = external_shares * price if price is not None else Decimal("0")
    custody_total = Decimal(str(pd.to_numeric(frame.get("market_value", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()))
    return {
        "holding_quantity_scope": hd_holding_quantity_scope(frame,hd_context),
        "custody_hd_shares": custody_shares,
        "equate_shares": equate,
        "merrill_shares": merrill if merrill is not None else custody_shares,
        "combined_beneficial_shares": combined if combined is not None else custody_shares,
        "hd_price": price,
        "custody_hd_market_value": custody_value,
        "external_hd_market_value": external_value,
        "combined_hd_market_value": (combined * price) if combined is not None and price is not None else custody_value,
        "custody_portfolio_value": custody_total,
        "total_beneficial_portfolio_value": custody_total + external_value,
        "supplemented": external_shares > 0,
    }


def beneficial_metrics_frame(metrics: pd.DataFrame, hd_context: dict[str, Any] | None) -> pd.DataFrame:
    """Active frame plus a carried zero-share employer (HD) payroll row.

    The carried row lives in ``attrs['employer_stream_rows']`` so contribution
    settings survive full liquidation without adding a position to any
    value, income, allocation or concentration calculation.
    """
    active = _beneficial_active_frame(metrics, hd_context)
    if isinstance(metrics, pd.DataFrame) and "ticker" in metrics:
        # HD, or whichever security the saved profile/holding flags mark as employer stock with an ESPP stream.
        tickers = metrics["ticker"].astype(str).str.upper()
        def flagged(column):
            if column not in metrics:
                return pd.Series(False, index=metrics.index)
            return metrics[column].fillna(False).astype(str).str.strip().str.lower().isin({"1", "true", "yes", "y"})
        employer = tickers.eq("HD") | flagged("employer_stock") | flagged("espp_enabled")
        held = set(active["ticker"].astype(str).str.upper()) if "ticker" in active else set()
        carried = metrics.loc[employer & ~tickers.isin(held)]
        if not carried.empty:
            active.attrs["employer_stream_rows"] = carried.head(1).to_dict(orient="records")
    return active


def _beneficial_active_frame(metrics: pd.DataFrame, hd_context: dict[str, Any] | None) -> pd.DataFrame:
    """Return active analysis positions after reconciling beneficial HD.

    Reconcile before filtering: zero Merrill custody may coexist with positive
    externally held Equate shares. Ordinary closed rows remain historical only.
    """
    frame = metrics.copy() if isinstance(metrics, pd.DataFrame) else pd.DataFrame()
    exposure = beneficial_hd_exposure(frame, hd_context)
    if frame.empty or not exposure["supplemented"]:
        return active_holdings_frame(frame)
    mask = frame["ticker"].astype(str).str.upper().eq("HD")
    if not mask.any():
        return active_holdings_frame(frame)
    index = frame.index[mask][0]
    new_shares = float(exposure["combined_beneficial_shares"])
    frame.at[index, "shares"] = new_shares
    frame.at[index, "market_value"] = float(exposure["combined_hd_market_value"])
    frame.at[index, "current_value"] = float(exposure["combined_hd_market_value"])
    if "annual_income" in frame:
        # Zero Merrill custody can coexist with Equate ownership. Resolve the
        # per-share dividend rather than scaling a zero custody income amount.
        dividend = reliable_per_share_dividend(frame.loc[index].to_dict())
        frame.at[index, "annual_income"] = new_shares * dividend if dividend is not None else None
    # Never imply a full combined unrealized result from Merrill-only basis.
    # Without complete Equate basis, retain the custody/known-basis unrealized value.
    external_basis = _decimal(((hd_context or {}).get("open_position") or {}).get("equate_cost_basis"))
    if external_basis is not None and "cost_basis" in frame:
        frame.at[index, "cost_basis"] = float(frame.at[index, "cost_basis"] or 0) + float(external_basis)
        frame.attrs["unrealized_gain_basis_scope"] = "combined_complete_basis"
    else:
        frame.attrs["unrealized_gain_basis_scope"] = "custody_only_known_basis"
    if external_basis is not None and "unrealized_gain" in frame and "cost_basis" in frame:
        frame.at[index, "unrealized_gain"] = float(frame.at[index, "market_value"] or 0) - float(frame.at[index, "cost_basis"] or 0)
    total = float(pd.to_numeric(frame["market_value"], errors="coerce").fillna(0).sum())
    if "portfolio_weight_pct" in frame:
        frame["portfolio_weight_pct"] = frame["market_value"] / total if total else 0.0
    return active_holdings_frame(frame)


__all__ = ["beneficial_hd_exposure", "beneficial_metrics_frame", "hd_holding_quantity_scope"]
