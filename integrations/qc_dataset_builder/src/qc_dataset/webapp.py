"""Loopback-only, dependency-free study UI for the local SQLite dataset."""
from __future__ import annotations

import json
import mimetypes
import sqlite3
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .db import open_db, record_study_attempt, select_study_questions, stats, study_stats
from .study import fsrs_available, next_review_state

WEB_ROOT = Path(__file__).resolve().parents[2] / "web"
MAX_BODY = 64 * 1024


def _local_request(handler) -> bool:
    host = urlsplit("//" + handler.headers.get("Host", "")).hostname
    if host not in {"127.0.0.1", "localhost"}:
        return False
    origin = handler.headers.get("Origin")
    if origin:
        parsed = urlsplit(origin)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}:
            return False
    return True


def create_server(db_path: str | Path, *, asset_root: str | Path = "data", port: int = 8765):
    root = Path(asset_root).resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "ConcursoAI/2.6"

        def log_message(self, fmt, *args):
            # Keep local logs free of question bodies and query-string contents.
            print(f"[web] {self.command} {urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}")

        def _headers(self, status: int, content_type: str, length: int):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()

        def _send_json(self, status: int, payload: dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._headers(status, "application/json; charset=utf-8", len(body))
            self.wfile.write(body)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > MAX_BODY:
                raise ValueError("Corpo da requisicao ausente ou acima de 64 KiB.")
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError("Envie um objeto JSON.")
            return value

        def _open_db(self):
            return open_db(db_path)

        def do_GET(self):
            if not _local_request(self):
                return self._send_json(403, {"error": "A interface aceita apenas origem local."})
            parts = urlsplit(self.path)
            if parts.path == "/":
                return self._send_file(WEB_ROOT / "index.html", "text/html; charset=utf-8")
            if parts.path in {"/app.js", "/style.css"}:
                name = "app.js" if parts.path == "/app.js" else "style.css"
                return self._send_file(WEB_ROOT / name, "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8")
            if parts.path == "/api/stats":
                conn = self._open_db()
                try:
                    return self._send_json(200, {"bank": stats(conn), "study": study_stats(conn), "fsrs_available": fsrs_available()})
                finally:
                    conn.close()
            if parts.path == "/api/questions":
                query = parse_qs(parts.query)
                mode = query.get("mode", ["unseen"])[0]
                limit_text = query.get("limit", ["20"])[0]
                try:
                    limit = max(1, min(int(limit_text), 100))
                    conn = self._open_db()
                    try:
                        questions = select_study_questions(conn, count=limit,
                            board=query.get("board", [None])[0],
                            discipline=query.get("discipline", [None])[0],
                            topic=query.get("topic", [None])[0], mode=mode)
                        results = []
                        for q in questions:
                            qid = q["question_id"]
                            alternatives = [dict(r) for r in conn.execute(
                                "SELECT label,text FROM alternatives WHERE question_id=? ORDER BY label", (qid,))]
                            topics = [r[0] for r in conn.execute(
                                "SELECT topic FROM topics WHERE question_id=? ORDER BY ordinal", (qid,))]
                            taxonomy = conn.execute("SELECT subject,topic,subtopic,atomic_topic,classification_status,rule_id,evidence FROM taxonomy_assignments WHERE question_id=?", (qid,)).fetchone()
                            images = []
                            for row in conn.execute("SELECT local_path,alt_text,context FROM images WHERE question_id=? ORDER BY ordinal", (qid,)):
                                if row["local_path"]:
                                    images.append({"url": "/assets/" + row["local_path"].replace("\\", "/"),
                                                   "alt": row["alt_text"] or row["context"] or "Imagem da questao"})
                            results.append({"question_id": qid, "board": q["board"], "year": q["year"],
                                "discipline": q["discipline"], "statement": q["statement"],
                                "associated_text": q["associated_text"], "alternatives": alternatives,
                                "topics": topics, "taxonomy": dict(taxonomy) if taxonomy else None,
                                "images": images, "due_at": q["review_due_at"]})
                        return self._send_json(200, {"questions": results})
                    finally:
                        conn.close()
                except (ValueError, sqlite3.Error) as exc:
                    return self._send_json(400, {"error": str(exc)})
            if parts.path.startswith("/assets/"):
                rel = Path(unquote(parts.path[len("/assets/"):])).resolve()
                try:
                    rel.relative_to(root)
                except ValueError:
                    return self._send_json(404, {"error": "Asset nao encontrado."})
                if not rel.is_file():
                    return self._send_json(404, {"error": "Asset nao encontrado."})
                return self._send_file(rel, mimetypes.guess_type(rel.name)[0] or "application/octet-stream")
            return self._send_json(404, {"error": "Rota nao encontrada."})

        def do_POST(self):
            if not _local_request(self):
                return self._send_json(403, {"error": "A interface aceita apenas origem local."})
            try:
                route = urlsplit(self.path).path
                if route not in {"/api/check", "/api/attempt"}:
                    return self._send_json(404, {"error": "Rota nao encontrada."})
                data = self._read_json()
                qid = str(data.get("question_id", ""))
                if not qid or len(qid) > 128:
                    raise ValueError("Q-ID ausente ou invalido.")
                conn = self._open_db()
                try:
                    q = conn.execute("SELECT correct_answer,community_answer,official_key_status FROM questions WHERE question_id=?", (qid,)).fetchone()
                    if not q:
                        return self._send_json(404, {"error": "Questao nao encontrada."})
                    answer = str(data.get("selected_answer", "")).strip().upper()
                    valid = {r[0] for r in conn.execute("SELECT label FROM alternatives WHERE question_id=?", (qid,))}
                    if answer not in valid:
                        raise ValueError("Alternativa invalida para esta questao.")
                    official = (q["correct_answer"] or "").strip().upper()
                    if route == "/api/check":
                        comments = [dict(r) for r in conn.execute(
                            "SELECT rank,votes,text FROM comments WHERE question_id=? ORDER BY rank LIMIT 5", (qid,))]
                        return self._send_json(200, {"official_answer": official or None,
                            "official_key_status": q["official_key_status"],
                            "community_answer": q["community_answer"], "comments": comments})
                    if route != "/api/attempt":
                        return self._send_json(404, {"error": "Rota nao encontrada."})
                    if official and q["official_key_status"] != "annulled":
                        correct, source = answer == official, "official"
                    elif type(data.get("self_assessed")) is bool:
                        correct, source = bool(data["self_assessed"]), "self_assessed"
                    else:
                        correct, source = None, "unknown"
                    confidence = data.get("confidence")
                    if confidence is not None and (type(confidence) is not int or confidence not in {1, 2, 3, 4, 5}):
                        raise ValueError("Confianca deve estar entre 1 e 5.")
                    duration = data.get("duration_seconds")
                    if duration is not None and (type(duration) not in {int, float} or not 0 <= duration <= 86400):
                        raise ValueError("Duracao invalida.")
                    rating = data.get("srs_rating")
                    card_json = due_at = None
                    if rating is not None:
                        if type(rating) is not int or rating not in {1, 2, 3, 4}:
                            raise ValueError("Avaliacao FSRS deve ser um inteiro de 1 a 4.")
                        if not fsrs_available():
                            raise RuntimeError("FSRS nao instalado; use pip install -e .")
                        if correct is False:
                            rating = 1
                        card_json, due_at = next_review_state(conn, qid, rating)
                    error_type = data.get("error_type")
                    if error_type not in {None, "knowledge", "attention", "interpretation", "time", "guess", "other"}:
                        raise ValueError("Categoria de erro invalida.")
                    attempt_id = record_study_attempt(conn, question_id=qid, selected_answer=answer,
                        is_correct=correct, evaluation_source=source, confidence=confidence,
                        duration_seconds=duration, error_type=error_type,
                        session_id=str(data.get("session_id", "web"))[:128],
                        srs_rating=rating, card_json=card_json, due_at=due_at)
                    comments = [dict(r) for r in conn.execute(
                        "SELECT rank,votes,text FROM comments WHERE question_id=? ORDER BY rank LIMIT 5", (qid,))]
                    return self._send_json(200, {"attempt_id": attempt_id, "selected_answer": answer,
                        "correct": correct, "evaluation_source": source,
                        "official_answer": official or None,
                        "community_answer": q["community_answer"],
                        "comments": comments, "due_at": due_at})
                finally:
                    conn.close()
            except ValueError as exc:
                return self._send_json(400, {"error": str(exc)})
            except RuntimeError as exc:
                return self._send_json(503, {"error": str(exc)})
            except (sqlite3.Error, json.JSONDecodeError) as exc:
                return self._send_json(400, {"error": str(exc)})

        def _send_file(self, path: Path, content_type: str):
            if not path.is_file():
                return self._send_json(404, {"error": "Arquivo nao encontrado."})
            body = path.read_bytes()
            self._headers(200, content_type, len(body))
            self.wfile.write(body)

    class LocalServer(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    return LocalServer(("127.0.0.1", port), Handler)


def serve(db_path: str | Path, *, asset_root: str | Path = "data", port: int = 8765):
    server = create_server(db_path, asset_root=asset_root, port=port)
    print(f"Estudos locais: http://127.0.0.1:{server.server_port}/ (Ctrl+C para encerrar)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor local encerrado.")
    finally:
        server.server_close()
