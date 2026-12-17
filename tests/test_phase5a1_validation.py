"""Phase 5A.1 defect reproductions and current validation regressions."""
import unittest
from dataclasses import replace
from datetime import timedelta
from tests.phase5a_fixtures import NOW, row, source
from research_policy import METRICS
from research_evidence import ResearchRequest, verify_row, compare

class ValidationCorrections(unittest.TestCase):
    """Invalid facts must never become actionable disagreements."""
    def fact(self, **changes):
        """Use only synthetic issuer data with explicit assessment time."""
        return verify_row(row(**changes), ResearchRequest('AA','stock','ISIN:TEST-AA','Common'),
                          source(metrics=tuple(METRICS)), 'https://issuer.example/AA.json','fixture',NOW)

    def test_negative_annual_dividend(self):
        with self.assertRaises(ValueError): self.fact(value='-4.20')

    def test_negative_volatility(self):
        with self.assertRaises(ValueError): self.fact(metric='volatility',value='-10',unit='percentage_points',measurement='historical')

    def test_incompatible_annual_measurement(self):
        self.assertNotEqual(self.fact(measurement='historical_growth').status,'Verified')

from research_evidence import current_evidence, annualize_declaration, verified_overlap, decimal_value
from research_validation import POLICIES, validate_domain
from decimal import Decimal
from financial_research import current_bundle, compact_research

