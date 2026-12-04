from __future__ import annotations

import base64
import hashlib
import mimetypes
import re
import shutil
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from .models import Alternative, Comment, ImageAsset, Question

QID_RE = re.compile(r"\bQ\s?(\d{3,})\b", re.I)
YEAR_RE = re.compile(r"Ano\s*:\s*(\d{4})", re.I)
VOTE_RE = re.compile(r"(?:\+|curtidas?|likes?|votos?)\s*[: ]?\s*(\d+)|\b(\d+)\s*(?:curtidas?|likes?|votos?)\b", re.I)
ANSWER_RE = re.compile(r"(?:Gabarito(?:\s+oficial(?:\s+da\s+banca)?)?|Resposta\s+correta)\s*[:\-]?\s*([A-E]|Certo|Errado)", re.I)

# Prefer stable semantic attributes from the 2026 UI. Older selectors stay as fallbacks.
QUESTION_SELECTORS = [
    '[data-e2e="question-item"]',
    "div.js-question-item",
    "div.q-question-item",
    "article[data-question-id]",
    "[data-question-id]",
]

COMMENT_SELECTORS = [
    '[data-e2e="belt-comment-card"]',
    ".q-comment-item",
    ".js-comment-item",
    "[data-comment-id]",
    ".comment-item",
    ".comment",
]


def clean_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _first_text(node: Tag, selectors: Iterable[str]) -> str:
    for selector in selectors:
        hit = node.select_one(selector)
        if hit:
            text = clean_text(hit.get_text(" ", strip=True))
            if text:
                return text
    return ""


def _find_question_nodes(soup: BeautifulSoup) -> list[Tag]:
    for selector in QUESTION_SELECTORS:
        nodes = [x for x in soup.select(selector) if isinstance(x, Tag)]
        if nodes:
            # Drop nested duplicates: retain the smallest semantic card for each node.
            unique: list[Tag] = []
            node_ids = {id(n) for n in nodes}
            for node in nodes:
                if any(id(parent) in node_ids for parent in node.parents if isinstance(parent, Tag)):
                    continue
                unique.append(node)
            return unique or nodes

    # Final fallback for a single-question saved page.
    main = soup.select_one("main") or soup.body or soup
    return [main] if isinstance(main, Tag) else []


def _extract_qid(node: Tag, soup: BeautifulSoup) -> Optional[str]:
    # 2026 rendered pages expose an explicit Q123 anchor per question card.
    for a in node.select('a[href*="/questoes-de-concursos/questoes/"]'):
        txt = clean_text(a.get_text(" ", strip=True))
        m = QID_RE.search(txt)
        if m:
            return f"Q{m.group(1)}"

    for attr in ("data-question-id", "data-id", "id"):
        raw = node.get(attr)
        if raw:
            m = QID_RE.search(str(raw)) or re.search(r"(?:question|questao)[-_]?(\d{3,})", str(raw), re.I)
            if m:
                return f"Q{m.group(1)}"

    # Input names in the 2026 page contain question-4305188-alternatives.
    inp = node.select_one('input[name^="question-"][name$="-alternatives"]')
    if inp:
        m = re.search(r"question-(\d{3,})-alternatives", str(inp.get("name", "")), re.I)
        if m:
            return f"Q{m.group(1)}"

    for candidate in [node.get_text(" ", strip=True), soup.title.get_text(" ", strip=True) if soup.title else ""]:
        m = QID_RE.search(candidate)
        if m:
            return f"Q{m.group(1)}"
    return None


def _extract_source_url(node: Tag, base_url: Optional[str]) -> Optional[str]:
    a = node.select_one('a[href*="/questoes-de-concursos/questoes/"]')
    if a and a.get("href"):
        return urljoin(base_url or "https://www.qconcursos.com", str(a.get("href")))
    return base_url


