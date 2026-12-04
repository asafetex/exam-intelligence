"""Atomic, self-verifying local backup for the SQLite bank and referenced assets."""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from .runtime import file_hash


def backup_database(conn: sqlite3.Connection, out: str | Path, *, asset_root: str | Path = "data") -> Path:
    target = Path(out)
    if target.suffix.lower() != ".zip":
        raise ValueError("O backup deve ter extensao .zip.")
    target.parent.mkdir(parents=True, exist_ok=True)
    root = Path(asset_root).resolve()
    manifest = {"schema_version": "1.0", "database": "database.sqlite", "database_sha256": None, "assets": []}
    temp_zip = None
    with tempfile.TemporaryDirectory(prefix="qc-backup-", dir=target.parent) as work:
        workdir = Path(work)
        database = workdir / "database.sqlite"
        backup_conn = sqlite3.connect(database)
        try:
            conn.backup(backup_conn)
        finally:
            backup_conn.close()
        check = sqlite3.connect(database)
        try:
            assets = check.execute("SELECT question_id,local_path,sha256 FROM images WHERE local_path IS NOT NULL AND local_path<>'' ORDER BY question_id,ordinal").fetchall()
        finally:
            check.close()
        manifest["database_sha256"] = file_hash(database)
        files = [(database, "database.sqlite")]
        seen = set()
        for question_id, local_path, expected_hash in assets:
            source = (root / local_path).resolve()
            try:
                relative = source.relative_to(root)
            except ValueError as exc:
                raise ValueError(f"Asset fora da raiz de backup: {local_path}") from exc
            if not source.is_file():
                raise FileNotFoundError(f"Asset referenciado ausente: {local_path}")
            actual_hash = file_hash(source)
            if expected_hash and actual_hash != expected_hash:
                raise ValueError(f"SHA256 divergente para o asset {question_id}: {local_path}")
            archive_path = relative if relative.parts and relative.parts[0].lower() == "assets" else Path("assets") / relative
            archive_name = archive_path.as_posix()
            if archive_name in seen:
                continue
            seen.add(archive_name)
            files.append((source, archive_name))
            manifest["assets"].append({"question_id": question_id, "path": archive_name,
                                       "sha256": actual_hash, "size_bytes": source.stat().st_size})
        manifest_path = workdir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        os.close(fd)
        temp_zip = Path(temp_name)
        try:
            with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for source, archive_name in files:
                    archive.write(source, archive_name)
                archive.write(manifest_path, "manifest.json")
            os.replace(temp_zip, target)
            temp_zip = None
        finally:
            if temp_zip is not None:
                temp_zip.unlink(missing_ok=True)
    return target
