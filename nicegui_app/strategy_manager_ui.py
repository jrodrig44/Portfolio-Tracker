"""Strategy Lab editors added in v2.3.8: named strategies, hypothetical securities, ESPP concentration thresholds and manual issuer evidence.

Everything here edits LAB-ONLY files (``strategy_lab_strategies.json``, ``hypothetical_securities.json``, ``sustainability_evidence.json``).  Nothing touches Holdings,
the database, the Investor Profile or contribution instructions.  Every handler re-reads its file immediately before changing it, so two sessions never overwrite each
other's work with a stale copy.  Retrieval of a hypothetical security is an explicit button; typing a ticker never makes a request.

Refresh behavior: every editor registers a ``hooks['dirty']`` check; while one reports unsaved input the page's 20-second refresh defers the Analysis rebuild (see ``interaction_guard``), and the open
state of every section lives in ``hooks['expanded']`` so a rebuild reopens what the owner had open.  The evidence panel keeps owner attestation (``attest_entry``) apart from a recorded second-party review
(``record_second_party_review``); the owner's own confirmation never produces a recorded review, and nothing the application offers is "independently authenticated" (it cannot authenticate a reviewer or read a document).

``hooks``: dict(budget, eligible() -> {ticker: biweekly}, report() -> last calculated report or None, recalc(): async, notify(msg, kind), watch(field), dirty: list of callables, sticky: optional per-session dict that remembers the selected strategy across a page rebuild).
"""
from __future__ import annotations

from nicegui import run, ui

import lab_hypothetical as H
import lab_strategies as S
import sustainability_evidence as SE

CARD = 'w-full min-w-0 gap-2'
GRID = 'w-full grid grid-cols-1 sm:grid-cols-2 gap-2'
NEW = '__new__'


def _expansion(title, testid, memory=None):
    """``memory``: the session's remembered open sections (``hooks['expanded']``), so a rebuilt page shows a section as the owner left it."""
    expansion = ui.expansion(title, value=bool((memory or {}).get(testid, False))).props(f'data-testid={testid}').classes('w-full min-w-0')
    if memory is not None:
        expansion.on_value_change(lambda event, key=testid: memory.__setitem__(key, bool(event.value)))
    return expansion


async def _confirm(title, message, testid):
    """A modal confirmation; True only when the owner presses the confirm button."""
    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').props(f'data-testid={testid}-dialog'):
        ui.label(title).classes('text-lg font-semibold break-words')
        ui.label(message).classes('text-sm break-words')
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancel', on_click=lambda: dialog.submit(False)).props(f'flat data-testid={testid}-cancel').classes('min-h-11')
            ui.button('Delete', on_click=lambda: dialog.submit(True)).props(f'color=negative data-testid={testid}-confirm').classes('min-h-11')
    return bool(await dialog)


