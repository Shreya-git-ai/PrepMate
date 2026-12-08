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
    while offset < total:
        data = collection.get(limit=256, offset=offset, include=["documents", "metadatas", "embeddings"])
        with engine.begin() as conn:
            for cid, content, metadata, vector in zip(data["ids"], data["documents"], data["metadatas"], data["embeddings"]):
                if not metadata or metadata.get("user_id") is None or metadata.get("document_id") is None:
                    continue
                conn.execute(text("""INSERT INTO document_chunks(id,user_id,document_id,page,heading,topic,content,embedding)
                    VALUES (:id,:u,:d,:p,:h,:t,:c,CAST(:v AS vector)) ON CONFLICT (id) DO NOTHING"""), {
                    "id": cid, "u": int(metadata["user_id"]), "d": int(metadata["document_id"]),
                    "p": int(metadata.get("page", 0)), "h": metadata.get("heading", ""),
                    "t": metadata.get("topic", ""), "c": content or "",
                    "v": "[" + ",".join(map(str, vector.tolist())) + "]",
                })
        offset += len(data["ids"])
    with engine.connect() as conn:
        copied = conn.execute(text("SELECT count(*) FROM document_chunks")).scalar()
    print(f"Chroma chunks: {total}; pgvector chunks: {copied}")
    if copied < total:
        print("Count check: pgvector count is lower; unowned Chroma legacy records are intentionally skipped.")
    return total, copied


if __name__ == "__main__":
    migrate()
