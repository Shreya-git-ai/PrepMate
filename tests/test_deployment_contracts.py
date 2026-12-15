import os
import subprocess
import sys

import numpy as np
import pytest
from fastapi import HTTPException

from embeddings import embed_query, embed_texts
from vectorstore.store import distance_to_similarity


def test_embedder_contract_normalizes_384_dim_vectors(monkeypatch):
    class FakeFastEmbed:
        def embed(self, texts):
            return [np.ones(384, dtype=np.float32) * (index + 1) for index, _ in enumerate(texts)]

    import embeddings
    monkeypatch.setenv("EMBEDDING_BACKEND", "fastembed")
    monkeypatch.setattr(embeddings, "_model", FakeFastEmbed())
    matrix = embed_texts(["one", "two"])
    assert matrix.shape == (2, 384)
    assert np.linalg.norm(matrix, axis=1) == pytest.approx([1.0, 1.0])
    assert embed_query("query").shape == (384,)


def test_cosine_distance_threshold_mapping():
    assert distance_to_similarity(0.7) == pytest.approx(0.3)


def test_production_app_import_does_not_import_torch_or_sentence_transformers():
    code = r'''
import builtins, os, sys
os.environ.update(DATABASE_URL="sqlite://", SECRET_KEY="test", GROQ_API_KEY="dummy")
blocked = {"torch", "sentence_transformers", "chromadb"}
real_import = builtins.__import__
def guarded(name, *args, **kwargs):
    if name.split(".")[0] in blocked:
        raise AssertionError("production import tried to load " + name)
    return real_import(name, *args, **kwargs)
builtins.__import__ = guarded
import api.app
'''
    env = os.environ.copy()
    env.update(DATABASE_URL="sqlite://", SECRET_KEY="test", GROQ_API_KEY="dummy", VECTOR_BACKEND="pgvector")
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_health_ready_and_cors(app_db):
    client, _ = app_db
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 200
    response = client.options("/auth/login", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
    })
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_readiness_rejects_a_stale_postgres_schema(monkeypatch, app_db):
    import api.app as api_app

    client, _ = app_db

    def stale_schema(_connection):
        raise RuntimeError("stale schema")

    monkeypatch.setattr(api_app, "_check_database_schema", stale_schema)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database is not ready"


def test_migration_head_check_requires_every_merged_head():
    from api.app import _require_matching_migration_heads

    _require_matching_migration_heads(["head-a"], ["head-a"])
    with pytest.raises(RuntimeError, match="migrations"):
        _require_matching_migration_heads(["branch-a"], ["head-a"])


def test_production_cors_requires_and_limits_origins():
    from api.app import _cors_origins

    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        _cors_origins("production", None)
    origins = _cors_origins("production", "https://study.example.test")
    assert origins == ["https://study.example.test"]
    assert "http://localhost:5173" not in origins


def test_sample_notes_endpoint_uses_upload_pipeline(app_db, user_headers, monkeypatch, tmp_path):
    from api.routers import ingestion

    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    monkeypatch.setattr(ingestion, "process_single_file", lambda *args, **kwargs: {"topics_source": "fallback"})
    client, _ = app_db
    response = client.post("/documents/sample-notes", headers=user_headers)
    assert response.status_code == 202
    assert response.json()["filename"] == "Python sample notes.pdf"
    assert response.json()["status"] in {"pending", "processed"}


def test_pdf_page_limit_returns_413(app_db, user_headers, monkeypatch, tmp_path):
    from pypdf import PdfWriter
    from api.routers import ingestion

    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    monkeypatch.setattr(ingestion, "MAX_PDF_PAGES", 1)
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_blank_page(width=100, height=100)
    path = tmp_path / "two-pages.pdf"
    with path.open("wb") as output:
        writer.write(output)
    client, _ = app_db
    response = client.post("/documents/upload", headers=user_headers,
                           files={"file": ("two-pages.pdf", path.read_bytes(), "application/pdf")})
    assert response.status_code == 413


def test_user_rate_limits_are_independent(app_db):
    from api.rate_limits import enforce

    _, sessions = app_db
    db = sessions()
    enforce(db, "upload_user", "user-1", 1, 3600)
    enforce(db, "upload_user", "user-2", 1, 3600)
    with pytest.raises(HTTPException) as exc:
        enforce(db, "upload_user", "user-1", 1, 3600)
    assert exc.value.status_code == 429
    db.close()


def test_ingestion_semaphore_released_when_processing_fails(app_db, monkeypatch):
    from api import models
    from api.routers import ingestion

    _, sessions = app_db
    db = sessions()
    user = models.User(email="lock-release@example.com", hashed_password="unused")
    db.add(user); db.flush()
    document = models.Document(owner_id=user.id, filename="broken.pdf", status="pending")
    db.add(document); db.commit()
    document_id, user_id = document.id, user.id
    db.close()

    def fail(*args, **kwargs):
        raise RuntimeError("expected test failure")

    monkeypatch.setattr(ingestion, "process_single_file", fail)
    assert ingestion._INGESTION_LOCK.acquire(blocking=False)
    ingestion._process_document(document_id, user_id, "unused.pdf", "broken.pdf", lock_acquired=True)
    assert ingestion._INGESTION_LOCK.acquire(blocking=False)
    ingestion._INGESTION_LOCK.release()
