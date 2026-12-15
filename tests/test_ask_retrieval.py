from pathlib import Path
from types import SimpleNamespace

import chromadb
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from RAG import generator, retriever
from api import models
from ingestion.chunker import chunk_pdf
from scripts import reindex_chroma

FIXTURE = Path(__file__).parent / "fixtures" / "certificate.pdf"

def test_citation_cleanup_preserves_markdown_and_followups():
    import json
    marker = chr(0x3010) + "Certificate.pdf, p.1" + chr(0x3011)
    content = "## Award\n**Name** is printed on it. " + marker + "\nSee [Certificate.pdf, p.1] (source: Certificate.pdf)."
    answer, follow_ups = generator._parse_answer_payload(json.dumps({
        "answer": content,
        "follow_ups": ["Who receives it?", "What date is shown?"],
    }), [{"topic": "Certificate"}])
    assert "## Award" in answer
    assert "**Name**" in answer
    assert chr(0x3010) not in answer
    assert "[Certificate.pdf, p.1]" not in answer
    assert "(source:" not in answer
    assert follow_ups == ["Who receives it?", "What date is shown?"]


def test_answer_citations_require_a_valid_returned_evidence_label(monkeypatch):
    result = {"ids": [["a", "b"]], "documents": [["Supported detail A.", "Supported detail B."]],
              "metadatas": [[{"source": "A.pdf", "page": 1}, {"source": "B.pdf", "page": 2}]],
              "similarities": [[0.9, 0.8]], "scoped_count": 2}
    monkeypatch.setattr(generator, "search", lambda *args, **kwargs: result)

    def respond(payload):
        monkeypatch.setattr(generator, "chat", lambda *args, **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=__import__("json").dumps(payload)))])
        )
        return generator.generate_answer("What is supported?", user_id=1)

    assert [item["source"] for item in respond({"answer": "A", "follow_ups": [], "evidence_ids": ["E2"]})["citations"]] == ["B.pdf"]
    assert respond({"answer": "No support", "follow_ups": [], "evidence_ids": []})["citations"] == []
    assert respond({"answer": "Invented", "follow_ups": [], "evidence_ids": ["E99"]})["citations"] == []

class _DeterministicEmbedding:
    """Small token-vector fixture; tests never download or initialize a model."""
    def name(self):
        return "prepmate-test-token-v1"

    def __call__(self, input):
        import hashlib
        import numpy as np
        vectors = []
        for text in input:
            vector = np.zeros(128, dtype=np.float32)
            for token in __import__("re").findall(r"[a-z0-9]+", text.lower()):
                idx = int.from_bytes(hashlib.blake2b(token.encode(), digest_size=4).digest(), "little") % len(vector)
                vector[idx] += 1
            norm = np.linalg.norm(vector)
            vectors.append((vector / norm if norm else vector).tolist())
        return vectors

    def embed_query(self, input):
        return self(input)

    def embed_documents(self, input):
        return self(input)


def _embedding():
    return _DeterministicEmbedding()


def test_real_embedding_scoped_search_and_answer_citations(tmp_path, monkeypatch):
    client = chromadb.PersistentClient(path=str(tmp_path / "vectors"))
    collection = client.create_collection("prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=_embedding())
    text = chunk_pdf(FIXTURE)[0]["text"]
    collection.add(ids=["17_p1_c0", "other_p1_c0"], documents=[text, "Quantum mechanics describes wave functions and particles."], metadatas=[
        {"user_id": 5, "document_id": 17, "source": "Certificate.pdf", "page": 1, "topic": "Certificate"},
        {"user_id": 8, "document_id": 18, "source": "Physics.pdf", "page": 1, "topic": "Physics"},
    ])
    monkeypatch.setattr(retriever, "get_collections", lambda: collection)
    result = retriever.search("certificate is awarded to?", user_id=5, n_results=3)
    assert result["ids"] == [["17_p1_c0"]]
    assert result["similarities"][0][0] == pytest.approx(1 - result["distances"][0][0])

    class FakeGroq:
        def __init__(self, **kwargs):
            pass
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    assert "Certificate.pdf, page 1" not in kwargs["messages"][-1]["content"]
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="The learner receives it after completion."))])
    monkeypatch.setattr(generator, "search", lambda *a, **k: result)
    monkeypatch.setattr(generator, "chat", lambda purpose, messages, **kwargs: FakeGroq.chat.completions.create(messages=messages, **kwargs))
    answer = generator.generate_answer("certificate is awarded to?", user_id=5)
    assert answer["answer"].startswith("The learner")
    assert answer["citations"][0]["source"] == "Certificate.pdf"
    assert answer["citations"][0]["page"] == 1


