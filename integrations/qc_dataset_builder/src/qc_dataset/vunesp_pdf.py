"""Fail-closed local importer for VUNESP question and answer-key PDFs."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from .models import Alternative, Question


QUESTION_START = re.compile(r"(?im)^\s*(?:QUEST[AÃ]O\s*)?(\d{1,3})\s*[.)]\s*")
OPTION_START = re.compile(r"(?im)^\s*(?:\(([A-E])\)|([A-E])\))\s*")
ANSWER_PAIR = re.compile(r"(?<!\d)(\d{1,3})\s*(?:[-.) :]\s*)+([A-E])(?=\d|\s|$)", re.I)


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def extract_pdf_text(path: str | Path) -> tuple[str, int, int]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("Leitura de PDF requer pypdf. Rode setup.ps1 para instalar dependências.") from exc
    file = Path(path)
    if file.suffix.lower() != ".pdf" or not file.is_file():
        raise ValueError(f"PDF não encontrado: {file}")
    reader = PdfReader(str(file), strict=True)
    pages, chars, images = [], 0, 0
    for page in reader.pages:
        fragments = []
        page.extract_text(visitor_text=lambda text, cm, tm, font, size:
                          fragments.append((float(tm[4]), float(tm[5]), text)) if text.strip() else None)
        midpoint = float(page.mediabox.width) / 2
        columns = ([], [])
        for x, y, fragment in fragments:
            columns[0 if x < midpoint else 1].append((y, x, fragment))
        column_text = []
        for column in columns:
            if not column:
                continue
            ordered = sorted(column, key=lambda part: (-part[0], part[1]))
            lines = []
            current_y = None
            current_fragments = []
            for y, _, fragment in ordered:
                if current_y is not None and abs(y - current_y) > 0.5:
                    lines.append("".join(current_fragments))
                    current_fragments = []
                current_y = y
                current_fragments.append(fragment)
            if current_fragments:
                lines.append("".join(current_fragments))
            column_text.append("\n".join(lines))
        text = "\n".join(column_text)
        pages.append(text)
        chars += len(text.strip())
        resources = page.get("/Resources")
        xobjects = resources.get("/XObject") if resources else None
        if xobjects:
            for ref in xobjects.get_object().values():
                try:
                    if ref.get_object().get("/Subtype") == "/Image":
                        images += 1
                except Exception:
                    continue
    if chars < 100:
        raise ValueError(f"PDF sem camada de texto utilizável ({chars} caracteres). OCR de PDF escaneado ainda não está habilitado.")
    return "\n".join(pages), len(reader.pages), images


def parse_questions(text: str) -> list[dict]:
    # Some official VUNESP PDFs concatenate the running footer and the next
    # printed item number on the same extracted-text line.
    text = re.sub(r"(?i)(CONFIDENCIAL\s+AT[ÉE]\s+O\s+MOMENTO\s+DA\s+APLICA[ÇC][ÃA]O\.)\s*(\d{1,3}\s*[.)])",
                  r"\1\n\2", text)
    starts = [match for match in QUESTION_START.finditer(text)
              if not re.match(r"(?i)\s*(?:PROVA\b|EXAME\s+DE\s+CONHECIMENTOS\b)",
                              text[match.end():match.end() + 60])]
    if not starts:
        raise ValueError("Não encontrei início de questões numeradas no formato VUNESP esperado.")
    numbers = [int(m.group(1)) for m in starts]
    if len(numbers) != len(set(numbers)) or sorted(numbers) != list(range(1, len(numbers) + 1)):
        raise ValueError("Numeração da prova não é contínua desde 1; revise o PDF/caderno antes de importar.")
    parsed = []
    for idx, start in enumerate(starts):
        end = starts[idx + 1].start() if idx + 1 < len(starts) else len(text)
        block = text[start.end():end].strip()
        # Running VUNESP headers may be concatenated to an option marker by PDF extraction.
        block = re.sub(r"(?i)\b[A-Z0-9]{5,}/\d{3}-[^\n(]{1,60}(?=\([A-E]\))", " ", block)
        options = list(OPTION_START.finditer(block))
        if len(options) not in {4, 5}:
            raise ValueError(f"Questão {numbers[idx]}: esperava 4 ou 5 alternativas, encontrei {len(options)}.")
        labels = [(m.group(1) or m.group(2)).upper() for m in options]
        expected = list("ABCDE"[:len(options)])
        if labels != expected:
            raise ValueError(f"Questão {numbers[idx]}: alternativas fora de sequência ({labels}).")
        statement = _fold(block[:options[0].start()])
        if not statement:
            raise ValueError(f"Questão {numbers[idx]}: enunciado vazio após extração do PDF.")
        alternatives = []
        for option_idx, marker in enumerate(options):
            option_end = options[option_idx + 1].start() if option_idx + 1 < len(options) else len(block)
            value = _fold(block[marker.end():option_end])
            if not value:
                raise ValueError(f"Questão {numbers[idx]}: alternativa {labels[option_idx]} vazia.")
            alternatives.append({"label": labels[option_idx], "text": value})
        parsed.append({"number": numbers[idx], "statement": statement, "alternatives": alternatives})
    return sorted(parsed, key=lambda item: item["number"])


def parse_answer_key(text: str, *, version: str | int | None = None) -> dict[int, str]:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()
    match = re.search(r"GABARITO|VERSAO\s+\d+", normalized)
    if not match:
        raise ValueError("O arquivo de respostas não contém uma seção identificável como GABARITO.")
    key_text = normalized[match.end():]
    headings = list(re.finditer(r"\bVERSAO\s+(\d+)\b", normalized))
    if headings:
        if version is None:
            if len(headings) != 1:
                raise ValueError("O PDF contém várias versões; informe --key-version.")
            selected = headings[0]
        else:
            selected = next((item for item in headings if item.group(1) == str(version)), None)
            if selected is None:
                raise ValueError(f"Não encontrei a versão {version} no PDF de gabarito.")
        following = next((item for item in headings if item.start() > selected.start()), None)
        key_text = normalized[selected.end():following.start() if following else len(normalized)]
    elif version is not None:
        raise ValueError("Foi solicitada uma versão, mas o PDF não identifica blocos VERSAO n.")
    answers: dict[int, str] = {}
    for found in ANSWER_PAIR.finditer(key_text):
        number, answer = int(found.group(1)), found.group(2).upper()
        if number in answers and answers[number] != answer:
            raise ValueError(f"Gabarito ambíguo: questão {number} aparece com respostas divergentes.")
        answers[number] = answer
    if not answers:
        raise ValueError("Não reconheci pares número/resposta no gabarito. A importação foi cancelada.")
    expected = list(range(1, max(answers) + 1))
    if sorted(answers) != expected:
        raise ValueError("Numeração do gabarito tem lacunas; confira o caderno e a versão do gabarito.")
    return answers


def build_questions(question_text: str, key_text: str, *, exam_id: str, year: int,
                    booklet: str, source_url: str, question_file: str, key_file: str,
                    discipline: str | None = None,
                    key_version: str | int | None = None, exam_role: str | None = None,
                    exam_date: str | None = None) -> tuple[list[Question], dict]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", exam_id):
        raise ValueError("exam-id deve conter 2-40 caracteres: letras, números, hífen ou sublinhado.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", booklet):
        raise ValueError("booklet deve conter letras, números, hífen ou sublinhado; use o código/versão do caderno.")
    parsed = parse_questions(question_text)
    answers = parse_answer_key(key_text, version=key_version)
    question_numbers = {item["number"] for item in parsed}
    if question_numbers != set(answers):
        missing = sorted(question_numbers - set(answers))
        extra = sorted(set(answers) - question_numbers)
        raise ValueError(f"Questões e gabarito não conferem. Sem resposta: {missing}; respostas sem questão: {extra}.")
    parts = urlsplit(source_url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("source-url deve ser HTTPS para registrar a página oficial de origem.")
    result = []
    for item in parsed:
        answer = answers[item["number"]]
        if answer not in {alt["label"] for alt in item["alternatives"]}:
            raise ValueError(f"Gabarito {answer} da questão {item['number']} não existe nas alternativas.")
        qid = f"VUNESP-{exam_id.upper()}-{booklet.upper()}-{item['number']:03d}"
        alternatives = [Alternative(label=alt["label"], text=alt["text"], is_correct=alt["label"] == answer)
                        for alt in item["alternatives"]]
        hash_input = json.dumps({"statement": item["statement"], "alternatives": item["alternatives"],
                                 "answer": answer}, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
        result.append(Question(question_id=qid, source_url=source_url, year=year, board="VUNESP",
                               exam=exam_id, discipline=discipline, statement=item["statement"],
                               correct_answer=answer, official_key_status="official", alternatives=alternatives,
                               source_file=f"{Path(question_file).name};{Path(key_file).name}",
                               content_hash=digest, exam_question_number=str(item["number"]),
                               exam_role=exam_role, exam_date=exam_date, exam_form_code=booklet))
    report = {"exam_id": exam_id, "year": year, "booklet": booklet,
              "answer_key_version": str(key_version) if key_version is not None else None,
              "questions": len(result),
              "answer_key_items": len(answers), "source_url": source_url,
              "exam_role": exam_role, "exam_date": exam_date,
              "source_files": [Path(question_file).name, Path(key_file).name],
              "image_objects_detected": None}
    return result, report


def _signature(statement: str, alternatives: list[Alternative] | list[dict]) -> str:
    def clean(value: str) -> str:
        folded = unicodedata.normalize("NFKD", value).casefold()
        folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
        return re.sub(r"[^a-z0-9]+", "", folded)
    stem = clean(statement)
    options = []
    for alt in alternatives:
        label = alt.label if isinstance(alt, Alternative) else alt["label"]
        value = alt.text if isinstance(alt, Alternative) else alt["text"]
        options.append((label.upper(), clean(value)))
    return json.dumps([stem, options], ensure_ascii=False, separators=(",", ":"))


def reconcile_exact_questions(conn, questions: list[Question]) -> dict:
    """Report exact content matches while retaining one record per exam occurrence."""
    existing: dict[str, list[str]] = {}
    statement_index: dict[str, list[str]] = {}
    rows = conn.execute("SELECT question_id,statement FROM questions WHERE upper(board)='VUNESP'").fetchall()
    for row in rows:
        alternatives = conn.execute("SELECT label,text FROM alternatives WHERE question_id=? ORDER BY label", (row["question_id"],)).fetchall()
        signature = _signature(row["statement"], [{"label": alt["label"], "text": alt["text"]} for alt in alternatives])
        existing.setdefault(signature, []).append(row["question_id"])
        stem = _signature(row["statement"], [])
        statement_index.setdefault(stem, []).append(row["question_id"])
    exact_matches, possible = [], []
    for question in questions:
        signature = _signature(question.statement, question.alternatives)
        candidates = existing.get(signature, [])
        if candidates:
            exact_matches.append({"new_id": question.question_id, "matching_existing_ids": candidates})
            continue
        stem_candidates = statement_index.get(_signature(question.statement, []), [])
        if stem_candidates:
            possible.append({"new_id": question.question_id, "possible_existing_ids": stem_candidates})
    return {"exact_matches_preserved_as_occurrences": exact_matches,
            "new_occurrences": len(questions),
            "possible_duplicates_for_manual_review": possible}
