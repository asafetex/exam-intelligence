from __future__ import annotations

import sys
import hashlib
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from exam_intelligence.api import _question_identity, create_app


def sample_batch(rights_status="user_authorized"):
    return {
        "schema_version": 1,
        "source": {
            "source_type": "user_provided_export",
            "provider": "QC Builder test export",
            "adapter": "qc-dataset-builder",
            "adapter_version": "2.6.0",
            "rights_status": rights_status,
            "redistribution_allowed": False,
        },
        "exam": {
            "external_id": "synthetic-exam-2026",
            "bank": "SYNTHETIC",
            "organ": "Synthetic Agency",
            "role": "Analyst",
            "year": 2026,
            "exam_date": "2026-01-01",
            "form_code": "A",
            "scoring_policy": None,
        },
        "questions": [{
            "external_id": "SYN-Q-1",
            "number": "1",
            "type": "single_choice",
            "stem": "Synthetic question, what is 2 + 2?",
            "stimulus": None,
            "media_refs": [],
            "options": [
                {"label": "A", "text": "3", "position": 0},
                {"label": "B", "text": "4", "position": 1},
            ],
            "answer_key": "B",
            "answer_key_status": "final",
            "answer_key_provenance": {
                "authority": "official_document", "document_sha256": "a" * 64,
                "published_at": "2026-01-01T00:30:00+01:00", "supersedes_key_id": None, "locator": "synthetic-fixture",
            },
            "subject": "Mathematics",
            "topic_path": "Arithmetic / Addition",
            "raw_locator": "https://example.invalid/exam/question/1",
            "parser_confidence": 0.99,
            "needs_review_reasons": [],
        }],
    }


