"""Read-only, allowlisted analysis context; no providers, DB writes or new formulas.

Capture useful report facts before the financial snapshot removes bulky history
and statement context. Critical holding details survive optional-context budgets;
every reduction is disclosed. Cached commentary never becomes verified evidence.
"""
import copy
import json
import math
import re
from datetime import datetime,timezone

DEFAULT_ENRICHMENT_CHARS=24_000
PRIORITY={'holding_details':0,'profile':0,'portfolio_fundamentals':0,
    'holding_intelligence':1,'dividend_intelligence':1,'portfolio_history':1,'espp':1,
    'income_and_exposure':1,'existing_projections':1,'existing_snowball':1,'deterministic_financials':1,'cached_research':2}


def redact_text(value):
    """Remove identifiers/credentials even when embedded in an allowed text field.

    Financial numbers and public security identifiers are not treated as account
    numbers merely because they are numeric. No raw statement/text document is
    admitted by the schemas below in the first place.
    """
    text=str(value)
    # Recognize the entire filename before allowing spaces to terminate a path.
    # File URI first prevents leaving its scheme or drive prefix behind. Quoted
    # paths end at their quote; prose paths end at a filename or hard delimiter.
    start = r'(?:file:///?(?:[A-Z]:)?[/\\]|\b[A-Z]:[/\\]|\\\\|/(?:Users|home|tmp|var|etc|mnt|private)/)'
    body = r'[^\r\n"<>|;]*?'
    # Leave sentence punctuation outside the match. A period followed by a
    # letter/digit continues the filename (for example .tar.gz), rather than
    # exposing its remaining extension as if it were surrounding prose.
    end = r'''(?:\.[A-Za-z][A-Za-z0-9]{0,11})(?=$|[\s"'<>|;,!?(){}\[\]\u2018\u2019\u201c\u201d]|\.(?![A-Za-z0-9]))'''
    text = re.sub(start + body + end, '[private detail removed]', text, flags=re.I)
    # Explicitly delimited directory paths can contain spaces too.
    text = re.sub(r'(["\x27])(' + start + r'[^\r\n"\x27<>|]+)\1',
                  lambda m: m[1] + '[private detail removed]' + m[1], text, flags=re.I)
    text = re.sub(r"(?i)\b(?:api[-_ ]?key|authorization|password|secret|access[_ -]?token|username|credential)[\"']?\s*[:=]\s*([\"'])(?:(?!\1).)*?\1",
                  '[private detail removed]', text)
    text = re.sub(r'(?i)\b(https?://)[^\s/@:]+:[^\s/@]+@',
                  r'\1[private detail removed]@', text)
    text = re.sub(r"(?i)\b(?:document[_ -]+(?:id|identifier)|statement[_ -]+(?:id|identifier)|transaction[_ -]+(?:id|identifier)|account[_ -]+(?:number|no\.?|id)|acct|ssn)[\"']?\s*[#:=]\s*[\"']?[A-Z0-9_*\-]{3,}",
                  '[private detail removed]', text)
    patterns=[r'(?i)\b(?:api[-_ ]?key|authorization|password|secret|access[_ -]?token)\s*[:=]\s*(?:bearer\s+)?[^\s,;"<>]+',r'(?i)\b(?:document|statement|transaction)[_ -]+(?:id|identifier)\s*[#:=]\s*[A-Z0-9_.\-]{3,}',r'(?i)\b(?:api[-_ ]?key|authorization|password|secret|access[_ -]?token|username|credential)\b[\"\']?\s*[:=]\s*[\"\']?[^\s,;\"<>]+',r'(?i)\bbearer\s+[A-Za-z0-9._\-]+',
        r'(?i)\b(?:account[_ -]+(?:number|no\.?|id)|acct|ssn|social security(?: number)?)\s*[#:=]?\s*[A-Z0-9*\-]{5,}',
        r'(?i)\baccount\s*[#:=]?\s*(?=[A-Z0-9*\-]*[0-9*])[A-Z0-9*\-]{5,}',
        r'\b\d{3}[- ]\d{2}[- ]\d{4}\b',r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',
        r'\bsk-[A-Za-z0-9_\-]{12,}\b',r'(?i)\b[A-Z]:[\\/][^\s"<>|]+',r'\\\\[^\s"<>|]+',
        r'(?i)(?:file://[^\s"<>]+|/(?:Users|home|tmp|var|etc|mnt|private)/[^\s"<>]+)']
    for pattern in patterns:text=re.sub(pattern,'[private detail removed]',text)
    return text


