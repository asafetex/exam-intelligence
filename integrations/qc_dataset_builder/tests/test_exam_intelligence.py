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
        self.assertEqual(batch["schema_version"], 0)
        self.assertEqual(record["external_id"], "LOCAL-001")
        self.assertEqual(record["answer_key"], "B")
        self.assertEqual(record["source_hash"], "abc123")
        self.assertEqual(record["options"][1]["label"], "B")
        self.assertNotIn("selected_answer", record)
        self.assertNotIn("comments", record)
        self.assertEqual(batch["source"]["rights_status"], "unknown")
        self.assertFalse(batch["source"]["redistribution_allowed"])

    def test_sync_rejects_non_loopback_targets(self):
        with self.assertRaisesRegex(ValueError, "somente API HTTP local"):
            sync_to_exam_intelligence(self.conn, "https://example.com")

    def test_sync_posts_only_to_local_ingestion_endpoint(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return b'{"status":"staged"}'

        with patch("qc_dataset.exam_intelligence.urllib.request.urlopen", return_value=Response()) as post:
            result = sync_to_exam_intelligence(self.conn, "http://127.0.0.1:8123")

        self.assertEqual(result["batches"], 1)
        request = post.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8123/api/v1/ingestion/qc-builder")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertNotIn("comments", sent["questions"][0])


if __name__ == "__main__":
    unittest.main()
