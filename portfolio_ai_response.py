"""Strict untrusted response boundary for one consolidated manual assessment.

The existing chat endpoint offers text output, so JSON is prompt-requested and
locally validated. No provider-enforced schema or retrieved sources is assumed.
"""
import html
import json
import math
import re
from portfolio_analysis_evidence import ANALYSIS_METRICS

SCHEMA_VERSION='1.4'
ANALYSIS_INSTRUCTIONS = (
    'Populate the five portfolio_analysis sections using supplied evidence only. '
    'analysis_findings entries: finding_id, section, metric (optional), ticker (optional), '
    'observation, severity (info/warning/critical), evidence_ids (from the supplied manifest), '
    'limitations; optional confidence (0..1) and recommendation. Optional proposed_classification requires matching source-owned asset_type '
    'or economic_exposure evidence; optional proposed_return_pct requires matching source-owned '
    'percentage_points total_return evidence in projections_milestones. Never invent inputs, '
    'source URLs or future portfolio values. No evidence means qualitative limitations only. '
    'For income distinguish REIT FFO/AFFO, variable option distributions, bond income and stock '
    'cash-flow coverage. Commentary is not mathematical verification. Do not enhance excluded '
    'Concentration/ESPP, Contribution Allocation or Yahoo context. '
    'Use the separate controlled contract for Health findings.'
)
ANALYSIS_INSTRUCTIONS+=' Allowed metric identifiers: '+', '.join(sorted(ANALYSIS_METRICS))+'. Omit metric if none applies.'
SECTIONS={
    'portfolio_analysis':{'summary','allocation_economic_exposure','direct_sector','income_quality','projections_milestones'},
    'portfolio_insights':{'allocation_diversification','yield_income','fund_lookthrough'},
    'portfolio_health':{'overall','diversification','concentration','income_stability','dividend_growth_potential','total_return_potential','risk','data_quality','strongest_areas','weakest_areas','alerts','improvement_observations'},
}
LISTS=('research_findings','discrepancies','supporting_sources','data_limitations','recommendations')
MAX_RESPONSE_BYTES=200_000


def response_template(snapshot_id, *, enhanced=False, schema_bundle=None):
    """Return the consolidated schema contract used in the existing chat prompt."""
    template=dict(schema_version=SCHEMA_VERSION,snapshot_id=snapshot_id,comprehensive_assessment='Markdown text',
        calculation_review='Explain local findings without changing their statuses.',
        **{key:{section:'' for section in sorted(values)} for key,values in SECTIONS.items()},
        research_findings=[],discrepancies=[],supporting_sources=[],data_limitations=[],recommendations=[],analysis_findings=[],insights_findings=[],health_findings=[])
    # New Insights content is a list of controlled limitation IDs, never prose.
    template['portfolio_insights']={section:[] for section in sorted(SECTIONS['portfolio_insights'])}
    template['portfolio_health']={section:[] for section in sorted(SECTIONS['portfolio_health'])}
    if enhanced:
        from portfolio_enhanced_ai import VERSION, template as enhanced_template, prompt_schema
        # Provider prompts pass schema_bundle and receive a type-only schema; the
        # empty skeleton is for local fixtures and never contains example claims.
        template.update(schema_version=VERSION,comprehensive_assessment='',calculation_review='',
            enhanced_assessment=prompt_schema(schema_bundle) if schema_bundle is not None else enhanced_template(snapshot_id))
    return template


def safe_text(value):
    """Escape HTML and disable active or unverified links; never execute content."""
    if not isinstance(value,str) or len(value)>80_000: raise ValueError('Invalid response text')
    if re.search(r'<\s*(script|iframe|object)|javascript:|```\s*(python|sql|javascript|powershell)|\b(?:exec|eval)\s*\(',value,re.I):
        raise ValueError('Executable content is unsupported')
    # Generated links are plain text, never fetched or labelled verified.
    value=re.sub(r'!?(\[[^\]]*\])\([^)]*\)',r'\1 (unverified link omitted)',value)
    return html.escape(value,quote=False)


