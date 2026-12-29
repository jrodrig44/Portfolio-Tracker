"""Manual / imported issuer evidence for dividend sustainability (v2.3.8).

Audit of what is reused (no second research framework is created):
* ``dividend_sustainability.py`` stays the one place where type-specific reviews are built.  This module only supplies extra per-metric
  rows through an optional ``manual`` argument; indicators, statuses and summaries are untouched.
* ``security_evidence.classify_security`` kinds (reit, stock, equity_fund, ...) key the metric catalogue; nothing re-classifies securities.
* ``security_evidence.evidence_record`` (observed price/distribution history) is read, never copied: observed rows are computed from it.
* The atomic JSON store pattern of ``lab_settings`` / ``security_evidence`` (temp file + ``os.replace``, tolerant load, env path override)
  is repeated here.  ``research_evidence`` / ``research_store`` hold typed public facts retrieved from SEC/provider adapters; they are an
  automated pipeline.  This module is deliberately a separate, small, append-only ledger for values a person typed in or imported from a
  document, so owner-entered figures can never be mistaken for, or overwrite, adapter-retrieved facts.
* The evidence vocabulary extends ``dividend_sustainability.PROVENANCE`` (Verified / Derived / Historical observation / Scenario
  assumption / Unavailable) with finer classes below; ``evidence_terms`` is about screen-level status and is not touched.

Rules
* Different definitions are never interchanged: FFO, Core FFO, MFFO and AFFO are separate metrics, and a coverage ratio is derived only
  from the matching per-share metric and the distribution per share of the SAME reporting period.
* Evidence vocabulary (rc2).  The application can NOT authenticate a second-party reviewer (it has no identity check) and can NOT open or read the document a review cites,
  so it never claims that evidence is independently verified.  It distinguishes, weakest claim first: 'owner_entered' (typed in, nothing else), 'owner_attested' (the owner says
  they compared it with the cited source), 'provider_reported' (a data provider's figure, not verified by the application), 'second_party_review' (a RECORD that a named person other
  than the owner reviewed the document: the record is complete and traceable, but the reviewer's identity and the document are not authenticated by the application) and
  'independently_authenticated' (reserved in the vocabulary; NEVER assigned by this application, there is no code path that produces it).
* The owner can ATTEST an entry (``attest_entry``).  Only ``record_second_party_review`` (legacy name ``verify_entry``) records a second-party review, and it demands what the
  owner's own confirmation cannot supply: a traceable source reference, a named reviewer other than the owner, a closed review method, a plausible review date and the SHA-256
  of the reviewed document.  A stored record without that review is downgraded to 'owner_attested' when read, so editing the file cannot create a recorded review either.
  The persisted status value for a recorded review stays 'verified' (stores written by earlier 2.3.8 builds remain readable); it is always DISPLAYED as "Second-party review
  recorded".  Imports are always 'owner_entered'.
* The ledger is append-only.  A conflicting entry is refused unless a replace reason is given; the old entry is kept, marked
  'superseded', and the replacement starts again at 'owner_entered'.
* Nothing here contacts a provider, the SEC or an AI service, and no secrets are stored (only whitelisted fields; credentials in
  references are refused).
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import tempfile
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / 'data' / 'sustainability_evidence.json'
VERSION = 1

# Evidence classes.  'owner_entered' and 'owner_attested' are additions to the six requested classes.  An issuer-document figure typed in by the owner is 'owner_entered'.  When the
# owner records that they compared it with the cited document it becomes 'owner_attested': a statement by the same person who typed it, so it is NEVER 'verified_issuer'.
# 'second_party_review' needs a review record (a named reviewer other than the owner, a traceable document reference and the SHA-256 of the document reviewed) that the owner's own
# confirmation cannot supply (see ``record_second_party_review``).  It is a RECORD of a review, not authentication: the application cannot verify who the reviewer is or read the document.
SECOND_PARTY_REVIEW, PROVIDER_REPORTED, HISTORICAL, DERIVED, SCENARIO, UNAVAILABLE, OWNER_ENTERED, OWNER_ATTESTED = (
    'second_party_review', 'provider_reported', 'historical_observation', 'derived', 'scenario_assumption', 'unavailable', 'owner_entered', 'owner_attested')
INDEPENDENTLY_AUTHENTICATED = 'independently_authenticated'       # vocabulary only: this application has no way to authenticate a reviewer or a document, so it never assigns this class
EVIDENCE_CLASSES = (SECOND_PARTY_REVIEW, PROVIDER_REPORTED, HISTORICAL, DERIVED, SCENARIO, UNAVAILABLE, OWNER_ENTERED, OWNER_ATTESTED)      # every class an entry or metric can actually have
CLASS_LABELS = {
    SECOND_PARTY_REVIEW: 'Second-party review recorded (reviewer and document not authenticated by the application)',
    PROVIDER_REPORTED: 'Provider-reported (not verified by the application)',
    HISTORICAL: 'Historical observation (provider-reported, not verified by the application)',
    DERIVED: 'Derived by the application',
    SCENARIO: 'Scenario assumption',
    UNAVAILABLE: 'Unavailable',
    OWNER_ENTERED: 'Owner-entered (no attestation or review)',
    OWNER_ATTESTED: 'Owner-attested (not reviewed by a second party)',
    INDEPENDENTLY_AUTHENTICATED: 'Independently authenticated (never assigned by this application)',
}
AUTHENTICATION_LIMIT = ('The application cannot authenticate a second-party reviewer and cannot inspect the document a review cites. A recorded review states who claims to have '
                        'reviewed which document (by SHA-256); it is not independently authenticated evidence.')
OWNER_ENTERED_STATUS, ATTESTED, VERIFIED, REJECTED, SUPERSEDED = 'owner_entered', 'owner_attested', 'verified', 'rejected', 'superseded'
VERIFICATION_STATUSES = (OWNER_ENTERED_STATUS, ATTESTED, VERIFIED, REJECTED, SUPERSEDED)
STATUS_LABELS = {OWNER_ENTERED_STATUS: 'Owner-entered, no attestation or review', ATTESTED: 'Owner-attested, not reviewed by a second party', VERIFIED: 'Second-party review recorded (not authenticated)', REJECTED: 'Rejected', SUPERSEDED: 'Superseded'}
PROVENANCES = ('issuer_document', 'provider', 'owner_calculation', 'other')

REQUIRED_FIELDS = ('security', 'metric', 'value', 'unit', 'reporting_period', 'source', 'source_ref', 'entered_on', 'provenance')
_TICKER = re.compile(r'^[A-Z0-9][A-Z0-9.\-]{0,9}$')
_SECRETISH = re.compile(r'(api[_-]?key|token|password|passwd|secret|bearer|authorization)\s*[=:]', re.I)
_USERINFO = re.compile(r'^[a-z][a-z0-9+.\-]*://[^/\s]*@', re.I)


class ConflictError(ValueError):
    """An entry for the same security, metric and reporting period already exists and no replace reason was given."""


# ----------------------------------------------------------------------------------------------------------------------
# Metric catalogue
# ----------------------------------------------------------------------------------------------------------------------
def _m(key, label, unit, period, definition, family, lo=None, hi=None, source='manual', inputs=()):
    """``source``: 'manual' (entered/imported), 'derived' (computed from ``inputs``) or 'observed' (computed from stored history)."""
    if unit == 'percent':
        lo, hi = (0.0 if lo is None else lo), (100.0 if hi is None else hi)
    elif unit in ('ratio', 'years', 'count'):
        lo = 0.0 if lo is None else lo
    return dict(key=key, label=label, unit=unit, period=period, definition=definition, family=family, lo=lo, hi=hi, source=source, inputs=tuple(inputs))


_REIT = (
    _m('ffo_per_share', 'FFO per share', 'usd_per_share', 'annual or TTM', 'Funds from operations (NAREIT definition) per share.', 'ffo', -1e6, 1e6),
    _m('core_ffo_per_share', 'Core FFO per share', 'usd_per_share', 'annual or TTM', 'FFO excluding items the issuer treats as non-recurring; issuer-specific definition.', 'core_ffo', -1e6, 1e6),
    _m('modified_ffo_per_share', 'MFFO per share', 'usd_per_share', 'annual or TTM', 'Modified FFO as defined by the issuer (common for non-traded REITs).', 'mffo', -1e6, 1e6),
    _m('affo_per_share', 'AFFO per share', 'usd_per_share', 'annual or TTM', 'Adjusted FFO per share (after recurring capital spending and straight-line adjustments); issuer-specific definition.', 'affo', -1e6, 1e6),
    _m('distribution_coverage_ffo', 'Distribution coverage (FFO)', 'ratio', 'same period', 'FFO per share divided by distribution per share of the same period.', 'coverage_ffo', source='derived', inputs=('ffo_per_share',)),
    _m('distribution_coverage_affo', 'Distribution coverage (AFFO)', 'ratio', 'same period', 'AFFO per share divided by distribution per share of the same period.', 'coverage_affo', source='derived', inputs=('affo_per_share',)),
    _m('occupancy_pct', 'Occupancy', 'percent', 'as of date', 'Share of leasable space that is leased.', 'occupancy'),
    _m('debt_weighted_avg_maturity_years', 'Debt weighted-average maturity', 'years', 'as of date', 'Weighted-average remaining term of debt.', 'debt_maturity'),
    _m('debt_maturities_next_5y', 'Debt maturities, next five years', 'text', 'as of date', 'Maturity schedule as stated by the issuer (free text or table).', 'debt_schedule'),
    _m('floating_rate_debt_share_pct', 'Floating-rate debt share', 'percent', 'as of date', 'Share of debt with a floating rate (after hedges, as stated by the issuer).', 'floating_debt'),
    _m('net_debt_to_ebitda', 'Net debt to EBITDA', 'ratio', 'annual or TTM', 'Net debt divided by EBITDA (issuer definition); negative means net cash.', 'leverage', -1000.0, 1000.0),
    _m('interest_rate_sensitivity_note', 'Interest-rate sensitivity note', 'text', 'as of date', 'Issuer disclosure on the effect of rate changes.', 'rate_note'),
    _m('distribution_reductions_history', 'Distribution reductions (observed)', 'text', 'stored history', 'Reductions of more than 5% in calendar-year distributions, from stored distribution history.', 'reductions', source='observed'),
)
_STOCK = (
    _m('eps', 'Earnings per share', 'usd_per_share', 'annual or TTM', 'Diluted earnings per share.', 'eps', -1e6, 1e6),
    _m('earnings_payout_ratio', 'Earnings payout ratio', 'ratio', 'same period', 'Distribution per share divided by earnings per share (positive earnings only).', 'payout_eps', source='derived', inputs=('eps',)),
    _m('free_cash_flow_per_share', 'Free cash flow per share', 'usd_per_share', 'annual or TTM', 'Operating cash flow less capital expenditure, per share.', 'fcf', -1e6, 1e6),
    _m('fcf_payout_ratio', 'Free-cash-flow payout ratio', 'ratio', 'same period', 'Distribution per share divided by free cash flow per share (positive cash flow only).', 'payout_fcf', source='derived', inputs=('free_cash_flow_per_share',)),
    _m('dividend_growth_5y', 'Dividend growth, 5 years', 'percent', 'five-year annualised', 'Issuer-stated or computed five-year annualised dividend growth.', 'div_growth', -100.0, 1000.0),
    _m('earnings_growth_5y', 'Earnings growth, 5 years', 'percent', 'five-year annualised', 'Five-year annualised earnings growth.', 'earn_growth', -100.0, 1000.0),
    _m('net_debt_to_ebitda', 'Net debt to EBITDA', 'ratio', 'annual or TTM', 'Net debt divided by EBITDA (issuer definition); negative means net cash.', 'leverage', -1000.0, 1000.0),
    _m('interest_coverage', 'Interest coverage', 'ratio', 'annual or TTM', 'Operating income divided by interest expense.', 'interest_cov'),
)
_FUND_COMMON = (
    _m('expense_ratio_pct', 'Expense ratio', 'percent', 'as of date', 'Total annual fund operating expenses as a share of assets.', 'expense'),
)
_EQUITY_FUND = _FUND_COMMON + (
    _m('distribution_composition', 'Distribution composition', 'text', 'tax year', 'Split of distributions into income, capital gains and return of capital, in percent.', 'composition'),
    _m('geographic_diversification', 'Geographic diversification', 'text', 'as of date', 'Country or region weights (free text or table).', 'geography'),
    _m('top_10_concentration_pct', 'Top-10 concentration', 'percent', 'as of date', 'Combined weight of the ten largest holdings.', 'top10'),
)
_COVERED_CALL = _FUND_COMMON + (
    _m('distribution_composition', 'Distribution composition', 'text', 'tax year', 'Split of distributions into income, capital gains and return of capital, in percent.', 'composition'),
    _m('option_income_characteristics', 'Option income characteristics', 'text', 'as of date', 'How option premium is generated (index, single stock, coverage ratio).', 'option_income'),
    _m('upside_limitation_note', 'Upside limitation note', 'text', 'as of date', 'Issuer disclosure that written calls cap participation in rallies.', 'upside_cap'),
    _m('distribution_variability', 'Distribution variability (observed)', 'ratio', 'stored history', 'Coefficient of variation of stored annual distributions.', 'variability', source='observed'),
)
_BOND = _FUND_COMMON + (
    _m('effective_duration_years', 'Effective duration', 'years', 'as of date', 'Approximate price sensitivity to a 1% parallel rate move, in years.', 'duration'),
    _m('average_maturity_years', 'Average maturity', 'years', 'as of date', 'Weighted-average maturity of holdings.', 'maturity'),
    _m('credit_quality_note', 'Credit quality note', 'text', 'as of date', 'Credit-quality distribution as stated by the fund.', 'credit'),
    _m('floating_rate_flag', 'Floating-rate fund', 'bool', 'as of date', 'Whether the fund holds predominantly floating-rate instruments.', 'floating_flag'),
    _m('sec_yield_pct', 'SEC yield', 'percent', 'as of date', '30-day SEC standardised yield.', 'sec_yield'),
)
# Metrics that apply to every kind.  Return of capital is a documented-by-issuer figure; it is not inferred from price movement.
_ANY = (
    _m('return_of_capital_pct', 'Return of capital share', 'percent', 'tax year', 'Share of distributions the issuer classified as return of capital.', 'roc'),
)
CATALOGUE = {
    'reit': _REIT, 'stock': _STOCK, 'employer_stock': _STOCK, 'equity_fund': _EQUITY_FUND, 'covered_call_fund': _COVERED_CALL,
    'bond_fund': _BOND, 'floating_rate_bond_fund': _BOND, 'unclassified': (), 'any': _ANY,
}
KINDS = tuple(k for k in CATALOGUE if k != 'any')


def metrics_for(kind):
    """Catalogue rows for a security kind, plus the kind-independent ones.  Unknown kinds fall back to ``unclassified``."""
    return list(CATALOGUE.get(kind, CATALOGUE['unclassified'])) + list(_ANY)


def metric_definition(key, kind=None):
    pool = metrics_for(kind) if kind else [m for rows in CATALOGUE.values() for m in rows]
    return next((m for m in pool if m['key'] == key), None)


# ----------------------------------------------------------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------------------------------------------------------
def normalise_ticker(value):
    return str(value or '').strip().upper()


def _period_key(period):
    return re.sub(r'\s+', ' ', str(period or '').strip()).casefold()


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def validate_entry(raw, kind=None):
    """Return a clean entry (without id/audit fields) or raise ValueError listing EVERY problem.  Nothing is repaired silently except
    ticker case and surrounding whitespace.  ``kind`` is the security kind; without it any catalogue metric is accepted."""
    raw = dict(raw or {})
    problems = []
    kind = kind or raw.get('kind') or None
    if kind is not None and kind not in CATALOGUE:
        problems.append('Unknown security kind %r.' % kind)
        kind = None
    for field in REQUIRED_FIELDS:
        value = raw.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            problems.append('Missing required field: %s.' % field)
    clean = {}
    ticker = normalise_ticker(raw.get('security'))
    if raw.get('security') and not _TICKER.match(ticker):
        problems.append('Security %r is not a valid ticker.' % raw.get('security'))
    clean['security'] = ticker
    metric = None
    if raw.get('metric'):
        key = str(raw['metric']).strip()
        metric = metric_definition(key, kind)
        if metric is None:
            problems.append('Metric %r is not in the catalogue for %s.' % (key, ('kind %s' % kind) if kind else 'any security kind'))
        elif metric['source'] != 'manual':
            problems.append('Metric %s is %s by the application and cannot be entered.' % (key, 'derived' if metric['source'] == 'derived' else 'observed from stored history'))
            metric = None
        clean['metric'] = key
    unit = raw.get('unit')
    if metric and unit is not None and str(unit).strip() != metric['unit']:
        problems.append('Unit for %s must be %s, not %r.' % (metric['key'], metric['unit'], unit))
    clean['unit'] = metric['unit'] if metric else (str(unit).strip() if unit else None)
    if metric and raw.get('value') is not None:
        value = raw['value']
        if metric['unit'] == 'text':
            text = str(value).strip()
            if not text:
                problems.append('Value must be non-empty text.')
            elif len(text) > 2000:
                problems.append('Text value is longer than 2000 characters.')
            clean['value'] = text
        elif metric['unit'] == 'bool':
            flag = value if isinstance(value, bool) else {'true': True, 'yes': True, 'false': False, 'no': False}.get(str(value).strip().lower())
            if flag is None:
                problems.append('Value must be true/false or yes/no.')
            clean['value'] = flag
        else:
            number = _finite(value)
            if number is None:
                problems.append('Value %r is not a finite number.' % (value,))
            else:
                lo, hi = metric['lo'], metric['hi']
                if (lo is not None and number < lo) or (hi is not None and number > hi):
                    problems.append('Value %s is outside the allowed range %s..%s for %s.' % (number, lo, hi if hi is not None else 'no upper limit', metric['key']))
                clean['value'] = number
    period = str(raw.get('reporting_period') or '').strip()
    if period and len(period) > 60:
        problems.append('Reporting period is longer than 60 characters.')
    clean['reporting_period'] = period
    for field in ('source', 'source_ref'):
        text = str(raw.get(field) or '').strip()
        if text and (_SECRETISH.search(text) or _USERINFO.match(text)):
            problems.append('%s appears to contain a credential; remove it.' % field)
        clean[field] = text
    entered = str(raw.get('entered_on') or '').strip()
    if entered:
        try:
            date.fromisoformat(entered)
        except ValueError:
            problems.append('entered_on %r is not an ISO date (YYYY-MM-DD).' % entered)
    clean['entered_on'] = entered
    provenance = str(raw.get('provenance') or '').strip()
    if provenance and provenance not in PROVENANCES:
        problems.append('Provenance %r must be one of %s.' % (provenance, ', '.join(PROVENANCES)))
    clean['provenance'] = provenance
    clean['note'] = str(raw.get('note') or '').strip()[:500]
    if kind:
        clean['kind'] = kind
    if problems:
        raise ValueError(' '.join(problems))
    return clean


# ----------------------------------------------------------------------------------------------------------------------
# Store (append-only JSON ledger, atomic writes, tolerant reads)
# ----------------------------------------------------------------------------------------------------------------------
def default_path():
    """``PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH`` (tests, relocated installs) or ``data/sustainability_evidence.json``."""
    return Path(os.environ.get('PORTFOLIO_SUSTAINABILITY_EVIDENCE_PATH') or DEFAULT_PATH)


def empty_store():
    return dict(version=VERSION, next_id=1, entries=[])


def load(path=None):
    """A missing, unreadable, corrupt or malformed file yields an EMPTY store; non-object entries are dropped individually."""
    try:
        data = json.loads(Path(path or default_path()).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return empty_store()
    if not isinstance(data, dict) or not isinstance(data.get('entries'), list):
        return empty_store()
    entries = [e for e in data['entries'] if isinstance(e, dict) and e.get('id') and e.get('security') and e.get('metric')]
    highest = max([int(str(e['id']).split('-')[-1]) for e in entries if str(e['id']).split('-')[-1].isdigit()] or [0])
    return dict(version=VERSION, next_id=max(int(data.get('next_id') or 1) if str(data.get('next_id') or '1').isdigit() else 1, highest + 1), entries=entries)


def save(store, path=None):
    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix='.sustain-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(store, out, indent=1, sort_keys=True)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        finally:
            raise
    return store


def _is_current(entry):
    return entry.get('verification_status') not in (SUPERSEDED, REJECTED)


def _find(store, entry_id):
    entry = next((e for e in store['entries'] if e['id'] == entry_id), None)
    if entry is None:
        raise KeyError('No evidence entry %s.' % entry_id)
    return entry


def current_entries(store, security=None):
    """Latest non-superseded, non-rejected entries, optionally for one security."""
    ticker = normalise_ticker(security) if security else None
    return [e for e in store['entries'] if _is_current(e) and (ticker is None or e['security'] == ticker)]


def add_entry(store, raw, *, kind=None, replace_reason=None):
    """Validate and append an entry (status 'owner_entered', whatever the input says).  Mutates ``store`` in memory; call ``save`` to persist.

    An existing current entry for the same security, metric and reporting period raises ``ConflictError`` unless ``replace_reason`` is given;
    then the old entry is kept (status 'superseded', ``superseded_by`` set) and the replacement starts unverified, even if the old one was verified or attested."""
    clean = validate_entry(raw, kind)
    clash = next((e for e in current_entries(store, clean['security']) if e['metric'] == clean['metric'] and _period_key(e['reporting_period']) == _period_key(clean['reporting_period'])), None)
    reason = str(replace_reason or '').strip()
    if clash is not None and not reason:
        raise ConflictError('%s %s for %s already exists (%s, %s); give a replace reason to supersede it.' % (
            clean['security'], clean['metric'], clean['reporting_period'], clash['id'], STATUS_LABELS[clash['verification_status']]))
    entry = dict(clean, id='SE-%06d' % store['next_id'], entered_by='owner', verification_status=OWNER_ENTERED_STATUS, verification=None, superseded_by=None, replaces=None)
    store['next_id'] += 1
    if clash is not None:
        clash.update(previous_status=clash['verification_status'], verification_status=SUPERSEDED, superseded_by=entry['id'], superseded_reason=reason)
        entry['replaces'] = clash['id']
        entry['replace_reason'] = reason
    store['entries'].append(entry)
    return entry


OWNER_NAMES = frozenset({'owner', 'me', 'myself', 'self', 'i', 'the owner', 'portfolio owner', 'user'})
INDEPENDENT_METHODS = ('compared_to_issuer_filing', 'compared_to_issuer_presentation', 'compared_to_fund_tax_notice', 'recomputed_from_issuer_statements')
_ACCESSION = re.compile(r'\b\d{10}-\d{2}-\d{6}\b')
_SHA256 = re.compile(r'^[0-9a-f]{64}$')


def traceable_reference(reference):
    """Is ``reference`` something another person can follow to the issuer document?  An SEC accession number (0001234567-26-000123) or an https URL with a real host and a
    path (no credentials, no localhost, no raw IP address).  This is a format check only: nothing is retrieved, so it cannot show that the document says what the entry says."""
    text = str(reference or '').strip()
    if not text or len(text) > 500:
        return False
    if _ACCESSION.search(text):
        return True
    try:
        from urllib.parse import urlparse
        parsed = urlparse(text)
        host = (parsed.hostname or '').lower()
    except ValueError:
        return False
    if parsed.scheme != 'https' or not host or '.' not in host or host == 'localhost' or parsed.username or parsed.password or re.fullmatch(r'[\d.]+|[0-9a-f:]+', host):
        return False
    return len(parsed.path.strip('/')) > 0


def attest_entry(store, entry_id, attested_by, method, attested_on):
    """The owner records that THEY compared the figure with the cited source.  This is an attestation by the person who entered it: it is labelled 'Owner-attested, not
    reviewed by a second party' everywhere and never becomes a recorded second-party review."""
    entry = _find(store, entry_id)
    problems = []
    if entry['verification_status'] not in (OWNER_ENTERED_STATUS, ATTESTED):
        problems.append('Only an owner-entered entry can be attested (this one is %s).' % STATUS_LABELS.get(entry['verification_status'], entry['verification_status']))
    if not str(entry.get('source_ref') or '').strip():
        problems.append('An entry without a source reference cannot be attested.')
    for name, value in (('attested_by', attested_by), ('method', method)):
        if not str(value or '').strip():
            problems.append('%s is required.' % name.capitalize().replace('_', ' '))
    try:
        date.fromisoformat(str(attested_on))
    except ValueError:
        problems.append('attested_on must be an ISO date.')
    if problems:
        raise ValueError(' '.join(problems))
    entry['verification_status'] = ATTESTED
    entry['verification'] = dict(kind='owner_attestation', second_party=False, authenticated=False, attested_by=str(attested_by).strip(), method=str(method).strip(), attested_on=str(attested_on))
    return entry


