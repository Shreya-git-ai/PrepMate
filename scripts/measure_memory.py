"""Measure peak RSS for fixture ingestion and one grounded Ask."""
import os
from pathlib import Path
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / "tests" / "fixtures" / "python_one_shot.pdf"


def peak_rss_mb():
    try:
        import psutil
        return psutil.Process().memory_info().rss / (1024 * 1024)
    except ImportError:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value / (1024 * 1024 if sys.platform != "darwin" else 1024)


def main():
    run_dir = Path(tempfile.mkdtemp(prefix="prepmate-memory-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(run_dir / 'measure.db').as_posix()}"
    os.environ["CHROMA_PATH"] = str(run_dir / "vectors")
    os.environ["VECTOR_BACKEND"] = "chroma"
    os.environ.setdefault("SECRET_KEY", "memory-check-only")
    os.environ.setdefault("GROQ_API_KEY", "")
    import api.app as production_app

    imported_peak = peak_rss_mb()
    print(f"(a) Peak RSS after importing api.app: {imported_peak:.1f} MB")
    from fastapi.testclient import TestClient
    with TestClient(production_app.app) as client:
        health_response = client.get("/health")
        print(f"GET /health: {health_response.status_code}")
    from api import models
    from api.database import Base, SessionLocal, engine
    Base.metadata.create_all(engine)
    from ingestion.embed_and_store import process_single_file
    from RAG.generator import generate_answer
    db = SessionLocal()
    try:
        user = db.query(models.User).first()
        if user is None:
            user = models.User(email="memory-check@example.invalid", hashed_password="unused")
            db.add(user); db.commit(); db.refresh(user)
        document = models.Document(owner_id=user.id, filename=FIXTURE.name, status="processing")
        db.add(document); db.commit(); db.refresh(document)
        process_single_file(str(FIXTURE), user.id, document.id)
        document.status = "processed"; db.commit()
        ingested_peak = peak_rss_mb()
        print(f"(b) Peak RSS after fixture ingestion: {ingested_peak:.1f} MB")
        # Exercise the Ask retrieval and response path without depending on provider network calls.
        import RAG.generator as answer_generator
        class _Message:
            content = "The notes describe storing values in variables."
        class _Completions:
            @staticmethod
            def create(**kwargs):
                from types import SimpleNamespace
                return SimpleNamespace(choices=[SimpleNamespace(message=_Message())])
        class _Chat:
            completions = _Completions()
        class _Groq:
            chat = _Chat()
        original_client = answer_generator.groq_client
        answer_generator.groq_client = lambda: _Groq()
        try:
            generate_answer("How do Python variables store values?", user_id=user.id, document_id=document.id)
        finally:
            answer_generator.groq_client = original_client
        query_peak = peak_rss_mb()
        print(f"(c) Peak RSS after one Ask-style query: {query_peak:.1f} MB")
    finally:
        db.close()
    peak = peak_rss_mb()
    print(f"Peak RSS overall: {peak:.1f} MB")
    if peak > 450:
        raise SystemExit("Peak RSS exceeded 450 MB")


if __name__ == "__main__":
    main()