def _metadata_from_info(node: Tag) -> dict:
    # 2026 UI has a print-only dl with stable dt/dd pairs.
    meta: dict[str, Optional[str | int]] = {
        "year": None,
        "board": None,
        "organization": None,
        "exam": None,
    }
    dl = node.select_one(".print-question-metadata dl")
    if dl:
        for group in dl.find_all("div", recursive=False):
            dt = group.find("dt")
            dd = group.find("dd")
            if not dt or not dd:
                continue
            label = clean_text(dt.get_text(" ", strip=True)).rstrip(":").lower()
            value = clean_text(dd.get_text(" ", strip=True))
            if label == "ano" and value.isdigit():
                meta["year"] = int(value)
            elif label == "banca":
                meta["board"] = value or None
            elif label in {"órgão", "orgao"}:
                meta["organization"] = value or None
            elif label == "prova":
                meta["exam"] = value or None
        if any(meta.values()):
            return meta

    info = _first_text(node, [".q-question-info", ".question-info", ".q-question-header"])
    whole = clean_text(node.get_text(" ", strip=True))
    text = info or whole[:2500]

    year = None
    m = YEAR_RE.search(text)
    if m:
        year = int(m.group(1))

    def between(label: str, next_labels: list[str]) -> Optional[str]:
        next_group = "|".join(re.escape(x) for x in next_labels)
        pat = re.compile(rf"{re.escape(label)}\s*:\s*(.*?)(?=\s+(?:{next_group})\s*:|$)", re.I)
        mm = pat.search(text)
        return clean_text(mm.group(1)) if mm and clean_text(mm.group(1)) else None

    return {
        "year": year,
        "board": between("Banca", ["Órgão", "Orgao", "Prova", "Disciplina"]),
        "organization": between("Órgão", ["Prova", "Disciplina"]) or between("Orgao", ["Prova", "Disciplina"]),
        "exam": between("Prova", ["Disciplina", "Assuntos", "Alternativas"]),
    }


def _extract_statement(node: Tag) -> tuple[str, Optional[str]]:
    # Current UI: statement has a print semantic class. Associated/shared text
    # may use different wrappers depending on question type.
    statement_node = node.select_one(".print-question-statement")
    associated_node = node.select_one(
        ".print-question-associated-text, .print-question-text, "
        # 2026 QC print DOM: shared/associated passages are rendered inside
        # each question card as a print-only block immediately before the
        # statement. This block may contain text, an image, or both.
        ".print-question-card-content > .print-block.mb-4, "
        ".q-question-text, .question-text, [data-role='question-text'], "
        "[data-e2e='question-associated-text'], [data-e2e='question-text'], "
        "[data-e2e*='shared-text'], [data-role='associated-text']"
    )

    if statement_node:
        statement = clean_text(statement_node.get_text(" ", strip=True))
        associated = clean_text(associated_node.get_text(" ", strip=True)) if associated_node else ""
        return statement, associated or None

    body = node.select_one(".q-question-body, .question-body") or node
    statement_node = body.select_one(".q-question-enunciation, .question-enunciation, [data-role='enunciation']")
    if statement_node:
        statement = clean_text(statement_node.get_text(" ", strip=True))
    else:
        alt_block = body.select_one("fieldset.form-group, .q-question-options, .alternatives, [data-role='alternatives']")
        chunks = []
        for child in body.find_all(["p", "div"], recursive=True):
            if alt_block is not None and (child is alt_block or alt_block in child.parents):
                continue
            classes = " ".join(child.get("class", []))
            if re.search(r"question-info|breadcrumb|buttons|comment|alternative|option|feedback", classes, re.I):
                continue
            txt = clean_text(child.get_text(" ", strip=True))
            if len(txt) >= 20:
                chunks.append(txt)
        statement = chunks[0] if chunks else ""

    associated = clean_text(associated_node.get_text(" ", strip=True)) if associated_node else ""
    return statement, associated or None