def validate_response(content,snapshot_id,tickers,evidence=None,*,enhanced_bundle=None,require_enhanced=False,metrics=None):
    """Reject malformed, incomplete, misassociated or out-of-scope provider JSON."""
    if not isinstance(content,str) or len(content.encode())>MAX_RESPONSE_BYTES: raise ValueError('Response size exceeded')
    import time
    started=time.perf_counter()
    text=content.strip()
    if text.startswith('```json') and text.endswith('```'): text=text[7:-3].strip()
    def pairs(items):
        result={}
        for key,value in items:
            if key in result: raise ValueError('Duplicate JSON property')
            result[key]=value
        return result
    try:
        data=json.loads(text,object_pairs_hook=pairs,parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite value')))
    except json.JSONDecodeError as exc:
        from portfolio_ai_validation import finding
        exc.findings=[finding('ALL','response_contract','$','B','Well-formed JSON with unique keys and finite values',str(exc))]
        exc.section='response_contract'
        if metrics is not None:
            # Never retain the exception's private document in diagnostics.
            metrics['json_error_location']={'line':exc.lineno,'column':exc.colno,'position':exc.pos}
        raise
    except (ValueError,TypeError,RecursionError) as exc:
        from portfolio_ai_validation import finding
        exc.findings=[finding('ALL','response_contract','$','B','Well-formed JSON with unique keys and finite values',str(exc))]
        exc.section='response_contract'
        raise
    finally:
        if metrics is not None: metrics['response_parsing_seconds']=time.perf_counter()-started
    parsed=time.perf_counter()
    if metrics is not None: metrics['response_parsing_seconds']=parsed-started
    enhanced_raw=None
    if isinstance(data,dict) and data.get('schema_version')=='2.0' and isinstance(enhanced_bundle,dict):
        from portfolio_ai_validation import collect_findings, finding, AssessmentValidationError
        findings=collect_findings(data.get('enhanced_assessment'),enhanced_bundle)
        if data.get('comprehensive_assessment') or data.get('calculation_review') or any(data.get(k) for k in LISTS):
            findings.append(finding('ALL','response_contract','legacy_narrative','A','Enhanced prose belongs only in bound structured sections','Unbound legacy narrative in enhanced response'))
        if isinstance(data.get('portfolio_analysis'),dict) and any(data['portfolio_analysis'].values()):
            findings.append(finding('ALL','response_contract','portfolio_analysis','A','No unbound legacy Analysis prose','Unbound legacy Analysis prose in enhanced response'))
        if data.get('snapshot_id')!=snapshot_id or enhanced_bundle.get('snapshot_id')!=snapshot_id:
            findings.append(finding('ALL','response_contract','snapshot_id','A','Exact original snapshot identity','Snapshot association mismatch'))
        if any(f['publication_blocked'] for f in findings):raise AssessmentValidationError(findings)
    if isinstance(data,dict) and data.get('schema_version')=='2.0':
        if enhanced_bundle is None or enhanced_bundle.get('snapshot_id')!=snapshot_id or 'enhanced_assessment' not in data: raise ValueError('Missing captured enhanced evidence')
        enhanced_raw=data.pop('enhanced_assessment')
        if data.get('comprehensive_assessment') or data.get('calculation_review') or any(data.get(k) for k in LISTS):
            raise ValueError('Enhanced narrative must use the structured sections')
        if any(data.get('portfolio_analysis',{}).values()): raise ValueError('Unbound legacy Analysis prose in enhanced response')
        data['schema_version']=SCHEMA_VERSION
        data['comprehensive_assessment']='Enhanced portfolio assessment'
        data['calculation_review']='Application financial validation remains authoritative.'
    elif require_enhanced:
        raise ValueError('Requested enhanced response was incomplete or legacy')
    template=response_template(snapshot_id)
    if isinstance(data,dict):
        data.setdefault('portfolio_insights',{})
        data.setdefault('portfolio_health',{})
        if data.get('schema_version')==SCHEMA_VERSION: data.setdefault('insights_findings',[])
        if data.get('schema_version')==SCHEMA_VERSION: data.setdefault('health_findings',[])
        # Older persisted/provider schemas remain readable without manufacturing
        # Health claims. Empty additions from adapted templates are harmless.
        if data.get('schema_version') in ('1.0','1.1','1.2','1.3'):
            template.pop('health_findings')
            if data.get('health_findings')==[]: data.pop('health_findings')
    # Read older schema 1.0 responses without manufacturing Phase 2 fields.
    # Existing saved records remain readable and no SQLite migration is needed.
    if isinstance(data,dict) and data.get('schema_version')=='1.0':
        template.pop('analysis_findings')
    if isinstance(data,dict) and data.get('schema_version') in ('1.0','1.1'):
        template.pop('insights_findings')
        # Older callers may adapt the current template to a legacy version.
        # Empty optional additions carry no claims and remain harmless.
        if data.get('insights_findings')==[]: data.pop('insights_findings')
    if not isinstance(data,dict) or set(data)!=set(template): raise ValueError('Unexpected or missing response fields')
    if data['schema_version'] not in ('1.0','1.1','1.2','1.3',SCHEMA_VERSION) or data['snapshot_id']!=snapshot_id: raise ValueError('Response snapshot/schema mismatch')
    if data['schema_version']!='1.0':
        from portfolio_analysis_evidence import validate_analysis_finding
        if not isinstance(data['analysis_findings'],list) or len(data['analysis_findings'])>100: raise ValueError('Invalid Analysis findings')
        data['analysis_findings']=[validate_analysis_finding(row,tickers,evidence or {}) for row in data['analysis_findings']]
        identities=[r['finding_id'] for r in data['analysis_findings']]
        if len(identities)!=len(set(identities)): raise ValueError('Duplicate Analysis finding identifiers')
    for key in ('comprehensive_assessment','calculation_review'): data[key]=safe_text(data[key])
    if not data['comprehensive_assessment'].strip(): raise ValueError('Missing assessment')
    for key,sections in SECTIONS.items():
        if key in ('portfolio_insights','portfolio_health'): continue
        if not isinstance(data[key],dict) or set(data[key])-sections: raise ValueError('Unsupported section')
        data[key]={name:safe_text(value) for name,value in data[key].items()}
    for key in LISTS:
        if not isinstance(data[key],list) or len(data[key])>100: raise ValueError('Invalid response list')
    # Phase 1 has no verified retrieval path. Generated citations must not be
    # persisted as authenticated source evidence, even when they look plausible.
    if data['supporting_sources']: raise ValueError('No retrieved sources available to validate citations')
    for key in ('data_limitations','recommendations'):
        data[key]=[safe_text(value) for value in data[key]]
    # Optional Health content is isolated before validating generic legacy rows,
    # so malformed tagged Health claims cannot discard accepted sibling tabs.
    from portfolio_health_evidence import clean_health
    clean_health(data,evidence or {},safe_text)
    allowed={'finding_id','ticker','section','observation','supporting_evidence','source','source_timestamp','confidence','limitations','proposed_interpretation','score','percentage'}
    sections=set().union(*SECTIONS.values())|set(SECTIONS)|{'portfolio','calculations'}
    for key in ('research_findings','discrepancies'):
        cleaned=[]
        for row in data[key]:
            if not isinstance(row,dict) or set(row)-allowed or not isinstance(row.get('observation'),str): raise ValueError('Invalid finding')
            if row.get('ticker') is not None and row['ticker'] not in tickers: raise ValueError('Unknown ticker')
            if row.get('section') is not None and row['section'] not in sections: raise ValueError('Unknown section')
            if row.get('source'): raise ValueError('Generated source is not verified retrieval')
            for name,value in row.items():
                if name not in ('score','percentage','confidence') and value is not None and not isinstance(value,str):
                    raise ValueError('Finding text fields must be strings')
            for name in ('score','percentage','confidence'):
                if name in row:
                    value=row[name]
                    if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=(1 if name=='confidence' else 100): raise ValueError('Invalid numeric range')
            cleaned.append({name:safe_text(value) if isinstance(value,str) else value for name,value in row.items()})
        data[key]=cleaned
    from portfolio_insights_evidence import clean_insights
    clean_insights(data,evidence or {},safe_text,tickers)
    if enhanced_raw is not None:
        from portfolio_enhanced_ai import validate_enhanced
        data.update(schema_version='2.0',enhanced_assessment=validate_enhanced(enhanced_raw,enhanced_bundle),
                    enhanced_bundle=enhanced_bundle,enhanced_boundary_version='2.0',enhanced_source=enhanced_raw)
    if metrics is not None:
        metrics['response_validation_seconds']=time.perf_counter()-parsed
        metrics['response_bytes']=len(content.encode())
    return data


def render_report(result,validation,research=None,financial_audit=None):
    """Display immutable deterministic discrepancies alongside provider commentary."""
    if result.get('insights_boundary_version')!='3A':
        # Defense in depth for direct legacy report/export callers. Without a
        # local evidence-bound pass, no stored Insights prose is report-ready.
        result={**result,'portfolio_insights':{},'insights_findings':[],
                'insights_validation_errors':{'portfolio_insights':'Legacy Insights commentary withheld pending evidence validation.'}}
    if result.get('enhanced_boundary_version')=='2.0' and result.get('enhanced_assessment'):
        from portfolio_enhanced_ai import render_enhanced
        introduction=render_enhanced(result['enhanced_assessment'],result['enhanced_bundle'])
    else:
        introduction=result.get('enhanced_validation_error') or result['comprehensive_assessment']
    lines=[introduction,'\n## Financial calculation verification',result['calculation_review'],
        'Local validator: '+', '.join(f'{key}: {value}' for key,value in validation['summary'].items()),
        '\nAI commentary cannot override the local findings.']
    for f in validation['findings']:
        if f['status']!='PASS':
            # Legacy IDs can retain an old allocation prefix after corrected
            # routing. The explicit section, never that prefix, owns the view.
            destination={'sector':'Direct Sector Exposure','allocation':'Allocation and Economic Exposure',
                'income':'Income Allocation and Quality','exposure':'Underlying Exposure / Coverage'}.get(f.get('section'),f.get('section','calculations'))
            lines.append(f"- {f['status']} [{destination}; {f.get('kind','calculation')}] {f['validation_id']}: application={f.get('application_value')}; expected={f.get('independently_calculated_value')}. {f['explanation']}")
    for key in ('research_findings','discrepancies','data_limitations','recommendations'):
        lines.append('\n## '+key.replace('_',' ').title())
        for row in result[key]: lines.append('- '+(row['observation'] if isinstance(row,dict) else row))
    for section,text in result.get('portfolio_analysis',{}).items():
        if text: lines.extend(['\n## Analysis: '+section.replace('_',' ').title(),text])
    for finding in result.get('analysis_findings',[]):
        lines.append('- '+finding['observation']+' (evidence: '+', '.join(finding.get('evidence_ids',[]))+')')
    for section,text in result.get('portfolio_insights',{}).items():
        if text: lines.extend(['\n## Insights: '+section.replace('_',' ').title(),text])
    for finding in result.get('insights_findings',[]):
        lines.append('- '+finding['observation'])
        if finding.get('interpretation_type'):
            from portfolio_insights_interpretations import LIMITATIONS
            lines.extend('  '+LIMITATIONS[k] for k in finding.get('limitations',[]) if k in LIMITATIONS)
    for section,error in result.get('insights_validation_errors',{}).items():
        lines.append('- '+section+': '+error)
    basis=validation.get('health_basis')
    if isinstance(basis,dict):
        # Model prioritization cannot erase confirmed local alerts in exports.
        # These are captured deterministic findings, not AI-selected prose.
        lines.extend(['\n## Portfolio Health verification',
            'Tracker-generated and not an objective investment rating.',
            'Independently calculated overall score: '+str(basis.get('overall'))+'/100. Missing evidence remains unverified.'])
        lines.extend('- '+alert for alert in basis.get('alerts',[]))
    # Historical/direct callers cannot turn legacy Health prose into approved
    # report content. Saved display/export callers revalidate original evidence.
    if result.get('health_boundary_version')=='4':
        from portfolio_health_evidence import SECTIONS as HEALTH_SECTIONS, LIMITATIONS as HEALTH_LIMITATIONS
        for section in HEALTH_SECTIONS:
            rows=[r for r in result.get('health_findings',[]) if r['section']==section]
            text=result.get('portfolio_health',{}).get(section)
            if rows or text:
                lines.append('\n## Health: '+section.replace('_',' ').title())
                if text: lines.append(text)
                for row in rows:
                    lines.append('- '+row['observation'])
                    lines.extend(HEALTH_LIMITATIONS[k] for k in row['limitations'])
        for section,error in result.get('health_validation_errors',{}).items(): lines.append('- '+section+': '+error)
    if research and research.get('research_boundary_version')=='5A':
        from financial_research import summary_text
        research_text=summary_text(research)
        if financial_audit:research_text=research_text.replace('Evidence only; portfolio values and Health scores are unchanged.','Captured financial event selection is shown separately below; current source eligibility may differ.')
        lines.extend(['\n## Public-source research',research_text,
            'Research run: '+safe_text(str(research.get('run_id','unavailable')))+('. Original evidence and validated effective calculations remain associated with this captured assessment.' if financial_audit else '. Source evidence remains associated with its original snapshot; no correction was applied.')])
        for source_url in research.get('sources',[]):
            if isinstance(source_url,str): lines.append('- Captured source: `'+safe_text(source_url).replace('`','')+'`')
    if research and research.get('application_managed_retrieval'):
        lines.append('\nProvider web search was disabled. Eligible evidence was evaluated by local financial policy; Health formulas are unchanged.' if financial_audit else '\nProvider web search was disabled. Application-managed source evidence is supplemental; no portfolio calculations or Health formulas were changed.')
    else: lines.append('\nNo live external research was performed. Supplied Yahoo and cached research are context only.')
    if financial_audit:
        from nicegui_app.services.integrated_ai import json_change_summary
        lines.extend(['\n## Research-backed financial changes','Captured assessment event selection; current calculations revalidate independently.',json_change_summary(financial_audit)])
    return '\n\n'.join(lines)
