"""Occurrence-level, evidence-backed research queue for untrusted legacy questions.

This module never promotes a question or trusts a legacy answer. It snapshots each
BQC occurrence from an isolated Bronze database into a separate work database and
records searches, source documents, field assertions, and review events append-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunsplit

import httpx


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS research_target (
  target_id TEXT PRIMARY KEY,
  source_projection_id TEXT NOT NULL UNIQUE,
  legacy_id TEXT,
  source_locator TEXT NOT NULL,
  raw_snapshot TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  statement TEXT NOT NULL,
  statement_norm_sha256 TEXT NOT NULL,
  legacy_key TEXT,
  legacy_year TEXT,
  status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN
    ('queued','searched','evidence_found','conflict','no_source','blocked','error_retry','reviewed')),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_research_target_status ON research_target(status,target_id);
CREATE INDEX IF NOT EXISTS idx_research_target_text ON research_target(statement_norm_sha256);
CREATE TABLE IF NOT EXISTS captured_document (
  capture_id TEXT PRIMARY KEY,
  url TEXT NOT NULL,
  host TEXT NOT NULL,
  media_type TEXT NOT NULL,
  document_sha256 TEXT NOT NULL,
  private_path TEXT NOT NULL,
  captured_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_attempt (
  attempt_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES research_target(target_id),
  query_text TEXT NOT NULL,
  search_method TEXT NOT NULL,
  provider TEXT NOT NULL,
  provider_version TEXT,
  searched_at TEXT NOT NULL,
  result_count INTEGER,
  outcome TEXT NOT NULL CHECK(outcome IN ('results','no_results','blocked','error')),
  response_sha256 TEXT,
  notes TEXT NOT NULL DEFAULT '',
  UNIQUE(target_id,attempt_id)
);
CREATE TABLE IF NOT EXISTS evidence_source (
  evidence_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES research_target(target_id),
  attempt_id TEXT REFERENCES research_attempt(attempt_id),
  url TEXT NOT NULL,
  publisher TEXT,
  capture_id TEXT REFERENCES captured_document(capture_id),
  claimed_source_tier TEXT NOT NULL CHECK(claimed_source_tier IN
    ('official_exam_board','official_organizer','official_law','secondary','unknown')),
  document_type TEXT NOT NULL,
  document_sha256 TEXT,
  document_path TEXT,
  locator TEXT NOT NULL DEFAULT '',
  match_claim INTEGER NOT NULL CHECK(match_claim IN (0,1)),
  rights_note TEXT NOT NULL DEFAULT '',
  captured_at TEXT NOT NULL,
  UNIQUE(target_id,url,locator,document_sha256)
);
CREATE TABLE IF NOT EXISTS evidence_attempt_link (
  attempt_id TEXT NOT NULL REFERENCES research_attempt(attempt_id),
  evidence_id TEXT NOT NULL REFERENCES evidence_source(evidence_id),
  PRIMARY KEY(attempt_id,evidence_id)
);
CREATE TABLE IF NOT EXISTS reconstructed_field (
  assertion_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES research_target(target_id),
  field_name TEXT NOT NULL,
  proposed_value TEXT NOT NULL,
  evidence_id TEXT NOT NULL REFERENCES evidence_source(evidence_id),
  confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
  rationale TEXT NOT NULL,
  asserted_at TEXT NOT NULL,
  UNIQUE(assertion_id,target_id)
);
CREATE TABLE IF NOT EXISTS assertion_conflict (
  conflict_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES research_target(target_id),
  field_name TEXT NOT NULL,
  assertion_ids_json TEXT NOT NULL,
  description TEXT NOT NULL,
  detected_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assertion_conflict_resolution (
  conflict_id TEXT PRIMARY KEY REFERENCES assertion_conflict(conflict_id),
  selected_assertion_id TEXT NOT NULL REFERENCES reconstructed_field(assertion_id),
  actor TEXT NOT NULL,
  reason TEXT NOT NULL,
  evidence_json TEXT NOT NULL,
  resolved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_review_event (
  event_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES research_target(target_id),
  action TEXT NOT NULL CHECK(action IN
    ('status_set','assertion_accepted','assertion_rejected','conflict_opened','conflict_resolved')),
  from_status TEXT,
  to_status TEXT,
  actor TEXT NOT NULL,
  reason TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '{}',
  occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reconciliation_disposition_event (
  disposition_event_id TEXT PRIMARY KEY,
  target_id TEXT NOT NULL REFERENCES research_target(target_id),
  disposition TEXT NOT NULL CHECK(disposition IN
    ('officially_reconciled','quarantined','search_exhausted','blocked_rights','reopened')),
  actor TEXT NOT NULL,
  reason TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '{}',
  occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_disposition_target_time
  ON reconciliation_disposition_event(target_id,occurred_at,disposition_event_id);
CREATE TRIGGER IF NOT EXISTS trg_research_attempt_no_update BEFORE UPDATE ON research_attempt
BEGIN SELECT RAISE(ABORT,'research attempts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_research_attempt_no_delete BEFORE DELETE ON research_attempt
BEGIN SELECT RAISE(ABORT,'research attempts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_evidence_source_no_update BEFORE UPDATE ON evidence_source
BEGIN SELECT RAISE(ABORT,'evidence sources are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_evidence_source_no_delete BEFORE DELETE ON evidence_source
BEGIN SELECT RAISE(ABORT,'evidence sources are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_evidence_attempt_link_no_update BEFORE UPDATE ON evidence_attempt_link
BEGIN SELECT RAISE(ABORT,'evidence attempt links are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_evidence_attempt_link_no_delete BEFORE DELETE ON evidence_attempt_link
BEGIN SELECT RAISE(ABORT,'evidence attempt links are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_captured_document_no_update BEFORE UPDATE ON captured_document
BEGIN SELECT RAISE(ABORT,'captured documents are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_captured_document_no_delete BEFORE DELETE ON captured_document
BEGIN SELECT RAISE(ABORT,'captured documents are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_reconstructed_field_no_update BEFORE UPDATE ON reconstructed_field
BEGIN SELECT RAISE(ABORT,'field assertions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_reconstructed_field_no_delete BEFORE DELETE ON reconstructed_field
BEGIN SELECT RAISE(ABORT,'field assertions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_assertion_conflict_no_update BEFORE UPDATE ON assertion_conflict
BEGIN SELECT RAISE(ABORT,'assertion conflicts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_assertion_conflict_no_delete BEFORE DELETE ON assertion_conflict
BEGIN SELECT RAISE(ABORT,'assertion conflicts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_assertion_resolution_no_update BEFORE UPDATE ON assertion_conflict_resolution
BEGIN SELECT RAISE(ABORT,'assertion conflict resolutions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_assertion_resolution_no_delete BEFORE DELETE ON assertion_conflict_resolution
BEGIN SELECT RAISE(ABORT,'assertion conflict resolutions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_review_event_no_update BEFORE UPDATE ON research_review_event
BEGIN SELECT RAISE(ABORT,'review events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_review_event_no_delete BEFORE DELETE ON research_review_event
BEGIN SELECT RAISE(ABORT,'review events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_disposition_event_no_update BEFORE UPDATE ON reconciliation_disposition_event
BEGIN SELECT RAISE(ABORT,'disposition events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_disposition_event_no_delete BEFORE DELETE ON reconciliation_disposition_event
BEGIN SELECT RAISE(ABORT,'disposition events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_target_snapshot_immutable BEFORE UPDATE OF
 source_projection_id,legacy_id,source_locator,raw_snapshot,raw_sha256,statement,
 statement_norm_sha256,legacy_key,legacy_year,created_at ON research_target
BEGIN SELECT RAISE(ABORT,'research target source snapshot is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_target_no_delete BEFORE DELETE ON research_target
BEGIN SELECT RAISE(ABORT,'research targets are immutable'); END;
"""

MANDATORY_RECONSTRUCTION_FIELDS = frozenset({
    'exam_year', 'exam_id', 'exam_form', 'cargo', 'question_number', 'question_type',
    'statement', 'context', 'options', 'answer_key',
})
DOCUMENT_TYPE_ALIASES = {
    'official_question_booklet': 'official_question_booklet',
    'official_exam_booklet': 'official_question_booklet',
    'official_definitive_key': 'official_definitive_key',
    'official_final_answer_key': 'official_definitive_key',
    'official_provisional_answer_key': 'official_provisional_answer_key',
    'official_key_rectification': 'official_key_rectification',
    'official_answer_key_rectification': 'official_key_rectification',
    'official_annulment_notice': 'official_annulment_notice',
}
FINAL_DISPOSITIONS = {'officially_reconciled', 'quarantined', 'search_exhausted', 'blocked_rights'}


def canonical_document_type(value: str) -> str:
    """Normalize historical document-type aliases while retaining stored source values."""
    token = re.sub(r'[^a-z0-9]+', '_', str(value).strip().casefold()).strip('_')
    return DOCUMENT_TYPE_ALIASES.get(token, token)


def _active_terminal_disposition(conn: sqlite3.Connection, target_id: str) -> str | None:
    row=conn.execute("""SELECT disposition FROM reconciliation_disposition_event
      WHERE target_id=? ORDER BY occurred_at DESC,rowid DESC LIMIT 1""",(target_id,)).fetchone()
    if row is None or row['disposition']=='reopened':
        return None
    return row['disposition']
_TRUE_FALSE_TYPES={'CERTO_ERRADO','CERTO/ERRADO','CERTO ERRADO','C/E','TRUE_FALSE','TRUE/FALSE','TRUE OR FALSE'}
_MULTIPLE_CHOICE_TYPES={'MULTIPLE_CHOICE','MULTIPLA_ESCOLHA','MÚLTIPLA ESCOLHA','OBJETIVA',
                        'ALTERNATIVAS','ASSERTION','ASSERTIONS','ASSERTIVA','ASSERTIVAS'}


def _question_type_family(value: Any) -> str | None:
    if not isinstance(value,str):
        return None
    token=' '.join(value.strip().upper().split())
    if token in _TRUE_FALSE_TYPES:
        return 'true_false'
    if token in _MULTIPLE_CHOICE_TYPES:
        return 'multiple_choice'
    return None


def _valid_options_for_question_type(question_type: str, options: Any) -> bool:
    if _question_type_family(question_type) != 'true_false':
        return True
    labels=[]
    if isinstance(options,dict):
        if set(str(label).strip().upper() for label in options) != {'C','E'}:
            return False
        return all(isinstance(text,str) and bool(text.strip()) for text in options.values())
    if not isinstance(options,list) or len(options) != 2:
        return False
    for option in options:
        if isinstance(option,str):
            token=option.strip().upper()
            if token in {'C','CERTO'}:
                labels.append('C')
            elif token in {'E','ERRADO'}:
                labels.append('E')
            else:
                match=re.match(r'^([CE])(?:[.)]|\s|$)',token)
                if not match:
                    return False
                labels.append(match.group(1))
        elif isinstance(option,dict):
            label=option.get('label') or option.get('id') or option.get('letter')
            text=option.get('text') or option.get('content') or option.get('value')
            if not isinstance(label,str) or label.strip().upper() not in {'C','E'}:
                return False
            if not isinstance(text,str) or not text.strip():
                return False
            labels.append(label.strip().upper())
        else:
            return False
    return len(labels)==2 and set(labels)=={'C','E'}