def sanitize_context(value):
    """Defense in depth for legacy scalar text and captured enrichment copies.

    Named private fields are removed recursively. This operates on detached
    request data only; comprehensive reports and source snapshots are untouched.
    """
    private=re.compile(r'^account$|account[_ ]?(?:number|id)|acct|ssn|social.?security|api.?key|authorization|credential|password|secret|email|phone|address|owner_name|personal|file.?path|local.?path|document_id|transaction_id|statement_text|raw_statement',re.I)
    if isinstance(value,dict):return {str(k):sanitize_context(v) for k,v in value.items() if not private.search(str(k))}
    if isinstance(value,list):return [sanitize_context(v) for v in value]
    if isinstance(value,str):return redact_text(value)
    if isinstance(value,float) and not math.isfinite(value):return None
    return value


def scalar(value,max_chars=600):
    if value is None or isinstance(value,(bool,int)):return value
    if isinstance(value,float):return value if math.isfinite(value) else None
    if isinstance(value,str):return redact_text(value)[:max_chars]
    return None


def pick(source,fields):
    """Only named scalar fields cross the privacy boundary; zero is retained."""
    if not isinstance(source,dict):return {}
    return {key:clean for key in fields if key in source and (clean:=scalar(source[key])) is not None and clean!=''}


def records(source,fields):
    return [clean for row in source if (clean:=pick(row,fields))] if isinstance(source,list) else []


def _mapping(source):return source if isinstance(source,dict) else {}


def _date(value):
    try:
        result=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except (ValueError,TypeError):return None


def _cached_research(rows,now):
    """Use existing expiry policy, never enroll, refresh, retry or fetch research."""
    from supplemental_research import GENERAL_RESEARCH_EXPIRY
    result=[]
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict) or row.get('source_type')!='persisted_supplemental_research' or row.get('archived'):continue
        if row.get('enrolled') is False:continue
        stamp=_date(row.get('last_success_at'));due=_date(row.get('next_due_at'))
        expires=stamp+GENERAL_RESEARCH_EXPIRY if stamp else None
        current=bool(stamp and stamp<=now and expires>now and (not due or due>now) and row.get('enrolled') is True)
        raw=str(row.get('research_summary') or '')
        if not raw.strip():continue
        result.append(dict(**pick(row,['ticker','last_success_at','next_due_at']),
            freshness='Current' if current else 'Stale' if expires and expires<=now or due and due<=now else 'Unknown',
            current_commentary_eligible=current,expires_at=expires.isoformat() if expires else None,
            source='Cached supplemental AI commentary; not independently verified financial facts',
            excerpt=redact_text(raw)[:900],excerpt_truncated=len(raw)>900))
    return result


def _history(payload):
    """Reuse existing account-value aggregation; never manufacture investment returns."""
    from portfolio_history import build_history_package,HISTORY_RANGE_OPTIONS
    source=_mapping(payload.get('historical'));rows=source.get('records',[])
    if not rows:return {}
    ranges={}
    for period in HISTORY_RANGE_OPTIONS:
        package=build_history_package(rows,period)
        ranges[period]=pick(package['summary'],['point_count','starting_date','ending_date','starting_portfolio_value','ending_portfolio_value','absolute_change','percentage_change'])
    return dict(account_value_ranges=ranges,interpretation='Nominal account-value changes include contributions and withdrawals; not investment returns.',
        unavailable=['Cash-flow-adjusted returns','Verified portfolio benchmarks','Verified historical dividend-income growth','New 6M/YTD return calculations'])


