"""Rebuild the Chroma index from owned PDFs. Defaults to a count-only dry run.

Existing Chroma collections cannot change distance space in place. Rebuild with
`python scripts/reindex_chroma.py --apply` after reviewing the dry-run counts.
"""
import argparse
import sys
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api import models
from api.database import SessionLocal
from ingestion.chunker import chunk_pdf

COLLECTION = "prepmate"
UPLOAD_DIR = ROOT / "data" / "raw"
VECTOR_DIR = ROOT / "vectorstore"


def prepare_documents(db, upload_dir=UPLOAD_DIR, collection=None):
    """Extract texts and metadata; retain known per-page topic labels when possible."""
    prior_topics = {}
    if collection is not None:
        old = collection.get(include=["metadatas"])
        for metadata in old.get("metadatas", []):
            if metadata and metadata.get("user_id") is not None and metadata.get("document_id") is not None:
                prior_topics[(int(metadata["document_id"]), int(metadata.get("page", 0)))] = metadata.get("topic", "")
    records = []
    for document in db.query(models.Document).filter(models.Document.storage_path.isnot(None)).all():
        path = (upload_dir / document.storage_path).resolve()
        if not path.is_relative_to(upload_dir) or not path.is_file():
            continue
        topics = [row.name for row in db.query(models.Topic).filter(
            models.Topic.document_id == document.id, models.Topic.is_active.is_(True)
        ).all()]
        page_indices = {}
        for chunk in chunk_pdf(path):
            # Postgres is canonical for topic names; preserve existing per-page
            # tags only for documents that do not have relational topic rows.
            topic = ",".join(topics) if topics else prior_topics.get(
                (int(document.id), int(chunk["page"])), "Study Concepts"
            )
            page = int(chunk["page"])
            chunk_index = page_indices.get(page, 0)
            page_indices[page] = chunk_index + 1
            records.append({
                "id": f"{int(document.id)}_p{page}_c{chunk_index}",
                "text": chunk["text"],
                "metadata": {"source": document.filename, "page": page,
                             "heading": chunk.get("heading", ""), "topic": topic, "user_id": int(document.owner_id),
                             "document_id": int(document.id)},
            })
    return records


def count_legacy(collection):
    data = collection.get(include=["metadatas"])
    return sum(1 for metadata in data.get("metadatas", [])
               if not metadata or metadata.get("user_id") is None or metadata.get("document_id") is None)


def reindex(apply=False, vector_dir=VECTOR_DIR, upload_dir=UPLOAD_DIR, db=None):
    owns_db = db is None
    db = db or SessionLocal()
    try:
        client = chromadb.PersistentClient(path=str(vector_dir))
        try:
            old = client.get_collection(COLLECTION)
            existing_count = old.count()
            legacy_count = count_legacy(old)
            records = prepare_documents(db, upload_dir, old)
        except Exception as exc:
            if "does not exist" not in str(exc).lower() and "not found" not in str(exc).lower():
                raise
            old = None
            existing_count = legacy_count = 0
            records = prepare_documents(db, upload_dir)
        print(f"Existing chunks: {existing_count}; legacy chunks without owner/document: {legacy_count}; rebuildable PDF chunks: {len(records)}")
        if not apply:
            print("Dry run only. Review counts, then pass --apply to replace the collection.")
            return {"existing": existing_count, "legacy": legacy_count, "rebuilt": len(records)}
        if old is not None:
            client.delete_collection(COLLECTION)
        embed = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        rebuilt = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"}, embedding_function=embed)
        for start in range(0, len(records), 128):
            batch = records[start:start + 128]
            if batch:
                rebuilt.add(ids=[r["id"] for r in batch], documents=[r["text"] for r in batch],
                            metadatas=[r["metadata"] for r in batch])
        print(f"Rebuilt cosine collection with {rebuilt.count()} chunks; removed {legacy_count} legacy chunks.")
        return {"existing": existing_count, "legacy": legacy_count, "rebuilt": rebuilt.count()}
    finally:
        if owns_db:
            db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="replace the collection (default is dry-run)")
    args = parser.parse_args()
    try:
        reindex(apply=args.apply)
    except Exception as exc:
        # Database/driver exceptions can embed a connection URL. Keep CLI output safe.
        print(f"Reindex failed ({type(exc).__name__}). Check DATABASE_URL, database availability, and stored PDF paths.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
