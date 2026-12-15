"""Idempotently copy owned Chroma chunks into the configured pgvector database."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def migrate():
    import chromadb
    from sqlalchemy import text
    from api.database import engine
    collection = chromadb.PersistentClient(path=os.getenv("CHROMA_PATH", "./vectorstore")).get_collection("prepmate")
    total = collection.count()
    offset = 0
    expected = {}
    skipped_unowned = 0
    while offset < total:
        data = collection.get(limit=256, offset=offset, include=["documents", "metadatas", "embeddings"])
        batch_expected = {}
        with engine.begin() as conn:
            for cid, content, metadata, vector in zip(data["ids"], data["documents"], data["metadatas"], data["embeddings"]):
                if not metadata or metadata.get("user_id") is None or metadata.get("document_id") is None:
                    skipped_unowned += 1
                    continue
                if vector is None or len(vector) != 384:
                    raise ValueError(f"Chunk {cid!r} has an incompatible embedding dimension; expected 384")
                owner = (int(metadata["user_id"]), int(metadata["document_id"]))
                expected[cid] = owner
                batch_expected[cid] = owner
                conn.execute(text("""INSERT INTO document_chunks
                    (id,user_id,document_id,page,heading,topic,content,embedding,parent_section,section_path,content_type,chunk_index)
                    VALUES (:id,:u,:d,:p,:h,:t,:c,CAST(:v AS vector),:parent,:path,:type,:idx)
                    ON CONFLICT (id) DO NOTHING"""), {
                    "id": cid, "u": int(metadata["user_id"]), "d": int(metadata["document_id"]),
                    "p": int(metadata.get("page", 0)), "h": metadata.get("heading", ""),
                    "t": metadata.get("topic", ""), "c": content or "",
                    "v": "[" + ",".join(map(str, vector.tolist())) + "]",
                    "parent": metadata.get("parent_section", ""),
                    "path": metadata.get("section_path", ""),
                    "type": metadata.get("content_type", "prose"),
                    "idx": int(metadata.get("chunk_index", 0)),
                })
            if batch_expected:
                found = conn.execute(text(
                    "SELECT id,user_id,document_id FROM document_chunks WHERE id = ANY(CAST(:ids AS text[]))"
                ), {"ids": list(batch_expected)}).all()
                actual = {row.id: (row.user_id, row.document_id) for row in found}
                conflicts = [cid for cid, owner in batch_expected.items() if actual.get(cid) != owner]
                if conflicts:
                    raise RuntimeError(f"Existing pgvector chunk IDs conflict with source ownership ({len(conflicts)} records)")
        offset += len(data["ids"])
    with engine.connect() as conn:
        verified = conn.execute(text(
            "SELECT count(*) FROM document_chunks WHERE id = ANY(CAST(:ids AS text[]))"
        ), {"ids": list(expected)}).scalar() if expected else 0
    missing = len(expected) - int(verified or 0)
    print(f"Chroma records: {total}; owned source records: {len(expected)}; verified pgvector records: {verified}; skipped unowned records: {skipped_unowned}; missing: {missing}")
    if missing:
        raise RuntimeError(f"Vector migration incomplete: {missing} owned chunks are missing")
    return len(expected), int(verified or 0)


if __name__ == "__main__":
    migrate()
