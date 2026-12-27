"""Progressive presentation of a previously validated, immutable assessment."""
from nicegui import ui
from portfolio_ai_presentation import (TITLES, SECTIONS, text, formatted, table, holding_rows,
    section_markdown, chart_options, detail_markdown, readable_label, eastern_timestamp, duration_text)

RICH='w-full min-w-0 max-w-full break-words overflow-x-auto [&_table]:text-sm [&_pre]:whitespace-pre-wrap [&_a]:pointer-events-none'
GROUP_LABELS={'IMMEDIATE':'Immediate considerations','NEXT_30_DAYS':'Next 30 days','NEXT_90_DAYS':'Next 90 days','NEXT_12_MONTHS':'Next 12 months','LONG_TERM':'Long-term strategy'}


NOTICE_COLORS={'current':('border-emerald-600','text-emerald-800 dark:text-emerald-300'),'historical':('border-amber-600','text-amber-800 dark:text-amber-300'),
               'proposed':('border-gray-500','text-gray-800 dark:text-gray-200'),'rejected':('border-red-600','text-red-800 dark:text-red-300')}


def render_reviewed_notice(model):
    """A concise always-visible notice; hashes, correction detail, rejection history and technical provenance sit in an expandable panel.
    Plain labels, not Markdown: evidence identifiers and field names contain underscores that Markdown would turn into emphasis."""
    notice=model['reviewed_notice']
    border,color=NOTICE_COLORS.get(notice['state'],NOTICE_COLORS['proposed'])
    with ui.card().classes('w-full min-w-0 gap-1 border-l-4 '+border).props('data-testid=reviewed-derivative-banner'):
        with ui.row().classes('w-full items-center gap-2 flex-wrap'):
            ui.label(notice['headline']).classes('font-semibold break-words min-w-0 '+color)
            ui.badge(notice['status']).props('data-testid=reviewed-status')
        ui.label(notice['body']).classes('text-sm break-words w-full min-w-0')
        if notice['status_detail']: ui.label(notice['status_detail']).classes('text-sm break-words w-full min-w-0')
        with ui.expansion('Review details and technical provenance',value=False).props('data-testid=reviewed-derivative-details header-class="text-sm"').classes('w-full min-w-0'):
            for title,rows in model['reviewed_sections']:
                if not rows: continue
                ui.label(title).classes('text-sm font-semibold mt-2')
                for row in rows: ui.label(row).classes('text-xs break-all w-full min-w-0')


