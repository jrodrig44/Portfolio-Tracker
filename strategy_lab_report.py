"""One call that assembles everything the Strategy Lab shows and exports (v2.3.6).

Used by the AI-assessment sidecar (calculated locally, after the validated response) and by the Analysis page (live, from the
current holdings and the owner's saved lab settings).  Deterministic and offline: no provider, no Yahoo, no AI request.
"""
from __future__ import annotations

import strategy_lab as L
import strategy_stress as X
import dividend_sustainability as DS
import scenario_engine as E
import strategy_lab_audit as A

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
    """The method used for stress tests, ESPP policies and gap analysis: the requested one when it can be calculated, else uniform."""
    method = lab['methods'].get(requested)
    if method and method.get('status') == 'Calculated':
        return requested
    return 'uniform'


def build_lab_package(payload, *, comparison_rows=None, settings=None, evidence=None, fund_weights=None, scenario='Moderate', include_stress=True,
                      horizons=L.HORIZONS):
    from lab_settings import defaults
    settings = settings or defaults()
    research = research_text_from_payload(payload)
    methods = ['uniform', 'evidence_based'] + (['user'] if settings.get('user_assumptions') else []) + ['equal_total_return']
    policy = settings.get('evidence_policy')
    strategies, check, budget = L.strategy_inputs(payload, comparison_rows, settings.get('user_amounts'))
    report = dict(schema_version=SCHEMA, hypothetical=True, budget_biweekly=budget, alternative_check=check, settings=dict(
        method=settings.get('method'), scenario=scenario, espp_options=settings.get('espp_options'), stress_config=settings.get('stress_config')))
    lab = L.run_lab(payload, strategies=strategies, methods=methods, horizons=horizons, evidence=evidence, user_assumptions=settings.get('user_assumptions') or None,
                    fund_weights=fund_weights, research_text=research, policy=policy)
    report['lab'] = lab
    inputs, _missing = L.holding_inputs(payload.get('holdings'), payload.get('investor_profile') or {}, research)
    report['sustainability'] = DS.review(inputs, evidence) if inputs else None
    report['limitations'] = LIMITATIONS
    if lab['status'] != 'Calculated':
        report['status'] = lab['status']
        return report
    report['status'] = 'Calculated'
    chosen = _method_for_analysis(lab, settings.get('method') or 'uniform')
    report['analysis_method'] = chosen
    scenario_values = L.SCENARIOS.get(scenario) or L.SCENARIOS['Moderate']
    espp, employer, _reason = L.employer_setup(payload, inputs)
    with_employer = dict(inputs)
    if employer and employer['ticker'] not in with_employer:          # a closed (zero-share) employer position still has history worth showing
        with_employer[employer['ticker']] = dict(value=0.0, income=0.0, kind='employer_stock', kind_basis='saved employer ticker (no shares currently held)')
    report['evidence_matrix'] = DS.evidence_matrix(with_employer, evidence, user=settings.get('user_assumptions'))
    report['evidence_summary'] = evidence_summary(with_employer, evidence)
    emp = None
    if employer and employer['ticker'] not in inputs:
        stub = {employer['ticker']: dict(value=0.0, income=0.0, kind='employer_stock')}
        emp = dict(employer, assumption=L.resolve_assumptions(stub, scenario_values, chosen, evidence=evidence, user=settings.get('user_assumptions'),
                                                              employer_yield=employer['yield'])[employer['ticker']])
    elif employer:
        emp = employer
    assumptions = L.resolve_assumptions(inputs, scenario_values, chosen, evidence=evidence, user=settings.get('user_assumptions'))
    base_amounts = strategies['A']['amounts']
    if include_stress:
        definitions = X.stress_definitions(inputs, settings.get('stress_config'), user=settings.get('user_assumptions'), employer=employer)
        report['stress'] = {key: X.run_stress(inputs, assumptions, item['amounts'], scenario_values, STRESS_HORIZONS, definitions, espp=espp, employer=emp, fund_weights=fund_weights)
                            for key, item in strategies.items() if key in ('A', 'B', 'C')}
        report['stress_scenario'] = dict(name=scenario, method=chosen)
        if espp:
            options = settings.get('espp_options') or {}
            report['espp'] = X.espp_comparison_lenses(inputs, scenario_values, base_amounts, STRESS_HORIZONS, espp=espp, employer=employer, fund_weights=fund_weights,
                                                      retain_pct=options.get('retain_pct', 50.0), hold_months=options.get('hold_months', 0), cost_pct=options.get('cost_pct', 0.0),
                                                      tax_pct=options.get('tax_pct', 0.0))
            report['espp']['scenario'] = scenario
    if 'B' in strategies:
        report['gap'] = {h: X.explain_gap(inputs, scenario_values, strategies['A']['amounts'], strategies['B']['amounts'], h, espp=espp, employer=employer, fund_weights=fund_weights,
                                          label_a=strategies['A']['label'], label_b=strategies['B']['label']) for h in GAP_HORIZONS}
    if evidence and any(t in evidence for t in inputs):
        report['weight_sensitivity'] = weight_sensitivity(payload, strategies, evidence, fund_weights=fund_weights, research=research, settings=settings)
    audit_policy = settings.get('evidence_policy')
    report['holding_reconciliation'] = {}
    for method in ('uniform', 'evidence_based'):
        prepared = A.prepare(payload, method, scenario if scenario in L.SCENARIOS else 'Moderate', evidence=evidence, policy=audit_policy, research=research)
        if prepared:
            prepared['label'] = L.METHOD_LABELS[method]
            report['holding_reconciliation'][method] = A.holding_reconciliation(payload, strategies, prepared, fund_weights=fund_weights)
    if evidence and any(t in evidence for t in inputs):
        report['weighting_audit'] = A.weighting_audit(payload, strategies, evidence, policy=audit_policy, research=research, fund_weights=fund_weights,
                                                      scenario=scenario if scenario in L.SCENARIOS else 'Moderate')
        report['distribution_sensitivity'] = A.distribution_sensitivity(payload, strategies, evidence, policy=audit_policy, research=research, fund_weights=fund_weights,
                                                                        scenario=scenario if scenario in L.SCENARIOS else 'Moderate')
    report['interpretation'] = application_interpretation(report)
    return report


