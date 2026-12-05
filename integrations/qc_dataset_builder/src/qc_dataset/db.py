from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

from .models import Question

SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS questions (
    question_id TEXT PRIMARY KEY,
    source_url TEXT,
    year INTEGER,
    board TEXT,
    organization TEXT,
    exam TEXT,
    exam_question_number TEXT,
    exam_role TEXT,
    exam_date TEXT,
    exam_form_code TEXT,
    discipline TEXT,
    statement TEXT NOT NULL,
    associated_text TEXT,
    correct_answer TEXT,
    official_key_status TEXT NOT NULL DEFAULT 'unknown',
    selected_answer TEXT,
    answered_correct INTEGER,
    feedback_text TEXT,
    source_file TEXT,
    content_hash TEXT,
    first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alternatives (
    question_id TEXT NOT NULL,
    label TEXT NOT NULL,
    text TEXT NOT NULL,
    is_correct INTEGER,
    is_selected INTEGER,
    PRIMARY KEY (question_id, label),
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS topics (
    question_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    topic TEXT NOT NULL,
    PRIMARY KEY (question_id, ordinal),
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE
);

-- Canonical, rule-derived hierarchy kept beside the untouched source topic labels.
CREATE TABLE IF NOT EXISTS taxonomy_assignments (
    question_id TEXT PRIMARY KEY,
    subject TEXT,
    topic TEXT,
    subtopic TEXT,
    atomic_topic TEXT,
    source_topics_json TEXT NOT NULL DEFAULT '[]',
    classification_method TEXT NOT NULL,
    classification_status TEXT NOT NULL,
    rule_id TEXT,
    evidence TEXT,
    rules_version TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comments (
    comment_key TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    rank INTEGER,
    author TEXT,
    text TEXT NOT NULL,
    votes INTEGER,
    is_teacher INTEGER NOT NULL DEFAULT 0,
    scraped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS images (
    question_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    url TEXT NOT NULL,
    local_path TEXT,
    sha256 TEXT,
    mime_type TEXT,
    size_bytes INTEGER,
    context TEXT,
    alt_text TEXT,
    PRIMARY KEY (question_id, ordinal),
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS community_answer_evidence (
    question_id TEXT NOT NULL,
    comment_key TEXT NOT NULL,
    comment_rank INTEGER,
    inferred_answer TEXT NOT NULL,
    extraction_confidence REAL NOT NULL,
    weighted_support REAL NOT NULL,
    reason TEXT,
    PRIMARY KEY (question_id, comment_key),
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE,
    FOREIGN KEY (comment_key) REFERENCES comments(comment_key) ON DELETE CASCADE
);

-- Append-only local study history. Separate from imported page answers and consensus.
CREATE TABLE IF NOT EXISTS study_attempts (
    attempt_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    selected_answer TEXT,
    is_correct INTEGER CHECK(is_correct IS NULL OR is_correct IN (0, 1)),
    evaluation_source TEXT NOT NULL CHECK(evaluation_source IN ('official', 'self_assessed', 'unknown')),
    confidence INTEGER CHECK(confidence IS NULL OR confidence BETWEEN 1 AND 5),
    duration_seconds REAL CHECK(duration_seconds IS NULL OR duration_seconds >= 0),
    error_type TEXT CHECK(error_type IS NULL OR error_type IN ('knowledge', 'attention', 'interpretation', 'time', 'guess', 'other')),
    srs_rating INTEGER CHECK(srs_rating IS NULL OR srs_rating BETWEEN 1 AND 4),
    due_at TEXT,
    session_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS study_schedules (
    question_id TEXT PRIMARY KEY,
    card_json TEXT NOT NULL,
    due_at TEXT NOT NULL,
    scheduler_version TEXT NOT NULL DEFAULT 'fsrs-6',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_questions_discipline ON questions(discipline);
CREATE INDEX IF NOT EXISTS idx_questions_board ON questions(board);
CREATE INDEX IF NOT EXISTS idx_questions_year ON questions(year);
CREATE INDEX IF NOT EXISTS idx_questions_answered_correct ON questions(answered_correct);
CREATE INDEX IF NOT EXISTS idx_topics_topic ON topics(topic);
CREATE INDEX IF NOT EXISTS idx_taxonomy_subject_topic ON taxonomy_assignments(subject,topic,subtopic,atomic_topic);
CREATE INDEX IF NOT EXISTS idx_comments_question ON comments(question_id);
CREATE INDEX IF NOT EXISTS idx_study_attempts_question ON study_attempts(question_id, created_at);
CREATE INDEX IF NOT EXISTS idx_study_attempts_session ON study_attempts(session_id);
"""


def _ensure_column(conn: sqlite3.Connection, table: str, name: str, ddl: str) -> None:
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if name not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def open_db(path: str | Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    # Forward-compatible migration for DBs created by the first V2 package.
    _ensure_column(conn, "questions", "selected_answer", "TEXT")
    _ensure_column(conn, "questions", "answered_correct", "INTEGER")
    _ensure_column(conn, "questions", "feedback_text", "TEXT")
    _ensure_column(conn, "questions", "community_answer", "TEXT")
    _ensure_column(conn, "questions", "official_key_status", "TEXT NOT NULL DEFAULT 'unknown'")
    _ensure_column(conn, "questions", "community_score", "REAL")
    _ensure_column(conn, "questions", "community_confidence", "TEXT")
    _ensure_column(conn, "questions", "community_support", "INTEGER")
    _ensure_column(conn, "questions", "community_conflicts", "INTEGER")
    _ensure_column(conn, "questions", "exam_question_number", "TEXT")
    _ensure_column(conn, "questions", "exam_role", "TEXT")
    _ensure_column(conn, "questions", "exam_date", "TEXT")
    _ensure_column(conn, "questions", "exam_form_code", "TEXT")
    _ensure_column(conn, "questions", "community_method", "TEXT")
    _ensure_column(conn, "study_attempts", "srs_rating", "INTEGER")
    _ensure_column(conn, "study_attempts", "due_at", "TEXT")
    _ensure_column(conn, "alternatives", "is_selected", "INTEGER")
    _ensure_column(conn, "images", "local_path", "TEXT")
    _ensure_column(conn, "images", "sha256", "TEXT")
    _ensure_column(conn, "images", "mime_type", "TEXT")
    _ensure_column(conn, "images", "size_bytes", "INTEGER")
    _ensure_column(conn, "images", "context", "TEXT")
    _ensure_column(conn, "images", "alt_text", "TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_community_answer ON questions(community_answer)")
    conn.commit()
    return conn


def _comment_key(question_id: str, text: str) -> str:
    import hashlib
    return hashlib.sha256(f"{question_id}|{text}".encode("utf-8")).hexdigest()


def upsert_question(conn: sqlite3.Connection, q: Question) -> None:
    if q.official_key_status not in {"unknown", "official", "annulled"}:
        raise ValueError("official_key_status deve ser unknown, official ou annulled.")
    conn.execute(
        """
        INSERT INTO questions (
            question_id, source_url, year, board, organization, exam, exam_question_number, exam_role, exam_date, exam_form_code, discipline,
            statement, associated_text, correct_answer, selected_answer,
            answered_correct, feedback_text, source_file, content_hash, official_key_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(question_id) DO UPDATE SET
            source_url=COALESCE(excluded.source_url, questions.source_url),
            year=COALESCE(excluded.year, questions.year),
            board=COALESCE(excluded.board, questions.board),
            organization=COALESCE(excluded.organization, questions.organization),
            exam=COALESCE(excluded.exam, questions.exam),
            exam_question_number=COALESCE(excluded.exam_question_number, questions.exam_question_number),
            exam_role=COALESCE(excluded.exam_role, questions.exam_role),
            exam_date=COALESCE(excluded.exam_date, questions.exam_date),
            exam_form_code=COALESCE(excluded.exam_form_code, questions.exam_form_code),
            discipline=COALESCE(excluded.discipline, questions.discipline),
            statement=CASE WHEN length(excluded.statement) > length(questions.statement) THEN excluded.statement ELSE questions.statement END,
            associated_text=COALESCE(excluded.associated_text, questions.associated_text),
            correct_answer=CASE WHEN excluded.official_key_status='annulled' THEN NULL ELSE COALESCE(excluded.correct_answer, questions.correct_answer) END,
            official_key_status=CASE WHEN excluded.official_key_status='unknown' THEN questions.official_key_status ELSE excluded.official_key_status END,
            selected_answer=COALESCE(excluded.selected_answer, questions.selected_answer),
            answered_correct=COALESCE(excluded.answered_correct, questions.answered_correct),
            feedback_text=COALESCE(excluded.feedback_text, questions.feedback_text),
            source_file=COALESCE(excluded.source_file, questions.source_file),
            content_hash=COALESCE(excluded.content_hash, questions.content_hash),
            updated_at=CURRENT_TIMESTAMP
        """,
        (
            q.question_id, q.source_url, q.year, q.board, q.organization, q.exam, q.exam_question_number,
            q.exam_role, q.exam_date, q.exam_form_code, q.discipline,
            q.statement, q.associated_text, q.correct_answer, q.selected_answer,
            None if q.answered_correct is None else int(q.answered_correct),
            q.feedback_text, q.source_file, q.content_hash, q.official_key_status,
        ),
    )

    if q.alternatives:
        # Defensive de-duplication by label before writing.
        by_label = {a.label.upper(): a for a in q.alternatives if a.label}
        conn.execute("DELETE FROM alternatives WHERE question_id=?", (q.question_id,))
        conn.executemany(
            "INSERT INTO alternatives(question_id,label,text,is_correct,is_selected) VALUES(?,?,?,?,?)",
            [
                (
                    q.question_id, a.label.upper(), a.text,
                    None if a.is_correct is None else int(a.is_correct),
                    None if a.is_selected is None else int(a.is_selected),
                )
                for a in by_label.values()
            ],
        )

    if q.topics:
        conn.execute("DELETE FROM topics WHERE question_id=?", (q.question_id,))
        conn.executemany(
            "INSERT INTO topics(question_id,ordinal,topic) VALUES(?,?,?)",
            [(q.question_id, idx, topic) for idx, topic in enumerate(dict.fromkeys(q.topics), start=1)],
        )

    if q.images:
        previous_assets = {r['url']: dict(r) for r in conn.execute(
            "SELECT * FROM images WHERE question_id=?", (q.question_id,))}
        conn.execute("DELETE FROM images WHERE question_id=?", (q.question_id,))
        seen_images: set[str] = set()
        ordinal = 0
        for asset in q.images:
            if asset.original_src in seen_images:
                continue
            seen_images.add(asset.original_src)
            previous = previous_assets.get(asset.original_src)
            if previous and not asset.local_path:
                # A less complete capture must not discard a previously preserved asset.
                for field in ('local_path', 'sha256', 'mime_type', 'size_bytes'):
                    setattr(asset, field, previous[field])
            ordinal += 1
            conn.execute(
                """
                INSERT INTO images(
                    question_id,ordinal,url,local_path,sha256,mime_type,size_bytes,context,alt_text
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    q.question_id, ordinal, asset.original_src, asset.local_path, asset.sha256,
                    asset.mime_type, asset.size_bytes, asset.context, asset.alt_text,
                ),
            )

    # Comments are a ranked snapshot. When a page actually contains comments, replace
    # the previous snapshot for that question so old top-N entries do not linger after
    # votes/rankings change. If the current capture has no comments loaded, preserve
    # previously captured comments rather than interpreting "tab not opened" as zero.
    if q.comments:
        conn.execute("DELETE FROM comments WHERE question_id=?", (q.question_id,))
        for c in q.comments:
            conn.execute(
                """
                INSERT INTO comments(comment_key, question_id, rank, author, text, votes, is_teacher)
                VALUES(?,?,?,?,?,?,?)
                """,
                (_comment_key(q.question_id, c.text), q.question_id, c.rank, c.author, c.text, c.votes, int(c.is_teacher)),
            )

    # Community consensus is derived from the current stored comment snapshot and is
    # intentionally separate from the official answer.
    from .consensus import recompute_question_consensus
    recompute_question_consensus(conn, q.question_id)


def upsert_many(conn: sqlite3.Connection, questions: Iterable[Question]) -> int:
    count = 0
    with conn:
        for q in questions:
            upsert_question(conn, q)
            count += 1
    return count


def record_study_attempt(conn: sqlite3.Connection, *, question_id: str,
                         selected_answer: str | None, is_correct: bool | None,
                         evaluation_source: str, confidence: int | None = None,
                         duration_seconds: float | None = None, error_type: str | None = None,
                         session_id: str | None = None, srs_rating: int | None = None,
                         card_json: str | None = None, due_at: str | None = None) -> str:
    """Append one user response without mutating imported question metadata."""
    import uuid

    if evaluation_source not in {"official", "self_assessed", "unknown"}:
        raise ValueError("Fonte de avaliação inválida.")
    if confidence is not None and not 1 <= confidence <= 5:
        raise ValueError("Confiança deve ficar entre 1 e 5.")
    if srs_rating is not None and srs_rating not in {1, 2, 3, 4}:
        raise ValueError("Avaliação FSRS deve ser de 1 a 4.")
    if (card_json is None) != (due_at is None):
        raise ValueError("Estado FSRS e próxima revisão devem ser gravados juntos.")
    if (srs_rating is None) != (card_json is None):
        raise ValueError("Avaliação FSRS e novo agendamento devem ser gravados juntos.")
    allowed_errors = {"knowledge", "attention", "interpretation", "time", "guess", "other"}
    if error_type is not None and error_type not in allowed_errors:
        raise ValueError("Categoria de erro inválida.")
    attempt_id = uuid.uuid4().hex
    with conn:
        conn.execute("""INSERT INTO study_attempts(
            attempt_id,question_id,selected_answer,is_correct,evaluation_source,
            confidence,duration_seconds,error_type,srs_rating,due_at,session_id
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (attempt_id, question_id, selected_answer.upper() if selected_answer else None,
         None if is_correct is None else int(is_correct), evaluation_source,
         confidence, duration_seconds, error_type, srs_rating, due_at, session_id))
        if card_json is not None:
            conn.execute("""INSERT INTO study_schedules(question_id,card_json,due_at)
                VALUES(?,?,?) ON CONFLICT(question_id) DO UPDATE SET
                card_json=excluded.card_json,due_at=excluded.due_at,updated_at=CURRENT_TIMESTAMP""",
                (question_id, card_json, due_at))
    return attempt_id


def select_study_questions(conn: sqlite3.Connection, *, count=10, board=None,
                           discipline=None, topic=None, mode="random", exclude=()):
    if mode not in {"random", "unseen", "errors", "due"}:
        raise ValueError("Modo de estudo inválido.")
    clauses = ["length(trim(q.statement)) > 0"]
    params: list = []
    for expression, value in (("q.board=?", board), ("q.discipline=?", discipline)):
        if value:
            clauses.append(expression)
            params.append(value)
    if topic:
        clauses.append("""(EXISTS (SELECT 1 FROM topics t WHERE t.question_id=q.question_id AND t.topic LIKE ? COLLATE NOCASE)
            OR EXISTS (SELECT 1 FROM taxonomy_assignments x WHERE x.question_id=q.question_id
              AND (x.subject LIKE ? COLLATE NOCASE OR x.topic LIKE ? COLLATE NOCASE
                OR x.subtopic LIKE ? COLLATE NOCASE OR x.atomic_topic LIKE ? COLLATE NOCASE)))""")
        params.extend([f"%{topic}%"] * 5)
    if mode == "unseen":
        clauses.append("NOT EXISTS (SELECT 1 FROM study_attempts a WHERE a.question_id=q.question_id)")
    elif mode == "errors":
        clauses.append("EXISTS (SELECT 1 FROM study_attempts a WHERE a.question_id=q.question_id AND a.is_correct=0)")
    elif mode == "due":
        clauses.append("(s.question_id IS NULL OR julianday(s.due_at) <= julianday('now'))")
    excluded = tuple(dict.fromkeys(exclude))
    if excluded:
        clauses.append(f"q.question_id NOT IN ({','.join('?' for _ in excluded)})")
        params.extend(excluded)
    order = ("CASE WHEN s.question_id IS NULL THEN 0 ELSE 1 END, s.due_at, RANDOM()" if mode == "due" else
             "(SELECT COALESCE(SUM(CASE WHEN a.is_correct=0 THEN 1 ELSE 0 END),0) "
             "FROM study_attempts a WHERE a.question_id=q.question_id) DESC, RANDOM()"
             if mode == "errors" else "RANDOM()")
    return conn.execute(f"""SELECT q.*,s.due_at AS review_due_at FROM questions q
        LEFT JOIN study_schedules s ON s.question_id=q.question_id
        WHERE {' AND '.join(clauses)}
        ORDER BY {order} LIMIT ?""", (*params, count)).fetchall()


def study_stats(conn: sqlite3.Connection) -> dict:
    row = conn.execute("""SELECT COUNT(*) attempts, COUNT(DISTINCT question_id) questions,
        COALESCE(SUM(CASE WHEN is_correct=1 THEN 1 ELSE 0 END),0) correct,
        COALESCE(SUM(CASE WHEN is_correct=0 THEN 1 ELSE 0 END),0) incorrect,
        COALESCE(SUM(CASE WHEN is_correct IS NULL THEN 1 ELSE 0 END),0) unknown
        FROM study_attempts""").fetchone()
    errors = conn.execute("""SELECT error_type,COUNT(*) AS n FROM study_attempts
        WHERE is_correct=0 AND error_type IS NOT NULL GROUP BY error_type ORDER BY n DESC""").fetchall()
    scheduled = conn.execute("SELECT COUNT(*) FROM study_schedules").fetchone()[0]
    due_now = conn.execute("SELECT COUNT(*) FROM study_schedules WHERE julianday(due_at) <= julianday('now')").fetchone()[0]
    return {**dict(row), "scheduled": scheduled, "due_now": due_now,
            "error_types": [dict(r) for r in errors]}


def stats(conn: sqlite3.Connection) -> dict:
    total = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    with_answer = conn.execute("SELECT COUNT(*) FROM questions WHERE correct_answer IS NOT NULL AND correct_answer <> ''").fetchone()[0]
    annulled_keys = conn.execute("SELECT COUNT(*) FROM questions WHERE official_key_status='annulled'").fetchone()[0]
    with_community = conn.execute("SELECT COUNT(*) FROM questions WHERE community_answer IS NOT NULL AND community_answer <> ''").fetchone()[0]
    community_very_high = conn.execute("SELECT COUNT(*) FROM questions WHERE community_confidence='VERY_HIGH'").fetchone()[0]
    community_high = conn.execute("SELECT COUNT(*) FROM questions WHERE community_confidence='HIGH'").fetchone()[0]
    community_provisional = conn.execute("SELECT COUNT(*) FROM questions WHERE community_confidence='PROVISIONAL'").fetchone()[0]
    with_comments = conn.execute("SELECT COUNT(DISTINCT question_id) FROM comments").fetchone()[0]
    attempted = conn.execute("SELECT COUNT(*) FROM questions WHERE answered_correct IS NOT NULL").fetchone()[0]
    correct_attempts = conn.execute("SELECT COUNT(*) FROM questions WHERE answered_correct = 1").fetchone()[0]
    agreement_row = conn.execute(
        """
        SELECT COUNT(*) AS n,
               SUM(CASE WHEN upper(correct_answer)=upper(community_answer) THEN 1 ELSE 0 END) AS agree
        FROM questions
        WHERE correct_answer IS NOT NULL AND correct_answer<>''
          AND community_answer IS NOT NULL AND community_answer<>''
        """
    ).fetchone()
    image_total = conn.execute("SELECT COUNT(*) FROM images").fetchone()[0]
    image_local = conn.execute("SELECT COUNT(*) FROM images WHERE local_path IS NOT NULL AND local_path<>''").fetchone()[0]
    associated = conn.execute("SELECT COUNT(*) FROM questions WHERE associated_text IS NOT NULL AND associated_text<>''").fetchone()[0]
    disciplines = conn.execute(
        "SELECT COALESCE(discipline,'(sem disciplina)') AS discipline, COUNT(*) AS n FROM questions GROUP BY discipline ORDER BY n DESC"
    ).fetchall()
    return {
        "questions": total,
        "with_answer": with_answer,
        "annulled_keys": annulled_keys,
        "with_community": with_community,
        "community_very_high": community_very_high,
        "community_high": community_high,
        "community_provisional": community_provisional,
        "community_official_compared": agreement_row["n"] or 0,
        "community_official_agree": agreement_row["agree"] or 0,
        "with_comments": with_comments,
        "attempted": attempted,
        "correct_attempts": correct_attempts,
        "images": image_total,
        "images_local": image_local,
        "associated_text": associated,
        "disciplines": [(r["discipline"], r["n"]) for r in disciplines],
    }
