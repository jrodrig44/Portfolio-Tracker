"""Manual Phase 5A evidence collection; no score/input corrections or paid search.

The existing global admission lock owns collection and one assessment request.
Public requests use only ResearchRequest fields. Provider-native web search stays
off; configured adapters and verified local parsing supply supplemental evidence.
"""
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from itertools import combinations
import hashlib
import json
import os
import time
import uuid
from research_policy import PROFILES,provider_capabilities,METRICS,review_interval
from research_evidence import ResearchRequest,Evidence,current_evidence,verify_row,compare,verified_overlap,utc_now
from research_retrieval import PublicRetriever,parse_rows
from research_sources import read_source_configuration,SEC_DIRECTORY,SEC_FACTS,parse_directory,parse_sec_facts
from research_store import ResearchStore

OUTCOMES={'Research disabled','Research unavailable','Research completed','Research partially completed',
          'Verified cached evidence used','Some sources unavailable','Conflicting information detected'}


def plan_requests(snapshot):
    """Dynamically select active public securities, preserving unknown types.

    Existing option-ticker classifications are research hints, not new verified
    fund characteristics. Reconciled Equate-only ownership remains eligible.
    """
    from portfolio_analysis import canonical_asset_type
    from income_quality_engine import OPTION_INCOME_ETFS
    active={r.get('ticker') for r in snapshot.inputs if _positive(r.get('shares'))}
    custody=snapshot.payload.get('validation_context',{}).get('hd_custody',{})
    # Existing reconciliation owns the external-security identity. Do not infer
    # new ownership or send quantities; include reconciled zero-custody security
    # when its existing source row is the one with captured external exposure.
    if _positive(custody.get('equate_shares')):
        for row in snapshot.inputs:
            if row.get('espp_biweekly_contribution') or (snapshot.payload.get('validation_context',{}).get('health_inputs',{}).get(row.get('ticker'),{}).get('employer_stock')):
                active.add(row.get('ticker'))
    result=[]
    for row in snapshot.inputs:
        ticker=row.get('ticker')
        if ticker not in active: continue
        asset=canonical_asset_type(row.get('asset_type'))
        kind={'Stock':'stock','REIT':'reit','ETF':'equity_etf','Bond Fund':'bond_fund'}.get(asset,'unresolved')
        if str(row.get('asset_type') or '').strip().lower() in ('','none','nan','etf/stock'):
            kind='unresolved'
        if kind=='equity_etf' and ticker in OPTION_INCOME_ETFS: kind='option_income_etf'
        request=ResearchRequest(str(ticker),kind)
        if request.ticker not in {r.ticker for r in result}: result.append(request)
    return result


def _positive(value):
    """Eligibility parsing never serializes ownership into public requests."""
    from portfolio_validation import number
    parsed=number(value)
    return parsed is not None and parsed>0


def disabled_bundle(snapshot,outcome='Research disabled',reason='Public-source research is not activated.'):
    """Explicit unavailable state; it does not claim retrieval completed."""
    return dict(research_boundary_version='5A',run_id=uuid.uuid4().hex,snapshot_id=snapshot.snapshot_id,
        captured_at=utc_now().isoformat(),outcome=outcome,reason=reason,facts=[],comparisons=[],correction_candidates=[],
        coverage=[],failures=[],external_requests=0,cache_hits=0,paid_research_requests=0,
        provider_web_search=False,elapsed_seconds=0,overlap={'shared':[]},application_managed_retrieval=False)


