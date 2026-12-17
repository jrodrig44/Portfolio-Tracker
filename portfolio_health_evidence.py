"""Controlled Health interpretation catalog and saved-report evidence boundary.

AI selects/prioritizes locally eligible IDs; all numbers, subjects, financial
relationships and wording are rendered here. No unrestricted financial prose,
forecast, trading instruction or security-level fund claim is authorized.
"""
import copy
from dataclasses import dataclass
from portfolio_health_validation import ORDER, WEIGHTS

SECTIONS=('overall',*ORDER,'strongest_areas','weakest_areas','alerts','improvement_observations')
LIMITATIONS={
    'tracker_heuristics':'Tracker-generated and not an objective investment rating. Scores describe established tracker assumptions, not investment performance or a forecast.',
    'annualized_income':'Income is a current annualized estimate, not verified historical distributions or a guaranteed payout.',
    'no_dividend_history':'Verified dividend growth history is not supplied to this score. Ticker assumptions cannot establish historical growth or dividend safety.',
    'no_return_history':'This potential score uses classification and ticker assumptions, not measured historical total returns or predicted annual returns.',
    'no_measured_risk':'No verified volatility, beta, correlation or drawdown measurement is used by the Risk component.',
    'fund_information':'Unresolved fund sector information limits underlying exposure analysis; sector weights cannot establish company ownership or security overlap.',
    'data_defaults':'Missing and zero dividend yields share an existing scoring penalty; explicit zero income does not prove missing source data.',
}


@dataclass(frozen=True)
class HealthRule:
    """Exact section, metrics, severity, required limitations and eligibility.

    Eligibility is evaluated from independent PASS checks before minting a
    candidate; any missing metric, failed dependency or unsupported subject
    invalidates it. Coverage gaps require their explicit local limitation IDs.
    """
    section: str
    metrics: tuple
    limitations: tuple = ('tracker_heuristics',)
    severity: str = 'observation'


CATALOG={'overall_explanation':HealthRule('overall',('overall_score','weights'))}
for _key in ORDER:
    _limits={'income_stability':('tracker_heuristics','annualized_income'),
             'dividend_growth_potential':('tracker_heuristics','no_dividend_history'),
             'total_return_potential':('tracker_heuristics','no_return_history'),
             'risk':('tracker_heuristics','no_measured_risk'),
             'data_quality':('tracker_heuristics','data_defaults')}.get(_key,('tracker_heuristics',))
    CATALOG[_key+'_drivers']=HealthRule(_key,('score','drivers'),_limits)
CATALOG.update({
    'relative_strength':HealthRule('strongest_areas',('score','rank')),
    'relative_weakness':HealthRule('weakest_areas',('score','rank')),
    'verified_alert':HealthRule('alerts',('alert','trigger')),
    'concentration_measurement':HealthRule('improvement_observations',('largest_weight_pct','concentration'),('tracker_heuristics',)),
    'resolve_sector_data':HealthRule('improvement_observations',('unresolved_sector_pct','data_quality'),('tracker_heuristics','data_defaults')),
    'resolve_fund_data':HealthRule('improvement_observations',('unresolved_fund_pct','data_quality'),('tracker_heuristics','fund_information')),
    'obtain_dividend_history':HealthRule('improvement_observations',('dividend_growth_potential',),('tracker_heuristics','no_dividend_history')),
    'income_dependence':HealthRule('income_stability',('income_weight_pct','value_weight_pct'),('tracker_heuristics','annualized_income')),
    'component_relationship':HealthRule('overall',('strongest','weakest'),('tracker_heuristics',)),
})