class CurrentEligibility(unittest.TestCase):
    """Saved Verified records must survive today's full policy, not just expiry."""
    fact=ValidationCorrections.fact

    def test_registry_complete(self):
        self.assertEqual(set(METRICS),set(POLICIES))

    def test_expired_comparison(self):
        a=self.fact();b=self.fact(value='4.00')
        self.assertEqual(compare(a,b,NOW+timedelta(days=2))['status'],'Incomparable')
        self.assertEqual(a.status,'Verified')

    def test_legacy_invalid_cannot_authorize_conflict(self):
        a=self.fact()
        for changes in ({'value':'-4.2'},{'measurement':'historical_growth'},{'security_type':''},
                        {'source_tier':3},{'source_type':'publication'},{'unit':'fraction'},
                        {'review_at':'bad'},{'period_start':'2099-01-01'},{'value':'NaN'}):
            with self.subTest(changes=changes):
                invalid=replace(a,**changes)
                self.assertEqual(current_evidence(invalid,NOW).status,'Unsupported')
                self.assertFalse(compare(a,invalid,NOW)['correction_candidate'])

    def test_small_dividend_difference_survives(self):
        result=compare(self.fact(value='.001'),self.fact(value='.002'),NOW)
        self.assertEqual(result['status'],'Conflicting')
        self.assertFalse(result['correction_candidate'])

    def test_source_disagreement_has_no_application_target(self):
        result=compare(self.fact(),self.fact(value='9'),NOW)
        self.assertEqual(result['disagreement_type'],'source_to_source')
        self.assertEqual(len(result['supporting_evidence_ids']),2)
        self.assertFalse(result['correction_candidate'])

    def test_numerical_resource_limits(self):
        for value in (True,False,'','NaN','Infinity','-Infinity','1,000','abc','1e999999','0e-999999','1e-129'):
            with self.subTest(value=value),self.assertRaises(ValueError): decimal_value(value)
        self.assertEqual(decimal_value('0.123456789012345678901234567890123456789'),Decimal('0.123456789012345678901234567890123456789'))

    def test_declared_future_payment_is_schedule_only(self):
        fact=self.fact(metric='dividend_per_share',measurement='declared',declaration_date='2026-12-01',ex_dividend_date='2027-01-01',payment_date='2027-01-15')
        self.assertEqual(fact.status,'Verified')
        self.assertEqual(current_evidence(fact,NOW).status,'Verified')
        historical=self.fact(metric='dividend_per_share',measurement='paid',payment_date='2027-01-15')
        self.assertEqual(historical.status,'Unsupported')

    def test_contradictory_event_dates(self):
        fact=self.fact(metric='dividend_per_share',measurement='declared',declaration_date='2026-12-02',payment_date='2026-12-01')
        self.assertEqual(fact.status,'Unsupported')

    def test_expired_annualization_and_frequency(self):
        a=self.fact(metric='dividend_per_share',measurement='declared')
        f=self.fact(metric='dividend_frequency',measurement='point_in_time',value='quarterly',unit='category')
        self.assertEqual(annualize_declaration(a,f,'stock',NOW)['value'],'16.80')
        for declaration,frequency in ((replace(a,review_at=NOW.isoformat()),f),(a,replace(f,review_at=NOW.isoformat())),(replace(a,value='-1'),f),(a,replace(f,currency='EUR'))):
            with self.assertRaises(ValueError): annualize_declaration(declaration,frequency,'stock',NOW)

    def test_unknown_metric_fails_safely(self):
        self.assertEqual(current_evidence(replace(self.fact(),metric='unknown'),NOW).status,'Unsupported')
        with self.assertRaises(ValueError): self.fact(metric='unknown')

    def test_expired_current_bundle_preserves_original(self):
        a=self.fact();bundle={'facts':[a.to_dict()]}
        view=current_bundle(bundle,NOW+timedelta(days=2))
        self.assertEqual(view['facts'][0]['status'],'Stale')
        self.assertEqual(bundle['facts'][0]['status'],'Verified')

    def fund(self,**changes):
        """Create a source-bound conventional fund allocation."""
        data=row(metric='holding_weight',value='.5',unit='fraction',measurement='point_in_time',distribution_kind='not_applicable',adjustment='not_applicable',subject_id='ISIN:A',dataset_complete=True)
        data.update(changes)
        return verify_row(data,ResearchRequest('AA','equity_etf','ISIN:TEST-AA','Common'),source(metrics=tuple(METRICS)),'https://issuer.example/AA.json','fixture',NOW)

    def test_holdings_complete_duplicate_and_expired(self):
        a=self.fund();b=self.fund(subject_id='ISIN:B');c=replace(a,ticker='BB',evidence_id='c')
        complete=verified_overlap([a,b,c],NOW)
        self.assertTrue(complete['complete_by_fund']['AA']);self.assertEqual(len(complete['shared']),1)
        self.assertFalse(verified_overlap([a,c],NOW)['complete_by_fund']['AA'])
        self.assertFalse(verified_overlap([a,b,c],NOW+timedelta(days=8))['shared'])
        self.assertFalse(verified_overlap([a,replace(a,evidence_id='duplicate'),c],NOW)['shared'])
        self.assertFalse(verified_overlap([a,replace(c,period_start='2026-11-01')],NOW)['shared'])

    def test_holdings_conflicting_sources_unresolved(self):
        a=self.fund();other=replace(a,source_url='https://other.example/AA.json',value='.1',evidence_id='other')
        result=verified_overlap([a,other,replace(a,ticker='BB')],NOW)
        self.assertEqual(result['unresolved_duplicate_records'],1);self.assertFalse(result['shared'])

    def test_high_precision_percent_conversion(self):
        fact=self.fund(value='12.3456789012345678901234567890123456789',unit='percent')
        self.assertEqual(Decimal(fact.value),Decimal('0.123456789012345678901234567890123456789'))


def domain_case(metric):
    """Generate independent boundary checks for every explicitly registered metric."""
    def test(self):
        """Exercise this metric against its explicit financial policy."""
        policy=POLICIES[metric]
        validate_domain(metric,Decimal(0))
        if policy.minimum is not None:
            with self.assertRaises(ValueError): validate_domain(metric,Decimal(policy.minimum)-1)
        else: validate_domain(metric,Decimal('-1000'))
        if policy.maximum is not None:
            with self.assertRaises(ValueError): validate_domain(metric,Decimal(policy.maximum)+1)
        else: validate_domain(metric,Decimal('1000'))
        self.assertTrue(policy.measurements);self.assertTrue(policy.securities)
    return test

