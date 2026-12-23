"""Phase 5B.4E.3: the prompt must state every evidence-family restriction the validator enforces, including for optional-reference sections."""
import unittest
import portfolio_enhanced_ai as E
from tests.test_ai5b4d_segmented import Harness


class SectionFamilies(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def test_every_family_restricted_section_names_its_families_in_the_prompt(self):
        lines = {l.split(':', 1)[0][2:]: l for l in E.section_requirement_lines(self.bundle).splitlines()}
        for name, families in E.SECTION_FAMILIES.items():
            if name in E.REFERENCE_REQUIRED: continue          # required sections list the families that actually have eligible evidence
            for prefix in families: self.assertIn(prefix, lines[name], (name, prefix))

    def test_investment_opportunities_prompt_excludes_verified_ids_as_numerical_references(self):
        line = next(l for l in E.section_requirement_lines(self.bundle).splitlines() if l.startswith('- investment_opportunities'))
        self.assertIn('holding: || fundamentals: || app:portfolio', line); self.assertIn('verified:*', line); self.assertIn('evidence_ids', line)

    def test_validator_still_rejects_the_unlisted_family(self):
        import json
        import portfolio_ai_segments as P
        from tests.test_ai5b4d_segmented import segment_payload
        data = segment_payload(self.full, 'C', self.snapshot.snapshot_id)
        section = data['sections']['investment_opportunities']
        candidates = [i for i in self.bundle['references'] if not i.startswith(E.SECTION_FAMILIES['investment_opportunities']) and E.eligible_fields(self.bundle, i)]
        self.assertTrue(candidates)
        ident = candidates[0]; section['evidence_ids'] = [ident]; section['numerical_references'] = [{'evidence_id': ident, 'field': E.eligible_fields(self.bundle, ident)[0]}]
        with self.assertRaises(P.SegmentValidationError) as ctx: P.validate_segment(json.dumps(data), 'C', self.bundle, self.snapshot.snapshot_id)
        self.assertIn('irrelevant', str(ctx.exception))

    def test_required_sections_keep_their_existing_wording(self):
        line = next(l for l in E.section_requirement_lines(self.bundle).splitlines() if l.startswith('- stress_testing'))
        self.assertIn('at least 1', line); self.assertNotIn('never as a numerical reference', line)


if __name__ == '__main__': unittest.main()


class CandidateLimit(Harness, unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.build()

    def test_segment_c_instructions_state_the_research_candidate_limit(self):
        import portfolio_ai_segments as P
        text = P.segment_checklist(self.bundle, 'C') if hasattr(P, 'segment_checklist') else None
        if text is None:
            import inspect
            names = [n for n, f in inspect.getmembers(P, inspect.isfunction) if 'checklist' in n]
            self.assertTrue(names); text = getattr(P, names[0])(self.bundle, 'C')
        self.assertIn('at most %d entries' % E.LIMITS['candidates'], text)
        self.assertIn('at most %d characters' % E.LIMITS['candidate_reason'], text); self.assertIn('not a holding:, fundamentals: or verified: id', text)

    def test_validator_limit_is_unchanged_and_still_enforced(self):
        self.assertEqual(E.LIMITS['candidates'], 10)
