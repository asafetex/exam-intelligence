"""Private, rebuildable index of explicitly-manifested official exam PDFs.

The index is a discovery aid only. It does not create evidence assertions,
review questions, or promote records. Source PDFs, manifests, and the SQLite
index must remain outside the Git workspace.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import fitz


PARSER_VERSION = "official-pdf-text-v1"
ALLOWED_HOSTS = frozenset({"cdn.cebraspe.org.br"})
DOCUMENT_TYPE_ALIASES = {
    "official_question_booklet": "official_question_booklet",
    "official_exam_booklet": "official_question_booklet",
    "official_definitive_key": "official_definitive_key",
    "official_final_answer_key": "official_definitive_key",
}
_WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE official_source_document (
  document_id TEXT PRIMARY KEY,
  source_url TEXT NOT NULL,
  host TEXT NOT NULL,
  document_type TEXT NOT NULL,
  source_document_type TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  private_path TEXT NOT NULL,
  exam_id TEXT,
  exam_year INTEGER,
  exam_form TEXT,
  cargo TEXT,
  rights_note TEXT NOT NULL,
  page_count INTEGER NOT NULL,
  parser_version TEXT NOT NULL,
  indexed_at TEXT NOT NULL,
  UNIQUE(source_url,sha256,document_type)
);
CREATE TABLE official_source_page (
  document_id TEXT NOT NULL REFERENCES official_source_document(document_id),
  page_number INTEGER NOT NULL,
  text TEXT NOT NULL,
  words_json TEXT NOT NULL,
  source_locator TEXT NOT NULL,
  PRIMARY KEY(document_id,page_number)
);
CREATE TABLE official_page_token (
  document_id TEXT NOT NULL,
  page_number INTEGER NOT NULL,
  token TEXT NOT NULL,
  PRIMARY KEY(document_id,page_number,token),
  FOREIGN KEY(document_id,page_number)
    REFERENCES official_source_page(document_id,page_number)
);
CREATE INDEX official_page_token_lookup ON official_page_token(token,document_id,page_number);
"""


@dataclass(frozen=True)
class PageCandidate:
    document_id: str
    source_url: str
    document_type: str
    sha256: str
    exam_id: str | None
    exam_year: int | None
    exam_form: str | None
    cargo: str | None
    page_number: int
    source_locator: str
    score: float
    matched_tokens: int
    query_tokens: int


@dataclass(frozen=True)
class SearchResult:
    candidates: tuple[PageCandidate, ...]
    abstained: bool
    abstention_reason: str | None


def _assert_private(path: Path, label: str) -> Path:
    resolved = path.expanduser().resolve()
    root = _WORKSPACE_ROOT.resolve()
    if resolved == root or root in resolved.parents:
        raise ValueError(f"{label} must remain outside the Git workspace")
    return resolved


def _normalise(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_url(value: Any) -> tuple[str, str]:
    if not isinstance(value, str):
        raise ValueError("source_url must be a string")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS
            or parsed.port is not None or parsed.username or parsed.password):
        raise ValueError("source_url is not an allowlisted official HTTPS URL")
    return value, parsed.hostname