def render_assessment(model,state=None):
    """No DB, network, response parsing or financial calculation in interactions."""
    state=state if state is not None else {}
    if not model.get('enhanced'):
        if model.get('validation_findings'):
            ui.label('Financial or structural validation failed — assessment withheld').classes('font-semibold text-red-700')
            ui.markdown(table(model['validation_findings'])).classes(RICH)
        ui.label('Historical assessment — enhanced sections unavailable').classes('font-semibold')
        ui.markdown(model.get('legacy') or 'Not yet analyzed. Run AI manually to create an assessment.').classes(RICH)
        return
    currency=model['currency'];meta=model['metadata'];result=model['assessment']
    if model.get('reviewed_derivative'): render_reviewed_notice(model)
    if model.get('validation_findings'):
        with ui.expansion('Presentation and analytical-quality warnings — financial validation passed').classes('w-full'):
            ui.markdown(table(model['validation_findings'])).classes(RICH)
    with ui.card().classes('w-full min-w-0 gap-2'):
        ui.label('Assessment overview').classes('text-lg font-semibold')
        reviewed=bool(model.get('reviewed_derivative'))
        ui.label(('Captured assessment values · reviewed and published ' if reviewed else 'Captured assessment values · ')+eastern_timestamp(model.get('generated_at'),'timestamp unavailable')).classes('text-sm break-words')
        ui.label('Snapshot: '+eastern_timestamp(model.get('snapshot_at'))).classes('text-sm break-words')
        ui.label('Provider: '+str(meta.get('provider','Unavailable'))+' · Model: '+str(meta.get('model','Unavailable'))).classes('text-sm break-all')
        ui.label(f"Holding coverage: {len(model['holdings'])}/{result['coverage']['expected_holding_count']} · Sections: {len(result['sections'])}/15").classes('text-sm break-words')
        ui.label('Mathematical validation').classes('text-sm')
        ui.markdown(table([(meta.get('validation') or {}).get('summary',{})])).classes(RICH)
        ui.label('Data quality: '+result['sections']['data_quality_limitations']['status']+' · AI interpretations do not verify financial facts.').classes('text-sm')
        duration=duration_text(meta.get('request_duration_seconds'))
        credits='Actual credits: '+str(model['diagnostics'].get('actual_provider_credits') if model['diagnostics'].get('actual_provider_credits') is not None else 'Unavailable')
        ui.label((('Duration: '+duration+' · ') if duration else '')+credits).classes('text-sm')
        summary=model['summary']
        metrics=[('Portfolio value',summary.get('portfolio_value'),'portfolio_value'),('Annual dividend income',summary.get('annual_income'),'annual_income'),
            ('Monthly dividend income',summary.get('monthly_income'),'monthly_income'),('Portfolio yield',summary.get('weighted_yield_pct'),'yield_pct'),
            ('Official Health score',model['health'].get('health_score'),'score')]
        largest=max(model['holdings'],key=lambda r:r.get('allocation_pct') if r.get('allocation_pct') is not None else -1,default={})
        metrics.append(('Largest recorded holding',str(largest.get('ticker','Unavailable'))+' · '+formatted(largest.get('allocation_pct'),'allocation_pct',currency),'label'))
        with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3'):
            for label,value,field in metrics:
                with ui.column().classes('min-w-0 gap-0 rounded border border-gray-200 dark:border-gray-700 p-2'):
                    ui.label(label).classes('text-xs text-gray-500 dark:text-gray-400')
                    ui.label(formatted(value,field,currency)).classes('font-semibold break-words')
        next_rows=[r for r in model['milestones'] if r.get('estimated_years') is not None and r['estimated_years']>0]
        next_row=min(next_rows,key=lambda r:r['estimated_years'],default={})
        scenario_label=str(next_row.get('id','unavailable:Unavailable')).split(':')[1]
        ui.label('Next modeled compounded milestone: '+formatted(next_row.get('target_monthly_income'),'monthly_income',currency)+' monthly · '+str(next_row.get('estimated_date') or 'Date unavailable')+' · '+scenario_label+' scenario').classes('text-sm break-words')
    first=next((a for a in result['actions'] if a['id']==result['first_action_id']),None)
    if first:
        with ui.card().classes('w-full min-w-0 border-l-4 border-amber-500'):
            ui.label('First consideration · '+first['priority']).classes('font-semibold')
            ui.label(__import__('html').unescape(first['consideration'])).classes('break-words')
    expansions={}
    with ui.row().classes('w-full items-center gap-2 flex-wrap'):
        def set_all(opened):
            for key,expansion in expansions.items():
                state[key]=opened;expansion.set_value(opened)
        ui.button('Expand All',on_click=lambda:set_all(True)).props('outline').classes('min-h-11')
        ui.button('Collapse All',on_click=lambda:set_all(False)).props('outline').classes('min-h-11')
        def jump(e):
            key=e.value
            if key in expansions:
                expansions[key].set_value(True);state[key]=True
                # The ID is application-owned; model data never enters script.
                ui.run_javascript(f'document.getElementById("c{expansions[key].id}").scrollIntoView({{behavior:"smooth",block:"start"}})')
        ui.select(TITLES,label='Jump to section',on_change=jump).classes('w-full sm:w-80 min-w-0')
    for key in SECTIONS:
        section=result['sections'][key]
        expanded=state.get(key,key=='executive_summary')
        expansion=ui.expansion(TITLES[key]+' · '+section['status'],value=expanded).props('header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0 border rounded scroll-mt-4')
        expansions[key]=expansion
        with expansion:
            body=ui.column().classes('w-full min-w-0')
        loaded={'value':False}
        def populate(key=key,body=body,loaded=loaded):
            if loaded['value']: return
            loaded['value']=True
            with body: render_section(model,key,state)
        def toggle(e,key=key,populate=populate):
            state[key]=bool(e.value)
            if e.value: populate()
        expansion.on_value_change(toggle)
        if expanded: populate()
    with ui.expansion('Technical diagnostics',value=False).props('header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0'):
        ui.label('Counts and timings only; token estimates do not represent credits.').classes('text-sm')
        ui.markdown(table([model['diagnostics']])).classes(RICH)
    with ui.expansion('Existing Analysis, Insights and Health verification',value=False).props('header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0'):
        ui.markdown(model.get('verification_markdown') or 'No additional verified tab findings supplied.').classes(RICH)


