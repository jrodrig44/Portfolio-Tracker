"""Historical comparisons must be reconstructed, never trusted as authority."""
import copy
import unittest
from dataclasses import replace
from datetime import timedelta
from tests.phase5a_fixtures import NOW,row,source
from research_evidence import ResearchRequest,verify_row,compare
from financial_research import current_bundle,compact_research,research_summary

class HistoricalComparisonTests(unittest.TestCase):
    """An old rounding tolerance or candidate flag must not survive revalidation."""
    def bundle(self,left='4.20',right='4.205',**metadata):
        """Bind two synthetic original issuers to identical financial conventions."""
        request=ResearchRequest('AA','stock','ISIN:TEST-AA','Common')
        a=verify_row(row(value=left),request,source(),'https://issuer.example/AA.json','fixture',NOW)
        b=verify_row(row(value=right),request,source(host='other.example'),'https://other.example/AA.json','fixture',NOW)
        historical=dict(left=a.evidence_id,right=b.evidence_id,status='Consistent',correction_candidate=True,difference='0',**metadata)
        return dict(facts=[a.to_dict(),b.to_dict()],comparisons=[historical],captured_at=NOW.isoformat(),outcome='Research completed',
                    coverage=[dict(ticker='AA',security_type='stock',requested=['annual_dividend_per_share'],verified=['annual_dividend_per_share'],missing=[])],
                    application_managed_retrieval=True,failures=[],external_requests=2,cache_hits=0)

    def test_old_consistent_is_recomputed(self):
        bundle=self.bundle();view=current_bundle(bundle,NOW)
        self.assertEqual(view['comparisons'][0]['status'],'Conflicting')
        self.assertEqual(view['comparisons'][0]['difference'],'-0.005')

    def test_old_candidate_flag_is_removed(self):
        self.assertFalse(current_bundle(self.bundle(),NOW)['comparisons'][0]['correction_candidate'])

from unittest.mock import patch
from decimal import Decimal
from research_validation import POLICIES
from research_evidence import Evidence

class HistoricalRevalidationTests(unittest.TestCase):
    """Derived current views cannot inherit historical financial decisions."""
    bundle=HistoricalComparisonTests.bundle

    def test_conflict_can_resolve_under_current_values(self):
        bundle=self.bundle(right='4.20');bundle['comparisons'][0]['status']='Conflicting'
        for f in bundle['facts']: f['status']='Conflicting'
        view=current_bundle(bundle,NOW)
        self.assertEqual(view['comparisons'][0]['status'],'Consistent')
        self.assertEqual(view['conflict_count'],0);self.assertTrue(all(f['status']=='Verified' for f in view['facts']))

    def test_current_tolerance_is_used(self):
        with patch.dict(POLICIES,{'annual_dividend_per_share':replace(POLICIES['annual_dividend_per_share'],tolerance='.01')}):
            result=current_bundle(self.bundle(),NOW)['comparisons'][0]
        self.assertEqual(result['status'],'Consistent');self.assertEqual(result['tolerance'],'.01')

    def test_original_is_unchanged(self):
        bundle=self.bundle(verification_confidence='obsolete',significance='obsolete')
        original=copy.deepcopy(bundle);view=current_bundle(bundle,NOW)
        self.assertEqual(bundle,original);self.assertEqual(view['historical_assessment']['outcome'],'Research completed')
        self.assertEqual(view['comparison_policy_version'],'5A.2');self.assertEqual(view['revalidated_at'],NOW.isoformat())
        self.assertNotEqual(view['comparisons'][0]['verification_confidence'],'obsolete')

    def test_missing_operand(self):
        bundle=self.bundle();bundle['facts'].pop()
        view=current_bundle(bundle,NOW)
        self.assertEqual(view['comparisons'][0]['status'],'Incomparable');self.assertFalse(view['comparisons'][0]['correction_candidate'])
        self.assertEqual(view['recomputed_comparison_count'],0)

    def test_duplicate_reversed_pairs(self):
        bundle=self.bundle();original=bundle['comparisons'][0]
        bundle['comparisons'] += [dict(original),{**original,'left':original['right'],'right':original['left']}]
        with patch('financial_research.compare',wraps=compare) as engine:
            view=current_bundle(bundle,NOW)
        self.assertEqual(engine.call_count,1);self.assertEqual(view['conflict_count'],1)

    def test_discover_missing_comparison(self):
        bundle=self.bundle();bundle['comparisons']=[]
        self.assertEqual(current_bundle(bundle,NOW)['conflict_count'],1)

    def test_expiration_rebuilds_summary(self):
        view=current_bundle(self.bundle(),NOW+timedelta(days=2))
        self.assertEqual(view['verified_evidence_count'],0);self.assertEqual(view['conflict_count'],0)
        self.assertEqual(view['outcome'],'Research unavailable')
        self.assertTrue(all(r['coverage_percent']==0 for r in view['coverage']))

    def test_invalid_legacy_and_changed_measurement(self):
        for changes in ({'value':'-1'},{'security_type':''},{'measurement':'historical_growth'},{'source_tier':3},{'currency':'EUR'},{'share_class':'Preferred'}):
            bundle=self.bundle();bundle['facts'][1].update(changes)
            with self.subTest(changes=changes):
                self.assertEqual(current_bundle(bundle,NOW)['comparisons'][0]['status'],'Incomparable')

    def test_compact_and_summary_are_current(self):
        bundle=self.bundle()
        with patch('financial_research.utc_now',return_value=NOW):
            compact=compact_research(bundle);summary=research_summary(bundle)
        self.assertEqual(compact['conflict_count'],1);self.assertEqual(len(compact['conflicts']),1)
        self.assertFalse(compact['conflicts'][0]['correction_candidate'])
        self.assertEqual(summary['status_counts']['Conflicting'],2);self.assertEqual(summary['status_counts']['Verified'],0)
        self.assertEqual(summary['outcome'],'Conflicting information detected')

    def test_reimport_cannot_restore_authority(self):
        bundle=self.bundle();first=current_bundle(bundle,NOW)
        first['comparisons'][0].update(correction_candidate=True,difference='0',status='Consistent')
        current=current_bundle(first,NOW)
        self.assertEqual(current['comparisons'][0]['status'],'Conflicting');self.assertFalse(current['comparisons'][0]['correction_candidate'])

    def test_ambiguous_fact_id_is_withheld(self):
        bundle=self.bundle();bundle['facts'].append({**bundle['facts'][0],'value':'9'})
        view=current_bundle(bundle,NOW)
        self.assertEqual(view['comparisons'][0]['status'],'Incomparable');self.assertTrue(view['warnings'])

    def test_malformed_fact_safe(self):
        bundle=self.bundle();bundle['facts'].append({'unknown':'legacy'})
        self.assertTrue(current_bundle(bundle,NOW)['warnings'])

