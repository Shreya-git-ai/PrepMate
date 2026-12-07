"""Create document-scoped vectors and persist the corresponding topic records."""

import chromadb
from chromadb.utils import embedding_functions

from api import models
from api.database import SessionLocal
from ingestion.chunker import chunk_pdf
from ingestion.topic_tagger import tag_chunks_batch


def vector_store(file_path, user_id, document_id):
    return process_single_file(file_path, user_id, document_id)


def process_single_file(file_path, user_id, document_id, source_name=None):
    chunks = chunk_pdf(file_path, source_name=source_name)
    if not chunks:
        raise ValueError("No extractable text found in this PDF")

    tagged = tag_chunks_batch(chunks)
    topic_descriptions = {}
    for chunk, tag in zip(chunks, tagged):
        chunk["topic"] = tag["topics"]
        topic_descriptions.update(tag.get("topic_descriptions", {}))

    client = chromadb.PersistentClient(path="./vectorstore")
    embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-V2")
    collection = client.get_or_create_collection(
        name="prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=embed_fn
    )

    ids, documents, metadatas = [], [], []
    page_indices = {}
    for chunk in chunks:
        page = int(chunk["page"])
        index = page_indices.get(page, 0)
        page_indices[page] = index + 1
        ids.append(f"{document_id}_p{page}_c{index}")
        documents.append(chunk["text"])
        metadatas.append({
            "source": chunk["source"],
            "page": page,
            "heading": chunk.get("heading", ""),
            "topic": ",".join(chunk["topic"]),
            "user_id": int(user_id),
            "document_id": int(document_id),
        })

    # Clear stale page-level IDs and old chunk boundaries before storing the new index.
    delete_document_chunks(user_id, document_id)
    collection.upsert(ids=ids, documents=documents, metadatas=metadatas)

    db = SessionLocal()
    try:
        old_topics = db.query(models.Topic).filter(
            models.Topic.document_id == document_id,
            models.Topic.is_active.is_(True),
        ).all()
        for old_topic in old_topics:
            old_topic.is_active = False
        for name in dict.fromkeys(topic for chunk in chunks for topic in chunk["topic"]):
            existing = db.query(models.Topic).filter_by(
                document_id=document_id, name=name
            ).first()
            if existing:
                existing.is_active = True
                existing.description = topic_descriptions.get(name, "")
            else:
                db.add(models.Topic(
                    user_id=user_id,
                    document_id=document_id,
                    name=name,
                    description=topic_descriptions.get(name, ""),
                    is_active=True,
                ))
        document = db.query(models.Document).filter_by(id=document_id).first()
        topics_error = next((tag.get("topics_error") for tag in tagged if tag.get("topics_error")), None)
        if document:
            document.topics_error = topics_error
            document.topics_source = "fallback" if topics_error else "llm"
        db.query(models.RevisionNote).filter(models.RevisionNote.user_id == user_id).delete(
            synchronize_session=False
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    return {
        "chunk_count": len(ids),
        "topics_source": "fallback" if any(t.get("topics_source") == "fallback" for t in tagged) else "llm",
        "topics_error": next((t.get("topics_error") for t in tagged if t.get("topics_error")), None),
    }


def delete_document_chunks(user_id, document_id):
    """Delete all vectors for a document, including chunks made by older versions."""
    client = chromadb.PersistentClient(path="./vectorstore")
    try:
        collection = client.get_collection(name="prepmate")
    except Exception as exc:
        if "does not exist" in str(exc).lower() or "not found" in str(exc).lower():
            return
        raise
    collection.delete(where={"$and": [
        {"user_id": int(user_id)},
        {"document_id": int(document_id)},
    ]})


if __name__ == "__main__":
    raise RuntimeError("Upload documents through the authenticated API to assign user and document IDs")
