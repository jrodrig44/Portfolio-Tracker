"""Deterministic issuer HTML/embedded JSON extraction. Never execute page scripts.

Only reviewed columns/components become facts. Layout, identity, date and unit
ambiguities fail closed; navigation, prose and external instructions are ignored.
"""
from html.parser import HTMLParser
from datetime import datetime
from decimal import Decimal
import json
import re
from research_evidence import decimal_value


class FinancialHTML(HTMLParser):
    """Bounded text cells and JSON attributes, with ancestor-scoped tables."""
    def __init__(self,parse_tables=True):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.tables=[];self.table=None;self.row=None;self.cell=None
        self.components={};self.title=[];self.in_title=False;self.ignored=0
        self.mobile=False;self.text=[];self.publication=[];self.in_publication=False
        self.release_dates=[]
        self.parse_tables=parse_tables

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='tbody' and 'mobile-only' in attrs.get('class',''):self.mobile=True
        if self.mobile:return
        if tag=='span' and 'module_date-text' in attrs.get('class',''):self.in_publication=True
        if tag=='time' and attrs.get('datetime'):self.release_dates.append(attrs['datetime'][:10])
        if tag in ('script','style'): self.ignored+=1
        if tag=='title': self.in_title=True
        if tag=='div': self.stack.append(attrs.get('id',''))
        if tag=='walrus-render-on-client' and attrs.get('componentkey'):
            key=attrs['componentkey']
            if key in ('ProductIdSetterForPPContainerV3','DistributionV3','PortfolioCharacteristicsV3','KeyFundFactsV3','FeeTableV3'):
                if key in self.components: raise ValueError('Duplicate financial component')
                self.components[key]=json.loads(attrs.get('componentprops','{}'),parse_float=Decimal)
        if tag=='table' and self.parse_tables:
            if self.table is not None: raise ValueError('Nested financial table unsupported')
            self.table=dict(scope=tuple(self.stack),rows=[],summary=attrs.get('summary',''),context=' '.join(' '.join(self.text).split())[-250:])
        if tag=='tr' and self.table is not None: self.row=[]
        if tag in ('td','th') and self.row is not None:
            if attrs.get('colspan','1')!='1' or attrs.get('rowspan','1')!='1':
                self.table['ambiguous']=True
            self.cell=[]

    def handle_data(self,data):
        if self.ignored or self.mobile:return
        self.text.append(data)
        if self.in_publication:self.publication.append(data)
        if self.in_title:self.title.append(data)
        if self.cell is not None:self.cell.append(data)

    def handle_endtag(self,tag):
        if tag=='tbody' and self.mobile:self.mobile=False;return
        if self.mobile:return
        if tag=='span':self.in_publication=False
        if tag in ('script','style'): self.ignored=max(0,self.ignored-1)
        if tag=='title':self.in_title=False
        if tag=='div' and self.stack:self.stack.pop()
        if tag in ('td','th') and self.cell is not None:
            self.row.append(' '.join(' '.join(self.cell).split()));self.cell=None
        if tag=='tr' and self.row is not None:
            self.table['rows'].append(self.row);self.row=None
        if tag=='table' and self.table is not None:
            self.tables.append(self.table);self.table=None


def financial_date(value):
    """Accept only observed unambiguous US issuer date formats."""
    for fmt in ('%m/%d/%Y','%m/%d/%y','%b %d, %Y','%B %d, %Y','%Y%m%d','%Y-%m-%d'):
        try:return datetime.strptime(str(value).strip(),fmt).date().isoformat()
        except ValueError:pass
    raise ValueError('Unsupported issuer date')


