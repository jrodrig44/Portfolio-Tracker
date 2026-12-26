"""Local investor settings. Reads never migrate; only explicit Save writes."""
import json
import math
import re
import sqlite3
from contextlib import closing
from pathlib import Path

OBJECTIVE_MAX_CHARS = 1000
FIELDS = ('primary_goal', 'risk_tolerance', 'investment_horizon_years',
          'regular_biweekly_contribution', 'espp_biweekly_contribution',
          'espp_discount_pct', 'employer_stock_ticker')
DEFAULT_PATH = Path(__file__).resolve().parent / 'data' / 'portfolio.db'


def validate_profile(values):
    result = {}
    for field in FIELDS:
        value = values.get(field)
        if value is None or value == '':
            result[field] = None
            continue
        if field in ('primary_goal', 'risk_tolerance', 'employer_stock_ticker'):
            if not isinstance(value, str):
                raise ValueError('Profile text fields must contain text.')
            if field == 'primary_goal':
                # Multiline text is allowed; line endings are normalized so the saved value,
                # the counter and the validator all count the same characters.
                value = value.replace('\r\n', '\n').replace('\r', '\n')
            value = value.strip()
            if not value:
                result[field] = None
                continue
            if field == 'primary_goal' and (len(value) > OBJECTIVE_MAX_CHARS or any(ord(c) < 32 and c not in '\n\t' for c in value) or '\x7f' in value):
                raise ValueError('Investment objective must be at most %d characters and contain no control characters.' % OBJECTIVE_MAX_CHARS)
            if field != 'primary_goal' and any(ord(c) < 32 for c in value):
                raise ValueError('Profile text fields must be a single line.')
            if field == 'risk_tolerance' and value not in ('Conservative', 'Moderate', 'Aggressive'):
                raise ValueError('Choose a supported risk tolerance.')
            if field == 'employer_stock_ticker':
                value = value.upper()
                if not re.fullmatch(r'[A-Z][A-Z0-9.\-^=]{0,14}', value):
                    raise ValueError('Enter a valid employer stock ticker.')
        else:
            if isinstance(value, bool):
                raise ValueError('Profile numeric fields require finite numbers.')
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise ValueError('Profile numeric fields require finite numbers.') from None
            maximum = 100 if field == 'espp_discount_pct' else 1000000
            minimum = 0
            if field == 'investment_horizon_years':
                minimum, maximum = 1, 100
            if not math.isfinite(value) or not minimum <= value <= maximum:
                raise ValueError('Profile number is outside the supported range.')
            if field == 'investment_horizon_years':
                if not value.is_integer():
                    raise ValueError('Investment horizon must be a whole number of years.')
                value = int(value)
        result[field] = value
    return result


def objective_for_ai(value):
    """Single-line, bounded objective for provider context (privacy-filtered field, never executable)."""
    if not isinstance(value, str):
        return value
    text = re.sub(r'\s+', ' ', ''.join(c if ord(c) >= 32 or c in '\n\t' else ' ' for c in value)).strip()
    return text[:OBJECTIVE_MAX_CHARS]


