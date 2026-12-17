"""Dividend event precedence against synthetic, source-authenticated evidence."""
import copy
import unittest
from dataclasses import replace
from datetime import date, timedelta
from tests import test_phase5b2_calculations as fixtures
from tests.phase5a_fixtures import NOW
from financial_source_resolution import source_bindings


class EventTests(unittest.TestCase):
    fact=fixtures.AdjustmentTests.fact
    bundle=fixtures.AdjustmentTests.bundle
    view=fixtures.AdjustmentTests.view

    def setUp(self):
        fixtures.AdjustmentTests.setUp(self)
        self.spec=replace(self.spec,metrics=(*self.spec.metrics,'distribution_status'))
        self.bindings=source_bindings([self.spec])
        self.facts=[self.fact('dividend_per_share','1.10'),self.fact('dividend_frequency','quarterly',unit='category',measurement='point_in_time')]

    def status(self,value='suspended',day='2026-12-15',**kw):
        """Scope is explicit: a whole recurring program, never a missed payment."""
        return self.fact('distribution_status',value,**{**dict(unit='category',measurement='point_in_time',
            distribution_kind='not_applicable',adjustment='not_applicable',declaration_date=day,
            effective_date=day,publication_date=day,period_start=day,period_end=day,payment_date=''),**kw})

    def declaration(self,value='1',day='2026-12-10',frequency='quarterly',**kw):
        """Amount and cadence are one explicit effective-period pair."""
        common=dict(period_start=day,period_end=day,effective_date=day,publication_date=day,declaration_date=day)
        return [self.fact('dividend_per_share',value,**{**common,**kw}),self.fact('dividend_frequency',frequency,unit='category',measurement='point_in_time',**common)]

    def event(self,view):
        return next(d for d in view.state['audit']['decisions'] if d['field']=='effective_annual_div_per_share')['dividend_event']

    def test_A_newer_suspension_blocks_older_declaration(self):
        suspension=self.status()
        self.assertEqual([f.status for f in self.facts+[suspension]],['Verified']*3)
        view=self.view(facts=self.facts+[suspension])
        self.assertEqual(view.effective.payload['totals']['annual_income'],0)
        self.assertEqual(view.effective.payload['totals']['weighted_yield_pct'],0)
        self.assertEqual(view.effective.payload['totals']['portfolio_value'],5000)
        self.assertEqual(self.event(view)['latest_verified_declaration']['value'],'1.10')

    def test_B_reduction(self):
        v=self.view(facts=self.declaration('.75',event_type='reduction'))
        self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],300)
        self.assertAlmostEqual(v.effective.payload['totals']['weighted_yield_pct'],6)
        self.assertAlmostEqual(v.state['audit']['changes']['annual_income']['difference'],-100)
        self.assertEqual(self.event(v)['status'],'Reduced')

    def test_C_increase(self):
        v=self.view(facts=self.declaration('1.10',event_type='increase'))
        self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],440)
        self.assertAlmostEqual(float(v.state['audit']['decisions'][0]['comparable_change_percent']),10)

    def test_D_reinstatement(self):
        fs=self.declaration()+[self.status(day='2026-12-11'),self.status('reinstated','2026-12-13')]+self.declaration('.60','2026-12-14')
        v=self.view(facts=fs,yahoo=False)
        self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],240)
        self.assertEqual(self.event(v)['status'],'Reinstated')

    def test_E_frequency_change_equivalent_annual(self):
        self.rows[0]['effective_annual_div_per_share']=1.2;self.yahoo=replace(self.yahoo,value='1.2')
        fs=self.declaration('.10','2026-12-09','monthly')+self.declaration('.30','2026-12-10','quarterly',event_type='declaration')
        v=self.view(facts=fs);self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],120)
        self.assertAlmostEqual(float(v.state['audit']['decisions'][0]['comparable_change_percent']),0)

    def test_F_special_separate(self):
        fs=self.declaration('1')+[self.fact('dividend_per_share','5',distribution_kind='special',event_type='special',event_id='special')]
        v=self.view(facts=fs);self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],400)
        self.assertEqual(len(self.event(v)['pending_payments']),2)

    def test_G_pending_preserved(self):
        fs=self.declaration(event_id='payment-a')+[self.status()]
        event=self.event(self.view(facts=fs));self.assertEqual(event['recurring_annual'],'0')
        self.assertEqual(event['pending_payments'][0]['event_id'],'payment-a');self.assertEqual(event['historical_paid'],[])

    def test_H_paid_after_suspension_is_not_reinstatement(self):
        paid=self.fact('dividend_per_share','1',measurement='paid',payment_date='2026-12-16',event_id='received')
        event=self.event(self.view(facts=self.declaration()+[self.status(),paid]))
        self.assertEqual(event['status'],'Suspended');self.assertEqual(len(event['historical_paid']),1)

    def test_I_override_conflict(self):
        self.rows[0]['annual_div_per_share']=5
        v=self.view(facts=self.facts+[self.status()]);self.assertEqual(v.effective.payload['totals']['annual_income'],500)
        d=v.state['audit']['decisions'][0];self.assertEqual(d['effective_source'],'User override');self.assertIn('discrepancy',d['reason'])

    def test_J_expired_suspension_guard(self):
        v=self.view(facts=self.facts+[self.status()],now=NOW+timedelta(days=2))
        self.assertEqual(v.effective.payload['totals']['annual_income'],0)
        self.assertEqual(self.event(v)['status'],'Stale / unresolved');self.assertEqual(self.event(v)['verification_status'],'Stale')

    def test_K_partial_sale_reduction(self):
        self.rows[0].update(shares=75,amount_invested=3000)
        self.assertAlmostEqual(self.view(facts=self.declaration('.75')).effective.payload['totals']['annual_income'],225)

    def test_L_closed_and_reopened_suspension(self):
        self.rows[0].update(shares=0,amount_invested=0)
        fs=self.facts+[self.status()];self.assertEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],0)
        self.rows[0].update(shares=100,amount_invested=4000)
        self.assertEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],0)

    def test_M_multiple_securities(self):
        self.rows.append(dict(self.rows[0],ticker='BB',annual_div_per_share=3))
        v=self.view(facts=self.facts+[self.status()]);totals=v.effective.payload['totals']
        self.assertEqual(totals['portfolio_value'],10000);self.assertEqual(totals['annual_income'],300);self.assertEqual(totals['weighted_yield_pct'],3)
        frame=v.frame.set_index('ticker');self.assertEqual(frame.loc['BB','income_allocation_pct'],1);self.assertEqual(frame.loc['AA','income_allocation_pct'],0)

    def test_future_suspension_announced_not_effective(self):
        future=self.status(effective_date='2026-12-20',period_start='2026-12-20',period_end='2026-12-20')
        self.assertEqual(future.status,'Verified')
        v=self.view(facts=self.facts+[future]);self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],440)
        self.assertEqual(len(self.event(v)['future_events']),1)

    def test_before_on_after_suspension_cutoff(self):
        from research_calculations import build_adjusted
        from nicegui_app.services.calculations import metrics_frame
        for day,income in ((14,440),(15,0),(16,0)):
            with self.subTest(day=day):
                v=build_adjusted(self.rows,metrics_frame(self.rows),self.bundle(self.facts+[self.status()]),self.bindings,now=NOW,as_of=date(2026,12,day),yahoo_facts=[self.yahoo],portfolio_db_path=self.path,hd_historical_context={},external_context={})
                self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],income)

    def test_later_payment_date_does_not_order_declaration(self):
        fs=self.declaration('2',payment_date='2027-04-01')+self.declaration('.75','2026-12-12',payment_date='2027-01-01')
        self.assertAlmostEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],300)

    def test_retrieval_order_cannot_restore_old_declaration(self):
        fs=self.facts+[self.status()]
        a=self.view(facts=fs);b=self.view(facts=list(reversed(fs)))
        self.assertEqual(a.state['audit']['decisions'],b.state['audit']['decisions'])

    def test_same_day_status_conflict_review_only(self):
        v=self.view(facts=self.facts+[self.status(),self.status('active')])
        self.assertEqual(self.event(v)['status'],'Conflicting evidence');self.assertEqual(v.effective.payload['totals']['annual_income'],400)

    def test_same_day_amount_conflict_review_only(self):
        v=self.view(facts=self.declaration('1')+self.declaration('2'))
        self.assertEqual(self.event(v)['status'],'Conflicting evidence');self.assertEqual(v.effective.payload['totals']['annual_income'],400)

    def test_duplicate_events_not_duplicate_payments(self):
        fs=self.declaration(event_id='one');fs+=[replace(fs[0],evidence_id='duplicate')]
        event=self.event(self.view(facts=fs));self.assertEqual(len(event['pending_payments']),1)

    def test_missing_effective_date_cannot_manufacture_zero(self):
        v=self.view(facts=[replace(self.status(),effective_date='')])
        self.assertEqual(v.effective.payload['totals']['annual_income'],400)

    def test_missing_publication_is_not_current_verified_status(self):
        self.assertEqual(self.view(facts=[replace(self.status(),publication_date='')]).effective.payload['totals']['annual_income'],400)

    def test_unsupported_status_does_not_apply(self):
        self.assertEqual(self.view(facts=[replace(self.status(),value='predicted_cut')]).effective.payload['totals']['annual_income'],400)

    def test_other_share_class_does_not_suspend(self):
        self.assertAlmostEqual(self.view(facts=self.facts+[replace(self.status(),share_class='Preferred')]).effective.payload['totals']['annual_income'],440)

    def test_other_currency_does_not_suspend(self):
        self.assertAlmostEqual(self.view(facts=self.facts+[replace(self.status(),currency='EUR')]).effective.payload['totals']['annual_income'],440)

    def test_zero_override_protected(self):
        self.rows[0]['annual_div_per_share']=0
        v=self.view(facts=self.facts+[self.status()]);self.assertEqual(v.effective.payload['totals']['annual_income'],0);self.assertEqual(v.state['audit']['decisions'][0]['category'],'D')

    def test_override_conflicts_with_reduction_and_reinstatement(self):
        self.rows[0]['annual_div_per_share']=5
        for fs in (self.declaration('.75'),[self.status(day='2026-12-09')]+self.declaration('.60')):
            with self.subTest(facts=fs):self.assertEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],500)

    def test_reinstatement_without_amount_does_not_restore_old(self):
        fs=self.facts+[self.status(day='2026-12-11'),self.status('reinstated','2026-12-13')]
        v=self.view(facts=fs);self.assertIsNone(self.event(v)['recurring_annual']);self.assertIn('amount unknown',self.event(v)['status'])
        self.assertEqual(v.effective.payload['totals']['annual_income'],0)

    def test_new_declaration_can_unambiguously_resume(self):
        fs=[self.status(day='2026-12-09')]+self.declaration('.60')
        self.assertAlmostEqual(self.view(facts=fs,yahoo=False).effective.payload['totals']['annual_income'],240)

    def test_obsolete_frequency_cannot_annualize_new_amount(self):
        v=self.view(facts=[self.facts[1]]+self.declaration('.30','2026-12-12')[:1])
        self.assertEqual(v.effective.payload['totals']['annual_income'],400)

    def test_frequency_change_without_new_amount_is_unresolved(self):
        frequency=self.declaration('1','2026-12-12','monthly')[1]
        v=self.view(facts=self.facts+[frequency]);self.assertIsNone(self.event(v)['recurring_annual'])

    def test_canceled_payment_does_not_suspend_program(self):
        fs=self.declaration('1','2026-12-09',event_id='prior')+self.declaration('1.10',event_id='cancel-me')
        action=self.status('canceled',event_type='cancellation',event_scope='payment',supersedes_event_id='cancel-me')
        v=self.view(facts=fs+[action]);event=self.event(v)
        self.assertEqual(event['status'],'Active');self.assertEqual(len(event['pending_payments']),1);self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],400)

    def test_unlinked_cancellation_withheld(self):
        action=self.status('canceled',event_type='cancellation',event_scope='payment',supersedes_event_id='missing')
        v=self.view(facts=self.facts+[action]);self.assertEqual(self.event(v)['status'],'Conflicting evidence');self.assertEqual(v.effective.payload['totals']['annual_income'],400)

    def test_corrected_declaration_replaces_once(self):
        fs=self.declaration('1.10',event_id='old')
        correction=self.declaration('.75',event_id='correction',event_type='correction',event_scope='payment',supersedes_event_id='old',publication_date='2026-12-12')[0]
        v=self.view(facts=fs+[correction]);self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],300);self.assertEqual(len(self.event(v)['pending_payments']),1)

    def test_withdrawn_declaration_not_pending(self):
        fs=self.declaration(event_id='withdraw')+[self.status('withdrawn',event_type='withdrawal',event_scope='payment',supersedes_event_id='withdraw')]
        self.assertEqual(self.event(self.view(facts=fs))['pending_payments'],[])

    def test_explicit_zero_dividend(self):
        v=self.view(facts=self.declaration('0',event_type='explicit_zero'),yahoo=False)
        self.assertEqual(v.effective.payload['totals']['annual_income'],0);self.assertEqual(self.event(v)['event_type'],'explicit_zero')

    def test_split_adjusted_comparison_not_false_reduction(self):
        for factor,value in (('2','.50'),('.5','2')):
            with self.subTest(factor=factor):
                v=self.view(facts=self.declaration(value,split_factor=factor))
                self.assertAlmostEqual(float(v.state['audit']['decisions'][0]['comparable_change_percent']),0)
                self.assertEqual(v.original.payload['totals']['portfolio_value'],v.effective.payload['totals']['portfolio_value'])

    def test_variable_fund_no_corporate_cut(self):
        self.request=replace(self.request,security_type='option_income_etf')
        fs=self.declaration('.75',distribution_kind='variable_distribution',event_type='reduction')
        v=self.view(facts=fs);self.assertEqual(v.effective.payload['totals']['annual_income'],400);self.assertNotEqual(self.event(v)['status'],'Reduced')

    def test_reit_recurring_event(self):
        self.request=replace(self.request,security_type='reit');self.yahoo=replace(self.yahoo,distribution_kind='reit_distribution',security_type='reit')
        fs=self.declaration('.75',distribution_kind='reit_distribution')
        fs[1]=replace(fs[1],distribution_kind='reit_distribution')
        self.assertAlmostEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],300)

    def test_independent_validator_rejects_obsolete_production_selection(self):
        from research_calculation_validation import validate_resolution
        obsolete=self.view();audit=copy.deepcopy(obsolete.state['audit'])
        report=validate_resolution(obsolete.original,obsolete.effective,audit,self.bundle(self.facts+[self.status()]),[self.yahoo],NOW,self.bindings,as_of=NOW.date())
        self.assertFalse(report['verified']);self.assertTrue(any('suspension_precedence' in f['metric'] for f in report['findings']))

    def test_reduction_then_increase_latest_wins(self):
        fs=self.declaration('.75','2026-12-09',event_type='reduction')+self.declaration('1.10',event_type='increase')
        self.assertAlmostEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],440)

    def test_increase_then_reduction_latest_wins(self):
        fs=self.declaration('1.10','2026-12-09',event_type='increase')+self.declaration('.75',event_type='reduction')
        self.assertAlmostEqual(self.view(facts=fs).effective.payload['totals']['annual_income'],300)

    def test_history_preserved_and_declaration_date_does_not_prove_receipt(self):
        from distribution_history import summarize_history
        from tests.test_phase5b1_research import payment
        paid=payment('2026-12-12',value='1.25',event='received')
        declaration=self.declaration('1',event_id='unconfirmed',payment_date='2026-12-13')[0]
        result=summarize_history([paid,declaration,self.status()],now=NOW)['summaries'][0]
        self.assertEqual(result['trailing_twelve_month']['observed_total'],'1.25')
        self.assertEqual(result['forward_annualized_estimate']['value'],'0')

    def test_missing_history_never_implies_suspension(self):
        v=self.view(facts=[]);self.assertEqual(v.effective.payload['totals']['annual_income'],400)

    def test_historical_assessments_across_reinstatement_and_later_cut(self):
        from research_calculations import build_adjusted
        from nicegui_app.services.calculations import metrics_frame
        fs=self.declaration()+[self.status(day='2026-12-11'),self.status('reinstated','2026-12-13')]+self.declaration('.60','2026-12-14')+self.declaration('.50','2026-12-15')
        for day,income in ((10,400),(11,0),(12,0),(13,0),(14,240),(15,200),(16,200)):
            # Reinstatement independently supersedes the old Yahoo estimate even
            # when its new amount is lower. The original metadata stays dated.
            with self.subTest(day=day):
                v=build_adjusted(self.rows,metrics_frame(self.rows),self.bundle(fs),self.bindings,now=NOW,as_of=date(2026,12,day),yahoo_facts=[self.yahoo],portfolio_db_path=self.path,hd_historical_context={},external_context={})
                self.assertAlmostEqual(v.effective.payload['totals']['annual_income'],income)

    def test_canceling_paid_record_is_conflict_not_erased_history(self):
        paid=self.fact('dividend_per_share','1',measurement='paid',payment_date='2026-12-12',event_id='paid')
        action=self.status('canceled',event_type='cancellation',event_scope='payment',supersedes_event_id='paid')
        event=self.event(self.view(facts=self.facts+[paid,action]));self.assertEqual(event['status'],'Conflicting evidence');self.assertEqual(len(event['historical_paid']),1)

    def test_split_basis_mismatch_withholds_percentage_and_replacement(self):
        v=self.view(facts=self.declaration('.50',adjustment='split_adjusted'))
        self.assertEqual(v.effective.payload['totals']['annual_income'],400);self.assertIsNone(v.state['audit']['decisions'][0]['comparable_change_percent'])

    def test_zero_income_monthly_and_allocation_denominator(self):
        v=self.view(facts=self.facts+[self.status()]);self.assertEqual(v.effective.payload['totals']['monthly_income'],0)
        self.assertEqual(v.frame.iloc[0]['income_allocation_pct'],0);self.assertEqual(len(v.state['audit']['health_components']),7)

    def test_frequency_variants_explicit_pairing(self):
        for cadence,payment,annual in (('semiannual','1.5',3),('monthly','.25',3),('annual','3',3)):
            with self.subTest(cadence=cadence):self.assertAlmostEqual(self.view(facts=self.declaration(payment,frequency=cadence)).effective.payload['totals']['annual_income'],annual*100)

    def test_independent_income_ties_accept_only_actual_maxima(self):
        from portfolio_validation import validate_financials
        for ticker,dividend in (('BB',3),('CC',3),('DD',1)):
            self.rows.append(dict(self.rows[0],ticker=ticker,annual_div_per_share=dividend))
        v=self.view(facts=self.facts+[self.status()])
        for ticker,allowed in (('BB',True),('CC',True),('DD',False)):
            payload=v.effective.payload;payload['insights_validation']['concentration']['largest_income_contributor']=ticker
            findings=validate_financials(v.effective.inputs,payload)['findings']
            matches=[f for f in findings if f['metric']=='largest_income_contributor_match']
            self.assertTrue(matches);self.assertEqual(matches[0]['status']=='PASS',allowed)

    def test_future_effective_cancellation_does_not_withdraw_current_payment(self):
        fs=self.declaration(event_id='pending')
        cancellation=self.status('canceled',event_type='cancellation',event_scope='payment',supersedes_event_id='pending',effective_date='2026-12-20',period_start='2026-12-20',period_end='2026-12-20')
        event=self.event(self.view(facts=fs+[cancellation]));self.assertEqual(len(event['pending_payments']),1);self.assertEqual(len(event['future_events']),1)

    def test_one_time_distribution_keeps_its_class_and_never_annualizes(self):
        from distribution_history import normalize_payments
        one=self.fact('dividend_per_share','5',event_type='one_time',distribution_kind='special',event_id='once',subject_id='once',measurement='paid',payment_date='2026-12-12')
        v=self.view(facts=self.declaration()+[one]);self.assertEqual(v.effective.payload['totals']['annual_income'],400)
        self.assertEqual(self.event(v)['historical_paid'][0]['event_type'],'one_time')
        self.assertEqual(normalize_payments([one],NOW)['payments'][0].classification,'one_time_distribution')

    def test_later_status_conflict_cannot_reinstate_confirmed_suspension(self):
        fs=self.facts+[self.status(day='2026-12-11'),self.status(),self.status('active')]
        v=self.view(facts=fs);self.assertEqual(v.effective.payload['totals']['annual_income'],0)
        self.assertEqual(self.event(v)['status'],'Conflicting evidence');self.assertEqual(self.event(v)['verification_status'],'Conflicting')
        # A new amount with contradictory cadence is not a confirmed resumption.
        extra=self.declaration('.75','2026-12-14')
        extra.append(replace(extra[1],value='irregular',evidence_id='irregular'))
        self.assertEqual(self.view(facts=fs+extra).effective.payload['totals']['annual_income'],0)

    def test_unmatched_payment_action_cannot_undo_program_suspension(self):
        action=self.status('canceled',event_type='cancellation',event_scope='payment',supersedes_event_id='unknown')
        v=self.view(facts=self.facts+[self.status(day='2026-12-11'),action])
        self.assertEqual(v.effective.payload['totals']['annual_income'],0);self.assertEqual(self.event(v)['status'],'Conflicting evidence')


if __name__=='__main__':unittest.main()
