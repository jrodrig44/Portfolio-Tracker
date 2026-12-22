"""Presentation-only financial formatting and complete safe export regressions."""
import copy
import re
import unittest
from unittest.mock import patch
from tests.test_enhancement4_presentation import assessment
from portfolio_ai_presentation import (formatted, readable_label, assumptions_markdown, build_view,
    section_markdown, export_markdown, detail_markdown, table, chart_options, SECTIONS, TITLES)


class FinancialFormattingTests(unittest.TestCase):
    def test_negative_currency_sign_precedes_symbol(self):
        self.assertEqual(formatted(-2200,'value_change'),'-$2,200.00')

    def test_positive_currency_has_grouping(self):
        self.assertEqual(formatted(11000,'portfolio_value'),'$11,000.00')

    def test_zero_currency_is_available(self):
        self.assertEqual(formatted(0,'annual_income'),'$0.00')

    def test_configured_currency_is_respected(self):
        self.assertEqual(formatted(-2200,'market_value','EUR'),'-EUR 2,200.00')

    def test_fractional_assumptions_become_percentages_once(self):
        for field in ('capital_appreciation','dividend_growth','inflation','contribution_growth'):
            self.assertEqual(formatted(.025,field),'2.50%')

    def test_percentage_point_fields_are_not_rescaled(self):
        self.assertEqual(formatted(2.5,'inflation_pct'),'2.50%')
        self.assertEqual(formatted(10,'espp_discount_pct'),'10.00%')

    def test_negative_and_zero_rates(self):
        self.assertEqual(formatted(-.025,'capital_appreciation'),'-2.50%')
        self.assertEqual(formatted(0,'contribution_growth'),'0.00%')

    def test_integer_and_fractional_horizons(self):
        self.assertEqual(formatted(13,'investment_horizon_years'),'13 years')
        self.assertEqual(formatted(1,'years'),'1 year')
        self.assertEqual(formatted(1.25,'estimated_years'),'1.25 years')

    def test_months_counts_and_shares(self):
        self.assertEqual(formatted(6,'estimated_months_away'),'6 months')
        self.assertEqual(formatted(1234,'holding_count'),'1,234')
        self.assertEqual(formatted(1.125,'shares'),'1.125')

    def test_booleans_are_readable_not_numeric(self):
        self.assertEqual(formatted(False,'reinvest_dividends'),'No')
        self.assertEqual(formatted(True,'reinvest_dividends'),'Yes')

    def test_purchase_frequency_labels(self):
        self.assertEqual(formatted('6_months','espp_purchase_frequency'),'Every 6 Months')
        self.assertEqual(formatted('6_months','purchase_frequency'),'Every 6 Months')
        self.assertEqual(readable_label('approximately_every_6_months'),'Approximately Every 6 Months')

    def test_stress_identifier_labels(self):
        for source,expected in [('bear_market','Bear Market'),('market_correction','Market Correction'),
            ('employer_decline','Employer Stock Decline'),('dividend_reduction','Dividend Income Reduction')]:
            self.assertEqual(formatted('stress:'+source,'id'),expected)

    def test_projection_and_comparison_labels(self):
        self.assertEqual(readable_label('projection:Moderate:13'),'Moderate / 13 years')
        value=readable_label('comparison:Moderate:regular_only:13')
        self.assertIn('Regular Contributions Only',value);self.assertNotIn('regular_only',value)

    def test_missing_and_nonfinite_values(self):
        for value in (None,float('nan'),float('inf')): self.assertEqual(formatted(value,'market_value'),'Unavailable')

    def test_table_escaping_and_security_remain_active(self):
        output=table([{'name':'Fund | Name\n<script>evil</script>','market_value':-2200}])
        self.assertIn('&#124;',output);self.assertIn('&lt;script&gt;',output)
        self.assertNotIn('<script>',output);self.assertIn('-$2,200.00',output)

    def test_chart_labels_do_not_change_input_ids(self):
        rows=[{'id':'stress:bear_market','value_change':-2200}];before=copy.deepcopy(rows)
        self.assertEqual(chart_options(rows,'value_change')['xAxis']['data'],['Bear Market'])
        self.assertEqual(rows,before)


class AssumptionAndExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result,_=assessment(11)
        cls.view=build_view(result.integrated_result,result.result_markdown)

    def test_nested_assumptions_are_side_by_side(self):
        output=assumptions_markdown(self.view)
        self.assertIn('| Assumption | Conservative | Moderate | Optimistic |',output)
        self.assertIn('| Capital Appreciation | 2.00% | 4.00% | 6.00% |',output)
        for value in ('2.50%','Dividend Growth','Contribution Growth','Dividend Reinvestment','Dividend Cash Policy','Every 6 Months','10.00%','13 years'):
            self.assertIn(value,output)
        self.assertNotIn('{',output);self.assertNotIn('&#x27;',output)

    def test_false_reinvestment_and_cash_policy_preserved(self):
        view=copy.deepcopy(self.view)
        view['display']['financial_calculations']['configuration']['projection_assumptions']['Moderate'].update(reinvest_dividends=False,dividend_cash_policy='withdraw')
        output=assumptions_markdown(view)
        self.assertIn('| Dividend Reinvestment | Yes | No | Yes |',output)
        self.assertIn('Withdraw as Cash',output)

    def test_historical_captured_configuration_fallback(self):
        view=copy.deepcopy(self.view);view['display']={}
        self.assertIn('2.50%',assumptions_markdown(view))
        view['bundle']['request_data'].pop('projection_assumptions',None)
        self.assertIn('unavailable',assumptions_markdown(view))

    def test_identical_metadata_cross_referenced_without_loss(self):
        metadata={'methodology':'Fictional complete method '+('word '*40),'coverage_pct':100,'assumptions':{'inflation':.025}}
        value={'first':{'years':1,'metadata':metadata},'second':{'years':13,'metadata':copy.deepcopy(metadata)}}
        before=copy.deepcopy(value);output=detail_markdown(value)
        self.assertEqual(output.count('Fictional complete method'),1)
        self.assertIn('See calculation detail',output);self.assertIn('13 years',output)
        self.assertEqual(value,before)

    def test_main_report_complete_and_appendices_separate(self):
        output=export_markdown(self.view)
        for key in SECTIONS: self.assertEqual(output.count('\n## '+TITLES[key]+'\n'),1)
        for row in self.view['holdings']: self.assertIn('### '+row['ticker'],output)
        self.assertIn('## Appendix A',output);self.assertIn('## Appendix B',output)
        self.assertLess(output.index('## Data Quality and Limitations'),output.index('## Appendix A'))

    def test_assessment_values_and_evidence_ids_unchanged(self):
        before=copy.deepcopy(self.view)
        output=export_markdown(self.view)
        self.assertEqual(self.view,before)
        self.assertIn('app:portfolio',output)
        for row in self.view['holdings']: self.assertIn('holding:'+row['ticker'],output)
        ordinary=section_markdown(self.view,'stress_testing')
        self.assertNotRegex(ordinary,r'\| stress:')

    def test_old_assessment_fallback_still_safe(self):
        output=export_markdown(build_view({},'Old report <script>unsafe</script> [bad](javascript:run())'))
        self.assertIn('Old report',output);self.assertNotIn('<script>',output);self.assertNotIn('javascript:',output)

    def test_export_does_not_request_external_data(self):
        with patch('httpx.get',side_effect=AssertionError('No HTTP')),patch('httpx.post',side_effect=AssertionError('No HTTP')):
            self.assertTrue(export_markdown(self.view))
