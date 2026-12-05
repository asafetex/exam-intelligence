import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.db import open_db, upsert_many
from qc_dataset.vunesp_pdf import build_questions, parse_answer_key, parse_questions, reconcile_exact_questions


QUESTIONS = """CADERNO DE QUESTOES
1. Primeira questao de exemplo?
(A) Alternativa um.
(B) Alternativa dois.
(C) Alternativa tres.
(D) Alternativa quatro.
2. Segunda questao de exemplo?
A) Resposta alfa.
B) Resposta beta.
C) Resposta gama.
D) Resposta delta.
"""
KEY = """GABARITO OFICIAL
01 - B
02 - D
"""
MULTI_VERSION_KEY = """GABARITO OFICIAL
VERSÃO 1
1 - A 2 - B
VERSÃO 2
1 - C 2 - D
"""


class VunespPdfTest(unittest.TestCase):
    def test_parse_numbered_questions_and_four_choices(self):
        questions = parse_questions(QUESTIONS)
        self.assertEqual([q["number"] for q in questions], [1, 2])
        self.assertEqual([a["label"] for a in questions[0]["alternatives"]], list("ABCD"))

    def test_answer_key_is_bound_by_question_number(self):
        self.assertEqual(parse_answer_key(KEY), {1: "B", 2: "D"})

    def test_multi_version_key_requires_explicit_selection(self):
        with self.assertRaisesRegex(ValueError, "--key-version"):
            parse_answer_key(MULTI_VERSION_KEY)
        self.assertEqual(parse_answer_key(MULTI_VERSION_KEY, version="1"), {1: "A", 2: "B"})
        self.assertEqual(parse_answer_key(MULTI_VERSION_KEY, version="2"), {1: "C", 2: "D"})

    def test_builds_provenanced_official_questions(self):
        questions, report = build_questions(QUESTIONS, KEY, exam_id="PMESP", year=2026,
            booklet="T1", source_url="https://www.vunesp.com.br/PMES2601",
            question_file="caderno.pdf", key_file="gabarito.pdf", discipline="Conhecimentos Gerais",
            exam_role="Soldado", exam_date="2026-03-01")
        self.assertEqual(report["questions"], 2)
        self.assertEqual(questions[0].question_id, "VUNESP-PMESP-T1-001")
        self.assertEqual(questions[0].correct_answer, "B")
        self.assertTrue(next(a for a in questions[0].alternatives if a.label == "B").is_correct)
        self.assertEqual(questions[0].source_file, "caderno.pdf;gabarito.pdf")
        self.assertEqual((questions[0].exam_question_number, questions[0].exam_role,
                          questions[0].exam_date, questions[0].exam_form_code),
                         ("1", "Soldado", "2026-03-01", "T1"))

    def test_mismatched_question_and_key_cancels_import(self):
        with self.assertRaisesRegex(ValueError, "não conferem"):
            build_questions(QUESTIONS, "GABARITO OFICIAL\n01 - A\n", exam_id="PMESP", year=2026,
                booklet="T1", source_url="https://www.vunesp.com.br/PMES2601",
                question_file="caderno.pdf", key_file="gabarito.pdf")

    def test_nonsequential_question_numbers_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "não é contínua"):
            parse_questions(QUESTIONS.replace("2. Segunda", "3. Segunda"))


    def test_item_number_after_running_footer_and_two_column_read_order(self):
        text = """PROVA PREAMBULAR
1. First question?
(A) One.
(B) Two.
(C) Three.
(D) Four.
2. Second question?
(A) One.
(B) Two.
(C) Three.
(D) Four.
Confidencial até o momento da aplicação.3. Third question?
(A) One.
(B) Two.
(C) Three.
(D) Four.
"""
        self.assertEqual([q["number"] for q in parse_questions(text)], [1, 2, 3])

    def test_nonsequential_pdf_reading_order_is_sorted_by_printed_number(self):
        text = QUESTIONS.replace("1. Primeira", "2. Primeira").replace("2. Segunda", "1. Segunda")
        parsed = parse_questions(text)
        self.assertEqual([q["number"] for q in parsed], [1, 2])

    def test_identical_question_in_a_new_exam_keeps_its_own_occurrence_id(self):
        conn = open_db(":memory:")
        try:
            first, _ = build_questions(QUESTIONS, KEY, exam_id="EXAM2025", year=2025,
                booklet="T1", source_url="https://www.vunesp.com.br/EXAM2025",
                question_file="old.pdf", key_file="old-key.pdf")
            next_exam, _ = build_questions(QUESTIONS, KEY, exam_id="EXAM2026", year=2026,
                booklet="T1", source_url="https://www.vunesp.com.br/EXAM2026",
                question_file="new.pdf", key_file="new-key.pdf")
            upsert_many(conn, first)
            report = reconcile_exact_questions(conn, next_exam)
            self.assertEqual(next_exam[0].question_id, "VUNESP-EXAM2026-T1-001")
            self.assertEqual(len(report["exact_matches_preserved_as_occurrences"]), 2)
            upsert_many(conn, next_exam)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(DISTINCT year) FROM questions").fetchone()[0], 2)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
