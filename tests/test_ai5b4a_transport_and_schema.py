"""Phase 5B.4A: central configuration, OpenAI-compatible transport, strict schema, request limits. Offline: all providers mocked."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx
import jsonschema
import ai_model_config as C
import portfolio_enhanced_schema as S
from ai_model_config import AIConfigurationError, resolve_config
from onemin_ai_client import (OneMinAIAuthenticationError, OneMinAIResponseError, OneMinAITimeoutError, OneMinAIClient,
                              OneMinAIPreflightError)
from onemin_openai_client import OneMinOpenAIClient, build_request_body, prompt_to_messages, provider_counted_characters, parse_completion
from portfolio_enhanced_ai import build_bundle
from portfolio_ai import run_ai_analysis
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture, complete_response

STRICT_ENV = {'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict'}


def ok_payload(content='{"a":1}', **extra):
    return {'id': 'cmpl-1', 'model': 'gpt-6.2-sol', 'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': content}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30, 'completion_tokens_details': {'reasoning_tokens': 5}}, **extra}


class ConfigTests(unittest.TestCase):
    def test_defaults_keep_unified_transport(self):
        cfg = resolve_config('gpt-4o-mini', {})
        self.assertEqual((cfg.transport, cfg.structured_output, cfg.model), ('unified_chat', 'prompt_only', 'gpt-4o-mini'))
        self.assertEqual(cfg.request_limit_chars, 120_000)

    def test_model_precedence_and_no_silent_substitution(self):
        self.assertEqual(resolve_config('a-model', {'ONEMIN_AI_MODEL': 'b-model'}).model, 'a-model')
        self.assertEqual(resolve_config(None, {'ONEMIN_AI_MODEL': 'b-model'}).model, 'b-model')
        self.assertIn('unverified', resolve_config(None, {}).model_source)
        with self.assertRaises(AIConfigurationError): resolve_config('bad model!', {})

    def test_compatible_transport_and_candidate_is_marked_unverified(self):
        cfg = resolve_config('gpt-6.2-sol', {**STRICT_ENV, 'ONEMIN_AI_REASONING_EFFORT': 'low', 'ONEMIN_AI_MAX_COMPLETION_TOKENS': '16000'})
        self.assertEqual((cfg.request_limit_chars, cfg.reasoning_effort, cfg.max_completion_tokens), (100_000, 'low', 16000))
        self.assertTrue(cfg.strict_schema); self.assertTrue(any('authenticated discovery' in n for n in cfg.notes))
        self.assertNotIn('key', json.dumps(cfg.public()).lower())

    def test_invalid_combinations_raise_clear_errors(self):
        bad = [({'ONEMIN_AI_TRANSPORT': 'other'}, 'gpt-4o-mini'),
               ({'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict'}, 'gpt-4o-mini'),               # unified chat has no structured output
               ({'ONEMIN_AI_REASONING_EFFORT': 'low'}, 'gpt-4o-mini'),
               ({'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_RESULT_POLL_SECONDS': '5'}, 'gpt-4o-mini'),
               ({'ONEMIN_AI_TRANSPORT': 'openai_compatible'}, 'claude-haiku-4-5-20251001'),           # not documented for the endpoint
               ({**STRICT_ENV}, 'deepseek-chat'),                                                      # no json_schema support
               ({'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_REASONING_EFFORT': 'max'}, 'gpt-6.2-sol'),
               ({'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_MAX_COMPLETION_TOKENS': '99999'}, 'gpt-6.2-sol'),
               ({'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_MAX_COMPLETION_TOKENS': 'x'}, 'gpt-6.2-sol')]
        for env, model in bad:
            with self.subTest(env=env, model=model), self.assertRaises(AIConfigurationError): resolve_config(model, env)

    def test_single_model_list_source(self):
        import portfolio_ai, supplemental_research
        from nicegui_app.services import configuration
        self.assertIs(portfolio_ai.ONEMIN_AI_RECOMMENDED_MODELS, C.RECOMMENDED_MODELS)
        self.assertEqual(tuple(supplemental_research.SUPPORTED_RESEARCH_MODELS), tuple(C.RECOMMENDED_MODELS))


class TransportTests(unittest.TestCase):
    def post_with(self, response, calls):
        def post(url, headers=None, json=None, timeout=None):
            calls.append((url, headers, json))
            if isinstance(response, Exception): raise response
            return response if isinstance(response, httpx.Response) else httpx.Response(200, json=response, request=httpx.Request('POST', url), headers={'x-request-id': 'req-1'})
        return patch.object(httpx, 'post', post)

    def client(self): return OneMinOpenAIClient(api_key='secret-key-123')

    def test_request_construction_and_auth(self):
        calls = []
        rf = {'type': 'json_schema', 'json_schema': {'name': 'x', 'strict': True, 'schema': {'type': 'object'}}}
        with self.post_with(ok_payload(), calls):
            result = self.client().chat_with_ai(model='gpt-6.2-sol', prompt='SYSTEM INSTRUCTIONS:\nbe careful\n\nUSER REQUEST:\ndata', response_format=rf, reasoning_effort='low', max_completion_tokens=9000)
        self.assertEqual(len(calls), 1)
        url, headers, body = calls[0]
        self.assertTrue(url.endswith('/openai/v1/chat/completions')); self.assertEqual(headers['Authorization'], 'Bearer secret-key-123'); self.assertNotIn('API-KEY', headers)
        self.assertEqual([m['role'] for m in body['messages']], ['system', 'user'])
        self.assertIs(body['store'], False); self.assertIs(body['stream'], False)
        for key in ('temperature', 'top_p', 'n', 'max_tokens'): self.assertNotIn(key, body)
        self.assertEqual((body['reasoning_effort'], body['max_completion_tokens'], body['response_format']), ('low', 9000, rf))
        d = result.response_diagnostic
        self.assertEqual((d['actual_input_tokens'], d['actual_output_tokens'], d['actual_total_tokens'], d['reasoning_tokens'], d['provider_finish_reason'], d['provider_request_id']), (10, 20, 30, 5, 'stop', 'req-1'))
        self.assertFalse(any('credit' in k for k in d))   # never fabricated

    def test_optional_parameters_omitted_when_not_set(self):
        body = build_request_body(model='gpt-6.2-sol', prompt='p')
        self.assertEqual(set(body), {'model', 'messages', 'stream', 'store'})

    def test_reasoning_text_is_not_stored(self):
        payload = ok_payload(); payload['choices'][0]['message']['reasoning_content'] = 'HIDDEN CHAIN'
        with self.post_with(payload, []): result = self.client().chat_with_ai(model='gpt-6.2-sol', prompt='p')
        self.assertNotIn('HIDDEN', json.dumps(result.raw_response)); self.assertNotIn('HIDDEN', json.dumps(result.response_diagnostic))

    def failure(self, response, exc):
        calls = []
        with self.post_with(response, calls), self.assertRaises(exc) as ctx: self.client().chat_with_ai(model='gpt-6.2-sol', prompt='p')
        self.assertEqual(len(calls), 1, 'exactly one request, no retry or fallback')
        self.assertNotIn('secret-key-123', str(ctx.exception)); return ctx.exception

    def err(self, status, code):
        return httpx.Response(status, json={'error': {'message': 'm', 'type': 't', 'param': None, 'code': code}}, request=httpx.Request('POST', 'https://x'))

    def test_error_paths_are_single_request(self):
        self.failure(self.err(401, 'invalid_api_key'), OneMinAIAuthenticationError)
        self.failure(self.err(429, 'rate_limit_exceeded'), Exception)
        self.failure(self.err(429, 'insufficient_quota'), Exception)
        self.failure(self.err(500, 'server'), Exception)
        self.failure(httpx.ReadTimeout('t'), OneMinAITimeoutError)

    def test_response_failures(self):
        for patchfn, tag in ((lambda p: p['choices'][0].update(finish_reason='length'), 'truncated'),
                             (lambda p: p['choices'][0]['message'].update(content=''), 'empty'),
                             (lambda p: p['choices'][0]['message'].update(refusal='no'), 'refusal'),
                             (lambda p: p['choices'][0].update(finish_reason='content_filter'), 'content_filter')):
            payload = ok_payload(); patchfn(payload)
            exc = self.failure(payload, OneMinAIResponseError)
            self.assertEqual(exc.diagnostic.get('failure'), tag)
        self.assertEqual(self.failure(ok_payload() | {'choices': []}, OneMinAIResponseError).diagnostic['http_status'], 200)

    def test_web_search_and_missing_key_rejected_without_request(self):
        calls = []
        with self.post_with(ok_payload(), calls):
            with self.assertRaises(Exception): self.client().chat_with_ai(model='m', prompt='p', web_search=True)
            with self.assertRaises(Exception): OneMinOpenAIClient(api_key='').chat_with_ai(model='m', prompt='p')
        self.assertEqual(calls, [])

    def test_prompt_split_and_character_count(self):
        self.assertEqual(prompt_to_messages('SYSTEM INSTRUCTIONS:\na\n\nUSER REQUEST:\nb'), [{'role': 'system', 'content': 'a'}, {'role': 'user', 'content': 'b'}])
        rf = {'k': 'é' * 10}
        body = build_request_body(model='m', prompt='SYSTEM INSTRUCTIONS:\naa\n\nUSER REQUEST:\nbb', response_format=rf)
        self.assertEqual(provider_counted_characters(body), 4 + len(json.dumps(rf, ensure_ascii=False, separators=(',', ':'))))


class SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.snapshot = fixture(11)
        cls.bundle = build_bundle(cls.snapshot.payload, cls.snapshot.snapshot_id)
        cls.schema = S.response_json_schema(cls.bundle, cls.snapshot.snapshot_id)
        cls.validator = jsonschema.Draft202012Validator(cls.schema)

    def setUp(self): self.data = complete_response(self.snapshot, self.bundle)

    def errors(self, data): return list(self.validator.iter_errors(data))

    def test_strict_subset_only(self):
        self.assertEqual(S.lint_strict_subset(self.schema), [])
        def keys(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k not in ('properties', '$defs', 'enum', 'required'): yield k
                    if k in ('properties', '$defs'):
                        for sub in v.values(): yield from keys(sub)
                    elif k not in ('enum', 'required'): yield from keys(v)
            elif isinstance(node, list):
                for sub in node: yield from keys(sub)
        self.assertLessEqual(set(keys(self.schema)), set(S.ALLOWED_KEYWORDS))
        for banned in ('pattern', 'minItems', 'maxItems', 'minimum', 'format', 'default', 'oneOf', 'allOf', 'not'): self.assertNotIn('"%s"' % banned, json.dumps(self.schema))

    def test_valid_response_conforms_and_response_format_shape(self):
        self.assertEqual(self.errors(self.data), [])
        rf = S.response_format(self.bundle, self.snapshot.snapshot_id)
        self.assertEqual((rf['type'], rf['json_schema']['strict'], rf['json_schema']['name']), ('json_schema', True, 'portfolio_assessment'))

    def test_constants_flow_into_schema(self):
        import portfolio_enhanced_ai as E
        text = json.dumps(self.schema)
        for group in (E.SECTIONS, E.ACTIONS, E.allowed_action_priorities(self.bundle), E.GROUPS, E.METHODOLOGIES):
            for value in group: self.assertIn('"%s"' % value, text)
        # Phase 5B.5: values the validator restricts deterministically (availability, confidence ceiling, budget state) appear only as the allowed subset.
        for name in E.SECTIONS:
            for value in E.allowed_section_statuses(self.bundle, name): self.assertIn('"%s"' % value, text)
        for value in E.allowed_allocation_statuses(self.bundle): self.assertIn('"%s"' % value, text)
        for row in self.bundle['inventory']:
            for value in E.allowed_holding_confidence(self.bundle, row['ticker']): self.assertIn('"%s"' % value, text)
        self.assertIn('"percent"', text)     # the only mode offered; the local validator still accepts dollars mode
        sections = self.schema['properties']['enhanced_assessment']['properties']['sections']
        self.assertEqual(set(sections['required']), set(E.SECTIONS))

    def test_schema_rejects_structural_defects(self):
        def mutate(fn):
            data = copy.deepcopy(self.data); fn(data['enhanced_assessment']); return self.errors(data)
        self.assertTrue(mutate(lambda a: a['sections'].pop('stress_testing')))
        self.assertTrue(mutate(lambda a: a['sections']['stress_testing'].update(status='MAYBE')))
        self.assertTrue(mutate(lambda a: a['holdings'][0].update(action='YOLO')))
        self.assertTrue(mutate(lambda a: a['holdings'][0].update(confidence='CERTAIN')))
        self.assertTrue(mutate(lambda a: a['holdings'][0].update(strengths='a string, not a list')))
        self.assertTrue(mutate(lambda a: a.update(completion=False)))
        self.assertTrue(mutate(lambda a: a.update(extra_field=1)))
        self.assertTrue(mutate(lambda a: a['sections']['stress_testing'].update(numerical_references=['app:x'])))

    def test_schema_is_not_financial_correctness(self):
        """Schema-valid output can still fail local validation (missing/duplicate holding); local validation stays authoritative."""
        from portfolio_ai_response import validate_response
        for mutate in (lambda a: a['holdings'].pop(), lambda a: a['holdings'].append(copy.deepcopy(a['holdings'][0]))):
            data = copy.deepcopy(self.data); mutate(data['enhanced_assessment'])
            self.assertEqual(self.errors(data), [])
            with self.assertRaises((ValueError, TypeError, KeyError)):
                validate_response(json.dumps(data), self.snapshot.snapshot_id, {r['ticker'] for r in self.bundle['inventory']}, enhanced_bundle=self.bundle, require_enhanced=True)

    def test_employer_ticker_excluded_from_allocation_schema(self):
        from portfolio_enhanced_ai import allocation_context
        ctx = allocation_context(self.bundle)
        offered = {node['properties']['ticker']['enum'][0] for name, node in self.schema['$defs'].items() if name.startswith(('PE', 'AE'))}
        for ticker, _ in ctx['excluded']: self.assertNotIn(ticker, offered)
        self.assertEqual(offered, set(ctx['eligible_tickers']))
        with open(S.__file__, encoding='utf-8') as handle: src = handle.read()  # no hardcoded owner values in the generator
        for forbidden in ('280', '"HD"', "'HD'"): self.assertNotIn(forbidden, src)

    def test_schema_size_is_bounded(self):
        # Phase 5B.5: evidence identifiers are enumerated (no unrestricted strings) and holdings/entries are ticker-specific, so the
        # schema grows with the registry and linearly with holdings; request-size preflight still rejects an oversized request locally.
        self.assertLess(len(S.serialized(S.response_format(self.bundle, self.snapshot.snapshot_id))), 45_000)
        _, _, big = fixture(100)
        bundle = build_bundle(big.payload, big.snapshot_id)
        self.assertLess(len(S.serialized(S.response_format(bundle, big.snapshot_id))) / 100, 3_500)       # per-holding growth stays bounded
        self.assertEqual(list(jsonschema.Draft202012Validator(S.response_json_schema(bundle, big.snapshot_id)).iter_errors(complete_response(big, bundle))), [])


class PipelineBase:
    @classmethod
    def setUpClass(cls):
        _, _, cls.snapshot = fixture(3)
        cls.validation = validate_financials(cls.snapshot.inputs, cls.snapshot.payload)

    def run_ai(self, env, model='gpt-6.2-sol', content=None, exc=None, factory_cls=None):
        calls = []
        def factory(**kw):
            def chat(**k):
                calls.append(k)
                if exc: raise exc
                body = content if content is not None else json.dumps(complete_response(self.snapshot))
                return SimpleNamespace(content=body, model=model, raw_response={}, response_diagnostic={'actual_input_tokens': 11, 'actual_output_tokens': 22, 'actual_total_tokens': 33, 'reasoning_tokens': 4, 'provider_finish_reason': 'stop'})
            return SimpleNamespace(chat_with_ai=chat)
        with patch.dict('os.environ', env, clear=False):
            state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', model, '', snapshot=self.snapshot, validation=self.validation,
                                    client_factory=factory_cls or factory, enhanced=True)
        return state, calls


class PipelineTests(PipelineBase, unittest.TestCase):
    def test_strict_mode_sends_schema_once_and_accepts_valid_response(self):
        state, calls = self.run_ai({**STRICT_ENV, 'ONEMIN_AI_REASONING_EFFORT': 'low', 'ONEMIN_AI_MAX_COMPLETION_TOKENS': '16000'})
        self.assertEqual(len(calls), 1); self.assertFalse(state.error_message, state.error_message)
        call = calls[0]
        self.assertEqual((call['response_format']['json_schema']['strict'], call['reasoning_effort'], call['max_completion_tokens']), (True, 'low', 16000))
        self.assertNotIn('Field type definitions', call['prompt'])
        d = state.diagnostics if hasattr(state, 'diagnostics') else {}
        self.assertEqual(state.integrated_result['model'], 'gpt-6.2-sol')

    def test_unified_mode_unchanged_no_extra_parameters(self):
        env = {k: '' for k in ('ONEMIN_AI_TRANSPORT', 'ONEMIN_AI_STRUCTURED_OUTPUT', 'ONEMIN_AI_REASONING_EFFORT', 'ONEMIN_AI_MAX_COMPLETION_TOKENS')}
        state, calls = self.run_ai(env, model='gpt-4o-mini')
        self.assertEqual(set(calls[0]), {'model', 'prompt'}); self.assertFalse(state.error_message)

    def test_default_factory_selects_openai_client_only_for_that_transport(self):
        seen = []
        class Spy(OneMinOpenAIClient):
            def chat_with_ai(self, **k): seen.append(('openai', k)); raise OneMinAIResponseError('stop')
        with patch('onemin_openai_client.OneMinOpenAIClient', Spy), patch.dict('os.environ', STRICT_ENV):
            run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', 'gpt-6.2-sol', '', snapshot=self.snapshot, validation=self.validation, enhanced=True)
        self.assertEqual(len(seen), 1)

    def test_schema_valid_but_invalid_financial_content_is_rejected_locally(self):
        data = complete_response(self.snapshot); data['enhanced_assessment']['holdings'].pop()
        state, calls = self.run_ai(STRICT_ENV, content=json.dumps(data))
        self.assertEqual(len(calls), 1); self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)

    def test_malformed_json_is_not_repaired(self):
        state, calls = self.run_ai(STRICT_ENV, content='{"schema_version":"2.0"')
        self.assertEqual(len(calls), 1); self.assertTrue(state.error_message); self.assertFalse(state.integrated_result)

    def test_transport_errors_do_not_retry_or_fall_back(self):
        for exc in (OneMinAITimeoutError('t'), OneMinAIAuthenticationError('a'), OneMinAIResponseError('r')):
            state, calls = self.run_ai(STRICT_ENV, exc=exc)
            self.assertEqual(len(calls), 1); self.assertTrue(state.error_message)

    def test_config_error_stops_before_any_request(self):
        state, calls = self.run_ai({'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict'}, model='claude-haiku-4-5-20251001')
        self.assertEqual(calls, []); self.assertTrue(state.error_message)
        state, calls = self.run_ai({'ONEMIN_AI_TRANSPORT': 'bogus'})
        self.assertEqual(calls, []); self.assertTrue(state.error_message)


class RequestLimitTests(PipelineBase, unittest.TestCase):
    def with_limit(self, limit, env=STRICT_ENV):
        with patch.dict(C.REQUEST_LIMIT_CHARS, {'openai_compatible': limit}): return self.run_ai(env)

    def measure(self):
        state, calls = self.run_ai(STRICT_ENV)
        return len(calls[0]['prompt']) + len(S.serialized(calls[0]['response_format']))

    def test_boundary_and_oversize_reject_before_transport(self):
        counted = self.measure()
        state, calls = self.with_limit(counted)
        self.assertEqual(len(calls), 1, 'exactly at the limit is accepted')
        state, calls = self.with_limit(counted - 1)
        self.assertEqual(calls, []); self.assertTrue(state.error_message)

    def test_oversize_message_names_components(self):
        counted = self.measure()
        with patch.dict(C.REQUEST_LIMIT_CHARS, {'openai_compatible': counted - 1}):
            state, calls = self.run_ai(STRICT_ENV)
        self.assertEqual(calls, [])
        for text in ('openai_compatible', 'no request sent', 'nothing dropped or split', 'schema_chars='): self.assertIn(text, state.error_detail)
        # direct capacity report
        from portfolio_ai import _capacity_report
        cfg = resolve_config('gpt-6.2-sol', STRICT_ENV)
        report = _capacity_report({'schema_chars': 500, 'analysis_evidence_chars': 9000, 'enhanced_contract_chars': 4000}, 'x' * 20000, cfg)
        self.assertEqual(report['provider_counted_chars'], 20500); self.assertEqual(report['largest_components'][0][0], 'analysis_evidence_chars')
        self.assertEqual(report['remaining_chars'], 100_000 - 20500)

    def test_unicode_counts_characters_and_reports_bytes(self):
        from portfolio_ai import _capacity_report
        cfg = resolve_config('gpt-6.2-sol', STRICT_ENV)
        report = _capacity_report({}, '€' * 1000, cfg)
        self.assertEqual((report['prompt_chars'], report['prompt_utf8_bytes']), (1000, 3000))

    def test_unified_limit_stays_120k(self):
        self.assertEqual(C.REQUEST_LIMIT_CHARS['unified_chat'], 120_000); self.assertEqual(C.REQUEST_LIMIT_CHARS['openai_compatible'], 100_000)


class PollingTests(unittest.TestCase):
    def test_processing_result_is_polled_not_resubmitted(self):
        posts, gets = [], []
        processing = {'aiRecord': {'uuid': 'abc-123', 'status': 'PROCESSING', 'aiRecordDetail': {'resultObject': []}}}
        done = {'aiRecord': {'uuid': 'abc-123', 'status': 'SUCCESS', 'model': 'gpt-4o-mini', 'aiRecordDetail': {'resultObject': ['hello']}}}
        def post(url, headers=None, json=None, timeout=None): posts.append(url); return httpx.Response(200, json=processing, request=httpx.Request('POST', url))
        def get(url, headers=None, timeout=None):
            gets.append(url); return httpx.Response(200, json=processing if len(gets) < 2 else done, request=httpx.Request('GET', url))
        with patch.object(httpx, 'post', post), patch.object(httpx, 'get', get), patch('time.sleep'):
            client = OneMinAIClient(api_key='k', result_poll_seconds=30)
            try: client.chat_with_ai(model='gpt-4o-mini', prompt='p')
            except Exception: pass
        self.assertEqual(len(posts), 1); self.assertGreaterEqual(len(gets), 1); self.assertTrue(all('/api/results/abc-123' in g for g in gets))

    def test_polling_disabled_by_default_raises_with_billing_notice(self):
        processing = {'aiRecord': {'uuid': 'abc-123', 'status': 'PROCESSING', 'aiRecordDetail': {'resultObject': []}}}
        calls = []
        with patch.object(httpx, 'post', lambda url, **k: httpx.Response(200, json=processing, request=httpx.Request('POST', url))), \
             patch.object(httpx, 'get', lambda *a, **k: calls.append(a)):
            with self.assertRaises(OneMinAIResponseError) as ctx: OneMinAIClient(api_key='k').chat_with_ai(model='gpt-4o-mini', prompt='p')
        self.assertEqual(calls, []); self.assertIn('not resubmitted', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
