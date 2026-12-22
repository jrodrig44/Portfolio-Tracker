"""Phase 5B.3: a supported alternative model can be evaluated without touching calculations or validation. Offline only."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from onemin_ai_client import OneMinAIClient, OneMinAIUnsupportedModelError, ONEMIN_AI_DEFAULT_MODEL
from portfolio_ai import run_ai_analysis, ai_options, ONEMIN_AI_RECOMMENDED_MODELS
from portfolio_validation import validate_financials
from tests.enhancement3_fixtures import fixture, complete_response

ALTERNATIVES = ('gpt-4.1-mini', 'gemini-2.5-flash', 'claude-haiku-4-5-20251001', 'gpt-4o-mini')


class ModelReadiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.snapshot = fixture(3)
        cls.validation = validate_financials(cls.snapshot.inputs, cls.snapshot.payload)

    def run_with(self, model, content=None, resolved=None):
        calls = []
        def factory(**kw):
            def chat(**k):
                calls.append(k)
                body = content if content is not None else json.dumps(complete_response(self.snapshot))
                return SimpleNamespace(content=body, model=resolved or model, raw_response={}, response_diagnostic={})
            return SimpleNamespace(chat_with_ai=chat)
        state = run_ai_analysis(self.snapshot.payload, 'Comprehensive Portfolio Review', model, '', snapshot=self.snapshot,
                                validation=self.validation, client_factory=factory, enhanced=True)
        return state, calls

    def test_prompt_and_validation_are_model_independent(self):
        prompts, outcomes = {}, {}
        for model in ALTERNATIVES:
            state, calls = self.run_with(model)
            self.assertEqual(len(calls), 1); self.assertEqual(calls[0]['model'], model)
            prompts[model] = calls[0]['prompt']; outcomes[model] = (bool(state.error_message), state.integrated_result.get('model'))
        self.assertEqual(len({p for p in prompts.values()}), 1)  # same contract for every model
        for model, (failed, recorded) in outcomes.items(): self.assertFalse(failed); self.assertEqual(recorded, model)

    def test_resolved_provider_model_is_what_gets_persisted(self):
        state, _ = self.run_with('gpt-4.1-mini', resolved='gpt-4.1-mini-2026')
        self.assertEqual(state.integrated_result['model'], 'gpt-4.1-mini-2026'); self.assertEqual(state.result_model, 'gpt-4.1-mini-2026')
        self.assertEqual(state.integrated_result['provider'], '1min.AI')

    def test_validation_is_identical_for_every_model(self):
        for model in ALTERNATIVES:
            state, calls = self.run_with(model, content='{"schema_version":"2.0"')  # truncated
            self.assertTrue(state.error_message); self.assertFalse(state.integrated_result); self.assertEqual(len(calls), 1)

    def test_unsupported_model_is_one_request_with_no_fallback(self):
        sent = []
        def post(url, headers=None, json=None, timeout=None):
            sent.append(json['model'])
            return httpx.Response(400, json={'error': {'code': 'MODEL_NOT_FOUND', 'message': 'model unavailable'}}, request=httpx.Request('POST', url))
        with patch.object(httpx, 'post', post), self.assertRaises(OneMinAIUnsupportedModelError):
            OneMinAIClient(api_key='k').chat_with_ai(model='not-a-real-model', prompt='p')
        self.assertEqual(sent, ['not-a-real-model'])

    def test_request_payload_carries_only_the_model_identifier_per_model(self):
        for model in ALTERNATIVES:
            captured = {}
            def post(url, headers=None, json=None, timeout=None):
                captured.update(json)
                return httpx.Response(200, json={'aiRecord': {'status': 'SUCCESS', 'uuid': 'u', 'model': model, 'aiRecordDetail': {'resultObject': ['{}']}}}, request=httpx.Request('POST', url))
            with patch.object(httpx, 'post', post): OneMinAIClient(api_key='k').chat_with_ai(model=model, prompt='p')
            self.assertEqual(captured['model'], model); self.assertEqual(set(captured), {'type', 'model', 'promptObject'})

    def test_model_selection_sources_and_no_automatic_switching(self):
        with patch.dict(os.environ, {'ONEMIN_AI_MODEL': 'gpt-4o-mini'}):
            options = ai_options()
            self.assertEqual(options['default_model'], 'gpt-4o-mini'); self.assertEqual(options['models'][0], 'gpt-4o-mini')
        with patch.dict(os.environ, {'ONEMIN_AI_MODEL': ''}):
            self.assertEqual(ai_options()['default_model'], ONEMIN_AI_DEFAULT_MODEL)
        with patch.dict(os.environ, {'ONEMIN_AI_MODEL': 'gpt-5.6-sol'}):
            self.assertIn('gpt-5.6-sol', ai_options()['models'])  # an env-selected identifier is offered without code changes
        for model in ALTERNATIVES[:-1]: self.assertIn(model, ONEMIN_AI_RECOMMENDED_MODELS)

    def test_provider_code_has_no_model_specific_branching(self):
        for name in ('onemin_ai_client.py', 'portfolio_enhanced_ai.py', 'portfolio_ai_response.py'):
            text = open(name, encoding='utf-8').read()
            self.assertNotIn('gpt-4o-mini', text, name)


if __name__ == '__main__':
    unittest.main()
