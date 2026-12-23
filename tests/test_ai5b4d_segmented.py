"""Phase 5B.4D: segmented sequential assessment. Offline: mocked provider only; no network, no credits."""
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
import jsonschema
import ai_model_config as C
import portfolio_ai_segments as P
import portfolio_enhanced_schema as S
from ai_model_config import AIConfigurationError, resolve_config
from onemin_ai_client import (OneMinAIGatewayTimeoutError, OneMinAITimeoutError, OneMinAIResponseError, OneMinAIConnectionError,
                              OneMinAIClient)
from onemin_failures import classify_failure
from onemin_openai_client import OneMinOpenAIClient
from portfolio_enhanced_ai import build_bundle, SECTIONS
from portfolio_ai import run_ai_analysis
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture, complete_response

SEG_ENV = {'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict', 'ONEMIN_AI_EXECUTION_STRATEGY': 'segmented_sequential',
           'ONEMIN_AI_REASONING_EFFORT': 'low'}
MODEL = 'gpt-6.2-sol'


def segment_payload(full, key, snapshot_id):
    seg = P.BY_KEY[key]; e = full['enhanced_assessment']
    out = {'segment': seg['id'], 'snapshot_id': snapshot_id, 'sections': {n: e['sections'][n] for n in seg['sections']}}
    for part in seg['parts']: out[part] = e[part]
    out['completion'] = True
    return out


class Harness:
    """Shared fixture and a scripted fake provider."""
    @classmethod
    def build(cls, count=11):
        _, _, cls.snapshot = fixture(count)
        cls.validation = validate_financials(cls.snapshot.inputs, cls.snapshot.payload)
        cls.bundle = build_bundle(cls.snapshot.payload, cls.snapshot.snapshot_id)
        cls.full = complete_response(cls.snapshot, cls.bundle)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.env = {**SEG_ENV, 'PORTFOLIO_AI_RUNTIME_DIR': self.tmp.name}

    def provider(self, overrides=None, errors=None, calls=None):
        calls = calls if calls is not None else []
        overrides = overrides or {}; errors = errors or {}
        def factory(**kw):
            def chat(**k):
                key = next(s['key'] for s in P.SEGMENTS if s['id'] in k['response_format']['json_schema']['schema']['properties']['segment']['enum'])
                calls.append(dict(key=key, **{x: k[x] for x in k if x != 'prompt'}, prompt=k['prompt']))
                if key in errors: raise errors[key]
                body = overrides.get(key, lambda d: d)(segment_payload(copy.deepcopy(self.full), key, self.snapshot.snapshot_id))
                content = body if isinstance(body, str) else json.dumps(body)
                return SimpleNamespace(content=content, model=MODEL, raw_response={}, response_diagnostic={'http_status': 200, 'provider_finish_reason': 'stop',
                    'actual_input_tokens': 1000, 'actual_output_tokens': 500, 'actual_total_tokens': 1500, 'reasoning_tokens': 100})
            return SimpleNamespace(chat_with_ai=chat)
        return factory, calls

    def go(self, factory, **kw):
        stages = []
        with patch.dict('os.environ', self.env):
            state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation,
                                    client_factory=factory, enhanced=True, progress=stages.append, **kw)
        return state, stages


