"""Structured Insights boundary; uncertainty words never authorize prose.

Only a controlled, snapshot-supported relationship or limitation can be rendered.
Legacy exact numeric facts remain readable after independent evidence checks.
Unrestricted prose is withheld, including prose appended to valid limitations.
"""
import copy
import math
from portfolio_insights_interpretations import CATALOG, LIMITATIONS, candidates, render_interpretation, validate_relationship

SECTIONS=('allocation_diversification','yield_income','fund_lookthrough')


def exact_limitation_ids(text, aliases):
    """Recover saved local limitation phrases without authorizing other prose.

    A response list is rendered into joined wording before persistence. On read,
    accept only a complete sequence of currently applicable exact phrases; any
    unmatched suffix/prefix, separator or duplicate still fails the boundary.
    """
    remaining=text;ids=[]
    while remaining:
        options=[phrase for phrase in aliases if remaining==phrase or remaining.startswith(phrase+' ')]
        if not options: raise ValueError('Unrestricted commentary')
        phrase=max(options,key=len)
        ids.append(aliases[phrase])
        remaining=remaining[len(phrase):]
        if remaining: remaining=remaining[1:]
    return ids


def add_insights_evidence(registry, validation, snapshot=None):
    """Group verified facts and locally supported relationships per section.

    Production callers supply the immutable snapshot for association and cached
    metadata checks. The optional argument retains the old fact-only API.
    """
    from portfolio_analysis_evidence import AnalysisEvidence
    supported,limits=candidates(validation,snapshot)
    for section in SECTIONS:
        metrics={f['metric']:f['independently_calculated_value'] for f in validation['findings']
                 if f['section']=='insights_'+section and f['status']=='PASS'}
        identity='verified:insights:'+section
        data=dict(section=section,metrics=metrics,supported=supported[section],limitations=sorted(limits[section]))
        if snapshot is not None:
            data['snapshot_id']=snapshot.snapshot_id
            # A source TTL can expire after saving without an input edit. Saved
            # fund interpretations are rechecked on read, not branded current.
            stamps=snapshot.payload.get('external_context',{}).get('fund_weight_metadata',{})
            if section=='fund_lookthrough': data['fund_timestamps']=[r.get('retrieved_at') for r in stamps.values() if isinstance(r,dict)]
        registry[identity]=AnalysisEvidence(identity,None,'Independent captured-input arithmetic',data=data,quantitative=True)


