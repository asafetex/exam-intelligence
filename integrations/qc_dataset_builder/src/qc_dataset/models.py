from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass(slots=True)
class Alternative:
    label: str
    text: str
    is_correct: Optional[bool] = None
    is_selected: Optional[bool] = None


@dataclass(slots=True)
class Comment:
    text: str
    author: Optional[str] = None
    votes: Optional[int] = None
    rank: Optional[int] = None
    is_teacher: bool = False


@dataclass(slots=True)
class ImageAsset:
    original_src: str
    local_path: Optional[str] = None
    sha256: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes: Optional[int] = None
    context: Optional[str] = None
    alt_text: Optional[str] = None


@dataclass(slots=True)
class Question:
    question_id: str
    source_url: Optional[str] = None
    year: Optional[int] = None
    board: Optional[str] = None
    organization: Optional[str] = None
    exam: Optional[str] = None
    exam_question_number: Optional[str] = None
    discipline: Optional[str] = None
    statement: str = ""
    associated_text: Optional[str] = None
    correct_answer: Optional[str] = None
    official_key_status: str = "unknown"
    selected_answer: Optional[str] = None
    answered_correct: Optional[bool] = None
    feedback_text: Optional[str] = None
    topics: list[str] = field(default_factory=list)
    alternatives: list[Alternative] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)
    images: list[ImageAsset] = field(default_factory=list)
    source_file: Optional[str] = None
    content_hash: Optional[str] = None
    exam_role: Optional[str] = None
    exam_date: Optional[str] = None
    exam_form_code: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)
