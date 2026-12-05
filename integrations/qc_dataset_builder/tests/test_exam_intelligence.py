from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.db import open_db, upsert_many
from qc_dataset.exam_intelligence import build_question_batches, sync_to_exam_intelligence
from qc_dataset.models import Alternative, Comment, Question


class ExamIntelligenceBridgeTests(unittest.TestCase):
    def setUp(self):
        self.db = Path(self._testMethodName + ".sqlite")
        self.conn = open_db(self.db)
        question = Question(
            "LOCAL-001", source_url="https://example.invalid/exam/1", board="VUNESP",
            year=2026, exam="Concurso sintético", discipline="Direito",
            statement="Enunciado sintético", correct_answer="B", official_key_status="official",
            selected_answer="A", answered_correct=False,
            alternatives=[Alternative("A", "Opção A"), Alternative("B", "Opção B")],
            topics=["Direito Administrativo"], comments=[Comment("Comentário que não deve ser enviado")],
            content_hash="abc123",
        )
        upsert_many(self.conn, [question])

    def tearDown(self):
        self.conn.close()
        self.db.unlink(missing_ok=True)

    def test_payload_preserves_official_question_provenance_but_not_comments_or_attempts(self):
        batch = build_question_batches(self.conn)[0]
        record = batch["questions"][0]
        self.assertEqual(batch["schema_version"], 1)
        self.assertEqual(record["external_id"], "LOCAL-001")
        self.assertEqual(record["number"], 1)
        self.assertIn("source_question_number_unavailable", record["needs_review_reasons"])
        self.assertEqual(record["answer_key"], "B")
        self.assertEqual(record["source_hash"], "abc123")
        self.assertEqual(record["options"][1]["label"], "B")
        self.assertNotIn("selected_answer", record)
        self.assertNotIn("comments", record)
        self.assertEqual(batch["source"]["rights_status"], "unknown")
        self.assertFalse(batch["source"]["redistribution_allowed"])
        self.assertIsNone(record["answer_key_provenance"])

    def test_explicit_source_question_number_is_preserved(self):
        upsert_many(self.conn, [Question("LOCAL-001", statement="Enunciado sintético", exam_question_number="42",
                                          exam_role="Analyst", exam_date="2026-01-01", exam_form_code="B")])
        batch = build_question_batches(self.conn)[0]
        record = batch["questions"][0]
        self.assertEqual(record["number"], "42")
        self.assertEqual(batch["exam"]["role"], "Analyst")
        self.assertEqual(batch["exam"]["exam_date"], "2026-01-01")
        self.assertEqual(batch["exam"]["form_code"], "B")
        self.assertNotIn("source_question_number_unavailable", record["needs_review_reasons"])
        self.assertNotIn("exam_role_unavailable", record["needs_review_reasons"])
        self.assertNotIn("exam_date_unavailable", record["needs_review_reasons"])
        self.assertNotIn("exam_form_unavailable", record["needs_review_reasons"])

    def test_exam_identity_is_shared_across_distinct_booklet_forms(self):
        upsert_many(self.conn, [
            Question("LOCAL-001", board="VUNESP", organization="Agency", exam="Police",
                     year=2026, exam_question_number="1", exam_role="Analyst", exam_date="2026-01-01",
                     exam_form_code="A", statement="First form"),
            Question("LOCAL-002", board="VUNESP", organization="Agency", exam="Police",
                     year=2026, exam_question_number="1", exam_role="Analyst", exam_date="2026-01-01",
                     exam_form_code="B", statement="Second form"),
        ])
        batches = build_question_batches(self.conn)
        self.assertEqual(len(batches), 2)
        self.assertEqual(batches[0]["exam"]["external_id"], batches[1]["exam"]["external_id"])
        self.assertNotEqual(batches[0]["exam"]["form_code"], batches[1]["exam"]["form_code"])

    def test_ce_type_requires_semantic_labels_and_text(self):
        batch = build_question_batches(self.conn)[0]
        record = batch["questions"][0]
        record["options"] = [{"label": "C", "text": "Certo"}, {"label": "E", "text": "Errado"}]
        self.assertEqual(__import__("qc_dataset.exam_intelligence", fromlist=["_question_type"])._question_type(record["options"]), ("true_false", False))
        record["options"] = [{"label": "C", "text": "Mercúrio"}, {"label": "E", "text": "Vênus"}]
        self.assertEqual(__import__("qc_dataset.exam_intelligence", fromlist=["_question_type"])._question_type(record["options"]), ("single_choice", True))

    def test_sync_rejects_non_loopback_targets(self):
        with self.assertRaisesRegex(ValueError, "somente API HTTP local"):
            sync_to_exam_intelligence(self.conn, "https://example.com")
        with self.assertRaisesRegex(ValueError, "somente API HTTP local"):
            sync_to_exam_intelligence(self.conn, "http://localhost:8123")

    def test_sync_posts_only_to_local_ingestion_endpoint(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return b'{"status":"staged"}'

        class Opener:
            request = None

            def open(self, request, timeout):
                self.request = request
                return Response()

        opener = Opener()
        with patch("qc_dataset.exam_intelligence.urllib.request.build_opener", return_value=opener):
            result = sync_to_exam_intelligence(self.conn, "http://127.0.0.1:8123")

        self.assertEqual(result["batches"], 1)
        request = opener.request
        self.assertEqual(request.full_url, "http://127.0.0.1:8123/api/v1/ingestion/qc-builder")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertNotIn("comments", sent["questions"][0])


if __name__ == "__main__":
    unittest.main()
