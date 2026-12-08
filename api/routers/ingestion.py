import os
import logging
import tempfile
import threading
from pathlib import Path
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from pypdf import PdfReader
from sqlalchemy.orm import Session

from api import auth_core as auth, models, schemas
from api.database import SessionLocal, get_db
from api.exceptions import AIServiceError
from api.upload_validation import document_upload_path, validate_pdf_upload
from ingestion.embed_and_store import delete_document_chunks, process_single_file
from ingestion.embed_and_store import process_stored_chunks
from api.rate_limits import enforce

router = APIRouter(prefix="/documents", tags=["ingestion"])

UPLOAD_DIR = Path("data/raw")
MAX_UPLOAD_SIZE_BYTES = int(os.getenv("MAX_PDF_MB", os.getenv("MAX_UPLOAD_SIZE_MB", "5"))) * 1024 * 1024
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "40"))
READ_CHUNK_SIZE = 1024 * 1024
_INGESTION_LOCK = threading.BoundedSemaphore(1)


def _process_document(document_id: int, user_id: int, file_path: str | None, filename: str, stored_chunks=False, lock_acquired=False):
    """Background worker; owns its DB session because the request session closes."""
    db = SessionLocal()
    try:
        document = db.query(models.Document).filter(models.Document.id == document_id).first()
        if document is None:
            return
        document.status = "processing"
        document.error_message = None
        db.commit()

        try:
            result = (process_stored_chunks(user_id, document_id) if stored_chunks else process_single_file(
                file_path, user_id=user_id, document_id=document_id, source_name=filename))
        except Exception as exc:
            if not isinstance(exc, AIServiceError):
                logging.getLogger(__name__).error(
                    "Document %s processing failed (%s)", document_id, type(exc).__name__
                )
            raise

        document.status = "processed"
        document.error_message = None
        document.topics_source = result.get("topics_source", "llm") if isinstance(result, dict) else "llm"
        document.topics_error = result.get("topics_error") if isinstance(result, dict) else None
        document.topics_status = "failed" if document.topics_error else "ready"
        db.commit()
    except Exception as exc:
        db.rollback()
        document = db.query(models.Document).filter(models.Document.id == document_id).first()
        if document is not None:
            document.status = "failed"
            document.error_message = (
                exc.message if isinstance(exc, AIServiceError)
                else "Could not process this PDF. Check that it contains readable text and retry."
            )
            document.topics_source = None
            document.topics_error = type(exc).__name__
            document.topics_status = "failed"
            db.commit()
    finally:
        try:
            db.close()
        finally:
            if file_path and os.getenv("VECTOR_BACKEND", "chroma").lower() == "pgvector":
                Path(file_path).unlink(missing_ok=True)
            if lock_acquired:
                _INGESTION_LOCK.release()


