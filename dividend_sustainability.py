"""Security-type-specific dividend sustainability review (v2.3.6; v2.3.8 can also show manual issuer evidence, see ``sustainability_evidence``).

Principles
* A different question is asked of each kind of security: REITs are not judged by earnings payout ratios, funds are not judged like
  operating companies, covered-call and floating-rate funds are expected to have variable distributions.
* ``unavailable`` (no evidence) is never reported as ``unfavorable`` (evidence of weakness) and never as ``favorable``.
* Only observed, sourced values are used.  Nothing is estimated.  The review reports evidence; it does not forecast and it is not advice.
* No new data provider and no AI request: inputs are the stored price/distribution history, optional coverage metrics that other
  parts of the application already hold, and the saved holdings.
"""
from __future__ import annotations

from financial_calculation_common import number

STATUS_ORDER = ('unfavorable', 'caution', 'favorable', 'informational', 'not_applicable', 'unavailable')
DEPENDENCY_SINGLE_PCT = 25.0
DEPENDENCY_TOP3_PCT = 60.0
HIGH_VARIABILITY_CV = 0.25

METHODS = {
    'stock': 'Operating company: distribution history, earnings payout, free-cash-flow coverage, balance-sheet strength.',
    'employer_stock': 'Operating company (employer): distribution history, earnings payout, free-cash-flow coverage.',
    'reit': 'REIT: distribution history and AFFO/FFO coverage, leverage and return of capital. Earnings payout ratios are NOT used for REITs.',
    'equity_fund': 'Equity fund: distribution history and consistency, distribution composition and return of capital. No company payout ratio applies.',
    'covered_call_fund': 'Covered-call fund: distribution variability is inherent to the strategy; judged on distribution composition, NAV trend against distributions and total return.',
    'bond_fund': 'Bond fund: distribution consistency and interest-rate and credit sensitivity; coverage ratios do not apply.',
    'floating_rate_bond_fund': 'Floating-rate bond fund: distributions follow short-term rates by design; judged on rate sensitivity, credit quality and NAV stability.',
    'unclassified': 'Unclassified security: only history-based indicators can be shown.',
}


def _indicator(name, status, value=None, detail='', source=None):
    return dict(name=name, status=status, value=value, detail=detail, source=source)


def _history_indicators(kind, record):
    out = []
    source = (record or {}).get('source')
    if not record:
        return [_indicator('Distribution history', 'unavailable', detail='No stored distribution history. Use "Refresh security evidence" on the Analysis page.'),
                _indicator('Distribution growth', 'unavailable'), _indicator('Distribution reductions', 'unavailable')]
    years = record.get('complete_dividend_years') or 0
    if record.get('dividend_cagr') is None:
        out.append(_indicator('Distribution growth', 'unavailable', detail=record.get('dividend_cagr_reason') or 'Insufficient history.', source=source))
    else:
        g = record['dividend_cagr']
        status = 'favorable' if g >= 0 else 'caution'
        out.append(_indicator('Distribution growth', status, g, 'Compound annual change in calendar-year distributions over %d complete years. Historical, not a forecast.' % years, source))
    cuts = record.get('distribution_reductions')
    if record.get('complete_dividend_years', 0) >= 2:
        out.append(_indicator('Distribution reductions', 'unfavorable' if cuts else 'favorable', cuts,
                              ('%d year-over-year reduction(s) of more than 5%%; latest in %s.' % (cuts, record.get('last_reduction_year'))) if cuts else 'No reduction of more than 5% in the stored history.', source))
    else:
        out.append(_indicator('Distribution reductions', 'unavailable', detail='Fewer than two complete years of distributions.', source=source))
    pay = record.get('payment_years') or 0
    out.append(_indicator('Payment history', 'informational' if pay else 'unavailable', pay, '%d calendar years with a recorded distribution.' % pay if pay else 'No payments recorded in the stored window.', source))
    cv = record.get('distribution_cv')
    if cv is None:
        out.append(_indicator('Distribution volatility', 'unavailable', source=source))
    elif kind in ('covered_call_fund', 'floating_rate_bond_fund'):
        out.append(_indicator('Distribution volatility', 'informational', cv, 'Coefficient of variation of annual distributions. Variability is expected for this fund type; it is not by itself adverse.', source))
    else:
        out.append(_indicator('Distribution volatility', 'caution' if cv > HIGH_VARIABILITY_CV else 'favorable', cv, 'Coefficient of variation of annual distributions (above %.0f%% is flagged).' % (HIGH_VARIABILITY_CV * 100), source))
    return out


