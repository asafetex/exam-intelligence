"""Lossless, isolated Bronze intake for legacy BQC/QDP handoff data.

This command writes only to a brand-new SQLite file chosen by the operator. It
does not create canonical questions, answer keys, or promotions.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from .db import open_db


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path) -> bytes:
    return path.read_bytes()


def _safe_member(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return not p.is_absolute() and ".." not in p.parts and not re.match(r"^[A-Za-z]:", name)


def _artifact(conn: sqlite3.Connection, package: str, logical_path: str, data: bytes,
              media_type: str, source_id: str | None = None,
              manifest_status: str = 'hash_recorded') -> str:
    aid = f"art-{_sha((package + ':' + logical_path).encode())[:32]}"
    conn.execute(
        "INSERT INTO historical_artifact(artifact_id,source_package,logical_path,media_type,byte_size,sha256,manifest_status,read_status,source_id) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (aid, package, logical_path, media_type, len(data), _sha(data), manifest_status, 'read', source_id),
    )
    return aid


def _source_observation(conn: sqlite3.Connection, batch_id: str, logical_path: str,
                        data: bytes, media_type: str, now: str) -> str:
    digest = _sha(data)
    source_id = f"src-{digest[:32]}"
    conn.execute(
        "INSERT OR IGNORE INTO source_provider(name,provider_type,rights_notes) VALUES('Historical handoff','legacy_import','Unverified legacy material; retained for audit only')"
    )
    provider_id = conn.execute("SELECT provider_id FROM source_provider WHERE name='Historical handoff'").fetchone()[0]
    conn.execute(
        "INSERT OR IGNORE INTO source_asset(source_id,provider_id,source_type,uri,local_path,content_type,sha256,acquired_at,rights_status,redistribution_allowed,metadata_json) "
        "VALUES(?,?,?,?,?,?,?,?, 'unknown',0,?)",
        (source_id, provider_id, 'historical_handoff', logical_path, None, media_type, digest, now,
         _json({'retention':'isolated_bronze','homologated':False})),
    )
    conn.execute(
        "INSERT INTO source_observation(observation_id,batch_id,source_id,raw_sha256,raw_envelope,observed_at) VALUES(?,?,?,?,?,?)",
        (f"obs-{_sha((batch_id + ':' + digest).encode())[:32]}", batch_id, source_id, digest, sqlite3.Binary(data), now),
    )
    return source_id


def _batch(conn: sqlite3.Connection, batch_id: str, adapter: str, now: str, stats: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO import_batch(batch_id,adapter_name,adapter_version,started_at,finished_at,status,stats_json) VALUES(?,?,?,?,?,'historical_staged',?)",
        (batch_id, adapter, '1.0.0', now, now, _json(stats)),
    )


def _record(conn: sqlite3.Connection, batch_id: str, source_id: str, artifact_id: str,
            kind: str, external_id: str | None, locator: str, raw: dict[str, Any],
            alerts: list[Any] | None = None, gaps: list[Any] | None = None,
            conflicts: list[Any] | None = None, now: str = '') -> str:
    raw_text = _json(raw)
    digest = _sha(raw_text.encode('utf-8'))
    rid = f"hist-{_sha((batch_id + ':' + locator).encode())[:32]}"
    conn.execute(
        "INSERT INTO ingestion_record(record_id,batch_id,source_id,external_id,raw_locator,record_type,status,parser_confidence,raw_json,normalized_json,errors_json,created_at) "
        "VALUES(?,?,?,?,?,'historical_legacy_question','historical_staging',NULL,?,NULL,?,?)",
        (rid, batch_id, source_id, external_id, locator, raw_text,
         _json(['LEGACY_UNVERIFIED','RIGHTS_UNVERIFIED','IDENTITY_NOT_HOMOLOGATED','LEGACY_ANSWER_NOT_AUTHENTICATED','NOT_ELIGIBLE_FOR_PROMOTION']), now),
    )
    pid = f"proj-{rid[5:]}"
    conn.execute(
        "INSERT INTO historical_projection(projection_id,record_id,artifact_id,projection_kind,source_record_id,physical_locator,raw_record_sha256,alerts_json,gaps_json,conflict_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (pid, rid, artifact_id, kind, external_id, locator, digest,
         _json(alerts or []), _json(gaps or []), _json(conflicts or [])),
    )
    return pid


def _project_id(conn: sqlite3.Connection, kind: str, external_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT projection_id FROM historical_projection WHERE projection_kind=? AND source_record_id=? ORDER BY projection_id",
        (kind, external_id),
    ).fetchall()
    return [r[0] for r in rows]


def _candidate(conn: sqlite3.Connection, left: str, right: str, method: str,
               evidence: dict[str, Any], confidence: float = 1.0) -> None:
    if left == right:
        return
    ordered = tuple(sorted((left, right)))
    cid = f"cw-{_sha((':'.join((*ordered,method))).encode())[:32]}"
    conn.execute(
        "INSERT OR IGNORE INTO historical_crosswalk_candidate(candidate_id,left_projection_id,right_projection_id,match_method,confidence,evidence_json,status) VALUES(?,?,?,?,?,?,'candidate')",
        (cid, ordered[0], ordered[1], method, confidence, _json(evidence)),
    )


def _statement(raw_text: str, kind: str) -> str:
    try:
        raw=json.loads(raw_text)
    except (TypeError, json.JSONDecodeError):
        return ''
    if kind == 'bqc_rc2':
        value=(raw.get('record') or {}).get('enunciado')
    elif kind == 'qdp_rc4_legacy_jsonl':
        content=raw.get('content') or {}
        value=content.get('statement') or content.get('stem') or content.get('question')
    else:
        mapped=raw.get('mapped_fields') or {}
        value=mapped.get('Perguntas')
        if not value:
            cells=raw.get('raw_cells') or []
            value=cells[1] if len(cells)>1 else None
    return ' '.join(str(value or '').split()).casefold()


def mark_content_conflicts(conn: sqlite3.Connection) -> int:
    """Mark candidate identity links whose normalized question text differs."""
    conflicting_links=0
    cursor=conn.execute(
        """SELECT c.candidate_id,c.left_projection_id,c.right_projection_id,
                  l.projection_kind AS left_kind,lr.raw_json AS left_raw,
                  r.projection_kind AS right_kind,rr.raw_json AS right_raw,c.evidence_json
           FROM historical_crosswalk_candidate c
           JOIN historical_projection l ON l.projection_id=c.left_projection_id
           JOIN ingestion_record lr ON lr.record_id=l.record_id
           JOIN historical_projection r ON r.projection_id=c.right_projection_id
           JOIN ingestion_record rr ON rr.record_id=r.record_id"""
    )
    while rows:=cursor.fetchmany(128):
        for row in rows:
            left=_statement(row['left_raw'],row['left_kind'])
            right=_statement(row['right_raw'],row['right_kind'])
            if left and right and left != right:
                conflicting_links+=1
                evidence=json.loads(row['evidence_json'])
                evidence['content_conflict']={'left_sha256':_sha(left.encode()),'right_sha256':_sha(right.encode()),'comparison':'normalized_whitespace_casefold'}
                conn.execute("UPDATE historical_crosswalk_candidate SET status='ambiguous',evidence_json=? WHERE candidate_id=?",
                             (_json(evidence),row['candidate_id']))
                for projection_id,side_hash in ((row['left_projection_id'],_sha(left.encode())),(row['right_projection_id'],_sha(right.encode()))):
                    conflict={'code':'SOURCE_CONTENT_MISMATCH','candidate_id':row['candidate_id'],'statement_sha256':side_hash}
                    conn.execute("UPDATE historical_projection SET conflict_json=? WHERE projection_id=?",
                                 (_json([conflict]),projection_id))
    return conflicting_links


def _index_bundle(conn: sqlite3.Connection, package: str, root: Path,
                  manifest_name: str | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    files=sorted(p for p in root.rglob('*') if p.is_file())
    expected: dict[str,tuple[int,str]]={}
    if manifest_name:
        manifest_path=root/manifest_name
        if not manifest_path.is_file():
            raise FileNotFoundError(f'Manifest is missing: {manifest_path.name}')
        manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        expected={str(entry['path']):(int(entry['bytes']),str(entry['sha256']).lower())
                  for entry in manifest.get('files',[])}
    seen=set()
    for path in files:
        rel = path.relative_to(root).as_posix()
        data = _read(path)
        media = 'application/json' if path.suffix.lower() in {'.json','.jsonl'} else ('text/csv' if path.suffix.lower()=='.csv' else 'application/octet-stream')
        status='inventory_only'
        if rel in expected:
            size,digest=expected[rel]
            if size!=len(data) or digest!=_sha(data):
                raise ValueError(f'Manifest mismatch for {package}/{rel}')
            status='verified';seen.add(rel)
        elif manifest_name and rel==manifest_name:
            status='manifest'
        elif manifest_name:
            raise ValueError(f'Unlisted file in manifest bundle: {package}/{rel}')
        aid = _artifact(conn, package, rel, data, media, manifest_status=status)
        out[rel] = aid
    if expected and seen!=set(expected):
        raise ValueError(f'Manifest entries missing from {package} extraction.')
    return out


def repair_csv_physical_locators(conn: sqlite3.Connection, csv_root: Path) -> int:
    """Rewrite initial logical-row locators to exact physical start lines, in-place."""
    corrected=0
    for path in sorted(csv_root.glob('*.csv')):
        logical=f'bqc/dados/originais/{path.name}'
        row=conn.execute('SELECT source_id FROM source_asset WHERE uri=?',(logical,)).fetchone()
        if not row:
            continue
        source_id=row[0]
        batch=conn.execute('SELECT batch_id FROM ingestion_record WHERE source_id=? AND record_type=\'historical_legacy_question\' ORDER BY rowid LIMIT 1',(source_id,)).fetchone()
        if not batch:
            continue
        records=conn.execute('SELECT record_id,raw_locator,raw_json FROM ingestion_record WHERE batch_id=? AND record_type=\'historical_legacy_question\' ORDER BY rowid',(batch[0],)).fetchall()
        text=path.read_bytes().decode('utf-8-sig')
        reader=csv.reader(io.StringIO(text,newline=''))
        if path.name!='questoesPortuguesCespe.csv':
            next(reader,None)
        physical_start=reader.line_num+1
        new_lines=[]
        for _ in reader:
            new_lines.append(physical_start)
            physical_start=reader.line_num+1
        if len(records)!=len(new_lines):
            raise ValueError(f'CSV locator count mismatch for {path.name}: {len(records)} staged, {len(new_lines)} source rows')
        mapping={}
        for record_id,_,_ in records:
            conn.execute('UPDATE historical_projection SET physical_locator=? WHERE record_id=?',
                         (f'tmp:{record_id}',record_id))
        for (record_id,old_locator,raw_text),new_line in zip(records,new_lines):
            new_locator=f'{path.name}:line={new_line}'
            mapping[old_locator]=new_locator
            raw=json.loads(raw_text)
            raw['physical_line']=new_line
            updated_raw=_json(raw)
            digest=_sha(updated_raw.encode('utf-8'))
            conn.execute('UPDATE ingestion_record SET raw_locator=?,raw_json=? WHERE record_id=?',
                         (new_locator,updated_raw,record_id))
            conn.execute('UPDATE historical_projection SET physical_locator=?,raw_record_sha256=? WHERE record_id=?',
                         (new_locator,digest,record_id))
            corrected+=1
        for c in conn.execute(
            """SELECT c.candidate_id,c.evidence_json,p.physical_locator FROM historical_crosswalk_candidate c
               JOIN historical_projection l ON l.projection_id=c.left_projection_id
               JOIN historical_projection r ON r.projection_id=c.right_projection_id
               JOIN historical_projection p ON p.projection_id=CASE WHEN l.projection_kind='source_csv' THEN l.projection_id ELSE r.projection_id END
               WHERE c.match_method='bqc_file_and_record_ordinal' AND p.artifact_id IN
                   (SELECT artifact_id FROM historical_artifact WHERE source_package='BQC_RC2_EXTRACTED' AND logical_path=?)""",
            ('dados/originais/'+path.name,)
        ).fetchall():
            evidence=json.loads(c['evidence_json'])
            evidence['csv_physical_line']=int(c['physical_locator'].rsplit('=',1)[1])
            conn.execute('UPDATE historical_crosswalk_candidate SET evidence_json=? WHERE candidate_id=?',(_json(evidence),c['candidate_id']))
    return corrected


def ingest(*, bqc_root: Path, rc4_root: Path, rc4_jsonl_gz: Path, rc3_zip: Path,
           inner_root: Path, db_path: Path, report_path: Path, extract_rc3_to: Path) -> dict[str, Any]:
    if db_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing staging database: {db_path}")
    bqc_db = bqc_root / 'dados' / 'snapshots' / 'banco_candidato_rc2.sqlite'
    csv_root = bqc_root / 'dados' / 'originais'
    if not bqc_db.is_file() or not rc4_jsonl_gz.is_file() or not rc3_zip.is_file():
        raise FileNotFoundError('Required handoff source is missing (BQC RC2, RC4 JSONL, or RC3 archive).')

    # Verify and extract the previously omitted RC3 bundle into a private path.
    if extract_rc3_to.exists() and any(extract_rc3_to.iterdir()):
        raise FileExistsError(f'Refusing to mix RC3 extraction into a non-empty directory: {extract_rc3_to}')
    extract_rc3_to.mkdir(parents=True, exist_ok=True)
    rc3_artifacts: list[tuple[str, bytes]] = []
    rc3_manifest_root=''
    with zipfile.ZipFile(rc3_zip) as zf:
        bad = zf.testzip()
        if bad:
            raise ValueError(f'RC3 archive CRC failure: {bad}')
        for info in zf.infolist():
            if info.is_dir():
                continue
            if not _safe_member(info.filename):
                raise ValueError(f'Unsafe RC3 archive path: {info.filename}')
            content = zf.read(info)
            rc3_artifacts.append((info.filename, content))
            if PurePosixPath(info.filename).name == 'MANIFESTO.json':
                rc3_manifest_root=str(PurePosixPath(info.filename).parent)
            target = extract_rc3_to.joinpath(*PurePosixPath(info.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

    # Read each delivered bundle file, not only the files needed for projection.
    conn = open_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    bqc_art = _index_bundle(conn, 'BQC_RC2_EXTRACTED', bqc_root, 'MANIFESTO.json')
    rc4_art = _index_bundle(conn, 'QDP_RC4_EXTRACTED', rc4_root, 'MANIFESTO_RC4.json')
    rc3_map: dict[str, str] = {}
    rc3_manifest=None
    for rel,data in rc3_artifacts:
        if PurePosixPath(rel).name=='MANIFESTO.json':
            rc3_manifest=json.loads(data.decode('utf-8'))
            break
    if rc3_manifest is None:
        raise ValueError('RC3 manifest is missing from the archive.')
    rc3_expected={str(entry['path']):(int(entry['bytes']),str(entry['sha256']).lower())
                  for entry in rc3_manifest.get('files',[])}
    rc3_seen=set()
    for rel, data in rc3_artifacts:
        manifest_rel=PurePosixPath(rel).relative_to(rc3_manifest_root).as_posix() if rc3_manifest_root else rel
        status='manifest' if PurePosixPath(rel).name=='MANIFESTO.json' else 'inventory_only'
        if manifest_rel in rc3_expected:
            size,digest=rc3_expected[manifest_rel]
            if size!=len(data) or digest!=_sha(data):
                raise ValueError(f'RC3 manifest mismatch for {rel}')
            status='verified';rc3_seen.add(manifest_rel)
        rc3_map[rel] = _artifact(conn, 'QDP_RC3_ARCHIVE', rel, data,
                                 'application/octet-stream',manifest_status=status)
    if rc3_seen!=set(rc3_expected):
        raise ValueError('RC3 manifest entries do not match the extracted archive members.')
    # Record every loose file supplied in the extracted handoff, including contracts and tools.
    inner_map = _index_bundle(conn, 'HANDOFF_INNER', inner_root)

    source_bytes: dict[str, bytes] = {'bqc/dados/snapshots/banco_candidato_rc2.sqlite': _read(bqc_db)}
    csv_paths = sorted(csv_root.glob('*.csv'))
    if len(csv_paths) != 5:
        raise ValueError(f'Expected five original CSV files; found {len(csv_paths)}')
    for p in csv_paths:
        source_bytes[f'bqc/dados/originais/{p.name}'] = _read(p)
    source_bytes['qdp/artefatos/QDP_RC4_LEGADO_STAGING.jsonl.gz'] = _read(rc4_jsonl_gz)

    # Each data source is its own immutable Bronze observation and batch.
    batch_for: dict[str, tuple[str, str, str]] = {}
    for logical, data in source_bytes.items():
        digest = _sha(data)
        bid = f"hist-batch-{_sha((logical + ':' + digest).encode())[:24]}"
        _batch(conn, bid, 'historical_handoff_reconcile', now, {'source': logical, 'status':'not_homologated'})
        media = 'application/x-sqlite3' if logical.endswith('.sqlite') else ('application/gzip' if logical.endswith('.gz') else 'text/csv')
        sid = _source_observation(conn, bid, logical, data, media, now)
        artifact_id = (bqc_art.get('dados/snapshots/banco_candidato_rc2.sqlite') if logical.endswith('.sqlite')
                      else bqc_art.get('dados/originais/'+Path(logical).name) if logical.endswith('.csv')
                      else next(iter(rc4_art.values()), None))
        if artifact_id is None:
            artifact_id = _artifact(conn, 'HANDOFF_DATA', logical, data, media, sid)
        else:
            conn.execute('UPDATE historical_artifact SET source_id=? WHERE artifact_id=?', (sid, artifact_id))
        batch_for[logical] = (bid, sid, artifact_id)

    # Extract every BQC row and all dependent table rows into an inspectable projection;
    # the source SQLite bytes above remain the lossless ground truth for unrelated tables.
    ro = sqlite3.connect(f'file:{bqc_db.resolve().as_posix()}?mode=ro', uri=True)
    ro.row_factory = sqlite3.Row
    table_names = [r[0] for r in ro.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    qs = ro.execute('SELECT * FROM questoes ORDER BY questao_id').fetchall()
    bqc_alternatives=ro.execute('SELECT count(*) FROM alternativas').fetchone()[0]
    question_columns={r[1] for r in ro.execute('PRAGMA table_info(questoes)')}
    bqc_question_status={str(r[0]):int(r[1]) for r in ro.execute('SELECT status_validacao,count(*) FROM questoes GROUP BY status_validacao')} if 'status_validacao' in question_columns else {}
    key_columns={r[1] for r in ro.execute('PRAGMA table_info(bqc_gabaritos)')}
    bqc_key_authorities={str(r[0]):int(r[1]) for r in ro.execute('SELECT autoridade,count(*) FROM bqc_gabaritos GROUP BY autoridade')} if 'autoridade' in key_columns else {}
    related_by_table: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for table in table_names:
        if table == 'questoes':
            continue
        cols = [x[1] for x in ro.execute(f'PRAGMA table_info("{table}")')]
        fkcol = 'questao_id' if 'questao_id' in cols else ('question_id' if 'question_id' in cols else None)
        if not fkcol:
            continue
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in ro.execute(f'SELECT * FROM "{table}" WHERE "{fkcol}" IS NOT NULL'):
            item = dict(row)
            grouped.setdefault(str(item[fkcol]), []).append(item)
        related_by_table[table] = grouped
    qids_by_file_line: dict[tuple[str, int], str] = {}
    bqc_project_by_id: dict[str, str] = {}
    bqc_conflicts = 0
    bqc_batch, bqc_sid, bqc_aid = batch_for['bqc/dados/snapshots/banco_candidato_rc2.sqlite']
    for q in qs:
        qd = dict(q)
        qid = str(qd['questao_id'])
        related = {table: grouped.get(qid, []) for table, grouped in related_by_table.items()}
        raw = {'record': qd, 'related_tables': related, 'source_sqlite_sha256': _sha(source_bytes['bqc/dados/snapshots/banco_candidato_rc2.sqlite'])}
        locator = 'questoes.questao_id='+qid
        pid = _record(conn,bqc_batch,bqc_sid,bqc_aid,'bqc_rc2',qid,locator,raw,
                      alerts=qd.get('alertas','').split('|') if qd.get('alertas') else [],
                      gaps=[x for x in related.get('validacao',[])], conflicts=[], now=now)
        bqc_project_by_id[qid] = pid
        if qd.get('arquivo_origem') and qd.get('registro_origem') is not None:
            qids_by_file_line[(str(qd['arquivo_origem']),int(qd['registro_origem']))] = qid
    ro.close()

    # CSVs are independent physical projections; preserve every data row, its exact locator,
    # and whether a no-header file's first row was previously mistaken for column names.
    csv_rows = 0
    csv_by_file_line: dict[tuple[str,int],str] = {}
    for p in csv_paths:
        logical=f'bqc/dados/originais/{p.name}'
        bid,sid,aid=batch_for[logical]
        raw_bytes=source_bytes[logical]
        text=raw_bytes.decode('utf-8-sig')
        reader=csv.reader(io.StringIO(text, newline=''))
        has_header=p.name != 'questoesPortuguesCespe.csv'
        header=next(reader,None) if has_header else None
        physical_line=reader.line_num+1
        record_no=0
        for row in reader:
            record_no+=1
            cells=dict(zip(header,row)) if header and len(header)==len(row) else {'raw_cells':row}
            external=row[0] if p.name=='questoesPortuguesCespe.csv' and row else None
            loc=f'{p.name}:line={physical_line}'
            pid=_record(conn,bid,sid,aid,'source_csv',external,loc,
                        {'raw_cells':row,'mapped_fields':cells,'physical_line':physical_line,'header_row':header,
                         'headerless_file':not has_header,'source_file_sha256':_sha(raw_bytes)},now=now)
            csv_rows+=1
            csv_by_file_line[(p.name,physical_line)]=pid
            # BQC registro_origem is a data-record ordinal, independent from physical line.
            qid=qids_by_file_line.get((p.name,record_no))
            if qid:
                _candidate(conn,pid,bqc_project_by_id[qid],'bqc_file_and_record_ordinal',
                           {'csv_file':p.name,'csv_physical_line':physical_line,'bqc_record_ordinal':record_no,'question_id':qid})
            physical_line=reader.line_num+1

    # RC4 JSONL carries the complete canonical candidate envelope, gaps and legacy answers.
    rc4_logical='qdp/artefatos/QDP_RC4_LEGADO_STAGING.jsonl.gz'
    rc4_bid,rc4_sid,rc4_aid=batch_for[rc4_logical]
    rc4_data=source_bytes[rc4_logical]
    rc4_rows=0
    rc4_by_legacy: dict[str,list[str]]={}
    rc4_alternatives=0
    rc4_field_nonnull={key:0 for key in ('comments','statistics','taxonomy','teacher')}
    rc4aid=_artifact(conn,'QDP_RC4_LEGACY_JSONL',rc4_logical,rc4_data,'application/gzip',rc4_sid)
    for line_no,line in enumerate(gzip.decompress(rc4_data).splitlines(),1):
        if not line.strip():
            continue
        obj=json.loads(line)
        legacy=str(obj.get('legacy_id') or '')
        rc4_alternatives+=len((obj.get('content') or {}).get('options') or [])
        for field in rc4_field_nonnull:
            rc4_field_nonnull[field]+=int(obj.get(field) is not None)
        gaps=list(obj.get('gaps') or [])
        alerts=[]
        for key in ('validity','source_quality','disposition'):
            if obj.get(key) not in (None,{},[], ''):
                alerts.append({key:obj[key]})
        loc=f'QDP_RC4_LEGADO_STAGING.jsonl.gz:line={line_no}'
        # Associate to extracted 102-file RC4 bundle by handoff manifest namespace, not by arbitrary first file.
        pid=_record(conn,rc4_bid,rc4_sid,rc4aid,'qdp_rc4_legacy_jsonl',legacy,loc,obj,
                    alerts=alerts,gaps=gaps,now=now)
        rc4_by_legacy.setdefault(legacy,[]).append(pid)
        rc4_rows+=1
        for bpid in _project_id(conn,'bqc_rc2',legacy):
            _candidate(conn,pid,bpid,'exact_legacy_id_equals_bqc_question_id',
                       {'legacy_id':legacy,'source':'handoff projection identifier'},1.0)

    repair_csv_physical_locators(conn,csv_root)

    # Candidate identity is not enough to merge records. Mark content disagreements
    # explicitly for review while leaving all projections unpromoted.
    conflicting_links=mark_content_conflicts(conn)

    # The RC3 zip's extracted member hashes and handoff files are evidence, not data to promote.
    conn.commit()
    integrity=conn.execute('PRAGMA integrity_check').fetchone()[0]
    fk_count=len(conn.execute('PRAGMA foreign_key_check').fetchall())
    counts={
        'bqc_questions':len(qs),'csv_data_rows':csv_rows,'rc4_jsonl_questions':rc4_rows,
        'source_alternatives':{'bqc_rc2':bqc_alternatives,'qdp_rc4_jsonl':rc4_alternatives},
        'bqc_tables':len(table_names),'bqc_validation_status_counts':bqc_question_status,
        'bqc_answer_authority_counts':bqc_key_authorities,'rc4_nonnull_optional_fields':rc4_field_nonnull,
        'distinct_rc4_legacy_ids':len(rc4_by_legacy),
        'input_question_representations':len(qs)+csv_rows+rc4_rows,
        'preserved_projections':conn.execute('SELECT count(*) FROM historical_projection').fetchone()[0],
        'processed_projections':conn.execute("SELECT count(*) FROM ingestion_record WHERE status='historical_staging'").fetchone()[0],
        'quarantined_processing_records':conn.execute("SELECT count(*) FROM ingestion_record WHERE status='quarantined'").fetchone()[0],
        'quarantined_for_rights_identity_and_human_review':conn.execute("SELECT count(*) FROM ingestion_record WHERE errors_json LIKE '%NOT_ELIGIBLE_FOR_PROMOTION%'").fetchone()[0],
        'candidate_crosswalks':conn.execute('SELECT count(*) FROM historical_crosswalk_candidate').fetchone()[0],
        'conflicting_candidate_links':conflicting_links,
        'duplicate_identifier_groups':conn.execute("SELECT count(*) FROM (SELECT projection_kind,source_record_id FROM historical_projection WHERE source_record_id IS NOT NULL GROUP BY projection_kind,source_record_id HAVING count(*)>1)").fetchone()[0],
        'records_with_conflict_flags':conn.execute("SELECT count(*) FROM historical_projection WHERE conflict_json!='[]'").fetchone()[0],
        'eligible_records':conn.execute("SELECT count(*) FROM historical_projection WHERE eligibility!='ineligible'").fetchone()[0],
        'homologated_records':conn.execute("SELECT count(*) FROM historical_projection WHERE homologation_status!='unverified'").fetchone()[0],
        'unprocessed_records':0,
        'unprocessed_reasons':[],
        'artifacts_read_and_hashed':conn.execute("SELECT count(*) FROM historical_artifact WHERE read_status='read'").fetchone()[0],
        'artifact_manifest_rows':conn.execute('SELECT count(*) FROM historical_artifact').fetchone()[0],
        'source_observations':conn.execute('SELECT count(*) FROM source_observation').fetchone()[0],
        'source_observation_bytes':conn.execute('SELECT coalesce(sum(length(raw_envelope)),0) FROM source_observation').fetchone()[0],
        'integrity_check':integrity,'foreign_key_violations':fk_count,
        'canonical_questions_created':conn.execute('SELECT count(*) FROM question').fetchone()[0],
        'official_answer_keys_created':conn.execute('SELECT count(*) FROM answer_key').fetchone()[0],
    }
    ids=conn.execute('SELECT count(distinct source_record_id) FROM historical_projection WHERE projection_kind in (\'bqc_rc2\',\'qdp_rc4_legacy_jsonl\')').fetchone()[0]
    counts['distinct_bqc_rc4_ids']=ids
    report={'run_id':'historical-handoff-staging-'+_sha((str(db_path)+str(len(qs))+str(rc4_rows)).encode())[:16],
            'database_path':'private isolated staging database; not included in repository',
            'source_packages':{'bqc_rc2':str(bqc_db.name),'rc4_jsonl':'QDP_RC4_LEGADO_STAGING.jsonl.gz','rc3_archive':rc3_zip.name},
            'records':counts,
            'policy':{'promotion':'disabled','legacy_answer_keys':'retained as unauthenticated claims','identity':'crosswalks are candidates only','source_rights':'unknown'},
            'limitations':['No official source authentication is inferred from a handoff manifest.','Artifact inventory includes package code and contracts; those are not question records.','RC3 was extracted and SHA-256 inventoried; its code/document artifacts are not ingested as questions.']}
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    conn.close()
    return report


def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bqc-root',type=Path,required=True,help='Extracted BQC folder containing dados/')
    ap.add_argument('--rc4-root',type=Path,required=True,help='Extracted QDP_RC4 code/contract folder')
    ap.add_argument('--rc4-jsonl-gz',type=Path,required=True)
    ap.add_argument('--rc3-zip',type=Path,required=True)
    ap.add_argument('--inner-root',type=Path,required=True,help='Extracted inner handoff folder for supplemental artifact inventory')
    ap.add_argument('--db',type=Path,required=True,help='New scratch database outside this repository and original databases')
    ap.add_argument('--report',type=Path,required=True,help='Sanitized JSON report outside repository')
    ap.add_argument('--extract-rc3-to',type=Path,required=True,help='Private temporary directory for the RC3 extraction')
    args=ap.parse_args()
    root=Path(__file__).resolve().parents[2]
    for target in (args.db.resolve(),args.report.resolve(),args.extract_rc3_to.resolve()):
        if target == root or root in target.parents:
            raise SystemExit('Refusing to place private import outputs inside the source repository.')
    result=ingest(bqc_root=args.bqc_root,rc4_root=args.rc4_root,rc4_jsonl_gz=args.rc4_jsonl_gz,
                  rc3_zip=args.rc3_zip,inner_root=args.inner_root,db_path=args.db,
                  report_path=args.report,extract_rc3_to=args.extract_rc3_to)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
