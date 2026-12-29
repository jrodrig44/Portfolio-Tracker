"""One call that assembles everything the Strategy Lab shows and exports (v2.3.6).

Used by the AI-assessment sidecar (calculated locally, after the validated response) and by the Analysis page (live, from the
current holdings and the owner's saved lab settings).  Deterministic and offline: no provider, no Yahoo, no AI request.

v2.3.8: the report covers every strategy (A, B, C and the named D..Z, with hypothetical securities), the cross-strategy stress comparison, per-strategy ESPP
comparisons and the sustainability diagnostics (``build_diagnostics``, calculated for every method and scenario).
"""
from __future__ import annotations

import strategy_lab as L
import lab_hypothetical as H
import strategy_stress as X
import dividend_sustainability as DS
import scenario_engine as E
import strategy_lab_audit as A
import lab_selection as SEL
import lab_snapshot as SNAP

STRESS_HORIZONS = (5, 10, 20)
GAP_HORIZONS = (10, 20)
SCHEMA = 'lab-report-1'


def research_text_from_payload(payload):
    out = {}
    for item in payload.get('supplemental_investment_intelligence') or []:
        ticker = str(item.get('ticker') or '').strip().upper()
        if ticker:
            out[ticker] = ' '.join(str(item.get(k) or '') for k in ('research_summary', 'summary', 'interpretation'))
    return out


def _method_for_analysis(lab, requested):
    """(method, fallback_reason): the requested method when it can be calculated, else uniform WITH a stated reason (never a silent substitution)."""
    method = lab['methods'].get(requested)
    if method and method.get('status') == 'Calculated':
        return requested, None
    if requested == 'user':
        return 'uniform', 'User-configured assumptions are not saved, so the uniform method is shown instead.'
    return 'uniform', 'The %s method could not be calculated, so the uniform method is shown instead.' % requested


def strategy_context(payload, comparison_rows, settings):
    """(strategies, issues, budget, check_c, hypothetical inputs, extra fund weights) for one calculation: A and B from saved data, C and the named strategies D..Z
    from the settings, and the zero-value inputs of every hypothetical security a compared strategy funds.  Withheld strategies are reported in ``issues``."""
    registry = settings.get('hypothetical') or {}
    strategies, issues, budget, check = L.strategy_set(payload, comparison_rows, settings.get('user_amounts'), custom=settings.get('custom_strategies'),
                                                      meta=settings.get('strategy_meta'), hypothetical=registry)
    held = {str(r.get('ticker', '')).strip().upper() for r in payload.get('holdings') or []}
    used = H.used_by(strategies, registry)
    hypo_inputs = H.inputs_for(registry, used, held=held)
    return strategies, issues, budget, check, hypo_inputs, H.fund_weights_for(registry, sorted(hypo_inputs))