def record_second_party_review(store, entry_id, reviewer, method, verified_on, document_sha256, *, today=None):
    """The only way to reach the persisted status 'verified' (displayed as 'Second-party review recorded'): a SECOND-PARTY review is recorded.  Every one of these is required and checked, and the owner's own
    confirmation can supply none of them by itself: a traceable source reference (SEC accession number or https document URL), a named reviewer who is not the owner (and not the
    person who entered the entry), one of the closed review methods, the review date (not before the entry, not in the future) and the SHA-256 of the exact document reviewed, so
    anyone can re-check the figure against the same file.  The application cannot authenticate the reviewer or read the document (AUTHENTICATION_LIMIT): the record states who claims
    the review and what they reviewed; it does not turn the entry into a fact the application established itself, and it never produces 'independently_authenticated'."""
    entry = _find(store, entry_id)
    problems = []
    if entry['verification_status'] not in (OWNER_ENTERED_STATUS, ATTESTED):
        problems.append('Only an owner-entered or owner-attested entry can have a second-party review recorded (this one is %s).' % STATUS_LABELS.get(entry['verification_status'], entry['verification_status']))
    if entry.get('provenance') not in ('issuer_document', 'provider'):
        problems.append('Only an entry whose provenance is an issuer document or a provider can have a second-party review recorded (this one is %s).' % (entry.get('provenance') or 'unstated'))
    if not traceable_reference(entry.get('source_ref')):
        problems.append('A recorded second-party review needs a traceable source reference (an SEC accession number or an https link to the document); %r is not one.' % str(entry.get('source_ref') or ''))
    name = ' '.join(str(reviewer or '').split())
    entered_by = ' '.join(str(entry.get('entered_by') or 'owner').split()).lower()
    attested_by = ' '.join(str((entry.get('verification') or {}).get('attested_by') or '').split()).lower()
    if name.lower() in OWNER_NAMES or (name and (name.lower() == entered_by or (attested_by and name.lower() == attested_by))):
        problems.append('The reviewer must be someone other than the owner who entered (or attested) the figure; the owner confirming their own entry is an attestation, not a second-party review.')
    elif len(name) < 3:
        problems.append('A named second-party reviewer is required.')
    if str(method or '').strip() not in INDEPENDENT_METHODS:
        problems.append('Review method must be one of: %s.' % ', '.join(INDEPENDENT_METHODS))
    digest = str(document_sha256 or '').strip().lower()
    if not _SHA256.match(digest):
        problems.append('The SHA-256 of the reviewed document (64 hexadecimal characters) is required.')
    try:
        reviewed = date.fromisoformat(str(verified_on))
        if reviewed > (today or date.today()):
            problems.append('The review date cannot be in the future.')
        elif entry.get('entered_on') and reviewed < date.fromisoformat(entry['entered_on']):
            problems.append('The review date cannot be before the entry date.')
    except ValueError:
        problems.append('verified_on must be an ISO date.')
    if problems:
        raise ValueError(' '.join(problems))
    entry['verification_status'] = VERIFIED
    entry['verification'] = dict(kind='second_party_review', second_party=True, authenticated=False, reviewer=name, method=str(method).strip(), verified_on=str(verified_on), document_sha256=digest,
                                 previously_attested_by=(entry.get('verification') or {}).get('attested_by'))
    return entry


