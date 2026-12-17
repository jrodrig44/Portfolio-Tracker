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


def prepare_snapshot(holdings,metrics,analysis_type,model,instructions,**options):
    """Copy resolved input/output frames before any potentially blocking work.

    Private holding notes, IDs, credentials and filesystem paths are excluded.
    Explicit empty enrichment suppresses the legacy on-demand Yahoo fetch.
    """
    configuration=options.pop("analysis_configuration", None)
    holdings=copy.deepcopy(holdings); metrics=metrics.copy(deep=True)
    options=copy.deepcopy(options)
    options.setdefault('external_context',{})
    if 'hd_historical_context' not in options:
        from hd_espp_integration import load_hd_historical_integration_context
        options['hd_historical_context']=load_hd_historical_integration_context(metrics)
    payload=build_export_payload(holdings,metrics,**options)
    custody=options.get('hd_historical_context',{}).get('reconciliation',{}).get('current_custody') or {}
    from portfolio_analysis import contribution_context
    # Reuse the approved employer classification policy, including existing
    # ESPP treatment, without embedding a ticker assumption in new AI rules.
    employer_tickers={r['ticker'] for r in contribution_context(metrics).get('employer_stock_rows',[])}
    payload['validation_context']={'fund_weights':options.get('fund_weights',{}),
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
                if k!='current_price' and value==0 and all(finite_float(row.get(field)) is None for field in ('annual_div_per_share','effective_annual_div_per_share','estimated_annual_distribution_per_share')):
                    # Display preparation fills absent distributions with zero;
                    # that fallback is not source evidence of a suspended payout.
                    source[k]=None
        sources.append(source)
    return capture_snapshot(sources,payload,configuration or {'analysis_type':analysis_type,'model':model,'instructions':instructions})


def execute_manual_analysis(holdings,metrics,analysis_type,model,instructions,*,service,state=None,client_factory=None,progress=None,research_collector=None,**options):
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
    started=time.monotonic()
    correlation_id=""
    def stage(name):
        """Publish stage names only; never expose financial payloads in logs."""
        if progress: progress(name)
        log_event(_LOGGER,'ai_analysis_stage','Manual analysis lifecycle',stage=name,snapshot_id=correlation_id)
    try:
        stage('Preparing portfolio data')
        snapshot=prepare_snapshot(holdings,metrics,analysis_type,model,instructions,**options)
        correlation_id=snapshot.snapshot_id
        # Source collection is owned by this explicit global click/admission,
        # never prepare_snapshot, refresh, tab rendering or Supplemental Research.
        from financial_research import configured_collector,disabled_bundle
        stage('Checking cached financial evidence')
        try:
            collector=research_collector if research_collector is not None else configured_collector(service.db_path)
            research=collector.collect(snapshot,stage) if collector else disabled_bundle(snapshot)
        except Exception:
            # Configuration/cache/retrieval failure cannot suppress ordinary
            # deterministic validation or erase the previous successful report.
            research=disabled_bundle(snapshot,'Research unavailable','Source collection unavailable; assessment uses existing portfolio data.')
        stage(research['outcome']+'; preparing assessment with existing portfolio data')
        stage('Validating financial calculations')
        validation=validate_financials(snapshot.inputs,snapshot.payload)
        log_event(_LOGGER,'ai_financial_validation','Local validation completed',snapshot_id=snapshot.snapshot_id,**validation['summary'])
        stage('Building AI context and requesting analysis')
        kwargs={'client_factory':client_factory} if client_factory else {}
        run_ai_analysis(snapshot.payload,analysis_type,model,instructions,state=state,snapshot=snapshot,validation=validation,research=research,**kwargs)
        if state.error_message: return state
        stage('Saving validated analysis')
        state.integrated_result['request_duration_seconds']=round(time.monotonic()-started,3)
        state.context_diagnostics['request_duration_seconds']=state.integrated_result['request_duration_seconds']
        state.context_diagnostics['estimated_output_tokens']=state.integrated_result.get('estimated_output_tokens')
        state.context_diagnostics['selected_model']=model
        state.context_diagnostics['actual_provider_credits']=None
        save_successful_analysis_snapshot(service,state)
        stage('Completed')
    except Exception as exc:
        state.error_message='AI Analysis could not be completed and saved.'
        state.last_stage='error'
        log_event(_LOGGER,'ai_analysis_failed','Manual analysis failed; prior success preserved',error_type=type(exc).__name__)
    finally:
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
        rows=connection.execute('SELECT '+','.join(selected)+' FROM transactions ORDER BY rowid').fetchall()
    return [dict(zip(selected,row)) for row in rows]
