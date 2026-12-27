"""Read-only, snapshot-bound AI presentation and exports. No retrieval or formulas."""
import copy
import html
import json
import logging
import math
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from application_metadata import APPLICATION_RELEASE_STATUS,APPLICATION_VERSION
from logging_setup import log_event
from portfolio_ai_enrichment import redact_text, sanitize_context
from portfolio_enhanced_ai import SECTIONS

TITLES = dict(zip(SECTIONS, (
    'Executive Summary', 'Portfolio Health', 'Individual Holdings', 'Asset-Specific Analysis',
    'Dividend Income and Sustainability', 'Diversification and Exposure', 'Employer Stock and ESPP',
    'Historical Performance', 'Stress Testing', 'Long-Term Projections', 'Dividend Snowball and Income Milestones',
    'Contribution Optimization', 'Investment Opportunities', 'Prioritized Action Plan', 'Data Quality and Limitations')))
DIAGNOSTIC_NUMBERS = ('before_chars','after_chars','request_chars','estimated_request_tokens',
    'estimated_output_tokens','reduction_pct','holdings_supplied','holdings_included','response_bytes',
    'response_parsing_seconds','response_validation_seconds','request_duration_seconds','provider_seconds',
    'preparation_seconds','financial_validation_seconds','persistence_seconds','actual_provider_credits',
    'actual_input_tokens','actual_output_tokens','actual_total_tokens','response_characters')


def text(value):
    """Disable all HTML, links and automatic links, including old saved Markdown."""
    value=redact_text(str(value if value is not None else 'Unavailable'))
    value=re.sub(r'!?(\[[^\]]*\])\([^)]*\)',r'\1 (link omitted)',value)
    value=re.sub(r'(?i)(?:https?://|javascript:|data:|file:)[^\s<>]*','[link omitted]',value)
    # Quotes need no escaping in Markdown (it produced visible &#x27; in exported narratives); markup, links and
    # backticks stay neutralised.
    return html.escape(value,quote=False).replace('`','&#96;')


def identifier(value):
    """Evidence identifiers and field names for Markdown: underscores are escaped so pairs such as stress:employer_decline and
    verified:insights:yield_income are not turned into italics (display only; the identifier text is unchanged)."""
    return text(value).replace('_','\\_')


def cell(value):
    return text(value).replace('|','&#124;').replace('\r',' ').replace('\n',' ')


USER_TIMEZONE = 'America/New_York'


def parse_utc(value):
    """Parse a stored ISO timestamp (UTC internally; a naive value is treated as UTC). None when unavailable."""
    if isinstance(value, datetime): parsed = value
    else:
        try: parsed = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
        except (TypeError, ValueError): return None
    return (parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed).astimezone(timezone.utc)


def eastern_timestamp(value, fallback='Unavailable'):
    """User-facing time in America/New_York with the correct EST/EDT designation. Storage and comparisons stay UTC."""
    parsed = parse_utc(value)
    if parsed is None: return fallback if value in (None, '') else str(value)
    local = parsed.astimezone(ZoneInfo(USER_TIMEZONE))
    return '%s %d, %d at %d:%02d %s %s' % (local.strftime('%B'), local.day, local.year, local.hour % 12 or 12, local.minute, 'AM' if local.hour < 12 else 'PM', local.tzname())