def test_qc_batch_is_staged_promoted_and_used_for_attempt_telemetry(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "ei.sqlite", project_root=ROOT))

    batch = sample_batch()
    batch["questions"][0]["stimulus"] = "A short synthetic passage used by this question."
    staged = client.post("/api/v1/ingestion/qc-builder", json=batch).json()
    assert staged["status"] == "staged"
    assert staged["needs_review"] == 1
    batch_id = staged["batch_id"]
    with sqlite3.connect(client.app.state.db_path) as conn:
        raw_sha, raw_envelope = conn.execute(
            "SELECT raw_sha256, raw_envelope FROM source_observation WHERE observation_id=?",
            (staged["observation_id"],),
        ).fetchone()
        assert hashlib.sha256(raw_envelope).hexdigest() == raw_sha == staged["raw_envelope_sha256"]
        assert json.loads(raw_envelope) == batch
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE source_observation SET raw_sha256='changed' WHERE observation_id=?",
                         (staged["observation_id"],))
    client.post(f"/api/v1/ingestion/batches/{batch_id}/review", json={
        "reviewer": "local-operator", "decisions": [{"external_id": "SYN-Q-1", "decision": "accepted",
        "reason": "Synthetic fixture document checked", "resolved_reasons": ["answer_key_requires_independent_review"]}],
    }).raise_for_status()
    assert client.get(f"/api/v1/ingestion/batches/{batch_id}").json()["records_by_status"] == {"staged": 1}

    promoted = client.post(f"/api/v1/ingestion/batches/{batch_id}/promote", json={"confirm": True}).json()
    assert promoted == {"batch_id": batch_id, "promoted": 1, "needs_review": 0}
    retry = client.post(f"/api/v1/ingestion/batches/{batch_id}/promote", json={"confirm": True}).json()
    assert retry == {"batch_id": batch_id, "promoted": 0, "needs_review": 0}
    assert client.get(f"/api/v1/ingestion/batches/{batch_id}").json()["status"] == "complete"
    with sqlite3.connect(client.app.state.db_path) as conn:
        assert conn.execute("SELECT authority_status,verified_by FROM answer_key").fetchone() == (
            "human_verified_official_document", "local-operator",
        )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE answer_key SET status='unknown'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM ingestion_review_event")

    bank = client.get("/api/v1/question-bank/questions").json()["items"]
    assert len(bank) == 1
    assert "answer_key" not in bank[0]
    assert bank[0]["options"][1]["text"] == "4"
    assert bank[0]["stimulus"] == ["A short synthetic passage used by this question."]

    question_id = bank[0]["question_id"]
    with sqlite3.connect(client.app.state.db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO scoring_policy(code,policy_version,description,config_json) VALUES(1,1,'synthetic policy',?)",
            ('{"correct":1.5,"incorrect":-0.5,"blank":0,"annulled":0}',),
        )
        conn.execute(
            """UPDATE exam SET scoring_policy_id=? WHERE exam_id=(
                   SELECT f.exam_id FROM question_occurrence o JOIN exam_form f ON f.form_id=o.form_id
                   WHERE o.question_id=? LIMIT 1)""", (cursor.lastrowid, question_id),
        )
    session = client.post("/api/v1/sessions", json={
        "mode": "validate",
        "question_ids": [question_id],
        "target_exam_id": "exam-" + "0" * 24,
    })
    assert session.status_code == 404  # no arbitrary occurrence can be attached to the wrong exam
    session = client.post("/api/v1/sessions", json={
        "mode": "validate",
        "question_ids": [question_id],
        "context": {"session_goal": "Test the integration", "alertness_1_5": 4},
    }).json()
    next_item = client.get(f"/api/v1/sessions/{session['session_id']}/next").json()
    repeated = client.get(f"/api/v1/sessions/{session['session_id']}/next").json()
    assert repeated["session_item_id"] == next_item["session_item_id"]
    assert next_item["stem"].endswith("2 + 2?")
    assert next_item["stimulus"] == ["A short synthetic passage used by this question."]
    assert "answer_key" not in next_item

    missing_confidence = client.post(f"/api/v1/sessions/{session['session_id']}/attempts", json={
        "session_item_id": next_item["session_item_id"], "final_response": "B",
    })
    assert missing_confidence.status_code == 422

    attempt = client.post(f"/api/v1/sessions/{session['session_id']}/attempts", json={
        "session_item_id": next_item["session_item_id"],
        "first_response": "A", "final_response": "B", "confidence": 4,
        "response_time_ms": 12000,
    }).json()
    assert attempt["correctness"] == 1.0
    assert attempt["score_value"] == 1.5
    assert attempt["answer_key_status"] == "final"
    with sqlite3.connect(client.app.state.db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE attempt SET correctness=0 WHERE attempt_id=?", (attempt["attempt_id"],))
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM session_item WHERE session_item_id=?", (next_item["session_item_id"],))
    result = client.get(f"/api/v1/sessions/{session['session_id']}/results").json()
    assert result["items"][0]["confidence"] == 4
    assert result["items"][0]["scoring_snapshot"]["answer_key_version"].startswith("final:")
    assert result["items"][0]["scoring_snapshot"]["scoring_policy"]["code"] == "1"
    diagnostic = client.get(f"/api/v1/sessions/{session['session_id']}/diagnostics/topics").json()
    assert diagnostic["topics"][0]["topic"] == "Arithmetic / Addition"
    assert diagnostic["topics"][0]["accuracy"] == 1.0


def test_unknown_rights_and_unresolved_media_remain_in_review(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "ei.sqlite", project_root=ROOT))
    batch = sample_batch(rights_status="unknown")
    batch["questions"][0]["media_refs"] = ["https://example.invalid/image.png"]
    staged = client.post("/api/v1/ingestion/qc-builder", json=batch).json()
    assert staged["needs_review"] == 1
    result = client.post(f"/api/v1/ingestion/batches/{staged['batch_id']}/promote", json={"confirm": True}).json()
    assert result["promoted"] == 0
    assert result["needs_review"] == 1


