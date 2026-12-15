"""Backend-neutral document chunk storage and retrieval."""
import os
import re
import math
from collections import Counter

import numpy as np


def backend():
    return os.getenv("VECTOR_BACKEND", "chroma").lower()


def distance_to_similarity(distance):
    """Map cosine distance to the similarity used by RAG thresholds."""
    return 1.0 - float(distance)


def _lexical_scores(query, records):
    """Return BM25 scores for a scoped candidate set (no external index needed)."""
    query_terms = re.findall(r"[a-z0-9]+", query.lower())
    if not query_terms or not records:
        return {}
    token_rows = [re.findall(r"[a-z0-9]+", row[2].lower()) for row in records]
    frequencies = [Counter(tokens) for tokens in token_rows]
    document_frequency = Counter(term for row in frequencies for term in row)
    average_length = sum(map(len, token_rows)) / len(token_rows) or 1.0
    scores = {}
    for row, tokens, counts in zip(records, token_rows, frequencies):
        score = 0.0
        for term in query_terms:
            frequency = counts[term]
            if not frequency:
                continue
            inverse_frequency = math.log1p(
                (len(records) - document_frequency[term] + 0.5)
                / (document_frequency[term] + 0.5)
            )
            norm = frequency + 1.5 * (1 - 0.75 + 0.75 * len(tokens) / average_length)
            score += inverse_frequency * frequency * 2.5 / norm
        scores[row[1]] = score
    return scores