LIMITATIONS = (
    'Every figure is a hypothetical projection from the assumptions shown; none is a forecast, a guarantee or advice, and no probability is attached to any scenario.',
    'The 50% ceiling on how far stored history may move an assumption (and the years/20 credibility weight) is an APPLICATION modelling assumption, not a documented financial standard.',
    'Historical price and distribution growth are observations from provider data; they are not assumed to continue. The sensitivity table shows how much the weighting matters.',
    'A recorded distribution cut caps later distribution growth at 0% only under the stated cut policy (an application assumption); it does not predict permanent zero growth.',
    'Sustainability coverage metrics (earnings, free cash flow, FFO/AFFO, return of capital, fund composition) are not retrieved by the application; where unavailable no sustainability conclusion is verified.',
    'Fund look-through weights are today\'s provider weights applied to the future; taxes, fees, transaction costs, sale eligibility and ESPP holding rules are not modelled unless entered.',
    'Fixed-rate bond funds respond to rate stress only when you supply a duration; cash held (retained distributions, sale proceeds, stopped ESPP dollars) earns nothing.',
    'Provider history is not independently verified; splits and spin-offs are restated by the provider and noted per security.')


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


def weight_sensitivity(payload, strategies, evidence, *, fund_weights=None, research=None, settings=None):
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
                        research_text=research, policy=policy)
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
    return '%+.1f%%' % ((a / b - 1) * 100) if b else 'n/a'