class ResearchCollector:
    """Incremental source collection with isolated failure and immutable history."""
    def __init__(self,store,sources=(),*,retriever=None,sec_enabled=False,enabled=False,
                 now_factory=utc_now,review_days=None):
        self.store=store;self.sources=tuple(sources);self.retriever=retriever
        self.sec_enabled=sec_enabled;self.enabled=enabled;self.now_factory=now_factory;self.review_days=review_days or {}

    def collect(self,snapshot,progress=None):
        """Cache → bounded retrieval → local verification → comparison → history.

        Failed sources retain earlier evidence at its original age. A partial
        refresh never stamps unrefreshed facts as current. Source failures do not
        abort the ordinary financial assessment or alter any production input.
        """
        if not self.enabled: return disabled_bundle(snapshot)
        if self.retriever is None or not (self.sources or self.sec_enabled):
            return disabled_bundle(snapshot,'Research unavailable','No approved source adapters or public retriever configured.')
        started=time.monotonic();now=self.now_factory();bundle=disabled_bundle(snapshot,'Research unavailable')
        # A collector can be reused by tests/manual sessions. Budgets count this
        # admitted execution, while the process-wide host-rate state persists.
        self.retriever.requests=0;self.retriever.started=None
        bundle.update(reason='',application_managed_retrieval=True)
        stage=lambda text:progress(text) if progress else None
        stage('Checking cached financial evidence')
        requests=plan_requests(snapshot);facts=[];seen_urls={};directory={};directory_stale=False
        def failure(url,reason):
            """Bound error metadata; never persist a remote body or arbitrary error prose."""
            bundle['failures'].append(dict(source_url=url,reason=reason))
            self.store.attempt(url,now,'unavailable',reason)
        if self.sec_enabled and any(r.security_type in SEC_DIRECTORY.security_types for r in requests):
            url=SEC_DIRECTORY.url_template
            cached=self.store.cached_document(url,now,days=30)
            if cached and cached.get('source_policy_fingerprint')!=SEC_DIRECTORY.fingerprint(): cached=None
            if cached is not None:
                directory=cached.get('directory',{});bundle['cache_hits']+=1
            else:
                try:
                    stage('Researching missing information')
                    document=self.retriever.fetch(SEC_DIRECTORY,url)
                    directory=parse_directory(document)
                    identity=hashlib.sha256((url+document['fingerprint']+now.isoformat()).encode()).hexdigest()
                    self.store.save_document(url,identity,{'directory':directory,'source_policy_fingerprint':SEC_DIRECTORY.fingerprint(),'adapter':'sec_directory'},now)
                except Exception as exc:
                    failure(url,_reason(exc))
                    old=self.store.cached_document(url,now,days=30,include_stale=True)
                    if old:
                        directory=old.get('directory',{});directory_stale=True
        jobs=[]
        for request in requests:
            if request.ticker in directory and request.security_type in SEC_FACTS.security_types:
                jobs.append((SEC_FACTS,replace(request,instrument_id='CIK:'+directory[request.ticker],share_class='issuer')))
            for spec in self.sources:
                identity=spec.instruments.get(request.ticker)
                # A reviewed single-class mapping can admit an unclassified
                # active holding. This dispatch hint is not a classification fact.
                hinted=replace(request,security_type=spec.security_types[0]) if request.security_type=='unresolved' and len(spec.security_types)==1 else request
                if hinted.security_type in spec.security_types and isinstance(identity,dict):
                    jobs.append((spec,replace(hinted,instrument_id=str(identity.get('instrument_id','')),
                        share_class=str(identity.get('share_class','')),currency=str(identity.get('currency','USD')))))
        for spec,request in jobs:
            try: url=spec.url_for(request)
            except ValueError as exc:
                failure(spec.source_id,_reason(exc));continue
            cached=self.store.facts(url,now)
            relevant=[f for f in cached if f.ticker==request.ticker and f.metric in spec.metrics]
            # A changed source identity/parser/tier must not inherit an older
            # verification decision. Shortening review policy also takes effect
            # without rewriting the captured historical evidence.
            relevant=[replace(f,status='Stale',reason='Source policy changed or current review interval expired')
                if f.status in ('Verified','Partially verified','Stale') and (spec.fingerprint() not in f.verification_method or datetime.fromisoformat(f.retrieved_at)+review_interval(f.metric,self.review_days)<=now)
                else f for f in relevant]
            if spec.adapter=='sec_companyfacts' and directory_stale:
                # An expired ticker/CIK link may have changed. Retain old facts
                # as stale history only; never fetch a new issuer through it or
                # promote those records into a current correction candidate.
                facts.extend(replace(f,status='Stale',reason='SEC identity directory expired and could not refresh') for f in relevant)
                continue
            current={f.metric for f in relevant if f.status=='Verified'}
            expected=set(spec.metrics)&set(PROFILES[request.security_type])
            if not expected: expected=set(spec.metrics)
            # A successfully retrieved partial document is still cached at its
            # shortest configured metric interval. Missing fields keep their
            # original status; a second click need not fetch identical content.
            days=min((self.review_days.get(m,METRICS[m].review_days) for m in spec.metrics),default=1)
            recent_document=self.store.cached_document(url,now,days=days)
            policy_matches=recent_document is not None and recent_document.get('source_policy_fingerprint')==spec.fingerprint()
            if expected<=current or (relevant and policy_matches):
                bundle['cache_hits']+=1;facts.extend(relevant);continue
            try:
                stage('Researching missing information')
                if url not in seen_urls: seen_urls[url]=self.retriever.fetch(spec,url)
                document=seen_urls[url]
                stage('Verifying external sources')
                rows=parse_sec_facts(document,request) if spec.adapter=='sec_companyfacts' else parse_rows(document,spec)
                verified=[]
                for row in rows:
                    # Multi-security documents are fetched once. Only the exact
                    # requested identity is processed; other public rows stay local.
                    if row.get('ticker')!=request.ticker: continue
                    try: verified.append(verify_row(row,request,spec,document['url'],document['fingerprint'],now,self.review_days))
                    except (ValueError,TypeError,KeyError):
                        bundle['failures'].append(dict(source_url=url,reason='Unsupported financial row withheld'))
                verified=_validate_weight_sets(verified)
                if not verified: raise ValueError('Source has no supporting financial evidence')
                document_id=hashlib.sha256((url+document['fingerprint']+spec.fingerprint()+now.isoformat()+request.ticker).encode()).hexdigest()
                self.store.save_document(url,document_id,{'fact_ids':[f.evidence_id for f in verified],
                    'fingerprint':document['fingerprint'],'source_policy_fingerprint':spec.fingerprint(),
                    'adapter':spec.adapter,'field_map':spec.field_map,'rows_path':spec.rows_path,
                    'metadata_map':spec.metadata_map,'literal_fields':spec.literal_fields,'value_maps':spec.value_maps},now,verified)
                facts.extend(verified)
                # Preserve previously supported fields absent from this partial
                # refresh, with their original timestamps/statuses and IDs.
                keys={_fact_key(f) for f in verified if f.status in ('Verified','Partially verified','Stale')}
                facts.extend(f for f in relevant if _fact_key(f) not in keys)
            except Exception as exc:
                failure(url,_reason(exc));facts.extend(relevant)
        stage('Comparing financial information')
        facts=list({f.evidence_id:f for f in facts}.values())
        comparisons=[]
        groups={}
        for fact in facts: groups.setdefault((fact.ticker,fact.metric,fact.subject_id),[]).append(fact)
        for group in groups.values():
            for left,right in combinations(group,2):
                if left.source_url!=right.source_url: comparisons.append(compare(left,right,now))
        # Yahoo/application estimates lacking period/share-class conventions
        # are explicitly incomparable, never fabricated correction candidates.
        for request in requests:
            source=next((r for r in snapshot.inputs if r.get('ticker')==request.ticker),{})
            if source.get('annual_div_per_share') is not None:
                for fact in facts:
                    if fact.ticker==request.ticker and fact.metric in ('dividend_per_share','annual_dividend_per_share','distribution_per_share'):
                        comparisons.append(dict(left='captured-application:'+request.ticker,right=fact.evidence_id,status='Incomparable',
                            correction_candidate=False,reason='Captured annual estimate lacks independently authenticated share-class/period/distribution conventions; Yahoo/user-override precedence is preserved.'))
        verified_facts=[f for f in facts if f.status=='Verified']
        conflicts=[c for c in comparisons if c['status']=='Conflicting']
        conflict_ids={c[k] for c in conflicts for k in ('left','right')}
        # Source support stays immutable in the cache. The run view separately
        # records that supported measurements disagree and need human review.
        facts=[replace(f,status='Conflicting',reason='Comparable verified sources disagree') if f.evidence_id in conflict_ids else f for f in facts]
        for request in requests:
            requested=set(PROFILES[request.security_type]);supported={f.metric for f in verified_facts if f.ticker==request.ticker}
            bundle['coverage'].append(dict(ticker=request.ticker,security_type=request.security_type,classification_basis='existing application classification; research hint',
                requested=sorted(requested),verified=sorted(requested&supported),missing=sorted(requested-supported)))
        complete=bool(requests) and all(not row['missing'] and row['requested'] for row in bundle['coverage'])
        outcome='Conflicting information detected' if conflicts else 'Research completed' if complete else 'Research partially completed' if verified_facts else 'Some sources unavailable' if bundle['failures'] else 'Research unavailable'
        if verified_facts and not conflicts and not seen_urls and bundle['cache_hits']: outcome='Verified cached evidence used'
        bundle.update(outcome=outcome,facts=[f.to_dict() for f in facts],comparisons=comparisons,
            correction_candidates=[c for c in conflicts if c['correction_candidate']],overlap=verified_overlap(facts,now),
            external_requests=self.retriever.requests,elapsed_seconds=round(time.monotonic()-started,3),
            simulated=bool(getattr(self.retriever,'simulated',False)))
        # New captured runs also use the same derived-state engine as history.
        bundle=current_bundle(bundle,now)
        self.store.save_run(bundle)
        return bundle