def _load_manifest(path: Path) -> list[dict[str, Any]]:
    manifest = _assert_private(path, "Manifest")
    if not manifest.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest.name}")
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for line_number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on manifest line {line_number}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"Manifest line {line_number} must be an object")
        url, host = _canonical_url(item.get("source_url"))
        raw_type = item.get("document_type")
        document_type = DOCUMENT_TYPE_ALIASES.get(raw_type) if isinstance(raw_type, str) else None
        if document_type is None:
            raise ValueError(f"Unsupported official document_type on line {line_number}")
        digest = item.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            raise ValueError(f"Invalid SHA-256 on manifest line {line_number}")
        private_path = _assert_private(Path(str(item.get("private_path", ""))), "Source PDF")
        year = None
        if item.get("exam_year") not in (None, ""):
            try:
                year = int(item["exam_year"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid exam_year on manifest line {line_number}") from exc
            if year < 1900 or year > 2100:
                raise ValueError(f"Invalid exam_year on manifest line {line_number}")
        required_text = ("rights_note",)
        values = {key: item.get(key) for key in required_text}
        if any(not isinstance(value, str) or not value.strip() for value in values.values()):
            raise ValueError(f"Missing rights metadata on manifest line {line_number}")
        identity_values = {key: item.get(key) for key in ("exam_id", "exam_form", "cargo")}
        if any(value is not None and not isinstance(value, str) for value in identity_values.values()):
            raise ValueError(f"Invalid optional exam identity metadata on manifest line {line_number}")
        identity = (url, digest.lower(), document_type)
        if identity in seen:
            raise ValueError(f"Duplicate document in manifest on line {line_number}")
        seen.add(identity)
        entries.append({
            "source_url": url,
            "host": host,
            "document_type": document_type,
            "source_document_type": raw_type,
            "sha256": digest.lower(),
            "private_path": private_path,
            "exam_id": identity_values["exam_id"].strip() if identity_values["exam_id"] else None,
            "exam_year": year,
            "exam_form": identity_values["exam_form"].strip() if identity_values["exam_form"] else None,
            "cargo": identity_values["cargo"].strip() if identity_values["cargo"] else None,
            "rights_note": values["rights_note"].strip(),
        })
    if not entries:
        raise ValueError("Manifest contains no official documents")
    return entries


def _extract_pdf(path: Path) -> list[tuple[str, list[list[Any]]]]:
    try:
        with fitz.open(path) as document:
            if document.is_encrypted or document.page_count < 1:
                raise ValueError("PDF is encrypted or has no pages")
            result = []
            for page in document:
                text = page.get_text("text") or ""
                words = page.get_text("words") or []
                if text.strip() and words:
                    result.append((text, [list(word[:5]) for word in words]))
                else:
                    result.append((text, []))
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"Unreadable PDF: {path.name}") from exc
    if not any(text.strip() for text, _ in result):
        raise ValueError(f"PDF has no extractable text: {path.name}")
    return result


def build_official_source_index(manifest_path: Path, index_path: Path) -> dict[str, int]:
    """Build a private SQLite index atomically from a JSONL document manifest.

    Expected manifest fields: source_url, document_type, sha256, private_path,
    and rights_note. Exam identity fields are optional and remain null when not
    established; the index is only a candidate finder, never a source of truth.
    """
    manifest = _assert_private(manifest_path, "Manifest")
    destination = _assert_private(index_path, "Index database")
    entries = _load_manifest(manifest)
    for entry in entries:
        source = entry["private_path"]
        if not source.is_file():
            raise FileNotFoundError(f"Source PDF not found: {source.name}")
        if _sha256_file(source) != entry["sha256"]:
            raise ValueError(f"Source PDF hash mismatch: {source.name}")
        entry["pages"] = _extract_pdf(source)

    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp",
                                     dir=destination.parent)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        conn = sqlite3.connect(temporary)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(SCHEMA)
            with conn:
                now = datetime.now(timezone.utc).isoformat()
                for entry in entries:
                    document_id = hashlib.sha256(
                        f"{entry['source_url']}\0{entry['sha256']}\0{entry['document_type']}".encode()
                    ).hexdigest()
                    conn.execute("""INSERT INTO official_source_document VALUES
                      (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                        document_id, entry["source_url"], entry["host"], entry["document_type"],
                        entry["source_document_type"], entry["sha256"], str(entry["private_path"]),
                        entry["exam_id"], entry["exam_year"], entry["exam_form"], entry["cargo"],
                        entry["rights_note"], len(entry["pages"]), PARSER_VERSION, now))
                    for page_number, (text, words) in enumerate(entry["pages"], start=1):
                        locator = f"{entry['source_url']}#page={page_number}"
                        conn.execute("""INSERT INTO official_source_page
                          (document_id,page_number,text,words_json,source_locator) VALUES(?,?,?,?,?)""",
                          (document_id, page_number, text,
                           json.dumps(words, ensure_ascii=False, separators=(",", ":")), locator))
                        tokens = sorted({token for token in _normalise(text).split() if len(token) >= 3})
                        conn.executemany("INSERT INTO official_page_token VALUES(?,?,?)",
                                         [(document_id, page_number, token) for token in tokens])
        finally:
            conn.close()
        os.replace(temporary, destination)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
    return {"documents": len(entries), "pages": sum(len(e["pages"]) for e in entries),
            "parser_version": PARSER_VERSION}


def _window_similarity(query_tokens: list[str], page_tokens: list[str]) -> tuple[float, int]:
    if not query_tokens or not page_tokens:
        return 0.0, 0
    positions_by_token: dict[str, list[int]] = {}
    for position, token in enumerate(page_tokens):
        positions_by_token.setdefault(token, []).append(position)
    offsets_by_token: dict[str, int] = {}
    for offset, token in enumerate(query_tokens):
        if len(token) >= 5 and token in positions_by_token:
            offsets_by_token.setdefault(token, offset)
    anchors = sorted(offsets_by_token, key=lambda token: (len(positions_by_token[token]), token))[:3]
    if not anchors:
        anchors = [token for token in query_tokens[:8] if token in positions_by_token][:3]
        offsets_by_token = {token: query_tokens.index(token) for token in anchors}
    start_votes: dict[int, int] = {}
    for anchor in anchors:
        for position in positions_by_token[anchor]:
            start = max(0, position - offsets_by_token[anchor])
            start_votes[start] = start_votes.get(start, 0) + 1
    # Repeated boilerplate can yield many offsets. Score only the most supported
    # starts; this bounds fuzzy comparisons independently of booklet length.
    starts = sorted(start_votes, key=lambda start: (-start_votes[start], start))[:16]
    best_score, best_matches = 0.0, 0
    delta = max(2, math.ceil(len(query_tokens) * 0.08))
    for start in starts:
        for shift in (-1, 0, 1):
            left = max(0, start + shift)
            for extra in sorted({-delta, 0, delta}):
                length = len(query_tokens) + extra
                if length <= 0:
                    continue
                right = min(len(page_tokens), left + length)
                candidate = page_tokens[left:right]
                score = SequenceMatcher(None, query_tokens, candidate, autojunk=False).ratio()
                if score > best_score:
                    best_score = score
                    best_matches = sum(1 for token in query_tokens if token in candidate)
    return best_score, best_matches


def search_official_source_index(index_path: Path, statement: str, *, limit: int = 20,
                                 minimum_score: float = 0.72,
                                 tie_margin: float = 0.02) -> SearchResult:
    """Return ranked page candidates; never accepts or writes a reconstruction."""
    index = _assert_private(index_path, "Index database")
    if not index.is_file():
        raise FileNotFoundError(f"Official source index not found: {index.name}")
    if not isinstance(statement, str) or len(_normalise(statement).split()) < 6:
        return SearchResult((), True, "query_too_short")
    if limit < 1 or limit > 500 or not 0 <= minimum_score <= 1 or not 0 <= tie_margin <= 1:
        raise ValueError("Invalid search limit or score threshold")
    query_tokens = _normalise(statement).split()
    conn = sqlite3.connect(f"file:{index.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        anchors = list(dict.fromkeys(token for token in query_tokens if len(token) >= 5))
        if not anchors:
            anchors = list(dict.fromkeys(query_tokens))
        if not anchors:
            return SearchResult((), True, "query_too_short")
        frequencies = {row[0]: row[1] for row in conn.execute(
            """SELECT token,count(*) FROM official_page_token
              WHERE token IN ({}) GROUP BY token""".format(
                ",".join("?" for _ in anchors)), anchors)}
        anchors = sorted(anchors, key=lambda token: (frequencies.get(token, 0), token))[:8]
        placeholders = ",".join("?" for _ in anchors)
        page_rows = conn.execute(f"""SELECT p.*,d.source_url,d.document_type,d.sha256,d.exam_id,
            d.exam_year,d.exam_form,d.cargo,d.document_id FROM official_source_page p
            JOIN official_source_document d USING(document_id)
            WHERE (p.document_id,p.page_number) IN (
              SELECT document_id,page_number FROM official_page_token WHERE token IN ({placeholders})
              GROUP BY document_id,page_number HAVING COUNT(DISTINCT token)>=?
            )""", (*anchors, min(2, len(anchors)))).fetchall()
        candidates: list[PageCandidate] = []
        for row in page_rows:
            score, matched = _window_similarity(query_tokens, _normalise(row["text"]).split())
            if score < minimum_score:
                continue
            candidates.append(PageCandidate(
                document_id=row["document_id"], source_url=row["source_url"],
                document_type=row["document_type"], sha256=row["sha256"], exam_id=row["exam_id"],
                exam_year=row["exam_year"], exam_form=row["exam_form"], cargo=row["cargo"],
                page_number=row["page_number"], source_locator=row["source_locator"],
                score=round(score, 6), matched_tokens=matched, query_tokens=len(query_tokens)))
    finally:
        conn.close()
    candidates.sort(key=lambda c: (-c.score, c.source_url, c.page_number, c.document_id))
    if not candidates:
        return SearchResult((), True, "no_candidate_above_threshold")
    top_score = candidates[0].score
    tied = [candidate for candidate in candidates if top_score - candidate.score <= tie_margin]
    if len(tied) > 1:
        return SearchResult(tuple(candidates[:limit]), True, "ambiguous_top_candidates")
    return SearchResult(tuple(candidates[:limit]), False, None)


def candidate_as_dict(candidate: PageCandidate) -> dict[str, Any]:
    """Serialize a candidate without exposing source bytes or local filesystem paths."""
    return asdict(candidate)