def _coverage_indicators(kind, coverage):
    coverage = coverage or {}
    out = []

    def ratio(name, key, favorable_below, unfavorable_above, detail):
        value = number(coverage.get(key))
        if value is None:
            out.append(_indicator(name, 'unavailable', detail='Not supplied to the application.'))
        else:
            status = 'unfavorable' if value > unfavorable_above else 'favorable' if value <= favorable_below else 'caution'
            out.append(_indicator(name, status, value, detail, coverage.get('source')))

    if kind in ('stock', 'employer_stock'):
        ratio('Earnings payout ratio', 'payout_ratio', .6, 1.0, 'Distributions divided by earnings.')
        ratio('Free-cash-flow payout', 'fcf_payout', .7, 1.0, 'Distributions divided by free cash flow.')
        ratio('Debt and interest coverage', 'debt_service_pressure', .3, .6, 'Higher values indicate more debt-service pressure.')
    elif kind == 'reit':
        out.append(_indicator('Earnings payout ratio', 'not_applicable', detail='Not meaningful for REITs because depreciation distorts earnings; AFFO/FFO is used instead.'))
        ratio('AFFO payout', 'affo_payout', .85, 1.0, 'Distributions divided by adjusted funds from operations.')
        ratio('FFO payout', 'ffo_payout', .85, 1.0, 'Distributions divided by funds from operations.')
        ratio('Leverage', 'debt_to_assets', .4, .6, 'Debt relative to assets.')
        ratio('Return of capital share', 'return_of_capital_pct', .2, .5, 'Share of distributions classified as return of capital.')
    elif kind in ('equity_fund', 'covered_call_fund'):
        out.append(_indicator('Company payout ratios', 'not_applicable', detail='A fund pays out what its holdings distribute; company payout ratios do not apply.'))
        ratio('Return of capital share', 'return_of_capital_pct', .2, .5, 'Share of distributions classified as return of capital (verified composition needed).')
    elif kind in ('bond_fund', 'floating_rate_bond_fund'):
        out.append(_indicator('Coverage ratios', 'not_applicable', detail='Coverage ratios do not apply to bond funds.'))
        ratio('Credit quality pressure', 'credit_pressure', .2, .5, 'Share of holdings below investment grade (verified composition needed).')
        d = number(coverage.get('duration_years'))
        out.append(_indicator('Interest-rate sensitivity (duration)', 'informational' if d is not None else 'unavailable', d,
                              'Approximate price change per 1% rate move.' if d is not None else 'Duration is not available; fixed-rate bond fund rate stress is therefore unsupported.'))
    return out


def _nav_indicator(kind, yield_pct, record):
    if kind not in ('covered_call_fund', 'equity_fund', 'bond_fund', 'floating_rate_bond_fund', 'reit') or not record or record.get('price_cagr') is None:
        return []
    price = record['price_cagr']
    if price < 0 and yield_pct is not None and yield_pct >= 5:
        return [_indicator('Price trend against distributions', 'caution', price,
                           'Unadjusted price fell %.1f%% a year while distributing %.1f%%: part of the distribution may have been funded from principal. Verified composition is needed to confirm.' % (-price * 100, yield_pct),
                           record.get('source'))]
    return [_indicator('Price trend against distributions', 'informational', price, 'Unadjusted price change per year over the stored history; total return also includes distributions.', record.get('source'))]


def overall(indicators):
    """Evidence summary.  Unavailable evidence never counts for or against."""
    statuses = [i['status'] for i in indicators]
    if 'unfavorable' in statuses:
        return 'Adverse evidence found'
    if 'caution' in statuses:
        return 'Caution flagged'
    if statuses.count('favorable') >= 2:
        return 'Evidence supportive (not a guarantee)'
    if 'favorable' in statuses:
        return 'Limited supportive evidence'
    return 'Insufficient evidence'


