"""Environment and local-dataset checks for the setup wizard/doctor command."""
from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
from pathlib import Path
import shutil
import sys


def _check(name: str, ok: bool, detail: str, *, severity: str = "error") -> dict:
    return {"name": name, "status": "ok" if ok else ("warning" if severity == "warning" else "error"), "detail": detail}


def _chrome_path() -> str | None:
    found = shutil.which("chrome") or shutil.which("chrome.exe")
    if found:
        return found
    candidates = []
    for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        root = os.environ.get(env)
        if root:
            candidates.append(Path(root) / "Google/Chrome/Application/chrome.exe")
    return next((str(path) for path in candidates if path.is_file()), None)


def diagnose(db_path: str | Path, project_root: str | Path) -> dict:
    root = Path(project_root).resolve()
    db_file = Path(db_path).resolve()
    checks = [_check("python", sys.version_info >= (3, 10), sys.version.split()[0])]
    for package in ("bs4", "lxml", "typing_extensions", "pypdf"):
        available = importlib.util.find_spec(package) is not None
        checks.append(_check(package, available, "importable" if available else "not installed"))
    try:
        sys.path.insert(0, str(root / "references" / "py-fsrs"))
        from fsrs import Card, Rating, Scheduler  # noqa: F401
        fsrs_ok, fsrs_detail = True, "local FSRS clone importable"
    except Exception as exc:
        fsrs_ok, fsrs_detail = False, f"local FSRS clone unavailable: {type(exc).__name__}: {exc}"
    checks.append(_check("py-fsrs-local", fsrs_ok, fsrs_detail))
    selenium_ok = importlib.util.find_spec("selenium") is not None
    checks.append(_check("selenium", selenium_ok, "browser capture dependency available" if selenium_ok else "install with .\\.venv\\Scripts\\python.exe -m pip install -e '.[browser]'", severity="warning"))
    chrome = _chrome_path()
    checks.append(_check("chrome", bool(chrome), chrome or "install Chrome to use Selenium capture; local study UI does not require it", severity="warning"))
    bundled_driver = root / "data" / "tools" / "chromedriver" / "chromedriver-win64" / "chromedriver.exe"
    driver = (shutil.which("chromedriver") or shutil.which("chromedriver.exe") or
              (str(bundled_driver) if bundled_driver.is_file() else None))
    checks.append(_check("chromedriver", bool(driver), driver or "Selenium Manager will resolve a compatible driver on first use; requires network, or install a matching ChromeDriver", severity="warning"))
    manifest = root / "browser-extension" / "manifest.json"
    try:
        json.loads(manifest.read_text(encoding="utf-8"))
        extension_ok, extension_detail = True, str(manifest)
    except Exception as exc:
        extension_ok, extension_detail = False, f"extension manifest error: {exc}"
    checks.append(_check("browser-extension", extension_ok, extension_detail, severity="warning"))

    if not db_file.is_file():
        checks.append(_check("database", False, f"not found: {db_file}"))
    else:
        try:
            conn = sqlite3.connect(db_file.as_uri() + "?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required = {"questions", "alternatives", "study_attempts", "study_schedules"}
            missing = sorted(required - tables)
            if missing:
                raise sqlite3.DatabaseError("missing tables: " + ", ".join(missing))
            counts = {
                "questions": conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0],
                "official_keys": conn.execute("SELECT COUNT(*) FROM questions WHERE correct_answer IS NOT NULL AND trim(correct_answer)<>''").fetchone()[0],
                "annulled_keys": conn.execute("SELECT COUNT(*) FROM questions WHERE official_key_status='annulled'").fetchone()[0],
                "study_attempts": conn.execute("SELECT COUNT(*) FROM study_attempts").fetchone()[0],
            }
            conn.close()
            checks.append(_check("database", integrity == "ok", f"integrity={integrity}; {counts}"))
        except Exception as exc:
            checks.append(_check("database", False, f"read-only inspection failed: {type(exc).__name__}: {exc}"))
    errors = [item for item in checks if item["status"] == "error"]
    warnings = [item for item in checks if item["status"] == "warning"]
    return {"schema_version": "1.0", "ready": not errors, "project_root": str(root),
            "database": str(db_file), "checks": checks, "errors": len(errors), "warnings": len(warnings)}
