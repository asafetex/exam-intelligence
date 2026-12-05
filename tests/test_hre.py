import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from exam_intelligence.hre import cache_key, rank_observation


def pair():
    question = {"type": "single_choice", "stem": "A synthetic question?", "number": "1",
                "stimulus": None, "media_refs": [], "options": [{"text": "yes"}, {"text": "no"}]}
    exam = {"external_id": "same-exam", "bank": "TEST", "year": 2026, "role": "Analyst"}
    candidate = {"question_id": "q-canonical", "occurrence_id": "occ-1", "type": question["type"],
                 "stem": question["stem"], "number": "1", "stimulus": None, "options": question["options"],
                 "exam_external_id": exam["external_id"], "bank": exam["bank"], "year": exam["year"]}
    return question, exam, candidate


def test_hre_suggests_candidate_for_review_without_claiming_identity():
    question, exam, candidate = pair()
    result = rank_observation(question, exam, [candidate], budget=1)
    assert result["status"] == "manual_review"
    assert result["suggestions"][0]["score"] == 1.0
    assert result["reason"] == "candidate_requires_human_confirmation"


def test_hre_abstains_for_missing_exam_context_or_unresolved_media():
    question, exam, candidate = pair()
    assert rank_observation(question, {"bank": "TEST"}, [candidate], budget=1)["reason"] == "exam_context_insufficient"
    question["media_refs"] = ["asset://unresolved"]
    assert rank_observation(question, exam, [candidate], budget=1)["reason"] == "unresolved_media"
    question["media_refs"] = []
    question["media_hashes"] = ["a" * 64]
    assert rank_observation(question, exam, [candidate], budget=1)["reason"] == "unresolved_media"


def test_hre_abstains_on_ambiguous_top_candidates_and_enforces_budget():
    question, exam, candidate = pair()
    second = {**candidate, "question_id": "q-other", "occurrence_id": "occ-2"}
    result = rank_observation(question, exam, [candidate, second], budget=2)
    assert result["status"] == "abstain"
    assert result["reason"] == "candidate_margin_ambiguous"
    with pytest.raises(ValueError):
        rank_observation(question, exam, [candidate], budget=0)


def test_cache_key_changes_when_candidate_evidence_changes_under_same_ids():
    question, exam, candidate = pair()
    before = cache_key(question, exam, [candidate], budget=1)
    changed = {**candidate, "stem": "edited content retaining candidate identifiers"}
    assert cache_key(question, exam, [changed], budget=1) != before