class MetricDomains(unittest.TestCase):
    """All metrics have explicit signedness, measurement and exposure policies."""

for metric in POLICIES:
    setattr(MetricDomains,'test_domain_'+metric,domain_case(metric))

import tempfile,json,sqlite3
from pathlib import Path
from contextlib import closing
from research_store import ResearchStore
from research_policy import CATEGORIES

class HistoricalStorage(unittest.TestCase):
    """Temporary storage retains captured records while current views reject them."""
    fact=ValidationCorrections.fact
    fund=CurrentEligibility.fund

    def test_legacy_sqlite_body_is_not_rewritten(self):
        with tempfile.TemporaryDirectory() as directory:
            store=ResearchStore(Path(directory)/'research.sqlite')
            original=replace(self.fact(),value='-4.2',validation_version='',security_type='')
            # Omit the newly optional fields to reproduce a true Phase 5A body.
            body=original.to_dict()
            for key in ('validation_version','security_type','declaration_date','ex_dividend_date','payment_date','exposure_structure'): body.pop(key)
            store.initialize()
            serialized=json.dumps(body)
            with closing(sqlite3.connect(store.path)) as db:
                with db: db.execute('INSERT INTO public_evidence VALUES (?,?,?,?,?,?)',(original.evidence_id,original.source_url,'AA',original.metric,'old',serialized))
            current=store.facts(original.source_url,NOW)
            self.assertEqual(current[0].status,'Unsupported');self.assertIn('Current policy',current[0].reason)
            with closing(sqlite3.connect(store.path)) as db:
                self.assertEqual(db.execute('SELECT body FROM public_evidence').fetchone()[0],serialized)

    def test_units_and_exposure_structure(self):
        for unit in ('basis_points','USD','',None):
            with self.subTest(unit=unit),self.assertRaises(ValueError): self.fact(unit=unit)
        self.assertEqual(self.fund(exposure_structure='leveraged').status,'Unsupported')
        self.assertEqual(self.fund(value='0').status,'Verified')
        for value in ('-0.1','1.1'):
            with self.assertRaises(ValueError): self.fund(value=value)

    def test_tiny_valid_decimal_and_malformed_separator(self):
        self.assertEqual(decimal_value('1e-100'),Decimal('1e-100'))
        with self.assertRaises(ValueError): decimal_value('1_0')


def compatibility_case(metric):
    """Test actual verification plus current-use eligibility for every metric."""
    def test(self):
        """Exercise this metric against its explicit financial policy."""
        policy=POLICIES[metric];unit=METRICS[metric].unit
        changes=dict(metric=metric,value=sorted(CATEGORIES[metric])[0] if unit=='category' else '.5',unit=unit,
                     measurement=policy.measurements[0],distribution_kind=policy.distributions[0],adjustment=policy.adjustments[0],
                     period_start='2026-11-01',subject_id='Technology' if metric=='sector_weight' else 'US' if metric=='geographic_weight' else 'ISIN:A')
        request=ResearchRequest('AA',policy.securities[0],'ISIN:TEST-AA','Common')
        fact=verify_row(row(**changes),request,source(metrics=tuple(METRICS)),'https://issuer.example/AA.json','fixture',NOW)
        self.assertEqual(fact.status,'Verified')
        self.assertEqual(current_evidence(fact,NOW).status,'Verified')
        incompatible=next(m for m in ('forward_annualized','historical_growth','point_in_time','sec_30_day') if m not in policy.measurements)
        invalid=replace(fact,measurement=incompatible)
        self.assertEqual(current_evidence(invalid,NOW).status,'Unsupported')
        self.assertFalse(compare(fact,invalid,NOW)['correction_candidate'])
    return test

class MetricCompatibility(unittest.TestCase):
    """The recognized global convention list cannot substitute for metric policy."""

for metric in POLICIES:
    setattr(MetricCompatibility,'test_compatibility_'+metric,compatibility_case(metric))