def _extract_images(node: Tag) -> list[ImageAsset]:
    assets: list[ImageAsset] = []
    seen: set[tuple[str, str]] = set()

    def add_from(container: Optional[Tag], context: str) -> None:
        if not container:
            return
        for img in container.find_all("img", src=True):
            src = str(img.get("src") or "").strip()
            if not src:
                continue
            key = (src, context)
            if key in seen:
                continue
            seen.add(key)
            assets.append(ImageAsset(
                original_src=src,
                context=context,
                alt_text=clean_text(str(img.get("alt") or "")) or None,
            ))

    statement = node.select_one(".print-question-statement, .q-question-enunciation, .question-enunciation, [data-role='enunciation']")
    associated = node.select_one(
        ".print-question-associated-text, .print-question-text, "
        ".print-question-card-content > .print-block.mb-4, "
        ".q-question-text, .question-text, [data-role='question-text'], "
        "[data-e2e='question-associated-text'], [data-e2e='question-text'], "
        "[data-e2e*='shared-text'], [data-role='associated-text']"
    )
    add_from(statement, "statement")
    add_from(associated, "associated_text")

    for alt in node.select('[data-e2e="question-alternative"][data-label]'):
        label = clean_text(str(alt.get("data-label") or "")).upper()
        add_from(alt, f"alternative:{label}" if label else "alternative")

    # Older UI alternatives. Avoid scanning the entire card because avatars and other
    # decorative images live in comments/tooling and are not part of the question.
    if not node.select('[data-e2e="question-alternative"][data-label]'):
        for idx, alt in enumerate(node.select("label.q-radio-button, .js-choose-alternative, [data-alternative]"), start=1):
            add_from(alt, f"alternative:{idx}")

    # Deduplicate a source repeated in both responsive/print wrappers while preferring
    # its first semantic context.
    by_src: dict[str, ImageAsset] = {}
    for asset in assets:
        by_src.setdefault(asset.original_src, asset)
    return list(by_src.values())


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _materialize_images(questions: list[Question], source_html: Path, asset_dir: Path) -> None:
    asset_dir.mkdir(parents=True, exist_ok=True)

    for q in questions:
        qdir = asset_dir / q.question_id
        for idx, asset in enumerate(q.images, start=1):
            src = asset.original_src
            parsed = urlparse(src)
            source_path: Optional[Path] = None
            raw_bytes: Optional[bytes] = None
            mime: Optional[str] = None

            if src.startswith("data:"):
                m = re.match(r"data:([^;,]+)?(?:;base64)?,(.*)$", src, re.S)
                if m:
                    mime = m.group(1) or "application/octet-stream"
                    payload = m.group(2)
                    try:
                        raw_bytes = base64.b64decode(payload)
                    except Exception:
                        raw_bytes = unquote(payload).encode("utf-8", errors="replace")
            elif parsed.scheme in {"", "file"}:
                raw_path = unquote(parsed.path or src)
                if parsed.scheme == "file":
                    source_path = Path(raw_path)
                else:
                    source_path = (source_html.parent / raw_path).resolve()
                if not source_path.exists() or not source_path.is_file():
                    source_path = None

            if source_path is None and raw_bytes is None:
                # Remote/unresolved image: keep original_src for a later acquisition pass.
                continue

            if source_path is not None:
                mime = mimetypes.guess_type(source_path.name)[0] or "application/octet-stream"
                suffix = source_path.suffix or mimetypes.guess_extension(mime) or ".bin"
            else:
                suffix = mimetypes.guess_extension(mime or "") or ".bin"

            qdir.mkdir(parents=True, exist_ok=True)
            dest = qdir / f"{idx:02d}{suffix.lower()}"
            if source_path is not None:
                shutil.copy2(source_path, dest)
            else:
                dest.write_bytes(raw_bytes or b"")

            asset.local_path = str(Path("assets") / q.question_id / dest.name).replace("\\", "/")
            asset.sha256 = _sha256_file(dest)
            asset.mime_type = mime or mimetypes.guess_type(dest.name)[0]
            asset.size_bytes = dest.stat().st_size


def _alt_state(candidate: Tag) -> tuple[Optional[bool], Optional[bool]]:
    classes = " ".join(candidate.get("class", []))
    text = clean_text(candidate.get_text(" ", strip=True))
    # 2026 rendered state: correct = green, user's wrong selected = red.
    correct = None
    selected = None
    if re.search(r"(?:bg|border)-green-", classes, re.I) or candidate.get("data-correct") == "true":
        correct = True
    if re.search(r"(?:bg|border)-red-", classes, re.I):
        correct = False
        selected = True
    if candidate.get("aria-checked") == "true" or candidate.get("data-selected") == "true":
        selected = True
    if re.search(r"\bcorreta\b", str(candidate.get("aria-label", "")), re.I):
        correct = True
    return correct, selected