def _fact_key(fact):
    """Preserve separately reported periods/conventions and security-level rows."""
    return (fact.ticker,fact.metric,fact.period_start,fact.period_end,fact.measurement,fact.subject_id,fact.share_class,fact.distribution_kind,fact.adjustment)


def _reason(exc):
    """Classify failures without leaking headers, bodies, paths or credentials."""
    if isinstance(exc,(TimeoutError,TimeoutError.__base__)): return 'Source retrieval/verification unavailable'
    return 'Source retrieval/verification unavailable ('+type(exc).__name__+')'


def _validate_weight_sets(facts):
    """Missing weight remains unresolved; duplicates/excess cannot imply coverage."""
    from decimal import Decimal
    from research_evidence import decimal_value
    result=list(facts);groups={}
    for i,fact in enumerate(facts):
        if fact.metric in ('holding_weight','sector_weight','geographic_weight'):
            groups.setdefault((fact.ticker,fact.instrument_id,fact.share_class,fact.metric,fact.effective_date,fact.period_start,fact.period_end,fact.source_url),[]).append(i)
    for indices in groups.values():
        rows=[facts[i] for i in indices]
        try: total=sum((decimal_value(f.value) for f in rows),Decimal(0))
        except ValueError:
            for i in indices: result[i]=replace(facts[i],status='Unsupported',dataset_complete=False,reason='Invalid holdings amount')
            continue
        subjects=[f.subject_id for f in rows]
        invalid=total>Decimal('1.00000001') or (rows[0].metric=='holding_weight' and len(set(subjects))!=len(subjects))
        complete=not invalid and abs(total-1)<=Decimal('.00000001') and all(f.dataset_complete for f in rows)
        for i in indices:
            result[i]=replace(facts[i],dataset_complete=complete,status='Unsupported' if invalid else facts[i].status,
                reason='Duplicate/excess reported weights' if invalid else facts[i].reason)
    return result


