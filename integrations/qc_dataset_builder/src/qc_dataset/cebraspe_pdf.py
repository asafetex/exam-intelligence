"""Local importer for CEBRASPE C/E item exams and definitive answer-key PDFs."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from .models import Alternative, ImageAsset, Question


def extract_pdf_text(path: str | Path) -> tuple[str, int, int]:
    """Extract CEBRASPE PDFs in reading order rather than two-column layout."""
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
        text = page.extract_text() or ""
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
        raise ValueError(f"PDF sem camada de texto utilizável ({chars} caracteres). OCR ainda não está habilitado.")
    return "\n".join(pages), len(reader.pages), images


def preserve_question_images(path: str | Path, questions: list[Question],
                             asset_root: str | Path) -> dict:
    """Save non-decorative PDF images and attach page figures to nearby items."""
    from pypdf import PdfReader

    file = Path(path)
    reader = PdfReader(str(file), strict=True)
    by_number = {int(question.question_id.rsplit("-", 1)[1]): question for question in questions}
    root = Path(asset_root)
    detected = preserved = unhandled = decorative = 0
    for page_number, page in enumerate(reader.pages, start=1):
        resources = page.get("/Resources")
        xobjects = resources.get("/XObject") if resources else None
        if not xobjects:
            continue
        page_text = page.extract_text() or ""
        markers = [int(match.group(1)) for match in re.finditer(
            r"(?m)^\s*(\d{1,3})\s+(?=[^\W\d_])", page_text)]
        # A figure in an unnumbered passage before a page's first item is part
        # of the preceding CEBRASPE item context (as in the PRF mechanics PDF).
        target = by_number.get(min(markers) - 1) if markers else None
        for name, reference in xobjects.get_object().items():
            image = reference.get_object()
            if image.get("/Subtype") != "/Image":
                continue
            detected += 1
            width, height = int(image.get("/Width", 0)), int(image.get("/Height", 0))
            if width >= 1000 and height <= 200:
                decorative += 1
                continue
            filters = image.get("/Filter")
            if isinstance(filters, list):
                filters = filters[0] if filters else None
            if filters == "/DCTDecode":
                extension, mime = ".jpg", "image/jpeg"
            elif filters == "/JPXDecode":
                extension, mime = ".jp2", "image/jp2"
            else:
                unhandled += 1
                continue
            if target is None:
                unhandled += 1
                continue
            payload = image.get_data()
            digest = hashlib.sha256(payload).hexdigest()
            relative = Path("data/assets/cebraspe") / target.question_id / f"{digest}{extension}"
            destination = root / target.question_id / f"{digest}{extension}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                destination.write_bytes(payload)
            target.images.append(ImageAsset(
                original_src=f"{file.name}#page={page_number}#{name}",
                local_path=relative.as_posix(), sha256=digest, mime_type=mime,
                size_bytes=len(payload), context=f"Figura incorporada no caderno, página {page_number}.",
            ))
            preserved += 1
    return {"detected": detected, "preserved": preserved,
            "unhandled": unhandled, "decorative": decorative}


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _key_sections(text: str, cargo: str | None) -> str:
    markers = list(re.finditer(r"(?im)^\s*CARGO\s*(?:\d+\s*)?:?\s*(.+?)\s*$", text))
    if not markers:
        return text
    headings = {_fold(marker.group(1)).casefold() for marker in markers}
    if not cargo and len(headings) <= 1:
        return text
    if not cargo:
        raise ValueError("O PDF tem gabaritos de vários cargos; informe --cargo para selecionar um.")
    def identity(value: str) -> str:
        return unicodedata.normalize("NFKD", _fold(value)).encode("ascii", "ignore").decode().casefold()

    target = identity(cargo)
    if len(headings) == 1:
        heading = identity(next(iter(headings)))
        if target in heading or heading in target:
            return text
        raise ValueError(f"NÃ£o encontrei o cargo {cargo!r} entre os cabeÃ§alhos do gabarito.")
    selected = []
    for index, marker in enumerate(markers):
        heading = identity(marker.group(1))
        if target in heading or heading in target:
            end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
            selected.append(text[marker.start():end])
    if selected:
        return "\n".join(selected)
    raise ValueError(f"Não encontrei o cargo {cargo!r} entre os cabeçalhos do gabarito.")


def parse_answer_key(text: str, *, cargo: str | None = None) -> dict[int, str]:
    text = _key_sections(text, cargo)
    lines = text.splitlines()

    # Some official CEBRASPE keys flatten each 20-column row into two lines,
    # with the item numbers and C/E/X answers concatenated (for example,
    # ``Item9101112...`` / ``GabaritoCECC...``). Reconstruct sequential item
    # numbers using the answer count, and ignore zero-filled trailing cells.
    compact_answers: dict[int, str] = {}
    compact_rows = 0
    for index, line in enumerate(lines):
        item_match = re.match(r"\s*ITEM\s*(.*)$", line, re.I)
        if not item_match:
            continue
        key_idx = next((j for j in range(index + 1, min(index + 4, len(lines)))
                        if re.match(r"\s*GABARITO", lines[j], re.I)), None)
        if key_idx is None:
            continue
        item_text = item_match.group(1)
        answer_text = re.sub(r"(?i)^\s*GABARITO", "", lines[key_idx])
        answer_values = re.findall(r"[CEX]", answer_text.upper())
        if not answer_values:
            continue
        number_values = [int(value) for value in re.findall(r"\d{1,3}", item_text)
                         if 1 <= int(value) <= 120]
        if len(number_values) != len(answer_values):
            digits = "".join(re.findall(r"\d", item_text))
            candidates = [start for start in range(1, 121)
                          if "".join(str(number) for number in range(start, start + len(answer_values))) == digits]
            if len(candidates) != 1:
                continue
            number_values = list(range(candidates[0], candidates[0] + len(answer_values)))
        if len(number_values) != len(answer_values):
            continue
        compact_rows += 1
        for number, answer in zip(number_values, answer_values):
            previous = compact_answers.get(number)
            if previous and previous != answer:
                raise ValueError(f"Gabarito conflitante para o item {number}: {previous} e {answer}.")
            compact_answers[number] = answer
    if compact_rows and compact_answers:
        return compact_answers

    # Official definitive-key PDFs can extract each 20-item table as a line of
    # item numbers followed by a line of C/E/X values, without labels.
    table_answers: dict[int, str] = {}
    table_rows = 0
    for index, line in enumerate(lines[:-1]):
        number_tokens = re.findall(r"(?<!\d)\d{1,3}(?!\d)", line)
        answer_tokens = re.findall(r"(?<![A-Z])([CEX])(?![A-Z])", lines[index + 1].upper())
        if not number_tokens or len(number_tokens) != len(answer_tokens):
            continue
        if re.sub(r"\d{1,3}|\s+", "", line) or re.sub(r"[CEX]|\s+", "", lines[index + 1].upper()):
            continue
        numbers = [int(token) for token in number_tokens]
        if numbers != list(range(numbers[0], numbers[0] + len(numbers))) or numbers[0] < 1:
            continue
        for number, answer in zip(numbers, answer_tokens):
            previous = table_answers.get(number)
            if previous and previous != answer:
                raise ValueError(f"Gabarito conflitante para o item {number}: {previous} e {answer}.")
            table_answers[number] = answer
        table_rows += 1
    if table_rows and table_answers:
        return table_answers

    answers: dict[int, str] = {}
    table_count = 0
    for index, line in enumerate(lines):
        item_match = re.search(r"\bITEMS?\b\s*[:\-]?\s*(.*)$", line, re.I)
        if not item_match or re.search(r"\bGABARITO\b", line, re.I):
            continue
        item_text = item_match.group(1)
        key_idx = next((j for j in range(index + 1, min(index + 300, len(lines)))
                        if re.search(r"\bGABARITO\b", lines[j], re.I)), None)
        if key_idx is None:
            continue
        number_values = re.findall(r"(?<!\d)\d{1,3}(?!\d)", item_text)
        for row in lines[index + 1:key_idx]:
            number_values.extend(re.findall(r"(?<!\d)\d{1,3}(?!\d)", row))
        answer_line = re.sub(r"(?i).*?\bGABARITO\b\s*[:\-]?", "", lines[key_idx], count=1)
        answer_values = re.findall(r"(?<![A-Z])([CEX])(?![A-Z])", answer_line.upper())
        stop = next((j for j in range(key_idx + 1, len(lines))
                     if re.search(r"\bITEMS?\b|\bCARGO\b", lines[j], re.I)), len(lines))
        for row in lines[key_idx + 1:stop]:
            answer_values.extend(re.findall(r"(?<![A-Z])([CEX])(?![A-Z])", row.upper()))
        if len(number_values) != len(answer_values):
            raise ValueError(f"Tabela do gabarito desalinhada: {len(number_values)} itens e {len(answer_values)} respostas.")
        table_count += 1
        for raw_number, answer in zip(number_values, answer_values):
            number = int(raw_number)
            previous = answers.get(number)
            if previous and previous != answer:
                raise ValueError(f"Gabarito conflitante para o item {number}: {previous} e {answer}.")
            answers[number] = answer

    # Some text extractors flatten the two table rows into a single line.
    if not table_count:
        flattened = re.sub(r"\s+", " ", text)
        pairs = re.findall(r"(?i)\b(?:ITEM|QUEST[AÃƒ]O)\s*(\d{1,3})\s*(?:[:\-]?\s*)([CEX])\b", flattened)
        for raw_number, answer in pairs:
            answers[int(raw_number)] = answer.upper()
    if not answers:
        raise ValueError("Não encontrei tabela de itens e gabarito C/E/X no PDF.")
    return answers


def parse_items(text: str, expected_numbers: set[int]) -> list[dict]:
    lines = text.splitlines(keepends=True)
    offsets, position = [], 0
    for line in lines:
        offsets.append((position, position + len(line), line.rstrip("\r\n")))
        position += len(line)
    starts = []
    for line_start, line_end, line in offsets:
        match = re.fullmatch(r"\s*(\d{1,3})\s*[.)]?\s*", line)
        if match and int(match.group(1)) in expected_numbers:
            nearby = text[line_end:line_end + 180]
            if re.search(r"(?im)^\s*CEBRASPE\s*[–-]", nearby):
                continue  # Common page-number/header boundary, not an item marker.
            starts.append((line_start, line_end, int(match.group(1))))
    # If the PDF extractor joined the number and statement, accept an inline item
    # marker only when standalone markers did not recover most of the official key.
    if len({number for _, _, number in starts}) < max(1, int(0.75 * len(expected_numbers))):
        for line_start, line_end, line in offsets:
            # CEBRASPE PDFs commonly put the item number and its statement on
            # one line. Statements may start with lowercase or accented text.
            match = re.match(r"\s*(\d{1,3})[.)]?\s+(?=[^\W\d_])", line)
            if match and int(match.group(1)) in expected_numbers:
                starts.append((line_start, line_start + match.end(), int(match.group(1))))
    starts.sort()
    # A valid item number appears once in the exam. Duplicate text markers are
    # ambiguous; fail closed instead of silently assigning the wrong answer.
    unique = {}
    for start, end, number in starts:
        if number in unique:
            continue
        unique[number] = (start, end)
    missing = sorted(expected_numbers - set(unique))
    if missing:
        raise ValueError(f"Não localizei no caderno os itens do gabarito: {missing[:20]}.")
    parsed = []
    ordered = sorted(((bounds[0], number, bounds[1]) for number, bounds in unique.items()))
    for idx, (start, number, body_start) in enumerate(ordered):
        end = ordered[idx + 1][0] if idx + 1 < len(ordered) else len(text)
        statement = _fold(text[body_start:end])
        # Remove recurring page banners/footers while preserving the item prose.
        statement = _fold(re.sub(r"(?im)^\s*CEBRASPE\s*[–-].{0,100}(?:\n|$)", " ", statement))
        if not statement:
            raise ValueError(f"Item {number}: texto vazio após extração do PDF.")
        parsed.append({"number": number, "statement": statement})
    parsed.sort(key=lambda item: item["number"])
    return parsed


def build_questions(question_text: str, key_text: str, *, exam_id: str, year: int,
                    cargo: str, booklet: str, source_url: str,
                    question_file: str, key_file: str,
                    exam_date: str | None = None) -> tuple[list[Question], dict]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", exam_id):
        raise ValueError("exam-id deve conter 2-40 caracteres: letras, números, hífen ou sublinhado.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", booklet):
        raise ValueError("booklet deve conter letras, números, hífen ou sublinhado.")
    if not cargo.strip():
        raise ValueError("cargo é obrigatório para distinguir a prova e seu gabarito.")
    parts = urlsplit(source_url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("source-url deve ser HTTPS para registrar a origem oficial.")
    answers = parse_answer_key(key_text, cargo=cargo)
    items = parse_items(question_text, set(answers))
    cargo_slug = unicodedata.normalize("NFKD", cargo).encode("ascii", "ignore").decode()
    cargo_slug = re.sub(r"[^A-Za-z0-9]+", "-", cargo_slug).strip("-").upper()[:24] or "CARGO"
    questions = []
    for item in items:
        answer = answers[item["number"]]
        qid = f"CEBRASPE-{exam_id.upper()}-{cargo_slug}-{booklet.upper()}-{item['number']:03d}"
        annulled = answer == "X"
        alternatives = [Alternative(label="C", text="Certo", is_correct=False if not annulled else None),
                        Alternative(label="E", text="Errado", is_correct=False if not annulled else None)]
        if not annulled:
            alternatives[0 if answer == "C" else 1].is_correct = True
        digest = hashlib.sha256(json.dumps({"statement": item["statement"], "answer": answer},
                                           ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        questions.append(Question(question_id=qid, source_url=source_url, year=year,
            board="CEBRASPE", organization=cargo, exam=exam_id, statement=item["statement"],
            alternatives=alternatives, correct_answer=None if annulled else answer,
            official_key_status="annulled" if annulled else "official",
            source_file=f"{Path(question_file).name};{Path(key_file).name}", content_hash=digest,
            exam_question_number=str(item["number"]), exam_role=cargo, exam_date=exam_date,
            exam_form_code=booklet))
    return questions, {"exam_id": exam_id, "year": year, "board": "CEBRASPE", "cargo": cargo,
        "booklet": booklet, "exam_date": exam_date, "questions": len(questions), "answer_key_items": len(answers),
        "annulled_items": sum(answer == "X" for answer in answers.values()),
        "source_url": source_url, "source_files": [Path(question_file).name, Path(key_file).name]}
