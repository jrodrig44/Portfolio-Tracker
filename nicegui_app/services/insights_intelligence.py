"""Read-only Insights presentation sharing Analysis verification semantics."""
from portfolio_snapshot import freshness
from portfolio_validation import validate_financials
from portfolio_insights_evidence import SECTIONS
from portfolio_enhanced_presentation import enhanced_observations
from nicegui_app.services.analysis_intelligence import AnalysisPresentation, AnalysisSection, verification_status


def build_insights_intelligence(snapshot, saved_metadata=None):
    """Keep current arithmetic, coverage and saved assessment age independent."""
    report = validate_financials(snapshot.inputs, snapshot.payload)
    from portfolio_insights_validation import fund_information_coverage
    information=fund_information_coverage(snapshot.inputs,snapshot.payload)
    total=next((f['independently_calculated_value'] for f in report['findings'] if f['section']=='totals' and f['metric']=='portfolio_value'),None)
    covered=information['covered_fund_value']
    information['portfolio_value_with_information_pct']=covered/total*100 if covered is not None and total else None
    report['coverage']['fund_information']=information
    from portfolio_insights_evidence import revalidate_saved_insights
    saved = revalidate_saved_insights(saved_metadata)
    structured = saved.get('structured_result') or {}
    if structured.get('schema_version') not in ('1.2','1.3','1.4'):
        # Pre-Phase-3 strings were not checked against the Insights evidence
        # contract. Keep their full report readable without promoting them to
        # accepted inline findings or associating them with current evidence.
        structured={**structured,'portfolio_insights':{},'insights_findings':[]}
    state = freshness(saved, snapshot)
    routes = dict(allocation_diversification={'allocation','sector','totals','holdings','reconciliation'},
                  yield_income={'income','holdings','reconciliation'}, fund_lookthrough={'exposure'})
    sections = {}
    for section in SECTIONS:
        def applicable(finding):
            """Route only financial metrics actually displayed in this section."""
            origin=finding['section']; metric=finding['metric']
            if origin=='holdings':
                allowed={'shares','market_value','portfolio_weight_pct','duplicate_tickers','duplicate_output_tickers','missing_security'} if section=='allocation_diversification' else {'annual_income','monthly_income','income_allocation_pct'} if section=='yield_income' else set()
                return metric in allowed
            if origin=='totals':
                return section=='allocation_diversification' and metric in {'portfolio_value','securities_market_value','holdings_count','largest_holding_match','largest_holding_weight_pct'}
            return origin in routes[section] or origin=='insights_'+section
        checks = tuple(f for f in report['findings'] if applicable(f))
        observations = []
        text = structured.get('portfolio_insights', {}).get(section)
        if text: observations.append(dict(observation=text))
        for row in structured.get('insights_findings', []):
            if row['section'] == section:
                from portfolio_insights_interpretations import LIMITATIONS
                limits=row.get('limitations',[])
                observations.append(dict(observation=row['observation'],
                    evidence_ids=row.get('evidence_ids',[row.get('evidence_id')]),
                    limitations=' '.join(LIMITATIONS[k] for k in limits if k in LIMITATIONS) if isinstance(limits,list) else limits,
                    supported_interpretation=row.get('kind')=='supported_interpretation',
                    verified_fact=row.get('kind')=='verified_fact'))
        observations.extend(enhanced_observations(structured, 'insights', section, state, saved))   # accepted enhanced content, no legacy fields required
        limitations = ['No live external research was performed.']
        error = structured.get('insights_validation_errors', {}).get(section)
        if error and not (observations and error.startswith('Empty optional')): limitations.append(error)
        if not observations: limitations.append('No accepted AI observations for this section.')
        if state == 'outdated' and observations:
            limitations.append('The portfolio changed after these observations were captured; treat them as reference only.')
        if section == 'yield_income':
            limitations.append('Dividend frequency, growth and distribution history require additional source evidence; missing dividends are not confirmed zero.')
        sections[section] = AnalysisSection(section, verification_status(checks), tuple(observations), checks,
            tuple(limitations), coverage=report['coverage'], underlying_status=verification_status(
                [f for f in report['findings'] if f['section']=='exposure']))
    return AnalysisPresentation(state, saved.get('generated_at'), (), sections,
                                ai_status='Not yet analyzed' if not saved else state.replace('_',' ').capitalize(),research_status=__import__('evidence_terms').research_availability(snapshot.payload),coverage=report['coverage'])
