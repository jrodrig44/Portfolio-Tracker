"""Regressions for information unavailable at a requested historical date."""
import unittest
from dataclasses import replace
from datetime import date
from tests.test_phase5b1_research import payment
from tests.phase5a_fixtures import NOW
from distribution_history import summarize_history


class HistoricalAvailabilityTests(unittest.TestCase):
    def declaration(self):
        return replace(payment(),declaration_date='2025-12-16',publication_date='2025-12-16',
            effective_date='2025-12-16',period_start='2025-12-16',period_end='2025-12-16',
            measurement='declared',payment_date='2026-01-15')
    def test_december_16_declaration_not_known_december_12(self):
        result=summarize_history([self.declaration()],as_of=date(2025,12,12),now=NOW)
        self.assertFalse(any(r['latest_declared'] for r in result['summaries']))
    def test_future_known_payment_is_not_received_income(self):
        result=summarize_history([self.declaration()],as_of=date(2025,12,20),now=NOW)['summaries'][0]
        self.assertIsNotNone(result['latest_declared']);self.assertIsNone(result['latest_paid'])
        self.assertEqual(result['trailing_twelve_month']['observed_total'],'0')
    def test_later_publication_withholds_past_payment(self):
        f=replace(payment(),publication_date='2026-01-15')
        self.assertFalse(summarize_history([f],as_of=date(2025,12,20),now=NOW)['summaries'])
    def test_unknown_publication_not_retrospective_proof(self):
        f=replace(payment(),publication_date='')
        self.assertFalse(summarize_history([f],as_of=date(2025,12,20),now=NOW)['summaries'])
    def test_bundle_uses_payment_cutoff_too(self):
        from financial_research import current_bundle
        f=replace(self.declaration(),declaration_date='2025-12-10',publication_date='2025-12-10',effective_date='2025-12-10',period_start='2025-12-10',period_end='2025-12-10',payment_date='2025-12-20')
        view=current_bundle(dict(facts=[f.to_dict()],coverage=[],comparisons=[]),NOW,as_of=date(2025,12,12))
        summary=view['distribution_history']['summaries'][0]
        self.assertIsNone(summary['latest_paid']);self.assertEqual(summary['trailing_twelve_month']['observed_total'],'0')
