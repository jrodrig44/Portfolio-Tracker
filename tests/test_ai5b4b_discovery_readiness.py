"""Phase 5B.4B: configuration corrections and no-network guarantees. Offline; provider mocked."""
import ast, unittest
from pathlib import Path
from unittest.mock import patch
import httpx
import ai_model_config as C
from ai_model_config import AIConfigurationError, resolve_config

ENV = {'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict'}
FAMILY = ('gpt-6-astra', 'gpt-6-sol', 'gpt-6.1-sol', 'gpt-6.2-astra', 'gpt-6.2-sol', 'gpt-6.3-astra')


class Readiness(unittest.TestCase):
    def test_documented_gpt6_family_is_eligible_for_strict_schema(self):
        for model in FAMILY:
            with self.subTest(model=model): self.assertTrue(resolve_config(model, ENV).strict_schema)

    def test_account_listed_prefixed_ids_resolve(self):
        self.assertTrue(resolve_config('meta/muse-spark-1.3', ENV).strict_schema)       # id form returned by account discovery
        with self.assertRaises(AIConfigurationError): resolve_config('moonshotai/kimi-k3.1-pro', ENV)   # documented: no json_schema
        self.assertEqual(resolve_config('moonshotai/kimi-k3.1-pro', {'ONEMIN_AI_TRANSPORT': 'openai_compatible'}).structured_output, 'prompt_only')

    def test_gpt_6_2_sol_rejects_documented_unsupported_effort(self):
        with self.assertRaises(AIConfigurationError): resolve_config('gpt-6.2-sol', {**ENV, 'ONEMIN_AI_REASONING_EFFORT': 'none'})
        for effort in ('low', 'medium', 'high'): self.assertEqual(resolve_config('gpt-6.2-sol', {**ENV, 'ONEMIN_AI_REASONING_EFFORT': effort}).reasoning_effort, effort)

    def test_no_model_substitution_or_transport_fallback(self):
        self.assertEqual(resolve_config('gpt-6.2-sol', ENV).model, 'gpt-6.2-sol')
        with self.assertRaises(AIConfigurationError): resolve_config('claude-haiku-4-5-20251001', ENV)   # not documented for the endpoint; never remapped
        self.assertEqual(resolve_config('gpt-6.2-sol', {}).transport, 'unified_chat')

    def test_configuration_import_and_resolution_make_no_network_call(self):
        def blocked(*a, **k): raise AssertionError('network call')
        with patch.object(httpx, 'get', blocked), patch.object(httpx, 'post', blocked), patch.object(httpx.Client, 'request', blocked):
            resolve_config('gpt-6.2-sol', ENV)

    def test_no_startup_discovery_in_application_source(self):
        root = Path(__file__).resolve().parents[1]
        for name in ('ai_model_config.py', 'app.py', 'portfolio_ai.py', 'nicegui_app/services/configuration.py', 'onemin_openai_client.py'):
            text = (root / name).read_text(encoding='utf-8')
            for call in ('httpx.get(', 'requests.get(', 'httpx.Client(', 'urlopen('): self.assertNotIn(call, text, name)
        client = (root / 'onemin_openai_client.py').read_text(encoding='utf-8')
        self.assertEqual(client.count('httpx.post('), 1); self.assertNotIn('httpx.get(', client)

    def test_authorization_header_never_in_errors(self):
        from onemin_openai_client import OneMinOpenAIClient
        with patch.object(httpx, 'post', lambda *a, **k: httpx.Response(401, json={'error': {'message': 'bad Bearer secret-xyz-123456', 'code': 'invalid_api_key'}}, request=httpx.Request('POST', 'https://x'))):
            with self.assertRaises(Exception) as ctx: OneMinOpenAIClient(api_key='secret-xyz-123456').chat_with_ai(model='gpt-6.2-sol', prompt='p')
        self.assertNotIn('secret-xyz-123456', str(ctx.exception)); self.assertNotIn('secret-xyz-123456', repr(getattr(ctx.exception, 'diagnostic', {})))


if __name__ == '__main__':
    unittest.main()
