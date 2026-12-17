"""Bounded public HTTPS retrieval with explicit source approval and pinned DNS.

No proxy/environment credentials, cookies, local resources or model-chosen URLs
are used. Redirects need an exact approved URL and a fresh public-address check.
"""
from dataclasses import dataclass,field,asdict
import csv
import hashlib
import http.client
import io
import math
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit,urljoin
from decimal import Decimal


@dataclass(frozen=True)
class SourceSpec:
    """Human-reviewed issuer/exchange/publication adapter, never supplied by AI.

    Mappings bind public identifiers/share classes and reported columns. Approval
    asserts source ownership/access policy, not correctness of retrieved facts.
    """
    source_id: str
    organization: str
    tier: int
    source_type: str
    url_template: str
    security_types: tuple
    metrics: tuple
    adapter: str = 'json_rows'
    instruments: dict = field(default_factory=dict)
    field_map: dict = field(default_factory=dict)
    rows_path: str = 'records'
    redirects: tuple = ()
    access_policy_reviewed: bool = False
    metadata_map: dict = field(default_factory=dict)
    literal_fields: dict = field(default_factory=dict)
    value_maps: dict = field(default_factory=dict)
    enabled: bool = True
    approved_domain: str = ''
    access_policy_url: str = ''
    minimum_interval_seconds: float = 1.0
    request_timeout_seconds: float = 5.0

    def __post_init__(self):
        """Validate adapter scope before any public request can be constructed."""
        if type(self.enabled) is not bool: raise ValueError('Source enabled must be boolean')
        if type(self.minimum_interval_seconds) not in (int,float) or not math.isfinite(self.minimum_interval_seconds) or not 1<=self.minimum_interval_seconds<=60:raise ValueError('Invalid source rate limit')
        if type(self.request_timeout_seconds) not in (int,float) or not math.isfinite(self.request_timeout_seconds) or not 0<self.request_timeout_seconds<=30:raise ValueError('Invalid source timeout')
        if not isinstance(self.source_id,str) or not self.source_id or not isinstance(self.organization,str) or not self.organization: raise ValueError('Source identification is required')
        candidate=self.url_template.replace('{ticker}','PUBLIC').replace('{cik}','0000000001')
        parsed=validate_url(candidate,{candidate})
        # A private SEC contact must never be redirected to another publisher,
        # even if a local configuration incorrectly labels it a SEC source.
        if self.source_type=='sec' and parsed.hostname not in ('www.sec.gov','data.sec.gov'): raise ValueError('SEC identification is restricted to official SEC destinations')
        for redirect in self.redirects:
            destination=validate_url(redirect,{redirect})
            if self.source_type=='sec' and destination.hostname not in ('www.sec.gov','data.sec.gov'): raise ValueError('SEC redirects must remain on official SEC domains')
        if self.access_policy_url: validate_url(self.access_policy_url,{self.access_policy_url})
        if self.approved_domain and self.approved_domain!=parsed.hostname: raise ValueError('Source approved_domain does not match URL')
        from research_policy import METRICS,PROFILES
        if not self.security_types or any(k not in PROFILES or k in ('unresolved','other') for k in self.security_types): raise ValueError('Unsupported source security classification')
        if any(m not in METRICS for m in self.metrics): raise ValueError('Unsupported configured metric')
        if type(self.tier) is not int or self.tier not in (1,2,3) or self.access_policy_reviewed is not True: raise ValueError('Source needs explicit access/authority review')
        if self.source_type not in ('issuer','sec','exchange','financial_data','publication'): raise ValueError('Unapproved source type')
        if self.tier==1 and self.source_type not in ('issuer','sec'): raise ValueError('Tier 1 requires an original source')
        if self.adapter not in ('json_rows','csv_rows','sec_companyfacts','sec_directory','ishares_holdings_csv','issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html','jpm_factsheet_pdf'): raise ValueError('Unsupported source adapter')
        if self.adapter=='jpm_factsheet_pdf':
            if parsed.hostname!='am.jpmorgan.com' or not re.fullmatch(r'/content/dam/jpm-am-aem/americas/us/en/literature/fact-sheet/etfs/FS-[A-Z0-9]+\.PDF',parsed.path) or parsed.query or self.redirects or self.source_type!='issuer' or self.tier!=1 or self.organization!='J.P. Morgan Asset Management' or set(self.metrics)-{'expense_ratio','sec_yield'}:
                raise ValueError('Exact official JPMorgan fact-sheet scope required')
            if len(self.instruments)!=1 or not all(all(i.get(k) for k in ('fund_name','instrument_id','share_class','currency')) for i in self.instruments.values()):raise ValueError('Reviewed PDF identity required')
        if self.adapter in ('issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html'):
            if self.tier!=1 or self.source_type!='issuer' or not self.instruments or self.redirects:
                raise ValueError('HTML financial adapters require exact original issuer sources')
            for identity in self.instruments.values():
                if not all(identity.get(k) for k in ('instrument_id','share_class','currency','fund_name')):
                    raise ValueError('Reviewed HTML security identity required')
            if self.adapter=='ishares_product_html' and (parsed.hostname!='www.ishares.com' or self.organization!='BlackRock / iShares' or not re.fullmatch(r'/us/products/[0-9]+/[a-z0-9-]+',parsed.path)):
                raise ValueError('Exact official iShares product required')
        if self.adapter=='ishares_holdings_csv':
            if parsed.hostname!='www.ishares.com' or not re.fullmatch(r'/us/products/[0-9]+/[a-z0-9-]+/latest-holdings.csv',parsed.path) or parsed.query or self.redirects:
                raise ValueError('iShares adapter requires an exact official holdings download')
            if self.organization!='BlackRock / iShares' or self.tier!=1 or self.source_type!='issuer' or (not self.metrics or set(self.metrics)-{'holding_weight','sector_weight','geographic_weight'}): raise ValueError('Invalid iShares authority/metric scope')
            for ticker,identity in self.instruments.items():
                if not identity.get('fund_name') or not re.fullmatch(r'CUSIP:[A-Z0-9]{9}',identity.get('instrument_id','')) or identity.get('share_class')!='ETF Shares' or identity.get('currency')!='USD': raise ValueError('iShares identity requires reviewed fund name/CUSIP/ETF class/USD')
            if not self.instruments: raise ValueError('iShares reviewed instrument mapping is required')
        # Reviewed format semantics may supply units/conventions from a source
        # header, but never invent a financial value, identity or financial date.
        if set(self.literal_fields)-{'metric','unit','currency','measurement','distribution_kind','adjustment'}:
            raise ValueError('Source literal would manufacture financial evidence')
        from research_policy import CATEGORIES
        if set(self.value_maps)-set(CATEGORIES): raise ValueError('Only reviewed categorical normalization maps are supported')

    def url_for(self,request):
        """Substitute only validated public ticker/CIK; no portfolio parameters."""
        cik=request.instrument_id.removeprefix('CIK:')
        if '{cik}' in self.url_template and not re.fullmatch(r'\d{1,10}',cik): raise ValueError('Invalid CIK')
        if set(re.findall(r'\{([^{}]+)\}',self.url_template))-{'ticker','cik'}: raise ValueError('Private/unsupported URL template field')
        return self.url_template.format(ticker=request.ticker,cik=cik.zfill(10))

    def approves(self,url):
        """Bind retrieval to reviewed paths, not merely a trusted-looking host."""
        pattern=re.escape(self.url_template).replace(r'\{ticker\}',r'[A-Z0-9][A-Z0-9.\-]{0,19}').replace(r'\{cik\}',r'\d{10}')
        return bool(re.fullmatch(pattern,url)) or url in self.redirects

    def fingerprint(self):
        """Bind cached verification to the reviewed parser/identity/authority policy."""
        return hashlib.sha256(json.dumps(asdict(self),sort_keys=True,default=str).encode()).hexdigest()


