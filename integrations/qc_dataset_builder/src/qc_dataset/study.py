"""Spaced-repetition adapter around the maintained Py-FSRS implementation."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys


_LOCAL_FSRS_CLONE = Path(__file__).resolve().parents[2] / "references" / "py-fsrs"


def _load_fsrs_path() -> None:
    """Prefer the MIT-pinned local copy so review works offline."""
    path = str(_LOCAL_FSRS_CLONE)
    if (_LOCAL_FSRS_CLONE / "fsrs").is_dir() and path not in sys.path:
        sys.path.insert(0, path)


def fsrs_available() -> bool:
    _load_fsrs_path()
    try:
        import fsrs  # noqa: F401
    except ImportError:
        return False
    return True


def next_review_state(conn, question_id: str, rating: int, *, now=None) -> tuple[str, str]:
    """Return a serialized FSRS card and due timestamp without mutating the DB."""
    _load_fsrs_path()
    try:
        from fsrs import Card, Rating, Scheduler
    except ImportError as exc:
        raise RuntimeError("Revisao espacada requer Py-FSRS. Instale com: pip install -e .") from exc
    if rating not in {1, 2, 3, 4}:
        raise ValueError("A avaliacao FSRS deve ser de 1 a 4.")
    reviewed_at = now or datetime.now(timezone.utc)
    if reviewed_at.tzinfo != timezone.utc:
        raise ValueError("A data da revisao FSRS deve estar em UTC.")
    row = conn.execute("SELECT card_json FROM study_schedules WHERE question_id=?", (question_id,)).fetchone()
    card = Card.from_json(row["card_json"]) if row else Card()
    card, _ = Scheduler().review_card(card, Rating(rating), review_datetime=reviewed_at)
    return card.to_json(), card.due.astimezone(timezone.utc).isoformat(timespec="milliseconds")
