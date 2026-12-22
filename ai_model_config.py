"""Authoritative AI provider/transport/model configuration (no network, no secrets).

One place decides which 1min.AI transport, model and optional documented
parameters a request uses. Selection is explicit: nothing here switches model or
transport after a failure, and an unsupported combination is a configuration
error before any request is built.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

PROVIDER = '1min.AI'
TRANSPORT_UNIFIED = 'unified_chat'
TRANSPORT_OPENAI = 'openai_compatible'
TRANSPORTS = (TRANSPORT_UNIFIED, TRANSPORT_OPENAI)
STRUCTURED_OFF = 'prompt_only'
STRUCTURED_STRICT = 'json_schema_strict'
STRUCTURED_MODES = (STRUCTURED_OFF, STRUCTURED_STRICT)
EXECUTION_SINGLE = 'single_request'
EXECUTION_SEGMENTED = 'segmented_sequential'
EXECUTION_STRATEGIES = (EXECUTION_SINGLE, EXECUTION_SEGMENTED)

# Unverified code default, kept so an unconfigured install behaves as before. An
# explicitly configured model (environment or selection) always wins; see resolve_config.
ONEMIN_AI_DEFAULT_MODEL = 'gpt-5.6-sol'
DEFAULT_MODEL_VERIFIED = False
# Selectable identifiers offered by the UI in addition to the configured model.
RECOMMENDED_MODELS = ['gpt-4.1-mini', 'gemini-2.5-flash', 'claude-haiku-4-5-20251001', 'gpt-4o-mini']
MODEL_DETAILS = {
    'gpt-4.1-mini': ('GPT-4.1 Mini', 'Recommended balance of analysis quality, speed, and credit usage.'),
    'gemini-2.5-flash': ('Gemini 2.5 Flash', 'Fast analysis for larger portfolio contexts.'),
    'claude-haiku-4-5-20251001': ('Claude Haiku 4.5', 'Careful explanations and detailed portfolio/ESPP instructions.'),
    'gpt-4o-mini': ('GPT-4o Mini', 'Economical fallback for basic summaries and simple questions.'),
}
# Planned evaluation candidate. The official compatible-API page lists the exact identifier
# `gpt-6.2-sol`; per-account availability is only established by an authenticated models request
# (never performed by this module or at startup). Selectable only by explicit configuration.
CANDIDATE_MODELS = {'gpt-6.2-sol': 'Listed in the official compatible-API documentation (Phase 5B.4B review); account availability is established only by authenticated discovery, and strict-schema acceptance requires a controlled live test.'}
# Documented per-model reasoning_effort exclusions (official compatible-API page, Phase 5B.4B review).
REASONING_EFFORT_UNSUPPORTED = {'gpt-6.2-sol': ('none',)}

# Documented per-transport request limits (characters). The unified endpoint publishes none;
# 120,000 is the application's own safeguard. The compatible endpoint documents 100,000 total
# characters per request including schemas and tool definitions.
REQUEST_LIMIT_CHARS = {TRANSPORT_UNIFIED: 120_000, TRANSPORT_OPENAI: 100_000}
OPENAI_COMPATIBLE_PATH = '/openai/v1/chat/completions'
OPENAI_MAX_OUTPUT_TOKENS = 32_768
OPENAI_GENERATION_DEADLINE_SECONDS = 120
REASONING_EFFORTS = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh')

# Documented strict JSON Schema support on the compatible endpoint: OpenAI models except GPT-3.5 and
# GPT-4 Turbo, Mistral, Muse and GPT-6 variants; not DeepSeek, Qwen, GLM or Kimi. Matched by identifier prefix.
_STRICT_SCHEMA_PREFIXES = ('gpt-4o', 'gpt-4.1', 'gpt-5', 'gpt-6', 'o1', 'o3', 'o4', 'mistral', 'muse', 'meta/muse')
_NO_SCHEMA_PREFIXES = ('deepseek', 'qwen', 'glm', 'kimi', 'gpt-3.5', 'gpt-4-turbo', 'moonshotai/kimi')
# The compatible endpoint lists OpenAI, Qwen, Mistral, GLM, Muse, Kimi and DeepSeek models only.
_COMPATIBLE_PREFIXES = _STRICT_SCHEMA_PREFIXES + _NO_SCHEMA_PREFIXES
_REASONING_PREFIXES = ('gpt-5', 'gpt-6', 'o1', 'o3', 'o4')
_MODEL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}')


class AIConfigurationError(ValueError):
    """A configured model/transport/option is unsupported; no request is built."""


@dataclass(frozen=True)
class AIConfig:
    provider: str
    transport: str
    model: str
    structured_output: str = STRUCTURED_OFF
    timeout_seconds: float | None = None
    reasoning_effort: str | None = None
    max_completion_tokens: int | None = None
    result_poll_seconds: float = 0.0
    execution_strategy: str = EXECUTION_SINGLE
    model_source: str = 'environment'
    notes: tuple = field(default_factory=tuple)

    @property
    def request_limit_chars(self) -> int:
        return REQUEST_LIMIT_CHARS[self.transport]

    @property
    def strict_schema(self) -> bool:
        return self.structured_output == STRUCTURED_STRICT

    def public(self) -> dict:
        """Secret-free description for diagnostics and reports."""
        return dict(provider=self.provider, transport=self.transport, model=self.model, model_source=self.model_source,
                    structured_output=self.structured_output, reasoning_effort=self.reasoning_effort,
                    max_completion_tokens=self.max_completion_tokens, request_limit_chars=self.request_limit_chars, execution_strategy=self.execution_strategy)


def _starts(model: str, prefixes) -> bool:
    return model.lower().startswith(prefixes)


def supports_strict_schema(model: str) -> bool:
    return _starts(model, _STRICT_SCHEMA_PREFIXES) and not _starts(model, _NO_SCHEMA_PREFIXES)


def supports_reasoning_effort(model: str) -> bool:
    return _starts(model, _REASONING_PREFIXES)


def _number(value, name, *, integer=False, minimum=0):
    if value in (None, ''): return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise AIConfigurationError(f'{name} must be a number.') from None
    if not math.isfinite(parsed) or parsed < minimum or integer and parsed != int(parsed):
        raise AIConfigurationError(f'{name} is out of range.')
    return int(parsed) if integer else parsed


def resolve_config(model: str | None = None, environ=None) -> AIConfig:
    """Resolve configuration. Precedence for the model: explicit selection > ONEMIN_AI_MODEL > code default.

    Raises AIConfigurationError for unsupported transport, model, or optional parameters. Never substitutes a model.
    """
    env = os.environ if environ is None else environ
    get = lambda key: str(env.get(key, '') or '').strip()
    selected = str(model or '').strip()
    if selected: chosen, source = selected, 'selection'
    elif get('ONEMIN_AI_MODEL'): chosen, source = get('ONEMIN_AI_MODEL'), 'environment'
    else: chosen, source = ONEMIN_AI_DEFAULT_MODEL, 'default (unverified)'
    if not _MODEL_ID.fullmatch(chosen): raise AIConfigurationError('The configured model identifier is not valid.')
    transport = get('ONEMIN_AI_TRANSPORT') or TRANSPORT_UNIFIED
    if transport not in TRANSPORTS: raise AIConfigurationError(f'Unsupported transport; use one of: {", ".join(TRANSPORTS)}.')
    structured = get('ONEMIN_AI_STRUCTURED_OUTPUT') or STRUCTURED_OFF
    if structured not in STRUCTURED_MODES: raise AIConfigurationError(f'Unsupported structured output mode; use one of: {", ".join(STRUCTURED_MODES)}.')
    effort = get('ONEMIN_AI_REASONING_EFFORT') or None
    max_tokens = _number(get('ONEMIN_AI_MAX_COMPLETION_TOKENS'), 'ONEMIN_AI_MAX_COMPLETION_TOKENS', integer=True, minimum=1)
    poll = _number(get('ONEMIN_AI_RESULT_POLL_SECONDS'), 'ONEMIN_AI_RESULT_POLL_SECONDS') or 0.0
    timeout = _number(get('ONEMIN_AI_TIMEOUT_SECONDS'), 'ONEMIN_AI_TIMEOUT_SECONDS', minimum=1)
    strategy = get('ONEMIN_AI_EXECUTION_STRATEGY') or EXECUTION_SINGLE
    if strategy not in EXECUTION_STRATEGIES: raise AIConfigurationError(f'Unsupported execution strategy; use one of: {", ".join(EXECUTION_STRATEGIES)}.')
    if strategy == EXECUTION_SEGMENTED and (transport != TRANSPORT_OPENAI or structured != STRUCTURED_STRICT):
        raise AIConfigurationError('segmented_sequential requires the openai_compatible transport with json_schema_strict (each segment uses its own strict schema).')
    if transport == TRANSPORT_UNIFIED:
        if structured != STRUCTURED_OFF: raise AIConfigurationError('Strict structured output requires the openai_compatible transport; the unified chat endpoint documents no structured output.')
        for name, value in (('ONEMIN_AI_REASONING_EFFORT', effort), ('ONEMIN_AI_MAX_COMPLETION_TOKENS', max_tokens)):
            if value is not None: raise AIConfigurationError(f'{name} is documented only for the openai_compatible transport.')
    else:
        if poll: raise AIConfigurationError('ONEMIN_AI_RESULT_POLL_SECONDS applies only to the unified chat transport.')
        if not _starts(chosen, _COMPATIBLE_PREFIXES): raise AIConfigurationError('This model is not documented for the openai_compatible transport (documented families: OpenAI, Qwen, Mistral, GLM, Muse, Kimi, DeepSeek).')
        if structured == STRUCTURED_STRICT and not supports_strict_schema(chosen): raise AIConfigurationError('Strict JSON Schema output is not documented for this model; it requires future controlled verification.')
        if effort is not None:
            if effort not in REASONING_EFFORTS: raise AIConfigurationError(f'Unsupported reasoning effort; documented values: {", ".join(REASONING_EFFORTS)}.')
            if effort in REASONING_EFFORT_UNSUPPORTED.get(chosen.lower(), ()): raise AIConfigurationError(f'{chosen} does not accept reasoning_effort "{effort}" (documented).')
            if not supports_reasoning_effort(chosen): raise AIConfigurationError('reasoning_effort is documented only for OpenAI reasoning models.')
        if max_tokens is not None and max_tokens > OPENAI_MAX_OUTPUT_TOKENS: raise AIConfigurationError(f'max completion tokens exceeds the documented cap of {OPENAI_MAX_OUTPUT_TOKENS}.')
        if timeout is not None and timeout < OPENAI_GENERATION_DEADLINE_SECONDS:
            pass  # a shorter local timeout is allowed; it only ends the wait sooner
    notes = []
    if chosen in CANDIDATE_MODELS: notes.append(CANDIDATE_MODELS[chosen])
    if source.startswith('default'): notes.append('Model is the unverified code default.')
    return AIConfig(provider=PROVIDER, transport=transport, model=chosen, structured_output=structured, timeout_seconds=timeout,
                    reasoning_effort=effort, max_completion_tokens=max_tokens, result_poll_seconds=poll, execution_strategy=strategy, model_source=source, notes=tuple(notes))