def application_interpretation(report, scenario='Moderate', horizon=20):
    """Plain-English statements computed from the numbers above.  They describe the modelled difference between strategies and the
    assumptions that drive it; they are not recommendations, forecasts or AI interpretations."""
    lab = report.get('lab') or {}
    uniform = (lab.get('methods') or {}).get('uniform') or {}
    runs = ((uniform.get('scenarios') or {}).get(scenario) or {}).get('strategies') or {}
    if 'A' not in runs or horizon not in runs['A']:
        return []
    labels = {k: v['label'] for k, v in lab['strategies'].items()}
    statements = []
    a = runs['A'][horizon]
    for key in ('B', 'C'):
        if key not in runs or horizon not in runs[key]:
            continue
        b = runs[key][horizon]
        statements.append('Under uniform %s assumptions after %d years, "%s" ends at %s versus %s for "%s" (%s) with annual dividend income of %s versus %s (%s).' % (
            scenario, horizon, labels[key], _money(b['ending_portfolio_value']), _money(a['ending_portfolio_value']), labels['A'], _pct(b['ending_portfolio_value'], a['ending_portfolio_value']),
            _money(b['annual_dividend_income']), _money(a['annual_dividend_income']), _pct(b['annual_dividend_income'], a['annual_dividend_income'])))
        statements.append('Concentration at %d years: top-three income sources %.0f%% versus %.0f%%; largest holding %.0f%% versus %.0f%%; employer exposure %s versus %s.' % (
            horizon, b['top3_income_pct'] or 0, a['top3_income_pct'] or 0, b['top_holding_pct'] or 0, a['top_holding_pct'] or 0,
            '%.1f%%' % b['employer_exposure_pct'] if b['employer_exposure_pct'] is not None else 'n/a',
            '%.1f%%' % a['employer_exposure_pct'] if a['employer_exposure_pct'] is not None else 'n/a'))
    gap = (report.get('gap') or {}).get(horizon)
    if gap:
        diagnostic = next((r for r in gap['rows'] if r['name'] == 'Equal total return diagnostic'), None)
        flat = next((r for r in gap['rows'] if r['name'].startswith('Every security starts')), None)
        top = max(gap['ticker_attribution'], key=lambda r: abs(r['value_gap_contribution']))
        if diagnostic and diagnostic['share_of_baseline_gap_removed_pct'] is not None:
            statements.append('About %.0f%% of the modelled value gap disappears when every security is given the same total return, so most of it comes from uniform growth rewarding higher starting yields, not from a view that any security will perform better.' % diagnostic['share_of_baseline_gap_removed_pct'])
        if flat and abs(flat['value_gap']) < 1:
            statements.append('With identical starting yields the two strategies produce the same result: under uniform assumptions every difference traces to the yields of the securities that receive the contributions.')
        statements.append('The single largest contributor to the gap is %s (%.1f%% starting yield): %s of the %s difference.' % (
            top['ticker'], top['starting_yield_pct'] or 0, _money(top['value_gap_contribution']), _money(gap['rows'][0]['value_gap'])))
    spread = []
    for name, scenario_run in (uniform.get('scenarios') or {}).items():
        r = (scenario_run.get('strategies') or {}).get('A', {}).get(horizon)
        if r:
            spread.append((name, r['ending_portfolio_value']))
    if len(spread) > 1:
        statements.append('Across the Conservative, Moderate and Optimistic scenarios the current strategy ends between %s and %s at %d years: the choice of growth assumptions moves the result more than most contribution changes.' % (
            _money(min(v for _, v in spread)), _money(max(v for _, v in spread)), horizon))
    evidence = (lab.get('methods') or {}).get('evidence_based') or {}
    coverage = (evidence.get('evidence_coverage') or {})
    if evidence and not coverage.get('securities_with_security_specific_assumptions'):
        statements.append('No security has verified price or distribution history stored, so the evidence-based method currently equals the uniform method. Refresh security evidence on the Analysis page to populate it.')
    elif coverage:
        statements.append('%d of %d securities have verified history that adjusts their assumptions (never more than half-way from the scenario value).' % (
            coverage['securities_with_security_specific_assumptions'], coverage['securities']))
    sustain = report.get('sustainability') or {}
    if (sustain.get('portfolio') or {}).get('flagged'):
        p = sustain['portfolio']
        statements.append('Income dependency: the top three income sources (%s) produce %.0f%% of income. That is concentration, not a judgement of any issuer.' % (', '.join(p['top3_tickers']), p['top3_income_pct']))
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