def add_health_evidence(registry, validation, snapshot):
    """Share one compact record instead of copying holdings into each section.

    Evidence retains original snapshot identity through persistence. Only rules
    whose required calculation checks pass are transmitted as supported choices.
    Coverage remains distinct from score accuracy and AI freshness.
    """
    from portfolio_analysis_evidence import AnalysisEvidence
    basis=validation.get('health_basis',{})
    checks=[f for f in validation['findings'] if f['section']=='health' and f.get('kind','calculation')=='calculation']
    passed={f['metric'] for f in checks if f['status']=='PASS'}
    supported={}
    def add(kind,subject): supported.setdefault(kind,[]).append(subject)
    for key in ORDER:
        if key in passed and basis.get('drivers',{}).get('holdings',0)>0: add(key+'_drivers',key)
    overall_ok=all(key in passed for key in ORDER) and 'overall_score' in passed and all('weight_'+k in passed for k in ORDER) and 'weight_total' in passed
    if overall_ok and basis['drivers']['holdings']:
        add('overall_explanation','portfolio')
        if basis['strongest'] and basis['weakest']: add('component_relationship','portfolio')
    for kind,name in [('relative_strength','strongest'),('relative_weakness','weakest')]:
        if name+'_ranking' in passed and 'ranking_overlap' in passed:
            for key in basis[name]:
                if key in passed: add(kind,key)
    alert_checks=[f for f in checks if f['metric'].startswith('alert_')]
    if (all(f['status']=='PASS' for f in alert_checks) and 'duplicate_alerts' in passed
            and all('threshold_'+k in passed for k in basis.get('thresholds',{}))):
        for i in range(len(basis.get('alerts',[]))): add('verified_alert',str(i))
    drivers=basis.get('drivers',{})
    for kind,key,driver in [('concentration_measurement','concentration','largest_weight_pct'),
                            ('resolve_sector_data','data_quality','unresolved_sector_pct'),
                            ('resolve_fund_data','data_quality','unresolved_fund_pct')]:
        if key in passed and (drivers.get(driver) or 0)>0: add(kind,'portfolio')
    if 'dividend_growth_potential' in passed and drivers.get('holdings'): add('obtain_dividend_history','portfolio')
    positions=basis.get('positions',[])
    annual=[r.get('income') for r in positions];values=[r.get('value') for r in positions]
    income_relationships={}
    if 'income_stability' in passed and all(v is not None for v in annual+values) and sum(annual)>0 and sum(values)>0:
        for r in positions:
            iw=r['income']/sum(annual)*100;vw=r['value']/sum(values)*100
            if iw>vw+.01:
                income_relationships[r['ticker']]=dict(income_weight_pct=round(iw,2),value_weight_pct=round(vw,2))
                add('income_dependence',r['ticker'])
    data=dict(snapshot_id=snapshot.snapshot_id,scores=basis.get('scores',{}),overall=basis.get('overall'),
        weights=WEIGHTS,thresholds=basis.get('thresholds',{}),drivers=drivers,strongest=basis.get('strongest',[]),weakest=basis.get('weakest',[]),
        alerts=basis.get('alerts',[]),notes=basis.get('notes',[]),supported=supported,
        income_relationships=income_relationships,limitations=list(LIMITATIONS))
    # Scoring residuals and authenticated source coverage are distinct: a
    # permissively normalized score does not establish verified fund information.
    fund_coverage=validation.get('coverage',{}).get('fund',{}).get('status')
    if not drivers.get('unresolved_fund_pct') and fund_coverage in ('Complete','Not applicable'):
        data['limitations'].remove('fund_information')
    registry['verified:health']=AnalysisEvidence('verified:health',None,'Independent captured-input Health formulas',data=data,quantitative=True)


