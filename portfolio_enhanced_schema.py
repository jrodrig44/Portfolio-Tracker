"""Machine-readable strict JSON Schema for the enhanced assessment, generated from the validator's own constants.

Only the conservative keyword subset below is used (no min/max cardinalities, patterns, formats, const, or
unsupported compositions), because 1min.AI forwards ``strict: true`` unchanged to a provider that accepts "its
JSON Schema subset". Requirements the subset cannot express (counts, evidence relevance, minimum references, budget
reconciliation, availability rules, numeric contradictions) remain enforced by local validation. A schema-conformant
response is never treated as financially correct.
"""
from __future__ import annotations

import json
from portfolio_enhanced_ai import (
    ACTIONS, ALLOCATION_MODES, ALLOCATION_STATUSES, CONFIDENCE, ENTRY_FIELDS, EXECUTIVE_FIELDS, GROUPS, HOLDING_FIELDS, ACTION_FIELDS,
    CANDIDATE_FIELDS, METHODOLOGIES, NOTES, PRIORITIES, PROPOSAL_FIELDS, REFERENCE_FIELDS, SECTION_FIELDS, SECTIONS, STATUSES,
    VERSION, allocation_context, eligible_fields,
)

ALLOWED_KEYWORDS = frozenset({'type', 'properties', 'required', 'additionalProperties', 'enum', 'items', 'anyOf', '$ref', '$defs'})
SCHEMA_NAME = 'portfolio_assessment'


def _ref(name): return {'$ref': '#/$defs/' + name}
def _enum(values): return {'type': 'string', 'enum': list(values)}
def _obj(properties): return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}
def _array(items): return {'type': 'array', 'items': items}


def _legacy(sample):
    """Legacy envelope members (kept only so the response key set matches the validator's template)."""
    if isinstance(sample, str): return _ref('Blank')
    if isinstance(sample, dict):
        return _obj({k: _ref('TextList' if isinstance(v, list) else 'Blank') for k, v in sample.items()})
    if isinstance(sample, list): return _array(_ref('Nothing'))
    raise TypeError('Unsupported legacy template member')


def numerical_reference_schema(bundle, section, definitions):
    """Provider-compatible exact ID/field pairs, grouped without a Cartesian-product leak."""
    from portfolio_enhanced_ai import reference_candidates
    import hashlib
    by_identity = {}
    for identity, field in reference_candidates(bundle, section):
        by_identity.setdefault(identity, []).append(field)
    grouped = {}
    for identity, fields in by_identity.items(): grouped.setdefault(tuple(fields), []).append(identity)
    variants = []
    for fields, identities in grouped.items():
        signature = hashlib.sha256(json.dumps([fields,identities]).encode()).hexdigest()[:12]
        name = 'N' + signature[:8]
        field_name = 'F' + hashlib.sha256(json.dumps(fields).encode()).hexdigest()[:8]
        definitions[field_name] = _enum(fields)
        definitions[name] = _obj({'evidence_id': _enum(identities), 'field': _ref(field_name)})
        variants.append(_ref(name))
    if not variants: return _obj({'evidence_id':_enum(['']), 'field':_enum([''])})
    return variants[0] if len(variants)==1 else {'anyOf':variants}