@L.memoized_calculation
def build_selection_sections(payload, *, comparison_rows=None, settings=None, evidence=None, fund_weights=None, selection=None, include_stress=True):
    """Everything that depends on the projection method, scenario and distribution treatment, calculated for ONE selection (v2.3.7).

    Stress tests, ESPP comparison, strategy-gap drivers, holding reconciliation, distribution sensitivity and the weighting audit all resolve their
    assumptions through the same ``strategy_lab_audit.prepare`` call the main comparison's assumptions equal, so a stress-test baseline is the main
    comparison for the same strategy, method, scenario, horizon and treatment.  Purely local: no Yahoo, SEC or AI request."""
    from lab_settings import defaults
    settings = settings or defaults()
    sel = SEL.normalize(selection.get('method'), selection.get('scenario'), selection.get('treatment')) if selection else SEL.from_settings(settings)
    research = research_text_from_payload(payload)
    policy = settings.get('evidence_policy')
    user = settings.get('user_assumptions') or None
    strategies, _issues, budget, check, hypo_inputs, hypo_weights = strategy_context(payload, comparison_rows, settings)
    fund_weights = dict(hypo_weights, **(fund_weights or {}))          # a hypothetical fund's provider weights never override those of a held security
    scenario_values = SEL.scenario_values(sel)
    prepared = A.prepare(payload, sel['method'], sel['scenario'], evidence=evidence, policy=policy, research=research, user=user, scenario_values=scenario_values, extra_inputs=hypo_inputs)
    effective_policy = L.normalize_policy(policy)
    out = dict(selection=dict(sel, evidence_policy=effective_policy, evidence_policy_default=effective_policy == L.DEFAULT_POLICY, label=SEL.label(sel), fingerprint=SEL.fingerprint(settings, evidence, strategies, prepared['inputs'] if prepared else None)), stress_scenario=dict(name=sel['scenario'], method=sel['method'], treatment=sel['treatment']),
               analysis_method=sel['method'])
    if not prepared:
        return out
    inputs, assumptions, emp, espp = prepared['inputs'], prepared['assumptions'], prepared['employer'], prepared['espp']
    employer = L.employer_setup(payload, inputs)[1]
    keys = list(strategies)
    if include_stress:
        definitions = X.stress_definitions(inputs, settings.get('stress_config'), user=user, employer=employer)
        out['stress'] = {k: X.run_stress(inputs, assumptions, strategies[k]['amounts'], scenario_values, STRESS_HORIZONS, definitions, espp=espp, employer=emp, fund_weights=fund_weights) for k in keys}
        out['stress_comparison'] = {h: X.compare_stress(out['stress'], h) for h in STRESS_HORIZONS}
        if espp:
            options = settings.get('espp_options') or {}
            thresholds = tuple((settings.get('options') or {}).get('espp_thresholds') or X.DEFAULT_THRESHOLDS)
            out['espp_by_strategy'] = {}
            for k in keys:                                      # every strategy independently: its own regular allocation, the same ESPP stream
                block = X.espp_comparison_lenses(inputs, scenario_values, strategies[k]['amounts'], STRESS_HORIZONS, espp=espp, employer=employer, fund_weights=fund_weights,
                                                 evidence=evidence, method=sel['method'], user=user, policy=policy, retain_pct=options.get('retain_pct', 50.0),
                                                 hold_months=options.get('hold_months', 0), cost_pct=options.get('cost_pct', 0.0), tax_pct=options.get('tax_pct', 0.0),
                                                 thresholds=thresholds)
                block['scenario'], block['method'], block['strategy'] = sel['scenario'], sel['method'], k
                out['espp_by_strategy'][k] = block
            out['espp'] = out['espp_by_strategy'].get('A') or next(iter(out['espp_by_strategy'].values()))      # the v2.3.7 key: the first (current-contributions) strategy
    if 'B' in strategies:
        out['gap'] = {h: X.explain_gap(inputs, scenario_values, strategies['A']['amounts'], strategies['B']['amounts'], h, espp=espp, employer=employer, fund_weights=fund_weights,
                                       label_a=strategies['A']['label'], label_b=strategies['B']['label'], method=sel['method'], evidence=evidence, user=user, policy=policy,
                                       method_label=SEL.METHOD_LABELS[sel['method']].lower()) for h in GAP_HORIZONS}
    prepared['label'] = L.METHOD_LABELS[sel['method']]
    out['holding_reconciliation'] = {sel['method']: A.holding_reconciliation(payload, strategies, prepared, fund_weights=fund_weights)}
    out['distribution_sensitivity'] = A.distribution_sensitivity(payload, strategies, evidence, policy=policy, research=research, fund_weights=fund_weights, scenario=sel['scenario'],
                                                                 method=sel['method'], user=user, scenario_values=scenario_values, prepared=prepared)
    if evidence and any(t in evidence for t in inputs):
        out['weighting_audit'] = A.weighting_audit(payload, strategies, evidence, policy=policy, research=research, fund_weights=fund_weights, scenario=sel['scenario'], scenario_values=scenario_values,
                                                   extra_inputs=hypo_inputs)
    return out


def merge_selection(report, sections):
    """A view of ``report`` for the selection ``sections`` were calculated for: the same lab, the selection-dependent sections replaced, and the
    application interpretation regenerated for that selection.  The input report is not modified."""
    view = dict(report)
    for k in SELECTION_KEYS:
        view.pop(k, None)
    view.update(sections)
    view['selection'] = dict(view['selection'], calculated_at=SNAP.utc_now())
    view['interpretation'] = application_interpretation(view)
    view['consistency'] = baseline_consistency(view)
    return view


SELECTION_KEYS = ('selection', 'stress', 'stress_comparison', 'stress_scenario', 'espp', 'espp_by_strategy', 'gap', 'holding_reconciliation', 'distribution_sensitivity', 'weighting_audit', 'analysis_method', 'interpretation', 'consistency')