def review(inputs, evidence=None, coverage=None, income_total=None, manual=None):
    """Per-security rows plus portfolio income dependency.  ``inputs`` as produced by ``strategy_lab.holding_inputs``.

    ``manual`` (v2.3.8, ``sustainability_evidence.manual_for_review``) adds a ``type_metrics`` list to the rows of securities that have manual issuer evidence.
    It never changes an indicator, status or summary, and without it the output is identical to v2.3.7."""
    income_total = income_total if income_total is not None else sum(i['income'] or 0 for i in inputs.values())
    rows = []
    for ticker, item in sorted(inputs.items()):
        kind = item['kind']
        record = (evidence or {}).get(ticker)
        value, income = item['value'], item['income']
        yield_pct = income / value * 100 if value and income is not None else None
        indicators = _history_indicators(kind, record) + _coverage_indicators(kind, (coverage or {}).get(ticker)) + _nav_indicator(kind, yield_pct, record)
        share = (income or 0) / income_total * 100 if income_total else None
        if share is not None:
            indicators.append(_indicator('Income dependency', 'caution' if share >= DEPENDENCY_SINGLE_PCT else 'informational', share,
                                         'Share of portfolio income. Flagged at %.0f%% or more; this is concentration, not a judgement of the issuer.' % DEPENDENCY_SINGLE_PCT))
        summary = overall(indicators)
        coverage_missing = any(i['status'] == 'unavailable' and i['name'] in ('Earnings payout ratio', 'Free-cash-flow payout', 'AFFO payout', 'FFO payout', 'Credit quality pressure') for i in indicators)
        if coverage_missing and summary not in ('Insufficient evidence', 'Adverse evidence found'):
            summary += ' (history-based only; coverage evidence unavailable, so sustainability is not verified)'
        rows.append(dict(ticker=ticker, kind=kind, method=METHODS.get(kind, METHODS['unclassified']), classification_basis=item.get('kind_basis'), yield_pct=yield_pct,
                         income_share_pct=share, indicators=indicators, summary=summary, sustainability_verified=not coverage_missing and summary.startswith('Evidence supportive'),
                         unavailable_count=sum(i['status'] == 'unavailable' for i in indicators)))
        if (manual or {}).get(ticker):
            rows[-1]['type_metrics'] = manual[ticker]
    ranked = sorted(((r['income_share_pct'] or 0, r['ticker']) for r in rows), reverse=True)
    top3 = sum(s for s, _ in ranked[:3])
    return dict(rows=rows, portfolio=dict(top3_income_pct=top3, top3_tickers=[t for _, t in ranked[:3]],
                                          flagged=top3 >= DEPENDENCY_TOP3_PCT, threshold_pct=DEPENDENCY_TOP3_PCT),
                notes=['Unavailable evidence is shown as unavailable; it is not evidence of weakness or strength.',
                       'Historical distributions do not predict future distributions.'])


# ----------------------------------------------------------------------------------------------------------------------
# Evidence matrix (v2.3.6 verification): which metric is actually supported, and how
# ----------------------------------------------------------------------------------------------------------------------
PROVENANCE = ('Supplied', 'Derived', 'Historical observation', 'Scenario assumption', 'Unavailable', 'Not applicable')
MATRIX_METRICS = ('Distribution history', 'Dividend growth', 'Distribution cuts', 'Distribution volatility', 'Earnings coverage', 'Free-cash-flow coverage',
                  'REIT FFO/AFFO coverage', 'Return of capital', 'Fund distribution composition', 'Historical total return', 'Bond duration / rate sensitivity')
_OPERATING = ('stock', 'employer_stock')
_FUNDS = ('equity_fund', 'covered_call_fund', 'bond_fund', 'floating_rate_bond_fund')


def _cell(provenance, detail='', value=None):
    return dict(provenance=provenance, detail=detail, value=value)


