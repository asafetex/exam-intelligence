from __future__ import annotations

import json
from pathlib import Path

from .models import Alternative, ImageAsset, Question


def _coerce_item(item: dict) -> Question:
    raw_id = str(item.get("question_id") or item.get("id") or "").strip()
    # Old scraper used random UUIDs, so prefer a Q-ID embedded in URL/text when possible.
    import re, hashlib
    text_blob = " ".join(str(item.get(k) or "") for k in ("enunciado", "source_url", "url"))
    m = re.search(r"\bQ(\d{3,})\b", text_blob, re.I)
    if m:
        qid = f"Q{m.group(1)}"
    elif raw_id and raw_id.upper().startswith("Q"):
        qid = raw_id.upper()
    else:
        basis = (item.get("enunciado") or "") + "|" + "|".join(str(x) for x in item.get("alternativas", []))
        qid = "LEGACY-" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:12]

    alternatives = []
    for idx, alt in enumerate(item.get("alternativas") or []):
        if isinstance(alt, dict):
            alternatives.append(Alternative(label=chr(65 + idx), text=str(alt.get("texto") or ""), is_correct=alt.get("correta")))
        else:
            alternatives.append(Alternative(label=chr(65 + idx), text=str(alt)))

    correct = next((a.label for a in alternatives if a.is_correct is True), None)
    return Question(
        question_id=qid,
        year=int(item["ano"]) if str(item.get("ano") or "").isdigit() else None,
        board=item.get("banca") or None,
        organization=item.get("orgao") or None,
        exam=item.get("prova") or None,
        discipline=item.get("disciplina") or None,
        statement=item.get("enunciado") or "",
        associated_text=item.get("texto_associado") or None,
        correct_answer=correct,
        topics=[str(x) for x in (item.get("assuntos") or [])],
        alternatives=alternatives,
        images=[ImageAsset(original_src=str(x), context="legacy") for x in (item.get("imagens") or [])],
        source_file="legacy-import",
    )


def load_legacy(path: str | Path) -> list[Question]:
    path = Path(path)
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return []
    if raw.startswith("["):
        data = json.loads(raw)
    elif raw.startswith("{"):
        obj = json.loads(raw)
        data = obj if isinstance(obj, list) else [obj]
    else:
        data = [json.loads(line) for line in raw.splitlines() if line.strip()]
    return [_coerce_item(x) for x in data if isinstance(x, dict)]
