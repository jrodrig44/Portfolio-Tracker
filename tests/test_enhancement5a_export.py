"""Synthetic regressions for comprehensive-report presentation found in isolation."""
import copy
import unittest
from unittest.mock import patch
from tests.enhancement3_fixtures import fixture
from portfolio_export import build_export_markdown,build_export_json


class ComprehensivePresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.payload=fixture(3)[2].payload

    def test_comprehensive_assumptions_use_shared_readable_tables(self):
        output=build_export_markdown(self.payload)
        block=output.split('## Projection Assumptions\n',1)[1].split('\n## Stress Testing',1)[0]
        self.assertIn('| Assumption | Conservative | Moderate | Optimistic |',block)
        self.assertIn('2.50%',block);self.assertIn('Every 6 Months',block)
        self.assertNotIn('```json',block);self.assertNotIn('capital_appreciation',block)

    def test_profile_and_calculation_sections_are_not_raw_configuration(self):
        output=build_export_markdown(self.payload)
        profile=output.split('## Investor Profile\n',1)[1].split('\n## ',1)[0]
        self.assertIn('13 years',profile);self.assertNotIn('```json',profile)
        for title in ('Stress Testing','Long-Term Projections','Contribution Comparisons','ESPP Projections','Dividend Income Milestones'):
            block=output.split('## '+title+'\n',1)[1].split('\n## ',1)[0]
            self.assertNotIn('```json',block);self.assertTrue(block.strip())

    def test_rendering_preserves_financial_json_and_snapshot(self):
        payload=copy.deepcopy(self.payload);before=copy.deepcopy(payload);encoded=build_export_json(payload)
        build_export_markdown(payload)
        self.assertEqual(payload,before);self.assertEqual(build_export_json(payload),encoded)

    def test_export_uses_no_external_transport_and_retains_methodologies(self):
        with patch('httpx.get',side_effect=AssertionError('No HTTP')),patch('httpx.post',side_effect=AssertionError('No HTTP')):
            output=build_export_markdown(self.payload)
        self.assertIn('## Calculation Coverage and Limitations',output)
        self.assertIn('Input Source',output);self.assertIn('Snapshot Reference',output)

    def test_health_component_scores_are_not_money(self):
        from portfolio_ai_presentation import formatted
        for field in ('health_score','income_stability','dividend_growth_potential','total_return_potential','risk','data_quality'):
            self.assertEqual(formatted(83.25,field),'83.25')
        self.assertEqual(formatted(83.25,'annual_income'),'$83.25')

    def test_health_section_retains_score_units_and_values(self):
        from portfolio_ai_presentation import section_markdown
        model={'sections':{'portfolio_health':{'status':'PARTIAL','summary':'Fictional assessment.',
            'evidence_ids':[],'numerical_references':[],'limitations':[]}},'currency':'USD',
            'health':{'health_score':80,'income_stability':75,'dividend_growth_potential':60},'metadata':{},
            'assessment':{},'display':{},'tables':{}}
        output=section_markdown(model,'portfolio_health')
        self.assertIn('75.00',output);self.assertIn('60.00',output)
        self.assertNotIn('$75.00',output);self.assertNotIn('$60.00',output)
