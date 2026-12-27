"""Strategy Lab views (v2.3.6).

``render_lab_views`` draws any lab report read-only (used for a saved assessment and as the body of the Analysis page).
``render_strategy_lab`` adds the editors: the alternative contribution allocation (validated against the saved budget, never written to
Holdings), per-security user assumptions, ESPP options and the manual security-evidence refresh.  Nothing here writes Holdings, saved
contribution instructions or the Investor Profile, and nothing starts an AI request.
"""
from __future__ import annotations

from nicegui import ui

import lab_settings
import strategy_lab_presentation as P

RICH = 'w-full min-w-0 max-w-full break-words overflow-x-auto [&_table]:text-sm [&_pre]:whitespace-pre-wrap [&_a]:pointer-events-none'
CARD = 'w-full min-w-0 max-w-full'
GRID = 'w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2'
HORIZONS = (1, 3, 5, 10, 15, 20)


def _expansion(title, testid, value=False):
    return ui.expansion(title, value=value).props(f'data-testid={testid} header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0')


def render_lab_views(report, state, *, prefix='lab'):
    """Read-only views of a lab report.  ``state`` remembers the controls so a re-render keeps the user's choices."""
    if not report or report.get('status') != 'Calculated':
        reason = (report or {}).get('reason') or ((report or {}).get('lab') or {}).get('missing_inputs') or 'Required captured values are unavailable; nothing was substituted.'
        ui.label('Strategy Lab unavailable: %s' % (reason if isinstance(reason, str) else ', '.join(reason))).classes('text-sm break-words').props(f'data-testid={prefix}-unavailable')
        return
    ui.label('Hypothetical projections calculated by the application. Not forecasts, not AI output and not advice. Nothing here changes your holdings or saved contributions.').classes('text-sm break-words').props(f'data-testid={prefix}-disclosure')
    with _expansion('Projection methodology, assumptions and limitations', f'{prefix}-methodology'):
        ui.markdown(P.methodology_markdown(report)).classes(RICH)
    methods = P.available_methods(report)
    method_options = {m: P.METHOD_LABELS[m] for m in methods}
    sticky = state.setdefault(prefix, {})
    method0 = sticky.get('method') if sticky.get('method') in methods else methods[0]
    with ui.element('div').classes(GRID):
        method = ui.select(method_options, value=method0, label='Projection method').classes('w-full').props(f'data-testid={prefix}-method')
        scenario = ui.select(P.scenarios_for(report, method0), value=sticky.get('scenario') if sticky.get('scenario') in P.scenarios_for(report, method0) else 'Moderate', label='Scenario').classes('w-full').props(f'data-testid={prefix}-scenario')
        metric_options = {k: v[0] for k, v in P.METRICS.items()}
        metric = ui.select(metric_options, value=sticky.get('metric', 'ending_portfolio_value'), label='Chart metric').classes('w-full').props(f'data-testid={prefix}-metric')
        horizons = ui.select({h: f'{h} years' for h in HORIZONS}, value=[h for h in sticky.get('horizons', (5, 10, 20))], multiple=True, label='Horizons').classes('w-full').props(f'use-chips data-testid={prefix}-horizons')
    notice = ui.label('').classes('text-xs break-words').props(f'data-testid={prefix}-method-note')
    chart = ui.echart({}).classes('w-full min-w-0 h-72').props(f'data-testid={prefix}-chart role=img aria-label="Strategy comparison chart"')
    body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-table')
    with _expansion('Economic sector exposure and asset classification', f'{prefix}-sectors'):
        sectors = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-sector-table')
    with _expansion('Assumption ledger (every security, with basis, source and freshness)', f'{prefix}-ledger'):
        ledger = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-ledger-table')

    def refresh(*_):
        chosen = method.value if method.value in methods else methods[0]
        names = P.scenarios_for(report, chosen)
        scenario.set_options(names, value=scenario.value if scenario.value in names else ('Moderate' if 'Moderate' in names else names[0]))
        sticky.update(method=chosen, scenario=scenario.value, metric=metric.value, horizons=list(horizons.value or []))
        block = (((report.get('lab') or {}).get('methods') or {}).get(chosen) or {})
        notice.set_text(block.get('note') or '')
        options = P.lab_chart_options(report, chosen, scenario.value, metric.value, set(horizons.value or []))
        chart.options.clear()
        if options:
            chart.options.update(options)
        chart.update()
        body.set_content(P.comparison_markdown(report, chosen, scenario.value, set(horizons.value or []) or {5, 10, 20}))
        longest = max(horizons.value or [20])
        sectors.set_content(P.sector_markdown(report, chosen, scenario.value, longest if longest in HORIZONS else 20))
        ledger.set_content(P.assumptions_markdown(report, chosen, scenario.value) if chosen != 'uniform' else 'Uniform method: every security receives the scenario values (%s).' % scenario.value)
    for control in (method, scenario, metric, horizons):
        control.on_value_change(refresh)
    refresh()

    if report.get('gap'):
        with _expansion('What drives the difference between strategies', f'{prefix}-gap'):
            gap_h = ui.select({int(h): f'{h} years' for h in report['gap']}, value=sticky.get('gap_h', max(int(h) for h in report['gap'])), label='Horizon').classes('w-full sm:w-64').props(f'data-testid={prefix}-gap-horizon')
            gap_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-gap-table')
            def gap_refresh(*_):
                sticky['gap_h'] = gap_h.value
                gap_body.set_content(P.gap_markdown(report, gap_h.value))
            gap_h.on_value_change(gap_refresh); gap_refresh()
    if report.get('stress'):
        with _expansion('Stress tests (hypothetical; no probabilities)', f'{prefix}-stress'):
            keys = sorted(report['stress'])
            labels = P.strategy_labels(report)
            groups = sorted({r['group'] for r in report['stress'][keys[0]]['stresses']})
            with ui.element('div').classes(GRID):
                strat = ui.select({k: labels.get(k, k) for k in keys}, value=sticky.get('stress_strategy', keys[0]), label='Strategy').classes('w-full').props(f'data-testid={prefix}-stress-strategy')
                horizon = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('stress_h', 10), label='Horizon').classes('w-full').props(f'data-testid={prefix}-stress-horizon')
                group = ui.select(groups, value=sticky.get('stress_groups', groups), multiple=True, label='Scenario groups').classes('w-full').props(f'use-chips data-testid={prefix}-stress-groups')
                which = ui.select({'value': 'Portfolio value', 'income': 'Annual income'}, value=sticky.get('stress_metric', 'value'), label='Chart').classes('w-full').props(f'data-testid={prefix}-stress-metric')
            stress_chart = ui.echart({}).classes('w-full min-w-0 h-96').props(f'data-testid={prefix}-stress-chart role=img aria-label="Stress test impact chart"')
            stress_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-stress-table')
            def stress_refresh(*_):
                sticky.update(stress_strategy=strat.value, stress_h=horizon.value, stress_groups=list(group.value or []), stress_metric=which.value)
                chosen = set(group.value or groups)
                options = P.stress_chart_options(report, strat.value, horizon.value, which.value, chosen)
                stress_chart.options.clear()
                if options:
                    stress_chart.options.update(options)
                stress_chart.update()
                stress_body.set_content(P.stress_markdown(report, strat.value, horizon.value, chosen))
            for c in (strat, horizon, group, which):
                c.on_value_change(stress_refresh)
            stress_refresh()
    if report.get('espp'):
        with _expansion('ESPP strategies: retain, sell, partially retain, or stop', f'{prefix}-espp'):
            with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-2'):
                lens = ui.select({'uniform': 'Uniform assumptions', 'equal_total_return': 'Equal-total-return diagnostic'}, value=sticky.get('espp_lens', 'uniform'), label='Lens').classes('w-full').props(f'data-testid={prefix}-espp-lens')
                eh = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('espp_h', 10), label='Horizon').classes('w-full').props(f'data-testid={prefix}-espp-horizon')
            espp_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-espp-table')
            def espp_refresh(*_):
                sticky.update(espp_lens=lens.value, espp_h=eh.value)
                espp_body.set_content(P.espp_markdown(report, lens.value, eh.value))
            lens.on_value_change(espp_refresh); eh.on_value_change(espp_refresh); espp_refresh()
    if report.get('evidence_summary'):
        with _expansion('Stored historical evidence (sources, periods, retrieval dates, missing evidence)', f'{prefix}-evidence'):
            ui.markdown(P.evidence_summary_markdown(report)).classes(RICH)
    if report.get('weight_sensitivity'):
        with _expansion('Historical-weighting sensitivity (0% to 100%; sensitivity scenarios, not predictions)', f'{prefix}-sensitivity'):
            with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-2'):
                sens_scenario = ui.select(['Conservative', 'Moderate', 'Optimistic'], value=sticky.get('sens_scenario', 'Moderate'), label='Scenario').classes('w-full').props(f'data-testid={prefix}-sensitivity-scenario')
                sens_h = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('sens_h', 20), label='Horizon').classes('w-full').props(f'data-testid={prefix}-sensitivity-horizon')
            sens_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-sensitivity-table')
            def sens_refresh(*_):
                sticky.update(sens_scenario=sens_scenario.value, sens_h=sens_h.value)
                sens_body.set_content(P.sensitivity_markdown(report, sens_scenario.value, sens_h.value))
            sens_scenario.on_value_change(sens_refresh); sens_h.on_value_change(sens_refresh); sens_refresh()
    if report.get('weighting_audit'):
        with _expansion('Historical weighting audit (coverage, applied weights, raw and final growth, fixed-50% reconciliation)', f'{prefix}-weighting-audit'):
            ui.markdown(P.weighting_audit_markdown(report)).classes(RICH).props(f'data-testid={prefix}-weighting-audit-table')
    if report.get('distribution_sensitivity'):
        with _expansion('Distribution-sustainability sensitivity (sensitivity scenarios, not predictions)', f'{prefix}-distribution-sensitivity'):
            dist_h = ui.select({5: '5 years', 10: '10 years', 20: '20 years'}, value=sticky.get('dist_h', 20), label='Horizon').classes('w-full').props(f'data-testid={prefix}-distribution-horizon')
            dist_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-distribution-table')
            def dist_refresh(*_):
                sticky.update(dist_h=dist_h.value)
                dist_body.set_content(P.distribution_sensitivity_markdown(report, dist_h.value))
            dist_h.on_value_change(dist_refresh); dist_refresh()
    if report.get('holding_reconciliation'):
        with _expansion('Holding-by-holding reconciliation (price, distribution, shares, deposits, reinvestment, yield)', f'{prefix}-reconciliation'):
            with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 gap-2'):
                rec_method = ui.select({m: P.METHOD_LABELS[m] for m in report['holding_reconciliation']}, value=sticky.get('rec_method') if sticky.get('rec_method') in report['holding_reconciliation'] else next(iter(report['holding_reconciliation'])), label='Assumption set').classes('w-full').props(f'data-testid={prefix}-reconciliation-method')
                rec_strategy = ui.select(P.strategy_labels(report), value=sticky.get('rec_strategy', 'A'), label='Strategy').classes('w-full').props(f'data-testid={prefix}-reconciliation-strategy')
            rec_body = ui.markdown('').classes(RICH).props(f'data-testid={prefix}-reconciliation-table')
            def rec_refresh(*_):
                sticky.update(rec_method=rec_method.value, rec_strategy=rec_strategy.value)
                rec_body.set_content(P.holding_reconciliation_markdown(report, rec_method.value, rec_strategy.value))
            rec_method.on_value_change(rec_refresh); rec_strategy.on_value_change(rec_refresh); rec_refresh()
    with _expansion('Dividend sustainability evidence by security type', f'{prefix}-sustainability'):
        ui.markdown(P.sustainability_markdown(report)).classes(RICH)
        if report.get('evidence_matrix'):
            ui.label('Which metrics are actually supported (provenance of each)').classes('text-base font-semibold')
            ui.markdown(P.matrix_markdown(report)).classes(RICH).props(f'data-testid={prefix}-evidence-matrix')
    if report.get('limitations'):
        with _expansion('Calculation limitations', f'{prefix}-limitations'):
            ui.markdown(P.limitations_markdown(report)).classes(RICH)
    if report.get('interpretation'):
        with _expansion('Application-generated interpretation', f'{prefix}-interpretation', value=True):
            ui.markdown(P.interpretation_markdown(report)).classes(RICH)


