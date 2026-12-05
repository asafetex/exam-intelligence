"""Loopback API joining QC Builder ingestion to the canonical Exam Intelligence DB."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import os
import re
import sqlite3
import unicodedata
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import jsonschema
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .db import open_db
from .hre import cache_key as hre_cache_key, rank_observation

ALLOWED_TO_PROMOTE = {"user_authorized", "licensed", "public_domain"}
IDENTITY_VERSION = "qc-question-identity-v2"
PRESENTATION_VERSION = "qc-question-presentation-v2"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


async def _request_object(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="request body must be valid JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="request body must be a JSON object")
    return body


def _hash(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _safe(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9._:-]+", "-", str(value)).strip("-")[:80] or "unknown"


def _valid_aware_timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _canonical_utc_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _question_stimulus(conn: sqlite3.Connection, question_id: str) -> list[str]:
    return [row[0] for row in conn.execute(
        """SELECT s.canonical_text_md FROM question_stimulus qs
           JOIN stimulus s ON s.stimulus_id=qs.stimulus_id
           WHERE qs.question_id=? ORDER BY qs.display_order""", (question_id,))]


def _question_identity(question: dict) -> str:
    options = sorted(_canonical_text(option["text"]) for option in question.get("options", []))
    return _hash({"version": IDENTITY_VERSION, "type": question["type"], "stem": _canonical_text(question["stem"]),
                  "stimulus": _canonical_text(question.get("stimulus") or ""), "options": options,
                  "media_hashes": sorted(value.lower() for value in question.get("media_hashes", []))})


def _presentation_hash(question: dict) -> str:
    return _hash({
        "version": PRESENTATION_VERSION,
        "stem": question["stem"],
        "stimulus": question.get("stimulus"),
        "media_refs": question.get("media_refs", []),
        "options": [{"label": option["label"], "text": option["text"]}
                    for option in question.get("options", [])],
    })


def _schema(root: Path, version: int = 1) -> dict:
    if version not in {0, 1}:
        raise HTTPException(status_code=422, detail="unsupported question batch schema version")
    return json.loads((root / "schemas" / f"question_batch_v{version}.schema.json").read_text(encoding="utf-8"))


def _validate_answer_key(question: dict) -> None:
    status = question.get("answer_key_status", "unknown")
    answer = question.get("answer_key")
    if status == "annulled":
        if answer is not None:
            raise HTTPException(status_code=422, detail="annulled answer keys must not contain a response")
        return
    if status == "unknown":
        if answer is not None:
            raise HTTPException(status_code=422, detail="unknown answer-key status cannot contain a response")
        return
    if status in {"final", "changed"} and answer is None:
        raise HTTPException(status_code=422, detail="final/changed answer keys require a response")
    if answer is None:
        return
    labels = {option["label"] for option in question.get("options", [])}
    question_type = question["type"]
    if question_type in {"single_choice", "true_false"}:
        valid = isinstance(answer, str) and answer in labels
    elif question_type == "multi_choice":
        valid = (isinstance(answer, list) and bool(answer)
                 and all(isinstance(label, str) for label in answer)
                 and len(answer) == len(set(answer)) and set(answer) <= labels)
    elif question_type == "numeric":
        valid = type(answer) in {int, float} and math.isfinite(answer)
    else:
        valid = isinstance(answer, str) and bool(answer.strip())
    if not valid:
        raise HTTPException(status_code=422, detail="answer_key value is incompatible with question type/options")


def _stage_batch(conn: sqlite3.Connection, payload: dict, root: Path, raw_envelope: bytes | None = None) -> dict:
    try:
        jsonschema.validate(payload, _schema(root, payload.get("schema_version")))
    except jsonschema.ValidationError as exc:
        raise HTTPException(status_code=422, detail={"message": "invalid question batch", "path": list(exc.absolute_path)}) from exc

    for question in payload.get("questions", []):
        _validate_answer_key(question)
        provenance = question.get("answer_key_provenance")
        if isinstance(provenance, dict) and isinstance(provenance.get("published_at"), str):
            try:
                provenance["published_at"] = _canonical_utc_timestamp(provenance["published_at"])
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="answer-key published_at must include a timezone") from exc

    source = payload["source"]
    exam = payload["exam"]
    if not exam.get("external_id") and not (exam.get("role") and exam.get("exam_date") and exam.get("year")):
        raise HTTPException(status_code=422, detail="exam identity needs external_id or role/date/year")
    if exam.get("exam_date"):
        try:
            date.fromisoformat(exam["exam_date"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="exam_date must be an ISO-8601 date") from exc
    batch_hash = _hash(payload)
    batch_id = f"qc-{batch_hash[:32]}"
    source_id = f"src-{batch_hash[:32]}"
    now = _now()
    rights_status = source.get("rights_status") or "unknown"
    redistribution_allowed = bool(source.get("redistribution_allowed", False))
    source_type = source["source_type"]
    provider = source["provider"]

    conn.execute(
        """INSERT INTO source_provider(name, provider_type, base_url, rights_notes)
           VALUES (?, 'adapter', ?, ?)
           ON CONFLICT(name) DO UPDATE SET base_url=COALESCE(excluded.base_url, source_provider.base_url)""",
        (provider, source.get("uri"), f"rights_status={rights_status}"),
    )
    provider_id = conn.execute("SELECT provider_id FROM source_provider WHERE name=?", (provider,)).fetchone()[0]
    conn.execute(
        """INSERT OR IGNORE INTO source_asset(
               source_id, provider_id, source_type, uri, content_type, sha256, acquired_at,
               rights_status, redistribution_allowed, metadata_json
           ) VALUES (?, ?, ?, ?, 'application/json', ?, ?, ?, ?, ?)""",
        (source_id, provider_id, source_type, source.get("uri"), batch_hash, now, rights_status,
         int(redistribution_allowed), _json({"adapter": source["adapter"],
         "adapter_version": source["adapter_version"], "exam_external_id": exam.get("external_id")})),
    )
    conn.execute(
        """INSERT OR IGNORE INTO import_batch(
               batch_id, adapter_name, adapter_version, started_at, finished_at, status, stats_json
           ) VALUES (?, ?, ?, ?, ?, 'staged', ?)""",
        (batch_id, source["adapter"], source["adapter_version"], now, now,
         _json({"questions": len(payload["questions"]), "schema_version": payload["schema_version"]})),
    )
    conn.execute(
        "INSERT OR IGNORE INTO import_batch_asset(batch_id, source_id, asset_role) VALUES (?, ?, 'question_batch')",
        (batch_id, source_id),
    )
    raw_bytes = raw_envelope if raw_envelope is not None else _json(payload).encode("utf-8")
    raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    observation_id = f"obs-{uuid.uuid4().hex}"
    conn.execute(
        """INSERT INTO source_observation(
               observation_id, batch_id, source_id, raw_sha256, raw_envelope, observed_at
           ) VALUES (?, ?, ?, ?, ?, ?)""",
        (observation_id, batch_id, source_id, raw_sha256, raw_bytes, now),
    )
    external_ids = [str(q.get("external_id") or q["number"]) for q in payload["questions"]]
    if any(not str(question["number"]).strip() for question in payload["questions"]):
        raise HTTPException(status_code=422, detail="question number must not be empty")
    if len(set(external_ids)) != len(external_ids):
        raise HTTPException(status_code=422, detail="question external_id values must be unique within a batch")
    ready = needs_review = 0
    record_ids = []
    for question in payload["questions"]:
        external_id = str(question.get("external_id") or question["number"])
        record_id = f"rec-{_hash([batch_id, external_id])[:32]}"
        record_ids.append(record_id)
        needs = list(question.get("needs_review_reasons", []))
        if not exam.get("role"):
            needs.append("exam_role_unavailable")
        if not exam.get("exam_date"):
            needs.append("exam_date_unavailable")
        if not exam.get("form_code"):
            needs.append("exam_form_unavailable")
        if rights_status not in ALLOWED_TO_PROMOTE:
            needs.append("source_rights_not_confirmed")
        provenance = question.get("answer_key_provenance") or {}
        if question.get("media_refs") or question.get("media_hashes"):
            needs.append("source_media_requires_review")
        option_texts = [_canonical_text(option["text"]) for option in question.get("options", [])]
        if len(option_texts) != len(set(option_texts)):
            needs.append("duplicate_option_content")
        if question.get("answer_key_status", "unknown") != "unknown" and not (
            provenance.get("authority") == "official_document"
            and re.fullmatch(r"[0-9a-fA-F]{64}", provenance.get("document_sha256", ""))
            and _valid_aware_timestamp(provenance.get("published_at")) and provenance.get("locator")
        ):
            needs.append("answer_key_provenance_unverified")
        elif question.get("answer_key_status", "unknown") != "unknown":
            needs.append("answer_key_requires_independent_review")
        if question.get("answer_key_status") in {"changed", "annulled"} and not provenance.get("supersedes_key_id"):
            needs.append("answer_key_predecessor_missing")
        status = "needs_review" if needs else "staged"
        ready += status == "staged"
        needs_review += status == "needs_review"
        normalized = {"exam": exam, "question": question, "source": source}
        conn.execute(
            """INSERT OR IGNORE INTO ingestion_record(
                   record_id, batch_id, source_id, external_id, raw_locator, record_type, status,
                   parser_confidence, raw_json, normalized_json, errors_json, created_at
               ) VALUES (?, ?, ?, ?, ?, 'question', ?, ?, ?, ?, ?, ?)""",
            (record_id, batch_id, source_id, external_id, question.get("raw_locator"), status,
             question.get("parser_confidence"), _json(question), _json(normalized), _json(needs), now),
        )
    persisted = conn.execute("SELECT status FROM import_batch WHERE batch_id=?", (batch_id,)).fetchone()
    counts = {row[0]: row[1] for row in conn.execute(
        "SELECT status, COUNT(*) FROM ingestion_record WHERE batch_id=? GROUP BY status", (batch_id,))}
    return {"batch_id": batch_id, "source_id": source_id, "status": persisted[0],
            "observation_id": observation_id, "raw_envelope_sha256": raw_sha256,
            "record_ids": record_ids,
            "questions": len(payload["questions"]), "ready_for_review": counts.get("staged", 0),
            "needs_review": counts.get("needs_review", 0)}


def _promote_record(conn: sqlite3.Connection, row: sqlite3.Row) -> tuple[str, bool]:
    data = json.loads(row["normalized_json"])
    exam, q, source = data["exam"], data["question"], data["source"]
    source_id = row["source_id"]
    if source.get("rights_status") not in ALLOWED_TO_PROMOTE:
        conn.execute("UPDATE ingestion_record SET errors_json=? WHERE record_id=?",
                     (_json(["source_rights_not_confirmed"]), row["record_id"]))
        return row["record_id"], False
    reasons = json.loads(row["errors_json"])
    if reasons:
        return row["record_id"], False

    key_status = q.get("answer_key_status", "unknown")
    key_provenance = q.get("answer_key_provenance") or {}
    has_verified_key = (
        key_status in {"provisional", "final", "changed", "annulled"}
        and key_provenance.get("authority") == "official_document"
        and re.fullmatch(r"[0-9a-fA-F]{64}", key_provenance.get("document_sha256", ""))
        and _valid_aware_timestamp(key_provenance.get("published_at")) and key_provenance.get("locator")
        and key_provenance.get("reviewed_by") and key_provenance.get("verified_at")
    )
    supersedes = key_provenance.get("supersedes_key_id")
    superseding_key = conn.execute("SELECT occurrence_id FROM answer_key WHERE answer_key_id=?", (supersedes,)).fetchone() if supersedes else None
    if has_verified_key and supersedes and not superseding_key:
        conn.execute("UPDATE ingestion_record SET errors_json=? WHERE record_id=?",
                     (_json(["answer_key_supersedes_unknown_version"]), row["record_id"]))
        return row["record_id"], False

    identity_hash = _question_identity(q)
    question_id = f"q-{identity_hash[:32]}"
    exam_key = _hash({"bank": exam["bank"], "organ": exam.get("organ"), "role": exam.get("role"),
                      "year": exam.get("year"), "exam_date": exam.get("exam_date"),
                      "external_id": exam.get("external_id")})
    exam_id = f"exam-{exam_key[:24]}"
    form_code = exam.get("form_code") or "unknown"
    form_id = f"form-{_hash([exam_id, form_code])[:24]}"
    occurrence_hash = _presentation_hash(q)
    number = str(q["number"])
    conflict = conn.execute(
        """SELECT presentation_hash, occurrence_id FROM question_occurrence
           WHERE form_id=? AND question_number=?""", (form_id, number)
    ).fetchone()
    if conflict and conflict["presentation_hash"] != occurrence_hash:
        conn.execute("UPDATE ingestion_record SET errors_json=? WHERE record_id=?",
                     (_json(["question_number_presentation_conflict"]), row["record_id"]))
        return row["record_id"], False

    conn.execute(
        """INSERT OR IGNORE INTO exam(exam_id, identity_key, bank, organ, role, year, exam_date, metadata_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (exam_id, exam_key, exam["bank"], exam.get("organ"), exam.get("role"), exam.get("year"),
         exam.get("exam_date"), _json({"external_id": exam.get("external_id")})),
    )
    conn.execute(
        "INSERT OR IGNORE INTO exam_form(form_id, exam_id, form_code, title, metadata_json) VALUES (?, ?, ?, ?, ?)",
        (form_id, exam_id, form_code, None, _json({"source_adapter": source["adapter"]})),
    )
    conn.execute(
        """INSERT OR IGNORE INTO question(
               question_id, question_type, canonical_stem_md, identity_hash, creation_kind,
               created_at, status, identity_version
           ) VALUES (?, ?, ?, ?, 'source_import', ?, 'active', ?)""",
        (question_id, q["type"], q["stem"], identity_hash, _now(), IDENTITY_VERSION),
    )
    option_ids = []
    for option in q.get("options", []):
        option_hash = _hash(_canonical_text(option["text"]))
        option_id = f"opt-{_hash([question_id, option_hash])[:28]}"
        conn.execute(
            "INSERT OR IGNORE INTO question_option(option_id, question_id, canonical_text_md, option_hash) VALUES (?, ?, ?, ?)",
            (option_id, question_id, option["text"], option_hash),
        )
        option_ids.append((option_id, option))
    stimulus_text = q.get("stimulus")
    if stimulus_text:
        stimulus_hash = _hash(_canonical_text(stimulus_text))
        stimulus_id = f"stim-{stimulus_hash[:28]}"
        conn.execute(
            "INSERT OR IGNORE INTO stimulus(stimulus_id, canonical_text_md, content_hash, metadata_json) VALUES (?, ?, ?, '{}')",
            (stimulus_id, stimulus_text, stimulus_hash),
        )
        conn.execute(
            "INSERT OR IGNORE INTO question_stimulus(question_id, stimulus_id, relation_type, display_order) VALUES (?, ?, 'context', 0)",
            (question_id, stimulus_id),
        )
    occurrence_id = conflict["occurrence_id"] if conflict else f"occ-{_hash([form_id, number, occurrence_hash])[:28]}"
    if superseding_key and superseding_key["occurrence_id"] != occurrence_id:
        conn.execute("UPDATE ingestion_record SET errors_json=? WHERE record_id=?",
                     (_json(["answer_key_supersedes_unknown_version"]), row["record_id"]))
        return row["record_id"], False
    conn.execute(
        """INSERT OR IGNORE INTO question_occurrence(
               occurrence_id, question_id, form_id, question_number, original_stem_md,
               presentation_hash, item_weight, metadata_json, presentation_version
           ) VALUES (?, ?, ?, ?, ?, ?, 1.0, ?, ?)""",
        (occurrence_id, question_id, form_id, number, q["stem"], occurrence_hash,
         _json({"subject": q.get("subject"), "topic_path": q.get("topic_path"),
                "external_id": row["external_id"], "source_hash": q.get("source_hash"),
                "source_id": source_id}), PRESENTATION_VERSION),
    )
    for position, (option_id, option) in enumerate(option_ids):
        conn.execute(
            """INSERT OR IGNORE INTO occurrence_option(
                   occurrence_id, option_id, display_label, display_position, original_text_md
               ) VALUES (?, ?, ?, ?, ?)""",
            (occurrence_id, option_id, option["label"], option.get("position", position), option["text"]),
        )
    batch_id = row["batch_id"]
    conn.execute(
        "INSERT OR IGNORE INTO exam_source_link(exam_id, source_id, external_exam_id) VALUES (?, ?, ?)",
        (exam_id, source_id, exam.get("external_id")),
    )
    conn.execute(
        """INSERT OR IGNORE INTO source_question_link(source_id, occurrence_id, batch_id, external_id, raw_locator)
           VALUES (?, ?, ?, ?, ?)""",
        (source_id, occurrence_id, batch_id, row["external_id"], q.get("raw_locator")),
    )
    if has_verified_key:
        key_version = f"{key_status}:{_hash(q.get('answer_key'))[:12]}"
        key_id = f"key-{_hash([occurrence_id, key_version])[:28]}"
        conn.execute(
            """INSERT OR IGNORE INTO answer_key(
                   answer_key_id, occurrence_id, key_version, official_response_json,
                   status, published_at, source_id, notes, authority_status,
                   source_document_sha256, supersedes_key_id, verified_by, verification_reason
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'human_verified_official_document', ?, ?, ?, ?)""",
            (key_id, occurrence_id, key_version, _json(q.get("answer_key")), key_status,
             key_provenance["published_at"], source_id, "Imported from reviewed official document",
             key_provenance["document_sha256"].lower(), supersedes,
             key_provenance["reviewed_by"], key_provenance["verification_reason"]),
        )
    conn.execute("UPDATE ingestion_record SET status='promoted' WHERE record_id=?", (row["record_id"],))
    return row["record_id"], True