class ConfigAndSchema(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def test_strategy_configuration(self):
        self.assertEqual(resolve_config(MODEL, {}).execution_strategy, 'single_request')
        self.assertEqual(resolve_config(MODEL, SEG_ENV).execution_strategy, 'segmented_sequential')
        for env in ({'ONEMIN_AI_EXECUTION_STRATEGY': 'segmented_sequential'}, {**SEG_ENV, 'ONEMIN_AI_STRUCTURED_OUTPUT': 'prompt_only'},
                    {**SEG_ENV, 'ONEMIN_AI_EXECUTION_STRATEGY': 'parallel'}):
            with self.subTest(env=env), self.assertRaises(AIConfigurationError): resolve_config(MODEL, env)

    def test_every_section_has_exactly_one_owner(self):
        owned = [n for s in P.SEGMENTS for n in s['sections']]
        self.assertEqual(sorted(owned), sorted(SECTIONS)); self.assertEqual(len(owned), len(set(owned)))

    def test_segment_schemas_are_strict_pruned_and_accept_valid_payloads(self):
        full_chars = len(S.serialized(S.response_format(self.bundle, self.snapshot.snapshot_id)))
        for seg in P.SEGMENTS:
            schema = P.segment_json_schema(self.bundle, self.snapshot.snapshot_id, seg['key'])
            self.assertEqual(S.lint_strict_subset(schema), [])
            jsonschema.Draft202012Validator.check_schema(schema)
            self.assertEqual(list(jsonschema.Draft202012Validator(schema).iter_errors(segment_payload(self.full, seg['key'], self.snapshot.snapshot_id))), [])
            self.assertLess(len(S.serialized(P.segment_response_format(self.bundle, self.snapshot.snapshot_id, seg['key']))), full_chars)
            self.assertTrue(set(schema['$defs']) <= set(S.response_json_schema(self.bundle, self.snapshot.snapshot_id)['$defs']))
        a = P.segment_json_schema(self.bundle, self.snapshot.snapshot_id, 'A'); self.assertNotIn('Holding', a['$defs']); self.assertNotIn('Proposal', a['$defs'])
        self.assertIn('Holding', P.segment_json_schema(self.bundle, self.snapshot.snapshot_id, 'B')['$defs'])
        c_defs = P.segment_json_schema(self.bundle, self.snapshot.snapshot_id, 'C')['$defs']
        self.assertTrue(any(name.startswith('PE') for name in c_defs))      # ticker-specific allocation entries (Phase 5B.5)

    def test_schema_rejects_wrong_segment_and_extra_sections(self):
        schema = P.segment_json_schema(self.bundle, self.snapshot.snapshot_id, 'A'); v = jsonschema.Draft202012Validator(schema)
        data = segment_payload(self.full, 'A', self.snapshot.snapshot_id); data['segment'] = 'strategy_recommendations'
        self.assertTrue(list(v.iter_errors(data)))
        data = segment_payload(self.full, 'A', self.snapshot.snapshot_id); data['sections']['stress_testing'] = data['sections']['portfolio_health']
        self.assertTrue(list(v.iter_errors(data)))

    def test_context_slices_do_not_duplicate_other_segments_detail(self):
        from portfolio_ai import build_ai_request
        request, _ = build_ai_request(self.snapshot.payload, 'Comprehensive Portfolio Review', '', enhanced_bundle=self.bundle)
        a, b, c = (P.segment_context(request['context'], k, self.bundle) for k in 'ABC')
        size = lambda x: len(json.dumps(x, default=str))
        full = size(request['context'])
        for part in (a, b, c): self.assertLess(size(part), full)
        self.assertNotIn('comparisons', a['enhanced_context']['tables']); self.assertNotIn('stress', b['enhanced_context']['tables'])
        self.assertIn('stress', c['enhanced_context']['tables']); self.assertIn('holdings', b['enhanced_context']['tables'])


class Execution(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def test_three_sequential_requests_one_snapshot_and_unified_publication(self):
        factory, calls = self.provider()
        state, stages = self.go(factory)
        self.assertFalse(state.error_message, state.error_detail)
        self.assertEqual([c['key'] for c in calls], ['A', 'B', 'C'])
        for call in calls:
            self.assertEqual(call['reasoning_effort'], 'low'); self.assertTrue(call['response_format']['json_schema']['strict'])
            self.assertIn(self.snapshot.snapshot_id, call['prompt'])
            self.assertLessEqual(len(call['prompt']) + len(S.serialized(call['response_format'])), 100_000)
        result = state.integrated_result
        self.assertEqual(result['snapshot_id'], self.snapshot.snapshot_id)
        enhanced = result['structured_result']['enhanced_assessment']
        self.assertEqual(list(enhanced['sections']), list(SECTIONS)); self.assertEqual(enhanced['coverage']['holding_count'], 11)
        self.assertEqual(result['execution']['summary']['provider_requests'], 3); self.assertEqual(result['execution']['summary']['credit_reporting'], 'unavailable')
        self.assertIsNone(result['execution']['summary']['credits_reported_total'])
        self.assertIn('## Execution details', state.result_markdown); self.assertIn('Provider credits: not reported', state.result_markdown)
        self.assertIn('Preparing AI requests', stages); self.assertIn('Validating combined assessment', stages); self.assertLess(stages.index('Preparing AI requests'), stages.index('Analyzing portfolio health and income (1 of 3)'))
        for label in ('Analyzing portfolio health and income (1 of 3)', 'Analyzing individual holdings (2 of 3)', 'Evaluating investment strategy (3 of 3)'): self.assertIn(label, stages)
        self.assertEqual(state.context_diagnostics['provider_ai_requests'], 3)

    def test_segment_prompts_are_smaller_and_prior_findings_are_labelled(self):
        factory, calls = self.provider(); state, _ = self.go(factory)
        single = state.context_diagnostics['single_request_equivalent_chars']
        self.assertTrue(all(len(c['prompt']) < single for c in calls))
        self.assertIn('AI interpretations from earlier requests', calls[2]['prompt']); self.assertNotIn('AI interpretations from earlier requests', calls[0]['prompt']); self.assertNotIn('AI interpretations from earlier requests', calls[1]['prompt'])
        self.assertNotIn('Field type definitions', calls[0]['prompt'])
        a_ctx = calls[0]['prompt']; self.assertNotIn('"linear_snowball"', a_ctx)
        self.assertEqual(calls[2]['max_completion_tokens'], P.completion_allowance('C', 11)); self.assertEqual(calls[1]['max_completion_tokens'], P.completion_allowance('B', 11))

    def test_failure_in_each_segment_stops_later_requests_and_preserves_prior_assessment(self):
        for failing, expected in (('A', ['A']), ('B', ['A', 'B']), ('C', ['A', 'B', 'C'])):
            with self.subTest(failing=failing):
                self.setUp()
                factory, calls = self.provider(errors={failing: OneMinAIGatewayTimeoutError('gateway', {'failure': 'gateway_timeout', 'http_status': 504})})
                state, _ = self.go(factory)
                self.assertEqual([c['key'] for c in calls], expected)
                self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)
                self.assertIn('stopped during', state.error_message); self.assertIn('gateway timed out', state.error_message); self.assertIn('No additional requests were submitted', state.error_message)
                self.assertNotIn('<html', (state.error_message + state.error_detail).lower())
                self.assertEqual(state.context_diagnostics['provider_failure_category'], 'gateway_timeout')
                self.assertEqual(state.context_diagnostics['publication_status'], 'not_published')

    def test_invalid_segment_responses_stop_execution(self):
        cases = {
            'truncated JSON': ('A', lambda d: json.dumps(d)[:-5]),
            'wrong snapshot': ('A', lambda d: {**d, 'snapshot_id': 'other'}),
            'missing section': ('A', lambda d: {**d, 'sections': {k: v for k, v in d['sections'].items() if k != 'portfolio_health'}}),
            'foreign section': ('A', lambda d: {**d, 'sections': {**d['sections'], 'stress_testing': d['sections']['portfolio_health']}}),
            'missing holding': ('B', lambda d: {**d, 'holdings': d['holdings'][:-1]}),
            'duplicate holding': ('B', lambda d: {**d, 'holdings': d['holdings'] + [d['holdings'][0]]}),
            'bad enumeration': ('B', lambda d: {**d, 'holdings': [{**d['holdings'][0], 'action': 'YOLO'}, *d['holdings'][1:]]}),
            'empty allocation': ('C', lambda d: {**d, 'allocations': {**d['allocations'], 'primary': {**d['allocations']['primary'], 'entries': []}}}),
            'bad priority': ('C', lambda d: {**d, 'actions': [{**d['actions'][0], 'priority': 'MEDIUM'}, *d['actions'][1:]]}),
        }
        order = ['A', 'B', 'C']
        for name, (key, mutate) in cases.items():
            with self.subTest(name):
                self.setUp(); factory, calls = self.provider(overrides={key: mutate}); state, _ = self.go(factory)
                self.assertEqual([c['key'] for c in calls], order[:order.index(key) + 1]); self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)

    def test_employer_allocation_is_rejected_locally(self):
        employer = self.bundle['profile']['employer_stock_ticker']
        def bad(d):
            primary = d['allocations']['primary']; entry = dict(primary['entries'][0]); entry['ticker'] = employer
            return {**d, 'allocations': {**d['allocations'], 'primary': {**primary, 'entries': [entry]}}}
        factory, calls = self.provider(overrides={'C': bad}); state, _ = self.go(factory)
        self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)

    def test_no_retry_no_fallback_no_concurrency(self):
        active = []; peak = []
        factory, calls = self.provider()
        inner = factory
        def wrapped(**kw):
            client = inner(**kw); real = client.chat_with_ai
            def chat(**k):
                active.append(1); peak.append(len(active)); time.sleep(0.01)
                try: return real(**k)
                finally: active.pop()
            return SimpleNamespace(chat_with_ai=chat)
        state, _ = self.go(wrapped)
        self.assertEqual(max(peak), 1); self.assertEqual({c['model'] for c in calls}, {MODEL}); self.assertEqual(len(calls), 3)
        for exc in (OneMinAITimeoutError('t', {'failure': 'client_read_timeout'}), OneMinAIResponseError('r')):
            self.setUp(); factory, calls = self.provider(errors={'B': exc}); state, _ = self.go(factory)
            self.assertEqual([c['key'] for c in calls], ['A', 'B'])

    def test_admission_is_durable_and_never_resets(self):
        ledger = P.AdmissionLedger(Path(self.tmp.name) / 'admissions')
        ledger.reserve(execution_id='e1', snapshot_id='s', key='A', model=MODEL, transport='openai_compatible')
        with self.assertRaises(P.AdmissionError): ledger.reserve(execution_id='e2', snapshot_id='s', key='A', model=MODEL, transport='openai_compatible')
        self.assertEqual(P.AdmissionLedger(Path(self.tmp.name) / 'admissions').submitted('s'), ['A'])   # a new process/object sees it
        ledger.reserve(execution_id='e1', snapshot_id='s', key='B', model=MODEL, transport='openai_compatible')
        ledger.reserve(execution_id='e1', snapshot_id='s', key='C', model=MODEL, transport='openai_compatible')
        self.assertEqual(ledger.submitted('s'), ['A', 'B', 'C'])

    def test_same_snapshot_cannot_pay_twice_after_failure(self):
        factory, calls = self.provider(errors={'B': OneMinAIResponseError('x')}); self.go(factory)
        ledger = P.AdmissionLedger(Path(self.tmp.name) / 'admissions'); self.assertEqual(ledger.submitted(self.snapshot.snapshot_id), ['A', 'B'])
        factory2, calls2 = self.provider(); state, _ = self.go(factory2)
        self.assertEqual(calls2, []); self.assertTrue(state.error_message)

    def test_stale_portfolio_stops_before_next_paid_request(self):
        factory, calls = self.provider(); seen = []
        def guard(key):
            seen.append(key)
            if key == 'B': raise ValueError('changed')
        state, _ = self.go(factory, before_request=guard)
        self.assertEqual([c['key'] for c in calls], ['A']); self.assertIn('portfolio changed', state.error_message)

    def test_oversize_segment_rejected_before_any_request(self):
        factory, calls = self.provider()
        with patch.dict(C.REQUEST_LIMIT_CHARS, {'openai_compatible': 20_000}):
            state, _ = self.go(factory)
        self.assertEqual(calls, []); self.assertIn('Nothing was sent', state.error_message); self.assertIn('holdings were not dropped', state.error_message)

    def test_single_request_strategy_is_unchanged(self):
        self.env = {**SEG_ENV, 'ONEMIN_AI_EXECUTION_STRATEGY': 'single_request', 'PORTFOLIO_AI_RUNTIME_DIR': self.tmp.name}
        calls = []
        def factory(**kw):
            def chat(**k): calls.append(k); return SimpleNamespace(content=json.dumps(self.full), model=MODEL, raw_response={}, response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat)
        # The strategy test concerns orchestration, not size: the enumerated strict schema (Phase 5B.5) is larger than the old free-string one.
        with patch.dict(C.REQUEST_LIMIT_CHARS, {C.TRANSPORT_OPENAI: 200_000}): state, _ = self.go(factory)
        self.assertEqual(len(calls), 1); self.assertFalse(state.error_message, state.error_detail); self.assertNotIn('execution', state.integrated_result)

    def test_assembly_equals_single_response_after_final_validation(self):
        factory, _ = self.provider(); state, _ = self.go(factory)
        from portfolio_ai_response import validate_response
        single = validate_response(json.dumps(self.full), self.snapshot.snapshot_id, {r['ticker'] for r in self.bundle['inventory']}, enhanced_bundle=self.bundle, require_enhanced=True)
        def paths(x, prefix=''):
            if isinstance(x, dict):
                for k, v in x.items(): yield from paths(v, prefix + '/' + str(k))
            elif isinstance(x, list):
                for i, v in enumerate(x): yield from paths(v, prefix + '/' + str(i))
            else: yield prefix, x
        left = dict(paths(state.integrated_result['structured_result']['enhanced_assessment'])); right = dict(paths(single['enhanced_assessment']))
        differing = {k for k in set(left) | set(right) if left.get(k) != right.get(k)}
        self.assertTrue(all(k.rsplit('/', 1)[-1] in ('generated_at', 'retrieved_at', 'timestamp', 'calculated_at') or 'at' == k.rsplit('/', 1)[-1][-2:] for k in differing), sorted(differing)[:5])


