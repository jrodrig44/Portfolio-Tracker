"""Independent acceptance of source decisions and published change arithmetic."""
from decimal import Decimal
from datetime import datetime
from dataclasses import replace
from research_evidence import Evidence,decimal_value
from research_temporal import available_facts


def validate_resolution(original,effective,audit,research,yahoo_facts,now,bindings=None,calculation_validation=None,as_of=None):
    """Inspect actual evidence/inputs, never invoke the production resolver.

    Existing independent portfolio validation reconstructs income, allocation and
    all seven Health scores. These extra checks protect source authority and the
    original/effective change ledger itself, including forged adjustment targets.
    """
    evidence={f.evidence_id:f for f in available_facts([Evidence(**f) for f in research.get('facts',[])],as_of=as_of,now=now)}
    sources={r['ticker']:r for r in original.inputs}
    findings=[];counts={'PASS':0,'FAIL':0}
    def check(name,condition):
        status='PASS' if condition else 'FAIL';counts[status]+=1
        if not condition:findings.append(dict(metric=name,status=status))
    # Expired status is not current verification. Only an originally verified,
    # still semantically valid suspension may support the unresolved zero barrier.
    for raw in research.get('facts',[]):
        f=Evidence(**raw)
        from research_evidence import current_evidence
        if (f.status=='Verified' or f.status=='Stale' and f.event_verified_at==f.retrieved_at) and f.metric=='distribution_status' and f.value=='suspended' and f.effective_date<=(as_of or now.date()).isoformat() and all(v<=(as_of or now.date()).isoformat() for v in (f.publication_date,f.announcement_date,f.declaration_date) if v) and current_evidence(f,now).status=='Stale' and current_evidence(replace(f,status='Verified'),datetime.fromisoformat(f.retrieved_at)).status=='Verified':evidence[f.evidence_id]=f
    for d in audit['decisions']:
        if not d['applied']:continue
        key=d['ticker']+':'+d['field'];refs=[evidence.get(ref) for ref in d['evidence_ids']]
        check(key+':authority',bool(refs) and all(f is not None and f.source_type=='issuer' and f.source_tier==1 and f.ticker==d['ticker'] for f in refs))
        check(key+':target',d['field'] in ('effective_annual_div_per_share','sector','asset_type','fund_sector_weights'))
        if not all(refs):continue
        from financial_source_resolution import official_binding_matches
        check(key+':reviewed_binding',all(official_binding_matches(f,bindings or {}) for f in refs))
        check(key+':identity',len({(f.instrument_id,f.share_class,f.currency) for f in refs})==1)
        if d['field']=='effective_annual_div_per_share':
            check(key+':override',sources[d['ticker']].get('dividend_mode') == 'automatic' or sources[d['ticker']].get('annual_div_per_share') is None)
            payments=[f for f in refs if f.metric in ('dividend_per_share','distribution_per_share')]
            frequencies=[f for f in refs if f.metric=='dividend_frequency']
            valid=bool(payments and frequencies)
            for f in payments:
                check(key+':recurring',f.measurement=='declared' and f.security_type in ('stock','reit') and f.distribution_kind in ('ordinary','reit_distribution'))
                for frequency in frequencies:
                    count={'monthly':12,'quarterly':4,'semiannual':2,'annual':1}.get(frequency.value)
                    check(key+':annualization',count is not None and abs(decimal_value(f.value)*count-Decimal(str(d['effective_value'])))<Decimal('.00000001'))
                    check(key+':frequency_basis',(frequency.effective_date,frequency.adjustment,frequency.distribution_kind)==(f.effective_date,f.adjustment,f.distribution_kind))
            event=d.get('dividend_event',{})
            suspension=event.get('event_type') in ('suspension','unresolved_after_suspension')
            if suspension:
                valid=any(f.metric=='distribution_status' and f.value=='suspended' for f in refs) and Decimal(str(d['effective_value']))==0
            check(key+':required_records',valid)
            if d['category']=='B' and not (suspension or event.get('status')=='Reinstated' or Decimal(str(d['effective_value']))==0):
                candidates=[y for y in available_facts(yahoo_facts,as_of=as_of,now=now) if y.ticker==d['ticker'] and y.metric=='annual_dividend_per_share' and y.measurement=='forward_annualized' and y.source_organization=='Yahoo Finance' and y.source_tier==2]
                check(key+':superseding',bool(candidates) and all(any(y.instrument_id==f.instrument_id and y.share_class==f.share_class and y.currency==f.currency and y.adjustment==f.adjustment and y.distribution_kind==f.distribution_kind and y.effective_date<f.declaration_date and f.publication_date and y.effective_date<f.publication_date for y in candidates) for f in payments))
        elif d['field'] in ('sector','asset_type'):
            old=sources[d['ticker']].get(d['field'])
            check(key+':missing_input',str(old or '').lower() in ('','unknown','unclassified','none','nan','other'))
            mapping={'stock':'Stock','reit':'REIT','equity_etf':'ETF','option_income_etf':'ETF','bond_fund':'Bond Fund'}
            values={mapping.get(f.value) if d['field']=='asset_type' else f.value for f in refs}
            check(key+':classification_value',values=={d['effective_value']})
        elif d['field']=='fund_sector_weights':
            check(key+':no_existing_weights',not original.payload['validation_context']['fund_weights'].get(d['ticker']))
            expected={f.subject_id:float(f.value) for f in refs}
            observed=effective.payload['validation_context']['fund_weights'].get(d['ticker'])
            check(key+':disclosed_weights',expected==observed and len(expected)==len(refs) and sum(Decimal(f.value) for f in refs)<=1)
            check(key+':summary_weights',expected=={k:float(v) for k,v in d['effective_value'].items()})
    from dividend_event_validation import validate_dividend_choices
    validate_dividend_choices(original,effective,audit,research,bindings,now,as_of or now.date(),check)
    for field in ('shares','amount_invested','current_price','annual_div_per_share','regular_biweekly_contribution','espp_biweekly_contribution','special_contribution'):
        left={r['ticker']:r.get(field) for r in original.inputs};right={r['ticker']:r.get(field) for r in effective.inputs}
        check('protected:'+field,left==right)
    for field,record in audit['changes'].items():
        delta=Decimal(str(effective.payload['totals'][field]))-Decimal(str(original.payload['totals'][field]))
        check('change:'+field,abs(delta-Decimal(str(record['difference'])))<Decimal('.000001'))
        check('change_values:'+field,record['original']==original.payload['totals'][field] and record['effective']==effective.payload['totals'][field])
    for key,record in audit['health_components'].items():
        check('health_change:'+key,abs(Decimal(str(record['effective']))-Decimal(str(record['original']))-Decimal(str(record['difference'])))<Decimal('.000001'))
        check('health_values:'+key,record['original']==original.payload['health_score']['subscores'][key] and record['effective']==effective.payload['health_score']['subscores'][key])
    overall=audit['health_overall']
    check('overall_health_values',overall['original']==original.payload['health_score']['health_score'] and overall['effective']==effective.payload['health_score']['health_score'] and abs(overall['effective']-overall['original']-overall['difference'])<.000001)
    positions={r['ticker']:r for r in effective.payload['holdings']}
    for row in (calculation_validation or {}).get('insights_basis',[]):
        if row.get('market_value') is not None:
            positions[row['ticker']]={**positions.get(row['ticker'],next((r for r in effective.inputs if r['ticker']==row['ticker']),{})),'market_value':row['market_value']}
    for record in audit['exposure']['exposures']:
        check('combined_exposure',abs(Decimal(record['direct_value'])+Decimal(record['indirect_value'])-Decimal(record['combined_value']))<Decimal('.000001'))
        refs=[evidence.get(ref) for ref in record['evidence_ids']]
        expected=sum((Decimal(str(positions[f.ticker]['market_value']))*Decimal(f.value) for f in refs if f and f.ticker in positions and f.metric=='holding_weight' and f.subject_id==record['security_id'] and f.effective_date==record['as_of']),Decimal(0))
        check('indirect_exposure',abs(expected-Decimal(record['indirect_value']))<Decimal('.000001'))
        direct_tickers={t for b in (bindings or {}).values() for t,i in b.get('instruments',{}).items() if i.get('instrument_id')==record['security_id'] and t in positions and positions[t].get('asset_type') in ('Stock','REIT')}
        direct=sum((Decimal(str(positions[t]['market_value'])) for t in direct_tickers),Decimal(0))
        check('direct_exposure',abs(direct-Decimal(record['direct_value']))<Decimal('.000001'))
    for record in audit['exposure']['datasets']:
        value=Decimal(str(positions[record['ticker']]['market_value']))
        check('unresolved_fund_value',abs(value*(1-Decimal(record.get('resolved_fraction','0')))-Decimal(record['unresolved_value']))<Decimal('.000001'))
    for record in audit.get('geographic_exposure',{}).get('funds',[]):
        check('geographic_residual',abs(Decimal(record['resolved_value'])+Decimal(record['unresolved_value'])-Decimal(str(positions[record['ticker']]['market_value'])))<Decimal('.000001'))
        refs=[evidence.get(ref) for ref in record['evidence_ids']]
        expected=sum((Decimal(str(positions[record['ticker']]['market_value']))*Decimal(f.value) for f in refs if f and f.ticker==record['ticker'] and f.metric=='geographic_weight' and f.effective_date==record['disclosure_date']),Decimal(0))
        check('geographic_disclosed_value',abs(expected-Decimal(record['resolved_value']))<Decimal('.000001'))
    return dict(verified=counts['FAIL']==0,findings=findings,summary=counts,policy_version='5B.3')