def _deduplicate_records(records, limit):
    selected, token_sets = [], []
    for row in records:
        tokens = set(re.findall(r"[a-z0-9]+", row[2].lower()))
        if not tokens:
            continue
        duplicate = False
        for previous in token_sets:
            denominator = min(len(tokens), len(previous)) or 1
            if len(tokens & previous) / denominator >= 0.92:
                duplicate = True
                break
        if duplicate:
            continue
        selected.append(row)
        token_sets.append(tokens)
        if len(selected) >= limit:
            break
    return selected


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
                              "parent_section": c.get("parent_section", ""),
                              "section_path": c.get("section_path", ""),
                              "content_type": c.get("content_type", "prose"),
                              "chunk_index": int(c.get("chunk_index", 0)),
                              "user_id": int(user_id), "document_id": int(document_id),
                          } for c in chunks])
        return
    from sqlalchemy import text
    from api.database import engine
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM document_chunks WHERE user_id=:u AND document_id=:d"), {"u": user_id, "d": document_id})
        for chunk_id, chunk, vector in zip(ids, chunks, vectors):
            conn.execute(text("""INSERT INTO document_chunks
                (id,user_id,document_id,page,heading,topic,content,embedding,parent_section,section_path,content_type,chunk_index)
                VALUES (:id,:u,:d,:p,:h,:t,:c,CAST(:v AS vector),:parent,:path,:type,:idx)"""), {
                "id": chunk_id, "u": user_id, "d": document_id, "p": int(chunk["page"]),
                "h": chunk.get("heading", ""), "t": ",".join(chunk.get("topic", [])),
                "c": chunk["text"], "v": "[" + ",".join(map(str, vector.tolist())) + "]",
                "parent": chunk.get("parent_section", ""), "path": chunk.get("section_path", ""),
                "type": chunk.get("content_type", "prose"), "idx": int(chunk.get("chunk_index", 0)),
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
        rows = conn.execute(text("SELECT id,content,page,heading,topic,parent_section,section_path,content_type,chunk_index FROM document_chunks WHERE user_id=:u AND document_id=:d ORDER BY page,id"), {"u": user_id, "d": document_id}).mappings()
        return [{"id": r["id"], "text": r["content"], "page": r["page"], "heading": r["heading"], "topic": r["topic"],
                 "parent_section": r["parent_section"], "section_path": r["section_path"], "content_type": r["content_type"],
                 "chunk_index": r["chunk_index"], "user_id": user_id, "document_id": document_id} for r in rows]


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
            scoped_where = where.replace("user_id=", "c.user_id=").replace("document_id=", "c.document_id=")
            projection = "c.id,c.content,c.page,c.heading,c.topic,c.parent_section,c.section_path,c.content_type,c.chunk_index,c.document_id,d.filename AS source"
            rows = conn.execute(text(f"SELECT {projection},(c.embedding <=> CAST(:v AS vector)) AS distance FROM document_chunks c JOIN documents d ON d.id=c.document_id WHERE {scoped_where} ORDER BY c.embedding <=> CAST(:v AS vector) LIMIT :n"), {**params, "n": min(count, max(limit * 8, 40))}).mappings().all()
            lexical_params = {key: value for key, value in params.items() if key != "v"}
            lexical_params.update({"q": query, "n": max(limit * 4, 20)})
            lexical_rows = conn.execute(text(f"SELECT {projection},2.0 AS distance FROM document_chunks c JOIN documents d ON d.id=c.document_id WHERE {scoped_where} AND to_tsvector('simple',coalesce(c.content,'')) @@ plainto_tsquery('simple',:q) ORDER BY ts_rank(to_tsvector('simple',coalesce(c.content,'')),plainto_tsquery('simple',:q)) DESC LIMIT :n"), lexical_params).mappings().all()
        records = []
        for r in rows:
            meta = {"user_id": user_id, "document_id": r["document_id"], "page": r["page"], "heading": r["heading"], "topic": r["topic"] or "", "source": r["source"],
                    "parent_section": r["parent_section"], "section_path": r["section_path"], "content_type": r["content_type"], "chunk_index": r["chunk_index"]}
            distance = float(r["distance"]); similarity = distance_to_similarity(distance); text_value = r["content"] or ""
            overlap = len(terms & set(re.findall(r"[a-z0-9]+", text_value.lower()))) / max(len(terms), 1)
            records.append((similarity+0.08*overlap, r["id"], text_value, meta, distance, similarity, overlap))
        present = {row[1] for row in records}
        for r in lexical_rows:
            if r["id"] in present:
                continue
            meta = {"user_id": user_id, "document_id": r["document_id"], "page": r["page"], "heading": r["heading"], "topic": r["topic"] or "", "source": r["source"],
                    "parent_section": r["parent_section"], "section_path": r["section_path"], "content_type": r["content_type"], "chunk_index": r["chunk_index"]}
            text_value = r["content"] or ""
            overlap = len(terms & set(re.findall(r"[a-z0-9]+", text_value.lower()))) / max(len(terms), 1)
            records.append((0.0, r["id"], text_value, meta, 2.0, -1.0, overlap))
    else:
        collection = collection_override or _chroma()
        filters = [{"user_id": int(user_id)}]
        if document_id is not None: filters.append({"document_id": int(document_id)})
        if source_filter: filters.append({"source": source_filter})
        where = filters[0] if len(filters) == 1 else {"$and": filters}
        got = collection.get(where=where, include=["metadatas", "documents"]); count = len(got["ids"])
        if not count: return [], 0
        import inspect
        query_parameters = inspect.signature(collection.query).parameters
        if getattr(collection, "_embedding_function", None) is not None or (
            "query_embeddings" not in query_parameters and not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in query_parameters.values())
        ):
            result = collection.query(query_texts=[query], n_results=min(count, max(limit * 8, 40)), where=where)
        else:
            from embeddings import embed_query
            result = collection.query(query_embeddings=[embed_query(query).tolist()], n_results=min(count, max(limit * 8, 40)), where=where)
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
        # Add high-BM25 chunks outside the vector candidate set. This catches
        # exact terminology while keeping vector search bounded.
        present = {row[1] for row in records}
        all_records = []
        for cid, content, meta in zip(got["ids"], got.get("documents", []), got["metadatas"]):
            meta = meta or {}
            if cid in present or meta.get("user_id") != int(user_id):
                continue
            if document_id is not None and meta.get("document_id") != int(document_id):
                continue
            if topic and topic not in [x.strip() for x in meta.get("topic", "").split(",")]:
                continue
            all_records.append((0.0, cid, content or "", meta, 2.0, -1.0, 0.0))
        lexical = _lexical_scores(query, all_records)
        lexical_candidates = {cid for cid, _ in sorted(lexical.items(), key=lambda item: item[1], reverse=True)[:max(limit * 4, 20)]}
        records.extend(row for row in all_records if row[1] in lexical_candidates)
    if source_filter:
        records = [row for row in records if row[3].get("source") == source_filter]
    # Reciprocal Rank Fusion combines semantic relevance with exact term matches.
    # The candidate set is already filtered to this user's documents and topic.
    semantic_rank = {row[1]: rank for rank, row in enumerate(
        sorted(records, key=lambda row: row[5], reverse=True), start=1
    )}
    lexical_scores = _lexical_scores(query, records)
    lexical_rank = {
        chunk_id: rank
        for rank, (chunk_id, score) in enumerate(
            sorted(lexical_scores.items(), key=lambda item: item[1], reverse=True), start=1
        )
        if score > 0
    }
    def fusion_key(row):
        chunk_id = row[1]
        fused = 0.5 / (60 + semantic_rank[chunk_id])
        if chunk_id in lexical_rank:
            fused += 0.5 / (60 + lexical_rank[chunk_id])
        # BM25 resolves a reciprocal-rank tie in favor of the stronger exact match.
        return fused, lexical_scores.get(chunk_id, 0.0), -semantic_rank[chunk_id]

    records.sort(key=fusion_key, reverse=True)
    return _deduplicate_records(records, limit), count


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
