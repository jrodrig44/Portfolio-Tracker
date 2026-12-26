"""v2.3.5: employer dividend evidence freshness (offline, synthetic values only)."""
import copy
import json
import unittest
import portfolio_snapshot as PS
from portfolio_snapshot import capture_snapshot, freshness, verified_comparison, snapshot_comparison_version
from tests.test_ai5b4e2a_freshness import build

EVIDENCE = {'ticker': 'EMP', 'eligibility': 'verified', 'annual_dividend_per_share': 2.4, 'source': 'Synthetic source',
            'method': 'trailing', 'dividend_status': 'available'}


def snap(evidence=None, legacy=False, config_extra=None, price=None):
    rows, payload, config = build()
    payload = copy.deepcopy(payload)
    payload.pop('employer_dividend_evidence', None)
    if evidence is not None and not legacy:
        payload['employer_dividend_evidence'] = evidence
    if config_extra: config = dict(config, **config_extra)
    return capture_snapshot(rows, payload, config)


def saved_of(snapshot):
    full, material = verified_comparison(snapshot)
    return dict(fingerprint=snapshot.fingerprint, material_fingerprint=snapshot.material_fingerprint,
                comparison_version=snapshot_comparison_version(snapshot),
                comparison_material_fingerprint=material, comparison_fingerprint=full)


class EmployerEvidenceFreshness(unittest.TestCase):
    def test_new_assessments_record_version_three_and_legacy_stay_version_two(self):
        self.assertEqual(snapshot_comparison_version(snap(EVIDENCE)), 3)
        self.assertEqual(snapshot_comparison_version(snap(legacy=True)), 2)

    def test_legacy_saved_assessment_stays_current_under_new_code(self):
        legacy = saved_of(snap(legacy=True))
        self.assertEqual(freshness(legacy, snap(EVIDENCE)), 'current')      # evidence added later is not rewritten into history
        self.assertEqual(freshness(legacy, snap(legacy=True)), 'current')

    def test_equivalent_evidence_is_current(self):
        saved = saved_of(snap(EVIDENCE))
        self.assertEqual(freshness(saved, snap(dict(EVIDENCE))), 'current')

    def test_retrieval_timestamp_and_price_do_not_matter(self):
        saved = saved_of(snap(EVIDENCE))
        from employer_security import material_evidence
        raw = dict(EVIDENCE, retrieved_at='2026-12-01T00:00:00Z', current_price=100.0, generated_at='a')
        moved = dict(EVIDENCE, retrieved_at='2026-12-09T00:00:00Z', current_price=999.0, generated_at='b')
        self.assertEqual(material_evidence(raw), material_evidence(moved))
        self.assertNotIn('current_price', material_evidence(raw)); self.assertNotIn('retrieved_at', material_evidence(raw))
        self.assertEqual(freshness(saved_of(snap(material_evidence(raw))), snap(material_evidence(moved))), 'current')

    def test_material_changes_make_it_outdated(self):
        saved = saved_of(snap(EVIDENCE))
        for change in (dict(annual_dividend_per_share=3.0), dict(source='Another source'), dict(method='forward'),
                       dict(ticker='OTHER'), dict(eligibility='expired'), dict(dividend_status='stale')):
            with self.subTest(change=change):
                self.assertEqual(freshness(saved, snap(dict(EVIDENCE, **change))), 'outdated')

    def test_explicit_scenario_assumption_is_material(self):
        saved = saved_of(snap(EVIDENCE, config_extra={'employer_yield_assumption': 0.02}))
        self.assertEqual(freshness(saved, snap(EVIDENCE, config_extra={'employer_yield_assumption': 0.02})), 'current')
        self.assertEqual(freshness(saved, snap(EVIDENCE, config_extra={'employer_yield_assumption': 0.03})), 'outdated')


if __name__ == '__main__':
    unittest.main()
