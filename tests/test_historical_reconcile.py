import gzip
import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

from exam_intelligence.historical_reconcile import ingest


def _csv(path: Path, header: bool, rows: list[list[str]]) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        if header:
            w.writerow(['Perguntas', 'Alternativas', 'Resposta', 'Ano'])
        w.writerows(rows)


def _manifest(root: Path, name: str) -> None:
    files=[]
    for path in sorted(p for p in root.rglob('*') if p.is_file() and p.name != name):
        data=path.read_bytes()
        files.append({'path':path.relative_to(root).as_posix(),'bytes':len(data),
                      'sha256':hashlib.sha256(data).hexdigest()})
    (root/name).write_text(json.dumps({'files':files}),encoding='utf-8')


def test_historical_import_is_lossless_staged_and_never_promotes(tmp_path: Path):
    bqc = tmp_path / 'bqc'
    (bqc / 'dados/snapshots').mkdir(parents=True)
    _csv(bqc / 'dados/originais/questoesAdministrativoCespe.csv', True,
         [['preceding row', 'a) option A | b) option B', 'a', '2018'],
          ['different\nstatement', 'a) option A | b) option B', 'a', '2018']])
    _csv(bqc / 'dados/originais/questoesConstitucionalCespe.csv', True, [])
    _csv(bqc / 'dados/originais/questoesPenalCespe.csv', True, [])
    _csv(bqc / 'dados/originais/questoesPortuguesCespe.csv', False,
         [['Q-legacy', 'statement', 'a) option A | b) option B', 'a', '2018']])
    _csv(bqc / 'dados/originais/questoesProcessualPenalCespe.csv', True, [])
    source_db = bqc / 'dados/snapshots/banco_candidato_rc2.sqlite'
    original = sqlite3.connect(source_db)
    original.executescript('''
        CREATE TABLE questoes(questao_id TEXT PRIMARY KEY,id_origem TEXT,arquivo_origem TEXT,registro_origem INTEGER,enunciado TEXT,gabarito TEXT,alertas TEXT);
        CREATE TABLE alternativas(questao_id TEXT,codigo TEXT, texto TEXT);
        CREATE TABLE bqc_gabaritos(questao_id TEXT,autoridade TEXT,resposta TEXT);
        CREATE TABLE validacao(questao_id TEXT,codigo TEXT,severidade TEXT,descricao TEXT);
        INSERT INTO questoes VALUES('Q-1',NULL,'questoesAdministrativoCespe.csv',2,'statement','a','legacy alert');
        INSERT INTO alternativas VALUES('Q-1','A','option A');
        INSERT INTO alternativas VALUES('Q-1','B','option B');
        INSERT INTO bqc_gabaritos VALUES('Q-1','LEGADO_NAO_AUTENTICADO','a');
        INSERT INTO validacao VALUES('Q-1','REVISAR','ALERTA','Contexto não verificado');
    ''')
    original.commit()
    original.close()
    _manifest(bqc, 'MANIFESTO.json')

    rc4 = tmp_path / 'rc4'
    rc4.mkdir()
    (rc4 / 'MANIFESTO_RC4.json').write_text('{"version":"test"}', encoding='utf-8')
    (rc4 / 'README.md').write_text('rc4 bundle',encoding='utf-8')
    _manifest(rc4, 'MANIFESTO_RC4.json')
    obj = {'legacy_id':'Q-1','content':{'statement':'statement','options':['option A','option B']},
           'answers':[{'authority':'LEGADO_NAO_AUTENTICADO','response':'A','document_verified':False}],
           'gaps':['RIGHTS_UNVERIFIED','CONTEXT_NOT_VERIFIED'],'disposition':'STAGING_ONLY'}
    gz = tmp_path / 'legacy.jsonl.gz'
    gz.write_bytes(gzip.compress((json.dumps(obj)+'\n').encode()))
    rc3 = tmp_path / 'rc3.zip'
    with zipfile.ZipFile(rc3, 'w') as zf:
        contract=b'contract'
        zf.writestr('docs/contract.md', contract)
        zf.writestr('MANIFESTO.json', json.dumps({'files':[{'path':'docs/contract.md','bytes':len(contract),'sha256':hashlib.sha256(contract).hexdigest()}]}))
    inner = tmp_path / 'inner'
    inner.mkdir()
    (inner / 'README.md').write_text('handoff', encoding='utf-8')

    report = ingest(bqc_root=bqc, rc4_root=rc4, rc4_jsonl_gz=gz, rc3_zip=rc3,
                    inner_root=inner, db_path=tmp_path/'staging.sqlite',
                    report_path=tmp_path/'report.json', extract_rc3_to=tmp_path/'rc3-extracted')

    assert report['records']['bqc_questions'] == 1
    assert report['records']['csv_data_rows'] == 3
    assert report['records']['rc4_jsonl_questions'] == 1
    assert report['records']['input_question_representations'] == 5
    assert report['records']['preserved_projections'] == 5
    assert report['records']['candidate_crosswalks'] == 2
    assert report['records']['conflicting_candidate_links'] == 1
    assert report['records']['records_with_conflict_flags'] == 2
    assert report['records']['eligible_records'] == 0
    assert report['records']['homologated_records'] == 0
    assert report['records']['canonical_questions_created'] == 0
    assert report['records']['official_answer_keys_created'] == 0
    conn = sqlite3.connect(tmp_path/'staging.sqlite')
    raw = conn.execute("SELECT raw_json FROM ingestion_record WHERE record_type='historical_legacy_question' AND external_id='Q-1'").fetchall()
    assert any('LEGADO_NAO_AUTENTICADO' in row[0] for row in raw)
    assert any('CONTEXT_NOT_VERIFIED' in row[0] for row in raw)
    assert conn.execute('SELECT count(*) FROM source_observation').fetchone()[0] == 7
    quarantine_reasons = conn.execute("SELECT errors_json FROM ingestion_record WHERE record_type='historical_legacy_question' LIMIT 1").fetchone()[0]
    assert all(reason in quarantine_reasons for reason in ('RIGHTS_UNVERIFIED','IDENTITY_NOT_HOMOLOGATED','LEGACY_ANSWER_NOT_AUTHENTICATED','NOT_ELIGIBLE_FOR_PROMOTION'))
    assert conn.execute("SELECT count(*) FROM historical_projection WHERE projection_kind='source_csv' AND physical_locator='questoesAdministrativoCespe.csv:line=3'").fetchone()[0] == 1
    conn.close()


