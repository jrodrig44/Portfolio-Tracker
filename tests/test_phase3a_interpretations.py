"""Regression fixtures are fabricated claims, never actual portfolio information."""
import copy
import json
import unittest
import tempfile
import sqlite3
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone,timedelta
from tests.reproduce_phase2a import synthetic_portfolio
from portfolio_ai_response import response_template, validate_response
from portfolio_insights_evidence import add_insights_evidence
from portfolio_validation import validate_financials

BYPASSES=(
    'Data is incomplete. HD has cut its dividend.',
    'Data is incomplete. The fund contains HD.',
    'Information is unavailable. JEPI increased its dividend.',
    'Coverage is incomplete. SCHD contains NVDA.',
    'Data is missing. This dividend is guaranteed.',
    'Fund information is incomplete. This ETF has reduced its distributions.',
    'Historical records are unavailable. Income has doubled.',
)


class InterpretationTests(unittest.TestCase):
    """Assert both evidence relationship enforcement and useful local wording."""
    def setUp(self):
        self.snapshot,self.metrics=synthetic_portfolio([
            dict(ticker=t,shares=q,current_price=100,amount_invested=90,annual_div_per_share=d,asset_type=a,sector=s)
            for t,q,d,a,s in [('HD',10,1,'Stock','Technology'),('JEPI',5,10,'ETF','Unclassified'),('SCHD',5,0,'ETF','Unclassified')]])
        self.report=validate_financials(self.snapshot.inputs,self.snapshot.payload)
        self.registry={}
        # Extended API binds evidence to the actual captured snapshot.
        add_insights_evidence(self.registry,self.report,self.snapshot)
        self.template=response_template(self.snapshot.snapshot_id)
        self.template['portfolio_analysis']['summary']='Valid Analysis'

    def parse(self, template=None):
        return validate_response(json.dumps(template or self.template),self.snapshot.snapshot_id,{'HD','JEPI','SCHD','NVDA'},self.registry)

    def claim(self, kind='income_concentration', section='yield_income', metrics=None):
        return dict(finding_id='supported',section=section,interpretation_type=kind,
                    evidence_ids=['verified:insights:'+section],metrics=metrics or ['largest_income_weight_pct'],
                    severity='observation',limitations=[])

    def test_reported_bypasses_are_withheld(self):
        for phrase in BYPASSES:
            for text in (phrase,phrase.upper(),phrase.replace('.',';'), '. '.join(reversed(phrase.split('. ')))):
                with self.subTest(text=text):
                    self.template['portfolio_insights']['yield_income']=text
                    result=self.parse()
                    self.assertFalse(result['portfolio_insights']['yield_income'])
                    self.assertEqual(result['portfolio_analysis']['summary'],'Valid Analysis')

    def test_structured_income_interpretation_has_meaning(self):
        self.template['insights_findings']=[self.claim()]
        findings=self.parse()['insights_findings']
        self.assertEqual(len(findings),1)
        self.assertIn('dependence',findings[0]['observation'])
        self.assertIn('83.33%',findings[0]['observation'])

    def test_unsupported_conclusion_with_valid_evidence_is_withheld(self):
        for kind in ('dividend_cut','dividend_increase','security_ownership','fund_overlap','future_performance'):
            self.template['insights_findings']=[self.claim(kind)]
            self.assertEqual(self.parse()['insights_findings'],[])

    def test_incorrect_severity_and_missing_metrics_withheld(self):
        for patch in ({'severity':'critical'},{'metrics':[]},{'evidence_ids':['invented']},{'metrics':['portfolio_value']}):
            row=self.claim();row.update(patch)
            self.template['insights_findings']=[row]
            self.assertEqual(self.parse()['insights_findings'],[])

    def attach(self, snapshot):
        """Replace the fixture with another isolated captured financial state."""
        self.snapshot=snapshot;self.report=validate_financials(snapshot.inputs,snapshot.payload)
        self.registry={};add_insights_evidence(self.registry,self.report,snapshot)
        self.template=response_template(snapshot.snapshot_id)
        self.template['portfolio_analysis']['summary']='Valid Analysis'

    def typed(self,kind,subject=None):
        from portfolio_insights_interpretations import CATALOG
        rule=CATALOG[kind]
        row=self.claim(kind,rule.section,list(rule.metrics))
        row['severity']=rule.severity
        if subject is not None: row['subject']=subject
        return row

    def metadata(self):
        """Persist only synthetic detached metadata, including its captured registry."""
        return dict(snapshot_id=self.snapshot.snapshot_id,fingerprint=self.snapshot.fingerprint,
                    material_fingerprint=self.snapshot.material_fingerprint,validation=self.report,
                    structured_result=copy.deepcopy(self.template),analysis_evidence={
                        k:dict(ticker=v.ticker,source=v.source,data=v.data,source_timestamp=v.source_timestamp,quantitative=v.quantitative) for k,v in self.registry.items()})

    def test_supported_holding_has_correct_ticker_and_weight(self):
        self.template['insights_findings']=[self.typed('largest_holding_concentration')]
        row=self.parse()['insights_findings'][0]
        self.assertIn('HD represents 50.00%',row['observation'])
        self.assertIn('price changes',row['observation'])

    def test_supported_income_versus_value_relationship(self):
        self.template['insights_findings']=[self.typed('income_vs_value','JEPI')]
        row=self.parse()['insights_findings'][0]
        self.assertIn('25.00% of portfolio value but 83.33%',row['observation'])
        self.assertIn('disproportionately',row['observation'])

    def test_reversed_income_comparison_is_not_a_candidate(self):
        self.template['insights_findings']=[self.typed('income_vs_value','HD')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_candidate_relationship_rechecked_when_read(self):
        evidence=self.registry['verified:insights:yield_income'].data
        evidence['supported']['income_vs_value']['JEPI']['income_weight_pct']=1
        self.template['insights_findings']=[self.typed('income_vs_value','JEPI')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_snapshot_binding_required(self):
        self.registry['verified:insights:yield_income'].data['snapshot_id']='other'
        self.template['insights_findings']=[self.typed('income_concentration')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_cross_section_evidence_rejected(self):
        row=self.typed('income_concentration');row['evidence_ids']=['verified:insights:allocation_diversification']
        self.template['insights_findings']=[row]
        self.assertFalse(self.parse()['insights_findings'])

    def test_unknown_subject_rejected(self):
        self.template['insights_findings']=[self.typed('income_vs_value','UNKNOWN')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_extra_model_prose_cannot_append_claim(self):
        for phrase in BYPASSES:
            row=self.typed('income_concentration');row['observation']=phrase
            self.template['insights_findings']=[row]
            self.assertFalse(self.parse()['insights_findings'])

    def test_limitations_are_identifiers_with_conditions(self):
        self.template['portfolio_insights']['yield_income']=['missing_dividend_history']
        result=self.parse()
        self.assertIn('not supplied',result['portfolio_insights']['yield_income'])
        self.template['portfolio_insights']['yield_income']=['missing_dividend_inputs']
        self.assertFalse(self.parse()['portfolio_insights']['yield_income'])

    def test_limitation_prose_in_typed_finding_rejected(self):
        row=self.typed('income_concentration');row['limitations']=[BYPASSES[0]]
        self.template['insights_findings']=[row]
        self.assertFalse(self.parse()['insights_findings'])

    def test_valid_finding_survives_rejected_finding(self):
        good=self.typed('income_concentration');bad=self.claim('dividend_cut')
        bad['finding_id']='bad'
        self.template['insights_findings']=[bad,good]
        result=self.parse()
        self.assertEqual(len(result['insights_findings']),1)
        self.assertEqual(result['portfolio_analysis']['summary'],'Valid Analysis')

    def test_duplicate_ids_and_duplicate_interpretations_isolated(self):
        first=self.typed('income_concentration');second=copy.deepcopy(first)
        self.template['insights_findings']=[first,second]
        self.assertEqual(len(self.parse()['insights_findings']),1)
        second['finding_id']='different'
        self.assertEqual(len(self.parse()['insights_findings']),1)

    def test_ai_prioritization_is_preserved(self):
        first=self.typed('weighted_yield');second=self.typed('income_concentration');second['finding_id']='second'
        self.template['insights_findings']=[first,second]
        self.assertEqual([r['interpretation_type'] for r in self.parse()['insights_findings']],['weighted_yield','income_concentration'])

    def test_unavailable_metrics_withhold_interpretation(self):
        payload=self.snapshot.payload;payload['totals']['portfolio_value']+=100
        from portfolio_snapshot import capture_snapshot
        snapshot=capture_snapshot(self.snapshot.inputs,payload,json.loads(self.snapshot.configuration_json))
        self.attach(snapshot)
        self.template['insights_findings']=[self.typed('largest_holding_concentration')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_diversification_explains_limits_without_new_score(self):
        self.template['insights_findings']=[self.typed('diversification_observation')]
        row=self.parse()['insights_findings'][0]
        self.assertIn('2 asset categories',row['observation'])
        self.assertIn('does not establish security-level',row['observation'])

    def test_fund_information_and_limitations_supported(self):
        self.template['insights_findings']=[self.typed('fund_information')]
        result=self.parse()['insights_findings']
        self.assertTrue(result)
        self.assertIn('0.00%',result[0]['observation'])
        self.template['portfolio_insights']['fund_lookthrough']=['incomplete_fund_coverage','missing_security_level_holdings']
        self.assertIn('cannot establish',self.parse()['portfolio_insights']['fund_lookthrough'])

    def complete_fund(self, stale=False):
        """Current fully resolved sectors allow a supported direct/combined comparison."""
        rows=[dict(ticker='HD',shares=10,current_price=100,amount_invested=900,annual_div_per_share=1,asset_type='Stock',sector='Technology'),
              dict(ticker='JEPI',shares=10,current_price=100,amount_invested=900,annual_div_per_share=4,asset_type='ETF',sector='')]
        stamp=(datetime.now(timezone.utc)-timedelta(hours=2 if stale else 0)).isoformat()
        return synthetic_portfolio(rows,fund_weights={'JEPI':{'Technology':1}},external_context={
            'fund_weight_metadata':{'JEPI':dict(source='Yahoo Finance',weight_unit='fraction',retrieved_at=stamp)}})[0]

    def test_direct_versus_combined_supported_when_complete(self):
        self.attach(self.complete_fund())
        self.template['insights_findings']=[self.typed('direct_vs_combined','Technology')]
        text=self.parse()['insights_findings'][0]['observation']
        self.assertIn('50.00% through direct',text);self.assertIn('100.00% including',text)
        self.assertIn('not company ownership',text)

    def test_missing_fund_coverage_withholds_combined_claim(self):
        self.template['insights_findings']=[self.typed('direct_vs_combined','Technology')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_complete_coverage_cannot_claim_incomplete(self):
        self.attach(self.complete_fund())
        self.template['portfolio_insights']['fund_lookthrough']=['incomplete_fund_coverage']
        self.assertFalse(self.parse()['portfolio_insights']['fund_lookthrough'])

    def test_stale_metadata_limitation_supported(self):
        self.attach(self.complete_fund(stale=True))
        self.template['portfolio_insights']['fund_lookthrough']=['stale_fund_metadata']
        self.assertIn('stale',self.parse()['portfolio_insights']['fund_lookthrough'])

    def test_expired_saved_fund_evidence_not_current(self):
        self.attach(self.complete_fund())
        self.template['insights_findings']=[self.typed('direct_vs_combined','Technology')]
        evidence=self.registry['verified:insights:fund_lookthrough'].data
        evidence['fund_timestamps']=['2000-01-01T00:00:00+00:00']
        self.assertFalse(self.parse()['insights_findings'])

    def test_nonfinite_or_invalid_saved_candidates_withheld(self):
        for value in (float('inf'),float('nan'),True,None,-1,101):
            evidence=self.registry['verified:insights:yield_income'].data
            evidence['supported']['income_concentration']['JEPI']['largest_income_weight_pct']=value
            self.template['insights_findings']=[self.typed('income_concentration')]
            self.assertFalse(self.parse()['insights_findings'])

    def test_invalid_response_types_isolated(self):
        for row in (None,[],{},'unsupported',{'section':'yield_income','finding_id':[]},self.claim(metrics=[{}])):
            self.template['insights_findings']=[row]
            result=self.parse()
            self.assertFalse(result['insights_findings'])
            self.assertEqual(result['portfolio_analysis']['summary'],'Valid Analysis')

    def test_generic_finding_arrays_are_not_bypass_routes(self):
        self.template['research_findings']=[dict(section='yield_income',observation=BYPASSES[0])]
        self.assertFalse(self.parse()['research_findings'])

    def test_legacy_numeric_fact_is_not_unrelated_interpretation(self):
        self.template['schema_version']='1.2'
        self.template['insights_findings']=[dict(finding_id='old',section='yield_income',evidence_id='verified:insights:yield_income',
            metric='annual_income',value=60,observation=BYPASSES[0])]
        result=self.parse()['insights_findings'][0]
        self.assertEqual(result['kind'],'verified_fact')
        self.assertNotIn('cut',result['observation'])

    def test_legacy_markdown_and_json_views_sanitized_without_history_edits(self):
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService,resolve_analysis_download
        from types import SimpleNamespace
        self.template['schema_version']='1.2'
        self.template['portfolio_insights']['yield_income']=BYPASSES[0]
        metadata=self.metadata()
        with tempfile.TemporaryDirectory() as directory:
            service=AIAnalysisSnapshotService(Path(directory)/'synthetic.db')
            report='Valid Analysis\n## Insights: Yield Income\n'+BYPASSES[0]
            service.save('Review','mock',report,metadata=metadata)
            loaded=service.load()
            self.assertNotIn(BYPASSES[0],loaded.result_markdown)
            self.assertNotIn(BYPASSES[0],json.dumps(loaded.to_dict()))
            self.assertNotIn(BYPASSES[0],resolve_analysis_download(service,SimpleNamespace()))
            with closing(sqlite3.connect(service.db_path)) as connection:
                self.assertIn(BYPASSES[0],connection.execute('SELECT result_markdown FROM ai_analysis_history').fetchone()[0])

    def test_legacy_bypass_not_promoted_inline(self):
        from nicegui_app.services.insights_intelligence import build_insights_intelligence
        self.template['portfolio_insights']['yield_income']=BYPASSES[0]
        model=build_insights_intelligence(self.snapshot,self.metadata())
        self.assertFalse(model.sections['yield_income'].observations)
        self.assertEqual(model.sections['yield_income'].status,'Verified')

    def test_outdated_safe_interpretations_reference_captured_numbers(self):
        from nicegui_app.services.insights_intelligence import build_insights_intelligence
        self.template['insights_findings']=[self.typed('income_concentration')]
        metadata=self.metadata();metadata['material_fingerprint']='older'
        model=build_insights_intelligence(self.snapshot,metadata)
        self.assertEqual(model.freshness,'outdated')
        self.assertIn('83.33%',model.sections['yield_income'].observations[0]['observation'])

    def test_excessive_findings_are_isolated(self):
        self.template['insights_findings']=[self.typed('income_concentration')]*101
        self.assertFalse(self.parse()['insights_findings'])

    def test_unknown_factual_limitation_not_accepted(self):
        self.template['portfolio_insights']['yield_income']=['dividend_guaranteed']
        self.assertFalse(self.parse()['portfolio_insights']['yield_income'])

    def test_confirmed_zero_income_is_not_missing_evidence(self):
        snapshot,_=synthetic_portfolio([dict(ticker='ZERO',shares=1,current_price=100,amount_invested=90,annual_div_per_share=0,asset_type='Stock',sector='Energy')])
        self.attach(snapshot)
        self.template['insights_findings']=[self.typed('zero_income_holdings')]
        self.assertIn('confirmed zero',self.parse()['insights_findings'][0]['observation'])
        self.template['portfolio_insights']['yield_income']=['missing_dividend_inputs']
        self.assertFalse(self.parse()['portfolio_insights']['yield_income'])

    def test_missing_distribution_inputs_cannot_support_income_comparison(self):
        snapshot,_=synthetic_portfolio([dict(ticker='UNKNOWN',shares=1,current_price=100,amount_invested=90,annual_div_per_share=None,asset_type='Stock',sector='Energy')])
        self.attach(snapshot)
        self.template['insights_findings']=[self.typed('income_vs_value','UNKNOWN')]
        self.assertFalse(self.parse()['insights_findings'])
        self.template['portfolio_insights']['yield_income']=['missing_dividend_inputs']
        self.assertIn('not confirmed zero',self.parse()['portfolio_insights']['yield_income'])

    def test_unsupported_sector_label_cannot_authorize_concentration_claim(self):
        snapshot,_=synthetic_portfolio([dict(ticker='HD',shares=1,current_price=100,amount_invested=90,annual_div_per_share=1,asset_type='Stock',sector='Unsupported Sector')])
        self.attach(snapshot)
        self.template['insights_findings']=[self.typed('direct_sector_concentration','Unsupported Sector')]
        self.assertFalse(self.parse()['insights_findings'])

    def test_direct_legacy_report_export_cannot_bypass_boundary(self):
        from portfolio_ai_response import render_report
        self.template['portfolio_insights']['yield_income']=BYPASSES[0]
        markdown=render_report(self.template,self.report)
        self.assertNotIn(BYPASSES[0],markdown)
        self.assertIn('Valid Analysis',markdown)


if __name__=='__main__': unittest.main()
