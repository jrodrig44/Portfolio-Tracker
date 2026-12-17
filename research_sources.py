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
    if path is None: return [],False,{}
    p=Path(path)
    if p.stat().st_size>500_000: raise ValueError('Oversized research configuration')
    data=json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or set(data)-{'sources','sec_enabled','review_days'}: raise ValueError('Unsupported research configuration')
    specs=[]
    for raw in data.get('sources',[]):
        if not isinstance(raw,dict) or len(specs)>=50: raise ValueError('Invalid source configuration')
        spec=SourceSpec(**raw)
        if any(m not in METRICS for m in spec.metrics): raise ValueError('Unsupported configured metric')
        specs.append(spec)
    if len({s.source_id for s in specs})!=len(specs): raise ValueError('Duplicate source IDs')
    return specs,data.get('sec_enabled') is True,data.get('review_days',{})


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
