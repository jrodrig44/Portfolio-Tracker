"""Evidence boundary for optional Insights; invalid subsections are quarantined.

Quantities are rendered from source-owned claims, never parsed from AI prose.
No fund sector allocation establishes security ownership or dividend history.
"""
import math
import re

SECTIONS = ('allocation_diversification', 'yield_income', 'fund_lookthrough')


def add_insights_evidence(registry, validation):
    """Mint compact IDs only for independently verified captured quantities."""
    from portfolio_analysis_evidence import AnalysisEvidence
    for finding in validation['findings']:
        section = finding['section']
        if section.startswith('insights_') and finding['status'] == 'PASS':
            identity = 'verified:insights:' + section[9:]
            if identity not in registry:
                registry[identity] = AnalysisEvidence(identity, None,
                    'Independent captured-input arithmetic', data=dict(section=section[9:], metrics={}), quantitative=True)
            # One source per section avoids repeating provenance per number.
            registry[identity].data['metrics'][finding['metric']] = finding['independently_calculated_value']


def clean_insights(data, registry, safe_text, tickers=()):
    """Isolate malformed optional content while preserving valid Analysis.

Free prose can explain limitations only. Financial numbers require an exact
verified claim. Unsupported security overlap and dividend-history assertions
are withheld because the captured manifest cannot prove them.
"""
    raw = data.get('portfolio_insights')
    findings = data.get('insights_findings', [])
    errors = {}
    clean = {}
    accepted = []
    if not isinstance(raw, dict):
        raw = {}
        errors = {section: 'Malformed Insights section withheld.' for section in SECTIONS}
    if not isinstance(findings, list) or len(findings) > 100:
        findings = []
        errors.update({section: 'Malformed Insights findings withheld.' for section in SECTIONS})
    if set(raw)-set(SECTIONS):
        errors.update({section: 'Unsupported Insights subsection withheld.' for section in SECTIONS})
    def narrative(text):
        text = safe_text(text)
        names=set(re.findall(r'\b[A-Z][A-Z.\-]{1,7}\b',text))
        if names-set(tickers)-{'AI','ETF','ETFs','REIT','REITs','FFO','AFFO','USD','ESPP'}:
            raise ValueError('Unsupported ticker or source reference')
        if re.search(r'\d|https?://|www\.|\b(?:owns?|holds?|overlap|sustainab\w*|safe dividend|dividend growth|payout frequency)\b', text, re.I):
            raise ValueError('Unsupported quantitative, ownership or dividend claim')
        if text.strip() and not re.search(r'\b(?:unavailable|missing|limit\w*|uncertain|unresolved|incomplete|unknown|cannot|insufficient)\b',text,re.I):
            raise ValueError('Unreferenced factual commentary')
        return text
    for section in SECTIONS:
        try:
            text = raw.get(section, '')
            clean[section] = narrative(text)
        except (ValueError, TypeError):
            errors[section] = 'Unsupported Insights commentary withheld; current local checks remain available.'
            clean[section] = ''
    identities = set()
    for row in findings:
        section = row.get('section') if isinstance(row, dict) else None
        if section not in SECTIONS:
            errors.update({key: 'Unsupported Insights finding withheld.' for key in SECTIONS})
            continue
        try:
            if set(row) - {'finding_id', 'section', 'observation', 'evidence_id', 'metric', 'value', 'limitations'}:
                raise ValueError('Unsupported field')
            identity = row['finding_id']
            if not isinstance(identity, str) or not identity or identity in identities:
                raise ValueError('Duplicate finding')
            identities.add(identity)
            evidence = registry.get(row.get('evidence_id'))
            if evidence is None or not evidence.quantitative or evidence.data.get('section') != section:
                raise ValueError('Unsupported evidence')
            number = row.get('value')
            metric = row.get('metric')
            values=evidence.data.get('metrics',{})
            if not isinstance(metric,str) or metric not in values or type(number) not in (int, float) or not math.isfinite(number) or number != values[metric]:
                raise ValueError('Unsupported quantity')
            # The source-owned metric names the observation. Model prose is
            # limited to evidence limitations rather than additional facts.
            observation=metric.replace('_',' ').capitalize()
            safe_text(row['observation'])
            accepted.append(dict(finding_id=identity, section=section, observation=observation,
                                 evidence_id=row['evidence_id'], value=number, metric=metric,
                                 limitations=narrative(row.get('limitations', ''))))
        except (ValueError, TypeError, KeyError):
            errors[section] = 'Unsupported Insights finding withheld; valid Analysis results retained.'
    data['portfolio_insights'] = clean
    data['insights_findings'] = accepted
    data['insights_validation_errors'] = errors


INSIGHTS_INSTRUCTIONS = ('Populate only the three portfolio_insights sections. Free text must describe limitations without numeric, '
    'security ownership, overlap, dividend sustainability or historical dividend claims. Optional insights_findings entries have '
    'finding_id, section, observation, evidence_id, metric, value, limitations. Use only verified: evidence IDs for the matching section '
    'and copy the exact source-owned value. Observations are rendered using the verified metric label; do not add facts in prose. '
    'No evidence means state a limitation using unavailable, missing, unresolved, unknown, incomplete or insufficient. Health remains excluded.')
