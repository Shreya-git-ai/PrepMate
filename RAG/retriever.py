import chromadb
from chromadb.utils import embedding_functions

DB_path = "./vectorstore"


def get_collections():
    client = chromadb.PersistentClient(path=DB_path)
    embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="all-MiniLM-L6-v2"
    )
    return client.get_or_create_collection(name="prepmate", embedding_function=embed_fn)


def _base_filters(user_id, document_id=None):
    filters = [{"user_id": user_id}]
    if document_id is not None:
        filters.append({"document_id": document_id})
    return filters


def _tagged_with(metadata, topic):
    # Chroma metadata stores scalar values, so tags are comma-joined here.
    old_value = metadata.get("topic", "")
    return topic in [value.strip() for value in old_value.split(",")]


def search(query, user_id, n_results=3, document_id=None, topic=None, source_filter=None):
    collection = get_collections()
    filters = _base_filters(user_id, document_id)
    if source_filter:
        filters.append({"source": source_filter})

    where = filters[0] if len(filters) == 1 else {"$and": filters}
    if topic is not None:
        # Retrieve within the user's scope, then apply the exact stored topic
        # tags. Ranking is semantic, but unrelated topics never enter context.
        candidates = collection.query(
            query_texts=[query],
            n_results=max(n_results, min(collection.count(), 1000)),
            where=where,
        )
        return _filter_tagged_results(candidates, topic, n_results, user_id, document_id, source_filter)

    return collection.query(query_texts=[query], n_results=n_results, where=where)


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
