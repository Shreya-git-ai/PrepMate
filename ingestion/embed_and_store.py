"""Extract, tag, embed and persist document chunks."""
from api import models
from api.database import SessionLocal
from embeddings import embed_texts, release_model
from ingestion.chunker import chunk_pdf
from ingestion.topic_tagger import tag_chunks_batch
from vectorstore.store import delete_document, fetch_document_chunks, upsert_chunks


def vector_store(file_path, user_id, document_id):
    return process_single_file(file_path, user_id, document_id)


def process_single_file(file_path, user_id, document_id, source_name=None):
    chunks = chunk_pdf(file_path, source_name=source_name)
    return process_chunks(chunks, user_id, document_id)


def process_chunks(chunks, user_id, document_id):
    if not chunks:
        raise ValueError("No extractable text found in this PDF")
    try:
        page_indices = {}
        ids = []
        for chunk in chunks:
            page = int(chunk["page"])
            index = page_indices.get(page, 0)
            page_indices[page] = index + 1
            chunk["chunk_id"] = f"{document_id}_p{page}_c{index}"
            ids.append(chunk["chunk_id"])
        tagged = tag_chunks_batch(chunks)
        descriptions = {}
        details = {}
        for chunk, tag in zip(chunks, tagged):
            chunk["topic"] = tag["topics"]
            descriptions.update(tag.get("topic_descriptions", {}))
            for detail in tag.get("topic_details", []):
                details[detail["name"]] = detail
        vectors = embed_texts([c["text"] for c in chunks])
        delete_document_chunks(user_id, document_id)
        upsert_chunks(ids, chunks, vectors, user_id, document_id)
        db = SessionLocal()
        try:
            old_topics = db.query(models.Topic).filter(models.Topic.document_id == document_id, models.Topic.is_active.is_(True)).all()
            for old in old_topics: old.is_active = False
            topic_rows = {}
            for name in dict.fromkeys(t for c in chunks for t in c["topic"]):
                existing = db.query(models.Topic).filter_by(document_id=document_id, name=name).first()
                detail = details.get(name, {})
                supporting = [c for c in chunks if name in c.get("topic", [])]
                values = {
                    "description": descriptions.get(name, ""),
                    "learning_objectives": detail.get("learning_objectives", []),
                    "difficulty": detail.get("difficulty"),
                    "confidence_score": float(detail.get("confidence_score", 0.0)),
                    "source_document_ids": [document_id],
                    "supporting_chunk_ids": list(dict.fromkeys(
                        detail.get("supporting_chunk_ids", []) + [c["chunk_id"] for c in supporting]
                    )),
                    "supporting_pages": sorted(set(detail.get("supporting_pages", [])) |
                                                {int(c["page"]) for c in supporting}),
                }
                if existing:
                    existing.is_active = True
                    for key, value in values.items():
                        setattr(existing, key, value)
                    topic_rows[name] = existing
                else:
                    topic = models.Topic(user_id=user_id, document_id=document_id, name=name,
                                         is_active=True, **values)
                    db.add(topic)
                    topic_rows[name] = topic
            db.flush()
            for name, topic in topic_rows.items():
                parent_name = details.get(name, {}).get("parent_topic")
                parent = topic_rows.get(parent_name) if parent_name else None
                topic.parent_topic_id = parent.id if parent and parent.id != topic.id else None
            document = db.query(models.Document).filter_by(id=document_id).first()
            error = next((t.get("topics_error") for t in tagged if t.get("topics_error")), None)
            if document:
                document.topics_error = error; document.topics_source = "fallback" if error else "llm"
            db.commit()
        except Exception:
            db.rollback(); raise
        finally:
            db.close()
        return {"chunk_count": len(ids), "topics_source": "fallback" if any(t.get("topics_source") == "fallback" for t in tagged) else "llm", "topics_error": next((t.get("topics_error") for t in tagged if t.get("topics_error")), None)}
    finally:
        release_model()


def process_stored_chunks(user_id, document_id):
    stored = fetch_document_chunks(user_id, document_id)
    chunks = [{"text": c["text"], "page": c["page"], "source": c.get("source", "Unknown document"),
               "heading": c.get("heading", ""), "parent_section": c.get("parent_section", ""),
               "section_path": c.get("section_path", ""), "content_type": c.get("content_type", "prose"),
               "chunk_index": c.get("chunk_index", 0)} for c in stored]
    return process_chunks(chunks, user_id, document_id)


def delete_document_chunks(user_id, document_id):
    delete_document(user_id, document_id)
