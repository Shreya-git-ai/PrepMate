import chromadb
from chromadb.utils import embedding_functions
from ingestion.chunker import chunk_pdf
from ingestion.topic_tagger import tag_chunks_batch
from api.database import SessionLocal
from api import models

def vector_store(file_path, user_id, document_id):
    """Store one document with ownership metadata and document-scoped IDs."""
    return process_single_file(file_path, user_id, document_id)

def process_single_file(file_path, user_id, document_id, source_name=None):
    """
    vector_store() poore data/raw folder ko process karta hai — batch script hai.
    Yeh function ek single uploaded file ke liye same logic karta hai,
    api/routers/ingestion.py isko call karega har upload pe.
    """
    chunks = chunk_pdf(file_path)
    if not chunks:
        raise ValueError(f"No extractable text found in {file_path}")

    texts = [c["text"] for c in chunks]
    tagged = tag_chunks_batch(texts)
    for c, t in zip(chunks, tagged):
        c["topic"] = t["topics"]
        if source_name:
            c["source"] = source_name

    client = chromadb.PersistentClient(path="./vectorstore")
    embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-V2")
    collection = client.get_or_create_collection(
        name="prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=embed_fn
    )

    ids, documents, metadatas = [], [], []
    for c in chunks:
        ids.append(f"{document_id}_p{c['page']}")
        documents.append(c["text"])
        metadatas.append({
            "source": c["source"],
            "page": c["page"],
            "topic": ",".join(c["topic"]),
            "user_id": int(user_id),
            "document_id": int(document_id),
        })

    collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
    db = SessionLocal()
    try:
        db.query(models.Topic).filter(models.Topic.document_id == document_id).delete(synchronize_session=False)
        for name in dict.fromkeys(topic for chunk in chunks for topic in chunk["topic"]):
            db.add(models.Topic(user_id=user_id, document_id=document_id, name=name))
        db.query(models.RevisionNote).filter(models.RevisionNote.user_id == user_id).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return {
        "chunk_count": len(ids),
        "topics_source": "fallback" if any(t.get("topics_source") == "fallback" for t in tagged) else "llm",
    }


def delete_document_chunks(user_id, document_id):
    """Remove a document's partial vectors before an idempotent retry."""
    client = chromadb.PersistentClient(path="./vectorstore")
    try:
        collection = client.get_collection(name="prepmate")
    except Exception as exc:
        if "does not exist" in str(exc).lower() or "not found" in str(exc).lower():
            return
        raise
    collection.delete(where={"$and": [
        {"user_id": user_id},
        {"document_id": document_id},
    ]})


if __name__ == "__main__":
    raise RuntimeError("Upload documents through the authenticated API to assign user and document IDs")
