import hashlib
import json
import sqlite3
from pathlib import Path

import fitz
import pytest

import exam_intelligence.official_source_index as index_module
from exam_intelligence.official_source_index import (
    build_official_source_index,
    search_official_source_index,
)


QUESTION = (
    "Public administration must follow legality, impartiality, morality, "
    "transparency, and efficiency principles."
)


def _pdf(path: Path, texts: list[str]) -> None:
    document = fitz.open()
    for text in texts:
        page = document.new_page(width=612, height=792)
        page.insert_text((40, 80), text)
    document.save(path)
    document.close()


def _manifest(path: Path, pdf_path: Path, *, url="https://cdn.cebraspe.org.br/prova.pdf",
              document_type="official_question_booklet") -> None:
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    value = {
        "source_url": url,
        "document_type": document_type,
        "sha256": digest,
        "private_path": str(pdf_path),
        "exam_id": "CESPE-TEST-2024",
        "exam_year": 2024,
        "exam_form": "Caderno A",
        "cargo": "Analista de teste",
        "rights_note": "Uso local para validação de parser.",
    }
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.fixture
def isolated_paths(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    private = tmp_path / "private"
    workspace.mkdir()
    private.mkdir()
    monkeypatch.setattr(index_module, "_WORKSPACE_ROOT", workspace)
    return workspace, private


def test_index_search_returns_locator_and_metadata_without_mutating_pdf(isolated_paths):
    _, private = isolated_paths
    pdf_path = private / "official.pdf"
    manifest = private / "manifest.jsonl"
    index_path = private / "index.sqlite"
    _pdf(pdf_path, ["Caderno oficial\n" + QUESTION, "Outro item sem correspondência."])
    source_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    _manifest(manifest, pdf_path)

    result = build_official_source_index(manifest, index_path)
    found = search_official_source_index(index_path, QUESTION)

    assert result["documents"] == 1
    assert result["pages"] == 2
    assert found.abstained is False
    assert found.candidates[0].page_number == 1
    assert found.candidates[0].source_locator.endswith("#page=1")
    assert found.candidates[0].exam_id == "CESPE-TEST-2024"
    assert found.candidates[0].exam_year == 2024
    assert found.candidates[0].document_type == "official_question_booklet"
    assert found.candidates[0].score >= 0.95
    assert hashlib.sha256(pdf_path.read_bytes()).hexdigest() == source_hash

    conn = sqlite3.connect(index_path)
    try:
        row = conn.execute(
            "SELECT words_json,parser_version FROM official_source_page "
            "JOIN official_source_document USING(document_id) WHERE page_number=1"
        ).fetchone()
        assert json.loads(row[0])
        assert row[1] == index_module.PARSER_VERSION
    finally:
        conn.close()


def test_index_normalizes_document_type_alias_but_retains_original(isolated_paths):
    _, private = isolated_paths
    pdf_path = private / "key.pdf"
    manifest = private / "manifest.jsonl"
    index_path = private / "index.sqlite"
    _pdf(pdf_path, ["Gabarito definitivo do concurso."])
    _manifest(manifest, pdf_path, document_type="official_final_answer_key")

    build_official_source_index(manifest, index_path)
    conn = sqlite3.connect(index_path)
    try:
        row = conn.execute(
            "SELECT document_type,source_document_type FROM official_source_document"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("official_definitive_key", "official_final_answer_key")


def test_index_keeps_unverified_exam_metadata_null_instead_of_inventing_values(isolated_paths):
    _, private = isolated_paths
    pdf_path = private / "official.pdf"
    manifest = private / "manifest.jsonl"
    index_path = private / "index.sqlite"
    _pdf(pdf_path, [QUESTION])
    value = {
        "source_url": "https://cdn.cebraspe.org.br/prova.pdf",
        "document_type": "official_question_booklet",
        "sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "private_path": str(pdf_path),
        "rights_note": "Status de direitos não verificado; uso local privado.",
    }
    manifest.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")
    build_official_source_index(manifest, index_path)
    result = search_official_source_index(index_path, QUESTION)
    candidate = result.candidates[0]
    assert candidate.exam_id is None
    assert candidate.exam_year is None
    assert candidate.exam_form is None
    assert candidate.cargo is None


@pytest.mark.parametrize("url", [
    "http://cdn.cebraspe.org.br/prova.pdf",
    "https://www.example.org/prova.pdf",
    "https://user@cdn.cebraspe.org.br/prova.pdf",
    "https://cdn.cebraspe.org.br:443/prova.pdf",
])
def test_manifest_rejects_non_allowlisted_or_unsafe_url(isolated_paths, url):
    _, private = isolated_paths
    pdf_path = private / "official.pdf"
    manifest = private / "manifest.jsonl"
    _pdf(pdf_path, [QUESTION])
    _manifest(manifest, pdf_path, url=url)

    with pytest.raises(ValueError, match="allowlisted official HTTPS"):
        build_official_source_index(manifest, private / "index.sqlite")


def test_hash_mismatch_does_not_replace_existing_index(isolated_paths):
    _, private = isolated_paths
    pdf_path = private / "official.pdf"
    manifest = private / "manifest.jsonl"
    index_path = private / "index.sqlite"
    _pdf(pdf_path, [QUESTION])
    _manifest(manifest, pdf_path)
    build_official_source_index(manifest, index_path)
    previous_index_hash = hashlib.sha256(index_path.read_bytes()).hexdigest()

    pdf_path.write_bytes(pdf_path.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        build_official_source_index(manifest, index_path)
    assert hashlib.sha256(index_path.read_bytes()).hexdigest() == previous_index_hash


def test_unreadable_pdf_is_rejected_without_partial_index(isolated_paths):
    _, private = isolated_paths
    pdf_path = private / "not-a-pdf.pdf"
    pdf_path.write_bytes(b"not a pdf")
    manifest = private / "manifest.jsonl"
    _manifest(manifest, pdf_path)
    index_path = private / "index.sqlite"

    with pytest.raises(ValueError, match="Unreadable PDF"):
        build_official_source_index(manifest, index_path)
    assert not index_path.exists()


def test_ambiguous_top_pages_abstain_and_short_queries_abstain(isolated_paths):
    _, private = isolated_paths
    pdf_path = private / "two-forms.pdf"
    manifest = private / "manifest.jsonl"
    index_path = private / "index.sqlite"
    _pdf(pdf_path, [QUESTION, QUESTION])
    _manifest(manifest, pdf_path)
    build_official_source_index(manifest, index_path)

    ambiguous = search_official_source_index(index_path, QUESTION)
    short = search_official_source_index(index_path, "palavras curtas demais")
    missing = search_official_source_index(
        index_path, "phrase absent from this official document about an unrelated topic"
    )

    assert ambiguous.abstained is True
    assert ambiguous.abstention_reason == "ambiguous_top_candidates"
    assert {candidate.page_number for candidate in ambiguous.candidates} == {1, 2}
    assert short.abstention_reason == "query_too_short"
    assert missing.abstention_reason == "no_candidate_above_threshold"


def test_private_artifacts_cannot_be_written_inside_workspace(isolated_paths):
    workspace, private = isolated_paths
    pdf_path = workspace / "question.pdf"
    _pdf(pdf_path, [QUESTION])
    manifest = private / "manifest.jsonl"
    _manifest(manifest, pdf_path)

    with pytest.raises(ValueError, match="Source PDF must remain outside"):
        build_official_source_index(manifest, private / "index.sqlite")

    valid_pdf = private / "valid.pdf"
    _pdf(valid_pdf, [QUESTION])
    _manifest(manifest, valid_pdf)
    with pytest.raises(ValueError, match="Index database must remain outside"):
        build_official_source_index(manifest, workspace / "index.sqlite")
