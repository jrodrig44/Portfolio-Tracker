"""Explicit public-only diagnostics; no portfolio database or AI provider calls.

Configuration checks are offline. A live HTTP/metric trial requires a CLI flag.
SEC is independent and opt-in, so absent private contact never blocks issuers.
All output is controlled codes/public provenance, never exception/header text.
"""
import argparse
from collections import Counter
from datetime import timedelta
import json
import os
from pathlib import Path
import tempfile
import time
from research_sources import read_source_configuration,SEC_DIRECTORY,SEC_FACTS,parse_directory,parse_sec_facts
from research_retrieval import PublicRetriever,parse_rows,validate_sec_identity
from research_evidence import ResearchRequest,verify_row,current_evidence,utc_now
from research_store import ResearchStore


def configuration_values():
    """Preserve dotenv < process environment precedence without printing secrets."""
    from dotenv import dotenv_values
    root=Path(__file__).resolve().parent
    allowed=('PORTFOLIO_PUBLIC_RESEARCH_ENABLED','PORTFOLIO_RESEARCH_SOURCE_FILE','PORTFOLIO_RESEARCH_USER_AGENT','ONEMIN_AI_MODEL','ONEMIN_AI_BASE_URL')
    values=dotenv_values(root/'.env')
    return {key:os.environ.get(key,values.get(key,'')) or '' for key in allowed}


def check_configuration(path,values):
    """Distinguish disabled, missing, invalid and configured without network."""
    output=dict(production_research='Configured' if values.get('PORTFOLIO_PUBLIC_RESEARCH_ENABLED','').lower()=='true' else 'Disabled',
                paid_ai_requests=0,sec_status='Pending configuration',sources=[],errors=[])
    try: specs,sec,overrides=read_source_configuration(path)
    except ValueError as exc:
        output['configuration']='Missing configuration' if 'missing' in str(exc) else 'Invalid configuration'
        output['errors'].append(str(exc));return output,[],{}
    output['configuration']='Configured' if path else 'Missing configuration'
    if not path: output['errors'].append('Supply --config or PORTFOLIO_RESEARCH_SOURCE_FILE')
    output['sec_configured']=sec
    if sec:
        try: validate_sec_identity(values.get('PORTFOLIO_RESEARCH_USER_AGENT',''));output['sec_status']='Configured; live test not requested'
        except ValueError: output['sec_status']='Pending configuration: private application/contact identification required'
    # Disabled entries are reported by ID only; they cannot silently execute.
    if path:
        raw=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        output['disabled_sources']=[s.get('source_id','unidentified') for s in raw.get('sources',[]) if s.get('enabled',True) is False]
    output['sources']=[dict(source_id=s.source_id,organization=s.organization,approved_domain=s.approved_domain or __import__('urllib.parse',fromlist=['urlsplit']).urlsplit(s.url_template).hostname,
        adapter=s.adapter,metrics=list(s.metrics),security_types=list(s.security_types),status='Configured',access_policy_url=s.access_policy_url) for s in specs]
    return output,specs,overrides


