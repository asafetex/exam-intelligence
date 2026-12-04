import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.db import open_db, upsert_many, select_study_questions
from qc_dataset.models import Question
from qc_dataset.taxonomy import classify_all, taxonomy_report


class TaxonomyTest(unittest.TestCase):
    def setUp(self):
        self.conn = open_db(":memory:")
        self.rules = ROOT / "config" / "taxonomy_rules.json"

    def tearDown(self):
        self.conn.close()

    def test_deterministic_atomic_taxonomy_and_cross_bank_last_exams_report(self):
        questions = [
            Question("Q19", year=2019, board="CEBRASPE", organization="Polícia Federal", exam="Concurso PF",
                     discipline="Direito Administrativo", statement="Na improbidade administrativa exige-se dolo específico do agente."),
            Question("Q21", year=2021, board="FGV", organization="Polícia Federal", exam="Concurso PF",
                     discipline="Direito Administrativo", statement="A configuração do ato de improbidade requer dolo específico."),
            Question("Q23", year=2023, board="VUNESP", organization="Polícia Federal", exam="Concurso PF",
                     discipline="Direito Administrativo", statement="Na improbidade administrativa, o prazo prescricional da pretensão sancionadora é contado conforme a lei."),
            Question("Q25", year=2025, board="FCC", organization="Polícia Federal", exam="Concurso PF",
                     discipline="Direito Administrativo", statement="O enunciado aborda um tema sem regra cadastrada."),
        ]
        upsert_many(self.conn, questions)
        result = classify_all(self.conn, self.rules)
        self.assertEqual(result["classified"], 4)
        row = self.conn.execute("SELECT subject,topic,subtopic,atomic_topic,rule_id,evidence FROM taxonomy_assignments WHERE question_id='Q19'").fetchone()
        self.assertEqual(tuple(row[:4]), ("Direito Administrativo", "Improbidade Administrativa", "Elemento subjetivo", "Dolo específico"))
        self.assertEqual(row["rule_id"], "adm.improbidade.dolo_especifico")
        self.assertEqual(row["evidence"], "dolo específico")
        selected = select_study_questions(self.conn, topic="Dolo específico", mode="random", count=10)
        self.assertEqual({x["question_id"] for x in selected}, {"Q19", "Q21"})

        report = taxonomy_report(self.conn, organization="Polícia Federal", last_exams=3)
        self.assertEqual(report["question_occurrences"], 3)
        self.assertEqual([x["year"] for x in report["selected_contests"]], [2025, 2023, 2021])
        atomic = report["dimensions"]["atomic_topic"]
        dolo = next(x for x in atomic["categories"] if x["label"] == "Dolo específico")
        self.assertEqual(dolo["questions"], 1)  # The 2019 occurrence is outside the selected window.
        self.assertEqual(dolo["boards"], ["FGV"])

    def test_source_labels_are_preserved_and_unmapped_questions_are_not_fabricated(self):
        upsert_many(self.conn, [Question("Q1", discipline="Direito Administrativo", statement="Sem tema reconhecido")])
        classify_all(self.conn, self.rules)
        row = self.conn.execute("SELECT subject,topic,subtopic,atomic_topic,classification_status FROM taxonomy_assignments WHERE question_id='Q1'").fetchone()
        self.assertEqual(row["subject"], "Direito Administrativo")
        self.assertIsNone(row["topic"])
        self.assertEqual(row["classification_status"], "source_labeled")


if __name__ == "__main__":
    unittest.main()
