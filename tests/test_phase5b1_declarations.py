"""Exact issuer declaration grammar and common versus preferred table boundaries."""
import unittest
from research_sources import read_source_configuration
from research_retrieval import parse_rows


class DeclarationFormatTests(unittest.TestCase):
    def setUp(self):
        self.specs=read_source_configuration('docs/RESEARCH_SOURCES_PHASE5B1.example.json')[0]
        self.nvda=next(s for s in self.specs if s.source_id=='nvda-declarations')
        self.good=next(s for s in self.specs if s.source_id=='good-declarations')
        self.release='<title>NVIDIA Corporation</title><span class="module_date-text">November 17, 2026</span><p>NVIDIA will pay its next quarterly cash dividend of $0.25 per share on December 23, 2026, to all shareholders of record on December 2, 2026.</p>'
    def parse(self,html,spec):return parse_rows(dict(body=html.encode(),content_type='text/html'),spec)
    def test_valid_declaration(self):
        rows=self.parse(self.release,self.nvda);self.assertEqual(rows[0]['value'],'0.25');self.assertEqual(rows[0]['payment_date'],'2026-12-23');self.assertEqual(rows[-1]['value'],'quarterly')
    def test_missing_release_date(self):
        with self.assertRaises(ValueError):self.parse(self.release.replace('November 17, 2026',''),self.nvda)
    def test_duplicate_declaration(self):
        with self.assertRaises(ValueError):self.parse(self.release+self.release,self.nvda)
    def test_changed_declaration_units(self):
        with self.assertRaises(ValueError):self.parse(self.release.replace('$0.25','25%'),self.nvda)
    def cash_release(self,amount='0.10',total='0.30'):
        header='<tr><td>Record Date</td><td>Payment Date</td><td></td><td colspan="2">Cash Distribution</td><td></td></tr>'
        rows=''.join('<tr><td>'+record+'</td><td>'+pay+'</td><td></td><td>$</td><td>'+amount+'</td><td></td></tr>' for record,pay in [('July 24','July 31'),('August 18','August 31'),('September 21','September 30')])
        end='<tr><td></td><td>Total for the Quarter:</td><td></td><td>$</td><td>'+total+'</td><td></td></tr>'
        return '<title>Gladstone Commercial Corporation</title><time datetime="2026-07-14T16:15:00"></time><p>Table 1: Summary of common stock cash distributions:</p><table>'+header+rows+end+'</table>'
    def test_common_stock_only(self):
        html=self.cash_release()+'<p>Table 2: Summary of Senior Common cash distributions:</p>'+self.cash_release(amount='0.0875',total='0.2625').split('<table>')[1].join(['<table>',''])
        rows=self.parse(html,self.good);self.assertEqual(len(rows),3);self.assertTrue(all(r['value']=='0.10' for r in rows))
    def test_bad_quarter_total(self):
        with self.assertRaises(ValueError):self.parse(self.cash_release(total='9'),self.good)
    def test_preferred_table_not_substituted(self):
        with self.assertRaises(ValueError):self.parse(self.cash_release().replace('common stock','preferred stock'),self.good)
    def test_cash_currency_marker_required(self):
        with self.assertRaises(ValueError):self.parse(self.cash_release().replace('<td>$</td>','<td>EUR</td>'),self.good)


if __name__=='__main__':unittest.main()
