"""Deterministic bank analytics and versioned knowledge documents.

Adapted from ETL query/knowledge_export.py and ingestion/chunker.py.
Question boundaries are preserved; community comments remain attributed evidence.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .runtime import atomic_json, atomic_text


def bank_report(conn, board=None):
    rows = conn.execute("SELECT * FROM questions WHERE (? IS NULL OR board=?) ORDER BY question_id",
                        (board, board)).fetchall()
    groups = {}
    for q in rows:
        topics = [r[0] for r in conn.execute("SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (q["question_id"],))]
        for topic in dict.fromkeys(topics or ["(sem assunto)"]):
            key = (q["board"], q["discipline"], topic)
            g = groups.setdefault(key, dict(board=key[0], discipline=key[1], topic=topic,
                                           questions=0, attempted=0, errors=0, official=0,
                                           community=0, question_ids=[]))
            g["questions"] += 1
            g["question_ids"].append(q["question_id"])
            g["official"] += bool(q["correct_answer"])
            g["community"] += bool(q["community_answer"])
            g["attempted"] += q["answered_correct"] is not None
            g["errors"] += q["answered_correct"] == 0
    denominators = Counter((q["board"], q["discipline"]) for q in rows)
    for g in groups.values():
        g["incidence_pct"] = round(100 * g["questions"] / denominators[(g["board"], g["discipline"])], 2)
        g["personal_error_rate"] = g["errors"] / g["attempted"] if g["attempted"] else None
    return {"schema_version": "1.0", "questions": len(rows), "board_filter": board,
            "scope": "Incidência na amostra capturada, por banca/disciplina; assuntos podem se sobrepor. Erros refletem apenas respostas presentes no HTML.",
            "topics": sorted(groups.values(), key=lambda g: (-g["questions"], g["topic"]))}


def export_knowledge(conn, out):
    documents = []
    for row in conn.execute("SELECT * FROM questions ORDER BY question_id"):
        q = dict(row)
        qid = q["question_id"]
        topics = [r[0] for r in conn.execute("SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (qid,))]
        metadata = {k: q[k] for k in ("question_id", "source_url", "source_file", "board", "year", "discipline")}
        metadata.update(topics=topics, official_answer=q["correct_answer"],
                        community_answer=q["community_answer"], community_confidence=q["community_confidence"])
        taxonomy = conn.execute("SELECT subject,topic,subtopic,atomic_topic,classification_method,classification_status,rule_id,evidence,rules_version FROM taxonomy_assignments WHERE question_id=?", (qid,)).fetchone()
        metadata["taxonomy"] = dict(taxonomy) if taxonomy else None
        metadata.update(effective_answer=q["correct_answer"] or q["community_answer"],
                        answer_source="official" if q["correct_answer"] else "community" if q["community_answer"] else None)
        text = "\n\n".join(x for x in [q["associated_text"], q["statement"]] if x)
        for alt in conn.execute("SELECT label,text FROM alternatives WHERE question_id=? ORDER BY label", (qid,)):
            text += f"\n{alt['label']}) {alt['text']}"
        images = [dict(r) for r in conn.execute("SELECT local_path,sha256,context,alt_text FROM images WHERE question_id=? ORDER BY ordinal", (qid,))]
        documents.append({"schema_version": "1.0", "document_id": f"{qid}:question", "kind": "question",
                          "text": text, "metadata": {**metadata, "images": images}})
        for comment in conn.execute("SELECT * FROM comments WHERE question_id=? ORDER BY rank,comment_key", (qid,)):
            evidence = conn.execute("SELECT inferred_answer,reason,extraction_confidence FROM community_answer_evidence WHERE question_id=? AND comment_key=?",
                                    (qid, comment["comment_key"])).fetchone()
            documents.append({"schema_version": "1.0", "document_id": f"{qid}:comment:{comment['comment_key']}",
                              "kind": "community_comment", "text": comment["text"],
                              "metadata": {**metadata, "comment_key": comment["comment_key"],
                                           "rank": comment["rank"], "votes": comment["votes"],
                                           "is_teacher": bool(comment["is_teacher"]),
                                           "answer_evidence": dict(evidence) if evidence else None}})
    return atomic_text(out, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in documents))


def save_report(conn, out, board=None):
    return atomic_json(out, bank_report(conn, board))
