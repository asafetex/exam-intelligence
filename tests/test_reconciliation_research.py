import json
import sqlite3
import httpx
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from exam_intelligence.reconciliation_research import (
    export_batch,
    initialize_from_bronze,
    record_research,
    summary,
)


def _bronze(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
      CREATE TABLE historical_projection(
        projection_id TEXT,source_record_id TEXT,physical_locator TEXT,record_id TEXT,projection_kind TEXT);
      CREATE TABLE ingestion_record(record_id TEXT,raw_json TEXT);
    """)
    for idx, year in enumerate(("1965", "2009")):
        raw = json.dumps({"record": {"questao_id": f"CESPE-{idx}", "enunciado":"A sufficiently long question statement about public administration principles.",
                                      "gabarito":"C", "ano_original":year},
                          "related_tables":{"alternativas":[{"codigo":"C","texto":"opção"}]}})
        conn.execute("INSERT INTO ingestion_record VALUES(?,?)", (f"r{idx}", raw))
        conn.execute("INSERT INTO historical_projection VALUES(?,?,?,?,?)",
                     (f"p{idx}",f"CESPE-{idx}",f"row={idx}",f"r{idx}","bqc_rc2"))
    conn.commit()
    conn.close()


def test_queue_snapshots_each_occurrence_idempotently_and_exports(tmp_path):
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    first = initialize_from_bronze(bronze, work)
    second = initialize_from_bronze(bronze, work)
    assert first['source_occurrences'] == 2
    assert first['new_targets'] == 2
    assert second['new_targets'] == 0
    assert second['total_targets'] == 2
    out = tmp_path/'batch.jsonl'
    assert export_batch(work,out,limit=1) == 1
    assert len(out.read_text(encoding='utf-8').splitlines()) == 1
    assert summary(work)['unresearched'] == 2


def test_quantitative_report_conserves_occurrences_and_keeps_repeats_as_candidates(tmp_path):
    from exam_intelligence.reconciliation_research import reconciliation_report
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    report = reconciliation_report(work)
    assert report['records_input'] == 2
    assert report['records_preserved'] == 2
    assert report['preservation_failures'] == []
    assert report['records_processed'] == 0
    assert report['records_not_processed'] == 2
    assert report['candidate_duplicate_groups'] == 1
    assert report['candidate_duplicate_excess_records'] == 1
    assert report['conservation_total'] == 2
    assert report['conservation_ok'] is True
    assert report['records_eligible'] == report['records_homologated'] == 0


def test_search_exhaustion_requires_three_distinct_search_methods(tmp_path):
    from exam_intelligence.reconciliation_research import (
        connect, initialize_from_bronze, record_disposition, reconciliation_report,
    )
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    for method in ('exact_phrase','alternate_phrase','site_filtered'):
        record_research(work,{'target_id':tid,'query_text':method,'search_method':method,
                              'provider':'public_search','outcome':'no_results'})
    record_disposition(work,tid,'search_exhausted',actor='owner',reason='Three documented public searches; no official candidate.')
    report=reconciliation_report(work)
    assert report['records_processed']==1
    assert report['records_search_exhausted']==1
    assert report['records_not_processed']==1
    assert report['conservation_ok'] is True


def test_terminal_disposition_requires_reopen_and_event_history_is_append_only(tmp_path):
    from exam_intelligence.reconciliation_research import (
        connect, initialize_from_bronze, record_disposition, reopen_disposition,
        reconciliation_report,
    )
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    record_disposition(work,tid,'quarantined',actor='owner',reason='Legacy identity is unresolved.')
    with pytest.raises(ValueError,match='reopen'):
        record_disposition(work,tid,'blocked_rights',actor='owner',reason='Rights not confirmed.')
    reopen_disposition(work,tid,actor='owner',reason='New official source became available.')
    record_disposition(work,tid,'blocked_rights',actor='owner',reason='Rights remain unconfirmed.')
    report=reconciliation_report(work)
    assert report['records_processed']==1
    assert report['records_quarantined']==0
    assert report['records_blocked_rights']==1
    assert report['records_not_processed']==1
    conn=connect(work)
    assert conn.execute('SELECT count(*) FROM reconciliation_disposition_event WHERE target_id=?',(tid,)).fetchone()[0]==3
    with pytest.raises(sqlite3.IntegrityError,match='append-only'):
        conn.execute("UPDATE reconciliation_disposition_event SET reason='rewritten' WHERE target_id=?",(tid,))
    conn.close()


def test_terminal_targets_are_not_researched_or_exported_and_candidates_block_exhaustion(tmp_path):
    from exam_intelligence.reconciliation_research import (
        connect, initialize_from_bronze, record_disposition, record_research,
    )
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    record_research(work,{'target_id':tid,'query_text':'candidate','search_method':'official_local_index',
        'provider':'private_official_pdf_index','outcome':'results','sources':[{'url':'https://cdn.cebraspe.org.br/prova.pdf',
        'source_tier':'unknown','document_type':'official_index_candidate','exact_match':False,
        'locator':'page=1;document_sha256=abc;score=0.9'}]})
    with pytest.raises(ValueError,match='three distinct methods'):
        record_disposition(work,tid,'search_exhausted',actor='owner',reason='No more results.')
    record_disposition(work,tid,'quarantined',actor='owner',reason='Needs occurrence review.')
    with pytest.raises(ValueError,match='terminal disposition'):
        record_research(work,{'target_id':tid,'query_text':'new search','search_method':'exact_phrase',
            'provider':'public_search','outcome':'no_results'})
    output=tmp_path/'worklist.jsonl'
    export_batch(work,output,limit=10,status='searched')
    exported=[json.loads(line)['target_id'] for line in output.read_text(encoding='utf-8').splitlines()]
    assert tid not in exported


def test_occurrence_identity_requires_matching_cargo_in_document_header():
    from exam_intelligence.reconciliation_research import _identity_matches_header
    identity={'exam_year':2012,'exam_id':'PCAL12','exam_form':'Caderno 3','cargo':'Escrivao de Policia'}
    assert _identity_matches_header(identity,'PC AL 12 - 2012 - Caderno 3 - Escrivao de Policia')
    assert not _identity_matches_header(identity,'PC AL 12 - 2012 - Caderno 3 - Agente de Policia')
    assert not _identity_matches_header(identity,'Referencias: 2012; edital PCAL12; Caderno 3')


def test_multiple_choice_options_must_be_labeled_and_inside_the_item_span():
    from exam_intelligence.reconciliation_research import (
        _pdf_question_number_statement_options_match, _valid_reconstruction_value,
    )
    statement='Public administration follows legality and transparency in every official act.'
    page=('1. '+statement+'\nA. Follow the statute.\nB. Ignore public notice.\n'
          '2. Another question concerns budget controls.\nA. Increase the total.\nB. Reduce the balance.')
    valid=[{'label':'A','text':'Follow the statute.'},{'label':'B','text':'Ignore public notice.'}]
    neighboring=[{'label':'A','text':'Increase the total.'},{'label':'B','text':'Reduce the balance.'}]
    assert _valid_reconstruction_value('options',valid)
    assert not _valid_reconstruction_value('options',['Follow the statute.','Ignore public notice.'])
    assert _pdf_question_number_statement_options_match(1,statement,valid,[page],'MULTIPLE_CHOICE')
    assert not _pdf_question_number_statement_options_match(1,statement,neighboring,[page],'MULTIPLE_CHOICE')


def test_resolving_last_conflict_restores_operational_target_status(tmp_path):
    from exam_intelligence.reconciliation_research import (
        connect, initialize_from_bronze, open_assertion_conflict,
        record_research, resolve_assertion_conflict,
    )
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    record_research(work,{'target_id':tid,'query_text':'official source search','search_method':'exact_phrase',
        'provider':'public_search','outcome':'results','sources':[{'url':'https://example.org/question',
        'source_tier':'secondary','document_type':'question_transcription','exact_match':True,
        'assertions':[{'field_name':'exam_year','value':2009,'confidence':0.7,'rationale':'Candidate transcription.'},
                      {'field_name':'exam_year','value':2010,'confidence':0.6,'rationale':'Another candidate.'}]}]})
    conn=connect(work)
    assertion_ids=[row[0] for row in conn.execute('SELECT assertion_id FROM reconstructed_field WHERE target_id=? ORDER BY assertion_id',(tid,))]
    conn.close()
    conflict_id=open_assertion_conflict(work,tid,'exam_year',assertion_ids,actor='owner',description='Two candidate years.')
    resolve_assertion_conflict(work,conflict_id,assertion_ids[0],actor='owner',reason='Selected for subsequent official checking.')
    conn=connect(work)
    status=conn.execute('SELECT status FROM research_target WHERE target_id=?',(tid,)).fetchone()[0]
    conn.close()
    assert status=='evidence_found'


def test_official_claim_without_verified_capture_does_not_count_as_official_coverage(tmp_path):
    from exam_intelligence.reconciliation_research import (
        connect, initialize_from_bronze, reconciliation_report,
    )
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    for doc_type,url in (
        ('official_exam_booklet','https://cdn.cebraspe.org.br/booklet.pdf'),
        ('official_final_answer_key','https://cdn.cebraspe.org.br/key.pdf'),
    ):
        record_research(work,{'target_id':tid,'query_text':'official document lead','search_method':'manual',
            'provider':'researcher','outcome':'results','sources':[{'url':url,'source_tier':'official_exam_board',
            'document_type':doc_type,'exact_match':True}]})
    assert reconciliation_report(work)['records_with_official_booklet_and_final_key_captures']==0


def test_v5_queue_migrates_to_v6_without_losing_existing_work(tmp_path):
    from exam_intelligence.reconciliation_research import (
        initialize_from_bronze, reconciliation_report, summary,
    )
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    before=summary(work)
    conn=sqlite3.connect(work)
    conn.execute('DROP TRIGGER trg_disposition_event_no_update')
    conn.execute('DROP TRIGGER trg_disposition_event_no_delete')
    conn.execute('DROP INDEX idx_disposition_target_time')
    conn.execute('DROP TABLE reconciliation_disposition_event')
    conn.execute('PRAGMA user_version=5')
    conn.commit()
    conn.close()
    after=summary(work)
    assert after['targets']==before['targets']==2
    assert after['attempts']==before['attempts']==0
    assert reconciliation_report(work)['conservation_ok'] is True
    assert (tmp_path/'research.sqlite.pre-v6-backup').is_file()


def test_document_type_aliases_are_canonicalized_without_losing_original_value():
    from exam_intelligence.reconciliation_research import canonical_document_type
    assert canonical_document_type('official_exam_booklet')=='official_question_booklet'
    assert canonical_document_type('official_final_answer_key')=='official_definitive_key'
    assert canonical_document_type('Official Answer Key Rectification')=='official_key_rectification'


def test_batch_official_index_match_records_candidates_but_never_official_acceptance(tmp_path,monkeypatch):
    import fitz
    from exam_intelligence.official_source_index import build_official_source_index
    from exam_intelligence.reconciliation_research import (
        connect, initialize_from_bronze, match_official_index_batch,
        reconciliation_report, summary,
    )
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    target=conn.execute("SELECT target_id,statement FROM research_target ORDER BY target_id LIMIT 1").fetchone()
    conn.close()
    pdf=tmp_path/'official.pdf'
    document=fitz.open()
    page=document.new_page()
    page.insert_text((40,80),target['statement'])
    document.save(pdf)
    document.close()
    import hashlib
    manifest=tmp_path/'manifest.jsonl'
    manifest.write_text(json.dumps({'source_url':'https://cdn.cebraspe.org.br/exam.pdf',
        'document_type':'official_question_booklet','sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
        'private_path':str(pdf),'exam_id':'CESPE-TEST','exam_year':2024,'exam_form':'A',
        'cargo':'Cargo de teste','rights_note':'Uso local de teste.'})+'\n',encoding='utf-8')
    index=tmp_path/'official-index.sqlite'
    build_official_source_index(manifest,index)
    out=tmp_path/'matches.jsonl'
    import exam_intelligence.reconciliation_research as module
    real_replace=module.os.replace
    def interrupt_output_replace(source_path,destination_path):
        if Path(destination_path)==out:
            raise OSError('simulated interruption before output artifact replacement')
        return real_replace(source_path,destination_path)
    monkeypatch.setattr(module.os,'replace',interrupt_output_replace)
    with pytest.raises(OSError,match='simulated interruption'):
        match_official_index_batch(work,index,out,limit=1,target_ids=[target['target_id']])
    monkeypatch.setattr(module.os,'replace',real_replace)
    manifest_state=json.loads(out.with_name(out.name+'.manifest.json').read_text(encoding='utf-8'))
    assert manifest_state['state']=='running'
    assert manifest_state['selected_target_ids']==[target['target_id']]
    result=match_official_index_batch(work,index,out,limit=1,target_ids=[target['target_id']])
    assert result=={'selected':1,'processed':0,'skipped_existing':1,'with_candidates':0,'abstained':0,'written':1}
    assert json.loads(out.with_name(out.name+'.manifest.json').read_text(encoding='utf-8'))['state']=='completed'
    with pytest.raises(ValueError,match='missing or not in status'):
        match_official_index_batch(work,index,out,limit=1,target_ids=['does-not-exist'])
    assert summary(work)['attempts']==1
    assert summary(work)['sources']==1
    assert summary(work)['status_counts']['searched']==1
    assert reconciliation_report(work)['records_with_official_booklet_and_final_key_captures']==0
    candidate=json.loads(out.read_text(encoding='utf-8').splitlines()[0])['candidates'][0]
    assert candidate['exam_id']=='CESPE-TEST'
    conn=connect(work)
    locator=conn.execute('SELECT locator FROM evidence_source WHERE target_id=?',(target['target_id'],)).fetchone()[0]
    conn.close()
    assert 'document_sha256=' in locator
    repeated=match_official_index_batch(work,index,out,limit=1,status='searched')
    assert repeated['processed']==0 and repeated['skipped_existing']==1
    assert summary(work)['attempts']==1
    # Simulate loss of the output artifact after completion. A repeat must still
    # rebuild it from the ledger without creating a duplicate attempt.
    out.unlink()
    resumed=match_official_index_batch(work,index,out,limit=1,target_ids=[target['target_id']])
    assert resumed['processed']==0 and resumed['skipped_existing']==1
    assert resumed['written']==1
    assert json.loads(out.read_text(encoding='utf-8').splitlines()[0])['target_id']==target['target_id']
    conn=connect(work)
    other=conn.execute('SELECT target_id FROM research_target WHERE target_id!=? ORDER BY target_id LIMIT 1',
                       (target['target_id'],)).fetchone()['target_id']
    conn.close()
    concurrent_outputs=[tmp_path/'parallel-a.jsonl',tmp_path/'parallel-b.jsonl']
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(match_official_index_batch,work,index,destination,limit=1,
                             target_ids=[other]) for destination in concurrent_outputs]
        concurrent_results=[future.result() for future in futures]
    assert sorted(result['processed'] for result in concurrent_results)==[0,1]
    assert all(destination.is_file() and len(destination.read_text(encoding='utf-8').splitlines())==2
               for destination in concurrent_outputs)
    assert summary(work)['attempts']==2


def test_research_keeps_source_and_assertions_append_only(tmp_path):
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze, work)
    import exam_intelligence.reconciliation_research as module
    conn = module.connect(work)
    tid = conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    record_research(work, {
        'target_id': tid, 'query_text':'"A sufficiently long question statement" CESPE',
        'search_method':'exact_quote', 'provider':'manual_web', 'outcome':'results',
        'sources':[{'url':'https://example.org/exam.pdf','publisher':'Exam board',
                    'source_tier':'official_exam_board','document_type':'booklet',
                    'locator':'page=2,item=1','exact_match':True,
                    'assertions':[{'field_name':'exam_year','value':'2009','confidence':0.99,
                                   'rationale':'Cover page and item numbering confirm occurrence.'}]}]
    })
    assert summary(work)['sources'] == 1
    assert summary(work)['field_assertions'] == 1
    assert summary(work)['status_counts'] == {'evidence_found':1,'queued':1}
    conn = module.connect(work)
    with pytest.raises(sqlite3.IntegrityError, match='append-only'):
        conn.execute('DELETE FROM research_attempt')
    with pytest.raises(sqlite3.IntegrityError, match='snapshot is immutable'):
        conn.execute("UPDATE research_target SET legacy_key='A' WHERE target_id=?",(tid,))
    conn.close()


def test_unknown_target_research_rolls_back(tmp_path):
    work = tmp_path/'research.sqlite'
    from exam_intelligence.reconciliation_research import create_work_db
    create_work_db(work).close()
    with pytest.raises(ValueError, match='Unknown target'):
        record_research(work, {'target_id':'missing','query_text':'x','search_method':'exact_quote',
                               'provider':'manual_web','outcome':'no_results'})
    assert summary(work)['attempts'] == 0


def test_import_fails_on_orphaned_bronze_projection(tmp_path):
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    conn = sqlite3.connect(bronze)
    conn.execute("INSERT INTO historical_projection VALUES('orphan','CESPE-x','line=3','missing','bqc_rc2')")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match='conservation failure'):
        initialize_from_bronze(bronze, work)


def test_error_is_retryable_and_bad_exports_fail(tmp_path):
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze, work)
    import exam_intelligence.reconciliation_research as module
    conn = module.connect(work)
    tid = conn.execute('SELECT target_id FROM research_target ORDER BY target_id LIMIT 1').fetchone()[0]
    conn.close()
    record_research(work, {'target_id':tid,'query_text':'query','search_method':'exact_quote',
                           'provider':'manual_web','outcome':'error','notes':'temporary throttling'})
    assert summary(work)['retry_required'] == 1
    assert summary(work)['unresearched'] == 2
    with pytest.raises(ValueError, match='between 1 and 500'):
        export_batch(work,tmp_path/'batch.jsonl',limit=-1)
    with pytest.raises(ValueError, match='outside the Git workspace'):
        export_batch(work,Path(__file__).resolve().parents[1]/'unsafe.jsonl')


def test_cannot_self_declare_reviewed_or_read_missing_queue(tmp_path):
    from exam_intelligence.reconciliation_research import connect, complete_review
    work=tmp_path/'research.sqlite'
    with pytest.raises(FileNotFoundError):
        summary(work)
    _bronze(tmp_path/'bronze.sqlite')
    initialize_from_bronze(tmp_path/'bronze.sqlite',work)
    conn=connect(work)
    tid=conn.execute('SELECT target_id FROM research_target LIMIT 1').fetchone()[0]
    conn.close()
    with pytest.raises(ValueError, match='status is derived'):
        record_research(work,{'target_id':tid,'query_text':'q','search_method':'x','provider':'web',
                              'outcome':'results','target_status':'reviewed'})
    record_research(work,{'target_id':tid,'query_text':'q','search_method':'x','provider':'web',
                          'outcome':'results','sources':[{'url':'https://example.net/q.pdf',
                          'source_tier':'secondary','document_type':'mirror','exact_match':True}]})
    with pytest.raises(ValueError, match='Incomplete official evidence'):
        complete_review(work,tid,required_fields=['exam_year','answer_key'],actor='human',reason='reviewed')


def test_prior_queue_schema_migrates_without_losing_search_evidence(tmp_path):
    work=tmp_path/'old.sqlite'
    conn=sqlite3.connect(work)
    conn.executescript("""
      CREATE TABLE research_target(target_id TEXT PRIMARY KEY,source_projection_id TEXT UNIQUE,legacy_id TEXT,
       source_locator TEXT,raw_snapshot TEXT,raw_sha256 TEXT,statement TEXT,statement_norm_sha256 TEXT,
       legacy_key TEXT,legacy_year TEXT,status TEXT,created_at TEXT);
      CREATE TABLE research_attempt(attempt_id TEXT PRIMARY KEY,target_id TEXT,query_text TEXT,search_method TEXT,
       provider TEXT,provider_version TEXT,searched_at TEXT,result_count INTEGER,outcome TEXT,response_sha256 TEXT,
       notes TEXT);
      CREATE TABLE evidence_source(evidence_id TEXT PRIMARY KEY,target_id TEXT,attempt_id TEXT,url TEXT,publisher TEXT,
       source_tier TEXT,document_type TEXT,document_sha256 TEXT,locator TEXT,exact_match INTEGER,rights_note TEXT,
       captured_at TEXT);
      CREATE TABLE reconstructed_field(assertion_id TEXT PRIMARY KEY,target_id TEXT,field_name TEXT,
       proposed_value TEXT,evidence_id TEXT,confidence REAL,rationale TEXT,asserted_at TEXT);
      CREATE TABLE assertion_conflict(conflict_id TEXT PRIMARY KEY,target_id TEXT,field_name TEXT,
       assertion_ids_json TEXT,description TEXT,detected_at TEXT);
      CREATE TABLE research_review_event(event_id TEXT PRIMARY KEY,target_id TEXT,action TEXT,from_status TEXT,
       to_status TEXT,actor TEXT,reason TEXT,evidence_json TEXT,occurred_at TEXT);
      INSERT INTO research_target VALUES('t','p','CESPE-1','row=1','{}','hash','question','norm','C','1965','searched','now');
      INSERT INTO research_attempt VALUES('a','t','"question"','exact','manual','v1','now',1,'results',NULL,'saved');
      INSERT INTO evidence_source VALUES('e','t','a','https://example.org/q.pdf','secondary','secondary',
       'copy',NULL,'p=1',1,'discovery only','now');
      PRAGMA user_version=1;
    """)
    conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(summary,[work,work]))
    assert [r['targets'] for r in results]==[1,1]
    assert [r['attempts'] for r in results]==[1,1]
    assert [r['sources'] for r in results]==[1,1]
    assert work.with_name(work.name+'.pre-v4-backup').is_file()
    from exam_intelligence.reconciliation_research import connect
    conn=connect(work)
    cols={r['name'] for r in conn.execute('pragma table_info(evidence_source)')}
    assert {'claimed_source_tier','match_claim','document_path'} <= cols
    assert conn.execute('pragma user_version').fetchone()[0]==6
    conn.close()


def test_schema_v4_migration_links_existing_sources_to_attempts(tmp_path):
    from exam_intelligence.reconciliation_research import _migrate_work_db, connect
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'v4.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('select target_id from research_target limit 1').fetchone()[0]
    conn.close()
    record_research(work,{'target_id':tid,'query_text':'q','search_method':'exact','provider':'test','outcome':'results',
        'sources':[{'url':'https://example.org/item','source_tier':'secondary','document_type':'question_listing',
                    'locator':'item 1','exact_match':True}]})
    conn=sqlite3.connect(work)
    conn.execute('drop trigger trg_evidence_attempt_link_no_update')
    conn.execute('drop trigger trg_evidence_attempt_link_no_delete')
    conn.execute('drop table evidence_attempt_link')
    conn.execute('pragma user_version=4')
    conn.commit()
    conn.close()
    _migrate_work_db(work)
    conn=sqlite3.connect(work)
    assert conn.execute('pragma user_version').fetchone()[0]==6
    assert conn.execute('select count(*) from evidence_attempt_link').fetchone()[0]==1
    assert work.with_name(work.name+'.pre-v5-backup').is_file()
    conn.close()


def test_incomplete_v4_database_is_not_marked_as_v5(tmp_path):
    from exam_intelligence.reconciliation_research import _migrate_work_db
    work=tmp_path/'incomplete-v4.sqlite'
    conn=sqlite3.connect(work)
    conn.executescript('CREATE TABLE research_attempt(attempt_id TEXT); CREATE TABLE evidence_source(evidence_id TEXT); PRAGMA user_version=4;')
    conn.close()
    with pytest.raises(ValueError,match='Incomplete schema v4'):
        _migrate_work_db(work)
    conn=sqlite3.connect(work)
    assert conn.execute('pragma user_version').fetchone()[0]==4
    conn.close()


def test_document_hash_requires_matching_private_capture_and_official_host_for_review(tmp_path):
    from exam_intelligence.reconciliation_research import (
        connect, complete_review, capture_official_document, open_assertion_conflict,
        resolve_assertion_conflict,
    )
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('select target_id from research_target limit 1').fetchone()[0]
    conn.close()
    payload={'target_id':tid,'query_text':'q','search_method':'exact','provider':'web','outcome':'results',
             'sources':[{'url':'https://cdn.cebraspe.org.br/booklet.pdf','source_tier':'official_exam_board',
                         'document_type':'official_question_booklet','document_sha256':'0'*64,
                         'exact_match':True}]}
    with pytest.raises(ValueError,match='Use capture_official_document'):
        record_research(work,payload)
    body=b'%PDF-1.4 official copy fixture'
    def handler(request):
        return httpx.Response(200,headers={'content-type':'application/pdf'},content=body,request=request)
    transport=httpx.MockTransport(handler)
    with pytest.raises(ValueError,match='Only HTTPS documents'):
        capture_official_document(work,'https://example.org/booklet.pdf',tmp_path/'documents',transport=transport)
    booklet=capture_official_document(work,'https://cdn.cebraspe.org.br/booklet.pdf',
                                      tmp_path/'documents',transport=transport)
    alternate_booklet=capture_official_document(work,'https://cdn.cebraspe.org.br/alternate.pdf',
                                                tmp_path/'documents',transport=transport)
    key=capture_official_document(work,'https://cdn.cebraspe.org.br/key.pdf',
                                  tmp_path/'documents',transport=transport)
    payload['sources'][0].pop('document_sha256')
    payload['sources'][0]['capture_id']=booklet['capture_id']
    payload['sources'][0]['assertions']=[
        {'field_name':'exam_year','value':'2009','confidence':0.99,'rationale':'test'},
        {'field_name':'exam_id','value':'CESPE-TEST','confidence':0.99,'rationale':'test'},
        {'field_name':'exam_form','value':'A','confidence':0.99,'rationale':'test'},
        {'field_name':'question_number','value':1,'confidence':0.99,'rationale':'test'},
        {'field_name':'question_type','value':'MULTIPLE_CHOICE','confidence':0.99,'rationale':'test'},
        {'field_name':'statement','value':'A sufficiently long test statement for reconstruction.','confidence':0.99,'rationale':'test'},
        {'field_name':'context','value':None,'confidence':0.99,'rationale':'No shared context in this test fixture.'},
        {'field_name':'options','value':['A','B','C','D','E'],'confidence':0.99,'rationale':'test'},
    ]
    payload['sources'].append({'url':'https://cdn.cebraspe.org.br/alternate.pdf','source_tier':'official_exam_board',
                               'capture_id':alternate_booklet['capture_id'],'document_type':'official_question_booklet',
                               'exact_match':True,'assertions':[{'field_name':'exam_year','value':'2010','confidence':0.99,
                                                                'rationale':'conflicting test claim'}]})
    payload['sources'].append({'url':'https://cdn.cebraspe.org.br/key.pdf','source_tier':'official_exam_board',
                               'capture_id':key['capture_id'],'document_type':'official_definitive_key','exact_match':True,
                               'assertions':[{'field_name':'answer_key','value':'C','confidence':0.99,'rationale':'test'}]})
    record_research(work,payload)
    conn=connect(work)
    assertions=conn.execute("select assertion_id,proposed_value from reconstructed_field where target_id=? and field_name='exam_year'",(tid,)).fetchall()
    conn.close()
    chosen=next(a['assertion_id'] for a in assertions if json.loads(a['proposed_value'])=='2009')
    other=next(a['assertion_id'] for a in assertions if json.loads(a['proposed_value'])=='2010')
    conflict=open_assertion_conflict(work,tid,'exam_year',[chosen,other],actor='reviewer',description='Conflicting official booklet candidates')
    with pytest.raises(ValueError,match='Open assertion conflicts'):
        complete_review(work,tid,required_fields=['exam_year','answer_key'],actor='human',reason='test')
    resolve_assertion_conflict(work,conflict,chosen,actor='reviewer',reason='Caderno da ocorrência foi conferido.')
    with pytest.raises(ValueError,match='missing_fields='):
        complete_review(work,tid,required_fields=['exam_year','answer_key'],actor='human',reason='Mocked source test')
    assert summary(work)['reviewed']==0
    assert summary(work)['resolved_conflicts']==1


def test_official_key_pdf_is_parsed_by_item_and_letter_not_by_claim(tmp_path):
    import fitz
    from exam_intelligence.reconciliation_research import _cebraspe_answer_map, _pdf_words
    path=tmp_path/'definitive_key.pdf'
    document=fitz.open()
    page=document.new_page(width=600,height=250)
    page.insert_text((45,100),'Item')
    page.insert_text((70,100),'1')
    page.insert_text((488,100),'18')
    page.insert_text((20,107),'Gabarito')
    page.insert_text((70,107),'C')
    page.insert_text((488,107),'E')
    document.save(path)
    document.close()
    answer_map=_cebraspe_answer_map(_pdf_words(path))
    assert answer_map=={'1':'C','18':'E'}
    assert answer_map.get('18')!='C'


def test_review_always_requires_answer_from_definitive_key(tmp_path):
    from exam_intelligence.reconciliation_research import connect, complete_review, capture_official_document
    bronze, work = tmp_path/'bronze.sqlite', tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('select target_id from research_target limit 1').fetchone()[0]
    conn.close()
    body=b'%PDF-1.4 review gate fixture'
    def handler(request):
        return httpx.Response(200,headers={'content-type':'application/pdf'},content=body,request=request)
    transport=httpx.MockTransport(handler)
    booklet=capture_official_document(work,'https://cdn.cebraspe.org.br/booklet.pdf',tmp_path/'documents',transport=transport)
    key=capture_official_document(work,'https://cdn.cebraspe.org.br/key.pdf',tmp_path/'documents',transport=transport)
    record_research(work,{'target_id':tid,'query_text':'exact stem','search_method':'exact','provider':'test','outcome':'results',
        'sources':[
            {'url':booklet['url'],'source_tier':'official_exam_board','capture_id':booklet['capture_id'],
             'document_type':'official_question_booklet','exact_match':True,'assertions':[
                {'field_name':'exam_year','value':2009,'confidence':1,'rationale':'booklet'},
                {'field_name':'exam_id','value':'TEST-2009','confidence':1,'rationale':'booklet'},
                {'field_name':'exam_form','value':'A','confidence':1,'rationale':'booklet'},
                {'field_name':'question_number','value':1,'confidence':1,'rationale':'booklet'},
                {'field_name':'question_type','value':'MULTIPLE_CHOICE','confidence':1,'rationale':'booklet'},
                {'field_name':'statement','value':'A sufficiently detailed reconstructed question statement.','confidence':1,'rationale':'booklet'},
                {'field_name':'context','value':None,'confidence':1,'rationale':'No shared context.'},
                {'field_name':'options','value':['A','B','C','D','E'],'confidence':1,'rationale':'booklet'},
                {'field_name':'answer_key','value':'C','confidence':1,'rationale':'This answer claim is deliberately attached to a booklet.'},
             ]},
            {'url':key['url'],'source_tier':'official_exam_board','capture_id':key['capture_id'],
             'document_type':'official_definitive_key','exact_match':True,'assertions':[]},
        ]})
    with pytest.raises(ValueError,match='missing_fields=.*answer_key'):
        complete_review(work,tid,required_fields=['exam_year'],actor='reviewer',reason='attempt')


@pytest.mark.parametrize(('field','value'),[
    ('statement',''),('statement','short'),('options',[]),('options',['A']),('question_number',0),
    ('question_number','0'),('question_number','banana'),('exam_id',' '),('context',''),('answer_key',None),
    ('question_number',True),('options',[{},{}]),
    ('options',[{'label':'A','text':''},{'label':'B','text':''}]),('question_type','banana'),
])
def test_reconstruction_field_shape_validation(field,value):
    from exam_intelligence.reconciliation_research import _valid_reconstruction_value
    assert not _valid_reconstruction_value(field,value)


def test_answer_key_must_match_question_format():
    from exam_intelligence.reconciliation_research import _answer_matches_format
    assert _answer_matches_format('C','MULTIPLE_CHOICE',[
        'A. Alpha','B. Bravo','C. Charlie','D. Delta','E. Echo'])
    assert not _answer_matches_format('C','MULTIPLE_CHOICE',['Alpha','Bravo','Charlie'])
    assert _answer_matches_format('E','CERTO_ERRADO',['Certo','Errado'])
    assert not _answer_matches_format('C','CERTO_ERRADO',['Option A','Option B'])
    assert not _answer_matches_format('F','MULTIPLE_CHOICE',['A','B','C','D','E'])
    assert not _answer_matches_format('C','banana',['A','B','C','D','E'])


def test_completion_gate_rejects_boolean_number_and_malformed_options(tmp_path):
    from exam_intelligence.reconciliation_research import connect, complete_review, capture_official_document
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('select target_id from research_target limit 1').fetchone()[0]
    conn.close()
    body=b'%PDF-1.4 gate validation fixture'
    def handler(request):
        return httpx.Response(200,headers={'content-type':'application/pdf'},content=body,request=request)
    transport=httpx.MockTransport(handler)
    booklet=capture_official_document(work,'https://cdn.cebraspe.org.br/booklet.pdf',tmp_path/'documents',transport=transport)
    key=capture_official_document(work,'https://cdn.cebraspe.org.br/key.pdf',tmp_path/'documents',transport=transport)
    record_research(work,{'target_id':tid,'query_text':'question','search_method':'exact','provider':'test','outcome':'results',
        'sources':[
            {'url':booklet['url'],'source_tier':'official_exam_board','capture_id':booklet['capture_id'],
             'document_type':'official_question_booklet','exact_match':True,'assertions':[
                {'field_name':'exam_year','value':2009,'confidence':1,'rationale':'booklet'},
                {'field_name':'exam_id','value':'TEST-2009','confidence':1,'rationale':'booklet'},
                {'field_name':'exam_form','value':'A','confidence':1,'rationale':'booklet'},
                {'field_name':'question_number','value':True,'confidence':1,'rationale':'invalid boolean test'},
                {'field_name':'question_type','value':'CERTO_ERRADO','confidence':1,'rationale':'booklet'},
                {'field_name':'statement','value':'A sufficiently detailed reconstructed question statement.','confidence':1,'rationale':'booklet'},
                {'field_name':'context','value':None,'confidence':1,'rationale':'No shared context.'},
                {'field_name':'options','value':['Option A','Option B'],'confidence':1,'rationale':'invalid true/false labels'},
             ]},
            {'url':key['url'],'source_tier':'official_exam_board','capture_id':key['capture_id'],
             'document_type':'official_definitive_key','exact_match':True,'assertions':[
                {'field_name':'answer_key','value':'C','confidence':1,'rationale':'official key'}]},
        ]})
    with pytest.raises(ValueError,match='missing_fields=.*answer_key.*question_number'):
        complete_review(work,tid,required_fields=['answer_key'],actor='reviewer',reason='test malformed values')


def test_reimport_detects_changed_bronze_snapshot(tmp_path):
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=sqlite3.connect(bronze)
    raw=json.dumps({'record':{'questao_id':'CESPE-0','enunciado':'changed','gabarito':'A','ano_original':'1965'}})
    conn.execute('update ingestion_record set raw_json=? where record_id=?',(raw,'r0'))
    conn.commit()
    conn.close()
    with pytest.raises(ValueError,match='source changed'):
        initialize_from_bronze(bronze,work)


def test_repeated_search_reuses_evidence_without_losing_attempt(tmp_path):
    from exam_intelligence.reconciliation_research import connect
    bronze,work=tmp_path/'bronze.sqlite',tmp_path/'research.sqlite'
    _bronze(bronze)
    initialize_from_bronze(bronze,work)
    conn=connect(work)
    tid=conn.execute('select target_id from research_target limit 1').fetchone()[0]
    conn.close()
    payload={'target_id':tid,'query_text':'exact question','search_method':'exact','provider':'test','outcome':'results',
        'sources':[{'url':'https://example.org/question','source_tier':'secondary','document_type':'question_listing',
                    'locator':'item 1','exact_match':True}]}
    record_research(work,payload)
    payload['query_text']='repeat exact question'
    record_research(work,payload)
    conn=connect(work)
    assert conn.execute('select count(*) from research_attempt where target_id=?',(tid,)).fetchone()[0]==2
    assert conn.execute('select count(*) from evidence_source where target_id=?',(tid,)).fetchone()[0]==1
    assert conn.execute('select count(*) from evidence_attempt_link').fetchone()[0]==2
    conn.close()


def test_create_helper_also_rejects_git_workspace_paths():
    from exam_intelligence.reconciliation_research import create_work_db
    repository=Path(__file__).resolve().parents[1]
    with pytest.raises(ValueError,match='outside the Git workspace'):
        create_work_db(repository/'forbidden-research.sqlite')
