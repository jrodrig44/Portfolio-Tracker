"""Approved SEC adapters and explicit issuer registry configuration.

SEC XBRL is issuer/period evidence, not a real-time quote or proof of share-class
dividends. Unsupported formats/custom taxonomy facts remain unresolved.
"""
import json
import re
from decimal import Decimal
from pathlib import Path
from research_retrieval import SourceSpec
from research_policy import METRICS

SEC_DIRECTORY=SourceSpec('sec-directory','US Securities and Exchange Commission',1,'sec',
    'https://www.sec.gov/files/company_tickers.json',('stock','reit'),(),adapter='sec_directory',access_policy_reviewed=True)
SEC_FACTS=SourceSpec('sec-companyfacts','US Securities and Exchange Commission',1,'sec',
    'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json',('stock','reit'),
    ('issuer_revenue','issuer_revenue_excluding_assessed_tax','issuer_net_income','operating_cash_flow','dividend_per_share'),adapter='sec_companyfacts',access_policy_reviewed=True)


def read_source_configuration(path):
    """Read human-reviewed public adapters; never accept model-supplied sources."""
    if not path: return [],False,{}
    p=Path(path)
    if not p.is_file(): raise ValueError('Research source configuration file is missing')
    if p.stat().st_size>500_000: raise ValueError('Oversized research configuration')
    try: data=json.loads(p.read_text(encoding='utf-8-sig'))
    except (ValueError,UnicodeError): raise ValueError('Research configuration must be valid UTF-8 JSON') from None
    if not isinstance(data,dict) or set(data)-{'sources','sec_enabled','review_days'}: raise ValueError('Unsupported research configuration')
    if type(data.get('sec_enabled',False)) is not bool: raise ValueError('sec_enabled must be boolean')
    if not isinstance(data.get('sources',[]),list) or len(data.get('sources',[]))>50: raise ValueError('sources must be a list of at most 50 entries')
    overrides=data.get('review_days',{})
    if not isinstance(overrides,dict): raise ValueError('review_days must be an object')
    from research_policy import review_interval
    for metric in overrides:
        if metric not in METRICS: raise ValueError('Unsupported cache review metric')
        review_interval(metric,overrides)
    specs=[];seen=set()
    for raw in data.get('sources',[]):
        if not isinstance(raw,dict): raise ValueError('Invalid source configuration entry')
        try: spec=SourceSpec(**raw)
        except TypeError: raise ValueError('Source configuration has missing or unsupported adapter fields') from None
        if spec.source_id in seen: raise ValueError('Duplicate source IDs')
        seen.add(spec.source_id)
        if spec.enabled: specs.append(spec)
    return specs,data.get('sec_enabled',False),overrides


def parse_directory(document):
    """Resolve active public tickers to CIK without any portfolio ownership data."""
    raw=json.loads(document['body'].decode('utf-8-sig'))
    if not isinstance(raw,dict) or len(raw)>20000: raise ValueError('Invalid SEC identity directory')
    result={}
    for row in raw.values():
        ticker=row.get('ticker');cik=str(row.get('cik_str',''))
        if not isinstance(ticker,str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,19}',ticker) or not re.fullmatch(r'\d{1,10}',cik): continue
        if ticker in result and result[ticker]!=cik.zfill(10): raise ValueError('Ambiguous SEC ticker identity')
        result[ticker]=cik.zfill(10)
    return result