def _base(ticker,identity,asof):
    return dict(ticker=ticker,instrument_id=identity['instrument_id'],share_class=identity['share_class'],
        currency=identity['currency'],period_start=asof,period_end=asof,effective_date=asof,
        publication_date='',publication_date_basis='issuer_financial_disclosure',
        measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable')


def parse_issuer_html(document,spec):
    if document['content_type']!='text/html':raise ValueError('HTML content type required')
    if len(document['body'])>8_000_000:raise ValueError('Oversized issuer HTML')
    page=FinancialHTML(parse_tables=spec.adapter!='issuer_declaration_html');page.feed(document['body'].decode('utf-8-sig'))
    if page.table is not None or page.cell is not None:raise ValueError('Truncated financial table')
    if len(spec.instruments)!=1:raise ValueError('One reviewed product per document required')
    ticker,identity=next(iter(spec.instruments.items()))
    title=' '.join(' '.join(page.title).split())
    summary=identity.get('table_summary')
    if identity['fund_name'].casefold() not in title.casefold() and not (summary and any(t['summary']==summary for t in page.tables)):
        raise ValueError('Issuer document identity mismatch')
    if spec.adapter=='ishares_product_html':return _ishares(page,spec,ticker,identity)
    if spec.adapter=='issuer_declaration_html':return _declaration(page,spec,ticker,identity)
    if spec.adapter=='issuer_cash_release_html':return _cash_release(page,spec,ticker,identity)
    result=[];event_counts={}
    headers=list(spec.field_map.values())
    scope=identity.get('table_scope','')
    selected=[t for t in page.tables if t['rows'] and t['rows'][0]==headers and (not scope or scope in t['scope']) and (not summary or t['summary']==summary)]
    if not selected:raise ValueError('Reviewed dividend columns/scope missing')
    for table in selected:
        if table.get('ambiguous'):raise ValueError('Spanning dividend cells unsupported')
        for cells in table['rows'][1:]:
            if not cells:continue
            if len(cells)!=len(headers):raise ValueError('Changed dividend table layout')
            raw=dict(zip(spec.field_map,cells))
            dates={k:financial_date(v) for k,v in raw.items() if k.endswith('_date')}
            if identity.get('history_start') and dates['payment_date']<identity['history_start']:continue
            # Annual subtotal rows and commentary are not payment records.
            amount=raw['value']
            numeric_format=identity.get('amount_format')=='usd_per_share_numeric'
            if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?' if numeric_format else r'\$\s*[0-9]+(?:\.[0-9]+)?',amount):raise ValueError('Explicit USD per-share amount required')
            pay=dates['payment_date'];effective=dates.get('declaration_date',dates.get('record_date',pay))
            kind=identity.get('distribution_kind','unspecified')
            if raw.get('type'):
                if raw['type']=='Cash, quarterly':kind='ordinary'
                elif raw['type']=='Cash, special':kind='special'
                else:raise ValueError('Unsupported dividend type')
            # Multiple disclosed rows can share every date (e.g. regular and
            # extra REIT payments). Preserve source-row components instead of
            # merging by date/amount or inventing a special/tax classification.
            event=(pay,kind,dates.get('record_date',''))
            event_counts[event]=event_counts.get(event,0)+1
            row={**_base(ticker,identity,effective),**dates, 'metric':'distribution_per_share',
                'value':amount if numeric_format else amount[1:].strip(),'original_value':amount,'unit':'currency_per_share',
                'measurement':'declared' if dates.get('declaration_date') else 'historical',
                'distribution_kind':kind,'adjustment':'unadjusted',
                'subject_id':'payment:'+pay+':'+kind+':record:'+dates.get('record_date','')+':row:'+str(event_counts[event])}
            result.append(row)
    regular=[r for r in result if r.get('declaration_date') and r['distribution_kind']=='ordinary']
    if regular:
        latest=max(regular,key=lambda r:r['declaration_date'])
        if 'dividend_per_share' in spec.metrics:result.append({**latest,'metric':'dividend_per_share'})
        if 'dividend_frequency' in spec.metrics and 'type' in spec.field_map:
            # The reviewed grammar accepts explicit Cash, quarterly or special;
            # only the former produces an ordinary record above.
            result.append({**latest,'metric':'dividend_frequency','value':'quarterly','unit':'category','measurement':'point_in_time'})
    return result


def _declaration(page,spec,ticker,identity):
    """Reviewed release sentence grammar; no arbitrary prose/number inference."""
    subject=identity.get('declaration_subject','')
    if not subject:raise ValueError('Reviewed declaration subject required')
    text=' '.join(' '.join(page.text).split())
    pattern=re.escape(subject)+r' will pay its next (monthly|quarterly|annual) cash dividend of \$([0-9]+\.[0-9]+) per share on ([A-Za-z]+ [0-9]{1,2}, [0-9]{4}), to all shareholders of record on ([A-Za-z]+ [0-9]{1,2}, [0-9]{4})\.'
    matches=list(re.finditer(pattern,text))
    if len(matches)!=1:raise ValueError('Declaration sentence missing or ambiguous')
    publication=financial_date(' '.join(page.publication).strip())
    frequency,amount,pay,record=matches[0].groups()
    base={**_base(ticker,identity,publication),'publication_date':publication,'declaration_date':publication,
        'payment_date':financial_date(pay),'record_date':financial_date(record),'measurement':'declared',
        'distribution_kind':'ordinary','adjustment':'unadjusted','subject_id':'payment:'+financial_date(pay)+':ordinary'}
    rows=[{**base,'metric':metric,'value':amount,'unit':'currency_per_share'} for metric in ('dividend_per_share','distribution_per_share') if metric in spec.metrics]
    if 'dividend_frequency' in spec.metrics:rows.append({**base,'metric':'dividend_frequency','value':frequency,'unit':'category','measurement':'point_in_time'})
    return rows


def _cash_release(page,spec,ticker,identity):
    """Common-stock table only; never mix senior-common/preferred payments."""
    marker='Table 1: Summary of common stock cash distributions:'
    tables=[t for t in page.tables if t['context'].endswith(marker)]
    if len(tables)!=1 or len(page.release_dates)!=1:raise ValueError('Unambiguous release/common-stock table required')
    published=financial_date(page.release_dates[0]);year=published[:4];rows=tables[0]['rows']
    if rows[0]!=['Record Date','Payment Date','','Cash Distribution','']:raise ValueError('Changed common-stock table header')
    result=[];total=Decimal(0)
    for r in rows[1:-1]:
        if len(r)!=6 or r[2]!='' or r[3]!='$' or r[5]!='':raise ValueError('Changed common-stock financial cells')
        record=financial_date(r[0]+', '+year);pay=financial_date(r[1]+', '+year)
        value=decimal_value(r[4]);total+=value
        result.append({**_base(ticker,identity,published),'publication_date':published,'declaration_date':published,
            'record_date':record,'payment_date':pay,'metric':'distribution_per_share','value':r[4],
            'unit':'currency_per_share','measurement':'declared','distribution_kind':'reit_distribution',
            'adjustment':'unadjusted','subject_id':'payment:'+pay+':common'})
    last=rows[-1]
    if len(last)!=6 or last[1].replace(' :',':')!='Total for the Quarter:' or last[3]!='$' or decimal_value(last[4])!=total:
        raise ValueError('Common-stock total does not reconcile')
    return result


def _ishares(page,spec,ticker,identity):
    c=page.components
    binding=c.get('ProductIdSetterForPPContainerV3',{})
    product=spec.url_template.split('/')[5]
    if binding.get('ticker')!=ticker or binding.get('currencyCode')!=identity['currency'] or str(binding.get('productId'))!=product:
        raise ValueError('iShares product/ticker/currency mismatch')
    facts=c.get('KeyFundFactsV3',{}).get('dataPoints',{})
    if facts.get('cusip',{}).get('formattedValue')!=identity['instrument_id'].removeprefix('CUSIP:'):
        raise ValueError('iShares CUSIP mismatch')
    result=[]
    columns=c.get('DistributionV3',{}).get('distributionTableData',[])
    if 'distribution_per_share' in spec.metrics:
        names=[x.get('name') for x in columns]
        required={'recordDate','exDate','payableDate','totalDistribution'}
        if not required<=set(names) or len(set(names))!=len(names):raise ValueError('Distribution columns missing/duplicated')
        cols={x['name']:x for x in columns}
        size=len(cols['totalDistribution']['value'])
        if not 0<size<=20000 or any(len(cols[k]['value'])!=size for k in required):raise ValueError('Misaligned distribution arrays')
        if cols['totalDistribution'].get('prefix')!=['$']*size:raise ValueError('Distribution USD unit missing')
        for i in range(size):
            pay=financial_date(cols['payableDate']['value'][i]);ex=financial_date(cols['exDate']['value'][i])
            value=cols['totalDistribution']['value'][i];decimal_value(value)
            result.append({**_base(ticker,identity,ex),'metric':'distribution_per_share','value':value,
                'unit':'currency_per_share','measurement':'historical','distribution_kind':'variable_distribution',
                'adjustment':'unadjusted','payment_date':pay,'record_date':financial_date(cols['recordDate']['value'][i]),
                'ex_dividend_date':ex,'subject_id':'payment:'+pay+':total'})
    # Values without their own explicit as-of date are intentionally withheld.
    characteristics=c.get('PortfolioCharacteristicsV3',{}).get('dataPoints',{})
    for key,metric,label,suffix,unit,measurement in (
        ('modelOad','duration','Effective Duration',' yrs','years','point_in_time'),
        ('weightedAvgLife','maturity','Weighted Avg Maturity',' yrs','years','point_in_time'),
        ('thirtyDaySecYield','sec_yield','30 Day SEC Yield','%','percent','sec_30_day')):
        if metric not in spec.metrics:continue
        data=characteristics.get(key,{})
        if not data:continue
        if data.get('label')!=label:raise ValueError('Changed fund characteristic label')
        formatted=data.get('formattedValue','')
        if not formatted.endswith(suffix):raise ValueError('Changed fund characteristic unit')
        asof=financial_date(data['formattedAsOfDate']);value=formatted[:-len(suffix)];decimal_value(value)
        result.append({**_base(ticker,identity,asof),'metric':metric,'value':value,'original_value':formatted,
            'unit':unit,'measurement':measurement})
    if not result:raise ValueError('No supported dated financial data')
    return result
