"""Phase 5B.4D.1: controlled segment authorization, durable admission, hardened checkpoints and the offline acceptance rehearsal.
Everything is mocked: no network, no credits."""
import copy
import json
import math
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
import ai_model_config as C
import portfolio_ai_acceptance as A
import portfolio_ai_segments as P
from ai_model_config import AIConfigurationError, resolve_config
from onemin_ai_client import OneMinAIGatewayTimeoutError, OneMinAIResponseError, OneMinAITimeoutError
from onemin_openai_client import OneMinOpenAIClient
from portfolio_ai import run_ai_analysis, AIAnalysisState
from portfolio_snapshot import capture_snapshot, freshness
from tests.enhancement3_fixtures import fixture, complete_response, PROFILE
from tests.test_ai5b4d_segmented import Harness, segment_payload, SEG_ENV, MODEL


class Rehearsal(Harness, unittest.TestCase):
    """A/B/C acceptance rehearsal at the run_ai_analysis level. Every call re-reads all state from disk (a restart)."""
    @classmethod
    def setUpClass(cls): cls.build()

    def step(self, authorized, factory=None, **kw):
        factory, calls = (factory, kw.pop('calls', None)) if factory else self.provider()
        with patch.dict('os.environ', self.env):
            state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation,
                                    client_factory=factory, enhanced=True, authorized_segments=authorized, **kw)
        return state

    def one(self, authorized, **provider_kw):
        factory, calls = self.provider(**provider_kw)
        return self.step(authorized, factory, calls=calls), calls

    def test_a_only_submits_exactly_one_request_and_is_an_intentional_stop(self):
        state, calls = self.one(('A',))
        self.assertEqual([c['key'] for c in calls], ['A'])
        self.assertTrue(state.error_message.startswith('Controlled stop (not a failure)')); self.assertEqual(state.error_detail, 'authorization_stop')
        self.assertEqual(state.context_diagnostics['stop_type'], 'authorization_stop'); self.assertEqual(state.context_diagnostics['provider_failure_category'], 'authorization_stop')
        self.assertFalse(state.integrated_result); self.assertEqual(state.result_markdown, '')
        self.assertEqual(P.AdmissionLedger(Path(self.tmp.name) / 'admissions').submitted(self.snapshot.snapshot_id), ['A'])
        self.assertTrue(P.CheckpointStore(Path(self.tmp.name) / 'checkpoints').exists(self.snapshot.snapshot_id, 'A'))

    def test_distinct_from_provider_and_validation_failures(self):
        stop, _ = self.one(('A',))
        provider, _ = self.one(('A',), errors={'A': OneMinAIGatewayTimeoutError('x', {'failure': 'gateway_timeout'})}) if self.reset() else (None, None)
        self.assertEqual(stop.context_diagnostics['provider_failure_category'], 'authorization_stop')
        self.assertEqual(provider.context_diagnostics['provider_failure_category'], 'gateway_timeout')
        self.reset()
        invalid, _ = self.one(('A',), overrides={'A': lambda d: {**d, 'completion': False}})
        self.assertNotEqual(invalid.context_diagnostics['provider_failure_category'], 'authorization_stop'); self.assertNotIn('Controlled stop', invalid.error_message)

    def reset(self):
        self.setUp(); return True

    def test_b_then_c_continuations_never_resubmit_earlier_segments_across_restarts(self):
        a, calls_a = self.one(('A',)); b, calls_b = self.one(('B',)); c, calls_c = self.one(('C',))
        self.assertEqual([x['key'] for x in calls_a], ['A']); self.assertEqual([x['key'] for x in calls_b], ['B']); self.assertEqual([x['key'] for x in calls_c], ['C'])
        self.assertTrue(b.error_message.startswith('Controlled stop')); self.assertFalse(c.error_message, c.error_detail)
        self.assertEqual(c.integrated_result['snapshot_id'], self.snapshot.snapshot_id)
        execution = c.integrated_result['execution']
        self.assertEqual(execution['summary']['provider_requests'], 1); self.assertEqual(execution['summary']['previous_execution']['segments'], ['A', 'B'])
        self.assertEqual({r['segment']: r['cost_scope'] for r in execution['segments']}, {'A': 'previous_execution', 'B': 'previous_execution', 'C': 'current_execution'})
        self.assertEqual(P.AdmissionLedger(Path(self.tmp.name) / 'admissions').submitted(self.snapshot.snapshot_id), ['A', 'B', 'C'])
        self.assertEqual(c.context_diagnostics['provider_ai_requests'], 1)
        self.assertIn('Reused checkpoints from an earlier execution', c.result_markdown)

    def test_full_sequential_when_explicitly_authorized(self):
        state, calls = self.one(('A', 'B', 'C')); self.assertEqual([c['key'] for c in calls], ['A', 'B', 'C']); self.assertFalse(state.error_message)
        self.assertEqual(state.integrated_result['execution']['summary']['provider_requests'], 3)

    def test_normal_workflow_without_a_plan_authorizes_everything(self):
        factory, calls = self.provider(); state, _ = self.go(factory); self.assertEqual(len(calls), 3); self.assertFalse(state.error_message)

    def test_continuation_without_validated_upstream_checkpoint_sends_nothing(self):
        for authorized in (('B',), ('C',)):
            with self.subTest(authorized=authorized):
                self.reset(); state, calls = self.one(authorized)
                self.assertEqual(calls, []); self.assertIn('checkpoint', state.error_message.lower()); self.assertIn('nothing was regenerated', state.error_message)
        self.reset(); self.one(('A',)); state, calls = self.one(('C',))      # A exists, B missing
        self.assertEqual(calls, []); self.assertIn('complete rerun is required', state.error_message)

    def test_a_failure_prevents_b_and_c(self):
        state, calls = self.one(('A',), errors={'A': OneMinAIResponseError('boom')})
        self.assertEqual([c['key'] for c in calls], ['A'])
        state, calls = self.one(('B',)); self.assertEqual(calls, [])
        state, calls = self.one(('A', 'B', 'C')); self.assertEqual(calls, [])         # A's admission is consumed forever for this snapshot

    def test_b_failure_prevents_c(self):
        self.one(('A',)); state, calls = self.one(('B',), errors={'B': OneMinAITimeoutError('t', {'failure': 'client_read_timeout'})})
        self.assertEqual([c['key'] for c in calls], ['B'])
        state, calls = self.one(('C',)); self.assertEqual(calls, []); self.assertIn('checkpoint', state.error_message.lower())

    def test_504_and_524_consume_admission_without_retry(self):
        for status in (504, 524):
            with self.subTest(status=status):
                self.reset(); posts = []
                def post(url, **k): posts.append(url); return httpx.Response(status, text='<html>Gateway time-out</html>', request=httpx.Request('POST', url))
                factory = lambda **kw: OneMinOpenAIClient(api_key='k')
                with patch.object(httpx, 'post', post):
                    state = self.step(('A',), factory)
                self.assertEqual(len(posts), 1); self.assertIn('gateway timed out', state.error_message); self.assertNotIn('html', (state.error_message + state.error_detail).lower())
                self.assertEqual(state.context_diagnostics['provider_failure_category'], 'gateway_timeout')
                ledger = P.AdmissionLedger(Path(self.tmp.name) / 'admissions'); self.assertEqual(ledger.submitted(self.snapshot.snapshot_id), ['A'])
                with patch.object(httpx, 'post', post): again = self.step(('A',), factory)
                self.assertEqual(len(posts), 1, 'a consumed admission is never retried'); self.assertIn('already submitted', again.error_message)

    def test_corrupted_or_expired_checkpoints_prevent_continuation(self):
        self.one(('A',)); path = next((Path(self.tmp.name) / 'checkpoints').glob('*.A.json'))
        good = path.read_text(encoding='utf-8')
        record = json.loads(good); record['payload']['sections']['portfolio_health']['summary'] = 'Edited.'
        path.write_text(json.dumps(record)); state, calls = self.one(('B',)); self.assertEqual(calls, []); self.assertIn('integrity', state.error_message)
        path.write_text('{"truncated":'); self.reset_calls = None
        self.setUp(); self.one(('A',)); path = next((Path(self.tmp.name) / 'checkpoints').glob('*.A.json')); path.write_text('{"truncated":')
        state, calls = self.one(('B',)); self.assertEqual(calls, []); self.assertIn('corrupt', state.error_message)
        self.setUp(); self.one(('A',))
        late = P.CheckpointStore(Path(self.tmp.name) / 'checkpoints', clock=lambda: time.time() + 2 * 24 * 3600)
        factory, calls = self.provider(); state = self.step(('B',), factory, checkpoint_store=late)
        self.assertEqual(calls, []); self.assertIn('expired', state.error_message)

    def test_unauthorized_continuation_is_not_a_failure_of_other_state(self):
        state = AIAnalysisState(result_markdown='Previous success', integrated_result={'old': True})
        factory, calls = self.provider()
        with patch.dict('os.environ', self.env):
            run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', state=state, snapshot=self.snapshot, validation=self.validation,
                            client_factory=factory, enhanced=True, authorized_segments=('A',))
        self.assertEqual(state.result_markdown, 'Previous success'); self.assertEqual(state.integrated_result, {'old': True})

    def test_plan_validation(self):
        for bad in (('D',), ('A', 'Z')):
            with self.assertRaises(A.AcceptancePlanError): A.controlled_plan(authorized=bad)
        with self.assertRaises(A.AcceptancePlanError): A.controlled_plan({'ONEMIN_AI_CONTINUE_SNAPSHOT': 'x'})
        self.assertFalse(A.controlled_plan({}).active); self.assertFalse(A.controlled_plan({'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'ALL'}).active)
        self.assertEqual(A.controlled_plan({'ONEMIN_AI_AUTHORIZED_SEGMENTS': 'b, a'}).authorized, ('A', 'B'))
        self.env = {**self.env, 'ONEMIN_AI_EXECUTION_STRATEGY': 'single_request'}
        state, calls = self.one(('A',)); self.assertEqual(calls, []); self.assertIn('not supported', state.error_message)


class Admission(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def test_concurrent_sessions_only_one_wins(self):
        ledger = P.AdmissionLedger(Path(self.tmp.name) / 'a'); wins = []; losses = []
        def attempt(i):
            other = P.AdmissionLedger(Path(self.tmp.name) / 'a')      # a separate object (another session/process)
            try: other.reserve(execution_id='e%d' % i, snapshot_id='s', key='A', model=MODEL, transport='openai_compatible'); wins.append(i)
            except P.AdmissionError: losses.append(i)
        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(8)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual((len(wins), len(losses)), (1, 7))

    def test_unexpected_termination_leaves_the_admission_consumed(self):
        ledger = P.AdmissionLedger(Path(self.tmp.name) / 'a')
        ledger.reserve(execution_id='e1', snapshot_id='s', key='B', model=MODEL, transport='openai_compatible')       # process dies before any outcome is written
        fresh = P.AdmissionLedger(Path(self.tmp.name) / 'a')
        with self.assertRaises(P.AdmissionError): fresh.reserve(execution_id='e2', snapshot_id='s', key='B', model=MODEL, transport='openai_compatible')
        record = next((Path(self.tmp.name) / 'a').glob('*.B.json')); self.assertEqual(json.loads(record.read_text())['retries'], 0)
        fresh.record_outcome('s', 'B', 'failed', {'category': 'gateway_timeout'}); self.assertTrue(record.exists())        # history is only ever appended to
        with self.assertRaises(P.AdmissionError): fresh.reserve(execution_id='e3', snapshot_id='s', key='B', model=MODEL, transport='openai_compatible')

    def test_a_new_execution_gets_its_own_records_and_history_is_untouched(self):
        ledger = P.AdmissionLedger(Path(self.tmp.name) / 'a')
        ledger.reserve(execution_id='old', snapshot_id='snap-1', key='A', model=MODEL, transport='openai_compatible')
        ledger.reserve(execution_id='new', snapshot_id='snap-2', key='A', model=MODEL, transport='openai_compatible')
        self.assertEqual(ledger.submitted('snap-1'), ['A']); self.assertEqual(ledger.submitted('snap-2'), ['A']); self.assertEqual(len(list((Path(self.tmp.name) / 'a').glob('*.A.json'))), 2)

    def test_double_click_while_running_submits_once(self):
        gate = threading.Event(); release = threading.Event(); calls = []
        def factory(**kw):
            def chat(**k):
                calls.append(1); gate.set(); release.wait(5)
                key = next(s['key'] for s in P.SEGMENTS if s['id'] in k['response_format']['json_schema']['schema']['properties']['segment']['enum'])
                return SimpleNamespace(content=json.dumps(segment_payload(self.full, key, self.snapshot.snapshot_id)), model=MODEL, raw_response={}, response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat)
        results = {}
        def first():
            with patch.dict('os.environ', self.env):
                results['first'] = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory, enhanced=True, authorized_segments=('A',))
        t = threading.Thread(target=first); t.start(); self.assertTrue(gate.wait(5))
        with patch.dict('os.environ', self.env):
            second = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory, enhanced=True, authorized_segments=('A',))
        release.set(); t.join(10)
        self.assertIn('already running', second.error_message); self.assertEqual(len(calls), 1)


class CheckpointHardening(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def setUp(self):
        super().setUp(); self.clock = [10_000.0]
        self.store = P.CheckpointStore(Path(self.tmp.name) / 'cp', ttl_seconds=1000, clock=lambda: self.clock[0])
        self.config = resolve_config(MODEL, SEG_ENV)
        self.payload = segment_payload(self.full, 'A', self.snapshot.snapshot_id)
        self.validator = lambda payload: P.validate_segment(json.dumps(payload), 'A', self.bundle, self.snapshot.snapshot_id)

    def binding(self, **over):
        args = dict(snapshot=self.snapshot, config=self.config, model=MODEL, bundle=self.bundle, key='A', analysis_type='Comprehensive Portfolio Review', custom_question='', allowance=4500, prior_text='')
        args.update(over); return P.execution_binding(self.store, **args)

    def test_binding_covers_every_material_input(self):
        base = self.binding(); self.store.save(base, self.payload, {'actual_input_tokens': 5})
        self.assertEqual(self.store.load(base, self.validator), self.payload)
        self.assertEqual(set(base), {'snapshot_id', 'material_fingerprint', 'provider', 'model', 'transport', 'schema_hash', 'strategy_version', 'contract_version', 'segment',
                                     'evidence_hash', 'profile_hash', 'instructions_hash', 'settings_hash', 'upstream_hash'})
        variants = {
            'model': self.binding(model='gpt-6.2-astra'), 'instructions': self.binding(analysis_type='Different Analysis'), 'question': self.binding(custom_question='another question'),
            'allowance': self.binding(allowance=9000), 'effort': self.binding(config=resolve_config(MODEL, {**SEG_ENV, 'ONEMIN_AI_REASONING_EFFORT': 'high'})),
            'upstream': self.binding(prior_text='different prior'),
        }
        changed_bundle = copy.deepcopy(self.bundle); changed_bundle['profile']['regular_biweekly_contribution'] = 999
        variants['profile'] = self.binding(bundle=changed_bundle)
        evidence_bundle = copy.deepcopy(self.bundle); evidence_bundle['availability']['portfolio_health'] = 'UNAVAILABLE'
        variants['evidence'] = self.binding(bundle=evidence_bundle)
        for name, binding in variants.items():
            with self.subTest(name), self.assertRaises(P.CheckpointRejected): self.store.load(binding, self.validator)

    def test_creation_time_is_part_of_the_integrity_check_and_timestamps_are_validated(self):
        binding = self.binding(); self.store.save(binding, self.payload)
        path = self.store._path(binding['snapshot_id'], 'A'); good = json.loads(path.read_text())
        def write(created):
            record = dict(good); record['created_at'] = created; path.write_text(json.dumps(record))
        for created, text in ((good['created_at'] - 1, 'integrity'), (self.clock[0] + 100_000, 'future'), (-5, 'malformed'), (0, 'malformed'), ('2026-01-01', 'malformed'), (True, 'malformed'), (None, 'malformed')):
            with self.subTest(created=created):
                write(created)
                with self.assertRaises(P.CheckpointRejected) as ctx: self.store.load(binding, self.validator)
                self.assertIn(text, str(ctx.exception))
        path.write_text(path.read_text().replace(json.dumps(good['created_at']), 'NaN', 1))
        with self.assertRaises(P.CheckpointRejected): self.store.load(binding, self.validator)       # non-finite
        path.write_text(path.read_text().replace('NaN', 'Infinity'))
        with self.assertRaises(P.CheckpointRejected): self.store.load(binding, self.validator)
        write(good['created_at']); self.assertEqual(self.store.load(binding, self.validator), self.payload)      # untouched record still loads
        self.clock[0] += 1001
        with self.assertRaises(P.CheckpointRejected) as ctx: self.store.load(binding, self.validator)
        self.assertIn('expired', str(ctx.exception))

    def test_every_reused_checkpoint_is_revalidated(self):
        binding = self.binding(); bad = copy.deepcopy(self.payload); bad['sections']['portfolio_health']['status'] = 'NOT_A_STATUS'
        self.store.save(binding, bad)       # correctly signed but no longer valid content
        with self.assertRaises(P.CheckpointRejected) as ctx: self.store.load(binding, self.validator)
        self.assertIn('no longer passes validation', str(ctx.exception))

    def test_unexpected_binding_fields_are_rejected(self):
        binding = self.binding(); self.store.save(binding, self.payload)
        with self.assertRaises(P.CheckpointRejected): self.store.load({**binding, 'extra': 1}, self.validator)

    def test_dependent_checkpoint_is_bound_to_the_upstream_results_it_used(self):
        parts = {k: segment_payload(self.full, k, self.snapshot.snapshot_id) for k in 'AB'}
        prior = P.prior_block(parts, self.bundle); binding = self.binding(key='C', allowance=7500, prior_text=prior)
        payload_c = segment_payload(self.full, 'C', self.snapshot.snapshot_id); self.store.save(binding, payload_c)
        validator = lambda payload: P.validate_segment(json.dumps(payload), 'C', self.bundle, self.snapshot.snapshot_id)
        self.assertEqual(self.store.load(binding, validator), payload_c)
        parts['B']['holdings'][0]['action'] = 'REDUCE' if parts['B']['holdings'][0]['action'] != 'REDUCE' else 'HOLD'      # a different validated B
        other = self.binding(key='C', allowance=7500, prior_text=P.prior_block(parts, self.bundle))
        with self.assertRaises(P.CheckpointRejected): self.store.load(other, validator)

    def test_usage_is_stored_with_the_checkpoint_for_cost_separation(self):
        binding = self.binding(); self.store.save(binding, self.payload, {'actual_input_tokens': 10, 'provider_credits': None})
        self.assertEqual(self.store.load_record(binding, self.validator)['usage'], {'actual_input_tokens': 10, 'provider_credits': None})


class SnapshotContinuation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.clock = [50_000.0]
        self.store = A.SnapshotStore(Path(self.tmp.name), clock=lambda: self.clock[0])
        self.rows, _, self.snap = fixture(3); self.plan0 = A.controlled_plan(authorized=('A',))
        self.plan1 = A.AcceptancePlan(('B',), self.snap.snapshot_id)

    def current(self, **changes):
        rows = copy.deepcopy(self.rows)
        for key, value in changes.items(): rows[0][key] = value
        return capture_snapshot(rows, self.snap.payload, json.loads(self.snap.configuration_json))

    def test_same_immutable_snapshot_is_restored_across_a_restart(self):
        A.apply_snapshot_policy(self.snap, self.plan0, self.store)
        restarted = A.SnapshotStore(Path(self.tmp.name), clock=lambda: self.clock[0])                    # new process, same disk
        again = A.apply_snapshot_policy(self.current(), self.plan1, restarted)                       # a freshly captured (new id) but unchanged portfolio
        self.assertEqual(again.snapshot_id, self.snap.snapshot_id); self.assertEqual(again.payload_json, self.snap.payload_json)

    def test_market_movement_is_allowed_but_material_change_is_refused(self):
        A.apply_snapshot_policy(self.snap, self.plan0, self.store)
        moved = self.current(current_price=self.rows[0]['current_price'] + 5)
        self.assertEqual(freshness(dict(material_fingerprint=self.snap.material_fingerprint, fingerprint=self.snap.fingerprint), moved), 'market_movement')
        self.assertEqual(A.apply_snapshot_policy(moved, self.plan1, self.store).snapshot_id, self.snap.snapshot_id)
        changed = self.current(shares=self.rows[0]['shares'] + 1)
        with self.assertRaises(A.AcceptancePlanError) as ctx: A.apply_snapshot_policy(changed, self.plan1, self.store)
        self.assertIn('outdated', str(ctx.exception)); self.assertIn('complete new execution', str(ctx.exception))

    def test_missing_corrupt_tampered_future_and_expired_snapshots_are_refused(self):
        with self.assertRaises(A.AcceptancePlanError): A.apply_snapshot_policy(self.current(), self.plan1, self.store)           # none stored
        A.apply_snapshot_policy(self.snap, self.plan0, self.store); path = self.store._path(self.snap.snapshot_id); good = path.read_text()
        record = json.loads(good); record['snapshot']['payload_json'] = record['snapshot']['payload_json'].replace('Fictional', 'Edited', 1); path.write_text(json.dumps(record))
        with self.assertRaises(A.AcceptancePlanError): self.store.load(self.snap.snapshot_id)
        path.write_text('{oops')
        with self.assertRaises(A.AcceptancePlanError): self.store.load(self.snap.snapshot_id)
        record = json.loads(good); record['created_at'] = self.clock[0] + 10**6; record['digest'] = A._digest(record); path.write_text(json.dumps(record))
        with self.assertRaises(A.AcceptancePlanError): self.store.load(self.snap.snapshot_id)
        path.write_text(good); self.assertEqual(self.store.load(self.snap.snapshot_id).snapshot_id, self.snap.snapshot_id)
        self.clock[0] += A.SNAPSHOT_TTL_SECONDS + 1
        with self.assertRaises(A.AcceptancePlanError): self.store.load(self.snap.snapshot_id)

    def test_normal_workflow_never_touches_the_store(self):
        plan = A.controlled_plan({}); self.assertIs(A.apply_snapshot_policy(self.snap, plan, self.store), self.snap)
        self.assertFalse(list(Path(self.tmp.name).glob('*')))


class ProviderResponseAccuracy(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def response(self, key, finish='stop', model=MODEL, content=None, refusal=None, usage=True):
        message = {'role': 'assistant', 'content': content if content is not None else json.dumps(segment_payload(self.full, key, self.snapshot.snapshot_id))}
        if refusal: message['refusal'] = refusal
        body = {'id': 'x', 'model': model, 'choices': [{'index': 0, 'finish_reason': finish, 'message': message}]}
        if usage: body['usage'] = {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30}
        return body

    def run_via_http(self, bodies, authorized=('A', 'B', 'C')):
        posts = []; sequence = list(bodies)
        def post(url, **k):
            posts.append(url); body = sequence.pop(0)
            return httpx.Response(200, json=body, request=httpx.Request('POST', url))
        with patch.object(httpx, 'post', post):
            with patch.dict('os.environ', self.env):
                state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation,
                                        client_factory=lambda **kw: OneMinOpenAIClient(api_key='k'), enhanced=True, authorized_segments=authorized)
        return state, posts

    def test_incomplete_or_blocked_responses_are_never_published(self):
        for name, body, category in (('token limit', self.response('A', finish='length'), 'truncated_response'), ('truncated mid-json', self.response('A', content='{"segment":'), 'invalid_response'),
                                     ('refusal', self.response('A', refusal='I cannot help'), 'provider_refusal'), ('moderation', self.response('A', finish='content_filter'), 'moderation_rejection'),
                                     ('empty', self.response('A', content=''), 'invalid_response')):
            with self.subTest(name):
                self.setUp(); state, posts = self.run_via_http([body])
                self.assertEqual(len(posts), 1); self.assertFalse(state.integrated_result); self.assertEqual(state.result_markdown, '')
                self.assertEqual(state.context_diagnostics['provider_failure_category'], category)

    def test_unexpected_model_is_rejected_but_dated_suffix_is_accepted(self):
        state, posts = self.run_via_http([self.response('A', model='some-other-model')], authorized=('A',))
        self.assertEqual(state.context_diagnostics['provider_failure_category'], 'unexpected_model'); self.assertFalse(P.CheckpointStore(Path(self.tmp.name) / 'checkpoints').exists(self.snapshot.snapshot_id, 'A'))
        self.setUp(); state, posts = self.run_via_http([self.response('A', model=MODEL + '-2026-12-01')], authorized=('A',))
        self.assertEqual(state.context_diagnostics['provider_failure_category'], 'authorization_stop')

    def test_finish_reasons_and_usage_are_never_fabricated(self):
        state, posts = self.run_via_http([self.response(k, usage=False) for k in 'ABC'])
        self.assertFalse(state.error_message, state.error_detail)
        records = {r['segment']: r for r in state.integrated_result['execution']['segments']}
        self.assertEqual({k: v['finish_reason'] for k, v in records.items()}, {'A': 'stop', 'B': 'stop', 'C': 'stop'})       # reported by the provider
        self.assertTrue(all(v['actual_input_tokens'] is None and v['provider_credits'] is None for v in records.values()))
        self.assertIsNone(state.integrated_result['execution']['summary']['credits_reported_total']); self.assertEqual(state.integrated_result['execution']['summary']['credit_reporting'], 'unavailable')

    def test_aggregate_does_not_invent_a_finish_reason(self):
        def outcome(reasons):
            recs = [dict(segment=k, status='accepted', cost_scope='current_execution', finish_reason=r, actual_input_tokens=None) for k, r in zip('ABC', reasons)]
            return P.SegmentedOutcome(content='{}', records=recs, findings=[], summary={})
        self.assertNotIn('provider_finish_reason', P.aggregate_response(outcome([None, None, None]), MODEL).response_diagnostic)
        self.assertNotIn('provider_finish_reason', P.aggregate_response(outcome(['stop', None, 'stop']), MODEL).response_diagnostic)
        self.assertNotIn('provider_finish_reason', P.aggregate_response(outcome(['stop', 'length', 'stop']), MODEL).response_diagnostic)
        agg = P.aggregate_response(outcome(['stop', 'stop', 'stop']), MODEL).response_diagnostic
        self.assertEqual(agg['provider_finish_reason'], 'stop'); self.assertEqual(agg['provider_finish_reasons'], {'A': 'stop', 'B': 'stop', 'C': 'stop'})

    def test_reused_checkpoint_costs_are_not_current_costs(self):
        recs = [dict(segment='A', status='checkpoint_reused', cost_scope='previous_execution', finish_reason='stop', actual_input_tokens=100),
                dict(segment='B', status='accepted', cost_scope='current_execution', finish_reason='stop', actual_input_tokens=7)]
        agg = P.aggregate_response(P.SegmentedOutcome(content='{}', records=recs, findings=[], summary={}), MODEL).response_diagnostic
        self.assertEqual(agg['actual_input_tokens'], 7)


class FinancialConsistency(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def parts(self): return {k: segment_payload(copy.deepcopy(self.full), k, self.snapshot.snapshot_id) for k in 'ABC'}

    def blocked(self, parts, bundle=None):
        return P.cross_check(parts, bundle or self.bundle, self.snapshot.snapshot_id)[0]

    def test_reduce_or_replace_with_new_contribution_is_blocking_end_to_end(self):
        ticker = segment_payload(self.full, 'C', self.snapshot.snapshot_id)['allocations']['primary']['entries'][0]['ticker']
        def reduce(d): return {**d, 'holdings': [{**h, 'action': 'REDUCE'} if h['ticker'] == ticker else h for h in d['holdings']]}
        for action in ('REDUCE', 'CONSIDER_REPLACEMENT'):
            with self.subTest(action=action):
                self.setUp()
                def mutate(d, a=action): return {**d, 'holdings': [{**h, 'action': a} if h['ticker'] == ticker else h for h in d['holdings']]}
                factory, calls = self.provider(overrides={'B': mutate}); state, _ = self.go(factory)
                self.assertEqual([c['key'] for c in calls], ['A', 'B', 'C']); self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)
                self.assertIn('inconsistent', state.error_message); self.assertEqual(state.context_diagnostics['provider_failure_category'], 'cross_segment_failure')

    def test_employer_stock_never_receives_regular_contributions(self):
        employer = self.bundle['profile']['employer_stock_ticker']; parts = self.parts()
        parts['C']['allocations']['primary']['entries'][0]['ticker'] = employer
        self.assertTrue(any('employer stock' in b for b in self.blocked(parts)))
        alternative = copy.deepcopy(parts['C']['allocations']['primary']); parts = self.parts(); parts['C']['allocations']['alternatives'] = [alternative]
        parts['C']['allocations']['alternatives'][0]['entries'][0]['ticker'] = employer
        self.assertTrue(any('employer stock' in b for b in self.blocked(parts)))

    def test_inconsistent_contribution_budgets_are_blocking(self):
        parts = self.parts(); entries = parts['C']['allocations']['primary']['entries']
        parts['C']['allocations']['primary']['mode'] = 'percent'; entries[0]['percent'] = 150.0
        self.assertTrue(any('sum to 100' in b for b in self.blocked(parts)))
        parts = self.parts(); proposal = parts['C']['allocations']['primary']; proposal['mode'] = 'amount'
        for e in proposal['entries']: e.pop('percent', None); e['amount'] = 1.0
        self.assertTrue(any('reconcile' in b for b in self.blocked(parts)))
        parts = self.parts(); parts['C']['allocations']['primary']['entries'].append(copy.deepcopy(parts['C']['allocations']['primary']['entries'][0]))
        self.assertTrue(any('duplicate' in b for b in self.blocked(parts)))

    def test_contradictory_concentration_recommendation(self):
        employer = self.bundle['profile']['employer_stock_ticker']; parts = self.parts()
        for row in parts['B']['holdings']:
            if row['ticker'] == employer: row['action'] = 'ACCUMULATE'
        heavy = copy.deepcopy(self.bundle)
        for row in heavy['inventory']:
            if row['ticker'] == employer: row['allocation_pct'] = 40.0
        self.assertTrue(any('material concentration' in b for b in self.blocked(parts, heavy)))
        blocking, findings = P.cross_check(parts, self.bundle, self.snapshot.snapshot_id)            # small position: explicit finding, not a block
        self.assertEqual([b for b in blocking if 'concentration' in b], []); self.assertTrue(any(f['kind'] == 'employer_accumulate' for f in findings))

    def test_unsupported_numerical_claims_never_reach_assembly(self):
        def digits(d):
            d['sections']['portfolio_health'] = {**d['sections']['portfolio_health'], 'summary': 'Health improved by 42 percent last year.'}; return d
        factory, calls = self.provider(overrides={'A': digits}); state, _ = self.go(factory)
        self.assertEqual([c['key'] for c in calls], ['A']); self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)
        def fake_reference(d):
            d['sections']['portfolio_health'] = {**d['sections']['portfolio_health'], 'numerical_references': [{'evidence_id': 'app:portfolio', 'field': 'made_up_field'}]}; return d
        self.setUp(); factory, calls = self.provider(overrides={'A': fake_reference}); state, _ = self.go(factory)
        self.assertEqual([c['key'] for c in calls], ['A']); self.assertTrue(state.error_message)

    def test_conflicting_recommendations_between_segments_are_recorded_and_never_rewritten(self):
        parts = self.parts(); ticker = 'SYN03'
        for row in parts['B']['holdings']:
            if row['ticker'] == ticker: row['action'] = 'REDUCE'
        parts['C']['research_candidates'] = [{'ticker': ticker, 'reason': 'x', 'evidence_ids': ['x']}]
        before = copy.deepcopy(parts)
        blocking, findings = P.cross_check(parts, self.bundle, self.snapshot.snapshot_id)
        self.assertTrue(any(f['kind'] == 'recommendation_conflict' for f in findings)); self.assertEqual(parts, before)


class EndToEndPersistence(unittest.TestCase):
    """Controlled A -> B -> C through the real integrated workflow with the same stored snapshot across 'restarts'."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.rows, self.metrics, _ = fixture(3)
        self.db = Path(self.tmp.name) / 'portfolio.db'
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('CREATE TABLE holdings (ticker TEXT,shares REAL,current_price REAL,amount_invested REAL,annual_div_per_share REAL)')
            conn.executemany('INSERT INTO holdings VALUES (?,?,?,?,?)', [(r['ticker'], r['shares'], r['current_price'], r['amount_invested'], r['annual_div_per_share']) for r in self.rows])
        from investor_profile import InvestorProfileService
        from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
        InvestorProfileService(self.db).save(PROFILE)
        self.service = AIAnalysisSnapshotService(self.db); self.service.save('Old', 'gpt-4o-mini', 'Previous successful report')
        self.runtime = str(Path(self.tmp.name) / 'rt'); self.calls = []; self.captured = {}

    def count(self):
        return self.service.load().result_markdown

    def execute(self, authorized, continue_id=None):
        from nicegui_app.services.integrated_ai import execute_manual_analysis
        from financial_research import disabled_bundle
        def collect(snapshot, stage): self.captured['snapshot'] = snapshot; return disabled_bundle(snapshot)
        def factory(**kw):
            def chat(**k):
                key = next(s['key'] for s in P.SEGMENTS if s['id'] in k['response_format']['json_schema']['schema']['properties']['segment']['enum']); self.calls.append(key)
                return SimpleNamespace(content=json.dumps(segment_payload(complete_response(self.captured['snapshot']), key, self.captured['snapshot'].snapshot_id)), model=MODEL, raw_response={}, response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat)
        env = {**SEG_ENV, 'PORTFOLIO_AI_RUNTIME_DIR': self.runtime, 'ONEMIN_AI_AUTHORIZED_SEGMENTS': authorized, 'ONEMIN_AI_MODEL': MODEL}
        if continue_id: env['ONEMIN_AI_CONTINUE_SNAPSHOT'] = continue_id
        with patch.dict('os.environ', env):
            return execute_manual_analysis(self.rows, self.metrics, 'Comprehensive Portfolio Review', MODEL, '', service=self.service, client_factory=factory,
                research_collector=SimpleNamespace(enabled=False, collect=collect), portfolio_db_path=self.db, hd_historical_context={}, external_context={}, enhanced=True,
                adjustments=False, state=AIAnalysisState(result_markdown='Previous successful report'))

    def test_a_then_b_then_c_publishes_exactly_one_assessment_and_partial_runs_publish_nothing(self):
        base = self.count()
        a = self.execute('A'); snapshot_id = self.captured['snapshot'].snapshot_id
        self.assertTrue(a.error_message.startswith('Controlled stop')); self.assertEqual(self.count(), 'Previous successful report'); self.assertEqual(self.service.load().result_markdown, 'Previous successful report')
        self.assertEqual(a.result_markdown, 'Previous successful report')                    # previous published assessment intact, partial one invisible
        b = self.execute('B', snapshot_id); self.assertEqual(self.captured['snapshot'].snapshot_id, snapshot_id)
        self.assertTrue(b.error_message.startswith('Controlled stop')); self.assertEqual(self.count(), 'Previous successful report')
        c = self.execute('C', snapshot_id)
        self.assertFalse(c.error_message, c.error_detail); self.assertEqual(self.calls, ['A', 'B', 'C']); self.assertNotEqual(self.count(), 'Previous successful report')
        saved = self.service.load(); self.assertIn('# Enhanced portfolio assessment', saved.result_markdown); self.assertNotIn('Previous successful report', saved.result_markdown)
        self.assertEqual(c.integrated_result['snapshot_id'], snapshot_id)

    def test_changed_portfolio_prevents_continuation_without_any_request(self):
        self.execute('A'); snapshot_id = self.captured['snapshot'].snapshot_id; calls_before = list(self.calls)
        with closing(sqlite3.connect(self.db)) as conn, conn: conn.execute('UPDATE holdings SET shares = shares + 1 WHERE rowid = 1')
        self.rows[0]['shares'] += 1
        state = self.execute('B', snapshot_id)
        self.assertEqual(self.calls, calls_before); self.assertTrue(state.error_message); self.assertEqual(self.service.load().result_markdown, 'Previous successful report')


if __name__ == '__main__':
    unittest.main()