def create_app(*, database_path: Path | None = None, project_root: Path | None = None) -> FastAPI:
    root = project_root or Path(__file__).resolve().parents[2]
    db_path = database_path or Path(os.environ.get("EI_DB_PATH", root / "data" / "exam_intelligence.sqlite"))
    app = FastAPI(title="Exam Intelligence Local API", version="0.1.0")
    app.state.db_path = db_path
    app.state.project_root = root

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.client.host if request.client else ""
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "testclient"
        if not loopback:
            return JSONResponse(status_code=403, content={"detail": "loopback clients only"})
        return await call_next(request)

    def connect() -> sqlite3.Connection:
        return open_db(db_path, project_root=root)

    @app.get("/api/v1/health")
    def health():
        with connect() as conn:
            version = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0]
        return {"status": "ok", "schema_version": int(version)}

    @app.get("/mini-qc", response_class=HTMLResponse)
    def mini_qc():
        return '''<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mini-QC · Exam Intelligence</title>
<style>
body{font:16px system-ui,sans-serif;max-width:780px;margin:2rem auto;padding:0 1rem;color:#18212b;background:#f6f8fa}
main{background:white;border:1px solid #d8dee4;border-radius:14px;padding:1.5rem;box-shadow:0 2px 8px #0001}
button,select{font:inherit;padding:.55rem .8rem;border:1px solid #8c959f;border-radius:8px;background:white;cursor:pointer}
button.primary{background:#0969da;color:white;border-color:#0969da}.option{display:block;padding:.7rem;border:1px solid #d8dee4;border-radius:8px;margin:.5rem 0}
fieldset{border:0;padding:0;margin:1rem 0}.muted{color:#59636e}.status{min-height:1.5rem}.confidence{display:flex;gap:1rem}
</style></head><body><main><h1>Mini-QC</h1>
<p class="muted">Questões do banco canônico. A confiança é registrada antes de o gabarito aparecer.</p>
<label>Modo <select id="mode"><option value="learn">Aprender</option><option value="validate">Validar</option><option value="exam">Simular prova</option></select></label>
<button id="start" class="primary">Iniciar sessão</button><p id="status" class="status" role="status"></p>
<section id="quiz" hidden><p id="progress" class="muted"></p><p id="stimulus"></p><h2 id="stem"></h2><form id="answerForm">
<div id="options"></div><label id="textWrap" hidden>Resposta <input id="textAnswer" autocomplete="off"></label>
<fieldset><legend>Confiança antes do feedback (1–5)</legend><div class="confidence" id="confidence"></div></fieldset>
<button class="primary" type="submit">Responder</button></form><p id="feedback" aria-live="polite"></p>
<button id="next" hidden>Próxima questão</button></section></main>
<script>
const $=id=>document.getElementById(id);let sessionId=null,current=null,startedAt=0,position=0,total=0,correct=0,scored=0;
function message(text){$('status').textContent=text}
async function api(url,options={}){const response=await fetch(url,{headers:{'Content-Type':'application/json'},...options});if(!response.ok)throw new Error(`API ${response.status}`);return response.json()}
function confidenceControls(){const root=$('confidence');root.replaceChildren();for(let n=1;n<=5;n++){const label=document.createElement('label');label.textContent=String(n);const input=document.createElement('input');input.type='radio';input.name='confidence';input.value=String(n);input.required=true;label.prepend(input);root.append(label)}}
async function nextQuestion(){current=await api(`/api/v1/sessions/${sessionId}/next`);$('feedback').textContent='';$('next').hidden=true;if(current.complete){$('stem').textContent=`Sessão concluída: ${correct} acertos em ${scored} questões avaliadas com gabarito final.`;$('answerForm').hidden=true;return}
position++;$('progress').textContent=`Questão ${position} de ${total} · ${current.question_id}`;$('stimulus').textContent=(current.stimulus||[]).join('\n\n');$('stimulus').hidden=!(current.stimulus||[]).length;$('stem').textContent=current.stem;$('options').replaceChildren();$('textWrap').hidden=current.options.length>0;$('textAnswer').value='';
for(const option of current.options){const label=document.createElement('label');label.className='option';const radio=document.createElement('input');radio.type='radio';radio.name='answer';radio.value=option.label;label.append(radio,document.createTextNode(` ${option.label}) ${option.text}`));$('options').append(label)}
confidenceControls();$('answerForm').hidden=false;startedAt=Date.now()}
$('start').addEventListener('click',async()=>{try{message('Carregando questões…');const bank=await api('/api/v1/question-bank/questions?limit=50');const items=[...new Map(bank.items.filter(q=>q.occurrence_id).map(q=>[q.question_id,{question_id:q.question_id,occurrence_id:q.occurrence_id}])).values()];if(!items.length){message('Ainda não há questões promovidas no banco canônico.');return}total=Math.min(items.length,10);const result=await api('/api/v1/sessions',{method:'POST',body:JSON.stringify({mode:$('mode').value,items:items.slice(0,total),context:{session_goal:'Prática de questões'}})});sessionId=result.session_id;position=0;correct=0;scored=0;$('quiz').hidden=false;$('start').disabled=true;message('Sessão registrada no banco local.');await nextQuestion()}catch(error){message(`Não foi possível iniciar: ${error.message}`)}});
$('answerForm').addEventListener('submit',async event=>{event.preventDefault();if(!current||$('feedback').textContent)return;const confidence=document.querySelector('input[name="confidence"]:checked');if(!confidence){message('Registre sua confiança antes de responder.');return}const selected=document.querySelector('input[name="answer"]:checked');const answer=current.options.length?(selected?.value??null):($('textAnswer').value.trim()||null);try{const result=await api(`/api/v1/sessions/${sessionId}/attempts`,{method:'POST',body:JSON.stringify({session_item_id:current.session_item_id,first_response:answer,final_response:answer,confidence:Number(confidence.value),response_time_ms:Date.now()-startedAt})});if(result.correctness!==null){scored++;if(result.correctness===1)correct++}$('feedback').textContent=result.correctness===null?'Tentativa salva. Gabarito final indisponível ou item anulado.':result.correctness===1?'Correta.':`Incorreta. Situação do gabarito: ${result.answer_key_status}.`;$('answerForm').hidden=true;$('next').hidden=false}catch(error){message(`Não foi possível salvar a tentativa: ${error.message}`)}});
$('next').addEventListener('click',async()=>{try{await nextQuestion()}catch(error){message(`Não foi possível carregar a próxima questão: ${error.message}`)}});
</script></body></html>'''

    @app.post("/api/v1/ingestion/qc-builder")
    async def ingest_qc_builder(request: Request):
        raw_envelope = await request.body()
        try:
            payload = json.loads(raw_envelope)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="request body must be JSON") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=422, detail="request body must be a JSON object")
        with connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                result = _stage_batch(conn, payload, root, raw_envelope)
                conn.commit()
                return result
            except Exception:
                conn.rollback()
                raise

    @app.get("/api/v1/ingestion/batches/{batch_id}")
    def ingestion_batch(batch_id: str):
        with connect() as conn:
            batch = conn.execute("SELECT * FROM import_batch WHERE batch_id=?", (batch_id,)).fetchone()
            if not batch:
                raise HTTPException(status_code=404, detail="batch not found")
            counts = {row[0]: row[1] for row in conn.execute(
                "SELECT status, COUNT(*) FROM ingestion_record WHERE batch_id=? GROUP BY status", (batch_id,)
            )}
        return {"batch_id": batch_id, "status": batch["status"],
                "stats": json.loads(batch["stats_json"]), "records_by_status": counts}

    @app.post("/api/v1/ingestion/records/{record_id}/hre-rank")
    async def hre_rank(record_id: str, request: Request):
        body = await _request_object(request)
        budget = body.get("candidate_budget", 100)
        if type(budget) is not int or not 1 <= budget <= 500:
            raise HTTPException(status_code=422, detail="candidate_budget must be an integer from 1 to 500")
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            record = conn.execute("SELECT * FROM ingestion_record WHERE record_id=?", (record_id,)).fetchone()
            if not record:
                raise HTTPException(status_code=404, detail="ingestion record not found")
            normalized = json.loads(record["normalized_json"] or "{}")
            question, exam = normalized.get("question", {}), normalized.get("exam", {})
            rows = conn.execute(
                """SELECT q.question_id, q.question_type, q.canonical_stem_md, q.identity_hash,
                          o.occurrence_id, o.question_number, o.metadata_json AS occurrence_metadata,
                          e.bank, e.year, e.role, e.metadata_json AS exam_metadata
                   FROM question q JOIN question_occurrence o ON o.question_id=q.question_id
                   JOIN exam_form f ON f.form_id=o.form_id JOIN exam e ON e.exam_id=f.exam_id
                   WHERE q.status='active'
                   ORDER BY CASE WHEN q.identity_hash=? THEN 0 ELSE 1 END,
                            CASE WHEN e.bank=? AND e.year=? THEN 0 ELSE 1 END,
                            CASE WHEN e.role=? THEN 0 ELSE 1 END, q.question_id, o.occurrence_id
                   LIMIT ?""",
                (_question_identity(question), exam.get("bank"), exam.get("year"), exam.get("role"), budget),
            ).fetchall()
            candidates = []
            for row in rows:
                occurrence_metadata = json.loads(row["occurrence_metadata"] or "{}")
                exam_metadata = json.loads(row["exam_metadata"] or "{}")
                options = [dict(option) for option in conn.execute(
                    """SELECT display_label AS label, original_text_md AS text FROM occurrence_option
                       WHERE occurrence_id=? ORDER BY display_position""", (row["occurrence_id"],)
                )]
                candidates.append({
                    "question_id": row["question_id"], "occurrence_id": row["occurrence_id"],
                    "type": row["question_type"], "stem": row["canonical_stem_md"], "options": options,
                    "stimulus": " ".join(_question_stimulus(conn, row["question_id"])),
                    "number": row["question_number"], "bank": row["bank"], "year": row["year"],
                    "role": row["role"], "exam_external_id": exam_metadata.get("external_id"),
                })
            cache_key = hre_cache_key(question, exam, candidates, budget=budget)
            cached_row = conn.execute("SELECT result_json FROM hre_match_cache WHERE cache_key=?", (cache_key,)).fetchone()
            cache_hit = cached_row is not None
            if cached_row:
                result = json.loads(cached_row["result_json"])
            else:
                result = rank_observation(question, exam, candidates, budget=budget)
                conn.execute(
                    "INSERT INTO hre_match_cache(cache_key,engine_version,result_json,created_at) VALUES(?,?,?,?)",
                    (cache_key, result["engine_version"], _json(result), _now()),
                )
            run_id = f"hre-{uuid.uuid4().hex}"
            conn.execute(
                """INSERT INTO hre_run(run_id,record_id,cache_key,candidate_budget,candidates_scored,status,result_json,created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (run_id, record_id, cache_key, budget, result["candidates_scored"], result["status"], _json(result), _now()),
            )
            conn.commit()
        return {"run_id": run_id, "cache_hit": cache_hit, **result}

    @app.post("/api/v1/ingestion/batches/{batch_id}/review")
    async def review_batch(batch_id: str, request: Request):
        body = await _request_object(request)
        reviewer = body.get("reviewer")
        decisions = body.get("decisions")
        if not isinstance(reviewer, str) or not reviewer.strip() or not isinstance(decisions, list) or not decisions:
            raise HTTPException(status_code=422, detail="reviewer and non-empty decisions are required")
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM import_batch WHERE batch_id=?", (batch_id,)).fetchone():
                raise HTTPException(status_code=404, detail="batch not found")
            updated = []
            for decision in decisions:
                if not isinstance(decision, dict) or not isinstance(decision.get("external_id"), str) or decision.get("decision") not in {"accepted", "rejected"} or not isinstance(decision.get("reason"), str) or not decision["reason"].strip():
                    raise HTTPException(status_code=422, detail="each decision requires external_id, accepted/rejected, and reason")
                row = conn.execute("SELECT * FROM ingestion_record WHERE batch_id=? AND external_id=?", (batch_id, decision["external_id"])).fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail=f"record {decision['external_id']} not found")
                snapshot = json.loads(row["normalized_json"] or "{}")
                if decision["decision"] == "accepted":
                    source, question = snapshot.get("source", {}), snapshot.get("question", {})
                    if source.get("rights_status") not in ALLOWED_TO_PROMOTE or question.get("media_refs"):
                        raise HTTPException(status_code=422, detail="rights must be confirmed and media references resolved before acceptance")
                    unresolved = json.loads(row["errors_json"] or "[]")
                    resolvable = decision.get("resolved_reasons", [])
                    protected = {"source_rights_not_confirmed", "answer_key_provenance_unverified",
                                 "source_media_requires_review", "duplicate_option_content",
                                 "source_question_number_unavailable", "question_type_ambiguous",
                                 "question_number_presentation_conflict", "answer_key_supersedes_unknown_version",
                                 "answer_key_predecessor_missing",
                                 "exam_role_unavailable", "exam_date_unavailable", "exam_form_unavailable"}
                    if (not isinstance(resolvable, list) or any(not isinstance(reason, str) for reason in resolvable)
                            or not set(resolvable).issubset(set(unresolved)) or set(resolvable) & protected
                            or set(unresolved) - set(resolvable)):
                        raise HTTPException(status_code=422, detail={
                            "message": "acceptance must resolve each listed reason explicitly; protected provenance/content issues require corrected source data",
                            "unresolved_reasons": sorted(set(unresolved) - set(resolvable)),
                        })
                    question["needs_review_reasons"] = [r for r in question.get("needs_review_reasons", []) if r not in resolvable]
                    if "answer_key_requires_independent_review" in resolvable:
                        provenance = question.get("answer_key_provenance")
                        if not isinstance(provenance, dict):
                            raise HTTPException(status_code=422, detail="official key provenance is required")
                        provenance["reviewed_by"] = reviewer.strip()
                        provenance["verified_at"] = _now()
                        provenance["verification_reason"] = decision["reason"].strip()
                        snapshot["question"]["answer_key_provenance"] = provenance
                    conn.execute("UPDATE ingestion_record SET normalized_json=?, errors_json='[]', status='staged' WHERE record_id=?",
                                 (_json(snapshot), row["record_id"]))
                else:
                    conn.execute("UPDATE ingestion_record SET status='needs_review', errors_json=? WHERE record_id=?",
                                 (_json([decision["reason"].strip()]), row["record_id"]))
                event_id = f"rev-{hashlib.sha256((row['record_id'] + _now() + decision['decision']).encode()).hexdigest()[:24]}"
                conn.execute("INSERT INTO ingestion_review_event VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (event_id, row["record_id"], reviewer.strip(), decision["decision"], decision["reason"].strip(), _now(), _json(decision)))
                updated.append({"external_id": decision["external_id"], "decision": decision["decision"]})
            conn.commit()
        return {"batch_id": batch_id, "reviewed": updated}

    @app.post("/api/v1/ingestion/batches/{batch_id}/promote")
    async def promote_batch(batch_id: str, request: Request):
        body = await _request_object(request)
        if body.get("confirm") is not True:
            raise HTTPException(status_code=400, detail="explicit confirm=true is required")
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            batch = conn.execute("SELECT batch_id FROM import_batch WHERE batch_id=?", (batch_id,)).fetchone()
            if not batch:
                raise HTTPException(status_code=404, detail="batch not found")
            rows = conn.execute(
                "SELECT * FROM ingestion_record WHERE batch_id=? AND status IN ('staged','needs_review') ORDER BY external_id",
                (batch_id,),
            ).fetchall()
            promoted = rejected = 0
            for row in rows:
                _, accepted = _promote_record(conn, row)
                promoted += accepted
                rejected += not accepted
                if not accepted and row["status"] != "needs_review":
                    conn.execute("UPDATE ingestion_record SET status='needs_review' WHERE record_id=?",
                                 (row["record_id"],))
            persisted = {row[0]: row[1] for row in conn.execute(
                "SELECT status, COUNT(*) FROM ingestion_record WHERE batch_id=? GROUP BY status", (batch_id,))}
            total = sum(persisted.values())
            promoted_total = persisted.get("promoted", 0)
            unresolved_total = total - promoted_total
            batch_status = "complete" if total and not unresolved_total else "partial" if promoted_total else "needs_review"
            conn.execute("UPDATE import_batch SET status=?, finished_at=? WHERE batch_id=?",
                         (batch_status, _now(), batch_id))
            conn.commit()
        return {"batch_id": batch_id, "promoted": promoted, "needs_review": rejected}

    @app.get("/api/v1/question-bank/questions")
    def question_bank(limit: int = 50, offset: int = 0, subject: str | None = None):
        if not 1 <= limit <= 200 or offset < 0:
            raise HTTPException(status_code=422, detail="limit must be 1..200 and offset non-negative")
        with connect() as conn:
            rows = conn.execute(
                """SELECT q.question_id, q.question_type, q.canonical_stem_md, q.identity_version,
                          o.occurrence_id, o.question_number, e.bank, e.organ, e.role, e.year,
                          o.metadata_json
                   FROM question q
                   LEFT JOIN question_occurrence o ON o.question_id=q.question_id
                   LEFT JOIN exam_form f ON f.form_id=o.form_id
                   LEFT JOIN exam e ON e.exam_id=f.exam_id
                   WHERE (? IS NULL OR json_extract(o.metadata_json, '$.subject')=?)
                   ORDER BY e.year DESC, e.bank, o.question_number, q.question_id
                   LIMIT ? OFFSET ?""",
                (subject, subject, limit, offset),
            ).fetchall()
            result = []
            for row in rows:
                occurrence_id = row["occurrence_id"]
                options = []
                if occurrence_id:
                    options = [dict(option) for option in conn.execute(
                        """SELECT display_label AS label, original_text_md AS text, display_position AS position
                           FROM occurrence_option WHERE occurrence_id=? ORDER BY display_position""",
                        (occurrence_id,),
                    )]
                metadata = json.loads(row["metadata_json"] or "{}")
                result.append({"question_id": row["question_id"], "question_type": row["question_type"],
                               "stem": row["canonical_stem_md"], "identity_version": row["identity_version"],
                               "occurrence_id": occurrence_id, "number": row["question_number"],
                               "bank": row["bank"], "organ": row["organ"], "role": row["role"],
                               "year": row["year"], "subject": metadata.get("subject"),
                               "topic_path": metadata.get("topic_path"), "options": options,
                               "stimulus": _question_stimulus(conn, row["question_id"])})
        return {"items": result, "limit": limit, "offset": offset}

    @app.post("/api/v1/sessions")
    async def create_session(request: Request):
        body = await _request_object(request)
        mode = body.get("mode", "learn")
        items = body.get("items")
        if items is None and isinstance(body.get("question_ids"), list):
            items = [{"question_id": qid} for qid in body["question_ids"]]
        if mode not in {"learn", "validate", "exam"} or not isinstance(items, list) or not items:
            raise HTTPException(status_code=422, detail="mode must be learn/validate/exam and items non-empty")
        if len(items) > 200 or any(not isinstance(x, dict) or not isinstance(x.get("question_id"), str)
                                   or (x.get("occurrence_id") is not None and not isinstance(x["occurrence_id"], str)) for x in items):
            raise HTTPException(status_code=422, detail="invalid session items")
        question_ids = [x["question_id"] for x in items]
        if len(set(question_ids)) != len(question_ids):
            raise HTTPException(status_code=422, detail="question_ids must be unique")
        session_id = f"ses-{hashlib.sha256((_now() + _json(items)).encode()).hexdigest()[:24]}"
        now = _now()
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT session_id FROM practice_session WHERE session_id=?", (session_id,)).fetchone()
            if existing:
                raise HTTPException(status_code=409, detail="session identifier collision")
            found = {row[0] for row in conn.execute(
                f"SELECT question_id FROM question WHERE question_id IN ({','.join('?' for _ in question_ids)})",
                question_ids,
            )}
            if found != set(question_ids):
                raise HTTPException(status_code=404, detail={"missing_question_ids": sorted(set(question_ids) - found)})
            if body.get("target_exam_id") and not conn.execute(
                "SELECT 1 FROM exam WHERE exam_id=?", (body["target_exam_id"],)
            ).fetchone():
                raise HTTPException(status_code=404, detail="target exam not found")
            conn.execute(
                "INSERT INTO practice_session(session_id, mode, target_exam_id, filter_snapshot_json, started_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, mode, body.get("target_exam_id"), _json(body.get("filters", {})), now),
            )
            context = body.get("context")
            if context is not None:
                allowed_context = {
                    "phase_code", "phase_model_version", "phase_reason_json", "session_goal",
                    "planned_minutes", "start_latency_seconds", "focused_seconds", "alertness_1_5",
                    "sleep_quality_1_5", "task_clarity_1_5", "perceived_difficulty_1_5",
                    "frustration_1_5", "distraction_events", "completion_status", "next_action",
                }
                if not isinstance(context, dict) or set(context) - allowed_context:
                    raise HTTPException(status_code=422, detail="invalid study context fields")
                integer_ranges = {"planned_minutes": (0, 10080), "start_latency_seconds": (0, 86400),
                                  "focused_seconds": (0, 86400), "alertness_1_5": (1, 5),
                                  "sleep_quality_1_5": (1, 5), "task_clarity_1_5": (1, 5),
                                  "perceived_difficulty_1_5": (1, 5), "frustration_1_5": (1, 5),
                                  "distraction_events": (0, 100000)}
                for field, (low, high) in integer_ranges.items():
                    value = context.get(field)
                    if value is not None and (type(value) is not int or not low <= value <= high):
                        raise HTTPException(status_code=422, detail=f"{field} must be an integer in {low}..{high}")
                for field in {"phase_code", "phase_model_version", "session_goal", "completion_status", "next_action"}:
                    if context.get(field) is not None and not isinstance(context[field], str):
                        raise HTTPException(status_code=422, detail=f"{field} must be a string")
                fields = {key: context[key] for key in allowed_context if key in context}
                if isinstance(fields.get("phase_reason_json"), (dict, list)):
                    fields["phase_reason_json"] = _json(fields["phase_reason_json"])
                columns = ["study_context_id", "session_id", "context_json", "created_at", *fields]
                values = [f"ctx-{session_id[4:]}", session_id, _json(context), now, *fields.values()]
                conn.execute(
                    f"INSERT INTO study_context({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                    values,
                )
            for position, spec in enumerate(items):
                qid = spec["question_id"]
                occurrences = conn.execute(
                    """SELECT o.occurrence_id, f.exam_id FROM question_occurrence o
                       JOIN exam_form f ON f.form_id=o.form_id WHERE o.question_id=? ORDER BY o.occurrence_id""", (qid,)
                ).fetchall()
                occurrence_id = spec.get("occurrence_id")
                if occurrence_id:
                    occurrence = next((o for o in occurrences if o["occurrence_id"] == occurrence_id
                                       and (not body.get("target_exam_id") or o["exam_id"] == body["target_exam_id"])), None)
                else:
                    eligible = [o for o in occurrences if not body.get("target_exam_id") or o["exam_id"] == body["target_exam_id"]]
                    if len(eligible) > 1:
                        raise HTTPException(status_code=422, detail=f"question {qid} has multiple occurrences; supply occurrence_id")
                    occurrence = eligible[0] if eligible else None
                if occurrence is None:
                    raise HTTPException(status_code=422, detail=f"question {qid} has no valid occurrence for this session")
                conn.execute(
                    "INSERT INTO session_item(session_item_id, session_id, display_position, question_id, occurrence_id, selection_reason) VALUES (?, ?, ?, ?, ?, ?)",
                    (f"si-{session_id[4:]}-{position:03}", session_id, position + 1, qid,
                     occurrence["occurrence_id"], body.get("selection_reason", "api_request")),
                )
            conn.commit()
        return {"session_id": session_id, "mode": mode, "items": len(question_ids), "started_at": now}

    @app.get("/api/v1/sessions/{session_id}/next")
    def next_question(session_id: str):
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT si.session_item_id, si.question_id, si.occurrence_id, si.display_position,
                          q.question_type, q.canonical_stem_md, si.first_shown_at, si.status
                   FROM session_item si JOIN question q ON q.question_id=si.question_id
                   WHERE si.session_id=? AND si.status IN ('shown','pending')
                   ORDER BY CASE si.status WHEN 'shown' THEN 0 ELSE 1 END, si.display_position LIMIT 1""", (session_id,),
            ).fetchone()
            if not row:
                if not conn.execute("SELECT 1 FROM practice_session WHERE session_id=?", (session_id,)).fetchone():
                    raise HTTPException(status_code=404, detail="session not found")
                return {"session_id": session_id, "complete": True}
            now = row["first_shown_at"] or _now()
            if row["status"] == "pending":
                conn.execute("UPDATE session_item SET status='shown', first_shown_at=? WHERE session_item_id=?",
                             (now, row["session_item_id"]))
            options = [dict(option) for option in conn.execute(
                """SELECT display_label AS label, original_text_md AS text, display_position AS position
                   FROM occurrence_option WHERE occurrence_id=? ORDER BY display_position""", (row["occurrence_id"],)
            )] if row["occurrence_id"] else []
            conn.commit()
        return {"session_id": session_id, "session_item_id": row["session_item_id"],
                "position": row["display_position"], "question_id": row["question_id"],
                "occurrence_id": row["occurrence_id"], "question_type": row["question_type"],
                "stem": row["canonical_stem_md"], "stimulus": _question_stimulus(conn, row["question_id"]),
                "options": options, "shown_at": now}

    @app.post("/api/v1/sessions/{session_id}/attempts")
    async def submit_attempt(session_id: str, request: Request):
        body = await _request_object(request)
        confidence = body.get("confidence")
        if type(confidence) is not int or not 1 <= confidence <= 5:
            raise HTTPException(status_code=422, detail="confidence 1..5 is required before feedback")
        response_time = body.get("response_time_ms")
        if response_time is not None and (type(response_time) is not int or not 0 <= response_time <= 86_400_000):
            raise HTTPException(status_code=422, detail="response_time_ms must be an integer from 0 to 86400000")
        item_id = body.get("session_item_id")
        if not item_id:
            raise HTTPException(status_code=422, detail="session_item_id is required")
        now = _now()
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            item = conn.execute(
                """SELECT si.*, q.question_type, q.canonical_stem_md, q.identity_hash, q.identity_version,
                          ps.target_exam_id, sp.scoring_policy_id, sp.code AS scoring_code,
                          sp.policy_version AS scoring_version, sp.config_json AS scoring_config
                   FROM session_item si JOIN practice_session ps ON ps.session_id=si.session_id
                   JOIN question q ON q.question_id=si.question_id
                   LEFT JOIN exam target_exam ON target_exam.exam_id=ps.target_exam_id
                   LEFT JOIN question_occurrence qo ON qo.occurrence_id=si.occurrence_id
                   LEFT JOIN exam_form qf ON qf.form_id=qo.form_id
                   LEFT JOIN exam occurrence_exam ON occurrence_exam.exam_id=qf.exam_id
                   LEFT JOIN scoring_policy sp ON sp.scoring_policy_id=COALESCE(target_exam.scoring_policy_id, occurrence_exam.scoring_policy_id)
                   WHERE si.session_item_id=? AND si.session_id=?""", (item_id, session_id),
            ).fetchone()
            if not item:
                raise HTTPException(status_code=404, detail="session item not found")
            if item["status"] == "answered":
                raise HTTPException(status_code=409, detail="attempt is append-only; item already answered")
            if item["status"] != "shown":
                raise HTTPException(status_code=409, detail="retrieve the next question before submitting an attempt")
            selected = body.get("final_response")
            first_response = body.get("first_response", selected)
            if selected is not None and not isinstance(selected, str):
                raise HTTPException(status_code=422, detail="final_response must be a string or null")
            if first_response is not None and not isinstance(first_response, str):
                raise HTTPException(status_code=422, detail="first_response must be a string or null")
            labels = {r[0] for r in conn.execute("SELECT display_label FROM occurrence_option WHERE occurrence_id=?", (item["occurrence_id"],))}
            if labels and selected is not None and selected not in labels:
                raise HTTPException(status_code=422, detail="final_response must match a displayed option label")
            key = conn.execute(
                """SELECT answer_key_id, key_version, official_response_json, status
                   FROM answer_key WHERE occurrence_id=? AND authority_status='human_verified_official_document'
                     AND status IN ('final','changed','annulled')
                   ORDER BY published_at DESC, answer_key_id DESC LIMIT 1""",
                (item["occurrence_id"],),
            ).fetchone() if item["occurrence_id"] else None
            key_status = key["status"] if key else "unknown"
            expected = json.loads(key["official_response_json"]) if key and key["official_response_json"] else None
            correctness = None
            score_value = None
            policy_config = json.loads(item["scoring_config"] or "{}") if item["scoring_config"] else {}
            if key_status in {"final", "changed"} and expected is not None:
                correctness = float(_json(selected) == _json(expected))
                score_key = "blank" if selected is None else ("correct" if correctness == 1.0 else "incorrect")
                score_value = float(policy_config.get(score_key, 1.0 if correctness else 0.0))
            elif key_status == "annulled":
                score_value = float(policy_config["annulled"]) if "annulled" in policy_config else None
            attempt_id = f"att-{hashlib.sha256((session_id + item_id + now).encode()).hexdigest()[:24]}"
            shown_at = item["first_shown_at"] or now
            snapshot = {
                "question_identity_hash": item["identity_hash"],
                "question_identity_version": item["identity_version"],
                "answer_key_id": key["answer_key_id"] if key else None,
                "answer_key_version": key["key_version"] if key else None,
                "answer_key_status": key_status,
                "official_response": expected,
                "scoring_policy": {"id": item["scoring_policy_id"], "code": item["scoring_code"] or "exact_response_v1",
                                   "version": item["scoring_version"] or 1, "config": policy_config},
            }
            seen_before = conn.execute(
                "SELECT COUNT(*) FROM attempt a JOIN session_item si ON si.session_item_id=a.session_item_id WHERE si.question_id=?",
                (item["question_id"],),
            ).fetchone()[0]
            answered_at = now
            conn.execute(
                """INSERT INTO attempt(
                       attempt_id, session_item_id, first_response_json, final_response_json,
                       answer_changed, response_status, correctness, score_value, confidence,
                       response_time_ms, seen_count_before, shown_at, confidence_recorded_at,
                       answered_at, answer_key_id_used, scoring_snapshot_json
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (attempt_id, item_id, _json(first_response), _json(selected),
                 int(_json(first_response) != _json(selected)),
                 "blank" if selected is None else "answered", correctness, score_value, confidence,
                 response_time, seen_before, shown_at,
                 now, answered_at,
                 key["answer_key_id"] if key else None, _json(snapshot)),
            )
            conn.execute("UPDATE session_item SET status='answered' WHERE session_item_id=?", (item_id,))
            conn.commit()
        return {"attempt_id": attempt_id, "correctness": correctness, "score_value": score_value,
                "answer_key_status": key_status, "answer_key_version": key["key_version"] if key else None}

    @app.get("/api/v1/sessions/{session_id}/results")
    def session_results(session_id: str):
        with connect() as conn:
            if not conn.execute("SELECT 1 FROM practice_session WHERE session_id=?", (session_id,)).fetchone():
                raise HTTPException(status_code=404, detail="session not found")
            rows = conn.execute(
                """SELECT si.display_position, si.question_id, a.attempt_id, a.correctness,
                          a.score_value, a.confidence, a.response_time_ms, a.scoring_snapshot_json
                   FROM session_item si LEFT JOIN attempt a ON a.session_item_id=si.session_item_id
                   WHERE si.session_id=? ORDER BY si.display_position""", (session_id,),
            ).fetchall()
        return {"session_id": session_id, "items": [
            {**dict(row), "scoring_snapshot": json.loads(row["scoring_snapshot_json"] or "{}")}
            for row in rows
        ]}

    @app.get("/api/v1/sessions/{session_id}/diagnostics/topics")
    def topic_diagnostic(session_id: str):
        with connect() as conn:
            if not conn.execute("SELECT 1 FROM practice_session WHERE session_id=?", (session_id,)).fetchone():
                raise HTTPException(status_code=404, detail="session not found")
            rows = conn.execute(
                """SELECT COALESCE(json_extract(o.metadata_json, '$.topic_path'),
                                   json_extract(o.metadata_json, '$.subject'), 'Unclassified') AS topic,
                          COUNT(a.attempt_id) AS attempts,
                          SUM(CASE WHEN a.correctness IS NOT NULL THEN 1 ELSE 0 END) AS scored,
                          SUM(CASE WHEN a.correctness=1 THEN 1 ELSE 0 END) AS correct,
                          AVG(a.confidence) AS mean_confidence,
                          AVG(a.response_time_ms) AS mean_response_time_ms
                   FROM session_item si
                   JOIN question_occurrence o ON o.occurrence_id=si.occurrence_id
                   JOIN attempt a ON a.session_item_id=si.session_item_id
                   WHERE si.session_id=?
                   GROUP BY topic ORDER BY topic""", (session_id,),
            ).fetchall()
        topics = []
        for row in rows:
            item = dict(row)
            item["correct"] = int(item["correct"] or 0)
            item["accuracy"] = item["correct"] / item["scored"] if item["scored"] else None
            topics.append(item)
        return {"session_id": session_id, "topics": topics}

    return app


app = create_app()
