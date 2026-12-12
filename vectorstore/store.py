"""Backend-neutral document chunk storage and retrieval."""
import os
import re

import numpy as np


def backend():
    return os.getenv("VECTOR_BACKEND", "chroma").lower()


def distance_to_similarity(distance):
    """Map cosine distance to the similarity used by RAG thresholds."""
    return 1.0 - float(distance)


def _chroma():
    import chromadb
    return chromadb.PersistentClient(path=os.getenv("CHROMA_PATH", "./vectorstore")).get_or_create_collection(
        "prepmate", metadata={"hnsw:space": "cosine"}
    )


def upsert_chunks(ids, chunks, vectors, user_id, document_id):
    if backend() == "chroma":
        collection = _chroma()
        collection.upsert(ids=ids, documents=[c["text"] for c in chunks],
                          embeddings=np.asarray(vectors).tolist(), metadatas=[{
                              "source": c.get("source", "Unknown document"), "page": int(c["page"]),
                              "heading": c.get("heading", ""), "topic": ",".join(c.get("topic", [])),
                              "user_id": int(user_id), "document_id": int(document_id),
                          } for c in chunks])
        return
    from sqlalchemy import text
    from api.database import engine
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM document_chunks WHERE user_id=:u AND document_id=:d"), {"u": user_id, "d": document_id})
        for chunk_id, chunk, vector in zip(ids, chunks, vectors):
            conn.execute(text("""INSERT INTO document_chunks
                (id,user_id,document_id,page,heading,topic,content,embedding)
                VALUES (:id,:u,:d,:p,:h,:t,:c,CAST(:v AS vector))"""), {
                "id": chunk_id, "u": user_id, "d": document_id, "p": int(chunk["page"]),
                "h": chunk.get("heading", ""), "t": ",".join(chunk.get("topic", [])),
                "c": chunk["text"], "v": "[" + ",".join(map(str, vector.tolist())) + "]",
            })


def delete_document(user_id, document_id):
    if backend() == "chroma":
        try:
            _chroma().delete(where={"$and": [{"user_id": int(user_id)}, {"document_id": int(document_id)}]})
        except Exception as exc:
            if "not found" not in str(exc).lower() and "does not exist" not in str(exc).lower():
                raise
    else:
        from sqlalchemy import text
        from api.database import engine
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM document_chunks WHERE user_id=:u AND document_id=:d"), {"u": user_id, "d": document_id})


def fetch_document_chunks(user_id, document_id):
    if backend() == "chroma":
        got = _chroma().get(where={"$and": [{"user_id": int(user_id)}, {"document_id": int(document_id)}]}, include=["documents", "metadatas"])
        return [{"id": i, "text": t, **(m or {})} for i, t, m in zip(got["ids"], got["documents"], got["metadatas"])]
    from sqlalchemy import text
    from api.database import engine
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id,content,page,heading,topic FROM document_chunks WHERE user_id=:u AND document_id=:d ORDER BY page,id"), {"u": user_id, "d": document_id}).mappings()
        return [{"id": r["id"], "text": r["content"], "page": r["page"], "heading": r["heading"], "topic": r["topic"], "user_id": user_id, "document_id": document_id} for r in rows]


def search_chunks(query, user_id, limit, document_id=None, topic=None, source_filter=None, collection_override=None):
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    if backend() == "pgvector":
        from sqlalchemy import text
        from api.database import engine
        clauses = ["user_id=:u"]
        from embeddings import embed_query
        vector = embed_query(query)
        params = {"u": user_id, "v": "[" + ",".join(map(str, vector.tolist())) + "]"}
        if document_id is not None:
            clauses.append("document_id=:d"); params["d"] = document_id
        if topic is not None:
            clauses.append("(',' || topic || ',') LIKE :topic"); params["topic"] = "%," + topic + ",%"
        where = " AND ".join(clauses)
        with engine.connect() as conn:
            count = conn.execute(text(f"SELECT count(*) FROM document_chunks WHERE {where}"), params).scalar() or 0
            rows = conn.execute(text(f"SELECT c.id,c.content,c.page,c.heading,c.topic,c.document_id,d.filename AS source,(c.embedding <=> CAST(:v AS vector)) AS distance FROM document_chunks c JOIN documents d ON d.id=c.document_id WHERE {where.replace('user_id=', 'c.user_id=').replace('document_id=', 'c.document_id=')} ORDER BY c.embedding <=> CAST(:v AS vector) LIMIT :n"), {**params, "n": max(limit, count)}).mappings().all()
        records = []
        for r in rows:
            meta = {"user_id": user_id, "document_id": r["document_id"], "page": r["page"], "heading": r["heading"], "topic": r["topic"] or "", "source": r["source"]}
            distance = float(r["distance"]); similarity = distance_to_similarity(distance); text_value = r["content"] or ""
            overlap = len(terms & set(re.findall(r"[a-z0-9]+", text_value.lower()))) / max(len(terms), 1)
            records.append((similarity+0.08*overlap, r["id"], text_value, meta, distance, similarity, overlap))
    else:
        collection = collection_override or _chroma()
        filters = [{"user_id": int(user_id)}]
        if document_id is not None: filters.append({"document_id": int(document_id)})
        if source_filter: filters.append({"source": source_filter})
        where = filters[0] if len(filters) == 1 else {"$and": filters}
        got = collection.get(where=where, include=["metadatas"]); count = len(got["ids"])
        if not count: return [], 0
        import inspect
        query_parameters = inspect.signature(collection.query).parameters
        if getattr(collection, "_embedding_function", None) is not None or (
            "query_embeddings" not in query_parameters and not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in query_parameters.values())
        ):
            result = collection.query(query_texts=[query], n_results=count, where=where)
        else:
            from embeddings import embed_query
            result = collection.query(query_embeddings=[embed_query(query).tolist()], n_results=count, where=where)
        records = []
        for i, cid in enumerate(result["ids"][0]):
            meta = result["metadatas"][0][i] or {}
            if meta.get("user_id") != int(user_id): continue
            if document_id is not None and meta.get("document_id") != int(document_id): continue
            if topic and topic not in [x.strip() for x in meta.get("topic", "").split(",")]: continue
            dist = float(result["distances"][0][i]); content = result["documents"][0][i] or ""
            overlap = len(terms & set(re.findall(r"[a-z0-9]+", content.lower()))) / max(len(terms), 1)
            similarity = distance_to_similarity(dist)
            records.append((similarity+0.08*overlap, cid, content, meta, dist, similarity, overlap))
    if source_filter:
        records = [row for row in records if row[3].get("source") == source_filter]
    records.sort(key=lambda row: row[0], reverse=True)
    return records[:limit], count


def topic_counts(user_id, document_id=None):
    if backend() == "pgvector":
        from sqlalchemy import text
        from api.database import engine
        query = "SELECT topic FROM document_chunks WHERE user_id=:u" + (" AND document_id=:d" if document_id is not None else "")
        params = {"u": user_id, "d": document_id}
        with engine.connect() as conn: topics = conn.execute(text(query), params).scalars().all()
        metadata = [{"topic": t} for t in topics]
    else:
        got = _chroma().get(where={"user_id": int(user_id)}, include=["metadatas"])
        metadata = got["metadatas"]
        if document_id is not None:
            metadata = [m for m in metadata if m and m.get("document_id") == int(document_id)]
    counts = {}
    for meta in metadata:
        for name in set(x.strip() for x in (meta or {}).get("topic", "").split(",") if x.strip()): counts[name] = counts.get(name, 0)+1
    return counts