import json,tempfile,hashlib
from pathlib import Path
from research_sources import read_source_configuration
from research_retrieval import SourceSpec,parse_rows,validate_sec_identity
from research_diagnostic import check_configuration,smoke_source
from research_store import ResearchStore

class SourceConfigurationTests(unittest.TestCase):
    """Offline source validation exposes no identification or credentials."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'sources.json'
        self.template=json.loads(Path('docs/RESEARCH_SOURCES.example.json').read_text())

    def config(self,data=None):
        """Write only disposable public source configuration."""
        self.path.write_text(json.dumps(data if data is not None else self.template));return self.path

    def test_real_template(self):
        specs,sec,_=read_source_configuration(self.config())
        self.assertEqual(len(specs),3);self.assertFalse(sec)

    def test_missing_file(self):
        with self.assertRaisesRegex(ValueError,'missing'): read_source_configuration(self.path)

    def test_invalid_json(self):
        self.path.write_text('{')
        with self.assertRaisesRegex(ValueError,'JSON'): read_source_configuration(self.path)

    def test_disabled_source(self):
        self.template['sources'][0]['enabled']=False
        specs,_,_=read_source_configuration(self.config());self.assertEqual(len(specs),2)

    def test_unsupported_domain(self):
        self.template['sources'][0]['url_template']='https://evil.example/holdings.csv'
        with self.assertRaises(ValueError): read_source_configuration(self.config())

    def test_missing_identity(self):
        self.template['sources'][0]['instruments']={}
        with self.assertRaisesRegex(ValueError,'mapping'): read_source_configuration(self.config())

    def test_incorrect_share_class(self):
        self.template['sources'][0]['instruments']['TFLO']['share_class']='Institutional'
        with self.assertRaises(ValueError): read_source_configuration(self.config())

    def test_invalid_adapter(self):
        self.template['sources'][0]['adapter']='web_scrape'
        with self.assertRaises(ValueError): read_source_configuration(self.config())

    def test_unsupported_metric(self):
        self.template['sources'][0]['metrics']=['invented']
        with self.assertRaises(ValueError): read_source_configuration(self.config())

    def test_missing_adapter_fields(self):
        self.template['sources'][0].pop('organization')
        with self.assertRaises(ValueError): read_source_configuration(self.config())

    def test_cache_override_validation(self):
        for overrides in ({'holding_weight':0},{'holding_weight':True},{'unknown':7}):
            self.template['review_days']=overrides
            with self.assertRaises(ValueError): read_source_configuration(self.config())

    def test_private_contact_validation(self):
        for value in ('','onlyapp','App contact@example.com','App contact@invalid','App x@sample.org\nsecret'):
            with self.assertRaises(ValueError): validate_sec_identity(value)
        self.assertTrue(validate_sec_identity('Personal Research contact@sample.org'))

    def test_offline_diagnostic_never_networks(self):
        with patch('research_retrieval.PublicRetriever.fetch',side_effect=AssertionError('No HTTP')):
            result,specs,_=check_configuration(self.config(),{})
        self.assertEqual(result['configuration'],'Configured');self.assertEqual(len(specs),3)
        self.assertIn('Pending',result['sec_status'])

    def test_missing_sec_contact_does_not_block_issuers(self):
        self.template['sec_enabled']=True
        result,specs,_=check_configuration(self.config(),{'PORTFOLIO_RESEARCH_USER_AGENT':''})
        self.assertEqual(len(specs),3);self.assertIn('Pending configuration',result['sec_status'])

    def test_sec_private_identification_destination_boundary(self):
        """Configured source labels cannot send private contact to non-SEC hosts."""
        from research_sources import SEC_FACTS
        with self.assertRaises(ValueError): replace(SEC_FACTS,url_template='https://issuer.example/companyfacts/CIK{cik}.json')
        with self.assertRaises(ValueError): replace(SEC_FACTS,redirects=('https://issuer.example/redirect.json',))

    def test_historical_store_is_not_rewritten(self):
        bundle=HistoricalComparisonTests.bundle(self);bundle.update(run_id='legacy',snapshot_id='test')
        store=ResearchStore(Path(self.temp.name)/'history.sqlite')
        store.save_document('https://issuer.example/AA.json','fixture',{},NOW,[Evidence(**f) for f in bundle['facts']])
        store.save_run(bundle);original=store.load_run('legacy')
        current_bundle(original,NOW)
        self.assertEqual(store.load_run('legacy'),original)
        self.assertTrue(original['comparisons'][0]['correction_candidate'])

class IssuerAdapterTests(unittest.TestCase):
    """Sanitized publisher-format fixtures stay separate from live smoke tests."""
    def setUp(self):
        self.spec=read_source_configuration('docs/RESEARCH_SOURCES.example.json')[0][0]
        self.request=ResearchRequest('TFLO','bond_fund','CUSIP:46434V860','ETF Shares')

    def document(self,body=None):
        """Use synthetic holdings and values; no real portfolio data exists."""
        body=body or 'iShares Treasury Floating Rate Bond ETF\nFund Holdings as of,"Dec 15, 2026"\nName,Sector,Asset Class,Weight (%),ISIN,Currency\nSYNTHETIC BOND,Treasuries,Fixed Income,25,US0000000001,USD\nSYNTHETIC CASH,Cash and/or Derivatives,Cash,75,-,USD\n'
        raw=body.encode();return dict(url=self.spec.url_template,status=200,body=raw,content_type='text/plain',fingerprint=hashlib.sha256(raw).hexdigest())

    def fact(self,document=None):
        """Run actual reviewed extraction and financial verification."""
        doc=document or self.document();data=parse_rows(doc,self.spec)[0]
        return verify_row(data,self.request,self.spec,doc['url'],doc['fingerprint'],NOW)

    def test_valid_financial_extraction(self):
        fact=self.fact();self.assertEqual(fact.status,'Verified');self.assertEqual(fact.value,'0.25')
        self.assertFalse(fact.dataset_complete);self.assertEqual(fact.publication_date,'')
        self.assertEqual(fact.publication_date_basis,'issuer_holdings_as_of')
        self.assertEqual(current_bundle({'facts':[fact.to_dict()]},NOW)['facts'][0]['status'],'Verified')

    def test_wrong_fund(self):
        doc=self.document();doc['body']=doc['body'].replace(b'iShares Treasury Floating Rate Bond ETF',b'Other Fund')
        with self.assertRaises(ValueError): parse_rows(doc,self.spec)

    def test_missing_disclosure_date(self):
        doc=self.document();doc['body']=doc['body'].replace(b'Fund Holdings as of',b'Missing')
        with self.assertRaises(ValueError): parse_rows(doc,self.spec)

    def test_currency_mismatch(self):
        doc=self.document();doc['body']=doc['body'].replace(b',USD',b',EUR')
        with self.assertRaises(ValueError): parse_rows(doc,self.spec)

    def test_invalid_weight(self):
        for value in ('-1','101','NaN','1_0'):
            doc=self.document();doc['body']=doc['body'].replace(b',25,',(','+value+',').encode())
            with self.assertRaises(ValueError): parse_rows(doc,self.spec)

    def test_unidentified_and_derivative_exposures_unsupported(self):
        doc=self.document();doc['body']=doc['body'].replace(b'US0000000001',b'-')
        with self.assertRaises(ValueError): parse_rows(doc,self.spec)

    def test_future_or_expired_source(self):
        fact=self.fact();self.assertEqual(current_bundle({'facts':[fact.to_dict()]},NOW+timedelta(days=8))['facts'][0]['status'],'Stale')
        doc=self.document();doc['body']=doc['body'].replace(b'Dec 15, 2026',b'Dec 15, 2099')
        self.assertNotEqual(self.fact(doc).status,'Verified')

    def test_wrong_content_type(self):
        with self.assertRaises(ValueError): parse_rows({**self.document(),'content_type':'text/html'},self.spec)

    def test_duplicates_and_excess_totals_are_not_complete(self):
        fact=self.fact()
        for second in (fact,replace(fact,subject_id='ISIN:US0000000002',value='.9')):
            view=current_bundle({'facts':[fact.to_dict(),replace(second,evidence_id='other').to_dict()]},NOW)
            self.assertTrue(all(f['status']=='Unsupported' for f in view['facts']))

    def test_equity_aggregates_without_security_id(self):
        spec=read_source_configuration('docs/RESEARCH_SOURCES.example.json')[0][1]
        body='iShares Core MSCI EAFE ETF\nFund Holdings as of,"Dec 15, 2026"\nName,Sector,Asset Class,Weight (%),Currency,Location\nA,Information Technology,Equity,20,USD,Japan\nB,Information Technology,Equity,10,USD,Japan\n'
        rows=parse_rows(self.document(body),spec)
        self.assertEqual({r['metric'] for r in rows},{'sector_weight','geographic_weight'})
        self.assertEqual({r['value'] for r in rows},{'30'})
        self.assertFalse(any(r['metric']=='holding_weight' for r in rows))

    def test_public_diagnostic_cache_and_errors(self):
        doc=self.document()
        class Fake:
            """A fixture transport cannot turn offline tests into live requests."""
            requests=0
            simulated=True
            def fetch(self,*args):
                """Count the single supplied document retrieval."""
                self.requests+=1;return doc
        result=smoke_source(self.spec,metrics=True,retriever=Fake(),now=NOW)
        self.assertEqual(result['valid_evidence_count'],1);self.assertEqual(result['cache_external_requests'],0)
        self.assertEqual(result['status'],'Implemented and simulated')
        with patch('research_retrieval.PublicRetriever.fetch',side_effect=TimeoutError('private header must not escape')):
            result=smoke_source(self.spec,metrics=True,now=NOW)
        self.assertEqual(result['status'],'Connectivity blocked');self.assertNotIn('private header',json.dumps(result))

class CurrentReportTests(unittest.TestCase):
    """UI/export views read immutable operands rather than saved summary counts."""
    def test_current_report_summary_and_history_remain_separate(self):
        from nicegui_app.services.ai_snapshot import current_report_metadata
        with tempfile.TemporaryDirectory() as directory:
            store=ResearchStore(Path(directory)/'financial_research.sqlite')
            bundle=HistoricalComparisonTests.bundle(self);bundle.update(run_id='old',snapshot_id='snapshot',research_boundary_version='5A')
            for f in bundle['facts']: store.save_document(f['source_url'],f['evidence_id'],{},NOW,[Evidence(**f)])
            store.save_run(bundle)
            captured={'research_boundary_version':'5A','application_managed_retrieval':True,'run_id':'old','status_counts':{'Verified':2,'Conflicting':0},'outcome':'Research completed'}
            result=current_report_metadata({'research':captured},Path(directory)/'portfolio.db',NOW)
            self.assertEqual(result['research'],captured)
            self.assertEqual(result['current_research']['conflict_count'],1)
            self.assertEqual(result['current_research']['status_counts']['Conflicting'],2)
            self.assertEqual(result['research_representation']['research'],'captured_historical_only')
            self.assertTrue(store.load_run('old')['comparisons'][0]['correction_candidate'])

    def test_missing_sidecar_cannot_authorize_saved_counts(self):
        from nicegui_app.services.ai_snapshot import current_report_metadata
        with tempfile.TemporaryDirectory() as directory:
            captured={'research_boundary_version':'5A','application_managed_retrieval':True,'run_id':'missing','status_counts':{'Verified':999},'outcome':'Research completed'}
            result=current_report_metadata({'research':captured},Path(directory)/'portfolio.db',NOW)
            self.assertEqual(result['current_research']['status_counts']['Verified'],0)
            self.assertEqual(result['current_research']['outcome'],'Research unavailable')
            self.assertFalse(list(Path(directory).iterdir()))