verify_entry = record_second_party_review       # legacy name kept for callers written against the first 2.3.8 release candidate; it records a review, it does not authenticate one


def reject_entry(store, entry_id, reason, rejected_on=None):
    entry = _find(store, entry_id)
    if not str(reason or '').strip():
        raise ValueError('A rejection reason is required.')
    if entry['verification_status'] == SUPERSEDED:
        raise ValueError('A superseded entry is history and cannot be rejected.')
    entry.update(previous_status=entry['verification_status'], verification_status=REJECTED, rejection=dict(reason=str(reason).strip(), rejected_on=rejected_on))
    return entry


def import_entries(store, rows, *, kind_lookup=None):
    """Validate every row independently and add the valid ones.  Returns ``(accepted, rejected)``; ``rejected`` items are
    ``dict(index, row, reasons)``.  Any status/verification columns in the file are ignored: imported rows are always 'owner_entered'.
    Conflicts are rejected (an import never supersedes).  ``kind_lookup`` maps ticker to security kind."""
    accepted, rejected = [], []
    for index, row in enumerate(rows or []):
        try:
            if not isinstance(row, dict):
                raise ValueError('Row is not an object.')
            kind = (kind_lookup or {}).get(normalise_ticker(row.get('security')))
            accepted.append(add_entry(store, {k: v for k, v in row.items() if k not in ('verification_status', 'verification', 'id', 'superseded_by')}, kind=kind))
        except ValueError as error:
            rejected.append(dict(index=index, row=row, reasons=str(error)))
    return accepted, rejected


