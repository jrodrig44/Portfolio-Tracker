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


def numerical_reference_schema(bundle, section, definitions, shared_global=None):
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
        field_name = 'F' + hashlib.sha256(json.dumps(fields).encode()).hexdigest()[:8]
        definitions[field_name] = _enum(fields)
        scoped = [i for i in identities if bundle['references'][i]['ticker'] is None]
        # Identifiers about no single security are enumerated once (shared with the evidence_ids definitions); security-specific ones stay inline.
        for part, is_global in ((scoped, True), ([i for i in identities if bundle['references'][i]['ticker'] is not None], False)):
            if not part: continue
            name = 'N' + hashlib.sha256(json.dumps([fields, part]).encode()).hexdigest()[:8]
            if is_global and shared_global is not None:
                key = hashlib.sha256(json.dumps(part).encode()).hexdigest()[:8]
                definitions['EG' + key] = _enum(part); shared_global.add('EG' + key)
                evidence = _ref('EG' + key)
            else: evidence = _enum(part)
            definitions[name] = _obj({'evidence_id': evidence, 'field': _ref(field_name)})
            variants.append(_ref(name))
    if not variants: return _obj({'evidence_id':_enum(['']), 'field':_enum([''])})
    return variants[0] if len(variants)==1 else {'anyOf':variants}


def _union(options):
    options = list(options)
    return options[0] if len(options) == 1 else {'anyOf': options}


