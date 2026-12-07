import uuid
from pathlib import Path

from fastapi import HTTPException


def validate_pdf_upload(
    filename: str,
    header: bytes,
    size: int,
    max_size_bytes: int,
    *,
    check_content: bool = True,
) -> None:
    if Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are supported")
    if not check_content:
        return
    if size == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if size > max_size_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds the {max_size_bytes // (1024 * 1024)} MB upload limit")
    if b"%PDF" not in header[:1024]:
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF")


def document_upload_path(upload_dir: Path, user_id: int) -> Path:
    return upload_dir / str(user_id) / f"{uuid.uuid4().hex}.pdf"