def configured_collector(db_path):
    """Default disabled; no source HTTP or SQLite creation on startup/import.

    Activation requires a reviewed local source configuration and declared
    public application identity. Native paid search is never activated here.
    """
    enabled=os.environ.get('PORTFOLIO_PUBLIC_RESEARCH_ENABLED','').strip().lower()=='true'
    if not enabled: return None
    sources,sec,overrides=read_source_configuration(os.environ.get('PORTFOLIO_RESEARCH_SOURCE_FILE'))
    # Personal identification is needed only for SEC; issuer downloads use a
    # fixed public application agent and never receive the private contact.
    user_agent=os.environ.get('PORTFOLIO_RESEARCH_USER_AGENT','') or 'Portfolio Tracker public research/2.3.0'
    retriever=PublicRetriever(user_agent)
    return ResearchCollector(ResearchStore(Path(db_path).with_name('financial_research.sqlite')),sources,
        retriever=retriever,sec_enabled=sec,enabled=True,review_days=overrides)


from research_validation import COMPARISON_POLICY_VERSION


def current_bundle(bundle,now=None,*,as_of=None):
    """Rebuild present decisions from facts, never from saved comparison claims.

    Phase 5A.1 only filtered old comparisons by eligible IDs. That preserved
    obsolete tolerance results and even correction flags. Captured Conflicting
    is a derived annotation: remove it before full financial revalidation, then
    reconstruct it using the approved engine at one explicit timestamp. The
    original bundle/store is never mutated and its policy/time audit is retained.
    """
    from research_validation import VALIDATION_VERSION
    now=now or utc_now();warnings=[];by_id={};original_versions=set()
    for raw in bundle.get('facts',[]):
        try:
            fact=Evidence(**raw)
            if not fact.evidence_id: raise ValueError('Missing evidence ID')
            original_versions.add(fact.validation_version or 'legacy/unrecorded')
            # A historical conflict does not independently establish current
            # support. Every semantic, authority and freshness check runs again.
            candidate=replace(fact,status='Verified') if fact.status=='Conflicting' else fact
            candidate=current_evidence(candidate,now)
            if as_of is not None:
                from research_temporal import known_as_of
                if not known_as_of(candidate,as_of,now):candidate=replace(candidate,status='Unsupported',reason='Not publicly available at requested assessment date')
            if fact.evidence_id in by_id:
                if by_id[fact.evidence_id].to_dict()!=candidate.to_dict():
                    by_id[fact.evidence_id]=replace(candidate,status='Unsupported',reason='Ambiguous duplicate evidence ID')
                    warnings.append('Ambiguous duplicate evidence ID withheld')
                continue
            by_id[fact.evidence_id]=candidate
        except (ValueError,TypeError,KeyError):
            warnings.append('Malformed historical evidence withheld')
    base=_validate_weight_sets(list(by_id.values()));by_id={f.evidence_id:f for f in base}
    pairs={};missing=[]
    for saved in bundle.get('comparisons',[]):
        # Only identifiers select the operands; none of the saved financial or
        # authority decisions are copied into the new comparison result.
        if not isinstance(saved,dict): warnings.append('Malformed historical comparison withheld');continue
        left=saved.get('left');right=saved.get('right')
        if not isinstance(left,str) or not isinstance(right,str) or left==right:
            warnings.append('Invalid comparison identifiers withheld');continue
        key=tuple(sorted((left,right)))
        if key in pairs: continue
        pairs[key]=(left,right)
    groups={}
    for f in base: groups.setdefault((f.ticker,f.metric,f.subject_id),[]).append(f)
    for group in groups.values():
        for left,right in combinations(group,2):
            if left.source_url!=right.source_url:
                pairs.setdefault(tuple(sorted((left.evidence_id,right.evidence_id))),(left.evidence_id,right.evidence_id))
    comparisons=[]
    for left_id,right_id in pairs.values():
        if left_id not in by_id or right_id not in by_id:
            missing.append((left_id,right_id))
            result=dict(left=left_id,right=right_id,status='Incomparable',correction_candidate=False,
                        reason='Underlying evidence missing; application relationships are not reconstructed from historical metadata')
        else: result=compare(by_id[left_id],by_id[right_id],now)
        comparisons.append({**result,'comparison_policy_version':COMPARISON_POLICY_VERSION,'evaluated_at':now.isoformat()})
    conflicts=[c for c in comparisons if c['status']=='Conflicting']
    disputed={c[k] for c in conflicts for k in ('left','right')}
    facts=[replace(f,status='Conflicting',reason='Current comparable verified sources disagree') if f.evidence_id in disputed else f for f in base]
    coverage=[];securities={}
    for r in bundle.get('coverage',[]):
        if isinstance(r,dict) and isinstance(r.get('ticker'),str): securities[r['ticker']]=r.get('security_type','unresolved')
    for f in facts: securities.setdefault(f.ticker,f.security_type or 'unresolved')
    for ticker,kind in securities.items():
        requested=set(PROFILES.get(kind,()))
        supported={f.metric for f in facts if f.ticker==ticker and f.status=='Verified'} & requested
        coverage.append(dict(ticker=ticker,security_type=kind,requested=sorted(requested),verified=sorted(supported),
                             missing=sorted(requested-supported),coverage_percent=round(100*len(supported)/len(requested),2) if requested else 0))
    valid=[f for f in facts if f.status=='Verified'];complete=bool(coverage) and all(r['requested'] and not r['missing'] for r in coverage)
    if missing: warnings.append('Missing comparison operands: '+str(len(missing)))
    for status in ('Stale','Unsupported','Partially verified','Unverified'):
        count=sum(f.status==status for f in facts)
        if count: warnings.append(str(count)+' '+status.lower()+' evidence records are not eligible')
    if conflicts: outcome='Conflicting information detected'
    elif valid and not bundle.get('external_requests') and bundle.get('cache_hits'): outcome='Verified cached evidence used'
    elif complete: outcome='Research completed'
    elif valid: outcome='Research partially completed'
    elif not facts and bundle.get('outcome')=='Research disabled': outcome='Research disabled'
    elif bundle.get('failures'): outcome='Some sources unavailable'
    else: outcome='Research unavailable'
    from distribution_history import summarize_history
    history=summarize_history([f for f in facts if (f.payment_date and f.unit=='currency_per_share') or f.metric in ('distribution_status','dividend_frequency')],now=now,as_of=as_of)
    return {**bundle,'facts':[f.to_dict() for f in facts],'coverage':coverage,'comparisons':comparisons,
            'distribution_history':history,
            'correction_candidates':[], 'overlap':verified_overlap(facts,now),'outcome':outcome,
            'reason':'Current evidence and comparison policies applied; historical decisions retained only in the original audit record',
            'warnings':warnings,'conflict_count':len(conflicts),'recomputed_comparison_count':len(comparisons)-len(missing),
            'verified_evidence_count':len(valid),'missing_evidence_count':sum(len(r['missing']) for r in coverage),
            'current_validation_policy_version':VALIDATION_VERSION,'comparison_policy_version':COMPARISON_POLICY_VERSION,
            'revalidated_at':now.isoformat(),'representation':'current_revalidated',
            'historical_assessment':bundle.get('historical_assessment') or dict(captured_at=bundle.get('captured_at'),outcome=bundle.get('outcome'),
                evidence_validation_versions=sorted(original_versions),
                comparison_policy_versions=sorted({str(c.get('comparison_policy_version','legacy/unrecorded')) for c in bundle.get('comparisons',[]) if isinstance(c,dict)})),
            'source_freshness':{url:sorted({f.status for f in facts if f.source_url==url}) for url in {f.source_url for f in facts}}}