def parse_sec_facts(document,request):
    """Retain latest reported period for each standard fact, plus original dates.

    Dividends have no guaranteed common share-class attribution in companyfacts;
    they remain partial until an issuer-specific disclosure supplies that link.
    No current annualization, FFO/AFFO invention or EPS-based REIT coverage occurs.
    """
    raw=json.loads(document['body'].decode('utf-8-sig'),parse_float=Decimal)
    cik=str(raw.get('cik','')).zfill(10)
    if 'CIK:'+cik!=request.instrument_id: raise ValueError('SEC response CIK mismatch')
    facts=raw.get('facts',{}).get('us-gaap',{})
    tags={'RevenueFromContractWithCustomerExcludingAssessedTax':'issuer_revenue_excluding_assessed_tax','Revenues':'issuer_revenue',
        'NetIncomeLoss':'issuer_net_income','NetCashProvidedByUsedInOperatingActivities':'operating_cash_flow',
        'CommonStockDividendsPerShareDeclared':'dividend_per_share'}
    result=[]
    for tag,metric in tags.items():
        units=facts.get(tag,{}).get('units',{})
        expected_unit='USD/shares' if metric=='dividend_per_share' else 'USD'
        eligible=[r for r in units.get(expected_unit,[]) if isinstance(r,dict) and r.get('form') in ('10-K','10-Q','20-F','40-F') and r.get('start') and r.get('end') and r.get('filed')]
        if not eligible: continue
        # Keep the most recently effective reported period; filing date breaks
        # amendment ties. Different standard tags remain separate provenance.
        row=max(eligible,key=lambda r:(r['end'],r['filed']))
        result.append(dict(ticker=request.ticker,instrument_id=request.instrument_id,
            share_class='' if metric=='dividend_per_share' else 'issuer',metric=metric,value=row.get('val'),
            unit='currency_per_share' if metric=='dividend_per_share' else 'currency',original_unit=expected_unit,currency='USD',
            period_start=row['start'],period_end=row['end'],effective_date=row['end'],publication_date=row['filed'],
            measurement='historical',distribution_kind='unspecified' if metric=='dividend_per_share' else 'not_applicable',
            adjustment='unadjusted' if metric=='dividend_per_share' else 'not_applicable'))
    return result


