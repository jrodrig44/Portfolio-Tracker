"""Secret-free release configuration check: ``python release_config_check.py`` (exit 0 = every requirement met).

Reads the same environment the launcher builds (process environment plus the project's local ``.env``) and reports only whether each
requirement holds. The API key is reported as set/not set and is never printed."""
import os
import sys

REQUIRED = (('ONEMIN_AI_MODEL', 'gpt-6.2-sol'), ('ONEMIN_AI_TRANSPORT', 'openai_compatible'), ('ONEMIN_AI_STRUCTURED_OUTPUT', 'json_schema_strict'),
            ('ONEMIN_AI_EXECUTION_STRATEGY', 'segmented_sequential'), ('ONEMIN_AI_REASONING_EFFORT', 'low'), ('ONEMIN_AI_MAX_COMPLETION_TOKENS', '8500'))
FORBIDDEN = ('ONEMIN_AI_AUTHORIZED_SEGMENTS', 'ONEMIN_AI_CONTINUE_SNAPSHOT', 'ONEMIN_AI_C_ATTEMPT2_AUTHORIZATION', 'PHASE5B5_MODE', 'PHASE5B5_TAG')


def evaluate(environ):
    """Return (name, ok, detail) rows. Never includes a secret value."""
    rows = [('1min.AI API key', bool(str(environ.get('ONEMIN_AI_API_KEY', '')).strip()), 'set' if str(environ.get('ONEMIN_AI_API_KEY', '')).strip() else 'NOT set')]
    for key, expected in REQUIRED:
        actual = str(environ.get(key, '')).strip()
        rows.append((key, actual == expected, actual or 'NOT set (code default applies)'))
    try:
        from ai_model_config import resolve_config
        resolve_config(environ=environ); rows.append(('Configuration validates', True, 'resolve_config accepted'))
    except Exception as exc:
        rows.append(('Configuration validates', False, type(exc).__name__ + ': ' + str(exc)[:120]))
    for key in FORBIDDEN:
        rows.append((key + ' absent (no test guard or controlled segment)', not str(environ.get(key, '')).strip(), 'absent' if not str(environ.get(key, '')).strip() else 'PRESENT'))
    research = str(environ.get('PORTFOLIO_PUBLIC_RESEARCH_ENABLED', '')).strip().lower() == 'true'
    rows.append(('Public research (informational)', True, 'enabled' if research else 'disabled (default)'))
    return rows


def main():
    from project_environment import initialize_project_environment
    initialize_project_environment()
    rows = evaluate(os.environ)
    for name, ok, detail in rows: print(('PASS ' if ok else 'FAIL ') + name + ': ' + detail)
    return 0 if all(ok for _, ok, _ in rows) else 1


if __name__ == '__main__':
    sys.exit(main())