def render_strategy_lab(container, context, state):
    """Interactive Strategy Lab.  ``context`` supplies callables so this module never imports the page:

    build(settings) -> report (blocking; run in a worker), eligible() -> {ticker: saved biweekly}, budget, evidence_records(),
    refresh_evidence(tickers) -> outcome dict (manual Yahoo retrieval), tickers, notify(message, type)."""
    from nicegui import run
    holder = {}
    settings = lab_settings.load()
    focus = {'count': 0}
    editors = {'alt': {}, 'user': {}, 'espp': {}}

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
        return focus['count'] > 0

    def sync_protection(*_):
        protect = context.get('protect')
        if protect:
            protect(is_dirty())

    def watch(field):
        field.on_value_change(sync_protection)
        field.on('focus', lambda _e: (focus.__setitem__('count', focus['count'] + 1), sync_protection()))
        field.on('blur', lambda _e: (focus.__setitem__('count', max(0, focus['count'] - 1)), sync_protection()))

    async def recalc(*_):
        holder['body'].clear()
        with holder['body']:
            ui.spinner(size='lg'); ui.label('Calculating projections locally (no AI request, no market request)...').classes('text-sm')
        try:
            report = await run.io_bound(context['build'], settings)
        except Exception as error:                                                  # noqa: BLE001 - the page must stay usable
            holder['body'].clear()
            with holder['body']:
                ui.label('Strategy Lab could not be calculated (%s). Existing analysis is unaffected.' % type(error).__name__).props('data-testid=lab-error')
            return
        holder['body'].clear()
        with holder['body']:
            render_lab_views(report, state)
        sync_protection()

    with container:
        ui.label('Compare the current saved contributions, the latest saved AI recommendation and your own alternative under consistent, clearly labelled assumptions. Nothing here is saved to Holdings or your contribution instructions.').classes('text-sm break-words')
        with _expansion('Your alternative allocation (strategy C)', 'lab-editor'):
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
                settings = lab_settings.save(dict(settings, user_amounts=check['amounts']))
                context['notify']('Alternative saved for comparison only. Holdings and contribution instructions are unchanged.', 'positive')
                await recalc()
            async def reset_alt():
                nonlocal settings
                settings = lab_settings.save(dict(settings, user_amounts=None))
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
        with _expansion('Security evidence and your own assumptions', 'lab-evidence'):
            ui.label('Verified price and distribution history adjusts the evidence-based method only when it exists. Refreshing makes a Yahoo Finance request for each holding (manual, never automatic).').classes('text-sm break-words')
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
                    settings = lab_settings.save(dict(settings, user_assumptions=payload))
                except ValueError as error:
                    assumption_status.set_text(str(error)); return
                assumption_status.set_text('Saved %d security assumption set(s) for comparison only.' % len(payload))
                await recalc()
            ui.button('Save my assumptions', icon='save', on_click=save_assumptions).props('data-testid=lab-user-save').classes('min-h-11')
        with _expansion('ESPP scenario options', 'lab-espp-options'):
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
                    settings = lab_settings.save(dict(settings, espp_options=dict(retain_pct=retain.value or 0, hold_months=hold.value or 0, cost_pct=cost.value or 0, tax_pct=tax.value or 0)))
                except ValueError as error:
                    context['notify'](str(error), 'negative'); return
                await recalc()
            ui.button('Apply ESPP options', icon='tune', on_click=save_espp).props('data-testid=lab-espp-apply').classes('min-h-11')
        holder['body'] = ui.column().classes(CARD).props('data-testid=lab-body')
        ui.timer(0.05, recalc, once=True)
