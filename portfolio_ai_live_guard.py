"""Private live-acceptance guard for the segmented 1min.AI execution (Phase 5B.4D.2).

An independent second layer below the application's admission ledger. It sits at the HTTP boundary and admits a
generation request only when ALL of the following hold, and it fails closed on every error:

* one unconsumed, unexpired, intact owner authorization exists (exactly one, otherwise the state is ambiguous);
* the request is the authorized 1min.AI OpenAI-compatible POST with the authorized model, strict JSON Schema,
  reasoning effort, completion limit, segment and execution strategy;
* the durable consumption record is created (exclusive create, fsync) BEFORE the request is released.

The allowance belongs to the approval, never to a snapshot, session, process or button click, so a new snapshot can
neither reset nor extend it. There is no retry or fallback: the second request under one approval is always refused.
The guard holds no credentials and writes no portfolio data; authorization records live outside Git.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from portfolio_ai_acceptance import valid_timestamp

ENDPOINT = 'https://api.1min.ai/openai/v1/chat/completions'
PROVIDER = '1min.AI'
TRANSPORT = 'openai_compatible'
MODEL = 'gpt-6.2-sol'
STRATEGY = 'segmented_sequential'
REASONING_EFFORT = 'low'
REQUEST_LIMIT_CHARS = 100000
SEGMENT_IDS = {'A': 'portfolio_assessment', 'B': 'individual_investments', 'C': 'strategy_recommendations'}
UPCOMING_SEGMENTS = ('A',)      # B and C are deliberately not armable until a separate owner decision enables them
MAX_COMPLETION_TOKENS = {'A': 4500}
ALLOWED_BODY_KEYS = {'model', 'messages', 'stream', 'store', 'response_format', 'reasoning_effort', 'max_completion_tokens'}
MAX_TTL_SECONDS = 4 * 3600
_LOCK = threading.Lock()


class GuardError(PermissionError):
    """The request is not admitted. Nothing was sent."""


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != 'digest'}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _write_exclusive(path: Path, record: dict) -> None:
    data = json.dumps(record, indent=2, sort_keys=True, allow_nan=False)
    with path.open('x', encoding='utf-8') as handle:            # atomic admission: FileExistsError if another claimed it
        handle.write(data); handle.flush(); os.fsync(handle.fileno())


def privacy_findings(text: str, forbidden: tuple[str, ...] = ()) -> list[str]:
    checks = {'email': r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', 'windows_path': r'(?i)\b[A-Z]:[\\/]', 'ssn': r'\b\d{3}-\d{2}-\d{4}\b',
              'local_path': r'file://|/(?:home|Users|mnt|tmp|private)/', 'raw_statements': r'"(?:raw_text|statement_text|raw_pdf)"\s*:'}
    found = [name for name, pattern in checks.items() if re.search(pattern, text)]
    if any(item and item in text for item in forbidden): found.append('forbidden_value')
    return found


class AcceptanceGuard:
    """Durable single-approval admission for one generation request."""

    def __init__(self, directory, *, clock=time.time, forbidden_values: tuple[str, ...] = ()):
        self.directory = Path(directory); self.clock = clock; self.forbidden = tuple(forbidden_values)

    # ----- owner side ------------------------------------------------------------------------------------------
    def arm(self, segment: str, *, approval_id: str, owner_reference: str, ttl_seconds: int = 2 * 3600, snapshot_id: str | None = None,
            max_completion_tokens: int | None = None, permit_future_segments: bool = False) -> dict:
        """Create ONE authorization. Only an explicit owner decision may call this; nothing in the app does."""
        segment = str(segment).upper()
        if segment not in SEGMENT_IDS: raise GuardError('Unknown segment.')
        if segment not in UPCOMING_SEGMENTS and not permit_future_segments:
            raise GuardError('Only Segment A is authorizable for the upcoming test; B and C need a separate owner decision.')
        if segment != 'A':
            if not snapshot_id: raise GuardError('A continuation segment must name the original validated snapshot id.')
            if max_completion_tokens is None: raise GuardError('A continuation segment needs an explicit completion limit.')
        limit = MAX_COMPLETION_TOKENS['A'] if segment == 'A' else int(max_completion_tokens)
        if segment == 'A' and max_completion_tokens not in (None, limit): raise GuardError('Segment A is limited to %d completion tokens.' % limit)
        if not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', approval_id or ''): raise GuardError('Invalid approval id.')
        if not str(owner_reference or '').strip(): raise GuardError('An owner authorization reference is required.')
        if not 0 < int(ttl_seconds) <= MAX_TTL_SECONDS: raise GuardError('Authorization lifetime is out of range.')
        approvals = self.directory / 'approvals'; approvals.mkdir(parents=True, exist_ok=True)
        if any(not (approvals / (a['approval_id'] + '.consumed.json')).exists() for a in self._authorizations(approvals, strict=False)):
            raise GuardError('An unconsumed authorization already exists.')
        now = float(self.clock())
        record = dict(approval_id=approval_id, owner_reference=str(owner_reference)[:200], segment=segment, segment_id=SEGMENT_IDS[segment], provider=PROVIDER,
                      endpoint=ENDPOINT, transport=TRANSPORT, model=MODEL, structured_output='json_schema_strict', reasoning_effort=REASONING_EFFORT,
                      max_completion_tokens=limit, strategy=STRATEGY, snapshot_id=snapshot_id, max_requests=1, created_at=now, expires_at=now + int(ttl_seconds))
        record['digest'] = _digest(record)
        try: _write_exclusive(approvals / (approval_id + '.authorization.json'), record)
        except FileExistsError as exc: raise GuardError('That approval id was already issued.') from exc
        return record

    # ----- admission -------------------------------------------------------------------------------------------
    def _authorizations(self, approvals: Path, *, strict: bool) -> list[dict]:
        found = []
        for path in sorted(approvals.glob('*.authorization.json')):
            try: record = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                if strict: raise GuardError('Authorization record is unreadable.') from exc
                found.append({'approval_id': path.name[:-len('.authorization.json')]}); continue      # unreadable counts as present
            found.append(record)
        return found

    def _active(self) -> dict:
        approvals = self.directory / 'approvals'
        if not approvals.is_dir(): raise GuardError('No authorization exists. Live execution is disabled.')
        records = self._authorizations(approvals, strict=True)
        active = [r for r in records if not (approvals / (str(r.get('approval_id')) + '.consumed.json')).exists()]
        if not active: raise GuardError('The authorization allowance is consumed or absent. A new owner authorization is required.')
        if len(active) != 1: raise GuardError('More than one unconsumed authorization exists; the state is ambiguous.')
        record = active[0]
        if record.get('digest') != _digest(record): raise GuardError('Authorization record failed its integrity check.')
        if not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', str(record.get('approval_id'))): raise GuardError('Authorization record is invalid.')
        now = float(self.clock())
        if not valid_timestamp(record.get('created_at'), now) or not valid_timestamp(record.get('expires_at'), now + MAX_TTL_SECONDS + 600):
            raise GuardError('Authorization timestamps are invalid.')
        if not now < record['expires_at']: raise GuardError('The authorization has expired.')
        fixed = dict(provider=PROVIDER, endpoint=ENDPOINT, transport=TRANSPORT, model=MODEL, structured_output='json_schema_strict',
                     reasoning_effort=REASONING_EFFORT, strategy=STRATEGY, max_requests=1)
        if any(record.get(k) != v for k, v in fixed.items()) or record.get('segment') not in SEGMENT_IDS or record.get('segment_id') != SEGMENT_IDS[record['segment']]:
            raise GuardError('Authorization record does not match the permitted configuration.')
        return record

    def admit(self, method: str, url: str, headers: dict | None, body: dict | None, environ=None) -> dict:
        """Validate, then durably consume the single request allowance. Raises GuardError otherwise."""
        try:
            return self._admit(method, url, headers, body, os.environ if environ is None else environ)
        except GuardError: raise
        except Exception as exc:                      # fail closed on anything unexpected
            raise GuardError('Guard failed closed: %s' % type(exc).__name__) from exc

    def _admit(self, method, url, headers, body, environ) -> dict:
        auth = self._active()
        if str(method).upper() != 'POST' or str(url) != ENDPOINT: raise GuardError('Only the authorized chat-completions POST is permitted.')
        if not str((headers or {}).get('Authorization', '')).startswith('Bearer '): raise GuardError('Bearer authentication is required.')
        if not isinstance(body, dict) or not set(body) <= ALLOWED_BODY_KEYS: raise GuardError('Unauthorized request parameters.')
        if body.get('model') != auth['model']: raise GuardError('Unauthorized model.')
        if body.get('stream') is not False or body.get('store') is not False: raise GuardError('Streaming and storage must be disabled.')
        if body.get('reasoning_effort') != auth['reasoning_effort']: raise GuardError('Unauthorized reasoning effort.')
        limit = body.get('max_completion_tokens')
        if type(limit) is not int or limit != auth['max_completion_tokens']: raise GuardError('Unauthorized completion-token limit.')
        schema_format = body.get('response_format')
        if not (isinstance(schema_format, dict) and schema_format.get('type') == 'json_schema' and isinstance(schema_format.get('json_schema'), dict)
                and schema_format['json_schema'].get('strict') is True): raise GuardError('Strict JSON Schema output is required.')
        segment_enum = (((schema_format['json_schema'].get('schema') or {}).get('properties') or {}).get('segment') or {}).get('enum')
        if segment_enum != [auth['segment_id']]: raise GuardError('The request is not for the authorized segment.')
        if str(environ.get('ONEMIN_AI_EXECUTION_STRATEGY', '')) != auth['strategy']: raise GuardError('Unauthorized execution strategy.')
        if str(environ.get('ONEMIN_AI_AUTHORIZED_SEGMENTS', '')).replace(' ', '').upper() != auth['segment']: raise GuardError('The application is not restricted to the authorized segment.')
        if auth['segment'] != 'A' and str(environ.get('ONEMIN_AI_CONTINUE_SNAPSHOT', '')) != str(auth.get('snapshot_id')): raise GuardError('Continuation snapshot does not match the authorization.')
        messages = body.get('messages')
        if not (isinstance(messages, list) and len(messages) >= 1 and all(isinstance(m, dict) and isinstance(m.get('content'), str) for m in messages)): raise GuardError('Malformed messages.')
        prompt = '\n'.join(m['content'] for m in messages)
        if auth['segment'] != 'A' and str(auth['snapshot_id']) not in prompt: raise GuardError('The request does not belong to the authorized snapshot.')
        from onemin_openai_client import provider_counted_characters
        counted = provider_counted_characters(body)
        if counted > REQUEST_LIMIT_CHARS: raise GuardError('Request exceeds the provider limit.')
        leaks = privacy_findings(prompt + json.dumps(schema_format), self.forbidden)
        if leaks: raise GuardError('Outbound privacy check failed: %s.' % ','.join(leaks))
        record = dict(approval_id=auth['approval_id'], segment=auth['segment'], consumed_at=float(self.clock()), counted_characters=counted,
                      prompt_sha256=hashlib.sha256(prompt.encode('utf-8')).hexdigest(), model=body['model'], max_completion_tokens=limit, retries=0, submitted_requests=1)
        with _LOCK:
            try: _write_exclusive(self.directory / 'approvals' / (auth['approval_id'] + '.consumed.json'), record)
            except FileExistsError as exc: raise GuardError('The authorization allowance is already consumed.') from exc
        return record

    def record_outcome(self, approval_id: str, outcome: dict) -> None:
        try: _write_exclusive(self.directory / 'approvals' / (approval_id + '.outcome.json'), dict(outcome))
        except Exception: pass         # an outcome note can never undo or restore consumption

    def state(self) -> dict:
        approvals = self.directory / 'approvals'
        if not approvals.is_dir(): return dict(armed=False, authorizations=0, consumed=0)
        return dict(armed=any(not (approvals / (r.get('approval_id', '') + '.consumed.json')).exists() for r in self._authorizations(approvals, strict=False)),
                    authorizations=len(list(approvals.glob('*.authorization.json'))), consumed=len(list(approvals.glob('*.consumed.json'))))


def install(guard: AcceptanceGuard) -> callable:
    """Wrap httpx so no 1min.AI request leaves the process without passing admit(). Returns an uninstall function."""
    import httpx
    from onemin_ai_client import OneMinAIClient
    original_request, original_async = httpx.Client.request, httpx.AsyncClient.request
    original_unified = OneMinAIClient.chat_with_ai

    def is_provider(url) -> bool:
        host = urlsplit(str(url)).hostname or ''
        return host == '1min.ai' or host.endswith('.1min.ai')

    def request(self, method, url, *args, **kwargs):
        if is_provider(url):
            record = guard.admit(method, str(url), kwargs.get('headers'), kwargs.get('json'))
            try: response = original_request(self, method, url, *args, **kwargs)
            except BaseException as exc:
                guard.record_outcome(record['approval_id'], dict(error=type(exc).__name__)); raise
            guard.record_outcome(record['approval_id'], dict(http_status=response.status_code))
            return response
        return original_request(self, method, url, *args, **kwargs)

    async def arequest(self, method, url, *args, **kwargs):
        if is_provider(url): raise GuardError('Asynchronous provider requests are not permitted.')
        return await original_async(self, method, url, *args, **kwargs)

    def unified(self, *args, **kwargs): raise GuardError('The unified 1min.AI transport is not permitted.')
    httpx.Client.request, httpx.AsyncClient.request, OneMinAIClient.chat_with_ai = request, arequest, unified

    def uninstall():
        httpx.Client.request, httpx.AsyncClient.request, OneMinAIClient.chat_with_ai = original_request, original_async, original_unified
    return uninstall