def _valid_reconstruction_value(field: str, value: Any) -> bool:
    if field in {'exam_id','exam_form'}:
        return isinstance(value,str) and bool(value.strip())
    if field == 'exam_year':
        try:
            year=int(value)
        except (TypeError,ValueError):
            return False
        return 1900 <= year <= 2100
    if field == 'question_number':
        if isinstance(value,bool):
            return False
        if isinstance(value,int):
            return value > 0
        return isinstance(value,str) and bool(re.fullmatch(r'[1-9]\d*(?:[-.][IVX]+)?',value.strip().upper()))
    if field == 'question_type':
        return _question_type_family(value) is not None
    if field == 'statement':
        return isinstance(value,str) and len(value.strip()) >= 20
    if field == 'context':
        return value is None or (isinstance(value,str) and bool(value.strip()))
    if field == 'options':
        if isinstance(value,list):
            if len(value) < 2:
                return False
            pairs=_option_pairs(value)
            return bool(pairs) and _option_labels_valid([label for label,_ in pairs])
        if isinstance(value,dict):
            pairs=_option_pairs(value)
            return bool(pairs) and _option_labels_valid([label for label,_ in pairs])
        return False
    if field == 'answer_key':
        return (isinstance(value,str) and bool(value.strip())) or (isinstance(value,int) and not isinstance(value,bool))
    return False


def _answer_matches_format(answer: Any, question_type: str, options: Any) -> bool:
    if isinstance(answer,list):
        return bool(answer) and all(_answer_matches_format(item,question_type,options) for item in answer)
    token=str(answer).strip().upper()
    if token in {'ANULADA','ANULADO','ANULADA (X)','ANULADO (X)'}:
        return True
    family=_question_type_family(question_type)
    if family == 'true_false':
        return _valid_options_for_question_type(question_type,options) and token in {'C','E','CERTO','ERRADO','TRUE','FALSE'}
    if family != 'multiple_choice':
        return False
    pairs=_option_pairs(options)
    return _option_labels_valid([label for label,_ in pairs]) and token in {label for label,_ in pairs}


def _option_labels_valid(labels: list[str]) -> bool:
    if len(labels)<2 or len(set(labels))!=len(labels):
        return False
    if labels==['C','E']:
        return True
    return labels==[chr(ord('A')+index) for index in range(len(labels))]


def _option_pairs(value: Any) -> list[tuple[str,str]]:
    """Extract explicit answer labels; never infer A/B/C from list position."""
    pairs=[]
    entries=list(value.items()) if isinstance(value,dict) else value if isinstance(value,list) else []
    for entry in entries:
        if isinstance(value,dict):
            label,text=entry
        elif isinstance(entry,dict):
            label=entry.get('label') or entry.get('id') or entry.get('letter')
            text=entry.get('text') or entry.get('content') or entry.get('value')
        elif isinstance(entry,str):
            match=re.match(r'^\s*([A-G])\s*[.)\]:-]\s*(.+?)\s*$',entry,re.S|re.I)
            if match:
                label,text=match.group(1),match.group(2)
            elif len(value)==2 and [_pdf_normalize(item) for item in value]==['certo','errado']:
                label,text=('C','Certo') if len(pairs)==0 else ('E','Errado')
            else:
                return []
        else:
            return []
        if not isinstance(label,str) or not re.fullmatch(r'[A-G]',label.strip().upper()):
            return []
        if not isinstance(text,str) or not text.strip():
            return []
        pairs.append((label.strip().upper(),text.strip()))
    return pairs


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize('NFKC', text).casefold().split())