def _espp(context,scope):
    if not isinstance(context,dict) or not context.get('available'):return {}
    custody=_mapping(_mapping(context.get('reconciliation')).get('current_custody')) or _mapping(context.get('current_custody'))
    economics=_mapping(context.get('documented_economics'))
    reconciliation=_mapping(context.get('reconciliation'))
    result=dict(available=True,source_bounded=True,
        current_custody=pick(custody,['merrill_shares','equate_shares','combined_beneficial_shares','reconciliation_complete','as_of_date']),
        holding_quantity_scopes=pick(scope,['HD']),
        documented_economics=pick(economics,['espp_employee_contributions','espp_purchase_count','espp_shares','weighted_average_espp_purchase_price','espp_purchase_discount_benefit','effective_documented_discount_pct','drip_event_count','drip_gross_dividends','drip_fees','drip_taxes','drip_net_reinvested','drip_shares','documented_cash_dividend_count','documented_cash_dividend_total','documented_sale_proceeds','documented_realized_gain']),
        market_exposure=pick(context.get('market_exposure'),['combined_hd_market_value','total_beneficial_portfolio_value','current_price','equate_market_value']),
        coverage=pick(context.get('coverage'),['basis_coverage_pct','origin_coverage_pct','basis_status','origin_status']),
        status={**pick(reconciliation,['phase3a_status','historical_live_difference','as_of_date']),**pick(context.get('summary'),['lifetime_return_status','irr_status','xirr_status'])},
        realized=pick(context.get('realized'),['documented_realized_gain','broker_reported_realized_gain','reconstructed_realized_gain','february_transfer_lot_basis','basis_provenance','remaining_unknown_basis_shares']))
    # Already-compact Streamlit contexts retain their supplied summary fields,
    # without copying the full custody event ledger or any statement references.
    result['existing_summary']=pick(context,['espp_employee_contributions','espp_shares','purchase_discount_benefit','documented_realized_gain','combined_beneficial_shares','combined_hd_market_value','lifetime_return_status','basis_coverage_pct','origin_coverage_pct','reconciliation_as_of'])
    return result


