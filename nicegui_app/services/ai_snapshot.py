"""Backward-compatible saved reports and additive integrated assessment history."""
from __future__ import annotations

import sqlite3
import json
import uuid
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SNAPSHOT_SCHEMA_VERSION = 1
SNAPSHOT_ID = 1
_TABLE_NAME = "ai_analysis_snapshot"
_CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {_TABLE_NAME} (
    snapshot_id INTEGER PRIMARY KEY CHECK (snapshot_id = {SNAPSHOT_ID}),
    schema_version INTEGER NOT NULL,
    analysis_type TEXT NOT NULL,
    completed_at_utc TEXT NOT NULL,
    model TEXT NOT NULL,
    result_markdown TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class AIAnalysisSnapshot:
    analysis_type: str
    completed_at_utc: str
    model: str
    result_markdown: str
    schema_version: int = SNAPSHOT_SCHEMA_VERSION
    metadata: dict | None = None

    def to_dict(self) -> dict[str, object]:
        """Expose a safe JSON view even for an object returned directly by save."""
        from portfolio_insights_evidence import safe_saved_report
        view=asdict(self)
        view['result_markdown'],metadata=safe_saved_report(self.result_markdown,self.metadata)
        view['metadata']=metadata or None
        return view


def current_report_metadata(metadata,db_path,now=None):
    """Attach a detached present-use research view while keeping captured audit.

    Saved reports contain summary counts, not the facts needed to recompute
    old comparisons. Read the immutable research run from its separate sidecar;
    never migrate, retrieve a source, invoke AI or alter historical summary bytes.
    If operands are unavailable, current research cannot inherit captured counts.
    """
    if not isinstance(metadata,dict): return metadata
    captured=metadata.get('research')
    if not isinstance(captured,dict) or not captured.get('application_managed_retrieval'): return metadata
    from financial_research import research_summary
    from research_store import ResearchStore
    from research_evidence import utc_now
    now=now or utc_now()
    try: run=ResearchStore(Path(db_path).with_name('financial_research.sqlite')).load_run(captured.get('run_id',''))
    except (ValueError,TypeError,KeyError,sqlite3.Error): run=None
    if run is None:
        run={**captured,'facts':[],'comparisons':[],'correction_candidates':[],'outcome':'Research unavailable'}
    current=research_summary(run,now)
    if not current.get('evidence_ids'):
        current['warnings']=[*current.get('warnings',[]),'Underlying research evidence unavailable; captured counts do not establish current eligibility']
    return {**metadata,'current_research':current,
            'research_representation':{'research':'captured_historical_only','current_research':'current_revalidated','correction_authority':'none; Phase 5A.2 review only'}}


def utc_timestamp(now: datetime | None = None) -> str:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def friendly_utc_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return str(value or "")
    return parsed.strftime("%B %d, %Y at %I:%M %p UTC").replace(" 0", " ")


def friendly_eastern_timestamp(value: str) -> str:
    """User-facing America/New_York time with EST/EDT. Stored and compared values remain UTC."""
    from portfolio_ai_presentation import eastern_timestamp
    return eastern_timestamp(value, '')


class AIAnalysisSnapshotService:
    """Persist exactly one display-ready AI Analysis result in the portfolio database."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.db_path), timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    def _table_exists(self, connection: sqlite3.Connection) -> bool:
        return connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (_TABLE_NAME,),
        ).fetchone() is not None

    def load(self) -> AIAnalysisSnapshot | None:
        if not self.db_path.is_file():
            return None
        with closing(self._connect()) as connection:
            if not self._table_exists(connection):
                return None
            columns = {r[1] for r in connection.execute(f"PRAGMA table_info({_TABLE_NAME})")}
            metadata_column = ", metadata_json" if "metadata_json" in columns else ", NULL AS metadata_json"
            row = connection.execute(
                f"SELECT schema_version, analysis_type, completed_at_utc, model, result_markdown{metadata_column} FROM {_TABLE_NAME} WHERE snapshot_id = ?",
                (SNAPSHOT_ID,),
            ).fetchone()
        if row is None:
            return None
        # Read-time sanitization protects all UI, Markdown and to_dict/JSON
        # consumers. Persisted snapshot/history bytes remain untouched.
        from portfolio_insights_evidence import safe_saved_report
        metadata=current_report_metadata(json.loads(row['metadata_json']) if row['metadata_json'] else None,self.db_path)
        markdown,metadata=safe_saved_report(str(row['result_markdown']),metadata)
        return AIAnalysisSnapshot(
            analysis_type=str(row["analysis_type"]),
            completed_at_utc=str(row["completed_at_utc"]),
            model=str(row["model"]),
            result_markdown=markdown,
            schema_version=int(row["schema_version"]),
            metadata=metadata or None,
        )

    def save(
        self,
        analysis_type: str,
        model: str,
        result_markdown: str,
        *,
        completed_at: datetime | None = None,
        metadata: dict | None = None,
    ) -> AIAnalysisSnapshot:
        result = str(result_markdown or "").strip()
        if not result:
            raise ValueError("A successful AI analysis result is required before saving a snapshot.")
        snapshot = AIAnalysisSnapshot(
            analysis_type=str(analysis_type or "").strip(),
            completed_at_utc=utc_timestamp(completed_at),
            model=str(model or "").strip(),
            result_markdown=result,
            metadata=metadata,
        )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if metadata is not None:
            self.migrate_integrated()
        with closing(self._connect()) as connection:
            with connection:
                if metadata:
                    connection.execute('BEGIN IMMEDIATE')
                    guard=getattr(self,'publication_guard',None)
                    if guard and not guard():raise ValueError('Portfolio changed before atomic publication')
                connection.execute(_CREATE_TABLE_SQL)
                connection.execute(
                    f"""
                    INSERT INTO {_TABLE_NAME} (snapshot_id, schema_version, analysis_type, completed_at_utc, model, result_markdown)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(snapshot_id) DO UPDATE SET
                        schema_version = excluded.schema_version,
                        analysis_type = excluded.analysis_type,
                        completed_at_utc = excluded.completed_at_utc,
                        model = excluded.model,
                        result_markdown = excluded.result_markdown
                    """,
                    (
                        SNAPSHOT_ID,
                        snapshot.schema_version,
                        snapshot.analysis_type,
                        snapshot.completed_at_utc,
                        snapshot.model,
                        snapshot.result_markdown,
                    ),
                )
                columns = {r[1] for r in connection.execute(f"PRAGMA table_info({_TABLE_NAME})")}
                if "metadata_json" in columns:
                    connection.execute(f"UPDATE {_TABLE_NAME} SET metadata_json=? WHERE snapshot_id=?",
                        (json.dumps(metadata, allow_nan=False) if metadata else None, SNAPSHOT_ID))
                if metadata:
                    if metadata.get('financial_state'):
                        self._insert_financial(connection,metadata['financial_state'])
                    connection.execute("INSERT INTO ai_analysis_history (analysis_id, metadata_json, result_markdown) VALUES (?, ?, ?)",
                        (metadata["snapshot_id"], json.dumps(metadata, allow_nan=False), result))
        return snapshot

    def load_financial(self):
        """Read the latest immutable financial publication without migrating."""
        if not self.db_path.is_file():return None
        with closing(self._connect()) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='research_financial_assessments'").fetchone():return None
            for row in connection.execute('SELECT body FROM research_financial_assessments ORDER BY rowid DESC'):
                state=json.loads(row[0])
                if state.get('publication_status')!='Rejected':return state
        return None

    def _insert_financial(self,connection,state):
        """Append only, inside the same transaction as successful AI publication."""
        connection.execute('CREATE TABLE IF NOT EXISTS research_financial_assessments (revision TEXT PRIMARY KEY, body TEXT NOT NULL)')
        connection.execute('INSERT INTO research_financial_assessments VALUES (?,?)',(state['revision'],json.dumps(state,allow_nan=False)))

    def publish_financial(self,state):
        """Validated finance survives unavailable AI; prior complete AI is retained."""
        with closing(self._connect()) as connection:
            with connection:
                connection.execute('BEGIN IMMEDIATE')
                guard=getattr(self,'publication_guard',None)
                if guard and not guard():raise ValueError('Portfolio changed before financial publication')
                self._insert_financial(connection,state)

    def record_financial_failure(self,report):
        """Append a rejected attempt without replacing any active publication."""
        with closing(self._connect()) as connection:
            with connection:self._insert_financial(connection,dict(revision=uuid.uuid4().hex,publication_status='Rejected',assessment_at=utc_timestamp(),report=report))

    def migrate_integrated(self) -> None:
        """Add metadata/history only after a verified SQLite online backup.

        No migration occurs during read-only startup. Legacy report rows survive;
        schema changes are transactional and idempotent. No credentials are stored.
        """
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            columns = {r[1] for r in connection.execute(f"PRAGMA table_info({_TABLE_NAME})")}
            history = connection.execute("SELECT 1 FROM sqlite_master WHERE name='ai_analysis_history'").fetchone()
            if "metadata_json" in columns and history:
                return
            backup = self.db_path.with_name(f"{self.db_path.stem}.ai-backup-{uuid.uuid4().hex}{self.db_path.suffix}")
            with closing(sqlite3.connect(backup)) as destination:
                connection.backup(destination)
                if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise sqlite3.DatabaseError("AI migration backup integrity check failed")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(_CREATE_TABLE_SQL)
                columns = {r[1] for r in connection.execute(f"PRAGMA table_info({_TABLE_NAME})")}
                if "metadata_json" not in columns:
                    connection.execute(f"ALTER TABLE {_TABLE_NAME} ADD COLUMN metadata_json TEXT")
                connection.execute("CREATE TABLE IF NOT EXISTS ai_analysis_history (analysis_id TEXT PRIMARY KEY, metadata_json TEXT NOT NULL, result_markdown TEXT NOT NULL)")
                # Archive the pre-migration singleton before a new success replaces it.
                legacy = connection.execute(f"SELECT * FROM {_TABLE_NAME} WHERE snapshot_id=?", (SNAPSHOT_ID,)).fetchone()
                if legacy and not history:
                    legacy_metadata = dict(schema_version="legacy", provider="1min.AI", model=legacy["model"],
                        generated_at=legacy["completed_at_utc"], completion_status="success", freshness="unknown")
                    connection.execute("INSERT INTO ai_analysis_history VALUES (?, ?, ?)",
                        ("legacy-"+uuid.uuid4().hex, json.dumps(legacy_metadata), legacy["result_markdown"]))

    def history_options(self):
        """Read only immutable history labels; do not migrate on a page read."""
        if not self.db_path.is_file(): return {}
        with closing(self._connect()) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='ai_analysis_history'").fetchone(): return {}
            rows=connection.execute('SELECT analysis_id, metadata_json FROM ai_analysis_history ORDER BY rowid DESC').fetchall()
        result={}
        for identity,raw in rows:
            try: meta=json.loads(raw)
            except (ValueError,TypeError): continue
            stamp=meta.get('completed_at_utc') or meta.get('generated_at')
            label=(friendly_eastern_timestamp(stamp) if stamp else '') or 'Historical'
            if isinstance(meta.get('reviewed_derivative'),dict): label+=' · Reviewed assessment'
            result[identity]=label+' · '+str(meta.get('model','Legacy'))
        return result

    def load_history(self,identity):
        if not self.db_path.is_file(): return None
        with closing(self._connect()) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='ai_analysis_history'").fetchone(): return None
            row=connection.execute('SELECT metadata_json,result_markdown FROM ai_analysis_history WHERE analysis_id=?',(identity,)).fetchone()
        if row is None: return None
        from portfolio_insights_evidence import safe_saved_report
        try: meta=json.loads(row[0])
        except (ValueError,TypeError): return None
        markdown,meta=safe_saved_report(row[1],meta)
        return AIAnalysisSnapshot(str(meta.get('analysis_configuration',{}).get('analysis_type','Historical assessment')),
            str(meta.get('completed_at_utc') or meta.get('generated_at','')),str(meta.get('model','Unavailable')),markdown,metadata=meta)

    def clear(self) -> bool:
        if not self.db_path.is_file():
            return False
        with closing(self._connect()) as connection:
            with connection:
                if not self._table_exists(connection):
                    return False
                cursor = connection.execute(f"DELETE FROM {_TABLE_NAME} WHERE snapshot_id = ?", (SNAPSHOT_ID,))
        return cursor.rowcount > 0

    def count(self) -> int:
        if not self.db_path.is_file():
            return 0
        with closing(self._connect()) as connection:
            if not self._table_exists(connection):
                return 0
            row = connection.execute(f"SELECT COUNT(*) FROM {_TABLE_NAME}").fetchone()
        return int(row[0]) if row else 0


def save_successful_analysis_snapshot(
    service: AIAnalysisSnapshotService,
    state: Any,
) -> AIAnalysisSnapshot | None:
    """Persist only a provider-validated, fully successful analysis state."""
    if not is_successful_analysis_state(state):
        return None
    return service.save(
        str(getattr(state, "result_type", "")),
        str(getattr(state, "result_model", "")),
        str(getattr(state, "result_markdown", "")),
        metadata=getattr(state, "integrated_result", None) or None,
    )


def is_successful_analysis_state(state: Any) -> bool:
    """Use one success contract for snapshot persistence and current-result downloads."""
    return not (
        bool(getattr(state, "busy", False))
        or str(getattr(state, "last_stage", "")) != "success"
        or str(getattr(state, "error_message", "")).strip()
        or not str(getattr(state, "result_markdown", "")).strip()
    )


def resolve_analysis_download(service: AIAnalysisSnapshotService, state: Any) -> str | None:
    """Resolve display-ready Markdown without creating or modifying persistence."""
    if is_successful_analysis_state(state):
        from portfolio_insights_evidence import safe_saved_report
        metadata=current_report_metadata(getattr(state,'integrated_result',None),service.db_path)
        return safe_saved_report(str(getattr(state, "result_markdown", "")),metadata)[0]
    snapshot = service.load()
    if snapshot is not None and snapshot.result_markdown.strip():
        return snapshot.result_markdown
    return None