def render_section(model,key,state):
    section=model['sections'][key]
    if key=='individual_holdings':
        ui.label(__import__('html').unescape(section['summary'])).classes('break-words')
        render_holdings(model,state)
        return
    # All section content is prevalidated; this renderer also disables HTML/links.
    ui.markdown(section_markdown({**model,'interactive_strategy':True},key)).classes(RICH)
    if key=='contribution_optimization' and (model['display'].get('strategy') or {}).get('projection'): render_strategy_projection(model,state)
    if key in ('contribution_optimization','long_term_projections'):
        lab=(model['display'].get('strategy') or {}).get('lab')
        if lab and lab.get('status')=='Calculated':
            from nicegui_app.strategy_lab_ui import render_lab_views
            with ui.expansion('Strategy Lab: application-calculated after this AI response (hypothetical)',value=False).props(f'data-testid=ai-lab-{key} header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0'):
                render_lab_views(lab,state,prefix=f'ailab-{key}')
    if key=='long_term_projections' and model['display'].get('financial_calculations'): render_projection_ledger(model,state)
    if key=='executive_summary':
        with ui.row().classes('w-full flex-wrap gap-2'):
            for label,source in [('Opportunities','investment_opportunities'),('Recommended next steps','prioritized_action_plan')]:
                with ui.column().classes('w-full sm:flex-1 min-w-0'):
                    ui.label(label).classes('font-semibold')
                    ui.label(__import__('html').unescape(model['sections'][source]['summary'])).classes('break-words')
    if key in ('stress_testing','long_term_projections','dividend_sustainability'):
        rows=model['stress'] if key=='stress_testing' else model['projections'] if key=='long_term_projections' else model['holdings']
        field='value_change' if key=='stress_testing' else 'ending_portfolio_value' if key=='long_term_projections' else 'annual_income'
        if rows:
            if key=='long_term_projections':
                scenarios=sorted({r['id'].split(':')[1] for r in rows})
                fields=[k for k,v in rows[0].items() if type(v) in (int,float) and k!='years']
                with ui.row().classes('w-full flex-wrap'):
                    scenario=ui.select(scenarios,value=state.get('scenario',scenarios[0]),label='Projection scenario').classes('w-full sm:w-64')
                    metric=ui.select({f:readable_label(f) for f in fields},value=state.get('metric',field),label='Projection metric').classes('w-full sm:w-80')
                chart=ui.echart({}).classes('w-full min-w-0 h-72')
                def update():
                    state['scenario']=scenario.value;state['metric']=metric.value
                    chart.options.clear()
                    chart.options.update(chart_options([r for r in rows if r['id'].split(':')[1]==scenario.value],metric.value))
                    chart.update()
                scenario.on_value_change(lambda _:update());metric.on_value_change(lambda _:update());update()
            else: ui.echart(chart_options(rows,field)).classes('w-full min-w-0 h-72')
    details=model['display'].get('financial_calculations') or {}
    if key=='stress_testing':
        for name,row in (details.get('stress_testing') or {}).items():
            with ui.expansion(readable_label('stress:'+name)+' · methodology and holding impacts').props('header-class="text-gray-900 dark:text-gray-100"').classes('w-full min-w-0'):
                ui.markdown(detail_markdown(row,model['currency'])).classes(RICH)
    if key=='snowball_milestones':
        for row in model['milestones']:
            if row.get('completion_pct') is not None:
                ui.label(formatted(row.get('target_monthly_income'),'monthly_income',model['currency'])+' monthly · '+str(row['id']).split(':')[1]+' · '+str(row['status'])+' · '+formatted(row['completion_pct'],'completion_pct')+' complete').classes('text-sm break-words')
                # The bar's own numeric label printed the raw fraction (for example 0.7815343546833333); the formatted percentage above replaces it.
                ui.linear_progress(value=max(0,min(1,row['completion_pct']/100)),show_value=False).classes('w-full').props('aria-label="Compounded milestone progress"')


