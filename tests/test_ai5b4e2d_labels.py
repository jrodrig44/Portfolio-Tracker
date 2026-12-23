"""Phase 5B.4E.2: the per-holding column is a contribution, not the portfolio yield; internal names and portfolio-level labels are unchanged."""
import unittest
from nicegui_app.services.formatting import human_label, format_field_value
import portfolio_ai_presentation as presentation


class YieldLabels(unittest.TestCase):
    def test_row_level_column_is_labelled_as_a_contribution(self):
        self.assertEqual(human_label('portfolio_yield_pct'), 'Portfolio Yield Contribution')

    def test_other_yield_labels_and_internal_field_names_are_unchanged(self):
        self.assertEqual(human_label('dividend_yield_pct'), 'Dividend Yield')
        self.assertEqual(human_label('annual_income'), 'Annual Income')
        self.assertTrue(format_field_value('portfolio_yield_pct', 0.142083).endswith('%'))      # formatting and internal field name unchanged
        self.assertIn("'weighted_yield_pct':'Portfolio Yield'", open(presentation.__file__, encoding='utf-8').read())   # portfolio-level label preserved


if __name__ == '__main__': unittest.main()