def render_health(kind, subject, evidence):
    """Render approved numeric relationships; no provider prose participates."""
    # Unused driver templates may involve unavailable components. Eligibility
    # gates the selected component; placeholders here never reach its wording.
    d={k:0 if v is None else v for k,v in evidence['drivers'].items()};scores=evidence['scores'];label=lambda k:k.replace('_',' ').title()
    if kind=='overall_explanation':
        weights=', '.join(f'{label(k)} {WEIGHTS[k]}%' for k in ORDER)
        return f"Overall Health is {evidence['overall']:.1f}/100, calculated from the seven rounded components with weights: {weights}. There is no extra overall penalty or normalization; each component already includes its own adjustments."
    if kind.endswith('_drivers'):
        key=kind.removesuffix('_drivers');prefix=f'{label(key)} is {scores[key]:.2f}/100. '
        explanations={
            'diversification':f"{d['holdings']} active beneficial holdings supply the breadth measurement (holding count / 15, capped at 100). This counts positions, without measuring asset balance, sector diversification or security overlap.",
            'concentration':f"{d['largest_holding']} represents {d['largest_weight_pct']:.2f}% of portfolio value. The score subtracts 1.2 points for each percentage point of largest-holding weight, clamped at zero. This position influences sensitivity to its market price.",
            'income_stability':f"REIT exposure is {d['reit_pct']:.2f}% and modeled option-income exposure is {d['option_pct']:.2f}%. The component combines 50% exposure/variance stability, 30% distribution stability ({d['distribution_score']:.1f}) and 20% income quality ({d['quality_score']:.1f}). Monthly variance defaults to {d['monthly_variance']:.4f} because this scoring path supplies no history; this is not measured payout stability.",
            'dividend_growth_potential':f"The heuristic starts at 50, adds 40 times the growth-list weight ({d['growth_pct']:.2f}%) and subtracts 30 times the low-growth-list weight ({d['low_growth_pct']:.2f}%). List membership is an established tracker assumption, not verified dividend growth.",
            'total_return_potential':f"The heuristic starts at 50, adds 40 times direct technology weight ({d['tech_pct']:.2f}%) and 20 times broad-ETF-list weight ({d['broad_pct']:.2f}%), then subtracts 30 times high-yield-list weight ({d['high_yield_pct']:.2f}%). These assumptions do not measure actual capital appreciation or predict returns.",
            'risk':f"Higher means fewer modeled risk penalties. Starting at 100, the formula subtracts largest-holding percentage points ({d['largest_weight_pct']:.2f}) and 30 times REIT weight ({d['reit_pct']:.2f}%), then adds 20 times bond-fund weight ({d['bond_pct']:.2f}%). The bond adjustment is a scoring assumption, not proof of low risk.",
            'data_quality':f"Starting at 100, penalties are 50 times the blank-sector fraction ({d['unresolved_sector_pct']:.2f}%), 30 times the nonpositive/missing-yield fraction ({d['missing_yield_pct']:.2f}%), and 20 times unresolved fund-value fraction ({d['unresolved_fund_pct']:.2f}%). Cost basis, source age and AI freshness do not enter this formula.",
        }
        return prefix+explanations[key]
    if kind in ('relative_strength','relative_weakness'):
        name='strongest' if kind=='relative_strength' else 'weakest'
        rank=evidence[name].index(subject)+1
        return f"{label(subject)} ({scores[subject]:.2f}/100) is position {rank} among the selected {name} areas. Scores sort {'descending' if name=='strongest' else 'ascending'} at two decimals; ties use canonical component order and equivalent cutoff choices avoid overlap. This is a relative comparison, not an objective quality rating. "+render_health(subject+'_drivers',subject,evidence)
    if kind=='verified_alert':
        alert=evidence['alerts'][int(subject)]
        thresholds=evidence['thresholds']
        if alert.startswith('Concentration alert:'): detail=f"The largest weight {d['largest_weight_pct']:.2f}% exceeds the existing strict {thresholds['concentration_pct']:g}% threshold."
        elif alert.startswith('High-yield'): detail=f"At least one active holding has a supplied quote yield strictly above {thresholds['high_yield_pct']:g}%; this does not establish a future dividend cut."
        elif alert.startswith('Unresolved sector'): detail=f"Unresolved fund value is {d['unresolved_fund_pct']:.2f}% of eligible fund value, above the strict {thresholds['unresolved_fund_ratio']*100:g}% threshold."
        elif alert.startswith('Employer'): detail='Active employer/ESPP evidence triggers this disclosure; current beneficial exposure is included in portfolio-wide Health and separate ESPP accounting is unchanged.'
        elif alert.startswith('Option'): detail='A positive weight in the established option-income list triggers this warning; actual monthly variability requires verified distribution history.'
        elif alert.startswith('REIT'): detail=f"Positive REIT exposure ({d['reit_pct']:.2f}%) triggers this classification-based warning, without predicting a distribution reduction."
        else: detail='Captured monthly-weight variance exceeds the existing 0.10 threshold.'
        return alert+' '+detail
    if kind=='concentration_measurement': return f"Reducing dependence on {d['largest_holding']} (currently {d['largest_weight_pct']:.2f}% of portfolio value) reduces the Concentration formula's penalty while it remains the largest position: the formula subtracts 1.2 times that percentage. The displayed score can improve when its zero lower bound does not absorb the change. No hypothetical score gain or trading instruction is supplied."
    if kind=='resolve_sector_data': return f"Resolving blank sectors ({d['unresolved_sector_pct']:.2f}% of active holdings) can improve Data Quality by reducing its sector penalty. This is a data improvement, without changing portfolio exposure."
    if kind=='resolve_fund_data': return f"Resolving missing fund sector information ({d['unresolved_fund_pct']:.2f}% of eligible fund value) can reduce the Data Quality look-through penalty and improve coverage. This changes information completeness, without changing financial holdings."
    if kind=='obtain_dividend_history': return 'Obtaining verified dividend history would permit more complete growth analysis. It would not directly change the existing Dividend Growth Potential score, which uses ticker-list weights rather than historical growth measurements.'
    if kind=='income_dependence':
        r=evidence['income_relationships'][subject]
        return f"{subject} supplies {r['income_weight_pct']:.2f}% of estimated annual income versus {r['value_weight_pct']:.2f}% of value. Income dependence and capital concentration measure different sensitivities. Income concentration does not directly enter the existing Income Stability formula; changing it alone cannot be promised to improve that score."
    if kind=='component_relationship':
        a=evidence['strongest'][0];b=evidence['weakest'][0]
        return f"{label(a)} ({scores[a]:.2f}) ranks above {label(b)} ({scores[b]:.2f}). Components measure different tracker assumptions; relative strength does not cancel the weaker measurement or its confirmed alerts."
    raise ValueError('Unknown Health interpretation')