def test_api_health_and_validation(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "ei.sqlite", project_root=ROOT))
    assert client.get("/api/v1/health").json()["schema_version"] == 11
    page = client.get("/mini-qc")
    assert page.status_code == 200
    assert "Confiança antes do feedback" in page.text
    assert 'id="stimulus"' in page.text
    assert "/api/v1/sessions/" in page.text
    invalid = client.post("/api/v1/ingestion/qc-builder", json={"schema_version": 0})
    assert invalid.status_code == 422
    outside = TestClient(create_app(database_path=tmp_path / "remote.sqlite", project_root=ROOT), client=("203.0.113.5", 9000))
    assert outside.get("/api/v1/health").status_code == 403


def test_review_decision_is_audited_and_acceptance_requires_confirmed_rights(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "review.sqlite", project_root=ROOT))
    batch = client.post("/api/v1/ingestion/qc-builder", json=sample_batch()).json()
    review = client.post(f"/api/v1/ingestion/batches/{batch['batch_id']}/review", json={
        "reviewer": "local-operator", "decisions": [{"external_id": "SYN-Q-1", "decision": "accepted", "reason": "Synthetic fixture reviewed",
        "resolved_reasons": ["answer_key_requires_independent_review"]}],
    })
    assert review.status_code == 200
    with sqlite3.connect(client.app.state.db_path) as conn:
        audit = conn.execute("SELECT reviewer, decision, reason FROM ingestion_review_event").fetchone()
    assert audit == ("local-operator", "accepted", "Synthetic fixture reviewed")
    promoted = client.post(f"/api/v1/ingestion/batches/{batch['batch_id']}/promote", json={"confirm": True})
    assert promoted.json()["promoted"] == 1


def test_unverified_imported_key_cannot_be_accepted_as_official(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "unverified-key.sqlite", project_root=ROOT))
    batch_data = sample_batch()
    batch_data["questions"][0]["answer_key_provenance"] = None
    batch = client.post("/api/v1/ingestion/qc-builder", json=batch_data).json()
    assert batch["needs_review"] == 1
    review = client.post(f"/api/v1/ingestion/batches/{batch['batch_id']}/review", json={
        "reviewer": "local-operator",
        "decisions": [{"external_id": "SYN-Q-1", "decision": "accepted", "reason": "Reviewed", "resolved_reasons": ["answer_key_provenance_unverified"]}],
    })
    assert review.status_code == 422
    promoted = client.post(f"/api/v1/ingestion/batches/{batch['batch_id']}/promote", json={"confirm": True}).json()
    assert promoted["promoted"] == 0
    with sqlite3.connect(client.app.state.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM answer_key").fetchone()[0] == 0


def test_duplicate_source_ids_in_one_batch_fail_loudly(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "duplicate-source.sqlite", project_root=ROOT))
    batch = sample_batch()
    duplicate = dict(batch["questions"][0])
    duplicate["number"] = 2
    batch["questions"].append(duplicate)
    result = client.post("/api/v1/ingestion/qc-builder", json=batch)
    assert result.status_code == 422
    assert "external_id" in result.json()["detail"]