class CrossChecksAndCheckpoints(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def parts(self):
        return {k: segment_payload(copy.deepcopy(self.full), k, self.snapshot.snapshot_id) for k in 'ABC'}

    def test_cross_check_clean_and_reduce_with_new_contribution_is_blocking(self):
        parts = self.parts(); blocking, findings = P.cross_check(parts, self.bundle, self.snapshot.snapshot_id); self.assertEqual(blocking, [])
        ticker = parts['C']['allocations']['primary']['entries'][0]['ticker']
        for row in parts['B']['holdings']:
            if row['ticker'] == ticker: row['action'] = 'REDUCE'
        blocking, findings = P.cross_check(parts, self.bundle, self.snapshot.snapshot_id)
        self.assertTrue(any('receives new regular contributions' in b and ticker in b for b in blocking))   # never rewritten, only refused

    def test_blocking_inconsistencies(self):
        parts = self.parts(); parts['A']['snapshot_id'] = 'other'
        self.assertTrue(P.cross_check(parts, self.bundle, self.snapshot.snapshot_id)[0])
        parts = self.parts(); parts['B']['holdings'].pop()
        self.assertTrue(P.cross_check(parts, self.bundle, self.snapshot.snapshot_id)[0])
        parts = self.parts(); parts['A']['sections']['stress_testing'] = parts['A']['sections']['portfolio_health']
        self.assertTrue(P.cross_check(parts, self.bundle, self.snapshot.snapshot_id)[0])

    def binding(self, store, **over):
        base = store.binding(snapshot=self.snapshot, provider='1min.AI', model=MODEL, transport='openai_compatible', bundle=self.bundle, key='A')
        return {**base, **over}

    def test_checkpoint_round_trip_and_rejections(self):
        clock = [1000.0]; store = P.CheckpointStore(Path(self.tmp.name) / 'cp', ttl_seconds=100, clock=lambda: clock[0])
        validator = lambda payload: P.validate_segment(json.dumps(payload), 'A', self.bundle, self.snapshot.snapshot_id)
        payload = segment_payload(self.full, 'A', self.snapshot.snapshot_id); binding = self.binding(store)
        store.save(binding, payload)
        self.assertEqual(store.load(binding, validator), payload)
        for field in ('model', 'schema_hash', 'material_fingerprint', 'transport', 'strategy_version', 'contract_version', 'provider'):
            with self.subTest(field=field), self.assertRaises(P.CheckpointRejected): store.load({**binding, field: 'different'}, validator)
        other = {**binding, 'snapshot_id': 'another-snapshot'}
        with self.assertRaises(P.CheckpointRejected): store.load(other, validator)           # different snapshot/portfolio
        clock[0] += 101
        with self.assertRaises(P.CheckpointRejected): store.load(binding, validator)         # expired
        clock[0] = 1000.0
        path = store._path(binding['snapshot_id'], 'A'); record = json.loads(path.read_text()); record['payload']['completion'] = False; path.write_text(json.dumps(record))
        with self.assertRaises(P.CheckpointRejected): store.load(binding, validator)         # tampered -> integrity
        path.write_text('{not json')
        with self.assertRaises(P.CheckpointRejected): store.load(binding, validator)         # corrupt

    def test_checkpoint_reuse_needs_explicit_flag_and_skips_paid_request(self):
        env = {**SEG_ENV, 'PORTFOLIO_AI_RUNTIME_DIR': self.tmp.name}
        factory, calls = self._failing('B')
        with patch.dict('os.environ', env):
            state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory, enhanced=True)
        self.assertEqual([c for c in calls], ['A', 'B']); self.assertTrue(state.error_message)
        store = P.CheckpointStore(Path(self.tmp.name) / 'checkpoints'); self.assertTrue(store.exists(self.snapshot.snapshot_id, 'A')); self.assertFalse(store.exists(self.snapshot.snapshot_id, 'B'))
        # Without the flag nothing resumes (and the admission ledger refuses the already-paid segment).
        factory2, calls2 = self._failing(None)
        with patch.dict('os.environ', env):
            state2 = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory2, enhanced=True)
        self.assertEqual(calls2, []); self.assertTrue(state2.error_message)

    def _failing(self, fail_key):
        calls = []
        def factory(**kw):
            def chat(**k):
                key = next(s['key'] for s in P.SEGMENTS if s['id'] in k['response_format']['json_schema']['schema']['properties']['segment']['enum']); calls.append(key)
                if key == fail_key: raise OneMinAIResponseError('boom')
                return SimpleNamespace(content=json.dumps(segment_payload(self.full, key, self.snapshot.snapshot_id)), model=MODEL, raw_response={}, response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat)
        return factory, calls

    def test_explicit_continuation_reuses_valid_checkpoint_and_pays_only_for_missing_segments(self):
        env = {**SEG_ENV, 'PORTFOLIO_AI_RUNTIME_DIR': self.tmp.name}
        factory, calls = self._failing(None)
        with patch.dict('os.environ', env):   # A is purchased and checkpointed by a controlled A-only run
            first = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory,
                                    enhanced=True, authorized_segments=('A',))
        self.assertEqual(calls, ['A']); self.assertEqual(first.context_diagnostics['stop_type'], 'authorization_stop')
        factory2, calls2 = self._failing(None)
        with patch.dict('os.environ', env):
            state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory2,
                                    enhanced=True, reuse_checkpoints=True)
        self.assertEqual(calls2, ['B', 'C']); self.assertFalse(state.error_message, state.error_detail)
        self.assertTrue(state.integrated_result['execution']['summary']['checkpoint_reuse'])

    def test_invalid_checkpoint_blocks_continuation_with_explanation_and_no_request(self):
        env = {**SEG_ENV, 'PORTFOLIO_AI_RUNTIME_DIR': self.tmp.name}
        store = P.CheckpointStore(Path(self.tmp.name) / 'checkpoints')
        store.save(store.binding(snapshot=self.snapshot, provider='1min.AI', model='other-model', transport='openai_compatible', bundle=self.bundle, key='A'), segment_payload(self.full, 'A', self.snapshot.snapshot_id))
        factory, calls = self._failing(None)
        with patch.dict('os.environ', env):
            state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=self.snapshot, validation=self.validation, client_factory=factory,
                                    enhanced=True, reuse_checkpoints=True)
        self.assertEqual(calls, []); self.assertIn('complete rerun is required', state.error_message)


