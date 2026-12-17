"""Real synthetic PDF bytes exercise cell coordinates and named financial units."""
import io
import unittest
from dataclasses import replace
from research_sources import read_source_configuration
from research_retrieval import parse_rows
from research_evidence import verify_row,current_evidence,ResearchRequest
from tests.phase5a_fixtures import NOW


def fixture(**changes):
    """Generate an isolated text PDF with the reviewed two-column relationships."""
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter();page=writer.add_blank_page(width=612,height=792)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    cells=[('date',17,770,'Fact Sheet November 30, 2026'),('title',17,730,'JPMorgan Equity Premium Income ETF'),('ticker',17,710,'Ticker: JEPI'),
        ('cusip_label',17,450,'CUSIP'),('cusip',17,440,'46641Q332'),('expense_unit',157,460,'Annual expenses (%)'),('gross',157,450,'Gross Expenses: 0.350'),('net',157,440,'Net Expenses: 0.350'),
        ('yield_unit',317,300,'Yield (%)'),('date_label1',490,290,'As of'),('yield_date',514,290,'11/30/26'),('date_label2',546,290,'As of'),('prior_date',570,290,'9/30/26'),('yield_label',317,278,'30-day SEC yield'),('yield',514,278,'8.21'),('prior_yield',570,278,'7.45')]
    content=[]
    for key,x,y,text in cells:
        if key in changes:text=changes[key]
        if text is None:continue
        if key=='yield' and 'yield_x' in changes:x=changes['yield_x']
        text=text.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
        content.append(f'BT /F1 7 Tf {x} {y} Td ({text}) Tj ET')
    stream=DecodedStreamObject();stream.set_data('\n'.join(content).encode('ascii'));page[NameObject('/Contents')]=writer._add_object(stream)
    output=io.BytesIO();writer.write(output);return output.getvalue()


class FactSheetTests(unittest.TestCase):
    def setUp(self):self.spec=next(s for s in read_source_configuration('docs/RESEARCH_SOURCES_PHASE5B1.example.json')[0] if s.adapter=='jpm_factsheet_pdf')
    def parse(self,**changes):return parse_rows(dict(body=fixture(**changes),content_type='application/pdf'),self.spec)
    def test_real_pdf_cell_extraction(self):
        rows=self.parse();self.assertEqual([(r['metric'],r['value']) for r in rows],[('expense_ratio','0.350'),('sec_yield','8.21')])
    def test_full_evidence_validation(self):
        q=ResearchRequest('JEPI','option_income_etf','CUSIP:46641Q332','ETF Shares')
        fs=[current_evidence(verify_row(r,q,self.spec,self.spec.url_template,'fixture',NOW),NOW) for r in self.parse()]
        self.assertTrue(all(f.status=='Verified' for f in fs));self.assertEqual(fs[1].measurement,'sec_30_day')
    def test_wrong_ticker(self):
        with self.assertRaises(ValueError):self.parse(ticker='Ticker: OTHER')
    def test_wrong_cusip(self):
        with self.assertRaises(ValueError):self.parse(cusip='999999999')
    def test_wrong_name(self):
        with self.assertRaises(ValueError):self.parse(title='Unrelated ETF')
    def test_missing_document_date(self):
        with self.assertRaises(ValueError):self.parse(date='Fact Sheet')
    def test_expense_units_required(self):
        with self.assertRaises(ValueError):self.parse(expense_unit='Annual expenses (USD)')
    def test_gross_net_mismatch(self):
        with self.assertRaises(ValueError):self.parse(net='Net Expenses: 0.300')
    def test_missing_expense_label(self):
        with self.assertRaises(ValueError):self.parse(gross='Expenses: 0.350')
    def test_misaligned_yield_cell(self):
        with self.assertRaises(ValueError):self.parse(yield_x=500)
    def test_yield_must_be_dated(self):
        with self.assertRaises(ValueError):self.parse(yield_date='As of unknown')
    def test_yield_date_matches_fact_sheet(self):
        with self.assertRaises(ValueError):self.parse(yield_date='10/30/26')
    def test_yield_must_be_percent(self):
        with self.assertRaises(ValueError):self.parse(yield_unit='Yield (USD)')
    def test_distribution_yield_is_not_sec_yield(self):
        with self.assertRaises(ValueError):self.parse(yield_label='Distribution yield')
    def test_unsubsidized_not_substituted(self):
        with self.assertRaises(ValueError):self.parse(yield_label='30-day SEC yield (unsubsidized)')
    def test_malformed_document(self):
        with self.assertRaises(ValueError):parse_rows(dict(body=b'%PDF-bad',content_type='application/pdf'),self.spec)
    def test_wrong_content_type(self):
        with self.assertRaises(ValueError):parse_rows(dict(body=fixture(),content_type='text/html'),self.spec)
    def test_pdf_destination_scope(self):
        with self.assertRaises(ValueError):replace(self.spec,url_template='https://other.example/FS-JEPI.PDF')


if __name__=='__main__':unittest.main()
