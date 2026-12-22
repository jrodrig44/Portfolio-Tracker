"""Independent Insights arithmetic over the validator's beneficial source rows.

No display engine is called here. Sector and economic categories reuse the
existing independent reconciliation; missing dividends remain unknown.
"""
from decimal import Decimal


def fund_information_coverage(inputs, payload):
    """Distinguish fund count, fund value and portfolio value with valid metadata.

    A partially resolved fund counts once as having information. Its full value
    belongs in information coverage, while only resolved weights belong in the
    separate underlying-exposure numerator maintained by Phase 2A.
    """
    from portfolio_analysis import canonical_asset_type, FUND_ASSET_TYPES
    from portfolio_analysis_evidence import evidence_registry, normalize_sector_weights
    from portfolio_validation import number
    registry=evidence_registry(payload)
    count=known=0; eligible=covered=portfolio=Decimal(0)
    missing=False; missing_portfolio=False
    for row in inputs:
        quantity=number(row.get('shares'))
        if quantity is None or quantity<=0: continue
        price=number(row.get('current_price'))
        market=quantity*price if price is not None else None
        if market is None: missing_portfolio=True
        else: portfolio+=market
        if canonical_asset_type(row.get('asset_type')) not in FUND_ASSET_TYPES: continue
        count+=1
        if market is None: missing=True
        else: eligible+=market
        record=registry.get('fund:'+str(row.get('ticker')))
        try:
            if not record or not record.quantitative: raise ValueError('Unavailable metadata')
            weights=normalize_sector_weights(record.data.get('sector_weights'),record.data.get('weight_unit'),record.source_timestamp, __import__('fund_exposure_policy').assessment_time(payload))
            if not weights: raise ValueError('No classified exposure')
            known+=1
            if market is not None: covered+=market
        except ValueError:
            pass  # Missing/stale/invalid metadata stays outside the numerator.
    # HD is not an eligible fund, but verified external shares affect the
    # portfolio-value denominator. Use its independent valuation check below.
    return dict(eligible_funds=count, funds_with_information=known,
                fund_count_pct=known/count*100 if count else None,
                eligible_value_with_information_pct=float(covered/eligible*100) if eligible and not missing else None,
                covered_fund_value=float(covered) if not missing else None,
                portfolio_value=float(portfolio) if not missing_portfolio else None)


