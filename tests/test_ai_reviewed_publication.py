"""Publication of an approved reviewed derivative, concise provenance presentation, Eastern timestamps and Decimal formatting. Offline synthetic inputs only."""
import copy,hashlib,json,sqlite3,unittest
from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

import portfolio_ai_publication as U
import portfolio_ai_review as R
import portfolio_ai_segments as P
from portfolio_ai import run_ai_analysis
from portfolio_ai_acceptance import SnapshotStore
from portfolio_ai_presentation import build_view,duration_text,eastern_timestamp,export_markdown,formatted
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService,save_successful_analysis_snapshot
from tests.test_ai5b4d_segmented import MODEL
from tests.test_ai_reviewed_derivative import CLOCK,Fixture
from tests.enhancement3_fixtures import fixture


def tree(directory):
    return {str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(directory).rglob('*')) if p.is_file()}


class PresentationHelpers(unittest.TestCase):
    def test_eastern_timestamps_use_est_and_edt_and_keep_utc_out_of_the_label(self):
        self.assertEqual(eastern_timestamp('2026-12-23T22:36:41+00:00'),'December 23, 2026 at 5:36 PM EST')
        self.assertEqual(eastern_timestamp('2026-07-04T16:00:00Z'),'July 4, 2026 at 12:00 PM EDT')
        self.assertEqual(eastern_timestamp('2026-03-08T06:59:00+00:00'),'March 8, 2026 at 1:59 AM EST')    # last minute before the spring-forward change
        self.assertEqual(eastern_timestamp('2026-03-08T07:00:00+00:00'),'March 8, 2026 at 3:00 AM EDT')
        self.assertEqual(eastern_timestamp('2026-12-23T22:36:41.965350'),'December 23, 2026 at 5:36 PM EST')  # naive values are UTC
        self.assertEqual(eastern_timestamp(None),'Unavailable');self.assertEqual(eastern_timestamp('not a time'),'not a time')
    def test_duration_wording_only_for_a_real_measurement(self):
        self.assertEqual(duration_text(12.34),'12.3 seconds');self.assertEqual(duration_text(1),'1 second')
        for bad in (None,'Unavailable (offline review; no new generation)',float('nan'),-1,True):self.assertIsNone(duration_text(bad))
    def test_serialized_decimals_are_rounded_for_display_only(self):
        cases={('0.7837837837837837837837837838','basis_coverage_pct'):'78.38%',('0.1499985822842019182977543658','effective_documented_discount_pct'):'15.00%',
               ('988.226032383500','espp_purchase_discount_benefit'):'$988.23',('287.0383098161292182704690633','weighted_average_espp_purchase_price'):'$287.04',
               ('22.318744','combined_beneficial_shares'):'22.318744',('0.291021','drip_shares'):'0.291021',('12.0000','merrill_shares'):'12',
               ('7375.00582184912109375000','combined_hd_market_value'):'$7,375.01',('2026-06-30','as_of_date'):'2026-06-30',('COMPLETE','basis_status'):'COMPLETE'}
        for (value,field),expected in cases.items():
            with self.subTest(field=field):self.assertEqual(formatted(value,field),expected)
        from portfolio_ai_presentation import round_long_numbers
        self.assertEqual(round_long_numbers('expected=29.57596348105417. at 2026-12-22T22:36:40.965350 v2.3.0'),'expected=29.576. at 2026-12-22T22:36:40.965350 v2.3.0')
        self.assertEqual(formatted(5.5,'yield_pct'),'5.50%');self.assertEqual(formatted(17045.28,'portfolio_value'),'$17,045.28')   # existing float behaviour unchanged


class MilestoneProgress(unittest.TestCase):
    def test_progress_bar_does_not_print_the_raw_fraction(self):
        source=Path('nicegui_app/ai_assessment_ui.py').read_text(encoding='utf-8')
        self.assertIn('ui.linear_progress(value=max(0,min(1,row[\'completion_pct\']/100)),show_value=False)',source)
        self.assertIn("formatted(row['completion_pct'],'completion_pct')+' complete'",source)


