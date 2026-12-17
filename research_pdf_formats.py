"""Reviewed JPMorgan fact-sheet cells, authenticated by spatial relationships.

No text-order table inference, OCR, PDF actions or external resources. Only the
first page's explicitly labelled expense and yield cells are admitted. Different
gross/net fees and changed/misaligned yield columns are withheld as ambiguous.
"""
import io
import re
from datetime import datetime
from research_evidence import decimal_value
from research_issuer_formats import _base,financial_date


def _lines(words):
    lines=[]
    for word in sorted(words,key=lambda w:(w['top'],w['x0'])):
        if not lines or abs(lines[-1][0]['top']-word['top'])>1:lines.append([])
        lines[-1].append(word)
    return [sorted(line,key=lambda w:w['x0']) for line in lines]


def _text(line):return ' '.join(w['text'] for w in line)


def _parse_jpm_factsheet(document,spec):
    """Require fund name, ticker, labelled CUSIP, dated header and named units."""
    import pdfplumber
    if document['content_type']!='application/pdf' or not document['body'].startswith(b'%PDF-') or len(document['body'])>8_000_000:
        raise ValueError('Bounded PDF document required')
    if len(spec.instruments)!=1:raise ValueError('One reviewed fact-sheet identity required')
    ticker,identity=next(iter(spec.instruments.items()))
    with pdfplumber.open(io.BytesIO(document['body'])) as pdf:
        if not 1<=len(pdf.pages)<=4:raise ValueError('Unexpected fact-sheet page count')
        page=pdf.pages[0]
        if not 550<=page.width<=650 or not 750<=page.height<=900:raise ValueError('Changed fact-sheet geometry')
        words=page.extract_words()
        if len(words)>10000:raise ValueError('Oversized fact-sheet content')
        lines=_lines(words)
        top=[_text(line) for line in lines if line[0]['top']<100]
        if identity['fund_name'] not in top or 'Ticker: '+ticker not in top:raise ValueError('Fact-sheet name/ticker mismatch')
        dated=[re.fullmatch(r'Fact Sheet ([A-Za-z]+ [0-9]{1,2}, [0-9]{4})',line.replace('| ','').strip()) for line in top]
        dated=[m[1] for m in dated if m]
        if len(dated)!=1:raise ValueError('Fact-sheet effective date missing/ambiguous')
        asof=financial_date(dated[0])
        cusips=[w for w in words if w['text']=='CUSIP']
        if len(cusips)!=1:raise ValueError('Labelled CUSIP required')
        label=cusips[0]
        candidates=[w for w in words if 0<w['top']-label['top']<15 and abs(w['x0']-label['x0'])<1 and re.fullmatch('[A-Z0-9]{9}',w['text'])]
        if len(candidates)!=1 or identity['instrument_id']!='CUSIP:'+candidates[0]['text']:raise ValueError('Fact-sheet CUSIP mismatch')
        result=[]
        left=_lines([w for w in words if page.width/4<=w['x0']<page.width/2])
        expense_headers=[line for line in left if _text(line)=='Annual expenses (%)']
        if 'expense_ratio' in spec.metrics:
            if len(expense_headers)!=1:raise ValueError('Annual expense unit header required')
            header=expense_headers[0][0]
            expenses={}
            for kind in ('Gross','Net'):
                cells=[line for line in left if re.fullmatch(kind+r' Expenses: [0-9]+(?:\.[0-9]+)?',_text(line)) and 0<line[0]['top']-header['top']<30 and abs(line[0]['x0']-header['x0'])<1]
                if len(cells)!=1:raise ValueError('Expense label/value alignment changed')
                expenses[kind]=cells[0][-1]['text']
            if decimal_value(expenses['Gross'])!=decimal_value(expenses['Net']):raise ValueError('Gross/net expense conventions differ')
            result.append({**_base(ticker,identity,asof),'metric':'expense_ratio','value':expenses['Gross'],
                'unit':'percent','original_unit':'Annual expenses (%); equal Gross Expenses / Net Expenses'})
        if 'sec_yield' in spec.metrics:
            right=_lines([w for w in words if w['x0']>=page.width/2])
            yields=[line for line in right if re.fullmatch(r'30-day SEC yield [+-]?[0-9]+(?:\.[0-9]+)? [+-]?[0-9]+(?:\.[0-9]+)?',_text(line))]
            if len(yields)!=1:raise ValueError('Unique subsidized 30-day SEC yield row required')
            line=yields[0]
            headers=[r for r in right if 0<line[0]['top']-r[0]['top']<20 and re.fullmatch(r'As of [0-9/]+ As of [0-9/]+',_text(r))]
            units=[r for r in right if _text(r)=='Yield (%)' and 0<line[0]['top']-r[0]['top']<40]
            if len(headers)!=1 or len(units)!=1:raise ValueError('Yield dates/percent unit missing')
            dates=[w for w in headers[0] if re.fullmatch(r'[0-9]{1,2}/[0-9]{1,2}/[0-9]{2}',w['text'])]
            values=line[-2:]
            if len(dates)!=2 or any(abs(v['x0']-d['x0'])>3 for v,d in zip(values,dates)):
                raise ValueError('Yield date/value columns do not align')
            effective=financial_date(dates[0]['text'])
            if effective!=asof or financial_date(dates[1]['text'])>=effective:raise ValueError('Yield periods inconsistent with fact-sheet date')
            result.append({**_base(ticker,identity,effective),'metric':'sec_yield','value':values[0]['text'],
                'unit':'percent','measurement':'sec_30_day','original_unit':'Yield (%); 30-day SEC yield'})
        if not result:raise ValueError('No supported fact-sheet financial cells')
        return result


def parse_jpm_factsheet(document,spec):
    """Convert parser/library failures into a bounded unsupported-format result."""
    try:return _parse_jpm_factsheet(document,spec)
    except ValueError:raise
    except Exception:raise ValueError('Malformed or unsupported issuer PDF') from None
