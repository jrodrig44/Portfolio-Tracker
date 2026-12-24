"""Manual-only orchestration over existing export, compact context and AI client.

No startup, refresh, tab-render or export path calls this execution service.
The admission lock spans capture through persistence across browser sessions.
"""
import copy
import logging
import threading
import time
from logging_setup import log_event
from portfolio_snapshot import capture_snapshot, INPUT_FIELDS
from portfolio_validation import validate_financials
from portfolio_ai import AIAnalysisState, run_ai_analysis
from nicegui_app.services.exports import build_export_payload
from nicegui_app.services.ai_snapshot import save_successful_analysis_snapshot

_LOCK=threading.Lock()
_LOGGER=logging.getLogger("portfolio_tracker")
DERIVED=('avg_cost','income_allocation_pct','market_value','cost_basis','average_cost','unrealized_gain','unrealized_gain_pct','annual_income','monthly_income','dividend_yield_pct','yield_on_cost_pct','portfolio_weight_pct')


def json_change_summary(audit):
    """Local financial explanation; no model-generated numbers or prose."""
    lines=[f"Estimated annual income: {audit['changes']['annual_income']['original']:.2f} → {audit['changes']['annual_income']['effective']:.2f} (difference {audit['changes']['annual_income']['difference']:+.2f}).",
        f"Weighted yield: {audit['changes']['weighted_yield_pct']['original']:.2f}% → {audit['changes']['weighted_yield_pct']['effective']:.2f}%.",
        f"Tracker Health: {audit['health_overall']['original']:.1f} → {audit['health_overall']['effective']:.1f}. Tracker-generated, not an objective investment rating."]
    for d in audit['decisions']:
        lines.append(f"- {d['ticker']} / {d['field']}: {d['original_value']} → {d['effective_value']}. {d['reason']}. Effective source: {d['effective_source']}. Research reference: {', '.join(d['source_organizations'])}; research effective {d.get('research_effective_date',d['effective_date'])}.")
        event=d.get('dividend_event')
        if event:
            income=event.get('income_change',{})
            lines.append(f"  Dividend status: {event['status']} ({event['verification_status']}); effective {event['status_effective_date'] or 'unresolved'}. {event['explanation']}. Recurring income difference {income.get('difference',0):+.2f}; comparable dividend change {d.get('comparable_change_percent') or 'undefined'}%. Pending payments: {len(event['pending_payments'])}, kept separate from recurring income; historical paid records: {len(event['historical_paid'])}. Historical declarations without receipt confirmation are not received income.")
    return '\n'.join(lines)


