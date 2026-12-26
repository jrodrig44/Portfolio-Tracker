"""Small responsive presenters for approved Analysis and Insights sections.

Untrusted observations use text labels, never raw HTML. Python financial and
evidence logic lives in the service; these views have no execution controls.
"""
from nicegui import ui
from nicegui_app.services.formatting import format_currency, format_metric
from portfolio_ai_presentation import eastern_timestamp, readable_label
from portfolio_enhanced_presentation import assessment_status_text


def evidence_completeness(section, coverage=None):
    """Legacy single word, now derived from the ONE shared coverage report so every tab agrees.

    Complete only when direct-sector and fund look-through coverage are both Complete or Not applicable. The status line itself
    names each axis separately (see evidence_terms); this helper only remains for callers that need a single summary word.
    """
    if coverage:
        states={(coverage.get(key) or {}).get('status') for key in ('direct','fund')}
        return 'Complete' if states<={'Complete','Not applicable'} else 'Incomplete'
    incomplete=any(f.get('kind')=='coverage' or f.get('status')=='UNVERIFIABLE' for f in section.validation)
    return 'Incomplete' if incomplete else 'Complete'


def evidence_status_line(model, section):
    """Calculation, classification, fund, overlap and research axes, each named once and identical on every tab."""
    from evidence_terms import status_line
    return status_line(getattr(model,'coverage',None) or section.coverage, calculation_status=section.status,
                       research_status=getattr(model,'research_status',None))


def verification_rows(section):
    """Evidence table rows with each value formatted by its own unit (never guessed from a column name)."""
    return [dict(metric=readable_label(f['metric']),status=f['status'],
                 application=format_metric(f['metric'],f.get('application_value')),independent=format_metric(f['metric'],f.get('independently_calculated_value')),
                 difference=format_metric(f['metric'],f.get('absolute_difference')),tolerance=format_metric(f['metric'],f.get('tolerance')),
                 explanation=f['explanation']) for f in section.validation]


def render_metric_verification(metric):
    """Keep a compact accessible status beside the existing primary figure."""
    color='text-red-700 dark:text-red-300' if metric.status=='Calculation discrepancy' else 'text-amber-800 dark:text-amber-200' if metric.status in ('Analysis outdated','Review required') else 'text-gray-600 dark:text-gray-300'
    ui.label(metric.status).classes('text-xs font-medium '+color)
    with ui.expansion('Verification details').classes('w-full text-xs'):
        for f in metric.findings:
            name=readable_label(f['metric'])
            ui.label(f"{name}: application {format_metric(f['metric'],f.get('application_value'))}; independent {format_metric(f['metric'],f.get('independently_calculated_value'))}; difference {format_metric(f['metric'],f.get('absolute_difference'))}; tolerance {format_metric(f['metric'],f.get('tolerance'))}.").classes('break-words')
            ui.label(f['explanation']).classes('break-words')
        ui.label('Verification is independent Python arithmetic, not AI agreement.').classes('break-words')


def render_captured_observation(finding, table_renderer):
    """Accepted enhanced-assessment content: captured AI wording, kept apart from current application calculations."""
    ui.label(finding['title']+' · '+str(finding.get('status','')).replace('_',' ').capitalize()+' · captured AI observation').classes('w-full text-sm font-semibold break-words')
    ui.label(finding['observation']).classes('w-full text-sm whitespace-pre-wrap break-words leading-relaxed max-w-prose')
    for note in finding.get('notes',[]): ui.label(note).classes('w-full text-xs break-words')
    if finding.get('table_rows'): table_renderer(finding['table_rows'], finding.get('table_title','Captured values'))
    if finding.get('limitations'): ui.label('Limitations: '+finding['limitations']).classes('w-full text-xs text-amber-800 dark:text-amber-200 break-words')
    if finding.get('references') or finding.get('evidence_ids'):
        with ui.expansion('Evidence references').classes('w-full text-xs'):
            if finding.get('references'):
                table_renderer([dict(evidence=r['evidence_id'],measure=readable_label(r['field']),captured_value=format_metric(r['field'],r['value']),status=r['status']) for r in finding['references']],'Captured values referenced')
            if finding.get('evidence_ids'): ui.label('Evidence: '+', '.join(str(e) for e in finding['evidence_ids'])).classes('break-words')