def rows_from_csv(text):
    """Parse CSV text (header row with the entry field names) into row dicts for ``import_entries``."""
    return [dict(r) for r in csv.DictReader(io.StringIO(text))]


# ----------------------------------------------------------------------------------------------------------------------
# Evidence view
# ----------------------------------------------------------------------------------------------------------------------
def _independent(entry):
    """A 'verified' (recorded-review) entry whose stored record really contains a second-party review (a hand-edited file cannot create one by setting a status)."""
    record = entry.get('verification') or {}
    return (entry.get('verification_status') == VERIFIED and record.get('second_party') is True and bool(_SHA256.match(str(record.get('document_sha256') or '')))
            and str(record.get('method') or '') in INDEPENDENT_METHODS and bool(str(record.get('reviewer') or '').strip()) and traceable_reference(entry.get('source_ref')))


def entry_class(entry):
    """'second_party_review' only for an issuer-document entry with a recorded SECOND-PARTY review (never 'independently_authenticated': the application cannot authenticate).  The owner's own confirmation gives 'owner_attested'; everything else keeps an
    honest, weaker class."""
    if entry.get('provenance') == 'provider':
        return PROVIDER_REPORTED
    if _independent(entry) and entry.get('provenance') == 'issuer_document':
        return SECOND_PARTY_REVIEW
    if entry.get('verification_status') in (ATTESTED, VERIFIED):
        return OWNER_ATTESTED
    return OWNER_ENTERED


