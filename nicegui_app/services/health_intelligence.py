"""Read-only Health presenter: score, accuracy, coverage and AI age stay separate."""
from portfolio_validation import validate_financials
from portfolio_snapshot import freshness
from portfolio_enhanced_presentation import enhanced_observations
from portfolio_health_evidence import SECTIONS, LIMITATIONS, revalidate_saved_health
from nicegui_app.services.analysis_intelligence import AnalysisPresentation, AnalysisSection, verification_status


def build_health_intelligence(snapshot, metadata=None):
    """Use current math with saved original evidence; never invoke AI or persist."""
    report=validate_financials(snapshot.inputs,snapshot.payload)
    saved=revalidate_saved_health(metadata)
    structured=saved.get('structured_result') or {}
    state=freshness(saved,snapshot)
    health_checks=[f for f in report['findings'] if f['section']=='health']
    sections={}
    for section in SECTIONS:
        if section in ('overall','improvement_observations'): checks=health_checks
        elif section in ('strongest_areas','weakest_areas'): checks=[f for f in health_checks if f['metric'].startswith(section.split('_')[0]) or f['metric']=='ranking_overlap']
        elif section=='alerts': checks=[f for f in health_checks if 'alert' in f['metric'] or f['metric'] in ('notes','disclaimer')]
        else: checks=[f for f in health_checks if f['metric'] in (section,section+'_range') or (section=='data_quality' and f.get('kind')=='coverage')]
        observations=[]
        seen_limits=set()
        text=structured.get('portfolio_health',{}).get(section)
        if text: observations.append(dict(observation=text))
        for row in structured.get('health_findings',[]):
            if row['section']==section:
                # Original captured numbers must be visibly distinguishable
                # from current cards, including late responses after an edit.
                wording=('Saved snapshot: ' if state!='current' else '')+row['observation']
                limit_text=' '.join(LIMITATIONS[k] for k in row['limitations'] if k not in seen_limits)
                seen_limits.update(row['limitations'])
                observations.append(dict(observation=wording,supported_interpretation=True,
                    evidence_ids=row['evidence_ids'],limitations=limit_text))
        observations.extend(enhanced_observations(structured,'health',section,state,saved))   # accepted enhanced content, no legacy fields required
        limits=[]
        if not observations: limits.append('The saved assessment has no observation for this section.' if structured else 'No accepted AI observations for this section. Use the global Run AI Analysis control for a manual assessment.')
        error=structured.get('health_validation_errors',{}).get(section)
        if error and not error.startswith(('No accepted','Empty optional')): limits.append(error)
        if state=='outdated' and observations: limits.append('The portfolio changed after these observations were captured; treat them as reference only.')
        if section=='overall':
            limits.append('Coverage is separate from mathematical accuracy. Missing cost basis, historical returns, source freshness and fund security holdings are not all measured by the Health Data Quality score.')
        # Reuse Phase 2A source coverage beside (never inside) the Health score
        # or its accuracy reducer. Permissive scoring weights are not proof of
        # authenticated/current fund-sector coverage.
        sections[section]=AnalysisSection(section,verification_status(checks),tuple(observations),tuple(checks),tuple(limits),
            coverage=report['coverage'] if section=='overall' else {},
            underlying_status=verification_status([f for f in report['findings'] if f['section']=='exposure']) if section=='overall' else None)
    return AnalysisPresentation(state,saved.get('generated_at'),(),sections,
        ai_status='Not yet analyzed' if not metadata else state.replace('_',' ').capitalize(),research_status=__import__('evidence_terms').research_availability(snapshot.payload),coverage=report['coverage'])
