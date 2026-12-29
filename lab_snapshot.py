"""Strategy Lab calculation snapshot (v2.3.7; v2.3.8 adds strategy descriptions, hypothetical securities, withheld-strategy reasons and manual issuer evidence).

A completed Strategy Lab calculation is recorded together with an immutable copy of every input it used: holdings and prices, contribution
amounts (current, AI-recommended and user-defined), ESPP options, stress configuration, evidence policy, the stored historical evidence (with
its retrieval stamps) and the fund sector weights.  Exports of the displayed calculation are produced from that record, never from inputs
re-read at export time, so a download always matches what the owner reviewed even when prices, evidence or another browser session's saved
settings changed meanwhile.  Nothing here touches the network or any database.
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timezone

import lab_selection as SEL

SCHEMA = 'strategy-lab-snapshot-1'
STATUS_READY, STATUS_PENDING, STATUS_FAILED, STATUS_UNAVAILABLE = 'ready', 'pending', 'failed', 'unavailable'


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 4) if number == number and number not in (float('inf'), float('-inf')) else None


def holdings_view(payload):
    """Ticker, shares, price, value and annual income of every held security, as the calculation saw them."""
    rows = []
    for row in (payload or {}).get('holdings') or []:
        ticker = str(row.get('ticker', '')).strip().upper()
        shares = _num(row.get('shares'))
        if not ticker or not shares or shares <= 0:
            continue
        rows.append(dict(ticker=ticker, shares=shares, price=_num(row.get('current_price')), value=_num(row.get('market_value')), annual_income=_num(row.get('annual_income'))))
    return sorted(rows, key=lambda r: r['ticker'])


def _hypothetical_view(registry):
    """The evidence a calculation used for each registered hypothetical security (its own record, so a later retrieval or edit never changes an export)."""
    keep = ('name', 'asset_type', 'sector', 'category', 'price', 'price_date', 'valuation_cutoff', 'annual_distribution_per_share', 'ttm_payments', 'yield', 'expense_ratio', 'expense_ratio_unit',
            'expense_source', 'fund_sector_weights', 'source', 'retrieved_at', 'source_urls', 'provenance', 'status', 'missing', 'limitations', 'alignment', 'total_returns')
    return {t: {k: r.get(k) for k in keep if r.get(k) is not None} for t, r in sorted(((registry or {}).get('securities') or {}).items())}


def capture(payload, *, strategies, budget, settings, evidence, fund_weights, captured_at=None, hypothetical=None, issues=None):
    """An immutable (deep-copied, JSON-safe) record of the inputs of one calculation."""
    settings = settings or {}
    snapshot = dict(
        schema=SCHEMA, captured_at=captured_at or utc_now(),
        holdings=holdings_view(payload),
        contributions=dict(budget_biweekly=_num(budget), strategies={k: dict(label=v.get('label'), source=v.get('source'), amounts={t: _num(a) for t, a in sorted((v.get('amounts') or {}).items())},
                                                                         **({'description': v.get('description'), 'custom': True} if v.get('custom') else {}),
                                                                         **({'hypothetical_securities': list(v['hypothetical'])} if v.get('hypothetical') else {}))
                                                                for k, v in sorted((strategies or {}).items())}),
        settings=dict(method=settings.get('method'), scenario=settings.get('scenario'), distribution_treatment=settings.get('distribution_treatment'),
                      evidence_policy=copy.deepcopy(settings.get('evidence_policy') or {}), user_assumptions=copy.deepcopy(settings.get('user_assumptions') or {}),
                      user_amounts=copy.deepcopy(settings.get('user_amounts')), espp_options=copy.deepcopy(settings.get('espp_options')),
                      stress_config=copy.deepcopy(settings.get('stress_config') or {})),
        evidence=[dict(ticker=t, retrieved_at=(r or {}).get('retrieved_at'), source=(r or {}).get('source'), price_cagr=_num((r or {}).get('price_cagr')),
                       dividend_cagr=_num((r or {}).get('dividend_cagr'))) for t, r in sorted((evidence or {}).items())],
        fund_weights=copy.deepcopy(fund_weights or {}))
    if (hypothetical or {}).get('securities'):
        snapshot['hypothetical_securities'] = _hypothetical_view(hypothetical)
    manual = [e for e in ((settings.get('sustainability_evidence') or {}).get('entries') or []) if e.get('verification_status') != 'superseded']
    if manual:
        snapshot['manual_evidence'] = copy.deepcopy(manual)          # the owner-entered / verified issuer evidence used by the diagnostics of this calculation
    if issues:
        snapshot['strategy_issues'] = copy.deepcopy(issues)          # strategies withheld from the comparison, with the reason
    return json.loads(json.dumps(snapshot, default=str, allow_nan=False))


FINGERPRINT_NOTE = ('Two fingerprints with different meanings. The INPUT fingerprint identifies the captured inputs only (holdings, prices, contributions, strategy amounts, assumptions, '
                    'ESPP options, stress configuration, evidence and its retrieval stamps, manual evidence, hypothetical registry); it excludes the method/scenario/distribution selection, '
                    'timestamps and the export time, so every selection calculated from the same inputs shares it. The CALCULATION fingerprint identifies one calculation: the selection '
                    '(method, scenario, distribution treatment, evidence policy) combined with the input fingerprint; it excludes the same timestamps.')
CLOCK_NOTE = ('calculated_at_utc is when the calculation ran; inputs_captured_at_utc is when its inputs were frozen; exported_at_utc is when this file was produced (the real clock at export, '
              'never earlier than the calculation); the market evidence cutoff is the date of the latest provider price or history used (not a clock time); projections start from the captured '
              'inputs and each horizon counts years after that start (the simulated scenario date is not a calendar date).')


def timestamp_problem(calculated_at, inputs_captured_at, exported_at):
    """Plain-language description of an impossible timestamp order, or '' when consistent.  Nothing is ever rewritten to make an export pass: the problem is reported."""
    def parse(text):
        try:
            return datetime.fromisoformat(str(text).replace('Z', '+00:00'))
        except (TypeError, ValueError):
            return None
    calc, cap, exp = parse(calculated_at), parse(inputs_captured_at), parse(exported_at)
    problems = []
    if calc and cap and calc < cap:
        problems.append('calculated_at_utc precedes inputs_captured_at_utc')
    if exp and calc and exp < calc:
        problems.append('exported_at_utc precedes calculated_at_utc (an export cannot predate the calculation it contains)')
    if exp and cap and exp < cap:
        problems.append('exported_at_utc precedes inputs_captured_at_utc')
    return '; '.join(problems)


def market_evidence_cutoff(view):
    """Latest provider price/history date used by the calculation, from the hypothetical-security records captured with it; 'unavailable' when the snapshot holds no dated provider evidence."""
    dates = [str(r.get('valuation_cutoff') or r.get('price_date')) for r in ((view or {}).get('snapshot') or {}).get('hypothetical_securities', {}).values() if r.get('valuation_cutoff') or r.get('price_date')]
    return max(dates) if dates else 'unavailable'


def calculation_fingerprint(view):
    """Short hash identifying one calculation: its selection and its input fingerprint (the same inputs and selection always give the same value).  See FINGERPRINT_NOTE
    for what each fingerprint includes and excludes; the two are intentionally different and neither is ever relabelled as the other."""
    sel = (view or {}).get('selection') or {}
    if not sel:
        return ''
    return hashlib.sha256(('%s|%s' % (SEL.key(sel), sel.get('fingerprint') or '')).encode('utf-8')).hexdigest()[:16]


def describe(view, *, source='displayed calculation', exported_at=None):
    """Header facts for exports: when it was calculated, its fingerprint, where the inputs came from."""
    snap = (view or {}).get('snapshot') or {}
    sel = (view or {}).get('selection') or {}
    return dict(calculated_at=sel.get('calculated_at') or snap.get('captured_at'), inputs_captured_at=snap.get('captured_at'), calculation_fingerprint=calculation_fingerprint(view),
                input_fingerprint=sel.get('fingerprint'), source=source, exported_at=exported_at)


def live_differences(snapshot, live_payload, live_budget=None):
    """Plain-language list of the ways the live portfolio differs from the snapshot the calculation used (empty: identical)."""
    if not snapshot:
        return []
    old = {r['ticker']: r for r in snapshot.get('holdings') or []}
    new = {r['ticker']: r for r in holdings_view(live_payload)}
    out = []
    added, removed = sorted(set(new) - set(old)), sorted(set(old) - set(new))
    if added:
        out.append('holdings added since the calculation: %s' % ', '.join(added))
    if removed:
        out.append('holdings no longer held: %s' % ', '.join(removed))
    shares = [t for t in sorted(set(old) & set(new)) if old[t]['shares'] != new[t]['shares']]
    if shares:
        out.append('share counts changed: %s' % ', '.join(shares))
    prices = [t for t in sorted(set(old) & set(new)) if old[t].get('price') != new[t].get('price') or old[t].get('value') != new[t].get('value')]
    if prices:
        out.append('prices or market values changed for %d holding(s)' % len(prices))
    budget_then = (snapshot.get('contributions') or {}).get('budget_biweekly')
    if live_budget is not None and budget_then is not None and _num(live_budget) != budget_then:
        out.append('the biweekly contribution budget changed')
    return out


def provenance_markdown(view, *, source, exported_at, differences=None):
    """The block placed at the top of the Strategy Lab section of an export."""
    d = describe(view, source=source, exported_at=exported_at)
    lines = ['**Strategy Lab calculation snapshot.** Calculated %s UTC; calculation fingerprint `%s` (inputs `%s`); inputs captured %s UTC; %s.' % (
        (d['calculated_at'] or 'unknown').replace('T', ' ').rstrip('Z'), d['calculation_fingerprint'], d['input_fingerprint'], (d['inputs_captured_at'] or 'unknown').replace('T', ' ').rstrip('Z'), d['source'])]
    lines.append('The holdings, prices, contributions, allocations, ESPP options, stress configuration, evidence policy, stored evidence and fund sector weights used are the ones captured with the calculation (listed in the JSON export), not values re-read at export time.')
    problem = timestamp_problem(d['calculated_at'], d['inputs_captured_at'], exported_at)
    lines.append('Exported %s UTC. %s' % ((exported_at or 'unknown').replace('T', ' ').rstrip('Z'), CLOCK_NOTE))
    if problem:
        lines.append('**Timestamp inconsistency (reported, not corrected):** %s.' % problem)
    lines.append(FINGERPRINT_NOTE)
    if differences is not None:
        if differences:
            lines.append('**The live portfolio sections of this export differ from the Strategy Lab calculation snapshot:** %s. The Strategy Lab figures are those the calculation used; recalculate in Portfolio Analysis to use the live inputs.' % '; '.join(differences))
        else:
            lines.append('The live portfolio sections of this export (generated %s UTC) use the same holdings and prices as the calculation snapshot.' % (exported_at or '').replace('T', ' ').rstrip('Z'))
    return '\n\n'.join(lines)


def snapshot_rows(view, *, source, exported_at, differences=None):
    """key/value rows for the CSV files."""
    d = describe(view, source=source, exported_at=exported_at)
    sel = (view or {}).get('selection') or {}
    snap = (view or {}).get('snapshot') or {}
    rows = [('calculation_fingerprint', d['calculation_fingerprint']), ('input_fingerprint', d['input_fingerprint']), ('calculated_at_utc', d['calculated_at']),
            ('inputs_captured_at_utc', d['inputs_captured_at']), ('source', source), ('exported_at_utc', exported_at),
            ('method', sel.get('method')), ('scenario', sel.get('scenario')), ('distribution_treatment', sel.get('treatment')),
            ('evidence_policy', 'default' if sel.get('evidence_policy_default', True) else json.dumps(sel.get('evidence_policy'), sort_keys=True)),
            ('holdings_in_snapshot', len(snap.get('holdings') or [])), ('evidence_records_in_snapshot', len(snap.get('evidence') or []))]
    rows += [('market_evidence_cutoff', market_evidence_cutoff(view)), ('timestamp_check', timestamp_problem(d['calculated_at'], d['inputs_captured_at'], exported_at) or 'consistent'),
             ('fingerprint_note', FINGERPRINT_NOTE), ('clock_note', CLOCK_NOTE)]
    if differences is not None:
        rows.append(('live_portfolio_differs_from_snapshot', '; '.join(differences) if differences else 'no'))
    return rows


class ExportState:
    """What a browser session may export: the completed calculation it displays, or the reason it cannot (pending, failed, unavailable)."""

    def __init__(self):
        self.status, self.view, self.selection, self.detail = 'none', None, None, ''

    def ready(self, view, selection):
        self.status, self.view, self.selection, self.detail = STATUS_READY, view, dict(selection), ''

    def pending(self, selection):
        self.status, self.view, self.selection, self.detail = STATUS_PENDING, None, dict(selection), ''

    def failed(self, selection, detail=''):
        self.status, self.view, self.selection, self.detail = STATUS_FAILED, None, dict(selection), detail

    def unavailable(self, selection, detail=''):
        self.status, self.view, self.selection, self.detail = STATUS_UNAVAILABLE, None, dict(selection), detail

    def reset(self):
        self.status, self.view, self.selection, self.detail = 'none', None, None, ''
