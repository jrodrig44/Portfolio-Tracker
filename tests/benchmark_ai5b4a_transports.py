"""Phase 5B.4A offline benchmark for both transports. Mocked provider only; no network, no credits.
Usage: python tests/benchmark_ai5b4a_transports.py OUTPUT.json  (run from the source tree root).
Credit figures are ILLUSTRATIVE planning estimates from owner-reported rates, never actual charges."""
import json, math, sys, time
from types import SimpleNamespace
from unittest.mock import patch
import httpx
sys.path.insert(0, '.')
import ai_model_config as C
import portfolio_enhanced_schema as S
import portfolio_enhanced_ai as E
from portfolio_ai import run_ai_analysis
from portfolio_ai_response import validate_response
from portfolio_snapshot import capture_snapshot
from portfolio_validation import validate_financials
from portfolio_ai_enrichment import build_enrichment
from portfolio_financial_calculations import build_financial_calculations
from tests.enhancement3_fixtures import fixture, complete_response

# Owner-reported GPT-6.2 Sol planning rates (credits per ~500-word page). Not hardcoded into the application.
RATES = dict(input_credits_per_page=4002, output_credits_per_page=20010, words_per_page=500, words_per_token=0.75)
TRANSPORTS = {'unified_chat': {'ONEMIN_AI_TRANSPORT': 'unified_chat'},
              'openai_compatible': {'ONEMIN_AI_TRANSPORT': 'openai_compatible', 'ONEMIN_AI_STRUCTURED_OUTPUT': 'json_schema_strict',
                                    'ONEMIN_AI_REASONING_EFFORT': 'low', 'ONEMIN_AI_MAX_COMPLETION_TOKENS': '16000'}}
SCENARIOS = (('eleven_holdings', 11, 3, False, False, 0, False), ('forty_holdings', 40, 3, False, False, 0, False),
             ('hundred_holdings', 100, 3, False, False, 0, False), ('extensive_history', 11, 5000, False, False, 0, False),
             ('extensive_research', 40, 3, False, False, 80, False), ('missing_financial_inputs', 11, 3, True, False, 0, False),
             ('partial_fund_coverage', 11, 3, False, True, 0, False), ('complete_phase2_calculations', 11, 3, False, False, 0, True))


def credit_estimate(input_chars, output_chars, reasoning_multiple):
    """Illustrative only. Tokens ~ chars/4; words ~ tokens*0.75; credits = pages * rate. Reasoning is billed as output."""
    def credits(tokens, rate):
        return tokens * RATES['words_per_token'] / RATES['words_per_page'] * rate
    in_tokens = input_chars / 4; out_tokens = output_chars / 4 * (1 + reasoning_multiple)
    total = credits(in_tokens, RATES['input_credits_per_page']) + credits(out_tokens, RATES['output_credits_per_page'])
    return dict(input_credits=round(credits(in_tokens, RATES['input_credits_per_page'])), output_credits=round(credits(out_tokens, RATES['output_credits_per_page'])),
                total_credits=round(total), analyses_per_million_credits=round(1_000_000 / total, 2))


def reservation(max_tokens, input_chars):
    """Documented behaviour: credits are reserved for input plus MAXIMUM output, then settled on actual usage."""
    return round(credit_estimate(input_chars, 0, 0)['input_credits'] + max_tokens * RATES['words_per_token'] / RATES['words_per_page'] * RATES['output_credits_per_page'])


def main(out):
    results = []
    def blocked(*a, **k): raise AssertionError('Live HTTP forbidden')
    with patch.object(httpx, 'post', blocked), patch.object(httpx, 'get', blocked):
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
            content = json.dumps(complete_response(snapshot, bundle), separators=(',', ':'))
            row = dict(scenario=name, holdings=count, simulated_response_chars=len(content), simulated_response_utf8_bytes=len(content.encode()), transports={})
            for transport, env in TRANSPORTS.items():
                calls = []
                def factory(**kw):
                    def chat(**k):
                        calls.append(k); return SimpleNamespace(content=content, model='gpt-6.2-sol', raw_response={}, response_diagnostic={})
                    return SimpleNamespace(chat_with_ai=chat)
                started = time.perf_counter()
                with patch.dict('os.environ', env):
                    state = run_ai_analysis(snapshot.payload, 'Comprehensive Portfolio Review', 'gpt-6.2-sol' if transport != 'unified_chat' else 'gpt-4o-mini', '',
                        snapshot=snapshot, validation=validate_financials(snapshot.inputs, snapshot.payload), client_factory=factory, enhanced=True)
                d = state.context_diagnostics
                sent = calls[0] if calls else None
                schema_chars = len(S.serialized(sent['response_format'])) if sent and sent.get('response_format') else 0
                counted = (len(sent['prompt']) + schema_chars) if sent else None
                limit = C.REQUEST_LIMIT_CHARS[transport]
                entry = dict(sent_to_mock_provider=bool(calls), locally_rejected_before_transport=not calls, error=(state.error_message + ' ' + str(getattr(state, 'error_detail', '') or '')).strip() if not calls else '',
                    prompt_chars=len(sent['prompt']) if sent else d.get('request_chars'), schema_chars=schema_chars, provider_counted_chars=counted,
                    request_limit_chars=limit, remaining_chars=(limit - counted) if counted is not None else None, prompt_utf8_bytes=len(sent['prompt'].encode()) if sent else None,
                    estimated_input_tokens=math.ceil(counted / 4) if counted else None,
                    components=dict(d.get('components') or {}),
                    accepted_after_local_validation=bool(state.integrated_result), elapsed_seconds=round(time.perf_counter() - started, 3),
                    within_preferred_85k=(counted is not None and counted <= 85_000))
                if counted:
                    est_out = d.get('estimated_output_chars') or len(content)
                    entry['illustrative_credit_estimates_gpt_6_2_sol'] = dict(
                        low_visible_output_only=credit_estimate(counted, est_out, 0), typical_reasoning_1x=credit_estimate(counted, est_out, 1), higher_reasoning_3x=credit_estimate(counted, est_out, 3))
                    if transport == 'openai_compatible': entry['illustrative_reservation_at_16000_max_tokens'] = reservation(16000, counted)
                row['transports'][transport] = entry
            results.append(row)
    output = dict(note='Offline mocked-provider benchmark. No network, no credits, no live verification. Credit figures are illustrative planning estimates, not charges.',
        phase='5B.4A', rates_owner_reported=RATES, credit_basis='tokens ~ chars/4; words ~ tokens*0.75; credits = words/500 * rate per page. Reasoning tokens billed as output. Reservation uses max_completion_tokens.',
        scenarios=results, paid_ai_requests=0)
    with open(out, 'w', encoding='utf-8') as handle: handle.write(json.dumps(output, indent=2) + '\n')
    for r in results:
        print(r['scenario'], {t: (v['provider_counted_chars'], v['locally_rejected_before_transport']) for t, v in r['transports'].items()})


if __name__ == '__main__': main(sys.argv[1] if len(sys.argv) > 1 else 'docs/AI_ENHANCEMENT_PHASE5B4A_BENCHMARK.json')