def clean_insights(data, registry, safe_text, tickers=()):
    """Isolate each invalid optional finding; never let it discard valid Analysis.

    A valid ID alone is insufficient: exact section, snapshot, interpretation,
    subject, required metrics, allowed severity and limitation conditions must
    all match a candidate established by local arithmetic. No semantic keyword
    matching is used. Model order is retained as its prioritization decision.
    """
    raw=data.get('portfolio_insights',{})
    rows=data.get('insights_findings',[])
    errors={};texts={s:'' for s in SECTIONS};accepted=[]
    if not isinstance(raw,dict): raw={};errors={s:'Malformed Insights section withheld.' for s in SECTIONS}
    if not isinstance(rows,list) or len(rows)>100:
        rows=[];errors.update({s:'Malformed Insights findings withheld.' for s in SECTIONS})
    if set(raw)-set(SECTIONS): errors.update({s:'Unsupported Insights subsection withheld.' for s in SECTIONS})
    def source(section):
        """Reject misassociated sources before considering any financial claim."""
        evidence=registry.get('verified:insights:'+section)
        if not evidence or not evidence.quantitative or evidence.data.get('section')!=section: raise ValueError('Missing section evidence')
        bound=evidence.data.get('snapshot_id')
        if bound is not None and bound!=data.get('snapshot_id'): raise ValueError('Snapshot mismatch')
        return evidence.data
    def limitation_ids(value, evidence):
        """Only exact identifiers with true source conditions have local wording."""
        if not isinstance(value,list) or len(value)>len(LIMITATIONS) or any(not isinstance(v,str) or v not in evidence.get('limitations',[]) or v not in LIMITATIONS for v in value):
            raise ValueError('Unsupported limitation')
        if len(value)!=len(set(value)): raise ValueError('Duplicate limitation')
        return value
    for section in SECTIONS:
        try:
            value=raw.get(section,[])
            if value in ('',None): continue
            if value==[]:
                continue
            evidence=source(section)
            # Exact historical wording is recognized only as a single approved
            # limitation with a true condition; no suffix or prefix is allowed.
            aliases={LIMITATIONS[k]:k for k in evidence.get('limitations',[]) if k in LIMITATIONS}
            if 'incomplete_fund_coverage' in evidence.get('limitations',[]):
                aliases['Classification evidence remains limited.']='incomplete_fund_coverage'
            if isinstance(value,str):
                value=exact_limitation_ids(value,aliases)
            texts[section]=' '.join(LIMITATIONS[k] for k in limitation_ids(value,evidence))
        except (ValueError,TypeError): errors[section]='Unsupported Insights commentary withheld; current local checks remain available.'
    identities=set();relations=set()
    # Legacy generic finding arrays are not an alternative route around the
    # Insights contract. Other Analysis findings keep their existing behavior.
    for key in ('research_findings','discrepancies'):
        original=data.get(key,[])
        if isinstance(original,list):
            data[key]=[row for row in original if not (isinstance(row,dict) and row.get('section') in (*SECTIONS,'portfolio_insights'))]
            if len(data[key])!=len(original): errors.update({s:'Unsupported Insights finding withheld; valid Analysis results retained.' for s in SECTIONS})
    for row in rows:
        section=row.get('section') if isinstance(row,dict) else None
        if section not in SECTIONS:
            errors.update({s:'Unsupported Insights finding withheld.' for s in SECTIONS});continue
        try:
            identity=row['finding_id']
            if not isinstance(identity,str) or not 0<len(identity)<=120 or identity in identities: raise ValueError('Duplicate finding')
            identities.add(identity)
            evidence=source(section)
            if 'interpretation_type' not in row:
                # A Phase 3 fact cannot authorize its accompanying prose. Keep
                # the exact verified quantity; explain it with local wording.
                if set(row)-{'finding_id','section','observation','evidence_id','metric','value','limitations','kind'}: raise ValueError('Legacy fields')
                if row.get('evidence_id')!='verified:insights:'+section: raise ValueError('Wrong fact source')
                metric=row.get('metric');value=row.get('value')
                if not isinstance(metric,str) or metric not in evidence.get('metrics',{}) or type(value) not in (int,float) or not math.isfinite(value) or evidence['metrics'][metric]!=value: raise ValueError('Unsupported fact')
                if row.get('limitations') not in ('',None,[]): raise ValueError('Unrestricted limitation')
                # This path is explicitly a verified fact, never an inferred
                # dividend/ownership/concentration interpretation.
                observation=f"Verified captured {metric.replace('_',' ')}: {value}. This is a snapshot calculation, not a historical or future outcome."
                accepted.append(dict(finding_id=identity,section=section,kind='verified_fact',observation=observation,
                                     evidence_id=row['evidence_id'],metric=metric,value=value,limitations=''))
                continue
            allowed={'finding_id','section','interpretation_type','evidence_ids','metrics','severity','limitations','subject','observation','kind'}
            if set(row)-allowed: raise ValueError('Unsupported fields')
            kind=row['interpretation_type'];rule=CATALOG.get(kind)
            if rule is None or rule.section!=section or row.get('severity')!=rule.severity: raise ValueError('Unsupported type or severity')
            if evidence.get('snapshot_id')!=data.get('snapshot_id'): raise ValueError('Unbound interpretation')
            if row.get('evidence_ids')!=['verified:insights:'+section]: raise ValueError('Wrong evidence')
            metrics=row.get('metrics')
            if not isinstance(metrics,list) or any(not isinstance(m,str) for m in metrics) or len(metrics)!=len(set(metrics)) or set(metrics)!=set(rule.metrics): raise ValueError('Wrong relationship metrics')
            options=evidence.get('supported',{}).get(kind,{})
            subject=row.get('subject')
            if subject is None and len(options)==1: subject=next(iter(options))
            if not isinstance(subject,str) or subject not in options: raise ValueError('Unsupported subject or relationship')
            if not validate_relationship(kind,options[subject]): raise ValueError('Invalid financial relationship')
            if section=='fund_lookthrough':
                from portfolio_analysis_evidence import current_source_timestamp
                if any(not current_source_timestamp(stamp,3600) for stamp in evidence.get('fund_timestamps',[])): raise ValueError('Expired fund evidence')
            key=(kind,subject)
            if key in relations: raise ValueError('Duplicate interpretation')
            limits=limitation_ids(row.get('limitations',[]),evidence)
            observation=safe_text(render_interpretation(kind,subject,options[subject]))
            if 'observation' in row and row['observation']!=observation: raise ValueError('Unrestricted additional wording')
            relations.add(key)
            accepted.append(dict(finding_id=identity,section=section,interpretation_type=kind,evidence_ids=row['evidence_ids'],
                metrics=metrics,severity=rule.severity,subject=subject,limitations=limits,observation=observation,kind='supported_interpretation'))
        except (ValueError,TypeError,KeyError,OverflowError): errors[section]='Unsupported Insights finding withheld; valid Analysis results retained.'
    # Completeness is a section-level decision after all findings have passed
    # the evidence boundary. An empty optional limitation list is valid content
    # alongside an interpretation, and must not hide genuine rejection errors.
    for section in SECTIONS:
        if not texts[section] and not any(r['section']==section for r in accepted) and section not in errors and not data.get('enhanced_assessment'):
            errors[section]='Empty optional Insights content; no interpretation supplied.'
    data['portfolio_insights']=texts
    data['insights_findings']=accepted
    data['insights_validation_errors']=errors
    # Internal provenance marker is never accepted from provider JSON (the top
    # schema rejects extra fields). Report renderers require this local pass.
    data['insights_boundary_version']='3A'