def _extract_alternatives(node: Tag) -> list[Alternative]:
    found: list[Alternative] = []
    seen_labels: set[str] = set()

    # 2026 UI: one label per alternative, with stable data-label.
    current = node.select('[data-e2e="question-alternative"][data-label]')
    if current:
        for candidate in current:
            label = clean_text(str(candidate.get("data-label", ""))).upper()
            if not re.fullmatch(r"[A-E]", label) or label in seen_labels:
                continue
            text_node = candidate.select_one(".print-alternative-text")
            text = clean_text((text_node or candidate).get_text(" ", strip=True))
            if not text_node:
                text = re.sub(rf"^{re.escape(label)}\s*", "", text, count=1, flags=re.I)
            correct, selected = _alt_state(candidate)
            found.append(Alternative(label=label, text=text, is_correct=correct, is_selected=selected))
            seen_labels.add(label)
        if len(found) >= 2:
            return found

    # Older structures.
    candidates = node.select("label.q-radio-button, .js-choose-alternative, [data-alternative]")
    for candidate in candidates:
        label_node = candidate.select_one(".q-option-item")
        text_node = candidate.select_one(".q-item-enum, .js-alternative-content, .alternative-content")
        label = clean_text(label_node.get_text(" ", strip=True) if label_node else "")
        if not re.fullmatch(r"[A-E]", label or "", re.I):
            raw = clean_text(candidate.get_text(" ", strip=True))
            m = re.match(r"^([A-E])(?:\s|[.)-])+", raw, re.I)
            label = m.group(1).upper() if m else ""
        text = clean_text(text_node.get_text(" ", strip=True) if text_node else "")
        if not text:
            raw = clean_text(candidate.get_text(" ", strip=True))
            text = re.sub(r"^[A-E](?:\s|[.)-])+", "", raw, count=1, flags=re.I)
        if label and text and label.upper() not in seen_labels:
            correct, selected = _alt_state(candidate)
            found.append(Alternative(label=label.upper(), text=text, is_correct=correct, is_selected=selected))
            seen_labels.add(label.upper())

    if len(found) < 2:
        for raw in node.stripped_strings:
            txt = clean_text(raw)
            m = re.match(r"^([A-E])\s*[.)-]?\s+(.{3,})$", txt, re.I)
            if m and m.group(1).upper() not in seen_labels:
                found.append(Alternative(label=m.group(1).upper(), text=m.group(2)))
                seen_labels.add(m.group(1).upper())
    return found[:8]


def _extract_feedback(node: Tag, alternatives: list[Alternative]) -> tuple[Optional[str], Optional[str], Optional[bool], Optional[str]]:
    feedback_node = node.select_one('[data-e2e="question-feedback"], .question-feedback, .q-question-feedback')
    feedback = clean_text(feedback_node.get_text(" ", strip=True)) if feedback_node else ""

    correct: Optional[str] = None
    selected: Optional[str] = None
    answered_correct: Optional[bool] = None

    if feedback:
        if re.search(r"\b(?:Parabéns|Você acertou|Acertou)\b", feedback, re.I):
            answered_correct = True
        elif re.search(r"\b(?:Incorreto|Você errou|Errado)\b", feedback, re.I):
            answered_correct = False
        m = ANSWER_RE.search(feedback)
        if m:
            correct = m.group(1).upper()

    # Color state is rendered by the 2026 UI after answering.
    for alt in alternatives:
        if alt.is_correct is True:
            correct = correct or alt.label
        if alt.is_selected is True:
            selected = alt.label

    # If the question was answered correctly, the green alternative is also the selected one.
    if answered_correct is True and correct:
        selected = correct
        for alt in alternatives:
            if alt.label == correct:
                alt.is_selected = True

    # Explicit markers used by older QC UI.
    if not correct:
        hit = node.select_one(".js-question-right-answer, .q-question-right-answer, [data-correct-answer]")
        if hit:
            raw = clean_text(hit.get("data-correct-answer") or hit.get_text(" ", strip=True))
            m = re.search(r"\b([A-E])\b", raw, re.I)
            if m:
                correct = m.group(1).upper()

    # Do NOT infer an official answer from the whole card text: student comments often
    # contain phrases such as "GABARITO B". Only trusted UI feedback/markers above
    # may set correct_answer.

    # Normalize per-alternative correctness when official answer is known.
    if correct and re.fullmatch(r"[A-E]", correct, re.I):
        for alt in alternatives:
            alt.is_correct = alt.label.upper() == correct.upper()

    return correct, selected, answered_correct, feedback or None


