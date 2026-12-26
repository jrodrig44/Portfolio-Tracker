"""Fictional enhanced response fixtures; no live data or providers."""
import copy
from pathlib import Path
import tempfile
from nicegui_app.services.calculations import metrics_frame
from portfolio_export import build_export_payload
from portfolio_snapshot import capture_snapshot
from portfolio_ai_enrichment import build_enrichment
from portfolio_ai_response import response_template
from portfolio_enhanced_ai import build_bundle, SECTIONS, NOTES, GROUPS, reference_candidates, REFERENCE_REQUIRED

NOW='2026-12-01T12:00:00+00:00'
PROFILE=dict(primary_goal='Fictional dividend growth objective',risk_tolerance='Moderate',investment_horizon_years=13,
             regular_biweekly_contribution=120,espp_biweekly_contribution=50,espp_discount_pct=10,employer_stock_ticker='EMP')


def fixture(count=11, *, missing=False, history=3, funds=False, contributions=None, objective=None):
    """``contributions`` (v2.3.5): optional per-row current regular biweekly contributions; ``objective``: optional investment objective text."""
    rows=[dict(ticker='EMP' if i==0 else f'SYN{i:02}',company_name='Fictional employer' if i==0 else 'Fictional investment '+chr(65+i%26),
        shares=10,amount_invested=800,current_price=None if missing and i%3==0 else 100,
        annual_div_per_share=None if missing and i%3==0 else 4,sector='Technology',asset_type='ETF' if funds and i else 'Stock',
        employer_stock=i==0,espp_enabled=i==0,**({'regular_biweekly_contribution':contributions[i]} if contributions else {})) for i in range(count)]
    from datetime import datetime,timedelta
    history_rows=[dict(history_date=(datetime(2026,12,1)-timedelta(days=history-i)).date().isoformat(),portfolio_value=1000+i) for i in range(history)]
    with tempfile.TemporaryDirectory() as directory:
        payload=build_export_payload(rows,metrics_frame(rows),portfolio_db_path=Path(directory)/'unused.db',external_context={'investor_profile':{**PROFILE,**({'primary_goal':objective} if objective else {})}},
            hd_historical_context={},history=history_rows,generated_at=NOW)
    payload['holding_weight_unit']='fraction'   # the marker production prepare_snapshot sets; its validator needs it for fractional weights
    payload['ai_context_enrichment']=build_enrichment(payload)
    snapshot=capture_snapshot(rows,payload,dict(analysis_type='Comprehensive Portfolio Review',model='gpt-4o-mini',instructions=''))
    return rows,metrics_frame(rows),snapshot


