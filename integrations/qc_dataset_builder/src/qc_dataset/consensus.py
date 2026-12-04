from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass
from typing import Iterable, Optional

LABELS = "ABCDE"

# Strong declarations. These take priority over incidental mentions of other letters.
STRONG_PATTERNS: list[tuple[re.Pattern[str], float, str]] = [
    (re.compile(r"\bgabarito(?:\s+(?:oficial|preliminar|definitivo)(?:\s+da\s+banca)?)?\s*(?:veio|é|era|foi|seria|está|ficou)?\s*(?:na|a|como)?\s*(?:letra\s*)?[\(\[]?([A-E])[\)\]]?\b", re.I), 0.99, "explicit-gabarito"),
    (re.compile(r"\b(?:gabarito(?:\s+(?:oficial|preliminar|definitivo)(?:\s+da\s+banca)?)?|resposta(?:\s+correta)?|alternativa\s+correta)\s*(?:é|:|-|=|\.)?\s*(?:a\s+)?(?:letra\s+)?[\(\[]?([A-E])[\)\]]?\b", re.I), 0.99, "explicit-answer"),
    (re.compile(r"\b(?:letra|alternativa)\s+([A-E])\s+(?:é\s+)?(?:a\s+)?(?:correta|certa)\b", re.I), 0.97, "explicit-correct"),
    (re.compile(r"(?:✅|✔️?|☑️)\s*[\(\[]?([A-E])[\)\]]?\b", re.I), 0.96, "checkmark"),
    (re.compile(r"\b([A-E])\s*[\)\]\-–—:.]\s*(?:corret[oa]|cert[oa])\b", re.I), 0.94, "label-correct"),
]

# Medium confidence: a comment that opens with a label and immediately explains it.
LEADING_LABEL = re.compile(r"^\s*(?:alternativa\s+|letra\s+)?[\(\[]?([A-E])[\)\]]?\s*(?:[-–—:.]|\))\s+", re.I)

# Per-label positive/negative statements. Useful when a comment analyses every option.
POS_RE = re.compile(r"\b([A-E])\s*[\)\].:\-–—]*\s*(?:é\s+)?(?:a\s+)?(?:corret[oa]|cert[oa]|verdadeir[oa])\b", re.I)
NEG_RE = re.compile(r"\b([A-E])\s*[\)\].:\-–—]*\s*(?:é\s+)?(?:a\s+)?(?:incorret[oa]|errad[oa]|fals[oa])\b", re.I)


@dataclass(slots=True)
class Evidence:
    comment_key: str
    rank: Optional[int]
    inferred_answer: str
    extraction_confidence: float
    votes: Optional[int]
    is_teacher: bool
    reason: str
    weighted_support: float = 0.0


