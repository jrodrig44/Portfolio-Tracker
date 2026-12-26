"""Phase 1A: disposable SQLite fixtures and mocked providers only."""
import copy
import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from investor_profile import InvestorProfileService, ProfileDraft, validate_profile, FIELDS
from portfolio_ai_enrichment import redact_text, sanitize_context
from tests import test_ai_phase1_enrichment as phase1
from portfolio_export import build_export_json, build_export_markdown
from portfolio_snapshot import freshness
from portfolio_ai import build_ai_request, run_ai_analysis
from portfolio_validation import validate_financials
from portfolio_ai_response import response_template
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService

PROFILE = dict(primary_goal='Synthetic income objective', risk_tolerance='Moderate',
               investment_horizon_years=17, regular_biweekly_contribution=321.25,
               espp_biweekly_contribution=87.50, espp_discount_pct=12,
               employer_stock_ticker='HD')
PATHS = [r'C:\Users\Example\OneDrive\Documents\Portfolio Tracker\portfolio.db',
         r'C:\Program Files\Portfolio Tracker\settings.json',
         r'\\NAS\Private Documents\Investment Statements\statement.pdf',
         '/home/example/Private Documents/Portfolio Tracker/report.json',
         'file:///C:/Users/Example/My Documents/Portfolio Tracker/report.pdf']


class ProfileStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'portfolio.db'
        self.service = InvestorProfileService(self.db)

    def test_missing_profile_read_does_not_create_database(self):
        self.assertEqual(self.service.load(), dict.fromkeys(FIELDS))
        self.assertFalse(self.db.exists())

    def test_creation_persists_across_service_restart(self):
        self.assertEqual(self.service.save(PROFILE), PROFILE)
        self.assertEqual(InvestorProfileService(self.db).load(), PROFILE)

    def test_edit_save_and_cancel(self):
        self.service.save(PROFILE)
        draft = ProfileDraft(self.service)
        draft.values['primary_goal'] = 'Canceled objective'
        draft.cancel()
        self.assertEqual(self.service.load(), PROFILE)
        draft.values['primary_goal'] = 'Changed objective'
        draft.save(draft.values)
        self.assertEqual(InvestorProfileService(self.db).load()['primary_goal'], 'Changed objective')

    def test_cancel_never_calls_writer_or_provider(self):
        service = Mock()
        service.load.return_value = PROFILE
        draft = ProfileDraft(service)
        draft.values['investment_horizon_years'] = 5
        draft.cancel()
        service.save.assert_not_called()

    def test_missing_fields_are_explicit_and_clearable(self):
        self.service.save({'primary_goal': 'Income'})
        self.assertIsNone(self.service.load()['risk_tolerance'])
        self.service.save({})
        self.assertEqual(self.service.load(), dict.fromkeys(FIELDS))

    def test_cleared_profile_overrides_stale_external_profile(self):
        from investor_profile import export_profile
        self.service.save({})
        self.assertEqual(export_profile(self.db, PROFILE), dict.fromkeys(FIELDS))

    def test_invalid_values_do_not_write_or_expose_input(self):
        invalid = [('primary_goal', 'x'*1001), ('primary_goal', 'bad\x00control'),
                   ('risk_tolerance', 'SECRET_INVALID_VALUE'),
                   ('investment_horizon_years', 0), ('investment_horizon_years', 1.5),
                   ('investment_horizon_years', 101), ('regular_biweekly_contribution', -1),
                   ('regular_biweekly_contribution', float('nan')), ('espp_biweekly_contribution', float('inf')),
                   ('espp_discount_pct', 101), ('employer_stock_ticker', 'BAD TICKER'),
                   ('regular_biweekly_contribution', True)]
        self.service.save(PROFILE)
        before = self.db.read_bytes()
        for field, value in invalid:
            with self.subTest(field=field, value=str(value)):
                with self.assertRaises(ValueError) as error:
                    self.service.save({**PROFILE, field: value})
                self.assertNotIn('SECRET_INVALID_VALUE', str(error.exception))
                self.assertEqual(self.db.read_bytes(), before)

    def test_zero_and_fractional_values(self):
        self.service.save({**PROFILE, 'regular_biweekly_contribution': 0, 'espp_discount_pct': 0})
        self.assertEqual(self.service.load()['regular_biweekly_contribution'], 0)
        self.assertEqual(self.service.load()['espp_discount_pct'], 0)

    def test_backward_compatible_database_retains_legacy_data(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('CREATE TABLE holdings (ticker TEXT, shares REAL, private_note TEXT)')
            conn.execute("INSERT INTO holdings VALUES ('SYN',2,'local only')")
        before = self.db.read_bytes()
        self.service.load()
        self.assertEqual(self.db.read_bytes(), before)
        self.service.save(PROFILE)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            self.assertEqual(conn.execute('SELECT * FROM holdings').fetchall(), [('SYN', 2, 'local only')])
            self.assertEqual(conn.execute('SELECT schema_version FROM investor_profile_settings').fetchone(), (1,))

    def test_existing_espp_columns_synchronize_both_directions(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('CREATE TABLE holdings (ticker TEXT, espp_biweekly_contribution REAL, espp_contribution_biweekly REAL, espp_discount REAL, espp_discount_pct REAL, regular_biweekly_contribution REAL)')
            conn.execute("INSERT INTO holdings VALUES ('HD',40,40,.05,5,0)")
            conn.execute("INSERT INTO holdings VALUES ('FUND',0,0,0,0,90)")
        self.service.save(PROFILE)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            self.assertEqual(conn.execute("SELECT espp_biweekly_contribution,espp_contribution_biweekly,espp_discount,espp_discount_pct FROM holdings WHERE ticker='HD'").fetchone(), (87.5,87.5,.12,12))
            self.assertEqual(conn.execute("SELECT regular_biweekly_contribution FROM holdings WHERE ticker='FUND'").fetchone(), (90,))
            conn.execute("UPDATE holdings SET espp_biweekly_contribution=42,espp_discount_pct=7 WHERE ticker='HD'")
        self.assertEqual(self.service.load()['espp_biweekly_contribution'], 42)
        self.assertEqual(self.service.load()['espp_discount_pct'], 7)

    def test_save_does_not_request_ai_or_replace_assessment(self):
        snapshots = AIAnalysisSnapshotService(self.db)
        snapshots.save(analysis_type='Comprehensive Portfolio Review', model='mock', result_markdown='Previous successful report')
        before = snapshots.load()
        with patch('portfolio_ai.run_ai_analysis') as provider:
            self.service.save(PROFILE)
            provider.assert_not_called()
        self.assertEqual(snapshots.load(), before)


class ProfileIntegrationTests(unittest.TestCase):
    # Reuse the audited disposable fixture without duplicating inherited tests.
    setUp = phase1.Phase1ContextTests.setUp
    payload = phase1.Phase1ContextTests.payload
    snapshot = phase1.Phase1ContextTests.snapshot

    def test_saved_profile_in_prompt_json_markdown_and_snapshot(self):
        InvestorProfileService(self.db).save(PROFILE)
        payload = self.payload()
        snapshot = self.snapshot()
        self.assertEqual(payload['investor_profile'], PROFILE)
        self.assertEqual(snapshot.payload['investor_profile'], PROFILE)
        self.assertEqual(json.loads(build_export_json(payload))['investor_profile'], PROFILE)
        markdown = build_export_markdown(payload)
        self.assertIn('## Investor Profile', markdown)
        self.assertIn(PROFILE['primary_goal'], markdown)
        request, _ = build_ai_request(snapshot.payload, 'Comprehensive Portfolio Review', '')
        for field, value in PROFILE.items():
            self.assertIn(str(value), request['model_prompt'])

    def test_profile_change_marks_assessment_outdated(self):
        InvestorProfileService(self.db).save(PROFILE)
        before = self.snapshot()
        saved = dict(fingerprint=before.fingerprint, material_fingerprint=before.material_fingerprint)
        self.assertEqual(freshness(saved, self.snapshot()), 'current')
        for field, value in [('primary_goal', 'New goal'), ('investment_horizon_years', 21),
                             ('risk_tolerance', 'Conservative'), ('employer_stock_ticker', 'SYN'),
                             ('regular_biweekly_contribution', 400), ('espp_biweekly_contribution', 60),
                             ('espp_discount_pct', 5)]:
            with self.subTest(field=field):
                InvestorProfileService(self.db).save({**PROFILE, field: value})
                self.assertEqual(freshness(saved, self.snapshot()), 'outdated')

    def test_regular_espp_and_snowball_inputs_stay_separate(self):
        from portfolio_analysis import snowball_tracker
        from nicegui_app.services.calculations import metrics_frame
        InvestorProfileService(self.db).save(PROFILE)
        p = self.payload()
        self.assertEqual(p['export_assumptions']['projection_biweekly'], 321.25)
        self.assertEqual(p['export_assumptions']['espp_biweekly'], 87.5)
        self.assertEqual(p['export_assumptions']['espp_discount_pct'], 12)
        self.assertEqual(p['snowball'], snowball_tracker(metrics_frame(self.rows), regular_biweekly_contribution=321.25))
        self.assertEqual(p['contributions']['regular_biweekly'], 90)
        self.assertEqual(p['contributions']['espp_biweekly'], 87.5)
        self.assertEqual(self.rows[1]['regular_biweekly_contribution'], 90)

    def test_employer_change_keeps_payroll_separate_from_hd_history(self):
        InvestorProfileService(self.db).save({**PROFILE, 'employer_stock_ticker':'FUND'})
        payload = self.payload()
        by_ticker = {r['ticker']:r for r in payload['contributions']['distribution_by_holding']}
        self.assertEqual(by_ticker['HD']['espp_biweekly_contribution'], 0)
        self.assertEqual(by_ticker['FUND']['espp_biweekly_contribution'], 87.5)
        self.assertEqual(payload['contributions']['espp_biweekly'], 87.5)
        self.assertEqual(payload['snowball']['annual_contribution'], 321.25*26)

    def test_zero_espp_is_not_replaced_by_legacy_payroll_default(self):
        InvestorProfileService(self.db).save({**PROFILE, 'espp_biweekly_contribution':0})
        payload = self.payload()
        self.assertEqual(payload['contributions']['espp_biweekly'], 0)
        self.assertEqual(payload['export_assumptions']['espp_biweekly'], 0)

    def test_profile_edit_during_request_preserves_previous_saved_report(self):
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        from nicegui_app.services.calculations import metrics_frame
        from financial_research import disabled_bundle
        profile = InvestorProfileService(self.db)
        profile.save(PROFILE)
        reports = AIAnalysisSnapshotService(self.db)
        reports.save(analysis_type='Comprehensive Portfolio Review', model='mock', result_markdown='Previous success')
        before = reports.load()
        captured = {}
        def collect(snapshot, stage):
            captured['snapshot'] = snapshot
            return disabled_bundle(snapshot)
        collector = SimpleNamespace(enabled=False, collect=collect)
        def factory(**kwargs):
            def chat(**kwargs):
                profile.save({**PROFILE, 'primary_goal':'Edited while waiting'})
                return SimpleNamespace(content=json.dumps(response_template(captured['snapshot'].snapshot_id)), model='mock')
            return SimpleNamespace(chat_with_ai=chat)
        state = execute_manual_analysis(self.rows, metrics_frame(self.rows), 'Comprehensive Portfolio Review', 'mock', '',
                                        service=reports, client_factory=factory, research_collector=collector,
                                        portfolio_db_path=self.db, hd_historical_context=self.hd,
                                        external_context=self.external, adjustments=False)
        self.assertTrue(state.error_message)
        self.assertEqual(reports.load(), before)

    def test_latest_profile_in_next_manual_analysis_and_metadata(self):
        service = InvestorProfileService(self.db)
        service.save(PROFILE)
        service.save({**PROFILE, 'primary_goal': 'Latest saved objective'})
        snapshot = self.snapshot()
        calls = []
        def factory(**kwargs):
            def chat(**kwargs):
                calls.append(kwargs)
                return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)), model='mock')
            return SimpleNamespace(chat_with_ai=chat)
        state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', 'mock', '', snapshot=snapshot,
                                validation=validate_financials(snapshot.inputs, snapshot.payload), client_factory=factory)
        self.assertFalse(state.error_message, state.error_message)
        self.assertEqual(len(calls), 1)
        self.assertIn('Latest saved objective', calls[0]['prompt'])
        self.assertEqual(state.integrated_result['investor_profile']['primary_goal'], 'Latest saved objective')

    def test_final_prompt_filter_and_original_records_unchanged(self):
        snapshot = self.snapshot()
        original = copy.deepcopy(snapshot.payload)
        calls = []
        def factory(**kwargs):
            def chat(**kwargs):
                calls.append(kwargs)
                return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)), model='mock')
            return SimpleNamespace(chat_with_ai=chat)
        # Inject after context sanitation, representing any future appended prompt.
        import portfolio_ai
        real_builder = portfolio_ai.build_ai_request
        def unsafe_builder(*args, **kwargs):
            request, diagnostics = real_builder(*args, **kwargs)
            request['model_prompt'] += '\nLocal commentary: ' + '; '.join(PATHS)
            return request, diagnostics
        with patch('portfolio_ai.build_ai_request', side_effect=unsafe_builder):
            state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', 'mock', 'HD yield 3.5% on 2026-12-01',
                                    snapshot=snapshot, validation=validate_financials(snapshot.inputs, snapshot.payload), client_factory=factory)
        self.assertFalse(state.error_message, state.error_message)
        self.assertEqual(snapshot.payload, original)
        self.assertEqual(len(calls), 1)
        self.assertNotIn('Private Documents', calls[0]['prompt'])
        self.assertNotIn('Portfolio Tracker\\report', calls[0]['prompt'])
        self.assertNotIn('Portfolio Tracker/report', calls[0]['prompt'])
        self.assertIn('HD yield 3.5% on 2026-12-01', calls[0]['prompt'])