def response_json_schema(bundle: dict, snapshot_id: str) -> dict:
    from portfolio_ai_response import response_template
    template = response_template(snapshot_id, enhanced=True)
    # Evidence identifiers stay plain strings: enumerating every supplied id would add several thousand characters
    # (and grow with holdings) against the 100,000-character request budget. Existence, relevance and eligibility
    # are enforced by local validation, which is authoritative either way.
    evidence_ids = sorted(bundle['references'])
    fields = sorted({f for i in evidence_ids if bundle['references'][i]['kind'] != 'existing_evidence' for f in eligible_fields(bundle, i)})
    context = allocation_context(bundle)
    tickers = [r['ticker'] for r in bundle['inventory']]
    defs = {
        'Text': {'type': 'string'},
        'Blank': _enum(['']),
        'TextList': _array(_ref('Text')),
        'Nothing': _obj({}),
        'EvidenceId': {'type': 'string'},
        'FieldName': _enum(fields or ['']),
        'Ticker': _enum(tickers),
        'EligibleTicker': _enum(context['eligible_tickers'] or ['']),
        'Reference': _obj({REFERENCE_FIELDS[0]: _ref('EvidenceId'), REFERENCE_FIELDS[1]: _ref('FieldName')}),
    }
    section = {SECTION_FIELDS[0]: _enum(STATUSES), SECTION_FIELDS[1]: _ref('Text'), SECTION_FIELDS[2]: _array(_ref('EvidenceId')),
               SECTION_FIELDS[3]: _array(_ref('Reference')), SECTION_FIELDS[4]: _array(_ref('Text'))}
    defs['Section'] = _obj(section)
    defs['ExecutiveSection'] = _obj({**section, **{f: _array(_ref('Text')) for f in EXECUTIVE_FIELDS}})
    defs['Holding'] = _obj({
        'ticker': _ref('Ticker'), 'action': _enum(ACTIONS), 'confidence': _enum(CONFIDENCE), 'evidence_ids': _array(_ref('EvidenceId')),
        'notes': _obj({n: _ref('Text') for n in NOTES}), 'strengths': _array(_ref('Text')), 'weaknesses': _array(_ref('Text')), 'limitations': _array(_ref('Text'))})
    assert tuple(defs['Holding']['properties']) == HOLDING_FIELDS
    entry_common = {'ticker': _ref('EligibleTicker'), **{k: (_array(_ref('EvidenceId')) if k == 'evidence_ids' else _ref('Text')) for k in ENTRY_FIELDS if k != 'ticker'}}
    defs['PercentEntry'] = _obj({**entry_common, 'percent': {'type': 'number'}})
    defs['AmountEntry'] = _obj({**entry_common, 'amount': {'type': 'number'}})
    defs['Proposal'] = _obj({PROPOSAL_FIELDS[0]: _enum(ALLOCATION_STATUSES), PROPOSAL_FIELDS[1]: _enum(ALLOCATION_MODES), PROPOSAL_FIELDS[2]: _ref('Text'),
                             PROPOSAL_FIELDS[3]: _array({'anyOf': [_ref('PercentEntry'), _ref('AmountEntry')]})})
    defs['Action'] = _obj({'id': _ref('Text'), 'group': _enum(GROUPS), 'consideration': _ref('Text'), 'reasoning': _ref('Text'), 'expected_benefit': _ref('Text'),
                           'downside': _ref('Text'), 'priority': _enum(PRIORITIES), 'dependencies': _array(_ref('Text')), 'evidence_ids': _array(_ref('EvidenceId')),
                           'numerical_references': _array(_ref('Reference'))})
    assert tuple(defs['Action']['properties']) == ACTION_FIELDS
    defs['Action']['properties']['numerical_references'] = _array(numerical_reference_schema(bundle,'prioritized_action_plan',defs))
    defs['Candidate'] = _obj({'ticker': _ref('Ticker'), 'reason': _ref('Text'), 'evidence_ids': _array(_ref('EvidenceId'))})
    assert tuple(defs['Candidate']['properties']) == CANDIDATE_FIELDS
    section_schemas = {}; section_cache = {}
    for name in SECTIONS:
        source = defs['ExecutiveSection' if name==SECTIONS[0] else 'Section']['properties']
        properties = {**source,'numerical_references':_array(numerical_reference_schema(bundle,name,defs))}
        signature=json.dumps(properties,sort_keys=True)
        if signature not in section_cache:
            section_name='S'+str(len(section_cache));section_cache[signature]=section_name;defs[section_name]=_obj(properties)
        section_schemas[name] = _ref(section_cache[signature])
    enhanced = _obj({
        'sections': _obj(section_schemas),
        'holdings': _array(_ref('Holding')),
        'allocations': _obj({'primary': _ref('Proposal'), 'alternatives': _array(_ref('Proposal'))}),
        'actions': _array(_ref('Action')), 'first_action_id': _ref('Text'), 'research_candidates': _array(_ref('Candidate')),
        'methodologies': _array(_enum(METHODOLOGIES)), 'completion': {'type': 'boolean', 'enum': [True]}})
    top = {}
    for key, sample in template.items():
        if key == 'schema_version': top[key] = _enum([VERSION])
        elif key == 'snapshot_id': top[key] = _enum([snapshot_id])
        elif key == 'enhanced_assessment': top[key] = enhanced
        else: top[key] = _legacy(sample)
    schema = _obj(top)
    def references(node):
        if isinstance(node,dict):
            result={node['$ref'].rsplit('/',1)[-1]} if '$ref' in node else set()
            for value in node.values():result |= references(value)
            return result
        if isinstance(node,list):return set().union(*(references(v) for v in node)) if node else set()
        return set()
    needed=references(schema);pending=list(needed)
    while pending:
        name=pending.pop()
        for other in references(defs[name])-needed:needed.add(other);pending.append(other)
    schema['$defs']={name:value for name,value in defs.items() if name in needed}
    violations = lint_strict_subset(schema)
    if violations: raise ValueError('Generated schema left the supported strict subset: ' + '; '.join(violations[:3]))
    return schema


def lint_strict_subset(node, path='$') -> list[str]:
    """Violations of the conservative strict subset (every object closed with all properties required)."""
    problems = []
    if isinstance(node, dict):
        for key in node:
            if path.endswith('properties') or path.endswith('$defs'): continue  # property/definition names
            if key not in ALLOWED_KEYWORDS: problems.append(f'{path}: unsupported keyword {key}')
        if node.get('type') == 'object':
            if node.get('additionalProperties') is not False: problems.append(f'{path}: additionalProperties must be false')
            if sorted(node.get('required', [])) != sorted(node.get('properties', {})): problems.append(f'{path}: every property must be required')
        for key, value in node.items():
            if isinstance(value, (dict, list)): problems.extend(lint_strict_subset(value, f'{path}.{key}'))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            if isinstance(value, (dict, list)): problems.extend(lint_strict_subset(value, f'{path}[{index}]'))
    return problems


def response_format(bundle: dict, snapshot_id: str) -> dict:
    return {'type': 'json_schema', 'json_schema': {'name': SCHEMA_NAME, 'strict': True, 'schema': response_json_schema(bundle, snapshot_id)}}


def serialized(value) -> str:
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