def duration_text(value):
    """'12.3 seconds' only for a real finite non-negative measurement; otherwise None so no wording is shown."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0: return None
    return ('%.1f' % value).rstrip('0').rstrip('.') + (' second' if value == 1 else ' seconds')


_DECIMAL_STRING = re.compile(r'-?\d+(?:\.\d+)?')
_SHARE_FIELDS = ('shares',)
_MONEY_FIELDS = ('value', 'benefit', 'price', 'gain', 'basis', 'income', 'amount', 'proceeds', 'cost', 'dividend', 'contribution', 'balance', 'cash')


def decimal_text(value, field='', currency='USD'):
    """Display-only rounding of a serialized Decimal (ESPP, custody and basis detail). The stored value is never altered.

    Ratio fields whose name ends in _pct hold fractions in these Decimal records (1 means 100%). Returns None when the
    string is not a plain decimal number worth reformatting."""
    if not isinstance(value, str) or not _DECIMAL_STRING.fullmatch(value.strip()): return None
    text_value = value.strip(); fraction = text_value.partition('.')[2]
    if len(fraction) < 3 and not field.endswith(('_pct', '_percent')): return None
    try: number = Decimal(text_value)
    except InvalidOperation: return None
    if field.endswith(('_pct', '_percent')): return f'{number * 100:,.2f}%'
    if any(key in field for key in _SHARE_FIELDS): return f'{number:,.6f}'.rstrip('0').rstrip('.')
    if any(key in field for key in _MONEY_FIELDS):
        return f'{"-" if number < 0 else ""}{"$" if currency == "USD" else currency + " "}{abs(number):,.2f}'
    return f'{number:,.4f}'.rstrip('0').rstrip('.') if number != number.to_integral_value() else f'{number:,.0f}'


_LONG_NUMBER = re.compile(r'(?<![\w.])(-?\d+\.\d{7,})(?![\d])')


def round_long_numbers(value):
    """Display-only: very long raw numbers inside validator finding text are rounded to four decimals (stored text is unchanged)."""
    def short(match):
        number = Decimal(match.group(1)).quantize(Decimal('0.0001'))
        return f'{number:f}'.rstrip('0').rstrip('.') if number != number.to_integral_value() else f'{number:.0f}'
    return _LONG_NUMBER.sub(short, str(value))


LABELS = {
    'market_correction':'Market Correction','bear_market':'Bear Market','severe_decline':'Severe Market Decline',
    'employer_decline':'Employer Stock Decline','dividend_reduction':'Dividend Income Reduction',
    'rate_increase':'Interest Rate Increase','rate_decrease':'Interest Rate Decrease',
    'interest_rate_increase':'Interest Rate Increase','interest_rate_decrease':'Interest Rate Decrease',
    'no_additional_contributions':'No Additional Contributions','regular_only':'Regular Contributions Only',
    'regular_and_espp':'Regular Contributions and ESPP','combined_reinvested':'Regular Contributions, ESPP and Reinvestment',
    'combined_without_reinvestment':'Regular Contributions and ESPP, No Reinvestment',
    'retain':'Retain as Cash','withdraw':'Withdraw as Cash','reinvest_dividends':'Dividend Reinvestment',
    'capital_appreciation':'Capital Appreciation','dividend_growth':'Dividend Growth','inflation':'Inflation',
    'contribution_growth':'Contribution Growth','dividend_cash_policy':'Dividend Cash Policy',
    'espp_purchase_frequency':'ESPP Purchase Frequency','espp_discount_pct':'ESPP Discount',
    'investment_horizon_years':'Investment Horizon','id':'Scenario / Period',
    'incremental_annual_income':'Annualized Income From One Contribution','monthly_equivalent_income':'Monthly Equivalent of That Annualized Income',
    'income_per_single_contribution':'Annualized Income From One Contribution',
    'assumption':'Assumption','metric':'Metric','captured_value':'Captured Value',
    'weighted_yield_pct':'Portfolio Yield','yield_pct':'Dividend Yield','yield_on_cost_pct':'Yield on Cost',
    'annual_income':'Annual Dividend Income','monthly_income':'Monthly Dividend Income',
    'largest_holding_weight_pct':'Largest Holding Concentration','applicable_snapshot':'Snapshot Reference',
    'capital_dividend_ledger':'Separate Capital, Dividend and ESPP Ledger',
    'IMMEDIATE':'Immediate Considerations','NEXT_30_DAYS':'Next 30 Days','NEXT_90_DAYS':'Next 90 Days',
    'NEXT_12_MONTHS':'Next 12 Months','LONG_TERM':'Long-Term Strategy',
}
FRACTION_RATES = {'capital_appreciation','dividend_growth','inflation','contribution_growth'}
SCORE_FIELDS = {'health_score','overall_score','official_health_score','diversification','concentration',
                'income_stability','dividend_growth_potential','total_return','total_return_potential','risk','data_quality'}


def readable_label(value):
    """Display copy only. Source IDs and evidence reference strings stay unchanged."""
    value=str(value)
    if value in LABELS: return LABELS[value]
    frequency=re.fullmatch(r'(approximately_every_)?(\d+)_months',value)
    if frequency:
        months=int(frequency[2])
        return ('Approximately ' if frequency[1] else '')+f'Every {months} '+('Month' if months==1 else 'Months')
    parts=value.split(':')
    if parts[0] in ('stress','projection','comparison','milestone') and len(parts)>1:
        if parts[0]=='stress': return readable_label(':'.join(parts[1:]))
        if parts[0] in ('projection','comparison'):
            return ' / '.join([*[readable_label(p) for p in parts[1:-1]],formatted(float(parts[-1]),'years')]) if re.fullmatch(r'\d+(?:\.\d+)?',parts[-1]) else ' / '.join(readable_label(p) for p in parts[1:])
        return readable_label(parts[1])+' / Income Milestone'
    if '_' not in value: return value
    suffix=' (%)' if value.endswith(('_pct','_percent')) else ''
    if suffix: value=value.rsplit('_',1)[0]
    result=value.replace('_',' ').title()
    for acronym in ('ESPP','DRIP','ETF','FFO','AFFO','NAV'):
        result=re.sub(r'\b'+acronym.title()+r'\b',acronym,result)
    return result+suffix


def formatted(value,field='',currency='USD'):
    if value is None: return 'Unavailable'
    if isinstance(value,bool): return 'Yes' if value else 'No'
    if isinstance(value,(int,float)):
        if not math.isfinite(value): return 'Unavailable'
        if field in SCORE_FIELDS: return f'{value:,.2f}'
        if field in FRACTION_RATES: return f'{value*100:,.2f}%'
        if any(k in field for k in ('pct','percent','completion','coverage')): return f'{value:,.2f}%'
        amount=f'{value:,.4f}'.rstrip('0').rstrip('.')
        if field=='years' or field.endswith('_years'):
            return amount+(' year' if value==1 else ' years')
        if field.endswith(('_months','_months_away')): return amount+(' month' if value==1 else ' months')
        if field=='shares' or field.endswith(('_count','_per_year')): return amount
        if any(k in field for k in ('value','income','contribution','amount','basis','gain','balance','allocated','benefit','appreciation','dividend','cash','price','impact','exposure','unresolved','unclassified','sectors_total','reconciliation_difference')):
            return f'{"-" if value<0 else ""}{"$" if currency=="USD" else currency+" "}{abs(value):,.2f}'
        return f'{value:,.0f}' if value==int(value) else f'{value:,.4f}'.rstrip('0').rstrip('.')
    if isinstance(value,(dict,list,tuple)): return 'See structured detail'
    reformatted=decimal_text(value,field,currency)
    if reformatted is not None: return reformatted
    if field in ('id','scenario','strategy','methodology','dividend_cash_policy','espp_purchase_frequency','group','action','status','outcome') or str(value) in LABELS or re.fullmatch(r'(?:approximately_every_)?\d+_months',str(value)):
        return readable_label(value)
    return str(value)


def table(rows,fields=None,currency='USD'):
    if not rows: return 'Unavailable in this assessment snapshot.'
    fields=fields or list(dict.fromkeys(k for row in rows for k,v in row.items() if not isinstance(v,(dict,list))))
    if not fields: return 'No scalar financial fields supplied.'
    if len(fields)>8:
        if len(rows)==1:
            return table([{'metric':readable_label(k),'captured_value':formatted(rows[0].get(k),k,currency)} for k in fields],currency=currency)
        first=fields[0]
        return '\n\n'.join(table(rows,[first,*fields[index:index+7]],currency) for index in range(1,len(fields),7))
    return '\n'.join(['| '+' | '.join(cell(readable_label(k)) for k in fields)+' |',
        '| '+' | '.join('---' for _ in fields)+' |',
        *['| '+' | '.join(cell(formatted(row.get(k),k,currency)) for k in fields)+' |' for row in rows]])


def assumptions_markdown(model):
    """Render captured fractions once as percentages, without changing assumptions."""
    configuration=(model['display'].get('financial_calculations') or {}).get('configuration') or model['bundle'].get('request_data',{}).get('projection_assumptions') or {}
    scenarios=configuration.get('projection_assumptions') or {}
    names=[n for n in ('Conservative','Moderate','Optimistic') if n in scenarios]+[n for n in scenarios if n not in ('Conservative','Moderate','Optimistic')]
    lines=[]
    if names:
        fields=list(dict.fromkeys([*FRACTION_RATES,'reinvest_dividends','dividend_cash_policy',
            *(k for name in names for k in (scenarios[name] if isinstance(scenarios[name],dict) else {}))]))
        fields=['capital_appreciation','dividend_growth','inflation','contribution_growth']+[f for f in fields if f not in FRACTION_RATES]
        rows=[{'assumption':readable_label(field),**{name:formatted(scenarios[name].get(field),field,model['currency']) if isinstance(scenarios[name],dict) else 'Unavailable' for name in names}} for field in fields]
        lines.append(table(rows,['assumption',*names],model['currency']))
    else: lines.append('Scenario assumptions unavailable in this historical capture.')
    profile=model['bundle'].get('profile') or {}
    lines.append(table([{**{k:profile.get(k) for k in ('investment_horizon_years','espp_discount_pct')},
        'espp_purchase_frequency':configuration.get('espp_purchase_frequency')}],currency=model['currency']))
    return '\n\n'.join(lines)


def capture_display(payload):
    """Allowlisted local sidecar added after prompt creation; never prompt input."""
    keys=('financial_calculations','health_score','snowball','exposure','allocation','income','concentration','contributions','employer_espp','employer_security')
    result={k:copy.deepcopy(payload[k]) for k in keys if k in payload}
    result['enrichment']=copy.deepcopy((payload.get('ai_context_enrichment') or {}).get('sections',{}))
    # This sidecar uses the same allowlist/privacy boundary as outbound context.
    return sanitize_context(result)


def diagnostics(stats):
    result={k:v for k in DIAGNOSTIC_NUMBERS if isinstance((v:=stats.get(k)),(int,float)) and not isinstance(v,bool) and math.isfinite(v)}
    result['actual_provider_credits']=result.get('actual_provider_credits')
    if stats.get('execution_status')=='controlled_stop': result['execution_status']='controlled_stop'
    for key in ('failure_category','persistence_status','truncation_status'):
        if stats.get(key) in ('none','timeout','authentication','network','credits','invalid_response','truncated',
            'stale_snapshot','persistence','financial_validation','unknown','saved','failed','not_attempted','not_reported','detected'):
            result[key]=stats[key]
    return result


def event(name,metadata=None,**fields):
    """Log counts, timings and controlled state only, never model/financial payloads."""
    meta=metadata or {}
    stats=diagnostics(meta.get('context_diagnostics') or {})
    for key in ('duration_seconds','export_bytes','holding_count','section_count'):
        if type(fields.get(key)) in (int,float): stats[key]=fields[key]
    for key in ('persistence_status','failure_category','export_status','stage','execution_status'):
        if key in fields: stats[key]=text(fields[key]) if key=='stage' else fields[key]
    log_event(logging.getLogger('portfolio_tracker'),'ai_'+name,'AI assessment '+name,
        execution_id=meta.get('snapshot_id','unavailable'),provider='1min.AI',
        selected_model=text(meta.get('model','unavailable')),application_version=APPLICATION_VERSION,**stats)


def failure_category(message):
    value=str(message).lower()
    for category,words in (
        ('truncated',('truncat',)),('gateway_timeout',('gateway timed out',)),('rate_limit',('rate limited',)),('timeout',('timeout','timed out')),('authentication',('authentication','api key','unauthorized')),
        ('credits',('insufficient credits','insufficient balance')),('network',('network','connection')),
        ('stale_snapshot',('changed during','changed before','outdated')),('financial_validation',('calculations failed',)),
        ('invalid_response',('validation','incomplete','invalid response','empty analysis','structured'))):
        if any(word in value for word in words): return category
    return 'unknown'


def failure_message(category):
    return {
        'timeout':'The provider timed out. No automatic retry was made.',
        'gateway_timeout':'The AI provider gateway timed out before returning a response. No automatic retry was made; whether the attempt was billed is unknown.',
        'rate_limit':'The provider rate limited the request. No automatic retry was made.',
        'authentication':'The provider rejected authentication. Check the local AI configuration.',
        'network':'The provider connection failed. No automatic retry was made.',
        'credits':'The provider reported insufficient credits.',
        'truncated':'The provider returned truncated output. The incomplete report was withheld.',
        'invalid_response':'The response was incomplete or failed local validation.',
        'stale_snapshot':'Portfolio information changed during execution. The outdated result was not published.',
        'financial_validation':'Financial validation did not complete successfully.',
        'persistence':'The validated assessment could not be saved.',
    }.get(category,'The assessment could not be completed.')


def holding_rows(model,filters=None,sort='ticker',descending=False):
    rows=model.get('holdings',[])
    filters=filters or {}
    rows=[r for r in rows if all(not value or (str(value).casefold() in str(r.get(key,'')).casefold() if key=='ticker' else str(r.get(key))==str(value)) for key,value in filters.items())]
    return sorted(rows,key=lambda r:(r.get(sort) is None,r.get(sort) if r.get(sort) is not None else ''),reverse=descending)


def unpack(source):
    return [dict(zip(source.get('columns',[]),row)) for row in source.get('rows',[])] if isinstance(source,dict) else []


def build_view(metadata=None,markdown='',*,freshness='unknown',completed_at=None,now=None):
    """Validate captured source once; UI interactions reuse this detached model."""
    from portfolio_insights_evidence import safe_saved_report
    safe,meta=safe_saved_report(markdown,metadata or {})
    structured=meta.get('structured_result') or {}
    enhanced=structured.get('enhanced_assessment') if structured.get('enhanced_boundary_version')=='2.0' else None
    bundle=meta.get('enhanced_evidence') or {}
    valid=bool(enhanced and structured.get('snapshot_id')==meta.get('snapshot_id'))
    tables=(bundle.get('request_data') or {}).get('tables',{}) if valid else {}
    display=meta.get('assessment_display') or {} if valid else {}
    marker='\n## Financial calculation verification'
    verification=marker+safe.split(marker,1)[1] if marker in safe else ''
    model=dict(metadata=meta,enhanced=valid,freshness=freshness,legacy=text(safe),verification_markdown=round_long_numbers(text(verification)),holdings=[],sections={},tables=tables,
        display=display,currency=bundle.get('currency','USD'),generated_at=completed_at or meta.get('completed_at_utc') or meta.get('generated_at'),
        snapshot_at=meta.get('generated_at'),diagnostics=diagnostics(meta.get('context_diagnostics') or {}))
    model['validation_findings']=((enhanced or {}).get('validation_findings',meta.get('validation_findings',[])))
    derivative=meta.get('reviewed_derivative')
    model['reviewed_derivative']=derivative if isinstance(derivative,dict) and derivative.get('kind')=='reviewed_derivative' else None
    model['now']=now
    if model['reviewed_derivative']:
        from portfolio_ai_review import concise_notice, provenance_sections
        model['reviewed_notice']=concise_notice(model['reviewed_derivative'],freshness=str(freshness),now=now)
        model['reviewed_sections']=provenance_sections(model['reviewed_derivative'],freshness=str(freshness),now=now)
    if not valid: return model
    model['validation_findings']=enhanced.get('validation_findings',meta.get('validation_findings',[]))
    model['assessment']=enhanced
    model['bundle']=bundle
    for row in enhanced['holdings']:
        facts=next(r for r in bundle['inventory'] if r['ticker']==row['ticker'])
        model['holdings'].append({**facts,**row,'availability':'Partial' if row['limitations'] or facts['current_price'] is None or facts['annual_income'] is None else 'Supplied'})
    model['sections']=enhanced['sections']
    model['summary']=(bundle.get('references',{}).get('app:portfolio') or {}).get('values',{})
    model['health']=(bundle.get('references',{}).get('app:health') or {}).get('values',{})
    model['stress']=unpack(tables.get('stress'))
    model['projections']=unpack(tables.get('projections'))
    model['comparisons']=unpack(tables.get('comparisons'))
    model['milestones']=unpack(tables.get('milestones'))
    full_milestones=(display.get('financial_calculations') or {}).get('dividend_income_milestones') or {}
    if full_milestones:
        model['milestones']=[{**row,'id':f"milestone:{scenario}:{row['target_annual_income']}",'status':row.get('outcome','Unavailable')}
            for scenario,rows in full_milestones.items() for row in rows]
    return model


def section_markdown(model,key):
    if key not in model['sections']: return 'UNAVAILABLE: This historical assessment does not contain the enhanced section.'
    section=model['sections'][key];currency=model['currency']
    lines=[text(section['status'])+': '+text(html.unescape(section['summary']))]
    for field in ('strengths','concerns','limitations'):
        lines.extend('- '+field.title()+': '+text(html.unescape(s)) for s in section.get(field,[]))
    if key=='individual_holdings':
        for row in model['holdings']:
            lines.extend(['\n### '+text(row['ticker'])+' — '+text(row['name']),
                'AI interpretation: '+text(row['action'])+'; confidence '+text(row['confidence']),
                table([row],['asset_class','shares','market_value','cost_basis','unrealized_gain','allocation_pct','annual_income','yield_pct'],currency)])
            lines.extend('- '+k.replace('_',' ').title()+': '+text(html.unescape(v)) for k,v in row['notes'].items())
            for field in ('strengths','weaknesses','limitations'): lines.extend('- '+field.title()+': '+text(html.unescape(v)) for v in row[field])
            lines.append('Supporting evidence: '+', '.join(identifier(i) for i in row['evidence_ids']))
    if key=='portfolio_health':
        lines.extend(['\n### Official captured application scores',table([model['health']],currency=currency),
            'Mathematical verification:',table([(model['metadata'].get('validation') or {}).get('summary',{})]),
            'Data coverage, tracker scores, AI interpretation and freshness are separate. Insufficient evidence is not a failed calculation.'])
    if key=='dividend_sustainability':
        lines.extend([table([model['summary']],['annual_income','monthly_income','weighted_yield_pct','yield_on_cost_pct'],currency),
            table(model['holdings'],['ticker','annual_income','yield_pct','dividend_event_status'],currency)])
    if key=='stress_testing': lines.extend(['All cases are independent hypothetical scenarios; not predictions.',
        table(model['stress'],['id','status','original_portfolio_value','projected_portfolio_value','value_change','value_change_pct','monthly_income_impact','recovery_required_pct'],currency)])
    if key=='long_term_projections':
        from portfolio_strategy_presentation import ledger_markdown
        ledger=ledger_markdown(model['display'].get('financial_calculations'))
        lines.append('Hypothetical nominal and inflation-adjusted values are distinct; no guaranteed return.')
        if ledger and model.get('interactive_strategy'):
            lines.append('Use the controls below to choose the scenario and horizons; the ledger below shows every supported horizon.')
        elif ledger:
            # The complete local ledger supersedes the abbreviated evidence tables (they are a subset); one table family, not two.
            lines.extend(['\n### Complete projection ledger (all supported horizons)',ledger])
        else:
            lines.extend([table(model['projections'],['id','status','ending_portfolio_value','annual_dividend_income','monthly_dividend_income','inflation_adjusted_portfolio_value'],currency),
                '\n### Contribution and reinvestment comparisons',table(model['comparisons'],currency=currency)])
        lines.extend(['\n### Captured assumptions',assumptions_markdown(model)])
    if key=='snowball_milestones':
        lines.extend(['\n### Existing linear Snowball',table([model['tables'].get('linear_snowball',{}).get('values',{})],currency=currency),
            '\n### Separate compounded milestones',table(model['milestones'],currency=currency),
            'Linear estimates use the existing contribution method; compounded estimates model growth and reinvestment. Different assumptions can produce different dates. Unreachable dates remain unavailable.'])
    if key=='contribution_optimization':
        budget=(model['bundle'].get('profile') or {}).get('regular_biweekly_contribution')
        lines.append('Regular biweekly budget: '+cell(formatted(budget,'amount',currency))+'; ESPP payroll is separate.')
        proposals=model['assessment']['allocations']
        for name,proposal in [('Primary',proposals['primary'])]+[(f'Alternative {i+1}',p) for i,p in enumerate(proposals['alternatives'])]:
            lines.extend(['\n### '+name,text(proposal['status'])+': '+text(html.unescape(proposal['explanation']))])
            lines.append(table(proposal['entries'],['ticker','amount','allocation_pct','incremental_annual_income','reason','expected_benefit','risks'],currency))
            if name=='Primary' and model['display'].get('strategy'):
                from portfolio_strategy_presentation import comparison_markdown,income_markdown,projection_markdown
                strategy=model['display']['strategy']
                lines.extend(part for part in (comparison_markdown(strategy),income_markdown(strategy),
                    '' if model.get('interactive_strategy') else projection_markdown(strategy)) if part)
            validation=proposal.get('validation') or {}
            annual=validation.get('incremental_annual_income')
            outcomes={**validation,'monthly_equivalent_income':annual/12 if annual is not None else None}
            lines.append(table([outcomes],['allocated','remaining_unallocated','incremental_annual_income','monthly_equivalent_income','allocation_valid','verified'],currency))
            if validation.get('revised_portfolio_allocation'):
                lines.extend(['Revised portfolio allocation:',table([{'ticker':ticker,'allocation_pct':value} for ticker,value in validation['revised_portfolio_allocation'].items()],currency=currency)])
            if validation.get('revised_income_concentration'):
                lines.extend(['Revised income concentration:',table([{'ticker':ticker,'income_allocation_pct':value} for ticker,value in validation['revised_income_concentration'].items()],currency=currency)])
            lines.extend('- '+text(e) for e in validation.get('errors',[]))
            lines.append('Independent calculation status: '+text((validation.get('metadata') or {}).get('status','Unavailable')))
    if key=='prioritized_action_plan':
        first=model['assessment']['first_action_id']
        for action in model['assessment']['actions']:
            lines.extend(['\n### '+('First consideration — ' if action['id']==first else '')+text(readable_label(action['group']))+' / '+text(action['priority']),
                *[text(k.replace('_',' ').title())+': '+text(html.unescape(action[k])) for k in ('consideration','reasoning','expected_benefit','downside')],
                'Dependencies: '+', '.join(text(html.unescape(s)) for s in action['dependencies']),
                'Evidence: '+', '.join(identifier(i) for i in action['evidence_ids'])])
    if key=='investment_opportunities':
        for candidate in model['assessment']['research_candidates']: lines.append('Research only: '+text(candidate['ticker'])+' — '+text(html.unescape(candidate['reason'])))
    detail_keys={'diversification_exposure':('exposure','allocation','concentration'), 'employer_espp':('contributions',), 'historical_performance':()}
    for field in detail_keys.get(key,()):
        if model['display'].get(field): lines.extend(['\n### Captured '+field.replace('_',' '),detail_markdown(model['display'][field],currency)])
    enrichment=model['display'].get('enrichment',{})
    enrichment_keys={'historical_performance':('portfolio_history',),'employer_espp':('espp',),'dividend_sustainability':('dividend_intelligence',),'diversification_exposure':('income_and_exposure',)}
    for field in enrichment_keys.get(key,()):
        if enrichment.get(field): lines.extend(['\n### '+field.replace('_',' ').title(),detail_markdown(enrichment[field],currency)])
        else: lines.append(field.replace('_',' ').title()+': unavailable in this captured assessment; missing coverage is not zero.')
    for ref in section['numerical_references']:
        lines.append('- Evidence '+identifier(ref['evidence_id'])+' / '+identifier(ref['field'])+': '+cell(formatted(ref['value'],ref['field'],currency)))
    lines.append('Evidence references: '+', '.join(identifier(i) for i in section['evidence_ids']))
    # v2.3.6: the stored AI text is never rewritten. When it says allocation-specific projections were unavailable but the application then
    # calculated them, a labelled application note says so, so the final presentation never contradicts itself.
    if key in ('long_term_projections','contribution_optimization','stress_testing','data_quality_limitations','executive_summary'):
        from strategy_lab_presentation import contradictory_statements,consistency_notice
        notice=consistency_notice(contradictory_statements(lines,model['display'].get('strategy')))
        if notice: lines.insert(1,notice)
    return '\n\n'.join(lines)


def detail_markdown(value,currency='USD',level=0,_seen=None):
    """Retain every captured detail; reference identical repeated metadata once."""
    seen={} if _seen is None else _seen
    if level>14: return 'Unsupported nested detail.'
    prefix=''
    if isinstance(value,(dict,list)):
        identity=json.dumps(value,sort_keys=True,ensure_ascii=False,default=str)
        if len(identity)>160:
            if identity in seen: return f'See calculation detail {seen[identity]} above (identical captured values and methodology).'
            seen[identity]=len(seen)+1
            prefix=f'\n#### Calculation detail {seen[identity]}\n\n'
    if isinstance(value,list):
        if not value: return 'None supplied.'
        if all(isinstance(r,dict) and all(not isinstance(v,(dict,list)) for v in r.values()) for r in value): return prefix+table(value,currency=currency)
        return prefix+'\n\n'.join(detail_markdown(v,currency,level+1,seen) for v in value)
    if isinstance(value,dict):
        scalar={k:v for k,v in value.items() if not isinstance(v,(dict,list))}
        parts=[table([scalar],currency=currency)] if scalar else []
        parts.extend('**'+text(readable_label(k))+'**\n\n'+detail_markdown(v,currency,level+1,seen) for k,v in value.items() if isinstance(v,(dict,list)))
        return prefix+'\n\n'.join(parts) if parts else 'No additional detail supplied.'
    return text(formatted(value,currency=currency))


def export_markdown(model):
    meta=model['metadata'];currency=model.get('currency','USD')
    duration=duration_text(meta.get('request_duration_seconds'))
    lines=['# Portfolio Tracker AI Analysis',f'Application version: {APPLICATION_VERSION}'+('' if APPLICATION_RELEASE_STATUS=='release' else f' ({APPLICATION_RELEASE_STATUS})'),
        ('Reviewed assessment published: ' if model.get('reviewed_derivative') else 'Analysis generated: ')+text(eastern_timestamp(model['generated_at'])), 'Portfolio snapshot: '+text(eastern_timestamp(model['snapshot_at'])),
        'Provider: '+text(meta.get('provider','Unavailable'))+'; model: '+text(meta.get('model','Unavailable'))]
    if duration: lines.append('Duration: '+duration)
    lines+=['Actual provider credits: '+text(model['diagnostics'].get('actual_provider_credits')),
        'Assessment freshness: '+text(model['freshness']),
        'All times are shown in '+USER_TIMEZONE+' (Eastern); stored values and audit hashes use UTC.',
        'Financial values below belong to the selected captured assessment, not current live holdings.']
    if model.get('reviewed_derivative'):
        from portfolio_ai_review import provenance_lines
        lines += ['\n'+'\n'.join(text(l).replace('**','') if not l.startswith('**') else l for l in provenance_lines(model['reviewed_derivative'],freshness=str(model.get('freshness')),now=model.get('now')))]
    if model.get('validation_findings'):
        title='Validation findings — publication blocked' if any(f.get('publication_blocked') for f in model['validation_findings']) else 'Presentation and analytical-quality warnings (nonblocking)'
        lines += ['\n## '+title, table(model['validation_findings'])]
    if model['enhanced']:
        lines.extend(['\n## Investor Profile',table([model['bundle'].get('profile',{})],currency=currency),
            '\n## Financial Snapshot',table([model['summary']],currency=currency)])
        for key in SECTIONS: lines.extend(['\n## '+TITLES[key],section_markdown(model,key)])
        lab_report=(model['display'].get('strategy') or {}).get('lab')
        if lab_report and lab_report.get('status')=='Calculated':
            from strategy_lab_presentation import lab_markdown
            lines.extend(['\n'+lab_markdown(lab_report).replace('## Strategy Lab','## Appendix C — Strategy Lab',1)])
        lines.extend(['\n## Appendix A — Captured financial calculation detail and methodologies',
            'Captured financial calculation detail follows. Identical repeated data is cross-referenced; all values, assumptions, coverage and methodologies are retained.',
            detail_markdown(model['display'].get('financial_calculations') or {'availability':'Full local calculation detail not retained by this older assessment; captured reference tables appear above.'},currency),
            '\n## Appendix B — Existing tab verification',
            re.sub(r'(?m)^(#{1,4}) ',lambda m:'#'*(len(m[1])+2)+' ',model.get('verification_markdown','')) or table([(meta.get('validation') or {}).get('summary',{})]),
            'Existing Analysis, Insights and Health evidence remains governed by its original contracts.'])
    else: lines.extend(['\n## Historical assessment',model['legacy'] or 'No analysis content available.',
        'Enhanced sections and snapshot metrics unavailable in this older format.'])
    result='\n\n'.join(lines)+'\n'
    if not result.strip(): raise ValueError('Empty assessment export')
    event('export',meta,export_bytes=len(result.encode('utf-8')),export_status='completed')
    return result


def export_filename(model):
    try: stamp=datetime.fromisoformat(str(model['generated_at']).replace('Z','+00:00')).strftime('%Y-%m-%d_%H-%M-%S')
    except (ValueError,TypeError): stamp='historical'
    return 'Portfolio_Tracker_AI_Analysis_'+stamp+'.md'


def chart_options(rows,field,label='Captured values'):
    """No callbacks, links, HTML tooltips or new calculations in chart options."""
    values=[r for r in rows if type(r.get(field)) in (int,float) and math.isfinite(r[field])]
    return dict(tooltip={'show':False},grid={'left':12,'right':12,'top':32,'bottom':68,'containLabel':True},
        xAxis={'type':'category','data':[text(str(r['ticker'])) if r.get('ticker') else text(readable_label(r.get('id',''))) for r in values],
               'axisLabel':{'hideOverlap':True,'rotate':35}},yAxis={'type':'value'},
        series=[{'name':label,'type':'bar','data':[r[field] for r in values]}])
