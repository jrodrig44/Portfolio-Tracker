"""Demand-driven Yahoo adapters; cache receipt metadata adds no network work."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any
from datetime import datetime, timezone, timedelta
import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFDataException
from network_diagnostics import diagnostic, network_operation

from nicegui_app.services.configuration import (
    DIVIDEND_TIMING_CACHE_TTL_SECONDS,
    FUND_SECTOR_WEIGHTS_CACHE_TTL_SECONDS,
    HISTORICAL_CONTEXT_CACHE_TTL_SECONDS,
    INVESTMENT_INTELLIGENCE_CACHE_TTL_SECONDS,
    PRICE_CACHE_TTL_SECONDS,
    YAHOO_METADATA_CACHE_TTL_SECONDS,
)
from portfolio_analysis import FUND_ASSET_TYPES, canonical_asset_type, resolve_fund_lookthrough

# Prices are intentionally short-lived; metadata, historical context, fund
# look-through, and Investment Intelligence are costlier enrichment with longer
# independent lifetimes. Keeping cache families distinct ensures a routine or
# forced price refresh does not silently fan out into every Yahoo endpoint.
_cache: dict[tuple[str,str],tuple[float,Any]]={}
_dividend_receipts = {}
_fund_receipts = {}
LOGGER = logging.getLogger("portfolio_tracker")
# Outcome of the last explicit sector-weight lookup per fund. 'available' (a receipt exists), 'unavailable' (Yahoo answered and supplies no
# sector weights, e.g. bond funds) and 'failed' (a temporary retrieval error). Bounded recheck policy: a confirmed-unavailable fund is not asked
# again for 24 hours and a failed one is not retried for 5 minutes, so repeated manual runs cannot hammer Yahoo. Outcomes never extend a receipt.
SECTOR_UNAVAILABLE_RECHECK_SECONDS = 86400.0
SECTOR_FAILURE_BACKOFF_SECONDS = 300.0
_sector_outcomes: dict[str, dict[str, Any]] = {}
YAHOO_PRICE_REQUEST_TIMEOUT_SECONDS = 10.0


def _cached(key:tuple[str,str],loader,ttl:float):
    now=time.monotonic(); existing=_cache.get(key)
    if existing and now-existing[0]<ttl:
        diagnostic("yahoo_cache_hit", cache_family=key[1])
        return existing[1]
    with network_operation("yahoo_" + key[1]):
        value=loader()
    if key[1]=='fund_sector_weights':
        # An empty/failed refresh is not a new supporting observation. Keep the
        # last successful value with its old receipt; eligibility still expires.
        if not value and existing and existing[1]: return existing[1]
        if value:
            _fund_receipts[key[0]]=datetime.now(timezone.utc)
            now=time.monotonic()
    _cache[key]=(now,value);return value


def clear_market_data_cache() -> None:
    """Clear NiceGUI's in-process Yahoo cache for an explicit fresh preparation run."""
    _cache.clear()
    _dividend_receipts.clear()
    _fund_receipts.clear()
    _sector_outcomes.clear()


def close_yahoo_sessions() -> int:
    """Close the HTTP session(s) yfinance keeps open for the life of the process.

    yfinance owns a process-wide ``YfData`` singleton whose session pools keep-alive HTTPS connections; this
    application never created or closed it. Only an *existing* instance is closed (none is created), so this
    performs no network work and is a no-op when Yahoo was never contacted. Returns the number closed.
    """
    try:
        from yfinance.data import YfData
    except Exception:
        return 0
    closed = 0
    for instance in list(getattr(type(YfData), "_instances", {}).values()):
        session = getattr(instance, "_session", None)
        close = getattr(session, "close", None)
        if callable(close):
            try:
                close()
                closed += 1
            except Exception:
                LOGGER.warning("A Yahoo HTTP session did not close cleanly during shutdown.")
    return closed


def clear_price_cache() -> None:
    """Invalidate prices without turning a market refresh into enrichment calls."""
    for key in [key for key in _cache if key[1] == "prices"]:
        _cache.pop(key, None)


def ticker_price_history(ticker: str, period: str, interval: str = "1d") -> pd.DataFrame:
    """Load on-demand daily history through the application's Yahoo adapter."""
    return yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)


def record_sector_outcome(ticker: str, status: str, detail: str = "") -> None:
    _sector_outcomes[ticker] = dict(status=status, checked_at=datetime.now(timezone.utc).isoformat(), detail=detail)


def sector_outcomes() -> dict[str, dict[str, Any]]:
    return {k: dict(v) for k, v in _sector_outcomes.items()}


