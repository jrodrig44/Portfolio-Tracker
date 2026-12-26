"""Phase 5B.6: accepted enhanced assessments feed Analysis, Insights and Health directly; display formatting; sector-source freshness."""
import copy
import unittest
from nicegui_app.services.analysis_intelligence import build_analysis_intelligence
from nicegui_app.services.formatting import format_currency, format_field_value
from nicegui_app.services.health_intelligence import build_health_intelligence
from nicegui_app.services.insights_intelligence import build_insights_intelligence
import portfolio_enhanced_presentation as E
from tests.enhancement3_fixtures import complete_response, fixture


def metadata_for(snapshot, enhanced):
    structured = dict(schema_version='2.0', snapshot_id=snapshot.snapshot_id, comprehensive_assessment='', calculation_review='',
                      portfolio_analysis=dict(summary='', allocation_economic_exposure='', direct_sector='', income_quality='', projections_milestones=''),
                      portfolio_insights={}, portfolio_health={}, research_findings=[], discrepancies=[], supporting_sources=[], data_limitations=[],
                      recommendations=[], analysis_findings=[], insights_findings=[], health_findings=[], enhanced_assessment=enhanced)
    return dict(snapshot_id=snapshot.snapshot_id, fingerprint=snapshot.fingerprint, material_fingerprint=snapshot.material_fingerprint,
                generated_at='2026-12-01T12:00:00+00:00', structured_result=structured, analysis_evidence={},
                investor_profile=dict(regular_biweekly_contribution=280.0, espp_biweekly_contribution=100.0, espp_discount_pct=15.0),
                assessment_display=dict(financial_calculations=dict(configuration=dict(espp_purchase_frequency='6_months'))))


class Base(unittest.TestCase):
    def setUp(self):
        self.rows, self.metrics, self.snapshot = fixture(11)
        self.enhanced = complete_response(self.snapshot)['enhanced_assessment']
        for name, section in self.enhanced['sections'].items():
            section['status'] = 'ANALYZED'; section['summary'] = 'Captured interpretation for ' + name + '.'
        self.enhanced['allocations'] = dict(primary=dict(status='VALIDATED', explanation='x', entries=[
            dict(ticker='SYN01', allocation_pct=50.0, amount=140.0, incremental_annual_income=4.294877148043682),
            dict(ticker='SYN02', allocation_pct=30.0, amount=84.0, incremental_annual_income=2.5),
            dict(ticker='SYN03', allocation_pct=20.0, amount=56.0, incremental_annual_income=1.7)],
            validation=dict(metadata=dict(assumptions=dict(mode='percent', budget=280.0, allow_employer=False)))), alternatives=[])
        self.metadata = metadata_for(self.snapshot, self.enhanced)


class AdapterMapping(Base):
    def test_every_tab_receives_the_relevant_accepted_sections_without_legacy_fields(self):
        structured = self.metadata['structured_result']
        self.assertTrue(all(not v for v in structured['portfolio_insights'].values()) and structured['portfolio_health'] == {})
        for target, sections in E.MAPPING.items():
            for section, sources in sections.items():
                found = E.enhanced_observations(structured, target, section)
                self.assertEqual([o['enhanced_section'] for o in found], list(sources))

    def test_insights_scope_exclusions_are_preserved(self):
        used = {n for names in E.MAPPING['insights'].values() for n in names}
        self.assertFalse(used & {'contribution_optimization', 'employer_espp', 'investment_opportunities'})

    def test_unavailable_or_empty_sections_are_never_fabricated(self):
        structured = copy.deepcopy(self.metadata['structured_result'])
        structured['enhanced_assessment']['sections']['dividend_sustainability'].update(status='UNAVAILABLE')
        structured['enhanced_assessment']['sections']['stress_testing']['summary'] = ' '
        self.assertEqual(E.enhanced_observations(structured, 'insights', 'yield_income'), [])
        self.assertEqual(E.enhanced_observations(structured, 'health', 'risk'), [])
        self.assertEqual(E.enhanced_observations({'portfolio_analysis': {}}, 'health', 'overall'), [])      # legacy/reviewed records: no enhanced content

    def test_contribution_and_espp_come_from_captured_records_not_constants(self):
        rows, notes = E.contribution_summary(self.metadata['structured_result'], self.metadata)
        self.assertEqual([(r['ticker'], r['allocation'], r['amount']) for r in rows], [('SYN01', '50.00%', '$140.00'), ('SYN02', '30.00%', '$84.00'), ('SYN03', '20.00%', '$56.00')])
        self.assertEqual(rows[0]['incremental_annual_income'], '$4.29')
        self.assertIn('$280.00 biweekly, $7,280.00 annually', notes[0]); self.assertIn('employer stock is excluded', notes[0])
        self.assertIn('ESPP is separate: $100.00 biweekly, $2,600.00 annually, 15.00% discount, purchased every 6 months', notes[1])
        changed = copy.deepcopy(self.metadata); changed['investor_profile']['espp_biweekly_contribution'] = 50.0
        self.assertIn('$50.00 biweekly, $1,300.00 annually', E.contribution_summary(changed['structured_result'], changed)[1][1])


