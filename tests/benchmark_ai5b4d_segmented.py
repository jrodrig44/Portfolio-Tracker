"""Phase 5B.4D offline benchmark: single_request vs segmented_sequential. Mocked provider only; no network, no credits.
Usage: python tests/benchmark_ai5b4d_segmented.py OUTPUT.json  (run from the source tree root).
Credit figures are ILLUSTRATIVE planning estimates from owner-reported rates, never actual charges; mocked runs say nothing
about generation speed."""
import json, math, os, sys, tempfile, time
from types import SimpleNamespace
from unittest.mock import patch
import httpx
sys.path.insert(0, '.')
import ai_model_config as C
import portfolio_ai_segments as P
import portfolio_enhanced_schema as S
import portfolio_enhanced_ai as E
from portfolio_ai import run_ai_analysis
from portfolio_snapshot import capture_snapshot
from portfolio_validation import validate_financials
from portfolio_ai_enrichment import build_enrichment
from portfolio_financial_calculations import build_financial_calculations
from tests.enhancement3_fixtures import fixture, complete_response
from tests.benchmark_ai5b4a_transports import SCENARIOS, RATES, credit_estimate
from tests.test_ai5b4d_segmented import segment_payload

MODEL = 'gpt-6.2-sol'
ENV = {'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict', 'ONEMIN_AI_REASONING_EFFORT': 'low'}


def credits(segments, mult):
    total = 0
    for r in segments:
        total += credit_estimate(r['provider_counted_chars'], r['expected_output_chars'], mult)['total_credits']
    return total


def main(out):
    results = []
    def blocked(*a, **k): raise AssertionError('Live HTTP forbidden')
    with patch.object(httpx, 'post', blocked), patch.object(httpx, 'get', blocked), tempfile.TemporaryDirectory() as tmp:
        for name, count, history, missing, funds, research, long_horizon in SCENARIOS:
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
            full = complete_response(snapshot, bundle)
            validation = validate_financials(snapshot.inputs, snapshot.payload)
            row = dict(scenario=name, holdings=count)
            # Single request (strict compatible) for comparison
            def single_factory(**kw):
                return SimpleNamespace(chat_with_ai=lambda **k: SimpleNamespace(content=json.dumps(full), model=MODEL, raw_response={}, response_diagnostic={}))
            with patch.dict('os.environ', {**ENV, 'PORTFOLIO_AI_RUNTIME_DIR': tmp}):
                t = time.perf_counter()
                state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=snapshot, validation=validation, client_factory=single_factory, enhanced=True)
                single_seconds = time.perf_counter() - t
            d = state.context_diagnostics
            single_chars = d.get('provider_counted_chars'); single_rejected = bool(state.error_message and not state.integrated_result)
            row['single_request'] = dict(provider_counted_chars=single_chars, schema_chars=d.get('schema_chars'), limit=100000, rejected_locally=single_rejected,
                                         remaining_chars=100000 - single_chars if single_chars else None, local_seconds=round(single_seconds, 3))
            # Segmented
            calls = []
            def seg_factory(**kw):
                def chat(**k):
                    key = next(s['key'] for s in P.SEGMENTS if s['id'] in k['response_format']['json_schema']['schema']['properties']['segment']['enum']); calls.append(key)
                    return SimpleNamespace(content=json.dumps(segment_payload(full, key, snapshot.snapshot_id)), model=MODEL, raw_response={}, response_diagnostic={})
                return SimpleNamespace(chat_with_ai=chat)
            with patch.dict('os.environ', {**ENV, 'ONEMIN_AI_EXECUTION_STRATEGY': 'segmented_sequential', 'PORTFOLIO_AI_RUNTIME_DIR': tmp + '/' + name}):
                t = time.perf_counter()
                state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', MODEL, '', snapshot=snapshot, validation=validation, client_factory=seg_factory, enhanced=True)
                seg_seconds = time.perf_counter() - t
            d = state.context_diagnostics; segs = d.get('segments') or []
            planned = [r for r in segs]
            combined = sum(r['provider_counted_chars'] for r in planned)
            entry = dict(requests_submitted=len(calls), accepted_locally=bool(state.integrated_result), error=(state.error_message if not state.integrated_result else ''),
                segments=[dict(segment=r['segment'], request_chars=r['request_chars'], schema_chars=r['schema_chars'], provider_counted_chars=r['provider_counted_chars'],
                               remaining_chars=100000 - r['provider_counted_chars'], estimated_input_tokens=r['estimated_input_tokens'],
                               expected_output_chars=r['expected_output_chars'], completion_allowance=r['completion_allowance'], status=r['status']) for r in planned],
                largest_request_chars=max((r['provider_counted_chars'] for r in planned), default=None), combined_request_chars=combined,
                duplicated_context_overhead_chars=(combined - single_chars) if single_chars else None,
                local_workflow_seconds=round(seg_seconds, 3), holding_coverage=(state.integrated_result.get('structured_result', {}).get('enhanced_assessment', {}).get('coverage', {}) or {}).get('holding_count'),
                section_coverage=len((state.integrated_result.get('structured_result', {}).get('enhanced_assessment', {}).get('sections') or {})),
                validation_seconds=[r.get('validation_seconds') for r in planned], cross_segment_and_assembly_seconds=(d.get('execution_summary') or {}).get('cross_segment_seconds'))
            if planned:
                entry['illustrative_credits'] = dict(low=credits(planned, 0), typical=credits(planned, 1), higher=credits(planned, 3))
            if single_chars:
                est = d.get('estimated_output_chars') or 24000
                entry['single_request_illustrative_credits'] = {k: credit_estimate(single_chars, 15000 + 850 * count, m)['total_credits'] for k, m in (('low', 0), ('typical', 1), ('higher', 3))}
            row['segmented'] = entry
            results.append(row)
            print(name, 'single', single_chars, 'rejected' if single_rejected else '', '| segmented', [r['provider_counted_chars'] for r in planned], entry['error'][:90])
    output = dict(note='Offline mocked-provider benchmark. No network, no credits, no live verification; says nothing about generation speed. Credit figures are illustrative.',
        phase='5B.4D', rates_owner_reported=RATES, previous_live_request=dict(provider_counted_chars=92329, provider_seconds=120.33, outcome='HTTP 504 gateway time-out'),
        segment_allowance_rule='ceil((2.5 x expected_output_tokens + 1500) / 500) x 500, minimum 3000; expected chars A=4500, B=1500+850xholdings, C=9000',
        scenarios=results, paid_ai_requests=0)
    with open(out, 'w', encoding='utf-8') as handle: handle.write(json.dumps(output, indent=2) + '\n')


if __name__ == '__main__': main(sys.argv[1] if len(sys.argv) > 1 else 'docs/AI_ENHANCEMENT_PHASE5B4D_BENCHMARK.json')