def test_answer_key_type_and_status_combinations_are_rejected_before_staging(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "key-shapes.sqlite", project_root=ROOT))
    malformed = []
    array_key = sample_batch()
    array_key["questions"][0]["answer_key"] = ["A"]
    malformed.append(array_key)
    missing_final = sample_batch()
    missing_final["questions"][0]["answer_key"] = None
    malformed.append(missing_final)
    invalid_annulled = sample_batch()
    invalid_annulled["questions"][0]["answer_key_status"] = "annulled"
    malformed.append(invalid_annulled)
    for batch in malformed:
        assert client.post("/api/v1/ingestion/qc-builder", json=batch).status_code == 422
    with sqlite3.connect(client.app.state.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM import_batch").fetchone()[0] == 0


def test_later_annulled_key_supersedes_final_for_new_attempts_only(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "key-history.sqlite", project_root=ROOT))
    first_batch = client.post("/api/v1/ingestion/qc-builder", json=sample_batch()).json()
    client.post(f"/api/v1/ingestion/batches/{first_batch['batch_id']}/review", json={
        "reviewer": "operator-a", "decisions": [{"external_id": "SYN-Q-1", "decision": "accepted",
        "reason": "Synthetic final key checked", "resolved_reasons": ["answer_key_requires_independent_review"]}],
    }).raise_for_status()
    client.post(f"/api/v1/ingestion/batches/{first_batch['batch_id']}/promote", json={"confirm": True}).raise_for_status()
    canonical_question_id = client.get("/api/v1/question-bank/questions").json()["items"][0]["question_id"]
    first_session = client.post("/api/v1/sessions", json={"question_ids": [canonical_question_id]}).json()
    first_item = client.get(f"/api/v1/sessions/{first_session['session_id']}/next").json()
    first_attempt = client.post(f"/api/v1/sessions/{first_session['session_id']}/attempts", json={
        "session_item_id": first_item["session_item_id"], "final_response": "B", "confidence": 4,
    }).json()
    assert first_attempt["correctness"] == 1.0

    with sqlite3.connect(client.app.state.db_path) as conn:
        original_key_id = conn.execute("SELECT answer_key_id FROM answer_key WHERE status='final'").fetchone()[0]
    annulled = sample_batch()
    annulled["questions"][0]["answer_key"] = None
    annulled["questions"][0]["answer_key_status"] = "annulled"
    annulled["questions"][0]["answer_key_provenance"] = {
        "authority": "official_document", "document_sha256": "b" * 64,
        "published_at": "2025-12-31T23:45:00Z", "supersedes_key_id": original_key_id,
        "locator": "synthetic-annulment-document",
    }
    next_batch = client.post("/api/v1/ingestion/qc-builder", json=annulled).json()
    client.post(f"/api/v1/ingestion/batches/{next_batch['batch_id']}/review", json={
        "reviewer": "operator-b", "decisions": [{"external_id": "SYN-Q-1", "decision": "accepted",
        "reason": "Synthetic annulment document checked", "resolved_reasons": ["answer_key_requires_independent_review"]}],
    }).raise_for_status()
    client.post(f"/api/v1/ingestion/batches/{next_batch['batch_id']}/promote", json={"confirm": True}).raise_for_status()

    second_session = client.post("/api/v1/sessions", json={"question_ids": [canonical_question_id]}).json()
    second_item = client.get(f"/api/v1/sessions/{second_session['session_id']}/next").json()
    second_attempt = client.post(f"/api/v1/sessions/{second_session['session_id']}/attempts", json={
        "session_item_id": second_item["session_item_id"], "final_response": None, "confidence": 3,
    }).json()
    assert second_attempt["answer_key_status"] == "annulled"
    assert second_attempt["correctness"] is None
    original_snapshot = client.get(f"/api/v1/sessions/{first_session['session_id']}/results").json()["items"][0]
    assert original_snapshot["scoring_snapshot"]["answer_key_status"] == "final"
    with sqlite3.connect(client.app.state.db_path) as conn:
        assert conn.execute("SELECT supersedes_key_id FROM answer_key WHERE status='annulled'").fetchone()[0] == original_key_id
        assert conn.execute("SELECT published_at FROM answer_key WHERE status='annulled'").fetchone()[0] == "2025-12-31T23:45:00.000000Z"


def test_unresolved_media_hash_alone_remains_quarantined(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "media-hash.sqlite", project_root=ROOT))
    batch = sample_batch()
    batch["questions"][0]["media_hashes"] = ["A" * 64]
    staged = client.post("/api/v1/ingestion/qc-builder", json=batch).json()
    assert staged["needs_review"] == 1
    with sqlite3.connect(client.app.state.db_path) as conn:
        reasons = json.loads(conn.execute("SELECT errors_json FROM ingestion_record").fetchone()[0])
    assert "source_media_requires_review" in reasons


