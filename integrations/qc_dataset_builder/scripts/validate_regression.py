"""Validate on a SQLite backup, never write to the canonical dataset."""
from __future__ import annotations

import argparse
import json
import sqlite3
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from qc_dataset.db import open_db, stats
from qc_dataset.ingestion import import_files, iter_html
from qc_dataset.knowledge import export_knowledge, save_report
from qc_dataset.quality import integrity_report
from qc_dataset.runtime import atomic_json, file_hash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default='data/qconcursos.sqlite')
    parser.add_argument('--captures', default='capturas')
    parser.add_argument('--out', default='exports/validation')
    args = parser.parse_args()
    original = Path(args.db).resolve()
    before = file_hash(original)
    asset_hashes = {str(p): file_hash(p) for p in (original.parent / 'assets').rglob('*') if p.is_file()}
    run = Path(args.out) / uuid.uuid4().hex[:12]
    run.mkdir(parents=True)
    source = sqlite3.connect(original.as_uri() + '?mode=ro', uri=True)
    source.row_factory = sqlite3.Row
    baseline = stats(source)
    original_ids = {r[0] for r in source.execute('SELECT question_id FROM questions')}
    backup = sqlite3.connect(run / 'regression.sqlite')
    source.backup(backup)
    backup.close()
    # Preserve the canonical relative paths (for example data/assets/...) so
    # integrity checks in the isolated copy resolve the same local assets.
    source_assets = original.parent / 'assets'
    if source_assets.is_dir():
        target_assets = run / original.parent.name / 'assets'
        shutil.copytree(source_assets, target_assets)
    source.close()
    conn = open_db(run / 'regression.sqlite')
    try:
        files = list(iter_html(Path(args.captures)))
        result = import_files(conn, files, asset_dir=run / 'assets', checkpoint=run / 'checkpoint.json', log=run / 'run.jsonl')
        after_import = stats(conn)
        restart = import_files(conn, files, asset_dir=run / 'assets', checkpoint=run / 'checkpoint.json', log=run / 'run.jsonl')
        after_restart = stats(conn)
        export_knowledge(conn, run / 'knowledge.jsonl')
        save_report(conn, run / 'bank-report.json')
        quality = integrity_report(conn, run)
        current_ids = {r[0] for r in conn.execute('SELECT question_id FROM questions')}
        unchanged = before == file_hash(original) and all(Path(p).is_file() and file_hash(Path(p)) == digest for p, digest in asset_hashes.items())
        success = (not result['failed'] and not restart['failed'] and restart['skipped'] == len(files)
                   and baseline == after_import == after_restart and original_ids == current_ids and quality['ok'] and unchanged)
        report = dict(ok=success, canonical_unchanged=unchanged, baseline=baseline, after_import=after_import,
                      after_restart=after_restart, import_result=result, restart_result=restart,
                      quality=quality, source_files=len(files), validation_dir=str(run))
        atomic_json(Path(args.out) / 'latest.json', report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if success else 1
    finally:
        conn.close()


if __name__ == '__main__':
    raise SystemExit(main())