class Presenters(Base):
    def test_health_insights_and_analysis_show_enhanced_interpretations(self):
        health = build_health_intelligence(self.snapshot, self.metadata)
        self.assertTrue(health.sections['overall'].observations); self.assertTrue(health.sections['risk'].observations)
        self.assertFalse(any('No accepted AI observations' in l for l in health.sections['overall'].limitations))
        self.assertTrue(any('saved assessment has no observation' in l for l in health.sections['dividend_growth_potential'].limitations))   # honest, not 'run AI'
        insights = build_insights_intelligence(self.snapshot, self.metadata)
        for name in ('allocation_diversification', 'yield_income', 'fund_lookthrough'):
            self.assertTrue(insights.sections[name].observations, name)
            self.assertFalse(any('Empty optional' in l or 'No accepted AI observations' in l for l in insights.sections[name].limitations))
        analysis = build_analysis_intelligence(self.snapshot, self.metadata, self.metrics)
        for name in ('summary', 'allocation_economic_exposure', 'income_quality', 'projections_milestones'):
            self.assertTrue(analysis.sections[name].observations, name)
        contribution = [o for o in analysis.sections['allocation_economic_exposure'].observations if o['enhanced_section'] == 'contribution_optimization'][0]
        self.assertEqual(len(contribution['table_rows']), 3)

    def test_market_movement_does_not_hide_captured_interpretations_and_is_not_duplicated(self):
        moved = copy.deepcopy(self.metadata); moved['fingerprint'] = 'different'
        analysis = build_analysis_intelligence(self.snapshot, moved, self.metrics)
        self.assertEqual(analysis.freshness, 'market_movement'); self.assertTrue(analysis.sections['summary'].observations)
        self.assertFalse(any('Market prices moved' in l for l in analysis.sections['summary'].limitations))

    def test_material_change_keeps_content_but_marks_it_reference_only(self):
        changed = copy.deepcopy(self.metadata); changed['material_fingerprint'] = 'different'
        insights = build_insights_intelligence(self.snapshot, changed)
        self.assertEqual(insights.freshness, 'outdated'); self.assertTrue(insights.sections['yield_income'].observations)
        self.assertTrue(any('reference only' in l for l in insights.sections['yield_income'].limitations))

    def test_legacy_records_are_unaffected(self):
        legacy = copy.deepcopy(self.metadata); legacy['structured_result'].pop('enhanced_assessment')
        insights = build_insights_intelligence(self.snapshot, legacy)
        self.assertFalse(insights.sections['yield_income'].observations)


class Formatting(unittest.TestCase):
    def test_currency_negative_and_long_values(self):
        self.assertEqual(format_currency(-169.46), '-$169.46'); self.assertEqual(E.currency(-169.4565), '-$169.46'); self.assertEqual(E.currency(-0.001), '$0.00')
        self.assertEqual(E.display_value('incremental_annual_income', 4.294877148043682), '$4.29')
        self.assertEqual(E.display_value('estimated_espp_discount_benefit', 9176.470588235306), '$9,176.47')
        self.assertEqual(E.display_value('allocation_pct', 43.230069126363944), '43.23%')
        self.assertEqual(format_field_value('allocation', '50.00%'), '50.00%'); self.assertEqual(format_field_value('amount', '-$5.00'), '-$5.00')

    def test_stored_markdown_is_reformatted_for_display_only(self):
        stored = ('| Unrealized Gain | \\$-169.65 |\n- projection:Moderate:20 / estimated_espp_discount_benefit: 9176.470588235306 (Calculated; hypothetical_projection)\n'
                  '- SCHD: amount=140.0, budget allocation=50.0%; incremental annual income=4.294877148043682\n- stress:x / value_change_pct: -12.969020737909176 (Partially calculated; hypothetical_stress)')
        shown = E.display_markdown(stored)
        self.assertIn('-\\$169.65', shown); self.assertIn('\\$9,176.47', shown); self.assertIn('-12.97%', shown)
        self.assertIn('\\$140.00 per contribution, 50.00% of the regular budget; annualized income from one contribution \\$4.29', shown)
        self.assertNotRegex(shown, r'\d\.\d{5,}'); self.assertIn('9176.470588235306', stored)


class SectorSourceFreshness(Base):
    def test_missing_or_expired_sector_receipts_are_reported_stale_without_fetching(self):
        from nicegui_app.services.exports import YahooExportEnrichmentState
        funds = [dict(r, asset_type='ETF') for r in self.metrics.to_dict(orient='records')[1:3]]
        import pandas as pd
        metrics = pd.DataFrame(funds)
        state = YahooExportEnrichmentState()
        self.assertTrue(state.sector_sources_stale(metrics))                       # nothing loaded
        self.assertFalse(state.sector_sources_stale(self.metrics.iloc[0:1]))      # no funds: nothing to renew
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
        weights = {funds[0]['ticker']: {'Technology': 1.0}}
        meta = {funds[0]['ticker']: dict(source='Yahoo Finance', retrieved_at=(now - timedelta(minutes=10)).isoformat(), weight_unit='fraction')}
        state.retain(metrics, dict(fund_weights=weights, fund_weight_metadata=meta))
        from nicegui_app.services import yahoo
        yahoo.clear_market_data_cache(); self.addCleanup(yahoo.clear_market_data_cache)
        self.assertTrue(state.sector_sources_stale(metrics, now))                  # the second fund was never loaded
        yahoo.record_sector_outcome(funds[1]['ticker'], 'unavailable')              # Yahoo confirmed it supplies nothing: no repeated request
        self.assertFalse(state.sector_sources_stale(metrics, now))
        self.assertTrue(state.sector_sources_stale(metrics, now + timedelta(hours=2)))


if __name__ == '__main__':
    unittest.main()
