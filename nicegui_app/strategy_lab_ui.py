"""Strategy Lab views (v2.3.6; v2.3.8 adds the strategy subset selector, strategy definitions, stress comparison, per-strategy ESPP and diagnostics sections).

``render_lab_views`` draws any lab report read-only (used for a saved assessment and as the body of the Analysis page).
``render_strategy_lab`` adds the editors: the alternative contribution allocation (validated against the saved budget, never written to
Holdings), per-security user assumptions, ESPP options and the manual security-evidence refresh.  Nothing here writes Holdings, saved
contribution instructions or the Investor Profile, and nothing starts an AI request.
"""
from __future__ import annotations

from nicegui import ui

import lab_settings
import lab_snapshot as SNAP
import lab_workspace
import strategy_lab_presentation as P

RICH = 'w-full min-w-0 max-w-full break-words overflow-x-auto [&_table]:text-sm [&_pre]:whitespace-pre-wrap [&_a]:pointer-events-none'
CARD = 'w-full min-w-0 max-w-full'
GRID = 'w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2'
HORIZONS = (1, 3, 5, 10, 15, 20)


def _expansion(title, testid, value=False, memory=None):
    """A Strategy Lab section.  ``memory`` is the per-browser-session dict (``state['expanded']``): the section opens as the owner left it, so the Analysis page rebuild
    that follows a processed market refresh never collapses a section the owner opened (v2.3.8)."""
    if memory is not None:
        value = memory.get(testid, value)
    expansion = ui.expansion(title, value=value).props(f'data-testid={testid} header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0')
    if memory is not None:
        expansion.on_value_change(lambda event, key=testid: memory.__setitem__(key, bool(event.value)))
    return expansion


SELECTION_GRID = 'w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-2'


