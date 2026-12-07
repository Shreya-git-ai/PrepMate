import pytest
from fastapi import HTTPException

from api.upload_validation import document_upload_path, validate_pdf_upload


MAX_SIZE = 20 * 1024 * 1024


def test_traversal_filename_is_never_used_in_storage_path(tmp_path):
    validate_pdf_upload("../evil.pdf", b"%PDF-1.7", 8, MAX_SIZE)

    saved_path = document_upload_path(tmp_path / "raw", user_id=7)
    assert saved_path.parent == tmp_path / "raw" / "7"
    assert saved_path.name.endswith(".pdf")
    assert "evil" not in str(saved_path)


def test_pdf_extension_is_case_insensitive():
    validate_pdf_upload("notes.PDF", b"%PDF-1.7", 8, MAX_SIZE)


def test_non_pdf_content_is_rejected():
    with pytest.raises(HTTPException) as exc:
        validate_pdf_upload("notes.pdf", b"not a pdf", 9, MAX_SIZE)
    assert exc.value.status_code == 400


def test_oversized_upload_is_rejected():
    with pytest.raises(HTTPException) as exc:
        validate_pdf_upload("notes.pdf", b"%PDF-1.7", MAX_SIZE + 1, MAX_SIZE)
    assert exc.value.status_code == 413


def test_empty_upload_is_rejected():
    with pytest.raises(HTTPException) as exc:
        validate_pdf_upload("notes.pdf", b"", 0, MAX_SIZE)
    assert exc.value.status_code == 400


def test_duplicate_names_get_distinct_paths(tmp_path):
    first = document_upload_path(tmp_path / "raw", user_id=7)
    second = document_upload_path(tmp_path / "raw", user_id=7)

    assert first != second