def render_strategy_projection(model,state):
    """Current versus recommended strategy: selectable scenario, metric and horizons, one chart and one table family."""
    from portfolio_strategy_presentation import (METRIC_LABELS,comparison_chart_options,selected_projection_markdown,strategy_scenarios,PROJECTION_HEADERS)
    strategy=model['display']['strategy']
    scenarios=strategy_scenarios(strategy)
    if not scenarios:
        ui.markdown(__import__('portfolio_strategy_presentation').projection_markdown(strategy)).classes(RICH)
        return
    horizons=list(strategy['projection']['horizons'])
    ui.label('Current versus recommended strategy projections').classes('text-lg font-semibold mt-2')
    ui.label('Deterministic hypotheticals with identical horizons and assumptions for both strategies; not forecasts or guarantees. A higher yield is not assumed to be better.').classes('text-sm break-words')
    for note in strategy['projection'].get('notes',[])[:1]: ui.label(note).classes('text-xs break-words')
    with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-3 gap-2'):
        scenario=ui.select(scenarios,value=state.get('strategy_scenario',scenarios[0]) if state.get('strategy_scenario') in scenarios else scenarios[0],label='Strategy scenario').classes('w-full').props('data-testid=strategy-scenario')
        metric=ui.select({k:v for k,v in METRIC_LABELS.items()},value=state.get('strategy_metric','ending_portfolio_value'),label='Chart metric').classes('w-full').props('data-testid=strategy-metric')
        chosen=ui.select({h:f'{h} years' for h in horizons},value=[h for h in state.get('strategy_horizons',horizons) if h in horizons] or horizons,multiple=True,label='Horizons').classes('w-full').props('use-chips data-testid=strategy-horizons')
    chart=ui.echart({}).classes('w-full min-w-0 h-72').props('data-testid=strategy-chart')
    body=ui.markdown('').classes(RICH).props('data-testid=strategy-table')
    def update():
        state['strategy_scenario']=scenario.value;state['strategy_metric']=metric.value;state['strategy_horizons']=list(chosen.value or [])
        options=comparison_chart_options(strategy,scenario.value,metric.value,set(chosen.value or []))
        chart.options.clear()
        if options: chart.options.update(options)
        chart.update()
        body.set_content(selected_projection_markdown(strategy,scenario.value,set(chosen.value or [])))
    for control in (scenario,metric,chosen): control.on_value_change(lambda _:update())
    update()


def render_projection_ledger(model,state):
    """Complete long-term projection ledger: choose the scenario, horizons and the calculation-variant horizon."""
    from portfolio_strategy_presentation import ledger_selection_markdown
    package=model['display']['financial_calculations']
    scenarios=list((package.get('long_term_projections') or {}).get('scenarios') or {})
    if not scenarios: return
    horizons=list((package['long_term_projections'].get('horizons')) or [1,3,5,10,15,20])
    ui.label('Complete projection ledger').classes('text-lg font-semibold mt-2')
    with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-3 gap-2'):
        scenario=ui.select(scenarios,value=state.get('ledger_scenario') if state.get('ledger_scenario') in scenarios else scenarios[0],label='Ledger scenario').classes('w-full').props('data-testid=ledger-scenario')
        chosen=ui.select({h:f'{h} years' for h in horizons},value=[h for h in state.get('ledger_horizons',horizons) if h in horizons] or horizons,multiple=True,label='Horizons').classes('w-full').props('use-chips data-testid=ledger-horizons')
        variant=ui.select({h:f'{h} years' for h in horizons},value=state.get('ledger_variant',10) if state.get('ledger_variant',10) in horizons else horizons[0],label='Calculation variants at').classes('w-full').props('data-testid=ledger-variant')
    body=ui.markdown('').classes(RICH).props('data-testid=ledger-table')
    def update():
        state['ledger_scenario']=scenario.value;state['ledger_horizons']=list(chosen.value or []);state['ledger_variant']=variant.value
        body.set_content(ledger_selection_markdown(package,scenario.value,set(chosen.value or []),variant.value))
    for control in (scenario,chosen,variant): control.on_value_change(lambda _:update())
    update()