def revalidate_saved_insights(metadata):
    """Return a detached safe view; historical SQLite rows are never rewritten.

    Recheck saved evidence using its original snapshot identity, never today's
    replacement quantities. Old unrestricted prose cannot bypass this boundary.
    """
    from portfolio_analysis_evidence import AnalysisEvidence
    from portfolio_ai_response import safe_text
    saved=copy.deepcopy(metadata or {})
    structured=saved.get('structured_result')
    if not isinstance(structured,dict): return saved
    registry={}
    for key,row in (saved.get('analysis_evidence') or {}).items():
        if isinstance(row,dict):
            registry[key]=AnalysisEvidence(key,row.get('ticker'),row.get('source','Captured arithmetic'),row.get('source_timestamp'),row.get('data') or {},row.get('quantitative') is True)
    prior=structured.get('insights_validation_errors') or {}
    approved_errors={'Unsupported Insights commentary withheld; current local checks remain available.',
                     'Unsupported Insights finding withheld; valid Analysis results retained.',
                     'Empty optional Insights content; no interpretation supplied.',
                     'Malformed Insights section withheld.','Malformed Insights findings withheld.',
                     'Unsupported Insights subsection withheld.'}
    prior={k:v for k,v in prior.items() if k in SECTIONS and isinstance(v,str) and v in approved_errors} if isinstance(prior,dict) else {}
    clean_insights(structured,registry,safe_text)
    # Old persisted false missing-content warnings are not financial failures.
    # Recompute only those warnings; retain legitimate historical rejections.
    prior={k:v for k,v in prior.items() if v!='Empty optional Insights content; no interpretation supplied.'}
    structured['insights_validation_errors']={**prior,**structured['insights_validation_errors']}
    return saved


def safe_saved_report(markdown, metadata):
    """Sanitize display/Markdown/JSON export views without rewriting history.

    Regeneration uses saved Analysis and local validation, not current portfolio
    data. If a legacy record lacks sufficient structure, only its tagged Insights
    blocks are withheld; the original bytes stay in SQLite for historical audit.
    """
    import re
    from portfolio_health_evidence import revalidate_saved_health
    # Current research is a detached sidecar-backed view; the captured research
    # summary remains available unchanged for historical audit/export.
    from portfolio_enhanced_ai import revalidate_saved
    saved=revalidate_saved(revalidate_saved_health(revalidate_saved_insights(metadata)))
    structured=saved.get('structured_result')
    if isinstance(structured,dict) and ('portfolio_insights' in structured or 'insights_findings' in structured):
        from portfolio_ai_response import render_report
        required=('comprehensive_assessment','calculation_review','research_findings','discrepancies','data_limitations','recommendations')
        if all(k in structured for k in required) and isinstance(saved.get('validation'),dict):
            try: return render_report(structured,saved['validation'],research=saved.get('current_research') or saved.get('research'),financial_audit=(saved.get('financial_state') or {}).get('audit')),saved
            except (ValueError,TypeError,KeyError): pass
        # Exact known untrusted strings must also disappear from old ad-hoc
        # report formats, including copies outside a tagged Insights block.
        original=(metadata or {}).get('structured_result') or {}
        old=original.get('portfolio_insights') or {}
        for text in old.values() if isinstance(old,dict) else ():
            if isinstance(text,str) and text.strip(): markdown=markdown.replace(text,'[Legacy Insights commentary withheld pending evidence validation.]')
    markdown=re.sub(r'(?ms)^## Insights:.*?(?=^## |\Z)','[Legacy Insights section withheld pending evidence validation.]\n',markdown)
    markdown=re.sub(r'(?ms)^## Health:.*?(?=^## |\Z)','[Legacy Health section withheld pending evidence validation.]\n',markdown)
    from portfolio_enhanced_presentation import display_markdown
    return display_markdown(markdown),saved


INSIGHTS_INSTRUCTIONS=(
    'Insights: no free prose. portfolio_insights values are limitation-ID lists. insights_findings entries: '
    'finding_id,section,interpretation_type,evidence_ids,metrics,severity,limitations,subject. '
    'Select and prioritize only supported relationships in the matching verified:insights evidence record; '
    'copy its subject and the required metrics from this catalog: '+
    ';'.join(k+':'+','.join(r.metrics)+('/limitation' if r.severity=='limitation' else '') for k,r in CATALOG.items())+
    '. Severity observation unless catalog says limitation. Limitations use only IDs in that evidence record. '
    'Do not supply observations, calculations, dividend history, safety, ownership, overlap or future-performance claims. '
    'Local code renders validated explanations. No live research.'
)
