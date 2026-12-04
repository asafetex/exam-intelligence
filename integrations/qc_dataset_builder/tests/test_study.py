import json
import hashlib
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.cli import build_parser, cmd_backup, cmd_export_study, cmd_study
from qc_dataset.db import open_db, record_study_attempt, select_study_questions, stats, study_stats, upsert_many
from qc_dataset.models import Alternative, Question


class StudyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "study.sqlite"
        self.conn = open_db(self.db_path)
        self.questions = [
            Question("Q1", board="VUNESP", discipline="Português", statement="Questão 1",
                     correct_answer="B", topics=["Gramática"], alternatives=[Alternative("A", "Errada"), Alternative("B", "Certa")]),
            Question("Q2", board="FGV", discipline="Direito", statement="Questão 2",
                     topics=["Constituição"], alternatives=[Alternative("A", "Primeira"), Alternative("B", "Segunda")]),
        ]
        upsert_many(self.conn, self.questions)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_legacy_db_gets_additive_append_only_table(self):
        self.assertTrue(self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='study_attempts'").fetchone())
        self.assertEqual(self.conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_study_stats_is_zero_safe_before_first_attempt(self):
        summary = study_stats(self.conn)
        self.assertEqual((summary["attempts"], summary["questions"], summary["correct"],
                          summary["incorrect"], summary["unknown"]), (0, 0, 0, 0, 0))

    def test_psychometric_readiness_uses_official_responses_and_never_claims_irt_ready(self):
        from qc_dataset.psychometrics import readiness_report
        report = readiness_report(self.conn)
        self.assertFalse(report["irt_calibration_ready"])
        self.assertEqual(report["official_response_history"]["attempts"], 0)
        record_study_attempt(self.conn, question_id="Q1", selected_answer="B", is_correct=True,
                             evaluation_source="official")
        record_study_attempt(self.conn, question_id="Q2", selected_answer="A", is_correct=False,
                             evaluation_source="self_assessed")
        report = readiness_report(self.conn)
        self.assertEqual(report["official_response_history"]["attempts"], 1)
        self.assertEqual(report["item_response_counts"],
                         [{"question_id": "Q1", "n_official": 1, "observed_accuracy": 1.0}])
        self.assertFalse(report["irt_calibration_ready"])

    def test_due_queue_includes_due_cards_but_excludes_future(self):
        upsert_many(self.conn, [Question("Q3", board="VUNESP", discipline="Português", statement="Questão nova")])
        self.conn.execute("INSERT INTO study_schedules(question_id,card_json,due_at) VALUES(?,?,?)",
                          ("Q1", "{}", (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()))
        self.conn.execute("INSERT INTO study_schedules(question_id,card_json,due_at) VALUES(?,?,?)",
                          ("Q2", "{}", (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()))
        rows = select_study_questions(self.conn, mode="due", count=10)
        self.assertEqual({r["question_id"] for r in rows}, {"Q1", "Q3"})

    def test_schedule_state_and_attempt_commit_together(self):
        with self.assertRaises(ValueError):
            record_study_attempt(self.conn, question_id="Q1", selected_answer="B", is_correct=True,
                evaluation_source="official", srs_rating=5, card_json="{}", due_at="2027-01-01T00:00:00+00:00")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM study_attempts").fetchone()[0], 0)
        record_study_attempt(self.conn, question_id="Q1", selected_answer="B", is_correct=True,
            evaluation_source="official", srs_rating=3, card_json='{"state":1}',
            due_at="2027-01-01T00:00:00+00:00")
        row = self.conn.execute("SELECT srs_rating,due_at FROM study_attempts").fetchone()
        schedule = self.conn.execute("SELECT card_json,due_at FROM study_schedules WHERE question_id='Q1'").fetchone()
        self.assertEqual(row[0], 3)
        self.assertEqual(schedule[0], '{"state":1}')
        self.assertEqual(schedule[1], row[1])

    def test_fsrs_adapter_serializes_card_and_due_time(self):
        from qc_dataset.study import next_review_state
        class FakeCard:
            def __init__(self, due=None):
                self.due = due or datetime(2027, 1, 2, tzinfo=timezone.utc)
            @classmethod
            def from_json(cls, _value):
                return cls()
            def to_json(self):
                return '{"card":"serialized"}'
        class FakeScheduler:
            def review_card(self, card, _rating, review_datetime=None):
                card.due = review_datetime + timedelta(days=2)
                return card, object()
        fake_fsrs = SimpleNamespace(Card=FakeCard, Rating=lambda value: value, Scheduler=FakeScheduler)
        with patch.dict(sys.modules, {"fsrs": fake_fsrs}):
            card_json, due_at = next_review_state(self.conn, "Q1", 3,
                now=datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(card_json, '{"card":"serialized"}')
        self.assertEqual(due_at, "2027-01-03T00:00:00.000+00:00")

    def test_vendored_fsrs_runs_without_pypi_install(self):
        from qc_dataset.study import fsrs_available, next_review_state
        self.assertTrue(fsrs_available())
        card_json, due_at = next_review_state(
            self.conn, "Q1", 3, now=datetime(2026, 11, 5, tzinfo=timezone.utc)
        )
        card = json.loads(card_json)
        self.assertIn("stability", card)
        self.assertIn("difficulty", card)
        self.assertEqual(datetime.fromisoformat(due_at).tzinfo, timezone.utc)

    def test_study_export_is_atomic_jsonl_and_excludes_question_body(self):
        record_study_attempt(self.conn, question_id="Q1", selected_answer="B", is_correct=True,
                             evaluation_source="official")
        args = type("Args", (), {"db": self.db_path, "out": Path(self.tmp.name) / "history.jsonl"})
        self.assertEqual(cmd_export_study(args), 0)
        payload = json.loads(args.out.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(payload["question_id"], "Q1")
        self.assertNotIn("statement", payload)

    def test_backup_contains_consistent_database_manifest_and_assets(self):
        asset_root = Path(self.tmp.name) / "data"
        asset = asset_root / "assets" / "Q1" / "diagram.png"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"sample-image")
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        self.conn.execute("INSERT INTO images(question_id,ordinal,url,local_path,sha256) VALUES(?,?,?,?,?)",
                          ("Q1", 1, "https://example.test/diagram.png", "assets/Q1/diagram.png", digest))
        self.conn.commit()
        archive_path = Path(self.tmp.name) / "bank.zip"
        args = type("Args", (), {"db": self.db_path, "out": archive_path, "asset_root": asset_root})
        self.assertEqual(cmd_backup(args), 0)
        with zipfile.ZipFile(archive_path) as archive:
            self.assertIn("database.sqlite", archive.namelist())
            self.assertEqual(archive.read("assets/Q1/diagram.png"), b"sample-image")
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["assets"][0]["sha256"], digest)
            db_file = Path(self.tmp.name) / "restored.sqlite"
            db_file.write_bytes(archive.read("database.sqlite"))
        restored = sqlite3.connect(db_file)
        try:
            self.assertEqual(restored.execute("SELECT COUNT(*) FROM questions").fetchone()[0], 2)
        finally:
            restored.close()

    def test_backup_fails_closed_when_asset_hash_differs(self):
        asset_root = Path(self.tmp.name) / "data"
        asset = asset_root / "assets" / "broken.png"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"tampered")
        self.conn.execute("INSERT INTO images(question_id,ordinal,url,local_path,sha256) VALUES(?,?,?,?,?)",
                          ("Q1", 1, "https://example.test/broken.png", "assets/broken.png", "0" * 64))
        self.conn.commit()
        from qc_dataset.backup import backup_database
        with self.assertRaisesRegex(ValueError, "SHA256"):
            backup_database(self.conn, Path(self.tmp.name) / "bad.zip", asset_root=asset_root)
        self.assertFalse((Path(self.tmp.name) / "bad.zip").exists())

    def test_append_attempts_never_changes_imported_answer(self):
        first = record_study_attempt(self.conn, question_id="Q1", selected_answer="A",
            is_correct=False, evaluation_source="official", confidence=4, duration_seconds=9.2,
            error_type="attention", session_id="session")
        second = record_study_attempt(self.conn, question_id="Q1", selected_answer="B",
            is_correct=True, evaluation_source="official", confidence=3, duration_seconds=4)
        self.assertNotEqual(first, second)
        self.assertEqual(self.conn.execute("SELECT correct_answer FROM questions WHERE question_id='Q1'").fetchone()[0], "B")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM study_attempts WHERE question_id='Q1'").fetchone()[0], 2)
        self.assertEqual(self.conn.execute("SELECT selected_answer FROM study_attempts WHERE attempt_id=?", (first,)).fetchone()[0], "A")

    def test_validation_rejects_confidence_and_source_errors(self):
        for kwargs in ({"confidence": 6}, {"evaluation_source": "guessed"}):
            values = dict(question_id="Q1", selected_answer="A", is_correct=None,
                          evaluation_source="unknown", confidence=None)
            values.update(kwargs)
            with self.assertRaises(ValueError):
                record_study_attempt(self.conn, **values)
        self.assertEqual(study_stats(self.conn)["attempts"], 0)

    def test_filters_unseen_errors_and_exclusions(self):
        rows = select_study_questions(self.conn, board="VUNESP", topic="gram", count=10, mode="unseen")
        self.assertEqual([r["question_id"] for r in rows], ["Q1"])
        record_study_attempt(self.conn, question_id="Q1", selected_answer="A", is_correct=False,
                             evaluation_source="official", error_type="knowledge")
        self.assertEqual([r["question_id"] for r in select_study_questions(self.conn, mode="errors")], ["Q1"])
        self.assertEqual(select_study_questions(self.conn, mode="random", exclude=["Q1", "Q2"]), [])

    def test_study_stats_uses_unknown_and_failure_denominators(self):
        record_study_attempt(self.conn, question_id="Q1", selected_answer="A", is_correct=True, evaluation_source="official")
        record_study_attempt(self.conn, question_id="Q2", selected_answer="B", is_correct=False,
                             evaluation_source="self_assessed", error_type="guess")
        record_study_attempt(self.conn, question_id="Q2", selected_answer=None, is_correct=None, evaluation_source="unknown")
        summary = study_stats(self.conn)
        self.assertEqual((summary["attempts"], summary["questions"], summary["correct"], summary["incorrect"], summary["unknown"]), (3, 2, 1, 1, 1))
        self.assertEqual(summary["error_types"], [{"error_type": "guess", "n": 1}])

    def test_cli_self_assessment_is_separate_from_official_answer(self):
        args = build_parser().parse_args(["--db", str(self.db_path), "study", "--board", "VUNESP", "--mode", "random", "--count", "1"])
        answers = iter(["A", "4", "2"])
        with patch("builtins.input", side_effect=lambda _prompt: next(answers)):
            self.assertEqual(cmd_study(args), 0)
        row = self.conn.execute("SELECT selected_answer,is_correct,evaluation_source,confidence,error_type FROM study_attempts").fetchone()
        self.assertEqual(tuple(row), ("A", 0, "official", 4, "attention"))
        self.assertEqual(self.conn.execute("SELECT correct_answer FROM questions WHERE question_id='Q1'").fetchone()[0], "B")

    def test_unofficial_answer_is_never_auto_graded(self):
        with self.conn:
            self.conn.execute("UPDATE questions SET community_answer='A', community_confidence='PROVISIONAL' WHERE question_id='Q2'")
        args = build_parser().parse_args(["--db", str(self.db_path), "study", "--board", "FGV", "--count", "1"])
        answers = iter(["A", "5", "", ""])
        with patch("builtins.input", side_effect=lambda _prompt: next(answers)):
            self.assertEqual(cmd_study(args), 0)
        attempt = self.conn.execute("SELECT is_correct,evaluation_source FROM study_attempts").fetchone()
        self.assertEqual(tuple(attempt), (None, "unknown"))

    def test_keyboard_interrupt_exits_cleanly_and_keeps_database_openable(self):
        args = build_parser().parse_args(["--db", str(self.db_path), "study", "--board", "VUNESP", "--count", "1"])
        with patch("builtins.input", side_effect=KeyboardInterrupt):
            self.assertEqual(cmd_study(args), 130)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM study_attempts").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_study_history_survives_reopen(self):
        record_study_attempt(self.conn, question_id="Q1", selected_answer="B", is_correct=True,
                             evaluation_source="official")
        self.conn.close()
        self.conn = open_db(self.db_path)
        self.assertEqual(study_stats(self.conn)["attempts"], 1)
        self.assertEqual(stats(self.conn)["questions"], 2)


if __name__ == "__main__":
    unittest.main()