def build_enrichment(payload,now=None):
    """Read prepared canonical/legacy exports without modifying caller inputs."""
    now=now or datetime.now(timezone.utc);external=_mapping(payload.get('external_context'))
    canonical='portfolio_snapshot' not in payload
    holdings=payload.get('holdings',[]) if canonical else payload.get('calculated_metrics',[])
    profile=_mapping(payload.get('investor_profile')) or _mapping(external.get('investor_profile'))
    from investor_profile import objective_for_ai
    objective=objective_for_ai(profile.get('primary_goal')) if isinstance(profile.get('primary_goal'),str) else None
    supplied=pick(profile,['portfolio_strategy','primary_goal','risk_tolerance','investment_horizon_years','contribution_frequency','contribution_amount','regular_biweekly_contribution','espp_biweekly_contribution','espp_discount_pct','employer_stock_ticker'])
    if objective: supplied['primary_goal']=redact_text(objective)[:1000]
    details=records(holdings,['ticker','company_name','company','name','average_cost','avg_cost','unrealized_gain_pct','yield_on_cost_pct','monthly_income','effective_annual_div_per_share','estimated_annual_distribution_per_share','dividend_frequency','income_allocation_pct'])
    totals=_mapping(payload.get('totals')) if canonical else _mapping(payload.get('portfolio_snapshot'))
    supplemental=payload.get('supplemental_investment_intelligence',external.get('supplemental_investment_intelligence',[])) if canonical else payload.get('supplemental_yahoo_financial_data',[])
    intelligence=[]
    for row in supplemental if isinstance(supplemental,list) else []:
        if not isinstance(row,dict) or row.get('source_type')=='persisted_supplemental_research':continue
        result=pick(row,['ticker','company_name','data_source','retrieved_at','fetched_at','updated_at','as_of_date','dividend_yield_pct','dividend_rate','trailing_annual_dividend_rate','payout_ratio','five_year_avg_dividend_yield_pct','ex_dividend_date','trailing_pe','forward_pe','market_cap','beta','expense_ratio','fund_category','strategy'])
        for key,fields in {
            'fundamental_metrics':['dividend_yield','dividend_rate','payout_ratio','trailing_pe','forward_pe','beta','debt_to_equity','interest_coverage','market_cap','profit_margins','operating_margins','return_on_equity','total_debt','total_cash'],
            'earnings_and_estimates':['earnings_growth','revenue_growth','eps_current_year','eps_next_year','next_earnings_date'],
            'analyst_targets':['recommendation_key','target_mean_price','target_high_price','target_low_price','number_of_analyst_opinions'],
            'fund_data':['expense_ratio','category','strategy','total_assets'],
        }.items():
            values=pick(row.get(key),fields)
            if values:result[key]=values
        if result:intelligence.append(result)
    snowball=_mapping(payload.get('snowball'))
    seasonality=_mapping(payload.get('dividend_seasonality')) or _mapping(external.get('dividend_seasonality'))
    monthly=pick(seasonality.get('monthly_income'),['January','February','March','April','May','June','July','August','September','October','November','December','Jan','Feb','Mar','Apr','Jun','Jul','Aug','Sep','Oct','Nov','Dec',*[str(i) for i in range(1,13)]])
    exposure=_mapping(payload.get('exposure'));audit=_mapping(payload.get('research_adjustments'))
    history=_history(payload)
    sections=dict(
        holding_details=details,
        profile=dict(supplied=supplied,unavailable_configuration_fields=[key for key in ('primary_goal','risk_tolerance','investment_horizon_years','regular_biweekly_contribution','espp_biweekly_contribution','espp_discount_pct','employer_stock_ticker') if key not in supplied],missing=[key for key in ('primary_goal','risk_tolerance','investment_horizon_years') if key not in supplied]),
        portfolio_fundamentals=dict(**pick(totals,['monthly_income','yield_on_cost_pct','securities_market_value','securities_income_yield_pct']),transaction_summary=pick(payload.get('transaction_summary'),['realized_gains_ytd','realized_losses_ytd','net_realized_ytd','lifetime_realized','lifetime_cash_withdrawals','external_withdrawals','transaction_count']),holding_weight_unit=payload.get('holding_weight_unit','fraction' if canonical else 'unspecified'),interpretation='Existing supplied calculations only; realized and unrealized amounts are separate.'),
        holding_intelligence=intelligence,
        dividend_intelligence=dict(metadata=records(payload.get('dividend_data_metadata',external.get('yahoo_metadata',[])),['ticker','source','data_type','retrieved_at','fetched_at','as_of_date','dividend_rate','trailing_annual_dividend_rate','payout_ratio','ex_dividend_date','five_year_avg_dividend_yield_pct','dividend_frequency']),monthly_income=monthly,seasonality=pick(seasonality,['chart_available','coverage_pct','uncovered_annual_income']),limitation='Variable/trailing distributions and SEC yield are not recurring dividend promises.'),
        portfolio_history=history,
        espp=_espp(payload.get('hd_historical_context'),payload.get('holding_quantity_scopes',{})),
        income_and_exposure=dict(income_by_asset_type=records(_mapping(payload.get('income')).get('by_asset_type',payload.get('income_allocation_by_asset_type',[])),['asset_type','annual_income','annualized_income','income_allocation_pct']),economic_exposure=records(_mapping(payload.get('allocation')).get('economic_exposure',payload.get('economic_exposure_allocation',[])),['economic_exposure_category','market_value','annual_income','portfolio_weight','portfolio_weight_pct']),geography=records(_mapping(audit.get('geographic_exposure')).get('records',[]),['ticker','country','geography','value','market_value','portfolio_percent','effective_date']),company_exposure=records(_mapping(audit.get('exposure')).get('exposures',[]),['security_id','direct_value','indirect_value','combined_value','combined_portfolio_percent','as_of']),limitation='Disclosed partial exposure only; unresolved weights never imply zero overlap or full coverage.'),
        existing_projections=dict(values=pick(payload.get('projections',totals),['projected_10y_value','projected_20y_value','projection_contribution_note']),assumptions=pick(payload.get('export_assumptions'),['projection_biweekly','projection_return_pct','espp_biweekly','espp_purchase_frequency','espp_discount_pct']),limitation='Existing projection methodology only; no new horizons, stress tests, inflation or dividend compounding calculations in Phase 1.'),
        existing_snowball=dict(**pick(snowball,['annual_contribution','current_annual_income','current_monthly_income','snowball_portfolio_value','weighted_yield_pct','income_vs_contribution_pct','annual_income_growth']),next_milestone=pick(snowball.get('next_milestone'),['name','target_annual_income','amount_still_needed','estimated_months_away']),methodology='Existing linear Snowball Tracker; separate from compounded projections.'),
        cached_research=_cached_research(supplemental,now))
    from portfolio_financial_calculations import compact_calculations
    sections['deterministic_financials'] = compact_calculations(payload.get('financial_calculations'))
    def meaningful(value):
        if isinstance(value,dict):return any(meaningful(v) for k,v in value.items() if k not in ('interpretation','limitation','methodology','source_bounded','holding_weight_unit'))
        if isinstance(value,list):return bool(value)
        return value is not None and value!=''
    missing=[name for name,value in sections.items() if not meaningful(value)]
    sections={name:value for name,value in sections.items() if name not in missing}
    return dict(schema_version='context-enrichment-1',sections=sections,
        metadata=dict(omitted=[],unavailable_sections=missing))