def test_rc3_archive_rejects_unsafe_path(tmp_path: Path):
    bqc = tmp_path / 'bqc'
    (bqc / 'dados/snapshots').mkdir(parents=True)
    for name in ('questoesAdministrativoCespe.csv','questoesConstitucionalCespe.csv','questoesPenalCespe.csv',
                 'questoesPortuguesCespe.csv','questoesProcessualPenalCespe.csv'):
        _csv(bqc / 'dados/originais'/name, name != 'questoesPortuguesCespe.csv', [])
    sqlite3.connect(bqc/'dados/snapshots/banco_candidato_rc2.sqlite').close()
    rc4=tmp_path/'rc4';rc4.mkdir();(rc4/'manifest').write_text('m')
    gz=tmp_path/'legacy.gz';gz.write_bytes(gzip.compress(b''))
    rc3=tmp_path/'rc3.zip'
    with zipfile.ZipFile(rc3,'w') as zf: zf.writestr('../outside.txt','bad')
    inner=tmp_path/'inner';inner.mkdir()
    try:
        ingest(bqc_root=bqc,rc4_root=rc4,rc4_jsonl_gz=gz,rc3_zip=rc3,inner_root=inner,
               db_path=tmp_path/'db.sqlite',report_path=tmp_path/'report.json',extract_rc3_to=tmp_path/'extract')
    except ValueError as exc:
        assert 'Unsafe RC3 archive path' in str(exc)
    else:
        raise AssertionError('unsafe archive member was accepted')