def prepare_snapshot(holdings,metrics,analysis_type,model,instructions,**options):
    """Copy resolved input/output frames before any potentially blocking work.

    Private holding notes, IDs, credentials and filesystem paths are excluded.
    Explicit empty enrichment suppresses the legacy on-demand Yahoo fetch.
    """
    apply_research=options.pop('apply_research',True)
    if apply_research and options.get('portfolio_db_path'):
        from research_calculations import current_adjusted
        adjusted_options={k:v for k,v in options.items() if k!='portfolio_db_path'}
        view=current_adjusted(holdings,metrics,options['portfolio_db_path'],analysis_type=analysis_type,model=model,instructions=instructions,**adjusted_options)
        if view:return view.effective
    configuration=options.pop("analysis_configuration", None)
    holdings=copy.deepcopy(holdings); metrics=metrics.copy(deep=True)
    options=copy.deepcopy(options)
    options.setdefault('external_context',{})
    if 'hd_historical_context' not in options:
        from hd_espp_integration import load_hd_historical_integration_context
        options['hd_historical_context']=load_hd_historical_integration_context(metrics)
    payload=build_export_payload(holdings,metrics,apply_research=False,**options)
    custody=options.get('hd_historical_context',{}).get('reconciliation',{}).get('current_custody') or {}
    from portfolio_analysis import contribution_context
    # Reuse the approved employer classification policy, including existing
    # ESPP treatment, without embedding a ticker assumption in new AI rules.
    employer_tickers={r['ticker'] for r in contribution_context(metrics).get('employer_stock_rows',[])}
    payload['validation_context']={'fund_weights':options.get('fund_weights',{}),
        # Capture scope before compacting historical context; quantities remain
        # unchanged and must still match independently verified custody records.
        'holding_quantity_scopes':payload.get('holding_quantity_scopes',{}),
        # Optional scoring flags are allowlisted, never whole metric rows.
        'health_inputs':{str(r.get('ticker')):{k:r[k] for k in ('dividend_yield_pct','dividend_trend_negative','dividend_trend_pct','dividend_trend','volatility','employer_stock') if k in r and r[k] is not None and str(r[k])!='nan'} for r in metrics.to_dict(orient='records')},
        'hd_custody':{k:custody.get(k) for k in ('combined_beneficial_shares','equate_shares','merrill_shares','reconciliation_complete')},
        'equate_cost_basis':options.get('hd_historical_context',{}).get('open_position',{}).get('equate_cost_basis')}
    for ticker in employer_tickers:
        payload['validation_context']['health_inputs'].setdefault(ticker,{})['employer_stock']=True
    from portfolio_derived import finite_float
    for row in metrics.to_dict(orient='records'):
        flags=payload['validation_context']['health_inputs'][str(row.get('ticker'))]
        # Preserve source-column precedence even for missing flags: the existing
        # income heuristic uses bool(value), including bool(NaN)==True, before
        # considering a numeric/text trend. This is audited behavior, not proof
        # of a negative historical trend or a change to that scoring policy.
        if 'dividend_trend_negative' in row:
            flags['dividend_trend_negative']=bool(row['dividend_trend_negative'])
        if 'dividend_trend_pct' in row:
            flags['dividend_trend_pct']=finite_float(row['dividend_trend_pct']) or 0.0
    payload['transaction_evidence']=load_transaction_evidence(options.get('portfolio_db_path'))
    # Capture allowed report facts before stripping history and statement context.
    # This sidecar is data only and cannot authorize financial corrections.
    from portfolio_ai_enrichment import build_enrichment
    payload['ai_context_enrichment']=build_enrichment(payload)
    clean=[]
    for row in payload['holdings']:
        clean.append({k:row[k] for k in (*INPUT_FIELDS,*DERIVED) if k in row})
    payload['holdings']=clean
    payload['holding_weight_unit']='fraction'
    # This is an analysis snapshot, never a complete export or statement bundle.
    payload.pop('historical',None)
    payload.pop('hd_historical_context',None)
    payload['hd_historical_context']={'available':bool(options.get('hd_historical_context',{}).get('available'))}
    # Retain resolved prices/dividends even for zero-custody HD: Equate-only
    # exposure still needs the current quote, although export detail is closed.
    from portfolio_derived import finite_float
    by_ticker={r['ticker']:r for r in metrics.to_dict(orient='records')}
    sources=[]
    for row in holdings:
        source={k:row[k] for k in INPUT_FIELDS if k in row}
        resolved=by_ticker.get(row.get('ticker'),{})
        for k in ('current_price','effective_annual_div_per_share','estimated_annual_distribution_per_share'):
            if k in resolved:
                value=finite_float(resolved[k])
                # A prepared display zero cannot manufacture a missing quote.
                # Explicit raw zero remains legitimate, while a new positive
                # resolved quote can fill a genuinely absent stored price.
                source[k]=None if k=='current_price' and value==0 and finite_float(row.get(k)) is None else value
                if k!='current_price' and value==0 and not resolved.get('dividend_source') and all(finite_float(row.get(field)) is None for field in ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share')):
                    # Display preparation fills absent distributions with zero;
                    # that fallback is not source evidence of a suspended payout.
                    source[k]=None
        for field in ('dividend_mode','dividend_source','dividend_method','dividend_status','dividend_basis','dividend_retrieved_at'):
            if field in resolved:
                value = resolved[field]
                source[field] = value if isinstance(value, str) else None
        sources.append(source)
    return capture_snapshot(sources,payload,configuration or {'analysis_type':analysis_type,'model':model,'instructions':instructions})


def execute_manual_analysis(holdings,metrics,analysis_type,model,instructions,*,service,state=None,client_factory=None,progress=None,research_collector=None,adjustments=None,publication_guard=None,yahoo_facts=(),enhanced=False,snapshot_policy=None,run_options=None,**options):
    """Run one admitted request with no retries; atomically save only success.

    Caller must be an explicit UI click. Existing lifecycle critical-operation
    admission holds the worker through shutdown and persistence. Failure never
    replaces the last successful report, including malformed provider responses.
    """
    state=state or AIAnalysisState()
    if not _LOCK.acquire(blocking=False):
        state.error_message='AI Analysis is already running in another session.'
        log_event(_LOGGER,'ai_duplicate_prevented','Concurrent manual submission refused')
        return state
    successful={k:copy.deepcopy(getattr(state,k)) for k in ('result_markdown','integrated_result','result_model','result_type','generated_at')}
    started=time.monotonic()
    from datetime import datetime,timezone
    started_at=datetime.now(timezone.utc).isoformat(timespec='seconds')
    correlation_id=""
    current_stage='Preparing portfolio data'
    def stage(name):
        """Publish stage names only; never expose financial payloads in logs."""
        nonlocal current_stage
        current_stage=name
        if progress: progress(name)
        log_event(_LOGGER,'ai_analysis_stage','Manual analysis lifecycle',stage=name,snapshot_id=correlation_id)
    try:
        stage('Preparing portfolio data')
        from financial_source_resolution import input_revision
        admitted_holdings=holdings;admitted_metrics=metrics
        admitted_revision=input_revision(holdings,metrics,material=True)
        if publication_guard is None:
            publication_guard=lambda:input_revision(admitted_holdings,admitted_metrics,material=True)==admitted_revision
        holdings=copy.deepcopy(holdings);metrics=metrics.copy(deep=True)
        from investor_profile import InvestorProfileService
        profile_service = InvestorProfileService(options.get('portfolio_db_path') or service.db_path)
        captured_profile = profile_service.load()
        from portfolio_snapshot import stored_holding_revision
        source_revision=stored_holding_revision(service.db_path,material=True)
        snapshot=prepare_snapshot(holdings,metrics,analysis_type,model,instructions,apply_research=False,**options)
        from portfolio_ai_acceptance import controlled_plan, apply_snapshot_policy
        _plan=controlled_plan()
        if _plan.active: snapshot=apply_snapshot_policy(snapshot,_plan)   # private acceptance mode only; normal runs are unaffected
        if snapshot_policy is not None: snapshot=snapshot_policy(snapshot)   # reviewed-derivative publication: stored snapshot only while eligible
        preparation_seconds=time.monotonic()-started
        portfolio_guard = publication_guard
        publication_guard = lambda: portfolio_guard() and stored_holding_revision(service.db_path,material=True)==source_revision and all(
            captured_profile.get(key) == value for key, value in profile_service.load().items())
        correlation_id=snapshot.snapshot_id
        from portfolio_ai_presentation import event
        event('started',{'snapshot_id':correlation_id,'model':model})
        # Source collection is owned by this explicit global click/admission,
        # never prepare_snapshot, refresh, tab rendering or Supplemental Research.
        from financial_research import configured_collector,disabled_bundle
        stage('Checking cached financial evidence')
        collector=None
        try:
            collector=research_collector if research_collector is not None else configured_collector(service.db_path)
            research=collector.collect(snapshot,stage) if collector else disabled_bundle(snapshot)
        except Exception:
            # Configuration/cache/retrieval failure cannot suppress ordinary
            # deterministic validation or erase the previous successful report.
            research=disabled_bundle(snapshot,'Research unavailable','Source collection unavailable; assessment uses existing portfolio data.')
        stage(research['outcome']+'; preparing assessment with existing portfolio data')
        from financial_source_resolution import adjustments_enabled,source_bindings
        adjustment_active=adjustments_enabled() if adjustments is None else adjustments
        financial_view=None
        captured_bindings=source_bindings(collector.sources) if collector is not None and collector.enabled else {}
        if adjustment_active:
            from research_calculations import build_adjusted
            stage('Resolving financial sources and recalculating approved metrics')
            financial_view=build_adjusted(holdings,metrics,research,captured_bindings,analysis_type,model,instructions,yahoo_facts=yahoo_facts,**options)
            snapshot=financial_view.effective
        stage('Validating financial calculations')
        validation_started=time.monotonic()
        validation=validate_financials(snapshot.inputs,snapshot.payload)
        financial_validation_seconds=time.monotonic()-validation_started
        log_event(_LOGGER,'ai_financial_validation','Local validation completed',snapshot_id=snapshot.snapshot_id,**validation['summary'])
        # Gate: a material independent-calculation failure in the FINAL prepared snapshot stops the run before any paid request.
        from ai_preflight import FinancialPreflightError, blocking_failures
        _material=blocking_failures(validation)
        if _material: raise FinancialPreflightError(_material)
        stage('Building AI context and requesting analysis')
        kwargs={'client_factory':client_factory} if client_factory else {}
        if publication_guard:
            def _before(segment_key):
                # Avoid paying for later segments of an assessment that can no longer be published.
                if not publication_guard(): raise ValueError('Portfolio changed before the next AI request')
            kwargs['before_request']=_before
        kwargs.update(run_options or {})
        previous=service.load() if enhanced else None
        previous_evidence=(previous.metadata or {}).get('enhanced_evidence') if previous else None
        run_ai_analysis(snapshot.payload,analysis_type,model,instructions,state=state,snapshot=snapshot,validation=validation,research=research,enhanced=enhanced,previous_assessment=previous_evidence,progress=stage,**kwargs)
        state.context_diagnostics.update(preparation_seconds=round(preparation_seconds,6),financial_validation_seconds=round(financial_validation_seconds,6))
        if state.context_diagnostics.get('stop_type')=='authorization_stop':
            # Intentional stop after validated, checkpointed segment(s): not a failure, nothing is published
            # (neither a partial AI assessment nor a financial publication), the prior assessment stays untouched.
            from portfolio_ai_presentation import event
            state.context_diagnostics.update(request_duration_seconds=round(time.monotonic()-started,3),selected_model=model,
                persistence_status='not_saved',publication_status='not_published',execution_status='controlled_stop')
            state.context_diagnostics.pop('failure_category',None)
            state.last_stage='controlled_stop'
            event('controlled_stop',{'snapshot_id':correlation_id,'model':model,'context_diagnostics':state.context_diagnostics},execution_status='controlled_stop')
            return state
        if financial_view:
            # A late result never publishes over holdings/Yahoo/override edits.
            # The UI supplies a current-input guard; callers may add stronger
            # transactional guards. Recheck source expiry after provider latency.
            if publication_guard and not publication_guard():raise ValueError('Portfolio changed during assessment')
            from research_evidence import utc_now
            if any(f.get('applied') for f in financial_view.state['audit']['decisions']):
                check=build_adjusted(holdings,metrics,research,captured_bindings,analysis_type,model,instructions,yahoo_facts=yahoo_facts,**options)
                if check.state['audit']['decisions']!=financial_view.state['audit']['decisions']:
                    # Timestamps differ between views, so compare selected values
                    # and source IDs rather than the audit timestamp itself.
                    signature=lambda v:[(d['ticker'],d['field'],d['effective_value'],d['applied'],d['evidence_ids']) for d in v.state['audit']['decisions']]
                    if signature(check)!=signature(financial_view):raise ValueError('Research eligibility changed during assessment')
            publication=financial_view.state
            service.publication_guard=publication_guard
            publication['ai_status']='Unavailable' if state.error_message else 'Available for captured snapshot'
            if state.error_message:
                service.publish_financial(publication)
                return state
            state.integrated_result['financial_state']=publication
            if '## Research-backed financial changes' not in state.result_markdown:
                state.result_markdown+='\n\n## Research-backed financial changes\n'+json_change_summary(publication['audit'])
        if state.error_message:
            from portfolio_ai_presentation import event,failure_category
            state.context_diagnostics.update(request_duration_seconds=round(time.monotonic()-started,3),
                selected_model=model,persistence_status='not_saved')
            state.context_diagnostics['failure_category']=state.context_diagnostics.get('provider_failure_category') or failure_category(state.error_message+' '+state.error_detail)
            event('failed',{'snapshot_id':correlation_id,'model':model,'context_diagnostics':state.context_diagnostics},failure_category=state.context_diagnostics['failure_category'])
            return state
        stage('Saving validated analysis')
        state.integrated_result['request_duration_seconds']=round(time.monotonic()-started,3)
        state.context_diagnostics['request_duration_seconds']=state.integrated_result['request_duration_seconds']
        state.context_diagnostics['estimated_output_tokens']=state.integrated_result.get('estimated_output_tokens')
        state.context_diagnostics['selected_model']=model
        if not publication_guard():
            raise ValueError('Portfolio configuration changed during assessment')
        service.publication_guard=publication_guard
        from datetime import datetime,timezone
        state.integrated_result['completed_at_utc']=datetime.now(timezone.utc).isoformat(timespec='seconds')
        state.integrated_result['execution_started_at']=started_at
        state.context_diagnostics['persistence_status']='saved'
        persistence_started=time.monotonic()
        save_successful_analysis_snapshot(service,state)
        state.context_diagnostics['persistence_seconds']=round(time.monotonic()-persistence_started,6)
        from portfolio_ai_presentation import event
        coverage=state.context_diagnostics.get('enhanced_coverage') or {}
        event('completed',state.integrated_result,duration_seconds=round(time.monotonic()-started,6),
            holding_count=coverage.get('holding_count',0),section_count=len(coverage.get('sections',[])),persistence_status='saved')
        stage('Completed')
    except Exception as exc:
        for key,value in successful.items(): setattr(state,key,value)
        state.error_message='AI Analysis could not be completed and saved.'
        from portfolio_ai_presentation import event,failure_category
        category=failure_category(str(exc))
        if category=='unknown' and current_stage=='Saving validated analysis': category='persistence'
        state.context_diagnostics.update(failure_category=category,persistence_status='failed',request_duration_seconds=round(time.monotonic()-started,6))
        event('failed',{'snapshot_id':correlation_id,'model':model,'context_diagnostics':state.context_diagnostics},failure_category=category)
        from research_calculations import AdjustmentValidationError
        from ai_preflight import FinancialPreflightError
        if isinstance(exc,FinancialPreflightError):
            state.error_message='AI request not sent: material financial calculation failures must be corrected first ('+', '.join(str(f.get('validation_id')) for f in exc.failures[:5])+').'
            state.context_diagnostics['blocking_validation_failures']=[f.get('validation_id') for f in exc.failures]
            state.context_diagnostics['persistence_status']='not_attempted'
            state.context_diagnostics['provider_requests_sent']=0
        if isinstance(exc,AdjustmentValidationError):
            state.context_diagnostics['financial_adjustment_validation']=exc.report
            state.error_message='Research-adjusted calculations failed independent validation; prior valid financial state preserved.'
            try:service.record_financial_failure(exc.report)
            except Exception:pass # A failed diagnostic write cannot replace prior finance.
        state.last_stage='error'
        log_event(_LOGGER,'ai_analysis_failed','Manual analysis failed; prior success preserved',error_type=type(exc).__name__)
    finally:
        if hasattr(service,'publication_guard'):service.publication_guard=None
        _LOCK.release()
    return state


def load_transaction_evidence(path):
    """Read safe source fields from an existing DB; never migrate or create it."""
    from contextlib import closing
    from pathlib import Path
    import sqlite3
    if path is None or not Path(path).is_file(): return []
    fields=('ticker','transaction_type','transaction_status','transaction_date','shares','price_per_share',
        'gross_proceeds','net_proceeds','explicit_fees','proceeds_adjustment','cost_basis_sold','cost_basis_method',
        'realized_gain_loss','shares_before','shares_after','cost_basis_before','cost_basis_after')
    with closing(sqlite3.connect('file:'+Path(path).resolve().as_posix()+'?mode=ro',uri=True)) as connection:
        columns={r[1] for r in connection.execute('PRAGMA table_info(transactions)')}
        selected=[key for key in fields if key in columns]
        if not selected: return []
        rows=connection.execute('SELECT transaction_id,'+','.join(selected)+' FROM transactions ORDER BY rowid').fetchall()
        records=[dict(zip(['transaction_id']+selected,row)) for row in rows]
        tables={r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'hd_sale_details' in tables:
            detail_columns={r[1] for r in connection.execute('PRAGMA table_info(hd_sale_details)')}
            wanted=[c for c in ('residual_shares','residual_confirmed','remaining_cost_source') if c in detail_columns]
            details={r[0]:r[1:] for r in connection.execute('SELECT transaction_id,'+','.join(wanted or ['transaction_id'])+' FROM hd_sale_details')}
            for record in records:
                if record['transaction_id'] in details:
                    values=dict(zip(wanted,details[record['transaction_id']]))
                    record['hd_fee_semantics']='UNCLASSIFIED_FEE_DEDUCTION'
                    record['hd_residual_shares']=values.get('residual_shares')
                    record['hd_residual_confirmed']=bool(values.get('residual_confirmed'))
                    record['hd_remaining_cost_source']=values.get('remaining_cost_source')
        for record in records: record.pop('transaction_id',None)
    return records
