"""Local, privacy-preserving bridge to the Exam Intelligence ingestion API.

Question content is sent only to an explicitly configured loopback endpoint.
Community comments, imported candidate answers and local file paths are omitted.
"""
from __future__ import annotations

import json
import hashlib
import ipaddress
import urllib.error
import urllib.parse
import urllib.request
import unicodedata

CONTRACT_VERSION = "question_batch_v1"
ALLOWED_RIGHTS = {"unknown", "user_authorized", "licensed", "public_domain", "restricted"}


def _exam_external_id(exam_key: tuple) -> str:
    # The exam identity excludes booklet/form; forms are separate exam_form records.
    encoded = json.dumps(exam_key[:6], ensure_ascii=False, separators=(",", ":"))
    return "qc-builder:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def _question_type(alternatives: list[dict]) -> tuple[str, bool]:
    labels = {item["label"].strip().upper() for item in alternatives}
    texts = {" ".join(unicodedata.normalize("NFC", item["text"]).casefold().split()) for item in alternatives}
    if labels == {"C", "E"}:
        if texts == {"certo", "errado"}:
            return "true_false", False
        return "single_choice", True
    return ("single_choice", False) if alternatives else ("short_answer", False)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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
        exam_key = (q["board"] or "Unknown", q["organization"], q["exam"], q["year"],
                    q["exam_role"], q["exam_date"], q["exam_form_code"])
        if exam_key not in groups:
            groups[exam_key] = {
                "schema_version": 1,
                "source": {
                    "source_type": "user_provided_export",
                    "provider": "QC Dataset Builder local export",
                    "adapter": "qc-dataset-builder",
                    "adapter_version": "2.6.0",
                    "rights_status": rights_status,
                    "redistribution_allowed": bool(redistribution_allowed),
                },
                "exam": {
                    "external_id": _exam_external_id(exam_key), "bank": q["board"] or "Unknown",
                    "organ": q["organization"], "role": q["exam_role"], "year": q["year"],
                    "exam_date": q["exam_date"], "form_code": q["exam_form_code"], "scoring_policy": None,
                },
                "questions": [],
            }
        image_refs = [
            image[0] for image in conn.execute(
                "SELECT url FROM images WHERE question_id=? ORDER BY ordinal", (qid,)
            ) if image[0]
        ]
        qtype, type_ambiguous = _question_type(alternatives)
        review_reasons = []
        if qtype in {"single_choice", "multi_choice", "true_false"} and len(alternatives) < 2:
            review_reasons.append("insufficient_options")
        if image_refs:
            review_reasons.append("source_media_requires_review")
        if type_ambiguous:
            review_reasons.append("question_type_ambiguous")
        if q["exam_role"] is None:
            review_reasons.append("exam_role_unavailable")
        if q["exam_date"] is None:
            review_reasons.append("exam_date_unavailable")
        if q["exam_form_code"] is None:
            review_reasons.append("exam_form_unavailable")
        question_number = q.get("exam_question_number")
        if question_number in (None, ""):
            review_reasons.append("source_question_number_unavailable")
            question_number = len(groups[exam_key]["questions"]) + 1
        key_status = {
            "official": "final", "annulled": "annulled", "unknown": "unknown"
        }.get(q["official_key_status"], "unknown")
        groups[exam_key]["questions"].append({
            "external_id": qid,
            "source_hash": q["content_hash"],
            "number": question_number,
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
            "answer_key_provenance": None,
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
    try:
        loopback = bool(parsed.hostname) and ipaddress.ip_address(parsed.hostname).is_loopback
    except ValueError:
        loopback = False
    if parsed.scheme != "http" or not loopback or parsed.username or parsed.password:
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
            opener = urllib.request.build_opener(_NoRedirect())
            with opener.open(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
            results.append({"exam": payload["exam"], "questions": len(payload["questions"]), "response": result})
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Exam Intelligence rejeitou a sincronização (HTTP {exc.code}).") from None
    except urllib.error.URLError as exc:
        raise RuntimeError("Não foi possível conectar à API local do Exam Intelligence.") from exc
    return {"contract_version": CONTRACT_VERSION, "batches": len(results), "results": results}