def baseline_consistency(report):
    """Does every stress-test unstressed baseline equal the main comparison for the same strategy, method, scenario, horizon and treatment?"""
    lab = report.get('lab') or {}
    sel = report.get('selection') or {}
    runs = ((((lab.get('methods') or {}).get(sel.get('method')) or {}).get('scenarios') or {}).get(sel.get('scenario')) or {}).get('strategies') or {}
    rows, ok = [], True
    for key, block in (report.get('stress') or {}).items():
        for h, base in (block.get('baseline') or {}).items():
            main = (runs.get(key) or {}).get(h) or (runs.get(key) or {}).get(int(h)) or (runs.get(key) or {}).get(str(h))
            if not main:
                rows.append(dict(strategy=key, horizon=int(h), status='main comparison unavailable'))
                ok = False
                continue
            dv, di = base['ending_portfolio_value'] - main['ending_portfolio_value'], base['annual_dividend_income'] - main['annual_dividend_income']
            same = abs(dv) < 0.005 and abs(di) < 0.005
            ok &= same
            rows.append(dict(strategy=key, horizon=int(h), main_value=main['ending_portfolio_value'], baseline_value=base['ending_portfolio_value'], main_income=main['annual_dividend_income'],
                             baseline_income=base['annual_dividend_income'], status='match' if same else 'MISMATCH'))
    return dict(ok=ok, checked=len(rows), rows=rows, selection=sel.get('label'))


@L.memoized_calculation
def build_lab_package(payload, *, comparison_rows=None, settings=None, evidence=None, fund_weights=None, scenario=None, method=None, treatment=None, include_stress=True,
                      horizons=L.HORIZONS):
    from lab_settings import defaults
    inputs_captured_at = SNAP.utc_now()           # the inputs are frozen when the calculation STARTS; calculated_at (below) is when it finished, so the two differ by the calculation time
    settings = settings or defaults()
    requested = SEL.normalize(method or settings.get('method'), scenario or settings.get('scenario'), treatment or settings.get('distribution_treatment'))
    research = research_text_from_payload(payload)
    methods = ['uniform', 'evidence_based'] + (['user'] if settings.get('user_assumptions') else []) + ['equal_total_return']
    policy = settings.get('evidence_policy')
    strategies, issues, budget, check, hypo_inputs, hypo_weights = strategy_context(payload, comparison_rows, settings)
    raw_fund_weights = fund_weights
    fund_weights = dict(hypo_weights, **(fund_weights or {}))
    report = dict(schema_version=SCHEMA, hypothetical=True, budget_biweekly=budget, alternative_check=check, strategy_issues=issues, settings=dict(
        method=requested['method'], scenario=requested['scenario'], distribution_treatment=requested['treatment'], espp_options=settings.get('espp_options'),
        stress_config=settings.get('stress_config')))
    lab = L.run_lab(payload, strategies=strategies, methods=methods, horizons=horizons, evidence=evidence, user_assumptions=settings.get('user_assumptions') or None,
                    fund_weights=fund_weights, research_text=research, policy=policy, scenarios=SEL.scenarios_with_treatment(requested['treatment']),
                    hypothetical=settings.get('hypothetical'))
    report['lab'] = lab
    inputs, _missing = L.holding_inputs(payload.get('holdings'), payload.get('investor_profile') or {}, research)
    import sustainability_evidence as SUE
    manual = SUE.manual_for_review(settings.get('sustainability_evidence') or {}, inputs, evidence) if inputs and settings.get('sustainability_evidence') else None
    report['sustainability'] = DS.review(inputs, evidence, manual=manual or None) if inputs else None
    report['limitations'] = LIMITATIONS
    if lab['status'] != 'Calculated':
        report['status'] = lab['status']
        report['selection'] = dict(requested, label=SEL.label(requested))
        return report
    report['status'] = 'Calculated'
    chosen, fallback = _method_for_analysis(lab, requested['method'])
    effective = dict(requested, method=chosen)
    espp, employer, _reason = L.employer_setup(payload, inputs)
    with_employer = dict(inputs)
    if employer and employer['ticker'] not in with_employer:          # a closed (zero-share) employer position still has history worth showing
        with_employer[employer['ticker']] = dict(value=0.0, income=0.0, kind='employer_stock', kind_basis='saved employer ticker (no shares currently held)')
    with_hypothetical = dict(with_employer, **hypo_inputs)
    report['evidence_matrix'] = DS.evidence_matrix(with_hypothetical, evidence, user=settings.get('user_assumptions'), manual=manual or None)
    report['evidence_summary'] = evidence_summary(with_hypothetical, evidence)
    report['evidence_limitation'] = DS.evidence_limitation(report['evidence_matrix'], [e for e in ((settings.get('sustainability_evidence') or {}).get('entries') or []) if e.get('verification_status') != 'superseded'])
    sections = build_selection_sections(payload, comparison_rows=comparison_rows, settings=settings, evidence=evidence, fund_weights=raw_fund_weights, selection=effective, include_stress=include_stress)
    sections['selection'] = dict(sections['selection'], requested_method=requested['method'], fallback_reason=fallback)
    report.update(sections)
    if evidence and any(t in evidence for t in inputs):
        report['weight_sensitivity'] = weight_sensitivity(payload, strategies, evidence, fund_weights=fund_weights, research=research, settings=settings, treatment=effective['treatment'],
                                                          hypothetical=settings.get('hypothetical'))
    report['diagnostics'] = build_diagnostics(report, evidence, manual, effective)
    report['interpretation'] = application_interpretation(report)
    report['consistency'] = baseline_consistency(report)
    report['snapshot'] = SNAP.capture(payload, strategies=strategies, budget=budget, settings=settings, evidence=evidence, fund_weights=fund_weights,      # immutable copy of every input of this calculation
                                      hypothetical=settings.get('hypothetical'), issues=issues, captured_at=inputs_captured_at)
    report['selection'] = dict(report['selection'], calculated_at=SNAP.utc_now())
    return report


