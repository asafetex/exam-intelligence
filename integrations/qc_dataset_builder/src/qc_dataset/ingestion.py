"""Resumable local ingestion, independent of browser acquisition."""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from .db import upsert_many
from .parser import parse_file
from .runtime import Checkpoint, RunLog, exclusive_run, file_hash


def iter_html(path: Path):
    if path.is_file():
        if path.suffix.lower() in {".html", ".htm"}:
            yield path
        return
    if not path.is_dir():
        return
    for file in sorted(path.rglob("*")):
        if (file.is_file() and file.suffix.lower() in {".html", ".htm"}
                and not any(p.lower().endswith("_files") for p in file.relative_to(path).parts[:-1])
                and not file.name.lower().startswith("saved_resource")):
            yield file


def source_fingerprint(path: Path) -> str:
    """Include companion assets so repaired/missing images invalidate completion."""
    digest = hashlib.sha256(file_hash(path).encode())
    companion = path.with_name(path.stem + "_files")
    if companion.is_dir():
        for item in sorted(companion.rglob("*")):
            if item.is_file():
                digest.update(str(item.relative_to(companion)).encode())
                digest.update(file_hash(item).encode())
    return digest.hexdigest()


def import_files(conn, files, *, top_comments=5, base_url="https://www.qconcursos.com",
                 asset_dir="data/assets", checkpoint=None, log="data/runs/import.jsonl"):
    contract = {"db": str(Path(conn.execute("PRAGMA database_list").fetchone()[2]).resolve()),
                "top_comments": top_comments, "base_url": base_url,
                "asset_dir": str(Path(asset_dir).resolve()), "pipeline_version": "2.4.0"}
    logger = RunLog(log)
    counts = {"imported": 0, "skipped": 0, "failed": 0}

    def process(state):
        for file in files:
            key = str(file.resolve())
            try:
                fingerprint = source_fingerprint(file)
                previous = state.data["completed"].get(key) if state else None
                if previous and previous["fingerprint"] == fingerprint:
                    # Check DB/asset existence too: checkpoints are never a substitute for data.
                    qids = previous.get("question_ids", [])
                    present = all(conn.execute("SELECT 1 FROM questions WHERE question_id=?", (qid,)).fetchone() for qid in qids)
                    assets = previous.get("assets", [])
                    if present and all(Path(p).is_file() and file_hash(Path(p)) == h for p, h in assets):
                        counts["skipped"] += 1
                        logger.event("import", "skipped", file=file.name)
                        continue
                questions = parse_file(file, top_comments=top_comments, base_url=base_url, asset_dir=asset_dir)
                n = upsert_many(conn, questions)
                # Commit precedes completion. Crash in between is safe through Q-ID upsert.
                if state and n:
                    assets = [(str(Path(asset_dir) / q.question_id / Path(a.local_path).name), a.sha256)
                              for q in questions for a in q.images if a.local_path]
                    state.complete(key, dict(fingerprint=fingerprint, question_ids=[q.question_id for q in questions], assets=assets))
                counts["imported"] += n
                logger.event("import", "complete" if n else "empty", file=file.name, questions=n)
                print(f"{file.name}: {n} questão(ões) importada(s)")
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                counts["failed"] += 1
                logger.event("import", "failed", file=file.name, error_type=type(exc).__name__)
                print(f"{file.name}: falha ({type(exc).__name__}); arquivo pendente para retomada")
        logger.event("run", "complete" if not counts["failed"] else "partial", **counts)
        return counts

    if checkpoint:
        with exclusive_run(checkpoint):
            return process(Checkpoint(checkpoint, contract))
    return process(None)