def _extract_discipline_topics(node: Tag) -> tuple[Optional[str], list[str]]:
    # Current UI encodes the visible discipline/topic hierarchy as links inside each card.
    # When there are more subjects than fit in the row, QC hides the overflow behind a
    # "+N assunto(s)" button. Those hidden names are still present in the print-only
    # breadcrumb, so recover them from there instead of silently losing taxonomy.
    anchors = node.select('a[href*="/questoes-de-concursos/disciplinas/"]')
    values: list[str] = []
    for a in anchors:
        value = clean_text(a.get_text(" ", strip=True))
        if value and value not in values:
            values.append(value)
    if values:
        discipline = values[0]
        topics = list(values[1:])

        overflow_count = 0
        for button in node.find_all("button"):
            raw = clean_text(button.get_text(" ", strip=True))
            m = re.fullmatch(r"(\d+)\s+assuntos?", raw, re.I)
            if m:
                overflow_count = int(m.group(1))
                break

        if overflow_count:
            visible_text = ", ".join(topics)
            prefix = f"{discipline} > "
            for span in node.select(".print-only span.font-medium"):
                full = clean_text(span.get_text(" ", strip=True))
                if not full.startswith(prefix):
                    continue
                remainder = full[len(prefix):].strip()
                if visible_text and remainder.startswith(visible_text):
                    hidden = remainder[len(visible_text):].lstrip(" ,")
                elif not visible_text:
                    hidden = remainder
                else:
                    hidden = ""
                if hidden:
                    # For the current UI a single hidden subject is common and can be
                    # recovered exactly, even when its own name contains commas. If QC
                    # ever hides multiple subjects in one flat print string, preserving
                    # the combined tail is safer than dropping data or splitting a
                    # subject name at its internal commas.
                    if hidden not in topics:
                        topics.append(hidden)
                break

        return discipline, list(dict.fromkeys(topics))

    crumbs = node.select(".q-question-breadcrumb a, .question-breadcrumb a, nav[aria-label*='breadcrumb' i] a")
    values = [clean_text(x.get_text(" ", strip=True)) for x in crumbs]
    values = [x for x in values if x and not QID_RE.search(x)]
    if values:
        return values[0], list(dict.fromkeys(values[1:]))
    return None, []


def _comment_score(node: Tag) -> Optional[int]:
    # 2026 UI: the like button body is just the current integer score.
    like = node.select_one('[data-e2e="belt-comment-like"]')
    if like:
        raw = clean_text(like.get_text(" ", strip=True))
        m = re.search(r"-?\d+", raw)
        if m:
            return int(m.group(0))

    raw = clean_text(node.get_text(" ", strip=True))
    m = VOTE_RE.search(raw)
    if m:
        return int(next(x for x in m.groups() if x is not None))
    for attr in ("data-votes", "data-likes", "data-score"):
        value = node.get(attr)
        if value and re.fullmatch(r"-?\d+", str(value)):
            return int(value)
    return None


def _comment_author(node: Tag) -> Optional[str]:
    explicit = _first_text(node, [".author", ".user-name", ".q-comment-user", "[data-role='author']"])
    if explicit:
        return explicit

    # Current card duplicates the author for mobile/desktop. Use the first p outside body.
    body = node.select_one('[data-e2e="belt-comment-body"]')
    for p in node.find_all("p"):
        if body is not None and (p is body or body in p.parents):
            continue
        txt = clean_text(p.get_text(" ", strip=True))
        if not txt:
            continue
        txt = re.sub(r"\s*[•·]\s*\S+\s*$", "", txt).strip()
        if txt:
            return txt

    avatar = node.select_one('img[data-slot="avatar-image"][alt]')
    if avatar:
        return clean_text(str(avatar.get("alt"))) or None
    return None


