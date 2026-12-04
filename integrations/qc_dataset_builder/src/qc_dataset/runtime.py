"""Local runtime patterns adapted from ETL Treinamentos/etl_runtime."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def atomic_text(path: str | Path, value: str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         delete=False, suffix=".tmp") as handle:
            name = handle.name
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, target)
        name = None
    finally:
        if name:
            Path(name).unlink(missing_ok=True)
    return target


def atomic_json(path, value):
    return atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def exclusive_run(path: str | Path):
    """Fail closed on concurrent runs; never steal a potentially active lock."""
    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with lock.open("x", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
    except FileExistsError as exc:
        raise RuntimeError(f"Execução já bloqueada por {lock}. Após crash, confirme que o PID terminou antes de remover o lock.") from exc
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


class Checkpoint:
    def __init__(self, path: str | Path, contract: dict):
        self.path = Path(path)
        self.data = {"schema_version": 1, "contract": contract, "completed": {}}
        if self.path.exists():
            # Invalid state is preserved and stops the run instead of silently resetting.
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("schema_version") != 1 or data.get("contract") != contract or not isinstance(data.get("completed"), dict):
                raise ValueError(f"Checkpoint incompatível: {self.path}. Use outro caminho para esta configuração.")
            self.data = data

    def complete(self, key: str, value: dict):
        self.data["completed"][key] = value
        atomic_json(self.path, self.data)


class RunLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = uuid.uuid4().hex
        self.started = time.monotonic()

    def event(self, stage: str, status: str, **fields):
        # Callers pass identifiers/counts only, never HTML, cookies or exception text.
        payload = dict(run_id=self.run_id, timestamp=datetime.now(timezone.utc).isoformat(), stage=stage, status=status,
                       elapsed_ms=round((time.monotonic() - self.started) * 1000), **fields)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