def compact_research(bundle,now=None):
    """Send controlled facts/source IDs once; never full documents or instructions.

    Security-level datasets stay local; transmit counts/complete-as-of metadata
    and verified overlaps instead of copying hundreds of holdings into the AI.
    All confirmed compatible conflicts remain in the request, without truncation.
    """
    # One assessment timestamp can be shared with summary construction.
    bundle=current_bundle(bundle,now)
    sources={};facts=[];datasets={};conventions={};securities={};units={};identities={};disputed=[]
    for fact in bundle.get('facts',[]):
        if fact.get('status') not in ('Verified','Conflicting'): continue
        securities[fact['ticker']]=[fact['instrument_id'],fact['share_class']]
        url=fact['source_url'];sid='s'+str(len(sources)+1)
        if url in sources: sid=sources[url][0]
        else: sources[url]=[sid,fact['source_organization'],fact['source_tier']]
        if fact['metric']=='holding_weight':
            key=(fact['ticker'],fact['effective_date'],sid)
            entry=datasets.setdefault(key,dict(ticker=key[0],effective_date=key[1],source_id=sid,count=0,complete=True))
            entry['count']+=1;entry['complete'] &= fact['dataset_complete'];continue
        if fact.get('payment_date') and fact['metric'] in ('dividend_per_share','distribution_per_share','return_of_capital') and fact['status']=='Verified':
            continue # Payment history is summarized locally; all conflicts survive below.
        # Freshness is checked locally; full retrieval/review timestamps remain
        # in immutable evidence. Only financial dates are necessary in the AI
        # comparison contract, avoiding one context per cache retrieval time.
        context=tuple(fact[k] for k in ('currency','period_start','period_end','measurement','distribution_kind','adjustment','effective_date','publication_date'))
        if context not in conventions: conventions[context]='c'+str(len(conventions))
        units[fact['metric']]=fact['unit'];identities[fact['evidence_id']]='f'+str(len(facts))
        if fact['status']=='Conflicting': disputed.append(len(facts))
        facts.append([fact['ticker'],fact['metric'],fact['value'],sid,conventions[context],fact.get('subject_id','')])
    coverage={}
    for row in bundle.get('coverage',[]):
        key=(row['security_type'],tuple(row['verified']),tuple(row['missing']))
        coverage.setdefault(key,dict(security_type=key[0],verified=list(key[1]),missing=list(key[2]),tickers=[]))['tickers'].append(row['ticker'])
    conflicts=[]
    for original in bundle.get('comparisons',[]):
        if original.get('status')!='Conflicting': continue
        conflict=dict(original)
        for key in ('left','right'): conflict[key]=identities.get(conflict[key],conflict[key])
        conflicts.append(conflict)
    return dict(phase='5A evidence only; no corrections or new score assumptions',outcome=bundle.get('outcome'),
        comparison_policy_version=COMPARISON_POLICY_VERSION,revalidated_at=bundle['revalidated_at'],conflict_count=bundle['conflict_count'],warnings=bundle['warnings'],
        sources={v[0]:[v[1],v[2],k] for k,v in sources.items()},
        fact_id_policy='facts[i] is fi; full evidence IDs retained locally in original run',
        fact_columns=['ticker','metric','value','source_id','convention_id','subject_id'],
        default_fact_status='Verified',conflicting_fact_indices=disputed,
        securities=securities,metric_units=units,
        convention_columns=['currency','period_start','period_end','measurement','distribution_kind','adjustment','effective_date','publication_date'],
        conventions={v:list(k) for k,v in conventions.items()},facts=facts,
        holding_dataset_columns=['ticker','effective_date','source_id','count','complete'],
        holding_datasets=[[r[k] for k in ('ticker','effective_date','source_id','count','complete')] for r in datasets.values()],
        overlap=dict(verified_shared_count=len(bundle.get('overlap',{}).get('shared',[])),
            effective_dates=sorted({r['effective_date'] for r in bundle.get('overlap',{}).get('shared',[])}),
            limitation='Full security identifiers/weights remain local; partial holdings never prove zero overlap.'),conflicts=conflicts,
        distribution_history=[{k:r.get(k) for k in ('ticker','security_id','currency','date_basis','trailing_twelve_month','previous_twelve_month','growth_percent','observed_frequency','evidence_count','suspension','forward_annualized_estimate','limitation')} for r in bundle['distribution_history']['summaries']],
        distribution_conflicts=bundle['distribution_history']['conflicts'],
        coverage=list(coverage.values()),external_requests=bundle.get('external_requests',0),paid_research_requests=0)


