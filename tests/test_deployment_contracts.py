import os
import subprocess
import sys

import numpy as np
import pytest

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


def test_sample_notes_endpoint_uses_upload_pipeline(app_db, user_headers, monkeypatch, tmp_path):
    from api.routers import ingestion

    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    monkeypatch.setattr(ingestion, "process_single_file", lambda *args, **kwargs: {"topics_source": "fallback"})
    client, _ = app_db
    response = client.post("/documents/sample-notes", headers=user_headers)
    assert response.status_code == 202
    assert response.json()["filename"] == "Python sample notes.pdf"
    assert response.json()["status"] == "processed"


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