class PrivacyPathTests(unittest.TestCase):
    def test_complete_paths_preserve_surrounding_financial_prose(self):
        for path in PATHS:
            with self.subTest(path=path):
                text = f'HD 3.5% 2026-12-01 $1,234; source {path}; retain income growth.'
                self.assertEqual(redact_text(text), 'HD 3.5% 2026-12-01 $1,234; source [private detail removed]; retain income growth.')

    def test_multiple_paths_and_json_escaped_paths(self):
        text = '; '.join(PATHS)
        self.assertEqual(redact_text(text), '; '.join(['[private detail removed]']*5))
        encoded = json.dumps({'commentary': text})
        cleaned = redact_text(encoded)
        self.assertNotIn('Portfolio Tracker', cleaned)
        self.assertNotIn('Private Documents', cleaned)
        self.assertEqual(cleaned.count('[private detail removed]'), 5)

    def test_commentary_and_custom_question_credentials(self):
        secrets = ['person@example.com', 'account number 123456789', '123-45-6789',
                   'api_key=FAKESECRET123', 'Bearer FAKEBEARER123', 'password=FAKEPASSWORD123',
                   'document_id: PRIVATE_DOC_123', '"document_id": "PRIVATE_DOC_456"', '"account_number": "123456789"', '"api_key": "QUOTEDKEY123"', 'password="SECRET WITH SPACES"']
        for text in secrets:
            with self.subTest(text=text):
                self.assertNotIn(text.split()[-1], redact_text(text))
        for secret in ('usersecret', 'passsecret'):
            self.assertNotIn(secret, redact_text('https://usersecret:passsecret@example.invalid/resource'))
        self.assertNotIn('USERSECRET123', redact_text('username=USERSECRET123'))
        text = 'HD MSFT BRK.B 2026-12-01 15% $123,456.78 dividend income'
        self.assertEqual(redact_text(text), text)
        source = {'commentary': '; '.join(PATHS), 'custom_question': 'email person@example.com; HD 15%'}
        before = copy.deepcopy(source)
        cleaned = sanitize_context(source)
        self.assertEqual(source, before)
        self.assertNotIn('person@example.com', json.dumps(cleaned))
        self.assertNotIn('Portfolio Tracker', json.dumps(cleaned))


