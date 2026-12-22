"""Isolated synthetic host for the actual Phase 4 component; no production imports."""
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
fixture_storage=tempfile.TemporaryDirectory(prefix='pt-enhancement4-ui-')
os.environ['NICEGUI_STORAGE_PATH']=fixture_storage.name
os.environ.pop('ONEMIN_AI_API_KEY',None)
os.environ['PORTFOLIO_PUBLIC_RESEARCH_ENABLED']='false'
import httpx
def blocked(*a,**kw): raise AssertionError('External HTTP forbidden in synthetic UI host')
httpx.get=blocked;httpx.post=blocked
from nicegui import ui,app
from tests.test_enhancement4_presentation import assessment
from portfolio_ai_presentation import build_view,export_markdown,export_filename
from nicegui_app.ai_assessment_ui import render_assessment

fixtures={}
for count in (11,40,100):
    result,_=assessment(count)
    fixtures[str(count)]=build_view(result.integrated_result,result.result_markdown,freshness='current')
result,_=assessment(11,missing=True)
fixtures['missing']=build_view(result.integrated_result,result.result_markdown,freshness='outdated')
fixtures['legacy']=build_view({},'Fictional historical assessment. Enhanced data was not captured.')
counters={'requests':0}
@app.get('/fixture-status')
def status(): return counters

@ui.page('/')
def page():
    state={};selected={'value':fixtures['11']}
    dark=ui.dark_mode(value=False)
    ui.label('Synthetic Phase 4 assessment validation').classes('text-xl font-semibold')
    ui.label('Isolated component host; no production connection and no live provider.').classes('text-sm')
    with ui.row().classes('w-full flex-wrap'):
        choice=ui.select(list(fixtures),value='11',label='Synthetic assessment').classes('w-full sm:w-64')
        ui.button('Run AI Analysis',on_click=lambda:counters.update(requests=counters['requests']+1)).classes('min-h-11')
        notice=ui.label('')
        ui.button('Simulate failed request',on_click=lambda:notice.set_text('Failed. Previous successful assessment remains displayed.')).classes('min-h-11')
        def download(): ui.download(export_markdown(selected['value']).encode('utf-8'),export_filename(selected['value']))
        ui.button('Download Markdown',on_click=download).classes('min-h-11')
        ui.button('Toggle test theme',on_click=dark.toggle).classes('min-h-11')
    body=ui.column().classes('w-full min-w-0 max-w-full')
    def render():
        body.clear()
        with body: render_assessment(selected['value'],state)
    def change(e): selected['value']=fixtures[e.value];render()
    choice.on_value_change(change)
    ui.button('Ordinary refresh',on_click=render).classes('min-h-11')
    render()

if __name__=='__main__':
    ui.run(host='127.0.0.1',port=8784,show=False,reload=False,title='Synthetic Phase 4 validation',storage_secret='fictional-fixture-only')