def validate_url(url,approved):
    """Exact destinations plus HTTPS prevent suffix-host, userinfo and query leaks."""
    if not isinstance(url,str) or url not in approved or len(url)>2048 or any(c in url for c in '\r\n\\'):
        raise ValueError('Unapproved research URL')
    p=urlsplit(url)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443) or p.fragment:
        raise ValueError('Only anonymous public HTTPS is supported')
    if re.search(r'(?:key|token|auth|password|account|shares|basis|signature)=',p.query,re.I): raise ValueError('Private/credential query parameter')
    if '%' in p.hostname or p.hostname.endswith('.') or p.hostname in ('localhost','localhost.localdomain'): raise ValueError('Invalid public hostname')
    excluded=('reddit.com','facebook.com','x.com','twitter.com','stocktwits.com')
    if any(p.hostname==h or p.hostname.endswith('.'+h) for h in excluded): raise ValueError('Social/forum/unapproved publication source')
    try: ipaddress.ip_address(p.hostname)
    except ValueError: pass
    else: raise ValueError('Literal IP sources are not approved financial identities')
    return p


def public_addresses(host,resolver=socket.getaddrinfo):
    """Reject every answer if any DNS result is nonpublic (including IPv6)."""
    addresses=sorted({r[4][0] for r in resolver(host,443,type=socket.SOCK_STREAM)})
    def public_unicast(address):
        """Exclude multicast/reserved and IPv6 transition routes as well as LANs."""
        ip=ipaddress.ip_address(address)
        return (ip.is_global and not ip.is_multicast and not ip.is_reserved and not ip.is_unspecified
                and not getattr(ip,'sixtofour',None) and not getattr(ip,'teredo',None))
    if not addresses or not all(public_unicast(a) for a in addresses): raise ValueError('Nonpublic DNS destination')
    return addresses