def parse_ishares_holdings(document,spec):
    """Parse the issuer's named/as-of CSV download, not a product HTML page.

    Fund identity is bound to a reviewed exact product URL, in-file fund name
    and the official product's CUSIP/ETF share class mapping. Rows must disclose
    actual ISINs. Cash, derivatives, unidentifiable rows and all unsupported
    exposure structures stay unresolved; the resulting dataset is always partial.
    The disclosed as-of date is NOT fabricated into a publication date.
    """
    import csv,io
    from datetime import datetime
    if document['content_type'] not in ('text/csv','application/csv','text/plain'): raise ValueError('iShares CSV content type required')
    rows=list(csv.reader(io.StringIO(document['body'].decode('utf-8-sig'))))
    if not 3<=len(rows)<=20000: raise ValueError('Invalid iShares CSV size')
    matches=[(ticker,identity) for ticker,identity in spec.instruments.items() if rows[0] and rows[0][0].strip()==identity['fund_name']]
    if len(matches)!=1: raise ValueError('iShares in-file fund identity mismatch')
    ticker,identity=matches[0]
    dated=[r for r in rows[:20] if len(r)>1 and r[0].strip()=='Fund Holdings as of']
    if len(dated)!=1: raise ValueError('iShares holdings disclosure date required')
    asof=datetime.strptime(dated[0][1],'%b %d, %Y').date().isoformat()
    required={'Name','Sector','Asset Class','Weight (%)','Currency'}
    if 'holding_weight' in spec.metrics: required.add('ISIN')
    if 'geographic_weight' in spec.metrics: required.add('Location')
    headers=[(i,r) for i,r in enumerate(rows[:30]) if required<=set(r)]
    if len(headers)!=1: raise ValueError('iShares holdings columns missing or ambiguous')
    index,header=headers[0]
    if len(set(header))!=len(header): raise ValueError('Duplicate iShares CSV columns')
    result=[];sectors={};countries={}
    # These are taxonomy labels, not inferred security identities. Aggregate
    # only disclosed equity weights; excluded exposure remains a residual.
    sector_map={'Information Technology':'Technology','Health Care':'Healthcare','Financials':'Financial Services','Consumer Staples':'Consumer Defensive','Consumer Discretionary':'Consumer Cyclical','Communication':'Communication Services','Communication Services':'Communication Services','Materials':'Basic Materials','Industrials':'Industrials','Energy':'Energy','Utilities':'Utilities','Real Estate':'Real Estate'}
    country_map=dict(zip(('United States','Canada','Japan','United Kingdom','France','Germany','Switzerland','Australia','Netherlands','Sweden','Denmark','Spain','Italy','Hong Kong','Singapore','Finland','Norway','Belgium','Ireland','Austria','Portugal','Israel','New Zealand'),('US','CA','JP','GB','FR','DE','CH','AU','NL','SE','DK','ES','IT','HK','SG','FI','NO','BE','IE','AT','PT','IL','NZ')))
    for values in rows[index+1:]:
        if len(values)!=len(header): continue # Blank/footer/licensing prose is never a fact.
        record=dict(zip(header,values));isin=record.get('ISIN','')
        if record['Asset Class'] not in ('Equity','Fixed Income') or record['Sector']=='Cash and/or Derivatives': continue
        # Validate currency and weight strictly; no commas, FX conversion,
        # ticker-only identity or inferred zero is allowed for a holding.
        from research_evidence import decimal_value
        weight=decimal_value(record['Weight (%)'])
        if not 0<=weight<=100: raise ValueError('iShares holding weight out of range')
        if record['Currency']!=identity['currency']: raise ValueError('iShares reporting currency mismatch')
        if record['Asset Class']=='Equity':
            sector=sector_map.get(record['Sector']);country=country_map.get(record.get('Location'))
            if sector: sectors[sector]=sectors.get(sector,Decimal(0))+weight
            if country: countries[country]=countries.get(country,Decimal(0))+weight
        if 'holding_weight' not in spec.metrics or not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]',isin): continue
        result.append(dict(ticker=ticker,instrument_id=identity['instrument_id'],share_class=identity['share_class'],
            metric='holding_weight',value=str(weight),unit='percent',currency=identity['currency'],
            period_start=asof,period_end=asof,effective_date=asof,publication_date='',publication_date_basis='issuer_holdings_as_of',
            measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',
            subject_id='ISIN:'+isin,dataset_complete=False,exposure_structure='long_only'))
    for metric,weights in (('sector_weight',sectors),('geographic_weight',countries)):
        if metric not in spec.metrics: continue
        for subject,value in sorted(weights.items()):
            result.append(dict(ticker=ticker,instrument_id=identity['instrument_id'],share_class=identity['share_class'],metric=metric,value=str(value),unit='percent',currency=identity['currency'],period_start=asof,period_end=asof,effective_date=asof,publication_date='',publication_date_basis='issuer_holdings_as_of',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id=subject,dataset_complete=False,exposure_structure='long_only'))
    if not result: raise ValueError('iShares source has no supported disclosed allocation measurements')
    return result


def ishares_coverage_diagnostic(document,spec):
    """Explain residuals without relaxing the existing long-only/ISIN gates."""
    import csv,io
    from collections import Counter
    from research_evidence import decimal_value
    rows=list(csv.reader(io.StringIO(document['body'].decode('utf-8-sig'))))
    index=next(i for i,r in enumerate(rows[:30]) if {'Name','Sector','Asset Class','Weight (%)'}<=set(r))
    header=rows[index];counts=Counter();weights={}
    for values in rows[index+1:]:
        if len(values)!=len(header):continue
        r=dict(zip(header,values))
        if r['Asset Class'] not in ('Equity','Fixed Income') or r['Sector']=='Cash and/or Derivatives':reason='cash_derivatives_or_unsupported_instrument'
        elif not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]',r.get('ISIN','')):reason='missing_supported_identifier'
        else:reason='identified_long_only'
        counts[reason]+=1
        weights[reason]=weights.get(reason,Decimal(0))+decimal_value(r['Weight (%)'])
    return dict(row_counts=dict(counts),disclosed_weight_percent={k:str(v) for k,v in weights.items()},
        identifier_column_present='ISIN' in header,complete=False,
        limitation='Original adapter does not assert completeness, even if rounded eligible weights sum to 100%. Cash/derivatives and unidentified instruments remain unresolved; IEFA aggregate weights do not establish individual ownership.')
