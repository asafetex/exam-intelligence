"""Local, privacy-preserving bridge to the Exam Intelligence ingestion API.

Question content is sent only to an explicitly configured loopback endpoint.
Community comments, imported candidate answers and local file paths are omitted.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
CONTRACT_VERSION = "question_batch_v0"
ALLOWED_RIGHTS = {"unknown", "user_authorized", "licensed", "public_domain", "restricted"}


def build_question_batches(conn, *, rights_status: str = "unknown", redistribution_allowed: bool = False) -> list[dict]:
    if rights_status not in ALLOWED_RIGHTS:
        raise ValueError(f"rights_status deve ser um de: {', '.join(sorted(ALLOWED_RIGHTS))}")

    groups: dict[tuple, dict] = {}
    for row in conn.execute("SELECT * FROM questions ORDER BY question_id"):
        q = dict(row)
        qid = q["question_id"]
        alternatives = [
            {"label": a["label"], "text": a["text"]}
            for a in conn.execute(
                "SELECT label,text FROM alternatives WHERE question_id=? ORDER BY label", (qid,)
            )
        ]
        topics = [
            item[0]
            for item in conn.execute(
                "SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (qid,)
            )
        ]
        exam_key = (q["board"] or "Unknown", q["organization"], q["exam"], q["year"])
        if exam_key not in groups:
            groups[exam_key] = {
                "schema_version": 0,
                "source": {
                    "source_type": "user_provided_export",
                    "provider": "QC Dataset Builder local export",
                    "adapter": "qc-dataset-builder",
                    "adapter_version": "2.6.0",
                    "rights_status": rights_status,
                    "redistribution_allowed": bool(redistribution_allowed),
                },
                "exam": {
                    "external_id": q["exam"], "bank": q["board"] or "Unknown",
                    "organ": q["organization"], "role": None, "year": q["year"],
                    "exam_date": None, "form_code": "default", "scoring_policy": None,
                },
                "questions": [],
            }
        image_refs = [
            image[0] for image in conn.execute(
                "SELECT url FROM images WHERE question_id=? ORDER BY ordinal", (qid,)
            ) if image[0]
        ]
        labels = {a["label"].upper() for a in alternatives}
        qtype = "true_false" if labels == {"C", "E"} else "single_choice" if alternatives else "short_answer"
        review_reasons = []
        if qtype in {"single_choice", "multi_choice", "true_false"} and len(alternatives) < 2:
            review_reasons.append("insufficient_options")
        if image_refs:
            review_reasons.append("source_media_requires_review")
        key_status = {
            "official": "final", "annulled": "annulled", "unknown": "unknown"
        }.get(q["official_key_status"], "unknown")
        groups[exam_key]["questions"].append({
            "external_id": qid,
            "source_hash": q["content_hash"],
            "number": qid,
            "type": qtype,
            "stem": q["statement"],
            "stimulus": q["associated_text"],
            "media_refs": image_refs,
            "options": [
                {"label": a["label"], "text": a["text"], "position": index}
                for index, a in enumerate(alternatives)
            ],
            "answer_key": q["correct_answer"] if key_status == "final" else None,
            "answer_key_status": key_status,
            "subject": q["discipline"],
            "topic_path": " / ".join(topics) if topics else None,
            "raw_locator": q["source_url"],
            "parser_confidence": None,
            "needs_review_reasons": review_reasons,
        })
    return list(groups.values())


def sync_to_exam_intelligence(conn, base_url: str, *, rights_status: str = "unknown",
                              redistribution_allowed: bool = False, timeout: float = 30) -> dict:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("A sincronização aceita somente API HTTP local (127.0.0.1/localhost/::1).")
    payloads = build_question_batches(
        conn, rights_status=rights_status, redistribution_allowed=redistribution_allowed
    )
    url = base_url.rstrip("/") + "/api/v1/ingestion/qc-builder"
    results = []
    try:
        for payload in payloads:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json"}, method="POST"
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
            results.append({"exam": payload["exam"], "questions": len(payload["questions"]), "response": result})
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Exam Intelligence rejeitou a sincronização (HTTP {exc.code}).") from None
    except urllib.error.URLError as exc:
        raise RuntimeError("Não foi possível conectar à API local do Exam Intelligence.") from exc
    return {"contract_version": CONTRACT_VERSION, "batches": len(results), "results": results}