def validate_insights(payload, rows, value, income, coverage, check, tolerances, sources):
    """Append checks without changing baseline calculations or source records."""
    actual = payload.get('insights_validation')
    if actual is None:  # Older exported snapshots have no Insights outputs.
        return
    zero = Decimal(0)
    from portfolio_category_validation import reconcile_categories
    from portfolio_analysis import canonical_asset_type
    groups = {}
    for ticker, market, _, annual, _ in rows:
        source = next((r for r in sources if r.get('ticker') == ticker), {})
        raw = str(source.get('asset_type') or '').strip().casefold()
        asset=canonical_asset_type(raw)
        label = ('Other/Unassigned' if raw in ('','nan','none','unknown','unassigned') else
                 'Cash/Cash Equivalent' if raw in ('cash','cash equivalent','cash/cash equivalent','money market') else
                 'ETF/Fund' if asset=='ETF' else 'REIT' if asset=='REIT' else
                 'Bond/Fixed Income' if asset in ('Bond Fund','CEF','BDC') or raw in ('fixed income','fixed-income','treasury') else
                 'Stock' if asset=='Stock' else 'Other/Unassigned')
        groups.setdefault(label, []).append(market)
    expected = {label: (sum(parts, zero) if all(p is not None for p in parts) else None, None) for label, parts in groups.items()}
    reconcile_categories(check, expected, actual.get('allocation', []),
        section='insights_allocation_diversification', namespace='insights_asset_type', label_key='asset_type',
        denominator=value, income_total=None, tolerances=tolerances, scope='insights')
    pct = lambda numerator, denominator: numerator / denominator * 100 if numerator is not None and denominator else zero if numerator == 0 and denominator == 0 else None
    def record(section, metric, observed, expected, ticker=None):
        return check('insights_' + section, metric, observed, expected, ticker,
                     tolerances.percentage if metric.endswith('pct') else tolerances.currency)
    totals = actual.get('totals', {})
    for key, expected in dict(portfolio_value=value, securities_market_value=value,
                              annual_income=income, weighted_yield_pct=pct(income, value),
                              average_monthly_income=income / 12 if income is not None else None).items():
        record('yield_income' if 'income' in key or 'yield' in key else 'allocation_diversification', key, totals.get(key), expected)
    known_values = all(r[1] is not None for r in rows)
    known_income = all(r[3] is not None for r in rows)
    ranked = sorted(rows, key=lambda r: r[1] or zero, reverse=True)
    earners = sorted(rows, key=lambda r: r[3] or zero, reverse=True)
    concentration = actual.get('concentration', {})
    for section, field, expected in (
        ('allocation_diversification', 'largest_holding_weight_pct', pct(ranked[0][1], value) if ranked and known_values else zero if not rows else None),
        ('yield_income', 'largest_income_weight_pct', pct(earners[0][3], income) if earners and known_income else zero if not rows else None),
        ('yield_income', 'top3_income_pct', pct(sum((r[3] for r in earners[:3]), zero), income) if known_income else None)):
        record(section, field, concentration.get(field, 0 if not rows else None), expected)
    for section, field, expected, complete in (
        ('allocation_diversification', 'largest_holding_by_value', ranked[0][0] if ranked and value else 'N/A', known_values),
        ('yield_income', 'largest_income_contributor', earners[0][0] if earners else 'N/A', known_income)):
        if rows:
            # Suspension can expose a tie among the remaining income leaders.
            # Every independently reconstructed maximum is a valid contributor;
            # pandas' ordering of tied rows is not a financial discrepancy.
            supported={r[0] for r in earners if r[3]==earners[0][3]} if field=='largest_income_contributor' and earners else {expected}
            record(section, field + '_match', int(concentration.get(field) in supported), 1 if complete else None)
    yields = [(r[0], pct(r[3], r[1])) for r in rows]
    positive = sorted(((ticker, y) for ticker, y in yields if y is not None and y > 0), key=lambda r: r[1])
    yield_data = actual.get('yield', {})
    for field, extreme in (('highest_yield_ticker', positive[-1][1] if positive else None),
                           ('lowest_positive_yield_ticker', positive[0][1] if positive else None)):
        # Equal yields have several valid leaders; ordering is not evidence of
        # an economic difference and must not produce a false discrepancy.
        supported={ticker for ticker,yield_pct in positive if yield_pct==extreme} if positive else {'N/A'}
        record('yield_income', field+'_match', int(yield_data.get(field) in supported), 1 if known_income and known_values else None)
    for field, expected in (
        ('highest_yield_pct', positive[-1][1] if positive else zero),
        ('lowest_positive_yield_pct', positive[0][1] if positive else zero),
        ('yield_spread_pct', positive[-1][1] - positive[0][1] if len(positive) >= 2 else None)):
        f = record('yield_income', field, yield_data.get(field), expected if known_income and known_values else None)
        if field == 'yield_spread_pct' and len(positive) < 2 and known_income and known_values and yield_data.get(field) is None:
            f['status'] = 'NOT_APPLICABLE'
    fund = coverage.get('fund', {})
    look = actual.get('fund_lookthrough', {})
    for field, expected in (
        ('fund_total_value', fund.get('eligible_market_value')),
        ('resolved_value', fund.get('resolved_market_value')),
        ('unresolved_value', fund.get('unresolved_market_value')),
        ('fund_lookthrough_completeness_pct', fund.get('percentage'))):
        if rows and fund.get('status') != 'Not applicable':
            record('fund_lookthrough', field, look.get(field), expected)
    for field, scope in (('direct_sector_classification_coverage_pct', 'direct'),
                         ('fund_lookthrough_coverage_pct', 'fund'),
                         ('overall_resolved_exposure_coverage_pct', 'combined')):
        item = coverage.get(scope, {})
        if rows and item.get('status') != 'Not applicable':
            record('fund_lookthrough', field, actual.get('data_completeness', {}).get(field), item.get('percentage'))