class Classification(unittest.TestCase):
    def test_gateway_and_timeout_classification_without_bodies(self):
        from onemin_openai_client import _map_error
        for status in (504, 524):
            exc = _map_error(status, {}, 'k', 'rid')
            self.assertIsInstance(exc, OneMinAIGatewayTimeoutError); self.assertEqual(classify_failure(exc), 'gateway_timeout'); self.assertNotIn('<', str(exc))
        self.assertEqual(classify_failure(_map_error(502, {}, 'k', '')), 'provider_error')
        self.assertEqual(classify_failure(_map_error(429, {'error': {'code': 'rate_limit'}}, 'k', '')), 'rate_limit')
        self.assertEqual(classify_failure(_map_error(429, {'error': {'code': 'insufficient_quota'}}, 'k', '')), 'insufficient_credits')
        self.assertEqual(classify_failure(_map_error(401, {}, 'k', '')), 'authentication')
        self.assertEqual(classify_failure(_map_error(400, {'error': {'param': 'response_format', 'message': 'invalid schema'}}, 'k', '')), 'unsupported_schema')
        self.assertEqual(classify_failure(_map_error(400, {'error': {'param': 'reasoning_effort', 'message': 'unsupported value'}}, 'k', '')), 'unsupported_parameter')

    def test_transport_failures(self):
        post = lambda exc: patch.object(httpx, 'post', lambda *a, **k: (_ for _ in ()).throw(exc))
        for exc, expected in ((httpx.ReadTimeout('t'), 'client_read_timeout'), (httpx.ConnectTimeout('t'), 'connection_timeout'), (httpx.ConnectError('getaddrinfo failed'), 'dns_failure'), (httpx.ConnectError('refused'), 'connection_failure')):
            with post(exc), self.assertRaises(Exception) as ctx: OneMinOpenAIClient(api_key='k').chat_with_ai(model=MODEL, prompt='p')
            self.assertEqual(classify_failure(ctx.exception), expected)
        for status in (504, 524):
            with patch.object(httpx, 'post', lambda *a, **k: httpx.Response(status, text='<html>Gateway time-out</html>', request=httpx.Request('POST', 'https://x'))), self.assertRaises(Exception) as ctx:
                OneMinOpenAIClient(api_key='k').chat_with_ai(model=MODEL, prompt='p')
            self.assertEqual(classify_failure(ctx.exception), 'gateway_timeout'); self.assertNotIn('html', str(ctx.exception).lower())

    def test_unified_client_also_classifies_gateway_timeouts(self):
        from onemin_ai_client import _map_http_error
        self.assertIsInstance(_map_http_error(504, {}, 'k'), OneMinAIGatewayTimeoutError)

    def test_response_failures(self):
        mk = lambda failure: OneMinAIResponseError('x', diagnostic={'failure': failure})
        self.assertEqual(classify_failure(mk('truncated')), 'truncated_response'); self.assertEqual(classify_failure(mk('refusal')), 'provider_refusal')
        self.assertEqual(classify_failure(mk('content_filter')), 'moderation_rejection'); self.assertEqual(classify_failure(mk('empty')), 'invalid_response')


if __name__ == '__main__':
    unittest.main()