def render_strategy_manager(hooks):
    """Create, edit, duplicate and delete named strategies (D..Z); rename C; edit the employer-concentration thresholds."""
    holder = {}

    def options():
        store = S.load()
        report = hooks['report']()
        opts = {'A': 'A - Current saved contributions (read-only)', 'B': 'B - AI-recommended contributions (read-only)',
                'C': 'C - ' + ((store['meta'].get('C') or {}).get('name') or S.DEFAULT_NAMES['C'])}
        for item in store['strategies']:
            opts[item['key']] = '%s - %s' % (item['key'], item['name'])
        opts[NEW] = '+ New strategy'
        return opts, store, report

    def build_detail(key):
        holder['detail'].clear()
        store = S.load()
        report = hooks['report']()
        with holder['detail']:
            if key in S.READ_ONLY_KEYS:
                strategies = ((report or {}).get('lab') or {}).get('strategies') or {}
                info = strategies.get(key) or {}
                ui.label('Strategy %s always reflects saved data and cannot be edited. Duplicate it to start a custom strategy from its allocation.' % key).classes('text-sm break-words')
                ui.markdown(', '.join('%s $%.2f' % (t, a) for t, a in sorted((info.get('amounts') or {}).items())) or 'Not calculated yet.').classes('text-sm')

                async def duplicate_ab():
                    fresh = ((((hooks['report']() or {}).get('lab') or {}).get('strategies') or {}).get(key) or {})       # the calculation as it is now, not when this pane was drawn
                    amounts = dict(fresh.get('amounts') or {})
                    if not amounts:
                        hooks['notify']('Strategy %s has not been calculated yet; wait for the comparison to finish.' % key, 'warning')
                        return
                    await save_new(lambda s: S.duplicate(s, key, source_amounts=amounts, source_name=fresh.get('short') or S.DEFAULT_NAMES[key]))
                ui.button('Duplicate as a custom strategy', icon='content_copy', on_click=duplicate_ab).props('data-testid=lab-strat-duplicate').classes('min-h-11')
                return
            if key == NEW:
                name_v, desc_v, amounts = '', '', {}
            elif key == 'C':
                meta = store['meta'].get('C') or {}
                name_v, desc_v, amounts = meta.get('name') or S.DEFAULT_NAMES['C'], meta.get('description') or '', None
            else:
                item = S.get(store, key)
                name_v, desc_v, amounts = item['name'], item['description'], dict(item['amounts'])
            name = ui.input('Name', value=name_v).props('data-testid=lab-strat-name maxlength=80 dense').classes('w-full')
            desc = ui.textarea('Description (optional)', value=desc_v).props('data-testid=lab-strat-description maxlength=400 autogrow dense').classes('w-full')
            hooks['watch'](name)
            hooks['watch'](desc)
            fields, status = {}, None
            registry = H.load()
            hypothetical = H.usable_tickers(registry)
            if amounts is not None:
                eligible = hooks['eligible']()
                tickers = sorted(set(eligible) | set(hypothetical) | set(amounts))
                ui.label('Dollars per biweekly paycheck (the regular budget is $%.2f). $0 leaves a line paused. Hypothetical securities are not holdings: they only receive what you assign here.' % (hooks['budget'] or 0)).classes('text-sm break-words')
                with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2'):
                    for ticker in tickers:
                        label = ticker + (' (hypothetical)' if ticker in hypothetical and ticker not in eligible else '')
                        fields[ticker] = ui.number(label, value=amounts.get(ticker, 0), min=0, step=0.01, format='%.2f').classes('w-full').props(f'data-testid=lab-strat-amount-{ticker} dense')
                        hooks['watch'](fields[ticker])
                status = ui.markdown('').props('data-testid=lab-strat-status role=status').classes('w-full text-sm min-w-0 break-words overflow-x-auto')

            def check(*_):
                if not fields:
                    return dict(ok=True)
                result = S.check_allocation({t: f.value or 0 for t, f in fields.items()}, hooks['budget'], set(hooks['eligible']()), hypothetical)
                lines = ['Allocated **${:,.2f}** of **${:,.2f}** (unallocated ${:,.2f}; ${:,.2f} a year).'.format(result['total'], result['budget'] or 0, result['unallocated'], result['annual_total'])]
                rows = [r for r in result['rows'] if r['biweekly'] > 0]
                if rows:
                    lines.append(' | '.join('{} ${:,.2f} ({:.1f}%, ${:,.2f} a year){}'.format(r['ticker'], r['biweekly'], r['percent_of_budget'] or 0, r['annual'], ' hypothetical' if r['hypothetical'] else '') for r in rows))
                lines += ['**' + e + '**' for e in result['errors']]
                status.set_content('  \n'.join(lines))
                save_button.set_enabled(result['ok'])
                return result

            async def save():
                store_now = S.load()                                   # re-read: another session may have saved meanwhile
                try:
                    result = check()
                    if fields and not result['ok']:
                        return
                    if key == NEW:
                        store_new, created = S.create(store_now, name.value, desc.value, result['amounts'])
                        S.save(store_new)
                        hooks['notify']('Strategy %s created for comparison only.' % created, 'positive')
                        holder['select_key'] = created
                    elif key == 'C':
                        S.save(S.update(store_now, 'C', name=name.value, description=desc.value))
                        hooks['notify']('Strategy C renamed for comparison only.', 'positive')
                    else:
                        S.save(S.update(store_now, key, name=name.value, description=desc.value, amounts=result['amounts']))
                        hooks['notify']('Strategy %s saved for comparison only. Holdings and contributions are unchanged.' % key, 'positive')
                except S.StrategyError as error:
                    hooks['notify'](str(error), 'negative')
                    return
                await finish()

            async def duplicate():
                source = (((hooks['report']() or {}).get('lab') or {}).get('strategies') or {}).get(key) or {}
                await save_new(lambda s: S.duplicate(s, key, source_amounts=dict(source.get('amounts') or amounts or {}), source_name=name.value or source.get('short')))

            async def delete():
                if not await _confirm('Delete strategy %s?' % key, 'Strategy %s (%s) will be removed from the comparison. Your holdings and contributions are not affected. This cannot be undone.' % (key, name_v), 'lab-strat-delete'):
                    return
                try:
                    S.save(S.delete(S.load(), key, confirm=True))
                except S.StrategyError as error:
                    hooks['notify'](str(error), 'negative')
                    return
                holder['select_key'] = 'A'
                hooks['notify']('Strategy %s deleted.' % key, 'info')
                await finish()
            with ui.element('div').classes('w-full flex flex-wrap gap-2'):
                save_button = ui.button('Save strategy' if key != NEW else 'Create strategy', icon='save', on_click=save).props('data-testid=lab-strat-save').classes('min-h-11')
                if key != NEW:
                    ui.button('Duplicate', icon='content_copy', on_click=duplicate).props('data-testid=lab-strat-duplicate flat').classes('min-h-11')
                if key not in (NEW, 'C'):
                    ui.button('Delete', icon='delete', on_click=delete).props('data-testid=lab-strat-delete flat color=negative').classes('min-h-11')
            for field in fields.values():
                field.on_value_change(check)
            check()
            holder['current'] = dict(key=key, name=name, desc=desc, fields=fields, name0=name_v, desc0=desc_v, amounts0=amounts)

    async def finish():
        """Refresh the selector and the detail pane to the saved state (so nothing looks unsaved), then recalculate."""
        opts, _store, _report = options()
        select = holder['select']
        target = holder.get('select_key', select.value)
        select.set_options(opts, value=target if target in opts else 'A')
        build_detail(select.value)
        await hooks['recalc']()

    async def save_new(operation):
        try:
            store, created = operation(S.load())
            S.save(store)
        except S.StrategyError as error:
            hooks['notify'](str(error), 'negative')
            return
        holder['select_key'] = created
        hooks['notify']('Strategy %s created (a copy; the original is unchanged).' % created, 'positive')
        await finish()

    def is_dirty():
        cur = holder.get('current')
        if not cur:
            return False
        if cur['key'] in S.READ_ONLY_KEYS:
            return False
        if (cur['name'].value or '') != cur['name0'] or (cur['desc'].value or '') != cur['desc0']:
            return True
        if cur['amounts0'] is None:
            return False
        for ticker, field in cur['fields'].items():
            if round(float(field.value or 0), 2) != round(float((cur['amounts0'] or {}).get(ticker, 0) or 0), 2):
                return True
        return False
    hooks['dirty'].append(is_dirty)

    def registry_changed():
        """A hypothetical security was added or removed: rebuild the allocation editor so it offers the new line, keeping what the owner already typed."""
        cur = holder.get('current')
        if not cur or 'select' not in holder:
            return
        typed = dict(name=cur['name'].value, desc=cur['desc'].value, amounts={t: f.value for t, f in cur['fields'].items()})
        build_detail(cur['key'])
        new = holder['current']
        new['name'].value, new['desc'].value = typed['name'], typed['desc']
        for ticker, value in typed['amounts'].items():
            if ticker in new['fields']:
                new['fields'][ticker].value = value
    hooks['registry_changed'] = registry_changed

    def report_changed():
        """A new calculation is displayed: redraw a read-only pane (A, B) so it shows the current allocation; an editor with possible unsaved input is left alone."""
        if 'select' in holder and holder['select'].value in S.READ_ONLY_KEYS:
            build_detail(holder['select'].value)
    hooks['report_changed'] = report_changed

    opts, store, _ = options()
    with _expansion('Strategies: create, edit, duplicate and delete named strategies', 'lab-strategy-manager', hooks.get('expanded')):
        ui.label('A and B always reflect saved data. Create your own strategies (D, E, ...) with names, descriptions and dollar allocations; they are used only for comparison and are never applied to Holdings, '
                 'transactions or your contribution instructions. ESPP stays separate.').classes('text-sm break-words')
        sticky = hooks.get('sticky')
        remembered = (sticky or {}).get('manager_key')            # survives a rebuild of the Analysis page, so a refresh never silently moves Duplicate or Delete to another strategy
        start = holder.get('select_key') or (remembered if remembered in opts else 'A')
        select = ui.select(opts, value=start, label='Strategy').classes('w-full').props('data-testid=lab-strat-select')
        holder['select'] = select
        if sticky is not None:
            select.on_value_change(lambda e: sticky.__setitem__('manager_key', e.value))
            sticky['manager_key'] = start
        holder['detail'] = ui.column().classes(CARD).props('data-testid=lab-strat-detail')
        select.on_value_change(lambda e: build_detail(e.value) if e.value in select.options else None)
        build_detail(select.value)
        ui.separator()
        ui.label('Employer-stock concentration thresholds (percent of the portfolio; scenario controls, not trading rules)').classes('text-sm font-semibold break-words')
        current = ', '.join('%g' % t for t in (S.load()['options'].get('espp_thresholds') or S.ESPP_THRESHOLD_DEFAULT))
        thresholds = ui.input('Thresholds, comma separated (1 to 8 values between 0 and 100)', value=current).props('data-testid=lab-espp-thresholds dense').classes('w-full')
        hooks['watch'](thresholds)

        async def save_thresholds():
            try:
                values = [float(x) for x in thresholds.value.replace(';', ',').split(',') if x.strip()]
                store_now = S.load()
                store_now['options'] = dict(store_now['options'], espp_thresholds=values)
                S.save(store_now)
            except (ValueError, S.StrategyError) as error:
                hooks['notify'](str(error) if isinstance(error, S.StrategyError) else 'Thresholds must be numbers.', 'negative')
                return
            hooks['notify']('Concentration thresholds saved.', 'positive')
            await finish()
        ui.button('Apply thresholds', icon='tune', on_click=save_thresholds).props('data-testid=lab-espp-thresholds-apply').classes('min-h-11')
    hooks['dirty'].append(lambda: (thresholds.value or '').replace(' ', '') != current.replace(' ', ''))


