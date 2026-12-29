"""Expanded distribution-sustainability diagnostics for a Strategy Lab report (v2.3.8).

Pure functions, no I/O, no clock.  The module only REPORTS: it never caps, alters or suppresses an assumption or a calculated figure, and
it never compares against evidence that does not exist (a missing history is listed as skipped, not as a finding).

Every threshold below is an APPLICATION DIAGNOSTIC threshold chosen to draw attention to an assumption, not a market rule, a safe-yield
limit or a forecast.  Each warning carries the figures it was built from, the evidence it compares with and the thresholds applied, so
the reader can reproduce it.  'Unsupported' means no supporting evidence is on file; it is never a statement that a payout is unsafe.

Inputs are the structures the Strategy Lab already builds: the assumption ledger (``strategy_lab._ledger``), security evidence records
(``security_evidence.evidence_record``), per-strategy per-horizon snapshots (``scenario_engine._snapshot``) and, optionally, manual
issuer evidence rows (``sustainability_evidence.effective_metrics``).  Growth rates and yields are fractions (0.05 = 5%); shares in
snapshots are percentages (25.0 = 25%).
"""
from __future__ import annotations

# --- Application diagnostic thresholds (not market rules) ---------------------------------------------------------------
YIELD_ABOVE_HISTORY_MARGIN = 0.05        # modelled yield more than 5% (relative) above the highest observed trailing yield is flagged
YIELD_MATERIAL_RELATIVE = 0.20           # 20% or more above that maximum is flagged as material
TOTAL_RETURN_GAP = 0.05                  # same value as strategy_lab.TOTAL_RETURN_GAP_WARNING: modelled minus observed total return, in return points
DIVIDEND_GROWTH_GAP = 0.02               # assumed distribution growth more than two percentage points above the observed rate
SINGLE_SOURCE_LEVEL_PCT = 25.0           # largest income source share that is considered concentrated
SINGLE_SOURCE_HIGH_PCT = 40.0            # share at which the concentration is considered high
SINGLE_SOURCE_RISE_POINTS = 5.0          # rise between horizons that is called out
TOP3_LEVEL_PCT = 60.0                    # combined share of the three largest income sources that is considered concentrated
TOP3_RISE_POINTS = 5.0
INCOME_SUPPORT_MIN_SHARE_PCT = 10.0      # a source of at least this share of strategy income should have payout/coverage evidence
REDUCTION_SIZE = 0.05                    # a year-over-year distribution fall of more than 5% is a reduction (as in security_evidence.CUT_THRESHOLD)
REDUCTION_MIN_COUNT = 2
REDUCTION_RECENT_YEARS = 3               # a reduction within the last three complete calendar years counts as recent
ROC_CAUTION_PCT = 50.0                   # documented return of capital at or above this share is raised from info to caution

PAYOUT_METRICS = ('distribution_coverage_ffo', 'distribution_coverage_affo', 'earnings_payout_ratio', 'fcf_payout_ratio')
_EVIDENCE_PAYOUT_KEYS = ('payout_ratio', 'fcf_payout', 'affo_payout', 'ffo_payout')
CODES = ('projected_yield_above_history', 'total_return_above_history', 'distribution_growth_above_history', 'single_source_dependence_rising',
         'top3_dependence_rising', 'price_declining_with_flat_or_growing_distributions', 'payout_sustainability_unsupported',
         'material_historical_reductions', 'return_of_capital_documented')
SEVERITIES = ('info', 'caution', 'warning')


def _pct(x, places=1):
    return '%.*f%%' % (places, x * 100)


def _warn(code, severity, scope, title, reason, basis, thresholds, *, security=None, strategy=None, horizon=None):
    return dict(code=code, severity=severity, scope=scope, security=security, strategy=strategy, horizon=horizon, title=title, reason=reason, basis=basis, thresholds=thresholds)


def _snap(by_horizon, horizon):
    for key in (horizon, str(horizon)):
        if key in (by_horizon or {}):
            return by_horizon[key]
    return None