def connect(path: Path, *, migrate: bool = True) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f'Research work database does not exist: {path}')
    if migrate:
        _migrate_work_db(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def create_work_db(path: Path) -> sqlite3.Connection:
    _assert_private_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.executescript(SCHEMA)
    conn.execute('PRAGMA user_version=6')
    return conn


def _migrate_v5_to_v6(path: Path) -> None:
    source = sqlite3.connect(path)
    backup = path.with_name(path.name + '.pre-v6-backup')
    if not backup.exists():
        backup_conn = sqlite3.connect(backup)
        source.backup(backup_conn)
        backup_conn.close()
    source.execute('PRAGMA foreign_keys=ON')
    with source:
        source.execute("""CREATE TABLE IF NOT EXISTS reconciliation_disposition_event (
          disposition_event_id TEXT PRIMARY KEY,
          target_id TEXT NOT NULL REFERENCES research_target(target_id),
          disposition TEXT NOT NULL CHECK(disposition IN
            ('officially_reconciled','quarantined','search_exhausted','blocked_rights','reopened')),
          actor TEXT NOT NULL,
          reason TEXT NOT NULL,
          evidence_json TEXT NOT NULL DEFAULT '{}',
          occurred_at TEXT NOT NULL)""")
        source.execute('''CREATE INDEX IF NOT EXISTS idx_disposition_target_time
          ON reconciliation_disposition_event(target_id,occurred_at,disposition_event_id)''')
        source.execute("""CREATE TRIGGER IF NOT EXISTS trg_disposition_event_no_update
          BEFORE UPDATE ON reconciliation_disposition_event
          BEGIN SELECT RAISE(ABORT,'disposition events are append-only'); END""")
        source.execute("""CREATE TRIGGER IF NOT EXISTS trg_disposition_event_no_delete
          BEFORE DELETE ON reconciliation_disposition_event
          BEGIN SELECT RAISE(ABORT,'disposition events are append-only'); END""")
        source.execute('PRAGMA user_version=6')
    source.close()


def _migrate_work_db_locked(path: Path) -> None:
    """Atomically migrate prior private work DBs, retaining a pre-migration backup."""
    source = sqlite3.connect(path)
    source.row_factory = sqlite3.Row
    version = source.execute('PRAGMA user_version').fetchone()[0]
    tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if version == 6:
        source.close()
        return
    if version == 5:
        source.close()
        _migrate_v5_to_v6(path)
        return
    if version == 4:
        required_v4={'research_target','research_attempt','captured_document','evidence_source',
                     'reconstructed_field','assertion_conflict','assertion_conflict_resolution',
                     'research_review_event'}
        if not required_v4 <= tables:
            source.close()
            raise ValueError('Incomplete schema v4 research queue; refusing to mark it as v5.')
        backup=path.with_name(path.name+'.pre-v5-backup')
        if not backup.exists():
            backup_conn=sqlite3.connect(backup)
            source.backup(backup_conn)
            backup_conn.close()
        source.execute('PRAGMA foreign_keys=ON')
        with source:
            source.execute('''CREATE TABLE evidence_attempt_link (
              attempt_id TEXT NOT NULL REFERENCES research_attempt(attempt_id),
              evidence_id TEXT NOT NULL REFERENCES evidence_source(evidence_id),
              PRIMARY KEY(attempt_id,evidence_id))''')
            source.execute('''INSERT INTO evidence_attempt_link(attempt_id,evidence_id)
              SELECT attempt_id,evidence_id FROM evidence_source WHERE attempt_id IS NOT NULL''')
            source.execute("CREATE TRIGGER trg_evidence_attempt_link_no_update BEFORE UPDATE ON evidence_attempt_link BEGIN SELECT RAISE(ABORT,'evidence attempt links are append-only'); END")
            source.execute("CREATE TRIGGER trg_evidence_attempt_link_no_delete BEFORE DELETE ON evidence_attempt_link BEGIN SELECT RAISE(ABORT,'evidence attempt links are append-only'); END")
            source.execute('PRAGMA user_version=5')
        source.close()
        _migrate_v5_to_v6(path)
        return
    if not tables or version not in (0, 1, 2, 3):
        source.close()
        raise ValueError(f'Unsupported or empty research queue database (schema version {version}).')
    backup = path.with_name(path.name + '.pre-v4-backup')
    if not backup.exists():
        backup_conn = sqlite3.connect(backup)
        source.backup(backup_conn)
        backup_conn.close()
    rows: dict[str, list[sqlite3.Row]] = {}
    table_names = ('research_target','research_attempt','captured_document','evidence_source','reconstructed_field',
                   'assertion_conflict','assertion_conflict_resolution','research_review_event')
    for table in table_names:
        rows[table] = source.execute(f'SELECT * FROM {table}').fetchall() if table in tables else []
    source.close()
    temp = path.with_name(path.name + '.migration-' + uuid.uuid4().hex)
    dest = create_work_db(temp)
    try:
        with dest:
            for row in rows['research_target']:
                dest.execute('INSERT INTO research_target VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',tuple(row))
            for row in rows['research_attempt']:
                dest.execute('INSERT INTO research_attempt VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(row))
            for row in rows['captured_document']:
                dest.execute('INSERT INTO captured_document VALUES(?,?,?,?,?,?,?)',tuple(row))
            for row in rows['evidence_source']:
                old = dict(row)
                dest.execute("""INSERT INTO evidence_source
                  (evidence_id,target_id,attempt_id,url,publisher,capture_id,claimed_source_tier,document_type,
                   document_sha256,document_path,locator,match_claim,rights_note,captured_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                    old['evidence_id'],old['target_id'],old['attempt_id'],old['url'],old['publisher'],old.get('capture_id'),
                    old.get('source_tier',old.get('claimed_source_tier','unknown')),old['document_type'],
                    old.get('document_sha256'),old.get('document_path'),old['locator'],
                    old.get('exact_match',old.get('match_claim',0)),old['rights_note'],old['captured_at']))
                if old.get('attempt_id'):
                    dest.execute('INSERT OR IGNORE INTO evidence_attempt_link VALUES(?,?)',
                                 (old['attempt_id'],old['evidence_id']))
            for row in rows['reconstructed_field']:
                dest.execute('INSERT INTO reconstructed_field VALUES(?,?,?,?,?,?,?,?)',tuple(row))
            for row in rows['assertion_conflict']:
                dest.execute('INSERT INTO assertion_conflict VALUES(?,?,?,?,?,?)',tuple(row))
            for row in rows['assertion_conflict_resolution']:
                dest.execute('INSERT INTO assertion_conflict_resolution VALUES(?,?,?,?,?,?)',tuple(row))
            for row in rows['research_review_event']:
                dest.execute('INSERT INTO research_review_event VALUES(?,?,?,?,?,?,?,?,?)',tuple(row))
        dest.close()
        os.replace(temp,path)
    except Exception:
        dest.close()
        if temp.exists():
            temp.unlink()
        raise


def _migrate_work_db(path: Path) -> None:
    _assert_private_path(path)
    with _exclusive_path_lock(path):
        _migrate_work_db_locked(path)


def _assert_private_path(path: Path) -> None:
    repo = Path(__file__).resolve().parents[2]
    resolved = path.resolve()
    if resolved == repo or repo in resolved.parents:
        raise ValueError('Research databases and question exports must remain outside the Git workspace.')


@contextmanager
def _exclusive_path_lock(path: Path):
    """Cross-process lock used while replacing a work database during migration."""
    lock_path = path.with_name(path.name + '.migration.lock')
    lock_path.parent.mkdir(parents=True,exist_ok=True)
    with lock_path.open('a+b') as handle:
        handle.seek(0,os.SEEK_END)
        if handle.tell()==0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_LOCK,1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(),fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)


def initialize_from_bronze(bronze_path: Path, research_path: Path) -> dict[str, int]:
    """Snapshot all individual bqc_rc2 occurrences, idempotently, into a new work DB."""
    _assert_private_path(research_path)
    if not bronze_path.is_file():
        raise FileNotFoundError(f'Isolated Bronze database does not exist: {bronze_path}')
    source = sqlite3.connect(f'file:{bronze_path.as_posix()}?mode=ro', uri=True)
    source.row_factory = sqlite3.Row
    if research_path.exists():
        target = connect(research_path)
    else:
        target = create_work_db(research_path)
    inserted = 0
    try:
        projection_count = source.execute("""SELECT count(*) FROM historical_projection
          WHERE projection_kind='bqc_rc2'""").fetchone()[0]
        rows = source.execute("""SELECT p.projection_id,p.source_record_id,p.physical_locator,r.raw_json
          FROM historical_projection p JOIN ingestion_record r USING(record_id)
          WHERE p.projection_kind='bqc_rc2' ORDER BY p.source_record_id""").fetchall()
        if len(rows) != projection_count:
            raise ValueError(f'Bronze conservation failure: {projection_count} BQC projections, {len(rows)} with raw record')
        if len({row['projection_id'] for row in rows}) != projection_count:
            raise ValueError('Bronze conservation failure: duplicate projection identifiers')
        with target:
            for row in rows:
                raw_text = row['raw_json']
                raw = json.loads(raw_text)
                record = raw.get('record') or {}
                stem = str(record.get('enunciado') or '')
                target_id = 'rt-' + _sha(row['projection_id'].encode())[:32]
                cur = target.execute("""INSERT OR IGNORE INTO research_target
                  (target_id,source_projection_id,legacy_id,source_locator,raw_snapshot,raw_sha256,
                   statement,statement_norm_sha256,legacy_key,legacy_year,status,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?, 'queued',?)""", (
                    target_id, row['projection_id'], row['source_record_id'], row['physical_locator'],
                    raw_text, _sha(raw_text.encode()), stem, _sha(_norm(stem).encode()),
                    str(record.get('gabarito') or '') or None,
                    str(record.get('ano_original') or record.get('ano') or '') or None, _now()))
                inserted += cur.rowcount
                existing = target.execute('SELECT raw_sha256 FROM research_target WHERE source_projection_id=?',
                                          (row['projection_id'],)).fetchone()
                if existing is None or existing['raw_sha256'] != _sha(raw_text.encode()):
                    raise ValueError(f"Bronze source changed since snapshot: {row['projection_id']}")
            if target.execute('SELECT count(*) FROM research_target').fetchone()[0] != projection_count:
                raise ValueError('Research target count does not equal BQC projection count.')
        return {'source_occurrences': len(rows), 'new_targets': inserted,
                'total_targets': target.execute('SELECT count(*) FROM research_target').fetchone()[0],
                'candidate_duplicate_groups': target.execute("""SELECT count(*) FROM
                  (SELECT statement_norm_sha256 FROM research_target WHERE statement!=''
                   GROUP BY statement_norm_sha256 HAVING count(*)>1)""").fetchone()[0]}
    finally:
        source.close()
        target.close()


def summary(path: Path) -> dict[str, Any]:
    _assert_private_path(path)
    conn = connect(path)
    try:
        statuses = {row['status']: row['n'] for row in conn.execute(
            'SELECT status,count(*) n FROM research_target GROUP BY status')}
        n = conn.execute('SELECT count(*) FROM research_target').fetchone()[0]
        return {
            'targets': n,
            'status_counts': statuses,
            'attempts': conn.execute('SELECT count(*) FROM research_attempt').fetchone()[0],
            'sources': conn.execute('SELECT count(*) FROM evidence_source').fetchone()[0],
            'field_assertions': conn.execute('SELECT count(*) FROM reconstructed_field').fetchone()[0],
            'conflicts': conn.execute('SELECT count(*) FROM assertion_conflict').fetchone()[0],
            'open_conflicts': conn.execute("""SELECT count(*) FROM assertion_conflict c LEFT JOIN assertion_conflict_resolution r USING(conflict_id)
              WHERE r.conflict_id IS NULL""").fetchone()[0],
            'resolved_conflicts': conn.execute('SELECT count(*) FROM assertion_conflict_resolution').fetchone()[0],
            'reviewed': conn.execute("SELECT count(*) FROM research_target WHERE status='reviewed'").fetchone()[0],
            'unresearched': conn.execute("SELECT count(*) FROM research_target WHERE status IN ('queued','error_retry')").fetchone()[0],
            'retry_required': conn.execute("SELECT count(*) FROM research_target WHERE status='error_retry'").fetchone()[0],
        }
    finally:
        conn.close()


def reconciliation_report(path: Path) -> dict[str, Any]:
    """Return a conservation report for the private queue, without promoting records."""
    _assert_private_path(path)
    conn = connect(path)
    try:
        targets = conn.execute("""SELECT target_id,raw_snapshot,raw_sha256,status
          FROM research_target ORDER BY target_id""").fetchall()
        target_ids = {row['target_id'] for row in targets}
        target_statuses = {row['target_id']: row['status'] for row in targets}
        integrity_failures = [row['target_id'] for row in targets
                              if _sha(row['raw_snapshot'].encode('utf-8')) != row['raw_sha256']]
        attempted = {row['target_id'] for row in conn.execute(
            'SELECT DISTINCT target_id FROM research_attempt')}
        successful_attempts = {row['target_id'] for row in conn.execute(
            "SELECT DISTINCT target_id FROM research_attempt WHERE outcome IN ('results','no_results')")}
        error_only = attempted - successful_attempts
        dispositions: dict[str, str] = {}
        for row in conn.execute("""SELECT target_id,disposition FROM reconciliation_disposition_event
          ORDER BY target_id,occurred_at,rowid"""):
            if row['disposition'] == 'reopened':
                dispositions.pop(row['target_id'],None)
            else:
                dispositions[row['target_id']] = row['disposition']
        processed = successful_attempts | set(dispositions)
        document_types: dict[str, set[str]] = {}
        for row in conn.execute("""SELECT DISTINCT es.target_id,es.document_type,es.claimed_source_tier,
          es.url,es.document_sha256,cd.url captured_url,cd.host,cd.document_sha256 captured_sha256,
          cd.private_path FROM evidence_source es JOIN captured_document cd USING(capture_id)"""):
            if row['claimed_source_tier'] != 'official_exam_board' or row['host'] != 'cdn.cebraspe.org.br':
                continue
            source_url=urlparse(row['url'])
            captured_url=urlparse(row['captured_url'])
            if (urlunsplit((source_url.scheme,source_url.netloc,source_url.path,source_url.query,'')) !=
                    urlunsplit((captured_url.scheme,captured_url.netloc,captured_url.path,captured_url.query,'')) or
                    row['document_sha256'] != row['captured_sha256']):
                continue
            local_path=Path(row['private_path'])
            if not local_path.is_file() or _sha(local_path.read_bytes()) != row['captured_sha256']:
                continue
            try:
                _pdf_words(local_path)
            except ValueError:
                continue
            document_types.setdefault(row['target_id'], set()).add(
                canonical_document_type(row['document_type']))
        paired_official_docs = sum(
            {'official_question_booklet','official_definitive_key'} <= values
            for values in document_types.values())
        duplicate_sizes = [row['n'] for row in conn.execute("""SELECT count(*) n FROM research_target
          WHERE statement!='' GROUP BY statement_norm_sha256 HAVING count(*)>1""")]
        open_conflicts = conn.execute("""SELECT count(*) FROM assertion_conflict c
          LEFT JOIN assertion_conflict_resolution r USING(conflict_id) WHERE r.conflict_id IS NULL""").fetchone()[0]
        resolved_conflicts = conn.execute('SELECT count(*) FROM assertion_conflict_resolution').fetchone()[0]
        unprocessed_statuses: dict[str, int] = {}
        for target_id in target_ids - processed:
            status = target_statuses[target_id]
            unprocessed_statuses[status] = unprocessed_statuses.get(status, 0) + 1
        return {
            'records_input': len(targets),
            'records_preserved': len(targets) - len(integrity_failures),
            'preservation_failures': integrity_failures,
            'records_processed': len(processed),
            'records_terminally_disposed': len(dispositions),
            'records_with_retryable_errors_only': len(error_only),
            'records_with_search_attempt': len(attempted),
            'records_quarantined': sum(value == 'quarantined' for value in dispositions.values()),
            'records_search_exhausted': sum(value == 'search_exhausted' for value in dispositions.values()),
            'records_blocked_rights': sum(value == 'blocked_rights' for value in dispositions.values()),
            'candidate_duplicate_groups': len(duplicate_sizes),
            'candidate_duplicate_excess_records': sum(size - 1 for size in duplicate_sizes),
            'conflict_records_open': open_conflicts,
            'conflict_records_resolved': resolved_conflicts,
            'records_with_open_conflicts': conn.execute("""SELECT count(DISTINCT c.target_id)
              FROM assertion_conflict c LEFT JOIN assertion_conflict_resolution r USING(conflict_id)
              WHERE r.conflict_id IS NULL""").fetchone()[0],
            'records_with_official_booklet_and_final_key_captures': paired_official_docs,
            'records_officially_reconciled': sum(value == 'officially_reconciled' for value in dispositions.values()),
            'records_eligible': sum(value == 'officially_reconciled' for value in dispositions.values()),
            'records_reviewed': sum(row['status'] == 'reviewed' for row in targets),
            'records_homologated': 0,
            'canonical_promotion_performed': False,
            'records_not_processed': len(target_ids - processed),
            'not_processed_by_status': dict(sorted(unprocessed_statuses.items())),
            'disposition_counts': {category: sum(value == category for value in dispositions.values())
                                   for category in sorted(FINAL_DISPOSITIONS)},
            'conservation_total': len(processed) + len(target_ids - processed),
            'conservation_ok': len(processed) + len(target_ids - processed) == len(targets),
        }
    finally:
        conn.close()


def record_disposition(path: Path, target_id: str, disposition: str, *, actor: str,
                       reason: str) -> None:
    """Append a terminal research disposition; official reconciliation uses complete_review."""
    _assert_private_path(path)
    if disposition not in FINAL_DISPOSITIONS - {'officially_reconciled'}:
        raise ValueError('Disposition must be quarantined, search_exhausted, or blocked_rights.')
    if not actor.strip() or not reason.strip():
        raise ValueError('Disposition requires an actor and a reason.')
    conn = connect(path)
    try:
        with conn:
            if conn.execute('SELECT 1 FROM research_target WHERE target_id=?', (target_id,)).fetchone() is None:
                raise ValueError(f'Unknown target: {target_id}')
            previous = conn.execute("""SELECT disposition FROM reconciliation_disposition_event
              WHERE target_id=? ORDER BY occurred_at DESC,rowid DESC LIMIT 1""",
              (target_id,)).fetchone()
            if previous and previous['disposition'] != 'reopened':
                raise ValueError('A terminal disposition already exists; reopen it before recording a new one.')
            open_conflicts = conn.execute("""SELECT count(*) FROM assertion_conflict c
              LEFT JOIN assertion_conflict_resolution r USING(conflict_id)
              WHERE c.target_id=? AND r.conflict_id IS NULL""", (target_id,)).fetchone()[0]
            if disposition == 'search_exhausted':
                methods = {row['search_method'] for row in conn.execute(
                    'SELECT DISTINCT search_method FROM research_attempt WHERE target_id=?', (target_id,))}
                official = any(canonical_document_type(row['document_type']) in {
                    'official_question_booklet','official_definitive_key'} or
                    row['document_type']=='official_index_candidate' for row in conn.execute(
                    'SELECT document_type FROM evidence_source WHERE target_id=?', (target_id,)))
                if open_conflicts or len(methods) < 3 or official:
                    raise ValueError('Search exhaustion requires three distinct methods, no official candidate, and no open conflict.')
            now = _now()
            event_id = 'de-' + _sha((target_id+disposition+now+uuid.uuid4().hex).encode())[:32]
            conn.execute('''INSERT INTO reconciliation_disposition_event
              (disposition_event_id,target_id,disposition,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,?,?,?,?,?)''', (event_id,target_id,disposition,actor.strip(),reason.strip(),
              json.dumps({'previous_disposition': previous['disposition'] if previous else None},ensure_ascii=False),now))
    finally:
        conn.close()


def reopen_disposition(path: Path, target_id: str, *, actor: str, reason: str) -> None:
    """Append a reopen event so new research can supersede a prior terminal disposition."""
    _assert_private_path(path)
    if not actor.strip() or not reason.strip():
        raise ValueError('Reopening a disposition requires an actor and reason.')
    conn=connect(path)
    try:
        with conn:
            target=conn.execute('SELECT status FROM research_target WHERE target_id=?',(target_id,)).fetchone()
            if target is None:
                raise ValueError(f'Unknown target: {target_id}')
            previous=conn.execute("""SELECT disposition FROM reconciliation_disposition_event
              WHERE target_id=? ORDER BY occurred_at DESC,rowid DESC LIMIT 1""",
              (target_id,)).fetchone()
            if previous is None or previous['disposition']=='reopened':
                raise ValueError('Target has no terminal disposition to reopen.')
            open_conflicts=conn.execute("""SELECT count(*) FROM assertion_conflict c
              LEFT JOIN assertion_conflict_resolution r USING(conflict_id)
              WHERE c.target_id=? AND r.conflict_id IS NULL""",(target_id,)).fetchone()[0]
            sources=conn.execute('SELECT count(*) FROM evidence_source WHERE target_id=?',(target_id,)).fetchone()[0]
            latest=conn.execute("""SELECT outcome FROM research_attempt WHERE target_id=?
              ORDER BY searched_at DESC,attempt_id DESC LIMIT 1""",(target_id,)).fetchone()
            if open_conflicts:
                restored='conflict'
            elif conn.execute("SELECT 1 FROM evidence_source WHERE target_id=? AND document_type!='official_index_candidate' LIMIT 1",
                              (target_id,)).fetchone():
                restored='evidence_found'
            elif sources:
                restored='searched'
            elif latest is None:
                restored='queued'
            else:
                restored={'results':'searched','no_results':'no_source','blocked':'blocked',
                          'error':'error_retry'}[latest['outcome']]
            now=_now()
            event_id='de-'+_sha((target_id+'reopened'+now+uuid.uuid4().hex).encode())[:32]
            conn.execute('''INSERT INTO reconciliation_disposition_event
              (disposition_event_id,target_id,disposition,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'reopened',?,?,?,?)''',(event_id,target_id,actor.strip(),reason.strip(),
              json.dumps({'previous_disposition':previous['disposition']},ensure_ascii=False),now))
            conn.execute('UPDATE research_target SET status=? WHERE target_id=?',(restored,target_id))
            conn.execute('''INSERT INTO research_review_event
              (event_id,target_id,action,from_status,to_status,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'status_set',?,?,?,?,?,?)''',('re-'+_sha((event_id+'status').encode())[:32],
              target_id,target['status'],restored,actor.strip(),reason.strip(),
              json.dumps({'reopened_disposition':previous['disposition']},ensure_ascii=False),now))
    finally:
        conn.close()


def match_official_index_batch(path: Path, index_path: Path, output: Path, *, limit: int = 100,
                               status: str = 'queued', after_target_id: str | None = None,
                               target_ids: list[str] | None = None) -> dict[str, int]:
    """Run a serialized, resumable batch and rebuild its output from the append-only ledger."""
    _assert_private_path(path)
    _assert_private_path(index_path)
    _assert_private_path(output)
    with _exclusive_path_lock(path.with_name(path.name + '.index-batch')):
        return _match_official_index_batch_locked(
            path, index_path, output, limit=limit, status=status,
            after_target_id=after_target_id, target_ids=target_ids)


def _match_official_index_batch_locked(path: Path, index_path: Path, output: Path, *, limit: int = 100,
                                       status: str = 'queued', after_target_id: str | None = None,
                                       target_ids: list[str] | None = None) -> dict[str, int]:
    """Search a private official-PDF index for targets and record candidate-only evidence leads."""
    _assert_private_path(path)
    _assert_private_path(output)
    if not index_path.is_file():
        raise FileNotFoundError(f'Official source index does not exist: {index_path}')
    if limit < 1 or limit > 500:
        raise ValueError('Batch limit must be between 1 and 500 targets.')
    if target_ids is not None and after_target_id is not None:
        raise ValueError('Use either explicit target_ids or after_target_id, not both.')
    from .official_source_index import candidate_as_dict, search_official_source_index
    index_sha = _sha(index_path.read_bytes())
    manifest_path=output.with_name(output.name+'.manifest.json')
    request_fingerprint=_sha(json.dumps({'index_sha256':index_sha,'status':status,
        'after_target_id':after_target_id,'limit':limit,
        'target_ids':sorted(target_ids) if target_ids is not None else None},
        sort_keys=True,separators=(',',':')).encode())
    prior_manifest={}
    if manifest_path.is_file():
        try:
            prior_manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError,json.JSONDecodeError):
            prior_manifest={}
    if (prior_manifest.get('request_fingerprint')==request_fingerprint and
            prior_manifest.get('state')=='running' and
            isinstance(prior_manifest.get('selected_target_ids'),list)):
        target_ids=prior_manifest['selected_target_ids']
    source = connect(path)
    try:
        if target_ids is not None:
            if not target_ids or len(target_ids) > limit or len(set(target_ids)) != len(target_ids):
                raise ValueError('Explicit target_ids must be unique and no longer than the batch limit.')
            placeholders=','.join('?' for _ in target_ids)
            rows=source.execute(f"""SELECT target_id,legacy_id,statement,statement_norm_sha256,status
              FROM research_target t WHERE target_id IN ({placeholders}) AND
              (status=? OR EXISTS (SELECT 1 FROM research_attempt a
                WHERE a.target_id=t.target_id AND a.provider='private_official_pdf_index'
                AND a.notes LIKE ?))
              AND NOT EXISTS (SELECT 1 FROM reconciliation_disposition_event d
                WHERE d.target_id=t.target_id AND d.rowid=(SELECT max(d2.rowid)
                  FROM reconciliation_disposition_event d2 WHERE d2.target_id=t.target_id)
                  AND d.disposition!='reopened')
              ORDER BY target_id""",(*target_ids,status,f'%"index_sha256": "{index_sha}"%')).fetchall()
            if len(rows) != len(target_ids):
                found={row['target_id'] for row in rows}
                missing=sorted(set(target_ids)-found)
                raise ValueError(f'Explicit targets missing or not in status {status}: {missing[:10]}')
        else:
            rows = source.execute("""SELECT target_id,legacy_id,statement,statement_norm_sha256,status
              FROM research_target t WHERE status=? AND (? IS NULL OR target_id>?)
              AND NOT EXISTS (SELECT 1 FROM reconciliation_disposition_event d
                WHERE d.target_id=t.target_id AND d.rowid=(SELECT max(d2.rowid)
                  FROM reconciliation_disposition_event d2 WHERE d2.target_id=t.target_id)
                  AND d.disposition!='reopened')
              ORDER BY target_id LIMIT ?""", (status,after_target_id,after_target_id,limit)).fetchall()
    finally:
        source.close()
    completed_ids=set(prior_manifest.get('completed_target_ids',[])) \
        if prior_manifest.get('request_fingerprint')==request_fingerprint else set()
    manifest={'request_fingerprint':request_fingerprint,'index_sha256':index_sha,
        'state':'running','started_at':prior_manifest.get('started_at',_now()),
        'updated_at':_now(),'status_filter':status,'after_target_id':after_target_id,
        'selected_target_ids':[row['target_id'] for row in rows],
        'completed_target_ids':sorted(completed_ids),'processed_count':0,'skipped_existing_count':0}
    def write_manifest() -> None:
        manifest['updated_at']=_now()
        manifest['completed_target_ids']=sorted(completed_ids)
        temp_manifest=manifest_path.with_suffix(manifest_path.suffix+'.'+uuid.uuid4().hex+'.tmp')
        temp_manifest.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        os.replace(temp_manifest,manifest_path)
    manifest_path.parent.mkdir(parents=True,exist_ok=True)
    write_manifest()
    output_rows=[]
    processed=skipped=with_candidates=abstained=0
    for row in rows:
        attempt_id='ra-'+_sha((row['target_id']+index_sha+'official-pdf-text-v1').encode())[:32]
        source=connect(path)
        try:
            exists=source.execute('SELECT 1 FROM research_attempt WHERE attempt_id=?',(attempt_id,)).fetchone()
        finally:
            source.close()
        if exists:
            skipped+=1
            completed_ids.add(row['target_id'])
            manifest['skipped_existing_count']=skipped
            write_manifest()
            continue
        result=search_official_source_index(index_path,row['statement'],limit=20)
        candidate_values=[candidate_as_dict(candidate) for candidate in result.candidates]
        result_row={'target_id':row['target_id'],'legacy_id':row['legacy_id'],
            'statement_norm_sha256':row['statement_norm_sha256'],'index_sha256':index_sha,
            'abstained':result.abstained,'abstention_reason':result.abstention_reason,
            'candidates':candidate_values}
        notes=json.dumps({'index_sha256':index_sha,'abstained':result.abstained,
                          'abstention_reason':result.abstention_reason,
                          'result_row':result_row},ensure_ascii=False)
        record_research(path,{
            'target_id':row['target_id'],'attempt_id':attempt_id,'query_text':row['statement'],
            'search_method':'official_local_index','provider':'private_official_pdf_index',
            'provider_version':'official-pdf-text-v1','outcome':'results' if candidate_values else 'no_results',
            'result_count':len(candidate_values),
            'response_sha256':_sha(json.dumps(candidate_values,sort_keys=True,ensure_ascii=False).encode()),
            'notes':notes,
            'sources':[{'url':item['source_url'],'publisher':'CEBRASPE (manifest claim)',
                'source_tier':'unknown','document_type':'official_index_candidate','locator':
                f"{item['source_locator']};document_sha256={item['sha256']};score={item['score']}",
                'exact_match':False,'rights_note':'Candidate only; capture and verify in the research ledger.'}
                for item in candidate_values],
        })
        processed+=1
        with_candidates+=bool(candidate_values)
        abstained+=result.abstained
        completed_ids.add(row['target_id'])
        manifest['processed_count']=processed
        write_manifest()
    # Ledger writes happen before artifact replacement. Rebuild all results for the
    # immutable index version so an interruption between these steps cannot lose rows.
    source=connect(path)
    try:
        prior=source.execute("""SELECT t.target_id,t.legacy_id,t.statement,t.statement_norm_sha256,
          a.notes FROM research_target t JOIN research_attempt a USING(target_id)
          WHERE a.search_method='official_local_index' AND a.provider='private_official_pdf_index'
          ORDER BY t.target_id,a.searched_at,a.attempt_id""").fetchall()
    finally:
        source.close()
    seen=set()
    for prior_row in prior:
        try:
            prior_notes=json.loads(prior_row['notes'] or '{}')
        except json.JSONDecodeError:
            continue
        if prior_notes.get('index_sha256') != index_sha:
            continue
        result_row=prior_notes.get('result_row')
        if not isinstance(result_row,dict):
            # Recover older ledger rows that did not persist candidate snapshots.
            result=search_official_source_index(index_path,prior_row['statement'],limit=20)
            result_row={'target_id':prior_row['target_id'],'legacy_id':prior_row['legacy_id'],
                'statement_norm_sha256':prior_row['statement_norm_sha256'],'index_sha256':index_sha,
                'abstained':result.abstained,'abstention_reason':result.abstention_reason,
                'candidates':[candidate_as_dict(candidate) for candidate in result.candidates]}
        if prior_row['target_id'] not in seen:
            output_rows.append(result_row)
            seen.add(prior_row['target_id'])
    output_rows.sort(key=lambda item:item['target_id'])
    output.parent.mkdir(parents=True,exist_ok=True)
    temporary=output.with_suffix(output.suffix+'.'+uuid.uuid4().hex+'.tmp')
    temporary.write_text(''.join(json.dumps(item,ensure_ascii=False)+'\n' for item in output_rows),encoding='utf-8')
    os.replace(temporary,output)
    manifest['state']='completed'
    manifest['processed_count']=processed
    manifest['skipped_existing_count']=skipped
    write_manifest()
    return {'selected':len(rows),'processed':processed,'skipped_existing':skipped,
            'with_candidates':with_candidates,'abstained':abstained,'written':len(output_rows)}


def export_batch(path: Path, output: Path, limit: int = 50, status: str = 'queued') -> int:
    """Export a resumable, one-target-per-row worklist; includes original data as claims."""
    _assert_private_path(output)
    _assert_private_path(path)
    if limit < 1 or limit > 500:
        raise ValueError('Batch limit must be between 1 and 500 targets.')
    conn = connect(path)
    try:
        rows = conn.execute("""SELECT target_id,legacy_id,source_locator,statement,legacy_key,legacy_year,
          raw_sha256,statement_norm_sha256 FROM research_target t WHERE status=?
          AND NOT EXISTS (SELECT 1 FROM reconciliation_disposition_event d
            WHERE d.target_id=t.target_id AND d.rowid=(SELECT max(d2.rowid)
              FROM reconciliation_disposition_event d2 WHERE d2.target_id=t.target_id)
              AND d.disposition!='reopened')
          ORDER BY target_id LIMIT ?""", (status, limit)).fetchall()
        output.parent.mkdir(parents=True, exist_ok=True)
        temp = output.with_suffix(output.suffix + f'.{uuid.uuid4().hex}.tmp')
        temp.write_text(''.join(json.dumps(dict(r), ensure_ascii=False)+'\n' for r in rows), encoding='utf-8')
        temp.replace(output)
        return len(rows)
    finally:
        conn.close()


def capture_official_document(path: Path, url: str, private_dir: Path, *,
                              transport: httpx.BaseTransport | None = None) -> dict[str, str]:
    """Fetch one CEBRASPE PDF over verified HTTPS; store outside Git and hash its bytes."""
    _assert_private_path(path)
    _assert_private_path(private_dir)
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname != 'cdn.cebraspe.org.br' or parsed.port:
        raise ValueError('Only HTTPS documents from cdn.cebraspe.org.br can be captured as official evidence.')
    client_args: dict[str, Any] = {'follow_redirects':False,'timeout':30.0}
    if transport is not None:
        client_args['transport'] = transport
    with httpx.Client(**client_args) as client:
        with client.stream('GET',url) as response:
            response.raise_for_status()
            media_type = response.headers.get('content-type','').split(';',1)[0].strip().lower()
            length = response.headers.get('content-length')
            if length and int(length) > 50*1024*1024:
                raise ValueError('Official evidence PDF exceeds the 50 MiB capture limit.')
            chunks=[]
            size=0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > 50*1024*1024:
                    raise ValueError('Official evidence PDF exceeds the 50 MiB capture limit.')
                chunks.append(chunk)
            content=b''.join(chunks)
    if media_type not in {'application/pdf','application/octet-stream'} or not content.startswith(b'%PDF-'):
        raise ValueError('Official evidence capture must be a PDF response with a PDF byte signature.')
    digest = _sha(content)
    private_dir.mkdir(parents=True,exist_ok=True)
    captured_path = private_dir / f'{digest}.pdf'
    if captured_path.exists() and _sha(captured_path.read_bytes()) != digest:
        raise ValueError('Existing content-addressed capture does not match its SHA-256 filename.')
    if not captured_path.exists():
        temp = private_dir / f'.{digest}.{uuid.uuid4().hex}.tmp'
        temp.write_bytes(content)
        os.replace(temp,captured_path)
    conn = connect(path)
    try:
        clean_url = urlunsplit((parsed.scheme,parsed.netloc,parsed.path,parsed.query,''))
        capture_id = 'cap-' + _sha((clean_url+digest).encode())[:32]
        with conn:
            conn.execute("""INSERT OR IGNORE INTO captured_document
              (capture_id,url,host,media_type,document_sha256,private_path,captured_at)
              VALUES(?,?,?,?,?,?,?)""", (capture_id,clean_url,parsed.hostname,media_type,digest,str(captured_path),_now()))
        return {'capture_id':capture_id,'url':clean_url,'sha256':digest,'private_path':str(captured_path)}
    finally:
        conn.close()


def record_research(path: Path, payload: dict[str, Any]) -> None:
    """Record one query attempt and optional evidence. Payload shape is validated here."""
    required = {'target_id','query_text','search_method','provider','outcome'}
    missing = required - payload.keys()
    if missing:
        raise ValueError(f'Missing required research fields: {sorted(missing)}')
    if payload['outcome'] not in {'results','no_results','blocked','error'}:
        raise ValueError('Invalid research outcome')
    if 'target_status' in payload:
        raise ValueError('Target status is derived from the recorded outcome; use complete_review for reviewed status.')
    _assert_private_path(path)
    conn = connect(path)
    try:
        if conn.execute('SELECT 1 FROM research_target WHERE target_id=?',(payload['target_id'],)).fetchone() is None:
            raise ValueError(f"Unknown target: {payload['target_id']}")
        terminal=_active_terminal_disposition(conn,payload['target_id'])
        if terminal:
            raise ValueError(f'Target has terminal disposition {terminal}; reopen it before new research.')
        at = payload.get('searched_at') or _now()
        attempt_id = payload.get('attempt_id') or 'ra-' + _sha(
            (payload['target_id']+at+payload['query_text']).encode())[:32]
        with conn:
            conn.execute("""INSERT INTO research_attempt
              (attempt_id,target_id,query_text,search_method,provider,provider_version,searched_at,
               result_count,outcome,response_sha256,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (
                attempt_id,payload['target_id'],payload['query_text'],payload['search_method'],
                payload['provider'],payload.get('provider_version'),at,payload.get('result_count'),
                payload['outcome'],payload.get('response_sha256'),payload.get('notes','')))
            for item in payload.get('sources',[]):
                capture_id = item.get('capture_id')
                capture = conn.execute('SELECT * FROM captured_document WHERE capture_id=?',(capture_id,)).fetchone() if capture_id else None
                if item.get('document_path') or item.get('document_sha256'):
                    raise ValueError('Use capture_official_document; source bytes and hashes cannot be supplied as claims.')
                if capture_id and (capture is None or capture['url'] != urlunsplit((urlparse(item['url']).scheme,
                    urlparse(item['url']).netloc,urlparse(item['url']).path,urlparse(item['url']).query,''))):
                    raise ValueError('Evidence URL does not match the captured document URL.')
                document_sha = capture['document_sha256'] if capture else None
                locator = item.get('locator','')
                existing = conn.execute("""SELECT * FROM evidence_source WHERE target_id=? AND url=?
                  AND locator=? AND document_sha256 IS ?""",
                  (payload['target_id'],item['url'],locator,document_sha)).fetchone()
                if existing:
                    if (existing['claimed_source_tier'] != item['source_tier'] or
                        existing['document_type'] != item['document_type'] or
                        existing['match_claim'] != int(bool(item.get('exact_match')))):
                        raise ValueError('Repeated evidence has conflicting source or match claims; record a distinct locator or resolve the claim first.')
                    eid = existing['evidence_id']
                else:
                    eid = item.get('evidence_id') or 'ev-' + _sha((attempt_id+item['url']+locator).encode())[:32]
                    conn.execute("""INSERT INTO evidence_source
                      (evidence_id,target_id,attempt_id,url,publisher,capture_id,claimed_source_tier,document_type,
                       document_sha256,document_path,locator,match_claim,rights_note,captured_at)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                        eid,payload['target_id'],attempt_id,item['url'],item.get('publisher'),capture_id,item['source_tier'],
                        item['document_type'],document_sha,capture['private_path'] if capture else None,locator,
                        int(bool(item.get('exact_match'))),item.get('rights_note',''),item.get('captured_at') or at))
                conn.execute('INSERT OR IGNORE INTO evidence_attempt_link VALUES(?,?)',(attempt_id,eid))
                for assertion in item.get('assertions',[]):
                    value_json=json.dumps(assertion['value'],ensure_ascii=False)
                    same_assertion=conn.execute("""SELECT assertion_id FROM reconstructed_field
                      WHERE target_id=? AND evidence_id=? AND field_name=? AND proposed_value=?""",
                      (payload['target_id'],eid,assertion['field_name'],value_json)).fetchone()
                    if not same_assertion:
                        aid = assertion.get('assertion_id') or 'as-' + _sha((eid+assertion['field_name']+str(assertion['value'])).encode())[:32]
                        conn.execute("""INSERT INTO reconstructed_field
                          (assertion_id,target_id,field_name,proposed_value,evidence_id,confidence,rationale,asserted_at)
                          VALUES(?,?,?,?,?,?,?,?)""", (aid,payload['target_id'],assertion['field_name'],
                          value_json,eid,float(assertion['confidence']),assertion['rationale'],at))
            old = conn.execute('SELECT status FROM research_target WHERE target_id=?',(payload['target_id'],)).fetchone()
            if old is None:
                raise ValueError(f"Unknown target: {payload['target_id']}")
            candidate_only=bool(payload.get('sources')) and all(
                item.get('document_type')=='official_index_candidate' and item.get('source_tier')=='unknown'
                and not item.get('exact_match') for item in payload['sources'])
            new = (('evidence_found' if old['status']=='evidence_found' else 'searched')
                   if candidate_only else 'evidence_found' if payload.get('sources') else
                  ('blocked' if payload['outcome']=='blocked' else 'no_source' if payload['outcome']=='no_results' else
                   'error_retry' if payload['outcome']=='error' else 'searched'))
            if new not in {'queued','searched','evidence_found','conflict','no_source','blocked','error_retry'}:
                raise ValueError('Invalid target status')
            allowed = {
                'queued': {'searched','evidence_found','conflict','no_source','blocked','error_retry'},
                'searched': {'searched','evidence_found','conflict','no_source','blocked','error_retry'},
                'evidence_found': {'searched','evidence_found','conflict','blocked','error_retry'},
                'conflict': {'searched','evidence_found','conflict','blocked','error_retry'},
                'no_source': {'searched','evidence_found','no_source','blocked','error_retry'},
                'blocked': {'searched','evidence_found','blocked','error_retry'},
                'error_retry': {'searched','evidence_found','blocked','error_retry'},
                'reviewed': set(),
            }
            if new not in allowed[old['status']]:
                raise ValueError(f'Invalid research status transition: {old["status"]} -> {new}')
            conn.execute('UPDATE research_target SET status=? WHERE target_id=?',(new,payload['target_id']))
            conn.execute("""INSERT INTO research_review_event
              (event_id,target_id,action,from_status,to_status,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'status_set',?,?,?,?,?,?)""", ('re-'+_sha((attempt_id+new).encode())[:32],
              payload['target_id'],old['status'],new,payload.get('actor','researcher'),payload.get('notes',''),
              json.dumps({'attempt_id':attempt_id},ensure_ascii=False),at))
    finally:
        conn.close()


def open_assertion_conflict(path: Path, target_id: str, field_name: str, assertion_ids: list[str],
                            *, actor: str, description: str) -> str:
    """Append a conflict between reconstructed claims for one target/field."""
    _assert_private_path(path)
    if len(set(assertion_ids)) < 2 or not actor.strip() or not description.strip():
        raise ValueError('A conflict needs at least two distinct assertions, an actor, and a description.')
    conn=connect(path)
    try:
        with conn:
            rows=conn.execute('SELECT assertion_id FROM reconstructed_field WHERE target_id=? AND field_name=?',
                              (target_id,field_name)).fetchall()
            known={r['assertion_id'] for r in rows}
            if not set(assertion_ids) <= known:
                raise ValueError('Conflict assertions must belong to the target and field.')
            old=conn.execute('SELECT status FROM research_target WHERE target_id=?',(target_id,)).fetchone()
            if old is None:
                raise ValueError(f'Unknown target: {target_id}')
            now=_now()
            conflict_id='cf-'+_sha((target_id+field_name+now).encode())[:32]
            conn.execute('INSERT INTO assertion_conflict VALUES(?,?,?,?,?,?)',(
                conflict_id,target_id,field_name,json.dumps(sorted(set(assertion_ids))),description,now))
            conn.execute('UPDATE research_target SET status=? WHERE target_id=?',('conflict',target_id))
            conn.execute("""INSERT INTO research_review_event
              (event_id,target_id,action,from_status,to_status,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'conflict_opened',?, 'conflict',?,?,?,?)""",(
                're-'+_sha((conflict_id+'open').encode())[:32],target_id,old['status'],actor,description,
                json.dumps({'conflict_id':conflict_id,'assertion_ids':sorted(set(assertion_ids))}),now))
            return conflict_id
    finally:
        conn.close()


def resolve_assertion_conflict(path: Path, conflict_id: str, selected_assertion_id: str, *,
                               actor: str, reason: str) -> None:
    """Append a human selection for one side of a recorded conflict."""
    _assert_private_path(path)
    if not actor.strip() or not reason.strip():
        raise ValueError('Conflict resolution requires an actor and rationale.')
    conn=connect(path)
    try:
        with conn:
            conflict=conn.execute('SELECT * FROM assertion_conflict WHERE conflict_id=?',(conflict_id,)).fetchone()
            if conflict is None:
                raise ValueError(f'Unknown conflict: {conflict_id}')
            if selected_assertion_id not in json.loads(conflict['assertion_ids_json']):
                raise ValueError('Selected assertion is not part of the conflict.')
            if conn.execute('SELECT 1 FROM assertion_conflict_resolution WHERE conflict_id=?',(conflict_id,)).fetchone():
                raise ValueError('Conflict already has an append-only resolution.')
            now=_now()
            conn.execute('INSERT INTO assertion_conflict_resolution VALUES(?,?,?,?,?,?)',(
                conflict_id,selected_assertion_id,actor,reason,
                json.dumps({'selected_assertion_id':selected_assertion_id}),now))
            remaining = conn.execute("""SELECT count(*) FROM assertion_conflict c
              LEFT JOIN assertion_conflict_resolution r USING(conflict_id)
              WHERE c.target_id=? AND r.conflict_id IS NULL""", (conflict['target_id'],)).fetchone()[0]
            target_status = conn.execute('SELECT status FROM research_target WHERE target_id=?',
                                         (conflict['target_id'],)).fetchone()['status']
            restored_status = target_status
            if target_status == 'conflict' and not remaining:
                source_count = conn.execute('SELECT count(*) FROM evidence_source WHERE target_id=?',
                                            (conflict['target_id'],)).fetchone()[0]
                last_attempt = conn.execute("""SELECT outcome FROM research_attempt WHERE target_id=?
                  ORDER BY searched_at DESC,attempt_id DESC LIMIT 1""", (conflict['target_id'],)).fetchone()
                if source_count:
                    restored_status = 'evidence_found'
                elif last_attempt is None:
                    restored_status = 'queued'
                else:
                    restored_status = {'results':'searched','no_results':'no_source',
                                       'blocked':'blocked','error':'error_retry'}[last_attempt['outcome']]
                conn.execute('UPDATE research_target SET status=? WHERE target_id=?',
                             (restored_status,conflict['target_id']))
            conn.execute("""INSERT INTO research_review_event
              (event_id,target_id,action,from_status,to_status,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'conflict_resolved','conflict',?,?,?,?,?)""",(
                're-'+_sha((conflict_id+'resolved'+now).encode())[:32],conflict['target_id'],restored_status,actor,reason,
                json.dumps({'conflict_id':conflict_id,'selected_assertion_id':selected_assertion_id}),now))
    finally:
        conn.close()


def _pdf_words(pdf_path: Path) -> list[list[tuple[float, float, str]]]:
    """Extract page words with coordinates; malformed or unreadable PDFs fail closed."""
    try:
        import fitz
        with fitz.open(pdf_path) as document:
            if document.is_encrypted or not document.page_count:
                raise ValueError('Captured PDF is encrypted or has no pages.')
            return [[(float(word[0]),float(word[1]),str(word[4]))
                     for word in page.get_text('words',sort=True) if len(word)>4] for page in document]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f'Could not extract text from captured PDF: {pdf_path.name}') from exc


def _pdf_text_pages(pdf_path: Path) -> list[str]:
    try:
        import fitz
        with fitz.open(pdf_path) as document:
            return [page.get_text('text') for page in document]
    except Exception as exc:
        raise ValueError(f'Could not extract reading-order text from captured PDF: {pdf_path.name}') from exc


def _pdf_normalize(value: Any) -> str:
    if value is None:
        return ''
    text=unicodedata.normalize('NFKD',str(value).casefold())
    text=''.join(char for char in text if not unicodedata.combining(char))
    return ' '.join(re.findall(r'[a-z0-9]+',text))


def _contains_token_sequence(expected: Any, text: str) -> bool:
    expected_tokens=_pdf_normalize(expected).split()
    actual_tokens=_pdf_normalize(text).split()
    if not expected_tokens or len(expected_tokens)>len(actual_tokens):
        return False
    width=len(expected_tokens)
    return any(actual_tokens[index:index+width]==expected_tokens
               for index in range(len(actual_tokens)-width+1))


def _identity_matches_header(identity_fields: dict[str,Any], header_text: str) -> bool:
    """Require occurrence identity fields to co-occur in the document header."""
    normalized_header=_pdf_normalize(header_text)
    for field,value in identity_fields.items():
        if field=='exam_id':
            if _pdf_normalize(value).replace(' ','') not in normalized_header.replace(' ',''):
                return False
        elif not _contains_token_sequence(value,header_text):
            return False
    return True


def _pdf_fuzzy_occurs(expected: Any, text: str, *, threshold: float = 0.84) -> bool:
    expected_tokens=_pdf_normalize(expected).split()
    actual_tokens=_pdf_normalize(text).split()
    if len(expected_tokens)<6 or not actual_tokens:
        return False
    anchors=[(i,token) for i,token in enumerate(expected_tokens[:12]) if len(token)>=6]
    starts=set()
    for offset,anchor in anchors:
        for pos,token in enumerate(actual_tokens):
            if token==anchor:
                starts.add(max(0,pos-offset))
    for start in starts:
        for shift in (-2,-1,0,1,2):
            left=max(0,start+shift)
            for extra in range(-3,4):
                right=min(len(actual_tokens),left+len(expected_tokens)+extra)
                if right<=left:
                    continue
                if SequenceMatcher(None,expected_tokens,actual_tokens[left:right],autojunk=False).ratio()>=threshold:
                    return True
    return False


def _pdf_claim_supported(field: str, value: Any, pages: list[list[tuple[float,float,str]]],
                         page_text: list[str] | None = None) -> bool:
    """Require an assertion to be observable in captured official document bytes."""
    page_text=page_text or [' '.join(word for _,_,word in page) for page in pages]
    all_text=' '.join(page_text)
    if field == 'answer_key':
        return False  # Answer keys require the form/item-aware table check below.
    if field == 'statement':
        return any(_pdf_fuzzy_occurs(value,page) for page in page_text)
    if field == 'context':
        return value is not None and any(_pdf_fuzzy_occurs(value,page,threshold=0.80) for page in page_text)
    if field == 'question_number':
        number=str(value)
        return any(re.search(rf'(?<!\d){re.escape(number)}(?!\d)',_pdf_normalize(text)) for text in page_text)
    if field in {'exam_year','exam_id','exam_form','cargo'}:
        header_text=' '.join(page_text[:min(3,len(page_text))])
        return _contains_token_sequence(value,header_text)
    if field == 'question_type':
        family=_question_type_family(value)
        normalized=_pdf_normalize(all_text)
        return bool(family and (('julgue os itens' in normalized)
                                if family=='true_false' else
                                ('assinale a opcao' in normalized or 'alternativa correta' in normalized)))
    if field == 'options':
        return False  # Options are verified only inside the item-specific span below.
    return False


def _pdf_question_number_statement_span(number: Any, statement: Any,
                                       page_text: list[str]) -> tuple[int,list[str],int,int] | None:
    marker=str(number)
    expected=_pdf_normalize(statement).split()
    for page_index,page in enumerate(page_text):
        tokens=_pdf_normalize(page).split()
        for pos in range(max(0,len(tokens)-len(expected)+1)):
            if tokens[pos:pos+len(expected)]!=expected:
                continue
            prefix=' '.join(tokens[max(0,pos-3):pos])
            if not re.search(rf'(?<!\d){re.escape(marker)}(?!\d)',prefix):
                continue
            stem_end=pos+len(expected)
            line_start=0
            next_item=len(tokens)
            for line in page.splitlines():
                line_tokens=_pdf_normalize(line).split()
                if re.match(r'^\s*\d{1,3}[.)]?\s+\S',line) and line_start>stem_end:
                    next_item=line_start
                    break
                line_start+=len(line_tokens)
            return page_index,tokens,stem_end,next_item
    return None


def _pdf_question_number_matches_statement(number: Any, statement: Any, page_text: list[str]) -> bool:
    return _pdf_question_number_statement_span(number,statement,page_text) is not None


def _pdf_question_number_statement_options_match(number: Any, statement: Any, options: Any,
                                                  page_text: list[str], question_type: Any = None) -> bool:
    """Require the item marker, stem, and format-appropriate choices in the item context."""
    pairs=_option_pairs(options)
    if not pairs or not _option_labels_valid([label for label,_ in pairs]):
        return False
    option_labels={label for label,_ in pairs}
    if _question_type_family(question_type) == 'true_false' and option_labels == {'C','E'}:
        span=_pdf_question_number_statement_span(number,statement,page_text)
        if span is None:
            return False
        index=span[0]
        surrounding=_pdf_normalize(page_text[index]+(' '+page_text[index-1] if index else ''))
        if 'julgue os itens' in surrounding or 'julgue o item' in surrounding:
            return True
        return False
    span=_pdf_question_number_statement_span(number,statement,page_text)
    if span is None:
        return False
    _,tokens,stem_end,next_item=span
    cursor=stem_end
    for label,text in pairs:
        option_tokens=_pdf_normalize(text).split()
        if not option_tokens:
            return False
        label_position=next((index for index in range(cursor,next_item) if tokens[index]==label.casefold()),None)
        if label_position is None:
            return False
        text_position=next((index for index in range(label_position+1,next_item-len(option_tokens)+1)
                            if tokens[index:index+len(option_tokens)]==option_tokens),None)
        if text_position is None:
            return False
        cursor=text_position+len(option_tokens)
    return True


def _cebraspe_answer_map(pages: list[list[tuple[float,float,str]]]) -> dict[str,str]:
    """Read CEBRASPE item/key table rows using their PDF coordinates."""
    result={}
    for page in pages:
        item_rows=[]
        key_rows=[]
        for _,y,word in page:
            token=word.strip().casefold()
            if token=='item':
                item_rows.append(y)
            elif token=='gabarito':
                key_rows.append(y)
        for item_y in item_rows:
            candidates=[key_y for key_y in key_rows if 3.0 <= key_y-item_y <= 12.0]
            if not candidates:
                continue
            key_y=min(candidates,key=lambda y:abs(y-item_y-7.0))
            item_tokens=sorted((x,word) for x,y,word in page if abs(y-item_y)<1.5 and word.strip().isdigit())
            key_tokens=sorted((x,word.strip().upper()) for x,y,word in page
                              if abs(y-key_y)<1.5 and word.strip().upper() in {'A','B','C','D','E','F','G','X','-','*'})
            if len(item_tokens)!=len(key_tokens) or not item_tokens:
                continue
            for (item_x,item),(key_x,key) in zip(item_tokens,key_tokens):
                if abs(item_x-key_x)<=4.0:
                    result[item]=('ANULADA' if key in {'X','-','*'} else key)
    return result


def complete_review(path: Path, target_id: str, *, required_fields: list[str], actor: str,
                    reason: str) -> None:
    """Close a reconstruction only after a human attests all required fields against hashed official docs.

    This is not canonical promotion. The reviewer must already have captured official
    booklet and definitive-key bytes, checked their hashes, and recorded field assertions.
    """
    _assert_private_path(path)
    if not actor.strip() or not reason.strip() or not required_fields:
        raise ValueError('Review requires actor, reason, and a non-empty required field list.')
    required_fields = sorted(set(required_fields) | MANDATORY_RECONSTRUCTION_FIELDS)
    conn = connect(path)
    try:
        with conn:
            target = conn.execute('SELECT status FROM research_target WHERE target_id=?',(target_id,)).fetchone()
            if target is None:
                raise ValueError(f'Unknown target: {target_id}')
            if target['status'] not in {'evidence_found','conflict'}:
                raise ValueError(f"Cannot complete review from status {target['status']}")
            previous_disposition=conn.execute("""SELECT disposition FROM reconciliation_disposition_event
              WHERE target_id=? ORDER BY occurred_at DESC,rowid DESC LIMIT 1""",
              (target_id,)).fetchone()
            if previous_disposition and previous_disposition['disposition'] != 'reopened':
                raise ValueError('A terminal disposition must be reopened before official review.')
            if conn.execute("""SELECT count(*) FROM assertion_conflict c LEFT JOIN assertion_conflict_resolution r
               USING(conflict_id) WHERE c.target_id=? AND r.conflict_id IS NULL""",(target_id,)).fetchone()[0]:
                raise ValueError('Open assertion conflicts must be resolved before review.')
            assertions = conn.execute("""SELECT rf.field_name,rf.proposed_value,rf.rationale,es.claimed_source_tier,es.document_type,
                rf.assertion_id,es.document_sha256,es.document_path,es.match_claim,es.url,es.capture_id,
                cd.capture_id AS verified_capture_id,cd.url AS captured_url,cd.host AS captured_host,
                cd.document_sha256 AS captured_sha256,cd.private_path AS captured_path
                FROM reconstructed_field rf JOIN evidence_source es USING(evidence_id)
                LEFT JOIN captured_document cd ON cd.capture_id=es.capture_id WHERE rf.target_id=?""",(target_id,)).fetchall()
            verified = []
            extracted_pages: dict[str,list[list[tuple[float,float,str]]]] = {}
            extracted_text: dict[str,list[str]] = {}
            for row in assertions:
                if row['claimed_source_tier'] != 'official_exam_board' or not row['verified_capture_id'] or row['match_claim'] != 1:
                    continue
                if row['captured_host'] != 'cdn.cebraspe.org.br' or row['captured_url'] != urlunsplit((urlparse(row['url']).scheme,
                    urlparse(row['url']).netloc,urlparse(row['url']).path,urlparse(row['url']).query,'')):
                    continue
                local_path = Path(row['captured_path'])
                if not local_path.is_file() or _sha(local_path.read_bytes()) != row['captured_sha256'] or row['document_sha256'] != row['captured_sha256']:
                    continue
                try:
                    if row['capture_id'] not in extracted_pages:
                        extracted_pages[row['capture_id']]=_pdf_words(local_path)
                        extracted_text[row['capture_id']]=_pdf_text_pages(local_path)
                except ValueError:
                    continue
                verified.append(row)
            rejected_ids=set()
            for row in conn.execute('SELECT assertion_ids_json,selected_assertion_id FROM assertion_conflict_resolution cr JOIN assertion_conflict c USING(conflict_id) WHERE c.target_id=?',(target_id,)):
                rejected_ids.update(set(json.loads(row['assertion_ids_json']))-{row['selected_assertion_id']})
            verified=[r for r in verified if r['assertion_id'] not in rejected_ids]
            supported: dict[str, set[str]] = {}
            accepted_assertions: dict[str,list[str]] = {}
            capture_values: dict[str,dict[str,set[str]]] = {}
            capture_assertions: dict[str,dict[str,list[str]]] = {}
            key_assertions = []
            for row in verified:
                if row['field_name'] == 'answer_key':
                    if canonical_document_type(row['document_type']) != 'official_definitive_key':
                        continue
                    key_assertions.append(row)
                    continue
                elif canonical_document_type(row['document_type']) != 'official_question_booklet':
                    continue
                try:
                    field_value=json.loads(row['proposed_value'])
                except (TypeError,json.JSONDecodeError):
                    continue
                if not _valid_reconstruction_value(row['field_name'],field_value):
                    continue
                pages=extracted_pages.get(row['capture_id'],[])
                if row['field_name'] == 'context' and field_value is None:
                    rationale = _pdf_normalize(row['rationale'])
                    explicit_none = ('sem contexto' in rationale or 'no shared context' in rationale
                                     or 'no context' in rationale or 'contexto inexistente' in rationale)
                    if not explicit_none:
                        continue
                elif not _pdf_claim_supported(row['field_name'],field_value,pages,
                                               extracted_text.get(row['capture_id'])):
                    continue
                capture_values.setdefault(row['capture_id'],{}).setdefault(row['field_name'],set()).add(row['proposed_value'])
                capture_assertions.setdefault(row['capture_id'],{}).setdefault(row['field_name'],[]).append(row['assertion_id'])

            required_booklet_fields = set(required_fields) - {'answer_key'}
            valid_booklets = []
            for capture_id, fields in capture_values.items():
                if any(len(fields.get(field,set())) != 1 for field in required_booklet_fields):
                    continue
                number_value = json.loads(next(iter(fields['question_number'])))
                statement_value = json.loads(next(iter(fields['statement'])))
                options_value = json.loads(next(iter(fields['options'])))
                question_type_value = json.loads(next(iter(fields['question_type'])))
                pages = extracted_text[capture_id]
                if not _pdf_question_number_statement_options_match(
                        number_value,statement_value,options_value,pages,question_type_value):
                    continue
                context_value = json.loads(next(iter(fields['context'])))
                if context_value is not None:
                    item_pages = [index for index,page in enumerate(pages)
                                  if _pdf_question_number_matches_statement(number_value,statement_value,[page])]
                    if not item_pages or not any(_pdf_fuzzy_occurs(context_value,pages[index],threshold=0.80)
                        or (index > 0 and _pdf_fuzzy_occurs(context_value,pages[index-1],threshold=0.80))
                        for index in item_pages):
                        continue
                valid_booklets.append(capture_id)

            # A single content hash may have multiple URLs, but different official
            # booklets must never be combined into one reconstructed occurrence.
            booklet_hashes = {next(r['captured_sha256'] for r in verified if r['capture_id']==capture_id)
                              for capture_id in valid_booklets}
            booklet_capture_id = None
            if len(booklet_hashes) == 1 and valid_booklets:
                booklet_capture_id = sorted(valid_booklets)[0]
                for field, values in capture_values[booklet_capture_id].items():
                    supported[field] = set(values)
                    accepted_assertions[field] = list(capture_assertions[booklet_capture_id][field])

            if booklet_capture_id is not None:
                booklet_fields = capture_values[booklet_capture_id]
                number_value = json.loads(next(iter(booklet_fields['question_number'])))
                identity_fields = {field: json.loads(next(iter(booklet_fields[field])))
                                   for field in ('exam_year','exam_id','exam_form','cargo')}
                for row in key_assertions:
                    key_header=' '.join(extracted_text[row['capture_id']][:3])
                    if not _identity_matches_header(identity_fields,key_header):
                        continue
                    try:
                        answer_value = json.loads(row['proposed_value'])
                    except (TypeError,json.JSONDecodeError):
                        continue
                    if not _valid_reconstruction_value('answer_key',answer_value):
                        continue
                    key_map = _cebraspe_answer_map(extracted_pages[row['capture_id']])
                    normalized_key = 'ANULADA' if str(answer_value).strip().upper() in {'ANULADA','ANULADO'} else str(answer_value).strip().upper()
                    if key_map.get(str(number_value)) != normalized_key:
                        continue
                    supported.setdefault('answer_key',set()).add(row['proposed_value'])
                    accepted_assertions.setdefault('answer_key',[]).append(row['assertion_id'])
            answer_values=supported.get('answer_key',set())
            qtype_values=supported.get('question_type',set())
            option_values=supported.get('options',set())
            if len(answer_values)==len(qtype_values)==len(option_values)==1:
                answer_value=json.loads(next(iter(answer_values)))
                qtype_value=json.loads(next(iter(qtype_values)))
                options_value=json.loads(next(iter(option_values)))
                if not _answer_matches_format(answer_value,qtype_value,options_value):
                    supported['answer_key'].clear()
            missing = sorted(field for field in set(required_fields)
                             if len(supported.get(field,set())) != 1)
            has_booklet = any(canonical_document_type(r['document_type'])=='official_question_booklet' for r in verified)
            has_key = any(canonical_document_type(r['document_type'])=='official_definitive_key' for r in verified)
            if missing or not has_booklet or not has_key:
                raise ValueError(f'Incomplete official evidence: missing_fields={missing}, booklet={has_booklet}, definitive_key={has_key}')
            now = _now()
            conn.execute('UPDATE research_target SET status=? WHERE target_id=?',('reviewed',target_id))
            conn.execute("""INSERT INTO research_review_event
              (event_id,target_id,action,from_status,to_status,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'assertion_accepted',?,'reviewed',?,?,?,?)""", (
                're-'+_sha((target_id+actor+now).encode())[:32],target_id,target['status'],actor,reason,
                json.dumps({'required_fields':sorted(set(required_fields)),
                            'accepted_assertions':{f:accepted_assertions[f] for f in sorted(set(required_fields))}},
                           ensure_ascii=False),now))
            conn.execute('''INSERT INTO reconciliation_disposition_event
              (disposition_event_id,target_id,disposition,actor,reason,evidence_json,occurred_at)
              VALUES(?,?,'officially_reconciled',?,?,?,?)''', (
                'de-'+_sha((target_id+actor+now+'officially_reconciled').encode())[:32],target_id,
                actor.strip(),reason.strip(),json.dumps({'accepted_assertions':
                    {f:accepted_assertions[f] for f in sorted(set(required_fields))},
                    'canonical_promotion':False},ensure_ascii=False),now))
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init', help='snapshot BQC occurrences from isolated Bronze')
    init.add_argument('--bronze', type=Path, required=True)
    init.add_argument('--db', type=Path, required=True)
    stat = sub.add_parser('summary')
    stat.add_argument('--db', type=Path, required=True)
    report = sub.add_parser('report', help='show quantitative conservation and disposition metrics')
    report.add_argument('--db', type=Path, required=True)
    index = sub.add_parser('index-official', help='build a private index from an official-PDF manifest')
    index.add_argument('--manifest', type=Path, required=True)
    index.add_argument('--index-db', type=Path, required=True)
    search_index = sub.add_parser('search-index', help='find candidate official PDF pages for a statement')
    search_index.add_argument('--index-db', type=Path, required=True)
    search_index.add_argument('--statement', required=True)
    search_index.add_argument('--limit', type=int, default=20)
    match_index = sub.add_parser('match-index', help='batch-match the private queue against the official PDF index')
    match_index.add_argument('--db', type=Path, required=True)
    match_index.add_argument('--index-db', type=Path, required=True)
    match_index.add_argument('--out', type=Path, required=True)
    match_index.add_argument('--limit', type=int, default=100)
    match_index.add_argument('--status', default='queued')
    match_index.add_argument('--after-target-id')
    match_index.add_argument('--target-ids', nargs='+')
    batch = sub.add_parser('export')
    batch.add_argument('--db', type=Path, required=True)
    batch.add_argument('--out', type=Path, required=True)
    batch.add_argument('--limit', type=int, default=50)
    batch.add_argument('--status', default='queued')
    rec = sub.add_parser('record')
    rec.add_argument('--db', type=Path, required=True)
    rec.add_argument('--input', type=Path, required=True, help='one research result JSON')
    capture = sub.add_parser('capture', help='download/hash one official CEBRASPE PDF into private evidence storage')
    capture.add_argument('--db', type=Path, required=True)
    capture.add_argument('--url', required=True)
    capture.add_argument('--private-dir', type=Path, required=True)
    review = sub.add_parser('review', help='record explicit completion review; does not promote')
    review.add_argument('--db', type=Path, required=True)
    review.add_argument('--target-id', required=True)
    review.add_argument('--required-fields', nargs='+', required=True)
    review.add_argument('--actor', required=True)
    review.add_argument('--reason', required=True)
    conflict_open = sub.add_parser('conflict-open')
    conflict_open.add_argument('--db', type=Path, required=True)
    conflict_open.add_argument('--target-id', required=True)
    conflict_open.add_argument('--field', required=True)
    conflict_open.add_argument('--assertion-ids', nargs='+', required=True)
    conflict_open.add_argument('--actor', required=True)
    conflict_open.add_argument('--description', required=True)
    conflict_resolve = sub.add_parser('conflict-resolve')
    conflict_resolve.add_argument('--db', type=Path, required=True)
    conflict_resolve.add_argument('--conflict-id', required=True)
    conflict_resolve.add_argument('--selected-assertion-id', required=True)
    conflict_resolve.add_argument('--actor', required=True)
    conflict_resolve.add_argument('--reason', required=True)
    disposition = sub.add_parser('disposition', help='record a non-acceptance terminal disposition')
    disposition.add_argument('--db', type=Path, required=True)
    disposition.add_argument('--target-id', required=True)
    disposition.add_argument('--category', choices=sorted(FINAL_DISPOSITIONS - {'officially_reconciled'}), required=True)
    disposition.add_argument('--actor', required=True)
    disposition.add_argument('--reason', required=True)
    reopen = sub.add_parser('reopen', help='reopen a terminal disposition for new research')
    reopen.add_argument('--db', type=Path, required=True)
    reopen.add_argument('--target-id', required=True)
    reopen.add_argument('--actor', required=True)
    reopen.add_argument('--reason', required=True)
    args = ap.parse_args()
    if args.command == 'init':
        result = initialize_from_bronze(args.bronze, args.db)
    elif args.command == 'summary':
        result = summary(args.db)
    elif args.command == 'report':
        result = reconciliation_report(args.db)
    elif args.command == 'index-official':
        from .official_source_index import build_official_source_index
        result = build_official_source_index(args.manifest,args.index_db)
    elif args.command == 'search-index':
        from .official_source_index import candidate_as_dict,search_official_source_index
        search = search_official_source_index(args.index_db,args.statement,limit=args.limit)
        result = {'abstained':search.abstained,'abstention_reason':search.abstention_reason,
                  'candidates':[candidate_as_dict(candidate) for candidate in search.candidates]}
    elif args.command == 'match-index':
        result = match_official_index_batch(args.db,args.index_db,args.out,limit=args.limit,
            status=args.status,after_target_id=args.after_target_id,target_ids=args.target_ids)
    elif args.command == 'export':
        result = {'exported': export_batch(args.db,args.out,args.limit,args.status), 'path':str(args.out)}
    elif args.command == 'record':
        record_research(args.db,json.loads(args.input.read_text(encoding='utf-8')))
        result = summary(args.db)
    elif args.command == 'capture':
        result = capture_official_document(args.db,args.url,args.private_dir)
    elif args.command == 'conflict-open':
        cid=open_assertion_conflict(args.db,args.target_id,args.field,args.assertion_ids,
                                    actor=args.actor,description=args.description)
        result={'conflict_id':cid,'summary':summary(args.db)}
    elif args.command == 'conflict-resolve':
        resolve_assertion_conflict(args.db,args.conflict_id,args.selected_assertion_id,
                                   actor=args.actor,reason=args.reason)
        result=summary(args.db)
    elif args.command == 'disposition':
        record_disposition(args.db,args.target_id,args.category,actor=args.actor,reason=args.reason)
        result=reconciliation_report(args.db)
    elif args.command == 'reopen':
        reopen_disposition(args.db,args.target_id,actor=args.actor,reason=args.reason)
        result=reconciliation_report(args.db)
    else:
        complete_review(args.db,args.target_id,required_fields=args.required_fields,actor=args.actor,reason=args.reason)
        result = summary(args.db)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
