"""Integrity and asset checks; textual heuristics remain advisory."""
from pathlib import Path

from .runtime import file_hash


def integrity_report(conn, asset_root: str | Path):
    root = Path(asset_root).resolve()
    issues = []
    integrity = [r[0] for r in conn.execute("PRAGMA integrity_check")]
    if integrity != ["ok"]:
        issues.append({"kind": "sqlite_integrity", "details": integrity})
    for row in conn.execute("PRAGMA foreign_key_check"):
        issues.append({"kind": "foreign_key", "details": list(row)})
    for row in conn.execute("SELECT q.question_id,count(a.label) AS n FROM questions q LEFT JOIN alternatives a USING(question_id) GROUP BY q.question_id HAVING n < 2"):
        issues.append({"kind": "alternatives", "question_id": row["question_id"]})
    for row in conn.execute("SELECT question_id,ordinal,local_path,sha256 FROM images"):
        if not row["local_path"]:
            issues.append({"kind": "unresolved_image", "question_id": row["question_id"], "ordinal": row["ordinal"]})
            continue
        target = (root / row["local_path"]).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            issues.append({"kind": "missing_asset", "question_id": row["question_id"], "ordinal": row["ordinal"]})
        elif row["sha256"] and file_hash(target) != row["sha256"]:
            issues.append({"kind": "asset_hash", "question_id": row["question_id"], "ordinal": row["ordinal"]})
    return {"sqlite_integrity": integrity, "issues": issues, "ok": not issues}