def sector_lookup_allowed(ticker: str, now: datetime | None = None) -> bool:
    """False while a confirmed-unavailable (24 h) or failed (5 min) outcome is still inside its bounded recheck window."""
    outcome = _sector_outcomes.get(ticker)
    if not outcome or outcome["status"] not in ("unavailable", "failed"): return True
    age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(outcome["checked_at"])).total_seconds()
    return age >= (SECTOR_UNAVAILABLE_RECHECK_SECONDS if outcome["status"] == "unavailable" else SECTOR_FAILURE_BACKOFF_SECONDS)


def ticker_profile(ticker: str) -> dict[str, Any]:
    """On-demand profile of ONE security for the Strategy Lab's explicit hypothetical-security retrieval: name, type, category, expense ratio and fund sector weights.

    Makes provider requests (``info`` and, for funds, ``funds_data``) only when called; never from a render or a keystroke.  ``netExpenseRatio`` is reported by Yahoo in
    PERCENT (0.03 means 0.03%), so it is converted to a fraction here.  Missing pieces are simply absent from the result (never filled in).
    """
    proxy = yf.Ticker(ticker)
    info = proxy.info or {}
    quote_type = str(info.get("quoteType") or "").upper()
    out: dict[str, Any] = dict(name=info.get("longName") or info.get("shortName"), quote_type=quote_type, category=info.get("category"), legal_type=info.get("legalType"),
                               source_urls=[f"https://finance.yahoo.com/quote/{ticker}", f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{ticker}"])
    if quote_type == "ETF":
        out["asset_type"] = "ETF"
    elif quote_type == "MUTUALFUND":
        out["asset_type"] = "Mutual Fund"
    ratio = info.get("netExpenseRatio")
    if ratio is None:
        ratio = info.get("annualReportExpenseRatio")
        ratio = ratio * 100.0 if isinstance(ratio, (int, float)) and ratio < 0.2 else ratio     # annualReportExpenseRatio is already a fraction
    if isinstance(ratio, (int, float)) and ratio >= 0:
        out["expense_ratio"] = float(ratio) / 100.0
        out["expense_source"] = "Yahoo Finance netExpenseRatio (provider-reported)"
    if quote_type in ("ETF", "MUTUALFUND"):
        try:
            raw = getattr(proxy.funds_data, "sector_weightings", None)
            if hasattr(raw, "items"):
                out["fund_sector_weights"] = {str(k): float(v) for k, v in raw.items()}
        except Exception:                                                  # noqa: BLE001 - optional look-through; absence is reported as missing evidence
            LOGGER.info("Fund sector weights unavailable for %s.", ticker)
    return out


def _load_fund_sector_weights(ticker: str, proxy: Any, asset_type: object) -> dict[str, float]:
    """Return optional fund look-through data only for classified fund holdings."""
    if canonical_asset_type(asset_type) not in FUND_ASSET_TYPES:
        return {}
    try:
        funds_data = getattr(proxy, "funds_data", None)
        raw = getattr(funds_data, "sector_weightings", None) if funds_data is not None else None
    except YFDataException:
        LOGGER.info("Fund sector weights unavailable for %s; continuing without fund look-through.", ticker)
        return {}
    return dict(raw) if hasattr(raw, "items") else {}


def _fund_sector_weights(ticker: str, proxy: Any, asset_type: object) -> dict[str, float]:
    """One fund's sector weights under the shared freshness, unavailable-recheck and failure-backoff policy.

    Shared by the explicit Yahoo Intelligence package and the sector-only renewal so both behave identically:
    a fresh cache entry makes no request; a confirmed-unavailable fund is not asked again for 24 hours; a failed
    request is not retried for 5 minutes; a failure keeps the earlier evidence with its ORIGINAL receipt.
    """
    def load_fund_weights(p=proxy):
        return _load_fund_sector_weights(ticker, p, asset_type)
    if canonical_asset_type(asset_type) not in FUND_ASSET_TYPES:
        return _cached((ticker,"fund_sector_weights"),load_fund_weights,FUND_SECTOR_WEIGHTS_CACHE_TTL_SECONDS)   # non-funds: unchanged (loader returns {})
    if not sector_lookup_allowed(ticker):
        return (_cache.get((ticker,"fund_sector_weights")) or (0,{}))[1] or {}     # inside a bounded recheck window: no request
    try:
        weights=_cached((ticker,"fund_sector_weights"),load_fund_weights,FUND_SECTOR_WEIGHTS_CACHE_TTL_SECONDS)
    except Exception as exc:
        LOGGER.warning("Fund sector weights could not be retrieved for %s (%s); existing evidence, if any, keeps its original receipt.", ticker, type(exc).__name__)
        record_sector_outcome(ticker, "failed", type(exc).__name__)
        return (_cache.get((ticker,"fund_sector_weights")) or (0,{}))[1] or {}
    if weights: record_sector_outcome(ticker, "available")
    else:
        record_sector_outcome(ticker, "unavailable", "Provider returned no sector weights")
        LOGGER.info("Fund sector weights confirmed unavailable for %s; rechecked after %.0f hours.", ticker, SECTOR_UNAVAILABLE_RECHECK_SECONDS/3600)
    return weights


# ---- v2.3.4: sector-only renewal (no prices, no Ticker.info, no history, no intelligence) -------------------------------
_SECTOR_RENEWAL_LOCK = threading.Lock()
_sector_request_count = 0  # requests actually issued by the sector-only path (diagnostics/tests)


def active_fund_tickers(source: Any) -> list[tuple[str, str]]:
    """(ticker, asset_type) of every active fund in a metrics frame or a list of holding rows."""
    rows = source.to_dict(orient="records") if hasattr(source, "to_dict") else list(source or [])
    found: dict[str, str] = {}
    for row in rows:
        ticker = str(row.get("ticker") or "").strip().upper()
        try:
            active = float(row.get("shares") or 0) > 0
        except (TypeError, ValueError):
            active = False
        if ticker and active and canonical_asset_type(row.get("asset_type")) in FUND_ASSET_TYPES:
            found[ticker] = str(row.get("asset_type"))
    return sorted(found.items())


def _sector_entry_fresh(ticker: str) -> bool:
    entry = _cache.get((ticker, "fund_sector_weights"))
    return bool(entry and entry[1] and time.monotonic() - entry[0] < FUND_SECTOR_WEIGHTS_CACHE_TTL_SECONDS)


def sector_renewal_due(source: Any) -> list[str]:
    """Funds whose sector evidence is missing or expired AND may be requested now (read-only, no network)."""
    due = []
    for ticker, _asset in active_fund_tickers(source):
        if not _sector_entry_fresh(ticker) and sector_lookup_allowed(ticker):
            due.append(ticker)
    return due


def cached_fund_sector_package(source: Any) -> dict[str, Any]:
    """Current process-cache view of fund sector evidence with original receipts; never touches the network."""
    from fund_exposure_policy import ScopedFundWeights
    weights, metadata = {}, {}
    for ticker, _asset in active_fund_tickers(source):
        entry = _cache.get((ticker, "fund_sector_weights"))
        receipt = _fund_receipts.get(ticker)
        if entry and entry[1] and receipt:
            weights[ticker] = dict(entry[1])
            metadata[ticker] = dict(source="Yahoo Finance", retrieved_at=receipt.isoformat(), weight_unit="fraction")
    scoped = ScopedFundWeights(weights, metadata)
    scoped.outcomes = sector_outcomes()
    return {"fund_weights": scoped, "fund_weight_metadata": metadata,
            "sector_source_outcomes": sector_outcomes()}


def refresh_fund_sector_weights(source: Any) -> dict[str, Any]:
    """Renew only missing/expired fund sector weights, once, however many callers ask at the same time.

    The single lock serializes the background worker, Refresh Data and page start-up. The second caller finds the
    first caller's fresh cache entry (the one-hour policy) and issues no request. Nothing but ``funds_data`` is read:
    no prices, no Ticker.info, no history and no Yahoo Intelligence. Returns the cached package afterwards.
    """
    global _sector_request_count
    if sector_renewal_due(source):
        with _SECTOR_RENEWAL_LOCK:
            for ticker, asset_type in active_fund_tickers(source):
                if _sector_entry_fresh(ticker) or not sector_lookup_allowed(ticker):
                    continue
                _sector_request_count += 1
                with network_operation("yahoo_fund_sector_renewal"):
                    _fund_sector_weights(ticker, yf.Ticker(ticker), asset_type)
    return cached_fund_sector_package(source)



def current_market_data(tickers:list[str]|tuple[str,...])->tuple[dict[str,float],dict[str,float]]:
    """Match Streamlit's batched current-price and Yahoo yield interpretation."""
    normalized=tuple(sorted({str(t or "").strip().upper() for t in tickers if str(t or "").strip()}))
    if not normalized:return {},{}
    def prices_loader():
        output={ticker:0.0 for ticker in normalized}
        try:
            history=yf.download(
                list(normalized),
                period="5d",
                interval="1d",
                auto_adjust=False,
                progress=False,
                group_by="column",
                threads=True,
                timeout=YAHOO_PRICE_REQUEST_TIMEOUT_SECONDS,
            )
            if isinstance(history,pd.DataFrame) and not history.empty:
                if isinstance(history.columns,pd.MultiIndex):
                    for ticker in normalized:
                        candidates=[column for column in history.columns if "CLOSE" in [str(part).upper() for part in column] and ticker in [str(part).upper() for part in column]]
                        if candidates:
                            values=pd.to_numeric(history[candidates[0]],errors="coerce").dropna()
                            if not values.empty:output[ticker]=float(values.iloc[-1])
                elif len(normalized)==1 and "Close" in history:
                    values=pd.to_numeric(history["Close"],errors="coerce").dropna()
                    if not values.empty:output[normalized[0]]=float(values.iloc[-1])
        except Exception as exc:
            diagnostic("yahoo_prices_failed", error_type=type(exc).__name__)
        diagnostic("yahoo_prices_result", requested_count=len(normalized),
                   valid_count=sum(value > 0 for value in output.values()))
        return output
    prices=_cached(("|".join(normalized),"prices"),prices_loader,PRICE_CACHE_TTL_SECONDS)
    from portfolio_dividends import DividendYieldMap
    yields=DividendYieldMap()
    for ticker in normalized:
        try:
            def load_info(t=ticker):
                result = yf.Ticker(t).info or {}
                _dividend_receipts[t] = datetime.now(timezone.utc)
                return result
            info=_cached((ticker,"info"),load_info,YAHOO_METADATA_CACHE_TTL_SECONDS)
            receipt = _dividend_receipts.get(ticker, datetime.now(timezone.utc))
            evidence = dict(info=dict(info), retrieved_at=receipt.isoformat())
            if str(info.get('quoteType', '')).upper() in ('ETF', 'MUTUALFUND'):
                try:
                    history = _cached((ticker, 'dividend_timing_history'), lambda t=ticker: yf.Ticker(t).history(period='2y', auto_adjust=False), DIVIDEND_TIMING_CACHE_TTL_SECONDS)
                    if isinstance(history, pd.DataFrame) and not history.empty and 'Dividends' in history:
                        evidence['history_start'] = history.index.min().date().isoformat()
                        evidence['history'] = [dict(date=day.date().isoformat(), amount=float(amount)) for day, amount in history['Dividends'].items() if amount > 0]
                except Exception:
                    pass
            yields.dividend_evidence[ticker] = evidence
            raw=info.get("trailingAnnualDividendYield")
            fallback=info.get("dividendYield")
            if raw is None or (raw in {0,0.0} and fallback not in {None,0,0.0}):raw=fallback
            value=max(float(raw or 0.0),0.0)
            if value<=1:value*=100.0
            yields[ticker]=0.0 if value>50 else value
        except Exception:
            yields[ticker]=0.0
    return dict(prices),yields


def yahoo_intelligence_package(metrics:pd.DataFrame)->dict[str,Any]:
    """Load optional, cached Yahoo intelligence for an explicit UI/export path.

    This is distinct from current market prices and from Supplemental AI
    Research. Callers must not invoke it merely because a page rendered.
    """
    intelligence=[]; dividend_metadata=[]; historical=[]; fund_weights={}; fund_weight_metadata={}; analysis_provenance={}; monthly={month:0.0 for month in ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec")}
    from portfolio_derived import active_holdings_frame
    for row in active_holdings_frame(metrics).to_dict(orient="records"):
        ticker=str(row.get("ticker","")).upper(); proxy=yf.Ticker(ticker)
        def load_intelligence(p=proxy, source=row):
            info=p.info or {}
            raw_yield=info.get("trailingAnnualDividendYield")
            if raw_yield is None or (raw_yield in {0,0.0} and info.get("dividendYield") not in {None,0,0.0}):raw_yield=info.get("dividendYield")
            try:
                dividend_yield=max(float(raw_yield or 0.0),0.0)
                if dividend_yield<=1:dividend_yield*=100.0
                if dividend_yield>50:dividend_yield=0.0
            except (TypeError,ValueError):dividend_yield=0.0
            return {"ticker":ticker,"asset_type":source.get("asset_type"),"sector":info.get("sector") or source.get("sector"),"quote_type":info.get('quoteType'),"fund_category":info.get('category'),"market_cap":info.get("marketCap"),"trailing_pe":info.get("trailingPE"),"analyst_target":info.get("targetMeanPrice"),"dividend_yield_pct":dividend_yield,"dividend_rate":info.get("dividendRate"),"trailing_annual_dividend_rate":info.get("trailingAnnualDividendRate"),"payout_ratio":info.get("payoutRatio"),"ex_dividend_date":info.get("exDividendDate"),"five_year_avg_dividend_yield_pct":info.get("fiveYearAvgDividendYield")}
        intelligence_record=_cached((ticker,"investment_intelligence"),load_intelligence,INVESTMENT_INTELLIGENCE_CACHE_TTL_SECONDS)
        # Copy cached facts before adding receipt provenance. Fund category and
        # quote type support economic (not legal) exposure review of bond ETFs.
        intelligence_record=dict(intelligence_record)
        cached_info=_cache.get((ticker,'investment_intelligence'),(time.monotonic(),None))[0]
        analysis_provenance[ticker]=dict(source='Yahoo Finance',quote_type=intelligence_record.get('quote_type'),
            fund_category=intelligence_record.get('fund_category'),
            retrieved_at=(datetime.now(timezone.utc)-timedelta(seconds=max(0,time.monotonic()-cached_info))).isoformat())
        # Preserve the excluded Yahoo table's exact existing visible columns.
        intelligence.append({k:v for k,v in intelligence_record.items() if k not in ('quote_type','fund_category','retrieved_at')})
        dividend_metadata.append({"ticker":ticker,"source":"Yahoo Finance","data_type":"current_dividend_data","method":"Cached Ticker.info values used by the explicitly loaded Yahoo intelligence package","dividend_yield_pct":intelligence_record.get("dividend_yield_pct"),"dividend_rate":intelligence_record.get("dividend_rate"),"trailing_annual_dividend_rate":intelligence_record.get("trailing_annual_dividend_rate"),"payout_ratio":intelligence_record.get("payout_ratio"),"ex_dividend_date":intelligence_record.get("ex_dividend_date"),"five_year_avg_dividend_yield_pct":intelligence_record.get("five_year_avg_dividend_yield_pct")})
        context_history=_cached((ticker,"historical_context_history"),lambda p=proxy: p.history(period="2y"),HISTORICAL_CONTEXT_CACHE_TTL_SECONDS)
        if isinstance(context_history,pd.DataFrame) and not context_history.empty:
            start=float(context_history["Close"].iloc[0]);end=float(context_history["Close"].iloc[-1]);historical.append({"ticker":ticker,"start_price":start,"end_price":end,"return_pct":((end/start)-1)*100 if start else 0})
        dividend_history=_cached((ticker,"dividend_timing_history"),lambda p=proxy: p.history(period="2y"),DIVIDEND_TIMING_CACHE_TTL_SECONDS)
        if isinstance(dividend_history,pd.DataFrame) and not dividend_history.empty:
            if "Dividends" in dividend_history:
                dividends=dividend_history[dividend_history["Dividends"]>0]["Dividends"]
                counts=dividends.groupby(dividends.index.month).sum(); total=float(counts.sum())
                if total>0:
                    for month,value in counts.items():monthly[list(monthly)[int(month)-1]]+=float(row.get("annual_income",0) or 0)*float(value)/total
        weights=_fund_sector_weights(ticker, proxy, row.get("asset_type"))
        if weights:
            fund_weights[ticker]=weights
            # Expose cache receipt time, not a fabricated issuer publication
            # date. Cache lifetime and request scheduling are unchanged.
            cached_at=_cache.get((ticker,'fund_sector_weights'),(time.monotonic(),None))[0]
            receipt=_fund_receipts.setdefault(ticker,datetime.now(timezone.utc)-timedelta(seconds=max(0,time.monotonic()-cached_at)))
            fund_weight_metadata[ticker]=dict(source='Yahoo Finance',retrieved_at=receipt.isoformat(),weight_unit='fraction')
    from fund_exposure_policy import ScopedFundWeights
    fund_weights=ScopedFundWeights(fund_weights,fund_weight_metadata)
    fund_weights.outcomes=sector_outcomes()
    resolved=resolve_fund_lookthrough(metrics,fund_weights)
    return {"sector_source_outcomes":sector_outcomes(),"investment_intelligence":intelligence,"dividend_metadata":dividend_metadata,"lookthrough":resolved["records"],"unresolved_lookthrough":resolved["unresolved_records"],"fund_lookthrough":resolved,"fund_weights":fund_weights,"fund_weight_metadata":fund_weight_metadata,"analysis_provenance":analysis_provenance,"seasonality":{"monthly_income":monthly,"chart_available":any(monthly.values()),"message":"Estimated distribution of current annual portfolio income based on available historical dividend timing."},"historical_context":historical}
