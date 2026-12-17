"""Append legacy-invalid evidence only inside a marker-checked synthetic session."""
import json,sqlite3,sys
from pathlib import Path
from contextlib import closing
root=Path(sys.argv[1]).resolve()
if not root.is_relative_to(Path(__import__('tempfile').gettempdir()).resolve()) or (root/'.phase1g-synthetic').read_text()!='Synthetic Phase 1G test data only':
    print([p.name for p in root.glob('*session*')]);raise ValueError('Marked test root required')
with closing(sqlite3.connect(root/'financial_research.sqlite')) as db:
    row=db.execute("SELECT url,ticker,metric,document_id,body FROM public_evidence WHERE metric='distribution_per_share' AND url LIKE 'https://issuer.example/%' ORDER BY rowid DESC LIMIT 1").fetchone()
    fact=json.loads(row[4]);fact.update(evidence_id='ext:phase5a1-legacy-invalid-primary',value='-4.20',original_value='-4.20',status='Verified',validation_version='',security_type='')
    with db: db.execute('INSERT OR IGNORE INTO public_evidence VALUES (?,?,?,?,?,?)',(fact['evidence_id'],*row[:4],json.dumps(fact)))
print('Appended one fabricated legacy Verified negative distribution; all original rows preserved')


"""Browser verification of append-only legacy invalid evidence rejection."""
from playwright.sync_api import sync_playwright,expect
import json
from pathlib import Path
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1000})
    page.route('**/*',lambda r:r.continue_() if r.request.url.startswith('http://127.0.0.1:8767') else r.abort())
    page.goto('http://127.0.0.1:8767')
    page.get_by_text('Loaded 2 holding records',exact=False).wait_for(timeout=30000)
    before=page.request.get('http://127.0.0.1:8767/test-mode/research-status.json').json()
    button=page.get_by_role('button',name='Run AI Analysis',exact=False)
    button.click();expect(button).to_be_disabled(timeout=10000);expect(button).to_be_enabled(timeout=30000)
    status=page.request.get('http://127.0.0.1:8767/test-mode/research-status.json').json()
    assert status['research']['status_counts']['Unsupported']>=1,status
    expect(page.get_by_text('unsupported;',exact=False).filter(visible=True).last).to_be_visible(timeout=10000)
    assert not status['research']['correction_candidates']
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    page.screenshot(path='validation/phase5a1-browser/legacy-invalid.png',full_page=True)
    Path('validation/phase5a1-browser/legacy-invalid.json').write_text(json.dumps(status,indent=2))
    print('Previously Verified negative distribution rejected under current policy; unsupported warning visible on desktop/mobile; no correction candidates')
    browser.close()
