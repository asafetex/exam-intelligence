from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

TABLES = ["questions", "alternatives", "topics", "taxonomy_assignments", "comments", "images", "community_answer_evidence"]


def export_csv(conn: sqlite3.Connection, out_dir: str | Path) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for table in TABLES:
        rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        columns = [d[0] for d in conn.execute(f"SELECT * FROM {table} LIMIT 0").description]
        path = out_dir / f"{table}.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow(dict(row))
        paths.append(path)
    return paths


def export_parquet(conn: sqlite3.Connection, out_dir: str | Path) -> list[Path]:
    try:
        import pandas as pd
        import pyarrow  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Exportação Parquet é opcional. Instale com: pip install pandas pyarrow"
        ) from exc

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for table in TABLES:
        df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
        path = out_dir / f"{table}.parquet"
        df.to_parquet(path, index=False)
        paths.append(path)
    return paths


def export_jsonl(conn: sqlite3.Connection, out_file: str | Path) -> Path:
    out_file = Path(out_file)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    qrows = conn.execute("SELECT * FROM questions ORDER BY question_id").fetchall()
    with out_file.open("w", encoding="utf-8") as fh:
        for row in qrows:
            q = dict(row)
            qid = q["question_id"]
            q["alternatives"] = [dict(r) for r in conn.execute("SELECT label,text,is_correct,is_selected FROM alternatives WHERE question_id=? ORDER BY label", (qid,))]
            q["topics"] = [r[0] for r in conn.execute("SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (qid,))]
            taxonomy = conn.execute("SELECT subject,topic,subtopic,atomic_topic,classification_method,classification_status,rule_id,evidence,rules_version FROM taxonomy_assignments WHERE question_id=?", (qid,)).fetchone()
            q["taxonomy"] = dict(taxonomy) if taxonomy else None
            q["comments"] = [dict(r) for r in conn.execute("SELECT comment_key,rank,author,text,votes,is_teacher,scraped_at FROM comments WHERE question_id=? ORDER BY rank, votes DESC", (qid,))]
            q["community_evidence"] = [dict(r) for r in conn.execute(
                "SELECT comment_key,comment_rank,inferred_answer,extraction_confidence,weighted_support,reason FROM community_answer_evidence WHERE question_id=? ORDER BY comment_rank",
                (qid,),
            )]
            q["images"] = [dict(r) for r in conn.execute(
                "SELECT ordinal,url AS original_src,local_path,sha256,mime_type,size_bytes,context,alt_text FROM images WHERE question_id=? ORDER BY ordinal",
                (qid,),
            )]
            fh.write(json.dumps(q, ensure_ascii=False) + "\n")
    return out_file