def normalize_comment(text: str) -> str:
    text = re.sub(r"\s+", " ", text.lower()).strip()
    text = re.sub(r"[^a-z0-9áàâãéêíóôõúç ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _token_set(text: str) -> set[str]:
    return {x for x in normalize_comment(text).split() if len(x) >= 4}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def infer_answer_from_comment(text: str) -> tuple[Optional[str], float, Optional[str]]:
    """Infer which alternative the commenter is endorsing.

    This intentionally ignores bare letter mentions. A comment may discuss every option,
    say "fui de A", then conclude "gabarito C". Strong conclusion markers win.
    """
    if not text:
        return None, 0.0, None

    for pattern, confidence, reason in STRONG_PATTERNS:
        hits = pattern.findall(text)
        if hits:
            # Later explicit conclusions commonly correct earlier personal guesses.
            answer = str(hits[-1]).upper()
            if answer in LABELS:
                return answer, confidence, reason

    positives = [x.upper() for x in POS_RE.findall(text) if x.upper() in LABELS]
    negatives = {x.upper() for x in NEG_RE.findall(text) if x.upper() in LABELS}
    unique_pos = []
    for x in positives:
        if x not in unique_pos:
            unique_pos.append(x)
    lowered = text.lower()
    # A single option explicitly marked correct is useful, but reject obvious
    # hypotheticals/comparisons ("se fosse FGV, A seria correta").
    if len(unique_pos) == 1 and unique_pos[0] not in negatives:
        if not re.search(r"\b(?:se fosse|seria correta se|seria correto se|hipoteticamente)\b", lowered):
            return unique_pos[0], 0.92, "single-positive-option"

    lead = LEADING_LABEL.search(text)
    if lead:
        answer = lead.group(1).upper()
        tail = lowered[lead.end():lead.end()+80]
        # A large fraction of good comments analyse options as "A) ERRADA".
        # Never interpret those labels as endorsements.
        if re.search(r"\b(?:incorret[oa]|errad[oa]|fals[oa])\b", tail):
            return None, 0.0, None
        # Reject a leading personal guess that is explicitly contradicted later.
        if re.search(r"\b(?:errei|fui de|marquei|chutei)\b", lowered[:120]):
            return None, 0.0, None
        return answer, 0.70, "leading-explanation"

    return None, 0.0, None


def _vote_factor(votes: Optional[int]) -> float:
    # Logarithmic: 100 votes should matter, but never 100x more than one vote.
    v = max(0, int(votes or 0))
    return 1.0 + math.log1p(v)


def _rank_factor(rank: Optional[int]) -> float:
    if not rank or rank <= 1:
        return 1.0
    return 1.0 / (1.0 + 0.08 * (rank - 1))


def build_consensus(rows: Iterable[sqlite3.Row | dict]) -> dict:
    evidences: list[Evidence] = []
    prior_texts_by_answer: dict[str, list[set[str]]] = {x: [] for x in LABELS}

    for row in rows:
        item = dict(row)
        answer, extraction_confidence, reason = infer_answer_from_comment(item.get("text") or "")
        if not answer:
            continue

        tokens = _token_set(item.get("text") or "")
        independence = 1.0
        prior = prior_texts_by_answer[answer]
        if prior:
            sim = max((_jaccard(tokens, p) for p in prior), default=0.0)
            if sim >= 0.85:
                independence = 0.55
            elif sim >= 0.65:
                independence = 0.75
        prior.append(tokens)

        teacher_bonus = 1.15 if item.get("is_teacher") else 1.0
        weight = extraction_confidence * _vote_factor(item.get("votes")) * _rank_factor(item.get("rank")) * independence * teacher_bonus
        evidences.append(
            Evidence(
                comment_key=str(item.get("comment_key") or ""),
                rank=item.get("rank"),
                inferred_answer=answer,
                extraction_confidence=extraction_confidence,
                votes=item.get("votes"),
                is_teacher=bool(item.get("is_teacher")),
                reason=reason or "heuristic",
                weighted_support=weight,
            )
        )

    # If explicit/correctness evidence exists, do not let a weak leading label from an
    # option-by-option analysis compete with it. Weak evidence is only used when it is
    # all we have for that question.
    strong = [e for e in evidences if e.extraction_confidence >= 0.90]
    active = strong if strong else evidences

    weights = {x: 0.0 for x in LABELS}
    counts = {x: 0 for x in LABELS}
    vote_sums = {x: 0 for x in LABELS}
    for e in active:
        weights[e.inferred_answer] += e.weighted_support
        counts[e.inferred_answer] += 1
        vote_sums[e.inferred_answer] += max(0, int(e.votes or 0))

    if not active or max(weights.values()) <= 0:
        return {
            "answer": None,
            "score": None,
            "confidence": None,
            "support": 0,
            "conflicts": 0,
            "method": "top-comments-weighted-v1",
            "evidence": [],
        }

    winner = max(LABELS, key=lambda x: weights[x])
    total_weight = sum(weights.values())
    share = weights[winner] / total_weight if total_weight else 0.0
    support = counts[winner]
    conflicts = sum(counts[x] for x in LABELS if x != winner)

    support_sat = 1.0 - math.exp(-support / 1.5)
    vote_sat = 1.0 - math.exp(-math.log1p(vote_sums[winner]) / 4.0) if vote_sums[winner] else 0.0
    score = max(0.0, min(0.999, share * (0.45 + 0.40 * support_sat + 0.15 * vote_sat)))

    # Score is strength-of-consensus, not yet an empirical probability of correctness.
    if support == 1:
        confidence = "PROVISIONAL"
    elif support >= 3 and share >= 0.82 and score >= 0.80:
        confidence = "VERY_HIGH"
    elif support >= 2 and share >= 0.72 and score >= 0.70:
        confidence = "HIGH"
    elif share >= 0.60:
        confidence = "MEDIUM"
    else:
        confidence = "LOW"

    return {
        "answer": winner,
        "score": round(score, 6),
        "confidence": confidence,
        "support": support,
        "conflicts": conflicts,
        "method": "top-comments-weighted-v1",
        "share": round(share, 6),
        "evidence": evidences,
    }


def recompute_question_consensus(conn: sqlite3.Connection, question_id: str) -> dict:
    rows = conn.execute(
        "SELECT comment_key, rank, text, votes, is_teacher FROM comments WHERE question_id=? ORDER BY rank, votes DESC",
        (question_id,),
    ).fetchall()
    result = build_consensus(rows)

    conn.execute("DELETE FROM community_answer_evidence WHERE question_id=?", (question_id,))
    for e in result["evidence"]:
        conn.execute(
            """
            INSERT INTO community_answer_evidence(
                question_id, comment_key, comment_rank, inferred_answer,
                extraction_confidence, weighted_support, reason
            ) VALUES(?,?,?,?,?,?,?)
            """,
            (
                question_id, e.comment_key, e.rank, e.inferred_answer,
                e.extraction_confidence, e.weighted_support, e.reason,
            ),
        )

    conn.execute(
        """
        UPDATE questions SET
            community_answer=?, community_score=?, community_confidence=?,
            community_support=?, community_conflicts=?, community_method=?,
            updated_at=CURRENT_TIMESTAMP
        WHERE question_id=?
        """,
        (
            result["answer"], result["score"], result["confidence"],
            result["support"], result["conflicts"], result["method"], question_id,
        ),
    )
    return result


def recompute_all_consensus(conn: sqlite3.Connection) -> int:
    ids = [r[0] for r in conn.execute("SELECT question_id FROM questions ORDER BY question_id")]
    with conn:
        for qid in ids:
            recompute_question_consensus(conn, qid)
    return len(ids)
