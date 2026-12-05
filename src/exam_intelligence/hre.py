"""Local-only candidate ranking for staged observations; never promotes links."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from difflib import SequenceMatcher
from typing import Any

ENGINE_VERSION = "hre-local-v1"


def _norm(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(value or "")).casefold().split())


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def rank_observation(question: dict, exam: dict, candidates: list[dict], *, budget: int) -> dict:
    """Rank at most ``budget`` local candidates and abstain on weak/ambiguous evidence."""
    if type(budget) is not int or not 1 <= budget <= 500:
        raise ValueError("budget must be an integer from 1 to 500")
    if question.get("media_refs") or question.get("media_hashes"):
        return {"engine_version": ENGINE_VERSION, "status": "abstain", "reason": "unresolved_media",
                "candidates_scored": 0, "suggestions": []}
    if not exam.get("bank") or not exam.get("year") or not (exam.get("role") or exam.get("external_id")):
        return {"engine_version": ENGINE_VERSION, "status": "abstain", "reason": "exam_context_insufficient",
                "candidates_scored": 0, "suggestions": []}

    stem = _norm(question.get("stem"))
    options = sorted(_norm(option.get("text")) for option in question.get("options", []))
    stimulus = _norm(question.get("stimulus"))
    ranked = []
    for candidate in candidates[:budget]:
        candidate_stem = _norm(candidate.get("stem"))
        candidate_options = sorted(_norm(option.get("text")) for option in candidate.get("options", []))
        candidate_stimulus = _norm(candidate.get("stimulus"))
        components = {
            "stem_similarity": SequenceMatcher(None, stem, candidate_stem, autojunk=False).ratio() if stem and candidate_stem else 0.0,
            "option_set_similarity": (len(set(options) & set(candidate_options)) / len(set(options) | set(candidate_options)))
                if options and candidate_options and set(options) | set(candidate_options) else 0.0,
            "stimulus_similarity": SequenceMatcher(None, stimulus, candidate_stimulus, autojunk=False).ratio()
                if stimulus and candidate_stimulus else float(not stimulus and not candidate_stimulus),
            "type_match": float(question.get("type") == candidate.get("type")),
            "same_exam_identity": float(bool(exam.get("external_id") and exam.get("external_id") == candidate.get("exam_external_id"))),
            "same_bank_year": float(_norm(exam.get("bank")) == _norm(candidate.get("bank"))
                                     and exam.get("year") == candidate.get("year")),
            "same_number": float(str(question.get("number")) == str(candidate.get("number"))),
        }
        score = (0.30 * components["stem_similarity"] + 0.20 * components["option_set_similarity"]
                 + 0.16 * components["stimulus_similarity"] + 0.10 * components["type_match"]
                 + 0.14 * components["same_exam_identity"] + 0.07 * components["same_bank_year"]
                 + 0.03 * components["same_number"])
        ranked.append({"question_id": candidate["question_id"], "occurrence_id": candidate["occurrence_id"],
                       "score": round(score, 6), "evidence": components})
    ranked.sort(key=lambda item: (-item["score"], item["question_id"], item["occurrence_id"]))
    suggestions = ranked[:5]
    margin = suggestions[0]["score"] - suggestions[1]["score"] if len(suggestions) > 1 else suggestions[0]["score"] if suggestions else 0.0
    if not suggestions or suggestions[0]["score"] < 0.85:
        status, reason = "abstain", "no_candidate_above_threshold"
    elif len(suggestions) > 1 and margin < 0.08:
        status, reason = "abstain", "candidate_margin_ambiguous"
    else:
        status, reason = "manual_review", "candidate_requires_human_confirmation"
    return {"engine_version": ENGINE_VERSION, "status": status, "reason": reason,
            "candidates_scored": min(len(candidates), budget), "budget": budget, "suggestions": suggestions}


def cache_key(question: dict, exam: dict, candidates: list[dict], *, budget: int) -> str:
    evidence_fields = ("question_id", "occurrence_id", "stem", "options", "stimulus", "type",
                       "exam_external_id", "bank", "year", "number")
    candidate_evidence = [
        {field: item.get(field) for field in evidence_fields}
        for item in candidates[:budget]
    ]
    return _digest({"engine_version": ENGINE_VERSION, "question": question, "exam": exam,
                    "candidate_evidence": candidate_evidence,
                    "budget": budget})
