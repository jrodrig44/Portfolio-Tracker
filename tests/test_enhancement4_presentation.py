"""Offline presentation, export, diagnostics and historical compatibility."""
import copy
import json
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.enhancement3_fixtures import fixture,complete_response
from portfolio_ai import run_ai_analysis
from portfolio_validation import validate_financials
from portfolio_ai_presentation import (build_view,export_markdown,export_filename,holding_rows,
    section_markdown,SECTIONS,TITLES,text,table,formatted,diagnostics,event,chart_options,failure_category)


def assessment(count=11,missing=False):
    from types import SimpleNamespace
    rows,metrics,snapshot=fixture(count,missing=missing)
    calls=[]
    def factory(**kwargs):
        def chat(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(content=json.dumps(complete_response(snapshot)),model='gpt-4o-mini')
        return SimpleNamespace(chat_with_ai=chat)
    result=run_ai_analysis(snapshot.payload,'Comprehensive Portfolio Review','gpt-4o-mini','',snapshot=snapshot,
        validation=validate_financials(snapshot.inputs,snapshot.payload),enhanced=True,client_factory=factory)
    if result.error_message: raise AssertionError(result.error_message+' '+result.error_detail)
    return result,calls


class PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.result,cls.calls=assessment()
    def view(self): return build_view(self.result.integrated_result,self.result.result_markdown,freshness='current')

    def test_all_fifteen_sections_and_executive_first(self):
        view=self.view();self.assertTrue(view['enhanced']);self.assertEqual(list(view['sections']),list(SECTIONS))
        self.assertEqual(next(iter(view['sections'])),'executive_summary')

    def test_export_complete_nonempty_utf8_and_no_duplicate_sections(self):
        value=export_markdown(self.view());value.encode('utf-8').decode('utf-8')
        for key in SECTIONS: self.assertEqual(value.count('\n## '+TITLES[key]+'\n'),1)
        for row in self.view()['holdings']: self.assertIn('### '+row['ticker'],value)
        self.assertIn('Portfolio Tracker AI Analysis',value);self.assertIn('Application version: 2.3.8 (release-candidate)',value)

    def test_snapshot_values_do_not_follow_live_changes(self):
        view=self.view();before=export_markdown(view)
        rows,_,_=fixture(11);rows[0]['current_price']=9999
        self.assertEqual(export_markdown(view),before);self.assertEqual(view['summary']['portfolio_value'],11000)

    def test_export_contains_profile_metadata_assumptions_and_methods(self):
        value=export_markdown(self.view())
        for phrase in ('Investor Profile','Financial Snapshot','Analysis generated','Portfolio snapshot','Provider:',
            'Duration','Actual provider credits: Unavailable','Captured financial calculation detail','compounded','linear Snowball','Evidence references:'):
            self.assertIn(phrase,value)

    def test_all_holdings_filter_by_ticker_and_typed_fields(self):
        view=self.view();self.assertEqual(len(holding_rows(view)),11)
        for field in ('ticker','asset_class','action','confidence','availability'):
            expected=view['holdings'][0][field]
            self.assertTrue(holding_rows(view,{field:expected}))
            self.assertTrue(all(str(expected).casefold() in str(r[field]).casefold() for r in holding_rows(view,{field:expected})))

    def test_numeric_sort_is_numeric_and_missing_safe(self):
        view={'holdings':[{'ticker':'AA','market_value':100},{'ticker':'BB','market_value':9},{'ticker':'CC','market_value':None}]}
        self.assertEqual([r['ticker'] for r in holding_rows(view,sort='market_value')],['BB','AA','CC'])
        self.assertEqual(holding_rows(view,sort='ticker',descending=True)[0]['ticker'],'CC')

    def test_financial_formatting_and_missing_values(self):
        self.assertEqual(formatted(1234.5,'market_value'),'$1,234.50')
        self.assertEqual(formatted(4,'yield_pct'),'4.00%');self.assertEqual(formatted(None),'Unavailable')

    def test_markdown_table_escapes_delimiters_newlines(self):
        output=table([{'company':'Fictional | Fund\nNew line','amount':100}])
        self.assertIn('&#124;',output);self.assertIn('$100.00',output)
        self.assertEqual(len(output.splitlines()),3)

    def test_untrusted_html_script_and_unsafe_links_in_legacy(self):
        for unsafe in ('<script>alert(1)</script>','[x](javascript:alert(1))','<img src=x onerror=alert(1)>','[x](https://example.com)','data:text/html,evil'):
            output=export_markdown(build_view({},unsafe))
            self.assertNotIn('<script',output);self.assertNotIn('<img',output)
            self.assertNotIn('javascript:',output);self.assertNotIn('https://',output);self.assertNotIn('data:text',output)

    def test_export_redacts_paths_email_accounts(self):
        output=export_markdown(build_view({},'Read C:\\Private Documents\\Statement.pdf. Email fictional@example.com.'))
        self.assertNotIn('Private Documents',output);self.assertNotIn('fictional@example.com',output)

    def test_unknown_credits_remain_unavailable(self):
        self.assertIsNone(self.view()['diagnostics']['actual_provider_credits'])

    def test_freshness_label_describes_selected_assessment(self):
        view=build_view(self.result.integrated_result,self.result.result_markdown,freshness='outdated')
        self.assertIn('Assessment freshness: outdated',export_markdown(view))

    def test_tampered_source_cannot_render_as_enhanced(self):
        meta=copy.deepcopy(self.result.integrated_result);meta['enhanced_source']['holdings']=[]
        self.assertFalse(build_view(meta,self.result.result_markdown)['enhanced'])

    def test_health_stress_projection_values_preserved(self):
        view=self.view();refs=view['bundle']['references']
        self.assertEqual(view['health'],refs['app:health']['values'])
        for row in view['stress']:
            self.assertEqual(row['projected_portfolio_value'],refs[row['id']]['values']['projected_portfolio_value'])
        for row in view['projections']:
            self.assertEqual(row['inflation_adjusted_portfolio_value'],refs[row['id']]['values']['inflation_adjusted_portfolio_value'])

    def test_contributions_keep_espp_separate(self):
        output=section_markdown(self.view(),'contribution_optimization')
        self.assertIn('$120.00',output);self.assertIn('ESPP payroll is separate',output)

    def test_invalid_allocation_is_not_claimed_verified(self):
        meta=copy.deepcopy(self.result.integrated_result)
        meta['enhanced_source']['allocations']['primary']['entries'][0]['amount']=1
        view=build_view(meta,self.result.result_markdown)
        self.assertFalse(view['enhanced']);self.assertTrue(any(f['publication_blocked'] for f in view['validation_findings']))

    def test_missing_info_and_exposure_are_not_zero(self):
        result,_=assessment(3,missing=True);view=build_view(result.integrated_result,result.result_markdown)
        self.assertIsNone(view['summary']['portfolio_value'])
        self.assertIn('Unavailable',section_markdown(view,'dividend_sustainability'))

    def test_no_requests_on_render_filter_chart_export(self):
        with patch('httpx.get',side_effect=AssertionError('No HTTP')),patch('httpx.post',side_effect=AssertionError('No HTTP')):
            view=self.view();export_markdown(view);holding_rows(view,{'ticker':'EMP'});chart_options(view['stress'],'value_change')
        self.assertEqual(len(self.calls),1)

    def test_filename_uses_assessment_timestamp(self):
        self.assertRegex(export_filename(self.view()),r'^Portfolio_Tracker_AI_Analysis_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d.md$')
        self.assertEqual(export_filename(build_view({},'legacy')),'Portfolio_Tracker_AI_Analysis_historical.md')

    def test_large_assessment_complete(self):
        result,_=assessment(100);view=build_view(result.integrated_result,result.result_markdown)
        self.assertEqual(len(view['holdings']),100);self.assertIn('### SYN99',export_markdown(view))

    def test_legacy_preserved_with_honest_missing_section(self):
        view=build_view({},'Old valid assessment');self.assertFalse(view['enhanced'])
        self.assertIn('Old valid assessment',export_markdown(view))
        self.assertIn('UNAVAILABLE',section_markdown(view,'portfolio_health'))

    def test_sidecar_never_added_to_outbound_context(self):
        self.assertIn('assessment_display',self.result.integrated_result)
        self.assertNotIn('assessment_display',self.calls[0]['prompt'])

    def test_chart_options_are_data_only_and_omit_missing(self):
        chart=chart_options([{'id':'AA','value':None},{'id':'BB','value':7}],'value')
        self.assertEqual(chart['series'][0]['data'],[7]);self.assertFalse(chart['tooltip']['show'])


class DiagnosticTests(unittest.TestCase):
    def test_allowlist_excludes_sensitive_payloads(self):
        value=diagnostics({'before_chars':2,'api_key':'private','holdings':[{'ticker':'PRIVATE'}],'prompt':'secret','request_chars':4})
        self.assertEqual(set(value),{'before_chars','request_chars','actual_provider_credits'})

    def test_nonfinite_and_wrong_types_removed(self):
        self.assertNotIn('request_chars',diagnostics({'request_chars':float('nan')}))
        self.assertNotIn('response_bytes',diagnostics({'response_bytes':'private'}))

    def test_failure_categories(self):
        for message,expected in [('timeout','timeout'),('unauthorized','authentication'),('insufficient credits','credits'),
            ('network failure','network'),('truncated response','truncated'),('portfolio changed during assessment','stale_snapshot'),('incomplete analysis','invalid_response')]:
            self.assertEqual(failure_category(message),expected)

    def test_log_event_has_only_safe_counts_and_timings(self):
        with patch('portfolio_ai_presentation.log_event') as logged:
            event('export',{'model':'gpt-4o-mini','context_diagnostics':{'response_bytes':100,'prompt':'private','request_chars':4}},export_bytes=200,holdings=['private'])
        fields=logged.call_args.kwargs
        self.assertEqual(fields['response_bytes'],100);self.assertNotIn('prompt',fields);self.assertNotIn('holdings',fields)

    def test_numeric_token_estimates_log_without_unredacting_tokens(self):
        from logging_setup import _safe_value
        self.assertEqual(_safe_value('estimated_request_tokens',400),400)
        self.assertEqual(_safe_value('token','secret'),'[redacted]')

    def test_history_read_no_migration_or_rewrite(self):
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        result,_=assessment(3)
        with tempfile.TemporaryDirectory() as folder:
            service=AIAnalysisSnapshotService(Path(folder)/'fixture.db')
            service.save('Review','gpt-4o-mini',result.result_markdown,metadata=result.integrated_result)
            before=service.db_path.read_bytes();options=service.history_options();self.assertEqual(len(options),1)
            saved=service.load_history(next(iter(options)));self.assertTrue(build_view(saved.metadata,saved.result_markdown)['enhanced'])
            self.assertEqual(service.db_path.read_bytes(),before);self.assertIsNone(service.load_history('unknown'))

    def test_history_absent_does_not_create_database(self):
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        with tempfile.TemporaryDirectory() as folder:
            service=AIAnalysisSnapshotService(Path(folder)/'absent.db')
            self.assertEqual(service.history_options(),{});self.assertIsNone(service.load_history('missing'));self.assertFalse(service.db_path.exists())
