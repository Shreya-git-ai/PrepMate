from vectorstore.store import search_chunks, topic_counts
import re


def clean_model_context(document, metadata):
    """Remove retrieval/source metadata before sending chunk text to a model."""
    text = re.sub(r"\[Source:[^\]]*\]", "", document, flags=re.IGNORECASE)
    source = str(metadata.get("source", "")).strip()
    if source:
        text = re.sub(re.escape(source), "", text, flags=re.IGNORECASE)
    return text.strip()


def get_collections():
    """Compatibility accessor for Chroma tooling and local integrations."""
    from vectorstore.store import _chroma
    return _chroma()


def search(query, user_id, n_results=5, document_id=None, topic=None, source_filter=None):
    import os
    collection = get_collections() if os.getenv("VECTOR_BACKEND", "chroma").lower() == "chroma" else None
    records, count = search_chunks(query, user_id, n_results, document_id, topic, source_filter, collection)
    sources = list(dict.fromkeys(r[3].get("source", "Unknown document") for r in records))
    return {
        "ids": [[r[1] for r in records]], "documents": [[r[2] for r in records]],
        "metadatas": [[r[3] for r in records]], "distances": [[r[4] for r in records]],
        "similarities": [[r[5] for r in records]], "keyword_overlaps": [[r[6] for r in records]],
        "scoped_count": count, "searched_sources": sources,
    }


def get_topic_chunk_counts(user_id, document_id=None):
    return topic_counts(user_id, document_id)


def format_with_citations(results):
    return "\n\n---\n\n".join(
        f"{doc}\n[Source: {meta.get('source', 'Unknown document')}, page {meta['page']}]"
        for doc, meta in zip(results["documents"][0], results["metadatas"][0])
    )
