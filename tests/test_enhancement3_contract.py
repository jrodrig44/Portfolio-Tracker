"""Strict enhanced JSON coverage and snapshot-owned numerical evidence."""
import copy
import json
import unittest
from datetime import datetime,timezone
from portfolio_ai_response import validate_response,response_template,MAX_RESPONSE_BYTES
from portfolio_enhanced_ai import build_bundle,SECTIONS,CONFIDENCE
from portfolio_analysis_evidence import AnalysisEvidence
from tests.enhancement3_fixtures import fixture,complete_response


class EnhancedContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _,_,cls.snapshot=fixture(3)
        cls.bundle=build_bundle(cls.snapshot.payload,cls.snapshot.snapshot_id)

    def setUp(self):
        self.data=complete_response(self.snapshot,self.bundle)
        self.raw=self.data['enhanced_assessment']

    def validate(self,data=None,bundle=None):
        return validate_response(json.dumps(self.data if data is None else data),self.snapshot.snapshot_id,
            {r['ticker'] for r in self.bundle['inventory']},enhanced_bundle=bundle or self.bundle,require_enhanced=True)

    def test_complete_response_has_all_sections_and_holdings(self):
        result=self.validate()['enhanced_assessment']
        self.assertEqual(set(result['sections']),set(SECTIONS))
        self.assertEqual(result['coverage']['holding_count'],3)
        self.assertTrue(result['coverage']['complete'])
        self.assertEqual(result['allocations']['primary']['status'],'VALIDATED')

    def test_each_missing_section_is_incomplete(self):
        for name in SECTIONS:
            with self.subTest(section=name):
                data=copy.deepcopy(self.data);data['enhanced_assessment']['sections'].pop(name)
                with self.assertRaises(ValueError): self.validate(data)

    def test_omitted_and_false_completion_marker(self):
        for value in (None,False,1):
            self.raw['completion']=value
            with self.assertRaises(ValueError): self.validate()

    def test_missing_holding_rejected(self):
        self.raw['holdings'].pop()
        with self.assertRaises(ValueError): self.validate()

    def test_duplicate_holding_rejected(self):
        self.raw['holdings'][-1]=copy.deepcopy(self.raw['holdings'][0])
        with self.assertRaises(ValueError): self.validate()

    def test_unknown_ticker_rejected(self):
        self.raw['holdings'][0]['ticker']='UNKNOWN'
        with self.assertRaises(ValueError): self.validate()

    def test_holding_action_enum(self):
        self.raw['holdings'][0]['action']='BUY_NOW'
        with self.assertRaises(ValueError): self.validate()

    def test_holding_confidence_enum_and_ceiling(self):
        for confidence in ('CERTAIN','HIGH'):
            with self.subTest(confidence=confidence):
                self.raw['holdings'][0]['confidence']=confidence
                with self.assertRaises(ValueError): self.validate()

    def test_fresh_verified_fundamentals_can_support_high_confidence(self):
        ticker=self.bundle['inventory'][0]['ticker']
        proof=AnalysisEvidence('issuer:quality',ticker,'Verified issuer',datetime.now(timezone.utc).isoformat(),{'profit_margins':.25,'cash_flow':1000000,'debt_to_equity':.3,'current_price':100},True)
        bundle=build_bundle(self.snapshot.payload,self.snapshot.snapshot_id,{'issuer:quality':proof})
        row=self.raw['holdings'][0];row['confidence']='HIGH';row['evidence_ids'].append('issuer:quality')
        self.assertEqual(self.validate(bundle=bundle)['enhanced_assessment']['holdings'][0]['confidence'],'HIGH')

    def test_priority_enum(self):
        self.raw['actions'][0]['priority']='URGENT'
        with self.assertRaises(ValueError): self.validate()

    def test_critical_priority_needs_material_evidence(self):
        self.raw['actions'][0]['priority']='CRITICAL'
        with self.assertRaises(ValueError): self.validate()

    def test_missing_holding_evidence(self):
        self.raw['holdings'][0]['evidence_ids']=['app:portfolio']
        with self.assertRaises(ValueError): self.validate()

    def test_unknown_evidence_reference(self):
        self.raw['sections']['portfolio_health']['evidence_ids']=['model:invented']
        with self.assertRaises(ValueError): self.validate()

    def test_invalid_numeric_field(self):
        self.raw['sections']['executive_summary']['numerical_references'][0]['field']='future_health_score'
        with self.assertRaises(ValueError): self.validate()

    def test_numeric_contradiction_rejected(self):
        self.raw['sections']['executive_summary']['numerical_references'][0]['value']=1
        with self.assertRaises(ValueError): self.validate()

    def test_presentation_rounding_tolerance_and_locally_resolved_value(self):
        ref=self.raw['sections']['executive_summary']['numerical_references'][0]
        ref['value']=3000.004
        clean=self.validate()['enhanced_assessment']['sections']['executive_summary']['numerical_references'][0]
        self.assertEqual(clean['value'],3000)

    def test_string_or_bool_numerical_echo_rejected(self):
        ref=self.raw['sections']['executive_summary']['numerical_references'][0]
        for value in ('3000',True):
            ref['value']=value
            with self.assertRaises(ValueError): self.validate()

    def test_uncited_numerical_reference(self):
        section=self.raw['sections']['portfolio_health']
        section['numerical_references']=[dict(evidence_id='holding:EMP',field='shares')]
        with self.assertRaises(ValueError): self.validate()

    def test_unbound_narrative_numbers_rejected(self):
        for text in ('The Health score is 99.','Claimed yield999% is safe.'):
            self.raw['sections']['portfolio_health']['summary']=text
            with self.assertRaises(ValueError): self.validate()

    def test_legacy_prose_cannot_bypass_enhanced_boundary(self):
        self.data['comprehensive_assessment']='Unbound claims'
        with self.assertRaises(ValueError): self.validate()

    def test_unavailable_section_must_be_honest(self):
        section=self.raw['sections']['individual_holdings'];section['status']='UNAVAILABLE'
        with self.assertRaises(ValueError): self.validate()

    def test_empty_explanation_or_missing_notes(self):
        self.raw['holdings'][0]['notes'].pop('valuation')
        with self.assertRaises(ValueError): self.validate()
        self.setUp();self.raw['sections']['historical_performance']['summary']=''
        with self.assertRaises(ValueError): self.validate()

    def test_malformed_truncated_empty_and_oversized(self):
        for value in ('','{}','{"schema_version":','[1]', ' '* (MAX_RESPONSE_BYTES+1)):
            with self.subTest(length=len(value)):
                with self.assertRaises((ValueError,TypeError)):
                    validate_response(value,self.snapshot.snapshot_id,set(),enhanced_bundle=self.bundle,require_enhanced=True)

    def test_duplicate_json_properties(self):
        with self.assertRaises(ValueError): validate_response('{"schema_version":"2.0","schema_version":"1.4"}',self.snapshot.snapshot_id,set())

    def test_nonfinite_json_number(self):
        text=json.dumps(self.data).replace('"amount": 120','"amount": NaN')
        with self.assertRaises(ValueError): validate_response(text,self.snapshot.snapshot_id,set(),enhanced_bundle=self.bundle,require_enhanced=True)

    def test_snapshot_mismatch(self):
        self.data['snapshot_id']='another'
        with self.assertRaises(ValueError): self.validate()

    def test_all_action_periods_and_first_priority_required(self):
        self.raw['actions'][-1]['group']='IMMEDIATE'
        with self.assertRaises(ValueError): self.validate()
        self.setUp();self.raw['first_action_id']='action_b'
        with self.assertRaises(ValueError): self.validate()

    def test_repeated_actions_and_executive_findings_rejected(self):
        self.raw['actions'][1]['consideration']=self.raw['actions'][0]['consideration']
        with self.assertRaises(ValueError): self.validate()
        self.setUp();self.raw['sections']['executive_summary']['strengths']=['Repeated']*3
        with self.assertRaises(ValueError): self.validate()

    def test_research_candidate_requires_supplied_security_evidence(self):
        self.raw['research_candidates']=[dict(ticker='NEW',reason='Investigate',evidence_ids=['app:portfolio'])]
        with self.assertRaises(ValueError): self.validate()

    def test_source_legacy_versions_readable_but_not_enhanced_completeness(self):
        legacy=response_template(self.snapshot.snapshot_id)
        self.assertEqual(validate_response(json.dumps(legacy),self.snapshot.snapshot_id,set())['schema_version'],'1.4')
        with self.assertRaises(ValueError): self.validate(legacy)

    def test_unexpected_schema_or_section_fields(self):
        self.raw['sections']['portfolio_health']['official_score_override']=100
        with self.assertRaises(ValueError): self.validate()

    def test_models_cannot_merge_milestone_methods(self):
        self.raw['methodologies']=['COMPOUNDED']
        with self.assertRaises(ValueError): self.validate()

    def test_allocation_percent_and_zero_budget(self):
        proposal=self.raw['allocations']['primary'];proposal['mode']='percent'
        entry=proposal['entries'][0];entry.pop('amount');entry['percent']=100
        clean=self.validate()['enhanced_assessment']['allocations']['primary']
        self.assertEqual(clean['entries'][0]['amount'],120)
        self.assertEqual(clean['entries'][0]['allocation_pct'],100)
        bundle=copy.deepcopy(self.bundle);bundle['profile']['regular_biweekly_contribution']=0
        self.raw['allocations']['primary']['entries']=[]
        self.assertEqual(self.validate(bundle=bundle)['enhanced_assessment']['allocations']['primary']['status'],'VALIDATED')

    def test_invalid_primary_proposal_is_isolated(self):
        self.raw['allocations']['primary']['entries'][0]['amount']=100
        clean=self.validate()['enhanced_assessment']
        self.assertEqual(clean['allocations']['primary']['status'],'REJECTED')
        self.assertEqual(clean['coverage']['holding_count'],3)

    def test_duplicate_unknown_negative_employer_and_invalid_amount_proposals(self):
        for change in ('duplicate','unknown','negative','employer','bool','string'):
            with self.subTest(change=change):
                data=copy.deepcopy(self.data);proposal=data['enhanced_assessment']['allocations']['primary'];entry=proposal['entries'][0]
                if change=='duplicate': entry['amount']=60;proposal['entries'].append(copy.deepcopy(entry))
                if change=='unknown': entry['ticker']='NEW'
                if change=='negative': entry['amount']=-1
                if change=='employer': entry['ticker']='EMP';entry['evidence_ids']=['holding:EMP']
                if change=='bool': entry['amount']=True
                if change=='string': entry['amount']='120'
                self.assertEqual(self.validate(data)['enhanced_assessment']['allocations']['primary']['status'],'REJECTED')

    def test_invalid_alternative_does_not_change_valid_primary(self):
        alternative=copy.deepcopy(self.raw['allocations']['primary']);alternative['entries'][0]['amount']=30
        self.raw['allocations']['alternatives']=[alternative]
        clean=self.validate()['enhanced_assessment']['allocations']
        self.assertEqual(clean['primary']['status'],'VALIDATED')
        self.assertEqual(clean['alternatives'][0]['status'],'REJECTED')

    def test_missing_dividends_are_partial_not_verified_or_zero(self):
        bundle=copy.deepcopy(self.bundle)
        bundle['allocation_rows'][1].update(annual_div_per_share=None,annual_income=None)
        clean=self.validate(bundle=bundle)['enhanced_assessment']['allocations']['primary']
        self.assertEqual(clean['status'],'PARTIAL')
        self.assertFalse(clean['validation']['verified'])
        self.assertIsNone(clean['entries'][0]['incremental_annual_income'])

    def test_cent_rounding_and_independent_alternatives(self):
        alternative=copy.deepcopy(self.raw['allocations']['primary']);alternative['mode']='percent'
        a=alternative['entries'][0];a.pop('amount');a['percent']=50
        b=copy.deepcopy(a);b['ticker']='SYN02';b['evidence_ids']=['holding:SYN02']
        alternative['entries'].append(b)
        self.raw['allocations']['alternatives']=[alternative]
        clean=self.validate()['enhanced_assessment']['allocations']
        self.assertEqual(sum(e['amount'] for e in clean['alternatives'][0]['entries']),120)
        self.assertEqual(clean['primary']['validation']['remaining_unallocated'],0)

    def test_returned_source_values_are_not_changed_by_model(self):
        before=copy.deepcopy(self.bundle)
        self.validate()
        self.assertEqual(self.bundle,before)
