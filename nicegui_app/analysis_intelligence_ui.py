"""Small responsive presenters for the five approved Analysis sections only.

Untrusted observations use text labels, never raw HTML. Python financial and
evidence logic lives in the service; these views have no execution controls.
"""
from nicegui import ui


def render_metric_verification(metric):
    """Keep a compact accessible status beside the existing primary figure."""
    color='text-red-700 dark:text-red-300' if metric.status=='Calculation discrepancy' else 'text-amber-800 dark:text-amber-200' if metric.status in ('Analysis outdated','Review required') else 'text-gray-600 dark:text-gray-300'
    ui.label(metric.status).classes('text-xs font-medium '+color)
    with ui.expansion('Verification details').classes('w-full text-xs'):
        for f in metric.findings:
            ui.label(f"{f['metric']}: application {f.get('application_value')}; independent {f.get('independently_calculated_value')}; difference {f.get('absolute_difference')}; tolerance {f.get('tolerance')}.").classes('break-words')
            ui.label(f['explanation']).classes('break-words')
        ui.label('Verification is independent Python arithmetic, not AI agreement.').classes('break-words')


def render_section_intelligence(model, section_name, table_renderer):
    """Render contextual interpretation and current local discrepancies inline."""
    section=model.sections[section_name]
    ui.label(f"Assessment: {model.freshness.upper()} · Math: {section.status} · Last successful analysis: {model.analyzed_at or 'Not available'}").classes('w-full text-xs text-gray-600 dark:text-gray-300 break-words')
    for f in section.validation:
        if f['status']=='FAIL':
            ui.label(f"Calculation discrepancy — {f['metric']}: {f.get('application_value')} versus independent {f.get('independently_calculated_value')}.").classes('w-full text-sm text-red-700 dark:text-red-300 break-words')
    for finding in section.observations:
        ui.label(finding['observation']).classes('w-full text-sm whitespace-pre-wrap break-words')
        if finding.get('limitations'): ui.label('Limitation: '+finding['limitations']).classes('text-xs break-words')
        if finding.get('recommendation'): ui.label('Consideration: '+finding['recommendation']).classes('text-xs break-words')
        refs=finding.get('evidence_ids',[])
        if refs:
            sources=[model.evidence[ref].source+' ('+(model.evidence[ref].source_timestamp or 'source timestamp unavailable')+')' if ref in model.evidence else ref+' (saved reference)' for ref in refs]
            ui.label('Supporting context: '+'; '.join(sources)).classes('text-xs text-gray-500 dark:text-gray-400 break-words')
        else: ui.label('AI interpretation; no authenticated source reference supplied.').classes('text-xs text-gray-500 dark:text-gray-400')
    for limitation in section.limitations:
        ui.label(limitation).classes('w-full text-xs text-amber-800 dark:text-amber-200 break-words')
    if section.comparisons:
        title={'income_quality':'Income evidence and limitations','direct_sector':'Research-informed direct plus underlying exposure (not added to baseline)',
               'allocation_economic_exposure':'Proposed classification impact — baseline preserved',
               'projections_milestones':'Research-informed estimates — baseline preserved'}.get(section_name,'Supporting comparison')
        table_renderer(list(section.comparisons),title)
    with ui.expansion('Evidence and independent verification').classes('w-full text-sm'):
        table_renderer([dict(metric=f['metric'],status=f['status'],application=f.get('application_value'),independent=f.get('independently_calculated_value'),difference=f.get('absolute_difference'),tolerance=f.get('tolerance'),explanation=f['explanation']) for f in section.validation])
