"""Shared reversible calculation snapshot; reads cached evidence, never retrieves.

The production metrics/Analysis/Insights/Health functions remain the only scoring
and arithmetic engines. Independent validators inspect their actual outputs.
"""
import copy,json
import sqlite3
from dataclasses import dataclass
from decimal import Decimal
import pandas as pd
from research_evidence import Evidence,utc_now
from financial_source_resolution import resolve_sources,adjustments_enabled,POLICY


class AdjustmentValidationError(ValueError):
    """A local rejected calculation report, never a publishable financial state."""
    def __init__(self,report):
        super().__init__('Research-adjusted financial validation failed')
        self.report=report


@dataclass(frozen=True)
class CalculationView:
    original: object
    effective: object
    metrics_json: str
    state_json: str
    @property
    def frame(self):return pd.DataFrame(json.loads(self.metrics_json))
    @property
    def state(self):return json.loads(self.state_json)


def build_adjusted(holdings,metrics,research,bindings,analysis_type='Review',model='not-requested',instructions='',*,now=None,yahoo_facts=(),as_of=None,**options):
    """Rebuild against today's quantities/prices; never reuse captured ownership."""
    from nicegui_app.services.integrated_ai import prepare_snapshot
    from nicegui_app.services.calculations import metrics_frame
    from portfolio_export import _sanitize
    now=now or utc_now();as_of=as_of or now.date()
    if as_of>now.date():raise ValueError('Future financial assessment is unsupported')
    options=copy.deepcopy(options);options.pop('apply_research',None)
    original=prepare_snapshot(holdings,metrics,analysis_type,model,instructions,apply_research=False,**options)
    baseline=_sanitize(metrics.to_dict(orient='records'))
    original_rows={r['ticker']:r for r in metrics.to_dict(orient='records')}
    for record in baseline:
        if 'dividend_trend_negative' in original_rows[record['ticker']]:
            record['dividend_trend_negative']=bool(original_rows[record['ticker']]['dividend_trend_negative'])
    raw=_sanitize(holdings)
    from beneficial_exposure import beneficial_metrics_frame
    eligible_frame=beneficial_metrics_frame(metrics,options.get('hd_historical_context',{}))
    resolution=resolve_sources(raw,metrics,research,bindings,fund_weights=options.get('fund_weights'),yahoo_facts=yahoo_facts,enabled=True,now=now,as_of=as_of,active_tickers=set(eligible_frame.get('ticker',[])))
    changed={(r['ticker'],r['field']):r['effective_value'] for r in resolution.audit if r['applied'] and r['field'] in ('effective_annual_div_per_share','sector','asset_type')}
    for row in baseline:
        for field in ('effective_annual_div_per_share','sector','asset_type'):
            if (row['ticker'],field) in changed:row[field]=changed[row['ticker'],field]
        source=next((r for r in raw if r['ticker']==row['ticker']),{})
        row['annual_div_per_share']=source.get('annual_div_per_share')
        if (row['ticker'],'effective_annual_div_per_share') in changed:
            row['dividend_source']='Verified dividend events'
            row['dividend_status']='available'
            row['dividend_method']='Authenticated event resolution'
            row['estimated_annual_distribution_per_share']=row['effective_annual_div_per_share']
            price=row.get('current_price') or 0
            row['dividend_yield_pct']=row['effective_annual_div_per_share']/price*100 if price>0 else 0
    # No changes means preserve existing display/preparation semantics exactly.
    frame=metrics_frame(baseline) if changed else metrics.copy(deep=True)
    effective_options={**options,'fund_weights':resolution.weights}
    # The independent exposure validator needs the actual issuer proof, not a
    # fabricated Yahoo receipt or the effective weight map alone.
    external=copy.deepcopy(effective_options.get('external_context') or {})
    applied_funds={d['ticker'] for d in resolution.audit if d['field']=='fund_sector_weights' and d['applied']}
    external['verified_fund_evidence']=[f for f in research.get('facts',[]) if f.get('metric')=='sector_weight' and f.get('ticker') in applied_funds]
    effective_options['external_context']=external
    effective=prepare_snapshot(resolution.rows,frame,analysis_type,model,instructions,apply_research=False,**effective_options)
    from portfolio_validation import validate_financials
    validation=validate_financials(effective.inputs,effective.payload)
    # Existing Decimal validator reconstructs financial/Health arithmetic, not a
    # second call to the production scorer. Failures block publication entirely.
    failures=[f for f in validation['findings'] if f['status']=='FAIL']
    for key in ('portfolio_value','cost_basis','unrealized_gain'):
        if abs(Decimal(str(original.payload['totals'][key]))-Decimal(str(effective.payload['totals'][key])))>Decimal('.000001'):
            raise ValueError('Research attempted to alter protected valuation')
    original_validation=validate_financials(original.inputs,original.payload)
    baseline_failures={json.dumps(f,sort_keys=True,default=str) for f in original_validation['findings'] if f['status']=='FAIL'}
    introduced=[f for f in failures if json.dumps(f,sort_keys=True,default=str) not in baseline_failures]
    if introduced:raise AdjustmentValidationError(dict(kind='adjusted_calculation',findings=introduced,validation=validation['summary']))
    before=original.payload;after=effective.payload
    # Every event explanation uses the same current beneficial ownership as the
    # portfolio engines. Sales/reversals cannot resurrect captured share counts.
    before_rows={r['ticker']:r for r in before['holdings']}
    after_rows={r['ticker']:r for r in after['holdings']}
    source_decisions=resolution.audit
    for d in source_decisions:
        event=d.get('dividend_event')
        if event is not None:
            left=before_rows.get(d['ticker'],{}).get('annual_income',0)
            right=after_rows.get(d['ticker'],{}).get('annual_income',0)
            event['income_change']=dict(original=left,effective=right,difference=right-left if right is not None and left is not None else None)
    changes={key:dict(original=before['totals'][key],effective=after['totals'][key],difference=after['totals'][key]-before['totals'][key]) for key in ('annual_income','monthly_income','weighted_yield_pct')}
    scores={k:dict(original=before['health_score']['subscores'][k],effective=v,difference=v-before['health_score']['subscores'][k]) for k,v in after['health_score']['subscores'].items()}
    from research_analytics import look_through
    from research_temporal import available_facts
    from financial_source_resolution import official_binding_matches
    facts=[f for f in available_facts([Evidence(**r) for r in research.get('facts',[])],as_of=as_of,now=now) if official_binding_matches(f,bindings)]
    from beneficial_exposure import beneficial_metrics_frame
    active={r['ticker']:r for r in beneficial_metrics_frame(frame,options.get('hd_historical_context',{})).to_dict(orient='records')}
    funds={}
    for f in facts:
        if f.metric=='holding_weight' and f.ticker in active:
            funds[f.ticker]=dict(value=str(active[f.ticker]['market_value']),as_of=f.effective_date,currency=f.currency)
    direct=[]
    for t,r in active.items():
        if str(r.get('asset_type','')).lower() not in ('stock','reit'):continue
        ids={(b['instruments'][t]['instrument_id'],b['instruments'][t].get('currency','USD')) for b in bindings.values() if t in b.get('instruments',{})}
        if len(ids)==1:
            identity,currency=next(iter(ids))
            for day in sorted({f.effective_date for f in facts if f.metric=='holding_weight'}):
                direct.append(dict(security_id=identity,currency=currency,as_of=day,value=str(r['market_value']),identity_verified=True))
    exposure=look_through(facts,funds,direct,now)
    exposure['valuation_date']=as_of.isoformat()
    from research_analytics import geographic_exposure
    geography=geographic_exposure(facts,active,after['totals']['portfolio_value'],now)
    geography['valuation_date']=as_of.isoformat()
    # Look-through values are an alternate exposure namespace, never valuation.
    for r in exposure['exposures']:
        total=after['totals']['portfolio_value'];r['combined_portfolio_percent']=float(Decimal(r['combined_value'])/Decimal(str(total))*100) if total else 0
    from financial_research import current_bundle
    reviewed=current_bundle(research,now,as_of=as_of)
    audit=dict(policy_version=POLICY,assessment_at=now.isoformat(),knowledge_as_of=as_of.isoformat(),decisions=source_decisions,changes=changes,
        supplemental_metrics=[{k:f[k] for k in ('ticker','metric','value','unit','measurement','effective_date','source_organization','source_url','evidence_id')} for f in reviewed.get('facts',[]) if f['status']=='Verified' and f['metric'] not in ('holding_weight','sector_weight','geographic_weight','distribution_per_share','dividend_per_share','dividend_frequency')],
        source_status_counts={status:sum(f['status']==status for f in reviewed.get('facts',[])) for status in ('Verified','Stale','Unsupported','Conflicting','Partially verified')},
        coverage=reviewed.get('coverage',[]),distribution_history=reviewed.get('distribution_history',{}),
        health_components=scores,health_overall=dict(original=before['health_score']['health_score'],effective=after['health_score']['health_score'],difference=after['health_score']['health_score']-before['health_score']['health_score']),
        exposure=exposure,geographic_exposure=geography,validation_summary=validation['summary'],baseline_validation_summary=original_validation['summary'],
        limitations=['Historical/variable distributions, SEC yield, expenses and performance remain supplemental unless a compatible existing formula consumes them.','Unavailable or incomplete history never becomes zero income.','Annualized regular declarations are forward estimates, not guaranteed payments; trailing history and SEC yield remain separate.'])
    payload=effective.payload;payload['research_adjustments']=audit
    from research_calculation_validation import validate_resolution
    eligibility=validate_resolution(original,effective,audit,research,yahoo_facts,now,bindings,validation,as_of)
    if not eligibility['verified']:raise AdjustmentValidationError(eligibility)
    audit['source_validation']=eligibility
    payload.setdefault('validation_context',{})['research_sources']=[{k:d[k] for k in ('ticker','field','effective_value','applied','evidence_ids')} for d in resolution.audit]
    payload['excluded_analysis']={k:before[k] for k in ('contributions','concentration','external_context','dividend_seasonality','historical_security_context')}
    from portfolio_snapshot import capture_snapshot
    effective=capture_snapshot(effective.inputs,payload,json.loads(effective.configuration_json))
    state=dict(revision=effective.snapshot_id,assessment_at=now.isoformat(),research=research,bindings=bindings,fund_weights=resolution.weights,
        yahoo_facts=[f.to_dict() for f in yahoo_facts],original=dict(inputs=original.inputs,payload=before),
        captured=dict(inputs=effective.inputs,payload=payload),audit=audit,ai_status='Unavailable')
    return CalculationView(original,effective,json.dumps(_sanitize(frame.to_dict(orient='records'))),json.dumps(state,allow_nan=False))


