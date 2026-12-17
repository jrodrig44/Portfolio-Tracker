"""Interactive Chromium checks of current versus captured historical research."""
import argparse,json,sqlite3,uuid
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
from tests.manual_closed_positions import session_root
from tests.test_phase5a2_research import HistoricalComparisonTests
from research_evidence import Evidence,utc_now
from research_store import ResearchStore


def inject_history(root):
    """Append a fabricated legacy run only inside a marker-checked test root.

    Existing source/history rows are preserved. Only the disposable UI singleton
    is pointed at this new audit example; no production database is discoverable.
    """
    root=session_root(root);token=uuid.uuid4().hex
    with closing(sqlite3.connect(root/'portfolio.db')) as db:
        raw=db.execute('SELECT metadata_json FROM ai_analysis_snapshot WHERE snapshot_id=1').fetchone()[0]
        metadata=json.loads(raw)
        days=json.loads((root/'research-fixture-clock.json').read_text()).get('days',0)
        now=utc_now()+timedelta(days=days)
        bundle=HistoricalComparisonTests.bundle(None)
        for f in bundle['facts']:
            f['evidence_id']+=':'+token;f['retrieved_at']=now.isoformat();f['review_at']=(now+timedelta(days=1)).isoformat();f['validation_version']='5A'
        old=bundle['comparisons'][0];old.update(left=bundle['facts'][0]['evidence_id'],right=bundle['facts'][1]['evidence_id'],comparison_policy_version='legacy-cent-tolerance')
        bundle.update(run_id='legacy-'+token,snapshot_id=metadata['snapshot_id'],research_boundary_version='5A',captured_at=now.isoformat())
        store=ResearchStore(root/'financial_research.sqlite')
        for f in bundle['facts']: store.save_document(f['source_url'],f['evidence_id'],{},now,[Evidence(**f)])
        store.save_run(bundle)
        metadata.pop('current_research',None);metadata.pop('research_representation',None)
        metadata['research']={**bundle,'facts':[], 'status_counts':{'Verified':2,'Conflicting':0},'comparisons':[], 'correction_candidates':[old], 'evidence_ids':[f['evidence_id'] for f in bundle['facts']]}
        with db: db.execute('UPDATE ai_analysis_snapshot SET metadata_json=? WHERE snapshot_id=1',(json.dumps(metadata),))
    return bundle['run_id']


def run(url,root,output,restart=False):
    """Check disabled/setup states and history revalidation without real providers."""
    from playwright.sync_api import sync_playwright,expect
    if urlparse(url).hostname!='127.0.0.1' or urlparse(url).port in (None,8501): raise ValueError('Isolated loopback required')
    root=session_root(root);output.mkdir(parents=True,exist_ok=True);events=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000})
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
        page.goto(url);page.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
        def status():
            """Read synthetic counters and both captured/current summaries."""
            return page.request.get(url+'/test-mode/research-status.json').json()
        def count(): return page.request.get(url+'/test-mode/ai-status.json').json()['count']
        before=count()
        if not restart:
            for scenario,outcome in (('disabled','Research disabled'),('missing','Research unavailable')):
                page.request.post(url+'/test-mode/research-scenario/'+scenario)
                button=page.get_by_role('button',name='Run AI Analysis',exact=False)
                button.click();expect(button).to_be_disabled(timeout=10000);expect(button).to_be_enabled(timeout=30000)
                expect(page.get_by_text('Public-source research: '+outcome,exact=False).filter(visible=True).last).to_be_visible(timeout=10000)
            page.request.post(url+'/test-mode/research-scenario/success')
            run_id=inject_history(root)
            events.append('Disabled and missing-configuration states passed with mocked assessments; no automatic calls')
        else:
            assert before==0
            run_id=status()['research']['run_id']
        expect(page.get_by_text('Public-source research: Conflicting information detected',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
        result=status();current=result['current_research']
        assert result['research']['outcome']=='Research completed'
        assert current['conflict_count']==1 and current['status_counts']['Conflicting']==2 and not current['correction_candidates']
        stored=ResearchStore(root/'financial_research.sqlite').load_run(run_id)
        assert stored['comparisons'][0]['status']=='Consistent' and stored['comparisons'][0]['correction_candidate'] is True
        # A second session receives the detached current result without fetching
        # sources, rewriting the legacy audit or paying for another assessment.
        observer=browser.new_page();observer.goto(url)
        expect(observer.get_by_text('Public-source research: Conflicting information detected',exact=False).filter(visible=True).last).to_be_visible(timeout=30000)
        observer.close();page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        assert count()==(0 if restart else before+2)
        events.append('Legacy Consistent/true-candidate audit remained unchanged; current conflict count 1, two disputed facts, no candidates; observer/mobile passed')
        if restart: events.append('Process restart recomputed current history with zero AI/public retrievals')
        page.screenshot(path=str(output/('historical-restart.png' if restart else 'historical.png')),full_page=True)
        (output/('historical-restart.json' if restart else 'historical.json')).write_text(json.dumps({'events':events,'current_research':current},indent=2))
        print('\n'.join(events),flush=True);browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('url');parser.add_argument('--root',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--restart',action='store_true')
    args=parser.parse_args();run(args.url,args.root,args.output,args.restart)
