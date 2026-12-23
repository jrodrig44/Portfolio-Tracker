"""Publication findings shared by segmented and complete enhanced responses.

Collection never edits provider content. Expiration and source financial validation remain
at their existing workflow boundaries; an offline report is not publication authorization.
"""
import json
import re

HARD_TEXT_CHARS = 8000
HARD_LIST_ITEMS = 100
HARD_RESPONSE_BYTES = 200_000
HARD_NODES = 30000
CATEGORIES = {'A': 'financial_evidence_integrity', 'B': 'required_structure',
              'C': 'presentation', 'D': 'analytical_quality'}

class AssessmentValidationError(ValueError):
    def __init__(self, findings):
        self.findings = findings
        first = next(f for f in findings if f['publication_blocked'])
        self.section = first['section']
        self.missing_sections=[f['section'] for f in findings if f['expected_requirement']=='Required analytical section' and f['publication_blocked']]
        super().__init__(first['actual_violation'])

def finding(segment, section, field, category, expected, actual, blocked=True):
    return dict(segment=segment, section=section, field=field, category=CATEGORIES[category],
                severity='error' if blocked else 'warning', expected_requirement=expected,
                actual_violation=actual, publication_blocked=blocked)

def bounded_tree(raw):
    """Bound work before recursive checks; reject cycles, deep trees and non-JSON data."""
    try:
        encoded=json.dumps(raw,allow_nan=False)
        if len(encoded.encode('utf-8'))>HARD_RESPONSE_BYTES:return False
        pending=[(raw,0)];count=0
        while pending:
            value,depth=pending.pop();count+=1
            if count>HARD_NODES or depth>20:return False
            if isinstance(value,dict):
                if any(not isinstance(k,str) for k in value):return False
                pending.extend((v,depth+1) for v in value.values())
            elif isinstance(value,list):
                if len(value)>HARD_LIST_ITEMS:return False
                pending.extend((v,depth+1) for v in value)
        return True
    except (ValueError,TypeError,RecursionError):return False


