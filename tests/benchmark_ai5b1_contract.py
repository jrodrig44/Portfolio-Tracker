"""Phase 5B.1 offline prompt-structure benchmark. Mocked provider only; no network, no credits.
Usage: python tests/benchmark_ai5b1_contract.py OUTPUT.json  (run from a source tree root)."""
import json, math, sys, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
sys.path.insert(0, '.')
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import validate_response
from portfolio_snapshot import capture_snapshot
from portfolio_validation import validate_financials
import portfolio_enhanced_ai as E
from portfolio_ai_enrichment import build_enrichment
from portfolio_financial_calculations import build_financial_calculations
from tests.enhancement3_fixtures import fixture, complete_response


def main(out):
    results = []
    def blocked(*a, **k): raise AssertionError('Live HTTP forbidden')
    with patch.object(httpx, 'post', blocked), patch.object(httpx, 'get', blocked):
        for name, count, history, missing, funds, research, long_horizon in (
                ('eleven_holdings', 11, 3, False, False, 0, False), ('forty_holdings', 40, 3, False, False, 0, False),
                ('hundred_holdings', 100, 3, False, False, 0, False), ('extensive_history', 11, 5000, False, False, 0, False),
                ('extensive_research', 40, 3, False, False, 80, False), ('missing_financial_inputs', 11, 3, True, False, 0, False),
                ('partial_fund_coverage', 11, 3, False, True, 0, False), ('complete_phase2_calculations', 11, 3, False, False, 0, True)):
            rows, metrics, snapshot = fixture(count, missing=missing, history=history, funds=funds)
            payload = snapshot.payload
            if research:
                payload['supplemental_investment_intelligence'] = [dict(ticker=rows[i % count]['ticker'], source_type='persisted_supplemental_research', enrolled=True,
                    last_success_at='2026-12-01T00:00:00+00:00', research_summary='Fictional cached interpretation, not verified evidence. ' * 50) for i in range(research)]
            if long_horizon:
                payload['investor_profile']['investment_horizon_years'] = 100
                payload['financial_calculations'] = build_financial_calculations(rows, metrics, payload['investor_profile'], as_of=payload['snapshot_timestamp'], external=payload['external_context'], export_assumptions=payload['export_assumptions'])
            if research or long_horizon:
                payload['ai_context_enrichment'] = build_enrichment(payload)
                snapshot = capture_snapshot(rows, payload, {'model': 'gpt-4o-mini'})
            bundle = E.build_bundle(snapshot.payload, snapshot.snapshot_id, source_inputs=snapshot.inputs)
            response = complete_response(snapshot, bundle)
            content = json.dumps(response, separators=(',', ':'))
            measured = {}
            validated = validate_response(content, snapshot.snapshot_id, {r['ticker'] for r in rows}, enhanced_bundle=bundle, require_enhanced=True, metrics=measured)
            calls = []
            def factory(**kw):
                def chat(**k):
                    calls.append(1); return SimpleNamespace(content=content, model='gpt-4o-mini')
                return SimpleNamespace(chat_with_ai=chat)
            state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', 'gpt-4o-mini', '', snapshot=snapshot,
                validation=validate_financials(snapshot.inputs, snapshot.payload), client_factory=factory, enhanced=True)
            d = state.context_diagnostics
            results.append(dict(scenario=name, holdings=count, complete_prompt_chars=d.get('request_chars'), estimated_input_tokens=d.get('estimated_request_tokens'),
                response_template_chars=d.get('response_template_chars'), system_prompt_chars=d.get('system_prompt_chars'),
                instruction_chars=len(E.CONTRACT_INSTRUCTIONS) + (d.get('analysis_contract_chars') or 0),
                eligible_reference_chars=d.get('eligible_reference_chars', 0), completion_checklist_chars=d.get('completion_checklist_chars', 0),
                evidence_manifest_chars=d.get('analysis_evidence_chars'), validation_findings_chars=d.get('validation_after_chars'),
                estimated_response_chars_required=d.get('estimated_output_chars'), simulated_response_bytes=len(content.encode()),
                holding_coverage=validated['enhanced_assessment']['coverage']['holding_count'],
                required_section_coverage=len(validated['enhanced_assessment']['sections']),
                remaining_request_chars=120000 - (d.get('request_chars') or 0), mock_provider_attempts=len(calls),
                response_parsing_seconds=round(measured['response_parsing_seconds'], 6), response_validation_seconds=round(measured['response_validation_seconds'], 6),
                locally_rejected=bool(state.error_message), error=state.error_message))
    Path(out).write_text(json.dumps(results, indent=1), encoding='utf-8')
    for r in results: print(r['scenario'], r['complete_prompt_chars'], r['response_template_chars'], r['mock_provider_attempts'], r['locally_rejected'], r['error'])


if __name__ == '__main__':
    main(sys.argv[1])