def build_diagnostics(report, evidence, manual, selection=None):
    """Distribution-sustainability diagnostics (v2.3.8) for EVERY method and scenario (they are cheap, pure functions of the calculated lab), keyed ``method|scenario``.
    They report where an assumption exceeds what the stored history supports; they never cap, reduce or hide a calculated figure."""
    import lab_diagnostics as D
    out = {}
    for method, mblock in ((report.get('lab') or {}).get('methods') or {}).items():
        for scenario, block in (mblock.get('scenarios') or {}).items():
            ledger, strategies = block.get('assumptions') or {}, block.get('strategies') or {}
            horizons = tuple(h for h in (5, 10, 20) if any(h in (v or {}) or str(h) in (v or {}) for v in strategies.values())) or (5, 10, 20)
            warnings, skipped = D.diagnose_with_skips(ledger, evidence or {}, strategies, manual=manual or None, horizons=horizons)
            out['%s|%s' % (method, scenario)] = dict(method=method, scenario=scenario, warnings=warnings, skipped=skipped, summary=D.summarize(warnings),
                                                     assumption_effects={t: D.explain_assumption_effect(row, (evidence or {}).get(t)) for t, row in sorted(ledger.items())})
    return dict(by_selection=out, note='Diagnostics report where an assumption exceeds what the stored history supports. They never cap, reduce or hide any calculated figure; thresholds are application diagnostics, not market rules.')


LIMITATIONS = (
    'Every figure is a hypothetical projection from the assumptions shown; none is a forecast, a guarantee or advice, and no probability is attached to any scenario.',
    'The 50% ceiling on how far stored history may move an assumption (and the years/20 credibility weight) is an APPLICATION modelling assumption, not a documented financial standard.',
    'Historical price and distribution growth are observations from provider data; they are not assumed to continue. The sensitivity table shows how much the weighting matters.',
    'A recorded distribution cut caps later distribution growth at 0% only under the stated cut policy (an application assumption); it does not predict permanent zero growth.',
    'Sustainability coverage metrics (earnings, free cash flow, FFO/AFFO, return of capital, fund composition) are not retrieved by the application; where unavailable no sustainability conclusion can be drawn, and no issuer evidence in this report is independently authenticated.',
    'Fund look-through weights are today\'s provider weights applied to the future; taxes, fees, transaction costs, sale eligibility and ESPP holding rules are not modelled unless entered.',
    'Fixed-rate bond funds respond to rate stress only when you supply a duration; cash held (retained distributions, sale proceeds, stopped ESPP dollars) earns nothing.',
    'Provider history is not independently verified; splits and spin-offs are restated by the provider and noted per security.',
    'Evidence classes: the application cannot authenticate a second-party reviewer and cannot inspect any document a review cites. "Owner-attested" is the owner\'s own statement; "second-party review recorded" '
    'is a record that a named other person reviewed a document (identified by SHA-256) and is not authenticated; "provider-reported" figures are not verified by the application; no figure in this report is independently authenticated.',
    'Modelled distribution income is a projection from assumed growth rates, never verified or sustainable income: where coverage evidence is unavailable, or only owner-entered, a distribution is not shown to be sustainable, and a very high modelled yield is a warning to examine, not a result to rely on.')