def _extract_comments(node: Tag, top_n: int) -> list[Comment]:
    candidates: list[Tag] = []
    for selector in COMMENT_SELECTORS:
        hits = [x for x in node.select(selector) if isinstance(x, Tag)]
        if hits:
            candidates = hits
            break

    results: list[Comment] = []
    seen: set[str] = set()
    for candidate in candidates:
        text_node = candidate.select_one('[data-e2e="belt-comment-body"], .comment-text, .q-comment-text, .content, [data-role="comment-text"]')
        if not text_node:
            continue
        text = clean_text(text_node.get_text(" ", strip=True))
        if len(text) < 12 or text in seen:
            continue
        seen.add(text)
        author = _comment_author(candidate)
        cls = " ".join(candidate.get("class", []))
        is_teacher = bool(re.search(r"professor|teacher|specialist", cls + " " + (author or ""), re.I))
        results.append(Comment(text=text, author=author, votes=_comment_score(candidate), is_teacher=is_teacher))

    if any(c.votes is not None for c in results):
        results.sort(key=lambda c: (c.votes is not None, c.votes if c.votes is not None else -10**9), reverse=True)
    for idx, c in enumerate(results[:top_n], start=1):
        c.rank = idx
    return results[:top_n]


def _content_hash(question: Question) -> str:
    basis = "|".join([
        question.question_id,
        question.statement,
        question.correct_answer or "",
        "||".join(f"{a.label}:{a.text}" for a in question.alternatives),
    ])
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def parse_html(html: str, *, source_file: Optional[str] = None, base_url: Optional[str] = None, top_comments: int = 5) -> list[Question]:
    soup = BeautifulSoup(html, "lxml")
    questions: list[Question] = []

    for node in _find_question_nodes(soup):
        qid = _extract_qid(node, soup)
        statement, associated = _extract_statement(node)
        images = _extract_images(node)
        alternatives = _extract_alternatives(node)
        correct, selected, answered_correct, feedback = _extract_feedback(node, alternatives)
        discipline, topics = _extract_discipline_topics(node)
        metadata = _metadata_from_info(node)

        if not qid and (not statement or len(alternatives) < 2):
            continue
        if not qid:
            fallback = hashlib.sha1((statement + "|" + "|".join(a.text for a in alternatives)).encode("utf-8")).hexdigest()[:12]
            qid = f"LOCAL-{fallback}"

        q = Question(
            question_id=qid,
            source_url=_extract_source_url(node, base_url),
            year=metadata["year"],
            board=metadata["board"],
            organization=metadata["organization"],
            exam=metadata["exam"],
            discipline=discipline,
            statement=statement,
            associated_text=associated,
            correct_answer=correct,
            selected_answer=selected,
            answered_correct=answered_correct,
            feedback_text=feedback,
            topics=topics,
            alternatives=alternatives,
            comments=_extract_comments(node, top_comments),
            images=images,
            source_file=source_file,
        )
        q.content_hash = _content_hash(q)
        questions.append(q)

    best: dict[str, Question] = {}
    for q in questions:
        score = len(q.statement) + 50 * len(q.alternatives) + 100 * len(q.comments) + (100 if q.correct_answer else 0)
        old = best.get(q.question_id)
        if old is None:
            best[q.question_id] = q
        else:
            old_score = len(old.statement) + 50 * len(old.alternatives) + 100 * len(old.comments) + (100 if old.correct_answer else 0)
            if score > old_score:
                best[q.question_id] = q
    return list(best.values())


def parse_file(
    path: str | Path, *, top_comments: int = 5, base_url: Optional[str] = None,
    asset_dir: str | Path | None = "data/assets",
) -> list[Question]:
    path = Path(path)
    html = path.read_text(encoding="utf-8", errors="replace")
    questions = parse_html(html, source_file=str(path), base_url=base_url, top_comments=top_comments)
    if asset_dir is not None:
        _materialize_images(questions, path, Path(asset_dir))
    return questions
