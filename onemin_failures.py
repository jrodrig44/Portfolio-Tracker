"""Stable failure categories for 1min.AI errors (separate module: the unified client never mentions structured-output parameters)."""
from __future__ import annotations

from onemin_ai_client import (
    OneMinAIAuthenticationError, OneMinAIConnectionError, OneMinAIError, OneMinAIGatewayTimeoutError, OneMinAIInsufficientCreditsError,
    OneMinAIPreflightError, OneMinAIRateLimitError, OneMinAIResponseError, OneMinAITimeoutError, OneMinAIUnsupportedModelError,
)


def classify_failure(exc: BaseException) -> str:
    """Stable failure category for diagnostics and user messages (never includes provider bodies)."""
    diag = getattr(exc, "diagnostic", None) or {}
    if isinstance(exc, OneMinAIGatewayTimeoutError): return "gateway_timeout"
    if isinstance(exc, OneMinAITimeoutError): return str(diag.get("failure") or "client_read_timeout")
    if isinstance(exc, OneMinAIConnectionError): return str(diag.get("failure") or "connection_failure")
    if isinstance(exc, OneMinAIAuthenticationError): return "authentication"
    if isinstance(exc, OneMinAIRateLimitError): return "rate_limit"
    if isinstance(exc, OneMinAIInsufficientCreditsError): return "insufficient_credits"
    if isinstance(exc, OneMinAIUnsupportedModelError): return "unsupported_model"
    if isinstance(exc, OneMinAIPreflightError): return "request_too_large"
    if isinstance(exc, OneMinAIResponseError):
        failure = str(diag.get("failure") or "")
        if failure in ("content_filter",): return "moderation_rejection"
        if failure == "refusal": return "provider_refusal"
        if failure == "truncated": return "truncated_response"
        if failure in ("empty", "unrecognized_finish"): return "invalid_response"
        if diag.get("http_status") in (400, 422):
            probe = f"{diag.get('provider_error_param') or ''} {diag.get('provider_error_code') or ''} {diag.get('provider_error_message') or ''}".lower()
            if "response_format" in probe or "schema" in probe: return "unsupported_schema"
            if any(word in probe for word in ("reasoning", "max_completion_tokens", "unsupported", "unknown parameter", "unrecognized")): return "unsupported_parameter"
            if "moderation" in probe or "content_policy" in probe or "flagged" in probe: return "moderation_rejection"
        return "invalid_response"
    if isinstance(exc, OneMinAIError): return "provider_error"
    return "unknown"