def response_json_schema(bundle: dict, snapshot_id: str) -> dict:
    """Strict schema in which every validator-restricted value is structural (Phase 5B.5 consistency audit).

    Evidence identifiers are enumerated once in shared definitions (GlobalEvidence for records about no single security, one TickerEvidence
    per security) and composed by ``anyOf``; there is no unrestricted-string fallback. Holdings, allocation entries and research candidates are
    ticker-specific variants so a record can only cite its own security's evidence, within its own confidence ceiling and action limits."""
    from portfolio_ai_response import response_template
    from portfolio_enhanced_ai import evidence_universe, allowed_section_statuses, allowed_allocation_statuses, allowed_holding_actions, allowed_holding_confidence, allowed_action_priorities
    template = response_template(snapshot_id, enhanced=True)
    fields = sorted({f for i in bundle['references'] if bundle['references'][i]['kind'] != 'existing_evidence' for f in eligible_fields(bundle, i)})
    context = allocation_context(bundle)
    tickers = [r['ticker'] for r in bundle['inventory']]
    universe = evidence_universe(bundle)
    if not universe['all_ids']: raise ValueError('The evidence registry is empty; no strict evidence enumeration can be generated.')
    defs = {
        'Text': {'type': 'string'},
        'Blank': _enum(['']),
        'TextList': _array(_ref('Text')),
        'Nothing': _obj({}),
        'FieldName': _enum(fields or ['']),
        'Ticker': _enum(tickers),
        'Notes': _obj({n: _ref('Text') for n in NOTES}),
    }
    shared = {}
    def enum_ref(values):               # identical enumerations are defined once and referenced
        key = tuple(values)
        if key not in shared: shared[key] = 'En%d' % len(shared); defs[shared[key]] = _enum(values)
        return _ref(shared[key])
    # ---- evidence identifiers: one shared enumeration per scope --------------------------------------------------------
    ticker_defs = {}
    for number, (ticker, ids) in enumerate(sorted(universe['by_ticker'].items())):
        defs['TE%d' % number] = _enum(ids); ticker_defs[ticker] = 'TE%d' % number
    shared_global = set()               # global enumerations created by the numerical-reference definitions; GlobalEvidence is assembled from them
    def scoped_evidence(ticker):        # records about no security, or about this one (the validator's holding/entry predicate)
        options = ([_ref('GlobalEvidence')] if universe['general'] else []) + ([_ref(ticker_defs[ticker])] if ticker in ticker_defs else [])
        return _union(options)
    defs['Reference'] = _obj({REFERENCE_FIELDS[0]: _ref('EvidenceId'), REFERENCE_FIELDS[1]: _ref('FieldName')})
    # ---- analytical sections: per-section statuses, shared evidence, exact numerical-reference pairs ------------------------
    def section_properties(name):
        base = {SECTION_FIELDS[0]: enum_ref(allowed_section_statuses(bundle, name)), SECTION_FIELDS[1]: _ref('Text'), SECTION_FIELDS[2]: _array(_ref('EvidenceId')),
                SECTION_FIELDS[3]: _array(numerical_reference_schema(bundle, name, defs, shared_global)), SECTION_FIELDS[4]: _ref('TextList')}
        return {**base, **({f: _ref('TextList') for f in EXECUTIVE_FIELDS} if name == SECTIONS[0] else {})}
    # ---- holdings: one variant per security ------------------------------------------------------------------------------
    holding_variants = []
    for number, ticker in enumerate(tickers):
        defs['H%d' % number] = _obj({
            'ticker': _enum([ticker]), 'action': enum_ref(allowed_holding_actions(bundle, ticker)), 'confidence': enum_ref(allowed_holding_confidence(bundle, ticker)),
            'evidence_ids': _array(scoped_evidence(ticker)), 'notes': _ref('Notes'), 'strengths': _ref('TextList'), 'weaknesses': _ref('TextList'), 'limitations': _ref('TextList')})
        assert tuple(defs['H%d' % number]['properties']) == HOLDING_FIELDS
        holding_variants.append(_ref('H%d' % number))
    defs['Holding'] = _union(holding_variants) if holding_variants else _obj({'ticker': _enum([''])})
    # ---- allocation proposals: mode-specific entries, one variant per eligible security --------------------------------------
    def entries(mode):
        numeric = 'percent' if mode == 'percent' else 'amount'
        variants = []
        for number, ticker in enumerate(context['eligible_tickers']):
            name = ('PE%d' if mode == 'percent' else 'AE%d') % number
            defs[name] = _obj({'ticker': _enum([ticker]), 'reason': _ref('Text'), 'expected_benefit': _ref('Text'), 'risks': _ref('Text'), 'evidence_ids': _array(scoped_evidence(ticker)), numeric: {'type': 'number'}})
            assert [k for k in defs[name]['properties'] if k != numeric] == list(ENTRY_FIELDS)
            variants.append(_ref(name))
        if not variants:
            name = 'PE_' if mode == 'percent' else 'AE_'
            defs[name] = _obj({'ticker': _enum(['']), 'reason': _ref('Text'), 'expected_benefit': _ref('Text'), 'risks': _ref('Text'), 'evidence_ids': _array(_ref('EvidenceId')), numeric: {'type': 'number'}})
            variants.append(_ref(name))
        return _array(_union(variants))
    statuses = allowed_allocation_statuses(bundle)
    # The allocation instruction requires percent mode (the application converts percents to cents). The local validator still accepts dollars mode,
    # but it is deliberately not offered by the schema, which also keeps every request well inside the provider limit.
    assert set(ALLOCATION_MODES) == {'percent', 'dollars'}
    defs['Proposal'] = _obj({PROPOSAL_FIELDS[0]: enum_ref(statuses), PROPOSAL_FIELDS[1]: _enum(['percent']), PROPOSAL_FIELDS[2]: _ref('Text'), PROPOSAL_FIELDS[3]: entries('percent')})
    # ---- actions and research candidates ----------------------------------------------------------------------------------
    defs['Action'] = _obj({'id': _ref('Text'), 'group': enum_ref(GROUPS), 'consideration': _ref('Text'), 'reasoning': _ref('Text'), 'expected_benefit': _ref('Text'),
                           'downside': _ref('Text'), 'priority': enum_ref(allowed_action_priorities(bundle)), 'dependencies': _ref('TextList'), 'evidence_ids': _array(_ref('EvidenceId')),
                           'numerical_references': _array(numerical_reference_schema(bundle, 'prioritized_action_plan', defs, shared_global))})
    assert tuple(defs['Action']['properties']) == ACTION_FIELDS
    candidate_variants = []
    for number, (ticker, ids) in enumerate(sorted(universe['candidates'].items())):
        defs['CE%d' % number] = _enum(ids)
        defs['C%d' % number] = _obj({'ticker': _enum([ticker]), 'reason': _ref('Text'), 'evidence_ids': _array(_ref('CE%d' % number))})
        assert tuple(defs['C%d' % number]['properties']) == CANDIDATE_FIELDS
        candidate_variants.append(_ref('C%d' % number))
    defs['Candidate'] = _union(candidate_variants) if candidate_variants else _obj({'ticker': _enum(['']), 'reason': _ref('Text'), 'evidence_ids': _array(_enum(['']))})
    section_schemas = {}; section_cache = {}
    for name in SECTIONS:
        properties = section_properties(name)
        signature=json.dumps(properties,sort_keys=True)
        if signature not in section_cache:
            section_name='S'+str(len(section_cache));section_cache[signature]=section_name;defs[section_name]=_obj(properties)
        section_schemas[name] = _ref(section_cache[signature])
    # ---- GlobalEvidence = the shared numerical-reference enumerations plus any other record about no single security ------------------------
    covered = {i for name in shared_global for i in defs[name]['enum']}
    rest = [i for i in universe['general'] if i not in covered]
    if rest: defs['GlobalRest'] = _enum(rest)
    parts = sorted(shared_global) + (['GlobalRest'] if rest else [])
    if parts: defs['GlobalEvidence'] = _union([_ref(n) for n in parts])
    defs['EvidenceId'] = _union(([_ref('GlobalEvidence')] if parts else []) + [_ref(name) for name in ticker_defs.values()])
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
