import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.db import open_db, upsert_many
from qc_dataset.models import Alternative, Question
from qc_dataset.similarity import similarity_report


class SimilarityReportTest(unittest.TestCase):
    def setUp(self):
        self.conn = open_db(":memory:")
        options = [Alternative("A", "Legalidade"), Alternative("B", "Impessoalidade")]
        upsert_many(self.conn, [
            Question("Q1", year=2020, board="VUNESP", exam="Prova A", discipline="Direito Administrativo",
                statement="A administração pública deve observar os princípios da legalidade e da impessoalidade.",
                alternatives=options, topics=["Atos administrativos"]),
            Question("Q2", year=2024, board="FGV", exam="Prova B", discipline="Direito Administrativo",
                statement="A administração pública deve observar os princípios da legalidade e da impessoalidade.",
                alternatives=[Alternative("B", "Impessoalidade"), Alternative("A", "Legalidade")],
                topics=["Atos Administrativos"]),
            Question("Q3", year=2025, board="FGV", exam="Prova C", discipline="Direito Administrativo",
                statement="A administração pública deve respeitar os princípios da legalidade e da impessoalidade.",
                alternatives=options, topics=["Atos administrativos"]),
            Question("Q4", year=2026, board="VUNESP", exam="Prova D", discipline="Direito Administrativo",
                statement="A competência administrativa é irrenunciável e deve ser exercida pelo órgão competente.",
                alternatives=options, topics=["Atos administrativos"]),
        ])

    def tearDown(self):
        self.conn.close()

    def test_reports_exact_similar_and_shared_topic_without_merging(self):
        report = similarity_report(self.conn)
        exact = next(group for group in report["identical_groups"]
                     if {x["question_id"] for x in group["occurrences"]} == {"Q1", "Q2"})
        self.assertEqual(exact["occurrence_count"], 2)
        self.assertEqual(exact["latest_year"], 2024)
        self.assertTrue(any({x["question_id"] for x in pair["occurrences"]} == {"Q1", "Q3"}
                            for pair in report["similar_candidates"]))
        cluster = next(group for group in report["similar_groups"]
                       if {x["question_id"] for x in group["occurrences"]} == {"Q1", "Q2", "Q3"})
        self.assertEqual(cluster["latest_year"], 2025)
        self.assertEqual(cluster["boards"], ["FGV", "VUNESP"])
        topic = next(group for group in report["same_topic_groups"] if group["topic"].lower() == "atos administrativos")
        self.assertEqual(topic["occurrence_count"], 4)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0], 4)

    def test_rejects_invalid_threshold(self):
        with self.assertRaisesRegex(ValueError, "entre 0 e 1"):
            similarity_report(self.conn, similar_threshold=1.5)


if __name__ == "__main__":
    unittest.main()
