"""One selection model for every Strategy Lab calculation and view (v2.3.7).

A ``Selection`` is the projection method, market scenario and distribution treatment the owner chose.  Everything that depends on those three
(main comparison, charts, assumption ledger, stress tests, distribution sensitivity, ESPP comparison, holding reconciliation, concentration,
income milestones, interpretations and every export) is calculated for the SAME selection, and carries it, so a result can be recognised as
current or stale.  Nothing here touches the network: a selection change is a local recalculation.
v2.3.8: the input fingerprint also covers named strategies, the hypothetical-security registry and manual issuer evidence (only when present, so a plain A/B/C
Lab hashes as before).

Before 2.3.7 only the main comparison followed the on-screen method; the stress tests, ESPP comparison and other sections kept the method
saved when the report was generated, so two sections of one page could describe different assumptions.
"""
from __future__ import annotations

import hashlib
import json

import strategy_lab as L

METHODS = ('uniform', 'evidence_based', 'user', 'equal_total_return')
SCENARIOS = tuple(L.SCENARIOS)
TREATMENTS = ('reinvest', 'retain')
TREATMENT_LABELS = {'reinvest': 'Distributions reinvested', 'retain': 'Distributions retained as cash (not reinvested)'}
METHOD_LABELS = {'uniform': 'Uniform assumptions', 'evidence_based': 'Evidence-based', 'user': 'User-configured', 'equal_total_return': 'Equal-total-return diagnostic (not a projection)'}
DEFAULT = dict(method='uniform', scenario='Moderate', treatment='reinvest')


def normalize(method=None, scenario=None, treatment=None):
    """A valid selection dict; unknown values fall back to the defaults (never raise: a stale saved setting must not break the page)."""
    method = method if method in METHODS else DEFAULT['method']
    scenario = scenario if scenario in SCENARIOS else DEFAULT['scenario']
    treatment = treatment if treatment in TREATMENTS else DEFAULT['treatment']
    return dict(method=method, scenario=scenario, treatment=treatment)


def from_settings(settings):
    settings = settings or {}
    return normalize(settings.get('method'), settings.get('scenario'), settings.get('distribution_treatment'))


def key(selection):
    s = normalize(selection.get('method'), selection.get('scenario'), selection.get('treatment'))
    return '%s|%s|%s' % (s['method'], s['scenario'], s['treatment'])


def label(selection):
    s = normalize(selection.get('method'), selection.get('scenario'), selection.get('treatment'))
    return '%s, %s scenario, %s' % (METHOD_LABELS[s['method']], s['scenario'], TREATMENT_LABELS[s['treatment']].lower())


def scenarios_with_treatment(treatment):
    """The named scenarios with the distribution treatment applied (the growth values are never altered)."""
    if treatment == 'retain':
        return {n: dict(v, reinvest_dividends=False, dividend_cash_policy='retain') for n, v in L.SCENARIOS.items()}
    return {n: dict(v) for n, v in L.SCENARIOS.items()}


def scenario_values(selection):
    s = normalize(selection.get('method'), selection.get('scenario'), selection.get('treatment'))
    return scenarios_with_treatment(s['treatment'])[s['scenario']]


def fingerprint(settings, evidence, strategies=None, inputs=None):
    """Hash of everything besides the selection that changes a result: your assumptions, alternative allocation, ESPP options, evidence policy and the
    stored evidence (by retrieval stamp) and the holdings' values and income, so a cached or saved section is recognised as stale when any of them changed."""
    settings = settings or {}
    parts = dict(user=settings.get('user_assumptions') or {}, amounts=settings.get('user_amounts'), espp=settings.get('espp_options'), policy=settings.get('evidence_policy'),
                 stress=settings.get('stress_config') or {},
                 evidence=sorted((t, str((r or {}).get('retrieved_at')), (r or {}).get('price_cagr'), (r or {}).get('dividend_cagr')) for t, r in (evidence or {}).items()),
                 strategies={k: sorted((v.get('amounts') or {}).items()) for k, v in (strategies or {}).items()},
                 holdings=sorted((t, round(float(i.get('value') or 0), 2), round(float(i.get('income') or 0), 2)) for t, i in (inputs or {}).items() if not i.get('hypothetical')))
    # v2.3.8: names, descriptions and hypothetical securities change what is shown and calculated; they are added only when present so a plain A/B/C Lab hashes as before.
    named = {k: (v.get('label'), v.get('description') or '') for k, v in (strategies or {}).items() if v.get('custom') or k == 'C' and v.get('label') != 'User-defined alternative'}
    if named:
        parts['named_strategies'] = named
    hypo = sorted((t, round(float(i.get('yield') or 0), 8), i.get('kind'), i.get('asset_type')) for t, i in (inputs or {}).items() if i.get('hypothetical'))
    if hypo:
        parts['hypothetical'] = hypo
    registry = (settings.get('hypothetical') or {}).get('securities') or {}
    if registry:                     # price, distribution, expense ratio and fund sector weights of every registered hypothetical security
        parts['hypothetical_registry'] = {t: [r.get('price'), r.get('annual_distribution_per_share'), r.get('expense_ratio'), sorted((r.get('fund_sector_weights') or {}).items()), r.get('status')] for t, r in sorted(registry.items())}
    manual = (settings.get('sustainability_evidence') or {}).get('entries') or []
    if manual:                       # manual issuer evidence changes diagnostics and the evidence matrix
        parts['manual_evidence'] = sorted((e.get('id'), e.get('verification_status'), str(e.get('value'))) for e in manual)
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:16]
