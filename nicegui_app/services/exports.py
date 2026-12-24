"""Shared exports and read-only cached enrichment, including Analysis provenance."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import pandas as pd

from portfolio_export import build_export_package, build_export_payload as shared_build_export_payload


def yahoo_export_enrichment(
    yahoo_package: dict[str, Any] | None,
    supplemental_research: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
    """Map already-loaded optional enrichment into the shared export contract.

    Export preparation is strict about surprise network work: absent cached
    Yahoo data is reported rather than fetched. Supplemental Research remains
    distinguishable from Yahoo financial and market data.
    """
    research = list(supplemental_research or [])
    if yahoo_package is None:
        return {}, {
            "supplemental_investment_intelligence": research,
            "historical_security_context": [],
            "dividend_seasonality": {},
            "yahoo_metadata": [],
            "investor_profile": {},
            "recommendation_constraints": {},
            "notes": ["Yahoo enrichment has not been loaded for the current portfolio session."],
        }
    yahoo_intelligence = [dict(row) for row in yahoo_package.get("investment_intelligence", []) if isinstance(row, dict)]
    from fund_exposure_policy import ScopedFundWeights
    return (ScopedFundWeights(yahoo_package.get('fund_weights'),yahoo_package.get('fund_weight_metadata')) if 'fund_weight_metadata' in yahoo_package else dict(yahoo_package.get('fund_weights') or {})), {
        "supplemental_investment_intelligence": yahoo_intelligence + research,
        "historical_security_context": [dict(row) for row in yahoo_package.get("historical_context", []) if isinstance(row, dict)],
        "dividend_seasonality": dict(yahoo_package.get("seasonality") or {}),
        "yahoo_metadata": [dict(row) for row in yahoo_package.get("dividend_metadata", []) if isinstance(row, dict)],
        # Receipt provenance accompanies already-cached fund weights; this does
        # not fetch enrichment or change excluded Yahoo-section controls.
        **({'fund_weight_metadata':dict(yahoo_package.get('fund_weight_metadata') or {})} if 'fund_weight_metadata' in yahoo_package else {}),
        "analysis_provenance": dict(yahoo_package.get('analysis_provenance') or {}),
        "investor_profile": {},
        "recommendation_constraints": {},
        "notes": (["Only fund sector weights were loaded automatically; full Yahoo Intelligence has not been loaded."]
                  if yahoo_package.get("sector_only") else []),
    }


def _metrics_signature(metrics: pd.DataFrame) -> tuple[tuple[Any, ...], ...]:
    # Yahoo identity/classification inputs plus the annual-income weight used by
    # dividend seasonality. Live prices and derived market values are excluded.
    columns = ("ticker", "asset_type", "sector", "annual_income")
    records = metrics.to_dict(orient="records") if metrics is not None and not metrics.empty else []
    signature = [tuple(row.get(column) for column in columns) for row in records]
    return tuple(sorted(signature, key=lambda row: str(row[0]).strip().upper()))


@dataclass
class YahooExportEnrichmentState:
    package: dict[str, Any] | None = None
    signature: tuple[tuple[Any, ...], ...] | None = None
    eligibility_revision: tuple | None = None

    def retain(self, metrics: pd.DataFrame, package: dict[str, Any]) -> None:
        self.signature = _metrics_signature(metrics)
        self.package = package
        self.eligibility_revision = None

    def merge_sector_weights(self, metrics: pd.DataFrame, sector_package: dict[str, Any]) -> bool:
        """Fold a sector-only renewal into the retained package, keeping any full Yahoo Intelligence already loaded.

        Returns True only when the sector evidence actually changed (a new package object is created then, so
        dependants such as Health see a new revision); an unchanged cache view leaves everything untouched.
        """
        from fund_exposure_policy import ScopedFundWeights
        signature = _metrics_signature(metrics)
        if self.signature is not None and self.signature != signature:
            self.invalidate()
        weights = dict(sector_package.get('fund_weights') or {})
        metadata = dict(sector_package.get('fund_weight_metadata') or {})
        base = dict(self.package or {})
        if not weights and not base:
            return False
        if base and dict(base.get('fund_weights') or {}) == weights and dict(base.get('fund_weight_metadata') or {}) == metadata:
            return False
        base.update(fund_weights=ScopedFundWeights(weights, metadata), fund_weight_metadata=metadata,
                    sector_source_outcomes=dict(sector_package.get('sector_source_outcomes') or {}))
        if 'investment_intelligence' not in base:
            base['sector_only'] = True
        self.package = base
        self.signature = signature
        return True

    def invalidate(self) -> None:
        self.package = None
        self.signature = None
        self.eligibility_revision = None

    def invalidate_if_changed(self, metrics: pd.DataFrame) -> None:
        if self.signature is not None and self.signature != _metrics_signature(metrics):
            self.invalidate()

    def available(self, metrics: pd.DataFrame) -> dict[str, Any] | None:
        if self.signature != _metrics_signature(metrics) or self.package is None: return None
        # Untimed legacy caller packages keep their historical identity. They
        # are not minted into current Yahoo evidence by adding fake metadata.
        if 'fund_weight_metadata' not in self.package: return self.package
        from fund_exposure_policy import ScopedFundWeights
        from portfolio_analysis import resolve_fund_lookthrough
        weights=ScopedFundWeights(self.package.get('fund_weights'),self.package.get('fund_weight_metadata'))
        from nicegui_app.services.yahoo import sector_outcomes
        weights.outcomes=sector_outcomes()
        current=resolve_fund_lookthrough(metrics,weights)
        return {**self.package,'fund_lookthrough':current,'lookthrough':current['records'],'unresolved_lookthrough':current['unresolved_records']}

    def sector_source_report(self, metrics, now=None) -> dict[str, str]:
        """Classify every fund's sector evidence without fetching: current | expired | missing | unavailable | failed.

        ``unavailable`` means Yahoo answered that it has no sector weights (bond funds such as AGG/TFLO) and is rechecked on a bounded
        schedule; ``failed`` is a temporary retrieval error; ``expired`` evidence is retained with its original receipt and never shown as current."""
        from portfolio_analysis import FUND_ASSET_TYPES, canonical_asset_type
        from nicegui_app.services.yahoo import sector_outcomes
        funds = [str(r.get('ticker', '')).upper() for r in metrics.to_dict(orient='records') if canonical_asset_type(r.get('asset_type')) in FUND_ASSET_TYPES] if metrics is not None and not metrics.empty else []
        package = self.available(metrics) or {}
        from fund_exposure_policy import ScopedFundWeights
        _, statuses = ScopedFundWeights(package.get('fund_weights'), package.get('fund_weight_metadata')).eligible(now)
        outcomes = sector_outcomes(); report = {}
        for ticker in funds:
            outcome = (outcomes.get(ticker) or {}).get('status')
            if outcome == 'failed': report[ticker] = 'failed'
            elif ticker in statuses: report[ticker] = 'current' if statuses[ticker]['eligibility'] == 'current' else 'expired'
            elif outcome == 'unavailable': report[ticker] = 'unavailable'
            else: report[ticker] = 'missing'
        return report

    def sector_sources_stale(self, metrics, now=None) -> bool:
        """True when a fund's sector evidence is missing or expired AND a renewal request is permitted (read-only; no fetching).

        Funds confirmed unavailable, or failed inside their bounded backoff, never trigger a request, so repeated manual runs stay quiet."""
        from nicegui_app.services.yahoo import sector_lookup_allowed
        return any(state in ('missing', 'expired', 'failed') and sector_lookup_allowed(ticker, now) for ticker, state in self.sector_source_report(metrics, now).items())

    def sector_warning(self, metrics, now=None) -> str | None:
        """One concise user-facing sentence for evidence problems, or None when everything that can be current is current."""
        report = self.sector_source_report(metrics, now)
        groups = {k: sorted(t for t, v in report.items() if v == k) for k in ('failed', 'expired', 'missing', 'unavailable')}
        parts = []
        if groups['failed']: parts.append('could not be refreshed (temporary Yahoo failure): ' + ', '.join(groups['failed']))
        if groups['expired']: parts.append('expired and not used as current: ' + ', '.join(groups['expired']))
        if groups['missing']: parts.append('not loaded: ' + ', '.join(groups['missing']))
        if not parts: return None
        text = 'Fund sector data ' + '; '.join(parts) + '.'
        if groups['unavailable']: text += ' Yahoo supplies no sector data for ' + ', '.join(groups['unavailable']) + ' (unresolved).'
        return text

    def eligibility_changed(self,metrics,now=None):
        """Invalidate views once on expiry using the existing read-only timer.

        This neither fetches Yahoo nor adds a timer. Age itself is not a revision;
        only a changed source receipt or eligibility state invalidates a view.
        """
        from fund_exposure_policy import ScopedFundWeights
        package=self.available(metrics) or {}
        _,statuses=ScopedFundWeights(package.get('fund_weights'),package.get('fund_weight_metadata')).eligible(now)
        current=tuple(sorted((t,r['eligibility'],r['retrieved_at']) for t,r in statuses.items()))
        changed=self.eligibility_revision is not None and current!=self.eligibility_revision
        self.eligibility_revision=current
        return changed

    def export_inputs(
        self, metrics: pd.DataFrame, supplemental_research: list[dict[str, Any]] | None = None
    ) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
        return yahoo_export_enrichment(self.available(metrics), supplemental_research)


def build_export_payload(holdings: list[dict[str,Any]], metrics: pd.DataFrame, **kwargs: Any) -> dict[str,Any]:
    """Build the unified current/live payload used by report exports."""
    apply=kwargs.pop('apply_research',True)
    if apply and kwargs.get('portfolio_db_path'):
        from research_calculations import current_adjusted
        options={k:v for k,v in kwargs.items() if k!='portfolio_db_path'}
        view=current_adjusted(holdings,metrics,kwargs['portfolio_db_path'],**options)
        if view:
            # Comprehensive exports retain history omitted from the compact AI
            # snapshot. Holdings CSV below still uses the original raw frame.
            payload=shared_build_export_payload(view.effective.inputs,view.frame,**{**kwargs,'fund_weights':view.state['fund_weights']})
            payload['research_adjustments']=view.state['audit']
            payload['original_financial_values']=view.original.payload['totals']
            payload['excluded_analysis']=view.effective.payload['excluded_analysis']
            return payload
    return shared_build_export_payload(holdings, metrics, **kwargs)


def export_package(holdings: list[dict[str,Any]],metrics: pd.DataFrame, **kwargs: Any)->dict[str,str]:
    """Render comprehensive formats; AI Analysis Markdown remains separate."""
    from financial_source_resolution import adjustments_enabled
    if not adjustments_enabled():return build_export_package(holdings,metrics,**kwargs)
    from portfolio_export import build_export_markdown,build_export_json
    from portfolio_derived import active_holdings_frame
    payload=build_export_payload(holdings,metrics,**kwargs)
    return {'holdings.csv':active_holdings_frame(metrics).to_csv(index=False),
        'portfolio_export.md':build_export_markdown(payload),'portfolio_export.json':build_export_json(payload)}
