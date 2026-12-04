from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.parser import parse_file


class ParserTest(unittest.TestCase):
    def test_parse_old_sample(self):
        sample = ROOT / "samples" / "example_question.html"
        questions = parse_file(sample, top_comments=2)
        self.assertEqual(len(questions), 1)
        q = questions[0]
        self.assertEqual(q.question_id, "Q9999999")
        self.assertEqual(q.year, 2026)
        self.assertEqual(q.board, "BANCA TESTE")
        self.assertEqual(q.organization, "ÓRGÃO TESTE")
        self.assertEqual(q.exam, "Prova de Exemplo")
        self.assertEqual(q.discipline, "Informática")
        self.assertEqual(q.topics, ["Banco de Dados", "SQL"])
        self.assertEqual(q.correct_answer, "A")
        self.assertEqual(len(q.alternatives), 3)
        self.assertTrue(q.alternatives[0].is_correct)
        self.assertEqual(len(q.comments), 2)
        self.assertEqual(q.comments[0].votes, 31)

    def test_parse_2026_rendered_ui(self):
        sample = ROOT / "samples" / "qconcursos_2026_rendered_fixture.html"
        questions = parse_file(sample, top_comments=2)
        self.assertEqual(len(questions), 1)
        q = questions[0]
        self.assertEqual(q.question_id, "Q9999999")
        self.assertEqual(q.year, 2026)
        self.assertEqual(q.board, "VUNESP")
        self.assertEqual(q.organization, "ÓRGÃO TESTE")
        self.assertEqual(q.discipline, "Direito Administrativo")
        self.assertEqual(q.topics, ["Atos administrativos"])
        self.assertEqual(q.correct_answer, "C")
        self.assertEqual(q.selected_answer, "B")
        self.assertFalse(q.answered_correct)
        self.assertEqual([a.label for a in q.alternatives], ["A", "B", "C"])
        self.assertEqual(q.comments[0].votes, 25)
        self.assertEqual(q.comments[0].author, "Usuário Um")


if __name__ == "__main__":
    unittest.main()