def complete_response(snapshot, bundle=None):
    bundle=bundle or build_bundle(snapshot.payload,snapshot.snapshot_id)
    data=response_template(snapshot.snapshot_id,enhanced=True)
    result=data['enhanced_assessment']
    summaries={
        'executive_summary':'The supplied portfolio supports a contribution-led review, subject to issuer evidence and current-source checks.',
        'portfolio_health':'Use the official component scores to distinguish concentration concerns from missing evidence; the scores are tracker heuristics.',
        'individual_holdings':'Every supplied holding is reviewed below with application-owned facts and separate interpretations.',
        'asset_specific_analysis':'Apply issuer cash-flow criteria to stocks and holdings, expenses and distribution methodology to funds; unsupported metrics remain unavailable.',
        'dividend_sustainability':'Current income is an annualized estimate. Verify coverage and event status before treating it as dependable.',
        'diversification_exposure':'Review direct weights separately from unverified indirect company overlap; missing fund data does not establish zero overlap.',
        'employer_espp':'Separate discounted payroll participation from the decision to retain accumulated employer shares. Tax and plan details require verification.',
        'historical_performance':'Nominal account-value changes include deposits; contribution-adjusted returns and benchmarks are not established by this history.',
        'stress_testing':'Price shocks and income reductions are independent hypotheses. Unsupported rate sensitivity remains unavailable, rather than a complete estimate.',
        'long_term_projections':'Compare the supplied scenario assumptions, contribution streams, reinvestment and real purchasing power; projected outcomes are not guaranteed.',
        'snowball_milestones':'The linear Snowball model and compounded income milestones answer different questions; unavailable crossing dates remain unavailable.',
        'contribution_optimization':'Keep the discretionary budget separate from employer payroll and condition any allocation on source-quality checks.',
        'investment_opportunities':'Prioritize existing positions and verified issuer research before adding unsupported securities.',
        'prioritized_action_plan':'Verify source inputs first, then review issuer coverage, fund overlap, concentration and assumptions over the stated review periods.',
        'data_quality_limitations':'Application arithmetic, cached financial information, hypothetical scenarios and AI interpretations have different evidential status.',
    }
    for name in SECTIONS:
        availability=bundle['availability'][name]
        status='PARTIAL' if availability=='AVAILABLE' else availability
        result['sections'][name]=dict(status=status,summary=summaries[name],evidence_ids=['app:portfolio'] if status=='PARTIAL' else [],
                                     numerical_references=[],limitations=['Source freshness, issuer fundamentals or indirect coverage remain incomplete.'])
    result['sections']['executive_summary'].update(
        strengths=['A separate regular investment budget is configured.','All supplied holdings remain available for review.','Local scenario calculations make assumptions explicit.'],
        concerns=['Issuer cash-flow evidence needs verification.','Indirect company overlap remains uncertain.','Hypothetical growth cannot establish future reliability.'])
    for name in REFERENCE_REQUIRED:
        # Quantitative sections cite one eligible structured reference when evidence exists.
        candidates=reference_candidates(bundle,name)
        if candidates and result['sections'][name]['status']=='PARTIAL':
            identity,field=('app:portfolio','portfolio_value') if ('app:portfolio','portfolio_value') in candidates and name=='executive_summary' else candidates[0]
            row=result['sections'][name]
            row['evidence_ids']=sorted({*row['evidence_ids'],identity})
            row['numerical_references']=[dict(evidence_id=identity,field=field)]
    result['holdings']=[]
    for row in bundle['inventory']:
        notes=dict(purpose='Review its role using the supplied classification.',fundamentals='Issuer financial coverage needs verification.',
                   dividend_sustainability='Confirm issuer coverage and current dividend events.',dividend_growth='Verified dividend-growth history is incomplete.',
                   valuation='No unsupported valuation target is inferred.',risk='Monitor concentration and source-quality uncertainty.',
                   alignment='Check compatibility with the saved income objective.',action_reason='Verify issuer evidence before changing exposure.')
        result['holdings'].append(dict(ticker=row['ticker'],action='MONITOR',confidence='LOW',evidence_ids=[row['evidence_id']],notes=notes,
            strengths=['Its current portfolio contribution is locally visible.'],weaknesses=['Fundamental support needs further verification.'],limitations=['Issuer fundamentals and quote freshness are not independently established.']))
    candidate=next((r for r in bundle['inventory'] if r['ticker']!=bundle['profile'].get('employer_stock_ticker')),None)
    budget=bundle['profile'].get('regular_biweekly_contribution')
    entries=[]
    if candidate and budget:
        entries=[dict(ticker=candidate['ticker'],percent=100.0,reason='Keep discretionary purchases separate from employer payroll, subject to source checks.',
            expected_benefit='Maintain a distinct nonemployer contribution stream.',risks='Issuer quality and valuation remain uncertain.',evidence_ids=[candidate['evidence_id']])]
    result['allocations']=dict(primary=dict(status='UNAVAILABLE' if budget is None else 'PROPOSED',mode='percent',
        explanation='Subject any discretionary purchase to issuer and market-source verification.',entries=entries),alternatives=[])
    actions=[('Verify captured financial inputs.','Source validity precedes allocation decisions.'),('Review issuer cash-flow coverage.','Assess dividend durability with source evidence.'),
             ('Inspect verified fund holdings.','Do not infer overlap from missing disclosures.'),('Review contribution concentration.','Keep payroll and discretionary streams separate.'),
             ('Revisit scenario assumptions.','Long-term hypotheses require periodic review.')]
    result['actions']=[]
    for index,group in enumerate(GROUPS):
        result['actions'].append(dict(id='action_'+chr(97+index),group=group,consideration=actions[index][0],reasoning=actions[index][1],
            expected_benefit='Improve the evidence available for future decisions.',downside='Research can delay a discretionary change.',priority='HIGH' if index==0 else 'MONITOR',
            dependencies=['Obtain sufficiently current verified inputs.'],evidence_ids=['app:portfolio'],numerical_references=[]))
    result['first_action_id']='action_a'
    result['completion']=True
    return data
