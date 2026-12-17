"""Synthetic Health audit, evidence attacks and two-stock tie regression.

Providers are local fakes and databases are disposable. Assertions exercise
financial mutations and acceptance boundaries, not implementation text copies.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tests.reproduce_phase2a import synthetic_portfolio
from portfolio_validation import validate_financials, compact_validation_report
from portfolio_ai_response import response_template, validate_response, render_report
from portfolio_health_evidence import CATALOG, add_health_evidence, revalidate_saved_health
from portfolio_insights_evidence import add_insights_evidence, revalidate_saved_insights, safe_saved_report
from portfolio_health_validation import ORDER
from health_ranking import rank_components
from nicegui_app.services.health_intelligence import build_health_intelligence


class HealthTests(unittest.TestCase):
    """Known source inputs must pass; independently corrupted outputs must fail."""
    def setUp(self):
        self.snapshot,self.metrics=synthetic_portfolio([
            dict(ticker=t,shares=q,current_price=100,amount_invested=90*q,
                 annual_div_per_share=d,dividend_yield_pct=d,asset_type=a,sector=s)
            for t,q,d,a,s in [('HD',10,4,'Stock','Technology'),('JEPI',5,12,'ETF',''),
                             ('O',2,5,'REIT','Real Estate'),('AGG',3,3,'Bond Fund','')]])
        self.report=validate_financials(self.snapshot.inputs,self.snapshot.payload)
        self.registry={};add_health_evidence(self.registry,self.report,self.snapshot)
        add_insights_evidence(self.registry,self.report,self.snapshot)
        self.template=response_template(self.snapshot.snapshot_id)

    def checks(self,payload=None,inputs=None):
        return [f for f in validate_financials(self.snapshot.inputs if inputs is None else inputs,self.snapshot.payload if payload is None else payload)['findings'] if f['section']=='health']

    def failure(self,payload,metric):
        self.assertTrue(any(f['metric']==metric and f['status']=='FAIL' for f in self.checks(payload)),metric)

    def claim(self,kind='overall_explanation',subject=None):
        rule=CATALOG[kind]
        candidates=self.registry['verified:health'].data['supported'][kind]
        return dict(finding_id=kind,section=rule.section,interpretation_type=kind,subject=subject or candidates[0],
            evidence_ids=['verified:health'],metrics=list(rule.metrics),severity=rule.severity,limitations=list(rule.limitations))

    def parse(self,template=None):
        return validate_response(json.dumps(template or self.template),self.snapshot.snapshot_id,{'HD','JEPI','O','AGG'},self.registry)

    def metadata(self,result=None):
        from dataclasses import asdict
        return dict(snapshot_id=self.snapshot.snapshot_id,generated_at=self.snapshot.generated_at,
            fingerprint=self.snapshot.fingerprint,material_fingerprint=self.snapshot.material_fingerprint,
            structured_result=result or self.parse(),validation=self.report,
            analysis_evidence={k:asdict(v) for k,v in self.registry.items()})

    def test_all_seven_components_and_overall_are_independent_passes(self):
        checks=self.checks();self.assertFalse([f for f in checks if f['status']=='FAIL'])
        for key in (*ORDER,'overall_score','weight_total'):
            self.assertEqual(next(f['status'] for f in checks if f['metric']==key),'PASS')

    def test_each_corrupted_component_detected_without_engine_reuse(self):
        with patch('health_engine.compute_portfolio_health',side_effect=AssertionError('Production scorer called')):
            for key in ORDER:
                payload=self.snapshot.payload;payload['health_score']['subscores'][key]+=1
                self.failure(payload,key)

    def test_incorrect_overall(self):
        payload=self.snapshot.payload;payload['health_score']['overall_score']+=1;self.failure(payload,'overall_score')

    def test_equal_average_is_not_overall_methodology(self):
        payload=self.snapshot.payload;payload['health_score']['overall_score']=round(sum(payload['health_score']['subscores'].values())/7,1)
        self.failure(payload,'overall_score')

    def test_missing_component(self):
        payload=self.snapshot.payload;payload['health_score']['subscores'].pop('risk');self.failure(payload,'risk')

    def test_duplicate_alias(self):
        payload=self.snapshot.payload;payload['health_score']['subscores']['total_return']=50;self.failure(payload,'duplicate_components')

    def test_unexpected_component(self):
        payload=self.snapshot.payload;payload['health_score']['subscores']['imagined']=50;self.failure(payload,'component_membership')

    def test_nonfinite_and_out_of_range_components(self):
        for value in (-1,101,float('nan'),float('inf'),'invalid',None):
            payload=self.snapshot.payload;payload['health_score']['subscores']['risk']=value;self.failure(payload,'risk_range')

    def test_wrong_weights(self):
        payload=self.snapshot.payload;payload['health_score']['health_score_methodology']['weights']['risk']=25
        self.failure(payload,'weight_risk');self.failure(payload,'weight_total')

    def test_wrong_threshold_metadata(self):
        payload=self.snapshot.payload;payload['health_score']['health_score_methodology']['alert_thresholds']['concentration_pct']=20
        self.failure(payload,'threshold_concentration_pct')

    def test_incorrect_rounding_detected(self):
        payload=self.snapshot.payload;payload['health_score']['overall_score']+=.01;self.failure(payload,'overall_score')

    def test_wrong_concentration_penalty(self):
        payload=self.snapshot.payload;payload['health_score']['subscores']['concentration']=100-50
        self.failure(payload,'concentration')

    def test_missing_price_is_not_full_pass(self):
        inputs=self.snapshot.inputs;inputs[0]['current_price']=None
        checks=self.checks(inputs=inputs)
        self.assertEqual(next(f['status'] for f in checks if f['metric']=='overall_score'),'UNVERIFIABLE')

    def test_unknown_active_quantity_is_not_empty_verified_portfolio(self):
        snapshot,_=synthetic_portfolio([])
        report=validate_financials([dict(ticker='UNKNOWN',shares=None)],snapshot.payload)
        overall=next(f for f in report['findings'] if f['section']=='health' and f['metric']=='overall_score')
        self.assertEqual(overall['status'],'UNVERIFIABLE')

    def test_missing_score_evidence_never_manufactures_ranking_failure(self):
        inputs=self.snapshot.inputs;inputs[0]['current_price']=None
        checks=self.checks(inputs=inputs)
        self.assertFalse([f for f in checks if f['status']=='FAIL' and ('ranking' in f['metric'] or f['metric'].endswith('_score'))])

    def test_empty_portfolio(self):
        snapshot,_=synthetic_portfolio([])
        report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])
        self.assertEqual(report['health_basis']['overall'],0)

    def test_single_holding(self):
        snapshot,_=synthetic_portfolio([dict(ticker='AA',shares=1,current_price=100,annual_div_per_share=1,dividend_yield_pct=1,asset_type='Stock',sector='Energy')])
        report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(report['health_basis']['scores']['concentration'],0)
        self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])

    def test_closed_holdings_excluded(self):
        inputs=self.snapshot.inputs+[dict(ticker='CLOSED',shares=0,current_price=100,annual_div_per_share=20,asset_type='REIT')]
        self.assertFalse([f for f in self.checks(inputs=inputs) if f['status']=='FAIL'])

    def test_hd_beneficial_inclusion(self):
        rows=[dict(ticker='HD',shares=2,current_price=100,annual_div_per_share=4,dividend_yield_pct=4,asset_type='Stock',sector='Technology'),dict(ticker='AA',shares=2,current_price=100,annual_div_per_share=1,dividend_yield_pct=1,asset_type='Stock',sector='Energy')]
        hd=dict(available=True,reconciliation=dict(current_custody=dict(merrill_shares=2,equate_shares=1,combined_beneficial_shares=3)))
        snapshot,_=synthetic_portfolio(rows,hd_historical_context=hd)
        report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(report['health_basis']['drivers']['largest_weight_pct'],60)
        self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])

    def test_zero_income(self):
        snapshot,_=synthetic_portfolio([dict(ticker='AA',shares=1,current_price=100,annual_div_per_share=0,dividend_yield_pct=0,asset_type='Stock',sector='Energy')])
        report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertEqual(report['health_basis']['scores']['data_quality'],70)
        self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])

    def test_two_stock_original_ranking_fixture(self):
        snapshot,_=synthetic_portfolio();report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])
        # The two 70-point components are tied; canonical Total Return precedes
        # Data Quality even after snapshot JSON alphabetizes the score keys.
        self.assertEqual(snapshot.payload['health_score']['strongest'][1],'Total Return Potential')

    def test_rank_stable_across_sorted_json(self):
        scores=dict(zip(ORDER,(10,20,50,50,50,50,90)))
        self.assertEqual(rank_components(scores),rank_components(json.loads(json.dumps(scores,sort_keys=True))))
        self.assertEqual(rank_components(scores)[0],['data_quality','income_stability','dividend_growth_potential'])

    def test_tied_cutoff_avoids_overlap(self):
        scores=dict(zip(ORDER,(100,50,50,50,50,50,0)))
        a,b=rank_components(scores);self.assertFalse(set(a)&set(b))

    def test_all_equal_has_no_misleading_labels(self):
        self.assertEqual(rank_components(dict.fromkeys(ORDER,50)),([],[]))

    def test_unavailable_ranking_values(self):
        scores=dict(zip(ORDER,(100,None,float('nan'),float('inf'),50,-1,101)))
        a,b=rank_components(scores);self.assertTrue(set(a+b)<={'diversification','total_return_potential'})

    def test_equivalent_tie_order_is_not_discrepancy(self):
        snapshot,_=synthetic_portfolio();payload=snapshot.payload
        strong=payload['health_score']['strongest'];strong[1:3]=reversed(strong[1:3])
        report=validate_financials(snapshot.inputs,payload)
        self.assertFalse([f for f in report['findings'] if f['metric']=='strongest_ranking' and f['status']=='FAIL'])

    def test_wrong_ranking_detected(self):
        payload=self.snapshot.payload;payload['health_score']['strongest']=['Diversification']*3
        self.failure(payload,'strongest_ranking')

    def test_non_tied_order_must_be_monotonic(self):
        for name in ('strongest','weakest'):
            payload=self.snapshot.payload;payload['health_score'][name].reverse()
            self.failure(payload,name+'_ranking')

    def test_wrong_display_ranking_detected(self):
        payload=self.snapshot.payload;payload['health_score']['strongest_areas']=[dict(area='Risk',score=1)]
        self.failure(payload,'strongest_display_membership')

    def test_all_existing_alerts_pass(self):
        checks=self.checks();self.assertTrue(any(f['metric'].startswith('alert_') for f in checks))
        self.assertFalse([f for f in checks if 'alert' in f['metric'] and f['status']=='FAIL'])

    def test_missing_alert(self):
        payload=self.snapshot.payload;payload['health_score']['alerts']=[]
        self.assertTrue(any(f['status']=='FAIL' for f in self.checks(payload) if f['metric'].startswith('alert_')))

    def test_duplicate_alert(self):
        payload=self.snapshot.payload;payload['health_score']['alerts']*=2;self.failure(payload,'duplicate_alerts')

    def test_wrong_ticker_percentage_and_untriggered_alert(self):
        for text in ('Concentration alert: CLOSED is 50.0% of portfolio.','Concentration alert: HD is 51.0% of portfolio.','Invented financial alert'):
            payload=self.snapshot.payload;payload['health_score']['alerts'][0]=text
            self.assertTrue(any(f['status']=='FAIL' for f in self.checks(payload) if f['metric'].startswith('alert_')))

    def test_threshold_boundaries(self):
        for weight,concentrated in [(40,False),(40.01,True)]:
            rows=[dict(ticker=t,shares=q,current_price=1,annual_div_per_share=.1,dividend_yield_pct=10,asset_type='Stock',sector='Energy') for t,q in [('AA',weight),('BB',30),('CC',70-weight)]]
            snapshot,_=synthetic_portfolio(rows);report=validate_financials(snapshot.inputs,snapshot.payload)
            self.assertEqual(any(a.startswith('Concentration alert') for a in report['health_basis']['alerts']),concentrated)
            self.assertFalse(any(a.startswith('High-yield') for a in report['health_basis']['alerts']))

    def test_notes_and_source_attribution(self):
        payload=self.snapshot.payload;payload['health_score']['notes']=[];self.failure(payload,'notes')
        for key in ('data_quality_explanation','income_stability_explanation','risk_explanation'):
            payload=self.snapshot.payload;payload['health_score'][key]='Invented measured investment result.'
            self.failure(payload,key)

    def test_supported_interpretations_all_sections(self):
        supported=self.registry['verified:health'].data['supported']
        self.template['health_findings']=[self.claim(kind) for kind in supported]
        result=self.parse();self.assertEqual(len(result['health_findings']),len(supported))
        for key in ORDER: self.assertTrue(any(r['section']==key for r in result['health_findings']))
        self.assertIn('1.2 points',next(r['observation'] for r in result['health_findings'] if r['section']=='concentration'))

    def test_incorrect_risk_direction_or_free_prose_withheld(self):
        self.template['portfolio_health']['risk']='Higher score means higher measured risk.'
        self.assertFalse(self.parse()['portfolio_health']['risk'])

    def test_unsupported_types_and_predictions(self):
        for kind in ('dividend_cut','future_return','fund_ownership','unsupported_improvement','expected_score_gain'):
            row=self.claim();row['interpretation_type']=kind;self.template['health_findings']=[row]
            self.assertFalse(self.parse()['health_findings'])

    def test_fabricated_score_threshold_or_relationship(self):
        for patch_row in ({'score':99},{'threshold':20},{'relationship':'guaranteed growth'},{'observation':'HD guarantees income.'}):
            row=self.claim();row.update(patch_row);self.template['health_findings']=[row]
            self.assertFalse(self.parse()['health_findings'])

    def test_bad_evidence_section_severity_metrics(self):
        for patch_row in ({'evidence_ids':['verified:insights:yield_income']},{'section':'risk'},{'severity':'critical'},{'metrics':['fake']}):
            row=self.claim();row.update(patch_row);self.template['health_findings']=[row]
            self.assertFalse(self.parse()['health_findings'])

    def test_saved_relationship_invariants_rechecked(self):
        original=copy.deepcopy(self.registry['verified:health'].data)
        row=self.claim('income_dependence');subject=row['subject']
        self.registry['verified:health'].data['income_relationships'][subject]['income_weight_pct']=0
        self.template['health_findings']=[row];self.assertFalse(self.parse()['health_findings'])
        self.registry['verified:health'].data.clear();self.registry['verified:health'].data.update(original)
        row=self.claim();self.registry['verified:health'].data['overall']+=1
        self.template['health_findings']=[row];self.assertFalse(self.parse()['health_findings'])

    def test_missing_required_limitations(self):
        row=self.claim('risk_drivers');row['limitations']=[];self.template['health_findings']=[row]
        self.assertFalse(self.parse()['health_findings'])

    def test_snapshot_mismatch(self):
        self.registry['verified:health'].data['snapshot_id']='wrong';self.template['health_findings']=[dict(finding_id='x')]
        self.assertFalse(self.parse()['health_findings'])

    def test_malformed_health_preserves_siblings(self):
        self.template['portfolio_health']=[];self.template['health_findings']='bad';self.template['portfolio_analysis']['summary']='Preserved'
        self.assertEqual(self.parse()['portfolio_analysis']['summary'],'Preserved')

    def test_mixed_valid_invalid_health(self):
        good=self.claim();bad=self.claim('risk_drivers');bad['score']=100
        self.template['health_findings']=[bad,good]
        self.assertEqual(len(self.parse()['health_findings']),1)

    def test_duplicate_findings_withheld(self):
        good=self.claim();self.template['health_findings']=[good,good]
        self.assertEqual(len(self.parse()['health_findings']),1)

    def test_generic_health_prose_cannot_bypass_boundary(self):
        self.template['research_findings']=[dict(section='risk',score=999,observation=17)]
        self.assertFalse(self.parse()['research_findings'])

    def test_no_ai_does_not_lower_mathematical_verification(self):
        model=build_health_intelligence(self.snapshot)
        self.assertEqual(model.sections['overall'].status,'Verified');self.assertEqual(model.ai_status,'Not yet analyzed')
        self.assertTrue(model.sections['overall'].coverage)
        self.assertNotEqual(model.sections['overall'].coverage['fund']['status'],'Complete')

    def test_stale_ai_does_not_lower_mathematical_verification(self):
        metadata=self.metadata();metadata['material_fingerprint']='old'
        model=build_health_intelligence(self.snapshot,metadata)
        self.assertEqual(model.sections['overall'].status,'Verified');self.assertEqual(model.freshness,'outdated')

    def test_low_score_can_be_verified(self):
        self.assertLess(self.snapshot.payload['health_score']['health_score'],70)
        self.assertEqual(build_health_intelligence(self.snapshot).sections['overall'].status,'Verified')

    def test_read_time_history_and_exports(self):
        self.template['health_findings']=[self.claim()];metadata=self.metadata(self.parse());original=copy.deepcopy(metadata)
        markdown,safe=safe_saved_report('old',metadata)
        self.assertIn('## Health: Overall',markdown);self.assertEqual(metadata,original)
        self.assertEqual(len(revalidate_saved_health(safe)['structured_result']['health_findings']),1)

    def test_multiple_health_limitations_survive_saved_revalidation(self):
        self.template['portfolio_health']['overall']=['tracker_heuristics','annualized_income']
        metadata=self.metadata(self.parse())
        restored=revalidate_saved_health(metadata)['structured_result']
        self.assertEqual(restored['portfolio_health']['overall'],metadata['structured_result']['portfolio_health']['overall'])
        self.assertNotIn('overall',restored['health_validation_errors'])

    def test_multiple_insights_limitations_survive_saved_revalidation(self):
        self.template['portfolio_insights']['yield_income']=['missing_dividend_history','insufficient_historical_evidence']
        metadata=self.metadata(self.parse())
        restored=revalidate_saved_insights(metadata)['structured_result']
        self.assertEqual(restored['portfolio_insights']['yield_income'],metadata['structured_result']['portfolio_insights']['yield_income'])
        self.assertNotIn('yield_income',restored['insights_validation_errors'])

    def test_legacy_health_prose_not_exported(self):
        metadata=self.metadata();metadata['structured_result']['portfolio_health']['risk']='Fabricated future return 99%'
        metadata['structured_result'].pop('health_boundary_version',None)
        markdown,safe=safe_saved_report('old',metadata)
        self.assertNotIn('Fabricated',markdown);self.assertFalse(safe['structured_result']['portfolio_health']['risk'])

    def test_restart_storage(self):
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        self.template['health_findings']=[self.claim()];metadata=self.metadata(self.parse())
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'synthetic.db';service=AIAnalysisSnapshotService(path)
            service.save('Review','mock',render_report(metadata['structured_result'],self.report),metadata=metadata)
            restored=AIAnalysisSnapshotService(path).load()
            self.assertEqual(restored.metadata['snapshot_id'],self.snapshot.snapshot_id)
            self.assertEqual(len(restored.to_dict()['metadata']['structured_result']['health_findings']),1)

    def test_failure_retention(self):
        payload=self.snapshot.payload;payload['health_score']['overall_score']+=10
        report=validate_financials(self.snapshot.inputs,payload);compact=compact_validation_report(report)
        self.assertEqual(sum(f['status']=='FAIL' for f in report['findings']),len(compact['critical_discrepancies']))

    def manual(self,folder,mutate=None,fail=False):
        """Use actual manual orchestration with a strictly in-memory provider."""
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        calls=[]
        def factory(**kwargs):
            def chat_with_ai(model,prompt):
                calls.append(prompt)
                if fail: raise RuntimeError('Synthetic provider failure')
                suffix=prompt.split('Return ONLY JSON matching this template.')[1]
                result=json.JSONDecoder().raw_decode(suffix[suffix.index('{'):])[0]
                manifest=json.JSONDecoder().raw_decode(prompt.split('Captured evidence manifest: ')[1])[0]
                result['portfolio_analysis']['summary']='Approved Analysis retained'
                from portfolio_insights_interpretations import CATALOG as INSIGHTS
                for section in result['portfolio_insights']:
                    choices=manifest['verified:insights:'+section]['data']['supported']
                    for kind,subjects in list(choices.items())[:1]:
                        rule=INSIGHTS[kind]
                        result['insights_findings'].append(dict(finding_id=section,section=section,interpretation_type=kind,
                            evidence_ids=['verified:insights:'+section],metrics=list(rule.metrics),severity=rule.severity,limitations=[],subject=next(iter(subjects))))
                for kind,subjects in manifest['verified:health']['data']['supported'].items():
                    rule=CATALOG[kind]
                    result['health_findings'].append(dict(finding_id=kind,section=rule.section,interpretation_type=kind,
                        evidence_ids=['verified:health'],metrics=list(rule.metrics),severity=rule.severity,limitations=list(rule.limitations),subject=subjects[0]))
                if mutate: mutate()
                return SimpleNamespace(content=json.dumps(result),model=model)
            return SimpleNamespace(chat_with_ai=chat_with_ai)
        service=AIAnalysisSnapshotService(Path(folder)/'synthetic.db')
        state=execute_manual_analysis(self.snapshot.inputs,self.metrics,'Review','mock','',service=service,
            client_factory=factory,portfolio_db_path=service.db_path,hd_historical_context={},external_context={})
        return state,service,calls

    def test_one_manual_request_supports_all_three_tabs(self):
        with tempfile.TemporaryDirectory() as folder:
            state,service,calls=self.manual(folder)
            self.assertFalse(state.error_message);self.assertEqual(len(calls),1)
            self.assertIn('relative_strength@strongest_areas:',calls[0])
            result=service.load().metadata['structured_result']
            self.assertEqual(result['portfolio_analysis']['summary'],'Approved Analysis retained')
            self.assertTrue(result['insights_findings'])
            for key in ORDER: self.assertTrue(any(r['section']==key for r in result['health_findings']))

    def test_provider_failure_preserves_successful_health(self):
        with tempfile.TemporaryDirectory() as folder:
            prior,service,_=self.manual(folder)
            identity=service.load().metadata['snapshot_id']
            failed,_,calls=self.manual(folder,fail=True)
            self.assertTrue(failed.error_message);self.assertEqual(len(calls),1)
            self.assertEqual(service.load().metadata['snapshot_id'],identity)

    def test_late_health_result_keeps_original_association(self):
        from portfolio_snapshot import capture_snapshot, freshness
        with tempfile.TemporaryDirectory() as folder:
            changed=[]
            state,service,calls=self.manual(folder,mutate=lambda:changed.append(True))
            self.assertTrue(changed);self.assertFalse(state.error_message)
            inputs=self.snapshot.inputs;inputs[0]['shares']+=1
            current=capture_snapshot(inputs,self.snapshot.payload,json.loads(self.snapshot.configuration_json))
            self.assertEqual(freshness(service.load().metadata,current),'outdated')

    def test_distribution_and_yield_thresholds(self):
        for quote_yield in (0,7,7.01,10,10.01):
            snapshot,_=synthetic_portfolio([dict(ticker='AA',shares=1,current_price=100,annual_div_per_share=quote_yield,
                dividend_yield_pct=quote_yield,asset_type='Stock',sector='Energy')])
            report=validate_financials(snapshot.inputs,snapshot.payload)
            self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])
            self.assertEqual(any(a.startswith('High-yield') for a in report['health_basis']['alerts']),quote_yield>10)

    def test_fund_unresolved_threshold(self):
        for resolved in (.95,.9499,1):
            snapshot,_=synthetic_portfolio([dict(ticker='FUND',shares=1,current_price=100,annual_div_per_share=4,
                dividend_yield_pct=4,asset_type='ETF',sector='')],fund_weights={'FUND':{'Energy':resolved}})
            report=validate_financials(snapshot.inputs,snapshot.payload)
            self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])
            # The existing floating engine uses a strict comparison; captured
            # normalized Decimal fractions establish the mathematical boundary.
            if resolved!=.95: self.assertEqual(any(a.startswith('Unresolved') for a in report['health_basis']['alerts']),resolved<.95)

    def test_scoring_flags_are_captured_and_independently_applied(self):
        from nicegui_app.services.integrated_ai import prepare_snapshot
        metrics=self.metrics.copy();metrics['dividend_trend_pct']=-2;metrics['volatility']=6
        with tempfile.TemporaryDirectory() as folder:
            snapshot=prepare_snapshot(self.snapshot.inputs,metrics,'Review','mock','',portfolio_db_path=Path(folder)/'fixture.db',hd_historical_context={},external_context={})
        report=validate_financials(snapshot.inputs,snapshot.payload)
        self.assertFalse([f for f in report['findings'] if f['section']=='health' and f['status']=='FAIL'])
        self.assertLess(report['health_basis']['scores']['income_stability'],self.report['health_basis']['scores']['income_stability'])
        for flag in (None,float('nan'),False):
            metrics['dividend_trend_negative']=flag
            with tempfile.TemporaryDirectory() as folder:
                snapshot=prepare_snapshot(self.snapshot.inputs,metrics,'Review','mock','',portfolio_db_path=Path(folder)/'fixture.db',hd_historical_context={},external_context={})
            checked=validate_financials(snapshot.inputs,snapshot.payload)
            self.assertFalse([f for f in checked['findings'] if f['section']=='health' and f['status']=='FAIL'])


class InsightsCompletenessTests(unittest.TestCase):
    """Reproduce the accepted-interpretation/empty-limitation false warning."""
    def setUp(self):
        self.snapshot,_=synthetic_portfolio();self.registry={}
        self.report=validate_financials(self.snapshot.inputs,self.snapshot.payload)
        add_insights_evidence(self.registry,self.report,self.snapshot)
        self.template=response_template(self.snapshot.snapshot_id)
        self.section='allocation_diversification'
        self.row=dict(finding_id='valid',section=self.section,interpretation_type='largest_holding_concentration',
            evidence_ids=['verified:insights:'+self.section],metrics=['largest_holding_weight_pct'],severity='observation',limitations=[])

    def parse(self): return validate_response(json.dumps(self.template),self.snapshot.snapshot_id,{'AA','BB'},self.registry)

    def test_valid_interpretation_empty_limitations(self):
        self.template['insights_findings']=[self.row]
        self.assertNotIn(self.section,self.parse()['insights_validation_errors'])

    def test_valid_interpretation_applicable_limitation(self):
        self.snapshot,_=synthetic_portfolio([dict(ticker='AA',shares=1,current_price=100,annual_div_per_share=1,asset_type='Stock',sector='')])
        self.registry={};add_insights_evidence(self.registry,validate_financials(self.snapshot.inputs,self.snapshot.payload),self.snapshot)
        self.template=response_template(self.snapshot.snapshot_id)
        self.row['limitations']=['unresolved_sector_exposure'];self.template['insights_findings']=[self.row]
        self.assertNotIn(self.section,self.parse()['insights_validation_errors'])

    def test_genuinely_missing(self):
        self.assertIn('no interpretation',self.parse()['insights_validation_errors'][self.section])

    def test_invalid_interpretation_is_rejected_not_missing(self):
        self.row['interpretation_type']='invented';self.template['insights_findings']=[self.row]
        self.assertIn('withheld',self.parse()['insights_validation_errors'][self.section])

    def test_mixed_valid_invalid_keeps_legitimate_error(self):
        bad={**self.row,'finding_id':'bad','interpretation_type':'invented'};self.template['insights_findings']=[bad,self.row]
        parsed=self.parse();self.assertEqual(len(parsed['insights_findings']),1)
        self.assertIn('withheld',parsed['insights_validation_errors'][self.section])

    def test_saved_false_warning_recomputed(self):
        from dataclasses import asdict
        self.template['insights_findings']=[self.row];parsed=self.parse()
        parsed['insights_validation_errors'][self.section]='Empty optional Insights content; no interpretation supplied.'
        saved=dict(structured_result=parsed,analysis_evidence={k:asdict(v) for k,v in self.registry.items()})
        restored=revalidate_saved_insights(saved)
        self.assertNotIn(self.section,restored['structured_result']['insights_validation_errors'])
        self.assertIn(self.section,saved['structured_result']['insights_validation_errors'])


if __name__=='__main__': unittest.main()
