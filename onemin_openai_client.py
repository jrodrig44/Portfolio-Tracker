"""1min.AI OpenAI-compatible chat-completions transport (non-streaming, exactly one POST, no retries).

Documented at https://docs.1min.ai/docs/api/openai-compatible : base URL https://api.1min.ai/openai/v1,
Authorization: Bearer <1min.AI key> (not an OpenAI key), POST /chat/completions. Only documented request fields
are used. Upstream retries do not exist here by construction: one httpx.post per call, never repeated.
Hidden reasoning text (reasoning_content) is never stored or returned; only token counts are retained.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

import httpx
from ai_model_config import OPENAI_COMPATIBLE_PATH, OPENAI_MAX_OUTPUT_TOKENS, REASONING_EFFORTS
from network_diagnostics import diagnostic, network_operation
from onemin_ai_client import (
    ONEMIN_AI_DEFAULT_BASE_URL, ONEMIN_AI_DEFAULT_CONNECT_TIMEOUT_SECONDS, ONEMIN_AI_DEFAULT_READ_TIMEOUT_SECONDS,
    OneMinAIAuthenticationError, OneMinAIChatResult, OneMinAIConfigError, OneMinAIConnectionError,
    OneMinAIInsufficientCreditsError, OneMinAIRateLimitError, OneMinAIResponseError, OneMinAITimeoutError,
    OneMinAIUnsupportedModelError, OneMinAIError, normalize_base_url, sanitize_timeout_seconds,
    _sanitize_provider_message, OneMinAIGatewayTimeoutError, GATEWAY_TIMEOUT_STATUSES, transport_failure,
)

SYSTEM_LABEL = 'SYSTEM INSTRUCTIONS:\n'
USER_LABEL = '\n\nUSER REQUEST:\n'
_FINISH_TRUNCATED = ('length',)
_FINISH_FILTERED = ('content_filter',)


def prompt_to_messages(prompt: str) -> list[dict[str, str]]:
    """Inverse of messages_to_prompt for the application's own two-part prompt; otherwise one user message."""
    if prompt.startswith(SYSTEM_LABEL) and USER_LABEL in prompt:
        system, user = prompt[len(SYSTEM_LABEL):].split(USER_LABEL, 1)
        if system.strip() and user.strip(): return [dict(role='system', content=system), dict(role='user', content=user)]
    return [dict(role='user', content=prompt)]


def build_request_body(*, model: str, prompt: str, response_format: dict | None = None, reasoning_effort: str | None = None,
                       max_completion_tokens: int | None = None) -> dict[str, Any]:
    """Only documented fields. temperature/top_p are omitted (documented as unsupported for reasoning models);
    store=false is documented as required; n defaults to the required 1 and is not sent."""
    body: dict[str, Any] = dict(model=model, messages=prompt_to_messages(prompt), stream=False, store=False)
    if response_format is not None: body['response_format'] = response_format
    if reasoning_effort is not None:
        if reasoning_effort not in REASONING_EFFORTS: raise OneMinAIConfigError('Unsupported reasoning effort.')
        body['reasoning_effort'] = reasoning_effort
    if max_completion_tokens is not None:
        if not 1 <= int(max_completion_tokens) <= OPENAI_MAX_OUTPUT_TOKENS: raise OneMinAIConfigError('max_completion_tokens is outside the documented range.')
        body['max_completion_tokens'] = int(max_completion_tokens)
    return body


def provider_counted_characters(body: dict) -> int:
    """Documented counting rule: message text plus schemas and tool definitions (not JSON escaping)."""
    total = sum(len(m.get('content') or '') for m in body.get('messages', []))
    for key in ('response_format', 'tools'):
        if key in body: total += len(json.dumps(body[key], separators=(',', ':'), ensure_ascii=False))
    return total


