"""Measure peak RSS for fixture ingestion and one grounded Ask."""
import os
from pathlib import Path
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
    from api import models
    from api.database import SessionLocal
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
        generate_answer("How do Python variables store values?", user_id=user.id, document_id=document.id)
    finally:
        db.close()
    peak = peak_rss_mb()
    print(f"Peak RSS: {peak:.1f} MB")
    if peak > 450:
        raise SystemExit("Peak RSS exceeded 450 MB")


if __name__ == "__main__":
    main()