def render_holdings(model,state):
    filters=state.setdefault('holding_filters',{})
    controls={}
    with ui.element('div').classes('w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2'):
        controls['ticker']=ui.input('Filter ticker',value=filters.get('ticker','')).classes('w-full')
        for field,label in [('asset_class','Asset class'),('action','AI suggested action'),('confidence','Confidence'),('availability','Data availability')]:
            options=['All']+sorted({str(r[field]) for r in model['holdings']})
            controls[field]=ui.select(options,value=filters.get(field) if filters.get(field) in options else 'All',label=label).classes('w-full')
        sort_fields=['ticker','name','asset_class','allocation_pct','market_value','annual_income','yield_pct','action','confidence','availability']
        sorting=ui.select({f:readable_label(f) for f in sort_fields},value=state.get('holding_sort','ticker'),label='Sort holdings').classes('w-full')
        descending=ui.switch('Descending',value=state.get('holding_descending',False))
    ui.label('Suggested actions are AI interpretations. Data availability is separate from confidence. Recorded-position quantities retain captured scope.').classes('text-sm break-words')
    fields=['ticker','name','asset_class','allocation_pct','market_value','annual_income','yield_pct','action','confidence','availability']
    columns=[dict(name=k,label=readable_label(k),field=k,sortable=True,align='left') for k in fields]
    with ui.element('div').classes('w-full min-w-0 overflow-x-auto'):
        grid=ui.table(columns=columns,rows=[],row_key='ticker',pagination=10).classes('w-full min-w-0').props('flat dense wrap-cells')
        for field in ('allocation_pct','yield_pct','market_value','annual_income'):
            grid.add_slot('body-cell-'+field,'<q-td :props="props"><span v-text="props.row.'+field+'_display"></span></q-td>')
        grid.add_slot('body-cell-action', '''<q-td :props="props"><q-badge :color="({ACCUMULATE:'green-9',HOLD:'blue-9',MONITOR:'orange-9',REDUCE:'red-9',CONSIDER_REPLACEMENT:'purple-9',INSUFFICIENT_DATA:'grey-8'})[props.value]" class="text-wrap"><span v-text="props.value.replaceAll('_',' ')"></span></q-badge></q-td>''')
    def update():
        for k,c in controls.items(): filters[k]='' if c.value=='All' else c.value
        state['holding_sort']=sorting.value;state['holding_descending']=descending.value
        grid.rows=[{**{k:r.get(k) for k in fields},**{k+'_display':formatted(r.get(k),k,model['currency']) for k in ('allocation_pct','yield_pct','market_value','annual_income')}} for r in holding_rows(model,filters,sorting.value,descending.value)];grid.update()
    for control in [*controls.values(),sorting,descending]: control.on_value_change(lambda _:update())
    update()
    tickers=[r['ticker'] for r in model['holdings']]
    selected=ui.select(tickers,label='Holding details',value=state.get('holding_selected') if state.get('holding_selected') in tickers else None).classes('w-full sm:w-80')
    detail=ui.column().classes('w-full min-w-0')
    def show():
        state['holding_selected']=selected.value;detail.clear()
        if selected.value:
            one={**model,'holdings':[r for r in model['holdings'] if r['ticker']==selected.value]}
            with detail: ui.markdown(section_markdown(one,'individual_holdings')).classes(RICH)
    selected.on_value_change(lambda _:show());show()
