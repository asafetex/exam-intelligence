"""Deterministic, auditable subject taxonomy and incidence reports."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata


LEVELS = ("subject", "topic", "subtopic", "atomic_topic")


def normalize(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", value))


def load_rules(path: str | Path) -> dict:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != "1.0" or not payload.get("rules_version"):
        raise ValueError("Arquivo de taxonomia precisa de schema_version 1.0 e rules_version.")
    seen = set()
    for rule in payload.get("rules", []):
        if not rule.get("id") or rule["id"] in seen or not rule.get("patterns"):
            raise ValueError("Cada regra precisa de id único e uma lista patterns não vazia.")
        seen.add(rule["id"])
        if not rule.get("subject") or not rule.get("topic"):
            raise ValueError(f"Regra {rule['id']} precisa informar subject e topic.")
    payload["rules"] = sorted(payload.get("rules", []), key=lambda r: (int(r.get("priority", 1000)), r["id"]))
    return payload


def _matches(text: str, pattern: str) -> bool:
    phrase = normalize(pattern)
    return bool(phrase and f" {phrase} " in f" {normalize(text)} ")


def classify_all(conn, rules_path: str | Path) -> dict:
    """Refresh derived assignments. Source labels remain intact in `topics`."""
    config = load_rules(rules_path)
    rules = config["rules"]
    counts = Counter()
    rows = conn.execute("SELECT question_id,discipline,statement,associated_text FROM questions ORDER BY question_id").fetchall()
    for row in rows:
        qid = row["question_id"]
        source_topics = [r[0] for r in conn.execute(
            "SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (qid,))]
        alternatives = [r[0] for r in conn.execute(
            "SELECT text FROM alternatives WHERE question_id=? ORDER BY label", (qid,))]
        searchable = "\n".join([row["statement"] or "", row["associated_text"] or "", *source_topics, *alternatives])
        context_ok = not config.get("context_any") or any(
            _matches(searchable, term) for term in config["context_any"])
        matches = []
        for rule in rules if context_ok else []:
            evidence = next((pattern for pattern in rule["patterns"] if _matches(searchable, pattern)), None)
            if evidence:
                matches.append((rule, evidence))
        path = {level: None for level in LEVELS}
        evidence = None
        rule_id = None
        if matches:
            best_priority = int(matches[0][0].get("priority", 1000))
            best = [(rule, pattern) for rule, pattern in matches
                    if int(rule.get("priority", 1000)) == best_priority]
            paths = {tuple(rule.get(level) for level in LEVELS) for rule, _ in best}
            if len(paths) > 1:
                method, status = "literal_rule", "ambiguous_review"
                evidence = " | ".join(pattern for _, pattern in best)
            else:
                rule, evidence = best[0]
                path = {level: rule.get(level) for level in LEVELS}
                method, status, rule_id = "literal_rule", "rule_candidate", rule["id"]
        else:
            # Preserve the source hierarchy as source metadata, without pretending it
            # was normalized by the local dictionary.
            path["subject"] = row["discipline"]
            for level, value in zip(LEVELS[1:], source_topics):
                path[level] = value
            method = "source_metadata"
            status = "source_labeled" if any(path.values()) else "needs_taxonomy"
        counts[status] += 1
        conn.execute("""INSERT INTO taxonomy_assignments
            (question_id,subject,topic,subtopic,atomic_topic,source_topics_json,
             classification_method,classification_status,rule_id,evidence,rules_version,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
            ON CONFLICT(question_id) DO UPDATE SET subject=excluded.subject,topic=excluded.topic,
              subtopic=excluded.subtopic,atomic_topic=excluded.atomic_topic,
              source_topics_json=excluded.source_topics_json,
              classification_method=excluded.classification_method,
              classification_status=excluded.classification_status,rule_id=excluded.rule_id,
              evidence=excluded.evidence,rules_version=excluded.rules_version,
              updated_at=CURRENT_TIMESTAMP""",
            (qid, path["subject"], path["topic"], path["subtopic"], path["atomic_topic"],
             json.dumps(source_topics, ensure_ascii=False), method, status, rule_id, evidence,
             config["rules_version"]))
    conn.commit()
    return {"classified": len(rows), "statuses": dict(counts), "rules_version": config["rules_version"]}


def _contest_key(row):
    return (row["organization"] or "", row["exam"] or "", row["year"])


def taxonomy_report(conn, *, board=None, organization=None, exam_filter=None,
                    year_from=None, year_to=None, last_exams=None) -> dict:
    rows = conn.execute("""SELECT q.question_id,q.board,q.organization,q.exam,q.year,
        t.subject,t.topic,t.subtopic,t.atomic_topic,t.classification_status,t.rule_id
        FROM questions q JOIN taxonomy_assignments t USING(question_id)
        WHERE (? IS NULL OR q.board LIKE ? COLLATE NOCASE)
          AND (? IS NULL OR q.organization LIKE ? COLLATE NOCASE)
          AND (? IS NULL OR q.exam LIKE ? COLLATE NOCASE)
          AND (? IS NULL OR q.year>=?) AND (? IS NULL OR q.year<=?)
        ORDER BY q.year DESC,q.exam,q.question_id""",
        (board, f"%{board}%" if board else None,
         organization, f"%{organization}%" if organization else None,
         exam_filter, f"%{exam_filter}%" if exam_filter else None,
         year_from, year_from, year_to, year_to)).fetchall()
    all_contests = {_contest_key(row) for row in rows}
    chosen_contests = sorted(all_contests, key=lambda x: (x[2] is not None, x[2] or 0, x[0], x[1]), reverse=True)
    if last_exams is not None:
        chosen_contests = chosen_contests[:last_exams]
        chosen = set(chosen_contests)
        rows = [row for row in rows if _contest_key(row) in chosen]
    reports = {}
    for level in LEVELS:
        grouped = defaultdict(list)
        denominator = sum(bool(row[level]) for row in rows)
        for row in rows:
            label = row[level]
            if label:
                grouped[label].append(row)
        ranked = sorted(grouped.items(), key=lambda item: (-len(item[1]), normalize(item[0])))
        cumulative = 0
        entries = []
        for rank, (label, members) in enumerate(ranked, start=1):
            share = 100 * len(members) / denominator if denominator else 0
            before = cumulative
            cumulative += share
            entries.append({"rank": rank, "label": label, "questions": len(members),
                            "share_pct": round(share, 2), "cumulative_share_pct": round(cumulative, 2),
                            "in_top_80": before < 80,
                            "distinct_contests": len({_contest_key(row) for row in members}),
                            "boards": sorted({row["board"] for row in members if row["board"]}),
                            "years": sorted({row["year"] for row in members if row["year"]}),
                            "question_ids": [row["question_id"] for row in members]})
        reports[level] = {"classified_questions": denominator,
                          "unclassified_questions": len(rows) - denominator,
                          "categories": entries,
                          "pareto_80_categories": sum(bool(entry["in_top_80"]) for entry in entries)}
    return {"schema_version": "1.0", "question_occurrences": len(rows),
            "filters": {"board": board, "organization": organization, "exam": exam_filter,
                        "year_from": year_from, "year_to": year_to, "last_exams": last_exams},
            "selected_contests": [{"organization": x[0], "exam": x[1], "year": x[2]} for x in chosen_contests],
            "classification_status_counts": dict(Counter(row["classification_status"] for row in rows)),
            "dimensions": reports,
            "method": "Cada registro de prova/caderno conta como ocorrência; categorias são mutuamente exclusivas por nível. 80/20 é incidência na amostra filtrada, não previsão de prova futura."}