def render_section_intelligence(model, section_name, table_renderer, *, show_evidence=True):
    """Render contextual interpretation and current local discrepancies inline.

    The status line keeps four things apart: the AI assessment (absent / current / market movement / outdated), the verified
    arithmetic, the completeness of the underlying evidence, and the capture time (shown only when an assessment exists).
    """
    section=model.sections[section_name]
    ui.label(f"{assessment_status_text(model.ai_status,model.freshness,model.analyzed_at)} · {evidence_status_line(model,section)}").classes('w-full text-xs text-gray-600 dark:text-gray-300 break-words')
    if section.coverage:
        # Each denominator has its own scope. An unresolved ETF never changes
        # direct-sector arithmetic into an AI/evidence-freshness judgement.
        ui.label('Calculation verification: '+section.status).classes('text-sm font-medium')
        with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-1 text-xs'):
            for key,label in [('direct','Direct sector coverage'),('fund','Fund look-through coverage'),('combined','Combined classified exposure')]:
                data=section.coverage[key]
                amount=f"{data['percentage']:.2f}%" if data['percentage'] is not None else data['status']
                ui.label(f"{label}: {amount} ({data['status']})")
            for key,label in [('direct','Unresolved direct exposure'),('fund','Unresolved fund exposure')]:
                amount=section.coverage[key]['unresolved_market_value']
                ui.label(label+': '+(format_currency(amount) if amount is not None else 'Unavailable'))
            overlap=section.coverage['overlap']
            ui.label('Underlying security overlap: '+('Not applicable' if overlap['status']=='Not applicable' else 'Insufficient evidence'))
            information=section.coverage.get('fund_information')
            if information:
                ui.label(f"Funds with current information: {information['funds_with_information']} / {information['eligible_funds']}")
                for key,label in [('fund_count_pct','Eligible fund count with information'),
                                  ('eligible_value_with_information_pct','Eligible fund value with information'),
                                  ('portfolio_value_with_information_pct','Portfolio value with fund information')]:
                    value=information[key]
                    ui.label(label+': '+(f'{value:.2f}%' if value is not None else 'Not available / not applicable'))
                ui.label('Resolved underlying fund exposure uses the separate Fund look-through coverage percentage above.')
        ui.label('Underlying exposure calculation: '+str(section.underlying_status)).classes('text-xs font-medium')
        with ui.expansion('Coverage denominators and source limitations').classes('w-full text-sm'):
            for key in ('direct','fund'):
                data=section.coverage[key]
                ui.label(f"{key.title()} denominator: {data['eligible_market_value']}; resolved: {data['resolved_market_value']}; missing valuations: {', '.join(data['missing_valuation_tickers']) or 'none'}; unknown eligibility: {', '.join(data['unknown_eligibility_tickers']) or 'none'}.").classes('break-words')
            ui.label(overlap['explanation']).classes('break-words')
            for f in section.validation:
                if f.get('kind')=='coverage': ui.label(f"{f.get('ticker') or 'Portfolio'}: {f['explanation']}").classes('break-words')
    for f in section.validation:
        if f['status']=='FAIL':
            scope='Underlying exposure' if f.get('scope')=='underlying' else 'Calculation discrepancy'
            actual='Missing' if f.get('application_value') is None else f['application_value']
            ui.label(f"{scope} — {f.get('category',f['metric'])}: {actual} versus independent {f.get('independently_calculated_value')}.").classes('w-full text-sm text-red-700 dark:text-red-300 break-words')
            if f.get('unaccounted_market_value') is not None:
                ui.label('Unaccounted exposure: '+format_currency(f['unaccounted_market_value'])).classes('text-xs text-red-700 dark:text-red-300')
    for finding in section.observations:
        if finding.get('captured_ai'):
            render_captured_observation(finding, table_renderer); continue
        ui.label(finding['observation']).classes('w-full text-sm whitespace-pre-wrap break-words')
        if finding.get('limitations'): ui.label('Limitation: '+finding['limitations']).classes('text-xs break-words')
        if finding.get('recommendation'): ui.label('Consideration: '+finding['recommendation']).classes('text-xs break-words')
        refs=finding.get('evidence_ids',[])
        if finding.get('supported_interpretation') or finding.get('verified_fact'):
            label='Verified captured evidence; locally validated interpretation.' if finding.get('supported_interpretation') else 'Verified captured evidence; snapshot financial fact.'
            ui.label(label).classes('text-xs text-gray-500 dark:text-gray-400')
            with ui.expansion('Interpretation evidence').classes('w-full text-xs'):
                for ref in refs: ui.label(str(ref)).classes('break-words')
        elif refs:
            sources=[model.evidence[ref].source+' ('+(model.evidence[ref].source_timestamp or 'source timestamp unavailable')+')' if ref in model.evidence else ref+' (saved reference)' for ref in refs]
            ui.label('Supporting context: '+'; '.join(sources)).classes('text-xs text-gray-500 dark:text-gray-400 break-words')
        else: ui.label('AI interpretation; no authenticated source reference supplied.').classes('text-xs text-gray-500 dark:text-gray-400')
    for limitation in section.limitations:
        ui.label(limitation).classes('w-full text-xs text-amber-800 dark:text-amber-200 break-words')
    if section.comparisons:
        title={'income_quality':'Income evidence and limitations','direct_sector':'Research-informed direct plus underlying exposure (not added to baseline)',
               'allocation_economic_exposure':'Proposed classification impact — baseline preserved',
               'projections_milestones':'Research-informed estimates — baseline preserved'}.get(section_name,'Supporting comparison')
        records=[]
        for comparison in section.comparisons:
            row=dict(comparison)
            if 'signed_change_pp' in row:
                # Keep the historical magnitude alias in the service/API, but
                # show one clearly named magnitude and signed percentage points.
                row.pop('allocation_impact_pct',None)
                row['signed_change_pp']=f"{row['signed_change_pp']:+.2f} pp"
            records.append(row)
        table_renderer(records,title)
    if show_evidence and section.validation:
        with ui.expansion('Evidence and independent verification').classes('w-full text-sm'):
            table_renderer(verification_rows(section))
