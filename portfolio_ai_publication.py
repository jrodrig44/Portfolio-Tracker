"""Publication of an approved reviewed derivative through the normal validated persistence workflow.

Nothing here generates anything. The approved Segment C derivative and the two original, already validated A and B payloads are
replayed by a local client that cannot reach a network, through the *same* orchestration an ordinary manual assessment uses:
snapshot continuation (only while the stored snapshot has not expired and the portfolio has not materially changed), strict
per-segment validation under the *current* validator, cross-segment checks, the complete validator and atomic persistence.
The original A/B checkpoints were bound to schema and instruction hashes that the later validation-architecture correction
superseded, so they cannot be reused by binding; their payloads (integrity digest, snapshot and fingerprint verified) are
instead re-validated in full. Originals are only read: new records are written to a separate publication runtime directory.

* exactly one assessment per derivative (the history primary key is the snapshot identity; a second attempt is refused);
* expiration and genuine material change are never bypassed; an ineligible derivative stays available for historical inspection;
* the persisted assessment carries the reviewed-derivative provenance and is never represented as an untouched live generation.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import portfolio_ai_review as R
import portfolio_ai_segments as P
from nicegui_app.services.ai_snapshot import AIAnalysisSnapshotService
from portfolio_ai_acceptance import AcceptancePlanError, SnapshotStore, continuation_state, controlled_plan

ENV_STORE, ENV_ID, ENV_SOURCE = 'PORTFOLIO_REVIEWED_DERIVATIVE_STORE', 'PORTFOLIO_REVIEWED_DERIVATIVE_ID', 'PORTFOLIO_REVIEWED_SOURCE_RUNTIME'
WORKFLOW = ('Reviewed-derivative publication through the normal validated persistence workflow: the original validated A and B responses and the approved C '
            'replayed locally and re-validated in full (no provider request, no new generation)')


class PublicationRefused(ValueError):
    """Publication was refused; nothing was written. ``reasons`` explains why."""
    def __init__(self, reasons):
        self.reasons = list(reasons); super().__init__('; '.join(self.reasons))


def configured_review(environ=None):
    """(store directory, derivative id, source runtime) when the application was started with a reviewed derivative, else None."""
    env = os.environ if environ is None else environ
    store, identity = str(env.get(ENV_STORE) or '').strip(), str(env.get(ENV_ID) or '').strip()
    if not store or not identity: return None
    source = str(env.get(ENV_SOURCE) or '').strip()
    return dict(store=Path(store), derivative_id=identity, source_runtime=Path(source) if source else P.runtime_dir())


def _sha(path: Path) -> str: return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _utc(epoch: float) -> datetime: return datetime.fromtimestamp(epoch, timezone.utc)


def _paths(runtime: Path, snapshot_id: str):
    snapshots, checkpoints = SnapshotStore(Path(runtime) / 'acceptance'), P.CheckpointStore(Path(runtime) / 'checkpoints')
    return dict(snapshot=snapshots._path(snapshot_id), A=checkpoints._path(snapshot_id, 'A'), B=checkpoints._path(snapshot_id, 'B'))


def effective_expiration(source_runtime: Path, snapshot_id: str) -> datetime:
    """The earliest moment the stored snapshot or either original checkpoint stops being reusable (read-only)."""
    moments = [_utc(SnapshotStore(Path(source_runtime) / 'acceptance').expires_at(snapshot_id))]
    for key in ('A', 'B'):
        try: record = json.loads(_paths(source_runtime, snapshot_id)[key].read_text(encoding='utf-8'))
        except (OSError, ValueError): raise PublicationRefused(['The original validated Segment %s checkpoint is unavailable.' % key]) from None
        created = record.get('created_at')
        if isinstance(created, bool) or not isinstance(created, (int, float)): raise PublicationRefused(['The original Segment %s checkpoint is malformed.' % key])
        moments.append(_utc(created + P.CHECKPOINT_TTL_SECONDS))
    return min(moments)


def load_original_segments(source_runtime: Path, snapshot_id: str, material_fingerprint: str) -> dict:
    """Original validated A and B payloads, read-only. Integrity digest, snapshot, segment and material fingerprint must match; the
    schema/instruction hashes are deliberately not compared (they were superseded; the payloads are re-validated in full instead)."""
    paths, found = _paths(source_runtime, snapshot_id), {}
    for key in ('A', 'B'):
        raw = paths[key].read_bytes()
        try: record = json.loads(raw.decode('utf-8'))
        except (OSError, ValueError): raise PublicationRefused(['The original validated Segment %s checkpoint is unreadable.' % key]) from None
        if not isinstance(record, dict) or set(record) != {'binding', 'payload', 'usage', 'created_at', 'digest'}: raise PublicationRefused(['The original Segment %s checkpoint is malformed.' % key])
        if record['digest'] != P.CheckpointStore._digest(record['binding'], record['payload'], record['created_at'], record['usage']): raise PublicationRefused(['The original Segment %s checkpoint failed its integrity check.' % key])
        binding = record['binding']
        if (binding.get('snapshot_id'), binding.get('segment'), binding.get('material_fingerprint')) != (snapshot_id, key, material_fingerprint): raise PublicationRefused(['The original Segment %s checkpoint does not belong to this snapshot.' % key])
        if not isinstance(record['payload'], dict): raise PublicationRefused(['The original Segment %s payload is malformed.' % key])
        found[key] = dict(content=json.dumps(record['payload'], separators=(',', ':'), ensure_ascii=False), usage=dict(record['usage'] or {}), created_at=record['created_at'], sha256=hashlib.sha256(raw).hexdigest())
    return found


def reviewed_execution_markdown(execution: dict, facts: dict) -> str:
    """Replacement for the generation-time 'Execution details' block: no provider request, no duration, no credits were involved."""
    segments = {r.get('segment'): r for r in execution.get('segments', [])}
    from portfolio_ai_presentation import eastern_timestamp
    lines = ['', '## Execution details', '', '- Reviewed assessment published without any AI request (0 provider requests; no new generation).']
    for key in ('A', 'B'):
        record = segments.get(key) or {}
        lines.append('- Segment %s (%s): original validated response generated %s by %s; independently re-validated under the current validator.' % (key, record.get('segment_id'), eastern_timestamp((facts.get('original_segments') or {}).get(key, {}).get('created_at_utc')), record.get('returned_model') or record.get('model') or 'the original model'))
    lines.append('- Segment C (%s): reviewed derivative; only the approved citation correction differs from the original response, which is preserved.' % (segments.get('C') or {}).get('segment_id'))
    lines.append('- Provider credits for this publication: none.')
    return '\n'.join(lines) + '\n'


def eligibility(derivative: dict, *, source_runtime: Path, runtime: Path, current_snapshot=None, published_ids=(), now: datetime | None = None) -> dict:
    """Read-only decision. Never extends expiration and never overrides a genuine material change."""
    now = now or datetime.now(timezone.utc); snapshot_id = derivative['snapshot_id']; reasons = []; freshness = None
    if derivative['derivative_id'] in set(published_ids): return dict(eligible=False, status='already_published', reasons=['This reviewed assessment is already published.'], freshness=None, expires_at=None)
    if derivative.get('status') != R.APPROVED: reasons.append('Not every correction has explicit human approval.')
    try: expires = effective_expiration(source_runtime, snapshot_id)
    except (PublicationRefused, AcceptancePlanError) as exc:
        return dict(eligible=False, status='unavailable', reasons=reasons + [str(exc)], freshness=None, expires_at=None)
    expired = now >= expires
    if expired: reasons.append('The original snapshot expired; it may be inspected historically but not presented as current.')
    if not expired:
        if current_snapshot is None: reasons.append('The current portfolio state is not available for comparison.')
        else:
            try:
                stored = SnapshotStore(Path(source_runtime) / 'acceptance', clock=lambda: now.timestamp()).load(snapshot_id)
                freshness = continuation_state(stored, current_snapshot)
                if freshness not in ('current', 'market_movement'): reasons.append('Portfolio information changed materially after the original snapshot (%s); the reviewed assessment would be outdated.' % freshness)
            except AcceptancePlanError as exc: reasons.append(str(exc))
    status = 'eligible' if not reasons else 'expired' if expired else 'outdated' if freshness == 'outdated' else 'not_approved' if derivative.get('status') != R.APPROVED else 'unavailable'
    return dict(eligible=not reasons, status=status, reasons=reasons, freshness=freshness, expires_at=expires.isoformat(timespec='seconds'))


class ReplayClient:
    """Local stand-in for the provider client: serves only the approved, already validated segment content and can never reach a network."""

    def __init__(self, payloads: dict, model: str, **_ignored):
        self.payloads, self.model, self.requests = dict(payloads), model, []

    def chat_with_ai(self, *, model, prompt='', response_format=None, **_extras):
        enum = (((response_format or {}).get('json_schema') or {}).get('schema') or {}).get('properties', {}).get('segment', {}).get('enum') or []
        key = next((k['key'] for k in P.SEGMENTS if k['id'] in enum), None)
        if key not in self.payloads: raise PublicationRefused(['Only approved, already validated segments may be replayed; segment %s was requested.' % key])
        self.requests.append(key)
        return SimpleNamespace(content=self.payloads[key], model=model, raw_response={}, response_diagnostic=dict(replay=True, http_status=None, provider_finish_reason='stop'))


class PublishingService(AIAnalysisSnapshotService):
    """The ordinary persistence service plus reviewed-derivative provenance and an exactly-once guarantee."""

    def __init__(self, db_path, derivative: dict, facts: dict, *, expiration=None, clock=None):
        super().__init__(db_path); self.derivative, self.facts = derivative, facts
        self.expiration, self.clock = expiration, clock or (lambda: datetime.now(timezone.utc))     # expiration: callable -> effective expiry (None for read-only probes)

    def published_ids(self) -> set:
        if not self.db_path.is_file(): return set()
        found = set()
        with closing(self._connect()) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='ai_analysis_history'").fetchone(): return found
            for (raw,) in connection.execute('SELECT metadata_json FROM ai_analysis_history'):
                try: identity = (json.loads(raw).get('reviewed_derivative') or {}).get('derivative_id')
                except (ValueError, TypeError, AttributeError): continue
                if identity: found.add(identity)
        return found

    def save(self, analysis_type, model, result_markdown, *, completed_at=None, metadata=None):
        if not metadata or metadata.get('reviewed_derivative'): raise PublicationRefused(['A reviewed publication requires fresh orchestrated metadata.'])
        if self.derivative['derivative_id'] in self.published_ids(): raise PublicationRefused(['This reviewed assessment is already published.'])
        # Expiration is re-evaluated against a fresh clock reading immediately before persistence: it may have passed since preflight.
        if self.expiration is None: raise PublicationRefused(['A reviewed publication requires an expiration check immediately before saving.'])
        expired = self.clock() >= self.expiration()
        blockers = R.publication_blockers(self.derivative, snapshot_expired=expired)
        if blockers: raise PublicationRefused(blockers)
        metadata = R.mark_integrated_result(metadata, self.derivative, self.facts)
        diagnostics = metadata.setdefault('context_diagnostics', {})
        diagnostics.update(provider_ai_requests=0, actual_provider_credits=None, publication_status='published_reviewed_derivative')
        metadata['credit_usage'] = None
        execution = metadata.get('execution') or {}
        originals = self.facts.get('original_segments') or {}
        for record in execution.get('segments', []):
            original = originals.get(record.get('segment'))
            if original:    # A and B: report the original execution, not this replay
                for key in ('duration_seconds', 'http_status', 'finish_reason', 'actual_input_tokens', 'actual_output_tokens', 'actual_total_tokens', 'reasoning_tokens', 'provider_credits', 'response_chars'):
                    record.pop(key, None)
                record['previous_usage'] = original['usage']
            else: record.pop('duration_seconds', None)
        summary = execution.get('summary')
        if summary is not None:
            summary.update(segment_seconds={k: (originals.get(k) or {}).get('usage', {}).get('duration_seconds') for k in ('A', 'B', 'C')}, total_seconds=None, credits_reported_total=None, credit_reporting='unavailable',
                           checkpoint_reuse=False, checkpoint_segments=[], previous_execution=dict(segments=sorted(originals), credits_reported=None, credit_reporting='unavailable'))
        notice = R.concise_notice(metadata['reviewed_derivative'], freshness=str(self.facts.get('freshness') or 'current'))
        banner = '## %s\n%s\n\n' % (notice['headline'], notice['body'])
        text = str(result_markdown); marker = text.rfind('\n## Execution details')
        if marker >= 0:
            following = text.find('\n## ', marker + 5)
            text = text[:marker] + reviewed_execution_markdown(execution, self.facts) + (text[following:] if following >= 0 else '')
        return super().save(analysis_type, model, banner + text, completed_at=completed_at, metadata=metadata)


def failure_reasons(state) -> list:
    """Why a publication attempt did not complete: controlled messages, failure category and segment statuses only (never prompts or financial values)."""
    diagnostics = getattr(state, 'context_diagnostics', None) or {}
    reasons = [str(getattr(state, 'error_message', '') or 'The reviewed assessment did not pass validation.')]
    if getattr(state, 'error_detail', ''): reasons.append(str(state.error_detail))
    if diagnostics.get('provider_failure_category'): reasons.append('Failure category: %s' % diagnostics['provider_failure_category'])
    records = diagnostics.get('segments') or []
    if records: reasons.append('Segments: ' + ', '.join('%s=%s%s' % (r.get('segment'), r.get('status'), ('/' + str(r['failure_category'])) if r.get('failure_category') else '') for r in records))
    return reasons


def publish_reviewed_derivative(*, review_store: R.ReviewStore, derivative_id: str, db_path, source_runtime: Path, runtime: Path, holdings, metrics, current_snapshot=None,
                                now: datetime | None = None, clock=None, execute=None, **options):
    """Publish exactly one approved reviewed assessment. Returns (state, service). Raises PublicationRefused with the reasons if ineligible."""
    from nicegui_app.services.integrated_ai import execute_manual_analysis
    execute = execute or execute_manual_analysis
    now = now or datetime.now(timezone.utc)
    derivative = review_store.load(derivative_id)                                   # re-verifies original/derivative hashes and the approval replay
    original = review_store.original_response(derivative_id); R.verify_derivative(derivative, original)
    if controlled_plan().active: raise PublicationRefused(['Controlled generation authorization must not be armed for a reviewed publication.'])
    snapshot_id = derivative['snapshot_id']
    probe = PublishingService(db_path, derivative, {})
    decision = eligibility(derivative, source_runtime=source_runtime, runtime=runtime, current_snapshot=current_snapshot, published_ids=probe.published_ids(), now=now)
    if not decision['eligible']: raise PublicationRefused(decision['reasons'])
    if Path(source_runtime).resolve() == Path(runtime).resolve(): raise PublicationRefused(['The publication runtime must be separate from the original runtime.'])
    stored = SnapshotStore(Path(source_runtime) / 'acceptance', clock=lambda: now.timestamp()).load(snapshot_id)
    configuration = json.loads(stored.configuration_json)
    originals = load_original_segments(source_runtime, snapshot_id, stored.material_fingerprint)
    paths = _paths(source_runtime, snapshot_id)
    facts = dict(published_at=now.isoformat(timespec='seconds'), snapshot_generated_at=stored.generated_at, snapshot_expires_at=decision['expires_at'], freshness=decision['freshness'],
                 provider_requests=0, workflow=WORKFLOW, original_snapshot_sha256=_sha(paths['snapshot']),
                 original_segments={k: dict(checkpoint_sha256=v['sha256'], created_at_utc=_utc(v['created_at']).isoformat(timespec='seconds'), usage=v['usage']) for k, v in originals.items()},
                 revalidation='Segments A and B (original validated responses) were re-validated in full under the current validator; their checkpoint schema/instruction bindings were superseded by the validation-architecture correction.')
    service = PublishingService(db_path, derivative, facts, expiration=lambda: effective_expiration(source_runtime, snapshot_id), clock=clock)
    payloads = {'A': originals['A']['content'], 'B': originals['B']['content'], derivative['segment']: derivative['derived_content']}
    client = ReplayClient(payloads, str(configuration.get('model') or ''))
    ledger, checkpoints = P.AdmissionLedger(Path(runtime) / 'admissions'), P.CheckpointStore(Path(runtime) / 'checkpoints', clock=lambda: now.timestamp())
    def policy(current):
        """The stored snapshot is used only while the portfolio has not materially changed (checked again at execution time)."""
        state = continuation_state(stored, current)
        if state not in ('current', 'market_movement'): raise AcceptancePlanError('The portfolio changed materially (%s); continuation refused.' % state)
        return stored
    state = execute(holdings, metrics, str(configuration.get('analysis_type') or ''), str(configuration.get('model') or ''), str(configuration.get('instructions') or ''),
                    service=service, client_factory=lambda **_kw: client, enhanced=True, snapshot_policy=policy,
                    run_options=dict(reuse_checkpoints=False, admission_ledger=ledger, checkpoint_store=checkpoints), **options)
    if state.last_stage != 'success' or state.error_message:
        raise PublicationRefused(failure_reasons(state))
    if client.requests != ['A', 'B', 'C']: raise PublicationRefused(['Unexpected replay activity: %s.' % client.requests])
    return state, service