def verify_reference(url,evidence_id,bundle):
    """A model reference is valid only if it matches already retrieved verified support.

    This never fetches a model-generated URL. Unknown references remain unverified
    even when the URL looks official or another service reports HTTP success.
    """
    bundle=current_bundle(bundle)
    return any(f.get('source_url')==url and f.get('evidence_id')==evidence_id and f.get('status')=='Verified' for f in bundle.get('facts',[]))


def research_summary(bundle,now=None):
    """Persist a compact original run association, not another full source archive."""
    bundle=current_bundle(bundle,now)
    facts=bundle.get('facts',[])
    return {k:bundle.get(k) for k in ('research_boundary_version','run_id','snapshot_id','captured_at','outcome','reason',
        'external_requests','cache_hits','paid_research_requests','provider_web_search','elapsed_seconds','simulated',
        'application_managed_retrieval','coverage','failures','correction_candidates','warnings','conflict_count',
        'recomputed_comparison_count','comparison_policy_version','current_validation_policy_version','revalidated_at','representation','historical_assessment')} | dict(
        status_counts={s:(sum(len(r['missing']) for r in bundle.get('coverage',[])) if s=='Missing' else sum(f['status']==s for f in facts)) for s in ('Verified','Partially verified','Unverified','Conflicting','Missing','Stale','Unsupported')},
        evidence_ids=[f['evidence_id'] for f in facts],
        provider_fact_ids=[f['evidence_id'] for f in facts if f['status'] in ('Verified','Conflicting') and f['metric']!='holding_weight'],
        earliest_review_at=min((f['review_at'] for f in facts if f['status'] in ('Verified','Partially verified','Conflicting')),default=None),
        sources=sorted({f['source_url'] for f in facts}))


