"""Phase 5B.4D.2: private live-acceptance guard and the offline rehearsal of the real application path.
Disposable rehearsal records only; transport is mocked below the guard; no network, no credits."""
import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import httpx
import portfolio_ai_live_guard as G
import portfolio_ai_segments as P
from portfolio_ai import AIAnalysisState, run_ai_analysis
from tests.enhancement3_fixtures import PROFILE, complete_response
from tests.test_ai5b4d1_controlled import EndToEndPersistence
from tests.test_ai5b4d_segmented import Harness, MODEL, SEG_ENV, segment_payload

SEGMENT_A = 'portfolio_assessment'
ENV_A = {**SEG_ENV, 'ONEMIN_AI_MODEL': MODEL, 'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'A', 'ONEMIN_AI_API_KEY': 'rehearsal-not-a-real-key'}


def request_body(segment_id=SEGMENT_A, **over):
    body = dict(model=MODEL, messages=[{'role': 'user', 'content': 'Synthetic prompt'}], stream=False, store=False, reasoning_effort='low', max_completion_tokens=4500,
                response_format={'type': 'json_schema', 'json_schema': {'name': 'x', 'strict': True, 'schema': {'type': 'object', 'properties': {'segment': {'enum': [segment_id]}}}}})
    body.update(over); return body


HEADERS = {'Authorization': 'Bearer rehearsal-not-a-real-key'}


class GuardUnit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.now = [1_000_000.0]
        self.guard = G.AcceptanceGuard(Path(self.tmp.name) / 'live', clock=lambda: self.now[0]); self.env = {k: ENV_A[k] for k in ('ONEMIN_AI_EXECUTION_STRATEGY', 'ONEMIN_AI_AUTHORIZED_SEGMENTS')}

    def arm(self, **kw):
        args = dict(approval_id='approval-0001', owner_reference='rehearsal'); args.update(kw); return self.guard.arm('A', **args)

    def admit(self, body=None, **kw): return self.guard.admit('POST', kw.pop('url', G.ENDPOINT), kw.pop('headers', HEADERS), body or request_body(), kw.pop('environ', self.env))

    def test_disabled_until_the_owner_arms_and_fails_closed_on_bad_state(self):
        with self.assertRaises(G.GuardError): self.admit()                                         # directory absent
        (Path(self.tmp.name) / 'live' / 'approvals').mkdir(parents=True)
        with self.assertRaises(G.GuardError): self.admit()                                         # no authorization
        self.arm(); path = Path(self.tmp.name) / 'live' / 'approvals' / 'approval-0001.authorization.json'; good = path.read_text()
        for bad in ('{not json', json.dumps({**json.loads(good), 'model': 'gpt-4o'}), json.dumps({**json.loads(good), 'max_completion_tokens': 16000}), ''):
            path.write_text(bad)
            with self.subTest(bad=bad[:20]), self.assertRaises(G.GuardError): self.admit()
        path.write_text(good); self.admit()                                                         # restored record works

    def test_exactly_one_request_per_approval_and_no_retry(self):
        self.arm(); record = self.admit(); self.assertEqual((record['submitted_requests'], record['retries']), (1, 0))
        for _ in range(3):
            with self.assertRaises(G.GuardError): self.admit()
        self.assertEqual(self.guard.state(), dict(armed=False, authorizations=1, consumed=1))

    def test_allowance_belongs_to_the_approval_not_to_a_snapshot_or_session(self):
        self.arm(); self.admit(); other = G.AcceptanceGuard(Path(self.tmp.name) / 'live', clock=lambda: self.now[0])     # restart / another session
        with self.assertRaises(G.GuardError): other.admit('POST', G.ENDPOINT, HEADERS, request_body(messages=[{'role': 'user', 'content': 'A brand new snapshot id-123456'}]), self.env)
        with self.assertRaises(G.GuardError): other.arm('A', approval_id='approval-0001', owner_reference='again')           # an id cannot be re-used
        other.arm('A', approval_id='approval-0002', owner_reference='explicit new owner decision')                          # only a new owner decision re-arms
        with self.assertRaises(G.GuardError): other.arm('A', approval_id='approval-0003', owner_reference='second while one is open')

    def test_concurrent_sessions_admit_exactly_one(self):
        self.arm(); wins = []; losses = []
        def attempt():
            guard = G.AcceptanceGuard(Path(self.tmp.name) / 'live', clock=lambda: self.now[0])
            try: guard.admit('POST', G.ENDPOINT, HEADERS, request_body(), self.env); wins.append(1)
            except G.GuardError: losses.append(1)
        threads = [threading.Thread(target=attempt) for _ in range(12)]; [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual((len(wins), len(losses)), (1, 11))

    def test_unauthorized_requests_are_refused_without_consuming_the_allowance(self):
        self.arm()
        cases = {'model': request_body(model='gpt-6.2-astra'), 'effort': request_body(reasoning_effort='high'), 'no effort': {k: v for k, v in request_body().items() if k != 'reasoning_effort'},
                 'limit high': request_body(max_completion_tokens=4501), 'limit low': request_body(max_completion_tokens=4000), 'limit type': request_body(max_completion_tokens='4500'),
                 'segment B': request_body('individual_investments'), 'segment C': request_body('strategy_recommendations'), 'stream': request_body(stream=True), 'store': request_body(store=True),
                 'extra param': request_body(temperature=0.2), 'tools': request_body(tools=[]), 'non strict': request_body(response_format={'type': 'json_schema', 'json_schema': {'strict': False, 'schema': {'properties': {'segment': {'enum': [SEGMENT_A]}}}}}),
                 'json object': request_body(response_format={'type': 'json_object'}), 'oversized': request_body(messages=[{'role': 'user', 'content': 'x' * 100001}]),
                 'email': request_body(messages=[{'role': 'user', 'content': 'contact someone@example.org'}]), 'path': request_body(messages=[{'role': 'user', 'content': r'C:\Users\x'}]), 'bad messages': request_body(messages='text')}
        for name, body in cases.items():
            with self.subTest(name), self.assertRaises(G.GuardError): self.admit(body)
        for name, kw in {'url': dict(url='https://api.1min.ai/api/features'), 'fallback host': dict(url='https://example.org/openai/v1/chat/completions'), 'models': dict(url='https://api.1min.ai/openai/v1/models'),
                         'no bearer': dict(headers={}), 'strategy': dict(environ={**self.env, 'ONEMIN_AI_EXECUTION_STRATEGY': 'single_request'}),
                         'segments': dict(environ={**self.env, 'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'A,B'}), 'unset segments': dict(environ={'ONEMIN_AI_EXECUTION_STRATEGY': 'segmented_sequential'})}.items():
            with self.subTest(name), self.assertRaises(G.GuardError): self.admit(**kw)
        with self.assertRaises(G.GuardError): self.guard.admit('GET', G.ENDPOINT, HEADERS, request_body(), self.env)
        self.assertEqual(self.guard.state()['consumed'], 0); self.admit()          # still exactly one valid request left

    def test_expiry_and_forbidden_values(self):
        self.arm(ttl_seconds=60); self.now[0] += 61
        with self.assertRaises(G.GuardError): self.admit()
        guard = G.AcceptanceGuard(Path(self.tmp.name) / 'live2', clock=lambda: self.now[0], forbidden_values=('SECRET-IDENT-1',)); guard.arm('A', approval_id='approval-0009', owner_reference='r')
        with self.assertRaises(G.GuardError): guard.admit('POST', G.ENDPOINT, HEADERS, request_body(messages=[{'role': 'user', 'content': 'SECRET-IDENT-1'}]), self.env)

    def test_arming_limits_and_future_continuation_support(self):
        for segment in ('B', 'C'):
            with self.assertRaises(G.GuardError): self.guard.arm(segment, approval_id='approval-b001', owner_reference='r', snapshot_id='snap', max_completion_tokens=8500)
        with self.assertRaises(G.GuardError): self.guard.arm('A', approval_id='approval-a001', owner_reference='r', max_completion_tokens=9000)
        for kw in (dict(approval_id='x'), dict(owner_reference=' '), dict(ttl_seconds=0), dict(ttl_seconds=10**6)):
            with self.assertRaises(G.GuardError): self.arm(**{**dict(), **kw})
        # Future (not enabled now): B-only bound to the ORIGINAL validated snapshot and its own limit.
        with self.assertRaises(G.GuardError): self.guard.arm('B', approval_id='approval-b002', owner_reference='r', permit_future_segments=True, max_completion_tokens=8500)   # snapshot required
        self.guard.arm('B', approval_id='approval-b003', owner_reference='r', permit_future_segments=True, snapshot_id='snap-original', max_completion_tokens=8500)
        body = request_body('individual_investments', max_completion_tokens=8500, messages=[{'role': 'user', 'content': 'snapshot snap-original'}])
        env = {**self.env, 'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'B', 'ONEMIN_AI_CONTINUE_SNAPSHOT': 'snap-original'}
        with self.assertRaises(G.GuardError): self.guard.admit('POST', G.ENDPOINT, HEADERS, request_body('portfolio_assessment', max_completion_tokens=8500), env)      # A is not authorized
        with self.assertRaises(G.GuardError): self.guard.admit('POST', G.ENDPOINT, HEADERS, body, {**env, 'ONEMIN_AI_CONTINUE_SNAPSHOT': 'other'})
        with self.assertRaises(G.GuardError): self.guard.admit('POST', G.ENDPOINT, HEADERS, request_body('individual_investments', max_completion_tokens=8500), env)    # another snapshot
        self.assertEqual(self.guard.admit('POST', G.ENDPOINT, HEADERS, body, env)['segment'], 'B')


class RehearsalHarness(Harness):
    """Real run_ai_analysis -> real OneMinOpenAIClient -> httpx; only the socket-level send is mocked, below the guard."""
    @classmethod
    def setUpClass(cls): cls.build()

    def setUp(self):
        super().setUp(); self.sent = []; self.status = 200; self.live = Path(self.tmp.name) / 'rehearsal-live'
        self.guard = G.AcceptanceGuard(self.live); self.env = {**ENV_A, 'PORTFOLIO_AI_RUNTIME_DIR': self.tmp.name}
        def send(client, request, **kw):
            self.sent.append(json.loads(request.content))
            if self.status != 200: return httpx.Response(self.status, text='<html>Gateway time-out</html>', request=request)
            seg = json.loads(request.content)['response_format']['json_schema']['schema']['properties']['segment']['enum'][0]
            key = next(s['key'] for s in P.SEGMENTS if s['id'] == seg)
            body = {'model': MODEL, 'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': json.dumps(segment_payload(copy.deepcopy(self.full), key, self.snapshot.snapshot_id))}}],
                    'usage': {'prompt_tokens': 1, 'completion_tokens': 2, 'total_tokens': 3}}
            return httpx.Response(200, json=body, request=request)
        self.patches = [patch.object(httpx.Client, 'send', send), patch.dict('os.environ', self.env)]
        [p.start() for p in self.patches]; self.uninstall = G.install(self.guard)
        self.addCleanup(lambda: ([p.stop() for p in self.patches], self.uninstall()))

    def press(self, snapshot=None, state=None, authorized=('A',)):
        snap = snapshot or self.snapshot
        return run_ai_analysis(snap.payload, 'Comprehensive Portfolio Review', MODEL, '', state=state, snapshot=snap, validation=self.validation, enhanced=True, authorized_segments=authorized)


class ActualPathRehearsal(RehearsalHarness, unittest.TestCase):
    def test_missing_authorization_blocks_execution(self):
        state = self.press(); self.assertEqual(self.sent, []); self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)
        self.assertNotEqual(state.context_diagnostics.get('execution_status'), 'controlled_stop')

    def test_one_authorized_request_then_controlled_stop_and_private_checkpoint(self):
        self.guard.arm('A', approval_id='rehearse-0001', owner_reference='rehearsal'); previous = AIAnalysisState(result_markdown='Previous success', integrated_result={'old': True})
        state = self.press(state=previous)
        self.assertEqual(len(self.sent), 1); body = self.sent[0]
        self.assertEqual((body['model'], body['reasoning_effort'], body['max_completion_tokens'], body['store'], body['stream']), (MODEL, 'low', 4500, False, False))
        self.assertTrue(body['response_format']['json_schema']['strict'])
        self.assertEqual(state.context_diagnostics['execution_status'], 'controlled_stop'); self.assertEqual(state.context_diagnostics['stop_type'], 'authorization_stop')
        self.assertEqual(state.context_diagnostics['publication_status'], 'not_published')
        self.assertEqual(previous.result_markdown, 'Previous success'); self.assertEqual(previous.integrated_result, {'old': True})
        self.assertTrue(P.CheckpointStore(Path(self.tmp.name) / 'checkpoints').exists(self.snapshot.snapshot_id, 'A'))
        self.assertTrue((self.live / 'approvals' / 'rehearse-0001.outcome.json').exists())

    def test_second_click_new_snapshot_restart_and_concurrency_cannot_submit_again(self):
        self.guard.arm('A', approval_id='rehearse-0002', owner_reference='rehearsal'); self.press(); self.assertEqual(len(self.sent), 1)
        self.press(); self.assertEqual(len(self.sent), 1)                                            # second click: app ledger refuses
        other_snapshot = copy.deepcopy(self.snapshot); object.__setattr__(other_snapshot, 'snapshot_id', 'snap-new-' + self.snapshot.snapshot_id[:12])
        # a new snapshot gets fresh app-level records, so ONLY the guard stands between it and the provider
        state = self.press(snapshot=other_snapshot); self.assertEqual(len(self.sent), 1, 'new snapshot must not reset the allowance'); self.assertTrue(state.error_message)
        self.uninstall(); self.uninstall = G.install(G.AcceptanceGuard(self.live))                  # restart: new guard object, same disk
        self.press(snapshot=other_snapshot); self.assertEqual(len(self.sent), 1)
        results = []
        def click():
            snap = copy.deepcopy(self.snapshot); object.__setattr__(snap, 'snapshot_id', 'snap-par-' + threading.current_thread().name[-3:] + self.snapshot.snapshot_id[:9])
            results.append(self.press(snapshot=snap))
        threads = [threading.Thread(target=click) for _ in range(4)]; [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(len(self.sent), 1)

    def test_b_and_c_cannot_execute_even_with_the_app_authorized(self):
        self.guard.arm('A', approval_id='rehearse-0003', owner_reference='rehearsal')
        state = self.press(authorized=('A', 'B', 'C'))                      # a misconfigured app asks for everything; only the guard stands in the way
        self.assertEqual(len(self.sent), 1); self.assertEqual(self.sent[0]['response_format']['json_schema']['schema']['properties']['segment']['enum'], [SEGMENT_A])
        self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)       # B was refused at the guard; nothing assembled or published
        self.assertNotEqual(state.context_diagnostics.get('execution_status'), 'controlled_stop')
        with patch.dict('os.environ', {'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'A,B,C'}):
            snap = copy.deepcopy(self.snapshot); object.__setattr__(snap, 'snapshot_id', 'snap-other-' + self.snapshot.snapshot_id[:8]); self.press(snapshot=snap, authorized=('A', 'B', 'C'))
        self.assertEqual(len(self.sent), 1)

    def test_incorrect_model_or_parameters_block_execution(self):
        self.guard.arm('A', approval_id='rehearse-0004', owner_reference='rehearsal')
        for key, value in (('ONEMIN_AI_REASONING_EFFORT', 'high'), ('ONEMIN_AI_MODEL', 'gpt-6.2-astra')):
            with self.subTest(key), patch.dict('os.environ', {key: value}):
                state = self.press() if key != 'ONEMIN_AI_MODEL' else run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', 'gpt-6.2-astra', '', snapshot=self.snapshot,
                                                                                    validation=self.validation, enhanced=True, authorized_segments=('A',))
                self.assertTrue(state.error_message)
        self.assertEqual(self.sent, []); self.assertEqual(self.guard.state()['consumed'], 0)

    def test_http_504_consumes_authorization_without_retry(self):
        self.guard.arm('A', approval_id='rehearse-0005', owner_reference='rehearsal'); self.status = 504; state = self.press()
        self.assertEqual(len(self.sent), 1); self.assertEqual(state.context_diagnostics['provider_failure_category'], 'gateway_timeout')
        self.assertNotEqual(state.context_diagnostics.get('execution_status'), 'controlled_stop'); self.assertFalse(state.integrated_result)
        self.assertEqual(self.guard.state(), dict(armed=False, authorizations=1, consumed=1)); self.status = 200
        self.press(); self.assertEqual(len(self.sent), 1)

    def test_guard_blocks_every_other_provider_request(self):
        for call in (lambda: httpx.get('https://api.1min.ai/openai/v1/models'), lambda: httpx.post('https://api.1min.ai/api/features', json={}),
                     lambda: httpx.post('https://api.1min.ai/openai/v1/chat/completions', json=request_body(), headers=HEADERS)):
            with self.assertRaises(G.GuardError): call()
        from onemin_ai_client import OneMinAIClient
        with self.assertRaises(G.GuardError): OneMinAIClient(api_key='k').chat_with_ai(model=MODEL, prompt='x')
        self.assertEqual(self.sent, [])


class ControlledStopReporting(EndToEndPersistence):
    """Integrated service: an intentional stop is not a failed execution anywhere."""
    def test_controlled_stop_is_not_reported_as_failure_and_publishes_nothing(self):
        import logging
        records = []
        class Capture(logging.Handler):
            def emit(self, record): records.append(record)
        handler = Capture(); logger = logging.getLogger('portfolio_tracker'); logger.addHandler(handler); self.addCleanup(logger.removeHandler, handler)
        level = logger.level; logger.setLevel(logging.DEBUG); self.addCleanup(logger.setLevel, level)
        with closing(sqlite3.connect(self.db)) as conn: before = conn.execute('SELECT COUNT(*) FROM sqlite_master').fetchone()[0]
        state = self.execute('A')
        text = ' '.join(str(getattr(r, 'event', '')) + ' ' + r.getMessage() for r in records).lower()
        self.assertIn('controlled', text); self.assertNotIn('ai_failed', text); self.assertNotIn('ai_request_failed', text); self.assertNotIn('failed', text.replace('not a failure', ''))
        d = state.context_diagnostics
        self.assertEqual((d['execution_status'], d['stop_type'], d['publication_status'], d['persistence_status']), ('controlled_stop', 'authorization_stop', 'not_published', 'not_saved'))
        self.assertNotIn('failure_category', d); self.assertEqual(state.last_stage, 'controlled_stop')
        self.assertEqual(self.service.load().result_markdown, 'Previous successful report'); self.assertFalse(state.integrated_result)
        with closing(sqlite3.connect(self.db)) as conn: self.assertEqual(conn.execute('SELECT COUNT(*) FROM sqlite_master').fetchone()[0], before)
        self.assertIsNone(self.service.load_financial())                                         # no financial publication was appended either

    def test_genuine_failures_still_report_as_failed(self):
        import logging
        records = []
        class Capture(logging.Handler):
            def emit(self, record): records.append(record)
        handler = Capture(); logger = logging.getLogger('portfolio_tracker'); logger.addHandler(handler); self.addCleanup(logger.removeHandler, handler)
        level = logger.level; logger.setLevel(logging.DEBUG); self.addCleanup(logger.setLevel, level)
        with patch.dict('os.environ', {'ONEMIN_AI_API_KEY': ''}): pass
        self.execute('B')                                                                       # no checkpoint: a real refusal, not a stop
        text = ' '.join(r.getMessage() for r in records).lower(); self.assertIn('failed', text); self.assertNotIn('controlled stop', text)
    test_a_then_b_then_c_publishes_exactly_one_assessment_and_partial_runs_publish_nothing = None
    test_changed_portfolio_prevents_continuation_without_any_request = None


class ContinuationNeverRegenerates(RehearsalHarness, unittest.TestCase):
    def test_b_only_and_c_only_against_the_original_snapshot_never_resend_accepted_segments(self):
        self.guard.arm('A', approval_id='rehearse-0010', owner_reference='rehearsal'); self.press(); self.assertEqual(len(self.sent), 1)
        self.uninstall(); live = Path(self.tmp.name) / 'rehearsal-live-b'; guard = G.AcceptanceGuard(live)
        guard.arm('B', approval_id='rehearse-0011', owner_reference='rehearsal', permit_future_segments=True, snapshot_id=self.snapshot.snapshot_id, max_completion_tokens=8500)
        self.uninstall = G.install(guard)
        with patch.dict('os.environ', {'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'B', 'ONEMIN_AI_CONTINUE_SNAPSHOT': self.snapshot.snapshot_id}):
            self.press(authorized=('B',))
        self.assertEqual([s['response_format']['json_schema']['schema']['properties']['segment']['enum'][0] for s in self.sent], [SEGMENT_A, 'individual_investments'])
        self.assertEqual(self.sent[1]['max_completion_tokens'], 8500)


if __name__ == '__main__':
    unittest.main()