def test_replayed_batch_is_idempotent_but_keeps_each_raw_observation(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "replay.sqlite", project_root=ROOT))
    batch = sample_batch()
    first = client.post("/api/v1/ingestion/qc-builder", json=batch).json()
    replay = client.post("/api/v1/ingestion/qc-builder", json=batch).json()
    assert first["batch_id"] == replay["batch_id"]
    assert first["record_ids"] == replay["record_ids"]
    assert first["observation_id"] != replay["observation_id"]
    with sqlite3.connect(client.app.state.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM ingestion_record").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM source_observation").fetchone()[0] == 2


def test_identity_preserves_case_and_uses_media_content_hash_not_locator():
    question = {"type": "single_choice", "stem": "A lei é válida?", "stimulus": None,
                "options": [{"label": "A", "text": "ABC"}, {"label": "B", "text": "Não"}],
                "media_refs": ["https://example.invalid/a.png"]}
    changed_case = {**question, "options": [{"label": "A", "text": "abc"}, {"label": "B", "text": "Não"}]}
    same_content_different_locator = {**question, "media_refs": ["https://example.invalid/b.png"]}
    media_content_changed = {**question, "media_hashes": ["b" * 64]}
    assert _question_identity(question) != _question_identity(changed_case)
    assert _question_identity(question) == _question_identity(same_content_different_locator)
    assert _question_identity(question) != _question_identity(media_content_changed)


def test_identity_normalizes_media_hash_hex_case():
    question = {"type": "single_choice", "stem": "same", "stimulus": None, "options": [],
                "media_hashes": ["AB" * 32]}
    assert _question_identity(question) == _question_identity({**question, "media_hashes": ["ab" * 32]})


def test_hre_rank_is_budgeted_cached_and_never_promotes_candidate_links(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "hre.sqlite", project_root=ROOT))
    original = sample_batch()
    original["questions"][0]["answer_key_status"] = "unknown"
    original["questions"][0]["answer_key"] = None
    original["questions"][0]["answer_key_provenance"] = None
    first = client.post("/api/v1/ingestion/qc-builder", json=original).json()
    client.post(f"/api/v1/ingestion/batches/{first['batch_id']}/promote", json={"confirm": True}).raise_for_status()

    incoming = sample_batch()
    incoming["questions"][0]["external_id"] = "SYN-Q-2"
    incoming["questions"][0]["answer_key_status"] = "unknown"
    incoming["questions"][0]["answer_key"] = None
    incoming["questions"][0]["answer_key_provenance"] = None
    staged = client.post("/api/v1/ingestion/qc-builder", json=incoming).json()
    record_id = staged["record_ids"][0]
    result = client.post(f"/api/v1/ingestion/records/{record_id}/hre-rank", json={"candidate_budget": 10}).json()
    assert result["status"] == "manual_review"
    assert result["cache_hit"] is False
    assert result["suggestions"][0]["score"] == 1.0
    replay = client.post(f"/api/v1/ingestion/records/{record_id}/hre-rank", json={"candidate_budget": 10}).json()
    assert replay["cache_hit"] is True
    assert replay["run_id"] != result["run_id"]
    with sqlite3.connect(client.app.state.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM hre_run WHERE record_id=?", (record_id,)).fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM hre_match_cache").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM source_question_link WHERE external_id='SYN-Q-2'").fetchone()[0] == 0