def render_lab_views(report, state, *, prefix='lab', selection_api=None):
    """Views of a lab report.  ``state`` remembers the controls so a re-render keeps the user's choices.

    One selection (projection method, scenario, distribution treatment) drives every section (v2.3.7).  The main comparison, chart, sector table and
    assumption ledger come from the report's lab for any method and scenario.  Sections that are calculated for ONE selection (stress tests, strategy-gap
    drivers, ESPP comparison, weighting audit, distribution sensitivity, holding reconciliation, interpretation) are recalculated locally by
    ``selection_api['compute']`` when the selection changes; while that runs they are removed and replaced by a notice, so a result is never shown under a
    selection it was not calculated for.  Without an API (a saved assessment) they are shown only for the selection they were calculated for.
    ``selection_api``: dict(commit=async f(selection), compute=async f(selection) -> sections, rebuild=async f(selection)); none makes a network request."""
    import lab_comparison_presentation as CP
    import lab_selection as SEL
    import strategy_lab_report as R
    memory = state.setdefault('expanded', {})
    if not report or report.get('status') != 'Calculated':
        reason = (report or {}).get('reason') or ((report or {}).get('lab') or {}).get('missing_inputs') or 'Required captured values are unavailable; nothing was substituted.'
        ui.label('Strategy Lab unavailable: %s' % (reason if isinstance(reason, str) else ', '.join(reason))).classes('text-sm break-words').props(f'data-testid={prefix}-unavailable')
        return
    ui.label('Hypothetical projections calculated by the application. Not forecasts, not AI output and not advice. Nothing here changes your holdings or saved contributions.').classes('text-sm break-words').props(f'data-testid={prefix}-disclosure')
    with _expansion('Projection methodology, assumptions and limitations', f'{prefix}-methodology', memory=memory):
        ui.markdown(P.methodology_markdown(report)).classes(RICH)
    methods = P.available_methods(report)
    method_options = {m: P.METHOD_LABELS[m] for m in methods}
    sticky = state.setdefault(prefix, {})
    export = state.setdefault(prefix + '_export', SNAP.ExportState()) if selection_api else SNAP.ExportState()    # what this session may export: the completed calculation it displays
    report_sel = P.selection_of(report)
    base_sel = SEL.normalize(report_sel.get('method'), report_sel.get('scenario'), report_sel.get('treatment'))
    method0 = sticky.get('method') if sticky.get('method') in methods else (base_sel['method'] if base_sel['method'] in methods else methods[0])
    names0 = P.scenarios_for(report, method0)
    scenario0 = sticky.get('scenario') if sticky.get('scenario') in names0 else (base_sel['scenario'] if base_sel['scenario'] in names0 else 'Moderate')
    treatment_options = {t: SEL.TREATMENT_LABELS[t] for t in SEL.TREATMENTS}
    cache = sticky.setdefault('selection_cache', {})
    fingerprint = report_sel.get('fingerprint')
    if sticky.get('selection_cache_fingerprint') != fingerprint:
        cache.clear()
        sticky['selection_cache_fingerprint'] = fingerprint
    with ui.element('div').classes(SELECTION_GRID):
        method = ui.select(method_options, value=method0, label='Projection method').classes('w-full [&_.q-field__control]:min-h-11').props(f'data-testid={prefix}-method')
        scenario = ui.select(names0, value=scenario0, label='Scenario').classes('w-full [&_.q-field__control]:min-h-11').props(f'data-testid={prefix}-scenario')
        treatment = ui.select(treatment_options, value=base_sel['treatment'], label='Distribution treatment').classes('w-full [&_.q-field__control]:min-h-11').props(f'data-testid={prefix}-treatment')
        if not selection_api:
            treatment.set_enabled(False)
        metric_options = {k: v[0] for k, v in P.METRICS.items()}
        metric = ui.select(metric_options, value=sticky.get('metric', 'ending_portfolio_value'), label='Chart metric').classes('w-full').props(f'data-testid={prefix}-metric')
        horizons = ui.select({h: f'{h} years' for h in HORIZONS}, value=[h for h in sticky.get('horizons', (5, 10, 20))], multiple=True, label='Horizons').classes('w-full').props(f'use-chips data-testid={prefix}-horizons')
    all_keys = P.strategy_keys(report)
    shown = ui.select({k: '%s - %s' % (k, P.strategy_name(k, report)) for k in all_keys}, value=[k for k in sticky.get('shown', all_keys) if k in all_keys] or all_keys, multiple=True,
                      label='Strategies shown (display only; exports include every strategy)').classes('w-full').props(f'use-chips data-testid={prefix}-strategies-shown')
    shown.set_visibility(len(all_keys) > 1)
    active = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-active-selection role=status')
    notice = ui.label('').classes('text-xs break-words').props(f'data-testid={prefix}-method-note')
    warn_line = ui.label('').classes('text-sm break-words').props(f'data-testid={prefix}-warnings role=status')
    chart = ui.echart({}).classes('w-full min-w-0 h-72').props(f'data-testid={prefix}-chart role=img aria-label="Strategy comparison chart"')
    body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-table')
    with _expansion('Economic sector exposure and asset classification', f'{prefix}-sectors', memory=memory):
        sectors_banner = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-sector-selection')
        sectors = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-sector-table')
    with _expansion('Assumption ledger (every security, with basis, source and freshness)', f'{prefix}-ledger', memory=memory):
        ledger_banner = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-ledger-selection')
        ledger = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-ledger-table')
    with _expansion('Strategies compared (dollars, percent of budget and annual amounts)', f'{prefix}-strategies', memory=memory):
        ui.markdown(CP.strategy_definitions_markdown(report)).classes(RICH).props(f'data-testid={prefix}-strategy-definitions')
    if CP.hypothetical_items(report):
        with _expansion('Hypothetical securities used in the comparison (not holdings)', f'{prefix}-hypothetical', memory=memory):
            ui.markdown(CP.hypothetical_markdown(report)).classes(RICH).props(f'data-testid={prefix}-hypothetical-table')
    first_dependents = ui.column().classes(CARD).props(f'data-testid={prefix}-dependents-1')
    if report.get('evidence_summary'):
        with _expansion('Stored historical evidence (sources, periods, retrieval dates, missing evidence)', f'{prefix}-evidence', memory=memory):
            ui.markdown(P.evidence_summary_markdown(report)).classes(RICH)
    if report.get('weight_sensitivity'):
        with _expansion('Historical-weighting sensitivity (diagnostic: evidence-based method; sensitivity scenarios, not predictions)', f'{prefix}-sensitivity', memory=memory):
            ui.markdown('**Diagnostic comparison.** It always uses the evidence-based method, whichever projection method is selected above.').classes(RICH)
            with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-2'):
                sens_scenario = ui.select(['Conservative', 'Moderate', 'Optimistic'], value=sticky.get('sens_scenario', base_sel['scenario']), label='Scenario').classes('w-full').props(f'data-testid={prefix}-sensitivity-scenario')
                sens_h = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('sens_h', 20), label='Horizon').classes('w-full').props(f'data-testid={prefix}-sensitivity-horizon')
            sens_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-sensitivity-table')

            def sens_refresh(*_):
                sticky.update(sens_scenario=sens_scenario.value, sens_h=sens_h.value)
                sens_body.set_content(P.sensitivity_markdown(report, sens_scenario.value, sens_h.value))
            sens_scenario.on_value_change(sens_refresh)
            sens_h.on_value_change(sens_refresh)
            sens_refresh()
    second_dependents = ui.column().classes(CARD).props(f'data-testid={prefix}-dependents-2')
    with _expansion('Dividend sustainability evidence by security type', f'{prefix}-sustainability', memory=memory):
        ui.markdown(P.sustainability_markdown(report)).classes(RICH)
        if report.get('evidence_matrix'):
            ui.label('Which metrics are actually supported (provenance of each)').classes('text-base font-semibold')
            ui.markdown(P.matrix_markdown(report)).classes(RICH).props(f'data-testid={prefix}-evidence-matrix')
        ui.label('Manual issuer evidence (owner-entered, owner-attested or second-party review recorded; none is independently authenticated)').classes('text-base font-semibold')
        ui.markdown(CP.manual_evidence_markdown(report)).classes(RICH).props(f'data-testid={prefix}-manual-evidence')
    if report.get('limitations'):
        with _expansion('Calculation limitations', f'{prefix}-limitations', memory=memory):
            ui.markdown(P.limitations_markdown(report)).classes(RICH)
    third_dependents = ui.column().classes(CARD).props(f'data-testid={prefix}-dependents-3')

    flow = dict(token=0, applied=None, rendered=None)
    inflight = state.setdefault('inflight', {})

    def selection():
        return SEL.normalize(method.value, scenario.value, treatment.value)

    def section(title, key, testid, default=False):
        opened = sticky.setdefault('open', {})
        expansion = _expansion(title, f'{prefix}-{testid}', value=opened.get(key, default))   # its own memory (``sticky['open']``)
        expansion.on_value_change(lambda e, k=key: opened.__setitem__(k, bool(e.value)))
        return expansion

    def clear_holders(*holders):
        for holder in holders:
            try:
                holder.clear()
            except RuntimeError:                                           # the page was rebuilt while a calculation ran
                return False
        return True

    def render_dependents(view, sel):
        """Rebuild every selection-dependent section from ``view`` (None: not available for this selection)."""
        if view is None:
            export.unavailable(sel, 'the dependent sections were not calculated for the displayed selection')
            flow['rendered'] = None
        else:
            export.ready(view, sel)
            flow['rendered'] = (view, sel)
            view = P.subset_view(view, shown.value)           # display only: the export state above keeps the full calculation
        if not clear_holders(first_dependents, second_dependents, third_dependents):
            return
        if view is None:
            with first_dependents:
                ui.label('The stress tests, strategy-gap drivers, ESPP comparison, weighting audit, distribution sensitivity, holding reconciliation and interpretation were calculated for %s. '
                         'They are not shown for %s because they have not been calculated for it. Open Portfolio Analysis to recalculate locally (no market, SEC or AI request), '
                         'or choose the calculated selection again.' % (SEL.label(base_sel), SEL.label(sel))).classes('text-sm break-words').props(f'data-testid={prefix}-dependents-unavailable role=status')
            return
        line = P.selection_line(view)
        with first_dependents:
            ui.markdown('Calculated for: ' + line).classes(RICH).props(f'data-testid={prefix}-dependents-selection')
            ui.markdown(P.snapshot_line(view)).classes(RICH).props(f'data-testid={prefix}-snapshot')
            if view.get('gap'):
                with section('What drives the difference between strategies', 'gap', 'gap'):
                    ui.markdown(line).classes(RICH).props(f'data-testid={prefix}-gap-selection')
                    gap_h = ui.select({int(h): f'{h} years' for h in view['gap']}, value=sticky.get('gap_h', max(int(h) for h in view['gap'])), label='Horizon').classes('w-full sm:w-64').props(f'data-testid={prefix}-gap-horizon')
                    gap_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-gap-table')

                    def gap_refresh(*_, gap_h=gap_h, gap_body=gap_body):
                        sticky['gap_h'] = gap_h.value
                        gap_body.set_content(P.gap_markdown(view, gap_h.value, banner=False))
                    gap_h.on_value_change(gap_refresh)
                    gap_refresh()
            if view.get('stress'):
                with section('Stress tests (hypothetical; no probabilities)', 'stress', 'stress'):
                    ui.markdown(line).classes(RICH).props(f'data-testid={prefix}-stress-selection')
                    keys = sorted(view['stress'])
                    labels = P.strategy_labels(view)
                    groups = sorted({r['group'] for r in view['stress'][keys[0]]['stresses']})
                    with ui.element('div').classes(GRID):
                        strat = ui.select({k: labels.get(k, k) for k in keys}, value=sticky.get('stress_strategy') if sticky.get('stress_strategy') in keys else keys[0], label='Strategy').classes('w-full').props(f'data-testid={prefix}-stress-strategy')
                        horizon = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('stress_h', 10), label='Horizon').classes('w-full').props(f'data-testid={prefix}-stress-horizon')
                        group = ui.select(groups, value=[g for g in sticky.get('stress_groups', groups) if g in groups] or groups, multiple=True, label='Scenario groups').classes('w-full').props(f'use-chips data-testid={prefix}-stress-groups')
                        which = ui.select({'value': 'Portfolio value', 'income': 'Annual income'}, value=sticky.get('stress_metric', 'value'), label='Chart').classes('w-full').props(f'data-testid={prefix}-stress-metric')
                    stress_chart = ui.echart({}).classes('w-full min-w-0 h-96').props(f'data-testid={prefix}-stress-chart role=img aria-label="Stress test impact chart"')
                    stress_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-stress-table')

                    def stress_refresh(*_):
                        sticky.update(stress_strategy=strat.value, stress_h=horizon.value, stress_groups=list(group.value or []), stress_metric=which.value)
                        chosen = set(group.value or groups)
                        options = P.stress_chart_options(view, strat.value, horizon.value, which.value, chosen)
                        stress_chart.options.clear()
                        if options:
                            stress_chart.options.update(options)
                        stress_chart.update()
                        stress_body.set_content(P.stress_markdown(view, strat.value, horizon.value, chosen, banner=False))
                    for c in (strat, horizon, group, which):
                        c.on_value_change(stress_refresh)
                    stress_refresh()
            if view.get('stress_comparison'):
                with section('Stress comparison across strategies (full rankings; counts are not probabilities)', 'stresscmp', 'stress-comparison'):
                    ui.markdown(line).classes(RICH).props(f'data-testid={prefix}-stress-comparison-selection')
                    hs = CP.stress_comparison_horizons(view)
                    cgroups = sorted({r['group'] for r in view['stress'][sorted(view['stress'])[0]]['stresses']})
                    with ui.element('div').classes(GRID):
                        c_h = ui.select({h: f'{h} years' for h in hs}, value=sticky.get('cmp_h') if sticky.get('cmp_h') in hs else hs[-2 if len(hs) > 1 else 0], label='Horizon').classes('w-full').props(f'data-testid={prefix}-stress-comparison-horizon')
                        c_q = ui.select(CP.RANK_LABELS, value=sticky.get('cmp_q', 'smallest_wealth_reduction'), label='Chart').classes('w-full').props(f'data-testid={prefix}-stress-comparison-question')
                        c_g = ui.select(cgroups, value=[g for g in sticky.get('cmp_groups', cgroups) if g in cgroups] or cgroups, multiple=True, label='Scenario groups').classes('w-full').props(f'use-chips data-testid={prefix}-stress-comparison-groups')
                    cmp_chart = ui.echart({}).classes('w-full min-w-0 h-96').props(f'data-testid={prefix}-stress-comparison-chart role=img aria-label="Stress comparison across strategies"')
                    cmp_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-stress-comparison-table')

                    def cmp_refresh(*_):
                        sticky.update(cmp_h=c_h.value, cmp_q=c_q.value, cmp_groups=list(c_g.value or []))
                        chosen = set(c_g.value or cgroups)
                        options = CP.stress_comparison_options(view, c_h.value, c_q.value, chosen)
                        cmp_chart.options.clear()
                        if options:
                            cmp_chart.options.update(options)
                        cmp_chart.update()
                        cmp_body.set_content(CP.stress_comparison_markdown(view, c_h.value, chosen, banner=False))
                    for c in (c_h, c_q, c_g):
                        c.on_value_change(cmp_refresh)
                    cmp_refresh()
            if view.get('espp'):
                with section('ESPP strategies: retain, sell, partially retain, or stop', 'espp', 'espp'):
                    ui.markdown(line).classes(RICH).props(f'data-testid={prefix}-espp-selection')
                    lens_options = P.espp_lens_options(view)
                    with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-2'):
                        lens = ui.select(lens_options, value=sticky.get('espp_lens') if sticky.get('espp_lens') in lens_options else next(iter(lens_options)), label='Lens').classes('w-full').props(f'data-testid={prefix}-espp-lens')
                        eh = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('espp_h', 10), label='Horizon').classes('w-full').props(f'data-testid={prefix}-espp-horizon')
                    espp_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-espp-table')

                    def espp_refresh(*_):
                        sticky.update(espp_lens=lens.value, espp_h=eh.value)
                        espp_body.set_content(CP.espp_by_strategy_markdown(view, lens.value, eh.value, banner=False))
                    lens.on_value_change(espp_refresh)
                    eh.on_value_change(espp_refresh)
                    espp_refresh()
        with second_dependents:
            if view.get('diagnostics'):
                with section('Distribution-sustainability diagnostics (reasons shown; nothing is capped)', 'diagnostics', 'diagnostics'):
                    ui.markdown(CP.diagnostics_markdown(view)).classes(RICH).props(f'data-testid={prefix}-diagnostics-table')
            if view.get('weighting_audit'):
                with section('Historical weighting audit (diagnostic: evidence-based method; coverage, applied weights, raw and final growth, fixed-50% reconciliation)', 'audit', 'weighting-audit'):
                    ui.markdown(P.weighting_audit_markdown(view)).classes(RICH).props(f'data-testid={prefix}-weighting-audit-table')
            if view.get('distribution_sensitivity'):
                with section('Distribution-sustainability sensitivity (sensitivity scenarios, not predictions)', 'dist', 'distribution-sensitivity'):
                    ui.markdown(line).classes(RICH).props(f'data-testid={prefix}-distribution-selection')
                    dist_h = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('dist_h', 20), label='Horizon').classes('w-full').props(f'data-testid={prefix}-distribution-horizon')
                    dist_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-distribution-table')

                    def dist_refresh(*_):
                        sticky.update(dist_h=dist_h.value)
                        dist_body.set_content(P.distribution_sensitivity_markdown(view, dist_h.value, banner=False))
                    dist_h.on_value_change(dist_refresh)
                    dist_refresh()
            if view.get('holding_reconciliation'):
                with section('Holding-by-holding reconciliation (price, distribution, shares, deposits, reinvestment, yield)', 'recon', 'reconciliation'):
                    ui.markdown(line).classes(RICH).props(f'data-testid={prefix}-reconciliation-selection')
                    with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-2'):
                        rec_method = ui.select({m: P.METHOD_LABELS[m] for m in view['holding_reconciliation']}, value=next(iter(view['holding_reconciliation'])), label='Assumption set (the selected method)').classes('w-full').props(f'data-testid={prefix}-reconciliation-method')
                        rec_strategy = ui.select(P.strategy_labels(view), value=sticky.get('rec_strategy', 'A'), label='Strategy').classes('w-full').props(f'data-testid={prefix}-reconciliation-strategy')
                    rec_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-reconciliation-table')

                    def rec_refresh(*_):
                        sticky.update(rec_strategy=rec_strategy.value)
                        rec_body.set_content(P.holding_reconciliation_markdown(view, rec_method.value, rec_strategy.value, banner=False))
                    rec_method.on_value_change(rec_refresh)
                    rec_strategy.on_value_change(rec_refresh)
                    rec_refresh()
        with third_dependents:
            if view.get('interpretation'):
                with section('Application-generated interpretation', 'interpretation', 'interpretation', default=True):
                    ui.markdown(P.interpretation_markdown(view)).classes(RICH).props(f'data-testid={prefix}-interpretation-text')

    def render_pending(sel):
        export.pending(sel)
        flow['rendered'] = None
        if not clear_holders(first_dependents, second_dependents, third_dependents):
            return
        with first_dependents:
            with ui.row().classes('items-center gap-2').props(f'data-testid={prefix}-dependents-pending role=status'):
                ui.spinner(size='md')
                ui.label('Recalculating the stress tests, strategy-gap drivers, ESPP comparison, distribution sensitivity and reconciliation for %s (local calculation, no market or AI request)...' % SEL.label(sel)).classes('text-sm break-words')

    def refresh_main(sel):
        names = P.scenarios_for(report, sel['method'])
        keep = sel['scenario'] if sel['scenario'] in names else ('Moderate' if 'Moderate' in names else names[0])
        if list(scenario.options) != list(names) or scenario.value != keep:
            scenario.set_options(names, value=keep)
        sel = dict(sel, scenario=keep)
        sticky.update(method=sel['method'], scenario=keep, treatment=sel['treatment'], metric=metric.value, horizons=list(horizons.value or []))
        block = (((report.get('lab') or {}).get('methods') or {}).get(sel['method']) or {})
        notice.set_text(block.get('note') or '')
        banner = P.selection_line(dict(selection=dict(sel)))
        active.set_content('**Active selection.** ' + banner)
        sectors_banner.set_content(banner)
        ledger_banner.set_content(banner)
        vr = P.subset_view(report, shown.value)
        warn_line.set_text(P.warnings_summary(vr, sel['method'], keep))
        options = P.lab_chart_options(vr, sel['method'], keep, metric.value, set(horizons.value or []))
        chart.options.clear()
        if options:
            chart.options.update(options)
        chart.update()
        body.set_content(P.comparison_markdown(vr, sel['method'], keep, set(horizons.value or []) or {5, 10, 20}))
        longest = max(horizons.value or [20])
        sectors.set_content(P.sector_markdown(vr, sel['method'], keep, longest if longest in HORIZONS else 20))
        ledger.set_content(P.assumptions_markdown(report, sel['method'], keep))
        return sel

    async def apply_selection(*_):
        sel = refresh_main(selection())
        key = SEL.key(sel)
        if key == flow['applied']:
            return
        flow['token'] += 1
        mine = flow['token']
        flow['applied'] = key
        export.pending(sel)                                       # until this selection is calculated nothing older is exportable as current
        if sel['treatment'] != base_sel['treatment']:
            if selection_api:                                   # the main comparison itself changes: a full local rebuild with the saved selection
                render_pending(sel)
                await selection_api['rebuild'](sel)
            else:
                render_dependents(None, sel)
            return
        if key == SEL.key(base_sel):
            if selection_api:
                await selection_api['commit'](sel)
            render_dependents(report, sel)
            return
        if key in cache and (cache[key].get('selection') or {}).get('fingerprint') == fingerprint:
            if selection_api:
                await selection_api['commit'](sel)
            render_dependents(cache[key], sel)
            return
        if not selection_api:
            render_dependents(None, sel)
            return
        render_pending(sel)
        await selection_api['commit'](sel)
        import asyncio
        ikey = (fingerprint, key)                                   # a calculation started for other inputs is never reused
        task = inflight.get(ikey)
        if task is None or task.done():
            task = inflight[ikey] = asyncio.ensure_future(selection_api['compute'](sel))      # one calculation per selection, however often it is requested
        try:
            sections = await asyncio.shield(task)
        except Exception as error:                              # noqa: BLE001 - the page must stay usable; nothing stale is shown
            if inflight.get(ikey) is task:
                inflight.pop(ikey, None)
            if mine == flow['token']:
                flow['applied'] = None                          # the same selection can be requested again
                export.failed(sel, type(error).__name__)
                if clear_holders(first_dependents, second_dependents, third_dependents):
                    with first_dependents:
                        ui.label('Could not recalculate the sections for %s (%s). The previous results are not shown because they belong to another selection.' % (SEL.label(sel), type(error).__name__)).classes('text-sm break-words').props(f'data-testid={prefix}-dependents-error role=alert')
                        ui.button('Retry', icon='refresh', on_click=apply_selection).props(f'data-testid={prefix}-dependents-retry').classes('min-h-11')
            return
        if inflight.get(ikey) is task:
            inflight.pop(ikey, None)
        if (sections.get('selection') or {}).get('fingerprint') != fingerprint:
            # Settings, allocations, evidence or holdings changed while this calculated: the result belongs to other inputs.  Never shown; rebuild from the current inputs.
            if mine == flow['token'] and selection_api.get('rebuild'):
                flow['applied'] = key
                await selection_api['rebuild'](sel)
            return
        view = R.merge_selection(report, sections)
        cache[key] = view                                       # valid for these inputs even when a newer selection is already showing
        if mine != flow['token']:
            return                                              # the selection changed again while this was calculating: the newest one is displayed
        render_dependents(view, sel)

    for control in (method, scenario, treatment, metric, horizons):
        control.on_value_change(apply_selection)

    def on_shown(*_):
        sticky['shown'] = list(shown.value or [])
        refresh_main(selection())
        if flow['rendered']:
            render_dependents(*flow['rendered'])
    shown.on_value_change(on_shown)
    sel0 = refresh_main(selection())
    if SEL.key(sel0) == SEL.key(base_sel):
        flow['applied'] = SEL.key(sel0)
        render_dependents(report, sel0)
    else:
        if selection_api:
            render_pending(sel0)
        else:
            render_dependents(None, sel0)
        ui.timer(0.05, apply_selection, once=True)


