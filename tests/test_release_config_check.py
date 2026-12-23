import unittest
import release_config_check as R

GOOD = {'ONEMIN_AI_API_KEY': 'not-a-real-key-xyz', 'ONEMIN_AI_MODEL': 'gpt-6.2-sol', 'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict',
        'ONEMIN_AI_EXECUTION_STRATEGY': 'segmented_sequential', 'ONEMIN_AI_REASONING_EFFORT': 'low', 'ONEMIN_AI_MAX_COMPLETION_TOKENS': '8500'}


class ReleaseConfig(unittest.TestCase):
    def test_complete_configuration_passes_and_never_exposes_the_key(self):
        rows = R.evaluate(GOOD); self.assertTrue(all(ok for _, ok, _ in rows), rows)
        self.assertNotIn('not-a-real-key-xyz', repr(rows))

    def test_defaults_missing_key_and_guards_fail(self):
        self.assertFalse(all(ok for _, ok, _ in R.evaluate({})))
        for key, value in (('ONEMIN_AI_MAX_COMPLETION_TOKENS', '9000'), ('ONEMIN_AI_EXECUTION_STRATEGY', 'single_request'), ('ONEMIN_AI_AUTHORIZED_SEGMENTS', 'A')):
            rows = R.evaluate({**GOOD, key: value}); self.assertFalse(all(ok for _, ok, _ in rows), key)


if __name__ == '__main__':
    unittest.main()