def clean_health(data, registry, safe_text):
    """Isolate malformed Health siblings and reject alternative prose routes."""
    raw=data.get('portfolio_health',{});rows=data.get('health_findings',[])
    texts={s:'' for s in SECTIONS};errors={};accepted=[]
    source=registry.get('verified:health')
    evidence=source.data if source and source.quantitative and source.data.get('snapshot_id')==data.get('snapshot_id') else {}
    if not isinstance(raw,dict): raw={};errors['overall']='Malformed Health section withheld.'
    if set(raw)-set(SECTIONS): errors['overall']='Unsupported Health subsection withheld.'
    for section,value in raw.items():
        if section not in SECTIONS: continue
        try:
            if value in ('',None,[]): continue
            # Saved deterministic limitation wording is recognized exactly;
            # extra prose before/after it is never accepted.
            aliases={v:k for k,v in LIMITATIONS.items() if k in evidence.get('limitations',[])}
            if isinstance(value,str):
                from portfolio_insights_evidence import exact_limitation_ids
                value=exact_limitation_ids(value,aliases)
            if not isinstance(value,list) or len(value)!=len(set(value)) or any(k not in evidence.get('limitations',[]) for k in value): raise ValueError()
            texts[section]=' '.join(LIMITATIONS[k] for k in value)
        except (ValueError,KeyError,TypeError): errors[section]='Unsupported Health commentary withheld.'
    if not isinstance(rows,list) or len(rows)>100: rows=[];errors['overall']='Malformed Health findings withheld.'
    identities=set();relationships=set()
    for row in rows:
        section=row.get('section') if isinstance(row,dict) else None
        try:
            if section not in SECTIONS or not evidence: raise ValueError()
            if set(row)-{'finding_id','section','interpretation_type','evidence_ids','metrics','severity','limitations','subject','observation','kind'}: raise ValueError()
            identity=row['finding_id'];kind=row['interpretation_type'];subject=row['subject'];rule=CATALOG[kind]
            if not isinstance(identity,str) or not 0<len(identity)<=120 or identity in identities: raise ValueError()
            identities.add(identity)
            if rule.section!=section or row.get('severity')!=rule.severity or row.get('evidence_ids')!=['verified:health']: raise ValueError()
            metrics=row.get('metrics')
            if not isinstance(metrics,list) or any(not isinstance(k,str) for k in metrics) or len(metrics)!=len(set(metrics)) or set(metrics)!=set(rule.metrics): raise ValueError()
            if not isinstance(subject,str) or subject not in evidence.get('supported',{}).get(kind,[]) or (kind,subject) in relationships: raise ValueError()
            limits=row.get('limitations',[])
            if not isinstance(limits,list) or any(not isinstance(k,str) for k in limits) or len(limits)!=len(set(limits)) or not set(rule.limitations)<=set(limits) or any(k not in evidence.get('limitations',[]) for k in limits): raise ValueError()
            # Saved evidence still must contain finite/ranged scores and the
            # exact established weights. Forged provider numbers are not fields.
            from portfolio_validation import number
            if evidence.get('weights')!=WEIGHTS or any(number(v) is None or not 0<=number(v)<=100 for v in evidence.get('scores',{}).values() if v is not None): raise ValueError()
            if not validate_health_relationship(kind,subject,evidence): raise ValueError()
            observation=safe_text(render_health(kind,subject,evidence))
            if 'observation' in row and row['observation']!=observation: raise ValueError()
            relationships.add((kind,subject))
            accepted.append(dict(finding_id=identity,section=section,interpretation_type=kind,subject=subject,
                evidence_ids=['verified:health'],metrics=metrics,severity=rule.severity,limitations=limits,
                observation=observation,kind='supported_interpretation'))
        except (ValueError,TypeError,KeyError,IndexError,OverflowError): errors[section if section in SECTIONS else 'overall']='Unsupported Health finding withheld; valid sibling results retained.'
    for key in ('research_findings','discrepancies'):
        original=data.get(key,[])
        if isinstance(original,list):
            data[key]=[r for r in original if not (isinstance(r,dict) and r.get('section') in (*SECTIONS,'portfolio_health'))]
            if len(data[key])!=len(original): errors['overall']='Unsupported generic Health finding withheld.'
    for section in SECTIONS:
        if section not in errors and not texts[section] and not any(r['section']==section for r in accepted): errors[section]='No accepted Health interpretation supplied.'
    data.update(portfolio_health=texts,health_findings=accepted,health_validation_errors=errors,health_boundary_version='4')