def render_strategy_lab(container, context, state):
    """Interactive Strategy Lab.  ``context`` supplies callables so this module never imports the page:

    build(settings) -> report (blocking; run in a worker), eligible() -> {ticker: saved biweekly}, budget, evidence_records(),
    refresh_evidence(tickers) -> outcome dict (manual Yahoo retrieval), tickers, notify(message, type)."""
    from nicegui import run
    holder = {}
    memory = state.setdefault('expanded', {})
    settings = lab_workspace.load_settings()
    focus = {'count': 0}
    editors = {'alt': {}, 'user': {}, 'espp': {}}
    extra_dirty = []                                    # dirty checks of the v2.3.8 editors (strategies, hypothetical securities, issuer evidence)

    def is_dirty():
        """True while any editor differs from what is saved (or holds focus): the Analysis rebuild must wait (v2.3.3 interaction guard)."""
        saved_alt = settings.get('user_amounts') or context['eligible']()
        for ticker, field in editors['alt'].items():
            if round(float(field.value or 0), 2) != round(float(saved_alt.get(ticker, 0) or 0), 2):
                return True
        saved_user = settings.get('user_assumptions') or {}
        for ticker, row in editors['user'].items():
            for key, field in row.items():
                stored = saved_user.get(ticker, {}).get(key)
                stored = None if stored is None else (stored if key == 'duration_years' else round(stored * 100, 4))
                current = None if field.value in (None, '') else float(field.value)
                if (current is None) != (stored is None) or (current is not None and abs(current - stored) > 1e-9):
                    return True
        options = settings.get('espp_options') or lab_settings.ESPP_DEFAULTS
        for key, field in editors['espp'].items():
            if float(field.value or 0) != float(options.get(key, 0)):
                return True
        if any(check() for check in extra_dirty):
            return True
        return focus['count'] > 0

    def sync_protection(*_):
        protect = context.get('protect')
        if protect:
            protect(is_dirty())

    def watch(field):
        field.on_value_change(sync_protection)
        field.on('focus', lambda _e: (focus.__setitem__('count', focus['count'] + 1), sync_protection()))
        field.on('blur', lambda _e: (focus.__setitem__('count', max(0, focus['count'] - 1)), sync_protection()))

    async def commit_selection(sel):
        """Remember the owner's selection in the lab settings file (never Holdings or contribution settings), so a reload, a restart and every export use it."""
        nonlocal settings
        try:
            lab_settings.save(dict(lab_settings.load(), method=sel['method'], scenario=sel['scenario'], distribution_treatment=sel['treatment']))
            settings = lab_workspace.load_settings()    # re-read: another session may have saved meanwhile
        except ValueError:
            pass

    async def compute_sections(sel):
        return await run.io_bound(context['build_sections'], settings, sel)

    async def rebuild_selection(sel):
        await commit_selection(sel)
        await recalc()

    selection_api = dict(commit=commit_selection, compute=compute_sections, rebuild=rebuild_selection)

    async def recalc(*_):
        nonlocal settings
        settings = lab_workspace.load_settings()       # another session may have saved strategies, securities or evidence
        sticky_lab = state.setdefault('lab', {})
        export = state.setdefault('lab_export', SNAP.ExportState())
        import lab_selection as SEL
        export.pending(SEL.normalize(sticky_lab.get('method') or settings.get('method'), sticky_lab.get('scenario') or settings.get('scenario'), sticky_lab.get('treatment') or settings.get('distribution_treatment')))
        # v2.3.8 rc2: when this session's last completed calculation used exactly these inputs (lab_calc_cache), show it again at once: no spinner, no recalculation, the original
        # calculated-at time and fingerprint.  Any changed input (a price, a setting, evidence, a new day) misses and calculates exactly as before.
        reused = await run.io_bound(context['peek'], settings) if context.get('peek') else None
        if reused is None:
            holder['body'].clear()
            with holder['body']:
                ui.spinner(size='lg'); ui.label('Calculating projections locally (no AI request, no market request)...').classes('text-sm')
        try:
            report = reused if reused is not None else await run.io_bound(context['build'], settings)
        except Exception as error:                                                  # noqa: BLE001 - the page must stay usable
            export.failed(export.selection or {}, type(error).__name__)
            holder['body'].clear()
            with holder['body']:
                ui.label('Strategy Lab could not be calculated (%s). Existing analysis is unaffected.' % type(error).__name__).props('data-testid=lab-error')
            return
        holder['body'].clear()
        with holder['body']:
            holder['report'] = report
            if hooks.get('report_changed'):
                hooks['report_changed']()
            render_lab_views(report, state, selection_api=selection_api if context.get('build_sections') else None)
        sync_protection()

    with container:
        ui.label('Compare the current saved contributions, the latest saved AI recommendation and your own alternative under consistent, clearly labelled assumptions. Nothing here is saved to Holdings or your contribution instructions.').classes('text-sm break-words')
        with _expansion('Your alternative allocation (strategy C)', 'lab-editor', memory=memory):
            eligible = context['eligible']()
            budget = context['budget']
            ui.label('Biweekly regular budget from your saved profile: ${:,.2f}. Enter dollars per security; the total cannot exceed the budget.'.format(budget or 0)).classes('text-sm break-words')
            inputs = {}
            with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2'):
                alt = settings.get('user_amounts') or {}
                for ticker, saved in sorted(eligible.items()):
                    inputs[ticker] = ui.number(ticker, value=alt.get(ticker, saved), min=0, step=0.01, format='%.2f').classes('w-full').props(f'data-testid=lab-alt-{ticker} dense')
                    editors['alt'][ticker] = inputs[ticker]; watch(inputs[ticker])
            status = ui.label('').classes('text-sm break-words').props('data-testid=lab-alt-status role=status')
            def total():
                return sum(float(i.value or 0) for i in inputs.values())
            def update_status(*_):
                import strategy_lab as L
                check = L.validate_alternative({t: i.value or 0 for t, i in inputs.items()}, budget, set(inputs))
                status.set_text('Allocated ${:,.2f} of ${:,.2f}. {}'.format(check['total'], budget or 0, 'Valid.' if check['ok'] else ' '.join(check['errors'])) if check['ok'] or check['errors'] else '')
                save.set_enabled(check['ok'])
                return check
            async def save_alt():
                nonlocal settings
                check = update_status()
                if not check['ok']:
                    return
                lab_settings.save(dict(lab_settings.load(), user_amounts=check['amounts']))
                settings = lab_workspace.load_settings()
                context['notify']('Alternative saved for comparison only. Holdings and contribution instructions are unchanged.', 'positive')
                await recalc()
            async def reset_alt():
                nonlocal settings
                lab_settings.save(dict(lab_settings.load(), user_amounts=None))
                settings = lab_workspace.load_settings()
                for t, i in inputs.items():
                    i.value = eligible[t]
                context['notify']('Alternative cleared.', 'info')
                await recalc()
            for i in inputs.values():
                i.on_value_change(update_status)
            with ui.element('div').classes('w-full flex flex-wrap gap-2'):
                save = ui.button('Save alternative for comparison', icon='save', on_click=save_alt).props('data-testid=lab-alt-save').classes('min-h-11')
                ui.button('Clear alternative', icon='restart_alt', on_click=reset_alt).props('data-testid=lab-alt-reset flat').classes('min-h-11')
            update_status()
        with _expansion('Security evidence and your own assumptions', 'lab-evidence', memory=memory):
            ui.label('Stored price and distribution history (provider-reported; not verified by the application) adjusts the evidence-based method only when it exists. Refreshing makes a Yahoo Finance request for each holding (manual, never automatic).').classes('text-sm break-words')
            evidence_note = ui.label('').classes('text-sm break-words').props('data-testid=lab-evidence-status')
            def evidence_text():
                records = context['evidence_records']()
                import security_evidence as V
                held = [t for t in context['tickers'] if t in records]
                states = [V.freshness(records[t]) for t in held]
                stamps = sorted(str(records[t].get('retrieved_at'))[:10] for t in held)
                failed = [t for t in held if records[t].get('last_refresh_failure')]
                detail = ''
                if held:
                    detail = ' %d current, %d stale (older than %d days) - retrieved %s%s UTC.%s' % (states.count('current'), states.count('stale') + states.count('unknown'), V.FRESH_DAYS, stamps[0],
                              (' to ' + stamps[-1]) if stamps[-1] != stamps[0] else '', (' Last refresh failed for %s; the earlier evidence and its original date are kept.' % ', '.join(failed)) if failed else '')
                evidence_note.set_text(('Stored evidence for %d of %d securities.%s' % (len(held), len(context['tickers']), detail)) if records else 'No security evidence stored yet. Evidence-based projections equal the uniform projections until you refresh it.')
            evidence_text()
            async def refresh_evidence_click():
                evidence_note.set_text('Retrieving price and distribution history from Yahoo Finance...')
                outcome = await run.io_bound(context['refresh_evidence'], context.get('evidence_tickers') or context['tickers'])
                evidence_text()
                context['notify']('; '.join('%s %s' % (t, o) for t, o in sorted(outcome.items()))[:300], 'info')
                await recalc()
            ui.button('Refresh security evidence', icon='cloud_download', on_click=refresh_evidence_click).props('data-testid=lab-evidence-refresh').classes('min-h-11')
            ui.label('Your assumptions (annual %; leave blank to keep the scenario value). Enter price growth OR total return, not both. Negative values are allowed.').classes('text-sm break-words mt-2')
            fields = {}
            with ui.element('div').classes('w-full grid grid-cols-1 gap-2'):
                for ticker in sorted(context['tickers']):
                    saved = (settings.get('user_assumptions') or {}).get(ticker, {})
                    with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-5 gap-2 items-end'):
                        ui.label(ticker).classes('font-semibold')
                        fields[ticker] = {}
                        for key, label in (('price_growth', 'Price growth %'), ('dividend_growth', 'Distribution growth %'), ('total_return', 'Total return %'), ('duration_years', 'Bond duration (yrs)')):
                            value = saved.get(key)
                            if value is not None and key != 'duration_years':
                                value = round(value * 100, 4)
                            fields[ticker][key] = ui.number(label, value=value, step=0.1).classes('w-full').props(f'data-testid=lab-user-{ticker}-{key} dense')
                            watch(fields[ticker][key])
                    editors['user'][ticker] = fields[ticker]
            assumption_status = ui.label('').classes('text-sm break-words').props('data-testid=lab-user-status role=status')
            async def save_assumptions():
                nonlocal settings
                payload = {}
                for ticker, row in fields.items():
                    entry = {}
                    for key, field in row.items():
                        if field.value in (None, ''):
                            continue
                        entry[key] = float(field.value) if key == 'duration_years' else float(field.value) / 100.0
                    if entry:
                        payload[ticker] = entry
                try:
                    lab_settings.save(dict(lab_settings.load(), user_assumptions=payload))
                    settings = lab_workspace.load_settings()
                except ValueError as error:
                    assumption_status.set_text(str(error)); return
                assumption_status.set_text('Saved %d security assumption set(s) for comparison only.' % len(payload))
                await recalc()
            ui.button('Save my assumptions', icon='save', on_click=save_assumptions).props('data-testid=lab-user-save').classes('min-h-11')
        with _expansion('ESPP scenario options', 'lab-espp-options', memory=memory):
            ui.label('Sale eligibility, holding rules, taxes and costs are NOT assumed: these inputs are explicit scenario values (default 0 for costs and taxes).').classes('text-sm break-words')
            options = settings.get('espp_options') or lab_settings.ESPP_DEFAULTS
            with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-4 gap-2'):
                retain = ui.number('Employer shares retained %', value=options['retain_pct'], min=0, max=100, step=5).classes('w-full').props('data-testid=lab-espp-retain dense')
                hold = ui.number('Months held before any sale', value=options['hold_months'], min=0, max=120, step=1).classes('w-full').props('data-testid=lab-espp-hold dense')
                cost = ui.number('Transaction cost % of sale', value=options['cost_pct'], min=0, max=100, step=0.1).classes('w-full').props('data-testid=lab-espp-cost dense')
                tax = ui.number('Tax % of gain on sale', value=options['tax_pct'], min=0, max=100, step=0.5).classes('w-full').props('data-testid=lab-espp-tax dense')
                for key, field in (('retain_pct', retain), ('hold_months', hold), ('cost_pct', cost), ('tax_pct', tax)):
                    editors['espp'][key] = field; watch(field)
            async def save_espp():
                nonlocal settings
                try:
                    lab_settings.save(dict(lab_settings.load(), espp_options=dict(retain_pct=retain.value or 0, hold_months=hold.value or 0, cost_pct=cost.value or 0, tax_pct=tax.value or 0)))
                    settings = lab_workspace.load_settings()
                except ValueError as error:
                    context['notify'](str(error), 'negative'); return
                await recalc()
            ui.button('Apply ESPP options', icon='tune', on_click=save_espp).props('data-testid=lab-espp-apply').classes('min-h-11')
        hooks = dict(budget=context['budget'], eligible=context['eligible'], report=lambda: holder.get('report'), recalc=recalc, notify=context['notify'], watch=watch, dirty=extra_dirty,
                     tickers=context.get('tickers') or [], retrieve_hypothetical=context.get('retrieve_hypothetical'), sticky=state.setdefault('strategy_manager', {}), expanded=memory)
        import nicegui_app.strategy_manager_ui as MGR
        MGR.render_strategy_manager(hooks)
        if context.get('retrieve_hypothetical'):
            MGR.render_hypothetical_panel(hooks)
        MGR.render_evidence_panel(hooks)
        holder['body'] = ui.column().classes(CARD).props('data-testid=lab-body')
        ui.timer(0.05, recalc, once=True)