def validate_sec_identity(user_agent):
    """SEC needs a declared application and real contact, not a corporation.

    Published examples use a company name; a personal application name plus
    reachable contact identifies the requester without inventing an employer.
    The value is never included in error text, diagnostics or source metadata.
    """
    if not isinstance(user_agent,str) or len(user_agent)>200 or any(c in user_agent for c in '\r\n'):
        raise ValueError('SEC application identification and valid contact email required')
    match=re.fullmatch(r'[^@]+\s+([A-Za-z0-9.!#$%&*+/=?^_`{|}~-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})',user_agent)
    if not match or match[1].lower().endswith(('@example.com','@example.org','@example.net')):
        raise ValueError('SEC application identification and valid contact email required')
    return True


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Connect to the checked IP, keeping certificate validation and SNI by host."""
    def __init__(self,host,address,timeout):
        super().__init__(host,timeout=timeout,context=ssl.create_default_context())
        self.address=address

    def connect(self):
        """No second DNS lookup or implicit proxy/tunnel can redirect the socket."""
        sock=socket.create_connection((self.address,443),timeout=self.timeout)
        try: self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
        except BaseException: sock.close();raise


_RATE_LOCK=threading.Lock()
_LAST_HOST={}


class PublicRetriever:
    """One bounded request at a time; no retries, code execution or paid calls."""
    def __init__(self,user_agent,*,timeout=5,max_bytes=8_000_000,max_requests=24,deadline_seconds=45,
                 minimum_interval=1.0,resolver=socket.getaddrinfo,connection_factory=_PinnedHTTPS):
        if not isinstance(user_agent,str) or not 8<=len(user_agent)<=200 or any(c in user_agent for c in '\r\n'):
            raise ValueError('Declared public application user agent required')
        if (not all(type(v) in (int,float) and math.isfinite(v) for v in (timeout,deadline_seconds,minimum_interval))
                or not 0<timeout<=30 or not 0<=deadline_seconds<=120 or not 0<=minimum_interval<=10
                or type(max_bytes) is not int or not 0<max_bytes<=16_000_000
                or type(max_requests) is not int or not 0<=max_requests<=100):
            raise ValueError('Invalid public retrieval limits')
        self.user_agent=user_agent;self.timeout=timeout;self.max_bytes=max_bytes
        self.max_requests=max_requests;self.deadline_seconds=deadline_seconds;self.minimum_interval=minimum_interval
        self.resolver=resolver;self.connection_factory=connection_factory;self.requests=0;self.started=None

    def fetch(self,spec,url):
        """Validate each redirect and streamed body; HTTP 200 is not verification."""
        if not spec.approves(url): raise ValueError('URL does not match reviewed source adapter')
        if self.started is None: self.started=time.monotonic()
        approved={url,*spec.redirects};target=url
        if spec.source_type=='sec': validate_sec_identity(self.user_agent)
        for _ in range(4):
            remaining=self.deadline_seconds-(time.monotonic()-self.started)
            if self.requests>=self.max_requests or remaining<=0: raise TimeoutError('Public retrieval budget exhausted')
            parsed=validate_url(target,approved)
            addresses=public_addresses(parsed.hostname,self.resolver)
            # Rate state is process-wide, covering concurrent manual sessions.
            with _RATE_LOCK:
                delay=max(0,max(self.minimum_interval,spec.minimum_interval_seconds)-(time.monotonic()-_LAST_HOST.get(parsed.hostname,0)))
                if delay>=remaining: raise TimeoutError('Public retrieval rate/deadline budget exhausted')
                if delay: time.sleep(delay)
                _LAST_HOST[parsed.hostname]=time.monotonic()
            connection=self.connection_factory(parsed.hostname,addresses[0],min(self.timeout,spec.request_timeout_seconds,remaining))
            self.requests+=1
            try:
                path=parsed.path or '/'
                if parsed.query: path+='?'+parsed.query
                connection.request('GET',path,headers={'User-Agent':self.user_agent if spec.source_type=='sec' else 'Portfolio Tracker public research/2.3.0','Accept':'application/json,text/csv,text/html,application/pdf','Accept-Encoding':'identity'})
                response=connection.getresponse()
                if response.status in (301,302,303,307,308):
                    target=urljoin(target,response.getheader('Location',''))
                    validate_url(target,approved)
                    continue
                if response.status!=200: raise ValueError('Public source unavailable: HTTP '+str(response.status))
                content_type=response.getheader('Content-Type','').split(';')[0].strip().lower()
                types=('application/pdf',) if spec.adapter=='jpm_factsheet_pdf' else ('text/html',) if spec.adapter in ('issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html') else ('text/csv','application/csv','text/plain') if spec.adapter=='ishares_holdings_csv' else ('application/json','text/csv','application/csv')
                if content_type not in types: raise ValueError('Unsupported source content type')
                if response.getheader('Content-Encoding','identity').lower()!='identity': raise ValueError('Compressed source content unsupported')
                length=response.getheader('Content-Length')
                if length and int(length)>self.max_bytes: raise ValueError('Oversized source document')
                body=bytearray()
                while True:
                    if time.monotonic()-self.started>=self.deadline_seconds: raise TimeoutError('Public retrieval deadline exceeded')
                    chunk=response.read(min(65536,self.max_bytes-len(body)+1))
                    if not chunk: break
                    body.extend(chunk)
                    if len(body)>self.max_bytes: raise ValueError('Oversized source document')
                return dict(url=target,status=200,body=bytes(body),content_type=content_type,fingerprint=hashlib.sha256(body).hexdigest())
            finally: connection.close()
        raise ValueError('Too many redirects')


def parse_rows(document,spec):
    """Extract only reviewed columns; page instructions/free prose are discarded.

    JSON/CSV adapters require explicit metadata in the source itself. Identity,
    period, currency and units cannot be manufactured from local field defaults.
    """
    if spec.adapter=='jpm_factsheet_pdf':
        from research_pdf_formats import parse_jpm_factsheet
        return parse_jpm_factsheet(document,spec)
    if spec.adapter in ('issuer_dividends_html','ishares_product_html','issuer_declaration_html','issuer_cash_release_html'):
        from research_issuer_formats import parse_issuer_html
        return parse_issuer_html(document,spec)
    if spec.adapter=='ishares_holdings_csv':
        from research_sources import parse_ishares_holdings
        return parse_ishares_holdings(document,spec)
    text=document['body'].decode('utf-8-sig',errors='strict')
    metadata={}
    if spec.adapter=='csv_rows':
        if document['content_type'] not in ('text/csv','application/csv'): raise ValueError('CSV adapter/type mismatch')
        rows=list(csv.DictReader(io.StringIO(text)))
    else:
        if document['content_type']!='application/json': raise ValueError('JSON adapter/type mismatch')
        root=json.loads(text,parse_float=Decimal,parse_constant=lambda v:(_ for _ in ()).throw(ValueError('Nonfinite source JSON')))
        for key,path in spec.metadata_map.items():
            value=root
            for part in path.split('.'):
                value=value.get(part) if isinstance(value,dict) else None
            if value is not None: metadata[key]=value
        rows=root
        for part in spec.rows_path.split('.') if spec.rows_path else ():
            if not isinstance(rows,dict): raise ValueError('Missing reviewed record path')
            rows=rows.get(part)
    if not isinstance(rows,list) or len(rows)>20000: raise ValueError('Unsupported source record collection')
    result=[]
    for row in rows:
        if not isinstance(row,dict): raise ValueError('Malformed source record')
        mapped={key:row.get(column) for key,column in spec.field_map.items()} if spec.field_map else dict(row)
        mapped={**spec.literal_fields,**metadata,**{k:v for k,v in mapped.items() if v is not None}}
        if 'metric' not in mapped and len(spec.metrics)==1: mapped['metric']=spec.metrics[0]
        metric=mapped.get('metric');value=mapped.get('value')
        if metric in spec.value_maps and value in spec.value_maps[metric]:
            mapped['original_value']=str(value);mapped['value']=spec.value_maps[metric][value]
        if isinstance(value,str) and value.endswith('%') and mapped.get('unit') in ('percent','percentage_points'):
            mapped['original_value']=value;mapped['value']=value[:-1]
        # CSV booleans require explicit publisher text, never Python truthiness.
        if isinstance(mapped.get('dataset_complete'),str): mapped['dataset_complete']=mapped['dataset_complete'].lower()=='true'
        if mapped.get('metric') in spec.metrics: result.append(mapped)
    return result