@router.post(
    "/upload",
    response_model=schemas.DocumentOut,
    status_code=202,
    summary="Upload a PDF for processing",
    description="Accepts a PDF up to MAX_PDF_MB (5 MB) and MAX_PDF_PAGES (40), then queues embedding. Example response: {\"id\":12,\"filename\":\"lecture.pdf\",\"status\":\"pending\",\"error_message\":null}.",
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    enforce(db, "upload_user", str(current_user.id), int(os.getenv("UPLOADS_PER_HOUR_USER", "3")), 3600)
    filename = file.filename or ""
    validate_pdf_upload(filename, b"", 0, MAX_UPLOAD_SIZE_BYTES, check_content=False)

    if not _INGESTION_LOCK.acquire(blocking=False):
        raise HTTPException(429, "Another upload is processing. Please try again shortly.", headers={"Retry-After": "30"})
    dest_path = None
    total_size = 0
    header = b""
    try:
        production_vectors = os.getenv("VECTOR_BACKEND", "chroma").lower() == "pgvector"
        if production_vectors:
            handle, temp_name = tempfile.mkstemp(suffix=".pdf")
            os.close(handle); dest_path = Path(temp_name)
        else:
            dest_path = document_upload_path(UPLOAD_DIR, current_user.id)
            dest_path.parent.mkdir(parents=True, exist_ok=True)
        with dest_path.open("wb") as output:
            while chunk := await file.read(READ_CHUNK_SIZE):
                if not header:
                    header = chunk[:1024]
                total_size += len(chunk)
                if total_size > MAX_UPLOAD_SIZE_BYTES:
                    validate_pdf_upload(filename, header, total_size, MAX_UPLOAD_SIZE_BYTES)
                output.write(chunk)

        validate_pdf_upload(filename, header, total_size, MAX_UPLOAD_SIZE_BYTES)
        try:
            page_count = len(PdfReader(str(dest_path)).pages)
        except Exception:
            # Keep the existing lightweight signature check; extraction reports malformed PDFs.
            page_count = 0
        if page_count > MAX_PDF_PAGES:
            raise HTTPException(413, detail=f"PDF exceeds the {MAX_PDF_PAGES} page limit")

        document = models.Document(
            owner_id=current_user.id,
            filename=filename,
            status="pending",
            storage_path=None if production_vectors else str(dest_path.relative_to(UPLOAD_DIR)),
        )
        db.add(document)
        db.query(models.RevisionNote).filter(
            models.RevisionNote.user_id == current_user.id
        ).delete(synchronize_session=False)
        db.commit()
        db.refresh(document)
        background_tasks.add_task(
            _process_document,
            document.id,
            current_user.id,
            str(dest_path),
            filename,
            False,
            True,
        )
        return document
    except Exception:
        if dest_path is not None:
            dest_path.unlink(missing_ok=True)
        _INGESTION_LOCK.release()
        raise
    finally:
        await file.close()


@router.get("", response_model=List[schemas.DocumentOut], summary="List owned documents", description="Returns this user's uploads and processing states.")
def list_documents(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    return (
        db.query(models.Document)
        .filter(models.Document.owner_id == current_user.id)
        .order_by(models.Document.id.desc())
        .all()
    )


@router.get("/{document_id}", response_model=schemas.DocumentOut, summary="Get document processing status", description="Returns status for an owned document; documents belonging to another user are hidden.")
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    document = db.query(models.Document).filter(
        models.Document.id == document_id,
        models.Document.owner_id == current_user.id,
    ).first()
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.post("/{document_id}/retry", response_model=schemas.DocumentOut, status_code=202)
def retry_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    document = db.query(models.Document).filter(
        models.Document.id == document_id,
        models.Document.owner_id == current_user.id,
    ).first()
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.status != "failed":
        raise HTTPException(status_code=409, detail="Only failed documents can be retried")
    if not document.storage_path and os.getenv("VECTOR_BACKEND", "chroma").lower() == "pgvector":
        if not _INGESTION_LOCK.acquire(blocking=False):
            raise HTTPException(429, "Another upload is processing. Please try again shortly.", headers={"Retry-After": "30"})
        document.status = "pending"; document.topics_status = "processing"; db.commit()
        background_tasks.add_task(_process_document, document.id, current_user.id, None, document.filename, True, True)
        db.refresh(document); return document
    if not document.storage_path:
        raise HTTPException(status_code=409, detail="The stored PDF is unavailable for retry")
    file_path = (UPLOAD_DIR / document.storage_path).resolve()
    if not file_path.is_relative_to(UPLOAD_DIR.resolve()) or not file_path.is_file():
        raise HTTPException(status_code=409, detail="The stored PDF is unavailable for retry")

    if not _INGESTION_LOCK.acquire(blocking=False):
        raise HTTPException(429, "Another upload is processing. Please try again shortly.", headers={"Retry-After": "30"})
    delete_document_chunks(current_user.id, document.id)
    for topic in db.query(models.Topic).filter(
        models.Topic.document_id == document.id,
        models.Topic.is_active.is_(True),
    ):
        topic.is_active = False
    document.status = "pending"
    document.error_message = None
    document.topics_source = None
    document.topics_error = None
    document.topics_status = "processing"
    db.commit()
    background_tasks.add_task(
        _process_document, document.id, current_user.id, str(file_path), document.filename,
        False, True,
    )
    db.refresh(document)
    return document


def _regenerate_topics(document_id: int, user_id: int, file_path: str | None, filename: str):
    db = SessionLocal()
    try:
        from ingestion.embed_and_store import process_single_file

        result = process_stored_chunks(user_id, document_id) if file_path is None else process_single_file(file_path, user_id=user_id, document_id=document_id, source_name=filename)
        document = db.query(models.Document).filter_by(id=document_id, owner_id=user_id).first()
        if document:
            document.topics_error = result.get("topics_error")
            document.topics_source = result.get("topics_source")
            document.topics_status = "failed" if document.topics_error else "ready"
            db.commit()
    except Exception as exc:
        logging.getLogger(__name__).exception("Topic regeneration failed for document %s", document_id)
        db.rollback()
        document = db.query(models.Document).filter_by(id=document_id, owner_id=user_id).first()
        if document:
            document.topics_status = "failed"
            document.topics_error = getattr(exc, "message", None) or type(exc).__name__
            db.commit()
    finally:
        db.close()
        _INGESTION_LOCK.release()


@router.post("/{document_id}/regenerate-topics", response_model=schemas.DocumentOut, status_code=202)
def regenerate_topics(
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    document = db.query(models.Document).filter(
        models.Document.id == document_id,
        models.Document.owner_id == current_user.id,
    ).first()
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.status != "processed":
        raise HTTPException(status_code=409, detail="This document cannot regenerate topics yet")
    file_path = None
    if document.storage_path:
        file_path = (UPLOAD_DIR / document.storage_path).resolve()
        if not file_path.is_relative_to(UPLOAD_DIR.resolve()) or not file_path.is_file():
            file_path = None
    elif os.getenv("VECTOR_BACKEND", "chroma").lower() != "pgvector":
        raise HTTPException(status_code=409, detail="The stored PDF is unavailable")
    if not _INGESTION_LOCK.acquire(blocking=False):
        raise HTTPException(429, "Another upload is processing. Please try again shortly.", headers={"Retry-After": "30"})
    document.topics_status = "processing"
    for topic in db.query(models.Topic).filter(
        models.Topic.document_id == document.id,
        models.Topic.is_active.is_(True),
    ):
        topic.is_active = False
    db.commit()
    background_tasks.add_task(
        _regenerate_topics, document.id, current_user.id, str(file_path), document.filename
    )
    db.refresh(document)
    return document


@router.post("/sample-notes", response_model=schemas.DocumentOut, status_code=202)
def sample_notes(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    enforce(db, "upload_user", str(current_user.id), int(os.getenv("UPLOADS_PER_HOUR_USER", "3")), 3600)
    if not _INGESTION_LOCK.acquire(blocking=False):
        raise HTTPException(429, "Another upload is processing. Please try again shortly.", headers={"Retry-After": "30"})
    fixture = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "python_one_shot.pdf"
    if not fixture.is_file():
        _INGESTION_LOCK.release()
        raise HTTPException(503, "Sample notes are temporarily unavailable")
    production = os.getenv("VECTOR_BACKEND", "chroma").lower() == "pgvector"
    temp_copy = None
    if production:
        import shutil
        handle, name = tempfile.mkstemp(suffix=".pdf"); os.close(handle)
        shutil.copyfile(fixture, name); temp_copy = name
    else:
        dest = document_upload_path(UPLOAD_DIR, current_user.id)
        dest.parent.mkdir(parents=True, exist_ok=True)
        import shutil
        shutil.copyfile(fixture, dest)
    document = models.Document(owner_id=current_user.id, filename="Python sample notes.pdf", status="pending",
                               storage_path=None if production else str(dest.relative_to(UPLOAD_DIR)))
    db.add(document); db.commit(); db.refresh(document)
    background_tasks.add_task(_process_document, document.id, current_user.id,
                              temp_copy or str(dest), document.filename, False, True)
    return document