class Publication(Fixture,unittest.TestCase):
    """The real scenario on synthetic data: A and B are accepted and checkpointed, C fails on the legacy-alias citation."""
    def setUp(self):
        super().setUp();root=Path(self.tmp.name);self.source,self.runtime,self.db=root/'source',root/'publication',root/'portfolio.db'
        self.env={**self.env,'PORTFOLIO_AI_RUNTIME_DIR':str(self.source)}
        self.bad=self.content();factory,_=self.provider(overrides={'C':lambda data:json.loads(self.bad)})
        state,_=self.go(factory);self.assertTrue(state.error_message);self.assertTrue(P.CheckpointStore(self.source/'checkpoints').exists(self.snapshot.snapshot_id,'A'))
        SnapshotStore(self.source/'acceptance').save(self.snapshot)
        derivative,_=self.derivative(self.bad)
        self.review=R.ReviewStore(root/'reviews');self.review.create(derivative,self.bad);self.identity=derivative['derivative_id'];self.digest=derivative['corrections'][0]['digest']
    def approve(self):self.review.approve(self.identity,'C1',reviewer='Jeffrey Rodriguez',digest=self.digest,confirm=True,now=CLOCK)
    def executor(self):
        def execute(holdings,metrics,analysis_type,model,instructions,*,service,client_factory,enhanced,snapshot_policy,run_options,**options):
            with patch.dict('os.environ',{**self.env,'PORTFOLIO_AI_RUNTIME_DIR':str(self.runtime)}):
                state=run_ai_analysis(self.snapshot.payload,analysis_type,MODEL,instructions,snapshot=snapshot_policy(self.snapshot),validation=self.validation,client_factory=client_factory,enhanced=True,**run_options)
            self.assertFalse(state.context_diagnostics.get('execution_summary',{}).get('checkpoint_reuse'))   # superseded bindings: payloads are re-validated, not reused
            if state.last_stage=='success':save_successful_analysis_snapshot(service,state)
            return state
        return execute
    def publish(self,**kw):
        return U.publish_reviewed_derivative(review_store=self.review,derivative_id=self.identity,db_path=self.db,source_runtime=self.source,runtime=self.runtime,holdings=[],metrics=None,
                                             current_snapshot=self.snapshot,execute=self.executor(),**kw)
    def test_unapproved_derivative_is_refused_and_nothing_is_written(self):
        with self.assertRaises(U.PublicationRefused) as raised:self.publish()
        self.assertIn('approval',' '.join(raised.exception.reasons));self.assertFalse(self.db.exists());self.assertFalse(self.runtime.exists())
    def test_approved_derivative_publishes_exactly_once_with_honest_provenance_and_untouched_originals(self):
        self.approve();before=tree(self.source)
        state,service=self.publish()
        self.assertEqual(state.last_stage,'success');self.assertEqual(tree(self.source),before)          # originals, checkpoints, ledger, snapshot: byte-identical
        saved=AIAnalysisSnapshotService(self.db).load();meta=saved.metadata;derived=meta['reviewed_derivative']
        self.assertEqual((derived['derivative_id'],derived['status']),(self.identity,R.APPROVED));self.assertFalse(derived['untouched_provider_response']);self.assertFalse(derived['independently_validated_live_generation'])
        self.assertEqual(derived['publication']['provider_requests'],0);self.assertEqual(derived['corrections'][0]['approval']['reviewer'],'Jeffrey Rodriguez')
        self.assertEqual({r['segment']:r['status'] for r in meta['execution']['segments']},{'A':'original_validated_segment','B':'original_validated_segment','C':'reviewed_derivative'})
        self.assertEqual(meta['execution']['summary']['provider_requests'],0);self.assertEqual(meta['context_diagnostics']['provider_ai_requests'],0)
        self.assertEqual(sorted(derived['publication']['original_segments']),['A','B']);self.assertIn('re-validated',derived['publication']['revalidation'])
        self.assertTrue(all('duration_seconds' not in r for r in meta['execution']['segments']))     # replay timing is never reported as generation time
        with closing(sqlite3.connect(self.db)) as c:
            text=c.execute('select result_markdown from ai_analysis_snapshot').fetchone()[0]
        self.assertIn('Reviewed assessment published without any AI request',text);self.assertNotIn('1 provider requests',text);self.assertNotIn('Total execution time',text)
        self.assertIsNone(meta['request_duration_seconds']);self.assertNotIn('request_duration_seconds',meta['context_diagnostics']);self.assertNotIn('original_provider_content',meta)
        with self.assertRaises(U.PublicationRefused) as again:self.publish()
        self.assertIn('already published',' '.join(again.exception.reasons));self.assertEqual(service.count(),1)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('select count(*) from ai_analysis_history').fetchone()[0],1)
            self.assertTrue(c.execute('select result_markdown from ai_analysis_snapshot').fetchone()[0].startswith('## Reviewed assessment'))   # persisted text is labelled too
    def test_expired_snapshot_is_never_published_but_stays_available(self):
        self.approve();late=datetime.now(timezone.utc)+timedelta(hours=25)
        with self.assertRaises(U.PublicationRefused) as raised:self.publish(now=late)
        self.assertIn('expired',' '.join(raised.exception.reasons));self.assertFalse(self.db.exists())
        self.assertEqual(self.review.load(self.identity)['status'],R.APPROVED)                                   # preserved for historical inspection
    def test_expiration_between_preflight_and_final_save_is_refused(self):
        """Preflight passes at 'now'; the clock then crosses the effective expiration before persistence: nothing may be saved."""
        self.approve();before=tree(self.source);expires=U.effective_expiration(self.source,self.snapshot.snapshot_id)
        readings=iter([expires+timedelta(seconds=1)])
        with self.assertRaises(U.PublicationRefused) as raised:self.publish(now=expires-timedelta(seconds=1),clock=lambda:next(readings))
        self.assertIn('expired',' '.join(raised.exception.reasons))
        self.assertFalse(self.db.exists() and AIAnalysisSnapshotService(self.db).count());self.assertEqual(tree(self.source),before)
        self.assertEqual(self.review.load(self.identity)['status'],R.APPROVED)
    def test_final_save_exactly_at_expiration_is_refused(self):
        self.approve();expires=U.effective_expiration(self.source,self.snapshot.snapshot_id)
        with self.assertRaises(U.PublicationRefused):self.publish(now=expires-timedelta(seconds=1),clock=lambda:expires)
        self.assertFalse(self.db.exists() and AIAnalysisSnapshotService(self.db).count())
    def test_final_save_just_before_expiration_still_publishes(self):
        self.approve();expires=U.effective_expiration(self.source,self.snapshot.snapshot_id)
        state,service=self.publish(now=expires-timedelta(hours=1),clock=lambda:expires-timedelta(seconds=1))
        self.assertEqual(state.last_stage,'success');self.assertEqual(service.count(),1)
    def test_material_change_blocks_publication(self):
        self.approve();_,_,changed=fixture(10)                                                              # a genuinely different portfolio
        decision=U.eligibility(self.review.load(self.identity),source_runtime=self.source,runtime=self.runtime,current_snapshot=changed)
        self.assertFalse(decision['eligible']);self.assertEqual(decision['status'],'outdated')
        ok=U.eligibility(self.review.load(self.identity),source_runtime=self.source,runtime=self.runtime,current_snapshot=self.snapshot)
        self.assertTrue(ok['eligible'],ok);self.assertIn('2026',ok['expires_at'])
    def test_tampered_or_foreign_original_checkpoint_is_refused(self):
        self.approve();path=P.CheckpointStore(self.source/'checkpoints')._path(self.snapshot.snapshot_id,'A');record=json.loads(path.read_text(encoding='utf-8'))
        before=tree(self.source)
        record['payload']['sections']['portfolio_health']['summary']='Altered after validation.';path.write_text(json.dumps(record),encoding='utf-8')
        with self.assertRaises(U.PublicationRefused) as raised:self.publish()
        self.assertIn('integrity',' '.join(raised.exception.reasons));self.assertFalse(self.db.exists())
        self.assertNotEqual(tree(self.source),before)    # (the test itself altered the copy it owns; the application never writes there)
    def test_replay_client_serves_only_the_approved_segment(self):
        client=U.ReplayClient({'C':'{}'},MODEL)
        rf=lambda key:{'json_schema':{'schema':{'properties':{'segment':{'enum':[P.BY_KEY[key]['id']]}}}}}
        self.assertEqual(client.chat_with_ai(model=MODEL,prompt='',response_format=rf('C')).content,'{}')
        for key in 'AB':
            with self.assertRaises(U.PublicationRefused):client.chat_with_ai(model=MODEL,prompt='',response_format=rf(key))
    def test_armed_generation_authorization_blocks_publication(self):
        self.approve()
        with patch.dict('os.environ',{'ONEMIN_AI_AUTHORIZED_SEGMENTS':'C','ONEMIN_AI_CONTINUE_SNAPSHOT':self.snapshot.snapshot_id}),self.assertRaises(U.PublicationRefused):self.publish()
    def test_status_follows_freshness_and_expiration_and_survives_restart(self):
        self.approve();self.publish();saved=AIAnalysisSnapshotService(self.db).load()
        expiry=datetime.fromisoformat(saved.metadata['reviewed_derivative']['publication']['snapshot_expires_at'])
        before,after=expiry-timedelta(minutes=1),expiry+timedelta(seconds=1)
        for freshness,now,expected in (('current',before,'current'),('market_movement',before,'current'),('outdated',before,'historical'),('unknown',before,'historical'),('current',after,'historical')):
            with self.subTest(freshness=freshness,now=now):self.assertEqual(build_view(saved.metadata,saved.result_markdown,freshness=freshness,now=now)['reviewed_notice']['state'],expected)
        current=build_view(saved.metadata,saved.result_markdown,freshness='current',now=before)['reviewed_notice']
        self.assertEqual(current['status'],'CURRENT');self.assertIn(expiry.astimezone(__import__('zoneinfo').ZoneInfo('America/New_York')).strftime('%I:%M %p').lstrip('0')+' E',current['status_detail'])   # derived from the expiry, not a wall-clock constant
        self.assertIn('Jeffrey Rodriguez',current['body']);self.assertLess(len(current['headline']+current['body']+current['status_detail']),420)       # concise
    def test_concise_notice_and_full_provenance_export(self):
        self.approve();self.publish();saved=AIAnalysisSnapshotService(self.db).load();now=datetime.now(timezone.utc)
        view=build_view(saved.metadata,saved.result_markdown,freshness='current',now=now);sections=dict(view['reviewed_sections'])
        self.assertEqual(list(sections),['Review decision','Correction details','Rejection history','Content hashes','Technical provenance'])
        md=export_markdown(view);derived=saved.metadata['reviewed_derivative']
        for needle in (self.identity,self.digest,derived['original_source_sha256'],derived['original_content_sha256'],derived['derived_content_sha256'],'verified:health / health_score','app:health / health_score',
                       'approved by Jeffrey Rodriguez','Original rejection:','Provider requests made for this assessment: 0','Re-validation:','Original Segment A checkpoint SHA-256:','Original Segment B checkpoint SHA-256:','Original stored snapshot record SHA-256:','Reviewed assessment published:','not an untouched provider response','All times are shown in America/New_York','EST','(UTC 2026-12-23T'):
            self.assertIn(needle,md,needle)
        self.assertNotIn('&quot;',md.split('## Investor Profile')[0])      # no HTML-escaped JSON in the provenance block
        self.assertNotIn('Duration:',md);self.assertNotIn('Duration (seconds)',md);self.assertNotIn('Unavailable (offline',md)   # no invalid duration wording when unavailable
        historical=export_markdown(build_view(saved.metadata,saved.result_markdown,freshness='outdated',now=now));self.assertIn('must not be treated as current',historical)
    def test_unavailable_duration_never_prints_seconds_in_the_ui_model(self):
        self.approve();self.publish();saved=AIAnalysisSnapshotService(self.db).load()
        self.assertIsNone(duration_text(saved.metadata.get('request_duration_seconds')))


if __name__=='__main__':unittest.main()
