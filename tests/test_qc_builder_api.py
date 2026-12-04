from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from exam_intelligence.api import create_app


def sample_batch(rights_status="user_authorized"):
    return {
        "schema_version": 0,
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
            "exam_date": None,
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
    assert staged["ready_for_review"] == 1
    batch_id = staged["batch_id"]
    assert client.get(f"/api/v1/ingestion/batches/{batch_id}").json()["records_by_status"] == {"staged": 1}

    promoted = client.post(f"/api/v1/ingestion/batches/{batch_id}/promote", json={"confirm": True}).json()
    assert promoted == {"batch_id": batch_id, "promoted": 1, "needs_review": 0}

    bank = client.get("/api/v1/question-bank/questions").json()["items"]
    assert len(bank) == 1
    assert "answer_key" not in bank[0]
    assert bank[0]["options"][1]["text"] == "4"
    assert bank[0]["stimulus"] == ["A short synthetic passage used by this question."]

    question_id = bank[0]["question_id"]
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
    assert attempt["answer_key_status"] == "final"
    result = client.get(f"/api/v1/sessions/{session['session_id']}/results").json()
    assert result["items"][0]["confidence"] == 4
    assert result["items"][0]["scoring_snapshot"]["answer_key_version"].startswith("final:")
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
    assert client.get("/api/v1/health").json()["schema_version"] == 5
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
        "reviewer": "local-operator", "decisions": [{"external_id": "SYN-Q-1", "decision": "accepted", "reason": "Synthetic fixture reviewed"}],
    })
    assert review.status_code == 200
    import sqlite3
    with sqlite3.connect(client.app.state.db_path) as conn:
        audit = conn.execute("SELECT reviewer, decision, reason FROM ingestion_review_event").fetchone()
    assert audit == ("local-operator", "accepted", "Synthetic fixture reviewed")
    promoted = client.post(f"/api/v1/ingestion/batches/{batch['batch_id']}/promote", json={"confirm": True})
    assert promoted.json()["promoted"] == 1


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
        if reorder:
            batch["questions"][0]["options"] = [
                {"label": "A", "text": "4", "position": 0},
                {"label": "B", "text": "3", "position": 1},
            ]
            batch["questions"][0]["answer_key"] = "A"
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