def display_label(row):
    """Short, honest label for a row of ``effective_metrics``."""
    if row['evidence_class'] == DERIVED:
        return 'Derived (%s)' % row.get('input_status', 'inputs not stated')
    return CLASS_LABELS[row['evidence_class']]


def _base(metric):
    return dict(key=metric['key'], label=metric['label'], unit=metric['unit'], family=metric['family'], definition=metric['definition'], value=None, period=None,
                evidence_class=UNAVAILABLE, verification_status=None, source=None, source_ref=None, entered_on=None, entry_id=None, reason=None, inputs=[], formula=None)


def _latest(entries, key):
    pool = [e for e in entries if e['metric'] == key]
    return sorted(pool, key=lambda e: (e['entered_on'], e['id']))[::-1]


def _dec(value):
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _derive(metric, row, entries, dps_by_period):
    """Coverage = per-share metric / distribution per share; payout = distribution per share / per-share metric.  Both inputs must belong to the
    same reporting period; a differently defined metric is never substituted."""
    source_key = metric['inputs'][0]
    source_def = metric_definition(source_key)
    is_coverage = metric['key'].startswith('distribution_coverage')
    candidates = _latest(entries, source_key)
    dps = {_period_key(k): v for k, v in (dps_by_period or {}).items() if _finite(v) is not None and float(v) > 0}
    if not candidates:
        row['reason'] = 'No %s entered, so %s cannot be derived (a different FFO/AFFO definition is never substituted).' % (source_def['label'], metric['label'])
        return row
    if not dps:
        row['reason'] = 'No distribution per share supplied for any period.'
        return row
    for entry in candidates:
        period = _period_key(entry['reporting_period'])
        if period not in dps or (not is_coverage and entry['value'] <= 0):
            continue
        d, n = _dec(dps[period]), _dec(entry['value'])
        value = (n / d) if is_coverage else (d / n)
        independent = _independent(entry)
        attested = entry['verification_status'] in (ATTESTED, VERIFIED) and not independent
        formula = ('%s / distribution per share' if is_coverage else 'distribution per share / %s') % source_def['label']
        row.update(value=float(value), period=entry['reporting_period'], evidence_class=DERIVED, verification_status=entry['verification_status'],
                   source=entry['source'], source_ref=entry['source_ref'], entered_on=entry['entered_on'], entry_id=entry['id'],
                   inputs=[dict(metric=source_key, value=entry['value'], period=entry['reporting_period'], verification_status=entry['verification_status']),
                           dict(metric='distribution_per_share', value=float(dps[period]), period=entry['reporting_period'], verification_status='stored distribution history')],
                   formula='%s (period %s: %s / %s)' % (formula, entry['reporting_period'], entry['value'], dps[period]),
                   input_status='second-party-reviewed inputs (review not authenticated)' if independent else 'owner-attested inputs' if attested else 'unverified inputs')
        return row
    positive = [e for e in candidates if is_coverage or e['value'] > 0]
    row['reason'] = ('No distribution per share for the same period as the %s entered (%s); periods are never mixed.' % (source_def['label'], ', '.join(e['reporting_period'] for e in candidates))
                     if positive else '%s is not positive, so a payout ratio is not meaningful.' % source_def['label'])
    return row


