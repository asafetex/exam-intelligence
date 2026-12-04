"""Append-only local archive for public police-exam source files.

This module stores source files byte-for-byte and records provenance. It does
not parse questions, interpret answer keys, or decide whether content is valid.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import shutil
import ssl
import sqlite3
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS exams (
    exam_id TEXT PRIMARY KEY,
    board TEXT NOT NULL,
    year INTEGER NOT NULL,
    institution TEXT NOT NULL,
    contest_name TEXT NOT NULL,
    role TEXT NOT NULL,
    jurisdiction TEXT,
    official_page_url TEXT,
    discovery_status TEXT NOT NULL DEFAULT 'cataloged',
    notes TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    exam_id TEXT NOT NULL REFERENCES exams(exam_id),
    artifact_type TEXT NOT NULL,
    version_label TEXT,
    source_url TEXT,
    source_page_url TEXT,
    source_file_name TEXT,
    local_path TEXT,
    sha256 TEXT,
    byte_size INTEGER,
    media_type TEXT,
    acquisition_status TEXT NOT NULL DEFAULT 'pending',
    acquisition_method TEXT,
    acquired_at TEXT,
    notes TEXT,
    UNIQUE(exam_id, artifact_type, version_label, source_file_name, sha256)
);
CREATE INDEX IF NOT EXISTS idx_exams_board_year ON exams(board, year);
CREATE INDEX IF NOT EXISTS idx_artifacts_status ON artifacts(acquisition_status);
CREATE INDEX IF NOT EXISTS idx_artifacts_hash ON artifacts(sha256);
CREATE TABLE IF NOT EXISTS acquisition_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    catalog_path TEXT NOT NULL,
    attempted INTEGER NOT NULL DEFAULT 0,
    acquired INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}'
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def open_raw_db(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._-")
    return value[:100] or "artifact"


def _artifact_path(raw_root: Path, exam: dict, item: dict, filename: str) -> Path:
    return (raw_root / _slug(exam["board"].lower()) / str(int(exam["year"])) /
            _slug(exam["exam_id"]) / _slug(item.get("artifact_type", "document")) /
            _slug(item.get("version_label") or "unversioned") / _slug(filename))


def _save_artifact(conn: sqlite3.Connection, exam: dict, item: dict, source: Path,
                   raw_root: Path, *, method: str, final_url: str | None = None) -> None:
    filename = item.get("file_name") or source.name
    digest = _sha256(source)
    target = _artifact_path(raw_root, exam, item, filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and _sha256(target) != digest:
        target = target.with_name(f"{target.stem}_{digest[:10]}{target.suffix}")
    if not target.exists():
        with source.open("rb") as src, tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".partial_", delete=False) as tmp:
            temp_path = Path(tmp.name)
            shutil.copyfileobj(src, tmp)
        temp_path.replace(target)
    stored_rel = target.resolve().relative_to(raw_root.resolve()).as_posix()
    artifact_id = item.get("artifact_id") or f"{exam['exam_id']}:{item.get('artifact_type','document')}:{_slug(item.get('version_label') or 'raw')}:{digest[:16]}"
    conn.execute("""INSERT INTO artifacts
        (artifact_id, exam_id, artifact_type, version_label, source_url,
         source_page_url, source_file_name, local_path, sha256, byte_size,
         media_type, acquisition_status, acquisition_method, acquired_at, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'acquired', ?, ?, ?)
        ON CONFLICT(artifact_id) DO UPDATE SET
         source_url=excluded.source_url, source_page_url=excluded.source_page_url,
         source_file_name=excluded.source_file_name, local_path=excluded.local_path, sha256=excluded.sha256,
         byte_size=excluded.byte_size, media_type=excluded.media_type,
         acquisition_status='acquired', acquisition_method=excluded.acquisition_method,
         acquired_at=excluded.acquired_at, notes=excluded.notes""",
        (artifact_id, exam["exam_id"], item.get("artifact_type", "document"),
         item.get("version_label"), item.get("source_url") or final_url,
         item.get("source_page_url") or exam.get("official_page_url"), filename,
         stored_rel, digest, target.stat().st_size,
         item.get("media_type") or mimetypes.guess_type(filename)[0] or "application/pdf",
         method, _now(), item.get("notes")))


def _download(url: str, destination: Path, *, max_bytes: int = 250_000_000) -> tuple[int, str]:
    if urlparse(url).scheme != "https" or not urlparse(url).netloc:
        raise ValueError(f"Somente URL HTTPS pública é aceita: {url}")

    class HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urlparse(newurl).scheme != "https":
                raise ValueError("Redirecionamento para HTTP bloqueado.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    # Prefer the platform trust store (Schannel on Windows), which can include
    # government-site issuers absent from certifi. Fall back to Mozilla's CA
    # bundle only when the platform store is unavailable. Verification stays on.
    try:
        tls_context = ssl.create_default_context()
    except Exception:
        try:
            import certifi
            tls_context = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            raise
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=tls_context), HttpsOnlyRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "PoliceExamRawArchive/1.0"})
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with opener.open(request, timeout=45) as response, tempfile.NamedTemporaryFile(
            dir=destination.parent, prefix=".download_", delete=False) as tmp:
        temp = Path(tmp.name)
        final_url = response.geturl()
        if urlparse(final_url).scheme != "https":
            raise ValueError("URL final não usa HTTPS.")
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Arquivo ultrapassou limite de {max_bytes} bytes.")
            tmp.write(chunk)
    with temp.open("rb") as stream:
        header = stream.read(1024)
    if b"%PDF-" not in header:
        temp.unlink(missing_ok=True)
        raise ValueError("A resposta da URL não parece ser um PDF; conteúdo preservado fora do arquivo final.")
    return temp, final_url


def sync_catalog(manifest_path: str | Path, *, db_path: str | Path,
                 raw_root: str | Path, download: bool = False) -> dict:
    manifest_file, root = Path(manifest_path), Path(raw_root)
    catalog = json.loads(manifest_file.read_text(encoding="utf-8"))
    conn = open_raw_db(db_path)
    run_id = conn.execute("INSERT INTO acquisition_runs(started_at,catalog_path) VALUES (?,?)",
                          (_now(), str(manifest_file))).lastrowid
    result = {"exams": 0, "artifacts_seen": 0, "acquired": 0, "pending": 0, "failed": []}
    try:
        for exam in catalog.get("exams", []):
            if not exam.get("exam_id") or not exam.get("board") or not exam.get("year"):
                raise ValueError("Cada prova precisa de exam_id, board e year.")
            exam.setdefault("institution", "Não informado")
            exam.setdefault("contest_name", exam["exam_id"])
            exam.setdefault("role", "Não especificado")
            conn.execute("""INSERT INTO exams
              (exam_id,board,year,institution,contest_name,role,jurisdiction,
               official_page_url,discovery_status,notes,created_at)
              VALUES (?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(exam_id) DO UPDATE SET board=excluded.board, year=excluded.year,
              institution=excluded.institution, contest_name=excluded.contest_name,
              role=excluded.role, jurisdiction=excluded.jurisdiction,
              official_page_url=excluded.official_page_url,
              discovery_status=excluded.discovery_status, notes=excluded.notes""",
              (exam["exam_id"], exam["board"], int(exam["year"]), exam["institution"],
               exam["contest_name"], exam["role"], exam.get("jurisdiction"),
               exam.get("official_page_url"), exam.get("discovery_status", "cataloged"),
               exam.get("notes"), _now()))
            result["exams"] += 1
            for item in exam.get("artifacts", []):
                result["artifacts_seen"] += 1
                artifact_id = item.get("artifact_id") or f"{exam['exam_id']}:{item.get('artifact_type','document')}:{_slug(item.get('version_label') or 'raw')}:{_slug(item.get('file_name') or item.get('source_url') or 'unknown')}"
                previous = conn.execute(
                    "SELECT local_path, sha256 FROM artifacts WHERE artifact_id=?",
                    (artifact_id,)).fetchone()
                if previous and previous[0]:
                    existing_file = root / previous[0]
                    if existing_file.is_file() and _sha256(existing_file) == previous[1]:
                        # A sync is idempotent: keep verified bytes already in
                        # the raw archive and do not turn them into failures if
                        # this run has no network access.
                        conn.execute(
                            "UPDATE artifacts SET acquisition_status='acquired' WHERE artifact_id=?",
                            (artifact_id,))
                        result["acquired"] += 1
                        continue
                local = item.get("local_file")
                if local:
                    source = Path(local)
                    if not source.is_absolute():
                        source = manifest_file.parent.parent / source
                    if not source.is_file():
                        result["failed"].append({"artifact_id": artifact_id, "error": f"arquivo local não encontrado: {source}"})
                        continue
                    _save_artifact(conn, exam, {**item, "artifact_id": artifact_id}, source, root, method="local-copy")
                    result["acquired"] += 1
                    continue
                url = item.get("source_url")
                if download and url:
                    try:
                        filename = item.get("file_name") or Path(urlparse(url).path).name or f"{artifact_id}.pdf"
                        staging = _artifact_path(root, exam, item, filename)
                        staging.parent.mkdir(parents=True, exist_ok=True)
                        temp, final_url = _download(url, staging)
                        _save_artifact(conn, exam, {**item, "artifact_id": artifact_id,
                                                    "file_name": filename, "source_url": url},
                                       temp, root, method="https-public-download", final_url=final_url)
                        temp.unlink(missing_ok=True)
                        result["acquired"] += 1
                    except Exception as exc:
                        conn.execute("""INSERT INTO artifacts
                          (artifact_id,exam_id,artifact_type,version_label,source_url,source_page_url,
                           source_file_name,acquisition_status,notes)
                          VALUES (?,?,?,?,?,?,?,'failed',?)
                          ON CONFLICT(artifact_id) DO UPDATE SET acquisition_status='failed', notes=excluded.notes""",
                          (artifact_id, exam["exam_id"], item.get("artifact_type", "document"),
                           item.get("version_label"), url, exam.get("official_page_url"),
                           item.get("file_name"), str(exc)))
                        result["failed"].append({"artifact_id": artifact_id, "error": str(exc)})
                    continue
                conn.execute("""INSERT INTO artifacts
                  (artifact_id,exam_id,artifact_type,version_label,source_url,source_page_url,
                   source_file_name,acquisition_status,notes)
                  VALUES (?,?,?,?,?,?,?,'pending',?)
                  ON CONFLICT(artifact_id) DO UPDATE SET source_url=excluded.source_url,
                   source_page_url=excluded.source_page_url, notes=excluded.notes""",
                  (artifact_id, exam["exam_id"], item.get("artifact_type", "document"),
                   item.get("version_label"), url, item.get("source_page_url") or exam.get("official_page_url"),
                   item.get("file_name"), item.get("notes")))
                result["pending"] += 1
        conn.execute("UPDATE acquisition_runs SET finished_at=?,attempted=?,acquired=?,failed=?,details_json=? WHERE run_id=?",
                     (_now(), result["artifacts_seen"], result["acquired"], len(result["failed"]),
                      json.dumps(result, ensure_ascii=False), run_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return result


def inventory(db_path: str | Path) -> dict:
    conn = open_raw_db(db_path)
    try:
        return {
            "exams": conn.execute("SELECT COUNT(*) FROM exams").fetchone()[0],
            "artifacts": conn.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0],
            "acquired": conn.execute("SELECT COUNT(*) FROM artifacts WHERE acquisition_status='acquired'").fetchone()[0],
            "pending": conn.execute("SELECT COUNT(*) FROM artifacts WHERE acquisition_status='pending'").fetchone()[0],
            "failed": conn.execute("SELECT COUNT(*) FROM artifacts WHERE acquisition_status='failed'").fetchone()[0],
            "by_board_year": [dict(row) for row in conn.execute(
                "SELECT e.board,e.year,COUNT(DISTINCT e.exam_id) AS exams,"
                "SUM(CASE WHEN a.acquisition_status='acquired' THEN 1 ELSE 0 END) AS artifacts_acquired "
                "FROM exams e LEFT JOIN artifacts a USING(exam_id) GROUP BY e.board,e.year ORDER BY e.year,e.board")],
        }
    finally:
        conn.close()