def evidence_summary(inputs, evidence):
    """Per held security: what history is stored, where it came from, how fresh it is and what is missing."""
    import security_evidence as V
    rows = []
    for ticker in sorted(inputs):
        record = (evidence or {}).get(ticker)
        if not record:
            rows.append(dict(ticker=ticker, stored=False, missing=['No stored history for this security: its evidence-based assumptions equal the uniform scenario values (uniform fallback).']))
            continue
        missing = []
        if record.get('price_cagr') is None:
            missing.append(record.get('price_cagr_reason') or 'No price growth estimate.')
        if record.get('dividend_cagr') is None:
            missing.append(record.get('dividend_cagr_reason') or 'No distribution growth estimate.')
        if not record.get('complete_dividend_years'):
            missing.append('No complete calendar year of distributions.')
        rows.append(dict(ticker=ticker, stored=True, source=record.get('source'), period_requested=record.get('period_requested'), retrieved_at=record.get('retrieved_at'),
                         freshness=V.freshness(record), first_date=record.get('first_date'), last_date=record.get('last_date'), years_of_prices=record.get('years_of_prices'),
                         complete_dividend_years=record.get('complete_dividend_years'), price_cagr=record.get('price_cagr'), total_return_cagr_derived=record.get('total_return_cagr_derived'),
                         dividend_cagr=record.get('dividend_cagr'), distribution_reductions=record.get('distribution_reductions'), reductions_detail=record.get('reductions_detail'),
                         suspensions=record.get('suspensions'), distribution_cv=record.get('distribution_cv'), windows=record.get('windows'), splits=record.get('splits'),
                         timing_normalized_years=record.get('timing_normalized_years'), last_refresh_failure=record.get('last_refresh_failure'), missing=missing))
    return rows


SENSITIVITY_WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0)
SENSITIVITY_HORIZONS = (5, 10, 20)


def weight_sensitivity(payload, strategies, evidence, *, fund_weights=None, research=None, settings=None, treatment='reinvest', hypothetical=None):
    """SENSITIVITY scenarios, not predictions: the same evidence-based projection with the historical weighting fixed at 0/25/50/75/100% for every security
    (the default rule is years/20 capped at 50%), plus the cut-policy variants at the default weighting."""
    base_policy = dict((settings or {}).get('evidence_policy') or {})
    variants = [('weight_%d' % round(w * 100), dict(base_policy, history_weight=w), '%d%% historical weighting' % round(w * 100)) for w in SENSITIVITY_WEIGHTS]
    variants += [('default_rule', dict(base_policy, history_weight=None), 'Default rule (years/20, at most 50%)'),
                 ('cut_any', dict(base_policy, history_weight=None, cut_policy='cap_zero_any'), 'Default weighting; any recorded cut caps growth at 0%'),
                 ('cut_none', dict(base_policy, history_weight=None, cut_policy='none'), 'Default weighting; cuts never cap growth')]
    out = []
    for key, policy, label in variants:
        lab = L.run_lab(payload, strategies=strategies, methods=('evidence_based',), horizons=SENSITIVITY_HORIZONS, evidence=evidence, fund_weights=fund_weights,
                        research_text=research, policy=policy, scenarios=SEL.scenarios_with_treatment(treatment), hypothetical=hypothetical)
        method = (lab.get('methods') or {}).get('evidence_based') or {}
        results = {}
        for name, block in (method.get('scenarios') or {}).items():
            results[name] = {k: {h: dict(ending_value=v['ending_portfolio_value'], annual_income=v['annual_dividend_income'])
                                 for h, v in runs.items()} for k, runs in (block.get('strategies') or {}).items()}
        out.append(dict(key=key, label=label, policy=policy, results=results, sensitivity=True))
    return dict(label='Historical-weighting sensitivity (sensitivity scenarios, not predictions)', horizons=list(SENSITIVITY_HORIZONS), variants=out)