def test_hre_prioritizes_exact_identity_before_applying_candidate_budget(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "hre-budget.sqlite", project_root=ROOT))
    incoming = sample_batch()
    incoming["questions"][0]["answer_key_status"] = "unknown"
    incoming["questions"][0]["answer_key"] = None
    incoming["questions"][0]["answer_key_provenance"] = None
    target_hash = _question_identity(incoming["questions"][0])
    target_question_id = f"q-{target_hash[:32]}"

    noise = None
    for index in range(100):
        candidate_batch = sample_batch()
        candidate = candidate_batch["questions"][0]
        candidate["external_id"] = f"NOISE-{index}"
        candidate["number"] = str(index + 1)
        candidate["stem"] = f"Unrelated synthetic question {index}?"
        candidate["answer_key_status"] = "unknown"
        candidate["answer_key"] = None
        candidate["answer_key_provenance"] = None
        candidate_id = f"q-{_question_identity(candidate)[:32]}"
        if candidate_id < target_question_id:
            noise = candidate_batch
            break
    assert noise is not None
    staged_noise = client.post("/api/v1/ingestion/qc-builder", json=noise).json()
    client.post(f"/api/v1/ingestion/batches/{staged_noise['batch_id']}/promote", json={"confirm": True}).raise_for_status()

    exact_candidate = sample_batch()
    exact_candidate["questions"][0]["external_id"] = "EXACT-CANDIDATE"
    exact_candidate["questions"][0]["number"] = "98"
    exact_candidate["questions"][0]["answer_key_status"] = "unknown"
    exact_candidate["questions"][0]["answer_key"] = None
    exact_candidate["questions"][0]["answer_key_provenance"] = None
    staged_exact = client.post("/api/v1/ingestion/qc-builder", json=exact_candidate).json()
    client.post(f"/api/v1/ingestion/batches/{staged_exact['batch_id']}/promote", json={"confirm": True}).raise_for_status()

    target = sample_batch()
    target["questions"][0]["external_id"] = "TARGET-SOURCE"
    target["questions"][0]["number"] = "99"
    target["questions"][0]["answer_key_status"] = "unknown"
    target["questions"][0]["answer_key"] = None
    target["questions"][0]["answer_key_provenance"] = None
    staged_target = client.post("/api/v1/ingestion/qc-builder", json=target).json()
    ranked = client.post(
        f"/api/v1/ingestion/records/{staged_target['record_ids'][0]}/hre-rank",
        json={"candidate_budget": 1},
    ).json()
    assert ranked["candidates_scored"] == 1
    assert ranked["suggestions"][0]["question_id"] == target_question_id


def test_cross_exam_recurrence_and_option_identity_are_preserved(tmp_path):
    client = TestClient(create_app(database_path=tmp_path / "identity.sqlite", project_root=ROOT))
    batches = []
    for exam_id, year, stimulus, reorder in [
        ("exam-one", 2025, None, False),
        ("exam-two", 2024, None, True),
        ("exam-three", 2023, "A new shared passage.", False),
    ]:
        batch = sample_batch()
        batch["exam"]["external_id"] = exam_id
        batch["exam"]["year"] = year
        batch["questions"][0]["stimulus"] = stimulus
        batch["questions"][0]["answer_key_status"] = "unknown"
        batch["questions"][0]["answer_key"] = None
        batch["questions"][0]["answer_key_provenance"] = None
        if reorder:
            batch["questions"][0]["options"] = [
                {"label": "A", "text": "4", "position": 0},
                {"label": "B", "text": "3", "position": 1},
            ]
            batch["questions"][0]["answer_key"] = None
        staged = client.post("/api/v1/ingestion/qc-builder", json=batch).json()
        client.post(f"/api/v1/ingestion/batches/{staged['batch_id']}/promote", json={"confirm": True})
        batches.append(staged["batch_id"])

    with __import__("sqlite3").connect(tmp_path / "identity.sqlite") as conn:
        exam_questions = dict(conn.execute(
            """SELECT json_extract(e.metadata_json, '$.external_id'), o.question_id
               FROM question_occurrence o JOIN exam_form f ON f.form_id=o.form_id
               JOIN exam e ON e.exam_id=f.exam_id"""))
        occurrences = conn.execute("SELECT COUNT(*) FROM question_occurrence").fetchone()[0]
    assert exam_questions["exam-one"] == exam_questions["exam-two"]
    assert exam_questions["exam-one"] != exam_questions["exam-three"]
    assert occurrences == 3  # recurrence remains attached to each distinct exam form

    bank = client.get("/api/v1/question-bank/questions?limit=20").json()["items"]
    recurring_id = next(q["question_id"] for q in bank if q["stimulus"] == [])
    multi = client.post("/api/v1/sessions", json={"question_ids": [recurring_id]})
    assert multi.status_code == 422  # client must choose which exam occurrence to practice