class InvestorProfileService:
    def __init__(self, db_path=DEFAULT_PATH):
        self.db_path = Path(db_path)
        self.configured = False

    def load(self):
        if not self.db_path.is_file():
            self.configured = False
            return dict.fromkeys(FIELDS)
        with closing(sqlite3.connect('file:' + self.db_path.resolve().as_posix() + '?mode=ro', uri=True)) as conn:
            exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investor_profile_settings'").fetchone()
            row = conn.execute('SELECT profile_json FROM investor_profile_settings WHERE id=1').fetchone() if exists else None
            self.configured = row is not None
            profile = validate_profile(json.loads(row[0])) if row else dict.fromkeys(FIELDS)
            # Existing per-employer ESPP settings remain authoritative when the
            # corresponding holding exists. This also sees edits from Holdings.
            columns = {r[1] for r in conn.execute('PRAGMA table_info(holdings)')}
            if profile.get('employer_stock_ticker') and 'ticker' in columns:
                conn.row_factory = sqlite3.Row
                holding = conn.execute('SELECT * FROM holdings WHERE UPPER(ticker)=? ORDER BY rowid LIMIT 1', (profile['employer_stock_ticker'],)).fetchone()
                if holding:
                    for field, column, scale in (
                        ('espp_biweekly_contribution', 'espp_biweekly_contribution', 1),
                        ('espp_discount_pct', 'espp_discount_pct', 1)):
                        # A blank configured field stays explicitly unavailable.
                        if profile[field] is None:
                            continue
                        alias = 'espp_contribution_biweekly' if field=='espp_biweekly_contribution' else 'espp_discount'
                        raw = holding[column] if column in columns else None
                        if raw is None and alias in columns:
                            raw = holding[alias]
                            scale = 100 if field=='espp_discount_pct' else 1
                        if raw is not None:
                            try:
                                profile[field] = float(raw) * scale
                            except (ValueError, TypeError):
                                raise ValueError('Stored contribution configuration is invalid.') from None
        return validate_profile(profile)

    def save(self, values):
        profile = validate_profile(values)
        # Validate before opening a writer. No provider imports or execution.
        with closing(sqlite3.connect(self.db_path, timeout=30)) as conn, conn:
            conn.execute('CREATE TABLE IF NOT EXISTS investor_profile_settings (id INTEGER PRIMARY KEY CHECK(id=1), schema_version INTEGER NOT NULL, profile_json TEXT NOT NULL)')
            columns = {r[1] for r in conn.execute('PRAGMA table_info(holdings)')}
            updates = {}
            for column, field, scale in (
                ('espp_biweekly_contribution', 'espp_biweekly_contribution', 1),
                ('espp_contribution_biweekly', 'espp_biweekly_contribution', 1),
                ('espp_discount_pct', 'espp_discount_pct', 1),
                ('espp_discount', 'espp_discount_pct', .01)):
                if column in columns and profile[field] is not None:
                    updates[column] = profile[field] * scale
            if updates and 'ticker' in columns and profile['employer_stock_ticker']:
                conn.execute('UPDATE holdings SET ' + ','.join(column+'=?' for column in updates) + ' WHERE UPPER(ticker)=?', (*updates.values(), profile['employer_stock_ticker']))
            conn.execute('INSERT INTO investor_profile_settings VALUES (1,1,?) ON CONFLICT(id) DO UPDATE SET schema_version=1, profile_json=excluded.profile_json', (json.dumps(profile, allow_nan=False),))
        return profile


def export_profile(db_path=DEFAULT_PATH, supplied=None):
    service = InvestorProfileService(db_path)
    saved = service.load()
    if service.configured:
        return saved
    # Legacy callers may explicitly supply a profile; never invent one.
    return {**dict.fromkeys(FIELDS), **(supplied or {})}


def contribution_options(profile):
    result = {}
    for field, option in (('regular_biweekly_contribution', 'projection_biweekly'),
                          ('espp_biweekly_contribution', 'espp_biweekly'),
                          ('espp_discount_pct', 'espp_discount')):
        if profile.get(field) is not None:
            result[option] = profile[field] / 100 if field == 'espp_discount_pct' else profile[field]
    return result


def apply_contribution_profile(metrics, profile):
    """Apply configured ESPP assumptions to a detached display calculation frame.

    Regular holding allocations remain independent of the global regular budget.
    Historical HD reconciliation is deliberately unchanged.
    """
    frame = metrics.copy(deep=True)
    ticker = profile.get('employer_stock_ticker')
    frame.attrs['investor_contribution_profile'] = dict(profile)
    if ticker and 'ticker' in frame:
        if ticker != 'HD':
            frame.loc[frame['ticker'].astype(str).str.upper().eq('HD'), 'espp_biweekly_contribution'] = 0.0
        employer = frame['ticker'].astype(str).str.upper().eq(ticker)
        if profile.get('espp_biweekly_contribution') is not None:
            frame.loc[employer, 'espp_biweekly_contribution'] = profile['espp_biweekly_contribution']
        if profile.get('espp_discount_pct') is not None:
            frame.loc[employer, 'espp_discount_pct'] = profile['espp_discount_pct']
    return frame


class ProfileDraft:
    """Detached dialog state; discarding it has no persistent effects."""
    def __init__(self, service):
        self.service = service
        self.values = dict(service.load())

    def save(self, values):
        self.values = self.service.save(values)
        return dict(self.values)

    def cancel(self):
        self.values = dict(self.service.load())