@dataclass(slots=True)
class OneMinOpenAIClient:
    api_key: str | None = None
    base_url: str = ONEMIN_AI_DEFAULT_BASE_URL
    timeout_seconds: float = ONEMIN_AI_DEFAULT_READ_TIMEOUT_SECONDS
    connect_timeout_seconds: float = ONEMIN_AI_DEFAULT_CONNECT_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        import os
        self.base_url = normalize_base_url(self.base_url)
        if self.api_key is None: self.api_key = os.environ.get('ONEMIN_AI_API_KEY')
        self.timeout_seconds = sanitize_timeout_seconds(self.timeout_seconds, ONEMIN_AI_DEFAULT_READ_TIMEOUT_SECONDS)
        self.connect_timeout_seconds = sanitize_timeout_seconds(self.connect_timeout_seconds, ONEMIN_AI_DEFAULT_CONNECT_TIMEOUT_SECONDS)

    @property
    def has_api_key(self) -> bool: return bool(str(self.api_key or '').strip())

    @property
    def chat_url(self) -> str: return f'{self.base_url}{OPENAI_COMPATIBLE_PATH}'

    def chat_with_ai(self, *, model: str, prompt: str, web_search: bool = False, response_format: dict | None = None,
                     reasoning_effort: str | None = None, max_completion_tokens: int | None = None) -> OneMinAIChatResult:
        model_id = str(model or '').strip()
        if not self.has_api_key: raise OneMinAIConfigError('ONEMIN_AI_API_KEY is missing.')
        if not model_id: raise OneMinAIConfigError('No 1min.AI model was selected.')
        if not str(prompt or '').strip(): raise OneMinAIConfigError('The 1min.AI prompt is empty.')
        if web_search: raise OneMinAIConfigError('Web search is not available on the OpenAI-compatible endpoint.')
        body = build_request_body(model=model_id, prompt=prompt, response_format=response_format, reasoning_effort=reasoning_effort,
                                  max_completion_tokens=max_completion_tokens)
        timeout = httpx.Timeout(timeout=self.timeout_seconds, connect=self.connect_timeout_seconds, read=self.timeout_seconds, write=self.timeout_seconds)
        try:
            with network_operation('onemin_openai_http'):
                # Exactly one POST. No loop, no SDK, no fallback model/transport.
                response = httpx.post(self.chat_url, headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {self.api_key}'}, json=body, timeout=timeout)
                diagnostic('onemin_openai_http_status', http_status=response.status_code)
        except httpx.RequestError as exc: raise transport_failure(exc) from exc
        request_id = str(response.headers.get('x-request-id') or '')[:100]
        if response.is_error: raise _map_error(response.status_code, _error_payload(response), self.api_key, request_id)
        if len(response.content) > 1_000_000: raise OneMinAIResponseError('1min.AI response exceeded the local transport size limit.')
        try: data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise OneMinAIResponseError('1min.AI returned invalid JSON.', diagnostic={'http_status': response.status_code}) from exc
        return parse_completion(data, model_id, response.status_code, request_id)


def _usage(data: dict) -> dict[str, Any]:
    """Request-scoped token counts only. Credits are not part of the documented response and are never fabricated."""
    usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
    out: dict[str, Any] = {}
    for source, target in (('prompt_tokens', 'actual_input_tokens'), ('completion_tokens', 'actual_output_tokens'), ('total_tokens', 'actual_total_tokens')):
        value = usage.get(source)
        if type(value) is int and 0 <= value <= 10**12: out[target] = value
    details = usage.get('completion_tokens_details')
    reasoning = details.get('reasoning_tokens') if isinstance(details, dict) else None
    if type(reasoning) is int and 0 <= reasoning <= 10**12: out['reasoning_tokens'] = reasoning
    return out


def parse_completion(data: object, requested_model: str, http_status: int, request_id: str = '') -> OneMinAIChatResult:
    if not isinstance(data, dict): raise OneMinAIResponseError('1min.AI returned a JSON value instead of an object.', diagnostic={'http_status': http_status})
    base = {'http_status': http_status, 'requested_model': requested_model, 'resolved_model': str(data.get('model') or ''), **_usage(data)}
    if request_id: base['provider_request_id'] = request_id
    choices = data.get('choices')
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise OneMinAIResponseError('1min.AI response contained no completion choice.', diagnostic=base)
    choice = choices[0]; message = choice.get('message') if isinstance(choice.get('message'), dict) else {}
    reason = choice.get('finish_reason')
    if isinstance(reason, str): base['provider_finish_reason'] = reason
    if message.get('refusal'): raise OneMinAIResponseError('The model declined to produce an assessment (refusal).', diagnostic={**base, 'failure': 'refusal'})
    if reason in _FINISH_FILTERED: raise OneMinAIResponseError('The provider content filter stopped the response.', diagnostic={**base, 'failure': 'content_filter'})
    if reason in _FINISH_TRUNCATED: raise OneMinAIResponseError('Provider indicated truncated output; no complete analysis available.', diagnostic={**base, 'failure': 'truncated'})
    content = message.get('content')
    if not isinstance(content, str) or not content.strip(): raise OneMinAIResponseError('1min.AI returned an empty analysis result.', diagnostic={**base, 'failure': 'empty'})
    if reason not in ('stop', None): raise OneMinAIResponseError('1min.AI ended the response for an unrecognized reason.', diagnostic={**base, 'failure': 'unrecognized_finish'})
    # Keep a minimal, reasoning-free envelope: hidden reasoning text is dropped before anything is stored.
    safe = dict(id=str(data.get('id') or ''), model=str(data.get('model') or requested_model), choices=[dict(index=0, finish_reason=reason, message=dict(role='assistant'))],
                usage=data.get('usage') if isinstance(data.get('usage'), dict) else {})
    return OneMinAIChatResult(content=content.strip(), model=str(data.get('model') or requested_model), record_id=str(data.get('id') or ''), status='SUCCESS',
                              raw_response=safe, response_diagnostic={**base, 'record_status': 'SUCCESS', 'result_characters': len(content)})


def _error_payload(response: httpx.Response) -> dict[str, Any]:
    try: payload = response.json()
    except (json.JSONDecodeError, ValueError): return {}
    return payload if isinstance(payload, dict) else {}


def _map_error(status: int, payload: dict, api_key: str | None, request_id: str) -> OneMinAIError:
    error = payload.get('error') if isinstance(payload.get('error'), dict) else {}
    code = _sanitize_provider_message(error.get('code'), api_key).lower(); message = _sanitize_provider_message(error.get('message'), api_key)
    combined = f'{code} {message}'.lower(); suffix = f' (request id {request_id})' if request_id else ''
    if status in (401, 403): return OneMinAIAuthenticationError('1min.AI rejected the API key.' + suffix)
    if status == 402 or 'insufficient_quota' in combined or 'insufficient credit' in combined: return OneMinAIInsufficientCreditsError('1min.AI reports insufficient credits or allowance.' + suffix)
    if status == 429: return OneMinAIRateLimitError('1min.AI rate limited the request.' + suffix)
    if status in (400, 404, 422) and ('model' in combined and ('not' in combined or 'unsupported' in combined or 'found' in combined) or code in ('model_not_found', 'invalid_model')):
        return OneMinAIUnsupportedModelError('The configured 1min.AI model is not supported by this endpoint.' + suffix)
    if status in GATEWAY_TIMEOUT_STATUSES: return OneMinAIGatewayTimeoutError(f'1min.AI gateway timed out (HTTP {status}).' + suffix, {'failure': 'gateway_timeout', 'http_status': status, 'provider_request_id': request_id})
    if 500 <= status <= 599: return OneMinAIError(f'1min.AI provider failure (HTTP {status}).' + suffix)
    if status in (400, 404, 413, 422):
        return OneMinAIResponseError(f'1min.AI rejected the request (HTTP {status}){": " + message if message else ""}.', diagnostic={'http_status': status, 'provider_error_param': _sanitize_provider_message(error.get('param'), api_key), 'provider_error_code': code, 'provider_error_message': message, 'provider_request_id': request_id})
    return OneMinAIError(f'1min.AI request failed (HTTP {status}).' + suffix)