def _observed(metric, row, record):
    if not record:
        row['reason'] = 'No stored distribution history; refresh security evidence.'
        return row
    if metric['key'] == 'distribution_reductions_history':
        if (record.get('complete_dividend_years') or 0) < 2:
            row['reason'] = 'Fewer than two complete years of distributions.'
            return row
        count = record.get('distribution_reductions') or 0
        row['value'] = ('%d reduction(s) above 5%%; latest %s' % (count, record.get('last_reduction_year'))) if count else 'No reduction above 5% in stored history'
    else:
        if record.get('distribution_cv') is None:
            row['reason'] = 'Insufficient distribution history.'
            return row
        row['value'] = record['distribution_cv']
    row.update(evidence_class=HISTORICAL, source=record.get('source'), period='stored history')
    return row


def effective_metrics(security, kind, store, evidence_record=None, distribution_per_share_by_period=None):
    """One row per catalogue metric for the security: value, unit, period, evidence class, verification status and source, or 'unavailable'
    with the reason.  Rows keep catalogue order.  ``distribution_per_share_by_period`` maps reporting period to distribution per share."""
    entries = current_entries(store, security)
    rows = []
    for metric in metrics_for(kind):
        row = _base(metric)
        if metric['source'] == 'derived':
            _derive(metric, row, entries, distribution_per_share_by_period)
        elif metric['source'] == 'observed':
            _observed(metric, row, evidence_record)
        else:
            found = _latest(entries, metric['key'])
            if found:
                entry = found[0]
                row.update(value=entry['value'], period=entry['reporting_period'], evidence_class=entry_class(entry), verification_status=entry['verification_status'],
                           source=entry['source'], source_ref=entry['source_ref'], entered_on=entry['entered_on'], entry_id=entry['id'])
            else:
                row['reason'] = 'No manual or imported evidence entered for %s.' % metric['label']
        row['display_label'] = display_label(row)
        rows.append(row)
    return rows


def manual_for_review(store, inputs, evidence=None, distribution_per_share=None):
    """``manual`` argument for ``dividend_sustainability.review`` / ``evidence_matrix``: ticker to its effective metric rows, only for held
    securities that have at least one current entry.  Empty when nothing was entered, which keeps the review output identical to before."""
    out = {}
    for ticker, item in (inputs or {}).items():
        if current_entries(store, ticker):
            out[ticker] = effective_metrics(ticker, item.get('kind'), store, (evidence or {}).get(ticker), (distribution_per_share or {}).get(ticker))
    return out