# ----------------------------------------------------------------------------------------------------------------------
# Application-generated interpretation (deterministic; labelled as such; never AI output)
# ----------------------------------------------------------------------------------------------------------------------
def _money(value):
    return '${:,.0f}'.format(value) if value is not None else 'unavailable'


def _pct(a, b):
    if not b:
        return 'n/a'
    change = round((a / b - 1) * 100, 1)
    return '%+.1f%%' % change if change else '0.0%'


def application_interpretation(report, scenario=None, horizon=20):
    """Plain-English statements computed from the numbers above, for the report's selection (method, scenario, distribution treatment).  They describe the
    modelled difference between strategies and the assumptions that drive it; they are not recommendations, forecasts or AI interpretations."""
    lab = report.get('lab') or {}
    sel = report.get('selection') or {}
    method = sel.get('method') or 'uniform'
    scenario = scenario or sel.get('scenario') or 'Moderate'
    block = (lab.get('methods') or {}).get(method) or {}
    runs = ((block.get('scenarios') or {}).get(scenario) or {}).get('strategies') or {}
    if 'A' not in runs or horizon not in runs['A']:
        return []
    method_name = SEL.METHOD_LABELS.get(method, method)
    treatment = SEL.TREATMENT_LABELS.get(sel.get('treatment') or 'reinvest', '').lower()
    labels = {k: v['label'] for k, v in lab['strategies'].items()}
    statements = []
    a = runs['A'][horizon]
    for key in [k for k in runs if k != 'A']:
        if horizon not in runs[key]:
            continue
        b = runs[key][horizon]
        statements.append('Under %s, %s scenario assumptions (%s) after %d years, "%s" ends at %s versus %s for "%s" (%s) with annual dividend income of %s versus %s (%s).' % (
            method_name, scenario, treatment, horizon, labels[key], _money(b['ending_portfolio_value']), _money(a['ending_portfolio_value']), labels['A'], _pct(b['ending_portfolio_value'], a['ending_portfolio_value']),
            _money(b['annual_dividend_income']), _money(a['annual_dividend_income']), _pct(b['annual_dividend_income'], a['annual_dividend_income'])))
        statements.append('Concentration at %d years: top-three income sources %.0f%% versus %.0f%%; largest holding %.0f%% versus %.0f%%; largest sector %s versus %s; employer exposure %s versus %s.' % (
            horizon, b['top3_income_pct'] or 0, a['top3_income_pct'] or 0, b['top_holding_pct'] or 0, a['top_holding_pct'] or 0,
            ('%s %.1f%%' % (b.get('top_sector'), b['top_sector_pct'])) if b.get('top_sector_pct') is not None else 'n/a',
            ('%s %.1f%%' % (a.get('top_sector'), a['top_sector_pct'])) if a.get('top_sector_pct') is not None else 'n/a',
            '%.1f%%' % b['employer_exposure_pct'] if b['employer_exposure_pct'] is not None else 'n/a',
            '%.1f%%' % a['employer_exposure_pct'] if a['employer_exposure_pct'] is not None else 'n/a'))
    gap = (report.get('gap') or {}).get(horizon)
    if gap:
        diagnostic = next((r for r in gap['rows'] if r['name'] == 'Equal total return diagnostic'), None)
        flat = next((r for r in gap['rows'] if r['name'].startswith('Every security starts')), None)
        top = max(gap['ticker_attribution'], key=lambda r: abs(r['value_gap_contribution']))
        if diagnostic and diagnostic['share_of_baseline_gap_removed_pct'] is not None:
            if method == 'uniform':
                statements.append('About %.0f%% of the modelled value gap disappears when every security is given the same total return, so most of it comes from uniform growth rewarding higher starting yields, not from a view that any security will perform better.' % diagnostic['share_of_baseline_gap_removed_pct'])
            else:
                statements.append('About %.0f%% of the modelled value gap (under %s assumptions) disappears when every security is given the same total return (a diagnostic comparison, not a projection): that share comes from the return and yield differences the assumptions give each security, not from a forecast.' % (diagnostic['share_of_baseline_gap_removed_pct'], method_name.lower()))
        if flat and abs(flat['value_gap']) < 1 and method == 'uniform':
            statements.append('With identical starting yields the two strategies produce the same result: under uniform assumptions every difference traces to the yields of the securities that receive the contributions.')
        statements.append('The single largest contributor to the gap is %s (%.1f%% starting yield): %s of the %s difference.' % (
            top['ticker'], top['starting_yield_pct'] or 0, _money(top['value_gap_contribution']), _money(gap['rows'][0]['value_gap'])))
    spread = []
    for name, scenario_run in (block.get('scenarios') or {}).items():
        r = (scenario_run.get('strategies') or {}).get('A', {}).get(horizon)
        if r:
            spread.append((name, r['ending_portfolio_value']))
    if len(spread) > 1:
        statements.append('Across the Conservative, Moderate and Optimistic scenarios (%s) the current strategy ends between %s and %s at %d years: the choice of growth assumptions moves the result more than most contribution changes.' % (
            method_name.lower(), _money(min(v for _, v in spread)), _money(max(v for _, v in spread)), horizon))
    evidence = (lab.get('methods') or {}).get('evidence_based') or {}
    coverage = (evidence.get('evidence_coverage') or {})
    if evidence and not coverage.get('securities_with_security_specific_assumptions'):
        statements.append('No security has stored price or distribution history (provider-reported, not verified by the application), so the evidence-based method currently equals the uniform method. Refresh security evidence on the Analysis page to populate it.')
    elif coverage:
        statements.append('%d of %d securities have stored provider history (not verified by the application) that adjusts their evidence-based assumptions (never more than half-way from the scenario value).' % (
            coverage['securities_with_security_specific_assumptions'], coverage['securities']))
    sustain = report.get('sustainability') or {}
    if (sustain.get('portfolio') or {}).get('flagged'):
        p = sustain['portfolio']
        statements.append('Income dependency: the top three income sources (%s) produce %.0f%% of income. That is concentration, not a judgement of any issuer.' % (', '.join(p['top3_tickers']), p['top3_income_pct']))
    limitation = report.get('evidence_limitation')
    if limitation:
        statements.append(limitation['text'])
    statements.append('These statements are generated by the application from the calculations above. They are hypothetical, are not forecasts and are not investment advice.')
    return statements