def collect_findings(raw,bundle,segment='ALL',snapshot_id=None):
    """All independently checkable rules, even when another field in a row is invalid."""
    import portfolio_enhanced_ai as E
    from portfolio_ai_segments import BY_KEY
    out=[]
    owners={n:k for k,v in BY_KEY.items() for n in v['sections']}
    def add(path,category,expected,actual,blocked=True):
        section=next((n for n in E.SECTIONS if n in path.split('.')),None)
        if section is None:
            section='individual_holdings' if path.startswith('holdings') else 'contribution_optimization' if path.startswith('allocations') else 'investment_opportunities' if path.startswith('research_candidates') else 'prioritized_action_plan' if path.startswith(('actions','first_action')) else 'response_contract'
        row=finding(owners.get(section,segment) if segment=='ALL' else segment,section,path,category,expected,str(actual),blocked)
        if row not in out:out.append(row)
    def check(path,category,expected,fn):
        try:return fn()
        except (ValueError,TypeError,KeyError,IndexError,ArithmeticError) as exc:
            add(path,category,expected,str(exc));return None
    def text(path,value,limit):
        if not isinstance(value,str) or not value.strip():add(path,'B','Nonempty narrative string','Missing or malformed narrative');return
        if len(value)>HARD_TEXT_CHARS:add(path,'B','Hard text safety limit %d'%HARD_TEXT_CHARS,'Excessively large narrative');return
        if len(value)>limit:add(path,'C','Prefer at most %d characters; hard safety limit %d'%(limit,HARD_TEXT_CHARS),'Narrative contains %d characters; retained in full'%len(value),False)
        try:E._text(value,limit)
        except (ValueError,TypeError,KeyError) as exc:
            add(path,'B' if 'Placeholder' in str(exc) else 'A','Safe substantive narrative without unsupported numerical claims',str(exc))
    def texts(path,value,limit,chars=None):
        if not isinstance(value,list):add(path,'B','JSON array of narrative strings','Expected an array');return
        if len(value)>HARD_LIST_ITEMS:add(path,'B','At most %d items'%HARD_LIST_ITEMS,'Excessively large list');return
        if len(value)>limit:add(path,'C','Prefer at most %d items; hard safety limit %d'%(limit,HARD_LIST_ITEMS),'List contains %d items; all retained'%len(value),False)
        for i,v in enumerate(value):text(path+'.'+str(i),v,chars or E.LIMITS['list_item'])
    def ids(path,value,required=True):
        if not isinstance(value,list) or len(value)>E.LIMITS['evidence_ids']:add(path,'B','Bounded evidence-ID array','Invalid evidence-ID array');return []
        if any(not isinstance(i,str) for i in value):add(path,'B','String evidence identifiers','Malformed evidence identifier');return []
        if len(value)!=len(set(value)):add(path,'B','Unique evidence identifiers','Duplicate evidence identifiers')
        if required and not value:add(path,'A','At least one supporting evidence ID','Missing evidence support')
        for identity in value:
            if identity not in bundle['references']:add(path,'A','Supplied evidence identifier','Unknown enhanced evidence reference: '+identity)
        return [i for i in value if i in bundle['references']]
    def refs(path,value,evidence,section):
        if not isinstance(value,list) or len(value)>E.LIMITS['references']:add(path,'B','Bounded numerical-reference array','Invalid numerical-reference array');return
        seen=set()
        for i,row in enumerate(value):
            here=path+'.'+str(i)
            if not isinstance(row,dict) or set(row) not in (set(E.REFERENCE_FIELDS),{*E.REFERENCE_FIELDS,'value'}):
                add(here,'B','evidence_id, field and optional checked numeric echo','Invalid numerical reference fields');continue
            identity,field=row['evidence_id'],row['field']
            if not isinstance(identity,str) or not isinstance(field,str):add(here,'B','String evidence ID and field','Invalid numerical reference types');continue
            if identity not in (evidence or []):add(here+'.evidence_id','A','Numerical evidence also cited in evidence_ids','Uncited numerical reference')
            record=bundle['references'].get(identity)
            if record is None:add(here+'.evidence_id','A','Supplied evidence identifier','Unknown numerical evidence identifier');continue
            if not E._family_allowed(section,identity,bundle):add(here+'.evidence_id','A','Evidence family eligible for this section','Numerical reference irrelevant to its section')
            if (identity,field) not in E.reference_candidates(bundle,section):add(here+'.field','A','Available numerical field on an eligible numerical record','Unavailable numerical evidence: '+identity+' / '+field)
            if (identity,field) in seen:add(here,'B','Unique numerical reference','Duplicate numerical reference')
            seen.add((identity,field))
            # Check echoes independently of section relevance; no identifier is substituted.
            if 'value' in row:
                from decimal import Decimal
                from financial_calculation_common import number
                expected=number(record['values'].get(field));actual=number(row['value']) if type(row['value']) in (int,float) else None
                tolerance=Decimal('.00000001') if field=='shares' else Decimal('.001') if 'years' in field else Decimal('.01')
                if actual is None or expected is None or abs(Decimal(str(actual))-Decimal(str(expected)))>tolerance:add(here+'.value','A','Numeric echo equals the captured value within field tolerance','Numerical contradiction in enhanced assessment')
    def fields(path,row,expected):
        if not isinstance(row,dict) or set(row)!=set(expected):add(path,'B','Exactly these fields: '+', '.join(expected),'Missing or unexpected fields');return False
        return True
    if not bounded_tree(raw):return [finding(segment,'response_contract','$','B','Finite JSON within two hundred thousand bytes, depth twenty, thirty thousand nodes and bounded lists','Oversized, non-finite, cyclic or malformed response',True)]
    if not isinstance(raw,dict):add('$','B','JSON object','Non-object response');return out
    partial=segment in BY_KEY
    names=BY_KEY[segment]['sections'] if partial else E.SECTIONS
    expected={'segment','snapshot_id','sections','completion',*BY_KEY[segment]['parts']} if partial else set(E.TOP_FIELDS)
    fields('$',raw,expected)
    if partial:
        if raw.get('snapshot_id')!=snapshot_id:add('snapshot_id','A','Original snapshot ID','Snapshot association mismatch')
        if raw.get('segment')!=BY_KEY[segment]['id']:add('segment','B','Correct segment identity','Wrong segment identity')
    if raw.get('completion') is not True:add('completion','B','completion=true','Incomplete assessment')
    sections=raw.get('sections')
    if not isinstance(sections,dict):add('sections','B','Required analytical sections','Missing analytical sections');sections={}
    for name in names:
        if name not in sections:add('sections.'+name,'B','Required analytical section','Missing analytical section: '+name)
    for name in sections:
        if name not in names:add('sections.'+name,'B','Only required analytical sections','Unexpected analytical section: '+name)
    for name in names:
        row=sections.get(name);path='sections.'+name
        expected_fields=(*E.SECTION_FIELDS,*(E.EXECUTIVE_FIELDS if name=='executive_summary' else ()))
        if not fields(path,row,expected_fields):continue
        if row['status'] not in E.STATUSES:add(path+'.status','B','Enumerated analytical status','Invalid analytical status')
        elif not E._status_allowed(row['status'],bundle['availability'][name]):add(path+'.status','A','Status supported by captured availability','Section status contradicts supplied data availability')
        evidence=ids(path+'.evidence_ids',row['evidence_ids'],row['status'] in ('ANALYZED','PARTIAL'))
        text(path+'.summary',row['summary'],E.LIMITS['summary']);texts(path+'.limitations',row['limitations'],E.LIMITS['section_limitations'])
        if row['status']!='ANALYZED' and not row['limitations']:add(path+'.limitations','B','At least one limitation for incomplete analysis','Missing limitation explanation')
        refs(path+'.numerical_references',row['numerical_references'],evidence,name)
        if name in E.REFERENCE_REQUIRED and row['status'] in ('ANALYZED','PARTIAL') and not row['numerical_references'] and E.reference_candidates(bundle,name):add(path+'.numerical_references','A','At least one eligible numerical reference','Quantitative section lacks structured numerical references')
        if name=='executive_summary':
            for field in E.EXECUTIVE_FIELDS:
                value=row[field];texts(path+'.'+field,value,E.LIMITS['executive_items'])
                if isinstance(value,list):
                    if len({str(v) for v in value})!=len(value):add(path+'.'+field,'D','Distinct executive priorities','Repeated executive finding',False)
                    if row['status'] in ('ANALYZED','PARTIAL') and len(value)<E.LIMITS['executive_items']:add(path+'.'+field,'B','At least three executive priorities','Incomplete executive priorities')
    if not partial or segment=='B':
        holdings=raw.get('holdings');inventory={r['ticker']:r for r in bundle['inventory']}
        if not isinstance(holdings,list):add('holdings','B','One assessment per active holding','Incomplete holding coverage');holdings=[]
        tickers=[r.get('ticker') for r in holdings if isinstance(r,dict)]
        if len(tickers)!=len(set(map(str,tickers))) or set(map(str,tickers))!=set(inventory):add('holdings','B','Every active holding exactly once','Missing, duplicate or unknown holding')
        for i,row in enumerate(holdings):
            path='holdings.'+str(i)
            if not fields(path,row,E.HOLDING_FIELDS):continue
            ids(path+'.evidence_ids',row['evidence_ids'])
            for f in ('strengths','weaknesses','limitations'):texts(path+'.'+f,row[f],E.LIMITS['holding_limitations'] if f=='limitations' else E.LIMITS['holding_items'])
            if fields(path+'.notes',row['notes'],E.NOTES):
                for k,v in row['notes'].items():text(path+'.notes.'+k,v,E.LIMITS['note'])
            ticker=row.get('ticker')
            if not isinstance(ticker,str) or ticker not in inventory: add(path+'.ticker','B','Known active ticker','Unknown holding');continue
            local=inventory[ticker];evidence=[i for i in row['evidence_ids'] if isinstance(i,str) and i in bundle['references']] if isinstance(row['evidence_ids'],list) else []
            if row['action'] not in E.ACTIONS:add(path+'.action','B','Enumerated action','Invalid holding action')
            if row['confidence'] not in E.CONFIDENCE:add(path+'.confidence','B','Enumerated confidence','Invalid holding confidence')
            elif E.CONFIDENCE.index(row['confidence'])>E.CONFIDENCE.index(local['confidence_ceiling']):add(path+'.confidence','A','Confidence within evidence ceiling','Unsupported confidence')
            if row['confidence']=='HIGH' and not set(evidence).intersection(local.get('high_confidence_evidence',[])):add(path+'.confidence','A','Current fundamental evidence for HIGH confidence','High confidence lacks current fundamental evidence')
            if 'holding:'+ticker not in evidence:add(path+'.evidence_ids','A','Own holding evidence','Missing holding evidence')
            if any(bundle['references'][i]['ticker'] not in (None,ticker) for i in evidence):add(path+'.evidence_ids','A','Evidence about this security','Holding evidence belongs to another security')
            if row['confidence'] in ('LOW','INSUFFICIENT_DATA') and not row['limitations']:add(path+'.limitations','B','Explain low confidence','Unexplained low confidence')
            if local['current_price'] is None and row['action'] not in ('MONITOR','HOLD','INSUFFICIENT_DATA'):add(path+'.action','A','Conservative action with missing market input','Unsupported action with missing market inputs')
    if not partial or segment=='C':
        if raw.get('methodologies')!=E.METHODOLOGIES:add('methodologies','A','Separate LINEAR_SNOWBALL and COMPOUNDED methodologies','Milestone methodologies must remain separate')
        proposals=raw.get('allocations')
        if fields('allocations',proposals,('primary','alternatives')):
            alts=proposals['alternatives']
            if not isinstance(alts,list) or len(alts)>HARD_LIST_ITEMS:add('allocations.alternatives','B','Bounded array of alternative allocations','Invalid allocation envelope');alts=[]
            if len(alts)>E.LIMITS['alternatives']:add('allocations.alternatives','C','Prefer at most two alternatives','Additional alternatives retained',False)
            for i,row in enumerate([proposals['primary'],*alts]):
                path='allocations.'+('primary' if i==0 else 'alternatives.'+str(i-1))
                if not fields(path,row,E.PROPOSAL_FIELDS):continue
                if row.get('status') not in E.ALLOCATION_STATUSES or row.get('mode') not in E.ALLOCATION_MODES:add(path+'.status','B','Enumerated allocation status and mode','Invalid allocation status or mode')
                text(path+'.explanation',row['explanation'],E.LIMITS['explanation'])
                if isinstance(row['entries'],list):
                    for j,e in enumerate(row['entries']):
                        if isinstance(e,dict):
                            for f,l in [('reason','entry_reason'),('expected_benefit','entry_benefit'),('risks','entry_risks')]:text(path+'.entries.'+str(j)+'.'+f,e.get(f),E.LIMITS[l])
                            ids(path+'.entries.'+str(j)+'.evidence_ids',e.get('evidence_ids'))
                            entry_path=path+'.entries.'+str(j);ticker=e.get('ticker');numeric='amount' if row.get('mode')=='dollars' else 'percent'
                            import math
                            if type(e.get(numeric)) not in (int,float) or not math.isfinite(e[numeric]) or e[numeric]<0:add(entry_path+'.'+numeric,'A','Finite nonnegative allocation amount or percent','Invalid allocation number')
                            if not isinstance(ticker,str) or ticker not in E.allocation_context(bundle)['eligible_tickers']:add(entry_path+'.ticker','A','An eligible regular-stream security; employer stock excluded','Excluded or unknown allocation ticker: '+str(ticker))
                            evidence=e.get('evidence_ids')
                            if isinstance(evidence,list):
                                valid=[k for k in evidence if isinstance(k,str) and k in bundle['references']]
                                if 'holding:'+str(ticker) not in valid or any(bundle['references'][k]['ticker'] not in (None,str(ticker)) for k in valid):add(entry_path+'.evidence_ids','A','Own holding evidence without another security evidence','Allocation lacks its own holding evidence')
                result=check(path,'A','Eligible securities, own evidence, nonnegative amounts, correct budget and no employer stock',lambda r=row:E._proposal(r,bundle))
                if result and result['status']=='REJECTED':
                    errors=(result.get('validation') or {}).get('errors') or ['Allocation failed independent financial/evidence validation']
                    for message in errors:add(path,'A','Valid complete allocation reconciling to regular budget',message)
                if row.get('status')=='PROPOSED' and not row.get('entries') and E.allocation_context(bundle)['proposal_required']:add(path,'A','Nonempty allocation for positive budget','Empty proposed allocation despite a positive regular budget')
        actions=raw.get('actions');action_ids=set();groups=set();priorities=[];considerations=set()
        if not isinstance(actions,list) or not E.LIMITS['actions_min']<=len(actions)<=HARD_LIST_ITEMS:add('actions','B','At least five actions covering every review group, within hard safety bound','Incomplete action plan');actions=actions if isinstance(actions,list) else []
        if len(actions)>E.LIMITS['actions_max']:add('actions','C','Prefer at most twenty actions','Additional actions retained',False)
        for i,row in enumerate(actions):
            path='actions.'+str(i)
            if not fields(path,row,E.ACTION_FIELDS):continue
            identity=row['id']
            if not isinstance(identity,str) or not re.fullmatch(E.ACTION_ID_PATTERN,identity) or identity in action_ids:add(path+'.id','B','Unique bounded action ID','Invalid action identity')
            action_ids.add(str(identity));groups.add(str(row['group']))
            if row['priority'] not in E.PRIORITIES or row['group'] not in E.GROUPS:add(path+'.priority','B','Enumerated priority and review group','Invalid action priority/group')
            else:priorities.append((identity,row['priority']))
            evidence=ids(path+'.evidence_ids',row['evidence_ids'])
            if row['priority']=='CRITICAL' and evidence and not any(bundle['references'][k]['material'] for k in evidence):add(path+'.priority','A','Critical priority supported by material evidence','Unsupported critical priority')
            for f,l in [('consideration','consideration'),('reasoning','reasoning'),('expected_benefit','action_benefit'),('downside','downside')]:text(path+'.'+f,row[f],E.LIMITS[l])
            normalized=re.sub(r'\W','',str(row['consideration'])).lower()
            if normalized in considerations:add(path+'.consideration','D','Distinct action considerations','Repeated generic action',False)
            considerations.add(normalized)
            texts(path+'.dependencies',row['dependencies'],E.LIMITS['dependencies']);refs(path+'.numerical_references',row['numerical_references'],evidence,'prioritized_action_plan')
        if groups!=set(E.GROUPS):add('actions.group','B','All required review periods','Missing action review periods')
        if not isinstance(raw.get('first_action_id'),str) or raw.get('first_action_id') not in action_ids:add('first_action_id','B','An existing action ID','Unknown first action')
        elif priorities:
            first=next((p for i,p in priorities if i==raw['first_action_id']),None)
            if first and E.PRIORITIES.index(first)!=min(E.PRIORITIES.index(p) for _,p in priorities):add('first_action_id','D','Highest-priority action first','First action is not highest priority',False)
        candidates=raw.get('research_candidates')
        if not isinstance(candidates,list):add('research_candidates','B','Research-candidate array','Invalid research candidates');candidates=[]
        if len(candidates)>E.LIMITS['candidates']:add('research_candidates','C','Prefer at most ten optional research candidates','Extra candidates retained',False)
        index=E.research_candidate_evidence_index(bundle)
        for i,row in enumerate(candidates):
            path='research_candidates.'+str(i)
            if not fields(path,row,E.CANDIDATE_FIELDS):continue
            evidence=ids(path+'.evidence_ids',row['evidence_ids']);text(path+'.reason',row['reason'],E.LIMITS['candidate_reason'])
            if not isinstance(row['ticker'],str) or not evidence or not any(k in index.get(row['ticker'],[]) for k in evidence):add(path+'.evidence_ids','A','Ticker-specific existing research evidence','Unsupported research candidate: '+str(row.get('ticker')))
    if not partial and isinstance(raw.get('holdings'),list) and isinstance(raw.get('allocations'),dict):
        from portfolio_ai_segments import cross_check
        parts={k:dict(snapshot_id=bundle['snapshot_id'],sections={n:sections[n] for n in spec['sections'] if n in sections}) for k,spec in BY_KEY.items()}
        parts['B']['holdings']=raw['holdings'];parts['C'].update({k:raw.get(k) for k in BY_KEY['C']['parts']})
        try:
            blocking,advisory=cross_check(parts,bundle,bundle['snapshot_id'])
            for message in blocking:add('allocations','A','No material recommendation contradictions or budget violations',message)
            for row in advisory:add('actions','D','Consistent analytical recommendations',row['detail'],False)
        except (TypeError,KeyError,ValueError):
            # Dependent checks cannot run safely on malformed rows; independent findings above remain complete.
            pass
    # Privacy is checked on narratives, not registry identifiers or structured tickers.
    from portfolio_ai_live_guard import privacy_findings
    def privacy(value,path='$'):
        if isinstance(value,dict):
            for k,v in value.items():privacy(v,path+'.'+k)
        elif isinstance(value,list):
            for i,v in enumerate(value):privacy(v,path+'.'+str(i))
        elif isinstance(value,str) and privacy_findings(value):add(path,'A','No private identifiers, paths or raw statements','Privacy violation')
    privacy(raw)
    return out


def require_valid(raw,bundle,segment='ALL',snapshot_id=None):
    rows=collect_findings(raw,bundle,segment,snapshot_id)
    if any(r['publication_blocked'] for r in rows):raise AssessmentValidationError(rows)
    return rows


def preserve_provider_response(content, segment):
    """Durable private verbatim response archive, including rejected responses; never reset."""
    import os, uuid
    from portfolio_ai_segments import runtime_dir
    directory=runtime_dir()/'responses';directory.mkdir(parents=True,exist_ok=True)
    name=uuid.uuid4().hex+'.'+segment+'.txt'
    with (directory/name).open('x',encoding='utf-8',newline='') as handle:
        handle.write(content);handle.flush();os.fsync(handle.fileno())
    return name