def render_hypothetical_panel(hooks):
    """Register hypothetical securities (manual entry or an explicit Yahoo retrieval) and remove them."""
    registry_box = {}
    with _expansion('Hypothetical securities (not holdings): register, retrieve evidence, remove', 'lab-hypothetical-manager', hooks.get('expanded')):
        ui.label('A hypothetical security has zero shares and zero cost; it only receives contributions inside a strategy and never changes your holdings, valuation, income, Health or saved AI '
                 'assessments. Retrieval is explicit: it makes at most two Yahoo Finance requests for the one ticker you choose. Nothing is requested while you type.').classes('text-sm break-words')
        listing = ui.column().classes(CARD).props('data-testid=lab-hypo-list')

        def render_list():
            listing.clear()
            registry = H.load()
            registry_box['registry'] = registry
            with listing:
                if not registry['securities']:
                    ui.label('No hypothetical securities registered.').classes('text-sm')
                for ticker, r in sorted(registry['securities'].items()):
                    with ui.row().classes('w-full items-center gap-2 flex-wrap').props(f'data-testid=lab-hypo-row-{ticker}'):
                        ui.label('%s - %s - %s%s' % (ticker, r.get('name') or 'unnamed', r.get('status'), '' if r.get('status') == 'usable' else ' (missing: %s)' % '; '.join(r.get('missing') or []))).classes('text-sm break-words')
                        ui.label('price %s, distribution %s per share, retrieved %s' % ('%.2f' % r['price'] if r.get('price') is not None else 'n/a',
                                 '%.4f' % r['annual_distribution_per_share'] if r.get('annual_distribution_per_share') is not None else 'n/a', (r.get('retrieved_at') or 'manual entry')[:19].replace('T', ' '))).classes('text-xs break-words')
                        ui.button('Remove', icon='delete', on_click=lambda t=ticker: remove(t)).props(f'flat dense color=negative data-testid=lab-hypo-remove-{ticker}').classes('min-h-11')

        async def remove(ticker):
            if not await _confirm('Remove %s?' % ticker, '%s will no longer be available as a hypothetical security. Strategies that fund it will be withheld from the comparison until it is registered again.' % ticker, 'lab-hypo-remove'):
                return
            H.save(H.remove(H.load(), ticker, confirm=True))
            hooks['notify']('%s removed from the hypothetical securities.' % ticker, 'info')
            hooks['registry_changed']()
            await hooks['recalc']()
        render_list()
        with ui.element('div').classes(GRID):
            ticker = ui.input('Ticker', placeholder='e.g. VTI').props('data-testid=lab-hypo-ticker dense maxlength=10').classes('w-full')
            asset = ui.select(list(H.ASSET_TYPES), value='ETF', label='Classification').classes('w-full').props('data-testid=lab-hypo-type')
        hooks['watch'](ticker)
        message = ui.label('').classes('text-sm break-words').props('data-testid=lab-hypo-status role=status')

        async def retrieve():
            raw = S.normalize_ticker(ticker.value)
            if raw is None:
                message.set_text('Enter a valid ticker symbol.')
                return
            if raw in hooks['eligible']() or raw in hooks.get('tickers', ()):
                message.set_text('%s is an actual holding; use it in a strategy directly.' % raw)
                return
            message.set_text('Retrieving %s from Yahoo Finance (history and profile, one request each)...' % raw)
            outcome = await run.io_bound(hooks['retrieve_hypothetical'], raw, asset.value)
            message.set_text('%s: %s. %s' % (raw, outcome['status'], ' '.join(outcome.get('issues') or [])[:400]))
            render_list()
            hooks['registry_changed']()
            await hooks['recalc']()
        ui.button('Retrieve evidence from Yahoo Finance', icon='cloud_download', on_click=retrieve).props('data-testid=lab-hypo-retrieve').classes('min-h-11')
        ui.label('Or enter the values yourself (labelled as owner-entered; missing values keep the security unusable):').classes('text-sm break-words')
        with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-4 gap-2'):
            name = ui.input('Name').props('data-testid=lab-hypo-name dense').classes('w-full')
            price = ui.number('Price', min=0, step=0.01).props('data-testid=lab-hypo-price dense').classes('w-full')
            dist = ui.number('Annual distribution per share', min=0, step=0.0001).props('data-testid=lab-hypo-distribution dense').classes('w-full')
            expense = ui.number('Expense ratio %', min=0, max=20, step=0.01).props('data-testid=lab-hypo-expense dense').classes('w-full')
        for field in (name, price, dist, expense):
            hooks['watch'](field)

        async def manual():
            try:
                record = dict(ticker=ticker.value, name=name.value, asset_type=asset.value, price=price.value, annual_distribution_per_share=dist.value,
                              expense_ratio=None if expense.value in (None, '') else float(expense.value) / 100.0, provenance='owner_entered', source='Entered by the owner',
                              entered_note='Owner-entered; not verified against a provider or issuer document.')
                registry = H.register(H.load(), record)
                saved = H.save(registry)
            except H.HypotheticalError as error:
                message.set_text(str(error))
                return
            item = saved['securities'][S.normalize_ticker(ticker.value)]
            message.set_text('Saved %s as %s.%s' % (item['ticker'], item['status'], '' if item['status'] == 'usable' else ' Missing: ' + '; '.join(item['missing'])))
            render_list()
            hooks['registry_changed']()
            await hooks['recalc']()
        ui.button('Save entered values', icon='save', on_click=manual).props('data-testid=lab-hypo-save flat').classes('min-h-11')
    hooks['dirty'].append(lambda: any(v not in (None, '') for v in (ticker.value, name.value, price.value, dist.value, expense.value)))