def validate_health_relationship(kind,subject,evidence):
    """Recheck saved relationship invariants as well as candidate membership.

    Source-owned candidates establish formula accuracy at capture. Read-time
    checks additionally reject missing/ranged driver facts, reversed income
    comparisons, inconsistent overall weights and invalid relative selections.
    """
    from portfolio_validation import number
    from portfolio_health_validation import independent_rank
    from health_policy import ALERT_THRESHOLDS
    scores=evidence.get('scores',{});drivers=evidence.get('drivers',{})
    if not isinstance(scores,dict) or set(scores)!=set(ORDER) or not isinstance(drivers,dict): return False
    for key,value in drivers.items():
        if key=='largest_holding':
            if not isinstance(value,str) or not value: return False
        elif value is not None and number(value) is None: return False
    rule=CATALOG[kind]
    if rule.section in ORDER and number(scores[rule.section]) is None: return False
    if kind=='overall_explanation':
        if any(number(scores[k]) is None for k in ORDER): return False
        expected=round(sum(float(scores[k])*WEIGHTS[k]/100 for k in ORDER),1)
        return number(evidence.get('overall'))==number(expected)
    if kind in ('relative_strength','relative_weakness','component_relationship'):
        strong,weak=independent_rank(scores)
        if kind=='relative_strength': return subject in strong and subject in evidence.get('strongest',[])
        if kind=='relative_weakness': return subject in weak and subject in evidence.get('weakest',[])
        return bool(strong and weak and evidence.get('strongest')==strong and evidence.get('weakest')==weak)
    if kind=='income_dependence':
        row=evidence.get('income_relationships',{}).get(subject,{})
        income=number(row.get('income_weight_pct'));value=number(row.get('value_weight_pct'))
        return income is not None and value is not None and 0<=value<income<=100 and income>value+number('.01')
    if kind=='verified_alert': return evidence.get('thresholds')==ALERT_THRESHOLDS and subject.isdigit() and int(subject)<len(evidence.get('alerts',[]))
    driver={'concentration_measurement':'largest_weight_pct','resolve_sector_data':'unresolved_sector_pct','resolve_fund_data':'unresolved_fund_pct'}.get(kind)
    if driver: return number(drivers.get(driver)) is not None and 0<number(drivers[driver])<=100
    return True


def revalidate_saved_health(metadata):
    """Return a safe detached view using original evidence; never rewrite history."""
    from portfolio_analysis_evidence import AnalysisEvidence
    from portfolio_ai_response import safe_text
    saved=copy.deepcopy(metadata or {});structured=saved.get('structured_result')
    if not isinstance(structured,dict): return saved
    registry={}
    for key,row in (saved.get('analysis_evidence') or {}).items():
        if isinstance(row,dict): registry[key]=AnalysisEvidence(key,row.get('ticker'),row.get('source','Captured arithmetic'),row.get('source_timestamp'),row.get('data') or {},row.get('quantitative') is True)
    prior=structured.get('health_validation_errors',{})
    clean_health(structured,registry,safe_text)
    allowed={'Malformed Health section withheld.','Unsupported Health subsection withheld.','Unsupported Health commentary withheld.','Malformed Health findings withheld.','Unsupported Health finding withheld; valid sibling results retained.','Unsupported generic Health finding withheld.'}
    if isinstance(prior,dict):
        structured['health_validation_errors'].update({k:v for k,v in prior.items() if k in SECTIONS and isinstance(v,str) and v in allowed})
    return saved


HEALTH_INSTRUCTIONS=(
    'Health: portfolio_health values are limitation-ID lists; no prose. health_findings fields: '
    'finding_id,section,interpretation_type,evidence_ids,metrics,severity,limitations,subject. '
    'Choose only supported kind/subject pairs from verified:health; evidence_ids=["verified:health"]. '
    'Severity observation. Catalog type@section:required metrics/mandatory limitations: '+
    ';'.join(k+'@'+r.section+':'+','.join(r.metrics)+'/'+','.join(r.limitations) for k,r in CATALOG.items())+
    '. Match the catalog section. Do not supply observations, financial numbers, scores, forecasts, '
    'trading instructions or ownership claims. Local code renders all wording. One manual request; no live research.'
)