def summary_text(summary):
    """Read-time status is controlled text, independent of financial verification."""
    if not isinstance(summary,dict) or summary.get('research_boundary_version')!='5A': return 'Public-source research: not recorded for this assessment.'
    outcome=summary.get('outcome') if summary.get('outcome') in OUTCOMES else 'Research unavailable'
    review=summary.get('earliest_review_at');age=''
    try:
        if review and datetime.fromisoformat(review)<=utc_now(): age=' Source review is now stale.'
    except (ValueError,TypeError): age=' Source review time is unavailable.'
    counts=summary.get('status_counts') or {}
    verified=counts.get('Verified',0);calls=summary.get('external_requests',0)
    if type(verified) is not int or type(calls) is not int: return 'Public-source research: status unavailable.'
    simulation=' Simulated sources.' if summary.get('simulated') else ''
    details=''.join(f" {counts[k]} {k.lower()};" for k in ('Stale','Conflicting','Missing','Unsupported') if type(counts.get(k)) is int and counts[k]>0)
    failures=summary.get('failures')
    if isinstance(failures,list) and failures: details+=f' {len(failures)} sources unavailable;'
    return f'Public-source research: {outcome}. {verified} '+('captured verified facts;' if age else 'verified facts;')+f'{details} {calls} external retrievals; 0 paid research requests.{simulation}{age} Evidence only; portfolio values and Health scores are unchanged.'