def current_strategy_baseline(payload):
    """A few application-calculated numbers about the CURRENT saved strategy for the interpretation request (Moderate, uniform, ESPP included).

    The recommended allocation only exists once the final response is accepted, so its projections are calculated locally afterwards.
    Returns {} when anything needed is missing (never zeros)."""
    try:
        inputs, missing = L.holding_inputs(payload.get('holdings'), payload.get('investor_profile') or {})
        if missing or not inputs:
            return {}
        strategies, _check, _budget = L.strategy_inputs(payload)
        espp, employer, _reason = L.employer_setup(payload, inputs)
        scenario = L.SCENARIOS['Moderate']
        assumptions = L.resolve_assumptions(inputs, scenario, 'uniform')
        emp = None
        if employer and employer['ticker'] not in inputs:
            stub = {employer['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')}
            emp = dict(employer, assumption=L.resolve_assumptions(stub, scenario, 'uniform', employer_yield=employer['yield'])[employer['ticker']])
        result, _ = L.project(inputs, assumptions, strategies['A']['amounts'], scenario, (20,), espp=espp, employer=emp)
        snap = result[20]
        return dict(basis='Moderate uniform growth, 20 years', value=round(snap['ending_portfolio_value']), annual_income=round(snap['annual_dividend_income']))
    except Exception:                                                                    # noqa: BLE001
        return {}


def sustainability_only(payload, evidence=None):
    """Insights/Health: the type-specific dividend sustainability review alone (no projections are run). Unavailable evidence stays unavailable."""
    research = research_text_from_payload(payload)
    inputs, _missing = L.holding_inputs(payload.get('holdings'), payload.get('investor_profile') or {}, research)
    return dict(status='Calculated' if inputs else 'Unavailable', sustainability=DS.review(inputs, evidence) if inputs else None)