def _manual_rows(manual, ticker):
    """Accept a list of effective_metrics rows or a mapping key to row; return key -> row."""
    rows = (manual or {}).get(ticker) or []
    if isinstance(rows, dict):
        return {k: r for k, r in rows.items() if isinstance(r, dict)}
    return {r.get('key'): r for r in rows if isinstance(r, dict)}


def _number(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else None


def _security_checks(ledger, evidence, manual, horizons, as_of_year, warnings, skipped):
    for ticker in sorted(ledger):
        row, record = ledger[ticker] or {}, (evidence or {}).get(ticker) or {}
        py = row.get('projected_yield') or {}
        # 1. projected yield against the highest trailing yield actually observed
        maximum = _number(py.get('historical_maximum'))
        for h in horizons:
            value = _number((py.get('years') or {}).get(str(h)))
            if value is None or not maximum:
                continue
            excess = value / maximum - 1
            if excess > YIELD_ABOVE_HISTORY_MARGIN:
                material = excess >= YIELD_MATERIAL_RELATIVE
                warnings.append(_warn(
                    'projected_yield_above_history', 'warning' if material else 'caution', 'security',
                    '%s: modelled yield %s the observed range' % (ticker, 'materially exceeds' if material else 'exceeds'),
                    'At year %d the modelled yield is %s, %s above the highest trailing yield in the stored history (%s; median %s). Today %s; the yield rises because '
                    'distributions are assumed to grow faster than the price.' % (h, _pct(value), _pct(excess, 0), _pct(maximum), _pct(py['historical_median']) if _number(py.get('historical_median')) else 'n/a',
                                                                                  _pct(py['start']) if _number(py.get('start')) is not None else 'n/a'),
                    'Modelled yield path (assumption ledger) compared with the highest observed trailing 12-month yield (stored price and distribution history).',
                    dict(margin=YIELD_ABOVE_HISTORY_MARGIN, material=YIELD_MATERIAL_RELATIVE), security=ticker, horizon=h))
        # 2. modelled total return against the observed one
        tr = row.get('modelled_total_return') or {}
        modelled = _number(tr.get('modelled'))
        observed = _number(record.get('total_return_cagr_derived'))
        observed = observed if observed is not None else _number(tr.get('observed'))
        if modelled is not None and observed is not None and round(modelled - observed, 9) > TOTAL_RETURN_GAP:
            gap = modelled - observed
            warnings.append(_warn(
                'total_return_above_history', 'warning' if gap >= 2 * TOTAL_RETURN_GAP else 'caution', 'security',
                '%s: modelled total return above its history' % ticker,
                'The modelled total return is %s a year (price growth plus starting yield), %.1f points above the %s a year the security returned over its stored history '
                '(distributions reinvested).' % (_pct(modelled), gap * 100, _pct(observed)),
                'Modelled total return (assumption ledger) compared with the derived historical total return (stored history).', dict(gap_points=TOTAL_RETURN_GAP), security=ticker))
        # 3. assumed distribution growth against observed distribution growth
        assumed = _number(row.get('dividend_growth'))
        hist = _number(record.get('dividend_cagr'))
        if assumed is not None and (assumed > 0 or hist is not None):
            if hist is None:
                skipped.append(dict(code='distribution_growth_above_history', security=ticker, reason='no history'))
            elif round(assumed - hist, 9) > DIVIDEND_GROWTH_GAP or (hist <= 0 < assumed):
                warnings.append(_warn(
                    'distribution_growth_above_history', 'warning' if hist < 0 else 'caution', 'security',
                    '%s: assumed distribution growth above its history' % ticker,
                    'Distributions are assumed to grow %s a year; over %s complete years of stored history they changed by %s a year.%s' % (
                        _pct(assumed), record.get('complete_dividend_years', 'n/a'), _pct(hist), ' History shows no growth, yet growth is assumed.' if hist <= 0 else ''),
                    'Assumed distribution growth (assumption ledger) compared with the observed calendar-year distribution CAGR (stored history).', dict(gap=DIVIDEND_GROWTH_GAP), security=ticker))
        # 8. historical reductions and suspensions
        count = record.get('distribution_reductions')
        detail = record.get('reductions_detail') or []
        if count is None:
            count = sum(1 for d in detail if (_number(d.get('change')) is not None and d['change'] < -REDUCTION_SIZE) or (_number(d.get('change_pct')) is not None and d['change_pct'] < -REDUCTION_SIZE * 100))
        last = record.get('last_reduction_year')
        recent = bool(count and last and as_of_year and last >= as_of_year - REDUCTION_RECENT_YEARS)
        suspensions = record.get('suspensions') or []
        if count >= REDUCTION_MIN_COUNT or recent or suspensions:
            parts = []
            if count:
                parts.append('%d reduction(s) of more than %d%% in calendar-year distributions (latest %s)' % (count, REDUCTION_SIZE * 100, last))
            if suspensions:
                parts.append('%d payment gap(s) longer than the usual rhythm' % len(suspensions))
            warnings.append(_warn(
                'material_historical_reductions', 'warning' if (suspensions or (count >= REDUCTION_MIN_COUNT and recent)) else 'caution', 'security',
                '%s: distribution reductions in its history' % ticker,
                'Stored history shows ' + ' and '.join(parts) + '.' + (' The latest reduction is within the last %d complete years.' % REDUCTION_RECENT_YEARS if recent else ''),
                'Observed calendar-year distributions and payment gaps (stored history); past reductions do not predict future ones.',
                dict(min_count=REDUCTION_MIN_COUNT, size=REDUCTION_SIZE, recent_years=REDUCTION_RECENT_YEARS), security=ticker))
        # 9. return of capital, only when documented by manual issuer evidence
        roc = _manual_rows(manual, ticker).get('return_of_capital_pct')
        if roc and _number(roc.get('value')) and roc['value'] > 0:
            warnings.append(_warn(
                'return_of_capital_documented', 'caution' if roc['value'] >= ROC_CAUTION_PCT else 'info', 'security',
                '%s: documented return of capital' % ticker,
                'Issuer evidence documents %.1f%% of distributions as return of capital (%s, %s; %s). Return of capital lowers cost basis; it is not income earned by the fund.' % (
                    roc['value'], roc.get('period'), roc.get('source') or 'source not stated', roc.get('display_label') or roc.get('verification_status') or 'status not stated'),
                'Manual issuer evidence (not inferred from price movement).', dict(caution_at_pct=ROC_CAUTION_PCT), security=ticker))
        # 6. price falling while distributions are assumed flat or growing
        price, div = _number(row.get('price_growth')), _number(row.get('dividend_growth'))
        if price is not None and div is not None and price < 0 and div >= 0 and (_number(py.get('start')) or 0) > 0:
            warnings.append(_warn(
                'price_declining_with_flat_or_growing_distributions', 'caution', 'security',
                '%s: price falls while distributions hold' % ticker,
                'The price is assumed to fall %s a year while distributions are assumed to change by %s a year, so the modelled yield rises from %s each year. A falling price '
                'with a maintained distribution can indicate that part of the payout is not earned.' % (_pct(-price), _pct(div), _pct(py['start'])),
                'Final price and distribution growth assumptions (assumption ledger).', dict(), security=ticker))


def _concentration_checks(strategy_snapshots, horizons, warnings):
    for strategy in sorted(strategy_snapshots):
        by_h = strategy_snapshots[strategy] or {}
        previous = None
        for h in horizons:
            snap = _snap(by_h, h)
            if not snap:
                continue
            if previous is not None:
                ph, ps = previous
                # 4. single-source dependence
                now, before = _number(snap.get('top_income_holding_pct')), _number(ps.get('top_income_holding_pct'))
                if now is not None and before is not None:
                    reasons, severity = [], 'caution'
                    if now - before >= SINGLE_SOURCE_RISE_POINTS and now > SINGLE_SOURCE_LEVEL_PCT:
                        reasons.append('rises %.1f points since year %d' % (now - before, ph))
                    if before <= SINGLE_SOURCE_LEVEL_PCT < now:
                        reasons.append('crosses %.0f%%' % SINGLE_SOURCE_LEVEL_PCT)
                    if before < SINGLE_SOURCE_HIGH_PCT <= now:
                        reasons.append('crosses %.0f%%' % SINGLE_SOURCE_HIGH_PCT)
                        severity = 'warning'
                    if reasons:
                        top = ((snap.get('top_income_sources') or [{}])[0]).get('ticker', 'the largest source')
                        warnings.append(_warn(
                            'single_source_dependence_rising', severity, 'strategy', 'Strategy %s: income depends more on one holding' % strategy,
                            'At year %d the largest income source (%s) provides %.1f%% of annual income (%.1f%% at year %d); the share %s.' % (h, top, now, before, ph, ' and '.join(reasons)),
                            'Modelled income by holding at consecutive horizons (scenario engine snapshots).',
                            dict(level_pct=SINGLE_SOURCE_LEVEL_PCT, high_pct=SINGLE_SOURCE_HIGH_PCT, rise_points=SINGLE_SOURCE_RISE_POINTS), strategy=strategy, horizon=h))
                # 5. top-three dependence
                now3, before3 = _number(snap.get('top3_income_pct')), _number(ps.get('top3_income_pct'))
                if now3 is not None and before3 is not None:
                    reasons = []
                    if now3 - before3 >= TOP3_RISE_POINTS:
                        reasons.append('rises %.1f points since year %d' % (now3 - before3, ph))
                    if before3 < TOP3_LEVEL_PCT <= now3:
                        reasons.append('crosses %.0f%%' % TOP3_LEVEL_PCT)
                    if reasons:
                        names = ', '.join(s.get('ticker', '?') for s in (snap.get('top_income_sources') or [])[:3])
                        warnings.append(_warn(
                            'top3_dependence_rising', 'warning' if now3 >= TOP3_LEVEL_PCT else 'caution', 'strategy', 'Strategy %s: income concentrates in three holdings' % strategy,
                            'At year %d the three largest income sources%s provide %.1f%% of annual income (%.1f%% at year %d); the share %s.' % (
                                h, (' (%s)' % names) if names else '', now3, before3, ph, ' and '.join(reasons)),
                            'Modelled income by holding at consecutive horizons (scenario engine snapshots).', dict(level_pct=TOP3_LEVEL_PCT, rise_points=TOP3_RISE_POINTS), strategy=strategy, horizon=h))
            previous = (h, snap)


def _support_checks(strategy_snapshots, evidence, manual, horizons, warnings):
    # 7. a material income source with no payout or coverage evidence at all
    for strategy in sorted(strategy_snapshots):
        best = {}
        for h in horizons:
            snap = _snap(strategy_snapshots[strategy] or {}, h)
            for ticker, d in sorted(((snap or {}).get('holdings_detail') or {}).items()):
                share = _number((d or {}).get('income_share_pct'))
                if share is not None and share >= INCOME_SUPPORT_MIN_SHARE_PCT and share > best.get(ticker, (-1, None))[0]:
                    best[ticker] = (share, h)
        for ticker in sorted(best):
            rows = _manual_rows(manual, ticker)
            supported = any(_number((rows.get(k) or {}).get('value')) is not None for k in PAYOUT_METRICS)
            cov = (evidence or {}).get(ticker) or {}
            supported = supported or any(_number(cov.get(k)) is not None for k in _EVIDENCE_PAYOUT_KEYS) or any(_number((cov.get('coverage') or {}).get(k)) is not None for k in _EVIDENCE_PAYOUT_KEYS)
            if not supported:
                share, h = best[ticker]
                warnings.append(_warn(
                    'payout_sustainability_unsupported', 'caution' if share >= SINGLE_SOURCE_LEVEL_PCT else 'info', 'security',
                    '%s: payout sustainability unsupported' % ticker,
                    '%s provides %.1f%% of strategy %s income at year %d, but no payout or coverage evidence (FFO/AFFO coverage, earnings or free-cash-flow payout) is on file. '
                    'The payout is unsupported by evidence; this is not a finding that it is unsafe.' % (ticker, share, strategy, h),
                    'Income share from scenario snapshots; coverage evidence from manual issuer entries and stored evidence.', dict(min_share_pct=INCOME_SUPPORT_MIN_SHARE_PCT),
                    security=ticker, strategy=strategy, horizon=h))


def diagnose_with_skips(ledger, evidence, strategy_snapshots, *, manual=None, horizons=(5, 10, 20), as_of_year=None):
    """As ``diagnose`` but also returns the checks that were skipped for lack of evidence: ``(warnings, skipped)``.
    ``as_of_year`` (the year of the evidence retrieval) lets the 'recent reduction' test run; without it only count and suspensions are used."""
    warnings, skipped = [], []
    horizons = tuple(sorted(horizons))
    if as_of_year is None:
        years = sorted({str(r.get('retrieved_at'))[:4] for r in (evidence or {}).values() if isinstance(r, dict) and str(r.get('retrieved_at') or '')[:4].isdigit()})
        as_of_year = int(years[-1]) if years else None
    _security_checks(ledger or {}, evidence, manual, horizons, as_of_year, warnings, skipped)
    _concentration_checks(strategy_snapshots or {}, horizons, warnings)
    _support_checks(strategy_snapshots or {}, evidence, manual, horizons, warnings)
    order = {c: i for i, c in enumerate(CODES)}
    warnings.sort(key=lambda w: (order[w['code']], w['security'] or '', w['strategy'] or '', w['horizon'] or 0))
    return warnings, skipped


def diagnose(ledger, evidence, strategy_snapshots, *, manual=None, horizons=(5, 10, 20), as_of_year=None):
    """List of warning dicts: code, severity, scope, security, strategy, horizon, title, reason, basis, thresholds.  Deterministic; inputs are not modified."""
    return diagnose_with_skips(ledger, evidence, strategy_snapshots, manual=manual, horizons=horizons, as_of_year=as_of_year)[0]


def explain_assumption_effect(ledger_row, evidence_record=None):
    """Plain-language paragraph on how a security's price and distribution growth assumptions feed the projection."""
    row, record = ledger_row or {}, evidence_record or {}
    parts = []
    for label, key, observed_key in (('Price growth', 'price_growth', 'price_cagr'), ('Distribution growth', 'dividend_growth', 'dividend_cagr')):
        final = _number(row.get(key))
        if final is None:
            parts.append('%s has no assumption on file.' % label)
            continue
        basis = (row.get('basis') or {}).get(key) or {}
        text = '%s is modelled at %s a year' % (label, _pct(final))
        observed = _number(basis.get('observed'))
        observed = observed if observed is not None else _number(record.get(observed_key))
        scenario = _number(basis.get('value'))
        weight = _number(basis.get('weight'))
        if observed is not None and weight:
            text += ': the scenario value %s is blended with the observed history of %s a year at a weight of %.0f%%' % (_pct(scenario) if scenario is not None else 'n/a', _pct(observed), weight * 100)
            if basis.get('period_years'):
                text += ' (%.1f years of history)' % basis['period_years']
        elif observed is None:
            text += ' with no usable history, so it rests on the scenario value alone'
        parts.append(text + '.')
    price, div = _number(row.get('price_growth')), _number(row.get('dividend_growth'))
    if price is not None and div is not None:
        ratio = (1 + div) / (1 + price)
        direction = 'rises' if ratio > 1.0005 else 'falls' if ratio < .9995 else 'stays about level'
        parts.append('Price growth sets ending value; distribution growth sets income. Because distributions grow %s than the price, the modelled yield %s by about %.1f%% a year '
                     '(a higher price assumption lowers the yield on the same distribution, a higher distribution assumption raises income and yield).' % (
                         'faster' if ratio > 1 else 'slower' if ratio < 1 else 'at the same pace', direction, abs(ratio - 1) * 100))
    return ' '.join(parts)


def summarize(warnings):
    """Counts: total, by code and by severity (all codes and severities present, zero when absent)."""
    by_code, by_severity = {c: 0 for c in CODES}, {s: 0 for s in SEVERITIES}
    for w in warnings or []:
        by_code[w['code']] = by_code.get(w['code'], 0) + 1
        by_severity[w['severity']] = by_severity.get(w['severity'], 0) + 1
    return dict(total=len(warnings or []), by_code=by_code, by_severity=by_severity)
