"""Readiness diagnostics; deliberately does not invent IRT item parameters."""
from __future__ import annotations

import sqlite3


def readiness_report(conn: sqlite3.Connection) -> dict:
    bank = conn.execute("""SELECT COUNT(*) total,
        COALESCE(SUM(CASE WHEN correct_answer IS NOT NULL AND trim(correct_answer)<>'' THEN 1 ELSE 0 END),0) official_keyed,
        COALESCE(SUM(CASE WHEN official_key_status='annulled' THEN 1 ELSE 0 END),0) annulled
        FROM questions""").fetchone()
    attempts = conn.execute("""SELECT COUNT(*) n, COUNT(DISTINCT question_id) items,
        COALESCE(SUM(CASE WHEN is_correct=1 THEN 1 ELSE 0 END),0) correct,
        COALESCE(SUM(CASE WHEN is_correct=0 THEN 1 ELSE 0 END),0) incorrect
        FROM study_attempts WHERE evaluation_source='official' AND is_correct IS NOT NULL""").fetchone()
    by_item = conn.execute("""SELECT question_id,COUNT(*) n,
        SUM(CASE WHEN is_correct=1 THEN 1 ELSE 0 END) correct
        FROM study_attempts WHERE evaluation_source='official' AND is_correct IS NOT NULL
        GROUP BY question_id ORDER BY question_id""").fetchall()
    options = conn.execute("""SELECT COUNT(DISTINCT a.question_id) FROM alternatives a
        JOIN questions q ON q.question_id=a.question_id
        WHERE q.correct_answer IS NOT NULL AND trim(q.correct_answer)<>''""").fetchone()[0]
    reasons = []
    if bank["total"] == 0:
        reasons.append("Banco vazio: ainda não há itens para analisar.")
    if bank["official_keyed"] == 0:
        reasons.append("Não há itens com gabarito oficial para respostas avaliáveis.")
    if attempts["n"] == 0:
        reasons.append("Ainda não há tentativas oficiais registradas na tabela de estudo.")
    reasons.append("O histórico atual é de um perfil local; não há respostas de múltiplos participantes para calibrar discriminação IRT.")
    reasons.append("A dificuldade observada deste usuário pode ser resumida descritivamente, mas não será rotulada como parâmetro psicométrico do item.")
    return {
        "schema_version": "1.0",
        "status": "descriptive_only",
        "irt_calibration_ready": False,
        "bank": {"questions": bank["total"], "with_official_key": bank["official_keyed"],
                 "annulled_items": bank["annulled"],
                 "official_key_coverage": round(bank["official_keyed"] / bank["total"], 4) if bank["total"] else None,
                 "questions_with_alternatives": options},
        "official_response_history": {"attempts": attempts["n"], "questions_seen": attempts["items"],
                                      "correct": attempts["correct"], "incorrect": attempts["incorrect"],
                                      "questions_with_responses": len(by_item)},
        "item_response_counts": [{"question_id": row["question_id"], "n_official": row["n"],
                                  "observed_accuracy": round(row["correct"] / row["n"], 4)} for row in by_item],
        "limitations": reasons,
        "next_step": "Ampliar banco com fonte/licença documentada e acumular tentativas oficiais; manter métricas pessoais como descritivas.",
    }