def evidence_matrix(inputs, evidence=None, coverage=None, user=None, manual=None):
    """Per security and per metric: Supplied (a coverage figure given to the application with its source; the application did not authenticate it), Derived (calculated by the application from observations),
    Historical observation (provider-reported history), Scenario assumption (a user-entered value), Unavailable (applicable but no evidence) or Not applicable.

    A coverage metric (earnings, free cash flow, AFFO/FFO, return of capital, fund composition) is Unavailable unless the application was actually
    given it: the application does not retrieve financial statements, REIT supplements or fund tax notices, so no sustainability conclusion is verified, and a supplied figure is not authenticated by the application."""
    rows = []
    for ticker, item in sorted(inputs.items()):
        kind = item['kind']
        record = (evidence or {}).get(ticker) or {}
        cov = (coverage or {}).get(ticker) or {}
        cells = {}
        years = record.get('complete_dividend_years') or 0
        cells['Distribution history'] = (_cell('Historical observation', '%d complete calendar years of provider-reported distributions (%s)' % (years, record.get('source') or 'stored history'), years)
                                         if record else _cell('Unavailable', 'No stored distribution history; refresh security evidence.'))
        if not record:
            for name in ('Dividend growth', 'Distribution cuts', 'Distribution volatility', 'Historical total return'):
                cells[name] = _cell('Unavailable', 'Needs stored history.')
        else:
            cells['Dividend growth'] = (_cell('Derived', 'log-linear trend of timing-normalised annual distributions over %d years' % years, record.get('dividend_cagr'))
                                        if record.get('dividend_cagr') is not None else _cell('Unavailable', record.get('dividend_cagr_reason') or 'Insufficient history.'))
            cells['Distribution cuts'] = (_cell('Derived', '%d reduction(s) above 5%% (latest %s); suspensions: %d' % (record.get('distribution_reductions') or 0, record.get('last_reduction_year'),
                                                                                                                len(record.get('suspensions') or [])), record.get('distribution_reductions'))
                                          if years >= 2 else _cell('Unavailable', 'Fewer than two complete years.'))
            cells['Distribution volatility'] = (_cell('Derived', 'coefficient of variation of annual distributions', record.get('distribution_cv'))
                                                if record.get('distribution_cv') is not None else _cell('Unavailable', 'Insufficient history.'))
            tr = record.get('total_return_cagr_derived')
            cells['Historical total return'] = (_cell('Derived', 'price change plus distributions reinvested on the payment date, annualised over %.1f years (adjusted close agrees: %s)' % (
                record.get('years_of_prices') or 0, '%.1f%%' % (record['total_return_cagr'] * 100) if record.get('total_return_cagr') is not None else 'n/a'), tr)
                                                if tr is not None else _cell('Unavailable', 'Insufficient price history.'))
        if kind in _OPERATING:
            cells['Earnings coverage'] = _cell('Supplied', 'Supplied to the application (not authenticated)', cov['payout_ratio']) if cov.get('payout_ratio') is not None else _cell('Unavailable', 'Earnings are not retrieved by the application.')
            cells['Free-cash-flow coverage'] = _cell('Supplied', 'Supplied to the application (not authenticated)', cov['fcf_payout']) if cov.get('fcf_payout') is not None else _cell('Unavailable', 'Cash-flow statements are not retrieved by the application.')
            cells['REIT FFO/AFFO coverage'] = _cell('Not applicable', 'Operating company.')
            cells['Return of capital'] = _cell('Not applicable', 'Ordinary dividends of an operating company; tax composition is not assessed.')
            cells['Fund distribution composition'] = _cell('Not applicable', 'Not a fund.')
            cells['Bond duration / rate sensitivity'] = _cell('Not applicable', 'Not a bond fund.')
        elif kind == 'reit':
            cells['Earnings coverage'] = _cell('Not applicable', 'Earnings payout is not meaningful for REITs; FFO/AFFO is used.')
            cells['Free-cash-flow coverage'] = _cell('Not applicable', 'Use FFO/AFFO for REITs.')
            affo = cov.get('affo_payout') if cov.get('affo_payout') is not None else cov.get('ffo_payout')
            cells['REIT FFO/AFFO coverage'] = _cell('Supplied', 'Supplied to the application (not authenticated)', affo) if affo is not None else _cell('Unavailable', 'FFO/AFFO is not retrieved by the application (REIT supplementals).')
            cells['Return of capital'] = (_cell('Supplied', 'Supplied to the application (not authenticated)', cov['return_of_capital_pct']) if cov.get('return_of_capital_pct') is not None
                                          else _cell('Unavailable', 'Tax composition notices are not retrieved by the application.'))
            cells['Fund distribution composition'] = _cell('Not applicable', 'Not a fund.')
            cells['Bond duration / rate sensitivity'] = _cell('Not applicable', 'Not a bond fund.')
        elif kind in _FUNDS:
            for name in ('Earnings coverage', 'Free-cash-flow coverage', 'REIT FFO/AFFO coverage'):
                cells[name] = _cell('Not applicable', 'Company coverage ratios do not apply to funds.')
            cells['Return of capital'] = (_cell('Supplied', 'Supplied to the application (not authenticated)', cov['return_of_capital_pct']) if cov.get('return_of_capital_pct') is not None
                                          else _cell('Unavailable', 'Fund tax-composition (return of capital) notices are not retrieved by the application.'))
            cells['Fund distribution composition'] = (_cell('Supplied', 'Supplied to the application (not authenticated)', cov.get('credit_pressure')) if cov.get('credit_pressure') is not None
                                                      else _cell('Unavailable', 'Income/premium/return-of-capital composition is not retrieved by the application.'))
            if kind in ('bond_fund', 'floating_rate_bond_fund'):
                duration = ((user or {}).get(ticker) or {}).get('duration_years')
                duration = duration if duration is not None else cov.get('duration_years')
                if kind == 'floating_rate_bond_fund':
                    cells['Bond duration / rate sensitivity'] = _cell('Derived', 'Floating-rate income is modelled to follow rate changes; price duration is not supplied.' if duration is None else 'Duration supplied: %s years.' % duration, duration)
                elif duration is not None:
                    cells['Bond duration / rate sensitivity'] = _cell('Scenario assumption', 'Duration entered by you (%s years); not retrieved.' % duration, duration)
                else:
                    cells['Bond duration / rate sensitivity'] = _cell('Unavailable', 'Duration is not available, so rate stress is unsupported for this fund.')
            else:
                cells['Bond duration / rate sensitivity'] = _cell('Not applicable', 'Not a bond fund.')
        else:
            for name in MATRIX_METRICS[4:]:
                cells.setdefault(name, _cell('Unavailable', 'Unclassified security: applicability unknown.'))
        rows.append(dict(ticker=ticker, kind=kind, cells={m: cells.get(m, _cell('Unavailable')) for m in MATRIX_METRICS}))
        if (manual or {}).get(ticker):
            rows[-1]['type_metrics'] = manual[ticker]   # v2.3.8 manual issuer evidence; the cells above are unchanged
    return dict(metrics=list(MATRIX_METRICS), provenance=list(PROVENANCE), rows=rows,
                notes=['Only metrics marked Supplied come from sourced coverage data given to the application, which does not authenticate it; Derived metrics are calculations from observed history; '
                       'Historical observations are provider-reported and not verified by the application.',
                       'A sustainability conclusion is NOT verified when its required coverage evidence is Unavailable; history-based indicators describe the past only.'])