def _current_adjusted(holdings,metrics,db_path,**options):
    """Read-only fallback/reapplication. Neither this nor imports create tables."""
    if not adjustments_enabled():return None
    from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
    state=AIAnalysisSnapshotService(db_path).load_financial()
    if not state:return None
    import os
    config=os.environ.get('PORTFOLIO_RESEARCH_SOURCE_FILE')
    if config:
        from research_sources import read_source_configuration
        from financial_source_resolution import source_bindings
        try:current_bindings=source_bindings(read_source_configuration(config)[0])
        except (ValueError,OSError):current_bindings={}
        state=copy.deepcopy(state)
        for fact in state['research'].get('facts',[]):
            if not any(b['policy'] in fact.get('verification_method','') for b in current_bindings.values()):
                fact.update(status='Unsupported',reason='Current approved source policy does not match captured evidence')
        state['bindings']=current_bindings
    # Revalidate evidence and source precedence using current inputs every time.
    return build_adjusted(holdings,metrics,state['research'],state['bindings'],
        yahoo_facts=[Evidence(**f) for f in options.pop('yahoo_facts',state.get('yahoo_facts',[]))],portfolio_db_path=db_path,**options)


def current_adjusted(holdings,metrics,db_path,**options):
    """A corrupt/missing optional publication never suppresses original finance."""
    try:return _current_adjusted(holdings,metrics,db_path,**options)
    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error):return None


def approved_package(kind,holdings,metrics,db_path,**options):
    """Approved UI areas share the effective frame; exclusions keep raw inputs."""
    from portfolio_analysis import build_analysis
    from portfolio_insights import build_portfolio_insights
    engine=build_analysis if kind=='analysis' else build_portfolio_insights
    from investor_profile import InvestorProfileService
    profile=InvestorProfileService(db_path).load()
    from investor_profile import apply_contribution_profile
    metrics=apply_contribution_profile(metrics,profile)
    if kind=='analysis' and profile.get('regular_biweekly_contribution') is not None:
        options={**options,'projection_biweekly':profile['regular_biweekly_contribution']}
    baseline=engine(metrics,**options)
    view=current_adjusted(holdings,metrics,db_path,**options)
    if not view:
        if adjustments_enabled():baseline['research_adjustment_notice']='No eligible validated calculation publication; original financial sources retained.'
        return baseline
    effective=engine(view.frame,**{**options,'fund_weights':view.state['fund_weights']})
    for key in (('contributions','concentration','hd_historical_context') if kind=='analysis' else ('contribution','hd_historical_context')):
        effective[key]=baseline.get(key)
    effective['research_adjustments']=view.state['audit']
    return effective
