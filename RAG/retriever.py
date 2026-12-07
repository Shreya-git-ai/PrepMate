import re

import chromadb
from chromadb.utils import embedding_functions

DB_path = "./vectorstore"


def get_collections():
    client = chromadb.PersistentClient(path=DB_path)
    embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="all-MiniLM-L6-v2"
    )
    return client.get_or_create_collection(
        name="prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=embed_fn
    )


def _base_filters(user_id, document_id=None):
    filters = [{"user_id": user_id}]
    if document_id is not None:
        filters.append({"document_id": document_id})
    return filters


def _tagged_with(metadata, topic):
    # Chroma metadata stores scalar values, so tags are comma-joined here.
    old_value = metadata.get("topic", "")
    return topic in [value.strip() for value in old_value.split(",")]


def search(query, user_id, n_results=5, document_id=None, topic=None, source_filter=None):
    collection = get_collections()
    filters = _base_filters(user_id, document_id)
    if source_filter:
        filters.append({"source": source_filter})

    where = filters[0] if len(filters) == 1 else {"$and": filters}
    scoped = collection.get(where=where, include=["metadatas"])
    count = len(scoped.get("ids", []))
    if not count:
        return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]], "similarities": [[]], "scoped_count": 0}
    candidates = collection.query(query_texts=[query], n_results=count, where=where)
    records = []
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    for i, chunk_id in enumerate(candidates["ids"][0]):
        metadata = candidates["metadatas"][0][i] or {}
        if metadata.get("user_id") != int(user_id):
            continue
        if document_id is not None and metadata.get("document_id") != int(document_id):
            continue
        if source_filter and metadata.get("source") != source_filter:
            continue
        if topic is not None and not _tagged_with(metadata, topic):
            continue
        distance = float(candidates["distances"][0][i])
        similarity = 1.0 - distance
        text = candidates["documents"][0][i] or ""
        chunk_terms = set(re.findall(r"[a-z0-9]+", text.lower()))
        overlap = len(terms & chunk_terms) / max(len(terms), 1)
        records.append((similarity + 0.08 * overlap, chunk_id, text, metadata, distance, similarity, overlap))
    records.sort(key=lambda row: row[0], reverse=True)
    searched_sources = list(dict.fromkeys(
        row[3].get("source", "Unknown document") for row in records
    ))
    records = records[:n_results]
    return {
        "ids": [[r[1] for r in records]],
        "documents": [[r[2] for r in records]],
        "metadatas": [[r[3] for r in records]],
        "distances": [[r[4] for r in records]],
        "similarities": [[r[5] for r in records]],
        "keyword_overlaps": [[r[6] for r in records]],
        "scoped_count": count,
        "searched_sources": searched_sources,
    }


def _filter_tagged_results(results, topic, limit, user_id, document_id=None, source_filter=None):
    keys = ("ids", "documents", "metadatas", "distances", "uris", "data")
    filtered = {
        key: []
        for key in keys
        if isinstance(results.get(key), list)
        and results[key]
        and results[key][0] is not None
    }
    for index, metadata in enumerate(results.get("metadatas", [[]])[0]):
        metadata = metadata or {}
        if metadata.get("user_id") != user_id:
            continue
        if document_id is not None and metadata.get("document_id") != document_id:
            continue
        if source_filter and metadata.get("source") != source_filter:
            continue
        if not _tagged_with(metadata, topic):
            continue
        for key in filtered:
            values = results[key][0]
            filtered[key].append(values[index] if index < len(values) else None)
        if len(filtered.get("documents", [])) >= limit:
            break
    return {key: [value] for key, value in filtered.items()}


def get_topic_chunk_counts(user_id, document_id=None):
    collection = get_collections()
    filters = _base_filters(user_id, document_id)
    where = filters[0] if len(filters) == 1 else {"$and": filters}
    records = collection.get(where=where, include=["metadatas"])
    counts = {}
    for metadata in records.get("metadatas", []):
        metadata = metadata or {}
        topics = [value.strip() for value in metadata.get("topic", "").split(",") if value.strip()]
        for name in set(topics):
            counts[name] = counts.get(name, 0) + 1
    return counts


def format_with_citations(results):
    formatted = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        citation = f"[Source: {meta['source']}, page {meta['page']}]"
        formatted.append(f"{doc}\n{citation}")
    return "\n\n---\n\n".join(formatted)
