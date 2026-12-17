"""Append-only evidence/history sidecar, separate from Supplemental Research.

Only explicit manual orchestration writes this store. Reads never migrate,
refresh sources or call providers. Schema creation is transactional/idempotent;
portfolio tables are never opened here and old snapshots retain their fact IDs.
"""
from contextlib import closing
from datetime import datetime,timedelta
from pathlib import Path
import json
import sqlite3
from research_evidence import Evidence,current_evidence


class ResearchStore:
    """Own public source evidence, attempts, cache metadata and snapshot runs."""
    def __init__(self,path):
        self.path=Path(path).resolve()

    def initialize(self):
        """Add independent tables under a transaction without rewriting evidence."""
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                allowed={'research_schema','public_evidence','public_documents','public_attempts','public_research_runs','sqlite_sequence'}
                if names-allowed:
                    raise ValueError('Public research needs its own evidence sidecar')
                db.execute('CREATE TABLE IF NOT EXISTS research_schema (version INTEGER PRIMARY KEY)')
                if any(row[0]!=1 for row in db.execute('SELECT version FROM research_schema')):
                    raise ValueError('Unsupported future research schema')
                db.execute('INSERT OR IGNORE INTO research_schema VALUES (1)')
                db.execute('CREATE TABLE IF NOT EXISTS public_evidence (id TEXT PRIMARY KEY,url TEXT NOT NULL,ticker TEXT NOT NULL,metric TEXT NOT NULL,document_id TEXT NOT NULL,body TEXT NOT NULL)')
                db.execute('CREATE TABLE IF NOT EXISTS public_documents (id TEXT PRIMARY KEY,url TEXT NOT NULL,retrieved_at TEXT NOT NULL,body TEXT NOT NULL)')
                db.execute('CREATE INDEX IF NOT EXISTS public_documents_url ON public_documents(url,retrieved_at)')
                db.execute('CREATE TABLE IF NOT EXISTS public_attempts (id INTEGER PRIMARY KEY,url TEXT NOT NULL,attempted_at TEXT NOT NULL,status TEXT NOT NULL,reason TEXT NOT NULL)')
                db.execute('CREATE TABLE IF NOT EXISTS public_research_runs (id TEXT PRIMARY KEY,snapshot_id TEXT NOT NULL,body TEXT NOT NULL)')

    def _read(self,sql,args):
        """Use read-only SQLite; a missing cache never creates a database."""
        if not self.path.is_file(): return []
        with closing(sqlite3.connect('file:'+self.path.as_posix()+'?mode=ro',uri=True)) as db:
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='research_schema'").fetchone()
            if not exists: return []
            return db.execute(sql,args).fetchall()

    def cached_document(self,url,now,days=7,include_stale=False):
        """Directory/source metadata retains its original retrieval timestamp."""
        rows=self._read('SELECT body,retrieved_at FROM public_documents WHERE url=? ORDER BY retrieved_at DESC,rowid DESC LIMIT 1',(url,))
        if not rows or (not include_stale and now-datetime.fromisoformat(rows[0][1])>=timedelta(days=days)): return None
        return json.loads(rows[0][0])

    def facts(self,url,now):
        """Preserve latest per-measurement fact; failed/partial refresh cannot erase it."""
        rows=self._read('SELECT body FROM public_evidence WHERE url=? ORDER BY rowid DESC',(url,))
        facts=[];seen=set()
        for (body,) in rows:
            fact=Evidence(**json.loads(body))
            key=(fact.ticker,fact.instrument_id,fact.share_class,fact.metric,fact.period_start,fact.period_end,
                 fact.measurement,fact.distribution_kind,fact.adjustment,fact.subject_id)
            # Unsupported refresh results never shadow earlier valid support.
            if fact.status not in ('Verified','Partially verified','Stale') or key in seen: continue
            seen.add(key);facts.append(current_evidence(fact,now))
        return facts

    def save_document(self,url,document_id,data,now,facts=()):
        """Atomically append parsed public evidence; original documents are not stored."""
        self.initialize()
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute('INSERT OR IGNORE INTO public_documents VALUES (?,?,?,?)',(document_id,url,now.isoformat(),json.dumps(data,allow_nan=False)))
                for fact in facts:
                    db.execute('INSERT OR IGNORE INTO public_evidence VALUES (?,?,?,?,?,?)',
                        (fact.evidence_id,url,fact.ticker,fact.metric,document_id,json.dumps(fact.to_dict(),allow_nan=False)))

    def attempt(self,url,now,status,reason):
        """Store bounded reason codes, not server bodies, credentials or private logs."""
        self.initialize()
        with closing(sqlite3.connect(self.path)) as db:
            with db: db.execute('INSERT INTO public_attempts(url,attempted_at,status,reason) VALUES (?,?,?,?)',(url,now.isoformat(),status,reason[:200]))

    def save_run(self,run):
        """Original fact IDs/statuses and snapshot association remain immutable."""
        self.initialize()
        stored={k:v for k,v in run.items() if k!='facts'}
        # Source bodies already live in the immutable evidence table. Reference
        # them with run-specific status views instead of copying fund datasets.
        stored['fact_views']=[{k:f[k] for k in ('evidence_id','status','reason')} for f in run.get('facts',[])]
        with closing(sqlite3.connect(self.path)) as db:
            with db: db.execute('INSERT INTO public_research_runs VALUES (?,?,?)',(run['run_id'],run['snapshot_id'],json.dumps(stored,allow_nan=False)))

    def load_run(self,identity):
        """Restore original research history after restart without re-research."""
        rows=self._read('SELECT body FROM public_research_runs WHERE id=?',(identity,))
        if not rows: return None
        run=json.loads(rows[0][0])
        if 'fact_views' not in run: return run
        views=run.pop('fact_views');sources={}
        for start in range(0,len(views),500):
            ids=[v['evidence_id'] for v in views[start:start+500]]
            sources.update({k:json.loads(v) for k,v in self._read('SELECT id,body FROM public_evidence WHERE id IN ('+','.join('?' for _ in ids)+')',ids)})
        run['facts']=[{**sources[v['evidence_id']],**v} for v in views]
        return run
