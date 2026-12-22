"""Freshness contract tests use fictional values and separate financial arithmetic."""
import copy,json,unittest,tempfile
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from unittest.mock import patch
from fund_exposure_policy import ScopedFundWeights,normalize_weights,utc_timestamp,TTL_SECONDS
from tests.reproduce_phase2a import synthetic_portfolio
from nicegui_app.services.exports import YahooExportEnrichmentState
from portfolio_analysis import resolve_fund_lookthrough
from portfolio_validation import validate_financials
from nicegui_app.services.integrated_ai import prepare_snapshot

NOW=datetime(2026,12,22,12,tzinfo=timezone.utc)

class ExposureFreshnessTests(unittest.TestCase):
    """Available cached values cannot silently become current sector evidence."""
    def setUp(self):
        """Never let source-aware export tests discover a production database."""
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.db=Path(self.folder.name)/"portfolio.db"

    def mapping(self,stamp=None,weights=None):
        """A synthetic fund supplies explicit units/provenance and a stable receipt."""
        return ScopedFundWeights({'FUND':weights or {'Technology':.6,'Energy':.2}}, {'FUND':dict(source='Yahoo Finance',retrieved_at=stamp or NOW.isoformat(),weight_unit='fraction')},NOW)

    def test_fresh_and_partial(self):
        self.assertEqual(sum(self.mapping().eligible()[0]['FUND'].values()),.8)

    def test_expired(self):
        self.assertFalse(self.mapping((NOW-timedelta(hours=2)).isoformat()).eligible()[0])

    def test_future(self):
        self.assertFalse(self.mapping((NOW+timedelta(minutes=2)).isoformat()).eligible()[0])

    def test_boundaries(self):
        for seconds,valid in ((3599.999,True),(3600,False),(3600.001,False),(-60,True),(-60.001,False)):
            self.assertEqual(bool(self.mapping((NOW-timedelta(seconds=seconds)).isoformat()).eligible()[0]),valid)

    def test_timezone_and_dst(self):
        for raw in ('2026-03-08T01:59:59-05:00','2026-03-08T03:00:00-04:00','2026-11-01T01:30:00-04:00','2026-11-01T01:30:00-05:00'):
            stamp=utc_timestamp(raw);local=stamp.astimezone(ZoneInfo('America/New_York'))
            self.assertEqual(normalize_weights({'Energy':1},'fraction',local.isoformat(),stamp),{'Energy':1})

    def test_missing_invalid_naive(self):
        for stamp in (None,'','bad','2026-12-22T12:00:00'):
            with self.assertRaises(ValueError): normalize_weights({'Energy':1},'fraction',stamp,NOW)

    def test_duplicate_and_invalid_totals(self):
        for weights in ({'Energy':.7,'Technology':.4},{'Energy':-1},{'Energy':True},{'Energy':float('nan')}):
            with self.assertRaises(ValueError): normalize_weights(weights,'fraction',NOW.isoformat(),NOW)

    def test_serialized_restore_keeps_age(self):
        original=self.mapping((NOW-timedelta(hours=2)).isoformat())
        restored=ScopedFundWeights(json.loads(json.dumps(original)),json.loads(json.dumps(original.metadata)),NOW)
        self.assertFalse(restored.eligible()[0]);self.assertEqual(restored.metadata,original.metadata)

    def test_available_state_rechecks_without_mutation(self):
        snapshot,metrics=synthetic_portfolio();state=YahooExportEnrichmentState()
        package=dict(fund_weights={'FUND':{'Energy':1}},fund_weight_metadata={'FUND':dict(source='Yahoo Finance',retrieved_at=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat(),weight_unit='fraction')})
        state.retain(metrics,package);original=copy.deepcopy(package);state.available(metrics)
        self.assertEqual(state.package,original)

    def test_source_data_not_independent_security_holdings(self):
        snapshot,metrics=synthetic_portfolio([dict(ticker='FUND',shares=2,current_price=50,amount_invested=80,annual_div_per_share=1,asset_type='ETF',sector='')])
        view=resolve_fund_lookthrough(metrics,self.mapping())
        self.assertAlmostEqual(view['resolved_value'],80);self.assertIsNone(view['security_overlap_coverage_pct']);self.assertIsNone(view['independently_verified_coverage_pct'])

    def test_bond_fund_remains_denominator(self):
        _,metrics=synthetic_portfolio([dict(ticker='BOND',shares=2,current_price=50,amount_invested=80,annual_div_per_share=1,asset_type='Bond Fund',sector='')])
        result=resolve_fund_lookthrough(metrics,ScopedFundWeights({},{}))
        self.assertEqual(result['fund_total_value'],100);self.assertEqual(result['unresolved_value'],100);self.assertFalse(result['records'])

    def test_snapshot_replay_retains_captured_eligibility(self):
        rows=[dict(ticker='FUND',shares=2,current_price=50,amount_invested=80,annual_div_per_share=1,asset_type='ETF',sector='')]
        snap,metrics=synthetic_portfolio(rows)
        stamp=datetime.now(timezone.utc).isoformat();meta={'FUND':dict(source='Yahoo Finance',retrieved_at=stamp,weight_unit='fraction')}
        snap=prepare_snapshot(rows,metrics,'Review','mock','',apply_research=False,portfolio_db_path=self.db,available_cash=0,hd_historical_context={},fund_weights={'FUND':{'Energy':.8}},external_context={'fund_weight_metadata':meta})
        report=validate_financials(snap.inputs,snap.payload)
        self.assertFalse(any(f['status']=='FAIL' and f['section']=='exposure' for f in report['findings']))
        self.assertEqual(snap.payload['exposure']['look_through_exposure'][0]['Market_Value'],80)

    def test_expired_application_and_validator_agree(self):
        rows=[dict(ticker='FUND',shares=2,current_price=50,amount_invested=80,annual_div_per_share=1,asset_type='ETF',sector='')]
        _,metrics=synthetic_portfolio(rows);meta={'FUND':dict(source='Yahoo Finance',retrieved_at=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat(),weight_unit='fraction')}
        snap=prepare_snapshot(rows,metrics,'Review','mock','',apply_research=False,portfolio_db_path=self.db,available_cash=0,hd_historical_context={},fund_weights={'FUND':{'Energy':.8}},external_context={'fund_weight_metadata':meta})
        self.assertFalse(snap.payload['exposure']['look_through_exposure'])
        report=validate_financials(snap.inputs,snap.payload)
        self.assertFalse(any(f['status']=='FAIL' and f['section']=='exposure' for f in report['findings']))

    def test_failed_refresh_preserves_receipt(self):
        from nicegui_app.services import yahoo
        key=('FUND','fund_sector_weights');old=datetime.now(timezone.utc)-timedelta(hours=2)
        with patch.dict(yahoo._cache,{key:(0,{'Energy':1})},clear=True),patch.dict(yahoo._fund_receipts,{'FUND':old},clear=True):
            self.assertEqual(yahoo._cached(key,lambda:{},3600),{'Energy':1})
            self.assertEqual(yahoo._cache[key][0],0);self.assertEqual(yahoo._fund_receipts['FUND'],old)

    def test_successful_refresh_has_new_receipt(self):
        from nicegui_app.services import yahoo
        key=('FUND','fund_sector_weights')
        with patch.dict(yahoo._cache,{},clear=True),patch.dict(yahoo._fund_receipts,{},clear=True):
            before=datetime.now(timezone.utc);yahoo._cached(key,lambda:{'Energy':1},3600)
            self.assertGreaterEqual(yahoo._fund_receipts['FUND'],before)
            receipt=yahoo._fund_receipts['FUND'];yahoo._cached(key,lambda: self.fail('No second fetch'),3600)
            self.assertEqual(yahoo._fund_receipts['FUND'],receipt)

    def test_expiry_revision_changes_once_without_fetch(self):
        _,metrics=synthetic_portfolio();state=YahooExportEnrichmentState()
        state.retain(metrics,dict(fund_weights={'FUND':{'Energy':1}},fund_weight_metadata={'FUND':dict(source='Yahoo Finance',weight_unit='fraction',retrieved_at=NOW.isoformat())}))
        self.assertFalse(state.eligibility_changed(metrics,NOW))
        self.assertTrue(state.eligibility_changed(metrics,NOW+timedelta(hours=1)))
        self.assertFalse(state.eligibility_changed(metrics,NOW+timedelta(hours=1)))

    def test_capture_before_source_is_ineligible(self):
        self.assertFalse(self.mapping((NOW+timedelta(minutes=3)).isoformat()).eligible(NOW)[0])

    def test_later_snapshot_admits_source(self):
        self.assertTrue(self.mapping(NOW.isoformat()).eligible(NOW+timedelta(minutes=1))[0])

    def test_complete_coverage_explicitly_provider_reported(self):
        _,metrics=synthetic_portfolio([dict(ticker='FUND',shares=2,current_price=50,amount_invested=80,annual_div_per_share=1,asset_type='ETF',sector='')])
        result=resolve_fund_lookthrough(metrics,self.mapping(weights={'Technology':1}))
        self.assertEqual(result['fund_lookthrough_completeness_pct'],100)
        self.assertIn('Provider-reported',result['coverage_basis']);self.assertIsNone(result['independently_verified_coverage_pct'])

    def test_missing_all_weights_is_zero_resolved(self):
        _,metrics=synthetic_portfolio([dict(ticker='FUND',shares=2,current_price=50,amount_invested=80,annual_div_per_share=1,asset_type='ETF',sector='')])
        self.assertEqual(resolve_fund_lookthrough(metrics,ScopedFundWeights({},{}))['resolved_value'],0)

    def test_repeated_read_never_resets_receipt(self):
        weights=self.mapping();original=copy.deepcopy(weights.metadata)
        for _ in range(3): weights.eligible(NOW+timedelta(minutes=20))
        self.assertEqual(weights.metadata,original)


    def test_alias_duplicates_are_disclosed_and_bounded(self):
        value=self.mapping(weights={'technology':.5,'Technology':.50001})
        weights,status=value.eligible()
        self.assertEqual(weights['FUND'],{'Technology':1.0})
        self.assertEqual(status['FUND']['combined_aliases'],1)