class ProfileDialogTests(unittest.IsolatedAsyncioTestCase):
    async def test_dialog_edit_cancel_and_save_handlers(self):
        # Execute the actual nested dialog handler with UI elements captured in
        # memory. No browser/server, default database or live provider is used.
        import ast
        import asyncio
        from types import SimpleNamespace
        source = Path('nicegui_app/main.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        handler = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name=='open_investor_profile')
        elements = []
        class Element:
            def __init__(self, kind, *args, **kwargs):
                self.kind, self.args, self.kwargs = kind, args, kwargs
                self.value = kwargs.get('value')
                self.style = ''
                self.closed = False
                elements.append(self)
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def classes(self, style): self.style += style; return self
            def props(self, props): return self
            def open(self): pass
            def close(self): self.closed = True
            def disable(self): pass
            def enable(self): pass
            def set_visibility(self, visible): self.visible = visible
            def set_text(self, text): self.text = text
        class UI:
            def __getattr__(self, name):
                return lambda *args, **kwargs: Element(name, *args, **kwargs)
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/'portfolio.db'
            service = InvestorProfileService(db)
            service.save(PROFILE)
            invalidations = []
            async def critical(name, operation, *args): return operation(*args)
            async def invalidate(*args): invalidations.append(args)
            from contextlib import contextmanager
            ui_double = UI()

            @contextmanager
            def managed_dialog(kind):
                yield ui_double.dialog()
            env = dict(ui=ui_double, coordinator=SimpleNamespace(portfolio_path=db),
                       managed_dialog=managed_dialog, post_save_refresh=contextmanager(lambda: (yield)), register_dialog_listener=lambda dialog, listener: None,
                       critical_io=critical, invalidate_sections=invalidate,
                       ai_context_stale={'value':False}, analysis_ai={'dirty':False},
                       profile_revision={'value':PROFILE}, profile_service=service)
            exec(compile(ast.Module(body=[handler], type_ignores=[]), '<profile dialog>', 'exec'), env)
            env['open_investor_profile']()
            find = lambda kind, label: next(e for e in elements if e.kind==kind and e.args and e.args[0]==label)
            card = next(e for e in elements if e.kind=='card')
            self.assertIn('max-w-xl', card.style)
            self.assertIn('overflow-y-auto', card.style)
            find('textarea', 'Investment objective').value = 'Canceled UI objective'
            find('button', 'Cancel').kwargs['on_click']()
            self.assertEqual(service.load(), PROFILE)
            elements.clear()
            env['open_investor_profile']()
            find('number', 'Investment horizon (years)').value = -1
            await find('button', 'Save').kwargs['on_click']()
            self.assertEqual(service.load(), PROFILE)
            find('number', 'Investment horizon (years)').value = PROFILE['investment_horizon_years']
            find('textarea', 'Investment objective').value = 'Saved UI objective'
            with patch('portfolio_ai.run_ai_analysis') as provider:
                await find('button', 'Save').kwargs['on_click']()
                provider.assert_not_called()
            self.assertEqual(service.load()['primary_goal'], 'Saved UI objective')
            self.assertTrue(env['ai_context_stale']['value'])
            self.assertTrue(invalidations)

    async def test_streamlit_enrichment_uses_saved_profile(self):
        import app
        from investor_profile import contribution_options
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/'portfolio.db'
            InvestorProfileService(db).save(PROFILE)
            with patch.object(app, 'DEFAULT_DB_PATH', db):
                _, context = app._resolve_shared_export_enrichment(__import__('pandas').DataFrame())
            self.assertEqual(context['investor_profile'], PROFILE)
            self.assertEqual(contribution_options(context['investor_profile']),
                             dict(projection_biweekly=321.25, espp_biweekly=87.5, espp_discount=.12))


if __name__ == '__main__':
    unittest.main()