def evidence_limitation(matrix, manual_entries=None):
    """What the sustainability evidence actually is, in counts and one disclosure sentence (rc2).  ``matrix`` is ``evidence_matrix(...)``; ``manual_entries`` the owner's manual
    issuer-evidence ledger entries used by the calculation.

    The counts are per metric cell and per manual entry.  'second_party_review' counts entries with a RECORDED second-party review and 'independently_authenticated' is always 0: the
    application cannot authenticate a reviewer or read a document, so it never assigns that class.  Modelled distribution income is a scenario projection from assumed growth rates;
    it is never described as verified or sustainable income, however high or low it is."""
    import sustainability_evidence as SE
    cells = {}
    for row in (matrix or {}).get('rows') or []:
        for cell in row['cells'].values():
            cells[cell['provenance']] = cells.get(cell['provenance'], 0) + 1
    classes = {c: 0 for c in (SE.OWNER_ENTERED, SE.OWNER_ATTESTED, SE.SECOND_PARTY_REVIEW)}
    for entry in manual_entries or []:
        if entry.get('verification_status') not in ('superseded', 'rejected'):
            classes[SE.entry_class(entry)] = classes.get(SE.entry_class(entry), 0) + 1
    reviewed = classes.get(SE.SECOND_PARTY_REVIEW, 0)
    text = ('Evidence limitation: of %d sustainability metric cells, %s. Manual issuer evidence entries: %d owner-entered, %d owner-attested, %d with a second-party review recorded; 0 independently authenticated. '
            '%s Modelled distribution income is a projection from assumed growth rates, never verified or sustainable income; a very high modelled yield is a warning to examine, not a result to rely on.' % (
                sum(cells.values()), ', '.join('%d %s' % (n, k.lower()) for k, n in sorted(cells.items(), key=lambda kv: -kv[1])) or 'none',
                classes.get(SE.OWNER_ENTERED, 0), classes.get(SE.OWNER_ATTESTED, 0), reviewed, SE.AUTHENTICATION_LIMIT))
    return dict(metric_cells=cells, manual_entries=classes, second_party_review_recorded=reviewed, independently_authenticated=0, text=text)
