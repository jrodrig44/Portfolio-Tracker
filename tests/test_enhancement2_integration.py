import ast
import copy
import json
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import unittest
from unittest.mock import patch

from tests import test_ai_phase1_enrichment as phase1
from tests.enhancement2_fixtures import NOW, PROFILE
from portfolio_export import build_export_json, build_export_markdown
from portfolio_ai import build_ai_request, compact_ai_context
from portfolio_ai_enrichment import build_enrichment, fit_enrichment
from portfolio_snapshot import freshness
from portfolio_financial_calculations import calculation_rows, compact_calculations


class CalculationIntegrationTests(unittest.TestCase):
    setUp=phase1.Phase1ContextTests.setUp
    payload=phase1.Phase1ContextTests.payload
    snapshot=phase1.Phase1ContextTests.snapshot

    def test_json_markdown_and_snapshot_include_distinct_sections(self):
        self.external['investor_profile']=PROFILE
        p=self.payload()
        encoded=json.loads(build_export_json(p))
        self.assertEqual(encoded['financial_calculations']['schema_version'],'deterministic-financials-1')
        markdown=build_export_markdown(p)
        for heading in ('Stress Testing','Long-Term Projections','Projection Assumptions','Contribution Comparisons','ESPP Projections','Dividend Income Milestones','Calculation Coverage and Limitations'):
            self.assertIn('## '+heading,markdown)
        self.assertIn('financial_calculations',self.snapshot().payload)
        self.assertIn('snowball',p)
        self.assertIn('projections',p)

    def test_original_snowball_and_health_match_without_new_service(self):
        p=self.payload()
        with patch('portfolio_financial_calculations.build_financial_calculations',return_value={}):
            legacy=self.payload()
        for key in ('snowball','health_score','hd_historical_context','holdings','contributions','projections'):
            self.assertEqual(p[key],legacy[key])

    def test_context_compact_numerical_supplement_and_privacy(self):
        self.external['investor_profile']=PROFILE
        p=self.payload()
        p['financial_calculations']['metadata']['limitations'].append(r'C:\Private Documents\Report.pdf. account number 123456789')
        request,_=build_ai_request(p,'Comprehensive Portfolio Review','')
        self.assertIn('deterministic_financials',request['context']['context_enrichment']['sections'])
        self.assertIn('bear_market',request['model_prompt'])
        self.assertIn('existing_snowball',request['model_prompt'])
        self.assertNotIn('Private Documents',request['model_prompt'])
        self.assertNotIn('123456789',request['model_prompt'])

    def test_all_holdings_retained_and_optional_omissions_explicit(self):
        p=self.payload();p['holdings']=[dict(p['holdings'][0],ticker='SYN'+str(i)) for i in range(100)]
        ctx=compact_ai_context(p,'Comprehensive Portfolio Review','')
        self.assertEqual(len(ctx['calculated_metrics']),100)
        reduced=fit_enrichment(build_enrichment(p),budget_chars=1000)
        self.assertTrue(reduced['metadata']['omitted'])
        self.assertIn('profile',reduced['sections'])
        self.assertIn('holding_details',reduced['sections'])

    def test_projection_configuration_changes_freshness(self):
        before=self.snapshot()
        self.external['projection_assumptions']={'Moderate':dict(capital_appreciation=.03,dividend_growth=.02)}
        current=self.snapshot()
        self.assertEqual(freshness(dict(fingerprint=before.fingerprint,material_fingerprint=before.material_fingerprint),current),'outdated')

    def test_missing_source_inputs_do_not_use_display_zero(self):
        self.rows[1]['annual_div_per_share']=None
        self.rows[1]['current_price']=None
        p=self.payload()['financial_calculations']
        self.assertIn('FUND:annual_income',p['metadata']['missing_inputs'])
        self.assertIn('FUND:market_value',p['metadata']['missing_inputs'])
        self.assertIsNone(p['stress_testing']['bear_market']['original_portfolio_value'])

    def test_cached_evidence_only_no_network_or_database_writes(self):
        import httpx
        with closing(sqlite3.connect(self.db)) as conn,conn:
            conn.execute('CREATE TABLE marker (value TEXT)')
            conn.execute("INSERT INTO marker VALUES ('unchanged')")
        before=self.db.read_bytes()
        original=copy.deepcopy(self.rows)
        with patch.object(httpx,'get',side_effect=AssertionError('No network')), patch.object(httpx,'post',side_effect=AssertionError('No network')):
            p=self.payload()
            build_ai_request(p,'Comprehensive Portfolio Review','')
        self.assertEqual(self.db.read_bytes(),before)
        self.assertEqual(self.rows,original)

    def test_nicegui_preparation_is_off_event_loop(self):
        tree=ast.parse(Path('nicegui_app/main.py').read_text(encoding='utf-8'))
        self.assertFalse([node for node in ast.walk(tree) if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='prepare_snapshot'])
        self.assertTrue(any(isinstance(n,ast.AsyncFunctionDef) and n.name=='render_ai' for n in ast.walk(tree)))

    def test_streamlit_and_nicegui_share_new_report_contract(self):
        import app
        from nicegui_app.services.calculations import metrics_frame
        import pandas as pd
        with patch.object(app,'_use_export_json_data',return_value=False),patch.object(app,'_strict_export_accuracy_mode',return_value=False):
            package=app._build_shared_production_export_package(pd.DataFrame(self.rows),metrics_frame(self.rows),history=[],
                fund_weights={},external_context=self.external,generated_at=NOW)
        p=json.loads(package['portfolio_export.json'])
        self.assertIn('financial_calculations',p)
        self.assertIn('## Stress Testing',package['portfolio_export.md'])

    def test_beneficial_hd_is_not_counted_twice_and_partial_basis_unavailable(self):
        p=self.payload()
        shock=p['financial_calculations']['stress_testing']['bear_market']
        self.assertAlmostEqual(shock['original_portfolio_value'],3600)
        self.assertAlmostEqual(shock['projected_portfolio_value'],2880)
        self.assertIsNone(shock['revised_yield_on_cost_pct'])
        self.assertEqual(p['holdings'][0]['shares'],10)

    def test_report_overrides_preserve_all_standard_scenarios(self):
        self.external['projection_assumptions']={'Moderate':{'capital_appreciation':.03}}
        p=self.payload()['financial_calculations']['long_term_projections']
        self.assertEqual(set(p['scenarios']),{'Conservative','Moderate','Optimistic'})
        self.assertEqual(p['assumptions']['Moderate']['capital_appreciation'],.03)
        self.assertEqual(p['assumptions']['Moderate']['dividend_growth'],.03)

    def test_invalid_scenario_container_preserves_core_report(self):
        self.external['projection_assumptions']='invalid'
        p=self.payload()
        self.assertIn('totals',p)
        self.assertEqual(p['financial_calculations']['metadata']['status'],'Invalid input')

    def test_input_coverage_and_metadata_snapshot_reference(self):
        package=self.payload()['financial_calculations']
        for result in package['stress_testing'].values():
            meta=result['metadata']
            for key in ('methodology','assumptions','input_source','calculated_at','applicable_snapshot','data_availability','data_freshness','coverage_pct','missing_inputs','limitations','status'):
                self.assertIn(key,meta)
            self.assertEqual(meta['applicable_snapshot'],package['metadata']['applicable_snapshot'])


class AsyncRenderingTests(unittest.IsolatedAsyncioTestCase):
    async def test_simultaneous_render_requests_construct_once(self):
        import asyncio
        source=ast.parse(Path('nicegui_app/main.py').read_text(encoding='utf-8'))
        wrapper=next(n for n in ast.walk(source) if isinstance(n,ast.AsyncFunctionDef) and n.name=='render_ai')
        state={'loaded':False,'constructed':0}
        async def content():
            if state['loaded']: return
            await asyncio.sleep(0)
            state['constructed']+=1
            state['loaded']=True
        env={'ai_render_lock':asyncio.Lock(),'render_ai_content':content}
        exec(compile(ast.Module(body=[wrapper],type_ignores=[]),'<AI render wrapper>','exec'),env)
        await asyncio.gather(env['render_ai'](),env['render_ai']())
        self.assertEqual(state['constructed'],1)
