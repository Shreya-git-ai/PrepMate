"""Print cosine similarity of representative questions against owned notes."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from RAG.retriever import get_collections, search
from api.database import SessionLocal
from api import models

QUESTIONS = [
    ("in-scope", "certificate is awarded to?"),
    ("out-of-scope", "What is the capital of France?"),
    ("greeting", "hi"),
]


def main():
    db = SessionLocal()
    try:
        users = db.query(models.User).join(models.Document).filter(models.Document.status == "processed").distinct().all()
        collection = get_collections()
        if (collection.metadata or {}).get("hnsw:space", "l2") != "cosine":
            print("The existing collection uses L2. Rebuild it with scripts/reindex_chroma.py --apply before cosine calibration.")
            return
        user = next((candidate for candidate in users if collection.get(
            where={"user_id": int(candidate.id)}, include=["metadatas"]
        ).get("ids")), None)
        if user is None:
            print("No owned indexed chunks found for calibration.")
            return
        doc_count = db.query(models.Document).filter_by(owner_id=user.id, status="processed").count()
        print(f"Calibrating against {doc_count} processed owned document(s). No text is printed.")
        for label, question in QUESTIONS:
            result = search(question, user_id=user.id, n_results=3)
            values = result.get("similarities", [[]])[0]
            best = max(values) if values else None
            print(f"{label}: best cosine similarity={best:.4f}" if best is not None else f"{label}: no chunks")
    finally:
        db.close()


if __name__ == "__main__":
    main()
