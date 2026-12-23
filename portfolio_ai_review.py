"""Canonical numerical evidence and the auditable reviewed-derivative workflow.

Part 1 states, in one place, which evidence record is the canonical numerical representation of an application-owned
metric and which legacy records only duplicate it qualitatively. Nothing here changes what the validators accept.

Part 2 lets an owner review a *financially supported citation correction* to a provider response that failed local
validation. It never repairs a response in place:

* the original provider response is never modified and is archived byte-for-byte with its hash and findings;
* a correction is only *proposed*; it needs explicit, digest-bound human approval, one correction at a time;
* only a declared alias of an application-owned metric whose canonical value exists in the original captured evidence,
  is eligible for the exact section and agrees with the legacy value can be proposed; everything else is rejected;
* the model's allocations, actions, recommendations, numbers and narrative are never touched: any difference between the
  original and the derivative other than the listed citation edits is refused;
* the derivative has its own identity and provenance and is never represented as an untouched provider response or as an
  independently validated live generation.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import portfolio_enhanced_ai as E
import portfolio_ai_segments as P
import portfolio_ai_validation as V

REVIEW_VERSION = 'reviewed-derivative/1'
KIND = 'reviewed_derivative'
PROPOSED, APPROVED, REJECTED = 'PROPOSED', 'APPROVED', 'REJECTED'
STATEMENT = ('This Segment C is a reviewed derivative of an AI response that failed validation. It is not an untouched provider response '
             'and not an independently validated live generation; only the listed citation corrections differ from the original.')

# ----------------------------------------------------------------------------------------------------------------------
# Part 1: canonical numerical evidence
# ----------------------------------------------------------------------------------------------------------------------
# Legacy evidence records that merely duplicate an application-owned metric. Identifiers and field names only: values are
# always read from the captured bundle, never stated here. A legacy record is qualitative in the enhanced contract.
LEGACY_ALIASES = {
    'verified:health': dict(canonical='app:health', fields={'overall': 'health_score'},
                            reason='Legacy Health verification record; the enhanced contract cites the application Health record numerically.'),
}


def canonical_numerical_pairs(bundle: dict) -> dict:
    """Every (evidence_id, field) that may be cited numerically anywhere, with the sections that accept it."""
    pairs: dict = {}
    for section in E.SECTIONS:
        for pair in E.reference_candidates(bundle, section):
            pairs.setdefault(pair, []).append(section)
    return pairs


def canonical_evidence_audit(bundle: dict) -> dict:
    """Read-only verification that one canonical numerical representation exists per metric and legacy records are qualitative."""
    pairs = canonical_numerical_pairs(bundle)
    refs = bundle['references']
    legacy = []
    for identity in sorted(refs):
        record = refs[identity]
        if record['kind'] != 'existing_evidence': continue
        for field, value in record['values'].items():
            alias = LEGACY_ALIASES.get(identity)
            target = alias and alias['fields'].get(field)
            legacy.append(dict(evidence_id=identity, field=field, value=value, numerically_citable=(identity, field) in pairs,
                               declared_canonical=(dict(evidence_id=alias['canonical'], field=target, value=(refs.get(alias['canonical']) or {}).get('values', {}).get(target),
                                                       numerically_citable=(alias['canonical'], target) in pairs) if target else None)))
    declared = []
    for identity, alias in sorted(LEGACY_ALIASES.items()):
        canonical = refs.get(alias['canonical']); old = refs.get(identity)
        for legacy_field, canonical_field in alias['fields'].items():
            c = (canonical or {}).get('values', {}).get(canonical_field); l = ((old or {}).get('values') or {}).get(legacy_field)
            declared.append(dict(legacy=dict(evidence_id=identity, field=legacy_field, value=l, kind=(old or {}).get('kind')),
                                 canonical=dict(evidence_id=alias['canonical'], field=canonical_field, value=c, kind=(canonical or {}).get('kind')),
                                 values_agree=c is not None and l is not None and Decimal(str(c)) == Decimal(str(l)),
                                 legacy_numerically_citable=(identity, legacy_field) in pairs,
                                 canonical_numerically_citable=(alias['canonical'], canonical_field) in pairs,
                                 canonical_sections=sorted(pairs.get((alias['canonical'], canonical_field), []))))
    return dict(legacy_numeric_fields=legacy, declared_aliases=declared,
                any_legacy_numerically_citable=any(row['numerically_citable'] for row in legacy))


# ----------------------------------------------------------------------------------------------------------------------
# Part 2: proposals
# ----------------------------------------------------------------------------------------------------------------------
class ReviewError(ValueError):
    """A reviewed-derivative operation was refused; nothing was changed."""


def _sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _numerical_reference_locations(data: dict):
    """(path, section, reference) for every structured numerical reference in a segment payload."""
    for name, section in (data.get('sections') or {}).items():
        for index, row in enumerate((section or {}).get('numerical_references') or []):
            if isinstance(row, dict): yield 'sections.%s.numerical_references.%d' % (name, index), name, row
    for index, action in enumerate(data.get('actions') or []):
        for ref_index, row in enumerate((action or {}).get('numerical_references') or []):
            if isinstance(row, dict): yield 'actions.%d.numerical_references.%d' % (index, ref_index), 'prioritized_action_plan', row


def _container(data: dict, path: str) -> dict:
    """The section or action object that owns a numerical reference path (for its evidence_ids)."""
    parts = path.split('.')
    return data['sections'][parts[1]] if parts[0] == 'sections' else data['actions'][int(parts[1])]


def assess_reference(bundle: dict, section: str, reference: dict) -> dict:
    """Classify one cited (evidence_id, field): eligible, correctable (unambiguous) or rejected, with the reason."""
    identity, field = reference.get('evidence_id'), reference.get('field')
    if not isinstance(identity, str) or not isinstance(field, str): return dict(status='rejected', reason='malformed_reference')
    if (identity, field) in E.reference_candidates(bundle, section): return dict(status='eligible')
    refs = bundle['references']
    if identity not in refs: return dict(status='rejected', reason='unknown_evidence_identifier')
    alias = LEGACY_ALIASES.get(identity)
    if alias is None: return dict(status='rejected', reason='no_declared_canonical_record')
    canonical = alias['canonical']
    if canonical not in refs or refs[canonical]['kind'] == 'existing_evidence': return dict(status='rejected', reason='canonical_record_absent')
    # The intended metric: the requested field if the canonical record owns it, else the declared legacy-field mapping.
    intended = {f for f in (field if field in refs[canonical]['values'] else None, alias['fields'].get(field)) if f}
    if len(intended) != 1: return dict(status='rejected', reason='intended_metric_ambiguous_or_unsupported')
    target = next(iter(intended))
    if target not in E.eligible_fields(bundle, canonical): return dict(status='rejected', reason='canonical_field_unavailable')
    if (canonical, target) not in E.reference_candidates(bundle, section): return dict(status='rejected', reason='canonical_pair_not_eligible_for_section')
    legacy_fields = [lf for lf, cf in alias['fields'].items() if cf == target]
    legacy_values = refs[identity]['values']
    corroborating = [lf for lf in legacy_fields if lf in legacy_values and legacy_values[lf] is not None]
    if not corroborating: return dict(status='rejected', reason='no_corroborating_legacy_value')
    canonical_value = refs[canonical]['values'][target]
    if any(Decimal(str(legacy_values[lf])) != Decimal(str(canonical_value)) for lf in corroborating): return dict(status='rejected', reason='legacy_and_canonical_values_disagree')
    if 'value' in reference and (type(reference['value']) not in (int, float) or Decimal(str(reference['value'])) != Decimal(str(canonical_value))):
        return dict(status='rejected', reason='echoed_value_disagrees_with_canonical_evidence')
    return dict(status='correctable', proposed=dict(evidence_id=canonical, field=target), canonical_value=canonical_value, legacy_field=corroborating[0],
                legacy_value=legacy_values[corroborating[0]], canonical_status=refs[canonical]['status'], alias_reason=alias['reason'])


def correction_digest(correction: dict) -> str:
    """What a reviewer approves: location, original and proposed references and the evidence-id binding edit."""
    return _sha(_canonical_json({k: correction[k] for k in ('correction_id', 'location', 'section', 'original', 'proposed', 'evidence_ids_edit')}))


def propose_corrections(content: str, bundle: dict, snapshot_id: str, segment: str = 'C') -> dict:
    """Findings for the unchanged original plus any financially supported citation correction (proposal only)."""
    data = P.parse_segment(content, segment)
    findings = V.collect_findings(data, bundle, segment, snapshot_id)
    blocking = [f for f in findings if f['publication_blocked']]
    corrections, unsupported, covered = [], [], set()
    for path, section, reference in _numerical_reference_locations(data):
        hit = [f for f in blocking if f['field'] == path or f['field'].startswith(path + '.')]
        if not hit: continue
        verdict = assess_reference(bundle, section, reference)
        if verdict['status'] != 'correctable':
            unsupported.append(dict(location=path, original=dict(evidence_id=reference.get('evidence_id'), field=reference.get('field')), reason=verdict.get('reason', 'not_correctable'))); continue
        owner = _container(data, path); proposed = verdict['proposed']
        siblings = [(r.get('evidence_id'), r.get('field')) for p, _, r in _numerical_reference_locations(data) if p != path and p.rsplit('.', 1)[0] == path.rsplit('.', 1)[0]]
        if (proposed['evidence_id'], proposed['field']) in siblings:
            unsupported.append(dict(location=path, original=dict(evidence_id=reference['evidence_id'], field=reference['field']), reason='duplicate_after_correction')); continue
        bind = proposed['evidence_id'] not in owner.get('evidence_ids', [])
        if bind and len(owner.get('evidence_ids', [])) + 1 > E.LIMITS['evidence_ids']:
            unsupported.append(dict(location=path, original=dict(evidence_id=reference['evidence_id'], field=reference['field']), reason='evidence_binding_limit')); continue
        correction = dict(correction_id='C%d' % (len(corrections) + 1), kind='numerical_reference_identifier', segment=segment, section=section, location=path,
            original=dict(evidence_id=reference['evidence_id'], field=reference['field']), proposed=dict(proposed),
            evidence_ids_edit=(dict(path=path.rsplit('.numerical_references.', 1)[0] + '.evidence_ids', append=proposed['evidence_id']) if bind else None),
            basis=dict(canonical_evidence=proposed, canonical_value=verdict['canonical_value'], canonical_status=verdict['canonical_status'], legacy_evidence=dict(evidence_id=reference['evidence_id'], field=verdict['legacy_field'], value=verdict['legacy_value']),
                       eligible_for_section=section, alias_reason=verdict['alias_reason']),
            justification=('The cited identifier %s is the legacy verification alias of the application-owned record %s. Field %s exists on %s with captured value %s, which equals the '
                           'value %s of field %s on that alias record in the same original snapshot, and the pair is eligible for section %s. The original (%s, %s) is not an eligible pair because the legacy record has no %s field.'
                           % (reference['evidence_id'], proposed['evidence_id'], proposed['field'], proposed['evidence_id'], verdict['canonical_value'], verdict['legacy_value'], verdict['legacy_field'], section,
                              reference['evidence_id'], reference['field'], reference['field'])),
            original_findings=copy.deepcopy(hit), state=PROPOSED, approval=None)
        correction['digest'] = correction_digest(correction)
        corrections.append(correction); covered.update(id(f) for f in hit)
    uncovered = [f for f in blocking if id(f) not in covered]
    return dict(snapshot_id=snapshot_id, segment=segment, original_findings=findings, blocking_findings=blocking, corrections=corrections, unsupported=unsupported,
                uncorrectable_blocking_findings=uncovered, derivative_possible=bool(corrections) and not unsupported and not uncovered)


# ----------------------------------------------------------------------------------------------------------------------
# Derivative construction, approval and validation
# ----------------------------------------------------------------------------------------------------------------------
def _apply(data: dict, corrections: list) -> dict:
    derived = copy.deepcopy(data)
    for c in corrections:
        parts = c['location'].split('.')
        row = derived['sections'][parts[1]]['numerical_references'][int(parts[3])] if parts[0] == 'sections' else derived['actions'][int(parts[1])]['numerical_references'][int(parts[3])]
        if (row.get('evidence_id'), row.get('field')) != (c['original']['evidence_id'], c['original']['field']): raise ReviewError('The original reference no longer matches the proposal.')
        row['evidence_id'], row['field'] = c['proposed']['evidence_id'], c['proposed']['field']
        if c['evidence_ids_edit']:
            ids = _container(derived, c['location'])['evidence_ids']
            if c['evidence_ids_edit']['append'] not in ids: ids.append(c['evidence_ids_edit']['append'])
    return derived


def _diff_paths(a, b, path='$') -> list:
    if type(a) is not type(b): return [path]
    if isinstance(a, dict):
        if set(a) != set(b): return [path]
        return [p for k in a for p in _diff_paths(a[k], b[k], path + '.' + k)]
    if isinstance(a, list):
        if len(a) != len(b): return [path]
        return [p for i, (x, y) in enumerate(zip(a, b)) for p in _diff_paths(x, y, '%s.%d' % (path, i))]
    return [] if a == b else [path]


def _allowed_diff_paths(corrections: list) -> set:
    allowed = set()
    for c in corrections:
        base = '$.' + c['location']
        allowed |= {base + '.evidence_id', base + '.field'}
        if c['evidence_ids_edit']: allowed.add('$.' + c['evidence_ids_edit']['path'])
    return allowed


def build_derivative(content: str, original_source_sha256: str, bundle: dict, snapshot_id: str, segment: str = 'C', *, original_outcome: dict | None = None,
                     now: Callable[[], datetime] | None = None) -> dict:
    """Immutable derivative *proposal*: every correction PROPOSED, nothing approved, nothing applied to the original."""
    proposal = propose_corrections(content, bundle, snapshot_id, segment)
    if not proposal['corrections']: raise ReviewError('No financially supported citation correction exists for this response.')
    if proposal['unsupported'] or proposal['uncorrectable_blocking_findings']:
        raise ReviewError('The response has blocking findings that no supported citation correction resolves; no derivative can be offered.')
    created = (now or (lambda: datetime.now(timezone.utc)))().isoformat(timespec='seconds')
    original_hash = _sha(content)
    identity = 'rd-' + _sha(_canonical_json([original_hash, [c['digest'] for c in proposal['corrections']], snapshot_id, segment]))[:24]
    derived = _apply(P.parse_segment(content, segment), proposal['corrections'])
    derivative = dict(kind=KIND, review_version=REVIEW_VERSION, derivative_id=identity, status=PROPOSED, statement=STATEMENT, created_at=created, snapshot_id=snapshot_id, segment=segment,
        representation=dict(untouched_provider_response=False, independently_validated_live_generation=False, original_content_modified=False),
        original=dict(source_sha256=original_source_sha256, content_sha256=original_hash, outcome=copy.deepcopy(original_outcome or {}), findings=copy.deepcopy(proposal['original_findings']),
                      blocking_findings=copy.deepcopy(proposal['blocking_findings'])),
        corrections=proposal['corrections'], derived_content=json.dumps(derived, separators=(',', ':'), ensure_ascii=False), approvals=[])
    derivative['derived_content_sha256'] = _sha(derivative['derived_content'])
    verify_derivative(derivative, content)
    return derivative


def verify_derivative(derivative: dict, original_content: str) -> None:
    """Recompute the integrity facts: the original is byte-identical and only the listed citation edits differ."""
    if derivative.get('kind') != KIND or derivative.get('review_version') != REVIEW_VERSION: raise ReviewError('Not a reviewed derivative record.')
    if _sha(original_content) != derivative['original']['content_sha256']: raise ReviewError('The original response no longer matches its recorded hash.')
    if _sha(derivative['derived_content']) != derivative['derived_content_sha256']: raise ReviewError('The derivative content no longer matches its recorded hash.')
    if derivative['derivative_id'] != 'rd-' + _sha(_canonical_json([derivative['original']['content_sha256'], [c['digest'] for c in derivative['corrections']], derivative['snapshot_id'], derivative['segment']]))[:24]:
        raise ReviewError('The derivative identity does not match its content.')
    for c in derivative['corrections']:
        if c['digest'] != correction_digest(c): raise ReviewError('A correction was altered after it was proposed.')
    original, derived = json.loads(original_content), json.loads(derivative['derived_content'])
    extra = set(_diff_paths(original, derived)) - _allowed_diff_paths(derivative['corrections'])
    if extra: raise ReviewError('The derivative differs from the original outside the listed citation corrections: ' + ', '.join(sorted(extra)[:5]))
    if derived != _apply(original, derivative['corrections']): raise ReviewError('The derivative is not the exact application of its corrections.')


def approve_correction(derivative: dict, correction_id: str, *, reviewer: str, digest: str, confirm: bool, now: Callable[[], datetime] | None = None) -> dict:
    """Record one explicit human approval. Returns a new record; the digest binds the approval to exactly what the reviewer saw."""
    if confirm is not True: raise ReviewError('Explicit confirmation is required.')
    if not isinstance(reviewer, str) or len(reviewer.strip()) < 2 or len(reviewer) > 120 or re.search(r'[\x00-\x1f<>]', reviewer): raise ReviewError('A named reviewer is required.')
    updated = copy.deepcopy(derivative)
    target = next((c for c in updated['corrections'] if c['correction_id'] == correction_id), None)
    if target is None: raise ReviewError('Unknown correction.')
    if target['state'] != PROPOSED: raise ReviewError('The correction is not awaiting approval.')
    if digest != target['digest']: raise ReviewError('The approval does not match the proposed correction.')
    stamp = (now or (lambda: datetime.now(timezone.utc)))().isoformat(timespec='seconds')
    target['state'] = APPROVED; target['approval'] = dict(reviewer=reviewer.strip(), approved_at=stamp, digest=digest)
    updated['approvals'].append(dict(correction_id=correction_id, **target['approval']))
    if all(c['state'] == APPROVED for c in updated['corrections']): updated['status'] = APPROVED
    return updated


def reject_correction(derivative: dict, correction_id: str, *, reviewer: str, now: Callable[[], datetime] | None = None) -> dict:
    updated = copy.deepcopy(derivative)
    target = next((c for c in updated['corrections'] if c['correction_id'] == correction_id), None)
    if target is None or target['state'] != PROPOSED: raise ReviewError('The correction is not awaiting a decision.')
    target['state'] = REJECTED; target['approval'] = dict(reviewer=str(reviewer).strip(), rejected_at=(now or (lambda: datetime.now(timezone.utc)))().isoformat(timespec='seconds'))
    updated['status'] = REJECTED
    return updated


def validate_combined(derivative: dict, bundle: dict, parts: dict) -> dict:
    """Complete independent validation of the derivative segment combined with the original validated A and B segments."""
    snapshot_id = derivative['snapshot_id']; result = dict(snapshot_id=snapshot_id, segment_findings={}, errors=[])
    derived = json.loads(derivative['derived_content'])
    for key in ('A', 'B'):
        try: P.validate_segment(json.dumps(parts[key]), key, bundle, snapshot_id); result['segment_findings'][key] = V.collect_findings(parts[key], bundle, key, snapshot_id)
        except P.SegmentValidationError as exc: result['errors'].append('Segment %s: %s' % (key, exc)); result['segment_findings'][key] = getattr(exc, 'findings', [])
    findings = V.collect_findings(derived, bundle, derivative['segment'], snapshot_id); result['segment_findings'][derivative['segment']] = findings
    try: P.validate_segment(derivative['derived_content'], derivative['segment'], bundle, snapshot_id)
    except P.SegmentValidationError as exc: result['errors'].append('Segment %s: %s' % (derivative['segment'], exc))
    if not result['errors']:
        whole = dict(parts, **{derivative['segment']: derived})
        blocking, cross = P.cross_check(whole, bundle, snapshot_id)
        result.update(cross_segment_blocking=blocking, cross_segment_findings=cross)
        if blocking: result['errors'].append('Cross-segment: ' + str(blocking[0]))
        else:
            assembled = P.assemble(whole, snapshot_id)
            result['assembled'] = assembled
            try:
                from portfolio_ai_response import validate_response
                validated = validate_response(json.dumps(assembled), snapshot_id, {r['ticker'] for r in bundle['inventory']}, {}, enhanced_bundle=bundle, require_enhanced=True)
                enhanced = validated['enhanced_assessment']
                result['complete_validator']=dict(passed=True, sections=len(enhanced['sections']), holdings=len(enhanced['holdings']), findings=enhanced.get('validation_findings', []))
            except (ValueError, TypeError, KeyError) as exc:
                result['errors'].append('Complete validator: %s' % exc); result['complete_validator'] = dict(passed=False, findings=getattr(exc, 'findings', []))
    all_findings = []
    for f in [f for rows in result['segment_findings'].values() for f in rows] + (result.get('complete_validator') or {}).get('findings', []):
        if f not in all_findings: all_findings.append(f)
    result['blocking_findings'] = [f for f in all_findings if f.get('publication_blocked')]
    result['warnings'] = [f for f in all_findings if not f.get('publication_blocked')]
    result['passed'] = not result['errors'] and not result['blocking_findings']
    return result


def publication_blockers(derivative: dict, *, snapshot_expired: bool) -> list:
    """Reasons a reviewed derivative may not be published as an assessment (expiration policy is never extended)."""
    reasons = []
    if derivative.get('status') != APPROVED: reasons.append('Not every correction has explicit human approval.')
    if snapshot_expired: reasons.append('The original snapshot has expired; it may be inspected historically but not presented as current.')
    return reasons


# ----------------------------------------------------------------------------------------------------------------------
# Durable, append-only review store (any directory; the application never points it at production records by default)
# ----------------------------------------------------------------------------------------------------------------------
_LOCK = threading.Lock()


class ReviewStore:
    """One immutable proposal file, a verbatim copy of the original response and an append-only event log per derivative."""

    def __init__(self, directory: Path): self.directory = Path(directory)

    def _file(self, identity: str, suffix: str) -> Path:
        if not re.fullmatch(r'rd-[0-9a-f]{24}', identity): raise ReviewError('Invalid derivative identifier.')
        return self.directory / (identity + suffix)

    def _append(self, identity: str, event: dict) -> None:
        with open(self._file(identity, '.events.jsonl'), 'a', encoding='utf-8', newline='\n') as handle: handle.write(json.dumps(event, sort_keys=True) + '\n')

    def create(self, derivative: dict, original_content: str, *, extra_protected: tuple = ()) -> None:
        verify_derivative(derivative, original_content)
        with _LOCK:
            self.directory.mkdir(parents=True, exist_ok=True)
            proposal, original = self._file(derivative['derivative_id'], '.proposal.json'), self._file(derivative['derivative_id'], '.original-response.txt')
            if proposal.exists() or original.exists(): raise ReviewError('This derivative already exists; records are immutable.')
            if any(Path(p).resolve() in (proposal.resolve(), original.resolve()) for p in extra_protected): raise ReviewError('The store would overwrite a protected original record.')
            original.write_bytes(original_content.encode('utf-8'))
            frozen = {k: v for k, v in derivative.items() if k not in ('status', 'approvals')}
            frozen['corrections'] = [dict(c, state=PROPOSED, approval=None) for c in derivative['corrections']]
            proposal.write_text(json.dumps(frozen, indent=1), encoding='utf-8')
            self._append(derivative['derivative_id'], dict(event='PROPOSED', at=derivative['created_at'], digests=[c['digest'] for c in derivative['corrections']]))

    def load(self, identity: str) -> dict:
        """Current record: immutable proposal replayed with its append-only approval events. Integrity is re-verified on every load."""
        proposal = json.loads(self._file(identity, '.proposal.json').read_text(encoding='utf-8'))
        original = self._file(identity, '.original-response.txt').read_bytes().decode('utf-8')
        record = dict(proposal, status=PROPOSED, approvals=[])
        verify_derivative(record, original)
        events = [json.loads(line) for line in self._file(identity, '.events.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
        for event in events[1:]:
            if event['event'] == 'APPROVED':
                record = approve_correction(record, event['correction_id'], reviewer=event['reviewer'], digest=event['digest'], confirm=True, now=lambda at=event['at']: datetime.fromisoformat(at))
            elif event['event'] == 'REJECTED': record = reject_correction(record, event['correction_id'], reviewer=event['reviewer'], now=lambda at=event['at']: datetime.fromisoformat(at))
            else: raise ReviewError('Unknown review event.')
        return record

    def original_response(self, identity: str) -> str: return self._file(identity, '.original-response.txt').read_bytes().decode('utf-8')

    def approve(self, identity: str, correction_id: str, *, reviewer: str, digest: str, confirm: bool, now: Callable[[], datetime] | None = None) -> dict:
        with _LOCK:
            record = approve_correction(self.load(identity), correction_id, reviewer=reviewer, digest=digest, confirm=confirm, now=now)
            approval = next(c['approval'] for c in record['corrections'] if c['correction_id'] == correction_id)
            self._append(identity, dict(event='APPROVED', correction_id=correction_id, reviewer=approval['reviewer'], digest=digest, at=approval['approved_at']))
            return record

    def reject(self, identity: str, correction_id: str, *, reviewer: str, now: Callable[[], datetime] | None = None) -> dict:
        with _LOCK:
            record = reject_correction(self.load(identity), correction_id, reviewer=reviewer, now=now)
            approval = next(c['approval'] for c in record['corrections'] if c['correction_id'] == correction_id)
            self._append(identity, dict(event='REJECTED', correction_id=correction_id, reviewer=approval['reviewer'], at=approval['rejected_at']))
            return record


# ----------------------------------------------------------------------------------------------------------------------
# Provenance presentation (used by the viewer, the export and any future publication path)
# ----------------------------------------------------------------------------------------------------------------------
def provenance_metadata(derivative: dict, publication: dict | None = None) -> dict:
    """Compact, persistable provenance. Never contains the provider response itself, only hashes and the corrections."""
    record = dict(kind=KIND, review_version=derivative['review_version'], derivative_id=derivative['derivative_id'], status=derivative['status'], statement=STATEMENT,
        segment=derivative['segment'], snapshot_id=derivative['snapshot_id'], created_at=derivative['created_at'],
        original_source_sha256=derivative['original']['source_sha256'], original_content_sha256=derivative['original']['content_sha256'], derived_content_sha256=derivative['derived_content_sha256'],
        original_outcome=copy.deepcopy(derivative['original'].get('outcome') or {}), original_blocking_findings=copy.deepcopy(derivative['original']['blocking_findings']),
        corrections=[dict(correction_id=c['correction_id'], section=c['section'], location=c['location'], original=c['original'], proposed=c['proposed'], evidence_ids_edit=c['evidence_ids_edit'],
                          justification=c['justification'], state=c['state'], approval=c['approval'], digest=c['digest']) for c in derivative['corrections']],
        untouched_provider_response=False, independently_validated_live_generation=False)
    if publication: record['publication'] = copy.deepcopy(publication)
    return record


def _et(value) -> str:
    """Eastern display time followed by the stored UTC value, so exports keep the audit-grade timestamp."""
    from portfolio_ai_presentation import eastern_timestamp, parse_utc
    parsed = parse_utc(value)
    return eastern_timestamp(value) if parsed is None else '%s (UTC %s)' % (eastern_timestamp(value), parsed.isoformat(timespec='seconds'))


def reviewed_status(provenance: dict, freshness: str | None, now=None) -> dict:
    """Current versus historical standing of a reviewed assessment. Expiration is never extended; UTC internally."""
    from portfolio_ai_presentation import parse_utc
    now = parse_utc(now) if now is not None else datetime.now(timezone.utc)
    state = provenance.get('status')
    if state == REJECTED: return dict(state='rejected', reason='The review was rejected.')
    if state != APPROVED: return dict(state='proposed', reason='Not every correction has explicit human approval.')
    publication = provenance.get('publication') or {}
    expires = parse_utc(publication.get('snapshot_expires_at'))
    if expires is not None and now >= expires:
        return dict(state='historical', reason='The original snapshot expired.', expires_at=expires.isoformat(timespec='seconds'))
    fresh = str(freshness or 'unknown')
    if fresh in ('current', 'market_movement'): return dict(state='current', reason='', expires_at=expires.isoformat(timespec='seconds') if expires else None)
    if fresh == 'outdated': return dict(state='historical', reason='Portfolio or supporting-data information (for example a holding, a setting, or fund sector-data eligibility) changed after this assessment.', expires_at=expires.isoformat(timespec='seconds') if expires else None)
    return dict(state='historical', reason='Whether the portfolio still matches this assessment could not be verified.' if fresh == 'unknown' else 'Viewed as a historical selection.', expires_at=expires.isoformat(timespec='seconds') if expires else None)


def concise_notice(provenance: dict, *, freshness: str | None = None, now=None) -> dict:
    """The short, always-visible reviewed-assessment notice (everything else lives in the expandable provenance panel)."""
    standing = reviewed_status(provenance, freshness, now)
    corrections = provenance.get('corrections', [])
    approvals = [c.get('approval') or {} for c in corrections if c.get('state') == APPROVED]
    reviewers = ', '.join(dict.fromkeys(a.get('reviewer', '') for a in approvals if a.get('reviewer')))
    when = _et(approvals[-1].get('approved_at')).split(' (UTC')[0] if approvals else ''
    count = len(corrections)
    noun = '%d citation correction%s' % (count, '' if count == 1 else 's')
    if standing['state'] == 'proposed':
        headline = 'Proposed reviewed assessment — awaiting approval'
        body = '%s proposed, not yet approved. Owner inspection only; this is not a published assessment.' % noun[0].upper() + noun[1:]
    elif standing['state'] == 'rejected':
        headline = 'Reviewed assessment — rejected'
        body = 'The proposed correction was rejected. This is not a published assessment.'
    else:
        headline = 'Reviewed assessment — not an untouched live AI generation'
        body = '%s approved by %s on %s. Analysis, numbers and recommendations are unchanged; only the evidence citation was corrected.' % (noun[0].upper() + noun[1:], reviewers or 'a named reviewer', when)
    status = {'current': 'CURRENT', 'historical': 'HISTORICAL', 'proposed': 'NOT PUBLISHED', 'rejected': 'REJECTED'}[standing['state']]
    detail = ''
    if standing['state'] == 'current' and standing.get('expires_at'): detail = 'Valid until %s (captured snapshot values, not live holdings).' % _et(standing['expires_at']).split(' (UTC')[0]
    elif standing['state'] == 'current': detail = 'Captured snapshot values, not live holdings.'
    elif standing['state'] == 'historical': detail = '%s For historical inspection only; do not treat as current.' % standing['reason']
    return dict(headline=headline, body=body, status=status, state=standing['state'], status_detail=detail)


def provenance_sections(provenance: dict, *, freshness: str | None = None, now=None) -> list:
    """Ordered (title, lines) groups for the expandable panel and the export. Nothing is omitted or shortened."""
    status = provenance.get('status')
    publication = provenance.get('publication') or {}
    corrections = provenance.get('corrections', [])
    standing = reviewed_status(provenance, freshness, now)
    review = [provenance.get('statement', STATEMENT),
              'Derivative identity: %s (segment %s, snapshot %s)' % (provenance.get('derivative_id'), provenance.get('segment'), provenance.get('snapshot_id')),
              'Review status: %s; created %s' % (status, _et(provenance.get('created_at')))]
    if publication:
        review += ['Published for inspection: %s' % _et(publication.get('published_at')),
                   'Original snapshot captured: %s; expiration: %s' % (_et(publication.get('snapshot_generated_at')), _et(publication.get('snapshot_expires_at')))]
    decisions = []
    for c in corrections:
        approval = c.get('approval') or {}
        decision = ('approved by %s at %s' % (approval.get('reviewer'), _et(approval.get('approved_at')))) if c['state'] == APPROVED else ('rejected by %s' % approval.get('reviewer')) if c['state'] == REJECTED else 'awaiting explicit human approval'
        decisions += ['Correction %s in %s: original %s / %s → proposed %s / %s (%s)' % (c['correction_id'], c['location'], c['original']['evidence_id'], c['original']['field'], c['proposed']['evidence_id'], c['proposed']['field'], decision),
                      'Justification: ' + c['justification'], 'Correction digest (SHA-256): %s' % c.get('digest')]
        if c.get('evidence_ids_edit'): decisions.append('Evidence binding edit: append %s to %s' % (c['evidence_ids_edit']['append'], c['evidence_ids_edit']['path']))
    rejection = ['Original rejection: %s' % ('; '.join('%s — %s' % (f.get('field'), f.get('actual_violation')) for f in provenance.get('original_blocking_findings', [])) or 'none recorded')]
    outcome = provenance.get('original_outcome') or {}
    if outcome:
        detail = outcome.get('detail')
        detail_text = ', '.join('%s: %s' % (k.replace('_', ' '), v) for k, v in sorted(detail.items()) if v is not None) if isinstance(detail, dict) else str(detail or '')
        rejection.append('Original attempt outcome: %s%s%s' % (outcome.get('status'), (' at ' + _et(outcome['recorded_at'])) if outcome.get('recorded_at') else '', (' — ' + detail_text) if detail_text else ''))
    hashes = ['Original provider response SHA-256: %s' % provenance.get('original_source_sha256'), 'Original content SHA-256: %s' % provenance.get('original_content_sha256'),
              'Derivative content SHA-256: %s' % provenance.get('derived_content_sha256')]
    technical = ['Review format: %s' % provenance.get('review_version'), 'Untouched provider response: %s; independently validated live generation: %s' % ('yes' if provenance.get('untouched_provider_response') else 'no', 'yes' if provenance.get('independently_validated_live_generation') else 'no')]
    if publication:
        technical += ['Provider requests made for this assessment: %s' % publication.get('provider_requests', 0), 'Publication workflow: %s' % publication.get('workflow', 'unspecified')]
        if publication.get('revalidation'): technical.append('Re-validation: %s' % publication['revalidation'])
        for key, record in sorted((publication.get('original_segments') or {}).items()):
            technical.append('Original Segment %s checkpoint SHA-256: %s (created %s)' % (key, record.get('checkpoint_sha256'), _et(record.get('created_at_utc'))))
        if publication.get('original_snapshot_sha256'): technical.append('Original stored snapshot record SHA-256: %s' % publication['original_snapshot_sha256'])
    if freshness:
        technical.append('Snapshot freshness: %s. %s' % (freshness, 'Values are captured snapshot values, not live holdings.' if standing['state'] == 'current' or str(freshness) in ('current', 'market_movement') and standing['state'] != 'historical' else 'This is a historical assessment and must not be treated as current.'))
    return [('Review decision', review), ('Correction details', decisions), ('Rejection history', rejection), ('Content hashes', hashes), ('Technical provenance', technical)]


def provenance_lines(provenance: dict, *, freshness: str | None = None, now=None) -> list:
    """Complete Markdown provenance for exports (the viewer shows the concise notice and the same sections in an expandable panel)."""
    status = provenance.get('status')
    headline = {PROPOSED: 'REVIEWED DERIVATIVE — PROPOSED, NOT APPROVED (owner inspection only; not a published assessment)',
                APPROVED: 'REVIEWED DERIVATIVE — corrections approved by a human reviewer',
                REJECTED: 'REVIEWED DERIVATIVE — REJECTED'}.get(status, 'REVIEWED DERIVATIVE')
    notice = concise_notice(provenance, freshness=freshness, now=now)
    lines = ['## ' + headline, '%s Status: %s. %s' % (notice['body'], notice['status'], notice['status_detail']) if notice['status_detail'] else '%s Status: %s.' % (notice['body'], notice['status'])]
    for title, rows in provenance_sections(provenance, freshness=freshness, now=now):
        lines.append('**%s**' % title)
        lines.extend('- ' + row for row in rows)
    return lines


def mark_integrated_result(integrated: dict, derivative: dict, publication: dict | None = None) -> dict:
    """Make persisted metadata describe a reviewed derivative honestly (the assembled content is not original provider content)."""
    integrated['reviewed_derivative'] = provenance_metadata(derivative, publication)
    # No generation happened in this publication: there is no meaningful duration, so none is recorded (the UI and export omit it).
    integrated['request_duration_seconds'] = None
    (integrated.get('context_diagnostics') or {}).pop('request_duration_seconds', None)
    if 'original_provider_content' in integrated:
        integrated['assembled_content_with_reviewed_derivative'] = integrated.pop('original_provider_content')
    execution = integrated.get('execution') or {}
    for record in execution.get('segments', []):
        if record.get('segment') == derivative['segment']:
            record.update(status='reviewed_derivative', cost_scope='none', validation='reviewed_derivative_validated_offline')
        else: record.update(status='original_validated_segment', cost_scope='previous_execution')
    summary = execution.get('summary')
    if summary is not None: summary.update(provider_requests=0, completed_requests=0, failed_requests=0, reviewed_derivative=derivative['derivative_id'])
    return integrated
