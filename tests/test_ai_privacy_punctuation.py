"""Offline regressions for punctuation at the end of sensitive file paths."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from portfolio_ai import run_ai_analysis
from portfolio_ai_enrichment import redact_text
from portfolio_ai_response import response_template
from portfolio_validation import validate_financials
from tests import test_ai_phase1_enrichment as phase1

REMOVED = '[private detail removed]'
PATHS = (
    r'C:\Private Documents\Statement.pdf',
    r'C:\Program Files\Portfolio Tracker\settings.json',
    r'\\NAS\Private Documents\Investment Statements\statement.pdf',
    '/home/example/Private Documents/Portfolio Tracker/report.json',
    'file:///C:/Users/Example/My Documents/Portfolio Tracker/report.pdf',
)


class PathPunctuationTests(unittest.TestCase):
    def test_confirmed_sentence_period_defect(self):
        self.assertEqual(redact_text(r'Read C:\Private Documents\Statement.pdf. HD is 40%.'),
                         f'Read {REMOVED}. HD is 40%.')

    def test_all_path_formats_and_punctuation_preserve_surrounding_text(self):
        for path in PATHS:
            for suffix in ('.', ',', '(', ')', '?', '!', '"', "'", '\u2019', '\u201d', '...', ').', '?!'):
                with self.subTest(path=path, suffix=suffix):
                    text = f'Read {path}{suffix} HD is 40%; MSFT yields 3.5% on 2026-12-01.'
                    expected = f'Read {REMOVED}{suffix} HD is 40%; MSFT yields 3.5% on 2026-12-01.'
                    self.assertEqual(redact_text(text), expected)

    def test_wrapped_paths_preserve_parentheses_and_quotes(self):
        for path in PATHS:
            for opening, closing in (('(', ')'), ('"', '"'), ("'", "'"), ('\u201c', '\u201d')):
                with self.subTest(path=path, opening=opening):
                    self.assertEqual(redact_text(f'Read {opening}{path}{closing}. Keep HD.'),
                                     f'Read {opening}{REMOVED}{closing}. Keep HD.')

    def test_multiple_paths_in_one_sentence(self):
        text = (f'Read {PATHS[0]}, compare ({PATHS[2]}) and {PATHS[3]}; '
                f'check "{PATHS[4]}"! HD is 40%.')
        expected = (f'Read {REMOVED}, compare ({REMOVED}) and {REMOVED}; '
                    f'check "{REMOVED}"! HD is 40%.')
        self.assertEqual(redact_text(text), expected)
        self.assertEqual(redact_text(f'{PATHS[0]}. Then {PATHS[1]}? Keep $1,234.56.'),
                         f'{REMOVED}. Then {REMOVED}? Keep $1,234.56.')

    def test_multi_part_extensions_and_embedded_filename_periods(self):
        for path in PATHS:
            for name in ('Statement.tar.gz', 'Statement.final.v2.pdf'):
                candidate = path.rsplit('\\', 1)[0]+'\\'+name if '\\' in path else path.rsplit('/', 1)[0]+'/'+name
                with self.subTest(path=candidate):
                    self.assertEqual(redact_text(f'Read {candidate}. HD is 40%.'),
                                     f'Read {REMOVED}. HD is 40%.')

    def test_financial_values_tickers_and_ordinary_prose_unchanged(self):
        text = ('HD is 40%. BRK.B and MSFT: $1,234.56, 3.5% (2026-12-01). '
                'Read the Statement.pdf. Increase income? Keep the current allocation! '
                '"Dividend growth", earnings per share $2.10; ratio 3/4.')
        self.assertEqual(redact_text(text), text)
        for path in PATHS:
            # JSON escapes Windows separators and quotation marks. The final
            # prompt filter must still remove the complete private filename.
            encoded = json.dumps({'commentary': f'Read {path}. HD is 40%.'})
            self.assertEqual(redact_text(encoded),
                             json.dumps({'commentary': f'Read {REMOVED}. HD is 40%.'}))


class OutboundPathPunctuationTests(unittest.TestCase):
    setUp = phase1.Phase1ContextTests.setUp
    snapshot = phase1.Phase1ContextTests.snapshot

    def test_final_outbound_prompt_redacts_punctuation_paths_without_mutation(self):
        snapshot = self.snapshot()
        original = copy.deepcopy(snapshot.payload)
        text = ' '.join(f'Read {path}{suffix} HD is 40%.' for path in PATHS
                        for suffix in ('.', ',', ')', '?', '!', '"', "'"))
        expected = ' '.join(f'Read {REMOVED}{suffix} HD is 40%.' for path in PATHS
                            for suffix in ('.', ',', ')', '?', '!', '"', "'"))
        calls = []
        def factory(**kwargs):
            def chat(**kwargs):
                calls.append(kwargs)
                return SimpleNamespace(content=json.dumps(response_template(snapshot.snapshot_id)), model='mock')
            return SimpleNamespace(chat_with_ai=chat)
        # Append after normal context filtering to verify the final transport
        # boundary independently of the earlier field-level sanitation.
        import portfolio_ai
        builder = portfolio_ai.build_ai_request
        def append_paths(*args, **kwargs):
            request, diagnostics = builder(*args, **kwargs)
            request['model_prompt'] += '\nPunctuation regression: '+text
            return request, diagnostics
        with patch('portfolio_ai.build_ai_request', side_effect=append_paths):
            state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', 'mock', '',
                                    snapshot=snapshot, validation=validate_financials(snapshot.inputs, snapshot.payload),
                                    client_factory=factory)
        self.assertFalse(state.error_message, state.error_message)
        self.assertEqual(len(calls), 1)
        self.assertIn('Punctuation regression: '+expected, calls[0]['prompt'])
        self.assertNotIn('Private Documents', calls[0]['prompt'])
        self.assertNotIn('Statement.pdf', calls[0]['prompt'])
        self.assertEqual(snapshot.payload, original)


if __name__ == '__main__':
    unittest.main()