def test_greeting_skips_retrieval_and_out_of_scope_shows_closest_matches(monkeypatch):
    monkeypatch.setattr(generator, "search", lambda *a, **k: pytest.fail("greeting must skip retrieval"))
    assert generator.generate_answer("Hi!", user_id=1)["citations"] == []

    results = {"ids": [[str(i) for i in range(9)]], "documents": [[f"unrelated passage {i}" for i in range(9)]],
               "metadatas": [[{"source": "Notes.pdf", "page": i + 1} for i in range(9)]],
               "similarities": [[0.2] * 9], "scoped_count": 9}
    monkeypatch.setattr(generator, "search", lambda *a, **k: results)
    answer = generator.generate_answer("Explain mitochondria", user_id=1)
    assert "Notes.pdf" in answer["answer"] and "Closest matches" in answer["answer"]
    assert len(answer["citations"]) == 3

    lexical = {"ids": [["certificate"]], "documents": [["A certificate is given on completion."]],
               "metadatas": [[{"source": "Certificate.pdf", "page": 1}]],
               "similarities": [[0.18]], "keyword_overlaps": [[1.0]], "scoped_count": 9}
    monkeypatch.setattr(generator, "search", lambda *a, **k: lexical)
    class FakeClient:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="The notes mention a certificate."))])
    monkeypatch.setattr(generator, "chat", lambda purpose, messages, **kwargs: FakeClient.chat.completions.create(messages=messages, **kwargs))
    assert generator.generate_answer("certificate", user_id=1)["answer"].startswith("The notes")


def test_short_document_skips_threshold_and_single_page_fixture_is_extracted(monkeypatch):
    assert len(chunk_pdf(FIXTURE)) == 1
    result = {"ids": [["one"]], "documents": [["Certificate is awarded to the learner."]],
              "metadatas": [[{"source": "Certificate.pdf", "page": 1}]], "similarities": [[0.01]], "scoped_count": 1}
    monkeypatch.setattr(generator, "search", lambda *a, **k: result)
    called = []
    class FakeClient:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    called.append(True)
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="partial answer"))])
    monkeypatch.setattr(generator, "chat", lambda purpose, messages, **kwargs: FakeClient.chat.completions.create(messages=messages, **kwargs))
    assert generator.generate_answer("who receives the certificate?", user_id=1)["answer"] == "partial answer"
    assert called


def test_reindex_is_idempotent_and_removes_legacy_chunks(app_db, user_headers, tmp_path, monkeypatch):
    import ingestion.embed_and_store as ingestion_pipeline
    monkeypatch.setattr(ingestion_pipeline, "embed_texts", lambda texts: _DeterministicEmbedding()(texts))
    monkeypatch.setattr(ingestion_pipeline, "tag_chunks_batch", lambda chunks: [
        {"topics": ["Certificate"], "topic_descriptions": {"Certificate": "Award details."},
         "topic_details": [{"name": "Certificate", "description": "Award details.",
                            "learning_objectives": [], "difficulty": "easy", "confidence_score": 0.8,
                            "supporting_chunk_ids": [chunk["chunk_id"]], "supporting_pages": [chunk["page"]]}],
         "topics_source": "fixture"} for chunk in chunks
    ])
    _, sessions = app_db
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    raw = tmp_path / "raw"
    (raw / "1").mkdir(parents=True)
    pdf_path = raw / "1" / "certificate.pdf"
    pdf_path.write_bytes(FIXTURE.read_bytes())
    document = models.Document(owner_id=user.id, filename="Certificate.pdf", storage_path="1/certificate.pdf", status="processed")
    db.add(document)
    db.flush()
    db.add(models.Topic(user_id=user.id, document_id=document.id, name="Certificate"))
    db.commit()

    vector_dir = tmp_path / "vectorstore"
    client = chromadb.PersistentClient(path=str(vector_dir))
    collection = client.create_collection("prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=_embedding())
    collection.add(ids=["legacy"], documents=["Old unowned course material"], metadatas=[{"source": "legacy.pdf", "page": 1}])
    assert reindex_chroma.reindex(apply=True, vector_dir=vector_dir, upload_dir=raw, db=db)["legacy"] == 1
    assert reindex_chroma.reindex(apply=True, vector_dir=vector_dir, upload_dir=raw, db=db)["rebuilt"] == 1
    rebuilt = client.get_collection("prepmate")
    data = rebuilt.get(include=["metadatas"])
    assert data["ids"] == [f"{document.id}_p1_c0"]
    assert data["metadatas"][0]["user_id"] == int(user.id)
    assert data["metadatas"][0]["document_id"] == int(document.id)
    assert data["metadatas"][0]["topic"] == "Certificate"
    assert rebuilt.metadata["hnsw:space"] == "cosine"
    db.close()
