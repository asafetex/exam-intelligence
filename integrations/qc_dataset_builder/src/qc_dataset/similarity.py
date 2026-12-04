"""Transparent question recurrence candidates; these results never merge records."""
from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
import re
import unicodedata

STOPWORDS = {"a", "ao", "aos", "as", "com", "da", "das", "de", "do", "dos", "e", "em",
             "na", "nas", "no", "nos", "o", "os", "ou", "para", "por", "que", "se", "um", "uma"}


def _normalize(value: str | None) -> str:
    folded = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", folded))


def _occurrence(row, topics: list[str]) -> dict:
    return {"question_id": row["question_id"], "board": row["board"],
            "year": row["year"], "exam": row["exam"], "discipline": row["discipline"],
            "topics": topics}


def similarity_report(conn, *, similar_threshold: float = 0.86) -> dict:
    """Classify exact repeats, likely paraphrases, and shared-topic groups.

    Exact means normalized stem and normalized alternatives match (alternative order
    is ignored). Similar means normalized statement SequenceMatcher ratio reaches the
    explicit threshold. Topic groups are exact normalized topic labels. No rows are
    consolidated or edited; approximate matches are candidates for human review.
    """
    if not 0.0 <= similar_threshold <= 1.0:
        raise ValueError("threshold deve ficar entre 0 e 1")
    rows = conn.execute("SELECT question_id,board,year,exam,discipline,statement FROM questions ORDER BY question_id").fetchall()
    items = []
    for row in rows:
        alternatives = [r[0] for r in conn.execute(
            "SELECT text FROM alternatives WHERE question_id=? ORDER BY label", (row["question_id"],))]
        topics = [r[0] for r in conn.execute(
            "SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (row["question_id"],))]
        stem = _normalize(row["statement"])
        tokens = stem.split()
        item = {"row": row, "occurrence": _occurrence(row, topics), "stem": stem,
                "tokens": tokens,
                "signature": (stem, tuple(sorted(_normalize(x) for x in alternatives))),
                "topic_keys": {_normalize(x): x for x in topics if _normalize(x)}}
        items.append(item)

    exact_groups = defaultdict(list)
    for item in items:
        exact_groups[item["signature"]].append(item)
    exact = []
    for group in exact_groups.values():
        if len(group) > 1:
            occurrences = [x["occurrence"] for x in group]
            years = [x["year"] for x in occurrences if x["year"] is not None]
            exact.append({"classification": "identical", "occurrences": occurrences,
                          "occurrence_count": len(occurrences), "latest_year": max(years) if years else None})

    # Inverted token index avoids expensive text comparisons between unrelated items.
    token_postings = defaultdict(list)
    for index, item in enumerate(items):
        for token in set(item["tokens"]) - STOPWORDS:
            if len(token) >= 3:
                token_postings[token].append(index)
    candidate_pairs = set()
    for posting in token_postings.values():
        if len(posting) > 1000:  # Very common terms add noise and quadratic work.
            continue
        for pos, left_idx in enumerate(posting):
            for right_idx in posting[pos + 1:]:
                candidate_pairs.add((left_idx, right_idx))

    # Compare candidates across disciplines and boards; each unordered pair once.
    similar = []
    for left_idx, right_idx in candidate_pairs:
        left, right = items[left_idx], items[right_idx]
        if left["signature"] == right["signature"] or not left["tokens"] or not right["tokens"]:
            continue
        # Require substantial lexical overlap before sequence scoring, then compare
        # word sequences rather than long character strings (faster for full exams).
        left_words, right_words = set(left["tokens"]), set(right["tokens"])
        union = left_words | right_words
        overlap = left_words & right_words
        if not union or len(overlap) / len(union) < 0.55:
            continue
        score = SequenceMatcher(None, left["tokens"], right["tokens"], autojunk=False).ratio()
        if score >= similar_threshold:
            similar.append({"classification": "similar", "statement_similarity": round(score, 4),
                            "occurrences": [left["occurrence"], right["occurrence"]]})
    similar.sort(key=lambda x: (-x["statement_similarity"], x["occurrences"][0]["question_id"]))
    parent = {item["occurrence"]["question_id"]: item["occurrence"]["question_id"] for item in items}

    def find(qid):
        while parent[qid] != qid:
            parent[qid] = parent[parent[qid]]
            qid = parent[qid]
        return qid

    for pair in similar:
        left_id, right_id = (x["question_id"] for x in pair["occurrences"])
        left_root, right_root = find(left_id), find(right_id)
        if left_root != right_root:
            parent[right_root] = left_root
    occurrence_by_id = {item["occurrence"]["question_id"]: item["occurrence"] for item in items}
    similar_components = defaultdict(set)
    for pair in similar:
        for occurrence in pair["occurrences"]:
            qid = occurrence["question_id"]
            similar_components[find(qid)].add(qid)
    similar_groups = []
    for qids in similar_components.values():
        occurrences = [occurrence_by_id[qid] for qid in sorted(qids)]
        years = [x["year"] for x in occurrences if x["year"] is not None]
        edges = sum(1 for pair in similar if all(x["question_id"] in qids for x in pair["occurrences"]))
        similar_groups.append({"classification": "similarity_cluster", "occurrence_count": len(occurrences),
                               "candidate_pair_count": edges, "latest_year": max(years) if years else None,
                               "boards": sorted({x["board"] for x in occurrences if x["board"]}),
                               "occurrences": occurrences})
    similar_groups.sort(key=lambda x: (-x["occurrence_count"], -(x["latest_year"] or 0)))

    by_topic = defaultdict(list)
    for item in items:
        for topic_key, label in item["topic_keys"].items():
            by_topic[topic_key].append((label, item["occurrence"]))
    topic_groups = []
    for entries in by_topic.values():
        # A single question may carry the same normalized topic twice; count IDs once.
        unique = {entry[1]["question_id"]: entry for entry in entries}
        if len(unique) > 1:
            group = list(unique.values())
            years = [entry[1]["year"] for entry in group if entry[1]["year"] is not None]
            topic_groups.append({"classification": "same_topic", "topic": group[0][0],
                                 "occurrence_count": len(group),
                                 "latest_year": max(years) if years else None,
                                 "occurrences": [entry[1] for entry in group]})
    topic_groups.sort(key=lambda x: (-x["occurrence_count"], _normalize(x["topic"])))

    return {"schema_version": "1.0", "method": {
                "identical": "Enunciado normalizado e conjunto de alternativas normalizadas iguais; ordem das alternativas ignorada.",
                "similar": f"Similaridade da sequência de palavras do enunciado por SequenceMatcher >= {similar_threshold:.2f}, após sobreposição lexical >= 0.55; compara todas as bancas e disciplinas.",
                "same_topic": "Ao menos dois Q-IDs compartilham o mesmo rótulo de tópico normalizado.",
                "important": "Classificações são sinais para análise, não fusões nem confirmação de que as questões são equivalentes."},
            "question_count": len(items), "identical_groups": exact,
            "similar_candidates": similar, "similar_groups": similar_groups,
            "same_topic_groups": topic_groups}
