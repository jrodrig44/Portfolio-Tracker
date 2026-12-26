"""Read-only Analysis presentation over existing calculations and saved AI.

No provider, Yahoo request or database write is performed here. Current local
validation owns verification; saved AI supplies attributed interpretation only.
Supplemental comparisons never change custody, classifications or the baseline
Analysis/Snowball engines, including the three explicitly excluded sections.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from beneficial_exposure import beneficial_metrics_frame
from portfolio_analysis import future_value, canonical_asset_type, FUND_ASSET_TYPES, ECONOMIC_EXPOSURE
from portfolio_analysis_evidence import AnalysisEvidence, evidence_registry, normalize_sector_weights, canonical_research_sector, current_source_timestamp
from portfolio_derived import finite_float
from portfolio_snapshot import freshness
from portfolio_enhanced_presentation import enhanced_observations
from portfolio_validation import validate_financials

APPROVED_SECTIONS=('summary','allocation_economic_exposure','direct_sector','income_quality','projections_milestones')
SUMMARY_METRICS={'Valuation':'portfolio_value','Cost basis':'cost_basis',
    'Unrealized gain/loss (known basis)':'unrealized_gain','Annual income':'annual_income',
    'Weighted yield':'weighted_yield_pct','Largest holding':'largest_holding_match'}


@dataclass(frozen=True)
class MetricVerification:
    """Visible badge and independently calculated evidence for one summary card."""
    label: str
    status: str
    findings: tuple[dict,...]


@dataclass(frozen=True)
class AnalysisSection:
    """One approved section; values are supplemental, never baseline overrides."""
    section: str
    status: str
    observations: tuple[dict,...] = ()
    validation: tuple[dict,...] = ()
    limitations: tuple[str,...] = ()
    comparisons: tuple[dict,...] = ()
    coverage: dict = field(default_factory=dict)
    underlying_status: str | None = None


@dataclass(frozen=True)
class AnalysisPresentation:
    """Detached presentation with current checks and last-success association."""
    freshness: str
    analyzed_at: str | None
    metrics: tuple[MetricVerification,...]
    sections: dict[str,AnalysisSection]
    evidence: dict[str,AnalysisEvidence] = field(default_factory=dict)
    ai_status: str = 'Unknown'
    research_status: str = 'Unavailable'
    coverage: dict = field(default_factory=dict)   # the ONE shared coverage report behind every tab's evidence axes


def verification_status(findings, state=None, analyzed=None):
    """Current arithmetic is independent of AI availability, age and coverage.

    ``state``/``analyzed`` remain accepted for callers of the Phase 2 API, but
    never influence mathematical verification. Coverage is a separate axis.
    """
    statuses={f['status'] for f in findings if f.get('kind','calculation')=='calculation'}
    if 'FAIL' in statuses: return 'Calculation discrepancy'
    if 'UNVERIFIABLE' in statuses or not statuses: return 'Insufficient calculation evidence'
    if 'WARNING' in statuses: return 'Review required'
    if statuses=={'NOT_APPLICABLE'}: return 'Not applicable'
    return 'Verified' if statuses<={'PASS','NOT_APPLICABLE'} else 'Insufficient calculation evidence'


def calculate_projection_scenario(start, biweekly, annual_return_pct, years, evidence: AnalysisEvidence) -> dict:
    """Reuse baseline FV with explicit percent units and end-period deposits.

    Total return includes dividends; no dividend return is added again. The
    Snowball linear milestone method is never called or altered by scenarios.
    Unknown, nonfinite or source-mismatched assumptions cannot produce values.
    """
    values=[finite_float(v) for v in (start,biweekly,annual_return_pct)]
    if any(v is None for v in values): raise ValueError('Missing projection assumption')
    start,biweekly,rate=values
    if start<0 or biweekly<0 or type(years) is not int or not 1<=years<=60 or not -100<rate<=100:
        raise ValueError('Invalid projection range or percentage units')
    data=evidence.data
    if not evidence.quantitative or data.get('expected_return_pct')!=rate or data.get('return_kind')!='total_return' or data.get('return_unit')!='percentage_points':
        raise ValueError('No matching independently supplied total-return assumption')
    return dict(starting_value=start,annual_return_pct=rate,biweekly_contribution=biweekly,
        annual_contribution=biweekly*26,years=years,
        estimated_value=future_value(start,rate/100,biweekly,years),
        dividend_growth_assumption='Not separately modeled; dividends included in total return',
        inflation_assumption='Nominal; inflation not modeled',source=evidence.source,
        source_timestamp=evidence.source_timestamp or 'Unavailable',
        methodology='26 periods/year; deposits at period end; nominal total return',
        limitation='Estimate, not a guarantee; constant return and contribution assumptions')


def research_sector_exposure(positions, evidence, now: datetime | None = None):
    """Value direct sectors plus validated underlying weights exactly once.

    Entire funds are excluded from direct exposure. Missing weights remain an
    explicit residual, never redistributed. Unit/timestamp/total errors retain
    the entire fund as unresolved, without changing existing baseline tables.
    """
    amounts={}; unresolved=[]; limits=[]
    for row in positions.to_dict(orient='records'):
        ticker=row['ticker'];value=finite_float(row.get('market_value'))
        if value is None:
            limits.append(f'{ticker}: market value unavailable');continue
        asset=canonical_asset_type(row.get('asset_type'))
        if asset not in FUND_ASSET_TYPES:
            sector=canonical_research_sector(row.get('sector') or 'Unresolved Direct Sector')
            amounts[sector]=amounts.get(sector,0)+value
            continue
        record=evidence.get(f'fund:{ticker}')
        try:
            if record is None or not record.quantitative: raise ValueError('No source-owned fund evidence')
            weights=normalize_sector_weights(record.data.get('sector_weights'),record.data.get('weight_unit'),record.source_timestamp,now)
        except ValueError as exc:
            unresolved.append(dict(ticker=ticker,unresolved_market_value=value))
            limits.append(f'{ticker}: {exc}');continue
        for sector,weight in weights.items(): amounts[sector]=amounts.get(sector,0)+value*weight
        residual=value*max(0,1-sum(weights.values()))
        if residual>.005:
            unresolved.append(dict(ticker=ticker,unresolved_market_value=residual))
            limits.append(f'{ticker}: partial source weights; unallocated value retained as unresolved')
        raw_total=sum(float(v) for v in record.data['sector_weights'].values())/(100 if record.data['weight_unit']=='percent' else 1)
        if raw_total>1: limits.append(f'{ticker}: rounding excess within .01 percentage point scaled to 100%')
    records=[dict(sector=k,research_informed_market_value=round(v,2)) for k,v in sorted(amounts.items())]
    return records,unresolved,limits


def income_evidence_rows(positions, evidence):
    """Security-appropriate limitations; payout ratio alone never proves safety."""
    rows=[]
    for row in positions.to_dict(orient='records'):
        ticker=row['ticker'];asset=canonical_asset_type(row.get('asset_type'))
        source=next((v for v in evidence.values() if v.ticker==ticker and v.source=='Cached Yahoo Finance'),None)
        payout=finite_float(source.data.get('payout_ratio')) if source else None
        if source and not current_source_timestamp(source.source_timestamp): payout=None
        quality='Insufficient information'
        if asset=='REIT': reason='FFO/AFFO coverage unavailable; corporate payout ratio is insufficient.'
        elif ticker in {'JEPI','JEPQ','QYLD','RYLD','XYLD'}: reason='Variable option premiums/distributions; coverage and return-of-capital evidence unavailable.'
        elif asset=='Bond Fund': reason='Interest income and rate sensitivity; current coverage/duration evidence unavailable.'
        elif asset in FUND_ASSET_TYPES: reason='Fund distributions vary; current distribution coverage evidence unavailable.'
        elif payout is not None and payout>=0:
            quality='Moderate supporting evidence' if payout<=1 else 'Elevated uncertainty'
            reason=f'Yahoo payout ratio {payout:g}; earnings/cash-flow context incomplete, no dividend-cut probability inferred.'
        else: reason='Current earnings and cash-flow dividend coverage unavailable.'
        if finite_float(row.get('annual_div_per_share'))==0:
            reason='Explicit annual dividend is zero; positive estimates do not replace it. '+reason
        rows.append(dict(ticker=ticker,evidence_quality=quality,reason=reason,
            source=source.source if source else 'No applicable cached coverage evidence'))
    return rows


def build_analysis_intelligence(snapshot, saved_metadata, metrics, hd_context=None, now=None) -> AnalysisPresentation:
    """Combine current math and immutable saved commentary without side effects."""
    payload=snapshot.payload
    report=validate_financials(snapshot.inputs,payload)
    local=report['findings'];coverage=report.get('coverage',{})
    saved=saved_metadata or {};structured=saved.get('structured_result') or {}
    state=freshness(saved,snapshot);analyzed=bool(structured)
    registry=evidence_registry(payload)
    # Saved evidence is used only for attribution, never current financial input.
    saved_evidence=saved.get('analysis_evidence',{})
    positions=beneficial_metrics_frame(metrics,hd_context)
    metrics_view=tuple(MetricVerification(label,verification_status(
        [f for f in local if f['section']=='totals' and f['metric']==key],state,analyzed),
        tuple(f for f in local if f['section']=='totals' and f['metric']==key)) for label,key in SUMMARY_METRICS.items())
    sections={}
    namespace={'summary':{'totals'},'allocation_economic_exposure':{'allocation'},
        'direct_sector':{'sector','exposure'},'income_quality':{'income'},'projections_milestones':{'projections','snowball'}}
    for section in APPROVED_SECTIONS:
        checks=tuple(f for f in local if f['section'] in namespace[section] or section in f.get('related_sections',[]))
        primary=checks
        if section=='direct_sector':
            primary=tuple(f for f in checks if f['section']=='sector' and f.get('scope')!='underlying')
        observations=[];limits=[];comparisons=[]
        text=structured.get('portfolio_analysis',{}).get(section)
        if isinstance(text,str) and text.strip(): observations.append(dict(observation=text,severity='info',evidence_ids=[]))
        for finding in structured.get('analysis_findings',[]):
            if finding.get('section')==section: observations.append(dict(finding))
        for finding in structured.get('research_findings',[])+structured.get('discrepancies',[]):
            if finding.get('section')==section: observations.append(dict(finding))
        observations.extend(enhanced_observations(structured,'analysis',section,state,saved))   # accepted enhanced content, no legacy fields required
        if not analyzed: limits.append('Use Run AI Analysis in the toolbar for an assessment; current calculations remain available.')
        if state=='outdated': limits.append('Portfolio changed since the assessment; previous observations are reference only. Numerical research comparisons are withheld.')
        if state=='unknown' and analyzed: limits.append('Legacy assessment freshness is unknown; numerical research comparisons are withheld.')
        if section=='direct_sector':
            lookthrough,unresolved,missing=research_sector_exposure(positions,registry,now)
            limits.extend(missing)
            # These are current source arithmetic, not AI-proposed assumptions.
            # They are available before AI and during outdated assessments.
            if coverage.get('combined',{}).get('eligible_market_value') is not None:
                comparisons=lookthrough+[dict(sector=f"Unresolved fund: {r['ticker']}",research_informed_market_value=round(r['unresolved_market_value'],2)) for r in unresolved]
            else: limits.append('Valuation coverage is incomplete; an exact combined sector comparison is unavailable.')
        if section=='income_quality': comparisons=income_evidence_rows(positions,registry)
        if section=='projections_milestones':
            for finding in observations:
                if 'proposed_return_pct' not in finding or state not in ('current','market_movement'): continue
                for ref in finding.get('evidence_ids',[]):
                    record=registry.get(ref)
                    if ref=='baseline:projection':
                        # A user's existing assumption is context, not new
                        # research justifying a duplicate alternative scenario.
                        continue
                    if record and record.data.get('expected_return_pct')==finding['proposed_return_pct']:
                        try:
                            for years in (10,20): comparisons.append(calculate_projection_scenario(payload['totals']['portfolio_value'],payload['export_assumptions']['projection_biweekly'],finding['proposed_return_pct'],years,record))
                        except ValueError as exc: limits.append(str(exc))
                        break
            if not comparisons: limits.append('No supported alternative numerical return assumption; baseline preserved. Qualitative assessment only.')
        if section=='allocation_economic_exposure':
            # Classification proposals are validated at the response boundary.
            # Recheck current source evidence before deterministic comparisons.
            for finding in observations:
                if 'proposed_classification' not in finding or state not in ('current','market_movement'): continue
                record=next((registry.get(ref) for ref in finding.get('evidence_ids',[]) if registry.get(ref) and registry[ref].quantitative and registry[ref].data.get(finding.get('metric'))==finding['proposed_classification']),None)
                selected=positions[positions['ticker']==finding.get('ticker')]
                if record and not selected.empty:
                    valuation=next((f for f in local if f['section']=='totals' and f['metric']=='portfolio_value'),{})
                    if valuation.get('status')!='PASS' or coverage.get('combined',{}).get('eligible_market_value') is None:
                        limits.append('Current valuation evidence is insufficient for a numerical classification comparison; baseline and proposal remain qualitative.')
                        continue
                    row=selected.iloc[0];asset=canonical_asset_type(row.get('asset_type'))
                    original=asset if finding['metric']=='asset_type' else ECONOMIC_EXPOSURE[asset]
                    proposed=finding['proposed_classification'];market=float(row['market_value'])
                    baseline={}
                    for position in positions.to_dict(orient='records'):
                        legal=canonical_asset_type(position.get('asset_type'))
                        category=legal if finding['metric']=='asset_type' else ECONOMIC_EXPOSURE[legal]
                        baseline[category]=baseline.get(category,0)+float(position['market_value'])
                    # Each proposal is an isolated comparison against baseline,
                    # rather than a silent cumulative reclassification policy.
                    revised=dict(baseline)
                    revised[original]=revised.get(original,0)-market
                    revised[proposed]=revised.get(proposed,0)+market
                    value=payload['totals']['portfolio_value']
                    for category in sorted({original,proposed}):
                        comparisons.append(dict(ticker=row['ticker'],baseline_classification=original,research_informed_classification=proposed,
                            category=category,baseline_category_value=baseline.get(category,0),research_informed_category_value=revised[category],
                            baseline_weight_pct=baseline.get(category,0)/value*100 if value else 0,
                            research_weight_pct=revised[category]/value*100 if value else 0,
                            allocation_impact_pct=market/value*100 if value else 0,
                            moved_investment_weight_pct=market/value*100 if value else 0,
                            signed_change_pp=(revised[category]-baseline.get(category,0))/value*100 if value else 0,
                            source=record.source,source_timestamp=record.source_timestamp or 'Unavailable'))
        for observation in observations:
            if observation.get('captured_ai'): continue   # enhanced evidence ids are validated against the captured bundle, not today's registry
            for ref in observation.get('evidence_ids',[]):
                if ref not in registry and ref not in saved_evidence: limits.append(f'{ref}: source no longer available in current evidence')
        sections[section]=AnalysisSection(section,verification_status(primary),tuple(observations),checks,tuple(dict.fromkeys(limits)),tuple(comparisons),
            coverage if section=='direct_sector' else {},
            verification_status([f for f in checks if f['section']=='exposure' and f.get('scope')=='underlying']) if section=='direct_sector' else None)
    attribution=dict(registry)
    for identity,record in saved_evidence.items():
        if isinstance(record,dict) and isinstance(record.get('source'),str):
            attribution[identity]=AnalysisEvidence(identity,record.get('ticker'),record['source'],record.get('source_timestamp'))
    ai_status='Not yet analyzed' if not saved else state.replace('_',' ').capitalize()
    return AnalysisPresentation(state,saved.get('generated_at'),metrics_view,sections,attribution,ai_status,__import__('evidence_terms').research_availability(snapshot.payload),report['coverage'])
