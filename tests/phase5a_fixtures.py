"""Sanitized public-source transport fixtures; every identity/value is synthetic."""
import copy
import hashlib
import json
from datetime import datetime,timezone
from research_retrieval import SourceSpec
from research_policy import PROFILES,METRICS

NOW=datetime(2026,12,16,12,tzinfo=timezone.utc)


def source(identity='issuer',host='issuer.example',metrics=('annual_dividend_per_share',),tickers=('AA','BB'),tier=1):
    """Bind reviewed synthetic issuer paths to explicit public identity fields."""
    return SourceSpec(identity,'Synthetic '+identity,tier,'issuer' if tier==1 else 'financial_data' if tier==2 else 'publication',
        'https://'+host+'/{ticker}.json',('stock','reit','equity_etf','option_income_etf','bond_fund'),metrics,
        instruments={t:dict(instrument_id='ISIN:TEST-'+t,share_class='Common',currency='USD') for t in tickers},access_policy_reviewed=True)


def row(ticker='AA',metric='annual_dividend_per_share',value='4.20',**changes):
    """Financial conventions are explicit, rather than inferred from a URL."""
    result=dict(ticker=ticker,instrument_id='ISIN:TEST-'+ticker,share_class='Common',metric=metric,value=value,
        unit='currency_per_share',currency='USD',period_start='2026-12-01',period_end='2026-12-01',
        effective_date='2026-12-01',publication_date='2026-12-02',measurement='forward_annualized',
        distribution_kind='ordinary',adjustment='unadjusted')
    result.update(changes);return result


class FakeRetriever:
    """Count simulated public requests without opening a socket or using keys."""
    simulated=True
    def __init__(self,records=None):
        self.records=copy.deepcopy(records or {});self.requests=0;self.started=None;self.fail=False

    def fetch(self,spec,url):
        """Return an independently supplied source body, never provider output."""
        self.requests+=1
        if self.fail: raise TimeoutError('Synthetic unavailable source')
        data=self.records.get(url,{'records':[]})
        if isinstance(data,Exception): raise data
        body=json.dumps(data).encode()
        return dict(url=url,body=body,content_type='application/json',fingerprint=hashlib.sha256(body).hexdigest())


def profile_rows(ticker,security_type):
    """Complete synthetic profile for browser coverage; never real financial data."""
    result=[]
    categories={'asset_class':security_type,'sector':'Technology',
        'strategy':'option_income' if security_type=='option_income_etf' else 'government_bond' if security_type=='bond_fund' else 'equity_index',
        'credit_quality':'AAA','dividend_frequency':'monthly' if 'etf' in security_type or security_type=='bond_fund' else 'quarterly'}
    for metric in PROFILES[security_type]:
        unit=METRICS[metric].unit
        changes=dict(unit=unit,measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable')
        value=categories[metric] if unit=='category' else '1' if unit=='fraction' else '4.20'
        if metric in ('dividend_per_share','annual_dividend_per_share'):
            changes.update(measurement='declared' if metric=='dividend_per_share' else 'forward_annualized',distribution_kind='ordinary',adjustment='unadjusted')
        if metric in ('distribution_per_share','return_of_capital'):
            changes.update(measurement='historical',distribution_kind='return_of_capital' if metric=='return_of_capital' else 'reit_distribution' if security_type=='reit' else 'variable_distribution',adjustment='unadjusted')
        if metric in ('issuer_revenue','issuer_net_income','operating_cash_flow','ffo','affo','payout_ratio'):
            changes.update(measurement='quarterly',period_start='2026-07-01',period_end='2026-09-30',effective_date='2026-09-30',publication_date='2026-11-01')
        if metric=='sec_yield': changes.update(measurement='sec_30_day')
        if metric=='dividend_frequency': changes.update(distribution_kind='ordinary',adjustment='unadjusted')
        if metric=='dividend_growth': changes.update(measurement='historical_growth',period_start='2025-12-01',adjustment='split_adjusted',distribution_kind='ordinary')
        if metric=='holding_weight':
            result.extend(row(ticker,metric,'.5',subject_id=identity,dataset_complete=True,**changes) for identity in ('ISIN:PUBLIC-A','ISIN:PUBLIC-B'))
            continue
        if metric=='sector_weight': changes.update(subject_id='Technology',dataset_complete=True)
        if metric=='geographic_weight': changes.update(subject_id='US',dataset_complete=True)
        result.append(row(ticker,metric,value,**changes))
    return result