def render_evidence_panel(hooks):
    """Enter, import, record reviews of and reject manual issuer evidence for sustainability metrics.  Owner-entered values are never shown as reviewed or verified."""
    with _expansion('Issuer evidence for dividend sustainability (manual entry, import and review records)', 'lab-sustain-evidence', hooks.get('expanded')):
        ui.label('Record figures from an issuer document (for example FFO or AFFO per share, payout ratios, return of capital). Entries start as owner-entered. Your own confirmation makes an entry owner-attested; only a recorded second-party review '
                 'makes it "second-party review recorded" (never "independently authenticated": the application cannot authenticate a reviewer or read a document). A conflicting entry never silently overwrites an existing one: replace it with a stated reason and the old entry is kept as superseded.').classes('text-sm break-words')
        listing = ui.column().classes(CARD).props('data-testid=lab-sevid-list')
        status = ui.label('').classes('text-sm break-words').props('data-testid=lab-sevid-status role=status')

        def render_list():
            listing.clear()
            store = SE.load()
            with listing:
                current = SE.current_entries(store)
                if not current:
                    ui.label('No issuer evidence entered.').classes('text-sm')
                for e in current:
                    with ui.row().classes('w-full items-center gap-2 flex-wrap').props(f'data-testid=lab-sevid-row-{e["id"]}'):
                        ui.label('%s: %s %s = %s %s (%s) - %s' % (e['id'], e['security'], e['metric'], e['value'], e.get('unit') or '', e.get('reporting_period') or '', SE.CLASS_LABELS.get(SE.entry_class(e), SE.entry_class(e)))).classes('text-sm break-words')
                        ui.button('Reject', icon='block', on_click=lambda i=e['id']: reject(i)).props(f'flat dense data-testid=lab-sevid-reject-{e["id"]}').classes('min-h-11')
        render_list()

        async def reject(entry_id):
            store = SE.load()
            SE.reject_entry(store, entry_id, 'Rejected by the owner')
            SE.save(store)
            render_list()
            await hooks['recalc']()
        kinds = ['reit', 'stock', 'equity_fund', 'covered_call_fund', 'bond_fund']
        with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-4 gap-2'):
            security = ui.input('Security').props('data-testid=lab-sevid-security dense maxlength=10').classes('w-full')
            kind = ui.select(kinds, value='reit', label='Security type').classes('w-full').props('data-testid=lab-sevid-kind')
            metric = ui.select({m['key']: '%s (%s)' % (m['label'], m['unit']) for m in SE.metrics_for('reit') if m['source'] == 'manual'}, label='Metric').props('data-testid=lab-sevid-metric dense').classes('w-full')
            value = ui.number('Value', step=0.0001).props('data-testid=lab-sevid-value dense').classes('w-full')
            period = ui.input('Reporting period (e.g. FY2025)').props('data-testid=lab-sevid-period dense').classes('w-full')
            source = ui.input('Source (document title)').props('data-testid=lab-sevid-source dense').classes('w-full')
            reference = ui.input('URL or reference').props('data-testid=lab-sevid-reference dense').classes('w-full')
            replace = ui.input('Replace an existing entry: reason').props('data-testid=lab-sevid-replace dense').classes('w-full')
            provenance = ui.select({'issuer_document': 'Issuer document', 'provider': 'Data provider', 'owner_calculation': 'My own calculation', 'other': 'Other'}, value='issuer_document', label='Where the figure comes from').props('data-testid=lab-sevid-provenance dense').classes('w-full')
        for field in (security, metric, value, period, source, reference, replace):
            hooks['watch'](field)

        def kind_changed(*_):
            options = {m['key']: '%s (%s)' % (m['label'], m['unit']) for m in SE.metrics_for(kind.value) if m['source'] == 'manual'}
            metric.set_options(options, value=next(iter(options), None))
        kind.on_value_change(kind_changed)
        kind_changed()

        async def add():
            import datetime
            definition = SE.metric_definition(metric.value, kind.value) or {}
            raw = dict(security=security.value, metric=metric.value, value=value.value, unit=definition.get('unit'), reporting_period=period.value, source=source.value, source_ref=reference.value, provenance=provenance.value or 'other',
                       entered_on=datetime.date.today().isoformat())
            store = SE.load()
            try:
                SE.add_entry(store, raw, kind=kind.value, replace_reason=replace.value or None)
                SE.save(store)
            except (ValueError, SE.ConflictError) as error:
                status.set_text(str(error))
                return
            status.set_text('Saved as owner-entered (not verified).')
            render_list()
            await hooks['recalc']()
        ui.button('Add evidence', icon='add', on_click=add).props('data-testid=lab-sevid-add').classes('min-h-11')
        ui.label('Confirming a figure yourself and having a second party review it are different. Owner attestation: you record that you compared the figure with the cited document; the entry is labelled "Owner-attested, '
                 'not reviewed by a second party". Second-party review: someone other than you reviewed the document; it needs a traceable reference '
                 '(an SEC accession number or an https link to the document), the reviewer\'s name, a review method, the review date and the SHA-256 of the reviewed document, and is labelled '
                 '"Second-party review recorded". The application cannot read the document or authenticate the reviewer, so neither record is independently authenticated evidence; it records who states the review and what they reviewed.').classes('text-sm break-words mt-2')
        with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-4 gap-2'):
            entry_id = ui.input('Entry id (e.g. SE-000001)').props('data-testid=lab-sevid-verify-id dense').classes('w-full')
            verifier = ui.input('Attested by (owner) / reviewer (second party)').props('data-testid=lab-sevid-verifier dense').classes('w-full')
            method = ui.input('How the owner compared it (attestation only)').props('data-testid=lab-sevid-method dense').classes('w-full')
            on = ui.input('Date (YYYY-MM-DD)').props('data-testid=lab-sevid-verified-on dense').classes('w-full')
            review_method = ui.select({m: m.replace('_', ' ') for m in SE.INDEPENDENT_METHODS}, label='Second-party review method', value=None).props('data-testid=lab-sevid-review-method dense clearable').classes('w-full')
            digest = ui.input('SHA-256 of the reviewed document').props('data-testid=lab-sevid-sha256 dense').classes('w-full')
        for field in (entry_id, verifier, method, on, review_method, digest):
            hooks['watch'](field)

        async def attest():
            store = SE.load()
            try:
                SE.attest_entry(store, entry_id.value, verifier.value, method.value, on.value)
                SE.save(store)
            except (ValueError, KeyError) as error:
                status.set_text(str(error))
                return
            status.set_text('Entry %s recorded as owner-attested (not reviewed by a second party).' % entry_id.value)
            render_list()
            await hooks['recalc']()

        async def verify():
            store = SE.load()
            try:
                SE.record_second_party_review(store, entry_id.value, verifier.value, review_method.value, on.value, digest.value)
                SE.save(store)
            except (ValueError, KeyError) as error:
                status.set_text(str(error))
                return
            status.set_text('Entry %s: second-party review recorded for %s (the application cannot authenticate the reviewer or read the document; this is not independently authenticated evidence).' % (entry_id.value, verifier.value))
            render_list()
            await hooks['recalc']()
        with ui.element('div').classes('w-full flex flex-wrap gap-2'):
            ui.button('Record owner attestation', icon='fact_check', on_click=attest).props('data-testid=lab-sevid-attest flat').classes('min-h-11')
            ui.button('Record second-party review', icon='rate_review', on_click=verify).props('data-testid=lab-sevid-verify flat').classes('min-h-11')
    hooks['dirty'].append(lambda: any(v not in (None, '') for v in (security.value, value.value, period.value, source.value, reference.value, replace.value, entry_id.value, verifier.value, method.value, on.value, review_method.value, digest.value)))      # the metric selector always holds a default, so it is not an edit
