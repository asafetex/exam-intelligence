import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.db import open_db, upsert_many
from qc_dataset.models import Alternative, Question
from qc_dataset.webapp import create_server


class WebAppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "web.sqlite"
        self.conn = open_db(self.db_path)
        upsert_many(self.conn, [
            Question("Q1", board="VUNESP", discipline="Português", statement="<script>alert(1)</script>",
                     correct_answer="B", alternatives=[Alternative("A", "Um"), Alternative("B", "Dois")]),
            Question("Q2", board="FGV", discipline="Direito", statement="Questão sem oficial",
                     alternatives=[Alternative("A", "Alpha"), Alternative("B", "Beta")]),
            Question("Q3", board="CEBRASPE", discipline="Direito", statement="Item anulado",
                     official_key_status="annulled",
                     alternatives=[Alternative("C", "Certo"), Alternative("E", "Errado")]),
        ])
        self.conn.execute("UPDATE questions SET community_answer='A' WHERE question_id='Q2'")
        self.conn.execute("INSERT INTO comments(comment_key,question_id,rank,text) VALUES('c1','Q2',1,'Evidencia comunitaria')")
        self.conn.commit()
        self.server = create_server(self.db_path, asset_root=self.tmp.name, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.conn.close()
        self.tmp.cleanup()

    def request(self, path, payload=None, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.base + path, data=data, headers=headers or {}, method="POST" if data else "GET")
        with urlopen(request) as response:
            return response.status, json.loads(response.read())

    def test_question_list_does_not_expose_answers(self):
        _, response = self.request("/api/questions?mode=unseen")
        question = next(q for q in response["questions"] if q["question_id"] == "Q1")
        self.assertEqual([a["label"] for a in question["alternatives"]], ["A", "B"])
        self.assertNotIn("correct_answer", question)
        self.assertNotIn("community_answer", question)

    def test_community_answer_is_only_revealed_after_check_and_never_auto_graded(self):
        _, checked = self.request("/api/check", {"question_id": "Q2", "selected_answer": "A"})
        self.assertEqual(checked["community_answer"], "A")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM study_attempts").fetchone()[0], 0)
        _, saved = self.request("/api/attempt", {"question_id": "Q2", "selected_answer": "A", "self_assessed": None})
        self.assertIsNone(saved["correct"])
        self.assertEqual(saved["evaluation_source"], "unknown")

    def test_official_key_is_graded_server_side_and_append_only(self):
        _, saved = self.request("/api/attempt", {"question_id": "Q1", "selected_answer": "A", "self_assessed": True})
        self.assertFalse(saved["correct"])
        self.assertEqual(saved["evaluation_source"], "official")
        self.assertEqual(self.conn.execute("SELECT correct_answer FROM questions WHERE question_id='Q1'").fetchone()[0], "B")

    def test_annulled_official_item_is_never_graded_as_correct_or_wrong(self):
        _, checked = self.request("/api/check", {"question_id": "Q3", "selected_answer": "C"})
        self.assertIsNone(checked["official_answer"])
        self.assertEqual(checked["official_key_status"], "annulled")
        _, saved = self.request("/api/attempt", {"question_id": "Q3", "selected_answer": "C"})
        self.assertIsNone(saved["correct"])
        self.assertEqual(saved["evaluation_source"], "unknown")

    def test_remote_origin_is_rejected_and_script_text_is_not_rendered_as_html(self):
        with self.assertRaises(HTTPError) as error:
            self.request("/api/questions", headers={"Origin": "http://attacker.example"})
        self.assertEqual(error.exception.code, 403)
        _, response = self.request("/api/questions?mode=unseen")
        q = next(q for q in response["questions"] if q["question_id"] == "Q1")
        self.assertIn("<script>", q["statement"])


if __name__ == "__main__":
    unittest.main()