def smoke_source(spec,*,metrics=False,retriever=None,now=None):
    """Fetch once, then authenticate metrics and temporary cache independently.

    HTTP success alone never becomes Verified live. Public identity is drawn
    only from the reviewed instrument mapping, not any portfolio ownership.
    """
    now=now or utc_now();retriever=retriever or PublicRetriever('Portfolio Tracker public research/2.3.0',timeout=spec.request_timeout_seconds)
    started=time.perf_counter()
    result=dict(source_id=spec.source_id,source_organization=spec.organization,source_url=spec.url_template,status='Connectivity blocked',paid_ai_requests=0,evaluated_at=now.isoformat())
    if not spec.instruments: return {**result,'status':'Missing configuration','reason':'Reviewed public instrument mapping required'}
    ticker,identity=next(iter(spec.instruments.items()))
    request=ResearchRequest(ticker,spec.security_types[0],identity['instrument_id'],identity['share_class'],identity.get('currency','USD'))
    try: document=retriever.fetch(spec,spec.url_for(request))
    except TimeoutError: return {**result,'reason':'Source timeout; no retry','external_requests':retriever.requests,'total_seconds':round(time.perf_counter()-started,6)}
    except (ValueError,OSError): return {**result,'reason':'Source transport/access validation failed; no retry','external_requests':retriever.requests,'total_seconds':round(time.perf_counter()-started,6)}
    result.update(status='Retrieval successful',http_status=document.get('status',200),content_type=document['content_type'],bytes=len(document['body']),fingerprint=document['fingerprint'])
    result['retrieval_seconds']=round(time.perf_counter()-started,6)
    if not metrics: return result
    if spec.adapter=='ishares_holdings_csv':
        from research_sources import ishares_coverage_diagnostic
        result['holdings_coverage_diagnostic']=ishares_coverage_diagnostic(document,spec)
    parse_started=time.perf_counter()
    try: rows=parse_rows(document,spec)
    except (ValueError,TypeError,KeyError,UnicodeError): return {**result,'status':'Parsing failed','reason':'Response does not satisfy reviewed adapter structure/identity'}
    result['parsing_seconds']=round(time.perf_counter()-parse_started,6)
    validation_started=time.perf_counter();facts=[];rejected=0
    for row in rows:
        try: facts.append(verify_row(row,request,spec,document['url'],document['fingerprint'],now))
        except (ValueError,TypeError,KeyError): rejected+=1
    from financial_research import _validate_weight_sets
    facts=_validate_weight_sets([current_evidence(f,now) for f in facts]);eligible=[f for f in facts if f.status=='Verified']
    result['validation_seconds']=round(time.perf_counter()-validation_started,6)
    result.update(status=('Implemented and simulated' if getattr(retriever,'simulated',False) else 'Successfully verified live financial evidence') if eligible else 'Evidence validation failed',
        ticker=ticker,instrument_id=request.instrument_id,share_class=request.share_class,parsed_rows=len(rows),
        valid_evidence_count=len(eligible),rejected_evidence_count=rejected+len(facts)-len(eligible),status_counts=dict(Counter(f.status for f in facts)),
        verified_metrics=sorted({f.metric for f in eligible}),effective_dates=sorted({f.effective_date for f in eligible}),
        currencies=sorted({f.currency for f in eligible}),units=sorted({f.unit for f in eligible}),dataset_complete=False,
        publication_date='Not reported; issuer holdings as-of disclosure used explicitly',limitation='Partial disclosed long-only holdings or equity-weight aggregates only; no completeness or ticker-only security ownership; excluded exposure remains unresolved')
    if spec.adapter in ('issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html','jpm_factsheet_pdf'):
        from distribution_history import summarize_history
        history=summarize_history(facts,now=now)
        result.update(publication_date='Source publication retained when explicitly disclosed; otherwise unknown',
            limitation='Research evidence only. History is observed, not a certified complete payment schedule; split-dependent growth withheld without corporate-action verification.',
            distribution_history=[{k:r.get(k) for k in ('ticker','evidence_count','observed_frequency','growth_percent','trailing_twelve_month','previous_twelve_month')} for r in history['summaries']])
    with tempfile.TemporaryDirectory(prefix='pt-public-diagnostic-') as directory:
        store=ResearchStore(Path(directory)/'evidence.sqlite')
        store.save_document(document['url'],document['fingerprint'],{'source_policy_fingerprint':spec.fingerprint()},now,facts)
        before=retriever.requests;cached=store.facts(document['url'],now)
        result['cache_verified_records']=sum(f.status=='Verified' for f in cached)
        result['cache_external_requests']=retriever.requests-before
        result['expired_records_after_review']=sum(f.status=='Stale' for f in store.facts(document['url'],now+timedelta(days=8)))
    result['external_requests']=retriever.requests
    result['total_seconds']=round(time.perf_counter()-started,6)
    return result


def main(argv=None):
    """Run offline by default; optional live issuer checks never call paid AI."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--source',action='append',default=[])
    parser.add_argument('--live-connectivity',action='store_true')
    parser.add_argument('--live-metrics',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv);values=configuration_values()
    path=args.config or values.get('PORTFOLIO_RESEARCH_SOURCE_FILE') or None
    result,specs,_=check_configuration(path,values)
    result['sec_live_test']='Skipped by instruction; SEC connectivity pending configuration; implementation retained'
    if args.source and set(args.source)-{s.source_id for s in specs}: result['errors'].append('Requested source is missing or disabled')
    if args.live_connectivity or args.live_metrics:
        result['live_results']=[smoke_source(s,metrics=args.live_metrics) for s in specs if not args.source or s.source_id in args.source]
    else: result['live_results']=[]
    body=json.dumps(result,indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(body+'\n',encoding='utf-8')
    print(body)
    successful={'Successfully verified live financial evidence'} if args.live_metrics else {'Retrieval successful'}
    return 1 if result['errors'] or any(r['status'] not in successful for r in result['live_results']) else 0


if __name__=='__main__':raise SystemExit(main())
