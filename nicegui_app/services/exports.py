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
        "notes": [],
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
        current=resolve_fund_lookthrough(metrics,weights)
        return {**self.package,'fund_lookthrough':current,'lookthrough':current['records'],'unresolved_lookthrough':current['unresolved_records']}

    def sector_sources_stale(self, metrics, now=None) -> bool:
        """True when explicit fund sector evidence is absent or past its one-hour receipt lifetime (read-only; no fetching).

        Background market refreshes never request sector weights, so this is what an explicit user action (a manual AI run or the Yahoo
        intelligence button) uses to decide whether to renew them first. Funds Yahoo has no sector data for stay unresolved either way."""
        from portfolio_analysis import FUND_ASSET_TYPES, canonical_asset_type
        funds = [r for r in metrics.to_dict(orient='records') if canonical_asset_type(r.get('asset_type')) in FUND_ASSET_TYPES] if metrics is not None and not metrics.empty else []
        if not funds: return False
        package = self.available(metrics)
        if package is None: return True
        from fund_exposure_policy import ScopedFundWeights
        _, statuses = ScopedFundWeights(package.get('fund_weights'), package.get('fund_weight_metadata')).eligible(now)
        return not statuses or any(r['eligibility'] != 'current' for r in statuses.values())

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