def fit_enrichment(enrichment,budget_chars=DEFAULT_ENRICHMENT_CHARS):
    """Reduce optional context before critical facts; record all omissions.

    A critical overflow is explicit, never solved by discarding holdings. The
    existing final assembled-prompt guard can refuse it without sending a request.
    """
    result=copy.deepcopy(enrichment);sections=result['sections'];meta=result['metadata']
    omitted=list(meta.get('omitted',[]));meta['omitted']=omitted
    size=lambda:len(json.dumps(result,separators=(',',':'),ensure_ascii=True,allow_nan=False))
    for name in sorted(list(sections),key=lambda k:PRIORITY.get(k,2),reverse=True):
        if size()<=budget_chars:break
        if PRIORITY.get(name,2)==0:continue
        value=sections[name]
        if isinstance(value,list) and value:
            removed=0
            while value and size()>budget_chars:value.pop();removed+=1
            if removed:omitted.append(dict(section=name,reason='Optional record detail reduced to fit context budget',records=removed))
            if not value:sections.pop(name)
        else:
            sections.pop(name);omitted.append(dict(section=name,reason='Optional section omitted to fit context budget'))
    meta['included_sections']=[name for name,value in sections.items() if value]
    meta['budget_chars']=budget_chars;meta['critical_overflow']=size()>budget_chars
    return result


def enrichment_for(payload):
    """Reuse the immutable captured sidecar or enrich an unstripped legacy export."""
    captured=payload.get('ai_context_enrichment')
    result=copy.deepcopy(captured) if isinstance(captured,dict) and captured.get('schema_version')=='context-enrichment-1' else build_enrichment(payload)
    if payload.get('research_adjustments'):
        # Financial audit is attached after effective snapshot preparation. Its
        # current local exposure summary supplements, never replaces, the
        # already-captured history/ESPP context.
        result['sections']['income_and_exposure']=build_enrichment(payload)['sections']['income_and_exposure']
    return sanitize_context(result)
