import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.cebraspe_pdf import build_questions, parse_answer_key, parse_items
from qc_dataset.db import open_db, upsert_many, record_study_attempt


KEY = """GABARITOS OFICIAIS DEFINITIVOS
CARGO 16: AGENTE DE POL\u00cdCIA FEDERAL
Item: 1 2 3
Gabarito: C E X
"""
ITEMS = """CEBRASPE - PF - Edital 2025
1
Na improbidade administrativa, a configura\u00e7\u00e3o do ato exige dolo espec\u00edfico.
2
Os atos administrativos s\u00e3o sempre irrevog\u00e1veis.
3
O item foi posteriormente anulado.
"""


class CebraspePdfTest(unittest.TestCase):
    def test_answer_key_parses_true_false_and_annulled_items(self):
        self.assertEqual(parse_answer_key(KEY, cargo="Agente de Pol\u00edcia Federal"), {1: "C", 2: "E", 3: "X"})

    def test_answer_key_parses_compact_concatenated_rows(self):
        compact = """CARGO: POLICIAL RODOVI\u00c1RIO FEDERAL
Item910111213
GabaritoCEXEC
"""
        self.assertEqual(parse_answer_key(compact, cargo="Policial Rodovi\u00e1rio Federal"),
                         {9: "C", 10: "E", 11: "X", 12: "E", 13: "C"})

    def test_selects_matching_cargo_and_rejects_a_mismatched_one(self):
        mixed = """CARGO 1: DELEGADO DE POL\u00cdCIA FEDERAL
Item: 1
Gabarito: E
CARGO 16: AGENTE DE POL\u00cdCIA FEDERAL
Item: 1
Gabarito: C
"""
        self.assertEqual(parse_answer_key(mixed, cargo="Agente de Pol\u00edcia Federal"), {1: "C"})
        with self.assertRaisesRegex(ValueError, "N\u00e3o encontrei o cargo"):
            parse_answer_key(mixed, cargo="Escriv\u00e3o de Pol\u00edcia Federal")

    def test_cargo_selection_ignores_diacritics(self):
        mixed = "CARGO 1: AGENTE DE POLICIA FEDERAL\nItem: 1 2 3\nGabarito: C E X\n"
        self.assertEqual(parse_answer_key(mixed, cargo="Agente de Pol" + chr(237) + "cia Federal"),
                         {1: "C", 2: "E", 3: "X"})

    def test_builds_independent_occurrences_and_preserves_annulled_status(self):
        questions, report = build_questions(ITEMS, KEY, exam_id="PF25", year=2025,
            cargo="Agente de Pol\u00edcia Federal", booklet="001-01",
            source_url="https://www.cebraspe.org.br/concursos/pf_25",
            question_file="caderno.pdf", key_file="gabarito.pdf", exam_date="2025-07-27")
        self.assertEqual(len(questions), 3)
        self.assertEqual(questions[0].correct_answer, "C")
        self.assertEqual(questions[0].official_key_status, "official")
        self.assertEqual((questions[0].exam_question_number, questions[0].exam_role,
                          questions[0].exam_date, questions[0].exam_form_code),
                         ("1", "Agente de Pol\u00edcia Federal", "2025-07-27", "001-01"))
        self.assertIsNone(questions[2].correct_answer)
        self.assertEqual(questions[2].official_key_status, "annulled")
        self.assertEqual(questions[2].alternatives[0].is_correct, None)
        self.assertEqual(report["annulled_items"], 1)

    def test_item_parser_accepts_nonsequential_pdf_reading_order(self):
        text = "1\nPrimeiro item.\n3\nTerceiro item.\n2\nSegundo item.\n"
        parsed = parse_items(text, {1, 2, 3})
        self.assertEqual([item["number"] for item in parsed], [1, 2, 3])
        self.assertIn("Segundo item", parsed[1]["statement"])

    def test_item_parser_accepts_inline_accented_and_lowercase_statement_starts(self):
        text = "1 Na primeira hip\u00f3tese, o item est\u00e1 certo.\n2 \u00c9 incorreta a segunda afirma\u00e7\u00e3o.\n"
        parsed = parse_items(text, {1, 2})
        self.assertEqual([item["number"] for item in parsed], [1, 2])

    def test_annulled_official_key_is_not_graded_as_correct_or_wrong(self):
        questions, _ = build_questions(ITEMS, KEY, exam_id="PF25", year=2025,
            cargo="Agente de Pol\u00edcia Federal", booklet="001-01",
            source_url="https://www.cebraspe.org.br/concursos/pf_25",
            question_file="caderno.pdf", key_file="gabarito.pdf")
        conn = open_db(":memory:")
        try:
            upsert_many(conn, questions)
            record_study_attempt(conn, question_id=questions[2].question_id,
                selected_answer="C", is_correct=None, evaluation_source="unknown")
            row = conn.execute("SELECT correct_answer,official_key_status FROM questions WHERE question_id=?",
                               (questions[2].question_id,)).fetchone()
            attempt = conn.execute("SELECT is_correct,evaluation_source FROM study_attempts").fetchone()
            self.assertIsNone(row["correct_answer"])
            self.assertEqual(row["official_key_status"], "annulled")
            self.assertIsNone(attempt["is_correct"])
            self.assertEqual(attempt["evaluation_source"], "unknown")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
